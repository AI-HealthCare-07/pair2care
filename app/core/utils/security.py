from passlib.context import CryptContext
from passlib.exc import PasswordValueError

pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto",
)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return pwd_context.verify(plain_password, hashed_password)
    except PasswordValueError:  # 너무 길거나(4,096자) 빈 문자(NUL)가 든 값. 500이 아니라 틀린 비밀번호로 봄
        return False
