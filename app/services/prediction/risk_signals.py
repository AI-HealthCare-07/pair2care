"""예측 위험 단계를 다른 기능의 신호로 꺼내 쓰기 (api.md 정할 것 31·29, 11/27 결정).

추천(11-1 오늘의 한 가지)과 식단(10-9 watch)이 **같은 정의**를 쓰게 한 곳에 둠 (둘이 다른 말을 하지 않게).
최근 설문의 질환별 최신 MODEL 예측 단계를 돌려줌.
5-2와 같은 기준이라 화면에 보이는 위험 단계와 항상 같음. 신호로만 쓰고 "위험이 주의라서" 같은 이유 문구는 붙이지 않음.
"""

from collections.abc import Iterable, Mapping
from datetime import date, datetime, time, timedelta
from typing import Final

from app.models.health_profiles import HealthProfile
from app.models.risk_predictions import Disease, PredictionMethod, RiskLevel, RiskPrediction
from app.repositories.health_profile_repository import HealthProfileRepository
from app.repositories.risk_prediction_repository import RiskPredictionRepository
from app.services.health_log_rules import KST
from app.services.prediction.views import pick_latest_rows

ELEVATED_LEVELS: Final = frozenset({RiskLevel.CAUTION, RiskLevel.HIGH})
# "최근" 기준: 이보다 오래된 예측은 신호로 안 씀 (추천·식단이 같은 기준, 11/27 지연 제안 90일)
RECENT_DAYS: Final = 90


def model_levels(rows: Iterable[RiskPrediction], since: datetime, until: datetime) -> dict[Disease, RiskLevel]:
    """질환별 최신 MODEL 행의 위험 단계 (기준표 행은 뺌: 점수 모델이 아니라 검진 수치 판정이라).

    until 뒤에 만든 행(지난 날짜를 볼 때 그 뒤 검진으로 다시 예측한 행)은 안 보고,
    남은 최신 행이 since보다 오래됐으면 그 질환은 빠짐 (오래된 예측으로 지금 행동을 권하지 않게).
    """
    latest = pick_latest_rows(row for row in rows if row.created_at <= until)
    return {
        row.disease: row.level for row in latest if row.method == PredictionMethod.MODEL and row.created_at >= since
    }


def is_elevated(levels: Mapping[Disease, RiskLevel], disease: Disease) -> bool:
    """주의·높음이면 True. 예측이 없으면(설문 전·관리 중·나이 범위 밖) False."""
    return levels.get(disease) in ELEVATED_LEVELS


def elevated_diseases(levels: Mapping[Disease, RiskLevel]) -> list[Disease]:
    """주의·높음인 질환 (당뇨 → 고혈압 순서). 식단 watch처럼 주의·높음을 나누지 않는 곳에서 씀.

    진단받은 질환·임신·나이 범위 밖은 예측 자체가 없어서 자연스럽게 빠짐 (진단은 focus가 따로 처리).
    """
    return [disease for disease in (Disease.DIABETES, Disease.HYPERTENSION) if is_elevated(levels, disease)]


def end_of_day(day: date, now: datetime | None = None) -> datetime:
    """그 날짜의 마지막 순간(KST 23:59:59.999999)과 지금 중 이른 쪽.

    조회가 `created_at <= 기준 시각`이라 다음 날 00:00을 넘기면 그 정각 행이 섞임 → 마지막 순간으로 잡음 (#169 민준 리뷰).
    추천(target_on)·식단 watch(식단 날짜)가 같은 경계를 쓰게 여기 둠.
    """
    return min(datetime.combine(day, time.max, tzinfo=KST), now or datetime.now(KST))


async def levels_for_profile(profile: HealthProfile, as_of: datetime) -> dict[Disease, RiskLevel]:
    """이미 고른 설문 행의 질환별 위험 단계 (as_of까지 만든 예측만, as_of 기준 RECENT_DAYS 이내).

    호출하는 쪽이 설문을 이미 읽었으면 이걸 써서 같은 설문·같은 기준 시각을 공유함 (#169 민준 리뷰).
    """
    rows = await RiskPredictionRepository().list_for_profile(profile.id)
    return model_levels(rows, as_of - timedelta(days=RECENT_DAYS), as_of)


async def latest_risk_levels(user_id: int, now: datetime | None = None) -> dict[Disease, RiskLevel]:
    """now 시점의 최근 설문 기준 질환별 위험 단계 (지금이면 5-2 predictions와 같은 행).

    now(기본: 지금)까지 한 설문·예측만 봄 → 지난 날짜는 end_of_day(그 날짜)를 넘기면 그날 기준.
    설문이 없거나, 예측하지 않은 질환(관리 중·임신·나이 범위 밖)이거나, now 기준 RECENT_DAYS보다 오래된 예측은 빠짐.
    워커(11-1 facts)와 API(10-9)가 같이 쓰도록 app/services에 둠.
    """
    as_of = now or datetime.now(KST)
    profile = await HealthProfileRepository().get_latest_as_of(user_id, as_of)
    if profile is None:
        return {}
    return await levels_for_profile(profile, as_of)
