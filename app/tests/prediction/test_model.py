"""모델 JSON 추론·점수·단계·factors (api.md 5-0, DB 없이 도는 순수 테스트)."""

import json
import math
from typing import Any

import pytest

from app.models.risk_predictions import Disease, RiskLevel
from app.services.prediction.features import FEATURE_NAMES, unknown_family_as_rate, unknown_family_rates
from app.services.prediction.health_age import load_archived_sex_means, parse_means_by_sex
from app.services.prediction.model import (
    ARCHIVE_DIR,
    LogisticModel,
    archive_path,
    load_archived_model,
    load_model,
    read_model_file,
    to_level,
    to_score,
)


def make_model_dict(**overrides: Any) -> dict[str, Any]:
    coefficients = dict.fromkeys(FEATURE_NAMES, 0.0)
    coefficients.update({"bmi": 0.1, "age": 0.05, "sex": 0.3, "father_hypertension_history": 0.4})
    data: dict[str, Any] = {
        "model_version": "diabetes_risk:test",
        "disease": "DIABETES",
        "features": list(FEATURE_NAMES),
        "intercept": -6.0,
        "coefficients": coefficients,
        "means": dict.fromkeys(FEATURE_NAMES, 0.0) | {"bmi": 24.0, "age": 50.0, "sex": 1.5},
    }
    data.update(overrides)
    return data


def make_inputs(**overrides: float) -> dict[str, float]:
    inputs = dict.fromkeys(FEATURE_NAMES, 0.0) | {"sex": 1.0, "age": 50.0, "bmi": 30.0}
    inputs.update(overrides)
    return inputs


def test_probability_is_logistic_of_linear_sum() -> None:
    model = LogisticModel.from_dict(make_model_dict())

    # -6 + 0.05·50 + 0.1·30 + 0.3·1 = -0.2
    assert model.probability(make_inputs()) == pytest.approx(1 / (1 + math.exp(0.2)))


def test_features_must_match_feature_names() -> None:
    reordered = list(reversed(FEATURE_NAMES))
    with pytest.raises(ValueError):
        LogisticModel.from_dict(make_model_dict(features=reordered))


@pytest.mark.parametrize(("probability", "score"), [(0.0, 0), (0.345, 35), (0.2949, 29), (0.995, 100), (1.0, 100)])
def test_to_score_rounds_half_up(probability: float, score: int) -> None:
    assert to_score(probability) == score


@pytest.mark.parametrize(
    ("score", "level"),
    [(0, RiskLevel.LOW), (29, RiskLevel.LOW), (30, RiskLevel.CAUTION), (59, RiskLevel.CAUTION), (60, RiskLevel.HIGH)],
)
def test_to_level_uses_30_and_60(score: int, level: RiskLevel) -> None:
    assert to_level(score) == level


def test_level_follows_rounded_score() -> None:
    # 확률 0.596 → score 60 → HIGH (확률로 비교하면 CAUTION이라 화면 숫자와 어긋남)
    assert to_level(to_score(0.596)) == RiskLevel.HIGH


def test_factors_top3_by_contribution_excluding_not_changeable_and_other_family() -> None:
    model = LogisticModel.from_dict(make_model_dict())
    inputs = make_inputs(bmi=30.0, age=60.0, father_hypertension_history=1.0, sex=2.0)

    factors = model.factors(inputs)

    # bmi 0.1×6=0.6만 남음 / age(0.5)·sex(0.15)는 바꿀 수 없어서, 고혈압 가족력(0.4)은 다른 질환이라 당뇨 후보에서 뺌
    assert factors == [{"feature": "bmi", "direction": "UP"}]


def test_age_never_in_factors_even_when_far_from_mean() -> None:
    # 나이가 평균(50)에서 아주 멀어도(30세) 1순위를 차지하지 않음 → 체중·음주·흡연이 보임 (11/25 합의)
    model = LogisticModel.from_dict(make_model_dict())

    factors = model.factors(make_inputs(age=30.0, bmi=26.0))

    assert [factor["feature"] for factor in factors] == ["bmi"]


def test_factors_skip_family_value_that_is_not_yes_or_no() -> None:
    # v4부터 모름(9)은 0.2415 같은 비율로 들어옴 → "가족력이 있어요/없어요"로 기록하지 않게 후보에서 뺌
    model = LogisticModel.from_dict(make_model_dict(disease="HYPERTENSION"))

    factors = model.factors(make_inputs(bmi=24.0, father_hypertension_history=0.2415))

    assert factors == []  # bmi는 평균과 같아 0, 가족력은 모름이라 뺌


def test_factors_direction_down() -> None:
    model = LogisticModel.from_dict(make_model_dict())

    factors = model.factors(make_inputs(bmi=20.0))

    assert factors[0] == {"feature": "bmi", "direction": "DOWN"}


def test_model_files_load_for_each_disease() -> None:
    # model_files/의 JSON(가짜든 진짜든)이 형식에 맞는지만 봄. 점수는 파일마다 달라서 API 테스트는 fixed_model을 씀
    for disease in Disease:
        model = load_model(disease)

        assert model.disease == disease
        assert model.model_version.startswith(f"{disease.lower()}_risk:")
        assert 0 < model.probability(make_inputs()) < 1


def test_model_files_follow_unknown_family_rule_of_features() -> None:
    # features.py는 지금 모델 기준으로 가족력 모름을 "예" 비율로 바꿈(v4부터). 모델 파일만 v3로 되돌려지면
    # 비율로 바꾼 입력에 v3 계수를 곱하게 되므로, 지금 모델 파일이 그 규칙의 버전인지 머지 전에 막음
    for disease in Disease:
        assert unknown_family_as_rate(load_model(disease).model_version)


def test_rates_without_version_are_the_current_model_rates() -> None:
    # 저장, 시뮬레이션, 학습은 버전 없이(None) 가장 최근 비율표를 쓰고, 5-3 비교는 행의 버전으로 표를 고름.
    # 비율표에 다음 버전을 먼저 더하고 모델 파일은 그대로 두면, 같은 답인데 높아짐, 낮아짐이 나오므로 머지 전에 막음
    for disease in Disease:
        assert unknown_family_rates(None) == unknown_family_rates(load_model(disease).model_version)


def test_model_file_means_by_sex_are_valid() -> None:
    # means_by_sex가 있으면 형식 검사 (성별 2개 × 그 질환 7문항). 실행 중엔 null로 넘어가니 여기서 머지 전에 막음
    for disease in Disease:
        data = read_model_file(disease)
        if "means_by_sex" in data:
            parse_means_by_sex(data["model_version"], disease, data["means_by_sex"])


def test_archived_model_files_are_valid() -> None:
    # 예전 버전 보관 파일: 이름 = 버전, 계수·평균·means_by_sex 형식이 맞아야 그 버전 행을 설명할 수 있음
    paths = sorted(ARCHIVE_DIR.glob("*.json"))
    assert paths, "보관 폴더가 비어 있음 (v1 파일이 있어야 함)"
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert archive_path(data["model_version"]) == path
        disease = Disease(data["disease"])
        model = load_archived_model(data["model_version"], disease)
        assert model is not None and model.model_version != load_model(disease).model_version
        assert load_archived_sex_means(data["model_version"], disease) is not None


def test_archived_model_missing_version_is_none() -> None:
    assert load_archived_model("diabetes_risk:v0", Disease.DIABETES) is None
    assert load_archived_sex_means("diabetes_risk:v0", Disease.DIABETES) is None
