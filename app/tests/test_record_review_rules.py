"""챗봇 "기록 돌아보기" Tool에 넘길 서버 계산 (12/8 건강 도우미 챗봇 가드레일 규칙표, 최현영 영역).

숫자와 판정은 서버가 정하고 LLM은 문장만 씀. 메모는 다루지 않음. DB 없이 도는 순수 함수 테스트.
"""

from datetime import date, datetime
from decimal import Decimal

from app.models.health_logs import HealthLog, HealthLogType
from app.services.dashboard_rules import summarize_week_logs
from app.services.health_log_rules import KST
from app.services.record_review_rules import (
    compare_weeks,
    count_severe_blood_pressure,
    is_severe_blood_pressure,
    missing_days,
)

WEEK_START = date(2026, 11, 23)  # 월요일


def log(log_type: HealthLogType, day: int, value: str, value2: str | None = None, hour: int = 9) -> HealthLog:
    when = datetime(2026, 11, day, hour, tzinfo=KST)
    return HealthLog(
        id=day * 100 + hour,
        user_id=1,
        log_type=log_type,
        value=Decimal(value),
        value2=Decimal(value2) if value2 else None,
        measured_at=when,
        created_at=when,
    )


# ───── 혈압 180/120 이상 (검진 SEVERE와 같은 기준, #291 화면 카드와 같은 값) ─────


def test_severe_blood_pressure_uses_checkup_severe_band() -> None:
    assert is_severe_blood_pressure(Decimal(180), Decimal(90))  # 수축기만 180
    assert is_severe_blood_pressure(Decimal(150), Decimal(120))  # 이완기만 120
    assert not is_severe_blood_pressure(Decimal(179), Decimal(119))  # 경계 바로 아래
    assert not is_severe_blood_pressure(Decimal(185), None)  # 이완기 없는 행은 세지 않음 (혈압은 둘 다 필수라 방어용)


def test_count_severe_only_blood_pressure_rows() -> None:
    rows = [
        log(HealthLogType.BLOOD_PRESSURE, 23, "182", "95"),
        log(HealthLogType.BLOOD_PRESSURE, 24, "130", "85"),
        log(HealthLogType.BLOOD_PRESSURE, 25, "140", "121", hour=21),
        log(HealthLogType.BLOOD_GLUCOSE, 25, "190"),  # 혈당 190은 혈압이 아님
    ]
    assert count_severe_blood_pressure(rows) == 2


# ───── 기록 빠진 날 (그 주 월요일 ~ 오늘, 미래 날짜는 셈하지 않음) ─────


def test_missing_days_until_today_only() -> None:
    rows = [log(HealthLogType.STEPS, 23, "6000"), log(HealthLogType.STEPS, 25, "7000")]
    today = date(2026, 11, 26)  # 목요일 → 월~목만 봄
    assert missing_days(rows, HealthLogType.STEPS, WEEK_START, today) == [date(2026, 11, 24), date(2026, 11, 26)]


def test_missing_days_past_week_sees_whole_week_and_other_types_ignored() -> None:
    rows = [
        log(HealthLogType.BLOOD_PRESSURE, 23, "130", "85"),
        log(HealthLogType.BLOOD_PRESSURE, 23, "128", "84", hour=21),  # 하루 두 번 재도 하루로 셈
        log(HealthLogType.STEPS, 24, "5000"),  # 다른 종류는 안 셈
    ]
    today = date(2026, 12, 8)  # 지난 주차를 볼 때는 일요일까지 7일
    missing = missing_days(rows, HealthLogType.BLOOD_PRESSURE, WEEK_START, today)
    assert len(missing) == 6 and date(2026, 11, 23) not in missing and missing[-1] == date(2026, 11, 29)


def test_missing_days_future_week_is_empty() -> None:
    assert missing_days([], HealthLogType.STEPS, WEEK_START, date(2026, 11, 22)) == []


# ───── 지난주 대비 (방향만 서버가 정함, 좋다/나쁘다는 정하지 않음) ─────


def test_compare_weeks_direction_and_unsigned_difference() -> None:
    # 차이는 부호 없이, 방향은 direction으로만 (LLM이 "3 낮아졌어요"라고 써도 숫자 검사에 안 걸리게, #314 리뷰)
    this_week = summarize_week_logs(
        [log(HealthLogType.BLOOD_PRESSURE, 30, "128", "82"), log(HealthLogType.STEPS, 30, "7000")]
    )
    last_week = summarize_week_logs(
        [log(HealthLogType.BLOOD_PRESSURE, 23, "131", "82"), log(HealthLogType.STEPS, 23, "7000")]
    )

    result = compare_weeks(this_week, last_week)

    assert result["BLOOD_PRESSURE"] == {
        "systolic": {"direction": "DOWN", "difference": 3.0},
        "diastolic": {"direction": "SAME", "difference": 0.0},
    }
    assert result["STEPS"] == {"average": {"direction": "SAME", "difference": 0.0}}


def test_compare_weeks_sum_types_use_weekly_total() -> None:
    # 음주, 운동은 평균 대신 주간 합계 (적게 마셨지만 자주 마시면 평균만으로는 방향이 반대로 나옴, #314 지연 리뷰)
    this_week = summarize_week_logs(
        [log(HealthLogType.ALCOHOL, 30, "1", hour=hour) for hour in (12, 19, 22)]
    )  # 합계 3잔, 평균 1잔
    last_week = summarize_week_logs([log(HealthLogType.ALCOHOL, 23, "2")])  # 합계 2잔, 평균 2잔

    assert compare_weeks(this_week, last_week)["ALCOHOL"] == {"total": {"direction": "UP", "difference": 1.0}}


def test_compare_weeks_only_types_logged_in_both_weeks() -> None:
    this_week = summarize_week_logs([log(HealthLogType.WEIGHT, 30, "70.4")])
    last_week = summarize_week_logs([log(HealthLogType.STEPS, 23, "5000")])
    assert compare_weeks(this_week, last_week) == {}  # 한쪽에만 있으면 비교 안 함 (지어내지 않음)


def test_compare_weeks_rounds_half_up_to_one_decimal() -> None:
    this_week = summarize_week_logs([log(HealthLogType.WEIGHT, 30, "70.45")])
    last_week = summarize_week_logs([log(HealthLogType.WEIGHT, 23, "70.0")])
    assert compare_weeks(this_week, last_week)["WEIGHT"] == {"average": {"direction": "UP", "difference": 0.5}}
