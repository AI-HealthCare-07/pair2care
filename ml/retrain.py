"""재학습 비교: 사용자 쌍으로 v2를 그대로 둘지, 어떻게 고칠지 고름 (업데이트 고르기 절차, Davis 2019).

쌍 CSV는 scripts/export_feedback.py가 만든 파일 (seq, person, disease, 입력 12개, label, gap_days).
쌍 내용(행)은 로그, MLflow, 출력에 남기지 않음. 개수와 지표만.
"""

from dataclasses import dataclass

import pandas as pd

from app.services.prediction.features import FEATURE_NAMES
from ml.train import DiseaseConfig


@dataclass(frozen=True)
class PairData:
    """한 질환의 쌍. x는 FEATURE_NAMES 순서 입력, y는 정답(0/1), person은 사람 번호 (사람 단위로 다시 뽑을 때 씀)."""

    x: pd.DataFrame
    y: pd.Series
    person: pd.Series


def select_pairs(pairs: pd.DataFrame, cfg: DiseaseConfig) -> PairData:
    """쌍 CSV에서 한 질환 행만 골라 나눔. CSV의 disease 값("DIABETES")과 train.py 설정을 cfg.code로 이음."""
    rows = pairs[pairs["disease"] == cfg.code]
    return PairData(x=rows[list(FEATURE_NAMES)], y=rows["label"], person=rows["person"])
