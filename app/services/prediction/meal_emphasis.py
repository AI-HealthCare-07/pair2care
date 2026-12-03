"""식단 영양 피드백의 강조 항목(focus)·참고 항목(watch)·안내(notice) (api.md 10-9, 정할 것 29).

10-4·10-5 응답 `feedback`의 세 값을 한 곳에서 만들어서, 식단 API는 이 함수만 부르면 되게 함.
- focus: 이 식단 날짜 기준 설문의 진단 "예"만 (예측으로 강조하지 않음, NFR-001)
- watch: 진단은 없지만 최근 90일 예측이 주의·높음인 질환의 항목 (화면은 강조 색·이유 문구 없이 약하게만)
- notice: 임신 중이면 focus·watch 모두 비우고 안내 문구
세 값은 같은 설문 한 행을 씀: as_of = end_of_day(식단 날짜) → 지난 끼니는 나중에 설문을 고쳐도 그날 결과 그대로.
watch는 화면용이라 11장 LLM 프롬프트에는 넣지 않음.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Final

from app.models.health_profiles import HealthProfile
from app.models.risk_predictions import Disease, RiskLevel
from app.repositories.health_profile_repository import HealthProfileRepository
from app.services.health_log_rules import KST
from app.services.prediction.risk_signals import elevated_diseases, end_of_day, levels_for_profile

# 화면 items 순서 (10-9 하루 기준치 표와 같음)
NUTRIENT_ORDER: Final = ("sodium_mg", "sugar_g", "carbs_g")
DISEASE_NUTRIENTS: Final[Mapping[Disease, tuple[str, ...]]] = {
    Disease.HYPERTENSION: ("sodium_mg",),
    Disease.DIABETES: ("sugar_g", "carbs_g"),
}
PREGNANT_NOTICE: Final = "임신 중에는 의료진 안내를 따르세요."


@dataclass(frozen=True)
class MealEmphasis:
    focus: list[str] = field(default_factory=list)
    watch: list[str] = field(default_factory=list)
    notice: str | None = None


def nutrients_of(diseases: list[Disease]) -> list[str]:
    """질환들의 항목을 화면 순서(나트륨 → 당류 → 탄수화물)로."""
    keys = {key for disease in diseases for key in DISEASE_NUTRIENTS[disease]}
    return [key for key in NUTRIENT_ORDER if key in keys]


def diagnosed_diseases(profile: HealthProfile) -> list[Disease]:
    diagnosed = {
        Disease.HYPERTENSION: profile.is_hypertension_diagnosed,
        Disease.DIABETES: profile.is_diabetes_diagnosed,
    }
    return [disease for disease, is_diagnosed in diagnosed.items() if is_diagnosed]


def build_meal_emphasis(profile: HealthProfile | None, levels: Mapping[Disease, RiskLevel]) -> MealEmphasis:
    """설문 한 행과 그 행의 위험 단계로 focus·watch·notice. 설문이 없으면 모두 빈 값."""
    if profile is None:
        return MealEmphasis()
    if profile.is_pregnant:
        return MealEmphasis(notice=PREGNANT_NOTICE)
    focus = nutrients_of(diagnosed_diseases(profile))
    # 진단받은 질환은 예측이 없어 자연히 빠지지만, focus에 있는 항목은 한 번 더 뺌 (같은 항목이 두 번 나오지 않게)
    watch = [key for key in nutrients_of(elevated_diseases(levels)) if key not in focus]
    return MealEmphasis(focus=focus, watch=watch)


def meal_day(eaten_at: datetime) -> date:
    """식단의 KST 날짜. 시간대가 없는 값(날 SQL로 읽은 DB 시각)은 KST로 봄 (recommendations.py·health_log_rules.py와 같음)."""
    if eaten_at.tzinfo is None:
        eaten_at = eaten_at.replace(tzinfo=KST)
    return eaten_at.astimezone(KST).date()


async def meal_emphasis(user_id: int, eaten_at: datetime, now: datetime | None = None) -> MealEmphasis:
    """이 식단(eaten_at)의 KST 날짜 끝 기준으로 focus·watch·notice (10-4·10-5 feedback용)."""
    as_of = end_of_day(meal_day(eaten_at), now)
    profile = await HealthProfileRepository().get_latest_as_of(user_id, as_of)
    if profile is None or profile.is_pregnant:
        return build_meal_emphasis(profile, {})
    return build_meal_emphasis(profile, await levels_for_profile(profile, as_of))
