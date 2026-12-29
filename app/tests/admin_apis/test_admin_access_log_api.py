"""운영진 접속기록 : 관리자 API를 부를 때마다 한 줄, 14-13 목록."""

from typing import Any
from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient, Response
from starlette import status
from tortoise.contrib.test import TestCase

from app.apis.v1.admin_routers import admin_router
from app.main import app
from app.models.account_deletion_requests import AccountDeletionRequest
from app.models.admin_access_logs import AdminAccessLog, AdminAction
from app.models.users import AdminRole, User
from app.services.admin_roles import REAUTH_KEY_PREFIX
from app.services.events import redis_client
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

BASE = "/api/v1/admin"
LOGS = f"{BASE}/access-logs"
SEND_MAIL = "app.services.account_deletion.send_mail"
DELETE_PHOTOS = "app.services.account_deletion.meal_storage.delete_user"
REAL_IP = "203.0.113.7"
ASSIGN = {
    "new_role": "ADMIN",
    "expected_role": None,
    "expected_version": 0,
    "reason_code": "ASSIGN",
    "current_password": DEFAULT_PASSWORD,
}


class TestAdminAccessLogAPI(TestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.client = AsyncClient(
            # 처리하지 못한 오류도 운영처럼 500 응답으로 받음
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
            headers={"X-Real-IP": REAL_IP, "X-Forwarded-For": "198.51.100.1, 203.0.113.7"},
        )
        self.addAsyncCleanup(self.client.aclose)
        self.boss, self.headers = await self.signup("boss", AdminRole.SUPER_ADMIN)
        async with redis_client() as redis:
            await redis.delete(f"{REAUTH_KEY_PREFIX}{self.boss.id}")

    async def signup(self, name: str, role: AdminRole | None = None) -> tuple[User, dict[str, str]]:
        email = f"{name}-access@example.com"
        response = await self.client.post("/api/v1/auth/signup", json=make_signup_data(email))
        assert response.status_code == status.HTTP_201_CREATED, response.json()
        await User.filter(email=email).update(admin_role=role)
        return await User.get(email=email), {"Authorization": f"Bearer {response.json()['access_token']}"}

    async def assign(self, user: User, **values: Any) -> Response:
        return await self.client.patch(
            f"{BASE}/members/{user.id}/admin-role", json={**ASSIGN, **values}, headers=self.headers
        )

    async def only_log(self) -> AdminAccessLog:
        logs = await AdminAccessLog.all()
        assert len(logs) == 1, [(log.action, log.status_code) for log in logs]
        return logs[0]

    async def test_read_change_and_forbidden_leave_one_row_each(self) -> None:
        member, member_headers = await self.signup("member")
        assert (await self.client.get(f"{BASE}/members/{member.id}", headers=self.headers)).status_code == 200
        assert (await self.assign(member)).status_code == 200
        await User.filter(id=member.id).update(admin_role=None)
        assert (await self.client.get(f"{BASE}/summary", headers=member_headers)).status_code == 403
        rows = await AdminAccessLog.all().order_by("id")
        assert [(row.user_id, row.target_id, row.action, row.status_code, row.ip) for row in rows] == [
            (self.boss.id, member.id, AdminAction.GET_MEMBER, 200, REAL_IP),
            (self.boss.id, member.id, AdminAction.CHANGE_ADMIN_ROLE, 200, REAL_IP),
            (member.id, None, AdminAction.GET_SUMMARY, 403, REAL_IP),
        ]

    async def test_failed_requests_keep_their_status(self) -> None:
        member, _ = await self.signup("member")
        too_big = 10**30  # BIGINT를 넘는 번호
        for url, code, target in (
            (f"{BASE}/members/999999", 404, 999999),
            (f"{BASE}/members/abc", 422, None),
            (f"{BASE}/members?cursor=0", 422, None),
        ):
            assert (await self.client.get(url, headers=self.headers)).status_code == code
            log = await self.only_log()
            assert (log.status_code, log.target_id) == (code, target)
            await AdminAccessLog.all().delete()
        await self.client.get(f"{BASE}/members/{too_big}", headers=self.headers)
        assert (await self.only_log()).target_id is None
        await AdminAccessLog.all().delete()
        assert (await self.assign(member, expected_version=5)).status_code == 409  # AppError
        assert (await self.only_log()).status_code == 409
        await AdminAccessLog.all().delete()
        with patch("app.services.admin_members.AdminMemberService.get_member", AsyncMock(side_effect=RuntimeError)):
            assert (await self.client.get(f"{BASE}/members/1", headers=self.headers)).status_code == 500
        assert (await self.only_log()).status_code == 500

    async def test_unknown_person_is_not_logged(self) -> None:
        for headers in ({}, {"Authorization": "Bearer wrong"}):
            assert (await self.client.get(f"{BASE}/summary", headers=headers)).status_code == 401
        assert not await AdminAccessLog.exists()

    async def test_no_personal_data_in_rows(self) -> None:
        member, _ = await self.signup("member")
        search = {"nickname": "secret-word"}
        response = await self.client.post(f"{BASE}/members/search", json=search, headers=self.headers)
        assert response.status_code == status.HTTP_200_OK
        await self.client.post(f"{BASE}/members/search", json={"member_id": member.id}, headers=self.headers)
        await self.assign(member)
        rows = await AdminAccessLog.all().order_by("id").values()
        assert len(rows) == 3
        assert set(rows[0]) == {"id", "user_id", "target_id", "action", "ip", "status_code", "created_at"}
        assert [row["target_id"] for row in rows] == [None, None, member.id]  # 회원 번호로 찾은 것도 검색어
        for secret in ("secret-word", DEFAULT_PASSWORD, member.email, member.nickname, self.boss.email):
            assert secret not in str(rows)

    async def test_read_passes_but_change_stops_when_log_fails(self) -> None:
        member, member_headers = await self.signup("member")
        request = await AccountDeletionRequest.create(user=member)
        process = f"{BASE}/deletion-requests/{request.id}/process"
        with patch.object(AdminAccessLog, "create", AsyncMock(side_effect=RuntimeError)):
            assert (await self.client.get(f"{BASE}/members", headers=self.headers)).status_code == 200
            search = await self.client.post(f"{BASE}/members/search", json={"nickname": "a"}, headers=self.headers)
            assert search.status_code == status.HTTP_200_OK
            assert (await self.assign(member)).status_code == status.HTTP_503_SERVICE_UNAVAILABLE
            assert (await self.client.post(process, headers=self.headers)).status_code == 503
            assert (await self.client.post(process, headers=member_headers)).status_code == 403
        await member.refresh_from_db()
        await request.refresh_from_db()
        assert (member.admin_role, member.is_active, request.erased_at) == (None, True, None)

    async def test_result_stays_unknown_when_only_the_result_fails(self) -> None:
        member, _ = await self.signup("member")
        with patch("app.services.admin_access.save_status", AsyncMock(side_effect=RuntimeError)):
            assert (await self.assign(member)).status_code == status.HTTP_200_OK
        assert (await self.only_log()).status_code is None

    async def test_deletion_keeps_the_log_and_its_target(self) -> None:
        member, member_headers = await self.signup("member")
        await self.client.get(f"{BASE}/summary", headers=member_headers)
        request = await AccountDeletionRequest.create(user=member)
        with patch(SEND_MAIL, AsyncMock()), patch(DELETE_PHOTOS):
            response = await self.client.post(f"{BASE}/deletion-requests/{request.id}/process", headers=self.headers)
        assert response.status_code == status.HTTP_200_OK, response.json()
        rows = await AdminAccessLog.all().order_by("id")
        assert [(row.user_id, row.target_id, row.status_code) for row in rows] == [
            (member.id, None, 403),
            (self.boss.id, member.id, 200),
        ]

    async def test_list_is_super_admin_only(self) -> None:
        for name, role in (("normal", None), ("viewer", AdminRole.VIEWER), ("operator", AdminRole.ADMIN)):
            user, headers = await self.signup(name, role)
            assert (await self.client.get(LOGS, headers=headers)).status_code == 403
            assert await AdminAccessLog.exists(user_id=user.id, action=AdminAction.LIST_ACCESS_LOGS, status_code=403)

    async def test_list_pages_filters_and_logs_itself(self) -> None:
        other, _ = await self.signup("other", AdminRole.ADMIN)
        for _ in range(21):
            await AdminAccessLog.create(user_id=other.id, action=AdminAction.LIST_MEALS, ip=REAL_IP, status_code=200)
        await AdminAccessLog.create(user_id=self.boss.id, action=AdminAction.GET_SUMMARY, ip=REAL_IP, status_code=200)

        first = await self.client.get(LOGS, headers=self.headers)
        assert first.headers["cache-control"] == "no-store"
        # 지금 보고 있는 요청은 아직 결과가 없어서 빼고, 다음에 열면 보임
        assert first.json()["items"][0]["action"] == "GET_SUMMARY"
        again = (await self.client.get(LOGS, headers=self.headers)).json()
        assert (again["items"][0]["action"], again["items"][0]["status_code"]) == ("LIST_ACCESS_LOGS", 200)
        assert set(again["items"][0]) == {"id", "user_id", "target_id", "action", "ip", "status_code", "created_at"}

        page = (await self.client.get(LOGS, params={"user_id": other.id}, headers=self.headers)).json()
        params = {"user_id": other.id, "cursor": page["next_cursor"]}
        rest = (await self.client.get(LOGS, params=params, headers=self.headers)).json()
        ids = [item["id"] for item in page["items"] + rest["items"]]
        assert (len(page["items"]), len(ids), rest["next_cursor"]) == (20, 21, None)
        assert ids == sorted(set(ids), reverse=True)

        old = (await self.client.get(LOGS, params={"date_to": "2020-01-01"}, headers=self.headers)).json()
        assert old["items"] == []
        wrong = {"date_from": "2026-12-02", "date_to": "2026-12-01"}
        assert (await self.client.get(LOGS, params=wrong, headers=self.headers)).status_code == 422

    async def test_logs_cannot_be_changed(self) -> None:
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            for url in (LOGS, f"{LOGS}/1"):
                response = await self.client.request(method, url, headers=self.headers)
                assert response.status_code in (404, 405)


def test_every_admin_route_has_an_action() -> None:
    """새 관리자 API를 만들고 AdminAction에 안 적으면 여기서 걸림."""
    assert {route.name.upper() for route in admin_router.routes} == {action.value for action in AdminAction}  # type: ignore[attr-defined]
