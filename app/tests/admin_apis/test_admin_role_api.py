"""14-11 관리자 지정, 변경, 회수와 14-12 이력, 삭제 접수(2-9)와의 순서."""

import asyncio
import contextvars
from typing import Any
from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient, Response
from starlette import status
from tortoise.contrib.test import TestCase, TruncationTestCase

from app.main import app
from app.models.account_deletion_requests import AccountDeletionRequest
from app.models.admin_role_events import AdminRoleEvent
from app.models.users import AdminRole, User
from app.services.admin_roles import REAUTH_KEY_PREFIX
from app.services.events import redis_client
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

BASE = "/api/v1/admin"
MANAGERS = f"{BASE}/managers"
EVENTS = f"{BASE}/manager-role-events"
DELETION_URL = "/api/v1/users/me/deletion-request"
SEND_MAIL = "app.services.account_deletion.send_mail"
WRONG_PASSWORD = "Wrong-secret-9!"


def role_url(user: User) -> str:
    return f"{BASE}/members/{user.id}/admin-role"


def body(new: str | None, old: str | None, version: int, reason: str, **values: Any) -> dict[str, Any]:
    return {
        "new_role": new,
        "expected_role": old,
        "expected_version": version,
        "reason_code": reason,
        "current_password": DEFAULT_PASSWORD,
        **values,
    }


class RoleTestMixin:
    client: AsyncClient
    boss: User
    headers: dict[str, str]

    async def prepare(self) -> None:
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.boss, self.headers = await self.signup("boss", AdminRole.SUPER_ADMIN)
        async with redis_client() as redis:  # 번호가 다시 쓰일 수 있어서 앞 테스트의 횟수를 지움
            await redis.delete(f"{REAUTH_KEY_PREFIX}{self.boss.id}")

    async def signup(self, name: str, role: AdminRole | None = None) -> tuple[User, dict[str, str]]:
        email = f"{name}-role@example.com"
        response = await self.client.post("/api/v1/auth/signup", json=make_signup_data(email))
        assert response.status_code == status.HTTP_201_CREATED, response.json()
        await User.filter(email=email).update(admin_role=role)
        return await User.get(email=email), {"Authorization": f"Bearer {response.json()['access_token']}"}

    async def change(self, user: User, data: dict[str, Any], headers: dict[str, str] | None = None) -> Response:
        return await self.client.patch(role_url(user), json=data, headers=headers or self.headers)

    async def get(self, url: str, **params: Any) -> Any:
        response = await self.client.get(url, params=params, headers=self.headers)
        assert response.status_code == status.HTTP_200_OK, response.json()
        return response.json()


class TestAdminRoleAPI(RoleTestMixin, TestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await self.prepare()
        self.addAsyncCleanup(self.client.aclose)

    async def assert_unchanged(self, user: User) -> None:
        before = (user.admin_role, user.role_version)
        await user.refresh_from_db()
        assert (user.admin_role, user.role_version) == before
        assert not await AdminRoleEvent.exists(target_id=user.id)

    async def test_assign_change_and_revoke(self) -> None:
        member, member_headers = await self.signup("member")
        meals = f"{BASE}/meals"
        steps = [
            (body("ADMIN", None, 0, "ASSIGN"), 200),
            (body("VIEWER", "ADMIN", 1, "DUTY_CHANGE"), 403),
            (body("ADMIN", "VIEWER", 2, "DUTY_CHANGE"), 200),
            (body(None, "ADMIN", 3, "REVOKE"), 403),
        ]
        for number, (data, photo_status) in enumerate(steps, start=1):
            response = await self.change(member, data)
            assert response.status_code == status.HTTP_200_OK, response.json()
            result = response.json()
            assert (result["target_id"], result["admin_role"]) == (member.id, data["new_role"])
            assert result["role_version"] == number
            assert response.headers["cache-control"] == "no-store"
            # 이미 로그인한 기기도 다음 요청부터 새 권한
            assert (await self.client.get(meals, headers=member_headers)).status_code == photo_status
            counts = (await self.get(f"{BASE}/summary"))["manager_counts"]
            assert counts == {"SUPER_ADMIN": 1, "ADMIN": 0, "VIEWER": 0} | (
                {data["new_role"]: 1} if data["new_role"] else {}
            )
            managers = {item["id"]: item for item in (await self.get(MANAGERS))["items"]}
            assert (member.id in managers) == (data["new_role"] is not None)
            if data["new_role"]:
                assert managers[member.id]["role_assigned_at"] == result["changed_at"]
        # 회원 계정은 그대로
        assert (await self.client.get("/api/v1/users/me", headers=member_headers)).status_code == 200
        events = (await self.get(EVENTS))["items"]
        assert [(e["old_role"], e["new_role"], e["reason_code"]) for e in events] == [
            ("ADMIN", None, "REVOKE"),
            ("VIEWER", "ADMIN", "DUTY_CHANGE"),
            ("ADMIN", "VIEWER", "DUTY_CHANGE"),
            (None, "ADMIN", "ASSIGN"),
        ]
        assert {(e["actor_id"], e["target_id"]) for e in events} == {(self.boss.id, member.id)}

    async def test_only_super_admin(self) -> None:
        member, _ = await self.signup("member")
        for name, role in (("normal", None), ("viewer", AdminRole.VIEWER), ("operator", AdminRole.ADMIN)):
            _, headers = await self.signup(name, role)
            assert (await self.change(member, body("ADMIN", None, 0, "ASSIGN"), headers)).status_code == 403
            assert (await self.client.get(EVENTS, headers=headers)).status_code == 403
        await self.assert_unchanged(member)

    async def test_super_admin_is_protected(self) -> None:
        response = await self.change(self.boss, body(None, "SUPER_ADMIN", 0, "REVOKE"))
        assert (response.status_code, response.json()["code"]) == (409, "PROTECTED_ROLE")
        await self.assert_unchanged(self.boss)

    async def test_gone_member_is_404(self) -> None:
        gone, _ = await self.signup("gone")
        await User.filter(id=gone.id).update(is_active=False)
        assert (await self.change(gone, body("ADMIN", None, 0, "ASSIGN"))).status_code == 404
        gone.id = 999999
        assert (await self.change(gone, body("ADMIN", None, 0, "ASSIGN"))).status_code == 404

    async def test_wrong_input_is_422_without_echo(self) -> None:
        member, _ = await self.signup("member")
        secret = "Do-not-echo-7!"
        cases = [
            body("SUPER_ADMIN", None, 0, "ASSIGN"),
            body("ADMIN", None, 0, "REVOKE"),
            body(None, "ADMIN", 0, "ASSIGN"),
            body("VIEWER", "ADMIN", 0, "ASSIGN"),
            body("ADMIN", None, -1, "ASSIGN"),
            {"new_role": "ADMIN"},
        ]
        for data in cases:
            response = await self.change(member, {**data, "current_password": secret})
            assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT, data
            assert secret not in response.text
        response = await self.change(member, body("ADMIN", None, 0, "ASSIGN", current_password=secret * 20))
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT and secret not in response.text
        await self.assert_unchanged(member)

    async def test_conflict_when_role_or_version_moved(self) -> None:
        member, _ = await self.signup("member", AdminRole.VIEWER)
        for data in (
            body("ADMIN", None, 0, "ASSIGN"),  # 화면은 일반 회원으로 봄
            body("ADMIN", "VIEWER", 1, "DUTY_CHANGE"),  # 버전이 다름
            body("VIEWER", "VIEWER", 0, "DUTY_CHANGE"),  # 이미 그 역할
        ):
            response = await self.change(member, data)
            assert (response.status_code, response.json()["code"]) == (409, "ROLE_CONFLICT"), data
        await self.assert_unchanged(member)

    async def test_deletion_request_allows_only_revoke(self) -> None:
        member, _ = await self.signup("member")
        manager, _ = await self.signup("manager", AdminRole.ADMIN)
        for user in (member, manager):
            await AccountDeletionRequest.create(user=user)
        for user, data in (
            (member, body("ADMIN", None, 0, "ASSIGN")),
            (manager, body("VIEWER", "ADMIN", 0, "DUTY_CHANGE")),
        ):
            response = await self.change(user, data)
            assert (response.status_code, response.json()["code"]) == (409, "DELETION_PENDING")
            await self.assert_unchanged(user)
        with patch(SEND_MAIL, AsyncMock()) as mail:
            response = await self.change(manager, body(None, "ADMIN", 0, "DELETION_REQUEST"))
        assert response.status_code == status.HTTP_200_OK
        await manager.refresh_from_db()
        assert manager.is_active  # 회수만으로 지우거나 메일을 보내지 않음
        mail.assert_not_awaited()

    async def test_reauth_locks_after_five_and_does_not_extend(self) -> None:
        member, _ = await self.signup("member")
        wrong = body("ADMIN", None, 0, "ASSIGN", current_password=WRONG_PASSWORD)
        for _ in range(4):
            response = await self.change(member, wrong)
            assert (response.status_code, response.json()["code"]) == (403, "REAUTH_FAILED")
        response = await self.change(member, wrong)
        assert (response.status_code, response.json()["code"]) == (429, "REAUTH_LOCKED")
        key = f"{REAUTH_KEY_PREFIX}{self.boss.id}"
        async with redis_client() as redis:
            await redis.expire(key, 100)
            response = await self.change(member, body("ADMIN", None, 0, "ASSIGN"))  # 맞는 비밀번호도 막힘
            assert response.status_code == status.HTTP_429_TOO_MANY_REQUESTS
            assert 0 < response.json()["retry_after"] <= 100
            assert await redis.get(key) == "5"
            await self.assert_unchanged(member)
            # 로그인 횟수와는 따로
            login = {"email": self.boss.email, "password": DEFAULT_PASSWORD}
            assert (await self.client.post("/api/v1/auth/login", json=login)).status_code == 200
            await redis.delete(key)

    async def test_success_resets_reauth_count(self) -> None:
        member, _ = await self.signup("member")
        await self.change(member, body("ADMIN", None, 0, "ASSIGN", current_password=WRONG_PASSWORD))
        assert (await self.change(member, body("ADMIN", None, 0, "ASSIGN"))).status_code == 200
        async with redis_client() as redis:
            assert await redis.get(f"{REAUTH_KEY_PREFIX}{self.boss.id}") is None

    async def test_role_rolls_back_when_event_fails(self) -> None:
        member, _ = await self.signup("member")
        client = AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test")
        with patch.object(AdminRoleEvent, "create", AsyncMock(side_effect=RuntimeError)):
            async with client:
                response = await client.patch(
                    role_url(member), json=body("ADMIN", None, 0, "ASSIGN"), headers=self.headers
                )
        assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        await self.assert_unchanged(member)

    async def test_old_manager_has_no_assigned_date(self) -> None:
        manager, _ = await self.signup("manager", AdminRole.ADMIN)
        assert (await self.change(manager, body("VIEWER", "ADMIN", 0, "DUTY_CHANGE"))).status_code == 200
        await User.filter(id=manager.id).update(admin_role=AdminRole.ADMIN, role_version=2)  # 이력 없이 DB에서 바꿈
        items = {item["id"]: item for item in (await self.get(MANAGERS))["items"]}
        assert items[self.boss.id]["role_assigned_at"] is None
        assert items[manager.id]["role_assigned_at"] is None

    async def test_event_filters_and_pages(self) -> None:
        first, _ = await self.signup("first")
        other, _ = await self.signup("other")
        moment = self.boss.created_at
        for version in range(1, 22):  # 같은 시각에 바뀐 21건
            await AdminRoleEvent.create(
                actor=self.boss, target=first, new_role="ADMIN", reason_code="ASSIGN", resulting_version=version
            )
        await AdminRoleEvent.all().update(changed_at=moment)
        await AdminRoleEvent.create(
            actor=self.boss, target=other, new_role="VIEWER", reason_code="ASSIGN", resulting_version=1
        )
        page = await self.get(EVENTS, target_id=first.id)
        rest = await self.get(EVENTS, target_id=first.id, cursor=page["next_cursor"])
        ids = [event["id"] for event in page["items"] + rest["items"]]
        assert (len(page["items"]), len(ids), rest["next_cursor"]) == (20, 21, None)
        assert ids == sorted(set(ids), reverse=True)
        assert len((await self.get(EVENTS, target_id=other.id, actor_id=self.boss.id))["items"]) == 1
        assert (await self.get(EVENTS, actor_id=other.id))["items"] == []
        assert (await self.get(EVENTS, changed_to="2020-01-01"))["items"] == []
        for params in ({"cursor": 999999}, {"changed_from": "2026-12-02", "changed_to": "2026-12-01"}):
            response = await self.client.get(EVENTS, params=params, headers=self.headers)
            assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


class TestAdminRoleConcurrency(RoleTestMixin, TruncationTestCase):
    """요청마다 다른 DB 연결이어야 행 잠금이 실제로 걸림 (test_pair_concurrency_api.py와 같은 이유)."""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await self.prepare()
        self.addAsyncCleanup(self.client.aclose)

    async def test_same_version_from_two_windows_succeeds_once(self) -> None:
        member, _ = await self.signup("member")
        responses = await asyncio.gather(
            self.change(member, body("ADMIN", None, 0, "ASSIGN")),
            self.change(member, body("VIEWER", None, 0, "ASSIGN")),
        )
        assert sorted(r.status_code for r in responses) == [200, 409]
        await member.refresh_from_db()
        assert member.role_version == 1
        assert await AdminRoleEvent.filter(target_id=member.id).count() == 1

    async def test_assign_and_deletion_request_are_ordered(self) -> None:
        """동시에 와도 결과는 둘 중 하나 : 접수가 먼저면 지정 409, 지정이 먼저면 둘 다 되고 삭제 처리가 409."""
        with patch(SEND_MAIL, AsyncMock()):
            for number in range(5):
                member, member_headers = await self.signup(f"member{number}")
                assigned, requested = await asyncio.gather(
                    self.change(member, body("ADMIN", None, 0, "ASSIGN")),
                    self.client.post(DELETION_URL, headers=member_headers),
                )
                assert requested.status_code == status.HTTP_204_NO_CONTENT
                request = await AccountDeletionRequest.get(user_id=member.id)
                await member.refresh_from_db()
                if assigned.status_code == status.HTTP_200_OK:
                    assert member.admin_role == AdminRole.ADMIN
                    processed = await self.client.post(
                        f"{BASE}/deletion-requests/{request.id}/process", headers=self.headers
                    )
                    assert processed.status_code == status.HTTP_409_CONFLICT
                    await member.refresh_from_db()
                    assert member.is_active
                else:
                    assert assigned.json()["code"] == "DELETION_PENDING"
                    assert member.admin_role is None

    async def test_deletion_request_waits_for_member_lock(self) -> None:
        """지정이 회원 행을 잠근 동안에는 접수가 끝나지 않고, 끝나면 바로 저장됨."""
        member, member_headers = await self.signup("member")
        create = AdminRoleEvent.create
        # 지정 트랜잭션 안에서 띄우면 그 연결을 물려받아 잠금에 안 걸림 → 트랜잭션 밖의 상태로 띄움
        outside = contextvars.copy_context()
        waiting: list[asyncio.Task[Response]] = []

        async def create_slowly(*args: Any, **kwargs: Any) -> AdminRoleEvent:
            waiting.append(asyncio.create_task(self.client.post(DELETION_URL, headers=member_headers), context=outside))
            await asyncio.sleep(0.3)
            assert not waiting[0].done()
            return await create(*args, **kwargs)

        with patch(SEND_MAIL, AsyncMock()), patch.object(AdminRoleEvent, "create", create_slowly):
            assert (await self.change(member, body("ADMIN", None, 0, "ASSIGN"))).status_code == 200
            assert (await waiting[0]).status_code == status.HTTP_204_NO_CONTENT
        assert await AccountDeletionRequest.exists(user_id=member.id)
