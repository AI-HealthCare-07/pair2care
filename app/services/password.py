"""비밀번호 변경(api.md 2-5)과 찾기(2-7).

찾기는 메일로 보낸 6자리 번호로 확인함. 번호는 표 없이 Redis에 10분만 둠 (11/19 결정).
가입하지 않은 이메일도 번호를 만들어 두고 메일만 안 보냄 : 번호를 틀렸을 때의 답(403, 429)까지 같아야 가입 여부가 안 드러남.
"""

import secrets
from typing import Final

from fastapi import BackgroundTasks, HTTPException, status
from fastapi.concurrency import run_in_threadpool

from app.core import default_logger
from app.core.utils.security import hash_password, verify_password
from app.models.users import User
from app.repositories.user_repository import UserRepository
from app.services.auth import LOGIN_FAIL_KEY_PREFIX, LOGIN_FAIL_LIMIT, LOGIN_LOCK_SECONDS
from app.services.events import redis_client
from app.services.mail import send_mail
from app.services.password_email import password_html

KEY_PREFIX: Final = "password_reset:"  # password_reset:code|tries|wait|daily:<이메일>
CODE_TTL_SECONDS: Final = 10 * 60
RESEND_WAIT_SECONDS: Final = 60
TRY_LIMIT: Final = 5
# 번호를 계속 새로 받아 가며 맞혀 보는 것과, 메일을 쏟아붓는 것(팀 Gmail 하루 발송 한도)을 막음
DAILY_LIMIT: Final = 10
DAILY_SECONDS: Final = 24 * 60 * 60

REQUESTED_DETAIL: Final = "가입된 이메일이면 인증번호를 보냈어요."
WAIT_DETAIL: Final = "잠시 후 다시 시도해 주세요."
EXPIRED_DETAIL: Final = "인증번호가 만료됐어요. 다시 요청해 주세요."
WRONG_CODE_DETAIL: Final = "인증번호가 맞지 않아요."
TOO_MANY_DETAIL: Final = "인증번호를 다시 요청해 주세요."
WRONG_CURRENT_DETAIL: Final = "현재 비밀번호가 맞지 않아요."
CHANGE_LOCKED_DETAIL: Final = "현재 비밀번호를 5번 틀려서 10분 뒤에 다시 시도할 수 있어요."

MAIL_SUBJECT: Final = "[Pair n Care] 인증번호 {code}"
MAIL_BODY: Final = (
    "비밀번호를 다시 정하려면 아래 인증번호를 앱에 입력해 주세요.\n\n"
    "인증번호 : {code}\n\n"
    "번호는 10분 동안 쓸 수 있어요. 요청한 적이 없다면 이 메일은 무시해 주세요. 비밀번호는 바뀌지 않아요."
)


def _key(kind: str, email: str) -> str:
    return f"{KEY_PREFIX}{kind}:{email.lower()}"


async def send_code_mail(to: str, code: str) -> None:
    """응답 뒤 BackgroundTasks로 보냄. 실패해도 사용자에게 알리지 않음 (가입 여부 비노출). 1분 뒤 다시 요청할 수 있음."""
    try:
        await send_mail(to, MAIL_SUBJECT.format(code=code), MAIL_BODY.format(code=code), html=password_html(code))
    except Exception as error:  # noqa: BLE001 - 응답은 이미 나갔음 (짝꿍 초대 메일과 같음)
        default_logger.warning("인증번호 메일 실패 : %s", type(error).__name__)


class PasswordService:
    def __init__(self) -> None:
        self._users = UserRepository()

    async def change(self, user: User, current_password: str, new_password: str) -> None:
        """토큰을 가진 사람이 현재 비밀번호를 계속 대입하지 못하게 5번 틀리면 10분 잠금 (2-2와 같은 규칙, 횟수는 로그인과 따로)."""
        key = _key("change", user.email)
        async with redis_client() as redis:
            # 잠겼으면 세지 않음 : 다시 누를 때마다 10분이 새로 시작되지 않게 (로그인과 같음, #569 현지 리뷰)
            if int(await redis.get(key) or 0) >= LOGIN_FAIL_LIMIT:
                raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, CHANGE_LOCKED_DETAIL)
            # 비교하기 전에 먼저 셈 (confirm_reset과 같은 이유)
            async with redis.pipeline(transaction=True) as pipe:
                pipe.incr(key)
                pipe.expire(key, LOGIN_LOCK_SECONDS)
                tries, _ = await pipe.execute()
            is_right = tries <= LOGIN_FAIL_LIMIT and await run_in_threadpool(
                verify_password, current_password, user.hashed_password
            )
            if not is_right:
                if tries < LOGIN_FAIL_LIMIT:
                    raise HTTPException(status.HTTP_403_FORBIDDEN, WRONG_CURRENT_DETAIL)
                raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, CHANGE_LOCKED_DETAIL)
            await redis.delete(key)
        await self._save(user, new_password)

    async def request_reset(self, email: str, background_tasks: BackgroundTasks) -> None:
        """번호를 만들고 가입된 이메일에만 메일. 1분에 한 번, 하루 10번을 넘으면 429."""
        async with redis_client() as redis:
            if not await redis.set(_key("wait", email), 1, ex=RESEND_WAIT_SECONDS, nx=True):
                raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, WAIT_DETAIL)
            async with redis.pipeline(transaction=True) as pipe:
                pipe.incr(_key("daily", email))
                pipe.expire(_key("daily", email), DAILY_SECONDS, nx=True)  # 첫 요청부터 24시간 (누를 때마다 늘지 않게)
                count, _ = await pipe.execute()
            if count > DAILY_LIMIT:
                raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, WAIT_DETAIL)

            code = f"{secrets.randbelow(1_000_000):06d}"
            async with redis.pipeline(transaction=True) as pipe:
                pipe.set(_key("code", email), code, ex=CODE_TTL_SECONDS)  # 이전 번호는 덮여서 못 씀
                pipe.delete(_key("tries", email))
                await pipe.execute()
        user = await self._users.get_user_by_email(email)
        if user is not None and user.is_active:
            background_tasks.add_task(send_code_mail, user.email, code)

    async def confirm_reset(self, email: str, code: str, new_password: str) -> None:
        async with redis_client() as redis:
            saved = await redis.get(_key("code", email))
            if saved is None:
                raise HTTPException(status.HTTP_410_GONE, EXPIRED_DETAIL)
            # 비교하기 전에 먼저 셈 : 여러 요청을 동시에 보내도 5번을 넘겨 맞혀 볼 수 없게
            async with redis.pipeline(transaction=True) as pipe:
                pipe.incr(_key("tries", email))
                pipe.expire(_key("tries", email), CODE_TTL_SECONDS)
                tries, _ = await pipe.execute()
            is_right = tries <= TRY_LIMIT and secrets.compare_digest(saved.encode(), code.encode())
            if not is_right:
                if tries < TRY_LIMIT:
                    raise HTTPException(status.HTTP_403_FORBIDDEN, WRONG_CODE_DETAIL)
                await redis.delete(_key("code", email))
                raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, TOO_MANY_DETAIL)
            # 1회용 : 같은 번호로 동시에 와도 지운 쪽 하나만 통과
            is_first = await redis.delete(_key("code", email)) == 1
            user = await self._users.get_user_by_email(email)
            if not is_first or user is None or not user.is_active:
                raise HTTPException(status.HTTP_410_GONE, EXPIRED_DETAIL)
            await self._save(user, new_password)
            # 로그인을 5번 틀려 잠긴 채로 찾기를 온 사람이 바로 로그인할 수 있게
            await redis.delete(f"{LOGIN_FAIL_KEY_PREFIX}{email.lower()}", _key("change", email))

    async def _save(self, user: User, new_password: str) -> None:
        # bcrypt는 느린 동기 계산이라 별도 스레드에서 (가입과 같은 이유)
        hashed = await run_in_threadpool(hash_password, new_password)
        await self._users.update_instance(user, {"hashed_password": hashed})
