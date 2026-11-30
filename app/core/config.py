import os
import uuid
import zoneinfo
from dataclasses import field
from enum import StrEnum
from pathlib import Path
from typing import Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Env(StrEnum):
    LOCAL = "local"
    DEV = "dev"
    PROD = "prod"


MIN_SECRET_KEY_LENGTH = 32


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="allow")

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

    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 14 * 24 * 60
    JWT_LEEWAY: int = 5

    TERMS_VERSION: str = "v1.0"  # 현재 약관 버전, 약관이 바뀌면 v1.1로 올림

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
