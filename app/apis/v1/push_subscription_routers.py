"""12-5 웹 푸시 구독. 권한 요청과 구독은 화면이 하고, 서버는 저장만."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, status
from fastapi import Response as EmptyResponse
from fastapi.responses import ORJSONResponse

from app.dependencies.security import get_request_user
from app.dtos.push_subscriptions import PushSubscriptionRequest, PushUnsubscribeRequest, VapidPublicKeyResponse
from app.models.users import User
from app.services.push_subscriptions import PushSubscriptionService

push_subscription_router = APIRouter(prefix="/push-subscriptions", tags=["push"])


@push_subscription_router.get("/vapid-public-key", response_model=VapidPublicKeyResponse)
async def get_vapid_public_key(
    service: Annotated[PushSubscriptionService, Depends(PushSubscriptionService)],
) -> VapidPublicKeyResponse:
    return VapidPublicKeyResponse(public_key=service.vapid_public_key())


@push_subscription_router.post("", status_code=status.HTTP_201_CREATED)
async def subscribe(
    data: PushSubscriptionRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[PushSubscriptionService, Depends(PushSubscriptionService)],
    user_agent: Annotated[str | None, Header()] = None,
) -> ORJSONResponse:
    is_created = await service.subscribe(user.id, data, user_agent)
    # 응답 본문은 명세에 없어서 비움. 새 구독 201, 같은 endpoint 갱신 200
    return ORJSONResponse(None, status_code=status.HTTP_201_CREATED if is_created else status.HTTP_200_OK)


@push_subscription_router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def unsubscribe(
    data: PushUnsubscribeRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[PushSubscriptionService, Depends(PushSubscriptionService)],
) -> EmptyResponse:
    await service.unsubscribe(user.id, data.endpoint)
    return EmptyResponse(status_code=status.HTTP_204_NO_CONTENT)
