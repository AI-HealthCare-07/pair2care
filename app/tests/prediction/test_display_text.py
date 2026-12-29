"""예측 화면 문구 서버 사본 (display_text.py). 프론트 labels.ts, healthAge.ts, riskTrend.ts와 같은 문장인지."""

import pytest

from app.services.prediction.display_text import (
    CHECKUP_ADVICE,
    DISEASE_LABEL,
    HIGH_MESSAGE_WITH_NORMAL_CHECKUP,
    INDEX_NAME,
    INDEX_NAME_BY_DISEASE,
    LEVEL_LABEL,
    LEVEL_MESSAGE,
    NO_DATA_TEXT,
    blood_pressure_text,
    change_title,
    changed_input_text,
    checkup_date_text,
    checkup_lines,
    factor_text,
    health_age_text,
    level_message,
    low_but_older_note,
    not_shown_text,
    shows_checkup_advice,
    years_text,
)


def test_index_name_replaces_risk_word() -> None:
    # 복지부 가이드라인(2차) 20쪽 "발병위험도 … 다른 용어로 대체"로 "위험도" 대신 (12/14 팀 결정, labels.ts와 같은 글)
    assert INDEX_NAME == "관리 지수"
    assert INDEX_NAME_BY_DISEASE == {"DIABETES": "혈당 관리 지수", "HYPERTENSION": "혈압 관리 지수"}
    sentences = [*NO_DATA_TEXT.values(), change_title("UP"), change_title("DOWN")]
    sentences += [
        not_shown_text(disease, reason)
        for disease in DISEASE_LABEL
        for reason in ("MANAGED_DISEASE", "PREDICTION_MISSING")
    ]
    assert all("위험도" not in sentence for sentence in sentences if sentence)


def test_labels_match_screen() -> None:
    assert DISEASE_LABEL == {"DIABETES": "당뇨", "HYPERTENSION": "고혈압"}
    assert LEVEL_LABEL == {"LOW": "낮음", "CAUTION": "주의", "HIGH": "높음"}
    assert LEVEL_MESSAGE["LOW"] == "상대적으로 낮은 편이에요"
    assert LEVEL_MESSAGE["HIGH"] == "보건소나 병원에서 한 번 확인해 보길 권해요"
    assert HIGH_MESSAGE_WITH_NORMAL_CHECKUP.startswith("최근 검진 수치는 전단계 기준 아래예요")


@pytest.mark.parametrize(
    ("feature", "direction", "years", "expected"),
    [
        ("bmi", "UP", 5, "체중(BMI)이 같은 성별 평균보다 높아요"),
        ("father_diabetes_history", "UP", 5, "아버지 가족력이 있어요"),
        ("sibling_hypertension_history", "DOWN", -1, "형제자매 가족력이 없어요"),
        ("alcohol_amount", "DOWN", -2, "술 마시는 양이 같은 성별 평균보다 적어요"),
        ("smoking_current", "UP", 3, "지금 담배(궐련형 전자담배 포함)를 피워요"),
        # years None = 옛 평균 기준 행: 체중, 음주만 "같은 성별" 없이
        ("bmi", "UP", None, "체중(BMI)이 평균보다 높아요"),
        ("alcohol_frequency", "DOWN", None, "술 마시는 횟수가 평균보다 적어요"),
        ("mother_diabetes_history", "UP", None, "어머니 가족력이 있어요"),
        # 모르는 feature (예전 행의 age, sex)
        ("age", "UP", 3, None),
    ],
)
def test_factor_text(feature: str, direction: str, years: int | None, expected: str | None) -> None:
    assert factor_text(feature, direction, years) == expected


def test_factor_text_smoking_follows_the_row_model_version() -> None:
    # v1, v2는 일반담배만 흡연으로 셌음 → 궐련형만 쓰는 사람이 DOWN이어도 "궐련형 포함"이 되면 틀림 (#474 리뷰)
    assert factor_text("smoking_current", "DOWN", -1, "diabetes_risk:v2") == "지금 일반담배를 피우지 않아요"
    assert factor_text("smoking_current", "UP", 2, "hypertension_risk:v1") == "지금 일반담배를 피워요"
    assert (
        factor_text("smoking_current", "DOWN", -1, "diabetes_risk:v3")
        == "지금 담배(궐련형 전자담배 포함)를 피우지 않아요"
    )
    assert factor_text("smoking_current", "UP", 2, None) == "지금 담배(궐련형 전자담배 포함)를 피워요"


@pytest.mark.parametrize(
    ("years", "expected"),
    [
        (1, "+1~4살"),
        (4, "+1~4살"),
        (5, "+5~9살"),
        (-2, "−1~4살"),
        (-9, "−5~9살"),
        (19, "+10~19살"),
        (20, "+20살 이상"),
        (23, "+20살 이상"),
        (4.5, "+5~9살"),  # 프론트 Math.round와 같게 0.5는 올림
        (0, None),
        (None, None),
    ],
)
def test_years_text(years: float | None, expected: str | None) -> None:
    assert years_text(years) == expected


@pytest.mark.parametrize(
    ("health_age", "expected"),
    [
        ({"decade": 50, "actual_age": 45, "out_of_range": None}, ("50대 수준", "실제 나이보다 높게 나왔어요")),
        ({"decade": 40, "actual_age": 45, "out_of_range": None}, ("40대 수준", "실제 나이와 비슷한 수준이에요")),
        ({"decade": 30, "actual_age": 45, "out_of_range": None}, ("30대 수준", "실제 나이보다 낮게 나왔어요")),
        (
            {"decade": None, "actual_age": 35, "out_of_range": "BELOW"},
            ("30세 미만 수준", "실제 나이보다 낮게 나왔어요"),
        ),
        (
            {"decade": None, "actual_age": 62, "out_of_range": "ABOVE"},
            ("69세 초과 수준", "실제 나이보다 높게 나왔어요"),
        ),
        ({"decade": None, "actual_age": 45, "out_of_range": None}, None),
        (None, None),
    ],
)
def test_health_age_text(health_age: dict[str, object] | None, expected: tuple[str, str] | None) -> None:
    assert health_age_text(health_age) == expected


def test_low_but_older_note_only_when_low_and_older() -> None:
    # 화면 카드와 같은 조건, 같은 글 (healthAge.ts isLowButOlder, labels.ts LOW_BUT_OLDER_NOTE, #590)
    older = {"decade": 50, "actual_age": 45, "out_of_range": None}
    above = {"decade": None, "actual_age": 62, "out_of_range": "ABOVE"}
    similar = {"decade": 40, "actual_age": 45, "out_of_range": None}
    younger = {"decade": 30, "actual_age": 45, "out_of_range": None}
    note = "관리 지수는 낮은 편이지만, 같은 나이와 성별의 평균보다는 높아서 건강 나이가 높게 나왔어요"
    assert low_but_older_note("LOW", older) == note
    assert low_but_older_note("LOW", above) == note
    for level, health_age in (
        ("CAUTION", older),
        ("HIGH", older),
        ("LOW", similar),
        ("LOW", younger),
        ("LOW", None),
    ):
        assert low_but_older_note(level, health_age) is None


def test_change_title() -> None:
    assert change_title("DOWN") == "지난번보다 관리 지수가 낮아졌어요."
    assert change_title("UP") == "지난번보다 관리 지수가 높아졌어요."
    assert change_title("SAME") is None
    assert change_title(None) is None


@pytest.mark.parametrize(
    ("feature", "before", "after", "expected"),
    [
        ("weight_kg", 80.0, 78.2, "체중 80 → 78.2kg"),
        ("alcohol_frequency", 3, 5, "술 마시는 횟수 월 1회 정도 → 주 2~3회"),
        ("alcohol_amount", 8, 1, "한 번에 마시는 양 최근 1년 안 마심 → 1~2잔"),
        ("smoking_current", 3, 1, "일반담배 과거엔 피웠으나 지금은 안 피움 → 매일"),
        ("sibling_diabetes_history", 9, 8, "형제자매 당뇨 모름 → 형제자매 없음"),
        ("father_hypertension_history", None, 1, "아버지 고혈압 응답 없음 → 예"),
        ("waist_cm", 80.0, 82.0, None),  # 예측 입력이 아닌 값
    ],
)
def test_changed_input_text(feature: str, before: object, after: object, expected: str | None) -> None:
    assert changed_input_text(feature, before, after) == expected


def test_blood_pressure_text_names_the_side_entered() -> None:
    both = {"band": "PRE", "systolic_bp": "PRE", "diastolic_bp": "NORMAL"}
    systolic_only = {"band": "ELEVATED", "systolic_bp": "ELEVATED", "diastolic_bp": None}
    diastolic_only = {"band": "SEVERE", "systolic_bp": None, "diastolic_bp": "SEVERE"}
    assert blood_pressure_text(both) == "혈압은 고혈압 전단계 범위예요"
    assert blood_pressure_text(systolic_only) == "수축기 혈압은 주의혈압 범위예요"
    assert blood_pressure_text(diastolic_only) == "이완기 혈압이 매우 높아요. 가능한 빨리 진료를 받아 보세요"


def test_no_data_text_has_five_reasons() -> None:
    # 12/12 예측 행이 없는 경우(PREDICTION_MISSING) 추가 (챗봇 위험도 Tool)
    reasons = {"MANAGED_DISEASE", "PREGNANT", "AGE_OUT_OF_RANGE", "NO_SURVEY", "PREDICTION_MISSING"}
    assert set(NO_DATA_TEXT) == reasons
    assert "계산" not in "".join(NO_DATA_TEXT.values())  # 사용자 말로 (12/9)


def test_not_shown_text_names_the_disease() -> None:
    # 두 질환 중 하나만 결과가 없을 때 그 질환 한 줄 (챗봇 not_counted)
    assert not_shown_text("HYPERTENSION", "MANAGED_DISEASE").startswith("고혈압은 이미 진단받은 질환이라")
    assert not_shown_text("DIABETES", "PREDICTION_MISSING") == "당뇨는 이번에는 관리 지수 결과를 만들지 못했어요."
    assert "계산" not in not_shown_text("DIABETES", "PREDICTION_MISSING")


@pytest.mark.parametrize(
    ("model_level", "checkup_level", "expected"),
    [
        ("HIGH", "LOW", HIGH_MESSAGE_WITH_NORMAL_CHECKUP),  # 모델 높음 + 검진 정상 (view.ts levelMessage)
        ("HIGH", None, LEVEL_MESSAGE["HIGH"]),
        ("HIGH", "CAUTION", LEVEL_MESSAGE["HIGH"]),
        ("CAUTION", "LOW", LEVEL_MESSAGE["CAUTION"]),
        ("LOW", None, LEVEL_MESSAGE["LOW"]),
    ],
)
def test_level_message(model_level: str, checkup_level: str | None, expected: str) -> None:
    assert level_message(model_level, checkup_level) == expected


def test_checkup_lines_per_disease() -> None:
    # 고혈압 = 혈압 한 줄, 당뇨 = 넣은 값마다 (view.ts checkupLines). 안 넣은 값은 말하지 않음
    bands = {
        "checked_on": "2026-05-10",
        "blood_pressure": {"band": "PRE", "systolic_bp": "ELEVATED", "diastolic_bp": "PRE"},
        "fasting_glucose": "PRE",
        "hba1c": None,
    }
    assert checkup_lines("HYPERTENSION", bands) == ["혈압은 고혈압 전단계 범위예요"]
    assert checkup_lines("DIABETES", bands) == ["공복혈당은 당뇨 전단계 범위예요"]
    assert checkup_lines("HYPERTENSION", {**bands, "blood_pressure": None}) == []
    assert checkup_lines("DIABETES", None) == []


@pytest.mark.parametrize(
    ("disease", "checkup_level", "model_level", "band", "expected"),
    [
        ("DIABETES", "CAUTION", "CAUTION", None, True),
        ("DIABETES", "LOW", "CAUTION", None, False),  # 기준표 정상
        ("DIABETES", None, "LOW", None, False),  # 기준표 행 없음
        ("DIABETES", "HIGH", "HIGH", None, False),  # 모델 HIGH 단계 한 줄과 같은 말
        ("HYPERTENSION", "HIGH", "CAUTION", "SEVERE", False),  # "가능한 빨리 진료를"이 이미 있음
        ("HYPERTENSION", "HIGH", "CAUTION", "HIGH", True),
    ],
)
def test_shows_checkup_advice(
    disease: str, checkup_level: str | None, model_level: str, band: str | None, expected: bool
) -> None:
    bands = {"blood_pressure": {"band": band}} if band else None
    assert shows_checkup_advice(disease, checkup_level, model_level, bands) is expected
    assert CHECKUP_ADVICE == "보건소나 병원에서 한 번 확인해 보길 권해요"


def test_checkup_date_text() -> None:
    assert checkup_date_text("2026-05-10") == "2026년 5월 10일"
