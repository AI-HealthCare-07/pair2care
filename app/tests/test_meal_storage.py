"""식단 사진 저장소 (api.md 10-1 "사진 저장소"): 로컬 디스크와 Cloudflare R2를 같은 함수로.

- 로컬은 임시 폴더(tmp_path)로 바꿔서 시험함. 기본값 /app/media는 건드리지 않음
- R2는 botocore Stubber와 가짜 엔드포인트·가짜 키로 시험함 (네트워크 호출 없음)
"""

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from botocore.stub import ANY, Stubber
from pydantic import SecretStr, ValidationError

from app.core import config
from app.core.config import MIN_SECRET_KEY_LENGTH, Config, Env
from app.services import meal_storage

FAKE_SECRET = "fake-secret-for-test-only"
IMAGE = b"\xff\xd8\xff fake jpeg bytes"
KEY_SHAPE = re.compile(r"meals/7/[0-9a-f]{32}\.jpg")
HEX = "0123456789abcdef0123456789abcdef"
BAD_KEYS = [
    "../x.jpg",
    "/etc/passwd",
    f"meals/1/../../{HEX}.jpg",
    f"meals/a/{HEX}.jpg",
    f"meals/01/{HEX}.jpg",
    f"meals/0/{HEX}.jpg",
    f"meals/1/{HEX.upper()}.jpg",
    f"meals/1/{HEX}.jpg\n",
    f"meals/1/{HEX}.gif",
    f"meals/1/{HEX}.JPG",
    f"meals/1/{HEX}",
    f"other/1/{HEX}.jpg",
    "",
]
BAD_USER_IDS = [0, -1, True]
R2_ENDPOINT = "https://r2.example.com"
R2_ACCESS_KEY_ID = "fake-access-key-id"
R2_BUCKET = "meals-test"
STORAGE_ENV_NAMES = (
    "ENV",
    "MEAL_STORAGE",
    "MEAL_LOCAL_DIR",
    "R2_ENDPOINT",
    "R2_ACCESS_KEY_ID",
    "R2_SECRET_ACCESS_KEY",
    "R2_BUCKET",
)
R2_SETTINGS = {
    "R2_ENDPOINT": R2_ENDPOINT,
    "R2_ACCESS_KEY_ID": R2_ACCESS_KEY_ID,
    "R2_SECRET_ACCESS_KEY": FAKE_SECRET,
    "R2_BUCKET": R2_BUCKET,
}
FAKE_VALUES = tuple(R2_SETTINGS.values())
STRONG_KEY = "k" * MIN_SECRET_KEY_LENGTH


@pytest.fixture
def media_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """로컬 저장소를 임시 폴더로 (이 파일의 테스트에서만, 기본값 /app/media는 그대로)."""
    base = tmp_path / "media"
    base.mkdir()
    monkeypatch.setattr(config, "MEAL_STORAGE", "local")
    monkeypatch.setattr(config, "MEAL_LOCAL_DIR", str(base))
    return base


def files_under(path: Path) -> list[Path]:
    return sorted(item for item in path.rglob("*") if item.is_file() or item.is_symlink())


def test_storage_settings_default_to_local_disk(monkeypatch: pytest.MonkeyPatch) -> None:
    """기본은 로컬 디스크 /app/media (예시 env와 같음), R2 값은 비어 있음. 실행한 셸의 환경변수 영향을 뺌."""
    for name in STORAGE_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    settings = Config(_env_file=None)  # type: ignore[call-arg]

    assert settings.MEAL_STORAGE == "local"
    assert settings.MEAL_LOCAL_DIR == "/app/media"
    assert settings.R2_ENDPOINT == ""
    assert settings.R2_ACCESS_KEY_ID == ""
    assert settings.R2_BUCKET == ""
    assert settings.R2_SECRET_ACCESS_KEY.get_secret_value() == ""


@pytest.fixture
def clean_storage_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """실행한 셸의 환경변수가 설정 검사 테스트에 섞이지 않게."""
    for name in STORAGE_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


@pytest.mark.usefixtures("clean_storage_env")
def test_r2_secret_is_hidden(monkeypatch: pytest.MonkeyPatch) -> None:
    """비밀 키는 repr·model_dump에 안 나옴."""
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", FAKE_SECRET)
    settings = Config(_env_file=None)  # type: ignore[call-arg]

    assert isinstance(settings.R2_SECRET_ACCESS_KEY, SecretStr)
    assert FAKE_SECRET not in repr(settings)
    assert FAKE_SECRET not in str(settings.model_dump())


# ---------- 서버 시작 때 저장소 설정 검사 (12/8 팀장님 협의) ----------


def make_storage_config(env: Env, **values: Any) -> Config:  # Any: 필드마다 타입이 달라서
    """.env 없이 설정을 만듦 (SECRET_KEY는 충분히 길게 → 저장소 검사만 봄)."""
    return Config(_env_file=None, ENV=env, SECRET_KEY=STRONG_KEY, **values)  # type: ignore[call-arg]


def assert_no_setting_values(error: pytest.ExceptionInfo[ValidationError]) -> None:
    message = str(error.value)
    assert all(value not in message for value in FAKE_VALUES)


@pytest.mark.usefixtures("clean_storage_env")
@pytest.mark.parametrize("storage", ["", "local"])
def test_local_env_uses_local_storage_without_r2_keys(storage: str) -> None:
    """로컬은 R2 키 없이 local. 빈 칸(`MEAL_STORAGE=`)은 생략과 같게 기본값 local."""
    settings = make_storage_config(Env.LOCAL, MEAL_STORAGE=storage)

    assert settings.MEAL_STORAGE == "local"
    assert settings.missing_r2_settings() == [
        "R2_ENDPOINT",
        "R2_ACCESS_KEY_ID",
        "R2_SECRET_ACCESS_KEY",
        "R2_BUCKET",
    ]


@pytest.mark.usefixtures("clean_storage_env")
@pytest.mark.parametrize("env", [Env.DEV, Env.PROD])
@pytest.mark.parametrize("storage", [None, "", "local"])
def test_server_env_rejects_local_storage(env: Env, storage: str | None) -> None:
    """운영(ENV가 local이 아님)은 local 저장소로 시작 못 함 (운영 워커엔 공유 볼륨이 없음). 생략·빈 칸도 local."""
    values = {**R2_SETTINGS} if storage is None else {**R2_SETTINGS, "MEAL_STORAGE": storage}

    with pytest.raises(ValidationError, match="운영은 MEAL_STORAGE=r2") as error:
        make_storage_config(env, **values)

    assert f"ENV={env.value}" in str(error.value)
    assert_no_setting_values(error)


@pytest.mark.usefixtures("clean_storage_env")
def test_server_env_rejects_empty_storage_line_in_env_file(tmp_path: Path) -> None:
    """.env 파일의 `MEAL_STORAGE=`(빈 칸)도 빈 문자열로 들어와 local로 바뀐 뒤 운영 검사에 걸림."""
    env_file = tmp_path / ".env"
    lines = ["ENV=prod", f"SECRET_KEY={STRONG_KEY}", "MEAL_STORAGE="]
    lines += [f"{name}={value}" for name, value in R2_SETTINGS.items()]
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    with pytest.raises(ValidationError, match="운영은 MEAL_STORAGE=r2") as error:
        Config(_env_file=env_file)  # type: ignore[call-arg]

    assert_no_setting_values(error)


@pytest.mark.usefixtures("clean_storage_env")
@pytest.mark.parametrize("env", [Env.LOCAL, Env.PROD])
@pytest.mark.parametrize("empty_setting", list(R2_SETTINGS))
@pytest.mark.parametrize("empty_value", ["", "   "])
def test_r2_storage_rejects_empty_setting_at_startup(env: Env, empty_setting: str, empty_value: str) -> None:
    """r2인데 R2 값 4개 중 하나라도 비었거나 공백뿐이면 시작 못 함. 문구엔 빈 항목 이름만, 다른 값은 없음."""
    values = {**R2_SETTINGS, empty_setting: empty_value}

    with pytest.raises(ValidationError) as error:
        make_storage_config(env, MEAL_STORAGE="r2", **values)

    assert empty_setting in str(error.value)
    assert_no_setting_values(error)


@pytest.mark.usefixtures("clean_storage_env")
@pytest.mark.parametrize("env", [Env.LOCAL, Env.DEV, Env.PROD])
def test_r2_storage_with_all_settings_starts(env: Env) -> None:
    settings = make_storage_config(env, MEAL_STORAGE="r2", **R2_SETTINGS)

    assert settings.MEAL_STORAGE == "r2"
    assert settings.missing_r2_settings() == []
    assert settings.R2_SECRET_ACCESS_KEY.get_secret_value() == FAKE_SECRET


@pytest.mark.usefixtures("clean_storage_env")
@pytest.mark.parametrize("env", [Env.LOCAL, Env.PROD])
@pytest.mark.parametrize("storage", ["R2", "Local", " r2", "r2 ", "s3", "  "])
def test_unknown_storage_fails_at_startup(env: Env, storage: str) -> None:
    """정확히 local·r2만 받음 (대소문자·공백을 고쳐 주지 않음)."""
    with pytest.raises(ValidationError, match="MEAL_STORAGE는 local 또는 r2") as error:
        make_storage_config(env, MEAL_STORAGE=storage, **R2_SETTINGS)

    assert_no_setting_values(error)


# R2_ENDPOINT는 https://호스트[:포트][/]만 (#326 리뷰). 스킴 https만 소문자, 호스트 대소문자는 상관없음. Cloudflare 도메인 제한 없음
BAD_R2_ENDPOINTS = [
    "http://r2.example.com",
    "ftp://r2.example.com",
    "r2.example.com",
    "HTTPS://r2.example.com",
    "Https://r2.example.com",
    "https:/r2.example.com",
    "https:r2.example.com",
    "https://",
    "https:///r2.example.com",
    "https://user:pass@r2.example.com",
    "https://user@r2.example.com",
    "https://r2.example.com?a=1",
    "https://r2.example.com/?",
    "https://r2.example.com/#",
    "https://r2.example.com#x",
    " https://r2.example.com",
    "https://r2.example.com ",
    "https://r2.exa mple.com",
    "https://r2.example.com\t",
    "https://r2.example.com\x7f",
    "https://r2.example.com\\bucket",
    "https://r2.example.com:",
    "https://r2.example.com:0",
    "https://r2.example.com:abc",
    "https://r2.example.com:65536",
    "https://r2.example.com:+1",
    "https://r2.example.com/bucket",
    "https://r2.example.com/.",
    "https://r2.example.com//",
    "https://r2%41.example.com",
    "https://r2.example.com;x",
    "https://r2_x.example.com",
    "https://[2001:db8::1",
    "https://[not-ip]",
]
R2_ENDPOINT_ERROR_START = re.escape("R2_ENDPOINT는 https 주소여야 해요 (스킴 https는 소문자로만")
PYDANTIC_LINK = re.compile(r"https://errors\.pydantic\.dev\S*")
GOOD_R2_ENDPOINTS = [
    "https://r2.example.com",
    f"https://{HEX}.r2.example.com",  # 실제 R2 모양(계정 id 32자리.r2.…)을 example.com으로
    f"https://{HEX}.eu.r2.example.com",  # 관할 지역 모양
    "https://r2.example.com/",
    "https://r2.example.com:8443",
    "https://R2.Example.COM",  # 호스트 대문자는 됨 (대문자 스킴 HTTPS://는 위 BAD_R2_ENDPOINTS)
    "https://192.0.2.10",
    "https://[2001:db8::1]:443/",
]


@pytest.mark.usefixtures("clean_storage_env")
@pytest.mark.parametrize("env", [Env.LOCAL, Env.PROD])
@pytest.mark.parametrize("endpoint", BAD_R2_ENDPOINTS)
def test_r2_storage_rejects_non_https_endpoint_at_startup(env: Env, endpoint: str) -> None:
    """r2면 R2_ENDPOINT가 https 주소가 아닐 때 시작 못 함. 문구엔 설정 이름만, 넣은 값·다른 값은 없음."""
    with pytest.raises(ValidationError, match=R2_ENDPOINT_ERROR_START) as error:
        make_storage_config(env, MEAL_STORAGE="r2", **{**R2_SETTINGS, "R2_ENDPOINT": endpoint})

    # 오류 끝에 붙는 pydantic 안내 링크(https://errors.pydantic.dev/...)는 빼고 봄 ("https://"만 넣은 경우)
    message = PYDANTIC_LINK.sub("", str(error.value))
    assert endpoint.strip() not in message
    assert_no_setting_values(error)


@pytest.mark.usefixtures("clean_storage_env")
@pytest.mark.parametrize("env", [Env.LOCAL, Env.DEV, Env.PROD])
def test_r2_storage_rejects_http_endpoint_in_every_env(env: Env) -> None:
    with pytest.raises(ValidationError, match=R2_ENDPOINT_ERROR_START):
        make_storage_config(env, MEAL_STORAGE="r2", **{**R2_SETTINGS, "R2_ENDPOINT": "http://r2.example.com"})


@pytest.mark.usefixtures("clean_storage_env")
@pytest.mark.parametrize("endpoint", GOOD_R2_ENDPOINTS)
def test_r2_storage_accepts_https_endpoint(endpoint: str) -> None:
    """포트, 끝 `/`, IP 주소도 됨. 값은 고치지 않고 그대로 보관."""
    settings = make_storage_config(Env.PROD, MEAL_STORAGE="r2", **{**R2_SETTINGS, "R2_ENDPOINT": endpoint})

    assert settings.R2_ENDPOINT == endpoint


@pytest.mark.usefixtures("clean_storage_env")
@pytest.mark.parametrize("empty_value", ["", "   "])
def test_r2_empty_endpoint_reports_empty_before_https(empty_value: str) -> None:
    """빈 R2_ENDPOINT는 https 검사보다 빈 설정 검사가 먼저 (기존 문구 그대로)."""
    with pytest.raises(ValidationError, match="R2 설정이 비어 있어요: R2_ENDPOINT") as error:
        make_storage_config(Env.PROD, MEAL_STORAGE="r2", **{**R2_SETTINGS, "R2_ENDPOINT": empty_value})

    assert "https" not in error.value.errors()[0]["msg"]


@pytest.mark.usefixtures("clean_storage_env")
@pytest.mark.parametrize("endpoint", ["http://r2.example.com", "not a url"])
def test_local_storage_ignores_r2_endpoint(endpoint: str) -> None:
    """local은 R2_ENDPOINT를 보지 않음 (로컬 개발은 그대로)."""
    settings = make_storage_config(Env.LOCAL, MEAL_STORAGE="local", R2_ENDPOINT=endpoint)

    assert settings.MEAL_STORAGE == "local"


# ---------- 로컬 디스크 ----------


def test_local_put_saves_bytes_under_new_key(media_dir: Path) -> None:
    """키는 meals/{user_id}/{uuid hex}.{확장자}, 같은 사진을 두 번 올려도 키가 다름."""
    first = meal_storage.put(7, IMAGE, "jpg")
    second = meal_storage.put(7, IMAGE, "jpg")

    assert KEY_SHAPE.fullmatch(first) and KEY_SHAPE.fullmatch(second)
    assert first != second
    assert (media_dir / first).read_bytes() == IMAGE
    assert meal_storage.put(7, IMAGE, "png").endswith(".png")
    assert meal_storage.put(7, IMAGE, "webp").endswith(".webp")


@pytest.mark.parametrize("extension", ["JPEG", "jpeg", "JPG", "gif", "heic", "", ".jpg"])
def test_local_put_rejects_other_extensions(media_dir: Path, extension: str) -> None:
    """jpg·png·webp(소문자)만. 그 밖은 ValueError, 아무것도 저장 안 함."""
    with pytest.raises(ValueError):
        meal_storage.put(7, IMAGE, extension)
    assert files_under(media_dir) == []


@pytest.mark.parametrize("user_id", BAD_USER_IDS)
def test_put_and_delete_user_reject_bad_user_id(media_dir: Path, user_id: int) -> None:
    """user_id는 bool이 아닌 양의 정수만 (True면 meals/True/가 되는 것 방지)."""
    with pytest.raises(ValueError):
        meal_storage.put(user_id, IMAGE, "jpg")
    with pytest.raises(ValueError):
        meal_storage.delete_user(user_id)
    assert files_under(media_dir) == []


def test_local_get_returns_bytes_or_file_not_found(media_dir: Path) -> None:
    key = meal_storage.put(7, IMAGE, "jpg")

    assert meal_storage.get(key) == IMAGE
    with pytest.raises(FileNotFoundError):
        meal_storage.get(f"meals/7/{HEX}.jpg")


@pytest.mark.parametrize("key", BAD_KEYS)
def test_local_rejects_keys_that_are_not_meal_keys(media_dir: Path, key: str) -> None:
    """키 전체가 형식과 맞아야 함 (경로 탈출·끝 줄바꿈·대문자·다른 폴더 막음)."""
    for call in (meal_storage.get, meal_storage.signed_url, meal_storage.delete):
        with pytest.raises(ValueError):
            call(key)


def test_local_refuses_symlink_that_leaves_media_dir(media_dir: Path, tmp_path: Path) -> None:
    """meals/{user_id}가 바깥을 가리키는 링크면 저장·읽기·지우기 모두 거절, 바깥 파일 그대로."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / f"{HEX}.jpg").write_bytes(b"outside")
    (media_dir / "meals").mkdir()
    (media_dir / "meals" / "7").symlink_to(outside, target_is_directory=True)

    with pytest.raises(ValueError):
        meal_storage.put(7, IMAGE, "jpg")
    with pytest.raises(ValueError):
        meal_storage.get(f"meals/7/{HEX}.jpg")
    with pytest.raises(ValueError):
        meal_storage.delete(f"meals/7/{HEX}.jpg")
    with pytest.raises(ValueError):
        meal_storage.delete_user(7)
    assert sorted(path.name for path in outside.iterdir()) == [f"{HEX}.jpg"]


def test_local_refuses_symlink_to_another_user_inside_media_dir(media_dir: Path) -> None:
    """meals/7이 같은 폴더 안의 meals/8을 가리키는 링크여도 거절 → 7번 사용자 작업이 8번 사진을 건드리지 않음."""
    other_key = meal_storage.put(8, IMAGE, "jpg")
    (media_dir / "meals" / "7").symlink_to(media_dir / "meals" / "8", target_is_directory=True)
    same_file_as_7 = other_key.replace("meals/8/", "meals/7/")

    with pytest.raises(ValueError):
        meal_storage.put(7, IMAGE, "jpg")
    with pytest.raises(ValueError):
        meal_storage.get(same_file_as_7)
    with pytest.raises(ValueError):
        meal_storage.delete(same_file_as_7)
    with pytest.raises(ValueError):
        meal_storage.delete_user(7)
    assert (media_dir / other_key).read_bytes() == IMAGE
    assert files_under(media_dir / "meals" / "8") == [media_dir / other_key]


def test_local_put_leaves_no_partial_file_when_replace_fails(media_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """임시 파일에 쓴 뒤 바꿔치기. 바꿔치기가 실패하면 예외가 그대로 나고 임시 파일도 안 남음."""

    def broken_replace(src: str, dst: str) -> None:
        raise OSError("disk full (test)")

    monkeypatch.setattr(meal_storage.os, "replace", broken_replace)

    with pytest.raises(OSError, match="disk full"):
        meal_storage.put(7, IMAGE, "jpg")
    assert files_under(media_dir) == []


def test_local_delete_is_idempotent(media_dir: Path) -> None:
    key = meal_storage.put(7, IMAGE, "jpg")

    meal_storage.delete(key)
    meal_storage.delete(key)  # 이미 없어도 오류 아님

    assert not (media_dir / key).exists()


def test_local_delete_user_removes_only_that_user(media_dir: Path) -> None:
    """meals/7/만 지움. meals/77/·meals/1/ 같은 다른 사용자는 그대로, 없는 사용자도 오류 없음."""
    mine = [meal_storage.put(7, IMAGE, "jpg"), meal_storage.put(7, IMAGE, "png")]
    others = [meal_storage.put(77, IMAGE, "jpg"), meal_storage.put(1, IMAGE, "jpg")]

    meal_storage.delete_user(7)
    meal_storage.delete_user(7)
    meal_storage.delete_user(12345)

    assert not (media_dir / "meals" / "7").exists()
    assert all(not (media_dir / key).exists() for key in mine)
    assert all((media_dir / key).read_bytes() == IMAGE for key in others)


def test_local_signed_url_is_media_path(media_dir: Path) -> None:
    """로컬은 서명 없이 /api/v1/media/{키} (그 주소를 받는 라우터는 다음 작업)."""
    key = meal_storage.put(7, IMAGE, "jpg")

    assert meal_storage.signed_url(key) == f"/api/v1/media/{key}"


# ---------- Cloudflare R2 (Stubber 또는 전송 직전 가로채기, 네트워크 없음) ----------


class FakeBody:
    """get_object의 Body 대신. 읽은 뒤 닫혔는지 확인용."""

    def __init__(self, data: bytes = IMAGE, is_broken: bool = False) -> None:
        self.data = data
        self.is_broken = is_broken
        self.is_closed = False

    def read(self) -> bytes:
        if self.is_broken:
            raise OSError("connection reset (test)")
        return self.data

    def close(self) -> None:
        self.is_closed = True


@pytest.fixture
def r2_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """R2 설정을 가짜 값으로 바꾸고 클라이언트를 새로 만들게 함 (Stubber 없음)."""
    monkeypatch.setattr(config, "MEAL_STORAGE", "r2")
    monkeypatch.setattr(config, "R2_ENDPOINT", R2_ENDPOINT)
    monkeypatch.setattr(config, "R2_ACCESS_KEY_ID", R2_ACCESS_KEY_ID)
    monkeypatch.setattr(config, "R2_SECRET_ACCESS_KEY", SecretStr(FAKE_SECRET))
    monkeypatch.setattr(config, "R2_BUCKET", R2_BUCKET)
    meal_storage.reset_r2_client()
    yield
    meal_storage.reset_r2_client()


@pytest.fixture
def r2(r2_settings: None) -> Iterator[Stubber]:
    """저장소가 쓰는 클라이언트에 Stubber를 붙임 (전송·재시도 단계 전에 응답을 돌려줌)."""
    with Stubber(meal_storage.r2_client()) as stubber:
        yield stubber
        stubber.assert_no_pending_responses()


def test_r2_client_settings(r2: Stubber) -> None:
    """region auto, 가짜 엔드포인트, path 방식·서명 v4, 시도 1번(boto3 재시도 없음), 연결 5초·읽기 30초. 한 번만 만듦."""
    client = meal_storage.r2_client()
    settings = vars(client.meta.config)  # botocore Config 값 (타입 정보에 속성이 없어서 dict로 읽음)

    assert client is meal_storage.r2_client()
    assert client.meta.region_name == "auto"
    assert client.meta.endpoint_url == R2_ENDPOINT
    assert settings["signature_version"] == "s3v4"
    assert settings["s3"] == {"addressing_style": "path"}
    assert settings["retries"] == {"total_max_attempts": 1, "mode": "standard"}
    assert settings["connect_timeout"] == 5
    assert settings["read_timeout"] == 30


@pytest.mark.parametrize("call", ["get", "put"])
def test_r2_connection_error_is_not_retried(r2_settings: None, call: str) -> None:
    """boto3는 다시 시도하지 않음 (재시도는 워커가, 업로드는 사용자가 다시 올림). 전송 직전에 오류를 내서 네트워크 없음."""
    sent: list[str] = []

    def unreachable(**kwargs: Any) -> None:
        sent.append(kwargs["event_name"])
        raise EndpointConnectionError(endpoint_url=R2_ENDPOINT)

    meal_storage.r2_client().meta.events.register("before-send.s3", unreachable)

    with pytest.raises(EndpointConnectionError):
        if call == "get":
            meal_storage.get(f"meals/7/{HEX}.jpg")
        else:
            meal_storage.put(7, IMAGE, "jpg")
    assert len(sent) == 1


@pytest.mark.parametrize("empty_setting", ["R2_ENDPOINT", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET"])
def test_r2_missing_setting_fails_on_first_use_without_values(
    monkeypatch: pytest.MonkeyPatch, empty_setting: str
) -> None:
    """빈 R2 설정은 처음 쓸 때 오류. 문구에 빈 항목 이름만, 다른 값(비밀 키·엔드포인트)은 없음."""
    monkeypatch.setattr(config, "MEAL_STORAGE", "r2")
    monkeypatch.setattr(config, "R2_ENDPOINT", R2_ENDPOINT)
    monkeypatch.setattr(config, "R2_ACCESS_KEY_ID", R2_ACCESS_KEY_ID)
    monkeypatch.setattr(config, "R2_SECRET_ACCESS_KEY", SecretStr(FAKE_SECRET))
    monkeypatch.setattr(config, "R2_BUCKET", R2_BUCKET)
    monkeypatch.setattr(config, empty_setting, SecretStr("") if empty_setting == "R2_SECRET_ACCESS_KEY" else "")
    meal_storage.reset_r2_client()

    with pytest.raises(meal_storage.MealStorageConfigError) as error:
        meal_storage.get(f"meals/7/{HEX}.jpg")

    message = str(error.value)
    assert empty_setting in message
    assert all(value not in message for value in (FAKE_SECRET, R2_ENDPOINT, R2_ACCESS_KEY_ID, R2_BUCKET))
    meal_storage.reset_r2_client()


@pytest.mark.parametrize("endpoint", BAD_R2_ENDPOINTS)
@pytest.mark.parametrize("call", ["get", "put"])
def test_r2_non_https_endpoint_fails_on_first_use(
    r2_settings: None, monkeypatch: pytest.MonkeyPatch, endpoint: str, call: str
) -> None:
    """시작 뒤 R2_ENDPOINT가 바뀌어도 클라이언트를 처음 만들 때 같은 규칙으로 막음. boto3 클라이언트는 안 만들고 값도 안 보임."""
    monkeypatch.setattr(config, "R2_ENDPOINT", endpoint)
    made: list[str] = []
    monkeypatch.setattr(meal_storage.boto3, "client", lambda *args, **kwargs: made.append("client"))

    with pytest.raises(meal_storage.MealStorageConfigError) as error:
        if call == "get":
            meal_storage.get(f"meals/7/{HEX}.jpg")
        else:
            meal_storage.put(7, IMAGE, "jpg")

    message = str(error.value)
    assert "R2_ENDPOINT" in message
    assert all(value not in message for value in (endpoint, FAKE_SECRET, R2_ACCESS_KEY_ID, R2_BUCKET, "pass"))
    assert error.value.__context__ is None  # pydantic 오류(입력값 포함)가 딸려 나가지 않게
    assert made == []


def test_unknown_storage_mode_fails_on_first_use(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MEAL_STORAGE", "s3")

    with pytest.raises(meal_storage.MealStorageConfigError):
        meal_storage.put(7, IMAGE, "jpg")


@pytest.mark.parametrize(
    ("extension", "content_type"), [("jpg", "image/jpeg"), ("png", "image/png"), ("webp", "image/webp")]
)
def test_r2_put_uploads_with_content_type(r2: Stubber, extension: str, content_type: str) -> None:
    r2.add_response("put_object", {}, {"Bucket": R2_BUCKET, "Key": ANY, "Body": IMAGE, "ContentType": content_type})

    key = meal_storage.put(7, IMAGE, extension)

    assert re.fullmatch(rf"meals/7/[0-9a-f]{{32}}\.{extension}", key)


def test_r2_put_rejects_bad_input_before_calling(r2: Stubber) -> None:
    """잘못된 확장자·user_id는 R2를 부르기 전에 ValueError (Stubber에 응답이 없으니 부르면 실패)."""
    with pytest.raises(ValueError):
        meal_storage.put(7, IMAGE, "gif")
    with pytest.raises(ValueError):
        meal_storage.put(True, IMAGE, "jpg")


def test_r2_get_reads_and_closes_body(r2: Stubber) -> None:
    key = f"meals/7/{HEX}.jpg"
    body = FakeBody()
    r2.add_response("get_object", {"Body": body}, {"Bucket": R2_BUCKET, "Key": key})

    assert meal_storage.get(key) == IMAGE
    assert body.is_closed


def test_r2_get_closes_body_when_read_fails(r2: Stubber) -> None:
    body = FakeBody(is_broken=True)
    r2.add_response("get_object", {"Body": body}, {"Bucket": R2_BUCKET, "Key": f"meals/7/{HEX}.jpg"})

    with pytest.raises(OSError, match="connection reset"):
        meal_storage.get(f"meals/7/{HEX}.jpg")
    assert body.is_closed


def test_r2_get_missing_object_is_file_not_found(r2: Stubber) -> None:
    """객체 없음(NoSuchKey)만 FileNotFoundError (로컬과 같게)."""
    r2.add_client_error("get_object", service_error_code="NoSuchKey", http_status_code=404)

    with pytest.raises(FileNotFoundError):
        meal_storage.get(f"meals/7/{HEX}.jpg")


@pytest.mark.parametrize(
    ("code", "http_status"), [("NoSuchBucket", 404), ("AccessDenied", 403), ("InternalError", 500)]
)
def test_r2_get_other_errors_pass_through(r2: Stubber, code: str, http_status: int) -> None:
    """버킷 없음·권한·서버 오류는 FileNotFoundError로 바꾸지 않고 원래 예외 그대로."""
    r2.add_client_error("get_object", service_error_code=code, http_status_code=http_status)

    with pytest.raises(ClientError) as error:
        meal_storage.get(f"meals/7/{HEX}.jpg")
    assert error.value.response["Error"]["Code"] == code
    assert not isinstance(error.value, FileNotFoundError)


def test_r2_get_connection_error_passes_through(r2: Stubber, monkeypatch: pytest.MonkeyPatch) -> None:
    def unreachable(**kwargs: Any) -> None:
        raise EndpointConnectionError(endpoint_url=R2_ENDPOINT)

    monkeypatch.setattr(meal_storage.r2_client(), "get_object", unreachable)

    with pytest.raises(EndpointConnectionError):
        meal_storage.get(f"meals/7/{HEX}.jpg")


@pytest.mark.parametrize("key", BAD_KEYS)
def test_r2_rejects_bad_keys_before_calling(r2: Stubber, key: str) -> None:
    for call in (meal_storage.get, meal_storage.signed_url, meal_storage.delete):
        with pytest.raises(ValueError):
            call(key)


def test_r2_delete_one_object(r2: Stubber) -> None:
    """S3 방식 삭제는 없는 키도 성공 응답 → 두 번 지워도 오류 없음."""
    key = f"meals/7/{HEX}.jpg"
    for _ in range(2):
        r2.add_response("delete_object", {}, {"Bucket": R2_BUCKET, "Key": key})

    meal_storage.delete(key)
    meal_storage.delete(key)


def list_page(keys: list[str], next_token: str | None = None) -> dict[str, Any]:
    page: dict[str, Any] = {"IsTruncated": next_token is not None, "KeyCount": len(keys)}
    if keys:
        page["Contents"] = [{"Key": key} for key in keys]
    if next_token:
        page["NextContinuationToken"] = next_token
    return page


def expect_delete(r2: Stubber, keys: list[str], errors: list[dict[str, str]] | None = None) -> None:
    response: dict[str, Any] = {"Errors": errors} if errors else {}
    r2.add_response(
        "delete_objects",
        response,
        {"Bucket": R2_BUCKET, "Delete": {"Objects": [{"Key": key} for key in keys], "Quiet": True}},
    )


def test_r2_delete_user_pages_through_prefix(r2: Stubber) -> None:
    """prefix는 끝 `/`까지(meals/7/ → meals/77/ 안 섞임). 페이지(최대 1,000개)마다 한 번에 지움."""
    first = [f"meals/7/{index:032x}.jpg" for index in range(2)]
    second = [f"meals/7/{index:032x}.png" for index in range(2, 3)]
    r2.add_response("list_objects_v2", list_page(first, "token-1"), {"Bucket": R2_BUCKET, "Prefix": "meals/7/"})
    expect_delete(r2, first)
    r2.add_response(
        "list_objects_v2",
        list_page(second),
        {"Bucket": R2_BUCKET, "Prefix": "meals/7/", "ContinuationToken": "token-1"},
    )
    expect_delete(r2, second)

    meal_storage.delete_user(7)


def test_r2_delete_user_with_no_photos(r2: Stubber) -> None:
    r2.add_response("list_objects_v2", list_page([]), {"Bucket": R2_BUCKET, "Prefix": "meals/7/"})

    meal_storage.delete_user(7)


def test_r2_delete_user_partial_failure_raises(r2: Stubber) -> None:
    """일괄 삭제는 200이어도 Errors에 실패한 키가 올 수 있음 → 남은 페이지까지 지운 뒤 예외 (성공으로 치지 않음)."""
    first = [f"meals/7/{index:032x}.jpg" for index in range(2)]
    second = [f"meals/7/{index:032x}.jpg" for index in range(2, 3)]
    r2.add_response("list_objects_v2", list_page(first, "token-1"), {"Bucket": R2_BUCKET, "Prefix": "meals/7/"})
    expect_delete(r2, first, errors=[{"Key": first[1], "Code": "AccessDenied", "Message": "denied"}])
    r2.add_response(
        "list_objects_v2",
        list_page(second),
        {"Bucket": R2_BUCKET, "Prefix": "meals/7/", "ContinuationToken": "token-1"},
    )
    expect_delete(r2, second)

    with pytest.raises(meal_storage.MealStorageDeleteError, match="1개"):
        meal_storage.delete_user(7)


def test_r2_signed_url_is_ten_minute_get(r2: Stubber) -> None:
    """서명 URL: GET용, 600초, 서명 v4, 경로 /{버킷}/{키}. 비밀 키는 URL에 없음."""
    key = f"meals/7/{HEX}.jpg"

    url = meal_storage.signed_url(key)

    parts = urlsplit(url)
    query = parse_qs(parts.query)
    assert f"{parts.scheme}://{parts.netloc}" == R2_ENDPOINT
    assert parts.path == f"/{R2_BUCKET}/{key}"
    assert query["X-Amz-Expires"] == ["600"]
    assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert query["X-Amz-Credential"][0].startswith(f"{R2_ACCESS_KEY_ID}/")
    assert "/auto/s3/aws4_request" in query["X-Amz-Credential"][0]
    assert FAKE_SECRET not in url
