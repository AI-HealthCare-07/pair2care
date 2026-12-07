"""8-2·8-5 초대 링크 조립 (FRONTEND_BASE_URL 끝 `/` 유무와 관계없이 같은 링크)과 FRONTEND_BASE_URL 형식 검사."""

from unittest.mock import patch

import pytest
from pydantic import ValidationError

from app.core import config, default_logger
from app.core.config import FRONTEND_BASE_URL_ERROR, Config, Env
from app.services.pair_invite_url import invite_url

TEST_CODE = "Xk3abc_-9"
DEFAULT_BASE_URL = "http://localhost:5173/"


def make_config(base_url: str) -> Config:
    return Config(_env_file=None, ENV=Env.LOCAL, FRONTEND_BASE_URL=base_url)  # type: ignore[call-arg]


@pytest.mark.parametrize("base_url", ["http://pair2care.test", "http://pair2care.test/"])
def test_invite_url_has_single_slash(base_url: str) -> None:
    with patch.object(config, "FRONTEND_BASE_URL", base_url):
        assert invite_url(TEST_CODE) == f"http://pair2care.test/invite/{TEST_CODE}"


def test_omitted_base_url_is_local_frontend(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FRONTEND_BASE_URL", raising=False)
    assert Config(_env_file=None).FRONTEND_BASE_URL == DEFAULT_BASE_URL  # type: ignore[call-arg]


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_base_url_falls_back_to_default(monkeypatch: pytest.MonkeyPatch, blank: str) -> None:
    """`.env`의 `FRONTEND_BASE_URL=`(빈 칸)은 생략과 달리 빈 문자열로 들어옴 → 기본값으로 (상대 경로 링크 방지)."""
    monkeypatch.setenv("FRONTEND_BASE_URL", blank)
    assert Config(_env_file=None).FRONTEND_BASE_URL == DEFAULT_BASE_URL  # type: ignore[call-arg]


@pytest.mark.parametrize(
    ("env", "base_url", "is_warned"),
    [
        (Env.PROD, DEFAULT_BASE_URL, True),  # 배포인데 .env에 값을 안 넣음 → localhost 링크가 나감
        (Env.LOCAL, DEFAULT_BASE_URL, False),
        (Env.PROD, "http://pair2care.test/", False),
    ],
)
def test_warns_only_when_deployed_with_default_base_url(env: Env, base_url: str, is_warned: bool) -> None:
    """경고 로그만 남기고 링크는 그대로 만듦 (요청을 막지 않음)."""
    with (
        patch.object(config, "ENV", env),
        patch.object(config, "FRONTEND_BASE_URL", base_url),
        patch.object(default_logger, "warning") as warning,
    ):
        assert invite_url(TEST_CODE) == f"{base_url.rstrip('/')}/invite/{TEST_CODE}"
    assert warning.called is is_warned


@pytest.mark.parametrize(
    ("base_url", "expected"),
    [
        ("http://localhost:5173/", "http://localhost:5173/"),
        ("https://example.com", "https://example.com"),
        ("http://192.0.2.10", "http://192.0.2.10"),  # 문서용 예약 IP (지금 배포는 IP·HTTP)
        ("http://192.0.2.10:8080/", "http://192.0.2.10:8080/"),
        ("http://[2001:db8::1]:8000/", "http://[2001:db8::1]:8000/"),
        ("  https://example.com/  ", "https://example.com/"),  # 앞뒤 공백만 지움
        ("https://example.com/app/", "https://example.com/app/"),  # 경로는 그대로 받음 ({값}/invite/{코드})
    ],
)
def test_valid_base_url_is_kept(base_url: str, expected: str) -> None:
    assert make_config(base_url).FRONTEND_BASE_URL == expected


@pytest.mark.parametrize(
    "base_url",
    [
        "example.com",  # scheme 없음
        "//example.com",
        "ftp://example.com",  # 지원하지 않는 scheme
        "javascript:alert(1)",
        "http://",  # 호스트 없음
        "http:///invite",
        "http://example.com:99999",  # 잘못된 포트
        "http://example.com:abc",
        "http://example.com:",
        "http://example.com:0",
        "http://user:pw-secret@example.com/",  # 인증정보
        "http://user@example.com",
        "http://example.com/?ref=1",  # 쿼리
        "http://example.com/?",
        "http://example.com/#top",  # fragment
        "http://example.com/#",
        "http://exa mple.com/",  # 중간 공백
        "http://999.999.999.999",  # 잘못된 IP
        "http://bad%zz.example",  # 잘못된 퍼센트 인코딩
        "http://example.com\\oops",  # 역슬래시 (그대로 두면 /oops로 바뀌어 통과됨)
        "http://ex\x00ample.com",  # 제어문자
        "http://example.com\x7f",
        "http://example.com/a\x01b",  # 경로의 제어문자 (HttpUrl은 %01로 바꿔 통과시킴)
        "http://[::1",  # urlsplit 자체가 ValueError
    ],
)
def test_invalid_base_url_is_rejected_without_echoing_it(base_url: str) -> None:
    """잘못된 값은 기본값으로 조용히 바꾸지 않고 설정 오류. 오류 문구에 입력값(인증정보일 수 있음)을 넣지 않음."""
    with pytest.raises(ValidationError) as raised:
        make_config(base_url)
    assert FRONTEND_BASE_URL_ERROR in str(raised.value)  # 어떤 이유든 같은 문구
    assert base_url.strip() not in str(raised.value)
