import re
from datetime import date, datetime
from typing import Annotated

from dateutil.relativedelta import relativedelta
from pydantic import AfterValidator, EmailStr, Field

from app.core import config

SPECIAL_CHARS = r"!\"#$%&'()*+,\-./:;<=>?@\[\\\]^_`{|}~"  # string.punctuation과 같은 32자


PASSWORD_MAX_LENGTH = 128


def validate_ascii_email(email: str) -> str:
    # DB는 악센트를 무시하고 같은 글자로 봐서, 주소 하나가 Redis 횟수 키에서는 여러 개로 갈리지 않게 함
    if not email.isascii():
        raise ValueError("이메일에는 영문, 숫자, 기호만 쓸 수 있어요.")
    return email


# 이메일을 받는 요청은 모두 이 타입을 씀
Email = Annotated[EmailStr, Field(max_length=255), AfterValidator(validate_ascii_email)]


def validate_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("비밀번호는 8자 이상이어야 해요.")
    if len(password) > PASSWORD_MAX_LENGTH:
        raise ValueError(f"비밀번호는 {PASSWORD_MAX_LENGTH}자까지 쓸 수 있어요.")

    # 영문·숫자·키보드 기호 말고 다른 문자(공백·한글 등)는 안 됨
    if not re.fullmatch(f"[A-Za-z0-9{SPECIAL_CHARS}]+", password):
        raise ValueError("비밀번호에는 영문, 숫자, 특수문자만 쓸 수 있어요.")

    # 영문·숫자·특수문자가 각각 하나 이상 있어야 함
    if not re.search(r"[A-Za-z]", password):
        raise ValueError("영문, 숫자, 특수문자를 모두 넣어 주세요.")
    if not re.search(r"[0-9]", password):
        raise ValueError("영문, 숫자, 특수문자를 모두 넣어 주세요.")
    if not re.search(f"[{SPECIAL_CHARS}]", password):
        raise ValueError("영문, 숫자, 특수문자를 모두 넣어 주세요.")

    return password


def validate_birthday(birthday: date | str) -> date:
    if isinstance(birthday, str):
        try:
            birthday = date.fromisoformat(birthday)
        except ValueError as e:
            raise ValueError("올바르지 않은 날짜 형식입니다. format: YYYY-MM-DD") from e

    # 만 14세 생일 당일부터 가입 가능 (2/29생은 평년 3/1부터)
    is_over_14 = birthday <= datetime.now(tz=config.TIMEZONE).date() - relativedelta(years=14)
    if not is_over_14:
        raise ValueError("서비스 약관에 따라 만14세 미만은 회원가입이 불가합니다.")

    return birthday
