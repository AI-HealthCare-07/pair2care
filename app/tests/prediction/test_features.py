"""모델 입력 변환 (api.md 5-0 "입력 변환", DB 없이 도는 순수 테스트)."""

import ast
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.services.prediction import features
from app.services.prediction.features import (
    FAMILY_HISTORY_FIELDS,
    FEATURE_NAMES,
    SURVEY_INPUT_FIELDS,
    build_input_snapshot,
    calculate_age,
    calculate_bmi,
    is_age_in_range,
    smoking_includes_heated,
    to_feature_vector,
    to_model_inputs,
    unknown_family_as_rate,
    unknown_family_rates,
)


@pytest.mark.parametrize(
    ("model_version", "expected"),
    [
        ("diabetes_risk:v1", False),
        ("hypertension_risk:v2", False),
        ("diabetes_risk:v3", True),
        ("hypertension_risk:v12", True),
        (None, True),  # 버전을 모르면 지금 모델 기준
        ("unknown", True),
    ],
)
def test_smoking_includes_heated_from_v3(model_version: str | None, expected: bool) -> None:
    assert smoking_includes_heated(model_version) is expected


@pytest.mark.parametrize(
    ("model_version", "expected"),
    [
        ("diabetes_risk:v1", False),
        ("hypertension_risk:v2", False),
        ("diabetes_risk:v3", False),
        ("hypertension_risk:v4", True),
        ("diabetes_risk:v12", True),
        (None, True),  # 버전을 모르면 지금 모델 기준
        ("unknown", True),
    ],
)
def test_unknown_family_as_rate_from_v4(model_version: str | None, expected: bool) -> None:
    assert unknown_family_as_rate(model_version) is expected


def make_survey(**overrides: Any) -> dict[str, Any]:
    """health_profiles 값 (api.md 3-1 예시: 술 마심·비흡연). 바꿀 값만 overrides로."""
    survey: dict[str, Any] = {
        "height_cm": Decimal("172.5"),
        "weight_kg": Decimal("78.2"),
        "father_diabetes_history": 1,
        "mother_diabetes_history": 0,
        "sibling_diabetes_history": 8,
        "father_hypertension_history": 9,
        "mother_hypertension_history": 1,
        "sibling_hypertension_history": 0,
        "alcohol_frequency": 5,
        "alcohol_amount": 3,
        "smoking_current": 8,
        "heated_tobacco": 8,  # 사용한 적 없음
    }
    survey.update(overrides)
    return survey


def test_feature_names_are_12_in_fixed_order() -> None:
    assert len(FEATURE_NAMES) == 12
    assert FEATURE_NAMES[:3] == ("sex", "age", "bmi")
    assert len(SURVEY_INPUT_FIELDS) == 12


def test_model_inputs_follow_rules() -> None:
    model_inputs = to_model_inputs("MALE", 45, make_survey())

    assert list(model_inputs) == list(FEATURE_NAMES)
    assert model_inputs == {
        "sex": 1,
        "age": 45,
        "bmi": 26.3,  # 78.2 / 1.725²
        "father_diabetes_history": 1,
        "mother_diabetes_history": 0,
        "sibling_diabetes_history": 0,  # 형제자매 없음 8 → 0
        "father_hypertension_history": 0.2415,  # 모름 9 → 학습 데이터의 "예" 비율 (v4)
        "mother_hypertension_history": 1,
        "sibling_hypertension_history": 0,
        "alcohol_frequency": 5,
        "alcohol_amount": 3,
        "smoking_current": 0,  # 비해당 8 → 0
    }


def test_unknown_family_rates_cover_all_family_fields() -> None:
    rates = unknown_family_rates(None)

    assert rates is not None
    assert set(rates) == set(FAMILY_HISTORY_FIELDS)
    assert all(0 < rate < 1 for rate in rates.values())
    assert unknown_family_rates("diabetes_risk:v3") is None  # v3까지는 모름 = 0
    assert unknown_family_rates("diabetes_risk:v4") == rates


@pytest.mark.parametrize("field", FAMILY_HISTORY_FIELDS)
def test_unknown_family_answer_uses_rate_from_v4_and_zero_before(field: str) -> None:
    survey = make_survey(**{field: 9})
    rates = unknown_family_rates(None)
    assert rates is not None

    assert to_model_inputs("MALE", 45, survey)[field] == rates[field]
    assert to_model_inputs("MALE", 45, survey, model_version="hypertension_risk:v4")[field] == rates[field]
    assert to_model_inputs("MALE", 45, survey, model_version="diabetes_risk:v3")[field] == 0


@pytest.mark.parametrize(("code", "expected"), [(1, 1), (0, 0), (8, 0)])
def test_known_family_answers_do_not_depend_on_version(code: int, expected: int) -> None:
    survey = make_survey(sibling_diabetes_history=code)
    for version in (None, "diabetes_risk:v3", "diabetes_risk:v4"):
        assert to_model_inputs("MALE", 45, survey, model_version=version)["sibling_diabetes_history"] == expected


def test_input_snapshot_follows_model_version() -> None:
    survey = make_survey()  # 아버지 고혈압 모름(9)
    assert (
        build_input_snapshot("MALE", 45, survey, model_version="diabetes_risk:v3")["model_inputs"][
            "father_hypertension_history"
        ]
        == 0
    )
    assert build_input_snapshot("MALE", 45, survey)["model_inputs"]["father_hypertension_history"] == 0.2415


def test_knhanes_sex_code_gives_same_result() -> None:
    # 학습은 국건영 원자료(성별 1/2)를 그대로 넣음 → 서버("MALE")와 같은 결과
    assert to_model_inputs(1, 45, make_survey()) == to_model_inputs("MALE", 45, make_survey())
    assert to_model_inputs(2, 45, make_survey())["sex"] == 2


@pytest.mark.parametrize(
    ("alcohol_frequency", "alcohol_amount", "expected"),
    [
        (8, 8, (1, 0)),  # 마셔 본 적 없음 → 빈도 1(전혀), 양 0
        (1, 8, (1, 0)),  # 최근 1년 안 마심
        (6, 5, (6, 5)),
    ],
)
def test_alcohol_rules(alcohol_frequency: int, alcohol_amount: int, expected: tuple[int, int]) -> None:
    survey = make_survey(alcohol_frequency=alcohol_frequency, alcohol_amount=alcohol_amount)

    model_inputs = to_model_inputs("FEMALE", 50, survey)

    assert (model_inputs["alcohol_frequency"], model_inputs["alcohol_amount"]) == expected


@pytest.mark.parametrize(("code", "expected"), [(1, 1), (2, 1), (3, 0), (8, 0)])
def test_smoking_rules(code: int, expected: int) -> None:
    assert to_model_inputs("MALE", 40, make_survey(smoking_current=code))["smoking_current"] == expected


@pytest.mark.parametrize(
    ("smoking_code", "heated_code", "expected"),
    [
        (8, 1, 1),  # 궐련형 전자담배만 매일 → 흡연 (v3)
        (3, 2, 1),  # 일반담배는 끊고 궐련형 전자담배 가끔 → 흡연
        (1, 3, 1),  # 일반담배 매일, 궐련형은 끊음 → 흡연
        (1, 1, 1),  # 둘 다
        (3, 3, 0),  # 둘 다 끊음
        (8, 8, 0),  # 둘 다 한 적 없음
    ],
)
def test_heated_tobacco_counts_as_smoking(smoking_code: int, heated_code: int, expected: int) -> None:
    survey = make_survey(smoking_current=smoking_code, heated_tobacco=heated_code)
    assert to_model_inputs("MALE", 40, survey)["smoking_current"] == expected


@pytest.mark.parametrize(
    ("field", "code"),
    [
        ("father_diabetes_history", 2),
        ("alcohol_frequency", 9),  # 국건영 무응답 9는 학습 전에 걸러야 함
        ("alcohol_amount", 6),
        ("smoking_current", 9),
        ("heated_tobacco", 9),
    ],
)
def test_unknown_code_raises(field: str, code: int) -> None:
    with pytest.raises(ValueError):
        to_model_inputs("MALE", 40, make_survey(**{field: code}))


def test_unknown_sex_raises() -> None:
    with pytest.raises(ValueError):
        to_model_inputs("UNKNOWN", 40, make_survey())
    with pytest.raises(ValueError):
        to_model_inputs(3, 40, make_survey())


def test_bmi_accepts_decimal_and_float() -> None:
    assert calculate_bmi(Decimal("160.0"), Decimal("64.0")) == 25.0
    assert calculate_bmi(160, 64.0) == 25.0
    with pytest.raises(ValueError):
        calculate_bmi(0, 60)


@pytest.mark.parametrize(
    ("birthday", "surveyed_on", "expected"),
    [
        (date(1980, 11, 24), date(2026, 11, 24), 46),  # 생일 당일
        (date(1980, 11, 25), date(2026, 11, 24), 45),  # 생일 하루 전
        (date(1980, 2, 29), date(2026, 2, 28), 45),  # 윤일생은 3/1부터 한 살 더
        (date(1980, 2, 29), date(2026, 3, 1), 46),
    ],
)
def test_calculate_age(birthday: date, surveyed_on: date, expected: int) -> None:
    assert calculate_age(birthday, surveyed_on) == expected


def test_age_range() -> None:
    assert not is_age_in_range(29)
    assert is_age_in_range(30)
    assert is_age_in_range(69)
    assert not is_age_in_range(70)


def test_feature_vector_order() -> None:
    model_inputs = to_model_inputs("MALE", 45, make_survey())

    vector = to_feature_vector(model_inputs)

    assert vector[:3] == [1.0, 45.0, 26.3]
    assert len(vector) == 12


def test_input_snapshot_shape() -> None:
    snapshot = build_input_snapshot("MALE", 45, make_survey())

    # inputs: 설문 12개 + sex(users.gender 그대로), age, Decimal은 JSON용 float
    assert set(snapshot["inputs"]) == {*SURVEY_INPUT_FIELDS, "sex", "age"}
    assert snapshot["inputs"]["height_cm"] == 172.5
    assert snapshot["inputs"]["sex"] == "MALE"
    assert snapshot["inputs"]["smoking_current"] == 8  # 변환 전 값 그대로
    assert snapshot["model_inputs"]["smoking_current"] == 0
    assert snapshot["inputs"]["heated_tobacco"] == 8  # v3: 흡연 계산에 같이 쓰는 값도 저장


def test_features_module_has_no_app_imports() -> None:
    # 학습 코드(ml/)가 DB 없이 import할 수 있게 표준 라이브러리만 씀
    tree = ast.parse(Path(features.__file__).read_text(encoding="utf-8"))
    imported = [
        node.module if isinstance(node, ast.ImportFrom) else alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in node.names
    ]
    assert not [name for name in imported if name and name.split(".")[0] in {"app", "tortoise", "fastapi"}]
