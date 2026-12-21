"""ml/retrain.py 재학습 비교 (가상 데이터만, 실제 사용자 쌍 아님).

CI test 작업은 app 그룹만 설치해서 sklearn, mlflow, pyreadstat이 없음 → 없으면 건너뜀. 로컬은 --group ml로 실행.
"""

import hashlib
import json
import os
import re
import stat
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("numpy")
pytest.importorskip("pandas")
pytest.importorskip("sklearn")
pytest.importorskip("mlflow")
pytest.importorskip("pyreadstat")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.metrics import average_precision_score, roc_auc_score  # noqa: E402

from app.models.risk_predictions import Disease  # noqa: E402
from app.services.prediction.features import (  # noqa: E402
    DIABETES_FAMILY_FIELDS,
    FEATURE_NAMES,
    HYPERTENSION_FAMILY_FIELDS,
    SEX_CODE_BY_LABEL,
)
from app.services.prediction.health_age import estimate_health_age, factors_with_years, item_years  # noqa: E402
from app.services.prediction.model import LogisticModel, read_model_file  # noqa: E402
from ml import retrain as retrain_module  # noqa: E402
from ml.evaluate import count_wrong_sign  # noqa: E402
from ml.retrain import (  # noqa: E402
    AGE_DECADES,
    CANDIDATE_NAMES,
    BiasStatus,
    LevelChanges,
    OutOfBag,
    PairData,
    PersonCounts,
    RetrainResult,
    SelectionBiasCheck,
    age_decades,
    age_group_probability,
    body_from_target,
    brier_samples,
    build_updated_json,
    check_age_groups,
    check_beats_age_bmi,
    check_health_age,
    check_level_order,
    check_pair_calibration,
    check_refit_signs,
    check_selection_bias,
    choose_update,
    collect_out_of_bag,
    count_empty_rounds,
    count_monotonic_violations,
    count_persons,
    defer_reasons,
    discrimination_record,
    drop_duplicate_pairs,
    drop_invalid_rows,
    factor_screens,
    final_result,
    fit_calibration_line,
    fit_intercept_shift,
    fit_recalibration,
    has_enough_persons,
    health_age_gap,
    judge_not_worse_than_current,
    level_changes,
    log_to_mlflow,
    make_candidates,
    mlflow_record,
    needs_curve_review,
    needs_refit_checks,
    parse_args,
    person_bootstrap_rounds,
    person_folds,
    person_item_years,
    pooled_resamples,
    raw_health_ages,
    read_selection_bias,
    recalibrated_coefficients,
    record_health_age,
    record_overfitting,
    record_then_save,
    reference_values,
    relative_slopes,
    run_from_files,
    run_update_selection,
    select_pairs,
    summary_text,
)
from ml.retrain_compare import Criterion, Decision, DeferReason, Judgement  # noqa: E402
from ml.train import DISEASES, file_sha256, fit_coefficients, server_probability  # noqa: E402
from shared import atomic_file  # noqa: E402


def make_pair_rows() -> pd.DataFrame:
    """export_feedback.py CSV와 같은 컬럼의 가짜 쌍 3개 (당뇨 2, 고혈압 1). 입력 컬럼은 일부러 거꾸로 둠."""
    inputs = {name: float(i) for i, name in enumerate(FEATURE_NAMES)}
    rows = [
        {"seq": 1, "person": 1, "disease": "DIABETES", **inputs, "label": 1, "is_latest": 1, "gap_days": 3},
        {"seq": 2, "person": 2, "disease": "HYPERTENSION", **inputs, "label": 0, "is_latest": 1, "gap_days": 5},
        {"seq": 3, "person": 2, "disease": "DIABETES", **inputs, "label": 0, "is_latest": 1, "gap_days": 5},
    ]
    columns = ["seq", "person", "disease", *reversed(FEATURE_NAMES), "label", "is_latest", "gap_days"]
    return pd.DataFrame(rows, columns=columns)


def test_unknown_family_value_has_no_health_age_years_like_server() -> None:
    # 국건영 행에는 원래 답이 없지만 v4 모름은 가족력 값이 0, 1이 아닌 비율 → 서버 explain_row처럼 가감 나이 0
    coefficients = dict.fromkeys(FEATURE_NAMES, 0.0) | {"age": 0.05, "bmi": 0.1, "father_diabetes_history": 0.3}
    model = LogisticModel(
        model_version="diabetes_risk:check",
        disease=Disease.DIABETES,
        intercept=-5.0,
        coefficients=coefficients,
        means=dict.fromkeys(FEATURE_NAMES, 0.0),
    )
    item_fields = ("bmi", "smoking_current", "alcohol_frequency", "alcohol_amount", *DIABETES_FAMILY_FIELDS)
    means = dict.fromkeys(item_fields, 0.0) | {"bmi": 24.0, "father_diabetes_history": 0.3}
    means_by_sex = {"MALE": means, "FEMALE": means}
    row = dict.fromkeys(FEATURE_NAMES, 0.0) | {"sex": 1.0, "age": 45.0, "bmi": 26.0, "father_diabetes_history": 0.1381}
    unknown = pd.DataFrame([row], columns=list(FEATURE_NAMES))

    assert raw_health_ages(model, unknown, means_by_sex)[0] == pytest.approx(49.0)  # 45 + 0.1 × 2 ÷ 0.05, 가족력 0
    assert dict(person_item_years(model, unknown, means_by_sex)[0])["father_diabetes_history"] == 0.0
    known = unknown.assign(father_diabetes_history=0.0)  # 아니요는 그대로 0.3 × (0 − 0.3) ÷ 0.05
    assert dict(person_item_years(model, known, means_by_sex)[0])["father_diabetes_history"] == pytest.approx(-1.8)


def test_select_pairs_keeps_one_disease_in_feature_order() -> None:
    # CSV의 DIABETES와 train.py의 diabetes를 code로 잇고, 입력은 서버, 학습과 같은 FEATURE_NAMES 순서여야 계수와 맞음
    data = select_pairs(make_pair_rows(), DISEASES["diabetes"])

    assert list(data.x.columns) == list(FEATURE_NAMES)
    assert list(data.y) == [1, 0]
    assert list(data.person) == [1, 2]


def test_select_pairs_hypertension_only() -> None:
    data = select_pairs(make_pair_rows(), DISEASES["hypertension"])

    assert list(data.y) == [0]
    assert list(data.person) == [2]


def test_drop_invalid_rows_counts_by_reason() -> None:
    # 정답이 2이거나 비어 있으면 학습에 못 씀 → 빼고, 몇 개를 왜 뺐는지 개수만 남김 (행 내용은 안 남김)
    rows = make_pair_rows()
    rows.loc[0, "label"] = 2
    rows.loc[1, "label"] = None

    kept, dropped = drop_invalid_rows(rows)

    assert list(kept["seq"]) == [3]
    assert pd.api.types.is_integer_dtype(kept["label"])
    assert dropped == {"missing_value": 1, "bad_label": 1}


def test_drop_invalid_rows_missing_input() -> None:
    rows = make_pair_rows()
    rows.loc[1, "bmi"] = None

    kept, dropped = drop_invalid_rows(rows)

    assert list(kept["seq"]) == [1, 3]
    assert dropped == {"missing_value": 1, "bad_label": 0}


def test_drop_duplicate_pairs_keeps_one_of_same_person_inputs_label() -> None:
    # 같은 사람이 같은 입력, 같은 정답을 여러 번 내면 그 사람이 몇 배로 세짐 → 하나만 남김.
    # 정답이 다르면(지난번 위험, 이번 정상) 둘 다 남김 (12/8 섞인 사람)
    rows = make_pair_rows()
    same = rows.iloc[[0]].assign(seq=4)
    label_changed = rows.iloc[[0]].assign(seq=5, label=0)
    rows = pd.concat([rows, same, label_changed], ignore_index=True)

    kept, n_dropped = drop_duplicate_pairs(rows)

    assert list(kept["seq"]) == [1, 2, 3, 5]
    assert n_dropped == 1


def test_count_persons_counts_mixed_person_on_both_sides() -> None:
    # 최소 인원은 쌍 수가 아니라 사람 수. 정답이 섞인 사람(3번)은 위험, 정상 양쪽에 셈 (12/8)
    person = pd.Series([1, 2, 3, 3, 4, 4])
    label = pd.Series([1, 0, 1, 0, 0, 0])

    counts = count_persons(person, label)

    assert counts == PersonCounts(positive=2, negative=3, mixed=1, total=4)


def test_has_enough_persons_needs_100_people_each() -> None:
    # 위험, 정상 중 하나라도 100명 미만이면 학습하지 않고 판정 안 함 (Vergouwe 2005, Snell 2021)
    assert has_enough_persons(PersonCounts(positive=100, negative=100, mixed=0, total=200))
    assert not has_enough_persons(PersonCounts(positive=99, negative=500, mixed=0, total=599))
    assert not has_enough_persons(PersonCounts(positive=500, negative=99, mixed=0, total=599))


def make_bias_summary(
    inputs: dict[str, dict[str, Any]] | None, n_paired: int = 120, disease: str = "DIABETES"
) -> dict[str, Any]:
    """check_input_drift.py --summary와 같은 모양의 가짜 집계 (한 질환). 숫자는 가상 값."""
    return {
        "run_date": "2026-12-10",
        "diseases": [
            # 버전은 아래 재학습 테스트의 지금 모델(make_run_spec)과 같게: 다르면 판단 불가 (VERSION_MISMATCH)
            {
                "disease": disease,
                "model_version": "diabetes_risk:v2",
                "n_all": 400,
                "n_paired": n_paired,
                "inputs": inputs,
            }
        ],
    }


def test_selection_bias_passes_when_used_inputs_are_close() -> None:
    # 모델이 쓰는 입력이 모두 |SMD| 0.1 미만이면 치우침 없음 (Austin 2009)
    summary = make_bias_summary({"age": {"smd": 0.09, "is_used": True}, "bmi": {"smd": -0.05, "is_used": True}})

    check = check_selection_bias(summary, DISEASES["diabetes"], n_paired=120)

    assert check.status is BiasStatus.OK
    assert check.flagged == {}


def test_selection_bias_defers_when_any_used_input_reaches_0_1() -> None:
    # 하나라도 |SMD| 0.1 이상이면 판정 미룸. 음수도 크기로 보고, 0.1 딱 그 값도 걸림 (check_input_drift.py와 같은 기준)
    summary = make_bias_summary(
        {
            "age": {"smd": -0.1, "is_used": True},
            "bmi": {"smd": 0.02, "is_used": True},
            "alcohol_frequency": {"smd": 0.3, "is_used": True},
        }
    )

    check = check_selection_bias(summary, DISEASES["diabetes"], n_paired=120)

    assert check.status is BiasStatus.BIASED
    assert check.flagged == {"age": -0.1, "alcohol_frequency": 0.3}  # 걸린 입력 이름과 SMD (집계 숫자만)


def test_selection_bias_ignores_unused_inputs_and_missing_smd() -> None:
    # 계수 0인 입력(is_used false)은 점수에 영향이 없어 빼고, SMD가 없는 입력(값이 모두 같음)도 빼서 check_input_drift.py "다름" 표시와 같게
    summary = make_bias_summary(
        {
            "father_hypertension_history": {"smd": 0.5, "is_used": False},
            "smoking_current": {"smd": None, "is_used": True},
            "age": {"smd": 0.0, "is_used": True},
        }
    )

    check = check_selection_bias(summary, DISEASES["diabetes"], n_paired=120)

    assert check.status is BiasStatus.OK


def test_selection_bias_undecided_without_file_or_disease() -> None:
    # 검사 결과가 없으면 치우침을 모르는 것이라 판단 불가 (통과로 두지 않음)
    assert check_selection_bias(None, DISEASES["diabetes"], n_paired=120).status is BiasStatus.NO_FILE

    only_hypertension = make_bias_summary({"age": {"smd": 0.0, "is_used": True}}, disease="HYPERTENSION")
    check = check_selection_bias(only_hypertension, DISEASES["diabetes"], n_paired=120)

    assert check.status is BiasStatus.NO_DISEASE


def test_selection_bias_undecided_when_too_few_paired() -> None:
    # 쌍 있는 사람이 30명 미만이면 check_input_drift.py가 숫자를 안 남김(inputs null) → 판단 불가
    check = check_selection_bias(make_bias_summary(None, n_paired=20), DISEASES["diabetes"], n_paired=20)

    assert check.status is BiasStatus.TOO_FEW_PAIRED


def test_selection_bias_undecided_when_paired_count_differs() -> None:
    # 집계의 쌍 있는 사람 수가 이번 CSV와 다르면 다른 시점, 다른 사람들을 본 결과라 판단 불가
    summary = make_bias_summary({"age": {"smd": 0.0, "is_used": True}}, n_paired=120)

    check = check_selection_bias(summary, DISEASES["diabetes"], n_paired=121)

    assert check.status is BiasStatus.COUNT_MISMATCH


def test_selection_bias_undecided_when_summary_model_version_differs() -> None:
    # 쌍 CSV는 내보낸 서버의 변환 규칙을 따름 (v3 서버는 가족력 모름 = 0, v4부터 "예" 비율).
    # 같은 실행에서 쓴 집계의 모델 버전이 지금 모델과 다르면 다른 규칙의 입력이라 판단 불가 (#564 CodeRabbit 리뷰)
    summary = make_bias_summary({"age": {"smd": 0.0, "is_used": True}})
    summary["diseases"][0]["model_version"] = "diabetes_risk:v3"

    check = check_selection_bias(summary, DISEASES["diabetes"], n_paired=120, model_version="diabetes_risk:v4")
    assert check.status is BiasStatus.VERSION_MISMATCH
    assert check.judgement is Judgement.UNDECIDED

    summary["diseases"][0]["model_version"] = "diabetes_risk:v4"
    same = check_selection_bias(summary, DISEASES["diabetes"], n_paired=120, model_version="diabetes_risk:v4")
    assert same.status is BiasStatus.OK


def test_selection_bias_judgement_passes_only_without_bias() -> None:
    # 기준 목록의 치우침 칸: 치우침 없음만 통과. 치우침 있음, 판단 불가는 모두 UNDECIDED라 교체되지 않음
    # ("치우침 있음"을 판정 미룸 이유로 따로 남기는 건 결과 이유 단계에서)
    for status in BiasStatus:
        expected = Judgement.PASS if status is BiasStatus.OK else Judgement.UNDECIDED
        assert SelectionBiasCheck(status).judgement == expected


ENOUGH_PERSONS = PersonCounts(positive=100, negative=100, mixed=0, total=200)
ALL_CRITERIA_PASS = dict.fromkeys(Criterion, Judgement.PASS)


def test_defer_reasons_collects_every_reason() -> None:
    # 판정 미룸 이유는 하나 걸려도 나머지를 다 확인해 같이 남김 ("사람도 부족하고 치우침도 있음"이 한 번에 보이게)
    few = PersonCounts(positive=50, negative=300, mixed=0, total=350)
    biased = SelectionBiasCheck(BiasStatus.BIASED, {"age": 0.3})

    assert defer_reasons(few, empty_rounds=2, bias=biased) == (
        DeferReason.TOO_FEW_PERSONS,
        DeferReason.EMPTY_ROUNDS,
        DeferReason.SELECTION_BIAS,
    )
    assert defer_reasons(ENOUGH_PERSONS, empty_rounds=0, bias=biased) == (DeferReason.SELECTION_BIAS,)


def test_defer_reasons_empty_when_ready_or_bias_unknown() -> None:
    # 치우침 파일이 없거나 30명 미만이면 판정 미룸이 아니라 판단 불가 (치우침이 "있다"는 증거가 아님)
    assert defer_reasons(ENOUGH_PERSONS, empty_rounds=0, bias=SelectionBiasCheck(BiasStatus.OK)) == ()
    assert defer_reasons(ENOUGH_PERSONS, empty_rounds=0, bias=SelectionBiasCheck(BiasStatus.NO_FILE)) == ()


def test_final_result_defers_with_reasons_and_bias_smd() -> None:
    # 판정 미룸이면 고르기, 기준 판정을 하지 않고, 이유와 걸린 입력의 SMD를 남김
    biased = SelectionBiasCheck(BiasStatus.BIASED, {"bmi": -0.15})

    result = final_result((DeferReason.SELECTION_BIAS,), chosen=None, judgements={}, bias=biased)

    assert result.decision is Decision.NOT_JUDGED
    assert result.defer_reasons == (DeferReason.SELECTION_BIAS,)
    assert result.bias_smd == {"bmi": -0.15}


def test_final_result_keeps_when_current_is_best() -> None:
    # 고르기에서 "그대로 쓰기"가 뽑히면 기준 탈락과 다른 이유로 유지 (v2가 가장 좋음)
    result = final_result((), chosen="keep", judgements={}, bias=SelectionBiasCheck(BiasStatus.OK))

    assert result.decision is Decision.KEEP_CURRENT_BEST
    assert result.chosen == "keep"


def test_final_result_separates_replace_fail_and_undecided() -> None:
    # 고친 후보가 뽑힌 뒤: 기준 모두 통과면 교체, 하나라도 탈락이면 기준 탈락으로 유지, 탈락 없이 판단 불가면 판단 불가로 유지
    ok = SelectionBiasCheck(BiasStatus.OK)

    assert final_result((), "intercept", ALL_CRITERIA_PASS, ok).decision is Decision.REPLACE
    failed = {**ALL_CRITERIA_PASS, Criterion.SLOPE: Judgement.FAIL}
    assert final_result((), "intercept", failed, ok).decision is Decision.KEEP
    unknown_bias = {**ALL_CRITERIA_PASS, Criterion.SELECTION_BIAS: Judgement.UNDECIDED}
    no_file = SelectionBiasCheck(BiasStatus.NO_FILE)
    assert final_result((), "intercept", unknown_bias, no_file).decision is Decision.KEEP_UNDECIDED


def test_read_selection_bias_reads_json_or_none(tmp_path: Path) -> None:
    # 파일이 없으면 None (→ 판단 불가), 있으면 check_input_drift.py가 쓴 JSON 그대로
    assert read_selection_bias(None) is None
    assert read_selection_bias(tmp_path / "missing.json") is None

    path = tmp_path / "selection_bias.json"
    summary = make_bias_summary({"age": {"smd": 0.0, "is_used": True}})
    path.write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")

    assert read_selection_bias(path) == summary


def test_fit_intercept_shift_recovers_known_shift() -> None:
    # ② 절편만: v2 로짓은 그대로 두고 더할 값 a 하나만 맞춤. 정답을 v2 로짓 + 0.7로 일부러 옮긴 가짜 데이터에서 0.7을 되찾아야 함
    rng = np.random.default_rng(0)
    logit = rng.normal(-0.5, 1.2, 20000)
    y = (rng.random(20000) < 1 / (1 + np.exp(-(logit + 0.7)))).astype(int)

    shift = fit_intercept_shift(logit, y)

    assert abs(shift - 0.7) < 0.05


def test_fit_intercept_shift_is_zero_when_already_calibrated() -> None:
    rng = np.random.default_rng(1)
    logit = rng.normal(-0.5, 1.2, 20000)
    y = (rng.random(20000) < 1 / (1 + np.exp(-logit))).astype(int)

    assert abs(fit_intercept_shift(logit, y)) < 0.05


def test_fit_intercept_shift_converges_on_extreme_logits() -> None:
    # 로짓이 모두 아주 낮고(약 −3.1) 정답이 반반이면 뉴턴법은 발산할 수 있음(#355 리뷰) → 반드시 끝나는 구간 좁히기로 같은 답
    logit = np.full(200, -3.10426)
    y = np.array([0, 1] * 100)

    shift = fit_intercept_shift(logit, y)

    assert shift is not None
    assert shift == pytest.approx(3.10426, abs=1e-6)  # 평균 예측이 정답 비율 0.5가 되는 값


def test_fit_intercept_shift_cannot_be_computed_with_one_label() -> None:
    # 정답이 한쪽만 있으면 맞는 절편이 없음(무한대) → 멈추지 않고 계산 불가(None), 평균만 맞추기 후보는 그 회차 실패
    assert fit_intercept_shift(np.zeros(50), np.ones(50, dtype=int)) is None
    assert fit_intercept_shift(np.zeros(50), np.zeros(50, dtype=int)) is None


def test_fit_recalibration_recovers_known_intercept_and_slope() -> None:
    # ③ 절편과 기울기: sigmoid(a + b × v2 로짓). a=0.5, b=0.8로 만든 가짜 데이터에서 둘 다 되찾아야 함
    rng = np.random.default_rng(2)
    logit = rng.normal(-0.5, 1.2, 20000)
    y = (rng.random(20000) < 1 / (1 + np.exp(-(0.5 + 0.8 * logit)))).astype(int)

    fit = fit_recalibration(logit, y)

    assert fit is not None
    intercept, slope = fit
    assert abs(intercept - 0.5) < 0.05
    assert abs(slope - 0.8) < 0.05


def test_fit_recalibration_drops_when_slope_not_positive() -> None:
    # b ≤ 0이면 순서가 뒤집혀(위험한 사람이 더 낮게) 쓸 수 없음 → ③ 탈락(None)
    rng = np.random.default_rng(3)
    logit = rng.normal(-0.5, 1.2, 20000)
    y = (rng.random(20000) < 1 / (1 + np.exp(-(0.2 - 0.5 * logit)))).astype(int)

    assert fit_recalibration(logit, y) is None


def test_recalibrated_coefficients_match_recalibrated_probability() -> None:
    # 서버는 절편 + 계수 × 입력만 계산함 → ②③의 a, b를 계수로 바꿔도 sigmoid(a + b × v2 로짓)과 같은 확률이어야 함
    rng = np.random.default_rng(4)
    x = pd.DataFrame(rng.normal(size=(50, len(FEATURE_NAMES))), columns=list(FEATURE_NAMES))
    intercept = -3.0
    values = rng.normal(0, 0.3, len(FEATURE_NAMES))
    coefficients = {name: float(values[i]) for i, name in enumerate(FEATURE_NAMES)}
    logit = intercept + sum(coefficients[name] * x[name].to_numpy() for name in FEATURE_NAMES)

    new_intercept, new_coefficients = recalibrated_coefficients(intercept, coefficients, 0.4, 0.7)

    expected = 1 / (1 + np.exp(-(0.4 + 0.7 * logit)))
    actual = server_probability({"intercept": new_intercept, "coefficients": new_coefficients}, x)
    assert np.max(np.abs(actual - expected)) < 1e-9


def make_v2_spec() -> dict[str, Any]:
    """서버 v2 JSON과 같은 모양의 가짜 스펙 (숫자는 가짜)."""
    return {
        "model_version": "diabetes_risk:v2",
        "mlflow_run_id": "v2-run",
        "disease": "DIABETES",
        "features": list(FEATURE_NAMES),
        "intercept": -3.0,
        "coefficients": dict.fromkeys(FEATURE_NAMES, 0.1),
        "means": {name: float(i) for i, name in enumerate(FEATURE_NAMES)},
        "means_by_sex": {"MALE": {"bmi": 24.5}, "FEMALE": {"bmi": 23.1}},
    }


def test_build_updated_json_keeps_v2_means_and_bumps_version() -> None:
    # 평균(건강 나이, 요인 기준)은 국건영 v2 값 그대로, 버전만 v3, 실행 번호는 이번 재학습 (12/8)
    v2 = make_v2_spec()
    coefficients = dict.fromkeys(FEATURE_NAMES, 0.2)

    spec = build_updated_json(v2, intercept=-2.5, coefficients=coefficients, run_id="retrain-run")

    assert spec["model_version"] == "diabetes_risk:v3"
    assert spec["mlflow_run_id"] == "retrain-run"
    assert spec["intercept"] == -2.5
    assert spec["coefficients"] == coefficients
    assert spec["means"] == v2["means"]
    assert spec["means_by_sex"] == v2["means_by_sex"]
    assert LogisticModel.from_dict(spec).model_version == "diabetes_risk:v3"


def test_person_bootstrap_rounds_keep_each_person_whole_and_repeat_with_same_seed() -> None:
    # 한 사람의 쌍은 비슷해서, 쌍 단위로 뽑으면 같은 사람이 학습과 시험 양쪽에 섞임 → 사람 단위로 통째로 뽑음
    person = pd.Series([1, 1, 2, 3, 3, 3, 4, 5])
    rows_per_person = person.value_counts()

    first = person_bootstrap_rounds(person, n_rounds=20, seed=7)
    second = person_bootstrap_rounds(person, n_rounds=20, seed=7)

    assert len(first) == 20
    for (inside, outside), (inside_again, outside_again) in zip(first, second, strict=True):
        assert np.array_equal(inside, inside_again)
        assert np.array_equal(outside, outside_again)
        drawn = set(person.iloc[inside])
        assert drawn.isdisjoint(set(person.iloc[outside]))
        assert drawn | set(person.iloc[outside]) == set(person)
        drawn_counts = person.iloc[inside].value_counts()
        assert all(drawn_counts[p] % rows_per_person[p] == 0 for p in drawn)
        assert sum(drawn_counts[p] // rows_per_person[p] for p in drawn) == person.nunique()  # 뽑는 사람 수 = 사람 수


def make_fake_inputs(n_rows: int, seed: int) -> tuple[pd.DataFrame, pd.Series]:
    """나이, BMI, 가족력이 위험을 올리는 가상 사람들 (국건영도 사용자도 아님). test_train.py와 같은 방식."""
    rng = np.random.default_rng(seed)
    x = pd.DataFrame(0.0, index=range(n_rows), columns=list(FEATURE_NAMES))
    x["sex"] = rng.integers(1, 3, n_rows)
    x["age"] = rng.integers(30, 70, n_rows)
    x["bmi"] = rng.normal(24, 3, n_rows).round(1)
    x["father_diabetes_history"] = rng.integers(0, 2, n_rows)
    x["smoking_current"] = rng.integers(0, 2, n_rows)
    z = -9 + 0.06 * x["age"] + 0.2 * x["bmi"] + 0.8 * x["father_diabetes_history"]
    y = pd.Series((rng.random(n_rows) < 1 / (1 + np.exp(-z))).astype(int))
    return x, y


def test_candidates_predict_probability_for_each_test_row() -> None:
    # 후보 5개가 같은 모양(학습용 쌍으로 만들기 → 시험 입력에 확률)이어야 100번 돌리며 똑같이 비교할 수 있음
    cfg = DISEASES["diabetes"]
    knhanes_x, knhanes_y = make_fake_inputs(1200, seed=5)
    intercept, coefficients = fit_coefficients(knhanes_x, knhanes_y, cfg)
    current_spec = {"intercept": intercept, "coefficients": coefficients}
    pairs_x, pairs_y = make_fake_inputs(400, seed=6)
    test_x, _ = make_fake_inputs(50, seed=7)

    candidates = make_candidates(current_spec, cfg, knhanes_x, knhanes_y)

    assert tuple(candidates) == CANDIDATE_NAMES
    for name, candidate in candidates.items():
        p = candidate(pairs_x, pairs_y, test_x)
        assert p is not None, name
        assert len(p) == 50, name
        assert np.all((p > 0) & (p < 1)), name


def test_keep_candidate_is_current_model() -> None:
    cfg = DISEASES["diabetes"]
    knhanes_x, knhanes_y = make_fake_inputs(1200, seed=5)
    intercept, coefficients = fit_coefficients(knhanes_x, knhanes_y, cfg)
    current_spec = {"intercept": intercept, "coefficients": coefficients}
    pairs_x, pairs_y = make_fake_inputs(400, seed=6)
    test_x, _ = make_fake_inputs(50, seed=7)

    keep = make_candidates(current_spec, cfg, knhanes_x, knhanes_y)["keep"]

    assert np.array_equal(keep(pairs_x, pairs_y, test_x), server_probability(current_spec, test_x))


# ───── 국건영 나이대별 상대 기울기 (12/14, plan "재학습 안전 검사에 나이대별 보정 추가") ─────
def to_logit(p: np.ndarray) -> np.ndarray:
    return np.log(p / (1 - p))


def make_age_group_case(seed: int) -> tuple[np.ndarray, np.ndarray, pd.Series]:
    """나이대마다 보정이 맞는 지금 모델의 확률, 정답, 나이 (가상 6,000명)."""
    cfg = DISEASES["diabetes"]
    x, y = make_fake_inputs(6000, seed=seed)
    intercept, coefficients = fit_coefficients(x, y, cfg)
    return server_probability({"intercept": intercept, "coefficients": coefficients}, x), y.to_numpy(), x["age"]


def test_age_decades_group_by_ten_years_and_refuse_ages_outside_the_input_range() -> None:
    assert AGE_DECADES == (30, 40, 50, 60)
    assert age_decades(pd.Series([30, 39, 40, 59, 60, 69])).tolist() == [30, 30, 40, 50, 60, 60]
    for outside in (29, 70):
        with pytest.raises(ValueError):
            age_decades(pd.Series([45, outside]))


def test_relative_slopes_do_not_change_when_the_whole_score_is_recalibrated() -> None:
    # ③은 로짓을 a + b × 로짓으로 바꿈 → 나이대 기울기가 모두 ÷ b. 절대값이면 사용자 쌍이 국건영과 다른 것만으로
    # 탈락(12/8에 뺀 "국건영 보정 v2 수준"). 상대값(나이대 ÷ 전체)은 그대로여야 함
    p, y, age = make_age_group_case(seed=21)
    recalibrated = 1 / (1 + np.exp(-(0.3 + 0.75 * to_logit(p))))
    decades = age_decades(age)

    before = relative_slopes(y, p, decades)
    after = relative_slopes(y, recalibrated, decades)

    assert before is not None and after is not None
    assert set(before) == set(AGE_DECADES)
    for decade in AGE_DECADES:
        assert after[decade] == pytest.approx(before[decade], abs=1e-4)


def test_relative_slopes_are_uncomputable_when_a_decade_has_one_label_only() -> None:
    p, y, age = make_age_group_case(seed=22)
    decades = age_decades(age)
    y = y.copy()
    y[decades == 30] = 0  # 30대에 위험이 한 명도 없음

    assert relative_slopes(y, p, decades) is None


def test_fit_calibration_line_converges_when_one_group_is_far_off() -> None:
    # 30대만 로짓 3배 → 전체 보정선 답이 시작점(0, 1)에서 멀어 걸음을 줄이지 않는 뉴턴법은 발산 (12/14 나이대 테스트에서 찾음)
    # 답(최대 우도)은 있으므로 계산 불가가 아니라 그 답을 내야 함. 답이면 기울기 식(점수 방정식)이 0
    p, y, age = make_age_group_case(seed=23)
    logit = to_logit(p)
    in_30s = age_decades(age) == 30
    logit[in_30s] = 3 * logit[in_30s]

    # 전체, 그리고 30대만 (나이대 기울기는 그 나이대 사람만으로 구함)
    for rows in (np.ones(len(y), dtype=bool), in_30s):
        line = fit_calibration_line(logit[rows], y[rows])

        assert line is not None
        fitted = 1 / (1 + np.exp(-(line[0] + line[1] * logit[rows])))
        assert np.sum(y[rows] - fitted) == pytest.approx(0, abs=1e-6)
        assert np.sum((y[rows] - fitted) * logit[rows]) == pytest.approx(0, abs=1e-6)


def test_age_group_check_fails_a_candidate_that_only_skews_one_decade() -> None:
    # 30대만 점수 차이를 3배로 벌린 후보 → 30대 기울기가 약 1/3. 그 모델 전체 기울기도 같이 낮아져서(30대가 섞임)
    # 상대값으로는 30대가 가장 낮고 다른 나이대가 1 위로 올라감 → 모양이 확실히 틀어져 탈락. 지금 모델은 1 근처
    p, y, age = make_age_group_case(seed=23)
    decades = age_decades(age)
    skewed = p.copy()
    in_30s = decades == 30
    skewed[in_30s] = 1 / (1 + np.exp(-3 * to_logit(p[in_30s])))

    check = check_age_groups(y, p, skewed, age, n_bootstrap=100, seed=5)

    assert check.judgement == Judgement.FAIL
    assert all(check.candidate[30][1] < check.candidate[decade][0] for decade in (40, 50, 60))
    assert check.current[30][0] <= 1 <= check.current[30][1]
    assert check.uncomputable_rounds == 0


def test_age_group_check_passes_the_same_model_and_repeats_with_the_same_seed() -> None:
    p, y, age = make_age_group_case(seed=24)

    first = check_age_groups(y, p, p, age, n_bootstrap=100, seed=5)
    second = check_age_groups(y, p, p, age, n_bootstrap=100, seed=5)

    assert first.judgement == Judgement.PASS
    assert first.current == first.candidate  # 같은 회차, 같은 사람으로 짝지어 잼
    assert first == second
    record = first.record()
    assert set(record) == {
        f"{model}_{decade}_{part}"
        for model in ("current", "candidate")
        for decade in AGE_DECADES
        for part in ("point", "low", "high")
    } | {"uncomputable_rounds"}
    assert all(isinstance(value, float) for value in record.values())


def counting_fit(calls: list[list[int]]) -> Any:
    """받은 국건영 행 번호를 적어 두고 나이만 쓰는 계수를 돌려주는 가짜 학습 함수."""

    def fit(x: pd.DataFrame, y: pd.Series) -> tuple[float, dict[str, float]]:
        calls.append(x.index.tolist())
        return -5.0, dict.fromkeys(FEATURE_NAMES, 0.0) | {"age": 0.05}

    return fit


def test_age_group_probability_refit_with_knhanes_predicts_each_fold_from_the_other_folds() -> None:
    # ④는 국건영으로 학습 → 건강 나이 검사와 같은 5겹, 조각마다 나머지로 학습해 뺀 조각만 예측 (학습한 사람을 채점하지 않음)
    knhanes_x, knhanes_y = make_fake_inputs(500, seed=25)
    calls: list[list[int]] = []

    probability = age_group_probability("refit_with_knhanes", counting_fit(calls), knhanes_x, knhanes_y, seed=7)

    assert len(calls) == 5
    times_trained = pd.Series([row for rows in calls for row in rows]).value_counts()
    assert set(times_trained.index) == set(range(500)) and set(times_trained) == {4}  # 사람마다 4번 학습, 1번 예측
    spec = {"intercept": -5.0, "coefficients": dict.fromkeys(FEATURE_NAMES, 0.0) | {"age": 0.05}}
    assert probability == pytest.approx(server_probability(spec, knhanes_x))


def test_age_group_probability_pairs_only_uses_the_final_model_once() -> None:
    # ⑤는 국건영을 학습에 안 쓰므로 최종 계수로 국건영 전체를 한 번 예측
    knhanes_x, knhanes_y = make_fake_inputs(500, seed=26)
    calls: list[list[int]] = []

    probability = age_group_probability("refit_pairs_only", counting_fit(calls), knhanes_x, knhanes_y, seed=7)

    assert len(calls) == 1
    assert len(probability) == 500


def make_pair_data(n_persons: int, seed: int) -> PairData:
    """사람마다 쌍 1–3개인 가상 쌍 (입력, 정답 모두 가짜)."""
    rng = np.random.default_rng(seed)
    person = pd.Series(np.repeat(np.arange(1, n_persons + 1), rng.integers(1, 4, n_persons)))
    x, y = make_fake_inputs(len(person), seed)
    return PairData(x=x, y=y, person=person)


def test_collect_out_of_bag_stacks_predictions_round_by_round() -> None:
    # Davis 2019 "Holdout set predictions are pooled across iterations": 평균내지 않고 (회차, 쌍) 한 줄씩 쌓음
    data = make_pair_data(40, seed=8)
    rounds = person_bootstrap_rounds(data.person, n_rounds=30, seed=9)
    candidates = {
        "constant": lambda train_x, train_y, test_x: np.full(len(test_x), 0.3),
        "age": lambda train_x, train_y, test_x: test_x["age"].to_numpy() / 100,
        "never": lambda train_x, train_y, test_x: None,
    }

    result = collect_out_of_bag(data, candidates, rounds)

    expected_rounds = np.concatenate([np.full(len(outside), r) for r, (_, outside) in enumerate(rounds)])
    expected_pairs = np.concatenate([outside for _, outside in rounds])
    assert np.array_equal(result.round_ids, expected_rounds)
    assert np.array_equal(result.pair_ids, expected_pairs)
    assert np.allclose(result.predictions["constant"], 0.3)
    assert np.allclose(result.predictions["age"], data.x["age"].to_numpy()[expected_pairs] / 100)
    assert np.all(np.isnan(result.predictions["never"]))
    assert result.failed_rounds == {"constant": 0, "age": 0, "never": 30}


def test_collect_out_of_bag_trains_only_on_drawn_pairs_each_round() -> None:
    # "학습한 정답의 평균"을 내는 후보: 줄마다 그 회차에 뽑힌 쌍으로만 학습한 값이어야 함 → 안 뽑힌 쌍으로 학습하면(누수) 실패
    data = make_pair_data(40, seed=10)
    rounds = person_bootstrap_rounds(data.person, n_rounds=30, seed=11)
    candidates = {"train_mean": lambda train_x, train_y, test_x: np.full(len(test_x), float(train_y.mean()))}

    result = collect_out_of_bag(data, candidates, rounds)

    labels = data.y.to_numpy()
    expected = np.array([labels[rounds[r][0]].mean() for r in result.round_ids])
    assert np.allclose(result.predictions["train_mean"], expected)


def test_pooled_resamples_draw_people_and_one_round_each() -> None:
    # 사람 단위(Pang 2023): 사람을 사람 수만큼 다시 뽑고, 뽑힌 사람마다 그 사람이 빠졌던 회차 하나의 쌍 전부를 씀
    data = make_pair_data(40, seed=12)
    rounds = person_bootstrap_rounds(data.person, n_rounds=30, seed=13)
    oob = collect_out_of_bag(data, {"flat": lambda train_x, train_y, test_x: np.full(len(test_x), 0.5)}, rounds)
    person = data.person.to_numpy()
    pairs_per_person = data.person.value_counts()
    eligible = np.unique(person[oob.pair_ids])

    first = pooled_resamples(oob, data.person, n_rounds=50, seed=14)
    second = pooled_resamples(oob, data.person, n_rounds=50, seed=14)

    assert len(first) == 50
    assert all(np.array_equal(a, b) for a, b in zip(first, second, strict=True))
    chosen_rounds: dict[int, set[int]] = {}
    for rows in first:
        groups = pd.DataFrame({"person": person[oob.pair_ids[rows]], "round": oob.round_ids[rows]})
        draws = 0
        for (p, r), group in groups.groupby(["person", "round"]):
            assert p in set(person[rounds[r][1]])  # 그 사람이 빠졌던 회차
            assert len(group) % pairs_per_person[p] == 0  # 그 회차의 그 사람 쌍 전부
            draws += len(group) // pairs_per_person[p]
            chosen_rounds.setdefault(int(p), set()).add(int(r))
        assert draws == len(eligible)  # 뽑는 크기 = 대상 사람 수 (Davis "samples of equal size")
    assert any(len(picked) > 1 for picked in chosen_rounds.values())  # 회차를 고정하지 않고 무작위로 고름


def test_brier_samples_skip_candidates_that_failed_any_round() -> None:
    # 잘 맞는 후보가 Brier가 작음. 한 회차라도 만들 수 없던 후보(③ 기울기 ≤ 0)는 뺌: 실패 회차를 빼면 그 후보에 유리해짐
    data = make_pair_data(60, seed=15)
    rounds = person_bootstrap_rounds(data.person, n_rounds=30, seed=16)
    labels = data.y.to_numpy()
    calls = {"count": 0}

    def sometimes(train_x: pd.DataFrame, train_y: pd.Series, test_x: pd.DataFrame) -> np.ndarray | None:
        calls["count"] += 1
        return None if calls["count"] == 3 else np.full(len(test_x), 0.5)

    candidates = {
        # 위험 0.7, 정상 0.2: 제곱오차가 0.09, 0.04로 달라 회차마다 뽑힌 위험 비율에 따라 Brier가 달라짐 (#477 CodeRabbit)
        "good": lambda train_x, train_y, test_x: np.where(labels[test_x.index] == 1, 0.7, 0.2),
        "good_copy": lambda train_x, train_y, test_x: np.where(labels[test_x.index] == 1, 0.7, 0.2),
        "flat": lambda train_x, train_y, test_x: np.full(len(test_x), 0.5),
        "flat_copy": lambda train_x, train_y, test_x: np.full(len(test_x), 0.5),
        "sometimes": sometimes,
    }
    oob = collect_out_of_bag(data, candidates, rounds)

    first = brier_samples(oob, data.y, data.person, n_rounds=200, seed=17)
    second = brier_samples(oob, data.y, data.person, n_rounds=200, seed=17)

    assert oob.failed_rounds["sometimes"] == 1
    assert set(first) == {"good", "good_copy", "flat", "flat_copy"}
    # 짝지은 비교: 회차마다 모든 후보를 같은 줄로 재야 예측이 같은 두 후보의 Brier가 회차마다 똑같음.
    # 0.5 고정 후보는 어떤 줄을 뽑아도 Brier가 0.25라 짝을 못 지어도 같게 나옴 → 예측이 사람마다 다른 후보로 봄 (12/16)
    assert np.std(first["good"]) > 0  # 뽑힌 줄에 따라 값이 달라지는 후보여야 이 확인이 의미 있음
    assert np.array_equal(first["good"], first["good_copy"])
    assert np.array_equal(first["flat"], first["flat_copy"])
    assert all(len(values) == 200 and np.all(np.isfinite(values)) for values in first.values())
    assert np.median(first["good"]) < np.median(first["flat"])
    assert all(np.array_equal(first[name], second[name]) for name in first)


def test_count_empty_rounds_counts_rounds_without_both_labels_left_out() -> None:
    # 안 뽑힌 쪽에 위험이나 정상이 0명이면 그 회차로는 가려내는 힘을 잴 수 없음 → 1번이라도 나오면 판정 미룸 (12/8)
    label = pd.Series([1, 1, 0, 0])
    rounds = [
        (np.array([2, 3]), np.array([0, 1])),  # 안 뽑힌 쪽이 위험만 → 빈 회차
        (np.array([1, 3]), np.array([0, 2])),  # 위험, 정상 둘 다 있음
        (np.array([0, 1, 2, 3]), np.array([], dtype=int)),  # 안 뽑힌 사람 없음 → 빈 회차
    ]

    assert count_empty_rounds(label, rounds) == 2


def make_brier(offsets: dict[str, float], noise: float) -> dict[str, np.ndarray]:
    """가짜 Brier 1000회. 모든 후보가 같은 흔들림을 공유(같은 사람들로 잰 것처럼)하고, offset만큼 나쁨."""
    rng = np.random.default_rng(12)
    shared = rng.normal(0.2, 0.01, 1000)
    return {name: shared + offset + rng.normal(0, noise, 1000) for name, offset in offsets.items()}


def test_choose_update_keeps_current_model_when_it_is_best() -> None:
    samples = make_brier(
        {"keep": 0.0, "intercept": 0.01, "recalibrate": 0.01, "refit_with_knhanes": 0.01, "refit_pairs_only": 0.01},
        noise=0.001,
    )

    assert choose_update(samples) == "keep"


def test_choose_update_picks_best_when_clearly_better_than_every_simpler() -> None:
    samples = make_brier(
        {"keep": 0.02, "intercept": 0.015, "recalibrate": 0.01, "refit_with_knhanes": 0.005, "refit_pairs_only": 0.0},
        noise=0.001,
    )

    assert choose_update(samples) == "refit_pairs_only"


def test_choose_update_prefers_simpler_when_difference_interval_includes_zero() -> None:
    # 가장 좋은 ⑤와 ②의 차이 구간이 0을 포함 → 확실히 낫다고 말할 수 없어 덜 고친 ②. ③은 탈락해 없음
    samples = make_brier(
        {"keep": 0.02, "intercept": 0.0002, "refit_with_knhanes": 0.0001, "refit_pairs_only": 0.0},
        noise=0.001,
    )

    assert choose_update(samples) == "intercept"


def test_choose_update_never_picks_candidate_not_clearly_better_than_keep() -> None:
    # #355 리뷰: 그대로 쓰기가 가장 좋은 후보(평균과 퍼짐)보다 확실히 나빠 넘어간 뒤, 평균만 맞추기가 흔들려서
    # 가장 좋은 후보와 구간이 겹치면 Davis 고르기만으로는 평균만 맞추기가 골라짐(중앙값은 그대로 쓰기보다 나쁨).
    # 그래서 고른 후보가 그대로 쓰기보다도 확실히 나은지 한 번 더 봄 (Vergouwe 2017 원래 모델 대비 확인) → 아니면 유지
    rng = np.random.default_rng(21)
    shared = rng.normal(0.2, 0.01, 1000)
    samples = {
        "keep": shared + rng.normal(0, 0.002, 1000),
        "intercept": shared + 0.01 + rng.normal(0, 0.03, 1000),
        "recalibrate": shared - 0.01 + rng.normal(0, 0.002, 1000),
        "refit_with_knhanes": shared + 0.1 + rng.normal(0, 0.002, 1000),
        "refit_pairs_only": shared + 0.1 + rng.normal(0, 0.002, 1000),
    }
    assert np.median(samples["intercept"]) > np.median(samples["keep"])  # 평균만 맞추기가 그대로보다 나쁜 상황

    assert choose_update(samples) == "keep"


def test_choose_update_still_picks_simpler_candidate_clearly_better_than_keep() -> None:
    # 원래 모델 대비 확인을 더해도, 그대로 쓰기보다 확실히 나은 단순 후보는 그대로 골라짐 (바뀌어야 할 때는 바뀜)
    samples = make_brier(
        {"keep": 0.02, "intercept": 0.0002, "refit_with_knhanes": 0.0001, "refit_pairs_only": 0.0},
        noise=0.001,
    )

    assert choose_update(samples) == "intercept"


def make_calibration_case(shift: float, slope: float, seed: int) -> tuple[np.ndarray, pd.Series, pd.Series]:
    """가짜 모은 예측 3000명 × 2쌍. 실제 정답은 sigmoid(shift + slope × 예측 로짓)으로 만듦 (0, 1이면 잘 맞는 예측)."""
    rng = np.random.default_rng(seed)
    person = pd.Series(np.repeat(np.arange(3000), 2))
    logit = rng.normal(-1.0, 1.0, len(person))
    probability = 1 / (1 + np.exp(-logit))
    label = pd.Series((rng.random(len(person)) < 1 / (1 + np.exp(-(shift + slope * logit)))).astype(int))
    return probability, label, person


CHOSEN = "recalibrate"  # 테스트에서 고른 후보 이름


def single_round_oob(probability: np.ndarray, name: str = CHOSEN) -> OutOfBag:
    """쌍마다 안 뽑힌 회차가 하나뿐인 쌓은 예측 (사람을 다시 뽑는 것만 남는 단순한 경우)."""
    n_pairs = len(probability)
    return OutOfBag(
        round_ids=np.zeros(n_pairs, dtype=int),
        pair_ids=np.arange(n_pairs),
        predictions={name: probability},
        failed_rounds={name: 0},
    )


def test_check_pair_calibration_passes_well_calibrated_predictions() -> None:
    probability, label, person = make_calibration_case(shift=0.0, slope=1.0, seed=13)

    result = check_pair_calibration(single_round_oob(probability), CHOSEN, label, person, n_rounds=200)

    # 95% 구간은 20번 중 1번꼴로 참값을 비켜 가서 "1을 포함"이 아니라 기준 범위 안인지를 봄
    assert 0.8 <= result.slope[0] and result.slope[1] <= 1.2
    assert -0.03 <= result.mean_gap[0] and result.mean_gap[1] <= 0.03
    assert result.judgement == Judgement.PASS


def test_check_pair_calibration_fails_when_predictions_too_extreme() -> None:
    # 실제 기울기 0.5 = 예측이 실제보다 너무 극단적 → 기울기 구간이 0.8 아래
    probability, label, person = make_calibration_case(shift=0.0, slope=0.5, seed=14)

    result = check_pair_calibration(single_round_oob(probability), CHOSEN, label, person, n_rounds=200)

    assert result.slope[1] < 0.8
    assert result.judgement == Judgement.FAIL


def test_check_pair_calibration_fails_when_mean_is_off() -> None:
    # 실제 위험이 예측보다 크게 높음 → 평균 예측 − 실제 구간이 −3%p 아래 (기울기는 맞아도 탈락)
    probability, label, person = make_calibration_case(shift=1.0, slope=1.0, seed=15)

    result = check_pair_calibration(single_round_oob(probability), CHOSEN, label, person, n_rounds=200)

    assert result.mean_gap[1] < -0.03
    assert result.judgement == Judgement.FAIL


def test_calibration_line_cannot_be_computed_without_spread() -> None:
    # 예측이 모두 같은 값이면 기울기를 잴 퍼짐이 없음 → 멈추지 않고 "계산 불가"(None). ③ 후보도 그 회차 실패
    logit = np.zeros(200)
    y = np.array([1, 0] * 100)

    assert fit_calibration_line(logit, y) is None
    assert fit_recalibration(logit, y) is None


def test_check_pair_calibration_is_undecided_when_slope_cannot_be_computed() -> None:
    # 고른 후보의 예측이 모두 같으면(다시 학습이 배울 게 없을 때) 기울기 계산 불가 → 한 번이라도 나오면 판단 불가
    # (빈 단계, 빈 회차와 같은 원칙: 빼고 억지로 판정하지 않음)
    person = pd.Series(np.repeat(np.arange(300), 2))
    label = pd.Series([1, 0] * 300)

    result = check_pair_calibration(single_round_oob(np.full(600, 0.5)), CHOSEN, label, person, n_rounds=50)

    assert result.uncomputable_rounds > 0
    assert result.judgement == Judgement.UNDECIDED


def test_check_pair_calibration_is_undecided_when_labels_are_one_sided_in_some_round() -> None:
    # 위험 쌍이 1명뿐 → 그 사람이 안 뽑힌 회차는 정답이 정상만 있어 기울기를 잴 수 없음.
    # 그 회차를 빼고 판정하지 않고 계산 불가로 셈 → 한 번이라도 나오면 판단 불가 (12/10 결정, 12/16 독립 리뷰 2번)
    rng = np.random.default_rng(21)
    person = pd.Series(np.arange(200))
    probability = 1 / (1 + np.exp(-rng.normal(-5.3, 0.5, 200)))  # 평균 예측이 실제 위험 비율(1/200)과 비슷
    label = pd.Series(np.zeros(200, dtype=int))
    label.iloc[0] = 1

    result = check_pair_calibration(single_round_oob(probability), CHOSEN, label, person, n_rounds=50)

    assert result.uncomputable_rounds > 0
    assert result.judgement == Judgement.UNDECIDED


def test_check_pair_calibration_judges_one_model_at_a_time() -> None:
    # 회차마다 모델이 크게 흔들리면(과적합) 한 모델의 예측은 너무 극단적임. 회차 예측을 평균내면 흔들림이 가려지지만
    # 쌓은 예측을 한 회차씩 보면 기울기 구간이 0.8 아래로 나와 탈락해야 함 (12/10 독립 리뷰 지적)
    rng = np.random.default_rng(20)
    n_persons, n_model_rounds = 1500, 20
    logit = rng.normal(-1.0, 1.0, n_persons)
    label = pd.Series((rng.random(n_persons) < 1 / (1 + np.exp(-logit))).astype(int))
    noisy = logit[None, :] + rng.normal(0.0, 1.5, (n_model_rounds, n_persons))  # 회차마다 흔들리는 모델
    oob = OutOfBag(
        round_ids=np.repeat(np.arange(n_model_rounds), n_persons),
        pair_ids=np.tile(np.arange(n_persons), n_model_rounds),
        predictions={CHOSEN: (1 / (1 + np.exp(-noisy))).ravel()},
        failed_rounds={CHOSEN: 0},
    )

    result = check_pair_calibration(oob, CHOSEN, label, pd.Series(np.arange(n_persons)), n_rounds=100)

    assert result.slope[1] < 0.8
    assert result.judgement == Judgement.FAIL


def test_check_level_order_passes_when_actual_risk_rises_with_level() -> None:
    # 잘 맞는 예측: 낮음 < 주의 < 높음 순으로 실제 위험 비율이 올라감 → 두 차이 구간 아래 끝 모두 > 0
    probability, label, person = make_calibration_case(shift=0.0, slope=1.0, seed=17)

    result = check_level_order(single_round_oob(probability), CHOSEN, label, person, n_rounds=200)

    assert result.empty_level_rounds == 0
    assert result.caution_minus_low[0] > 0
    assert result.high_minus_caution[0] > 0
    assert result.judgement == Judgement.PASS


def test_check_level_order_fails_when_order_is_reversed() -> None:
    # 실제 위험이 예측과 반대로 감(기울기 −1) → 차이 구간 위 끝 < 0 → 탈락
    probability, label, person = make_calibration_case(shift=0.0, slope=-1.0, seed=18)

    result = check_level_order(single_round_oob(probability), CHOSEN, label, person, n_rounds=200)

    assert result.caution_minus_low[1] < 0
    assert result.judgement == Judgement.FAIL


def test_check_level_order_is_undecided_when_a_level_is_empty_in_some_round() -> None:
    # 높음 단계가 1명뿐 → 그 사람이 안 뽑힌 회차는 높음이 0명(빈 단계) → 한 번이라도 나오면 판단 불가 (12/10, 데이터가 부족하면 판정을 미룸)
    person = pd.Series(np.arange(200))
    probability = np.where(person % 2 == 0, 0.1, 0.45)
    probability[0] = 0.9
    label = pd.Series(np.where(person % 2 == 0, (person % 10 == 0).astype(int), (person % 4 == 1).astype(int)))
    label.iloc[0] = 1

    result = check_level_order(single_round_oob(probability), CHOSEN, label, person, n_rounds=100)

    assert result.empty_level_rounds > 0
    assert result.judgement == Judgement.UNDECIDED


FAMILY_FIELDS_BY_DISEASE = {Disease.DIABETES: DIABETES_FAMILY_FIELDS, Disease.HYPERTENSION: HYPERTENSION_FAMILY_FIELDS}
# ② 절편만(b=1), ③ 절편과 기울기(b > 0, 1보다 작을 때와 클 때)
SHIFT_AND_SLOPE = [(0.3, 1.0), (-0.2, 0.7), (0.1, 1.4)]


def recalibrated_spec(v2_spec: dict[str, Any], shift: float, slope: float) -> dict[str, Any]:
    """v2 서버 JSON을 ②③ 방식으로 고친 새 JSON (평균은 v2 그대로)."""
    intercept, coefficients = recalibrated_coefficients(v2_spec["intercept"], v2_spec["coefficients"], shift, slope)
    return build_updated_json(v2_spec, intercept=intercept, coefficients=coefficients, run_id="test-run")


@pytest.mark.parametrize("disease", [Disease.DIABETES, Disease.HYPERTENSION])
@pytest.mark.parametrize(("shift", "slope"), SHIFT_AND_SLOPE)
def test_recalibrated_model_keeps_v2_health_age_and_factors(disease: Disease, shift: float, slope: float) -> None:
    # 가감 나이 = 계수 × (내 값 − 평균) ÷ 나이 계수 → 모든 계수에 같은 b를 곱하면 b가 지워져 v2와 같음
    v2_spec = read_model_file(disease)
    v2 = LogisticModel.from_dict(v2_spec)
    updated = LogisticModel.from_dict(recalibrated_spec(v2_spec, shift, slope))
    label_by_code = {code: label for label, code in SEX_CODE_BY_LABEL.items()}
    x, _ = make_fake_inputs(200, seed=20)

    for _, row in x.iterrows():
        inputs = row.to_dict()
        means = v2_spec["means_by_sex"][label_by_code[int(inputs["sex"])]]
        before = item_years(v2, inputs, means)
        after = item_years(updated, inputs, means)
        age = int(inputs["age"])

        assert [name for name, _ in after] == [name for name, _ in before]
        assert [years for _, years in after] == pytest.approx([years for _, years in before], abs=1e-9)
        assert estimate_health_age(age, after) == estimate_health_age(age, before)
        assert factors_with_years(after) == factors_with_years(before)


@pytest.mark.parametrize("disease", [Disease.DIABETES, Disease.HYPERTENSION])
@pytest.mark.parametrize(("shift", "slope"), SHIFT_AND_SLOPE)
def test_recalibrated_model_keeps_v2_coefficient_signs(disease: Disease, shift: float, slope: float) -> None:
    # b > 0을 곱해도 부호가 안 바뀜 → 계수 부호 검사 결과가 v2와 같음
    v2_spec = read_model_file(disease)
    updated = recalibrated_spec(v2_spec, shift, slope)
    family_fields = FAMILY_FIELDS_BY_DISEASE[disease]

    assert count_wrong_sign(updated["coefficients"], family_fields) == count_wrong_sign(
        v2_spec["coefficients"], family_fields
    )


@pytest.mark.parametrize(("shift", "slope"), SHIFT_AND_SLOPE)
def test_recalibrated_model_keeps_v2_ranking(shift: float, slope: float) -> None:
    # sigmoid(a + b × 로짓)은 b > 0이면 순서를 안 바꿈 → 사람 줄 세우기(AUROC)가 v2와 같음
    v2_spec = read_model_file(Disease.DIABETES)
    updated = recalibrated_spec(v2_spec, shift, slope)
    x, y = make_fake_inputs(2000, seed=21)

    v2_auroc = roc_auc_score(y, server_probability(v2_spec, x))
    updated_auroc = roc_auc_score(y, server_probability(updated, x))

    assert updated_auroc == pytest.approx(v2_auroc, abs=1e-12)


def test_needs_refit_checks_only_for_refit_candidates() -> None:
    # ①②③은 위 테스트로 v2와 같음이 확인돼 자동 통과, 계수를 새로 학습하는 ④⑤만 건강 나이, 부호, 국건영 비교를 돌림
    assert [name for name in CANDIDATE_NAMES if needs_refit_checks(name)] == ["refit_with_knhanes", "refit_pairs_only"]


def test_check_refit_signs_passes_v2_coefficients() -> None:
    # v2는 부호 위반 0 (학습 때 count_wrong_sign 확인) → 같은 규칙으로 통과해야 함
    coefficients = read_model_file(Disease.DIABETES)["coefficients"]

    result = check_refit_signs(coefficients, DISEASES["diabetes"])

    assert result.wrong_count == 0
    assert result.judgement == Judgement.PASS


def test_check_refit_signs_fails_when_smoking_is_negative() -> None:
    # 흡연은 0 이상이어야 함 (EV 8: 가상 사용자로 다시 학습하면 고혈압 흡연 부호가 뒤집힌 적 있음)
    coefficients = read_model_file(Disease.HYPERTENSION)["coefficients"] | {"smoking_current": -0.1}

    result = check_refit_signs(coefficients, DISEASES["hypertension"])

    assert result.wrong_count == 1
    assert result.judgement == Judgement.FAIL


def test_check_refit_signs_fails_when_own_family_history_is_zero() -> None:
    # 해당 질환 가족력은 양수여야 함. 0도 "양수 아님"이라 탈락 (다른 질환 가족력은 원래 0이라 안 봄)
    coefficients = read_model_file(Disease.HYPERTENSION)["coefficients"] | {"father_hypertension_history": 0.0}

    result = check_refit_signs(coefficients, DISEASES["hypertension"])

    assert result.wrong_count == 1
    assert result.judgement == Judgement.FAIL


def make_strong_signal_inputs(n_rows: int, seed: int, flip_label: bool = False) -> tuple[pd.DataFrame, pd.Series]:
    """가족력, 흡연이 위험을 크게 올려 나이+BMI만으로는 덜 맞히는 가상 사람들 (국건영도 사용자도 아님).

    flip_label이면 위험을 뒤집어 정답을 만듦 (망가진 쌍 흉내).
    """
    rng = np.random.default_rng(seed)
    x = pd.DataFrame(0.0, index=range(n_rows), columns=list(FEATURE_NAMES))
    x["sex"] = rng.integers(1, 3, n_rows)
    x["age"] = rng.integers(30, 70, n_rows)
    x["bmi"] = rng.normal(24, 3, n_rows).round(1)
    x["father_diabetes_history"] = rng.integers(0, 2, n_rows)
    x["smoking_current"] = rng.integers(0, 2, n_rows)
    z = -6 + 0.04 * x["age"] + 0.1 * x["bmi"] + 2.0 * x["father_diabetes_history"] + 1.0 * x["smoking_current"]
    risk = 1 / (1 + np.exp(-z))
    if flip_label:
        risk = 1 - risk
    y = pd.Series((rng.random(n_rows) < risk).astype(int))
    return x, y


def make_strong_signal_pairs(n_persons: int, seed: int, flip_label: bool = False) -> PairData:
    """사람마다 쌍 1개인 가상 쌍 (make_strong_signal_inputs)."""
    x, y = make_strong_signal_inputs(n_persons, seed, flip_label)
    return PairData(x=x, y=y, person=pd.Series(np.arange(1, n_persons + 1)))


def test_check_beats_age_bmi_passes_when_refit_uses_all_inputs() -> None:
    # ④ = 국건영 80% + 쌍으로 학습 → 가족력, 흡연까지 쓰니 국건영 20%에서 나이+BMI보다 확실히 나음
    knhanes_x, knhanes_y = make_strong_signal_inputs(3000, seed=30)
    pairs = make_strong_signal_pairs(400, seed=31)

    result = check_beats_age_bmi(
        "refit_with_knhanes", knhanes_x, knhanes_y, pairs, DISEASES["diabetes"], n_bootstrap=300
    )

    assert result.difference[0] > 0
    assert result.judgement == Judgement.PASS


def test_check_beats_age_bmi_fails_when_pairs_are_broken() -> None:
    # ⑤ = 쌍만으로 학습. 정답이 뒤집힌 쌍이면 국건영 20%에서 나이+BMI보다 확실히 못함 → 탈락
    knhanes_x, knhanes_y = make_strong_signal_inputs(3000, seed=32)
    pairs = make_strong_signal_pairs(400, seed=33, flip_label=True)

    result = check_beats_age_bmi("refit_pairs_only", knhanes_x, knhanes_y, pairs, DISEASES["diabetes"], n_bootstrap=300)

    assert result.difference[1] < 0
    assert result.judgement == Judgement.FAIL


def test_check_beats_age_bmi_only_for_refit_candidates() -> None:
    # ①②③은 v2와 줄 세우기가 같아 자동 통과 → 이 검사에 넣으면 잘못 쓴 것
    knhanes_x, knhanes_y = make_strong_signal_inputs(300, seed=34)
    pairs = make_strong_signal_pairs(100, seed=35)

    with pytest.raises(ValueError):
        check_beats_age_bmi("recalibrate", knhanes_x, knhanes_y, pairs, DISEASES["diabetes"], n_bootstrap=10)


def test_check_health_age_passes_when_refit_stays_close_to_knhanes() -> None:
    # ④ = 국건영 + 같은 성격의 쌍 → 건강 나이가 실제 위험과 맞는 정도가 v2 방식보다 확실히 나빠지지 않고 단조 위반 0
    knhanes_x, knhanes_y = make_strong_signal_inputs(3000, seed=40)
    pairs = make_strong_signal_pairs(400, seed=41)
    means_by_sex = read_model_file(Disease.DIABETES)["means_by_sex"]

    result = check_health_age(
        "refit_with_knhanes", knhanes_x, knhanes_y, pairs, DISEASES["diabetes"], means_by_sex, n_bootstrap=200
    )

    assert result.is_computable
    assert result.monotonic_violations == 0
    assert result.judgement == Judgement.PASS


def test_check_health_age_fails_when_age_coefficient_is_not_positive() -> None:
    # 정답을 뒤집은 쌍만으로 학습하면 나이 계수가 음수 → 건강 나이를 계산할 수 없음(health_age.py) → 탈락
    knhanes_x, knhanes_y = make_strong_signal_inputs(3000, seed=42)
    pairs = make_strong_signal_pairs(400, seed=43, flip_label=True)
    means_by_sex = read_model_file(Disease.DIABETES)["means_by_sex"]

    result = check_health_age(
        "refit_pairs_only", knhanes_x, knhanes_y, pairs, DISEASES["diabetes"], means_by_sex, n_bootstrap=200
    )

    assert not result.is_computable
    assert result.monotonic_violations is None  # 계산하지 않은 것을 "위반 0"으로 보이지 않게
    assert result.judgement == Judgement.FAIL


def test_check_health_age_is_undecided_when_only_a_fold_cannot_compute(monkeypatch: pytest.MonkeyPatch) -> None:
    # 배포될 모델은 나이 계수가 양수인데 5조각 중 한 조각만 0 이하 → 정확도만 잴 수 없음 → 탈락이 아니라 판단 불가
    # (지금 방식 조각이 그럴 때와 같은 처리, 12/16 독립 리뷰 1번). 단조 검사는 배포될 모델로 그대로 셈
    knhanes_x, knhanes_y = make_strong_signal_inputs(3000, seed=40)
    pairs = make_strong_signal_pairs(400, seed=41)
    means_by_sex = read_model_file(Disease.DIABETES)["means_by_sex"]
    original = retrain_module.out_of_fold_health_ages
    calls: list[int] = []

    def first_fold_fails(*args: Any) -> np.ndarray | None:
        calls.append(1)
        return None if len(calls) == 1 else original(*args)  # 첫 호출 = 새 모델 5조각

    monkeypatch.setattr(retrain_module, "out_of_fold_health_ages", first_fold_fails)

    result = check_health_age(
        "refit_with_knhanes", knhanes_x, knhanes_y, pairs, DISEASES["diabetes"], means_by_sex, n_bootstrap=10
    )

    assert result.is_computable
    assert result.monotonic_violations == 0
    assert np.isnan(result.gap)
    assert result.judgement == Judgement.UNDECIDED


def test_health_age_gap_matches_hand_calculation() -> None:
    # 가상 남자 5명. 기준 위험 = 같은 성별 ±2살 실제 위험 (40, 41세: 40–42세 3명 중 2명 = 2/3, 52세: 52세 1명 = 0)
    # 5번째(건강 나이 75)는 69세 초과라 비교에서 빠짐
    x = pd.DataFrame({"sex": [1, 1, 1, 1, 1], "age": [40, 41, 42, 52, 45]})
    y = pd.Series([1, 0, 1, 0, 1])
    health_age = np.array([40.0, 41.0, 52.0, 52.0, 75.0])

    reference = reference_values(health_age, x, y)
    gap = health_age_gap(health_age, x["age"].to_numpy(dtype=float), y.to_numpy(), reference, np.arange(5))

    assert np.allclose(reference[:4], [2 / 3, 2 / 3, 0.0, 0.0])
    assert np.isnan(reference[4])
    # (건강 나이 − 실제 나이) 구간: 0살 구간 {1, 2, 4번째} 실제 1/3 vs 기준 4/9 → 1/9 × 3명, 10살 구간 {3번째} 1 vs 0 → 1 × 1명
    assert gap == pytest.approx((1 / 9 * 3 + 1 * 1) / 4)


def test_count_monotonic_violations_counts_people_whose_health_age_drops() -> None:
    # #179 단조: 위험 요인이 나빠졌는데(BMI +1 등) 건강 나이가 내려가면 위반. v2는 0명, BMI 계수가 음수면 위반 생김
    v2_spec = read_model_file(Disease.DIABETES)
    broken_spec = v2_spec | {"coefficients": v2_spec["coefficients"] | {"bmi": -0.05}}
    x, _ = make_fake_inputs(300, seed=44)
    means_by_sex = v2_spec["means_by_sex"]

    v2_count = count_monotonic_violations(LogisticModel.from_dict(v2_spec), x, means_by_sex, DIABETES_FAMILY_FIELDS)
    broken_count = count_monotonic_violations(
        LogisticModel.from_dict(broken_spec), x, means_by_sex, DIABETES_FAMILY_FIELDS
    )

    assert v2_count == 0
    assert broken_count > 0


@pytest.mark.parametrize(
    "column",
    [
        "smoking_current",
        "alcohol_frequency",
        "alcohol_amount",
        "father_diabetes_history",
        "mother_diabetes_history",
        "sibling_diabetes_history",
    ],
)
def test_count_monotonic_violations_checks_every_risk_input(column: str) -> None:
    # 단조 검사가 BMI뿐 아니라 흡연, 음주 2개, 당뇨 가족력 3개 모두 보는지: 하나씩 계수를 음수로 바꾸면 위반이 생겨야 함.
    # make_fake_inputs는 음주, 어머니, 형제 가족력이 0 고정이라 여기서 값을 골고루 채움 (12/16 독립 리뷰 3번)
    v2_spec = read_model_file(Disease.DIABETES)
    broken_spec = v2_spec | {"coefficients": v2_spec["coefficients"] | {column: -0.5}}
    x, _ = make_fake_inputs(300, seed=44)
    rng = np.random.default_rng(45)
    x["alcohol_frequency"] = rng.integers(0, 7, len(x))
    x["alcohol_amount"] = rng.integers(0, 6, len(x))
    for field in DIABETES_FAMILY_FIELDS:
        x[field] = rng.integers(0, 2, len(x))
    means_by_sex = v2_spec["means_by_sex"]

    v2_count = count_monotonic_violations(LogisticModel.from_dict(v2_spec), x, means_by_sex, DIABETES_FAMILY_FIELDS)
    broken_count = count_monotonic_violations(
        LogisticModel.from_dict(broken_spec), x, means_by_sex, DIABETES_FAMILY_FIELDS
    )

    assert v2_count == 0
    assert broken_count > 0


def test_judge_not_worse_than_current() -> None:
    # (새 − v2) 차이 구간: 아래 끝 > 0이면 확실히 나빠짐 → 탈락, 0을 포함하면 통과 (12/9), 잘못된 구간은 판단 불가
    assert judge_not_worse_than_current((0.001, 0.02)) == Judgement.FAIL
    assert judge_not_worse_than_current((-0.01, 0.02)) == Judgement.PASS
    assert judge_not_worse_than_current((-0.02, -0.01)) == Judgement.PASS
    assert judge_not_worse_than_current((float("nan"), float("nan"))) == Judgement.UNDECIDED


def test_check_health_age_only_for_refit_candidates() -> None:
    knhanes_x, knhanes_y = make_strong_signal_inputs(300, seed=45)
    pairs = make_strong_signal_pairs(100, seed=46)
    means_by_sex = read_model_file(Disease.DIABETES)["means_by_sex"]

    with pytest.raises(ValueError):
        check_health_age("intercept", knhanes_x, knhanes_y, pairs, DISEASES["diabetes"], means_by_sex, n_bootstrap=10)


def make_body(x: pd.DataFrame, seed: int) -> pd.DataFrame:
    """가상 사람마다 BMI에 맞는 키, 몸무게 (체중을 바꿔 BMI를 다시 계산하는 화면 바뀜용)."""
    rng = np.random.default_rng(seed)
    height = pd.Series(rng.normal(165, 8, len(x)).round(1), index=x.index)
    weight = (x["bmi"] * (height / 100) ** 2).round(1)
    return pd.DataFrame({"height_cm": height, "weight_kg": weight})


def scaled_bmi_model(spec: dict[str, Any], scale: float) -> LogisticModel:
    """v2에서 BMI 계수만 scale배 한 모델 (나머지 계수, 평균은 그대로)."""
    coefficients = spec["coefficients"] | {"bmi": spec["coefficients"]["bmi"] * scale}
    return LogisticModel.from_dict(spec | {"coefficients": coefficients})


def test_record_health_age_has_no_difference_for_same_model() -> None:
    # 새 모델과 v2가 같으면 요인 최대 살, 화면 바뀜 비율의 차이가 모두 0
    spec = read_model_file(Disease.DIABETES)
    v2 = LogisticModel.from_dict(spec)
    x, _ = make_fake_inputs(500, seed=50)

    record = record_health_age(v2, v2, x, make_body(x, seed=51), spec["means_by_sex"])

    assert set(record.screen_change) == {-0.5, -3.0}
    assert record.factor_max_difference == 0
    assert all(value == 0 for value in record.screen_change_difference.values())


def test_record_health_age_shows_larger_factor_max_when_bmi_coefficient_grows() -> None:
    # BMI 계수가 두 배면 BMI 가감 나이도 두 배 → 99.9% 요인 최대 살이 v2보다 커짐 (기록만, 판정 안 함)
    spec = read_model_file(Disease.DIABETES)
    x, _ = make_fake_inputs(500, seed=52)

    record = record_health_age(
        scaled_bmi_model(spec, 2.0), LogisticModel.from_dict(spec), x, make_body(x, seed=53), spec["means_by_sex"]
    )

    assert record.factor_max_difference > 0


def test_record_health_age_screen_does_not_change_when_bmi_has_no_effect() -> None:
    # BMI 계수가 0이면 체중이 바뀌어도 요인 화면이 그대로 → 화면 바뀜 0%
    spec = read_model_file(Disease.DIABETES)
    x, _ = make_fake_inputs(500, seed=54)

    record = record_health_age(
        scaled_bmi_model(spec, 0.0), LogisticModel.from_dict(spec), x, make_body(x, seed=55), spec["means_by_sex"]
    )

    assert record.screen_change == {-0.5: 0.0, -3.0: 0.0}


def test_factor_screens_use_screen_text() -> None:
    # 요인 화면 = 요인 이름 + 방향 + 사용자가 보는 구간 글 (display_text.years_text, 예 "+5~9살"), 최대 3개
    spec = read_model_file(Disease.DIABETES)
    x, _ = make_fake_inputs(200, seed=56)

    screens = factor_screens(LogisticModel.from_dict(spec), x, spec["means_by_sex"])

    assert len(screens) == 200
    texts = [text for screen in screens for _, _, text in screen]
    assert texts
    assert all(re.fullmatch(r"[+−](1~4|5~9|10~19)살|[+−]20살 이상", text) for text in texts)
    assert all(len(screen) <= 3 for screen in screens)


def test_person_folds_never_split_one_person() -> None:
    # 한 사람의 쌍은 비슷해서, 같은 사람이 학습과 시험 양쪽에 있으면 교차검증 점수가 부풀려짐 → 사람 단위로 나눔
    pairs = make_pair_data(200, seed=60)

    folds = person_folds(pairs, n_folds=5, seed=7)

    assert len(folds) == 5
    for train_rows, test_rows in folds:
        assert set(pairs.person.iloc[train_rows]).isdisjoint(set(pairs.person.iloc[test_rows]))
    all_test_rows = np.sort(np.concatenate([test_rows for _, test_rows in folds]))
    assert np.array_equal(all_test_rows, np.arange(len(pairs.y)))


def make_random_label_pairs(n_persons: int, seed: int) -> PairData:
    """입력과 상관없이 정답이 무작위인 가상 쌍 (외울 것만 있는 데이터).

    정답은 입력과 다른 난수 줄기에서 뽑음. 같은 seed면 첫 값(성별)과 정답이 똑같이 나와 정답 = 성별 − 1이 됨.
    """
    x, _ = make_fake_inputs(n_persons, seed)
    label_rng = np.random.default_rng([seed, 1])  # 입력용 default_rng(seed)와 다른 줄기
    y = pd.Series(label_rng.integers(0, 2, n_persons))
    return PairData(x=x, y=y, person=pd.Series(np.arange(1, n_persons + 1)))


def test_record_overfitting_shows_train_score_above_cross_validation() -> None:
    # ⑤ = 정답이 무작위인 적은 쌍만으로 학습 → 학습 쌍에서는 맞히는 것처럼 보이지만 처음 보는 조각에선 못 맞힘 (과적합이 숫자로 보임)
    knhanes_x, knhanes_y = make_fake_inputs(300, seed=61)
    pairs = make_random_label_pairs(80, seed=62)
    oob = single_round_oob(np.random.default_rng(63).random(80), "refit_pairs_only")
    assert not np.array_equal(pairs.y.to_numpy(), pairs.x["sex"].to_numpy() - 1)  # 정답이 입력을 따라가지 않음

    record = record_overfitting(
        "refit_pairs_only", knhanes_x, knhanes_y, pairs, DISEASES["diabetes"], oob, n_folds=5, seed=7
    )

    assert record.train_auroc > record.cv_auroc_mean
    assert record.cv_auroc_std >= 0


def test_record_overfitting_out_of_bag_uses_every_stacked_row() -> None:
    # 안 뽑힌 쌍 점수는 3단계에서 쌓은 예측의 모든 줄(줄마다 모델 하나의 예측)로 잼
    knhanes_x, knhanes_y = make_strong_signal_inputs(1000, seed=64)
    pairs = make_strong_signal_pairs(200, seed=65)
    name = "refit_with_knhanes"
    oob = OutOfBag(
        round_ids=np.repeat([0, 1], 200),
        pair_ids=np.tile(np.arange(200), 2),
        predictions={name: np.random.default_rng(66).random(400)},
        failed_rounds={name: 0},
    )

    record = record_overfitting(name, knhanes_x, knhanes_y, pairs, DISEASES["diabetes"], oob, n_folds=5, seed=7)

    expected = roc_auc_score(pairs.y.to_numpy()[oob.pair_ids], oob.predictions[name])
    assert record.out_of_bag_auroc == pytest.approx(expected)


def test_record_overfitting_only_for_refit_candidates() -> None:
    knhanes_x, knhanes_y = make_strong_signal_inputs(300, seed=67)
    pairs = make_strong_signal_pairs(100, seed=68)

    with pytest.raises(ValueError):
        record_overfitting(
            "keep", knhanes_x, knhanes_y, pairs, DISEASES["diabetes"], single_round_oob(np.full(100, 0.5), "keep")
        )


# ───── 한 질환 전체 실행 (가상 데이터만) ─────
RUN_PERSONS = 3000  # 보정 기울기 구간이 0.8–1.2 안에 들어올 만큼 (각 400명으로도 판정이 보장되지 않음, #263)
FAST = {"bootstrap_rounds": 10, "brier_rounds": 200, "check_rounds": 200}  # 테스트를 빨리 돌리려고 횟수만 줄임


def make_run_spec() -> tuple[dict[str, Any], pd.DataFrame, pd.Series]:
    """가상 국건영으로 학습한 지금 모델(서버 JSON 모양)과 그 국건영 x, y."""
    knhanes_x, knhanes_y = make_fake_inputs(1500, seed=71)
    intercept, coefficients = fit_coefficients(knhanes_x, knhanes_y, DISEASES["diabetes"])
    means = {name: float(knhanes_x[name].mean()) for name in FEATURE_NAMES}
    spec = {
        "model_version": "diabetes_risk:v2",
        "mlflow_run_id": "v2-run",
        "disease": "DIABETES",
        "features": list(FEATURE_NAMES),
        "intercept": intercept,
        "coefficients": coefficients,
        "means": means,
        "means_by_sex": {"MALE": means, "FEMALE": means},
    }
    return spec, knhanes_x, knhanes_y


def make_run_pairs(spec: dict[str, Any], n_persons: int, shift: float, seed: int) -> pd.DataFrame:
    """export_feedback.py CSV 모양의 가상 쌍 (사람마다 1개). 정답은 지금 모델 로짓 + shift로 만듦 (0이면 지금 모델이 맞음)."""
    x, _ = make_fake_inputs(n_persons, seed)
    p = server_probability(spec, x)
    logit = np.log(p / (1 - p)) + shift
    label = (np.random.default_rng([seed, 1]).random(n_persons) < 1 / (1 + np.exp(-logit))).astype(int)
    rows = x.copy()
    rows.insert(0, "disease", "DIABETES")
    rows.insert(0, "person", np.arange(1, n_persons + 1))
    rows.insert(0, "seq", np.arange(1, n_persons + 1))
    rows["label"] = label
    rows["is_latest"] = 1  # 사람마다 쌍 1개라 모두 마지막 쌍
    rows["gap_days"] = 3
    return rows


def no_bias_summary(n_paired: int) -> dict[str, Any]:
    return make_bias_summary({"age": {"smd": 0.0, "is_used": True}}, n_paired=n_paired)


def test_run_replaces_only_when_every_check_passes_and_returns_new_json() -> None:
    # 사용자 쌍의 실제 위험이 지금 모델보다 확실히 높음(로짓 +1) → 평균만 맞추기가 뽑히고 기준 8개 통과 → 교체, 새 JSON(v3)
    spec, knhanes_x, knhanes_y = make_run_spec()
    rows = make_run_pairs(spec, RUN_PERSONS, shift=1.0, seed=72)

    result, new_json = run_update_selection(
        rows, DISEASES["diabetes"], spec, knhanes_x, knhanes_y, no_bias_summary(RUN_PERSONS), "retrain-run", **FAST
    )

    assert result.chosen == "intercept"
    assert result.decision is Decision.REPLACE, result.judgements
    assert new_json is not None
    assert new_json["model_version"] == "diabetes_risk:v3"
    assert new_json["intercept"] == pytest.approx(spec["intercept"] + 1.0, abs=0.2)  # 모든 쌍으로 다시 맞춘 절편
    assert new_json["coefficients"] == pytest.approx(spec["coefficients"])  # 평균만 맞추기는 계수 그대로
    assert new_json["means_by_sex"] == spec["means_by_sex"]


def test_run_keeps_without_json_when_current_model_is_best() -> None:
    # 정답이 지금 모델대로 나오면 고칠 이유가 없음 → "그대로 쓰기"가 뽑혀 v2 유지, 새 JSON 없음
    spec, knhanes_x, knhanes_y = make_run_spec()
    rows = make_run_pairs(spec, RUN_PERSONS, shift=0.0, seed=73)

    result, new_json = run_update_selection(
        rows, DISEASES["diabetes"], spec, knhanes_x, knhanes_y, no_bias_summary(RUN_PERSONS), "retrain-run", **FAST
    )

    assert result.decision is Decision.KEEP_CURRENT_BEST
    assert new_json is None


def test_run_defers_without_error_when_disease_has_no_pairs() -> None:
    # 쌍 파일에 그 질환 줄이 하나도 없으면 다시 뽑기에서 멈추지 않고 사람 부족으로 판정 미룸, 0건 기록 (#355 리뷰)
    spec, knhanes_x, knhanes_y = make_run_spec()
    rows = make_run_pairs(spec, 50, shift=0.0, seed=78)  # 당뇨 줄만 있음

    result, new_json = run_update_selection(
        rows, DISEASES["hypertension"], spec, knhanes_x, knhanes_y, None, "retrain-run", **FAST
    )

    assert result.decision is Decision.NOT_JUDGED
    assert result.defer_reasons == (DeferReason.TOO_FEW_PERSONS,)
    assert result.n_pairs == 0
    assert result.persons is not None and result.persons.total == 0
    assert result.empty_rounds is None  # 다시 뽑을 사람이 없어서 세지 않음
    assert new_json is None


def test_run_defers_without_json_when_too_few_persons() -> None:
    # 사람이 적으면 고르기 전에 판정 미룸 (이유 남김), 새 JSON 없음
    spec, knhanes_x, knhanes_y = make_run_spec()
    rows = make_run_pairs(spec, 80, shift=1.0, seed=74)

    result, new_json = run_update_selection(
        rows, DISEASES["diabetes"], spec, knhanes_x, knhanes_y, no_bias_summary(80), "retrain-run", **FAST
    )

    assert result.decision is Decision.NOT_JUDGED
    assert DeferReason.TOO_FEW_PERSONS in result.defer_reasons
    assert new_json is None


def test_level_changes_counts_moves_between_levels() -> None:
    # 교체하면 같은 사람도 화면 단계가 바뀔 수 있음 → 바뀐 비율과 어디서 어디로 갔는지 표 (feedback-loop.md "단계가 바뀌는 사용자 비율")
    # 서버와 같은 점수(0.5 올림), 단계(30 미만 낮음, 30–59 주의, 60 이상 높음)
    old = np.array([0.10, 0.10, 0.45, 0.45, 0.80])
    new = np.array([0.10, 0.45, 0.45, 0.80, 0.45])

    changes = level_changes(old, new)

    assert changes.total == 5
    assert changes.changed_rate == pytest.approx(0.6)
    assert changes.moves == pytest.approx({"LOW->CAUTION": 0.2, "CAUTION->HIGH": 0.2, "HIGH->CAUTION": 0.2})


def test_run_records_level_changes_for_pairs_and_knhanes_only_when_replacing() -> None:
    # 교체일 때만 두 묶음으로 남김: 사용자 쌍(실제 사용자, 사람마다 마지막 쌍) / 국건영(주 대상 전체, 쌍이 치우쳐도 비교용)
    spec, knhanes_x, knhanes_y = make_run_spec()
    replaced, _ = run_update_selection(
        make_run_pairs(spec, RUN_PERSONS, shift=1.0, seed=72),
        DISEASES["diabetes"],
        spec,
        knhanes_x,
        knhanes_y,
        no_bias_summary(RUN_PERSONS),
        "retrain-run",
        **FAST,
    )
    kept, _ = run_update_selection(
        make_run_pairs(spec, RUN_PERSONS, shift=0.0, seed=73),
        DISEASES["diabetes"],
        spec,
        knhanes_x,
        knhanes_y,
        no_bias_summary(RUN_PERSONS),
        "retrain-run",
        **FAST,
    )

    assert replaced.decision is Decision.REPLACE
    assert replaced.level_changes_pairs is not None and replaced.level_changes_pairs.total == RUN_PERSONS
    assert replaced.level_changes_knhanes is not None and replaced.level_changes_knhanes.total == len(knhanes_x)
    assert replaced.level_changes_pairs.changed_rate > 0  # 절편이 1만큼 오르면 단계가 올라가는 사람이 생김
    assert kept.level_changes_pairs is None and kept.level_changes_knhanes is None


def test_run_level_changes_use_is_latest_pair_not_row_order() -> None:
    # export가 행을 섞어서 CSV의 마지막 줄이 그 사람의 최신 쌍이 아님 (#355 리뷰) → export_feedback의 is_latest 칸으로 고름.
    # 앞 300명은 이전 쌍(is_latest 0)이 CSV 뒤쪽에 있음: 줄 순서로 고르면 이전 쌍의 입력으로 단계 바뀜을 잼
    spec, knhanes_x, knhanes_y = make_run_spec()
    latest = make_run_pairs(spec, RUN_PERSONS, shift=1.0, seed=72)
    earlier = make_run_pairs(spec, 300, shift=1.0, seed=74).assign(is_latest=0)
    rows = pd.concat([latest, earlier], ignore_index=True)
    rows["seq"] = np.arange(1, len(rows) + 1)

    result, new_json = run_update_selection(
        rows, DISEASES["diabetes"], spec, knhanes_x, knhanes_y, no_bias_summary(RUN_PERSONS), "retrain-run", **FAST
    )

    assert result.decision is Decision.REPLACE and new_json is not None, result.judgements
    latest_x = latest[list(FEATURE_NAMES)]
    expected = level_changes(server_probability(spec, latest_x), server_probability(new_json, latest_x))
    assert result.level_changes_pairs == expected


def test_drop_invalid_rows_requires_is_latest_column() -> None:
    # 칸이 없는 옛 CSV면 최신 쌍을 알 수 없음 → 줄 순서로 대신 고르지 않고 바로 멈춤
    rows = make_pair_rows().drop(columns="is_latest")

    with pytest.raises(ValueError, match="is_latest"):
        drop_invalid_rows(rows)


def test_drop_duplicate_pairs_keeps_the_latest_of_identical_pairs() -> None:
    # 같은 입력, 같은 정답이 두 번이면 하나만 남기는데, 남는 쪽이 최신 쌍이어야 그 사람의 최신 쌍이 사라지지 않음
    rows = make_pair_rows()
    earlier_copy = rows.iloc[[0]].assign(seq=4, is_latest=1)
    rows.loc[0, "is_latest"] = 0
    rows = pd.concat([rows, earlier_copy], ignore_index=True)

    kept, removed = drop_duplicate_pairs(rows)

    assert removed == 1
    assert list(kept["seq"]) == [2, 3, 4]  # 최신 쌍(seq 4)이 남고 줄 순서는 그대로


def test_run_returns_counts_for_the_record() -> None:
    # MLflow에 남길 숫자를 결과가 같이 들고 옴: 쌍 수, 사람 수, 뺀 행 이유별, 빈 회차, 후보별 Brier 중앙값
    spec, knhanes_x, knhanes_y = make_run_spec()
    rows = make_run_pairs(spec, RUN_PERSONS, shift=0.0, seed=73)
    rows.loc[0, "label"] = 2  # 정답이 0, 1이 아닌 행 1개
    rows = pd.concat([rows, rows.iloc[[1]]], ignore_index=True)  # 똑같은 쌍 1개

    result, _ = run_update_selection(
        rows, DISEASES["diabetes"], spec, knhanes_x, knhanes_y, no_bias_summary(RUN_PERSONS), "retrain-run", **FAST
    )

    assert result.n_pairs == RUN_PERSONS - 1
    assert result.persons is not None and result.persons.total == RUN_PERSONS - 1
    assert result.dropped == {"missing_value": 0, "bad_label": 1, "duplicate": 1}
    assert result.empty_rounds == 0
    assert "keep" in result.brier_medians and set(result.brier_medians) <= set(CANDIDATE_NAMES)


def test_run_records_actual_rate_next_to_v2_mean() -> None:
    # 쌍 사람들의 실제 위험 비율과 v2 예측 평균을 나란히 (feedback-loop.md 모니터링: 교체 판단과 별개로 기록)
    # 사람이 적어 판정을 미뤄도 남김. 쌍 전부로 셈 (보정 검사와 같은 기준)
    spec, knhanes_x, knhanes_y = make_run_spec()
    rows = make_run_pairs(spec, 80, shift=1.0, seed=74)

    result, _ = run_update_selection(
        rows, DISEASES["diabetes"], spec, knhanes_x, knhanes_y, no_bias_summary(80), "retrain-run", **FAST
    )

    assert result.decision is Decision.NOT_JUDGED
    assert result.actual_rate == pytest.approx(rows["label"].mean())
    assert result.current_mean_prediction == pytest.approx(server_probability(spec, rows[list(FEATURE_NAMES)]).mean())
    assert result.actual_rate > result.current_mean_prediction  # 실제 위험을 v2보다 높게 만든 가상 쌍
    record = mlflow_record(result, disease="DIABETES", pairs_sha256="abc123", exported_on="2026-12-10")
    assert record["metrics"]["actual_rate"] == pytest.approx(result.actual_rate)
    assert record["metrics"]["current_mean_prediction"] == pytest.approx(result.current_mean_prediction)


def test_curve_review_flag_needs_200_persons_each() -> None:
    # 곡선 보정은 사람이 적으면 불안정해서 지금은 안 넣고, 위험, 정상 각 200명 이상이면 "검토할 때" 표시만 (12/8, Van Calster 2016)
    assert needs_curve_review(PersonCounts(positive=200, negative=200, mixed=0, total=400))
    assert not needs_curve_review(PersonCounts(positive=199, negative=500, mixed=0, total=699))
    assert not needs_curve_review(PersonCounts(positive=500, negative=199, mixed=0, total=699))
    assert not needs_curve_review(None)

    enough = RetrainResult(
        decision=Decision.KEEP_CURRENT_BEST,
        defer_reasons=(),
        chosen="keep",
        judgements={},
        bias_smd={},
        persons=PersonCounts(positive=250, negative=400, mixed=10, total=640),
    )
    few = replace(enough, persons=PersonCounts(positive=150, negative=400, mixed=10, total=540))

    assert (
        mlflow_record(enough, disease="DIABETES", pairs_sha256="abc", exported_on="2026-12-10")["tags"][
            "curve_calibration_review"
        ]
        == "true"
    )
    assert (
        mlflow_record(few, disease="DIABETES", pairs_sha256="abc", exported_on="2026-12-10")["tags"][
            "curve_calibration_review"
        ]
        == "false"
    )


def test_run_records_check_intervals_behind_judgements() -> None:
    # 판정 글자(pass, undecided)만으로는 왜 판단 불가인지 설명 못 함 → 안전 검사 구간 숫자도 결과와 MLflow에 남김
    # (12/10 가상 1000명 시나리오에서 보정 기울기, 평균 차이가 undecided였는데 구간이 기록에 없었음)
    spec, knhanes_x, knhanes_y = make_run_spec()
    rows = make_run_pairs(spec, RUN_PERSONS, shift=1.0, seed=72)

    result, _ = run_update_selection(
        rows, DISEASES["diabetes"], spec, knhanes_x, knhanes_y, no_bias_summary(RUN_PERSONS), "retrain-run", **FAST
    )

    intervals = result.check_intervals
    for key in (
        "slope_low",
        "slope_high",
        "mean_gap_low",
        "mean_gap_high",
        "caution_minus_low_low",
        "caution_minus_low_high",
        "high_minus_caution_low",
        "high_minus_caution_high",
        "empty_level_rounds",
        "slope_uncomputable_rounds",
    ):
        assert key in intervals, key
    assert intervals["slope_low"] <= intervals["slope_high"]
    assert 0.8 <= intervals["slope_low"] and intervals["slope_high"] <= 1.2  # 교체로 끝난 경우라 기준 안
    metrics = mlflow_record(result, disease="DIABETES", pairs_sha256="abc", exported_on="2026-12-10")["metrics"]
    assert metrics["check_slope_low"] == pytest.approx(intervals["slope_low"])
    assert metrics["check_empty_level_rounds"] == 0


def test_discrimination_record_scores_keep_and_chosen_on_the_same_rows() -> None:
    # REQ-NFR-014: AUROC 주 지표, AUPRC, 주의 이상 Recall도 같이 기록 (#355 리뷰). 판정에는 안 씀
    # 지금 모델(keep)과 고른 후보를 3단계에서 쌓은 같은 줄, 같은 정답으로 잼 (줄이 다르면 비교가 안 됨)
    rng = np.random.default_rng(81)
    label = pd.Series(rng.integers(0, 2, 40))
    oob = OutOfBag(
        round_ids=np.repeat([0, 1], 30),
        pair_ids=np.concatenate([np.arange(30), np.arange(10, 40)]),
        predictions={"keep": rng.uniform(0, 1, 60), "intercept": rng.uniform(0, 1, 60)},
        failed_rounds={"keep": 0, "intercept": 0},
    )
    labels = label.to_numpy()[oob.pair_ids]

    record = discrimination_record(oob, label, "intercept")

    for name in ("keep", "intercept"):
        p = oob.predictions[name]
        caught = (p * 100 + 0.5 >= 30) & (labels == 1)  # 서버 점수 30 이상(주의 이상) 중 실제 위험
        assert record[f"auroc_{name}"] == pytest.approx(roc_auc_score(labels, p))
        assert record[f"auprc_{name}"] == pytest.approx(average_precision_score(labels, p))
        assert record[f"recall_caution_or_high_{name}"] == pytest.approx(caught.sum() / labels.sum())
    assert set(record) == {
        f"{metric}_{name}" for metric in ("auroc", "auprc", "recall_caution_or_high") for name in ("keep", "intercept")
    }


def test_discrimination_record_has_only_keep_when_keep_is_chosen() -> None:
    rng = np.random.default_rng(82)
    label = pd.Series(rng.integers(0, 2, 20))
    oob = OutOfBag(
        round_ids=np.zeros(20, dtype=int),
        pair_ids=np.arange(20),
        predictions={"keep": rng.uniform(0, 1, 20), "intercept": rng.uniform(0, 1, 20)},
        failed_rounds={"keep": 0, "intercept": 0},
    )

    record = discrimination_record(oob, label, "keep")

    assert set(record) == {"auroc_keep", "auprc_keep", "recall_caution_or_high_keep"}


def test_run_records_discrimination_whenever_a_candidate_is_chosen() -> None:
    # 고르기까지 가면 결과가 교체든 유지든 늘 남김 → MLflow metrics에 oob_ 이름으로
    spec, knhanes_x, knhanes_y = make_run_spec()
    common = (DISEASES["diabetes"], spec, knhanes_x, knhanes_y, no_bias_summary(RUN_PERSONS), "retrain-run")

    replaced, _ = run_update_selection(make_run_pairs(spec, RUN_PERSONS, shift=1.0, seed=72), *common, **FAST)
    kept, _ = run_update_selection(make_run_pairs(spec, RUN_PERSONS, shift=0.0, seed=73), *common, **FAST)

    assert replaced.chosen == "intercept"
    assert {"auroc_keep", "auroc_intercept", "auprc_intercept", "recall_caution_or_high_intercept"} <= set(
        replaced.discrimination
    )
    assert 0.5 < replaced.discrimination["auroc_keep"] < 1
    assert set(kept.discrimination) == {"auroc_keep", "auprc_keep", "recall_caution_or_high_keep"}
    metrics = mlflow_record(replaced, disease="DIABETES", pairs_sha256="abc", exported_on="2026-12-10")["metrics"]
    assert metrics["oob_auroc_intercept"] == pytest.approx(replaced.discrimination["auroc_intercept"])


def test_run_has_no_discrimination_when_deferred() -> None:
    # 판정을 미루면(사람 부족) 고르기 전이라 남길 값이 없음
    spec, knhanes_x, knhanes_y = make_run_spec()
    rows = make_run_pairs(spec, 50, shift=0.0, seed=83)

    result, _ = run_update_selection(
        rows, DISEASES["diabetes"], spec, knhanes_x, knhanes_y, no_bias_summary(50), "retrain-run", **FAST
    )

    assert result.decision is Decision.NOT_JUDGED
    assert result.discrimination == {}
    assert result.age_group_calibration == {}


def pairs_to_rows(pairs: PairData) -> pd.DataFrame:
    """PairData → export_feedback.py CSV 모양 (당뇨)."""
    rows = pairs.x.copy()
    rows.insert(0, "disease", "DIABETES")
    rows.insert(0, "person", pairs.person.to_numpy())
    rows.insert(0, "seq", np.arange(1, len(rows) + 1))
    rows["label"] = pairs.y.to_numpy()
    rows["is_latest"] = (~pairs.person.duplicated(keep="last")).astype(int).to_numpy()
    rows["gap_days"] = 3
    return rows


def test_run_records_overfitting_and_health_age_when_refit_is_chosen() -> None:
    # 다시 학습 후보가 골라지면 과적합(학습, 교차검증, 안 뽑힌 쌍 AUROC)과 건강 나이(요인 최대, 화면 바뀜)를 기록만 함
    # (사람이 PR 전에 봄. 함수는 있었지만 전체 실행에 연결이 안 돼 있었음, 12/11). 판정은 안 바뀜
    # 지금 모델(가상 국건영)은 흡연 효과를 모르고, 사용자 쌍은 흡연, 가족력 효과가 커서 다시 학습이 확실히 나음
    spec, knhanes_x, knhanes_y = make_run_spec()
    rows = pairs_to_rows(make_strong_signal_pairs(RUN_PERSONS, seed=76))

    result, _ = run_update_selection(
        rows,
        DISEASES["diabetes"],
        spec,
        knhanes_x,
        knhanes_y,
        no_bias_summary(RUN_PERSONS),
        "retrain-run",
        knhanes_body=make_body(knhanes_x, seed=77),
        **FAST,
    )

    assert result.chosen in {"refit_with_knhanes", "refit_pairs_only"}, result.chosen
    assert set(result.overfitting) == {"train_auroc", "cv_auroc_mean", "cv_auroc_std", "out_of_bag_auroc"}
    assert set(result.health_age_record) == {
        "factor_max",
        "current_factor_max",
        "screen_change_0.5kg",
        "screen_change_3.0kg",
        "current_screen_change_0.5kg",
        "current_screen_change_3.0kg",
    }
    metrics = mlflow_record(result, disease="DIABETES", pairs_sha256="abc", exported_on="2026-12-11")["metrics"]
    assert metrics["overfit_train_auroc"] == pytest.approx(result.overfitting["train_auroc"])
    assert metrics["health_age_factor_max"] == pytest.approx(result.health_age_record["factor_max"])
    # 국건영 나이대 검사: ④⑤는 실제로 재서 판정과 숫자를 남김
    assert Criterion.AGE_GROUP_CALIBRATION in result.judgements
    assert {"uncomputable_rounds", "current_30_point", "candidate_60_high"} <= set(result.age_group_calibration)
    assert metrics["age_group_uncomputable_rounds"] == result.age_group_calibration["uncomputable_rounds"]


def test_run_does_not_replace_when_refit_skews_one_age_group(monkeypatch: pytest.MonkeyPatch) -> None:
    # ④⑤의 국건영 예측에서 30대만 점수 차이를 3배로 벌림 → 지금 모델은 아닌데 후보만 30대가 확실한 문제 → 탈락, 교체 안 함
    # (쏠림을 찾는 계산 자체는 test_age_group_check_fails_a_candidate_that_only_skews_one_decade가 봄. 여기선 연결만)
    real = retrain_module.age_group_probability

    def skewed(name: str, fit: Any, x: pd.DataFrame, y: pd.Series, seed: int) -> np.ndarray:
        p = np.clip(real(name, fit, x, y, seed), 1e-6, 1 - 1e-6)
        in_30s = (x["age"] < 40).to_numpy()
        p[in_30s] = 1 / (1 + np.exp(-3 * to_logit(p[in_30s])))
        return p

    monkeypatch.setattr(retrain_module, "age_group_probability", skewed)
    spec, knhanes_x, knhanes_y = make_run_spec()
    rows = pairs_to_rows(make_strong_signal_pairs(RUN_PERSONS, seed=76))

    result, new_json = run_update_selection(
        rows, DISEASES["diabetes"], spec, knhanes_x, knhanes_y, no_bias_summary(RUN_PERSONS), "retrain-run", **FAST
    )

    assert result.chosen in {"refit_with_knhanes", "refit_pairs_only"}, result.chosen
    assert result.judgements[Criterion.AGE_GROUP_CALIBRATION] is Judgement.FAIL
    points = {decade: result.age_group_calibration[f"candidate_{decade}_point"] for decade in AGE_DECADES}
    assert min(points, key=points.__getitem__) == 30  # 쏠린 30대가 상대값이 가장 낮음
    assert result.decision is Decision.KEEP
    assert new_json is None


def test_run_has_no_refit_records_for_other_candidates() -> None:
    # 평균만 맞추기가 골라지면 계수가 v2와 같은 비율이라 과적합, 건강 나이 기록이 없음 (빈 칸)
    spec, knhanes_x, knhanes_y = make_run_spec()
    rows = make_run_pairs(spec, RUN_PERSONS, shift=1.0, seed=72)

    result, _ = run_update_selection(
        rows,
        DISEASES["diabetes"],
        spec,
        knhanes_x,
        knhanes_y,
        no_bias_summary(RUN_PERSONS),
        "retrain-run",
        knhanes_body=make_body(knhanes_x, seed=77),
        **FAST,
    )

    assert result.chosen == "intercept"
    assert result.overfitting == {} and result.health_age_record == {}
    # ②③의 나이대 상대 기울기는 지금 모델과 계산상 같아(모든 나이대 ÷ b) 자동 통과, 숫자 없음
    assert result.judgements[Criterion.AGE_GROUP_CALIBRATION] is Judgement.PASS
    assert result.age_group_calibration == {}


def test_body_from_target_keeps_height_weight_in_same_order() -> None:
    # 명령줄이 국건영 대상 표(select_target 결과)에서 키, 몸무게를 x와 같은 순서로 꺼냄 (화면 바뀜 계산에 BMI 다시 계산)
    target = pd.DataFrame({"HE_ht": [160.0, 172.5], "HE_wt": [55.0, 70.2], "sex": [2, 1]}, index=[10, 3])

    body = body_from_target(target)

    assert list(body.columns) == ["height_cm", "weight_kg"]
    assert list(body.index) == [10, 3]
    assert list(body["height_cm"]) == [160.0, 172.5]


def test_mlflow_record_skips_check_values_that_are_not_numbers() -> None:
    # 구간을 계산할 수 없던 값(NaN)은 MLflow 숫자 칸에 넣지 않음 (판정 칸이 판단 불가로 이미 말해 줌)
    result = RetrainResult(
        decision=Decision.KEEP_UNDECIDED,
        defer_reasons=(),
        chosen="intercept",
        judgements={},
        bias_smd={},
        check_intervals={"slope_low": float("nan"), "mean_gap_low": -0.01},
    )

    metrics = mlflow_record(result, disease="DIABETES", pairs_sha256="abc", exported_on="2026-12-10")["metrics"]

    assert "check_slope_low" not in metrics
    assert metrics["check_mean_gap_low"] == pytest.approx(-0.01)


def few_persons_result(total: int) -> RetrainResult:
    """판정 미룸으로 끝난 가상 결과 (사람 수만 바꿔 씀)."""
    return RetrainResult(
        decision=Decision.NOT_JUDGED,
        defer_reasons=(DeferReason.TOO_FEW_PERSONS,),
        chosen=None,
        judgements={},
        bias_smd={"age": 0.3},
        n_pairs=total,
        persons=PersonCounts(positive=total // 3, negative=total - total // 3, mixed=0, total=total),
        dropped={"missing_value": 0, "bad_label": 0, "duplicate": 0},
        empty_rounds=0,
        actual_rate=1 / 3,
        current_mean_prediction=0.31,
    )


def test_mlflow_record_hides_person_level_numbers_when_fewer_than_30_persons() -> None:
    # 사람이 아주 적으면 실제 위험 비율, 예측 평균, 위험/정상 인원, SMD가 한 사람 값을 드러냄 (#355 리뷰, CWE-532)
    # → check_input_drift.py와 같은 30명 기준으로 실제 사람 수와 미룸 이유만 남김
    metrics = mlflow_record(few_persons_result(29), disease="DIABETES", pairs_sha256="abc", exported_on="2026-12-11")[
        "metrics"
    ]

    for hidden in (
        "actual_rate",
        "current_mean_prediction",
        "persons_positive",
        "persons_negative",
        "persons_mixed",
        "bias_smd_age",
        "n_pairs",  # 쌍 수, 뺀 쌍 수, 빈 회차도 적은 사람의 정답 모양을 짐작하게 함 (#355 리뷰 후속)
        "empty_rounds",
        "dropped_missing_value",
        "dropped_bad_label",
        "dropped_duplicate",
    ):
        assert hidden not in metrics, hidden
    assert metrics == {"persons_total": 29}  # 실제 사람 수만 (미룸 이유는 params)


def test_mlflow_record_keeps_numbers_from_30_persons() -> None:
    metrics = mlflow_record(few_persons_result(30), disease="DIABETES", pairs_sha256="abc", exported_on="2026-12-11")[
        "metrics"
    ]

    assert metrics["actual_rate"] == pytest.approx(1 / 3)
    assert metrics["persons_positive"] == 10
    assert metrics["bias_smd_age"] == pytest.approx(0.3)


def test_summary_text_hides_label_counts_when_fewer_than_30_persons() -> None:
    # 터미널 요약도 같은 기준: 30명 미만이면 위험/정상 인원 대신 실제 사람 수만
    text = summary_text(few_persons_result(20), DISEASES["diabetes"])

    assert "위험" not in text and "정상" not in text
    assert "20명" in text
    assert "쌍" not in text  # 쌍 수도 안 보임


def test_run_under_30_persons_leaves_no_trace_of_labels_two_persons_three_pairs() -> None:
    # CodeRabbit 예 (#355): 두 사람, 쌍 세 개. 한 사람이 쌍 두 개인 걸 아는 사람이 빈 회차 수(100 미만)를 보면
    # 그 사람의 정답에 0과 1이 다 있다는 걸 알 수 있음 → 30명 미만이면 다시 뽑기를 하지 않고 빈 회차도 세지 않음.
    # 판정은 어차피 사람 부족으로 미룸이라 미룸 이유는 사람 부족 하나만
    spec, knhanes_x, knhanes_y = make_run_spec()
    rows = make_run_pairs(spec, 3, shift=0.0, seed=84)
    rows["person"] = [1, 1, 2]
    rows["label"] = [1, 0, 0]
    rows["is_latest"] = [0, 1, 1]

    result, new_json = run_update_selection(
        rows, DISEASES["diabetes"], spec, knhanes_x, knhanes_y, None, "retrain-run", **FAST
    )
    record = mlflow_record(result, disease="DIABETES", pairs_sha256="abc", exported_on="2026-12-11")

    assert new_json is None
    assert result.defer_reasons == (DeferReason.TOO_FEW_PERSONS,)
    assert result.empty_rounds is None
    assert record["metrics"] == {"persons_total": 2}
    assert record["params"]["defer_reasons"] == "too_few_persons"


def test_mlflow_record_has_counts_and_decision() -> None:
    # MLflow에 넣을 모양: 숫자(metrics), 짧은 값(params), 이름표(tags), 표(summary). 행 내용 없이 집계만
    result = RetrainResult(
        decision=Decision.NOT_JUDGED,
        defer_reasons=(DeferReason.TOO_FEW_PERSONS, DeferReason.SELECTION_BIAS),
        chosen=None,
        judgements={},
        bias_smd={"age": 0.3},
        n_pairs=150,
        persons=PersonCounts(positive=40, negative=90, mixed=5, total=125),
        dropped={"missing_value": 2, "bad_label": 0, "duplicate": 1},
        empty_rounds=3,
        brier_medians={},
    )

    record = mlflow_record(result, disease="DIABETES", pairs_sha256="abc123", exported_on="2026-12-10")

    assert record["params"] == {
        "disease": "DIABETES",
        "decision": "not_judged",
        "chosen": "none",
        "defer_reasons": "too_few_persons,selection_bias",
    }
    assert record["tags"]["pairs_sha256"] == "abc123"
    assert record["tags"]["exported_on"] == "2026-12-10"
    metrics = record["metrics"]
    assert metrics["n_pairs"] == 150
    assert (metrics["persons_positive"], metrics["persons_negative"], metrics["persons_mixed"]) == (40, 90, 5)
    assert metrics["persons_total"] == 125
    assert metrics["dropped_missing_value"] == 2 and metrics["dropped_duplicate"] == 1
    assert metrics["empty_rounds"] == 3
    assert metrics["bias_smd_age"] == pytest.approx(0.3)
    assert all(isinstance(value, float) for value in metrics.values())  # 숫자만
    assert record["summary"]["defer_reasons"] == ["too_few_persons", "selection_bias"]


def test_mlflow_record_keeps_judgements_and_level_changes_when_replacing() -> None:
    changes = LevelChanges(total=100, changed_rate=0.06, moves={"CAUTION->HIGH": 0.04, "HIGH->CAUTION": 0.02})
    result = RetrainResult(
        decision=Decision.REPLACE,
        defer_reasons=(),
        chosen="intercept",
        judgements=dict.fromkeys(Criterion, Judgement.PASS),
        bias_smd={},
        level_changes_pairs=changes,
        level_changes_knhanes=changes,
        n_pairs=900,
        persons=PersonCounts(positive=300, negative=600, mixed=0, total=900),
        dropped={"missing_value": 0, "bad_label": 0, "duplicate": 0},
        empty_rounds=0,
        brier_medians={"keep": 0.21, "intercept": 0.19},
    )

    record = mlflow_record(result, disease="DIABETES", pairs_sha256="abc123", exported_on="2026-12-10")

    assert record["params"]["chosen"] == "intercept"
    assert record["metrics"]["brier_median_intercept"] == pytest.approx(0.19)
    assert record["metrics"]["level_changed_rate_pairs"] == pytest.approx(0.06)
    assert record["tags"]["judgement_slope"] == "pass"
    assert record["summary"]["level_changes_knhanes"]["moves"] == {"CAUTION->HIGH": 0.04, "HIGH->CAUTION": 0.02}


# ───── 명령줄 (파일 읽기, 교체일 때만 저장. 국건영 원자료, MLflow 쓰기는 main에서만) ─────


def test_parse_args_requires_exported_on_as_date() -> None:
    # 뽑은 날짜는 쌍 CSV에 칸이 없어서 꺼낸 사람이 직접 입력 (12/10 성은 결정). 빠지거나 날짜 모양이 아니면 바로 멈춤
    base = ["--pairs", "pairs.csv", "--disease", "diabetes", "--selection-bias", "bias.json"]

    args = parse_args([*base, "--exported-on", "2026-12-10"])

    assert args.exported_on == date(2026, 12, 10)
    assert args.disease == "diabetes"
    with pytest.raises(SystemExit):
        parse_args(base)
    with pytest.raises(SystemExit):
        parse_args([*base, "--exported-on", "12/10"])
    with pytest.raises(SystemExit):
        parse_args(["--pairs", "pairs.csv", "--disease", "cancer", "--exported-on", "2026-12-10"])


def test_run_from_files_returns_new_json_only_when_replacing(tmp_path: Path) -> None:
    # 파일 경로로 돌림: 쌍 CSV, 치우침 JSON → 결과, MLflow 기록 모양(파일 지문, 뽑은 날짜), 교체일 때만 새 JSON.
    # 파일로 저장은 여기서 안 함 (MLflow 기록이 끝난 뒤 record_then_save가 저장, #355 리뷰)
    spec, knhanes_x, knhanes_y = make_run_spec()
    bias_path = tmp_path / "selection_bias.json"
    bias_path.write_text(json.dumps(no_bias_summary(RUN_PERSONS)), encoding="utf-8")
    replace_csv, keep_csv = tmp_path / "replace.csv", tmp_path / "keep.csv"
    make_run_pairs(spec, RUN_PERSONS, shift=1.0, seed=72).to_csv(replace_csv, index=False)
    make_run_pairs(spec, RUN_PERSONS, shift=0.0, seed=73).to_csv(keep_csv, index=False)
    common = {
        "cfg": DISEASES["diabetes"],
        "current_spec": spec,
        "knhanes_x": knhanes_x,
        "knhanes_y": knhanes_y,
        "bias_path": bias_path,
        "exported_on": date(2026, 12, 10),
        "run_id": "retrain-run",
        **FAST,
    }

    replaced, record, new_json = run_from_files(replace_csv, **common)
    kept, _, no_json = run_from_files(keep_csv, **common)

    assert replaced.decision is Decision.REPLACE
    assert record["tags"]["pairs_sha256"] == file_sha256(replace_csv)
    assert record["tags"]["exported_on"] == "2026-12-10"
    assert new_json is not None and new_json["model_version"] == "diabetes_risk:v3"
    assert kept.decision is Decision.KEEP_CURRENT_BEST
    assert no_json is None
    assert set(tmp_path.iterdir()) == {bias_path, replace_csv, keep_csv}  # 아무 파일도 새로 안 씀


def test_run_from_files_hashes_the_same_bytes_it_reads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 읽은 뒤 경로를 다시 열어 해시하면 그사이 덮어쓴 다른 파일의 지문이 남을 수 있음 (#355 리뷰)
    # → 한 번 읽은 내용으로 해시와 읽기를 같이 함. 파일을 다시 여는 file_sha256은 부르지 않아야 함
    spec, knhanes_x, knhanes_y = make_run_spec()
    pairs_csv = tmp_path / "pairs.csv"
    make_run_pairs(spec, 50, shift=0.0, seed=79).to_csv(pairs_csv, index=False)
    expected = hashlib.sha256(pairs_csv.read_bytes()).hexdigest()
    monkeypatch.setattr(
        retrain_module, "file_sha256", lambda path: pytest.fail("쌍 파일을 다시 열어 해시함"), raising=False
    )

    _, record, _ = run_from_files(
        pairs_csv,
        cfg=DISEASES["diabetes"],
        current_spec=spec,
        knhanes_x=knhanes_x,
        knhanes_y=knhanes_y,
        bias_path=None,
        exported_on=date(2026, 12, 11),
        run_id="retrain-run",
        **FAST,
    )

    assert record["tags"]["pairs_sha256"] == expected


def test_record_then_save_writes_json_only_after_logging(tmp_path: Path) -> None:
    # MLflow 기록이 끝난 뒤에만 새 JSON을 저장 → 기록이 실패하면 파일이 안 남음 (#355 리뷰, 기록 없는 모델은 배포하지 않음)
    record = {"params": {}, "metrics": {}, "tags": {}, "summary": {}}
    new_json = {"model_version": "diabetes_risk:v3"}
    cfg = DISEASES["diabetes"]

    def failing_log(_: dict[str, Any]) -> None:
        raise RuntimeError("기록 실패")

    with pytest.raises(RuntimeError):
        record_then_save(record, new_json, cfg, tmp_path / "fail", failing_log)
    assert not (tmp_path / "fail").exists()

    logged: list[dict[str, Any]] = []
    saved = record_then_save(record, new_json, cfg, tmp_path / "ok", logged.append)
    assert logged == [record]
    assert saved == tmp_path / "ok" / "diabetes.json"
    assert json.loads(saved.read_text(encoding="utf-8")) == new_json
    assert record_then_save(record, None, cfg, tmp_path / "none", logged.append) is None  # 교체 아니면 기록만
    assert not (tmp_path / "none").exists()


def test_record_then_save_keeps_old_json_when_writing_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 같은 --out-dir에 전에 만든 JSON이 있을 때, 쓰다가 실패하면(용량 등) 옛 파일이 잘린 채 남으면 안 됨 (#355 리뷰)
    # → 같은 폴더 임시 파일에 다 쓴 뒤 한 번에 바꿈. 실패하면 임시 파일만 지움
    cfg = DISEASES["diabetes"]
    old = tmp_path / cfg.file_name
    old.write_text('{"model_version": "diabetes_risk:v3"}', encoding="utf-8")

    def broken_replace(*_: Any) -> None:  # 임시 파일까지 다 쓴 뒤 바꾸는 단계에서 실패
        raise OSError(27, "File too large")

    monkeypatch.setattr(os, "replace", broken_replace)
    with pytest.raises(OSError):
        record_then_save({}, {"model_version": "diabetes_risk:v4"}, cfg, tmp_path, lambda _: None)
    monkeypatch.undo()

    assert old.read_text(encoding="utf-8") == '{"model_version": "diabetes_risk:v3"}'
    assert list(tmp_path.iterdir()) == [old]  # 임시 파일도 안 남음


def test_retrain_uses_shared_atomic_write() -> None:
    # 새 모델 JSON 저장은 scripts/export_feedback.py와 같은 shared/atomic_file.py 함수 (#376 리뷰: 같은 규칙이 두 곳에 있었음)
    assert retrain_module.write_text_atomically is atomic_file.write_text_atomically


def test_record_then_save_removes_only_our_leftover_copies(tmp_path: Path) -> None:
    # 강제 종료로 남은 우리 임시 사본(.이름.p2c-tmp-무작위.tmp, 예전 .이름.tmp)만 다음 저장이 지움.
    # 백업이나 이름이 겹치는 다른 출력은 남김 (#376 리뷰, export와 같은 규칙)
    cfg = DISEASES["diabetes"]
    ours = [f".{cfg.file_name}.p2c-tmp-a1b2_c3.tmp", f".{cfg.file_name}.tmp"]
    kept = [f".{cfg.file_name}.backup.tmp", f".{cfg.file_name}.p2c-tmp-.tmp", ".hypertension.json.p2c-tmp-k3.tmp"]
    for name in [*ours, *kept]:
        (tmp_path / name).write_text("{}", encoding="utf-8")

    record_then_save({}, {"model_version": "diabetes_risk:v3"}, cfg, tmp_path, lambda _: None)

    assert sorted(item.name for item in tmp_path.iterdir()) == sorted([*kept, cfg.file_name])


@pytest.mark.skipif(sys.platform == "win32", reason="Windows는 파일 권한 비트가 없음 → CI(Linux)에서 확인")
def test_record_then_save_replaces_read_only_json_and_keeps_its_mode(tmp_path: Path) -> None:
    # 기존 JSON이 읽기 전용(0440)이어도 새 JSON으로 바꿀 수 있어야 함: 0600 임시 파일에 쓰고, 최종 권한은 쓴 뒤에 (#355 후속 리뷰)
    cfg = DISEASES["diabetes"]
    old = tmp_path / cfg.file_name
    old.write_text('{"model_version": "diabetes_risk:v3"}', encoding="utf-8")
    old.chmod(0o440)

    record_then_save({}, {"model_version": "diabetes_risk:v4"}, cfg, tmp_path, lambda _: None)

    assert json.loads(old.read_text(encoding="utf-8")) == {"model_version": "diabetes_risk:v4"}
    assert stat.S_IMODE(old.stat().st_mode) == 0o440


def test_log_to_mlflow_waits_for_each_record(monkeypatch: pytest.MonkeyPatch) -> None:
    # MLFLOW_ENABLE_ASYNC_LOGGING이 켜져 있으면 기록이 끝나기 전에 돌아와서, 실패해도 JSON이 저장될 수 있음 (#355 리뷰)
    # → params, metrics, tags는 synchronous=True로 기록해 실패가 바로 올라오게 함
    calls: dict[str, dict[str, Any]] = {}

    def capture(name: str) -> Any:
        def call(*args: Any, **kwargs: Any) -> None:
            calls[name] = kwargs

        return call

    for name in ("log_params", "log_metrics", "set_tags", "log_dict"):
        monkeypatch.setattr(retrain_module.mlflow, name, capture(name))

    log_to_mlflow({"params": {}, "metrics": {}, "tags": {}, "summary": {}})

    for name in ("log_params", "log_metrics", "set_tags"):
        assert calls[name].get("synchronous") is True, name


def test_run_from_files_records_resampling_settings(tmp_path: Path) -> None:
    # 같은 쌍 CSV로 다시 돌려도 결과를 다시 만들 수 있게 시드와 다시 뽑기 횟수를 params에 남김 (#355 리뷰, AGENTS.md MLflow 규칙)
    spec, knhanes_x, knhanes_y = make_run_spec()
    pairs_csv = tmp_path / "pairs.csv"
    make_run_pairs(spec, 50, shift=0.0, seed=85).to_csv(pairs_csv, index=False)

    _, record, _ = run_from_files(
        pairs_csv,
        cfg=DISEASES["diabetes"],
        current_spec=spec,
        knhanes_x=knhanes_x,
        knhanes_y=knhanes_y,
        bias_path=None,
        exported_on=date(2026, 12, 11),
        run_id="retrain-run",
        seed=7,
        **FAST,
    )

    assert record["params"]["seed"] == "7"
    assert record["params"]["bootstrap_rounds"] == str(FAST["bootstrap_rounds"])
    assert record["params"]["brier_rounds"] == str(FAST["brier_rounds"])
    assert record["params"]["check_rounds"] == str(FAST["check_rounds"])


def longest_list(value: Any) -> int:
    """기록 안 목록 중 가장 긴 길이 (사람마다 한 칸이면 사람 수만큼 길어짐)."""
    if isinstance(value, dict):
        return max((longest_list(item) for item in value.values()), default=0)
    if isinstance(value, list | tuple):
        return max([len(value), *(longest_list(item) for item in value)])
    return 0


def test_outputs_have_no_row_contents(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    # 쌍 CSV는 실제 사용자 건강 정보라 서버 안에서만 씀. 오래 남는 MLflow 기록, 터미널 요약, 새 JSON, 로그에
    # 사람 번호나 행이 들어가면 안 됨 (레포 규칙: 개인 건강정보를 로그에 남기지 않음)
    spec, knhanes_x, knhanes_y = make_run_spec()
    rows = make_run_pairs(spec, RUN_PERSONS, shift=1.0, seed=72)
    rows["person"] = rows["person"] + 100000  # 눈에 띄는 사람 번호 100001–103000
    pairs_csv = tmp_path / "pairs.csv"
    rows.to_csv(pairs_csv, index=False)
    bias_path = tmp_path / "selection_bias.json"
    bias_path.write_text(json.dumps(no_bias_summary(RUN_PERSONS)), encoding="utf-8")
    caplog.set_level("DEBUG")

    result, record, new_json = run_from_files(
        pairs_csv,
        cfg=DISEASES["diabetes"],
        current_spec=spec,
        knhanes_x=knhanes_x,
        knhanes_y=knhanes_y,
        bias_path=bias_path,
        exported_on=date(2026, 12, 10),
        run_id="retrain-run",
        **FAST,
    )

    assert result.decision is Decision.REPLACE  # 기록 칸(판정, Brier, 단계 바뀜)이 다 차는 길로 확인
    assert new_json is not None
    text = " ".join(
        [
            json.dumps(record, ensure_ascii=False),
            summary_text(result, DISEASES["diabetes"]),
            json.dumps(new_json, ensure_ascii=False),
        ]
    )
    numbers = set(re.findall(r"\d+(?:\.\d+)?", text))  # 낱말 일치 (확률 소수점 속 숫자는 안 걸림)
    assert numbers.isdisjoint({str(person) for person in rows["person"]})
    assert longest_list(record) <= len(CANDIDATE_NAMES) + 1  # 행이 통째로 들어가면 사람 수만큼 길어짐
    assert not [entry for entry in caplog.records if entry.name.startswith(("ml", "app"))]


def test_run_does_not_replace_with_only_mixed_persons() -> None:
    # 극단 경우 (12/8 섞인 사람은 양쪽에 셈의 보완): 100명 모두 위험 쌍 하나 + 정상 쌍 하나, 입력은 같음.
    # 위험 100명, 정상 100명으로 세져 인원 문턱은 통과하지만, 같은 입력에 정답이 반반이라 배울 게 없음 → 교체 아님
    spec, knhanes_x, knhanes_y = make_run_spec()
    x, _ = make_fake_inputs(100, seed=75)
    rows = pd.concat([x, x], ignore_index=True)
    rows.insert(0, "disease", "DIABETES")
    rows.insert(0, "person", np.tile(np.arange(1, 101), 2))
    rows.insert(0, "seq", np.arange(1, 201))
    rows["label"] = [1] * 100 + [0] * 100
    rows["is_latest"] = [0] * 100 + [1] * 100
    rows["gap_days"] = 3
    assert count_persons(rows["person"], rows["label"]) == PersonCounts(
        positive=100, negative=100, mixed=100, total=100
    )

    result, new_json = run_update_selection(
        rows, DISEASES["diabetes"], spec, knhanes_x, knhanes_y, no_bias_summary(100), "retrain-run", **FAST
    )

    assert result.decision is not Decision.NOT_JUDGED  # 문턱을 넘어 끝까지 판정함 (미룸으로 피한 게 아님)
    assert result.decision is not Decision.REPLACE, (result.chosen, result.judgements)
    assert new_json is None


def test_run_does_not_replace_when_bias_is_unknown() -> None:
    # 교체 조건이 다 맞아도 치우침 검사 결과가 없으면 판단 불가로 유지, 새 JSON 없음 (교체일 때만 저장)
    spec, knhanes_x, knhanes_y = make_run_spec()
    rows = make_run_pairs(spec, RUN_PERSONS, shift=1.0, seed=72)

    result, new_json = run_update_selection(
        rows, DISEASES["diabetes"], spec, knhanes_x, knhanes_y, None, "retrain-run", **FAST
    )

    assert result.decision is Decision.KEEP_UNDECIDED
    assert result.judgements[Criterion.SELECTION_BIAS] is Judgement.UNDECIDED
    assert new_json is None
