"""REQ-NFR-017 결과 일관성: 같은 입력이면 같은 결과 (실제 모델 JSON, DB 없이 도는 순수 테스트).

모델 점수·단계·요인, 건강 나이(7-1·5-3), 기준표 판정(5-1)·검진 구간(5-2)·대사증후군까지.
기준표·구간은 버전(CRITERIA_VERSION·BANDS_VERSION)이 결과에 같이 남아 어느 기준으로 판정했는지 추적됨.
"""

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from app.models.risk_predictions import Disease
from app.models.users import Gender
from app.services.prediction.checkup_bands import BANDS_VERSION, build_checkup_bands
from app.services.prediction.criteria import (
    CRITERIA_VERSION,
    CheckupValues,
    CriteriaJudgement,
    MetabolicSyndromeResult,
    judge_checkup,
    judge_metabolic_syndrome,
    merge_same_day,
)
from app.services.prediction.features import build_input_snapshot
from app.services.prediction.health_age import estimate_health_age, factors_with_years, item_years, load_sex_means
from app.services.prediction.model import LogisticModel, read_model_file, to_level, to_score
from app.tests.survey.test_validation import make_answers

REPEAT = 100


def sample_inputs() -> dict[str, float]:
    # 비흡연·형제자매 없음은 저장 때 8로 채워짐 (3-1 건너뛰기 규칙)
    answers = make_answers(smoking_current=8, sibling_hypertension_history=8)
    return build_input_snapshot("MALE", 45, answers)["model_inputs"]


@pytest.mark.parametrize("disease", list(Disease))
def test_same_input_gives_same_result_every_time(disease: Disease) -> None:
    model = LogisticModel.from_dict(read_model_file(disease))
    inputs = sample_inputs()
    first = (to_score(model.probability(inputs)), model.factors(inputs))

    for _ in range(REPEAT):
        score = to_score(model.probability(sample_inputs()))
        assert (score, model.factors(sample_inputs())) == first
        assert to_level(score) == to_level(first[0])


@pytest.mark.parametrize("disease", list(Disease))
def test_reloading_model_file_gives_same_score(disease: Disease) -> None:
    """서버를 다시 띄워 모델을 새로 읽어도 같은 점수 (버전 고정: model_version이 같으면 같은 계산)."""
    data = read_model_file(disease)
    inputs = sample_inputs()
    scores = {to_score(LogisticModel.from_dict(read_model_file(disease)).probability(inputs)) for _ in range(10)}

    assert len(scores) == 1
    assert data["model_version"].endswith(":v4")  # 12/21 v4: 가족력 모름을 "예" 비율로 (12/16 v3: 흡연에 궐련형 포함)


@pytest.mark.parametrize("disease", list(Disease))
def test_same_input_gives_same_health_age_and_years(disease: Disease) -> None:
    """건강 나이·요인별 가감 나이도 같은 입력이면 매번 같음 (모델 파일을 새로 읽어도)."""
    sex_means = load_sex_means(disease)
    assert sex_means is not None
    inputs = sample_inputs()

    def explain() -> tuple[dict[str, Any], list[dict[str, Any]]]:
        model = LogisticModel.from_dict(read_model_file(disease))
        items = item_years(model, inputs, sex_means.means["MALE"])
        return estimate_health_age(45, items), factors_with_years(items)

    first = explain()
    assert all(explain() == first for _ in range(REPEAT))


def sample_checkup(number: Callable[[int], int | Decimal] = int) -> CheckupValues:
    """같은 값을 int·Decimal 어느 쪽으로 넣어도 (DB는 Decimal, 요청은 int) 같은 판정이어야 함."""
    return CheckupValues(
        checked_on=date(2026, 11, 20),
        systolic_bp=number(135),
        diastolic_bp=number(85),
        fasting_glucose=number(105),
        hba1c=Decimal("5.8"),
        waist_cm=Decimal("91.0"),
        triglyceride=number(160),
        hdl_cholesterol=number(38),
    )


def test_same_checkup_gives_same_criteria_bands_and_metabolic() -> None:
    reference_on = date(2026, 12, 2)

    def judge(checkup: CheckupValues) -> tuple[list[CriteriaJudgement], dict[str, Any], MetabolicSyndromeResult]:
        metabolic = judge_metabolic_syndrome(
            checkup, Gender.MALE, is_hypertension_diagnosed=False, is_diabetes_diagnosed=False
        )
        return judge_checkup(checkup, reference_on), build_checkup_bands(checkup), metabolic

    first = judge(sample_checkup())
    for _ in range(REPEAT):
        assert judge(sample_checkup()) == first
    assert judge(sample_checkup(Decimal)) == first  # 숫자 타입이 달라도 같은 판정

    criteria, bands, metabolic = first
    assert [row.disease for row in criteria] == list(Disease)  # 두 질환 다 판정되는 값이라 비교가 의미 있음
    assert metabolic.met_count >= 3
    assert {row.input_snapshot["criteria_version"] for row in criteria} == {CRITERIA_VERSION}
    assert bands["bands_version"] == BANDS_VERSION


def test_same_day_merge_is_same_however_often_it_runs() -> None:
    """같은 날 따로 넣은 검진(혈압만·혈당만)을 합친 결과도 매번 같음 (값마다 나중에 넣은 기록 우선)."""
    blood_pressure_only = CheckupValues(checked_on=date(2026, 11, 20), systolic_bp=150, diastolic_bp=95)
    glucose_only = CheckupValues(checked_on=date(2026, 11, 20), fasting_glucose=130)
    latest_first = [glucose_only, blood_pressure_only]

    first = merge_same_day(latest_first)
    assert all(merge_same_day(list(latest_first)) == first for _ in range(REPEAT))
    assert first == CheckupValues(checked_on=date(2026, 11, 20), systolic_bp=150, diastolic_bp=95, fasting_glucose=130)
