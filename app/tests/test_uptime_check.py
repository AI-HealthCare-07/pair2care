"""scripts/uptime_check.py 판단 (서버·디스코드 없이 도는 순수 테스트)."""

import http.client
from collections.abc import Callable

import pytest

from scripts import uptime_check
from scripts.uptime_check import CheckResult, State, alert_message, check_twice, previous_state

URL = "https://example.com/api/v1/health"


def fake_fetch(results: list[str | None]) -> Callable[[str], str | None]:
    """부를 때마다 results를 차례로 돌려줌. None은 성공, 글자는 실패 이유."""
    calls = iter(results)
    return lambda _url: next(calls)


def test_ok_first_time_does_not_wait() -> None:
    waits: list[float] = []
    result = check_twice(URL, fetch=fake_fetch([None]), sleep=waits.append, retry_seconds=60)
    assert result == CheckResult(is_up=True, reason=None)
    assert waits == []


def test_one_failure_then_ok_is_up() -> None:
    # 배포할 때 잠깐 끊긴 것 : 1분 뒤 다시 부르면 걸러짐
    waits: list[float] = []
    result = check_twice(URL, fetch=fake_fetch(["HTTP 502", None]), sleep=waits.append, retry_seconds=60)
    assert result.is_up
    assert waits == [60]


def test_two_failures_is_down_with_last_reason() -> None:
    result = check_twice(URL, fetch=fake_fetch(["HTTP 503", "시간 초과"]), sleep=lambda _s: None, retry_seconds=60)
    assert result == CheckResult(is_up=False, reason="시간 초과")


@pytest.mark.parametrize(
    ("previous", "is_up", "expected"),
    [
        ("up", True, None),  # 계속 정상 : 조용히
        ("down", False, None),  # 계속 멈춤 : 5분마다 또 알리지 않음
        ("up", False, "멈췄어요"),
        ("down", True, "돌아왔어요"),
        (None, True, None),  # 첫 실행이나 앞 기록을 못 읽음 : 정상이면 조용히
        (None, False, "멈췄어요"),  # 앞을 몰라도 멈춘 건 알림 (놓치는 것보다 한 번 더 받는 게 나음)
    ],
)
def test_alert_only_when_state_changes(previous: State | None, is_up: bool, expected: str | None) -> None:
    message = alert_message(previous, CheckResult(is_up=is_up, reason=None if is_up else "HTTP 503"), now="12-23 18:00")
    if expected is None:
        assert message is None
    else:
        assert message is not None and expected in message


def test_down_message_has_reason_and_time() -> None:
    message = alert_message("up", CheckResult(is_up=False, reason="HTTP 503"), now="12-23 18:00")
    assert message is not None
    assert "HTTP 503" in message and "12-23 18:00" in message


RUNS = [
    {"id": 30, "status": "in_progress", "conclusion": None},  # 지금 이 실행
    {"id": 29, "status": "completed", "conclusion": "cancelled"},  # 겹쳐서 취소된 실행은 건너뜀
    {"id": 28, "status": "completed", "conclusion": "failure"},
    {"id": 27, "status": "completed", "conclusion": "success"},
]


def test_previous_state_skips_current_and_cancelled() -> None:
    assert previous_state(RUNS, current_run_id=30) == "down"
    assert previous_state(RUNS[3:], current_run_id=30) == "up"


def test_previous_state_unknown_without_finished_runs() -> None:
    assert previous_state(RUNS[:2], current_run_id=30) is None
    assert previous_state([], current_run_id=30) is None


def test_fetch_treats_dropped_connection_as_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    # 서버가 응답 없이 연결을 끊으면 RemoteDisconnected (URLError가 아님) : 예외로 끝나지 않고 실패 이유가 나와야 1분 뒤 재시도로 감
    def _drop(*_args: object, **_kwargs: object) -> None:
        raise http.client.RemoteDisconnected("Remote end closed connection without response")

    monkeypatch.setattr(uptime_check.urllib.request, "urlopen", _drop)
    assert uptime_check.fetch_health(URL) == "연결 끊김"


class _Response:
    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *_: object) -> None:
        return None


def test_post_discord_retries_until_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    # "멈췄어요"는 다음 실행이 다시 보내 주지 않아서 같은 실행 안에서 몇 번 더 보냄
    results: list[Exception | None] = [ConnectionResetError(), http.client.RemoteDisconnected("closed"), None]
    waits: list[float] = []

    def _urlopen(*_args: object, **_kwargs: object) -> _Response:
        error = results.pop(0)
        if error is not None:
            raise error
        return _Response()

    monkeypatch.setenv("DISCORD_ALERT_WEBHOOK", "https://example.com/webhook")
    monkeypatch.setattr(uptime_check.urllib.request, "urlopen", _urlopen)
    assert uptime_check.post_discord("멈췄어요", sleep=waits.append) is True
    assert results == []
    assert len(waits) == 2


def test_post_discord_gives_up_after_three_tries(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def _urlopen(*_args: object, **_kwargs: object) -> _Response:
        calls.append(1)
        raise TimeoutError

    monkeypatch.setenv("DISCORD_ALERT_WEBHOOK", "https://example.com/webhook")
    monkeypatch.setattr(uptime_check.urllib.request, "urlopen", _urlopen)
    assert uptime_check.post_discord("멈췄어요", sleep=lambda _s: None) is False
    assert len(calls) == 3
