"""scripts/measure_latency.py 집계 (DB·서버 없이 도는 순수 테스트)."""

import asyncio
from datetime import date

import httpx

from scripts.measure_latency import (
    DemoIds,
    Result,
    Target,
    client_limits,
    detail_of,
    first_listed_id,
    is_error,
    measure,
    percentile,
    read_targets,
    report,
    summarize,
    team_read_targets,
)


def test_percentile_nearest_rank() -> None:
    values = [float(v) for v in range(1, 21)]  # 1~20

    assert percentile(values, 0.95) == 19.0
    assert percentile(values, 0.5) == 10.0
    assert percentile([5.0], 0.95) == 5.0
    # 30개면 29번째 (28.5를 내리면 느린 값 2개 중 하나를 놓침, #250)
    thirty = [1000.0] * 28 + [4000.0, 4000.0]
    assert percentile(thirty, 0.95) == 4000.0


def test_summarize_and_report_mark_slow_or_failed_api() -> None:
    fast = summarize("5-2 최근 예측", [10.0, 20.0, 30.0], errors=0)
    slow = Result("3-1 재설문 저장(+예측)", 3, 2900.0, 3100.0, 3200.0, 0)
    failed = summarize("7-3 요약 카드", [10.0], errors=1)

    table = report([fast, slow, failed])

    assert fast.p50_ms == 20.0 and fast.max_ms == 30.0
    assert "| 5-2 최근 예측 | 3 | 20 | 30 | 30 | 0 | ✅ |" in table
    assert "| 3-1 재설문 저장(+예측) | 3 | 2900 | 3100 | 3200 | 0 | ❌ |" in table
    assert "| 7-3 요약 카드 | 1 | 10 | 10 | 10 | 1 | ❌ |" in table


def test_daily_recommendation_empty_404_is_not_error_but_others_are() -> None:
    ids = DemoIds(prediction_id=1, checkup_id=None, profile_id=None, challenge_id=None)
    by_name = {t.name: t for t in team_read_targets(ids, "pw")}

    daily = by_name["11-2 오늘의 한 가지 조회"]
    assert not is_error(daily, 404, "저장된 오늘의 추천이 없어요.")  # 오늘 저장본 없음 = 정상 (api.md 11-2)
    assert is_error(daily, 404, "Not Found")  # 주소가 없어서 난 404는 오류
    assert is_error(daily, 404, None)
    assert is_error(daily, 500)
    assert is_error(by_name["2-5 내 정보"], 404)
    assert not is_error(by_name["2-2 로그인"], 200)


async def test_detail_targets_without_id_stay_in_report_as_skipped() -> None:
    """넣을 ID가 없으면 행을 빼지 않고 "대상 없음"으로 남김 (조용히 사라지지 않게)."""
    empty = DemoIds(prediction_id=None, checkup_id=None, profile_id=None, challenge_id=None)
    full = DemoIds(prediction_id=1, checkup_id=2, profile_id=3, challenge_id=4)
    today = date(2026, 12, 2)

    empty_targets = {t.name: t.path for t in team_read_targets(empty, "pw") + read_targets(today, empty)}
    full_targets = {t.name: t.path for t in team_read_targets(full, "pw") + read_targets(today, full)}

    assert empty_targets.keys() == full_targets.keys()  # 측정 행 목록은 같음
    details = {"5-3 예측 상세", "4-3 검진 한 건", "3-5 설문 한 건", "8-9 챌린지 상세"}
    assert {name for name, path in empty_targets.items() if path is None} == details
    assert full_targets["8-9 챌린지 상세"] == "/api/v1/challenges/4"

    skipped = await measure(
        httpx.AsyncClient(), next(t for t in read_targets(today, empty) if t.name == "5-3 예측 상세"), 3
    )
    assert skipped.is_skipped
    assert "| 5-3 예측 상세 | 0 | - | - | - | - | 대상 없음 |" in report([skipped])


async def test_first_listed_id_does_not_stop_on_failed_or_odd_list() -> None:
    responses = {
        "/ok": httpx.Response(200, json={"items": [{"id": 7}, {"id": 8}]}),
        "/empty": httpx.Response(200, json={"items": []}),
        "/down": httpx.Response(500, json={"detail": "unavailable"}),
        "/odd": httpx.Response(200, json=[]),
        "/latest": httpx.Response(
            200, json={"predictions": [{"id": 1, "method": "CHECKUP_CRITERIA"}, {"id": 2, "method": "MODEL"}]}
        ),
    }
    transport = httpx.MockTransport(lambda request: responses[request.url.path])

    async def run() -> list[int | None]:
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            return [
                await first_listed_id(client, "/ok"),
                await first_listed_id(client, "/empty"),
                await first_listed_id(client, "/down"),
                await first_listed_id(client, "/odd"),
                await first_listed_id(client, "/latest", "predictions", "MODEL"),
            ]

    assert await run() == [7, None, None, None, 2]


def test_detail_of_only_reads_string_detail_from_object_body() -> None:
    def response(**kwargs: object) -> httpx.Response:
        return httpx.Response(404, **kwargs)  # type: ignore[arg-type]

    assert detail_of(response(json={"detail": "저장된 오늘의 추천이 없어요."})) == "저장된 오늘의 추천이 없어요."
    assert detail_of(response(json=None)) is None  # null 본문
    assert detail_of(response(json=[])) is None  # 배열 본문
    assert detail_of(response(json={"detail": [{"msg": "x"}]})) is None  # 422식 detail
    assert detail_of(response(text="Not Found")) is None  # JSON 아님


async def test_concurrency_sends_requests_together_and_counts_all() -> None:
    # --concurrency 5: 준비 운동 1번 뒤 12번을 5·5·2개씩 동시에 → 동시에 떠 있는 요청이 최대 5개
    in_flight = 0
    peak = 0
    calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, peak, calls
        calls += 1
        number = calls
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.01)
        in_flight -= 1
        return httpx.Response(500 if number == 2 else 200, json={})  # 준비 운동 다음 첫 요청만 실패

    target = Target("2-5 내 정보", "GET", "/api/v1/users/me")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://t") as client:
        result = await measure(client, target, repeat=12, concurrency=5)

    assert calls == 13  # 준비 운동 1 + 12
    assert peak == 5
    assert (result.count, result.errors) == (11, 1)


async def test_default_is_one_at_a_time() -> None:
    in_flight = 0
    peak = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.005)
        in_flight -= 1
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://t") as client:
        await measure(client, Target("2-5 내 정보", "GET", "/api/v1/users/me"), repeat=4)

    assert peak == 1


def test_connection_limit_grows_with_concurrency() -> None:
    assert client_limits(1).max_connections == 100  # 기본값 그대로
    assert client_limits(200).max_connections == 200  # 200개 동시면 연결도 200개
