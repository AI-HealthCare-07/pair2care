"""챗봇 "기록 돌아보기" Tool에 넘길 서버 계산 (12/8 건강 도우미 챗봇 가드레일 규칙표).

숫자와 판정은 서버가 정하고 LLM은 문장만 씀. 메모는 다루지 않음(자유 입력이라 Tool로 안 넘김).
- 혈압 180/120 이상: 검진 구간 SEVERE와 같은 기준 (#291 화면 카드와 같은 값). 집 혈압에는 그 밖의 판정을 하지 않음
  (검진 기준 140/90과 가정혈압 기준이 달라서)
- 지난주 대비: 평균의 차이와 방향(UP, DOWN, SAME)만. 좋아졌다/나빠졌다는 정하지 않음
- 기록 빠진 날: 그 주 월요일부터 오늘(KST)까지, 미래 날짜는 셈하지 않음
"""

from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Final

from app.models.health_logs import HealthLog, HealthLogType
from app.services.dashboard_rules import kst_date
from app.services.prediction.checkup_bands import BloodPressureBand, diastolic_band, systolic_band

DAYS_IN_WEEK: Final = 7


def is_severe_blood_pressure(systolic: Decimal, diastolic: Decimal | None) -> bool:
    """수축기 180 이상 또는 이완기 120 이상 (검진 SEVERE). 이완기가 없으면 판단하지 않음."""
    if diastolic is None:
        return False
    return BloodPressureBand.SEVERE in (systolic_band(systolic), diastolic_band(diastolic))


def count_severe_blood_pressure(rows: Sequence[HealthLog]) -> int:
    """혈압 기록 중 180/120 이상인 횟수 (다른 종류는 안 셈)."""
    return sum(
        row.log_type == HealthLogType.BLOOD_PRESSURE and is_severe_blood_pressure(row.value, row.value2) for row in rows
    )


def missing_days(rows: Sequence[HealthLog], log_type: HealthLogType, week_start: date, today: date) -> list[date]:
    """그 주 월요일부터 오늘까지 이 종류의 기록이 하나도 없는 날 (하루 여러 번 재도 하루로 셈)."""
    logged = {kst_date(row.measured_at) for row in rows if row.log_type == log_type}
    last_day = min(today, week_start + timedelta(days=DAYS_IN_WEEK - 1))
    days = (week_start + timedelta(days=offset) for offset in range((last_day - week_start).days + 1))
    return [day for day in days if day not in logged]


def direction_of(difference: float) -> str:
    return "UP" if difference > 0 else "DOWN" if difference < 0 else "SAME"


def compare_weeks(this_week: Mapping[str, Any], last_week: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """summarize_week_logs 두 주치 → 두 주 모두 기록한 종류만 평균 차이와 방향 (혈압은 이완기도).

    한쪽 주에만 있는 종류는 비교하지 않음 (없는 값을 지어내지 않음). 차이는 소수 첫째 자리.
    """
    result: dict[str, dict[str, Any]] = {}
    for log_type, current in this_week.items():
        previous = last_week.get(log_type)
        if previous is None or current.get("avg_value") is None or previous.get("avg_value") is None:
            continue
        item = difference_item(current["avg_value"], previous["avg_value"], "")
        if current.get("avg_value2") is not None and previous.get("avg_value2") is not None:
            item |= difference_item(current["avg_value2"], previous["avg_value2"], "2")
        result[log_type] = item
    return result


def difference_item(current: float, previous: float, suffix: str) -> dict[str, Any]:
    difference = round(float(Decimal(str(current)) - Decimal(str(previous))), 1)
    return {f"direction{suffix}": direction_of(difference), f"difference{suffix}": difference}
