"""11-1에서 확인된 건강·생활 기록을 내부 검색 신호로 변환한다.

정할 것 31 (11/27): 진단 전 사용자도 후보가 열리게 예측 위험 단계를 보조 신호로 추가.
  - is_*_risk_elevated (불리언, 후보 검색용) / *_risk_level (서버 우선순위용, Claude엔 안 보냄)
  - walk_days_this_week (서버 전용, "이미 하고 있는 걸 시키지 않기" 필터용)
"""

from datetime import date, datetime, time, timedelta
from typing import Any

from app.models.health_logs import HealthLog, HealthLogType
from app.models.health_profiles import HealthProfile
from app.models.risk_predictions import Disease
from app.repositories.health_log_repository import HealthLogRepository
from app.repositories.health_profile_repository import HealthProfileRepository
from app.services.prediction.risk_signals import end_of_day, is_elevated, levels_for_profile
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


async def risk_facts(profile: HealthProfile, as_of: datetime) -> dict[str, Any]:
    """질환별 최근 예측 위험 단계 (5-2와 같은 행, 90일 이내). 예측이 없는 질환(관리 중 등)은 키 없음."""
    levels = await levels_for_profile(profile, as_of)
    facts: dict[str, Any] = {}
    for disease, prefix in ((Disease.HYPERTENSION, "hypertension"), (Disease.DIABETES, "diabetes")):
        if disease not in levels:
            continue
        facts[f"{prefix}_risk_level"] = levels[disease].value
        if is_elevated(levels, disease):
            facts[f"is_{prefix}_risk_elevated"] = True
    return facts


def profile_facts(profile: HealthProfile) -> dict[str, Any]:
    """설문 응답에서 나오는 신호 (진단 여부·흡연·음주)."""
    facts: dict[str, Any] = {
        "is_hypertension_diagnosed": profile.is_hypertension_diagnosed,
        "is_diabetes_diagnosed": profile.is_diabetes_diagnosed,
    }
    # BS3_1 일반담배, BS12_47 궐련형 전자담배: 매일 1, 가끔 2. 과거 3, 비해당(사용한 적 없음) 8 및 미확인 값은 양성 신호가 아니다.
    # BS12_2 액상형 전자담배: 최근 1달 사용 1만. 예측 점수엔 안 넣지만(v3, 12/16) 해로워서 금연 추천은 함
    if profile.smoking_current in (1, 2) or profile.heated_tobacco in (1, 2) or profile.liquid_ecig == 1:
        facts["is_current_smoker"] = True
    # BD1_11: 월 1회 정도 이상(3~6)을 음주 대처 추천 후보로 사용한다.
    if profile.alcohol_ever == 2 and profile.alcohol_frequency in (3, 4, 5, 6):
        facts["has_reported_alcohol"] = True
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
        facts["has_short_weekday_sleep"] = True
    return facts


async def gather_daily_action_facts(user_id: int, target_on: date) -> dict[str, Any]:
    """그 날짜 끝까지 한 설문·예측과 종류별 KST 이번 주/지난주 기록을 사용한다.

    기준 시각(as_of)을 한 번 정하고 설문도 한 번만 읽어서, 설문 신호와 위험 신호가 같은 설문 행을 봄 (#169 민준 리뷰).
    """
    facts: dict[str, Any] = {}
    as_of = end_of_day(target_on)  # 그날 23:59:59.999999 또는 지금 (다음 날 00:00 정각 행은 안 섞임)
    profile = await HealthProfileRepository().get_latest_as_of(user_id, as_of)
    if profile is not None:
        facts.update(profile_facts(profile))
        facts.update(await risk_facts(profile, as_of))

    current = week_start(target_on)
    # 기록 범위는 [current, end) 반열림이라 경계는 다음 날 00:00 그대로
    end = min(current + timedelta(days=7), datetime.combine(target_on + timedelta(days=1), time.min, tzinfo=KST))
    end = min(end, datetime.now(KST))
    if end <= current:
        return facts
    facts.update(await weekly_log_facts(user_id, current, end))
    return facts
