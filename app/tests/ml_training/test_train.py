"""ml/train.py 학습·평가 지표 (가상 데이터만, 12/2 멘토링 과적합 확인).

CI test 작업은 app 그룹만 설치해서 sklearn·mlflow·pyreadstat이 없음 → 없으면 건너뜀. 로컬은 --group ml로 실행.
"""

from pathlib import Path

import pytest

pytest.importorskip("numpy")
pytest.importorskip("pandas")
pytest.importorskip("sklearn")
pytest.importorskip("mlflow")
pytest.importorskip("pyreadstat")

import mlflow  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.model_selection import train_test_split  # noqa: E402

from app.services.prediction.features import FEATURE_NAMES, unknown_family_as_rate  # noqa: E402
from ml.train import (  # noqa: E402
    DISEASES,
    EXPERIMENT,
    check_unknown_rates,
    evaluate_holdout,
    fit_coefficients,
    fit_final,
    setup_mlflow,
    split_holdout,
)

AUROC_KEYS = ("train_auroc", "cv_auroc_mean", "test_auroc")


def make_fake_data(n_rows: int = 1200, seed: int = 0) -> tuple[pd.DataFrame, pd.Series]:
    """나이·BMI·가족력이 위험을 올리는 가상 사람들 (실제 국건영 아님)."""
    rng = np.random.default_rng(seed)
    x = pd.DataFrame(0, index=range(n_rows), columns=list(FEATURE_NAMES), dtype=float)
    x["sex"] = rng.integers(1, 3, n_rows)
    x["age"] = rng.integers(30, 70, n_rows)
    x["bmi"] = rng.normal(24, 3, n_rows).round(1)
    x["father_diabetes_history"] = rng.integers(0, 2, n_rows)
    x["smoking_current"] = rng.integers(0, 2, n_rows)
    z = -9 + 0.06 * x["age"] + 0.2 * x["bmi"] + 0.8 * x["father_diabetes_history"]
    y = pd.Series((rng.random(n_rows) < 1 / (1 + np.exp(-z))).astype(int))
    return x, y


def test_models_are_v4_with_unknown_family_rate() -> None:
    for cfg in DISEASES.values():
        assert cfg.model_version.endswith(":v4")
        assert unknown_family_as_rate(cfg.model_version)


def family_codes(yes: int, no: int, unknown: int, no_sibling: int = 0) -> list[int]:
    return [1] * yes + [0] * no + [9] * unknown + [8] * no_sibling


def make_target_family(father_yes: int = 1381) -> pd.DataFrame:
    """select_target 결과 모양(국건영 원자료 코드, 실수형)의 가상 당뇨 가족력. 모름 9, 형제 없음 8은 비율에서 뺌."""
    father = family_codes(father_yes, 10000 - father_yes, 100)  # 1381 / 10000 = 0.1381
    mother = family_codes(1497, 8503, 100)  # 0.1497
    sibling = family_codes(793, 9207, 50, 50)  # 0.0793
    return pd.DataFrame({"HE_DMfh1": father, "HE_DMfh2": mother, "HE_DMfh3": sibling}, dtype=float)


def test_check_unknown_rates_passes_when_data_matches_features() -> None:
    rates = check_unknown_rates(make_target_family(), DISEASES["diabetes"])

    assert rates == pytest.approx(
        {"father_diabetes_history": 0.1381, "mother_diabetes_history": 0.1497, "sibling_diabetes_history": 0.0793}
    )


def test_check_unknown_rates_stops_when_data_differs() -> None:
    # 데이터가 바뀌었는데 features.py 비율을 그대로 두면 학습과 서버가 다른 값을 쓰게 됨 → 학습을 멈춤
    with pytest.raises(ValueError, match="father_diabetes_history"):
        check_unknown_rates(make_target_family(father_yes=1500), DISEASES["diabetes"])


def test_evaluate_holdout_reports_train_cv_test_auroc() -> None:
    # 과적합은 학습 / CV / 평가 AUROC 세 개를 나란히 봐야 판단할 수 있음 (12/2 멘토링)
    x, y = make_fake_data()

    metrics = evaluate_holdout(x, y)

    for key in AUROC_KEYS:
        assert 0.5 < metrics[key] <= 1.0, key


def test_train_auroc_close_to_cv_for_simple_logistic() -> None:
    # 입력이 적은 로지스틱은 외울 여지가 작아 학습과 CV 점수가 거의 같음
    x, y = make_fake_data()

    metrics = evaluate_holdout(x, y)

    assert abs(metrics["train_auroc"] - metrics["cv_auroc_mean"]) < 0.05


def test_setup_mlflow_uses_given_experiment_in_repo_mlruns(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 식단 분류 학습(ml/meal_train.py)도 같은 mlruns/에 실험 이름만 따로 씀. 인자를 안 주면 예측 모델 실험 그대로
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    original_uri = mlflow.get_tracking_uri()
    try:
        setup_mlflow("pair2care-meal")
        assert mlflow.get_experiment_by_name("pair2care-meal") is not None
        setup_mlflow()
        assert mlflow.get_experiment_by_name(EXPERIMENT) is not None
        assert (tmp_path / "mlruns" / "mlflow.db").is_file()
    finally:
        mlflow.set_tracking_uri(original_uri)


def test_fit_coefficients_matches_fit_final() -> None:
    # 재학습 ④⑤는 계수만 새로 배우고 평균은 v2(국건영) 값을 씀 → 계수 학습만 따로 불러도 지금 fit_final과 같은 숫자여야 함
    x, y = make_fake_data()
    cfg = DISEASES["diabetes"]

    spec = fit_final(x, y, cfg, "run-test")
    intercept, coefficients = fit_coefficients(x, y, cfg)

    assert intercept == spec["intercept"]
    assert coefficients == spec["coefficients"]


def test_split_holdout_matches_original_split() -> None:
    # 재학습 ④는 v2와 같은 80/20 평가 세트에서 비교해야 함 → 꺼낸 함수가 지금과 같은 사람을 나눠야 v2 숫자가 그대로
    x, y = make_fake_data()

    x_tr, x_te, y_tr, y_te = split_holdout(x, y)
    expected_tr, expected_te, _, _ = train_test_split(x, y, test_size=0.2, stratify=y, random_state=42)

    assert list(x_tr.index) == list(expected_tr.index)
    assert list(x_te.index) == list(expected_te.index)
    assert list(y_tr.index) == list(x_tr.index)
    assert list(y_te.index) == list(x_te.index)
