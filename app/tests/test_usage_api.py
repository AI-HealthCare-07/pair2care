"""2-10 이용 기록과 14-0 이용 현황. 선택 동의를 켠 회원만, 행동 이름과 날짜별 횟수만 남김."""

from datetime import datetime, timedelta
from typing import Any

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.core import config
from app.main import app
from app.models.usage_counts import UsageCount, UsageStep
from app.models.users import AdminRole, User
from app.services.health_log_rules import KST
from app.services.usage import KEEP_DAYS, UsageService, purge_old_usage
from app.tests.factories import make_signup_data

URL = "/api/v1/usage-events"
CONSENTS = "/api/v1/users/me/consents"
SUMMARY = "/api/v1/admin/summary"


class TestUsageAPI(TestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.today = datetime.now(KST).date()

    async def signup(self, name: str, *, agrees: bool = True, domain: str = "mail.com") -> tuple[int, dict[str, str]]:
        email = f"{name}-usage@{domain}"
        response = await self.client.post("/api/v1/auth/signup", json=make_signup_data(email))
        assert response.status_code == status.HTTP_201_CREATED, response.json()
        headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
        if agrees:
            await self.consent(headers, True)
        return (await User.get(email=email)).id, headers

    async def consent(self, headers: dict[str, str], is_agreed: bool) -> None:
        body = {"agreement": "USAGE_ANALYTICS", "version": config.TERMS_VERSION, "is_agreed": is_agreed}
        response = await self.client.post(CONSENTS, json=body, headers=headers)
        assert response.status_code == status.HTTP_201_CREATED, response.json()

    async def send(self, headers: dict[str, str], step: str, expected: int = status.HTTP_204_NO_CONTENT) -> None:
        response = await self.client.post(URL, json={"step": step}, headers=headers)
        assert response.status_code == expected, response.text

    async def summary(self) -> dict[str, Any]:
        _, headers = await self.signup("viewer", agrees=False)
        await User.filter(email="viewer-usage@mail.com").update(admin_role=AdminRole.VIEWER)
        return (await self.client.get(SUMMARY, headers=headers)).json()["usage"]

    async def test_counts_per_day_only_when_agreed(self) -> None:
        user_id, headers = await self.signup("yes")
        _, refused = await self.signup("no", agrees=False)
        for _ in range(2):
            await self.send(headers, "CHAT_OPENED")
        await self.send(refused, "CHAT_OPENED")

        rows = await UsageCount.all().values("user_id", "step", "used_on", "use_count")
        assert rows == [{"user_id": user_id, "step": "CHAT_OPENED", "used_on": self.today, "use_count": 2}]

    async def test_turning_off_erases_and_stops(self) -> None:
        _, headers = await self.signup("off")
        _, other = await self.signup("other")
        await self.send(headers, "CHAT_OPENED")
        await self.send(other, "CHAT_OPENED")
        await self.consent(headers, False)
        await self.send(headers, "CHAT_OPENED")
        assert await UsageCount.all().count() == 1  # 다른 사람 것은 그대로

    async def test_rejects_unknown_and_server_only_steps(self) -> None:
        _, headers = await self.signup("reject")
        for step in ("혈압 140", "CHALLENGE_CREATED", "CHAT_ASKED", "SURVEY_COMPLETED"):
            await self.send(headers, step, status.HTTP_422_UNPROCESSABLE_CONTENT)
        await self.send({}, "CHAT_OPENED", status.HTTP_401_UNAUTHORIZED)
        assert not await UsageCount.exists()

    async def test_server_counts_created_challenge(self) -> None:
        user_id, headers = await self.signup("maker")
        body = {"title": "걷기", "times_per_week": 3, "mode": "SOLO"}
        response = await self.client.post("/api/v1/challenges", json=body, headers=headers)
        assert response.status_code == status.HTTP_201_CREATED, response.json()
        failed = await self.client.post("/api/v1/challenges", json={**body, "times_per_week": 99}, headers=headers)
        assert failed.status_code >= status.HTTP_400_BAD_REQUEST
        row = await UsageCount.get(user_id=user_id)
        assert (row.step, row.use_count) == (UsageStep.CHALLENGE_CREATED, 1)

    async def test_withdrawn_member_is_not_recorded(self) -> None:
        user_id, _ = await self.signup("gone")
        await User.filter(id=user_id).update(is_active=False)
        await UsageService().record(user_id, UsageStep.CHAT_ASKED)
        assert not await UsageCount.exists()

    async def test_summary_counts_members_of_last_seven_days(self) -> None:
        first, _ = await self.signup("first")
        second, _ = await self.signup("second")
        tester, _ = await self.signup("tester", domain="example.com")
        admin, _ = await self.signup("admin")
        await User.filter(id=admin).update(admin_role=AdminRole.ADMIN)
        tab, opened, picked, created = (
            UsageStep.CHALLENGE_TAB_OPENED,
            UsageStep.CHALLENGE_OPENED,
            UsageStep.CHALLENGE_HABIT_PICKED,
            UsageStep.CHALLENGE_CREATED,
        )
        for user_id, step, days_ago, use_count in (
            (first, tab, 0, 4),
            (first, opened, 0, 2),
            (first, opened, 6, 1),
            (second, created, 0, 1),  # 앞 단계 기록이 빠져도 연 사람, 고른 사람에 들어감
            (first, created, 7, 5),  # 7일 밖
            (tester, opened, 0, 9),
            (admin, opened, 0, 9),
        ):
            used_on = self.today - timedelta(days=days_ago)
            await UsageCount.create(user_id=user_id, step=step, used_on=used_on, use_count=use_count)

        usage = await self.summary()
        assert usage["since"] == (self.today - timedelta(days=6)).isoformat()
        assert usage["agreed_count"] == 2
        assert usage["steps"].keys() == set(UsageStep)
        assert usage["steps"][tab] == {"member_count": 2, "use_count": 4}
        assert usage["steps"][opened] == {"member_count": 2, "use_count": 3}
        assert usage["steps"][picked] == {"member_count": 1, "use_count": 0}
        assert usage["steps"][created] == {"member_count": 1, "use_count": 1}

    async def test_purge_keeps_ninety_days(self) -> None:
        user_id, _ = await self.signup("old")
        for days_ago in (KEEP_DAYS, KEEP_DAYS + 1):
            await UsageCount.create(
                user_id=user_id, step=UsageStep.CHAT_OPENED, used_on=self.today - timedelta(days=days_ago), use_count=1
            )
        assert await purge_old_usage(datetime.now(KST)) == 1
        assert (await UsageCount.get()).used_on == self.today - timedelta(days=KEEP_DAYS)
