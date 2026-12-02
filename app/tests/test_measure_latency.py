"""scripts/measure_latency.py 집계 (DB·서버 없이 도는 순수 테스트)."""

from datetime import date

import httpx

from scripts.measure_latency import (
    DemoIds,
    Result,
    detail_of,
    is_error,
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


def test_detail_targets_only_when_demo_has_rows() -> None:
    empty = DemoIds(prediction_id=1, checkup_id=None, profile_id=None, challenge_id=None)
    full = DemoIds(prediction_id=1, checkup_id=2, profile_id=3, challenge_id=4)
    today = date(2026, 12, 2)

    empty_paths = {t.path for t in team_read_targets(empty, "pw") + read_targets(today, empty)}
    full_paths = {t.path for t in team_read_targets(full, "pw") + read_targets(today, full)}

    assert full_paths - empty_paths == {
        "/api/v1/checkup-records/2",
        "/api/v1/health-profiles/3",
        "/api/v1/challenges/4",
    }
    assert "/api/v1/risk-predictions/1" in empty_paths


def test_detail_of_only_reads_string_detail_from_object_body() -> None:
    def response(**kwargs: object) -> httpx.Response:
        return httpx.Response(404, **kwargs)  # type: ignore[arg-type]

    assert detail_of(response(json={"detail": "저장된 오늘의 추천이 없어요."})) == "저장된 오늘의 추천이 없어요."
    assert detail_of(response(json=None)) is None  # null 본문
    assert detail_of(response(json=[])) is None  # 배열 본문
    assert detail_of(response(json={"detail": [{"msg": "x"}]})) is None  # 422식 detail
    assert detail_of(response(text="Not Found")) is None  # JSON 아님
