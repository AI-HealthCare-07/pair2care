"""기록을 쓰기 직전에 탈퇴한 계정인지 다시 확인 (api.md 14-6).

인증(get_request_user)을 통과한 뒤 계정 삭제가 끝나면, 기다리던 저장이 지운 계정에 기록을 다시 남길 수 있음.
users 행을 잠그면 삭제와 한 줄로 서므로, 잠근 뒤 읽은 값으로 판단함.
"""

from fastapi import HTTPException, status
from tortoise import BaseDBAsyncClient

from app.models.users import User


async def is_active_locked(user_id: int, conn: BaseDBAsyncClient) -> bool:
    user = await User.filter(id=user_id).using_db(conn).select_for_update().first()
    return user is not None and user.is_active


async def lock_active_user(user_id: int, conn: BaseDBAsyncClient) -> None:
    """탈퇴했거나 없으면 get_request_user와 같은 401."""
    if not await is_active_locked(user_id, conn):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authenticate Failed.")
