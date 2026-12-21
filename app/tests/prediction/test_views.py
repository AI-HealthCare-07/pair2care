"""5-2·5-3 응답 만들기 (DB 없이 도는 순수 테스트)."""

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from app.models.risk_predictions import Disease, PredictionMethod
from app.services.prediction.criteria import MetabolicSyndromeResult, MetabolicSyndromeStatus
from app.services.prediction.features import build_input_snapshot
from app.services.prediction.model import load_archived_model, load_model, to_level, to_score
from app.services.prediction.views import (
    build_detail,
    drop_stale_criteria,
    find_changed_inputs,
    metabolic_to_response,
    pick_latest_rows,
    used_survey_fields,
)


def fake_row(row_id: int, disease: Disease, method: PredictionMethod, minute: int) -> Any:
    return SimpleNamespace(
        id=row_id, disease=disease, method=method, created_at=datetime(2026, 11, 24, 5, minute, tzinfo=UTC)
    )


def test_pick_latest_rows_one_per_disease_and_method_in_order() -> None:
    rows = [
        fake_row(1, Disease.HYPERTENSION, PredictionMethod.MODEL, 0),
        fake_row(2, Disease.DIABETES, PredictionMethod.MODEL, 0),
        fake_row(3, Disease.DIABETES, PredictionMethod.CHECKUP_CRITERIA, 5),  # 검진 저장으로 나중에 생긴 행
        fake_row(4, Disease.DIABETES, PredictionMethod.CHECKUP_CRITERIA, 9),
    ]

    picked = pick_latest_rows(rows)

    assert [row.id for row in picked] == [2, 4, 1]  # 당뇨 MODEL → 당뇨 기준표(최신) → 고혈압 MODEL


def test_changed_inputs_compare_survey_values_only() -> None:
    before = {"weight_kg": 80.0, "alcohol_frequency": 5, "sex": "MALE", "age": 45}
    after = {"weight_kg": 78.2, "alcohol_frequency": 5, "sex": "MALE", "age": 46}

    # 나이가 바뀐 건 변화로 안 보임
    assert find_changed_inputs(before, after) == [{"feature": "weight_kg", "before": 80.0, "after": 78.2}]


def test_metabolic_response_lists_missing() -> None:
    result = MetabolicSyndromeResult(
        status=MetabolicSyndromeStatus.UNKNOWN,
        met_count=2,
        criteria={
            "waist": True,
            "triglyceride": None,
            "hdl_cholesterol": None,
            "blood_pressure": True,
            "fasting_glucose": False,
        },
    )

    assert metabolic_to_response(result) == {
        "status": "UNKNOWN",
        "met_count": 2,
        "missing": ["triglyceride", "hdl_cholesterol"],
    }
    assert metabolic_to_response(None) is None


def test_criteria_row_older_than_latest_model_row_is_hidden() -> None:
    # 가장 최근 검진을 지우고 기준표 없이 다시 예측 → 지난 판정은 5-2에서 숨김
    rows = [
        fake_row(1, Disease.DIABETES, PredictionMethod.MODEL, 0),
        fake_row(2, Disease.DIABETES, PredictionMethod.CHECKUP_CRITERIA, 0),
        fake_row(3, Disease.DIABETES, PredictionMethod.MODEL, 10),  # 다시 예측 (기준표 없음)
    ]

    assert [row.id for row in pick_latest_rows(rows)] == [3]


def criteria_row(row_id: int, disease: Disease, checkup_record_id: int | None) -> Any:
    row = fake_row(row_id, disease, PredictionMethod.CHECKUP_CRITERIA, row_id)
    row.checkup_record_id = checkup_record_id
    return row


def test_criteria_without_model_row_needs_current_checkup() -> None:
    # 관리 중·나이 범위 밖(MODEL 없음, 12/1): 지금 가장 최근이고 유효한 검진으로 만든 판정만
    managed_current = criteria_row(1, Disease.HYPERTENSION, 7)
    assert drop_stale_criteria([managed_current], current_checkup_id=7) == [managed_current]
    assert drop_stale_criteria([managed_current], current_checkup_id=8) == []  # 더 최근 검진이 생김
    assert drop_stale_criteria([managed_current], current_checkup_id=None) == []  # 검진 없음·1년 지남
    deleted = criteria_row(2, Disease.HYPERTENSION, None)  # 판정에 쓴 검진을 지움 → SET NULL
    assert drop_stale_criteria([deleted], current_checkup_id=None) == []


def test_criteria_with_model_row_also_needs_current_checkup() -> None:
    # MODEL 행이 있는 질환도 같은 기준 (#371 리뷰): 검진이 1년 지나 구간·대사증후군이 숨는데
    # 판정만 남으면 "검진 기준 판정은 있는데 검진 줄은 없는" 카드가 됨 → 판정도 같이 숨김. MODEL 행은 그대로
    model = fake_row(1, Disease.DIABETES, PredictionMethod.MODEL, 0)
    criteria = criteria_row(2, Disease.DIABETES, 5)
    assert drop_stale_criteria([model, criteria], current_checkup_id=5) == [model, criteria]
    assert drop_stale_criteria([model, criteria], current_checkup_id=None) == [model]  # 1년 지남·검진 없음
    assert drop_stale_criteria([model, criteria], current_checkup_id=6) == [model]  # 더 최근 검진


def test_changed_inputs_before_v3_leave_out_heated_tobacco() -> None:
    # v1, v2 점수엔 궐련형 전자담배(17번)가 안 들어감 → 그 행의 "달라진 응답"에 나오면 안 됨 (#474 리뷰)
    coefficients = load_model(Disease.DIABETES).coefficients
    assert "heated_tobacco" not in used_survey_fields(coefficients, "diabetes_risk:v2")
    assert "smoking_current" in used_survey_fields(coefficients, "diabetes_risk:v2")
    assert "heated_tobacco" in used_survey_fields(coefficients, "diabetes_risk:v3")


def test_changed_inputs_only_fields_the_disease_model_uses() -> None:
    # 12/1 성은 리뷰: 고혈압 카드에 "아버지 당뇨"가 나오면 그 값 때문에 낮아진 것처럼 읽힘 → 서버가 걸러서 줌
    hypertension = used_survey_fields(load_model(Disease.HYPERTENSION).coefficients)
    diabetes = used_survey_fields(load_model(Disease.DIABETES).coefficients)
    assert "father_diabetes_history" not in hypertension and "father_hypertension_history" in hypertension
    assert "father_hypertension_history" not in diabetes and "father_diabetes_history" in diabetes
    assert {
        "height_cm",
        "weight_kg",
        "alcohol_frequency",
        "smoking_current",
        "heated_tobacco",
    } <= hypertension & diabetes  # 키, 몸무게는 BMI로, 궐련형 전자담배는 흡연으로 (v3)

    before = {"father_diabetes_history": 0, "weight_kg": 80.0}
    after = {"father_diabetes_history": 1, "weight_kg": 78.2}
    assert find_changed_inputs(before, after, hypertension) == [{"feature": "weight_kg", "before": 80.0, "after": 78.2}]
    assert [c["feature"] for c in find_changed_inputs(before, after, diabetes)] == [
        "weight_kg",
        "father_diabetes_history",
    ]
    assert len(find_changed_inputs(before, after)) == 2  # used_fields 없으면 12개 전부 (모델을 못 찾은 옛 행)


# ───── #271 높아짐·낮아짐 비교 기준과 항목별 방향 ─────


def model_row(score: int, age: int, inputs: dict[str, Any], row_id: int = 2) -> Any:
    """MODEL 행 흉내: input_snapshot은 실제 저장 모양 (inputs 12개 + model_inputs 12개)."""
    model_version = load_model(Disease.DIABETES).model_version
    snapshot = build_input_snapshot("MALE", age, inputs, model_version=model_version)
    return SimpleNamespace(
        id=row_id,
        disease=Disease.DIABETES,
        method=PredictionMethod.MODEL,
        score=score,
        level=to_level(score),
        model_version=model_version,
        factors=[],
        input_snapshot=snapshot,
        created_at=datetime(2026, 12, 4, 1, 0, tzinfo=UTC),
    )


BASE_INPUTS: dict[str, Any] = {
    "height_cm": 175.0,
    "weight_kg": 80.0,
    "father_diabetes_history": 0,
    "mother_diabetes_history": 0,
    "sibling_diabetes_history": 0,
    "father_hypertension_history": 0,
    "mother_hypertension_history": 0,
    "sibling_hypertension_history": 0,
    "alcohol_frequency": 3,
    "alcohol_amount": 2,
    "smoking_current": 3,
    "heated_tobacco": 8,
}


def scored_row(age: int, inputs: dict[str, Any], row_id: int = 2) -> Any:
    model = load_model(Disease.DIABETES)
    snapshot = build_input_snapshot("MALE", age, inputs, model_version=model.model_version)
    score = to_score(model.probability(snapshot["model_inputs"]))
    return model_row(score, age, inputs, row_id)


def detail_of(row: Any, previous: Any) -> dict[str, Any]:
    return build_detail(row, previous, model=load_model(Disease.DIABETES))


def test_age_only_rise_is_not_up() -> None:
    # 성은 지적: 생일이 지나 나이만 올라 점수가 오르면 "높아졌어요"가 아님. 몸무게를 줄였으면 오히려 낮아짐
    previous = scored_row(45, BASE_INPUTS, row_id=1)
    lighter = {**BASE_INPUTS, "weight_kg": 79.0}
    row = scored_row(55, lighter)
    assert row.score > previous.score  # 저장된 점수만 보면 오름 (나이 10살)

    body = detail_of(row, previous)

    assert body["previous"]["change"] == "DOWN"  # 직전 응답을 지금 나이로 다시 계산하면 지금이 더 낮음
    assert body["previous"]["comparable_score"] > row.score
    assert body["previous"]["score"] == previous.score  # 저장된 점수는 그대로 내려줌
    assert body["changed_inputs"] == [{"feature": "weight_kg", "before": 80.0, "after": 79.0, "direction": "DOWN"}]


def test_same_answers_with_older_age_is_same() -> None:
    # 응답이 그대로면 나이가 바뀌어도 비교 결과는 SAME (모델 버전이 바뀐 경우도 같은 원리)
    body = detail_of(scored_row(56, BASE_INPUTS), scored_row(45, BASE_INPUTS, row_id=1))
    assert body["previous"]["change"] == "SAME"
    assert body["changed_inputs"] == []


def test_model_version_change_alone_is_same() -> None:
    # 옛 모델로 저장된 직전 점수가 달라도, 비교는 직전 응답을 지금 모델로 다시 계산한 점수와
    previous = model_row(90, 45, BASE_INPUTS, row_id=1)  # 옛 모델 점수라 지금 모델과 다름
    row = scored_row(45, BASE_INPUTS)
    body = detail_of(row, previous)
    assert body["previous"]["score"] == 90
    assert body["previous"]["comparable_score"] == row.score
    assert body["previous"]["change"] == "SAME"


def test_direction_uses_model_meaning_not_raw_code() -> None:
    # 흡연 3(지금은 안 피움) → 1(매일): 코드는 줄었지만 위험은 오름
    # 가족력 0 → 9(모름): 지금 모델(v4)은 모름이 "예" 비율이라 UP (v3까지는 모델 입력이 둘 다 0이라 NONE)
    # 기대값을 모델에 따라 바꾸지 않음: 모델 파일이 v3로 되돌려지면 여기서 실패해야 함
    previous = scored_row(45, BASE_INPUTS, row_id=1)
    after = {**BASE_INPUTS, "smoking_current": 1, "father_diabetes_history": 9}
    body = detail_of(scored_row(45, after), previous)

    directions = {item["feature"]: item["direction"] for item in body["changed_inputs"]}
    assert directions == {"father_diabetes_history": "UP", "smoking_current": "UP"}


def test_old_v3_row_with_unknown_family_and_same_answers_is_same() -> None:
    # v3 행은 가족력 모름(9)을 0으로 계산해 저장됨. 직전 응답도 그 행의 버전(v3) 규칙으로 다시 계산해야
    # 답이 같을 때 SAME. 지금 규칙(v4, 모름 = "예" 비율)으로 바꾸면 응답이 같은데 높아짐, 낮아짐이 나옴
    v3_model = load_archived_model("diabetes_risk:v3", Disease.DIABETES)  # 운영처럼 보관한 v3 계수 (#564 현영 리뷰)
    assert v3_model is not None
    inputs = {
        **BASE_INPUTS,
        "father_diabetes_history": 9,
        "mother_diabetes_history": 9,
        "sibling_diabetes_history": 9,
    }
    snapshot = build_input_snapshot("MALE", 45, inputs, model_version="diabetes_risk:v3")
    score = to_score(v3_model.probability(snapshot["model_inputs"]))

    def v3_row(row_id: int) -> Any:
        return SimpleNamespace(
            id=row_id,
            disease=Disease.DIABETES,
            method=PredictionMethod.MODEL,
            score=score,
            level=to_level(score),
            model_version="diabetes_risk:v3",
            factors=[],
            input_snapshot=snapshot,
            created_at=datetime(2026, 12, 4, 1, row_id, tzinfo=UTC),
        )

    body = build_detail(v3_row(2), v3_row(1), model=v3_model)

    assert body["previous"]["comparable_score"] == score
    assert body["previous"]["change"] == "SAME"


def test_v3_previous_to_v4_row_with_unknown_family_and_same_answers_is_same() -> None:
    # 배포 직후 흔한 경우: 직전 행은 보관 v3 모델(모름 = 0), 지금 행은 v4(모름 = "예" 비율), 답은 그대로 모름.
    # 저장된 두 점수는 모델이 달라 다르지만, 비교는 직전 응답을 지금 행(v4) 규칙으로 다시 계산하므로 SAME
    inputs = {**BASE_INPUTS, "father_diabetes_history": 9, "mother_diabetes_history": 9}
    v3_model = load_archived_model("diabetes_risk:v3", Disease.DIABETES)
    assert v3_model is not None
    v3_snapshot = build_input_snapshot("MALE", 45, inputs, model_version="diabetes_risk:v3")
    v3_score = to_score(v3_model.probability(v3_snapshot["model_inputs"]))
    previous = SimpleNamespace(
        id=1,
        disease=Disease.DIABETES,
        method=PredictionMethod.MODEL,
        score=v3_score,
        level=to_level(v3_score),
        model_version="diabetes_risk:v3",
        factors=[],
        input_snapshot=v3_snapshot,
        created_at=datetime(2026, 12, 14, 1, 0, tzinfo=UTC),
    )
    row = scored_row(45, inputs)
    assert row.model_version == "diabetes_risk:v4"
    assert row.score != v3_score  # 같은 답이어도 모델 규칙이 달라 저장 점수는 다름 (이 테스트가 뜻이 있는 조건)

    body = detail_of(row, previous)

    assert body["previous"]["score"] == v3_score
    assert body["previous"]["comparable_score"] == row.score
    assert body["previous"]["change"] == "SAME"
    assert body["changed_inputs"] == []


def test_heated_tobacco_change_is_shown_with_smoking_direction() -> None:
    # v3: 궐련형 전자담배를 새로 쓰면 흡연 입력이 0 → 1 (일반담배는 그대로 지금은 안 피움 3)
    previous = scored_row(45, BASE_INPUTS, row_id=1)
    body = detail_of(scored_row(45, {**BASE_INPUTS, "heated_tobacco": 2}), previous)

    smoking_up = load_model(Disease.DIABETES).coefficients["smoking_current"] > 0
    assert body["changed_inputs"] == [
        {"feature": "heated_tobacco", "before": 8, "after": 2, "direction": "UP" if smoking_up else "DOWN"}
    ]


def test_rise_from_answers_is_up() -> None:
    previous = scored_row(45, BASE_INPUTS, row_id=1)
    row = scored_row(45, {**BASE_INPUTS, "weight_kg": 95.0})
    body = detail_of(row, previous)
    assert body["previous"]["change"] == "UP"
    assert body["changed_inputs"][0]["direction"] == "UP"


def test_no_model_means_no_comparison() -> None:
    # 옛 버전 보관 파일이 없어 모델을 못 찾으면 비교 없이 null (화면은 높아짐·낮아짐 문구를 안 띄움)
    previous = scored_row(45, BASE_INPUTS, row_id=1)
    row = scored_row(45, {**BASE_INPUTS, "weight_kg": 78.0})
    body = build_detail(row, previous, model=None)
    assert body["previous"]["change"] is None and body["previous"]["comparable_score"] is None
    assert body["changed_inputs"] == [{"feature": "weight_kg", "before": 80.0, "after": 78.0, "direction": None}]


def test_zero_coefficient_change_is_none() -> None:
    # 계수가 0인 값(예: v2 당뇨의 고혈압 가족력)이 바뀌면 확률이 그대로라 NONE
    model = load_model(Disease.DIABETES)
    zero_fields = [f for f in BASE_INPUTS if f.endswith("_history") and model.coefficients.get(f, 0.0) == 0.0]
    if not zero_fields:
        pytest.skip("지금 당뇨 모델엔 계수 0인 가족력이 없음")
    field = zero_fields[0]
    body = detail_of(scored_row(45, {**BASE_INPUTS, field: 1}), scored_row(45, BASE_INPUTS, row_id=1))
    assert body["changed_inputs"] == [{"feature": field, "before": 0, "after": 1, "direction": "NONE"}]
    assert body["previous"]["change"] == "SAME"
