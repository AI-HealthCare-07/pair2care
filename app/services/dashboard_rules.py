"""7장 대시보드 계산 (api.md 7-1~7-3). DB 없이 쓰는 순수 함수."""

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final

from app.models.health_logs import HealthLog, HealthLogType
from app.models.health_profiles import SurveyKind
from app.models.risk_predictions import Disease, PredictionMethod, RiskLevel, RiskPrediction
from app.services.challenge_progress import week_progress
from app.services.health_log_rules import KST, RULES

DISEASE_ORDER: Final = (Disease.DIABETES, Disease.HYPERTENSION)
LEVEL_RANK: Final = {RiskLevel.LOW: 0, RiskLevel.CAUTION: 1, RiskLevel.HIGH: 2}
# 주간 합계가 의미 있는 기록 (한 주에 몇 잔·몇 분)
SUM_TYPES: Final = frozenset({HealthLogType.ALCOHOL, HealthLogType.EXERCISE})


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def kst_date(value: datetime) -> date:
    return value.astimezone(KST).date()


def round1(value: Decimal) -> float:
    """평균은 소수 첫째 자리, 0.05는 올림 (파이썬 round의 짝수 반올림을 쓰지 않음)."""
    return float(value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def average(values: Sequence[Decimal]) -> float | None:
    if not values:
        return None
    return round1(sum(values, Decimal(0)) / len(values))


def is_newer(row: RiskPrediction, other: RiskPrediction) -> bool:
    return (row.created_at, row.id) > (other.created_at, other.id)


# ---------- 7-1 위험도 추이 ----------


def build_risk_trend(
    rows: Iterable[RiskPrediction],
    managed_diseases: Sequence[Disease],
    kind_by_profile_id: Mapping[int, SurveyKind] | None = None,
    health_age_of: Callable[[RiskPrediction], dict[str, Any] | None] | None = None,
) -> list[dict[str, Any]]:
    """질환별 주(월~일, KST)마다 마지막 MODEL 예측 1개. 그 주 마지막 기준표 판정은 criteria_level로.

    기준표 행이 그 주 마지막 MODEL 행보다 오래됐으면 지난 판정이라 null (5-2 pick_latest_rows와 같은 규칙,
    가장 최근 검진을 지웠거나 1년이 지나 기준표 없이 다시 예측한 경우).

    관리 중(최근 설문에서 진단 "예")이면 points는 비움 → 화면은 "관리 중" 카드. 예측이 없는 주는 점을 뺌.
    survey_kind: 그 점을 계산한 설문의 종류 (EDIT면 화면이 "수정"으로 표시, 정할 것 1번).
    health_age: 그 점(MODEL 행)의 건강 나이, 5-2와 같은 계산 (12/1, "가입 때 60대 → 지금 50대"를 추이에서 보이게).
    health_age_of가 없으면 null.
    """
    last_model: dict[tuple[Disease, date], RiskPrediction] = {}
    last_criteria: dict[tuple[Disease, date], RiskPrediction] = {}
    for row in rows:
        key = (row.disease, monday_of(kst_date(row.created_at)))
        target = last_model if row.method == PredictionMethod.MODEL else last_criteria
        current = target.get(key)
        if current is None or is_newer(row, current):
            target[key] = row

    series = []
    for disease in DISEASE_ORDER:
        is_managed = disease in managed_diseases
        points = []
        if not is_managed:
            weeks = sorted(week for (row_disease, week) in last_model if row_disease == disease)
            for week in weeks:
                model_row = last_model[(disease, week)]
                criteria_row = last_criteria.get((disease, week))
                if criteria_row is not None and is_newer(model_row, criteria_row):
                    criteria_row = None
                points.append(
                    {
                        "week_start": week.isoformat(),
                        "score": model_row.score,
                        "level": model_row.level.value,
                        "prediction_id": model_row.id,
                        "criteria_level": criteria_row.level.value if criteria_row else None,
                        "survey_kind": survey_kind_of(model_row, kind_by_profile_id or {}),
                        "health_age": health_age_of(model_row) if health_age_of else None,
                    }
                )
        series.append({"disease": disease.value, "managed": is_managed, "points": points})
    return series


# ---------- 7-2 항목별 그래프 ----------


def bucket_logs(rows: Sequence[HealthLog], log_type: HealthLogType, bucket: str) -> list[dict[str, Any]]:
    """raw: 그대로 / day·week: 평균 (혈압은 수축기·이완기 각각). 오래된 순."""
    has_value2 = RULES[log_type].value2 is not None
    if bucket == "raw":
        return [
            {
                "measured_at": row.measured_at.astimezone(KST).isoformat(),
                "value": round1(row.value),
                "value2": round1(row.value2) if row.value2 is not None else None,
                "count": 1,
            }
            for row in rows
        ]

    groups: dict[date, list[HealthLog]] = defaultdict(list)
    for row in rows:
        day = kst_date(row.measured_at)
        groups[monday_of(day) if bucket == "week" else day].append(row)
    return [
        {
            "date": key.isoformat(),
            "value": average([row.value for row in groups[key]]),
            "value2": average([row.value2 for row in groups[key] if row.value2 is not None]) if has_value2 else None,
            "count": len(groups[key]),
        }
        for key in sorted(groups)
    ]


# ---------- 7-3 요약 카드 ----------


def choose_priority_disease(
    latest_rows: Sequence[RiskPrediction], managed_diseases: Sequence[Disease]
) -> Disease | None:
    """먼저 보여줄 질환: 관리 중이면 그 질환 → 아니면 단계가 높은 쪽 → 같으면 점수가 높은 쪽 → 같으면 당뇨 먼저."""
    for disease in DISEASE_ORDER:
        if disease in managed_diseases:
            return disease
    if not latest_rows:
        return None
    best = max(
        latest_rows,
        key=lambda row: (LEVEL_RANK[row.level], row.score or 0, -DISEASE_ORDER.index(row.disease)),
    )
    return best.disease


def summarize_week_logs(rows: Sequence[HealthLog]) -> dict[str, Any]:
    """이번 주 일일 기록 요약. 기록이 없는 종류는 뺌.

    - 걸음 수·컨디션(하루 1행): days_logged, avg_value
    - 나머지: count, avg_value, (혈압) avg_value2, last_measured_at, (음주·운동) total_value
    """
    by_type: dict[HealthLogType, list[HealthLog]] = defaultdict(list)
    for row in rows:
        if not RULES[row.log_type].is_weekly:
            by_type[row.log_type].append(row)

    summary: dict[str, Any] = {}
    for log_type in HealthLogType:
        group = by_type.get(log_type)
        if not group:
            continue
        values = [row.value for row in group]
        if RULES[log_type].is_once_a_day:
            summary[log_type.value] = {"days_logged": len(group), "avg_value": average(values)}
            continue
        item: dict[str, Any] = {"count": len(group), "avg_value": average(values)}
        if RULES[log_type].value2 is not None:
            item["avg_value2"] = average([row.value2 for row in group if row.value2 is not None])
        if log_type in SUM_TYPES:
            item["total_value"] = round1(sum(values, Decimal(0)))
        item["last_measured_at"] = max(row.measured_at for row in group).astimezone(KST).isoformat()
        summary[log_type.value] = item
    return summary


def summarize_exercise_kcal(kcal_values: Sequence[int | None]) -> dict[str, Any]:
    """7-3 운동 칼로리 (6-0-1): 기록마다 반올림한 값(6-2 목록 값)의 합과 그 기록 수. 낼 수 있는 기록이 없으면 null, 0."""
    counted = [kcal for kcal in kcal_values if kcal is not None]
    return {"estimated_kcal": sum(counted) if counted else None, "kcal_log_count": len(counted)}


def survey_kind_of(row: RiskPrediction, kind_by_profile_id: Mapping[int, SurveyKind]) -> str | None:
    # 모델 초기화 없이 만든 행(순수 테스트)엔 FK id 속성이 없을 수 있어서 getattr
    kind = kind_by_profile_id.get(getattr(row, "health_profile_id", None) or 0)
    return kind.value if kind else None


def was_running_in_week(ended_on: date | None, week_start: date) -> bool:
    """7-3 challenge 대상: 그 주에 진행 중이던 챌린지인지 (api.md 7-3 · 8-9 "진행 중 / 지난 챌린지 나누기", #354).

    끝난 날이 그 주 월요일 이후면 넣음 → 주 중간에 끝난 챌린지도 그 주까지는 들어감 (월~끝난 날 체크는 진짜 기록).
    끝난 날은 8-8 end의 ended_at 날짜, 없으면 ends_on. 끝나는 날이 없으면 계속 진행 중.
    """
    return ended_on is None or ended_on >= week_start


def summarize_challenges(goals: Sequence[tuple[int, Sequence[date]]], week_start: date) -> dict[str, Any] | None:
    """7-3 challenge: (개인 목표, 그 주 체크 날짜) 목록 → Σ filled ÷ Σ target (8-11과 같은 계산, api.md 7-3).

    filled = min(체크 수, 목표)라 목표를 넘긴 체크는 안 더함. ACTIVE 챌린지가 없으면 None (화면은 카드 숨김).
    """
    if not goals:
        return None
    achieved = sum(week_progress(dates, week_start, target)[1] for target, dates in goals)
    total = sum(target for target, _ in goals)
    return {"achieved_checks": achieved, "target_checks": total, "achievement_rate": rate_two_decimals(achieved, total)}


def rate_two_decimals(achieved: int, total: int) -> float:
    """정수로 % 반올림(0.5 올림) 뒤 ÷100. 화면이 rate × 100을 써도 체크 수로 계산한 %(#172)와 같게.

    round(23 / 40, 2)는 부동소수점 때문에 0.57(57%)이 되지만 화면은 58% → 1%p 어긋남 (11/30 지연 제안).
    """
    if total <= 0:
        return 0.0
    percent = (achieved * 200 + total) // (total * 2)  # = round_half_up(achieved * 100 / total)
    return percent / 100


# 당류는 기록 탭 맞춤 카드의 당뇨 식단 줄용 (#359 후속). 고혈압은 나트륨, 당뇨는 당류만 (10-9 focus의 탄수화물은 7-3에 없음)
MEAL_SUMMARY_KEYS: Final = (("kcal", "kcal_avg"), ("sodium_mg", "sodium_avg_mg"), ("sugar_g", "sugar_avg_g"))


def summarize_week_meals(rows: list[tuple[datetime, Any]]) -> dict[str, Any] | None:
    """7-3 meal: 식단을 기록한 날의 하루 합계(10-3 daily_total과 같은 계산) 평균. 기록한 날이 없으면 None.

    - 하루 = eaten_at의 KST 날짜, 그날 음식을 고른 식단 nutrients 합 (값이 null이면 0으로 더함, 10-9 누적과 같음)
    - 평균은 기록한 날 수로 나눔 (안 먹은 날·안 찍은 날을 0으로 넣으면 평균이 실제보다 낮아짐)
    - 소수 첫째 자리 반올림 (0.05는 올림, 10-4 nutrients와 같음)
    """
    daily: dict[date, dict[str, Decimal]] = {}
    for eaten_at, nutrients in rows:
        day = eaten_at.astimezone(KST).date()
        totals = daily.setdefault(day, {key: Decimal("0") for key, _ in MEAL_SUMMARY_KEYS})
        for key, _ in MEAL_SUMMARY_KEYS:
            value = (nutrients or {}).get(key)
            if value is not None:
                totals[key] += Decimal(str(value))
    if not daily:
        return None
    days = len(daily)
    summary: dict[str, Any] = {"days_logged": days}
    for key, name in MEAL_SUMMARY_KEYS:
        summary[name] = round1(sum((totals[key] for totals in daily.values()), Decimal("0")) / days)
    return summary
