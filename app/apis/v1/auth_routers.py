from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Body, Cookie, Depends, HTTPException, status
from fastapi import Response as EmptyResponse
from fastapi.responses import JSONResponse as Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core import config
from app.core.config import Env
from app.core.jwt.tokens import AccessToken, RefreshToken
from app.core.logger import default_logger as logger
from app.dtos.auth import (
    LoginRequest,
    LoginResponse,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    SignUpRequest,
    SignUpResponse,
    TokenRefreshResponse,
)
from app.dtos.users import UserInfoResponse
from app.services.auth import AuthService
from app.services.jwt import JwtService
from app.services.password import REQUESTED_DETAIL, PasswordService
from app.services.push_subscriptions import PushSubscriptionService

auth_router = APIRouter(prefix="/auth", tags=["auth"])
optional_bearer = HTTPBearer(auto_error=False)  # 로그아웃은 토큰 없이도 204라 없어도 막지 않음


def set_refresh_cookie(resp: Response, tokens: dict[str, AccessToken | RefreshToken]) -> None:
    resp.set_cookie(
        key="refresh_token",
        value=str(tokens["refresh_token"]),
        httponly=True,
        secure=True if config.ENV == Env.PROD else False,
        domain=config.COOKIE_DOMAIN or None,
        max_age=config.REFRESH_TOKEN_EXPIRE_MINUTES * 60,
    )


@auth_router.post("/signup", response_model=SignUpResponse, status_code=status.HTTP_201_CREATED)
async def signup(
    request: SignUpRequest,
    auth_service: Annotated[AuthService, Depends(AuthService)],
) -> Response:
    user = await auth_service.signup(request)
    # 가입하면 바로 로그인 상태로 응답 → S-06 설문으로 이어짐 (api.md 2-1)
    tokens = await auth_service.login(user)
    content = SignUpResponse(
        access_token=str(tokens["access_token"]),
        user=UserInfoResponse.model_validate(user),
        has_health_profile=False,  # 막 가입했으니 설문 전
    ).model_dump(mode="json")
    resp = Response(content=content, status_code=status.HTTP_201_CREATED)
    set_refresh_cookie(resp, tokens)
    return resp


@auth_router.post("/login", response_model=LoginResponse, status_code=status.HTTP_200_OK)
async def login(
    request: LoginRequest,
    auth_service: Annotated[AuthService, Depends(AuthService)],
) -> Response:
    user = await auth_service.authenticate(request)
    tokens = await auth_service.login(user)
    content = LoginResponse(
        access_token=str(tokens["access_token"]),
        has_health_profile=await auth_service.has_health_profile(user),
    ).model_dump()
    resp = Response(content=content, status_code=status.HTTP_200_OK)
    set_refresh_cookie(resp, tokens)
    return resp


@auth_router.post("/password-reset", status_code=status.HTTP_202_ACCEPTED)
async def request_password_reset(
    request: PasswordResetRequest,
    background_tasks: BackgroundTasks,
    password_service: Annotated[PasswordService, Depends(PasswordService)],
) -> dict[str, str]:
    """2-7. 가입 여부와 상관없이 같은 답."""
    await password_service.request_reset(str(request.email), background_tasks)
    return {"detail": REQUESTED_DETAIL}


@auth_router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
async def confirm_password_reset(
    request: PasswordResetConfirmRequest,
    password_service: Annotated[PasswordService, Depends(PasswordService)],
) -> None:
    await password_service.confirm_reset(str(request.email), request.code, request.new_password)


REFRESH_FAILED_DETAIL = "다시 로그인해 주세요."


@auth_router.post("/token/refresh", response_model=TokenRefreshResponse, status_code=status.HTTP_200_OK)
async def token_refresh(
    jwt_service: Annotated[JwtService, Depends(JwtService)],
    refresh_token: Annotated[str | None, Cookie()] = None,
) -> Response:
    """2-3. 상태를 바꾸는 요청이라 POST. 쿠키가 없거나·만료·위조·막힌 계정이면 모두 401 → 프론트는 로그인 화면으로."""
    if not refresh_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=REFRESH_FAILED_DETAIL)
    try:
        access_token = await jwt_service.refresh_jwt(refresh_token)
    except HTTPException:
        # 만료("refresh token has expired.")·위조·막힌 계정 모두 같은 문구 "다시 로그인"으로 (api.md 2-3)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=REFRESH_FAILED_DETAIL) from None
    return Response(
        content=TokenRefreshResponse(access_token=str(access_token)).model_dump(), status_code=status.HTTP_200_OK
    )


@auth_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    jwt_service: Annotated[JwtService, Depends(JwtService)],
    push_service: Annotated[PushSubscriptionService, Depends(PushSubscriptionService)],
    credential: Annotated[HTTPAuthorizationCredentials | None, Depends(optional_bearer)] = None,
    push_endpoint: Annotated[str | None, Body(embed=True, max_length=512)] = None,
) -> EmptyResponse:
    # 로그인 없이 항상 204: access 토큰(30분)이 만료된 뒤에도 refresh 쿠키를 지울 수 있어야 함 (api.md 2-4)
    # access 토큰은 서버에서 막지 않음(블랙리스트 없음) → refresh 쿠키만 지움 (정할 것 23번)
    # 이 기기 푸시 구독은 토큰이 살아 있을 때만 그 사용자 것만 지움 (endpoint만 알면 남의 구독을 지울 수 있어서)
    if push_endpoint and credential:
        try:
            user_id = jwt_service.verify_jwt(token=credential.credentials, token_type="access").payload["user_id"]
        except HTTPException:
            user_id = None  # 만료된 토큰이면 구독은 두고 쿠키만 지움
        if user_id is not None:
            try:
                await push_service.unsubscribe(user_id, push_endpoint)
            except Exception:  # 구독 정리가 실패해도 refresh 쿠키는 꼭 지움 (#531 코드래빗)
                logger.exception("logout push unsubscribe failed user_id=%s", user_id)
    resp = EmptyResponse(status_code=status.HTTP_204_NO_CONTENT)
    # 지우려면 set_refresh_cookie와 domain·secure가 같아야 브라우저가 같은 쿠키로 봄
    resp.delete_cookie(
        key="refresh_token",
        httponly=True,
        secure=True if config.ENV == Env.PROD else False,
        domain=config.COOKIE_DOMAIN or None,
    )
    return resp
