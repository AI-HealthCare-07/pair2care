"""메일 발송 공통 모듈 (짝꿍 초대, 챌린지 초대, 관리자 초대가 같이 씀). 12/17 결정 : Gmail SMTP로 시작.

- 이 파일은 "한 통 보내기"만 함. 초대 토큰, 유효기간, 수락은 각 기능이 맡음 (짝꿍 초대는 지희님)
- SMTP_USER가 비어 있으면(로컬, 테스트) 실제로 보내지 않고 로그만 남김
- 일시 오류(연결 끊김, 4xx)는 지수 백오프로 최대 3번까지 시도. 인증 실패, 받는 주소 거절은 바로 실패
- 로그에 받는 주소 전체를 남기지 않음 (앞 두 글자와 도메인만). 제목도 안 남김 (초대 제목에 보낸 사람 닉네임이 들어감, #544)
- 발송부는 send_mail 하나 뒤에 숨김 : 나중에 SES로 바꿀 때 이 파일만 고침
"""

import asyncio
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from typing import Final

from starlette.concurrency import run_in_threadpool

from app.core import config, default_logger

MAX_ATTEMPTS: Final = 3
BACKOFF_SECONDS: Final = 1.0  # 1초, 2초 쉬고 다시
SMTP_TIMEOUT_SECONDS: Final = 10


class MailSendError(Exception):
    """보내지 못함. 부르는 쪽은 사용자에게 "메일을 보내지 못했어요"로 알리고 링크 복사 같은 다른 길을 남길 것."""


def mask_email(address: str) -> str:
    """ab***@gmail.com 처럼 앞 두 글자와 도메인만."""
    local, _, domain = address.partition("@")
    return f"{local[:2]}***@{domain}" if domain else "***"


def build_message(to: str, subject: str, body: str, html: str | None = None) -> EmailMessage:
    message = EmailMessage()
    message["From"] = formataddr((config.MAIL_FROM_NAME, config.SMTP_USER))
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)  # html을 못 보는 메일 앱용 글자 본문은 늘 넣음
    if html is not None:
        message.add_alternative(html, subtype="html")
    return message


def is_retryable(error: Exception) -> bool:
    """연결 문제와 4xx(잠시 뒤 다시)는 다시 시도. 인증 실패(535), 주소 거절(5xx), 인증서 검증 실패는 다시 해도 같음 (SSL 연결 끊김은 다시)."""
    if isinstance(
        error, smtplib.SMTPRecipientsRefused | smtplib.SMTPAuthenticationError | ssl.SSLCertVerificationError
    ):
        return False
    if isinstance(error, smtplib.SMTPResponseException):
        return 400 <= error.smtp_code < 500
    return isinstance(error, smtplib.SMTPServerDisconnected | smtplib.SMTPConnectError | OSError)


def _send_once(message: EmailMessage) -> None:
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=SMTP_TIMEOUT_SECONDS) as smtp:
        smtp.starttls(context=ssl.create_default_context())  # 서버 인증서 검증 (#487 지희 리뷰, 기본값은 검증 안 함)
        smtp.login(config.SMTP_USER, config.SMTP_PASSWORD.get_secret_value())
        smtp.send_message(message)


async def send_mail(to: str, subject: str, body: str, html: str | None = None) -> None:
    """메일 한 통. 못 보내면 MailSendError."""
    masked = mask_email(to)
    if not config.SMTP_USER:
        default_logger.info("메일 발송 꺼짐 (SMTP_USER 없음), 보낸 척만 함 : to=%s", masked)
        return
    message = build_message(to, subject, body, html)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            await run_in_threadpool(_send_once, message)
        except Exception as error:
            if not is_retryable(error) or attempt == MAX_ATTEMPTS:
                default_logger.warning("메일 발송 실패 : to=%s %d번째 %s", masked, attempt, type(error).__name__)
                raise MailSendError from error
            await asyncio.sleep(BACKOFF_SECONDS * 2 ** (attempt - 1))
        else:
            default_logger.info("메일 보냄 : to=%s", masked)
            return
