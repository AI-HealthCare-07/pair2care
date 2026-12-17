from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.models.users import User
from app.repositories.user_repository import UserRepository
from app.services.jwt import JwtService

security = HTTPBearer()


async def get_request_user(credential: Annotated[HTTPAuthorizationCredentials, Depends(security)]) -> User:
    token = credential.credentials
    verified = JwtService().verify_jwt(token=token, token_type="access")
    user_id = verified.payload["user_id"]
    user = await UserRepository().get_user(user_id)
    # 막힌 계정(is_active=false)은 이미 로그인한 기기도 다음 요청부터 401 (api.md 2-8)
    if not user or not user.is_active:
        raise HTTPException(detail="Authenticate Failed.", status_code=status.HTTP_401_UNAUTHORIZED)
    return user


async def get_admin_user(user: Annotated[User, Depends(get_request_user)]) -> User:
    """백오피스(api.md 14장)는 users.is_admin인 계정만. 관리자는 DB에서만 켬 (지정 화면 없음)."""
    if not user.is_admin:
        raise HTTPException(detail="관리자만 쓸 수 있어요.", status_code=status.HTTP_403_FORBIDDEN)
    return user
