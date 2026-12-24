import ipaddress
import os
import re
import uuid
import zoneinfo
from dataclasses import field
from enum import StrEnum
from pathlib import Path
from typing import Self
from urllib.parse import urlsplit

from pydantic import HttpUrl, SecretStr, TypeAdapter, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Env(StrEnum):
    LOCAL = "local"
    DEV = "dev"
    PROD = "prod"


MIN_SECRET_KEY_LENGTH = 32
DEFAULT_FRONTEND_BASE_URL = "http://localhost:5173/"  # 로컬 Vite 주소 (배포 주소는 .env에서만)
HTTP_URL = TypeAdapter(HttpUrl)  # 주소 형식 검사만 씀 (값은 사용자가 넣은 문자열 그대로 보관)
FRONTEND_BASE_URL_SCHEMES = ("http", "https")  # 지금 배포는 HTTP라 HTTPS만 강제하지 않음
# 식단 사진 저장소 (api.md 10-1 "사진 저장소"). 정확히 이 두 값만 받음 (대소문자·공백을 고쳐 주지 않음)
MEAL_STORAGE_LOCAL = "local"
MEAL_STORAGE_R2 = "r2"
R2_SETTING_NAMES = ("R2_ENDPOINT", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")
# 입력값은 문구에 넣지 않음 (인증정보가 섞여 있을 수 있음)
FRONTEND_BASE_URL_ERROR = (
    "FRONTEND_BASE_URL은 http(s)://호스트[:포트][/경로] 형식이어야 해요 (아이디·비밀번호, ?쿼리, #조각 없이)."
)
# 문구에 "https://"를 쓰지 않음 (넣은 값이 "https://"뿐일 때 값이 문구에 보이는 것처럼 되지 않게)
# 소문자는 스킴(https)만 해당, 호스트 대소문자는 상관없음 (#330 현지 리뷰)
R2_ENDPOINT_ERROR = (
    "R2_ENDPOINT는 https 주소여야 해요 (스킴 https는 소문자로만, 호스트 대소문자는 상관없음): "
    "호스트[:포트]와 끝 / 까지만 (아이디·비밀번호, 경로, ?쿼리, #조각 없이)."
)
R2_ENDPOINT_PREFIX = "https://"
# 호스트 이름: 영문·숫자·하이픈 라벨을 점으로 이음 (끝 점 허용). HttpUrl이 바꿔서 통과시키는 %·;·_ 등은 여기서 막음
HOST_NAME_PATTERN = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*\.?")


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


def is_r2_endpoint(endpoint: str) -> bool:
    """R2 엔드포인트로 쓸 수 있는 https 주소인지 (#326 리뷰). 서버 시작 검사와 meal_storage 첫 사용이 같이 씀.

    is_frontend_base_url과 같은 방식에 더해: 스킴은 소문자 `https`만 (`https://`로 시작, HttpUrl·urlsplit은 대문자 스킴을 소문자로
    고쳐서 받아서 글자로 봄. 호스트 대소문자는 상관없음),
    경로는 빈 경로나 `/`만 (path 방식이라 boto3가 뒤에 버킷을 붙임), 호스트는 영문·숫자·하이픈 이름이나 IP.
    예외를 밖으로 내지 않고 bool만 돌려줌 → 부르는 쪽 오류에 입력값이 든 pydantic 오류가 딸려 가지 않음.
    """
    if not endpoint.startswith(R2_ENDPOINT_PREFIX):
        return False
    if any(char.isspace() or not char.isprintable() for char in endpoint):
        return False
    if any(mark in endpoint for mark in ("\\", "?", "#", "@", "%")):  # ?·#는 빈 쿼리·조각(`/?`)도 막으려고 글자로 봄
        return False
    try:
        HTTP_URL.validate_python(endpoint)
        parts = urlsplit(endpoint)  # 닫히지 않은 [IPv6 등은 ValueError
        port = parts.port  # 숫자가 아니거나 범위 밖이면 ValueError
    except ValueError:  # pydantic ValidationError도 ValueError
        return False
    if parts.path not in ("", "/") or not parts.hostname or port == 0 or parts.netloc.endswith(":"):
        return False
    return _is_r2_host(parts.hostname, is_bracketed=parts.netloc.startswith("["))


def _is_r2_host(hostname: str, is_bracketed: bool) -> bool:
    """[IPv6], IPv4, 호스트 이름 중 하나인지 (urlsplit이 소문자로 바꾼 값)."""
    try:
        if is_bracketed:
            return isinstance(ipaddress.ip_address(hostname), ipaddress.IPv6Address)
        if all(label.isdigit() for label in hostname.split(".")):  # 숫자만이면 IPv4로 봄 (999.1.1.1 같은 것 거절)
            return isinstance(ipaddress.ip_address(hostname), ipaddress.IPv4Address)
    except ValueError:
        return False
    return HOST_NAME_PATTERN.fullmatch(hostname) is not None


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

    DATA_GO_KR_SERVICE_KEY: SecretStr = SecretStr("")

    REDIS_HOST: str = "localhost"  # compose 컨테이너 안에서는 environment로 redis를 넣어줌
    REDIS_PORT: int = 6379

    COOKIE_DOMAIN: str = "localhost"
    # 짝꿍 초대 링크 앞부분 (api.md 8-2 invite_url). 배포 주소는 .env에서만 넣음, 끝 `/`는 있어도 없어도 됨
    FRONTEND_BASE_URL: str = DEFAULT_FRONTEND_BASE_URL

    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 14 * 24 * 60
    JWT_LEEWAY: int = 5

    TERMS_VERSION: str = "v1.2"  # 현재 약관 버전. v1.2 (12/22) : 서비스 종료 때 파기, 식단 사진 개선을 선택 동의로

    # 식단 사진 저장소. local(기본) = 디스크, r2 = Cloudflare R2 (운영)
    # 서버 시작 때 검사 (check_meal_storage_value, check_meal_storage, 12/8 팀장님 협의). 로컬은 R2 키 없이 local
    MEAL_STORAGE: str = MEAL_STORAGE_LOCAL
    MEAL_LOCAL_DIR: str = "/app/media"  # fastapi·ai-worker가 같은 docker 볼륨을 이 경로에 마운트
    R2_ENDPOINT: str = ""
    R2_ACCESS_KEY_ID: str = ""
    R2_SECRET_ACCESS_KEY: SecretStr = SecretStr("")  # repr·로그에 값이 안 나오게
    R2_BUCKET: str = ""

    # 메일 발송 (초대 메일 공통, app/services/mail.py). SMTP_USER가 비면 보내지 않고 로그만 남김 (로컬, 테스트)
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: SecretStr = SecretStr("")  # repr·로그에 값이 안 나오게
    MAIL_FROM_NAME: str = "Pair n Care"

    # 웹 푸시 VAPID 키 (api.md 12-5). 값은 서버 .env에만. 비면 구독 API가 503("준비 중"), 발송은 건너뜀
    VAPID_PUBLIC_KEY: str = ""
    VAPID_PRIVATE_KEY: SecretStr = SecretStr("")  # repr·로그에 값이 안 나오게
    VAPID_SUBJECT: str = ""  # mailto:운영 메일 또는 https://서비스 주소 (푸시 서비스가 연락처로 씀)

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

    @field_validator("MEAL_STORAGE")
    @classmethod
    def check_meal_storage_value(cls, value: str) -> str:
        """`.env`의 `MEAL_STORAGE=`(빈 칸)은 생략과 같게 기본값 local. 그 밖엔 정확히 local·r2만."""
        if value == "":
            return MEAL_STORAGE_LOCAL
        if value not in (MEAL_STORAGE_LOCAL, MEAL_STORAGE_R2):
            raise ValueError("MEAL_STORAGE는 local 또는 r2여야 해요 (대소문자·공백 없이).")
        return value

    def missing_r2_settings(self) -> list[str]:
        """비었거나 공백뿐인 R2 설정 이름 (값은 돌려주지 않음). 시작 검사와 meal_storage가 같이 씀."""
        values = {
            "R2_ENDPOINT": self.R2_ENDPOINT,
            "R2_ACCESS_KEY_ID": self.R2_ACCESS_KEY_ID,
            "R2_SECRET_ACCESS_KEY": self.R2_SECRET_ACCESS_KEY.get_secret_value(),
            "R2_BUCKET": self.R2_BUCKET,
        }
        return [name for name in R2_SETTING_NAMES if not values[name].strip()]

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

    @model_validator(mode="after")
    def check_meal_storage(self) -> Self:
        """운영(ENV가 local이 아님)은 R2만: 운영 ai-worker엔 fastapi와 같은 사진 볼륨이 없어 local이면 워커가 사진을 못 읽음.

        r2면 R2 값 4개가 다 있어야 하고 R2_ENDPOINT는 https 주소여야 시작함 (is_r2_endpoint). 문구엔 항목 이름만 (값·키는 넣지 않음).
        check_secret_key 뒤에 둠 (pydantic은 정의 순서대로 돌고 첫 오류에서 멈춤).
        """
        if self.ENV != Env.LOCAL and self.MEAL_STORAGE == MEAL_STORAGE_LOCAL:
            raise ValueError(
                f"ENV={self.ENV.value}에서는 식단 사진을 R2에 저장해야 해요 (운영은 MEAL_STORAGE=r2, R2 설정 4개 필요)."
            )
        if self.MEAL_STORAGE == MEAL_STORAGE_R2:
            missing = self.missing_r2_settings()
            if missing:
                raise ValueError(f"MEAL_STORAGE=r2인데 R2 설정이 비어 있어요: {', '.join(missing)}")
            if not is_r2_endpoint(self.R2_ENDPOINT):  # 빈 값 검사 다음 (빈 값은 위 문구로)
                raise ValueError(R2_ENDPOINT_ERROR)
        return self
