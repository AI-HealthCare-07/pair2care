"""14-0 회원, 관리자 수와 14-7~14-10 회원 현황, 관리자 현황 (조회만)."""

from datetime import datetime, timedelta
from typing import Any

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.account_deletion_requests import AccountDeletionRequest
from app.models.notification_settings import NotificationSetting, NotificationType
from app.models.push_subscriptions import PushSubscription
from app.models.users import AdminRole, User
from app.services.health_log_rules import KST, kst_day_range
from app.tests.factories import make_signup_data

BASE = "/api/v1/admin"
MEMBERS = f"{BASE}/members"
SEARCH = f"{MEMBERS}/search"
MANAGERS = f"{BASE}/managers"
ITEM_FIELDS = {"id", "nickname", "email", "kind", "created_at", "last_login", "status"}
DETAIL_FIELDS = ITEM_FIELDS | {"notifications_enabled", "has_push_subscription", "deletion_request_id"}
MANAGER_FIELDS = {"id", "nickname", "email", "admin_role", "last_login", "role_assigned_at"}


class TestAdminMemberAPI(TestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.today, self.tomorrow = kst_day_range(datetime.now(KST).date())
        self.boss = await self.login("boss", AdminRole.SUPER_ADMIN)

    async def login(self, name: str, role: AdminRole | None = None) -> dict[str, str]:
        email = f"{name}-member@example.com"
        response = await self.client.post("/api/v1/auth/signup", json=make_signup_data(email))
        assert response.status_code == status.HTTP_201_CREATED, response.json()
        await User.filter(email=email).update(admin_role=role)
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    async def make(self, name: str, *, created_at: datetime | None = None, **values: Any) -> User:
        defaults = {"email": f"{name}@mail.test", "hashed_password": "!", "nickname": name, "gender": "FEMALE"}
        user = await User.create(**{**defaults, "birthday": "1970-01-01", **values})
        if created_at is not None:
            await User.filter(id=user.id).update(created_at=created_at)  # auto_now_add라 만든 뒤에 바꿈
        return user

    async def get(self, url: str, **params: Any) -> Any:
        response = await self.client.get(url, params=params, headers=self.boss)
        assert response.status_code == status.HTTP_200_OK, response.json()
        return response.json()

    async def ids(self, **params: Any) -> list[int]:
        return [item["id"] for item in (await self.get(MEMBERS, **params))["items"]]

    async def search(self, **body: Any) -> list[int]:
        response = await self.client.post(SEARCH, json=body, headers=self.boss)
        assert response.status_code == status.HTTP_200_OK, response.json()
        return [item["id"] for item in response.json()["items"]]

    async def test_only_super_admin(self) -> None:
        target = await self.make("target")
        no_token = {"Authorization": "Bearer wrong"}
        cases = [(await self.login("normal"), 403), (await self.login("viewer", AdminRole.VIEWER), 403)]
        cases += [(await self.login("operator", AdminRole.ADMIN), 403), (no_token, 401)]
        for headers, expected in cases:
            # 없는 번호와 틀린 검색도 403이 먼저 (있는지 없는지 안 드러남)
            for url in (MEMBERS, f"{MEMBERS}/{target.id}", f"{MEMBERS}/999999", MANAGERS):
                assert (await self.client.get(url, headers=headers)).status_code == expected, url
            assert (await self.client.post(SEARCH, json={}, headers=headers)).status_code == expected

    async def test_summary_hides_manager_numbers_from_others(self) -> None:
        member = await self.make("member")
        now = datetime.now(KST)
        requests: dict[str, dict[str, Any]] = {
            "waiting": {},
            "unknown": {"erased_at": now, "mail_started_at": now},
            "sending": {"erased_at": now, "mail_started_at": now, "processing_started_at": now},
            "done": {"erased_at": now, "mail_started_at": now, "notified_at": now},
        }
        for name, values in requests.items():
            await AccountDeletionRequest.create(user=await self.make(name, is_active=not values), **values)
        await self.make("old-admin", is_active=False, admin_role=AdminRole.ADMIN)

        mine = await self.get(f"{BASE}/summary")
        assert mine["manager_counts"] == {"SUPER_ADMIN": 1, "ADMIN": 0, "VIEWER": 0}
        assert (mine["deletion_requests"], mine["mail_check_count"]) == (3, 1)  # 확인할 메일은 안 끝난 요청의 일부
        # 카드 숫자와 목록이 같음 (삭제를 접수만 한 사람은 아직 회원)
        assert mine["member_count"] == mine["joined_today_count"] == len(await self.ids()) == 2
        assert member.id in await self.ids()
        for role in (AdminRole.ADMIN, AdminRole.VIEWER):
            response = await self.client.get(f"{BASE}/summary", headers=await self.login(role.lower(), role))
            assert response.json().keys() == mine.keys() - {"manager_counts", "mail_check_count"}

    async def test_joined_dates_follow_korean_midnight(self) -> None:
        tick = timedelta(microseconds=1)
        yesterday = await self.make("yesterday", created_at=self.today - tick)
        first = await self.make("first", created_at=self.today)
        last = await self.make("last", created_at=self.tomorrow - tick)
        await self.make("next", created_at=self.tomorrow)

        day = self.today.date().isoformat()
        assert await self.ids(joined_from=day, joined_to=day) == [last.id, first.id]
        assert (await self.get(f"{BASE}/summary"))["joined_today_count"] == 2
        before = (self.today - tick).date().isoformat()
        assert await self.ids(joined_to=before) == [yesterday.id]

    async def test_pages_have_no_gap_or_repeat_with_same_joined_time(self) -> None:
        users = [await self.make(f"same{i}", created_at=self.today) for i in range(45)]
        seen: list[int] = []
        cursor: dict[str, int] = {}
        sizes = []
        while True:
            page = await self.get(MEMBERS, **cursor)
            seen += [item["id"] for item in page["items"]]
            sizes.append(len(page["items"]))
            if page["next_cursor"] is None:
                break
            cursor = {"cursor": page["next_cursor"]}
        assert sizes == [20, 20, 5]
        assert seen == sorted((user.id for user in users), reverse=True)

    async def test_search_by_id_or_nickname(self) -> None:
        twins = [await self.make(f"twin{i}", nickname="걷는 사람") for i in range(2)]
        symbol = await self.make("symbol", nickname="100%_걷기")
        assert await self.search(nickname=" 걷는 ") == [twins[1].id, twins[0].id]
        assert await self.search(member_id=twins[0].id) == [twins[0].id]
        assert await self.search(nickname="%") == await self.search(nickname="_") == [symbol.id]
        assert await self.search(nickname="없는 이름") == []
        assert await self.search(member_id=symbol.id, kind="TEST") == []

    async def test_wrong_conditions_are_422(self) -> None:
        for body in (
            {},
            {"member_id": 1, "nickname": "a"},
            {"nickname": " "},
            {"nickname": "a" * 51},
            {"member_id": 0},
        ):
            response = await self.client.post(SEARCH, json=body, headers=self.boss)
            assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT, body
        for params in (
            {"joined_from": "2026-12-02", "joined_to": "2026-12-01"},
            {"joined_to": "9999-12-31"},
            {"cursor": 0},
            {"cursor": 999999},
            {"kind": "ADMIN"},
        ):
            response = await self.client.get(MEMBERS, params=params, headers=self.boss)
            assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT, params

    async def test_list_shows_only_allowed_fields(self) -> None:
        member = await self.make("member", email="someone@mail.test")
        tester = await self.make("tester", email="Tester@EXAMPLE.com")
        await self.make("gone", is_active=False)
        await AccountDeletionRequest.create(user=member)

        response = await self.client.get(MEMBERS, headers=self.boss)
        assert response.headers["cache-control"] == "no-store"
        [item] = response.json()["items"]
        assert item.keys() == ITEM_FIELDS
        assert (item["id"], item["email"], item["kind"]) == (member.id, "someone@mail.test", "MEMBER")
        assert (item["status"], item["last_login"]) == ("DELETION_REQUESTED", None)
        assert item["created_at"].endswith("+09:00")
        assert await self.ids(kind="TEST") == [tester.id]  # 관리자(boss)는 테스트 메일이어도 안 나옴

    async def test_detail_notifications_and_deletion_request(self) -> None:
        member = await self.make("member")
        url = f"{MEMBERS}/{member.id}"
        detail = await self.get(url)
        assert detail.keys() == DETAIL_FIELDS
        # 저장한 설정이 없으면 기본값이 켜짐
        assert (detail["notifications_enabled"], detail["has_push_subscription"]) == (True, False)
        assert (detail["status"], detail["deletion_request_id"]) == ("ACTIVE", None)

        for noti_type in NotificationType:
            await NotificationSetting.create(user=member, noti_type=noti_type, is_enabled=False)
        await PushSubscription.create(user=member, endpoint="https://push.test/1", p256dh="k", auth="a")
        request = await AccountDeletionRequest.create(user=member)
        detail = await self.get(url)
        assert (detail["notifications_enabled"], detail["has_push_subscription"]) == (False, True)
        assert (detail["status"], detail["deletion_request_id"]) == ("DELETION_REQUESTED", request.id)

        await NotificationSetting.filter(user=member, noti_type=NotificationType.WEEKLY_REPORT).update(is_enabled=True)
        assert (await self.get(url))["notifications_enabled"] is True

    async def test_detail_is_same_404_for_gone_manager_and_missing(self) -> None:
        gone = await self.make("gone", is_active=False)
        manager = await self.make("manager", admin_role=AdminRole.VIEWER)
        bodies = []
        for member_id in (gone.id, manager.id, 999999):
            response = await self.client.get(f"{MEMBERS}/{member_id}", headers=self.boss)
            assert response.status_code == status.HTTP_404_NOT_FOUND
            bodies.append(response.json())
        assert bodies[0] == bodies[1] == bodies[2]

    async def test_managers(self) -> None:
        operators = [await self.make(f"op{i}", admin_role=AdminRole.ADMIN) for i in range(21)]
        await self.make("member")
        await self.make("gone", is_active=False, admin_role=AdminRole.VIEWER)

        first = await self.get(MANAGERS, role="ADMIN")
        assert first["items"][0].keys() == MANAGER_FIELDS
        assert first["items"][0]["email"] == "op20@mail.test"
        assert first["items"][0]["role_assigned_at"] is None  # 기록이 없으면 지어내지 않음
        assert first["manager_counts"] == {"SUPER_ADMIN": 1, "ADMIN": 21, "VIEWER": 0}
        assert first["inactive_manager_count"] == 1
        second = await self.get(MANAGERS, role="ADMIN", cursor=first["next_cursor"])
        listed = [item["id"] for item in first["items"] + second["items"]]
        assert listed == sorted((user.id for user in operators), reverse=True)
        assert second["next_cursor"] is None
        assert [item["admin_role"] for item in (await self.get(MANAGERS, role="SUPER_ADMIN"))["items"]] == [
            "SUPER_ADMIN"
        ]
        assert (await self.client.get(f"{MANAGERS}?role=BOSS", headers=self.boss)).status_code == 422

    async def test_role_cannot_be_changed_yet(self) -> None:
        member = await self.make("member")
        response = await self.client.patch(
            f"{MEMBERS}/{member.id}/admin-role", json={"new_role": "ADMIN"}, headers=self.boss
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND
