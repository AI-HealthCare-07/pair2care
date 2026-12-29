"""건강 나이·요인 가감 나이 (api.md 5-0·5-2·5-3, #114). DB 없이 도는 순수 테스트."""

import dataclasses
from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

import pytest

from app.models.risk_predictions import Disease, PredictionMethod, RiskLevel, RiskPrediction
from app.services.prediction import health_age as health_age_module
from app.services.prediction.features import FEATURE_NAMES
from app.services.prediction.health_age import (
    ITEM_FIELDS_BY_DISEASE,
    SexMeans,
    estimate_health_age,
    explain_row,
    factors_with_years,
    item_years,
    parse_means_by_sex,
    round_half_away,
)
from app.services.prediction.model import LogisticModel

VERSION = "diabetes_risk:test"
DIABETES_ITEMS = ITEM_FIELDS_BY_DISEASE[Disease.DIABETES]


def make_model(**coefficients: float) -> LogisticModel:
    """나이 계수 0.05 → 계수 0.1인 항목은 1단위에 2살."""
    values = dict.fromkeys(FEATURE_NAMES, 0.0) | {"age": 0.05} | coefficients
    return LogisticModel(
        model_version=VERSION,
        disease=Disease.DIABETES,
        intercept=-5.0,
        coefficients=values,
        means=dict.fromkeys(FEATURE_NAMES, 0.0),
    )


def sex_means(**overrides: float) -> dict[str, float]:
    return dict.fromkeys(DIABETES_ITEMS, 0.0) | {"bmi": 24.0} | overrides


def make_inputs(**overrides: float) -> dict[str, float]:
    return dict.fromkeys(FEATURE_NAMES, 0.0) | {"sex": 1.0, "age": 45.0, "bmi": 24.0} | overrides


def make_row(**overrides: Any) -> RiskPrediction:
    values: dict[str, Any] = {
        "id": 1,
        "user_id": 1,
        "health_profile_id": 1,
        "disease": Disease.DIABETES,
        "method": PredictionMethod.MODEL,
        "score": 34,
        "level": RiskLevel.CAUTION,
        "model_version": VERSION,
        "input_snapshot": {"inputs": {"sex": "MALE", "age": 45}, "model_inputs": make_inputs(bmi=26.5)},
        "created_at": datetime(2026, 11, 25, tzinfo=UTC),
    }
    values.update(overrides)
    return RiskPrediction(**values)


def both_sexes(**overrides: float) -> SexMeans:
    return SexMeans(model_version=VERSION, means={"MALE": sex_means(**overrides), "FEMALE": sex_means(bmi=22.0)})


# ───── 반올림·정렬 ─────
@pytest.mark.parametrize(
    ("value", "expected"),
    [(2.5, 3), (-2.5, -3), (2.4, 2), (-2.4, -2), (0.49, 0), (-0.49, 0), (0.0, 0)],
)
def test_round_half_away_is_symmetric(value: float, expected: int) -> None:
    assert round_half_away(value) == expected


def test_factors_sort_before_rounding_drop_zero_and_keep_three() -> None:
    items = [("bmi", 2.4), ("smoking_current", -2.6), ("alcohol_frequency", 0.3), ("alcohol_amount", 2.45), ("x", 5.0)]

    factors = factors_with_years(items)

    # 반올림 전 크기 순: 5.0 → −2.6 → 2.45 → 2.4 (반올림하면 셋 다 2~3살이라 반올림 후 정렬이면 순서가 흔들림)
    assert factors == [
        {"feature": "x", "direction": "UP", "years": 5},
        {"feature": "smoking_current", "direction": "DOWN", "years": -3},
        {"feature": "alcohol_amount", "direction": "UP", "years": 2},
    ]


def test_factors_skip_items_that_round_to_zero() -> None:
    assert factors_with_years([("bmi", 0.4), ("smoking_current", -0.2)]) == []


# ───── 가감 나이 ─────
def test_item_years_use_same_sex_mean_and_age_coefficient() -> None:
    model = make_model(bmi=0.1, smoking_current=0.2)
    items = dict(item_years(model, make_inputs(bmi=26.0, smoking_current=1.0), sex_means(smoking_current=0.5)))

    assert items["bmi"] == pytest.approx(4.0)  # 0.1 × (26 − 24) ÷ 0.05
    assert items["smoking_current"] == pytest.approx(2.0)  # 0.2 × (1 − 0.5) ÷ 0.05
    assert set(items) == set(DIABETES_ITEMS)  # 다른 질환 가족력·성별·나이는 안 들어감


def test_item_years_clip_bmi_to_17_35() -> None:
    # 학습 데이터 밖으로 직선을 늘리지 않음 (11/30): BMI 40은 35로, 15는 17로 계산
    model = make_model(bmi=0.1)

    def bmi_years(bmi: float) -> float:
        return dict(item_years(model, make_inputs(bmi=bmi), sex_means()))["bmi"]

    assert bmi_years(40.0) == pytest.approx(22.0)  # 0.1 × (35 − 24) ÷ 0.05
    assert bmi_years(35.0) == pytest.approx(22.0)  # 경계는 그대로
    assert bmi_years(15.0) == pytest.approx(-14.0)  # 0.1 × (17 − 24) ÷ 0.05
    assert bmi_years(17.0) == pytest.approx(-14.0)


def test_item_years_need_positive_age_coefficient() -> None:
    with pytest.raises(ValueError, match="나이 계수"):
        item_years(make_model(age=0.0), make_inputs(), sex_means())


# ───── 건강 나이 ─────
def test_health_age_adds_items_and_shows_decade() -> None:
    assert estimate_health_age(45, [("bmi", 4.0), ("smoking_current", 2.0)]) == {
        "decade": 50,
        "actual_age": 45,
        "out_of_range": None,
    }


def test_health_age_has_no_shift_limit() -> None:
    # ±15 제한 없음 (11/30): 7문항 합을 그대로 더함
    assert estimate_health_age(40, [("bmi", 25.0)])["decade"] == 60  # 40 + 25 = 65 (예전 ±15면 55 → 50대)
    assert estimate_health_age(45, [("bmi", 20.0), ("x", 10.0)])["out_of_range"] == "ABOVE"  # 45 + 30 = 75
    assert estimate_health_age(45, [("bmi", -40.0)])["out_of_range"] == "BELOW"  # 45 − 40 = 5 (예전엔 30대)


def test_health_age_out_of_range() -> None:
    assert estimate_health_age(38, [("bmi", -20.0)])["out_of_range"] == "BELOW"  # 38 − 20 = 18
    assert estimate_health_age(60, [("bmi", 10.0)])["out_of_range"] == "ABOVE"  # 70
    assert estimate_health_age(60, [("bmi", 9.4)])["decade"] == 60  # 69.4 → 69, 아직 범위 안
    assert estimate_health_age(30, [("bmi", -0.6)])["out_of_range"] == "BELOW"  # 29.4 → 29


# ───── 행 하나 ─────
def test_explain_row_gives_health_age_and_factors_with_same_basis() -> None:
    explanation = explain_row(make_row(), make_model(bmi=0.1), both_sexes())

    # 남성 평균 24 → bmi 26.5는 +5살 → 50대
    assert explanation.factors == [{"feature": "bmi", "direction": "UP", "years": 5}]
    assert explanation.health_age == {"decade": 50, "actual_age": 45, "out_of_range": None}


def test_explain_row_uses_own_sex_mean() -> None:
    female = make_row(input_snapshot={"inputs": {"sex": "FEMALE", "age": 45}, "model_inputs": make_inputs(bmi=26.5)})

    assert explain_row(female, make_model(bmi=0.1), both_sexes()).factors == [
        {"feature": "bmi", "direction": "UP", "years": 9}  # 여성 평균 22 → 0.1 × 4.5 ÷ 0.05
    ]


def test_explain_row_clips_bmi_for_factors_and_health_age() -> None:
    # BMI 50 → 35로 잘라 요인·건강 나이 둘 다 같은 값 (안 자르면 0.1 × 26 ÷ 0.05 = 52살 → 69세 초과)
    heavy = make_row(input_snapshot={"inputs": {"sex": "MALE", "age": 45}, "model_inputs": make_inputs(bmi=50.0)})

    explanation = explain_row(heavy, make_model(bmi=0.1), both_sexes())

    assert explanation.factors == [{"feature": "bmi", "direction": "UP", "years": 22}]  # 0.1 × (35 − 24) ÷ 0.05
    assert explanation.health_age == {"decade": 60, "actual_age": 45, "out_of_range": None}  # 45 + 22 = 67


@pytest.mark.parametrize(
    "row_overrides",
    [
        {"method": PredictionMethod.CHECKUP_CRITERIA, "score": None},
        {"model_version": "diabetes_risk:old"},
    ],
)
def test_explain_row_none_for_criteria_or_other_version(row_overrides: dict[str, Any]) -> None:
    explanation = explain_row(make_row(**row_overrides), make_model(bmi=0.1), both_sexes())

    assert explanation.health_age is None and explanation.factors is None


def test_explain_row_unknown_family_has_no_years_from_v4() -> None:
    # 모름(9)은 v4부터 "예" 비율(0.1381)로 계산되지만, 남녀 합친 비율과 같은 성별 평균(0.3)이 달라 가감 나이가
    # 0.3 × (0.1381 − 0.3) ÷ 0.05 ≈ −0.97살로 남음 → 모름은 건강 나이, 요인에 영향 없게 0
    row = make_row(
        input_snapshot={
            "inputs": {"sex": "MALE", "age": 45, "father_diabetes_history": 9},
            "model_inputs": make_inputs(bmi=26.5, father_diabetes_history=0.1381),
        }
    )

    explanation = explain_row(
        row, make_model(bmi=0.1, father_diabetes_history=0.3), both_sexes(father_diabetes_history=0.3)
    )

    assert explanation.factors == [{"feature": "bmi", "direction": "UP", "years": 5}]  # 가족력 줄 없음
    assert explanation.health_age == {"decade": 50, "actual_age": 45, "out_of_range": None}  # 45 + 5 = 50


def test_explain_row_unknown_family_keeps_old_years_for_v3() -> None:
    # v3 행은 모름을 0으로 계산해 저장됨 → 그 버전 그대로 설명 (보관 모델과 같은 계산)
    version = "diabetes_risk:v3"
    model = dataclasses.replace(make_model(bmi=0.1, father_diabetes_history=0.3), model_version=version)
    means = SexMeans(
        model_version=version,
        means={"MALE": sex_means(father_diabetes_history=0.3), "FEMALE": sex_means(bmi=22.0)},
    )
    row = make_row(
        model_version=version,
        input_snapshot={
            "inputs": {"sex": "MALE", "age": 45, "father_diabetes_history": 9},
            "model_inputs": make_inputs(bmi=26.5, father_diabetes_history=0.0),
        },
    )

    explanation = explain_row(row, model, means)

    assert explanation.factors == [
        {"feature": "bmi", "direction": "UP", "years": 5},
        {"feature": "father_diabetes_history", "direction": "DOWN", "years": -2},  # 0.3 × (0 − 0.3) ÷ 0.05 = −1.8
    ]


def test_explain_row_none_without_sex_means() -> None:
    explanation = explain_row(make_row(), make_model(bmi=0.1), None)

    assert explanation.health_age is None and explanation.factors is None


# ───── JSON 읽기 ─────
def test_parse_means_by_sex() -> None:
    parsed = parse_means_by_sex(VERSION, Disease.DIABETES, {"MALE": sex_means(), "FEMALE": sex_means(bmi=22.0)})

    assert parsed.model_version == VERSION
    assert parsed.means["FEMALE"]["bmi"] == 22.0


@pytest.mark.parametrize(
    "raw",
    [
        {"MALE": sex_means()},  # FEMALE 없음
        {"MALE": sex_means(), "FEMALE": {"bmi": 22.0}},  # 7문항 중 빠짐
    ],
)
def test_parse_means_by_sex_rejects_broken(raw: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        parse_means_by_sex(VERSION, Disease.DIABETES, raw)


def test_broken_means_file_logs_and_returns_none() -> None:
    broken = {"model_version": VERSION, "means_by_sex": {"MALE": sex_means()}}
    health_age_module.load_sex_means.cache_clear()
    try:
        with patch.object(health_age_module, "read_model_file", return_value=broken):
            assert health_age_module.load_sex_means(Disease.DIABETES) is None
    finally:
        health_age_module.load_sex_means.cache_clear()
