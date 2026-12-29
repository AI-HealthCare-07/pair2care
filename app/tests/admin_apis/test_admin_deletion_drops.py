"""14-6 계정 삭제 처리가 물방울 원장 전체를 지우는지 (api.md 2-8·14-6·8-16, 12/23 팀장 확정). 모든 데이터는 가상 값.

실제 처리 API(`POST /api/v1/admin/deletion-requests/{id}/process`)를 부름. users 행은 남는 방식이라 CASCADE가 돌지 않아
삭제 처리가 직접 지워야 함. 짝꿍 것은 남고, 지운 뒤 워커 정산·가입 보상 채우기가 다시 넣지 않음.
"""

from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.account_deletion_requests import AccountDeletionRequest
from app.models.challenge_checks import ChallengeCheck, RewardMode
from app.models.challenges import Challenge
from app.models.drop_transactions import DropSource, DropTransaction
from app.models.users import AdminRole, User
from app.services.account_deletion import DONE_MAIL_BODY, ERASED_MODELS
from app.services.deletion_email import deletion_html
from app.services.drop_settlement import backfill_signup_bonus, settle_challenge_rewards
from app.services.health_log_rules import KST
from app.tests.factories import make_signup_data

URL = "/api/v1/admin/deletion-requests"
DAY = date(2026, 12, 21)
SETTLE_AT = datetime(2026, 12, 23, 0, 10, tzinfo=KST)


class TestDeletionErasesDropLedger(TestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.mail = AsyncMock()
        for target, mock in (
            ("app.services.account_deletion.send_mail", self.mail),
            ("app.services.account_deletion.meal_storage.delete_user", MagicMock()),
        ):
            patcher = patch(target, mock)
            patcher.start()
            self.addCleanup(patcher.stop)

    async def signup(self, name: str, role: AdminRole | None = None) -> tuple[User, dict[str, str]]:
        email = f"{name}-drops-del@example.com"
        response = await self.client.post("/api/v1/auth/signup", json=make_signup_data(email))
        assert response.status_code == status.HTTP_201_CREATED
        if role is not None:
            await User.filter(email=email).update(admin_role=role)
        return await User.get(email=email), {"Authorization": f"Bearer {response.json()['access_token']}"}

    async def test_process_erases_signup_challenge_garden_and_game_rows(self) -> None:
        target, _ = await self.signup("target")
        buddy, _ = await self.signup("buddy")
        _, admin = await self.signup("boss", AdminRole.SUPER_ADMIN)
        challenge = await Challenge.create(created_by=target, title="가짜 걷기", times_per_week=3, starts_on=DAY)
        for user in (target, buddy):
            await ChallengeCheck.create(challenge=challenge, user=user, checked_on=DAY, reward_mode=RewardMode.PAIR)
        assert await settle_challenge_rewards(SETTLE_AT) == 2
        for user in (target, buddy):
            await DropTransaction.create(
                user=user, source=DropSource.GARDEN, amount=-3, idempotency_key="garden:fake-1"
            )
            await DropTransaction.create(user=user, source=DropSource.GAME, amount=-1, idempotency_key="game:fake-1")
        assert await DropTransaction.filter(user_id=target.id).count() == 4  # SIGNUP, CHALLENGE, GARDEN, GAME
        request = await AccountDeletionRequest.create(user=target)

        response = await self.client.post(f"{URL}/{request.id}/process", headers=admin)

        assert response.status_code == status.HTTP_200_OK, response.json()
        assert await DropTransaction.filter(user_id=target.id).count() == 0
        # 짝꿍의 원장은 그대로 (가입 10 + 챌린지 2 − 3 − 1)
        buddy_sources = sorted(r.source for r in await DropTransaction.filter(user_id=buddy.id))
        assert buddy_sources == sorted([DropSource.SIGNUP, DropSource.CHALLENGE, DropSource.GARDEN, DropSource.GAME])
        # 지운 뒤 다음 슬롯들에도 다시 생기지 않음 (비활성이라 가입 보상 채우기·정산 모두 건너뜀)
        assert await backfill_signup_bonus(SETTLE_AT + timedelta(minutes=10)) == 0
        assert await settle_challenge_rewards(SETTLE_AT + timedelta(days=1)) == 0
        assert await DropTransaction.filter(user_id=target.id).count() == 0
        # 완료 메일의 "지운 것"에 물방울 기록이 들어감
        self.mail.assert_awaited_once()
        mail_call = self.mail.await_args
        assert mail_call is not None
        assert "물방울 기록" in mail_call.args[2]

    def test_ledger_is_in_erased_models_and_mail_lists_it(self) -> None:
        assert DropTransaction in ERASED_MODELS
        erased_part = DONE_MAIL_BODY.split("남는 것")[0]
        assert "물방울 기록" in erased_part
        assert "물방울 기록" in deletion_html("2026년 12월 24일").split("남는 것")[0]
        assert "이용 기록" in deletion_html("2026년 12월 24일").split("남는 것")[0]
