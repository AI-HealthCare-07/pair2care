"""짝꿍 초대 링크 (api.md 8-2 응답·8-5 PENDING 항목의 `invite_url`).

앞부분은 FRONTEND_BASE_URL 환경변수 (12/7 팀장 확정). 운영 주소는 코드에 넣지 않고 .env에서만 받음.
경로 `/invite/{code}`는 프론트 초대 화면 라우트(S-16)와 같음.
"""

from app.core import config
from app.core import default_logger as logger
from app.core.config import DEFAULT_FRONTEND_BASE_URL, Env


def invite_url(invite_code: str) -> str:
    """`{FRONTEND_BASE_URL}/invite/{code}`. 끝 `/`가 있어도 없어도 슬래시는 하나 (`token_urlsafe` 코드는 인코딩 불필요)."""
    return f"{frontend_base()}/invite/{invite_code}"


def email_invite_url(token: str) -> str:
    """이메일 초대 `{FRONTEND_BASE_URL}/invite#t={token}` (api.md 8-2). `#` 뒤라 서버 접근 로그·Referer에 안 남음."""
    return f"{frontend_base()}/invite#t={token}"


def frontend_base() -> str:
    if config.ENV != Env.LOCAL and config.FRONTEND_BASE_URL == DEFAULT_FRONTEND_BASE_URL:
        # 배포인데 .env에 값이 없으면 localhost 링크가 나감 → 요청은 막지 않고 경고만 (링크·코드는 남기지 않음)
        logger.warning("FRONTEND_BASE_URL이 기본값(localhost)이에요. 배포 .env에 프론트 주소를 넣어 주세요.")
    return config.FRONTEND_BASE_URL.rstrip("/")
