import os
import uuid
import zoneinfo
from dataclasses import field
from enum import StrEnum
from pathlib import Path
from typing import Self
from urllib.parse import urlsplit

from pydantic import HttpUrl, TypeAdapter, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Env(StrEnum):
    LOCAL = "local"
    DEV = "dev"
    PROD = "prod"


MIN_SECRET_KEY_LENGTH = 32
DEFAULT_FRONTEND_BASE_URL = "http://localhost:5173/"  # 로컬 Vite 주소 (배포 주소는 .env에서만)
HTTP_URL = TypeAdapter(HttpUrl)  # 주소 형식 검사만 씀 (값은 사용자가 넣은 문자열 그대로 보관)
FRONTEND_BASE_URL_SCHEMES = ("http", "https")  # 지금 배포는 HTTP라 HTTPS만 강제하지 않음
# 입력값은 문구에 넣지 않음 (인증정보가 섞여 있을 수 있음)
FRONTEND_BASE_URL_ERROR = (
    "FRONTEND_BASE_URL은 http(s)://호스트[:포트][/경로] 형식이어야 해요 (아이디·비밀번호, ?쿼리, #조각 없이)."
)


def is_frontend_base_url(base_url: str) -> bool:
    """초대 링크 앞부분으로 쓸 수 있는 주소인지. 경로는 막지 않음 ({값}/invite/{코드}).

    - pydantic HttpUrl: 호스트·IP·퍼센트 인코딩·제어문자 (기존 의존성)
    - 직접 막음: HttpUrl이 고쳐서 통과시키거나 그대로 받는 것 — 공백·제어문자, 역슬래시(`/`로 바뀜),
      ?쿼리·#조각, 아이디·비밀번호, 빈 포트·0 포트
    """
    if any(char.isspace() or not char.isprintable() for char in base_url):
        return False
    if any(mark in base_url for mark in ("\\", "?", "#")):
        return False
    try:
        HTTP_URL.validate_python(base_url)
        parts = urlsplit(base_url)  # 닫히지 않은 [IPv6 등은 ValueError
        port = parts.port  # 숫자가 아니거나 범위 밖이면 ValueError
    except ValueError:  # pydantic ValidationError도 ValueError
        return False
    if parts.scheme not in FRONTEND_BASE_URL_SCHEMES or not parts.hostname or "@" in parts.netloc:
        return False
    return port != 0 and not parts.netloc.endswith(":")


class Config(BaseSettings):
    # hide_input_in_errors: 설정 오류 문구에 입력값(비밀번호·키·URL 속 인증정보)을 찍지 않음
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="allow", hide_input_in_errors=True
    )

    ENV: Env = Env.LOCAL
    SECRET_KEY: str = f"default-secret-key{uuid.uuid4().hex}"
    TIMEZONE: zoneinfo.ZoneInfo = field(default_factory=lambda: zoneinfo.ZoneInfo("Asia/Seoul"))
    TEMPLATE_DIR: str = os.path.join(Path(__file__).resolve().parent.parent, "templates")

    DB_HOST: str = "localhost"
    DB_PORT: int = 3306
    DB_USER: str = "root"
    DB_PASSWORD: str = "pw1234"
    DB_NAME: str = "ai_health"
    DB_CONNECT_TIMEOUT: int = 5
    DB_CONNECTION_POOL_MAXSIZE: int = 10

    REDIS_HOST: str = "localhost"  # compose 컨테이너 안에서는 environment로 redis를 넣어줌
    REDIS_PORT: int = 6379

    COOKIE_DOMAIN: str = "localhost"
    # 짝꿍 초대 링크 앞부분 (api.md 8-2 invite_url). 배포 주소는 .env에서만 넣음, 끝 `/`는 있어도 없어도 됨
    FRONTEND_BASE_URL: str = DEFAULT_FRONTEND_BASE_URL

    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 14 * 24 * 60
    JWT_LEEWAY: int = 5

    TERMS_VERSION: str = "v1.0"  # 현재 약관 버전, 약관이 바뀌면 v1.1로 올림

    @field_validator("FRONTEND_BASE_URL")
    @classmethod
    def check_frontend_base_url(cls, value: str) -> str:
        """`.env`의 `FRONTEND_BASE_URL=`(빈 칸)은 생략과 달리 빈 문자열로 들어옴 → 생략과 같게 기본값 (상대 경로 링크 방지).

        값이 있으면 http(s)://호스트[:포트][/경로]만 받음. 잘못된 값은 기본값으로 바꾸지 않고 서버 시작 때 오류.
        """
        base_url = value.strip() or DEFAULT_FRONTEND_BASE_URL
        if not is_frontend_base_url(base_url):
            raise ValueError(FRONTEND_BASE_URL_ERROR)
        return base_url

    @model_validator(mode="after")
    def check_secret_key(self) -> Self:
        """JWT 서명 키. .env의 `SECRET_KEY=`(빈 칸)은 기본값이 아니라 빈 문자열로 들어옴 (#176 현영 리뷰)."""
        if len(self.SECRET_KEY) >= MIN_SECRET_KEY_LENGTH:
            return self
        if self.ENV == Env.LOCAL:
            if not self.SECRET_KEY:
                self.SECRET_KEY = f"default-secret-key{uuid.uuid4().hex}"  # 로컬은 재시작마다 로그인이 풀리는 것만 감수
            return self
        raise ValueError(
            f"ENV={self.ENV.value}에서는 SECRET_KEY를 {MIN_SECRET_KEY_LENGTH}자 이상으로 넣어야 해요: "
            'python3 -c "import secrets; print(secrets.token_urlsafe(48))"'
        )
