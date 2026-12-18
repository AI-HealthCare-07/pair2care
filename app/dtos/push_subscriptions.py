from pydantic import BaseModel, Field


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=1, max_length=255)
    auth: str = Field(min_length=1, max_length=100)


class PushSubscriptionRequest(BaseModel):
    """브라우저 `PushSubscription.toJSON()` 그대로 (api.md 12-5). expirationTime 같은 다른 필드는 버림."""

    endpoint: str = Field(min_length=1, max_length=512, pattern=r"^https://")
    keys: PushKeys


class PushUnsubscribeRequest(BaseModel):
    endpoint: str = Field(min_length=1, max_length=512)


class VapidPublicKeyResponse(BaseModel):
    public_key: str
