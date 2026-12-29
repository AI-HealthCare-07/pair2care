from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, status
from fastapi.responses import ORJSONResponse as Response

from app.apis.v1.auth_routers import set_refresh_cookie
from app.dependencies.security import get_request_user
from app.dtos.auth import ConsentItem, PasswordChangeRequest, TokenRefreshResponse
from app.dtos.consents import ConsentListResponse, ConsentStatus
from app.dtos.users import UserInfoResponse, UserUpdateRequest
from app.models.users import User
from app.services.account_deletion import AccountDeletionService
from app.services.consents import ConsentService
from app.services.jwt import JwtService
from app.services.password import PasswordService
from app.services.users import UserManageService

user_router = APIRouter(prefix="/users", tags=["users"])


@user_router.get("/me", response_model=UserInfoResponse, status_code=status.HTTP_200_OK)
async def user_me_info(
    user: Annotated[User, Depends(get_request_user)],
    user_manage_service: Annotated[UserManageService, Depends(UserManageService)],
) -> Response:
    return Response(await user_manage_service.get_me(user), status_code=status.HTTP_200_OK)


@user_router.patch("/me", response_model=UserInfoResponse, status_code=status.HTTP_200_OK)
async def update_user_me_info(
    update_data: UserUpdateRequest,
    user: Annotated[User, Depends(get_request_user)],
    user_manage_service: Annotated[UserManageService, Depends(UserManageService)],
) -> Response:
    updated_user = await user_manage_service.update_user(user=user, data=update_data)
    return Response(await user_manage_service.get_me(updated_user), status_code=status.HTTP_200_OK)


@user_router.patch("/me/password", response_model=TokenRefreshResponse, status_code=status.HTTP_200_OK)
async def change_my_password(
    request: PasswordChangeRequest,
    user: Annotated[User, Depends(get_request_user)],
    password_service: Annotated[PasswordService, Depends(PasswordService)],
    jwt_service: Annotated[JwtService, Depends(JwtService)],
) -> Response:
    await password_service.change(user, request.current_password, request.new_password)
    # 옛 토큰은 이 기기 것까지 모두 끊기므로 새로 줌 → 바꾼 기기만 로그인 유지
    tokens = jwt_service.issue_jwt_pair(user)
    resp = Response(TokenRefreshResponse(access_token=str(tokens["access_token"])).model_dump())
    set_refresh_cookie(resp, tokens)
    return resp


@user_router.get("/me/consents", response_model=ConsentListResponse, status_code=status.HTTP_200_OK)
async def get_my_consents(
    user: Annotated[User, Depends(get_request_user)],
    consent_service: Annotated[ConsentService, Depends(ConsentService)],
) -> ConsentListResponse:
    return await consent_service.get_consents(user.id)


@user_router.post("/me/consents", response_model=ConsentStatus, status_code=status.HTTP_201_CREATED)
async def save_my_consent(
    consent: ConsentItem,
    user: Annotated[User, Depends(get_request_user)],
    consent_service: Annotated[ConsentService, Depends(ConsentService)],
) -> ConsentStatus:
    return await consent_service.save_consent(user.id, consent)


@user_router.post("/me/deletion-request", status_code=status.HTTP_204_NO_CONTENT)
async def request_my_account_deletion(
    user: Annotated[User, Depends(get_request_user)],
    background_tasks: BackgroundTasks,
    deletion_service: Annotated[AccountDeletionService, Depends(AccountDeletionService)],
) -> None:
    await deletion_service.request(user.id, background_tasks)
