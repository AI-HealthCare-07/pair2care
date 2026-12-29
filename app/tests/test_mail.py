"""app/services/mail.py : 보낸 척 모드, 다시 시도, 바로 실패, 로그에 주소 가림."""

import smtplib
import ssl
from email.message import EmailMessage
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import SecretStr

from app.core import config
from app.services import mail
from app.services.mail import MailSendError, build_message, is_retryable, mask_email, send_mail

TO = "partner@gmail.com"


@pytest.fixture
def smtp_on():
    with (
        patch.object(config, "SMTP_USER", "pairncare@gmail.com"),
        patch.object(config, "SMTP_PASSWORD", SecretStr("app-password")),
        patch.object(mail.asyncio, "sleep", AsyncMock()) as sleep,
    ):
        yield sleep


def test_mask_email() -> None:
    assert mask_email("partner@gmail.com") == "pa***@gmail.com"
    assert mask_email("a@b.com") == "a***@b.com"
    assert mask_email("no-at-sign") == "***"


def test_build_message_has_text_and_html() -> None:
    with patch.object(config, "SMTP_USER", "pairncare@gmail.com"):
        message = build_message(TO, "짝꿍 초대", "글자 본문", "<p>html 본문</p>")
    assert message["From"] == "Pair n Care <pairncare@gmail.com>"
    assert message["To"] == TO
    assert [part.get_content_type() for part in message.iter_parts()] == ["text/plain", "text/html"]


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (smtplib.SMTPServerDisconnected(), True),
        (smtplib.SMTPResponseException(421, b"try later"), True),
        (TimeoutError(), True),
        (smtplib.SMTPAuthenticationError(535, b"bad password"), False),
        (smtplib.SMTPRecipientsRefused({TO: (550, b"no user")}), False),
        (smtplib.SMTPResponseException(550, b"rejected"), False),
        (ssl.SSLCertVerificationError("certificate verify failed"), False),  # OSError 하위지만 다시 해도 같음
        (ssl.SSLEOFError("EOF occurred"), True),  # 연결이 잠깐 끊긴 것은 다시 (#491 현영 리뷰)
        (ValueError(), False),
    ],
)
def test_is_retryable(error: Exception, expected: bool) -> None:
    assert is_retryable(error) is expected


async def test_without_smtp_user_logs_only_and_hides_address() -> None:
    with (
        patch.object(config, "SMTP_USER", ""),
        patch.object(mail, "_send_once") as send_once,
        patch.object(mail.default_logger, "info") as log,
    ):
        await send_mail(TO, "짝꿍 초대", "본문")
    send_once.assert_not_called()
    assert TO not in str(log.call_args)
    assert "pa***@gmail.com" in str(log.call_args)
    assert "짝꿍 초대" not in str(log.call_args)  # 제목에 보낸 사람 닉네임이 들어가서 안 남김 (#544)


async def test_sends_once_when_ok(smtp_on: AsyncMock) -> None:
    with patch.object(mail, "_send_once") as send_once, patch.object(mail.default_logger, "info") as log:
        await send_mail(TO, "짝꿍 초대", "본문")
    send_once.assert_called_once()
    assert "짝꿍 초대" not in str(log.call_args)
    sent: EmailMessage = send_once.call_args.args[0]
    assert sent["Subject"] == "짝꿍 초대"
    smtp_on.assert_not_called()


async def test_retries_temporary_error_then_succeeds(smtp_on: AsyncMock) -> None:
    errors = [smtplib.SMTPServerDisconnected(), smtplib.SMTPResponseException(421, b"later"), None]
    with patch.object(mail, "_send_once", side_effect=errors) as send_once:
        await send_mail(TO, "짝꿍 초대", "본문")
    assert send_once.call_count == 3
    assert [c.args[0] for c in smtp_on.call_args_list] == [1.0, 2.0]  # 지수 백오프


async def test_gives_up_after_three_attempts(smtp_on: AsyncMock) -> None:
    with (
        patch.object(mail, "_send_once", side_effect=smtplib.SMTPServerDisconnected()) as send_once,
        pytest.raises(MailSendError),
    ):
        await send_mail(TO, "짝꿍 초대", "본문")
    assert send_once.call_count == mail.MAX_ATTEMPTS


async def test_auth_error_fails_without_retry_and_hides_secrets(smtp_on: AsyncMock) -> None:
    with (
        patch.object(mail, "_send_once", side_effect=smtplib.SMTPAuthenticationError(535, b"bad")) as send_once,
        patch.object(mail.default_logger, "warning") as log,
        pytest.raises(MailSendError),
    ):
        await send_mail(TO, "짝꿍 초대", "본문")
    assert send_once.call_count == 1
    logged = str(log.call_args)
    assert TO not in logged and "app-password" not in logged


def test_send_once_uses_starttls_and_login() -> None:
    smtp = MagicMock()
    with (
        patch.object(config, "SMTP_USER", "pairncare@gmail.com"),
        patch.object(config, "SMTP_PASSWORD", SecretStr("app-password")),
        patch.object(mail.smtplib, "SMTP", return_value=smtp) as smtp_class,
    ):
        mail._send_once(build_message(TO, "제목", "본문"))
    session = smtp.__enter__.return_value
    smtp_class.assert_called_once_with(config.SMTP_HOST, config.SMTP_PORT, timeout=mail.SMTP_TIMEOUT_SECONDS)
    context = session.starttls.call_args.kwargs["context"]  # 인증서 검증하는 context를 넘김 (#487 지희 리뷰)
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname is True
    session.login.assert_called_once_with("pairncare@gmail.com", "app-password")
    session.send_message.assert_called_once()
