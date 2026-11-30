"""11-1에서 확인된 건강·생활 기록을 내부 검색 신호로 변환한다.

정할 것 31 (11/27): 진단 전 사용자도 후보가 열리게 예측 위험 단계를 보조 신호로 추가.
  - is_*_risk_elevated (불리언, 후보 검색용) / *_risk_level (서버 우선순위용, Claude엔 안 보냄)
  - walk_days_this_week (서버 전용, "이미 하고 있는 걸 시키지 않기" 필터용)
"""

from datetime import date, datetime, time, timedelta
from typing import Any

from app.models.health_logs import HealthLog, HealthLogType
from app.models.risk_predictions import Disease
from app.repositories.health_log_repository import HealthLogRepository
from app.repositories.health_profile_repository import HealthProfileRepository
from app.services.prediction.risk_signals import is_elevated, latest_risk_levels
from shared.tasks import KST


def week_start(target_on: date) -> datetime:
    monday = target_on - timedelta(days=target_on.weekday())
    return datetime.combine(monday, time.min, tzinfo=KST)


async def _weekly_record(
    repo: HealthLogRepository, user_id: int, log_type: HealthLogType, current: datetime, end: datetime
) -> HealthLog | None:
    record = await repo.find_in_range(user_id, log_type, current, end)
    if record is None:
        record = await repo.find_in_range(user_id, log_type, current - timedelta(days=7), current)
    return record


def as_of_time(target_on: date) -> datetime:
    """그 날짜 끝(KST)과 지금 중 이른 쪽. 지난 날짜 추천은 그 뒤에 한 설문·예측을 안 봄 (#169 현지 리뷰)."""
    return min(datetime.combine(target_on + timedelta(days=1), time.min, tzinfo=KST), datetime.now(KST))


async def risk_facts(user_id: int, target_on: date) -> dict[str, Any]:
    """질환별 최근 예측 위험 단계 (5-2와 같은 행, 90일 이내). 예측이 없는 질환(관리 중 등)은 키 없음."""
    levels = await latest_risk_levels(user_id, now=as_of_time(target_on))
    facts: dict[str, Any] = {}
    for disease, prefix in ((Disease.HYPERTENSION, "hypertension"), (Disease.DIABETES, "diabetes")):
        if disease not in levels:
            continue
        facts[f"{prefix}_risk_level"] = levels[disease].value
        if is_elevated(levels, disease):
            facts[f"is_{prefix}_risk_elevated"] = True
    return facts


async def profile_facts(user_id: int, target_on: date) -> dict[str, Any]:
    """그 날짜 끝까지 한 설문 중 최신 행 기준 (위험 신호와 같은 기준 시각). 설문이 없으면 빈 dict."""
    profile = await HealthProfileRepository().get_latest_as_of(user_id, as_of_time(target_on))
    if profile is None:
        return {}
    facts: dict[str, Any] = {
        "is_hypertension_diagnosed": profile.is_hypertension_diagnosed,
        "is_diabetes_diagnosed": profile.is_diabetes_diagnosed,
    }
    # BS3_1: 매일 1, 가끔 2. 과거 3, 비해당 8 및 미확인 값은 양성 신호가 아니다.
    if profile.smoking_current in (1, 2):
        facts["is_current_smoker"] = True
    # BD1_11: 월 1회 정도 이상(3~6)을 음주 대처 추천 후보로 사용한다.
    if profile.alcohol_ever == 2 and profile.alcohol_frequency in (3, 4, 5, 6):
        facts["has_reported_alcohol"] = True
    facts.update(await risk_facts(user_id, target_on))
    return facts


async def weekly_log_facts(user_id: int, current: datetime, end: datetime) -> dict[str, Any]:
    """이번 주 기록 우선, 없으면 지난주 기록. 미기록은 신호가 아님."""
    facts: dict[str, Any] = {}
    repo = HealthLogRepository()
    this_week_walk = await repo.find_in_range(user_id, HealthLogType.WALK_DAYS, current, end)
    if this_week_walk is not None:
        # 이번 주 기록만 일수로 넘김 (지난주 기록은 "이미 하고 있다"의 근거가 아님). 없으면 키 없음 ≠ 0일
        facts["walk_days_this_week"] = this_week_walk.value  # 0~7 정수인지는 clean_facts에서 검증
    walk = this_week_walk or await repo.find_in_range(
        user_id, HealthLogType.WALK_DAYS, current - timedelta(days=7), current
    )
    # 0일은 실제 응답이다. 누락값을 0으로 바꾸거나 지난주의 양성 신호로 덮지 않는다.
    if walk is not None:
        if walk.value == 0:
            facts["has_zero_walk_days"] = True
        elif 1 <= walk.value <= 7:
            facts["has_walk_days"] = True

    strength = await _weekly_record(repo, user_id, HealthLogType.STRENGTH_DAYS, current, end)
    if strength is not None and 0 <= strength.value < 2:
        facts["has_fewer_strength_days"] = True

    sleep = await _weekly_record(repo, user_id, HealthLogType.SLEEP, current, end)
    if sleep is not None and sleep.value2 is not None and 0 <= sleep.value < 7 and 0 <= sleep.value2 <= 24:
        facts["has_sleep_record"] = True
    return facts


async def gather_daily_action_facts(user_id: int, target_on: date) -> dict[str, Any]:
    """그 날짜 끝까지 한 설문·예측과 종류별 KST 이번 주/지난주 기록을 사용한다."""
    facts = await profile_facts(user_id, target_on)
    current = week_start(target_on)
    end = min(current + timedelta(days=7), as_of_time(target_on))
    if end <= current:
        return facts
    facts.update(await weekly_log_facts(user_id, current, end))
    return facts
