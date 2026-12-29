"""예측 모델 학습 → 서버 JSON + MLflow 기록 (baseline.ipynb 셀 1–5·13·14를 코드로 옮김).

실행 (레포 루트에서, 원본 위치는 envs/.local.env의 KNHANES_DIR):
    uv run --env-file envs/.local.env --group ml python -m ml.train

흐름: 원본 불러오기 → 대상·정답 → 입력 변환(features.py) → 80/20 분할(시드 42)
      → 학습 세트 AUROC + 학습 세트 5-fold CV + 평가 세트 지표 → 100% 재학습 → 서버 JSON(+ 같은 성별 평균) → MLflow
- 원본·개별 자료는 레포·MLflow에 남기지 않음. 출력·기록은 인원·비율·지표·계수만
- 결과 JSON은 MLflow artifacts(mlruns/, .gitignore)에 저장. 레포 model_files/ 교체는 따로 PR
- 질환별 입력 9개: 다른 질환 가족력은 학습에서 빼고, 서버 JSON은 12개 틀을 유지한 채 그 3개만 계수 0
  (11/26 v2. 노트북 셀 22–28: 성능 같음, 다른 질환 가족력의 작은 음수가 "위험을 낮춤" 계산을 만들어서 뺌)
- v3 (12/16): 현재 흡연 = 일반담배(BS3_1) 또는 궐련형 전자담배(BS12_47)를 지금 매일, 가끔. 액상형(BS12_2)은 넣지 않음
  (prediction-story.md 6절. 진행 전 검사 7개 모두 통과, 가열담배만 하는 사람의 예측 평균 차이가 줄어듦)
- v4 (12/21): 가족력 모름(9)을 0 대신 그 문항의 "예" 비율로 넣음 (features.py UNKNOWN_FAMILY_RATES_BY_VERSION).
  학습 전에 check_unknown_rates가 데이터 비율과 상수를 맞춰 보고 다르면 멈춤
"""

import argparse
import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import mlflow
import numpy as np
import pandas as pd
import pyreadstat
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler

from app.models.risk_predictions import Disease
from app.services.prediction.features import (
    DIABETES_FAMILY_FIELDS,
    FEATURE_NAMES,
    HYPERTENSION_FAMILY_FIELDS,
    MAX_AGE,
    MIN_AGE,
    to_model_inputs,
    unknown_family_rates,
)
from ml.evaluate import basic_metrics, count_wrong_sign, level_metrics, metrics_by_age
from ml.serving_json import build_means_by_sex, health_age_fields, to_server_json

YEARS: Final = (2022, 2023, 2024)
SEED: Final = 42
TEST_SIZE: Final = 0.2
C: Final = 1.0  # 규제 강도 (셀 12: 0.01~100 모두 같은 성능)
EXPERIMENT: Final = "pair2care-risk"

# 국건영 원자료 컬럼 → 앱 저장값 이름 (survey-mapping.md, 값은 같은 코드)
RAW_TO_APP: Final = {
    "sex": "sex",
    "age": "age",
    "HE_ht": "height_cm",
    "HE_wt": "weight_kg",
    "HE_DMfh1": "father_diabetes_history",
    "HE_DMfh2": "mother_diabetes_history",
    "HE_DMfh3": "sibling_diabetes_history",
    "HE_HPfh1": "father_hypertension_history",
    "HE_HPfh2": "mother_hypertension_history",
    "HE_HPfh3": "sibling_hypertension_history",
    "BD1_11": "alcohol_frequency",
    "BD2_1": "alcohol_amount",
    "BS3_1": "smoking_current",
    "BS12_47": "heated_tobacco",
}
FAMILY_RAW: Final = ("HE_DMfh1", "HE_DMfh2", "HE_DMfh3", "HE_HPfh1", "HE_HPfh2", "HE_HPfh3")
RAW_COLUMNS: Final = (*RAW_TO_APP, "HE_DM_HbA1c", "HE_sbp", "HE_dbp", "DE1_dg", "DI1_dg", "HE_prg")


@dataclass(frozen=True)
class DiseaseConfig:
    code: str  # 서버 Disease 값
    model_version: str
    file_name: str
    own_family_fields: tuple[str, ...]
    other_family_fields: tuple[str, ...]  # 다른 질환 가족력: 학습에서 빼고 JSON에는 계수 0

    @property
    def features(self) -> tuple[str, ...]:
        """이 질환 모델이 실제로 쓰는 입력 9개 (FEATURE_NAMES 순서에서 다른 질환 가족력만 뺌)."""
        return tuple(name for name in FEATURE_NAMES if name not in self.other_family_fields)


DISEASES: Final = {
    "diabetes": DiseaseConfig(
        "DIABETES", "diabetes_risk:v4", "diabetes.json", DIABETES_FAMILY_FIELDS, HYPERTENSION_FAMILY_FIELDS
    ),
    "hypertension": DiseaseConfig(
        "HYPERTENSION", "hypertension_risk:v4", "hypertension.json", HYPERTENSION_FAMILY_FIELDS, DIABETES_FAMILY_FIELDS
    ),
}


# ───── 데이터 ─────
def raw_path(knhanes_dir: Path, year: int) -> Path:
    yy = str(year)[2:]
    return knhanes_dir / f"HN{yy}_ALL(SAS)" / f"hn{yy}_all.sas7bdat"


def file_sha256(path: Path) -> str:
    """원본 파일 버전 확인용 해시 (내용은 기록하지 않음)."""
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_raw(knhanes_dir: Path) -> pd.DataFrame:
    frames = []
    for year in YEARS:
        df, _ = pyreadstat.read_sas7bdat(str(raw_path(knhanes_dir, year)), usecols=list(RAW_COLUMNS), encoding="cp949")
        missing = sorted(set(RAW_COLUMNS) - set(df.columns))
        if missing:
            raise ValueError(f"{year}년 원본에 없는 컬럼: {missing}")
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def keep_complete(df: pd.DataFrame) -> pd.DataFrame:
    """예측 문항이 앱 보기 범위 안에 있는 사람만 (가족력 모름 9는 남김 → features.py가 v4부터 "예" 비율로)."""
    is_ok = df["HE_ht"].notna() & df["HE_wt"].notna() & df["sex"].isin([1, 2])
    for col in FAMILY_RAW:
        allowed = [0, 1, 9, 8] if col.endswith("fh3") else [0, 1, 9]
        is_ok &= df[col].isin(allowed)
    is_ok &= df["BD1_11"].isin([1, 2, 3, 4, 5, 6, 8]) & df["BD2_1"].isin([1, 2, 3, 4, 5, 8])
    is_ok &= df["BS3_1"].isin([1, 2, 3, 8])
    is_ok &= df["BS12_47"].isin([1, 2, 3, 8])  # v3: 모름 9, 빈칸은 뺌 (2022~2024 대상에서 빠지는 사람 0명, 12/16 검사)
    return df[is_ok].copy()


def select_target(raw: pd.DataFrame, disease: str) -> pd.DataFrame:
    """30~69세, 임신 제외, 해당 질환 진단자 제외 + 정답 y (ml/README.md 기준)."""
    base = raw[raw["age"].between(MIN_AGE, MAX_AGE) & raw["HE_prg"].ne(1)]
    if disease == "diabetes":
        # 공복혈당 100 이상 또는 당화혈색소 5.7% 이상 = HE_DM_HbA1c 2·3
        df = base[base["DE1_dg"].eq(0) & base["HE_DM_HbA1c"].isin([1, 2, 3])].copy()
        df["y"] = (df["HE_DM_HbA1c"] >= 2).astype(int)
    else:
        df = base[base["DI1_dg"].eq(0) & base["HE_sbp"].notna() & base["HE_dbp"].notna()].copy()
        df["y"] = ((df["HE_sbp"] >= 130) | (df["HE_dbp"] >= 80)).astype(int)
    return keep_complete(df)


def check_unknown_rates(df: pd.DataFrame, cfg: DiseaseConfig) -> dict[str, float]:
    """학습 대상(select_target 결과, 원자료 코드)에서 그 질환 가족력의 "예" 비율 = 예 / (예 + 아니요).

    features.py UNKNOWN_FAMILY_RATES_BY_VERSION(소수 넷째 자리)와 다르면 ValueError: 데이터가 바뀌었는데 상수를
    그대로 두면 학습과 서버가 모름에 다른 값을 넣게 됨. 모름 9, 형제자매 없음 8은 분모에서 뺌.
    """
    expected = unknown_family_rates(cfg.model_version)
    if expected is None:
        raise ValueError(f"{cfg.code}: {cfg.model_version}은 모름을 비율로 넣는 버전(v4 이상)이 아님")
    raw_by_field = {field: raw for raw, field in RAW_TO_APP.items()}
    rates: dict[str, float] = {}
    for field in cfg.own_family_fields:
        codes = df[raw_by_field[field]]
        yes, no = int((codes == 1).sum()), int((codes == 0).sum())
        rates[field] = yes / (yes + no)
    wrong = {
        field: (round(rate, 4), expected[field]) for field, rate in rates.items() if round(rate, 4) != expected[field]
    }
    if wrong:
        raise ValueError(f"{cfg.code}: 가족력 모름 비율이 features.py와 다름 (데이터, 상수) {wrong}")
    return rates


def build_xy(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """원자료 → 앱 저장값 이름 → features.py로 모델 입력 12개 (서빙과 같은 변환, bmi 반올림 포함)."""
    app = df[list(RAW_TO_APP)].rename(columns=RAW_TO_APP)
    rows = [to_model_inputs(int(r["sex"]), int(r["age"]), r) for r in app.to_dict("records")]
    x = pd.DataFrame(rows, index=app.index, columns=list(FEATURE_NAMES))
    return x, df["y"].astype(int)


# ───── 모델 ─────
def make_logit() -> Pipeline:
    return make_pipeline(StandardScaler(), LogisticRegression(C=C, max_iter=2000))


def to_original_units(model: Pipeline, names: list[str]) -> tuple[float, dict[str, float]]:
    """표준화한 계수 → 원래 단위 계수 (서버는 표준화 없이 계산). names = 학습에 쓴 입력 (순서 같게)."""
    scaler, logit = model[0], model[-1]
    coef_scaled = logit.coef_[0]
    coef = coef_scaled / scaler.scale_
    intercept = float(logit.intercept_[0] - np.sum(coef_scaled * scaler.mean_ / scaler.scale_))
    coefficients = {name: float(value) for name, value in zip(names, coef, strict=True)}
    return intercept, coefficients


def server_probability(spec: dict[str, Any], x: pd.DataFrame) -> np.ndarray:
    """서버 model.py와 같은 계산 (이름으로 계수를 짝지어 sigmoid)."""
    z = spec["intercept"] + sum(spec["coefficients"][name] * x[name].to_numpy() for name in FEATURE_NAMES)
    return 1 / (1 + np.exp(-z))


def split_holdout(x: pd.DataFrame, y: pd.Series) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.Series]:
    """80% 학습 / 20% 평가 (층화, 시드 42). evaluate_holdout과 재학습 ④ 국건영 비교가 같은 사람을 나누게 한 곳에 둠."""
    x_tr, x_te, y_tr, y_te = train_test_split(x, y, test_size=TEST_SIZE, stratify=y, random_state=SEED)
    return x_tr, x_te, y_tr, y_te


def evaluate_holdout(x: pd.DataFrame, y: pd.Series) -> dict[str, float]:
    """80% 학습 / 20% 평가 (층화, 시드 42). 학습 세트 AUROC + 학습 세트 5-fold CV + 평가 세트 지표.

    과적합은 학습 / CV / 평가 AUROC 세 개를 나란히 놓고 봄 (학습만 크게 높으면 과적합, 12/2 멘토링).
    """
    x_tr, x_te, y_tr, y_te = split_holdout(x, y)
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
    cv_auroc = cross_val_score(make_logit(), x_tr, y_tr, cv=cv, scoring="roc_auc")
    model = make_logit().fit(x_tr, y_tr)
    p_tr = model.predict_proba(x_tr)[:, 1]
    p_te = model.predict_proba(x_te)[:, 1]
    y_te_arr = y_te.to_numpy()

    metrics: dict[str, float] = {
        "n_train": len(x_tr),
        "n_test": len(x_te),
        "train_auroc": float(roc_auc_score(y_tr, p_tr)),
        "cv_auroc_mean": float(cv_auroc.mean()),
        "cv_auroc_std": float(cv_auroc.std()),
    }
    test_metrics = {
        **basic_metrics(y_te_arr, p_te),
        **metrics_by_age(y_te_arr, p_te, x_te["age"].to_numpy()),
        **level_metrics(y_te_arr, p_te),
    }
    metrics.update({f"test_{name}": value for name, value in test_metrics.items()})
    return metrics


def fit_coefficients(x: pd.DataFrame, y: pd.Series, cfg: DiseaseConfig) -> tuple[float, dict[str, float]]:
    """계수만 학습 → 원래 단위 절편 + 계수 12개. 서버 계산이 sklearn과 같은지 확인.

    서버 JSON은 12개 틀 유지 (features.py FEATURE_NAMES): 안 쓰는 다른 질환 가족력은 계수 0
    """
    used = list(cfg.features)
    model = make_logit().fit(x[used], y)
    intercept, used_coefficients = to_original_units(model, used)
    coefficients = {name: used_coefficients.get(name, 0.0) for name in FEATURE_NAMES}
    spec = {"intercept": intercept, "coefficients": coefficients}
    gap = float(np.abs(server_probability(spec, x) - model.predict_proba(x[used])[:, 1]).max())
    if gap > 1e-9:
        raise ValueError(f"{cfg.code}: JSON 계산이 sklearn과 다름 (최대 차이 {gap:.2e})")
    return intercept, coefficients


def fit_final(x: pd.DataFrame, y: pd.Series, cfg: DiseaseConfig, run_id: str) -> dict[str, Any]:
    """100% 데이터로 다시 학습 → 서버 JSON. 평균은 이 학습 데이터 평균 (factors용)."""
    intercept, coefficients = fit_coefficients(x, y, cfg)
    means = {name: float(x[name].mean()) for name in FEATURE_NAMES}
    return to_server_json(
        model_version=cfg.model_version,
        disease=cfg.code,
        intercept=intercept,
        coefficients=coefficients,
        means=means,
        mlflow_run_id=run_id,
    )


# ───── 실행 ─────
def train_one(
    raw: pd.DataFrame, disease: str, cfg: DiseaseConfig, data_tags: dict[str, str], out_dir: Path | None
) -> None:
    target = select_target(raw, disease)
    unknown_rates = check_unknown_rates(target, cfg)
    x, y = build_xy(target)
    with mlflow.start_run(run_name=cfg.model_version) as run:
        metrics = {
            "n_total": float(len(x)),
            "positive_rate": float(y.mean()),
            **evaluate_holdout(x[list(cfg.features)], y),
        }
        spec = fit_final(x, y, cfg, run.info.run_id)
        wrong = count_wrong_sign(spec["coefficients"], cfg.own_family_fields)
        metrics["wrong_sign_count"] = float(wrong)

        mlflow.log_params(
            {
                "disease": cfg.code,
                "model_version": cfg.model_version,
                "years": ",".join(map(str, YEARS)),
                "age_range": f"{MIN_AGE}-{MAX_AGE}",
                "seed": SEED,
                "test_size": TEST_SIZE,
                "C": C,
                "features": ",".join(cfg.features),
                **{f"unknown_rate_{field}": round(rate, 4) for field, rate in unknown_rates.items()},
            }
        )
        mlflow.set_tags(data_tags)
        mlflow.log_metrics(metrics)
        if wrong:
            # 계수 방향이 진료지침과 반대면 원인 확인 전에는 JSON을 만들지 않음 (CLAUDE.md 모델 규칙)
            raise ValueError(f"{cfg.code}: 계수 부호가 진료지침과 반대인 입력 {wrong}개")

        spec["means_by_sex"] = build_means_by_sex(x.to_dict("records"), health_age_fields(Disease(cfg.code)))
        mlflow.log_dict(spec, cfg.file_name)
        mlflow.log_dict({"coefficients": spec["coefficients"], "intercept": spec["intercept"]}, "coefficients.json")
        if out_dir is not None:
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / cfg.file_name).write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")

        print(
            f"{cfg.code}: {len(x)}명 (위험 {y.mean():.1%}) | 학습 AUROC {metrics['train_auroc']:.4f} "
            f"| CV AUROC {metrics['cv_auroc_mean']:.4f} | 평가 AUROC {metrics['test_auroc']:.4f} "
            f"| 부호 위반 {wrong} | run {run.info.run_id}"
        )


def setup_mlflow(experiment: str = EXPERIMENT) -> None:
    """MLflow 기록 위치: 레포의 mlruns/ 안 (sqlite + artifacts, .gitignore로 git에 안 올라감).

    experiment: 기본은 예측 모델 실험. 식단 분류 학습(ml/meal_train.py)은 같은 위치에 이름만 따로 씀
    """
    if "MLFLOW_TRACKING_URI" not in os.environ:
        mlruns = Path("mlruns").resolve()
        mlruns.mkdir(exist_ok=True)
        mlflow.set_tracking_uri(f"sqlite:///{(mlruns / 'mlflow.db').as_posix()}")
        if mlflow.get_experiment_by_name(experiment) is None:
            mlflow.create_experiment(experiment, artifact_location=(mlruns / "artifacts").as_uri())
    mlflow.set_experiment(experiment)


def main() -> None:
    parser = argparse.ArgumentParser(description="고혈압·당뇨 위험 예측 모델 학습")
    parser.add_argument("--out-dir", type=Path, default=None, help="서버 JSON을 여기에도 저장 (레포 밖 폴더 권장)")
    args = parser.parse_args()

    if "KNHANES_DIR" not in os.environ:
        raise SystemExit("KNHANES_DIR가 없음: envs/.local.env에 넣고 --env-file로 실행")
    knhanes_dir = Path(os.environ["KNHANES_DIR"])
    setup_mlflow()

    data_tags = {f"data_sha256_{year}": file_sha256(raw_path(knhanes_dir, year)) for year in YEARS}
    raw = load_raw(knhanes_dir)
    data_tags["data_rows_raw"] = str(len(raw))
    print(f"원본 {len(raw)}명 ({YEARS[0]}~{YEARS[-1]})")

    for disease, cfg in DISEASES.items():
        train_one(raw, disease, cfg, data_tags, args.out_dir)


if __name__ == "__main__":
    main()
