"""7장 대시보드 계산 (DB 없이 도는 순수 테스트)."""

import math
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Any

from app.models.health_logs import HealthLog, HealthLogType
from app.models.health_profiles import SurveyKind
from app.models.risk_predictions import Disease, PredictionMethod, RiskLevel, RiskPrediction
from app.services.dashboard_rules import (
    average,
    bucket_logs,
    build_risk_trend,
    choose_priority_disease,
    rate_two_decimals,
    round1,
    summarize_challenges,
    summarize_week_logs,
    summarize_week_meals,
    was_running_in_week,
)
from app.services.health_log_rules import KST


def prediction(
    row_id: int, disease: Disease, when: datetime, score: int | None = 34, **overrides: Any
) -> RiskPrediction:
    values: dict[str, Any] = {
        "id": row_id,
        "user_id": 1,
        "health_profile_id": 1,
        "disease": disease,
        "method": PredictionMethod.MODEL,
        "score": score,
        "level": RiskLevel.CAUTION,
        "input_snapshot": {},
        "created_at": when,
    }
    values.update(overrides)
    return RiskPrediction(**values)


def log(row_id: int, log_type: HealthLogType, when: datetime, value: str, value2: str | None = None) -> HealthLog:
    return HealthLog(
        id=row_id,
        user_id=1,
        log_type=log_type,
        value=Decimal(value),
        value2=Decimal(value2) if value2 else None,
        measured_at=when,
        created_at=when,
    )


def kst(day: int, hour: int = 9) -> datetime:
    return datetime(2026, 11, day, hour, tzinfo=KST)  # 11/16(월)~22(일), 11/23(월)~29(일)


def test_trend_last_model_row_per_week_with_criteria_level() -> None:
    rows = [
        prediction(1, Disease.DIABETES, kst(17), score=40, level=RiskLevel.CAUTION),
        prediction(2, Disease.DIABETES, kst(19), score=37),  # 같은 주 마지막
        prediction(
            3, Disease.DIABETES, kst(19, 10), score=None, method=PredictionMethod.CHECKUP_CRITERIA, level=RiskLevel.HIGH
        ),
        prediction(4, Disease.DIABETES, kst(24), score=30),
        prediction(5, Disease.HYPERTENSION, kst(24), score=21, level=RiskLevel.LOW),
    ]

    series = build_risk_trend(rows, managed_diseases=[])

    diabetes, hypertension = series
    assert [(p["week_start"], p["score"], p["prediction_id"], p["criteria_level"]) for p in diabetes["points"]] == [
        ("2026-11-16", 37, 2, "HIGH"),
        ("2026-11-23", 30, 4, None),
    ]
    assert hypertension == {
        "disease": "HYPERTENSION",
        "managed": False,
        "points": [
            {
                "week_start": "2026-11-23",
                "score": 21,
                "level": "LOW",
                "prediction_id": 5,
                "criteria_level": None,
                "survey_kind": None,
                "health_age": None,
            }
        ],
    }


def test_trend_hides_criteria_older_than_last_model_row_in_week() -> None:
    # 검진 저장으로 MODEL+기준표 → 같은 주에 최근 검진을 지워서 기준표 없이 다시 예측 (#103)
    rows = [
        prediction(1, Disease.DIABETES, kst(17), score=40),
        prediction(
            2, Disease.DIABETES, kst(17), score=None, method=PredictionMethod.CHECKUP_CRITERIA, level=RiskLevel.HIGH
        ),
        prediction(3, Disease.DIABETES, kst(18), score=35),
    ]

    diabetes, _ = build_risk_trend(rows, managed_diseases=[])

    assert [(p["prediction_id"], p["criteria_level"]) for p in diabetes["points"]] == [(3, None)]


def test_trend_managed_disease_has_no_points_and_both_diseases_always_listed() -> None:
    series = build_risk_trend([prediction(1, Disease.HYPERTENSION, kst(17))], managed_diseases=[Disease.HYPERTENSION])

    assert series == [
        {"disease": "DIABETES", "managed": False, "points": []},
        {"disease": "HYPERTENSION", "managed": True, "points": []},
    ]


def test_trend_week_is_kst_monday() -> None:
    # 11/22(일) 23:30 KST = 11/22 14:30 UTC → 11/16 주. UTC로 주를 나누면 안 됨
    series = build_risk_trend([prediction(1, Disease.DIABETES, kst(22, 23))], managed_diseases=[])

    assert series[0]["points"][0]["week_start"] == "2026-11-16"


def test_bucket_day_averages_each_side_of_blood_pressure() -> None:
    rows = [
        log(1, HealthLogType.BLOOD_PRESSURE, kst(18, 7), "130", "82"),
        log(2, HealthLogType.BLOOD_PRESSURE, kst(18, 21), "133", "84"),
        log(3, HealthLogType.BLOOD_PRESSURE, kst(19, 7), "128", "80"),
    ]

    points = bucket_logs(rows, HealthLogType.BLOOD_PRESSURE, "day")

    assert points == [
        {"date": "2026-11-18", "value": 131.5, "value2": 83.0, "count": 2},
        {"date": "2026-11-19", "value": 128.0, "value2": 80.0, "count": 1},
    ]


def test_bucket_week_and_raw() -> None:
    rows = [log(1, HealthLogType.WEIGHT, kst(17), "70.4"), log(2, HealthLogType.WEIGHT, kst(24), "69.9")]

    assert bucket_logs(rows, HealthLogType.WEIGHT, "week") == [
        {"date": "2026-11-16", "value": 70.4, "value2": None, "count": 1},
        {"date": "2026-11-23", "value": 69.9, "value2": None, "count": 1},
    ]
    raw = bucket_logs(rows, HealthLogType.WEIGHT, "raw")
    assert raw[0] == {"measured_at": "2026-11-17T09:00:00+09:00", "value": 70.4, "value2": None, "count": 1}


def test_round_half_up() -> None:
    assert round1(Decimal("131.25")) == 131.3  # 파이썬 round는 131.2
    assert round1(Decimal("6120")) == 6120.0


def test_average_of_nothing_is_none() -> None:
    # 값이 하나도 없으면 0이 아니라 null (화면은 "기록 없음"으로 보여 줌)
    assert average([]) is None
    assert average([Decimal("131"), Decimal("132")]) == 131.5


def test_priority_managed_first_then_level_then_score() -> None:
    low_diabetes = prediction(1, Disease.DIABETES, kst(24), score=50, level=RiskLevel.CAUTION)
    high_hypertension = prediction(2, Disease.HYPERTENSION, kst(24), score=40, level=RiskLevel.HIGH)
    caution_hypertension = prediction(3, Disease.HYPERTENSION, kst(24), score=55, level=RiskLevel.CAUTION)

    assert choose_priority_disease([low_diabetes], [Disease.HYPERTENSION]) == Disease.HYPERTENSION
    assert choose_priority_disease([low_diabetes, high_hypertension], []) == Disease.HYPERTENSION  # 단계 먼저
    assert choose_priority_disease([low_diabetes, caution_hypertension], []) == Disease.HYPERTENSION  # 점수
    same = prediction(4, Disease.HYPERTENSION, kst(24), score=50, level=RiskLevel.CAUTION)
    assert choose_priority_disease([low_diabetes, same], []) == Disease.DIABETES  # 같으면 당뇨 먼저
    assert choose_priority_disease([], []) is None


def test_week_summary_per_type() -> None:
    rows = [
        log(1, HealthLogType.BLOOD_PRESSURE, kst(24, 7), "130", "82"),
        log(2, HealthLogType.BLOOD_PRESSURE, kst(25, 7), "133", "85"),
        log(3, HealthLogType.STEPS, kst(24, 21), "6000"),
        log(4, HealthLogType.STEPS, kst(25, 21), "6240"),
        log(5, HealthLogType.ALCOHOL, kst(24, 22), "2"),
        log(6, HealthLogType.ALCOHOL, kst(26, 22), "3.5"),
        log(7, HealthLogType.WALK_DAYS, kst(23, 0), "3"),  # 주간 기록은 요약에서 뺌
    ]

    summary = summarize_week_logs(rows)

    assert summary == {
        "BLOOD_PRESSURE": {
            "count": 2,
            "avg_value": 131.5,
            "avg_value2": 83.5,
            "last_measured_at": "2026-11-25T07:00:00+09:00",
        },
        "ALCOHOL": {"count": 2, "avg_value": 2.8, "total_value": 5.5, "last_measured_at": "2026-11-26T22:00:00+09:00"},
        "STEPS": {"days_logged": 2, "avg_value": 6120.0},
    }


def test_trend_point_carries_survey_kind_for_edit_label() -> None:
    # 마이에서 고친 설문(EDIT)으로 다시 계산한 점은 화면이 "수정"으로 표시 (정할 것 1번)
    row = prediction(1, Disease.DIABETES, kst(17))
    row.health_profile_id = 7

    diabetes, _ = build_risk_trend([row], managed_diseases=[], kind_by_profile_id={7: SurveyKind.EDIT})
    unknown, _ = build_risk_trend([row], managed_diseases=[])

    assert diabetes["points"][0]["survey_kind"] == "EDIT"
    assert unknown["points"][0]["survey_kind"] is None


MONDAY = date(2026, 11, 23)


def test_summarize_challenges_caps_each_at_target() -> None:
    # 걷기 목표 3에 4번 체크 → 3만 셈, 물 마시기 목표 2에 1번 → 1 (8-11과 같은 filled)
    walk = [MONDAY + timedelta(days=d) for d in (0, 1, 2, 3)]
    water = [MONDAY + timedelta(days=4)]
    assert summarize_challenges([(3, walk), (2, water)], MONDAY) == {
        "achieved_checks": 4,
        "target_checks": 5,
        "achievement_rate": 0.8,
    }


def test_summarize_challenges_ignores_other_weeks_and_none_without_challenge() -> None:
    last_week = [MONDAY - timedelta(days=1)]
    assert summarize_challenges([(3, last_week)], MONDAY) == {
        "achieved_checks": 0,
        "target_checks": 3,
        "achievement_rate": 0.0,
    }
    assert summarize_challenges([], MONDAY) is None  # ACTIVE 챌린지가 없으면 카드 숨김


def test_rate_matches_screen_percent_on_half() -> None:
    # 23/40 = 57.5% → 화면(#172, 곱하기 먼저 반올림)과 같은 58%. round(23 / 40, 2)였으면 0.57 (11/30 지연 제안)
    assert rate_two_decimals(23, 40) == 0.58
    assert rate_two_decimals(1, 8) == 0.13  # 12.5% → 13%
    assert rate_two_decimals(2, 7) == 0.29
    assert rate_two_decimals(0, 3) == 0.0
    assert rate_two_decimals(3, 3) == 1.0
    assert rate_two_decimals(0, 0) == 0.0
    for total in range(1, 50):
        for achieved in range(total + 1):
            # 화면 계산 Math.round(filled * 100 / target)를 분수로 정확히: floor(x + 1/2)
            screen_percent = math.floor(Fraction(achieved * 100, total) + Fraction(1, 2))
            assert round(rate_two_decimals(achieved, total) * 100) == screen_percent


def test_risk_trend_point_has_health_age_from_given_function() -> None:
    # 점마다 그 MODEL 행의 건강 나이 (서비스가 5-2와 같은 explain_of를 넘김), 함수가 없으면 null
    rows = [prediction(1, Disease.DIABETES, kst(17))]
    with_age, _ = build_risk_trend(rows, managed_diseases=[], health_age_of=lambda row: {"decade": 60, "row": row.id})
    without_age, _ = build_risk_trend(rows, managed_diseases=[])

    assert with_age["points"][0]["health_age"] == {"decade": 60, "row": 1}
    assert without_age["points"][0]["health_age"] is None


def test_week_meals_average_of_logged_days() -> None:
    # 7-3 meal (REQ-DASH-004): 기록한 날마다 하루 합계(10-3 daily_total) → 그 평균, null 값은 0으로 더함
    rows = [
        (kst(17), {"kcal": 500.0, "sodium_mg": 1200.0, "sugar_g": 12.0}),
        (kst(17).replace(hour=19), {"kcal": 700.0, "sodium_mg": None}),  # 같은 날 저녁, 나트륨·당류 정보 없음
        (kst(19), {"kcal": 450.0, "sodium_mg": 1000.05, "sugar_g": 7.3}),
    ]
    # 17일 1200kcal·1200mg·12g, 19일 450kcal·1000.05mg·7.3g → 2일 평균 825.0, 1100.025 → 1100.0 (0.05 미만이라 내림), 9.65 → 9.7
    assert summarize_week_meals(rows) == {
        "days_logged": 2,
        "kcal_avg": 825.0,
        "sodium_avg_mg": 1100.0,
        "sugar_avg_g": 9.7,  # 당뇨 식단 줄용 (#359 후속)
    }
    assert summarize_week_meals([]) is None
    # 날짜는 KST 기준 (UTC로 전날 밤 15시 = KST 당일 0시)
    utc_midnight = datetime(2026, 11, 16, 15, tzinfo=UTC)
    same_day = summarize_week_meals([(utc_midnight, {"kcal": 100}), (kst(17), {"kcal": 300})])
    assert same_day is not None
    assert same_day["days_logged"] == 1


def test_was_running_in_week_keeps_challenges_ended_on_or_after_monday() -> None:
    # api.md 7-3 · 8-9 : 그 주 월요일 이후에 끝났으면 그 주까지는 넣음 (월~끝난 날 체크는 진짜 기록, #354)
    assert was_running_in_week(None, MONDAY)  # 끝나는 날 없음
    assert was_running_in_week(MONDAY, MONDAY)  # 그 주 월요일에 끝남
    assert was_running_in_week(MONDAY + timedelta(days=2), MONDAY)  # 그 주 수요일에 끝남
    assert not was_running_in_week(MONDAY - timedelta(days=1), MONDAY)  # 지난주 일요일에 끝남
