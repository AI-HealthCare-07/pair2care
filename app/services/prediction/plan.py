"""설문 저장 뒤 어떤 질환을 예측할지 정함 (api.md 3-1 "처리 순서" 2번·응답 201).

- 진단 "예"인 질환은 예측하지 않고 managed_diseases (S-09 "관리 중" 카드)
- 임신 중이면 두 질환 모두 예측 안 함 (모델이 임신부를 빼고 학습) → skipped_reason PREGNANT
- 나이가 학습 범위(30~69세) 밖이면 예측 안 함 → skipped_reason AGE_OUT_OF_RANGE
- 검진 기준표 판정(api.md 5-1)은 모델 예측과 따로: 진단 "예"·나이 범위 밖도 넣은 검진 수치 판정은 함 (12/1 팀 결정,
  혈압 190/115를 넣어도 아무 말이 없던 문제). 임신 중만 빼고 (임신 중엔 혈당·혈압 판단 기준이 따로 있어 성인 기준이 틀린 안심이 될 수 있음)
"""

from dataclasses import dataclass, field
from enum import StrEnum

from app.services.prediction.criteria import Disease
from app.services.prediction.features import is_age_in_range

# 응답 predictions 순서 (api.md 3-1 예시: 당뇨 → 고혈압)
DISEASE_ORDER = (Disease.DIABETES, Disease.HYPERTENSION)


class SkippedReason(StrEnum):
    PREGNANT = "PREGNANT"
    AGE_OUT_OF_RANGE = "AGE_OUT_OF_RANGE"


@dataclass(frozen=True)
class PredictionPlan:
    diseases: list[Disease] = field(default_factory=list)  # 이번에 예측할 질환 (MODEL 행)
    criteria_diseases: list[Disease] = field(default_factory=list)  # 검진 기준표로 판정할 질환 (CHECKUP_CRITERIA 행)
    managed_diseases: list[Disease] = field(default_factory=list)
    skipped_reason: SkippedReason | None = None


def plan_predictions(
    *,
    age: int,
    is_pregnant: bool | None,
    is_hypertension_diagnosed: bool,
    is_diabetes_diagnosed: bool,
) -> PredictionPlan:
    diagnosed = {Disease.DIABETES: is_diabetes_diagnosed, Disease.HYPERTENSION: is_hypertension_diagnosed}
    managed = [disease for disease in DISEASE_ORDER if diagnosed[disease]]

    if is_pregnant:
        return PredictionPlan(managed_diseases=managed, skipped_reason=SkippedReason.PREGNANT)
    every_disease = list(DISEASE_ORDER)
    if not is_age_in_range(age):
        return PredictionPlan(
            criteria_diseases=every_disease, managed_diseases=managed, skipped_reason=SkippedReason.AGE_OUT_OF_RANGE
        )
    targets = [disease for disease in DISEASE_ORDER if not diagnosed[disease]]
    return PredictionPlan(diseases=targets, criteria_diseases=every_disease, managed_diseases=managed)
