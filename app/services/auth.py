from datetime import date

from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import HTTPException
from pydantic import EmailStr
from redis.asyncio import Redis
from starlette import status
from tortoise.exceptions import IntegrityError
from tortoise.transactions import in_transaction

from app.core import config
from app.core.exceptions import AppError, ErrorCode
from app.core.jwt.tokens import AccessToken, RefreshToken
from app.core.utils.security import hash_password, verify_password
from app.core.validators import validate_birthday
from app.dtos.auth import ConsentItem, LoginRequest, SignUpRequest
from app.models.drop_transactions import DropSource
from app.models.user_consents import REQUIRED_AGREEMENTS
from app.models.users import User
from app.repositories.drop_transaction_repository import DropTransactionRepository
from app.repositories.user_consent_repository import UserConsentRepository
from app.repositories.user_repository import UserRepository
from app.services.consents import VERSION_MISMATCH_DETAIL
from app.services.drop_reward_rules import SIGNUP_BONUS, SIGNUP_KEY
from app.services.jwt import JwtService

LOGIN_FAIL_KEY_PREFIX = "login_fail:"
LOGIN_FAIL_LIMIT = 5
LOGIN_LOCK_SECONDS = 10 * 60
LOGIN_LOCKED_DETAIL = "로그인을 5번 틀려서 10분 뒤에 다시 시도할 수 있어요."
UNDER_14_DETAIL = "만 14세 미만은 가입할 수 없어요."
TERMS_REQUIRED_DETAIL = "필수 약관에 모두 동의해 주세요."


def login_locked(seconds_left: int) -> HTTPException:
    """잠금 429. 남은 초를 Retry-After로 → 화면이 타이머를 보여 주고 버튼을 막음 (6주차 멘토링). 확인하는 사이 막 풀렸으면(ttl 음수) 1초."""
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=LOGIN_LOCKED_DETAIL,
        headers={"Retry-After": str(max(seconds_left, 1))},
    )


class AuthService:
    def __init__(self):
        self.user_repo = UserRepository()
        self.consent_repo = UserConsentRepository()
        self.drop_repo = DropTransactionRepository()
        self.jwt_service = JwtService()

    async def signup(self, data: SignUpRequest) -> User:
        # 입력만으로 판단하는 400 먼저 (만 14세 → 약관), 그다음 DB를 보는 409 (api.md 2-1)
        self.check_age(data.birthday)
        self.check_required_consents(data.consents)

        # 이메일 중복 체크
        await self.check_email_exists(data.email)

        # 회원 + 동의 기록을 한 트랜잭션으로 저장 (동의 없이 가입만 된 계정이 생기지 않게)
        # 같은 이메일로 동시에 가입하면 둘 다 위 중복 체크를 통과할 수 있음 → DB unique 위반을 409로
        # bcrypt는 한 번에 약 250ms 걸리는 동기 계산이라 별도 스레드에서 (이벤트 루프를 막으면 그동안 다른 요청이 전부 멈춤).
        # 트랜잭션을 열기 전에 해시해서 계산하는 동안 DB 연결을 잡고 있지 않게 함
        hashed_password = await run_in_threadpool(hash_password, data.password)
        async with in_transaction():
            try:
                user = await self.user_repo.create_user(
                    email=data.email,
                    hashed_password=hashed_password,  # 해시화된 비밀번호를 사용
                    nickname=data.nickname,
                    gender=data.gender,
                    birthday=data.birthday,
                )
            except IntegrityError:
                # users 저장의 유니크 위반만 이메일 중복. 아래 동의·원장 오류는 숨기지 않고 서버 오류로 (트랜잭션은 롤백)
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 가입된 이메일이에요.") from None
            await self.consent_repo.create_many(user_id=user.id, consents=data.consents)
            # 가입 축하 물방울 10개 (api.md 2-1·8-16). 같은 트랜잭션이라 가입이 실패하면 같이 안 생김.
            # 막 만든 사용자라 키 `signup`이 겹칠 일이 없음 (유니크는 워커 채우기·마이그레이션과의 중복을 막음)
            await self.drop_repo.add(
                user_id=user.id, source=DropSource.SIGNUP, amount=SIGNUP_BONUS, idempotency_key=SIGNUP_KEY
            )

        return user

    async def authenticate(self, data: LoginRequest) -> User:
        email = str(data.email)
        # 이메일별 실패 횟수 (api.md 2-2). 가입 안 된 이메일도 똑같이 세서 잠금으로 가입 여부를 알 수 없게
        fail_key = f"{LOGIN_FAIL_KEY_PREFIX}{email.lower()}"
        # 요청마다 새로 연결 (테스트·워커마다 이벤트 루프가 달라서 전역 커넥션 풀을 쓰지 않음)
        async with Redis(host=config.REDIS_HOST, port=config.REDIS_PORT) as redis:
            if int(await redis.get(fail_key) or 0) >= LOGIN_FAIL_LIMIT:
                raise login_locked(await redis.ttl(fail_key))

            user = await self.user_repo.get_user_by_email(email)
            # 비밀번호 검사(bcrypt)도 별도 스레드에서 (가입과 같은 이유)
            is_password_ok = user is not None and await run_in_threadpool(
                verify_password, data.password, user.hashed_password
            )
            # 이메일 없음·비밀번호 틀림·탈퇴 계정 모두 같은 401 (어느 쪽인지 알려 주면 가입 이메일이 드러남)
            if not user or not is_password_ok or not user.is_active:
                # incr과 expire를 한 번에 (사이에 끊기면 만료 없는 키가 남아 영구 잠금이 됨)
                async with redis.pipeline(transaction=True) as pipe:
                    pipe.incr(fail_key)
                    pipe.expire(fail_key, LOGIN_LOCK_SECONDS)
                    fails, _ = await pipe.execute()
                if fails >= LOGIN_FAIL_LIMIT:
                    raise login_locked(LOGIN_LOCK_SECONDS)
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=f"이메일 또는 비밀번호가 맞지 않아요. ({fails}/{LOGIN_FAIL_LIMIT}회)",
                )

            await redis.delete(fail_key)  # 성공하면 횟수 초기화
        return user

    async def has_health_profile(self, user: User) -> bool:
        return await self.user_repo.has_onboarding_profile(user.id)

    async def login(self, user: User) -> dict[str, AccessToken | RefreshToken]:
        await self.user_repo.update_last_login(user.id)
        return self.jwt_service.issue_jwt_pair(user)

    async def check_email_exists(self, email: str | EmailStr) -> None:
        if await self.user_repo.exists_by_email(email):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 가입된 이메일이에요.")

    @staticmethod
    def check_required_consents(consents: list[ConsentItem]) -> None:
        # 동의 빠짐은 보낸 값만 봐도 앎 422, 버전은 서버 현재 버전과 비교해야 앎 409 (api.md 1장, 2-1)
        agreed = {c.agreement for c in consents if c.is_agreed}
        if not REQUIRED_AGREEMENTS <= agreed:
            raise AppError(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                TERMS_REQUIRED_DETAIL,
                ErrorCode.SIGNUP_TERMS_REQUIRED,
                field="consents",
            )
        if any(c.version != config.TERMS_VERSION for c in consents):
            raise AppError(
                status.HTTP_409_CONFLICT, VERSION_MISMATCH_DETAIL, ErrorCode.TERMS_VERSION_MISMATCH, field="consents"
            )

    @staticmethod
    def check_age(birthday: date) -> None:
        try:
            validate_birthday(birthday)
        except ValueError:
            raise AppError(
                status.HTTP_422_UNPROCESSABLE_CONTENT, UNDER_14_DETAIL, ErrorCode.SIGNUP_UNDER_14, field="birthday"
            ) from None
