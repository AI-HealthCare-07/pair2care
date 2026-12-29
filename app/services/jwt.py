from typing import Literal, overload

from fastapi import HTTPException

from app.core.jwt.exceptions import ExpiredTokenError, TokenError
from app.core.jwt.tokens import AccessToken, RefreshToken
from app.models.users import User
from app.repositories.user_repository import UserRepository

INVALID_TOKEN_DETAIL = "다시 로그인해 주세요."  # api.md 2-3과 같은 문구


class JwtService:
    access_token_class = AccessToken
    refresh_token_class = RefreshToken

    def create_access_token(self, user: User) -> AccessToken:
        return self.access_token_class.for_user(user)

    def create_refresh_token(self, user: User) -> RefreshToken:
        return self.refresh_token_class.for_user(user)

    @overload
    def verify_jwt(
        self,
        token: str,
        token_type: Literal["access"],
    ) -> AccessToken: ...

    @overload
    def verify_jwt(
        self,
        token: str,
        token_type: Literal["refresh"],
    ) -> RefreshToken: ...

    def verify_jwt(self, token: str, token_type: Literal["access", "refresh"]) -> AccessToken | RefreshToken:
        token_class: type[AccessToken | RefreshToken]
        if token_type == "access":
            token_class = self.access_token_class
        else:
            token_class = self.refresh_token_class

        try:
            verified = token_class(token=token)
            return verified
        except ExpiredTokenError as err:
            raise HTTPException(status_code=401, detail=f"{token_type} token has expired.") from err
        except TokenError as err:
            # 서명이 틀리거나(SECRET_KEY 교체 등) 깨진 토큰도 만료와 같은 401 → 프론트가 갱신 시도 후 로그인 화면으로
            # (400이면 프론트가 갱신을 안 해서 에러 문구만 뜨고 멈춤, 11/30 배포 서버 키 교체 때 발견)
            raise HTTPException(status_code=401, detail=INVALID_TOKEN_DETAIL) from err

    async def refresh_jwt(self, refresh_token: str) -> AccessToken:
        verified_rt = self.verify_jwt(token=refresh_token, token_type="refresh")
        # 토큰만 보면 막힌 계정도 계속 새로 받을 수 있어서 사용자를 조회함 (api.md 2-3)
        user = await UserRepository().get_user(verified_rt.payload["user_id"])
        if not user or not user.is_active or not verified_rt.is_issued_for(user):  # 비밀번호가 바뀌면 옛 토큰은 끊김
            raise HTTPException(status_code=401, detail=INVALID_TOKEN_DETAIL)
        return verified_rt.access_token

    def issue_jwt_pair(self, user: User) -> dict[str, AccessToken | RefreshToken]:
        rt = self.create_refresh_token(user)
        at = rt.access_token
        return {"access_token": at, "refresh_token": rt}
