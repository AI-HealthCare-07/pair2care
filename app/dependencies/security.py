from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.models.users import AdminRole, User
from app.repositories.user_repository import UserRepository
from app.services.admin_access import start_access
from app.services.jwt import JwtService

security = HTTPBearer()


async def get_request_user(credential: Annotated[HTTPAuthorizationCredentials, Depends(security)]) -> User:
    token = credential.credentials
    verified = JwtService().verify_jwt(token=token, token_type="access")
    user_id = verified.payload["user_id"]
    user = await UserRepository().get_user(user_id)
    # 막힌 계정(is_active=false)은 이미 로그인한 기기도 다음 요청부터 401 (api.md 2-8)
    # 비밀번호를 바꾸기 전에 받은 토큰도 401 (다른 기기 로그인 끊기, api.md 2-5)
    if not user or not user.is_active or not verified.is_issued_for(user):
        raise HTTPException(detail="Authenticate Failed.", status_code=status.HTTP_401_UNAUTHORIZED)
    return user


ADMIN_FORBIDDEN_DETAIL = "이 기능을 쓸 권한이 없어요."


def require_admin_role(*roles: AdminRole) -> Callable[[Request, User], Awaitable[User]]:
    """백오피스(api.md 14장) 역할 확인. roles에 없는 역할이거나 일반 회원(null)이면 403.

    역할은 요청마다 DB에서 다시 읽으므로(get_request_user) 회수하면 기존 로그인도 다음 요청부터 막힘.
    관리자 API는 모두 여기를 거쳐서 접속기록(14-13)도 여기서 남김. 403이 될 요청도 남김.
    """

    async def check(request: Request, user: Annotated[User, Depends(get_request_user)]) -> User:
        is_allowed = user.admin_role in roles
        await start_access(request, user.id, is_allowed=is_allowed)
        if not is_allowed:
            raise HTTPException(detail=ADMIN_FORBIDDEN_DETAIL, status_code=status.HTTP_403_FORBIDDEN)
        return user

    return check


# 사진, 회원처럼 개인 데이터를 보는 기능: 총괄과 운영 관리자만 (조회 관리자는 집계만)
get_operator = require_admin_role(AdminRole.SUPER_ADMIN, AdminRole.ADMIN)
# 계정 삭제처럼 되돌릴 수 없는 처리: 총괄만
get_super_admin = require_admin_role(AdminRole.SUPER_ADMIN)
# 개수 같은 집계: 세 역할 모두 (조회 관리자 포함)
get_any_admin = require_admin_role(AdminRole.SUPER_ADMIN, AdminRole.ADMIN, AdminRole.VIEWER)
