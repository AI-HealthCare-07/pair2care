"""2-1 회원가입 때 물방울 10개(SIGNUP)를 같은 트랜잭션에서 한 번 넣음 (api.md 2-1·8-15, REQ-CHAL-005).

가입이 실패하면 원장 행도 생기지 않고, 원장 저장이 실패하면 가입도 되지 않음. 모든 데이터는 가상 값.
"""

from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase
from tortoise.exceptions import IntegrityError
from tortoise.functions import Sum

from app.main import app
from app.models.drop_transactions import DropSource, DropTransaction
from app.models.user_consents import UserConsent
from app.models.users import User
from app.repositories.drop_transaction_repository import DropTransactionRepository
from app.tests.factories import make_consents, make_signup_data

SIGNUP_URL = "/api/v1/auth/signup"


async def post_signup(data: dict) -> int:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(SIGNUP_URL, json=data)
    return response.status_code


class TestSignupDropBonus(TestCase):
    async def test_signup_adds_one_signup_row_of_ten(self) -> None:
        assert await post_signup(make_signup_data("bonus@example.com")) == status.HTTP_201_CREATED

        user = await User.get(email="bonus@example.com")
        rows = await DropTransaction.filter(user_id=user.id)
        assert len(rows) == 1
        row = rows[0]
        assert (row.source, row.amount, row.idempotency_key) == (DropSource.SIGNUP, 10, "signup")
        assert (row.challenge_id, row.reward_date, row.reward_mode) == (None, None, None)
        total = await DropTransaction.filter(user_id=user.id).annotate(t=Sum("amount")).first().values("t")
        assert total == {"t": 10}

    async def test_duplicate_email_does_not_add_second_row(self) -> None:
        assert await post_signup(make_signup_data("bonus-dup@example.com")) == status.HTTP_201_CREATED

        assert await post_signup(make_signup_data("bonus-dup@example.com")) == status.HTTP_409_CONFLICT

        assert await DropTransaction.all().count() == 1

    async def test_rejected_signup_adds_no_row(self) -> None:
        """만 14세 미만·필수 약관 빠짐(422), 옛 약관 버전(409)은 저장 전에 끝나 원장 행도 없음."""
        no_terms = make_consents()
        no_terms[0]["is_agreed"] = False

        assert await post_signup(make_signup_data("bonus-kid@example.com", birthday="2020-01-01")) == 422
        assert await post_signup(make_signup_data("bonus-noterms@example.com", consents=no_terms)) == 422
        assert (
            await post_signup(make_signup_data("bonus-old@example.com", consents=make_consents(version="v0.9"))) == 409
        )

        assert await DropTransaction.all().count() == 0
        assert await User.all().count() == 0

    async def test_ledger_failure_rolls_back_signup(self) -> None:
        """원장 저장이 실패하면 회원·동의도 남지 않음 (물방울 없는 계정이 생기지 않게)."""
        failing = AsyncMock(side_effect=RuntimeError("가짜 원장 오류"))
        with patch.object(DropTransactionRepository, "add", failing), self.assertRaises(RuntimeError):
            await post_signup(make_signup_data("bonus-fail@example.com"))

        failing.assert_awaited_once()
        assert not await User.filter(email="bonus-fail@example.com").exists()
        assert await UserConsent.all().count() == 0
        assert await DropTransaction.all().count() == 0

    async def test_ledger_integrity_error_is_not_reported_as_duplicate_email(self) -> None:
        """원장 유니크 오류는 이메일 중복(409)이 아님 → 숨기지 않고 서버 오류(500)로 올라가고 가입은 롤백."""
        failing = AsyncMock(side_effect=IntegrityError("가짜 원장 유니크 오류"))
        with patch.object(DropTransactionRepository, "add", failing), self.assertRaises(IntegrityError):
            await post_signup(make_signup_data("bonus-unique@example.com"))

        assert not await User.filter(email="bonus-unique@example.com").exists()
        assert await UserConsent.all().count() == 0
