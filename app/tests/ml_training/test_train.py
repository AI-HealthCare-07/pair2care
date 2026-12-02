"""ml/train.py 학습·평가 지표 (가상 데이터만, 12/2 멘토링 과적합 확인).

CI test 작업은 app 그룹만 설치해서 sklearn·mlflow·pyreadstat이 없음 → 없으면 건너뜀. 로컬은 --group ml로 실행.
"""

import pytest

pytest.importorskip("numpy")
pytest.importorskip("pandas")
pytest.importorskip("sklearn")
pytest.importorskip("mlflow")
pytest.importorskip("pyreadstat")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from app.services.prediction.features import FEATURE_NAMES  # noqa: E402
from ml.train import evaluate_holdout  # noqa: E402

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


def test_evaluate_holdout_reports_train_cv_test_auroc() -> None:
    # 과적합은 학습 / CV / 평가 AUROC 세 개를 나란히 봐야 판단할 수 있음 (12/2 멘토링)
    x, y = make_fake_data()

    metrics = evaluate_holdout(x, y)

    for key in AUROC_KEYS:
        assert 0.5 < metrics[key] <= 1.0, key


def test_train_auroc_close_to_cv_for_simple_logistic() -> None:
    # 입력이 적은 로지스틱은 외울 여지가 작아 학습과 CV 점수가 거의 같음 (개인 노트북 evaluation EV 2: 차이 0.002)
    x, y = make_fake_data()

    metrics = evaluate_holdout(x, y)

    assert abs(metrics["train_auroc"] - metrics["cv_auroc_mean"]) < 0.05
