"""2-9 계정 삭제 요청 : 요청을 저장하고 팀 메일로 알림만, 계정은 그대로."""

from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.core import config
from app.main import app
from app.models.account_deletion_requests import AccountDeletionRequest
from app.models.users import User
from app.services.mail import MailSendError
from app.tests.factories import make_signup_data

URL = "/api/v1/users/me/deletion-request"
SEND_MAIL = "app.services.account_deletion.send_mail"
EMAIL = "deletion@example.com"


class TestAccountDeletionRequestApi(TestCase):
    async def signup(self, client: AsyncClient) -> tuple[User, dict[str, str]]:
        response = await client.post("/api/v1/auth/signup", json=make_signup_data(EMAIL))
        assert response.status_code == status.HTTP_201_CREATED, response.json()
        return await User.get(email=EMAIL), {"Authorization": f"Bearer {response.json()['access_token']}"}

    async def test_saves_one_request_mails_team_once_and_keeps_account(self) -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            user, headers = await self.signup(client)
            with patch(SEND_MAIL, AsyncMock()) as mail, patch.object(config, "SMTP_USER", "team@example.com"):
                first = await client.post(URL, headers=headers)
                again = await client.post(URL, headers=headers)
        assert first.status_code == again.status_code == status.HTTP_204_NO_CONTENT
        assert await AccountDeletionRequest.filter(user_id=user.id).count() == 1
        mail.assert_awaited_once()
        to, subject, body = mail.await_args.args
        assert to == "team@example.com"
        assert str(user.id) in subject and str(user.id) in body
        assert EMAIL not in subject + body and user.nickname not in subject + body  # 개인정보는 안 적음
        await user.refresh_from_db()
        assert user.is_active and user.email == EMAIL

    async def test_request_is_kept_when_team_mail_fails(self) -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            user, headers = await self.signup(client)
            with patch(SEND_MAIL, AsyncMock(side_effect=MailSendError)):
                response = await client.post(URL, headers=headers)
        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert await AccountDeletionRequest.exists(user_id=user.id)

    async def test_login_required(self) -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(URL)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert not await AccountDeletionRequest.exists()
