from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator

# 브라우저 푸시 서비스 주소만 받음. 아무 https 주소나 받으면 서버가 사용자가 정한 곳으로 요청을 보냄 (SSRF, #531 코드래빗)
# 크롬, 엣지(FCM), 파이어폭스, 사파리, 옛 엣지(WNS)
PUSH_HOST_SUFFIXES = (
    "fcm.googleapis.com",
    "push.services.mozilla.com",
    "push.apple.com",
    "notify.windows.com",
)


def is_push_endpoint(endpoint: str) -> bool:
    """https이고 알려진 푸시 서비스 도메인(또는 그 하위)이면 True."""
    try:
        parts = urlsplit(endpoint)
        port = parts.port
    except ValueError:  # 포트가 숫자가 아님
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or port not in (None, 443) or parts.username or parts.password:
        return False
    return any(host == suffix or host.endswith("." + suffix) for suffix in PUSH_HOST_SUFFIXES)


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=1, max_length=255)
    auth: str = Field(min_length=1, max_length=100)


class PushSubscriptionRequest(BaseModel):
    """브라우저 `PushSubscription.toJSON()` 그대로 (api.md 12-5). expirationTime 같은 다른 필드는 버림."""

    endpoint: str = Field(min_length=1, max_length=512, pattern=r"^https://")
    keys: PushKeys

    @field_validator("endpoint")
    @classmethod
    def check_push_service(cls, endpoint: str) -> str:
        if not is_push_endpoint(endpoint):
            raise ValueError("지원하는 브라우저 푸시 주소가 아니에요.")
        return endpoint


class PushUnsubscribeRequest(BaseModel):
    endpoint: str = Field(min_length=1, max_length=512)


class VapidPublicKeyResponse(BaseModel):
    public_key: str
