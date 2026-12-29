"""재학습 비교: 사용자 쌍으로 지금 모델(처음은 v2, 아래 주석의 v2는 지금 모델을 뜻함)을 그대로 둘지, 어떻게 고칠지 고름 (업데이트 고르기 절차, Davis 2019).

쌍 CSV는 scripts/export_feedback.py가 만든 파일 (seq, person, disease, 입력 12개, label, is_latest, gap_days).
쌍 내용(행)은 로그, MLflow, 출력에 남기지 않음. 개수와 지표만.
"""

import argparse
import hashlib
import io
import json
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Any, Final

import mlflow
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold

from app.models.risk_predictions import Disease
from app.services.prediction.display_text import years_text
from app.services.prediction.features import (
    FAMILY_HISTORY_FIELDS,
    FEATURE_NAMES,
    MAX_AGE,
    MIN_AGE,
    SEX_CODE_BY_LABEL,
    calculate_bmi,
)
from app.services.prediction.health_age import factors_with_years, item_years
from app.services.prediction.model import LogisticModel, is_unknown_family_value, read_model_file
from ml.compare import MODELS, N_BOOTSTRAP, auroc_difference, bootstrap_indices, percentile_interval
from ml.evaluate import count_wrong_sign, level_metrics, to_level, to_score
from ml.retrain_compare import (
    MIN_PERSONS_EACH,
    Criterion,
    Decision,
    DeferReason,
    Interval,
    Judgement,
    combine,
    decide,
    is_valid_interval,
    judge_age_groups,
    judge_auroc_gain,
    judge_mean_gap,
    judge_slope,
)
from ml.serving_json import to_server_json
from ml.train import (
    DISEASES,
    SEED,
    YEARS,
    DiseaseConfig,
    build_xy,
    file_sha256,
    fit_coefficients,
    load_raw,
    raw_path,
    select_target,
    server_probability,
    setup_mlflow,
    split_holdout,
)
from shared.atomic_file import write_text_atomically

# 후보 = 학습용 쌍(x, y)으로 만들어 시험 입력에 확률을 냄. 만들 수 없으면 None
Candidate = Callable[[pd.DataFrame, pd.Series, pd.DataFrame], np.ndarray | None]
# v2를 고치는 방법, 덜 고치는 순서: ① 그대로 ② 절편만 ③ 절편과 기울기 ④ 국건영 + 쌍 다시 학습 ⑤ 쌍만 다시 학습
CANDIDATE_NAMES: Final = ("keep", "intercept", "recalibrate", "refit_with_knhanes", "refit_pairs_only")
# 계수를 새로 학습하는 후보 (④⑤). ①②③은 건강 나이, 요인, 계수 부호, 줄 세우기가 지금 모델과 같아 자동 통과 (b > 0)
REFIT_CANDIDATES: Final = frozenset({"refit_with_knhanes", "refit_pairs_only"})
BOOTSTRAP_ROUNDS: Final = 100  # 1단계 사람 단위 다시 뽑기 횟수 (Davis 2019 업데이트 고르기)
BRIER_ROUNDS: Final = 1000  # 2단계 모은 예측을 사람 단위로 다시 뽑는 횟수 (Davis 2019)
PROBABILITY_EPSILON: Final = 1e-12  # 확률을 로짓으로 바꿀 때 0, 1에서 무한대가 되지 않게 자르는 폭
MAX_NEWTON_STEPS: Final = 50  # 보정 계산 반복 상한 (보통 10번 안에 수렴)
NEWTON_TOLERANCE: Final = 1e-10  # 한 번에 움직인 값이 이보다 작으면 멈춤
MAX_STEP_HALVINGS: Final = 30  # 보정선 뉴턴 걸음을 반으로 줄이는 상한 (2^-30이면 사실상 못 움직임 → 계산 불가)
# 로그 우도가 이 상대 크기보다 덜 내려간 건 계산 오차로 보고 걸음을 그대로 받음 (답 근처에서 줄이기만 반복하다 못 끝나지 않게)
LIKELIHOOD_TOLERANCE: Final = 1e-9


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


def drop_invalid_rows(rows: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """학습에 못 쓰는 행을 빼고, 뺀 개수를 이유별로 돌려줌. 한 행은 한 이유로만 셈 (빈 칸 먼저, 그다음 정답 값).

    - missing_value: 사람 번호, 질환, 입력 12개, 정답, 최신 쌍 표시 중 빈 칸이 있음
    - bad_label: 정답이 0, 1이 아님

    칸 자체가 없으면(is_latest가 없는 옛 CSV 등) 바로 멈춤: 최신 쌍을 줄 순서로 대신 고르지 않음 (#355).
    """
    needed = ["person", "disease", *FEATURE_NAMES, "label", "is_latest"]
    absent = [name for name in needed if name not in rows.columns]
    if absent:
        raise ValueError(f"쌍 CSV에 칸이 없음: {', '.join(absent)} (scripts/export_feedback.py로 다시 뽑기)")
    is_missing = rows[needed].isna().any(axis=1)
    is_bad_label = ~is_missing & ~rows["label"].isin([0, 1])
    kept = rows[~is_missing & ~is_bad_label].copy()
    kept["label"] = kept["label"].astype(int)
    return kept, {"missing_value": int(is_missing.sum()), "bad_label": int(is_bad_label.sum())}


def drop_duplicate_pairs(rows: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """같은 사람, 같은 질환에서 입력과 정답이 똑같은 쌍은 첫 번째만 남기고, 뺀 개수를 돌려줌.

    정답이 다른 쌍(지난번 위험, 이번 정상)은 둘 다 남김 (12/8 섞인 사람은 양쪽에 셈).
    똑같은 쌍 중에 최신 쌍(is_latest 1)이 있으면 그 쌍을 남김 (그 사람의 최신 쌍이 사라지지 않게). 줄 순서는 그대로.
    """
    latest_first = rows.sort_values("is_latest", ascending=False, kind="stable")
    is_duplicate = latest_first.duplicated(subset=["person", "disease", *FEATURE_NAMES, "label"], keep="first")
    kept = latest_first[~is_duplicate].sort_index()
    return kept, int(is_duplicate.sum())


@dataclass(frozen=True)
class PersonCounts:
    """사람 단위 인원. 정답이 섞인 사람은 positive, negative 양쪽에 셈 (12/8). total은 실제 사람 수."""

    positive: int
    negative: int
    mixed: int
    total: int


def count_persons(person: pd.Series, label: pd.Series) -> PersonCounts:
    """위험(정답 1이 한 번이라도 있음), 정상(정답 0이 한 번이라도 있음) 사람 수를 셈. 최소 인원 판정용."""
    labels_by_person = label.groupby(person)
    has_positive = labels_by_person.max() == 1
    has_negative = labels_by_person.min() == 0
    return PersonCounts(
        positive=int(has_positive.sum()),
        negative=int(has_negative.sum()),
        mixed=int((has_positive & has_negative).sum()),
        total=int(labels_by_person.ngroups),
    )


def has_enough_persons(counts: PersonCounts) -> bool:
    """위험, 정상 사람이 각각 MIN_PERSONS_EACH(100명) 이상인가. 아니면 학습하지 않고 판정 안 함 (12/8)."""
    return counts.positive >= MIN_PERSONS_EACH and counts.negative >= MIN_PERSONS_EACH


# 위험, 정상 각각 이 사람 수 이상이면 곡선 보정을 검토할 때 (12/8, Van Calster 2016: 적은 데이터에서 곡선 보정은 불안정)
CURVE_REVIEW_PERSONS_EACH: Final = 200


def needs_curve_review(counts: PersonCounts | None) -> bool:
    """곡선 보정 "검토할 때" 표시. 표시만 하고 넣지는 않음 (사람이 곡선 어긋남을 보고 정함). 사람 수는 섞인 사람을 양쪽에 셈."""
    if counts is None:
        return False
    return counts.positive >= CURVE_REVIEW_PERSONS_EACH and counts.negative >= CURVE_REVIEW_PERSONS_EACH


SELECTION_BIAS_SMD: Final = (
    0.1  # 쌍 있는 사람 vs 전체 사용자 |SMD| 이 값 이상이면 치우침 (Austin 2009, check_input_drift.py와 같음)
)


class BiasStatus(StrEnum):
    OK = "ok"  # 모델이 쓰는 입력 모두 |SMD| < 0.1
    BIASED = "biased"  # 하나라도 0.1 이상 → 판정 미룸
    NO_FILE = "no_file"  # 치우침 검사 결과 없음 → 판단 불가
    NO_DISEASE = "no_disease"  # 결과에 이 질환이 없음 → 판단 불가
    TOO_FEW_PAIRED = "too_few_paired"  # 쌍 있는 사람 30명 미만이라 숫자 없음 → 판단 불가
    COUNT_MISMATCH = "count_mismatch"  # 쌍 있는 사람 수가 이번 CSV와 다름 → 판단 불가
    VERSION_MISMATCH = "version_mismatch"  # 집계(= 쌍 CSV)를 만든 서버 모델 버전이 지금 모델과 다름 → 판단 불가


@dataclass(frozen=True)
class SelectionBiasCheck:
    status: BiasStatus
    flagged: Mapping[str, float] = field(default_factory=dict)  # |SMD| 0.1 이상인 입력 이름과 SMD (집계 숫자만)

    @property
    def judgement(self) -> Judgement:
        """기준 목록의 치우침 칸. 치우침 없음만 통과, 나머지는 판단 불가라 교체되지 않음."""
        return Judgement.PASS if self.status is BiasStatus.OK else Judgement.UNDECIDED


def read_selection_bias(path: Path | None) -> dict[str, Any] | None:
    """export_feedback.py가 쌍 CSV와 같은 실행에서 쓴 치우침 집계 JSON. 경로가 없거나 파일이 없으면 None."""
    if path is None or not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def check_selection_bias(
    summary: Mapping[str, Any] | None, cfg: DiseaseConfig, n_paired: int, model_version: str | None = None
) -> SelectionBiasCheck:
    """쌍 있는 사람이 전체 사용자와 입력이 다른지. 모델이 안 쓰는 입력, SMD가 없는 입력은 뺌 (check_input_drift.py와 같음).

    n_paired는 이번 쌍 CSV에서 이 질환의 사람 수. 집계와 다르면 다른 시점 결과라 판단 불가.
    model_version은 지금 모델 버전. 쌍 CSV는 내보낸 서버의 변환 규칙을 따라서(v3 서버는 가족력 모름 = 0, v4부터 "예" 비율),
    같은 실행에서 쓴 집계의 모델 버전이 다르면 다른 규칙의 입력이라 판단 불가. None이면 버전을 보지 않음.
    """
    if summary is None:
        return SelectionBiasCheck(BiasStatus.NO_FILE)
    group = next((g for g in summary.get("diseases", []) if g.get("disease") == cfg.code), None)
    if group is None:
        return SelectionBiasCheck(BiasStatus.NO_DISEASE)
    if model_version is not None and group.get("model_version") != model_version:
        return SelectionBiasCheck(BiasStatus.VERSION_MISMATCH)
    if group.get("inputs") is None:
        return SelectionBiasCheck(BiasStatus.TOO_FEW_PAIRED)
    if group.get("n_paired") != n_paired:
        return SelectionBiasCheck(BiasStatus.COUNT_MISMATCH)
    flagged = {
        name: float(value["smd"])
        for name, value in group["inputs"].items()
        if value.get("is_used") and value.get("smd") is not None and abs(value["smd"]) >= SELECTION_BIAS_SMD
    }
    return SelectionBiasCheck(BiasStatus.BIASED if flagged else BiasStatus.OK, flagged)


def defer_reasons(counts: PersonCounts, empty_rounds: int, bias: SelectionBiasCheck) -> tuple[DeferReason, ...]:
    """판정 미룸 이유를 모두 모음 (하나 걸려도 나머지를 확인). 치우침 결과가 없으면 미룸이 아니라 기준에서 판단 불가."""
    reasons = []
    if not has_enough_persons(counts):
        reasons.append(DeferReason.TOO_FEW_PERSONS)
    if empty_rounds > 0:
        reasons.append(DeferReason.EMPTY_ROUNDS)
    if bias.status is BiasStatus.BIASED:
        reasons.append(DeferReason.SELECTION_BIAS)
    return tuple(reasons)


LEVEL_NAMES: Final = ("LOW", "CAUTION", "HIGH")  # to_level 0, 1, 2 (서버 단계 이름)


@dataclass(frozen=True)
class LevelChanges:
    """교체 전후 위험 단계 바뀜 (집계만). moves는 "LOW->CAUTION" 같은 바뀐 방향마다 전체 대비 비율 (바뀐 방향만)."""

    total: int
    changed_rate: float
    moves: Mapping[str, float]


def level_changes(old_probability: np.ndarray, new_probability: np.ndarray) -> LevelChanges:
    """같은 사람들의 v2 확률과 새 확률을 서버와 같은 점수, 단계로 바꿔 단계가 바뀐 비율과 방향별 비율을 셈.

    교체하면 같은 답에도 화면 단계가 바뀌어서 PR에 적고 팀에 알림 (docs/feedback-loop.md ④).
    """
    old_level = to_level(to_score(np.asarray(old_probability)))
    new_level = to_level(to_score(np.asarray(new_probability)))
    total = len(old_level)
    moves: dict[str, float] = {}
    for old_code, old_name in enumerate(LEVEL_NAMES):
        for new_code, new_name in enumerate(LEVEL_NAMES):
            count = int(np.sum((old_level == old_code) & (new_level == new_code)))
            if old_code != new_code and count > 0:
                moves[f"{old_name}->{new_name}"] = count / total
    changed = int(np.sum(old_level != new_level))
    return LevelChanges(total=total, changed_rate=changed / total if total else float("nan"), moves=moves)


@dataclass(frozen=True)
class RetrainResult:
    """최종 결과와 이유. 집계 값만 (행 내용 없음)."""

    decision: Decision
    defer_reasons: tuple[DeferReason, ...]
    chosen: str | None  # 고른 후보 이름 (판정 미룸이면 None)
    judgements: Mapping[str, Judgement]  # 기준별 판정 (고친 후보가 뽑혔을 때만)
    bias_smd: Mapping[str, float]  # 치우침으로 걸린 입력의 SMD
    # 교체일 때만: 사용자 쌍(사람마다 최신 쌍, is_latest) / 국건영 전체의 위험 단계 바뀜
    level_changes_pairs: LevelChanges | None = None
    level_changes_knhanes: LevelChanges | None = None
    # MLflow 기록용 집계 (run_update_selection이 채움)
    n_pairs: int = 0  # 정리 뒤 이 질환 쌍 수
    persons: PersonCounts | None = None  # 위험, 정상, 섞인, 실제 사람 수
    dropped: Mapping[str, int] = field(default_factory=dict)  # 뺀 행 이유별 (missing_value, bad_label, duplicate)
    empty_rounds: int | None = None  # 1단계 빈 회차 수
    brier_medians: Mapping[str, float] = field(default_factory=dict)  # 후보별 Brier 중앙값 (고르기까지 갔을 때)
    # 판정과 별개로 늘 남김 (docs/feedback-loop.md 모니터링): 쌍 전부의 실제 위험 비율과 v2 예측 확률 평균
    actual_rate: float | None = None
    current_mean_prediction: float | None = None
    # 안전 검사 판정 뒤의 숫자 (고친 후보가 뽑혀 검사까지 갔을 때): 보정 기울기, 평균 차이, 단계 간 차이 95% 구간 끝,
    # 빈 단계 회차, 기울기 계산 불가 회차. 판정 글자만으로는 왜 판단 불가인지 설명할 수 없어서 같이 남김
    check_intervals: Mapping[str, float] = field(default_factory=dict)
    # 다시 학습 후보가 골라졌을 때만 (기록만, 판정 없음, 사람이 PR 전에 봄): 과적합(학습, 교차검증, 안 뽑힌 쌍 AUROC),
    # 건강 나이(요인 최대, 체중 −0.5, −3kg 화면 바뀜. 지금 모델 값과 나란히)
    overfitting: Mapping[str, float] = field(default_factory=dict)
    health_age_record: Mapping[str, float] = field(default_factory=dict)
    # 고르기까지 갔을 때 늘 (기록만, 판정 없음, REQ-NFR-014): 지금 모델과 고른 후보의 AUROC, AUPRC, 주의 이상 Recall
    discrimination: Mapping[str, float] = field(default_factory=dict)
    # ④⑤가 골라져 검사까지 갔을 때만: 국건영 나이대별 상대 기울기 점, 95% 구간, 계산 불가 회차 (AgeGroupCheck.record)
    age_group_calibration: Mapping[str, float] = field(default_factory=dict)


RECORD_KIND: Final = "retrain_update_selection"  # MLflow 이름표 (학습, 모델 비교 기록과 구분)
# 사람이 이보다 적으면 실제 위험 비율, 예측 평균, 위험/정상/섞인 인원, SMD가 한 사람 값을 드러낼 수 있어서 기록과 출력에서 뺌
# (scripts/check_input_drift.py MIN_USERS와 같은 30명, #355 리뷰)
MIN_RECORD_PERSONS: Final = 30


def has_enough_to_record(result: RetrainResult) -> bool:
    return result.persons is not None and result.persons.total >= MIN_RECORD_PERSONS


def mlflow_record(
    result: RetrainResult,
    *,
    disease: str,
    pairs_sha256: str,
    exported_on: str,
    settings: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """결과를 MLflow에 넣을 모양으로: params(짧은 값), metrics(숫자만), tags(이름표), summary(표, log_dict용).

    집계 값만 담음 (쌍 행, 사람 번호, 입력 값 없음). 파일 지문과 뽑은 날짜는 쌍 CSV를 읽는 쪽이 넘김.
    사람이 MIN_RECORD_PERSONS명 미만이면 실제 사람 수와 미룸 이유만 남김 (개인 값이 드러나는 숫자는 뺌).
    """
    params = {
        "disease": disease,
        "decision": str(result.decision),
        "chosen": result.chosen or "none",
        "defer_reasons": ",".join(str(reason) for reason in result.defer_reasons),
        # 시드와 다시 뽑기 횟수: 같은 쌍 CSV와 국건영으로 결과를 다시 만들 수 있게 (#355 리뷰, AGENTS.md MLflow 규칙)
        **{name: str(value) for name, value in (settings or {}).items()},
    }
    base_tags = {"kind": RECORD_KIND, "pairs_sha256": pairs_sha256, "exported_on": exported_on}
    if result.persons is not None and not has_enough_to_record(result):
        # 쌍 수, 뺀 행 수, 빈 회차도 적은 사람의 정답 모양(같은 정답을 두 번 냈는지, 섞였는지)을 짐작하게 해서
        # 실제 사람 수와 미룸 이유만 남김 (#355 리뷰). 고르기 뒤 숫자는 각 100명 이상일 때만 생겨서 여기엔 없음
        summary = {"decision": str(result.decision), "defer_reasons": [str(reason) for reason in result.defer_reasons]}
        metrics_few = {"persons_total": float(result.persons.total)}
        return {"params": params, "metrics": metrics_few, "tags": base_tags, "summary": summary}
    enough = has_enough_to_record(result)
    metrics: dict[str, float] = {"n_pairs": float(result.n_pairs)}
    if result.persons is not None:
        metrics["persons_total"] = float(result.persons.total)
        for key in ("positive", "negative", "mixed"):
            metrics[f"persons_{key}"] = float(getattr(result.persons, key))
    metrics.update({f"dropped_{reason}": float(count) for reason, count in result.dropped.items()})
    if result.empty_rounds is not None:
        metrics["empty_rounds"] = float(result.empty_rounds)
    metrics.update({f"brier_median_{name}": float(value) for name, value in result.brier_medians.items()})
    if enough:
        metrics.update({f"bias_smd_{name}": float(value) for name, value in result.bias_smd.items()})
    for prefix, values in (
        ("check", result.check_intervals),
        ("overfit", result.overfitting),
        ("health_age", result.health_age_record),
        ("oob", result.discrimination),
        ("age_group", result.age_group_calibration),
    ):
        metrics.update({f"{prefix}_{name}": float(value) for name, value in values.items() if np.isfinite(value)})
    if enough and result.actual_rate is not None and result.current_mean_prediction is not None:
        metrics["actual_rate"] = float(result.actual_rate)
        metrics["current_mean_prediction"] = float(result.current_mean_prediction)
    level_tables = {"pairs": result.level_changes_pairs, "knhanes": result.level_changes_knhanes}
    for group, changes in level_tables.items():
        if changes is not None:
            metrics[f"level_changed_rate_{group}"] = float(changes.changed_rate)
    tags = {
        **base_tags,
        "curve_calibration_review": str(needs_curve_review(result.persons)).lower(),
        **{f"judgement_{criterion}": str(judgement) for criterion, judgement in result.judgements.items()},
    }
    summary = {
        "decision": str(result.decision),
        "defer_reasons": [str(reason) for reason in result.defer_reasons],
        "judgements": {str(criterion): str(judgement) for criterion, judgement in result.judgements.items()},
        **{
            f"level_changes_{group}": {
                "total": changes.total,
                "changed_rate": changes.changed_rate,
                "moves": dict(changes.moves),
            }
            for group, changes in level_tables.items()
            if changes is not None
        },
    }
    return {"params": params, "metrics": metrics, "tags": tags, "summary": summary}


def final_result(
    reasons: tuple[DeferReason, ...],
    chosen: str | None,
    judgements: Mapping[str, Judgement],
    bias: SelectionBiasCheck,
) -> RetrainResult:
    """이유를 나눈 최종 결과: 판정 미룸 / v2가 가장 좋아서 유지 / 기준 탈락 / 판단 불가 / 교체."""
    if reasons:
        return RetrainResult(Decision.NOT_JUDGED, reasons, None, {}, dict(bias.flagged))
    if chosen == "keep":
        return RetrainResult(Decision.KEEP_CURRENT_BEST, (), chosen, {}, dict(bias.flagged))
    return RetrainResult(decide(judgements, enough_pairs=True), (), chosen, dict(judgements), dict(bias.flagged))


MAX_INTERCEPT_SHIFT: Final = 50.0  # 절편을 이보다 더 옮겨야 맞는다면 계산 불가로 봄 (확률이 사실상 0이나 1)
MAX_BISECTION_STEPS: Final = 200  # 구간 좁히기 반복 상한 (구간 폭이 NEWTON_TOLERANCE 아래로 줄면 먼저 멈춤)


def stable_sigmoid(z: np.ndarray) -> np.ndarray:
    """1 / (1 + exp(−z))와 같은 값. z가 아주 커도 exp가 넘치지 않음."""
    return 0.5 * (1.0 + np.tanh(0.5 * z))


def fit_intercept_shift(logit: np.ndarray, y: np.ndarray) -> float | None:
    """② 절편만: v2 로짓은 그대로 두고 sigmoid(a + 로짓)이 정답에 가장 맞는 a를 찾음 (로그 우도 최대).

    맞는 a는 "예측 확률 합 = 정답 1의 수"가 되는 값이고, 이 합은 a가 커질수록 늘기만 해서 구간 좁히기(이분법)로
    반드시 끝남. 뉴턴법은 로짓이 극단적이면 발산할 수 있어서 쓰지 않음 (#355 리뷰).
    정답이 한쪽만 있거나 ±MAX_INTERCEPT_SHIFT 안에서 답이 없으면 계산 불가(None) → 후보는 그 회차 실패.
    """
    y = np.asarray(y, dtype=float)
    positives = float(y.sum())
    if positives == 0 or positives == len(y):
        return None

    def gap(shift: float) -> float:
        return float(stable_sigmoid(logit + shift).sum()) - positives

    low, high = -MAX_INTERCEPT_SHIFT, MAX_INTERCEPT_SHIFT
    if gap(low) > 0 or gap(high) < 0:
        return None
    for _ in range(MAX_BISECTION_STEPS):
        middle = (low + high) / 2
        if gap(middle) < 0:
            low = middle
        else:
            high = middle
        if high - low < NEWTON_TOLERANCE:
            break
    return (low + high) / 2


def fit_calibration_line(logit: np.ndarray, y: np.ndarray) -> tuple[float, float] | None:
    """sigmoid(a + b × 로짓)이 정답에 가장 맞는 (a, b) (2차원 뉴턴법, 로그 우도 최대). b가 보정 기울기.

    그대로(a=0, b=1)에서 시작. b의 부호는 따지지 않음 (쓰는 쪽에서 판단).
    답이 시작점에서 멀면(예: 한 나이대만 로짓이 3배) 뉴턴 걸음이 지나쳐 발산할 수 있어, 로그 우도가 내려가는 걸음은
    반으로 줄임 (12/14). 로그 우도가 오목해 답은 하나라 수렴하면 답은 같고, 원래 잘 풀리던 경우는 걸음이 그대로임.
    예측에 퍼짐이 없거나(모두 같은 값) 수렴하지 않으면 계산 불가(None). 멈추지 않고 쓰는 쪽 규칙을 따름
    (③ 후보는 그 회차 실패, 보정 검사는 판단 불가, 모든 쌍으로 만들 때는 기준 탈락).
    """
    design = np.column_stack([np.ones_like(logit), logit])
    params = np.array([0.0, 1.0])

    def log_likelihood(candidate: np.ndarray) -> float:
        eta = design @ candidate
        return float(np.sum(y * eta - np.logaddexp(0.0, eta)))

    for _ in range(MAX_NEWTON_STEPS):
        p = stable_sigmoid(design @ params)
        gradient = design.T @ (y - p)
        hessian = design.T @ (design * (p * (1 - p))[:, None])
        try:
            step = np.linalg.solve(hessian, gradient)
        except np.linalg.LinAlgError:
            return None
        if not np.all(np.isfinite(step)):
            return None
        if np.max(np.abs(step)) < NEWTON_TOLERANCE:
            params = params + step
            return float(params[0]), float(params[1])
        floor = log_likelihood(params)
        floor -= LIKELIHOOD_TOLERANCE * (1.0 + abs(floor))
        for _ in range(MAX_STEP_HALVINGS):
            if log_likelihood(params + step) >= floor:
                break
            step = step / 2
        else:
            return None
        params = params + step
    return None


def fit_recalibration(logit: np.ndarray, y: np.ndarray) -> tuple[float, float] | None:
    """③ 절편과 기울기: v2 로짓에 맞춘 (a, b). 계산 불가이거나 b가 0 이하면(순서가 뒤집힘) 쓸 수 없어서 None(③ 탈락)."""
    line = fit_calibration_line(logit, y)
    if line is None:
        return None
    intercept, slope = line
    return (intercept, slope) if slope > 0 else None


def recalibrated_coefficients(
    intercept: float, coefficients: dict[str, float], shift: float, slope: float
) -> tuple[float, dict[str, float]]:
    """②③의 (a, b)를 서버가 쓰는 원래 단위 절편, 계수로 바꿈: 절편' = a + b × 절편, 계수' = b × 계수 (②는 b=1).

    a + b × (절편 + Σ 계수 × 입력) = (a + b × 절편) + Σ (b × 계수) × 입력 이라 확률이 그대로 같음.
    """
    return shift + slope * intercept, {name: slope * value for name, value in coefficients.items()}


def next_model_version(model_version: str) -> str:
    """ "diabetes_risk:v3" → "diabetes_risk:v4" (같은 버전 = 같은 계산이라 계수가 바뀌면 버전을 올림)."""
    name, version = model_version.rsplit(":v", 1)
    return f"{name}:v{int(version) + 1}"


def build_updated_json(
    current_spec: Mapping[str, Any], *, intercept: float, coefficients: Mapping[str, float], run_id: str
) -> dict[str, Any]:
    """바꾼 계수로 새 서버 JSON. means, means_by_sex는 지금 모델(국건영) 값 그대로, 버전은 하나 올림.

    평균은 건강 나이와 요인의 기준이라 사용자 쌍으로 바꾸지 않음 (12/8).
    """
    spec = to_server_json(
        model_version=next_model_version(str(current_spec["model_version"])),
        disease=str(current_spec["disease"]),
        intercept=intercept,
        coefficients=coefficients,
        means=current_spec["means"],
        mlflow_run_id=run_id,
    )
    spec["means_by_sex"] = current_spec["means_by_sex"]
    return spec


def person_bootstrap_rounds(
    person: pd.Series, n_rounds: int = BOOTSTRAP_ROUNDS, seed: int = SEED
) -> list[tuple[np.ndarray, np.ndarray]]:
    """사람 단위로 다시 뽑기 n_rounds번. 회차마다 (뽑힌 행 위치, 안 뽑힌 행 위치).

    사람을 사람 수만큼 복원 추출하고, 뽑힌 사람의 행은 통째로(뽑힌 횟수만큼 반복) 넣음. 안 뽑힌 사람의 행은 예측 시험용.
    같은 시드 + 같은 파일이면 같은 결과.
    """
    person_ids = np.asarray(person)
    unique_persons = np.unique(person_ids)
    rows_by_person = {p: np.flatnonzero(person_ids == p) for p in unique_persons}
    rng = np.random.default_rng(seed)
    rounds: list[tuple[np.ndarray, np.ndarray]] = []
    for _ in range(n_rounds):
        drawn = rng.choice(unique_persons, size=len(unique_persons), replace=True)
        inside = np.concatenate([rows_by_person[p] for p in drawn])
        not_drawn = np.setdiff1d(unique_persons, drawn)
        outside = np.concatenate([rows_by_person[p] for p in not_drawn]) if len(not_drawn) else np.array([], dtype=int)
        rounds.append((inside, outside))
    return rounds


def needs_refit_checks(name: str) -> bool:
    """건강 나이, 계수 부호, 국건영 비교 검사를 돌려야 하는 후보인가 (④⑤만). ①②③은 지금 모델과 계산이 같아 자동 통과."""
    return name in REFIT_CANDIDATES


def current_logit(spec: Mapping[str, Any], x: pd.DataFrame) -> np.ndarray:
    """지금 모델의 로짓 = 절편 + Σ 계수 × 입력 (서버 model.py와 같은 계산, 확률로 바꾸기 전)."""
    return spec["intercept"] + sum(spec["coefficients"][name] * x[name].to_numpy() for name in FEATURE_NAMES)


def sigmoid(z: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-z))


def make_candidates(
    current_spec: Mapping[str, Any], cfg: DiseaseConfig, knhanes_x: pd.DataFrame, knhanes_y: pd.Series
) -> dict[str, Candidate]:
    """후보 5개를 같은 모양(학습용 쌍 x, y로 만들기 → 시험 입력에 확률)으로. 덜 고치는 순서 (Davis 2019).

    ④⑤는 train.py fit_coefficients 그대로 (같은 표준화, C=1). 국건영 x, y는 인자로 받음 (원자료는 이 파일이 읽지 않음).
    ③은 기울기가 0 이하면 None(그 회차 탈락).
    """

    def keep(train_x: pd.DataFrame, train_y: pd.Series, test_x: pd.DataFrame) -> np.ndarray:
        return sigmoid(current_logit(current_spec, test_x))

    def intercept(train_x: pd.DataFrame, train_y: pd.Series, test_x: pd.DataFrame) -> np.ndarray | None:
        shift = fit_intercept_shift(current_logit(current_spec, train_x), train_y.to_numpy())
        if shift is None:  # 계산 불가 → 그 회차 실패 (③ 기울기 0 이하와 같은 규칙)
            return None
        return sigmoid(shift + current_logit(current_spec, test_x))

    def recalibrate(train_x: pd.DataFrame, train_y: pd.Series, test_x: pd.DataFrame) -> np.ndarray | None:
        fit = fit_recalibration(current_logit(current_spec, train_x), train_y.to_numpy())
        if fit is None:
            return None
        shift, slope = fit
        return sigmoid(shift + slope * current_logit(current_spec, test_x))

    def refit_with_knhanes(train_x: pd.DataFrame, train_y: pd.Series, test_x: pd.DataFrame) -> np.ndarray:
        x = pd.concat([knhanes_x, train_x], ignore_index=True)
        y = pd.concat([knhanes_y, train_y], ignore_index=True)
        new_intercept, new_coefficients = fit_coefficients(x, y, cfg)
        return server_probability({"intercept": new_intercept, "coefficients": new_coefficients}, test_x)

    def refit_pairs_only(train_x: pd.DataFrame, train_y: pd.Series, test_x: pd.DataFrame) -> np.ndarray:
        new_intercept, new_coefficients = fit_coefficients(train_x, train_y, cfg)
        return server_probability({"intercept": new_intercept, "coefficients": new_coefficients}, test_x)

    candidates: dict[str, Candidate] = {
        "keep": keep,
        "intercept": intercept,
        "recalibrate": recalibrate,
        "refit_with_knhanes": refit_with_knhanes,
        "refit_pairs_only": refit_pairs_only,
    }
    return candidates


@dataclass(frozen=True)
class OutOfBag:
    """안 뽑힌 쌍에 낸 예측을 회차별로 쌓은 것 (Davis 2019: "Holdout set predictions are pooled across iterations").

    한 줄 = (회차, 쌍) 하나. 평균내지 않아서 줄마다 그 회차 모델 하나의 예측 그대로임.
    round_ids, pair_ids: 줄마다 회차 번호, 쌍 위치
    predictions: 후보 이름 → 줄마다 예측 확률 (그 회차에 만들 수 없던 후보는 NaN)
    failed_rounds: 후보 이름 → 만들 수 없던(None) 회차 수 (③ 기울기 0 이하)
    """

    round_ids: np.ndarray
    pair_ids: np.ndarray
    predictions: dict[str, np.ndarray]
    failed_rounds: dict[str, int]


def collect_out_of_bag(
    data: PairData, candidates: Mapping[str, Candidate], rounds: list[tuple[np.ndarray, np.ndarray]]
) -> OutOfBag:
    """회차마다 뽑힌 쌍으로 후보를 만들어 안 뽑힌 쌍에 예측하고, 회차별로 쌓음 (Davis 2019 1단계).

    모든 예측이 그 쌍을 학습에 안 쓴 모델의 예측이라 외워서 맞힌 점수가 섞이지 않음.
    """
    round_ids: list[np.ndarray] = []
    pair_ids: list[np.ndarray] = []
    stacked: dict[str, list[np.ndarray]] = {name: [] for name in candidates}
    failed_rounds = dict.fromkeys(candidates, 0)
    for round_id, (inside, outside) in enumerate(rounds):
        if len(outside) == 0:
            continue
        round_ids.append(np.full(len(outside), round_id))
        pair_ids.append(np.asarray(outside))
        train_x, train_y = data.x.iloc[inside], data.y.iloc[inside]
        test_x = data.x.iloc[outside]
        for name, candidate in candidates.items():
            p = candidate(train_x, train_y, test_x)
            if p is None:
                failed_rounds[name] += 1
                p = np.full(len(outside), np.nan)
            stacked[name].append(np.asarray(p, dtype=float))
    return OutOfBag(
        round_ids=np.concatenate(round_ids) if round_ids else np.array([], dtype=int),
        pair_ids=np.concatenate(pair_ids) if pair_ids else np.array([], dtype=int),
        predictions={name: np.concatenate(parts) if parts else np.array([]) for name, parts in stacked.items()},
        failed_rounds=failed_rounds,
    )


def pooled_resamples(
    oob: OutOfBag, person: pd.Series, n_rounds: int = BRIER_ROUNDS, seed: int = SEED
) -> list[np.ndarray]:
    """쌓은 예측에서 사람 단위로 n_rounds번 다시 뽑음. 회차마다 쌓은 줄 위치 배열 (Davis 2019 2단계를 사람 단위로).

    Davis는 쌓은 예측에서 관측을 업데이트 데이터 수만큼 뽑음("sample with replacement n observations from P").
    우리는 한 사람의 쌍이 여럿이라 사람 단위로 뽑음(Pang 2023 cluster bootstrap): 안 뽑힌 적 있는 사람을
    그 수만큼 복원 추출하고, 뽑힌 사람마다 그 사람이 빠졌던 회차 하나를 골라 그 회차의 그 사람 쌍을 전부 넣음.
    그래서 줄마다 모델 하나의 예측이고, 뽑는 크기는 사람 수와 같음.
    사람은 같은 확률로 뽑음. Davis처럼 줄을 뽑으면 빠진 회차가 많은 사람이 조금 더 자주 뽑히지만,
    100회면 사람마다 약 37회(±5) 빠져서 차이가 작음.
    """
    if len(oob.pair_ids) == 0:
        raise ValueError("안 뽑힌 예측이 없음 (사람 수 확인 먼저)")
    rows = pd.DataFrame(
        {"person": np.asarray(person)[oob.pair_ids], "round": oob.round_ids, "row": np.arange(len(oob.pair_ids))}
    )
    rows_by_person_round = {key: group["row"].to_numpy() for key, group in rows.groupby(["person", "round"])}
    rounds_by_person: dict[Any, list[Any]] = {}
    for person_id, round_id in rows_by_person_round:
        rounds_by_person.setdefault(person_id, []).append(round_id)
    eligible = np.array(sorted(rounds_by_person))
    rng = np.random.default_rng(seed)
    resamples: list[np.ndarray] = []
    for _ in range(n_rounds):
        drawn = rng.choice(eligible, size=len(eligible), replace=True)
        picks = []
        for person_id in drawn:
            person_rounds = rounds_by_person[person_id]
            round_id = person_rounds[int(rng.integers(len(person_rounds)))]
            picks.append(rows_by_person_round[(person_id, round_id)])
        resamples.append(np.concatenate(picks))
    return resamples


def count_empty_rounds(label: pd.Series, rounds: list[tuple[np.ndarray, np.ndarray]]) -> int:
    """안 뽑힌 쪽에 위험(1)이나 정상(0)이 한 명도 없는 회차 수. 1번 이상이면 판정을 미룸 (12/8, 층화 대신).

    안 뽑힌 사람이 아예 없는 회차도 빈 회차로 셈.
    """
    labels = np.asarray(label)
    empty = 0
    for _, outside in rounds:
        left_out = labels[outside]
        if not (np.any(left_out == 1) and np.any(left_out == 0)):
            empty += 1
    return empty


def brier_samples(
    oob: OutOfBag, label: pd.Series, person: pd.Series, n_rounds: int = BRIER_ROUNDS, seed: int = SEED
) -> dict[str, np.ndarray]:
    """쌓은 예측을 사람 단위로 n_rounds번 다시 뽑아(pooled_resamples) 후보마다 Brier(작을수록 좋음)를 잼 (Davis 2019 2단계).

    회차마다 모든 후보를 같은 줄로 재서 짝지어 비교할 수 있음. 한 회차라도 만들 수 없던 후보(③ 기울기 0 이하)는
    비교에서 뺌: 실패한 회차를 빼고 재면 그 후보에 유리해지고, 데이터가 그 방법을 받쳐 주지 못한다는 신호라서.
    """
    usable = [name for name in oob.predictions if oob.failed_rounds[name] == 0]
    labels = np.asarray(label)[oob.pair_ids]
    samples = {name: np.empty(n_rounds) for name in usable}
    for i, rows in enumerate(pooled_resamples(oob, person, n_rounds=n_rounds, seed=seed)):
        for name in usable:
            samples[name][i] = float(np.mean((oob.predictions[name][rows] - labels[rows]) ** 2))
    return samples


def choose_update(samples: Mapping[str, np.ndarray]) -> str:
    """중앙값 Brier가 가장 작은 후보를 찾고, ①부터 더 단순한 후보와의 짝지은 차이 95% 구간이 0을 포함하면
    그 단순한 후보를 고름 (확실히 낫다고 말할 수 없으면 덜 고친 쪽, Davis 2019). 가장 좋은 게 ①이면 유지.

    samples에 없는 후보(한 회차라도 만들 수 없던 후보, brier_samples가 뺌)는 건너뜀.

    마지막에 원래 모델 대비 확인을 하나 더 함 (closed testing의 "most conservative approach that yields a significant
    improvement", Vergouwe 2017을 설명한 Binuya 2022 BMC Med Res Methodol Updating 절):
    고른 후보가 그대로 쓰기보다도 확실히 낫지 않으면(짝지은 차이 95% 구간 아래 끝 ≤ 0) 유지.
    Davis 고르기만으로는 그대로 쓰기를 넘긴 뒤 흔들림이 큰 단순 후보가 가장 좋은 후보와 겹쳐서, 그대로 쓰기보다
    나쁜 후보가 골라질 수 있음 (#355 리뷰, 합성 실험에서 그런 상황 2000번 중 2000번)
    """
    names = [name for name in CANDIDATE_NAMES if name in samples]
    best = min(names, key=lambda name: float(np.median(samples[name])))
    picked = best
    for simpler in names[: names.index(best)]:
        lower, _ = percentile_interval(samples[simpler] - samples[best])
        if lower <= 0:
            picked = simpler
            break
    if picked == "keep":
        return picked
    lower, _ = percentile_interval(samples["keep"] - samples[picked])
    return picked if lower > 0 else "keep"


def discrimination_record(oob: OutOfBag, label: pd.Series, chosen: str) -> dict[str, float]:
    """지금 모델(keep)과 고른 후보의 AUROC(주 지표), AUPRC, 주의 이상 Recall (REQ-NFR-014, #355 리뷰). 기록만, 판정 없음.

    3단계에서 쌓은 안 뽑힌 예측의 모든 줄로 잼: 두 모델이 같은 줄, 같은 정답이라 나란히 비교할 수 있음.
    Recall 기준은 학습 평가(ml/evaluate.py level_metrics)와 같은 서버 점수 30 이상. 고른 후보가 keep이면 keep만.
    고른 후보는 한 회차도 실패하지 않은 후보라(brier_samples) 예측에 NaN이 없음.
    """
    labels = np.asarray(label)[oob.pair_ids]
    record: dict[str, float] = {}
    for name in dict.fromkeys(("keep", chosen)):
        p = oob.predictions[name]
        record[f"auroc_{name}"] = float(roc_auc_score(labels, p))
        record[f"auprc_{name}"] = float(average_precision_score(labels, p))
        record[f"recall_caution_or_high_{name}"] = level_metrics(labels, p)["recall_caution_or_high"]
    return record


@dataclass(frozen=True)
class CalibrationCheck:
    """사용자 쌍 보정 검사. slope는 보정 기울기 95% 구간, mean_gap은 평균 예측 − 실제 위험 비율 95% 구간.

    uncomputable_rounds: 기울기를 계산할 수 없던 회차 수(정답이 한쪽만 뽑힘, 예측에 퍼짐 없음). 1 이상이면 기울기 판단 불가.
    """

    slope: Interval
    mean_gap: Interval
    judgement: Judgement
    uncomputable_rounds: int = 0


def check_pair_calibration(
    oob: OutOfBag, name: str, label: pd.Series, person: pd.Series, n_rounds: int = BRIER_ROUNDS, seed: int = SEED
) -> CalibrationCheck:
    """고른 후보(name)의 쌓은 예측이 사용자 쌍에 맞는지 (4단계 안전 검사). 기울기 0.8–1.2, 평균 차이 ±3%p 안이면 통과.

    pooled_resamples로 사람 단위로 n_rounds번 다시 뽑아 구간을 냄. 줄마다 모델 하나의 예측이라
    한 모델이 과적합해 예측이 극단적이면 기울기가 1보다 작게 그대로 보임 (평균내면 가려짐).
    정답이 한쪽만 뽑힌 회차도 기울기를 잴 수 없는 회차로 셈 (12/10 결정 "계산 불가가 한 번이라도 나오면 판단 불가").
    빼고 나머지로 구간을 내면 남은 회차가 그 후보에 유리해짐 (12/16, 12/10 독립 리뷰 지적).
    """
    p_all = oob.predictions[name]
    labels = np.asarray(label)[oob.pair_ids]
    clipped = np.clip(p_all, PROBABILITY_EPSILON, 1 - PROBABILITY_EPSILON)
    logit = np.log(clipped / (1 - clipped))
    slopes = np.full(n_rounds, np.nan)
    mean_gaps = np.empty(n_rounds)
    uncomputable_rounds = 0
    for i, rows in enumerate(pooled_resamples(oob, person, n_rounds=n_rounds, seed=seed)):
        drawn_labels = labels[rows]
        mean_gaps[i] = float(np.mean(p_all[rows]) - np.mean(drawn_labels))
        line = fit_calibration_line(logit[rows], drawn_labels) if drawn_labels.min() != drawn_labels.max() else None
        if line is None:
            uncomputable_rounds += 1
        else:
            slopes[i] = line[1]
    slope = interval_or_nan(slopes)
    mean_gap = percentile_interval(mean_gaps)
    slope_judgement = Judgement.UNDECIDED if uncomputable_rounds > 0 else judge_slope(slope)
    judgement = combine((slope_judgement, judge_mean_gap(mean_gap)))
    return CalibrationCheck(
        slope=slope, mean_gap=mean_gap, judgement=judgement, uncomputable_rounds=uncomputable_rounds
    )


LEVEL_CODES: Final = (0, 1, 2)  # to_level: 0 낮음 / 1 주의 / 2 높음


@dataclass(frozen=True)
class LevelOrderCheck:
    """단계 순서 검사. 두 구간은 실제 위험 비율 차이 95% 구간, empty_level_rounds는 한 단계라도 0명인 회차 수."""

    caution_minus_low: Interval
    high_minus_caution: Interval
    empty_level_rounds: int
    judgement: Judgement


def judge_level_gaps(caution_minus_low: Interval, high_minus_caution: Interval) -> Judgement:
    """둘 다 아래 끝 > 0이면 통과, 하나라도 위 끝 < 0이면 탈락, 그 외(잘못된 구간 포함) 판단 불가."""
    gaps = (caution_minus_low, high_minus_caution)
    if not all(is_valid_interval(gap) for gap in gaps):
        return Judgement.UNDECIDED
    if all(low > 0 for low, _ in gaps):
        return Judgement.PASS
    if any(high < 0 for _, high in gaps):
        return Judgement.FAIL
    return Judgement.UNDECIDED


def interval_or_nan(samples: np.ndarray) -> Interval:
    """NaN을 뺀 95% 구간. 남은 값이 없으면 (NaN, NaN)."""
    if np.all(np.isnan(samples)):
        return (float("nan"), float("nan"))
    return percentile_interval(samples)


# ───── 국건영 나이대별 상대 기울기 (12/14, v2도 30대는 덜 벌어지고 60대는 과장되는 경향) ─────
AGE_DECADES: Final = (30, 40, 50, 60)


def age_decades(age: pd.Series | np.ndarray) -> np.ndarray:
    """나이 → 나이대 (39 → 30, 69 → 60). 입력 범위(MIN_AGE~MAX_AGE) 밖 나이가 있으면 ValueError (조용히 빼지 않음)."""
    values = np.asarray(age, dtype=float)
    if values.size and (values.min() < MIN_AGE or values.max() > MAX_AGE):
        raise ValueError(f"나이대 검사는 {MIN_AGE}~{MAX_AGE}세만: {values.min():.0f}~{values.max():.0f}")
    return (values // 10 * 10).astype(int)


def calibration_slope_or_none(logit: np.ndarray, label: np.ndarray) -> float | None:
    """보정 기울기. 사람이 없거나 정답이 한쪽뿐이거나 계산이 안 되면 None."""
    if label.size == 0 or label.min() == label.max():
        return None
    line = fit_calibration_line(logit, label)
    return None if line is None else line[1]


def relative_slopes(label: np.ndarray, probability: np.ndarray, decades: np.ndarray) -> dict[int, float] | None:
    """나이대 보정 기울기 ÷ 같은 사람들의 전체 보정 기울기. 하나라도 계산 불가(또는 전체 기울기 ≤ 0)면 None.

    전체 수준이 아니라 나이대 사이 모양만 봄: ③처럼 로짓을 a + b × 로짓으로 바꾸면 모든 기울기가 ÷ b라 값이 그대로
    (절대값으로 재면 "사용자 쌍이 국건영과 다름"만으로 탈락해 12/8에 뺀 국건영 보정 기준이 되살아남).
    """
    clipped = np.clip(probability, PROBABILITY_EPSILON, 1 - PROBABILITY_EPSILON)
    logit = np.log(clipped / (1 - clipped))
    overall = calibration_slope_or_none(logit, label)
    if overall is None or overall <= 0:
        return None
    result: dict[int, float] = {}
    for decade in AGE_DECADES:
        rows = decades == decade
        slope = calibration_slope_or_none(logit[rows], label[rows])
        if slope is None:
            return None
        result[decade] = slope / overall
    return result


@dataclass(frozen=True)
class AgeGroupCheck:
    """국건영 나이대별 상대 기울기 검사. current, candidate는 나이대 → 95% 구간, points는 전체 사람으로 잰 점 추정."""

    current: dict[int, Interval]
    candidate: dict[int, Interval]
    current_points: dict[int, float]
    candidate_points: dict[int, float]
    uncomputable_rounds: int
    judgement: Judgement

    def record(self) -> dict[str, float]:
        """MLflow 숫자 칸용 평평한 값 (예: current_30_point, candidate_60_low, uncomputable_rounds)."""
        values: dict[str, float] = {"uncomputable_rounds": float(self.uncomputable_rounds)}
        for model, intervals, points in (
            ("current", self.current, self.current_points),
            ("candidate", self.candidate, self.candidate_points),
        ):
            for decade in AGE_DECADES:
                values[f"{model}_{decade}_point"] = float(points[decade])
                values[f"{model}_{decade}_low"] = float(intervals[decade][0])
                values[f"{model}_{decade}_high"] = float(intervals[decade][1])
        return values


def check_age_groups(
    label: np.ndarray | pd.Series,
    current_probability: np.ndarray,
    candidate_probability: np.ndarray,
    age: pd.Series | np.ndarray,
    n_bootstrap: int = N_BOOTSTRAP,
    seed: int = SEED,
) -> AgeGroupCheck:
    """국건영에서 후보의 나이대별 상대 기울기가 지금 모델보다 확실히 나빠졌는지 (4단계 안전 검사, judge_age_groups).

    국건영은 한 사람 한 줄이라 행 단위로 n_bootstrap번 다시 뽑음. 회차마다 같은 행으로 지금 모델과 후보를 같이 잼(짝지음).
    한 모델이라도 계산이 안 된 회차는 세어 두고 구간에서 뺌.
    """
    y = np.asarray(label)
    decades = age_decades(age)
    samples = {model: {decade: np.full(n_bootstrap, np.nan) for decade in AGE_DECADES} for model in ("cur", "new")}
    uncomputable = 0
    for i, rows in enumerate(bootstrap_indices(len(y), n_bootstrap, seed)):
        current = relative_slopes(y[rows], current_probability[rows], decades[rows])
        candidate = relative_slopes(y[rows], candidate_probability[rows], decades[rows])
        if current is None or candidate is None:
            uncomputable += 1
            continue
        for decade in AGE_DECADES:
            samples["cur"][decade][i] = current[decade]
            samples["new"][decade][i] = candidate[decade]
    nan_points = dict.fromkeys(AGE_DECADES, float("nan"))
    current_intervals = {decade: interval_or_nan(samples["cur"][decade]) for decade in AGE_DECADES}
    candidate_intervals = {decade: interval_or_nan(samples["new"][decade]) for decade in AGE_DECADES}
    return AgeGroupCheck(
        current=current_intervals,
        candidate=candidate_intervals,
        current_points=relative_slopes(y, current_probability, decades) or nan_points,
        candidate_points=relative_slopes(y, candidate_probability, decades) or nan_points,
        uncomputable_rounds=uncomputable,
        judgement=judge_age_groups(current_intervals, candidate_intervals, uncomputable_rounds=uncomputable),
    )


def check_level_order(
    oob: OutOfBag, name: str, label: pd.Series, person: pd.Series, n_rounds: int = BRIER_ROUNDS, seed: int = SEED
) -> LevelOrderCheck:
    """고른 후보(name)의 쌓은 예측을 서버 단계(30/60)로 나눠 낮음 < 주의 < 높음 순으로 실제 위험 비율이 오르는지 (4단계 안전 검사).

    pooled_resamples로 사람 단위로 n_rounds번 다시 뽑아 "주의 − 낮음", "높음 − 주의" 구간을 냄 (12/8, 단계마다 20쌍 규칙 대신).
    한 단계라도 0명인 회차가 한 번이라도 나오면 판단 불가 (빈 회차와 같은 원칙: 빼고 억지로 판정하지 않음).
    """
    level = to_level(to_score(oob.predictions[name]))
    labels = np.asarray(label)[oob.pair_ids]
    gaps = np.full((n_rounds, 2), np.nan)
    empty_level_rounds = 0
    for i, rows in enumerate(pooled_resamples(oob, person, n_rounds=n_rounds, seed=seed)):
        drawn_level, drawn_labels = level[rows], labels[rows]
        if not all(np.any(drawn_level == code) for code in LEVEL_CODES):
            empty_level_rounds += 1
            continue
        rates = [float(drawn_labels[drawn_level == code].mean()) for code in LEVEL_CODES]
        gaps[i] = (rates[1] - rates[0], rates[2] - rates[1])
    caution_minus_low = interval_or_nan(gaps[:, 0])
    high_minus_caution = interval_or_nan(gaps[:, 1])
    if empty_level_rounds > 0:
        judgement = Judgement.UNDECIDED
    else:
        judgement = judge_level_gaps(caution_minus_low, high_minus_caution)
    return LevelOrderCheck(
        caution_minus_low=caution_minus_low,
        high_minus_caution=high_minus_caution,
        empty_level_rounds=empty_level_rounds,
        judgement=judgement,
    )


@dataclass(frozen=True)
class SignCheck:
    """④⑤ 계수 부호 검사. wrong_count는 진료지침과 반대인 계수 수."""

    wrong_count: int
    judgement: Judgement


def check_refit_signs(coefficients: Mapping[str, float], cfg: DiseaseConfig) -> SignCheck:
    """④⑤로 새로 학습한 계수의 부호가 진료지침과 맞는지 (4단계 안전 검사). 위반 0이면 통과, 하나라도 있으면 탈락.

    학습 때와 같은 규칙(count_wrong_sign): BMI, 나이, 음주 빈도, 음주량, 해당 질환 가족력 양수, 흡연 0 이상.
    """
    wrong_count = count_wrong_sign(coefficients, cfg.own_family_fields)
    judgement = Judgement.PASS if wrong_count == 0 else Judgement.FAIL
    return SignCheck(wrong_count=wrong_count, judgement=judgement)


AGE_BMI_MODEL: Final = "age_bmi"  # compare.MODELS의 나이+BMI 모델 (v2도 이 모델보다 높았음)


@dataclass(frozen=True)
class AgeBmiCheck:
    """④⑤ vs 나이+BMI 모델. point는 국건영 평가 세트 AUROC 차이(후보 − 나이+BMI), difference는 그 95% 구간."""

    point: float
    difference: Interval
    judgement: Judgement


def check_beats_age_bmi(
    name: str,
    knhanes_x: pd.DataFrame,
    knhanes_y: pd.Series,
    pairs: PairData,
    cfg: DiseaseConfig,
    n_bootstrap: int = N_BOOTSTRAP,
    seed: int = SEED,
) -> AgeBmiCheck:
    """④⑤로 다시 학습한 모델이 국건영 평가 세트(20%)에서 나이+BMI 모델보다 유의하게 나은지 (4단계 안전 검사).

    국건영은 train.py와 같은 80/20(split_holdout). ④는 국건영 80% + 모든 쌍, ⑤는 모든 쌍으로 학습.
    나이+BMI 모델은 국건영 80%로 학습. 같은 20%를 n_bootstrap번 다시 뽑아 AUROC 차이 95% 구간 → judge_auroc_gain.
    """
    if not needs_refit_checks(name):
        raise ValueError(f"{name}은 나이+BMI 비교 대상이 아님 (④⑤만)")
    x_tr, x_te, y_tr, y_te = split_holdout(knhanes_x, knhanes_y)
    if name == "refit_with_knhanes":
        train_x = pd.concat([x_tr, pairs.x], ignore_index=True)
        train_y = pd.concat([y_tr, pairs.y], ignore_index=True)
    else:
        train_x, train_y = pairs.x, pairs.y
    intercept, coefficients = fit_coefficients(train_x, train_y, cfg)
    probability = server_probability({"intercept": intercept, "coefficients": coefficients}, x_te)
    columns, factory = MODELS[AGE_BMI_MODEL]
    use = list(columns) if columns else list(x_tr.columns)
    base_model = factory().fit(x_tr[use], y_tr)  # type: ignore[attr-defined]
    base_probability = base_model.predict_proba(x_te[use])[:, 1]
    y_test = y_te.to_numpy()
    indices = bootstrap_indices(len(y_test), n_bootstrap, seed)
    result = auroc_difference(y_test, probability, base_probability, indices)
    difference = (result["auroc_diff_ci_low"], result["auroc_diff_ci_high"])
    return AgeBmiCheck(
        point=result["auroc_diff_vs_logistic"], difference=difference, judgement=judge_auroc_gain(difference)
    )


# ───── ④⑤ 건강 나이 검사 (12/9 기준, 12/10 방법: #179 건강 나이 검증과 같은 정의) ─────
HEALTH_AGE_FOLDS: Final = 5  # #179 검증과 같은 5겹 교차 적합
GAP_EDGES: Final = (-np.inf, -15.0, -5.0, 5.0, 15.0, 25.0, np.inf)  # (건강 나이 − 실제 나이) 구간 (#179)
REFERENCE_WINDOW: Final = 2  # 기준 위험 = 같은 성별 ±2살 사람들의 실제 위험 (#179)
MONOTONIC_TOLERANCE: Final = 1e-9  # 계산 오차로 "내려감"을 세지 않게 두는 폭
CHECK_MODEL_VERSION: Final = "retrain-check"  # 검사용 임시 모델 이름 (파일로 저장하지 않음)

# 계수 학습 함수: (국건영 x, y) → (절편, 계수). ④는 쌍을 더해서, ⑤는 쌍만으로, v2 방식은 국건영만으로
Fit = Callable[[pd.DataFrame, pd.Series], tuple[float, dict[str, float]]]


def refit_function(name: str, pairs: PairData, cfg: DiseaseConfig) -> Fit:
    """④는 받은 국건영 + 모든 쌍, ⑤는 모든 쌍만으로 학습하는 함수."""
    if name == "refit_with_knhanes":

        def with_knhanes(x: pd.DataFrame, y: pd.Series) -> tuple[float, dict[str, float]]:
            both_x = pd.concat([x, pairs.x], ignore_index=True)
            both_y = pd.concat([y, pairs.y], ignore_index=True)
            return fit_coefficients(both_x, both_y, cfg)

        return with_knhanes

    def pairs_only(x: pd.DataFrame, y: pd.Series) -> tuple[float, dict[str, float]]:
        return fit_coefficients(pairs.x, pairs.y, cfg)

    return pairs_only


def checking_model(intercept: float, coefficients: Mapping[str, float], cfg: DiseaseConfig) -> LogisticModel:
    """서버 건강 나이 함수에 넘길 검사용 모델 (건강 나이는 계수만 씀)."""
    return LogisticModel(
        model_version=CHECK_MODEL_VERSION,
        disease=Disease(cfg.code),
        intercept=intercept,
        coefficients=dict(coefficients),
        means=dict.fromkeys(FEATURE_NAMES, 0.0),
    )


def raw_health_ages(
    model: LogisticModel, x: pd.DataFrame, means_by_sex: Mapping[str, Mapping[str, float]]
) -> np.ndarray:
    """사람마다 반올림 전 건강 나이 = 실제 나이 + 7문항 가감 나이 합 (서버 health_age.item_years 그대로)."""
    label_by_code = {code: label for label, code in SEX_CODE_BY_LABEL.items()}
    ages = np.empty(len(x))
    for i, row in enumerate(x.to_dict("records")):
        items = item_years(model, row, means_by_sex[label_by_code[int(row["sex"])]], unknown_family_of(row))
        ages[i] = float(row["age"]) + sum(years for _, years in items)
    return ages


def unknown_family_of(row: Mapping[str, float]) -> frozenset[str]:
    """모델 입력만 있는 행(국건영, 사용자 쌍)에서 가족력 모름 문항: 값이 0, 1이 아님(v4부터 "예" 비율).

    서버 explain_row는 원래 답(9)으로 찾음. 둘 다 가감 나이 0이라 같은 건강 나이가 됨.
    """
    return frozenset(field for field in FAMILY_HISTORY_FIELDS if is_unknown_family_value(field, row[field]))


def out_of_fold_health_ages(
    fit: Fit,
    x: pd.DataFrame,
    y: pd.Series,
    means_by_sex: Mapping[str, Mapping[str, float]],
    cfg: DiseaseConfig,
    seed: int,
) -> np.ndarray | None:
    """국건영 5겹: 조각마다 나머지로 학습해 뺀 조각의 건강 나이 (#179). 나이 계수가 0 이하인 조각이 있으면 None."""
    ages = np.empty(len(x))
    folds = StratifiedKFold(n_splits=HEALTH_AGE_FOLDS, shuffle=True, random_state=seed)
    for train_rows, test_rows in folds.split(x, y):
        intercept, coefficients = fit(x.iloc[train_rows], y.iloc[train_rows])
        if coefficients["age"] <= 0:
            return None
        model = checking_model(intercept, coefficients, cfg)
        ages[test_rows] = raw_health_ages(model, x.iloc[test_rows], means_by_sex)
    return ages


def reference_values(health_age: np.ndarray, x: pd.DataFrame, y: pd.Series) -> np.ndarray:
    """사람마다 "그 건강 나이인 같은 성별 ±2살 사람들의 실제 위험" (#179). 건강 나이가 30–69 밖이면 NaN(비교 못 함)."""
    sex, age, label = x["sex"].to_numpy(), x["age"].to_numpy(), np.asarray(y)
    reference: dict[tuple[int, int], float] = {}
    for code in SEX_CODE_BY_LABEL.values():
        for year in range(MIN_AGE, MAX_AGE + 1):
            near = (sex == code) & (np.abs(age - year) <= REFERENCE_WINDOW)
            reference[(code, year)] = float(label[near].mean()) if near.any() else np.nan
    rounded = np.floor(health_age + 0.5)
    values = np.full(len(health_age), np.nan)
    for i, (code, year) in enumerate(zip(sex, rounded, strict=True)):
        if MIN_AGE <= year <= MAX_AGE:
            values[i] = reference[(int(code), int(year))]
    return values


def health_age_gap(
    health_age: np.ndarray, actual_age: np.ndarray, label: np.ndarray, reference: np.ndarray, rows: np.ndarray
) -> float:
    """#179 정확도: (건강 나이 − 실제 나이) 구간마다 |실제 위험 − 기준 위험|을 인원으로 가중 평균. 작을수록 좋음."""
    shift = health_age[rows] - actual_age[rows]
    bins = np.digitize(shift, GAP_EDGES[1:-1], right=True)  # pd.cut과 같은 (아래, 위] 구간
    ref, y = reference[rows], label[rows]
    inside = ~np.isnan(ref)
    total, count = 0.0, 0
    for band in np.unique(bins[inside]):
        in_band = inside & (bins == band)
        total += abs(float(y[in_band].mean()) - float(ref[in_band].mean())) * int(in_band.sum())
        count += int(in_band.sum())
    return total / count if count else float("nan")


def judge_not_worse_than_current(difference: Interval) -> Judgement:
    """(새 − v2) 정확도 차이 구간: 아래 끝 > 0(확실히 나빠짐)이면 탈락, 아니면 통과. 잘못된 구간은 판단 불가 (12/9)."""
    if not is_valid_interval(difference):
        return Judgement.UNDECIDED
    return Judgement.FAIL if difference[0] > 0 else Judgement.PASS


def count_monotonic_violations(
    model: LogisticModel,
    x: pd.DataFrame,
    means_by_sex: Mapping[str, Mapping[str, float]],
    own_family_fields: tuple[str, ...],
) -> int:
    """#179 단조: BMI +1(22 이상), 흡연 0→1, 음주 빈도, 음주량 한 단계 위, 해당 질환 가족력 0→1일 때
    건강 나이가 내려가는 사람 수 (0이어야 함)."""
    base = raw_health_ages(model, x, means_by_sex)
    changes: list[tuple[str, pd.Series, pd.Series]] = [
        ("bmi", x["bmi"] >= 22, x["bmi"] + 1),
        ("smoking_current", x["smoking_current"] == 0, x["smoking_current"] + 1),
        ("alcohol_frequency", x["alcohol_frequency"] < 6, x["alcohol_frequency"] + 1),
        ("alcohol_amount", x["alcohol_amount"] < 5, x["alcohol_amount"] + 1),
        *[(column, x[column] == 0, x[column] + 1) for column in own_family_fields],
    ]
    dropped = np.zeros(len(x), dtype=bool)
    for column, applies, worse_value in changes:
        mask = applies.to_numpy()
        if not mask.any():
            continue
        changed = x.loc[mask].copy()
        changed[column] = worse_value[mask]
        after = raw_health_ages(model, changed, means_by_sex)
        dropped[mask] |= after < base[mask] - MONOTONIC_TOLERANCE
    return int(dropped.sum())


@dataclass(frozen=True)
class HealthAgeCheck:
    """④⑤ 건강 나이 검사 합격선 (부호 위반은 check_refit_signs 결과를 같이 봄).

    is_computable: 배포될 모델의 나이 계수 > 0 (아니면 건강 나이를 계산할 수 없어 탈락)
    gap, current_gap: 5겹 교차 적합 정확도(가중 |차이|), 새 모델과 v2 방식(국건영만)
    gap_difference: (새 − v2) 95% 구간 / monotonic_violations: 배포될 모델의 단조 위반 사람 수 (계산 못 하면 None)
    """

    is_computable: bool
    gap: float
    current_gap: float
    gap_difference: Interval
    monotonic_violations: int | None
    judgement: Judgement


NOT_COMPUTABLE: Final = HealthAgeCheck(
    is_computable=False,
    gap=float("nan"),
    current_gap=float("nan"),
    gap_difference=(float("nan"), float("nan")),
    monotonic_violations=None,
    judgement=Judgement.FAIL,
)


def check_health_age(
    name: str,
    knhanes_x: pd.DataFrame,
    knhanes_y: pd.Series,
    pairs: PairData,
    cfg: DiseaseConfig,
    means_by_sex: Mapping[str, Mapping[str, float]],
    n_bootstrap: int = N_BOOTSTRAP,
    seed: int = SEED,
) -> HealthAgeCheck:
    """④⑤ 건강 나이 검사 (4단계 안전 검사). 정확도가 v2 방식보다 확실히 나빠지지 않고, 단조 위반 0이면 통과.

    means_by_sex는 v2 값 그대로 (build_updated_json과 같음). 정확도는 국건영 5겹 교차 적합(#179),
    단조는 배포될 모델(④ 국건영 100% + 쌍, ⑤ 쌍)로 국건영 사람들에게 셈.
    """
    if not needs_refit_checks(name):
        raise ValueError(f"{name}은 건강 나이 검사 대상이 아님 (④⑤만)")
    fit = refit_function(name, pairs, cfg)
    final_intercept, final_coefficients = fit(knhanes_x, knhanes_y)
    if final_coefficients["age"] <= 0:
        return NOT_COMPUTABLE  # 배포될 모델로 건강 나이를 계산할 수 없음 → 탈락

    def current_fit(x: pd.DataFrame, y: pd.Series) -> tuple[float, dict[str, float]]:
        return fit_coefficients(x, y, cfg)

    final_model = checking_model(final_intercept, final_coefficients, cfg)
    violations = count_monotonic_violations(final_model, knhanes_x, means_by_sex, cfg.own_family_fields)
    monotonic = Judgement.PASS if violations == 0 else Judgement.FAIL
    new_ages = out_of_fold_health_ages(fit, knhanes_x, knhanes_y, means_by_sex, cfg, seed)
    current_ages = out_of_fold_health_ages(current_fit, knhanes_x, knhanes_y, means_by_sex, cfg, seed)
    if new_ages is None or current_ages is None:
        # 5조각 중 나이 계수가 0 이하인 조각이 있으면 정확도만 잴 수 없음 → 판단 불가 (새 모델, 지금 방식 같은 처리, 12/16).
        # 배포될 모델의 단조 검사는 따로 판정 (위반이면 탈락)
        return HealthAgeCheck(
            is_computable=True,
            gap=float("nan"),
            current_gap=float("nan"),
            gap_difference=(float("nan"), float("nan")),
            monotonic_violations=violations,
            judgement=combine((Judgement.UNDECIDED, monotonic)),
        )

    actual_age, label = knhanes_x["age"].to_numpy(dtype=float), np.asarray(knhanes_y)
    new_reference = reference_values(new_ages, knhanes_x, knhanes_y)
    current_reference = reference_values(current_ages, knhanes_x, knhanes_y)
    all_rows = np.arange(len(label))
    gap = health_age_gap(new_ages, actual_age, label, new_reference, all_rows)
    current_gap = health_age_gap(current_ages, actual_age, label, current_reference, all_rows)
    indices = bootstrap_indices(len(label), n_bootstrap, seed)
    differences = np.array(
        [
            health_age_gap(new_ages, actual_age, label, new_reference, rows)
            - health_age_gap(current_ages, actual_age, label, current_reference, rows)
            for rows in indices
        ]
    )
    gap_difference = interval_or_nan(differences)
    return HealthAgeCheck(
        is_computable=True,
        gap=gap,
        current_gap=current_gap,
        gap_difference=gap_difference,
        monotonic_violations=violations,
        judgement=combine((judge_not_worse_than_current(gap_difference), monotonic)),
    )


def age_group_probability(name: str, fit: Fit, knhanes_x: pd.DataFrame, knhanes_y: pd.Series, seed: int) -> np.ndarray:
    """나이대 검사에 쓸 ④⑤의 국건영 예측 확률.

    ④는 국건영으로 학습하므로 건강 나이 검사와 같은 5겹(HEALTH_AGE_FOLDS, 같은 시드): 조각마다 나머지 + 쌍으로 학습해
    뺀 조각을 예측 (학습한 사람을 채점하지 않게). ⑤는 국건영을 학습에 안 쓰므로 최종 계수로 국건영 전체를 한 번 예측.
    """
    if name == "refit_pairs_only":
        intercept, coefficients = fit(knhanes_x, knhanes_y)
        return server_probability({"intercept": intercept, "coefficients": coefficients}, knhanes_x)
    probability = np.empty(len(knhanes_x))
    folds = StratifiedKFold(n_splits=HEALTH_AGE_FOLDS, shuffle=True, random_state=seed)
    for train_rows, test_rows in folds.split(knhanes_x, knhanes_y):
        intercept, coefficients = fit(knhanes_x.iloc[train_rows], knhanes_y.iloc[train_rows])
        spec = {"intercept": intercept, "coefficients": coefficients}
        probability[test_rows] = server_probability(spec, knhanes_x.iloc[test_rows])
    return probability


# ───── ④⑤ 건강 나이 기록 (판정 없음, 사람이 PR 전에 봄. 12/9, #179 정의) ─────
SCREEN_WEIGHT_CHANGES: Final = (-0.5, -3.0)  # #179 화면 바뀜: 체중 −0.5kg, −3kg
FACTOR_MAX_PERCENTILE: Final = 99.9  # #179 요인 최대 살 (v2 29.7 / 34.8살)

# 요인 화면 한 사람분: (요인 이름, UP/DOWN, 구간 글 "+5~9살") 최대 3개
Screen = tuple[tuple[str, str, str], ...]


def person_item_years(
    model: LogisticModel, x: pd.DataFrame, means_by_sex: Mapping[str, Mapping[str, float]]
) -> list[list[tuple[str, float]]]:
    """사람마다 7문항 가감 나이(반올림 전), 서버 health_age.item_years 그대로."""
    label_by_code = {code: label for label, code in SEX_CODE_BY_LABEL.items()}
    return [
        item_years(model, row, means_by_sex[label_by_code[int(row["sex"])]], unknown_family_of(row))
        for row in x.to_dict("records")
    ]


def factor_screens(
    model: LogisticModel, x: pd.DataFrame, means_by_sex: Mapping[str, Mapping[str, float]]
) -> list[Screen]:
    """사람마다 사용자가 보는 요인 화면: 서버 factors_with_years(0살 빼고 3개) → 이름, 방향, years_text 구간 글."""
    screens: list[Screen] = []
    for items in person_item_years(model, x, means_by_sex):
        factors = factors_with_years(items)
        screens.append(
            tuple((factor["feature"], factor["direction"], years_text(factor["years"]) or "") for factor in factors)
        )
    return screens


def factor_max(model: LogisticModel, x: pd.DataFrame, means_by_sex: Mapping[str, Mapping[str, float]]) -> float:
    """사람마다 가장 큰 |가감 나이|의 99.9% 값 (#179 요인 최대 살)."""
    largest = [max(abs(years) for _, years in items) for items in person_item_years(model, x, means_by_sex)]
    return float(np.percentile(largest, FACTOR_MAX_PERCENTILE))


def screen_change_rate(
    model: LogisticModel,
    x: pd.DataFrame,
    body: pd.DataFrame,
    means_by_sex: Mapping[str, Mapping[str, float]],
    weight_change: float,
) -> float:
    """체중을 weight_change kg 바꿨을 때 요인 화면이 바뀌는 사람 비율 (#179). BMI는 서버 calculate_bmi로 다시 계산."""
    before = factor_screens(model, x, means_by_sex)
    changed = x.copy()
    changed["bmi"] = [
        calculate_bmi(height, weight + weight_change)
        for height, weight in zip(body["height_cm"], body["weight_kg"], strict=True)
    ]
    after = factor_screens(model, changed, means_by_sex)
    return float(np.mean([old != new for old, new in zip(before, after, strict=True)]))


@dataclass(frozen=True)
class HealthAgeRecord:
    """④⑤ 건강 나이 기록만 (판정 없음). current는 지금 모델 값."""

    factor_max: float
    current_factor_max: float
    screen_change: dict[float, float]  # 체중 변화 kg → 화면 바뀜 비율
    current_screen_change: dict[float, float]

    @property
    def factor_max_difference(self) -> float:
        return self.factor_max - self.current_factor_max

    @property
    def screen_change_difference(self) -> dict[float, float]:
        return {kg: self.screen_change[kg] - self.current_screen_change[kg] for kg in self.screen_change}


def record_health_age(
    new_model: LogisticModel,
    current_model: LogisticModel,
    x: pd.DataFrame,
    body: pd.DataFrame,
    means_by_sex: Mapping[str, Mapping[str, float]],
) -> HealthAgeRecord:
    """배포될 ④⑤ 모델과 지금 v2를 국건영 사람들(x, 같은 순서의 키, 몸무게 body)에게 똑같이 계산해 기록.

    나이 계수가 0 이하인 모델은 item_years가 ValueError → check_health_age(is_computable)를 먼저 봄.
    """
    return HealthAgeRecord(
        factor_max=factor_max(new_model, x, means_by_sex),
        current_factor_max=factor_max(current_model, x, means_by_sex),
        screen_change={kg: screen_change_rate(new_model, x, body, means_by_sex, kg) for kg in SCREEN_WEIGHT_CHANGES},
        current_screen_change={
            kg: screen_change_rate(current_model, x, body, means_by_sex, kg) for kg in SCREEN_WEIGHT_CHANGES
        },
    )


# ───── ④⑤ 과적합 기록 (판정 없음, 사람이 판단. 12/10, Riley 2020 BMJ: 만든 뒤에는 내부 검증으로 확인) ─────
OVERFITTING_FOLDS: Final = 5  # v2 EV 2와 같은 5조각


def person_folds(
    pairs: PairData, n_folds: int = OVERFITTING_FOLDS, seed: int = SEED
) -> list[tuple[np.ndarray, np.ndarray]]:
    """사용자 쌍을 사람 단위로 n_folds조각 (StratifiedGroupKFold). 같은 사람의 쌍은 학습과 시험 중 한쪽에만."""
    folds = StratifiedGroupKFold(n_splits=n_folds, shuffle=True, random_state=seed)
    return [
        (np.asarray(train_rows), np.asarray(test_rows))
        for train_rows, test_rows in folds.split(pairs.x, pairs.y, groups=pairs.person)
    ]


def subset_pairs(pairs: PairData, rows: np.ndarray) -> PairData:
    """쌍 중 rows만 (번호는 0부터 다시)."""
    return PairData(
        x=pairs.x.iloc[rows].reset_index(drop=True),
        y=pairs.y.iloc[rows].reset_index(drop=True),
        person=pairs.person.iloc[rows].reset_index(drop=True),
    )


@dataclass(frozen=True)
class OverfittingRecord:
    """④⑤ 과적합 기록 (v2 EV 2의 학습 / CV / 평가와 같은 모양). 학습만 크게 높으면 과적합, 사람이 판단.

    train_auroc: 배포될 모델이 학습에 쓴 사용자 쌍에서 / cv_auroc_*: 사람 단위 교차검증 /
    out_of_bag_auroc: 3단계에서 모은 안 뽑힌 쌍 예측
    """

    train_auroc: float
    cv_auroc_mean: float
    cv_auroc_std: float
    out_of_bag_auroc: float


def record_overfitting(
    name: str,
    knhanes_x: pd.DataFrame,
    knhanes_y: pd.Series,
    pairs: PairData,
    cfg: DiseaseConfig,
    oob: OutOfBag,
    n_folds: int = OVERFITTING_FOLDS,
    seed: int = SEED,
) -> OverfittingRecord:
    """④⑤ 과적합을 AUROC 세 개로 나란히 남김. 안 뽑힌 쌍 AUROC는 3단계에서 쌓은 그 후보 예측의 모든 줄로 잼.

    자동 판정은 하지 않음: 극단적 예측은 check_pair_calibration이 보고, 3단계도 안 뽑힌 사람으로 채점함.
    """
    if not needs_refit_checks(name):
        raise ValueError(f"{name}은 과적합 기록 대상이 아님 (④⑤만)")
    intercept, coefficients = refit_function(name, pairs, cfg)(knhanes_x, knhanes_y)
    spec = {"intercept": intercept, "coefficients": coefficients}
    train_auroc = float(roc_auc_score(pairs.y, server_probability(spec, pairs.x)))

    fold_aurocs = []
    for train_rows, test_rows in person_folds(pairs, n_folds, seed):
        fold_intercept, fold_coefficients = refit_function(name, subset_pairs(pairs, train_rows), cfg)(
            knhanes_x, knhanes_y
        )
        fold_spec = {"intercept": fold_intercept, "coefficients": fold_coefficients}
        test = subset_pairs(pairs, test_rows)
        fold_aurocs.append(float(roc_auc_score(test.y, server_probability(fold_spec, test.x))))

    out_of_bag_auroc = float(roc_auc_score(np.asarray(pairs.y)[oob.pair_ids], oob.predictions[name]))
    return OverfittingRecord(
        train_auroc=train_auroc,
        cv_auroc_mean=float(np.mean(fold_aurocs)),
        cv_auroc_std=float(np.std(fold_aurocs)),
        out_of_bag_auroc=out_of_bag_auroc,
    )


# ───── 한 질환 전체 실행 (미룸 확인 → 고르기 → 모든 쌍으로 다시 만들어 안전 검사 → 결과, 교체일 때만 새 JSON) ─────


def fit_on_all_pairs(
    name: str,
    data: PairData,
    current_spec: Mapping[str, Any],
    cfg: DiseaseConfig,
    knhanes_x: pd.DataFrame,
    knhanes_y: pd.Series,
) -> tuple[float, dict[str, float]] | None:
    """고른 후보를 모든 쌍으로 다시 만든 서버 단위 (절편, 계수). ② 절편을 계산할 수 없거나 ③ 기울기가 0 이하면 None."""
    intercept = float(current_spec["intercept"])
    coefficients = {name_: float(value) for name_, value in current_spec["coefficients"].items()}
    logit = current_logit(current_spec, data.x)
    if name == "intercept":
        shift = fit_intercept_shift(logit, data.y.to_numpy())
        return None if shift is None else recalibrated_coefficients(intercept, coefficients, shift, 1.0)
    if name == "recalibrate":
        fit = fit_recalibration(logit, data.y.to_numpy())
        return None if fit is None else recalibrated_coefficients(intercept, coefficients, *fit)
    return refit_function(name, data, cfg)(knhanes_x, knhanes_y)


def run_update_selection(
    pair_rows: pd.DataFrame,
    cfg: DiseaseConfig,
    current_spec: Mapping[str, Any],
    knhanes_x: pd.DataFrame,
    knhanes_y: pd.Series,
    bias_summary: Mapping[str, Any] | None,
    run_id: str,
    *,
    knhanes_body: pd.DataFrame | None = None,
    bootstrap_rounds: int = BOOTSTRAP_ROUNDS,
    brier_rounds: int = BRIER_ROUNDS,
    check_rounds: int = N_BOOTSTRAP,
    seed: int = SEED,
) -> tuple[RetrainResult, dict[str, Any] | None]:
    """한 질환 재학습 비교 전체. 결과와, 교체일 때만 새 서버 JSON (아니면 None).

    1 행 정리, 사람 수, 빈 회차, 치우침 → 판정 미룸이면 끝 2 후보 고르기(Davis 2019) → "그대로 쓰기"면 끝
    3 고른 후보를 모든 쌍으로 다시 만들어 안전 검사 8개. ②③은 국건영 나이+BMI 비교, 계수 부호, 건강 나이,
    국건영 나이대별 상대 기울기가 지금 모델과 계산상 같아 자동 통과(b > 0), ④⑤만 계산 4 결과 이유(final_result), 교체면 새 JSON.
    치우침 집계의 쌍 있는 사람 수는 정리 전 CSV의 이 질환 사람 수와 비교 (집계는 정리를 모름. 같은 실행에서 만들어 정상이면 늘 같음).
    """
    disease_rows = pair_rows[pair_rows["disease"] == cfg.code]
    raw_persons = int(disease_rows["person"].nunique())
    rows, dropped = drop_invalid_rows(disease_rows)  # 기록은 질환별이라 이 질환 행만 셈
    rows, duplicates = drop_duplicate_pairs(rows)
    data = select_pairs(rows, cfg)
    counts = count_persons(data.person, data.y)
    bias = check_selection_bias(
        bias_summary, cfg, n_paired=raw_persons, model_version=str(current_spec["model_version"])
    )
    # 사람이 MIN_RECORD_PERSONS(30)명 미만이면 다시 뽑지 않고 빈 회차도 세지 않음 → 아래에서 사람 부족으로만 미룸.
    # 0명이면 다시 뽑을 수 없고(빈 배열 에러), 적으면 빈 회차 수가 한 사람의 정답 모양(0과 1이 섞였는지)을 드러냄 (#355 리뷰).
    # 30명 미만이면 위험, 정상 각 100명도 안 되니 판정은 같음
    can_resample = counts.total >= MIN_RECORD_PERSONS
    rounds = person_bootstrap_rounds(data.person, n_rounds=bootstrap_rounds, seed=seed) if can_resample else []
    empty_rounds = count_empty_rounds(data.y, rounds) if rounds else None
    record_counts: dict[str, Any] = {
        "n_pairs": len(data.y),
        "persons": counts,
        "dropped": {**dropped, "duplicate": duplicates},
        "empty_rounds": empty_rounds,
    }
    if len(data.y) > 0:  # 쌍 전부 (보정 검사와 같은 기준). 판정을 미뤄도 남김
        record_counts["actual_rate"] = float(data.y.mean())
        record_counts["current_mean_prediction"] = float(sigmoid(current_logit(current_spec, data.x)).mean())
    reasons = defer_reasons(counts, empty_rounds or 0, bias)
    if reasons:
        return replace(final_result(reasons, None, {}, bias), **record_counts), None

    oob = collect_out_of_bag(data, make_candidates(current_spec, cfg, knhanes_x, knhanes_y), rounds)
    samples = brier_samples(oob, data.y, data.person, n_rounds=brier_rounds, seed=seed)
    record_counts["brier_medians"] = {name: float(np.median(values)) for name, values in samples.items()}
    chosen = choose_update(samples)
    record_counts["discrimination"] = discrimination_record(oob, data.y, chosen)
    if chosen == "keep":
        return replace(final_result((), chosen, {}, bias), **record_counts), None

    fitted = fit_on_all_pairs(chosen, data, current_spec, cfg, knhanes_x, knhanes_y)
    if fitted is None:  # 모든 쌍으로는 계산 불가(② 절편 답 없음, ③ 기울기 0 이하) → 쓸 수 없는 후보라 기준 탈락
        return replace(final_result((), chosen, {Criterion.SLOPE: Judgement.FAIL}, bias), **record_counts), None
    new_intercept, new_coefficients = fitted

    calibration = check_pair_calibration(oob, chosen, data.y, data.person, n_rounds=brier_rounds, seed=seed)
    level = check_level_order(oob, chosen, data.y, data.person, n_rounds=brier_rounds, seed=seed)
    judgements: dict[str, Judgement] = {
        Criterion.SLOPE: Judgement.UNDECIDED if calibration.uncomputable_rounds > 0 else judge_slope(calibration.slope),
        Criterion.MEAN_GAP: judge_mean_gap(calibration.mean_gap),
        Criterion.LEVEL_ORDER: level.judgement,
        Criterion.SELECTION_BIAS: bias.judgement,
    }
    record_counts["check_intervals"] = {
        "slope_low": float(calibration.slope[0]),
        "slope_high": float(calibration.slope[1]),
        "mean_gap_low": float(calibration.mean_gap[0]),
        "mean_gap_high": float(calibration.mean_gap[1]),
        "caution_minus_low_low": float(level.caution_minus_low[0]),
        "caution_minus_low_high": float(level.caution_minus_low[1]),
        "high_minus_caution_low": float(level.high_minus_caution[0]),
        "high_minus_caution_high": float(level.high_minus_caution[1]),
        "empty_level_rounds": float(level.empty_level_rounds),
        "slope_uncomputable_rounds": float(calibration.uncomputable_rounds),
    }
    if needs_refit_checks(chosen):
        judgements[Criterion.COEFFICIENT_SIGN] = check_refit_signs(new_coefficients, cfg).judgement
        judgements[Criterion.KNHANES_VS_AGE_BMI] = check_beats_age_bmi(
            chosen, knhanes_x, knhanes_y, data, cfg, n_bootstrap=check_rounds, seed=seed
        ).judgement
        health = check_health_age(
            chosen, knhanes_x, knhanes_y, data, cfg, current_spec["means_by_sex"], n_bootstrap=check_rounds, seed=seed
        )
        judgements[Criterion.HEALTH_AGE_FACTORS] = health.judgement
        # 지금 모델은 국건영 100%로 학습해 학습 데이터 평가라 지금 모델에 유리 → 교체를 막는 쪽(보수적)
        age_groups = check_age_groups(
            knhanes_y,
            server_probability(dict(current_spec), knhanes_x),
            age_group_probability(chosen, refit_function(chosen, data, cfg), knhanes_x, knhanes_y, seed),
            knhanes_x["age"],
            n_bootstrap=check_rounds,
            seed=seed,
        )
        judgements[Criterion.AGE_GROUP_CALIBRATION] = age_groups.judgement
        record_counts["age_group_calibration"] = age_groups.record()
        overfit = record_overfitting(chosen, knhanes_x, knhanes_y, data, cfg, oob, seed=seed)
        record_counts["overfitting"] = {
            "train_auroc": overfit.train_auroc,
            "cv_auroc_mean": overfit.cv_auroc_mean,
            "cv_auroc_std": overfit.cv_auroc_std,
            "out_of_bag_auroc": overfit.out_of_bag_auroc,
        }
        if health.is_computable and knhanes_body is not None:  # 나이 계수 ≤ 0이면 건강 나이를 계산할 수 없음
            age_record = record_health_age(
                checking_model(new_intercept, new_coefficients, cfg),
                checking_model(float(current_spec["intercept"]), current_spec["coefficients"], cfg),
                knhanes_x,
                knhanes_body,
                current_spec["means_by_sex"],
            )
            record_counts["health_age_record"] = {
                "factor_max": age_record.factor_max,
                "current_factor_max": age_record.current_factor_max,
                **{f"screen_change_{abs(kg)}kg": rate for kg, rate in age_record.screen_change.items()},
                **{f"current_screen_change_{abs(kg)}kg": rate for kg, rate in age_record.current_screen_change.items()},
            }
    else:
        # ②③: 나이대 상대 기울기는 a + b × 로짓이라 모든 나이대가 똑같이 ÷ b → 지금 모델과 계산상 같음 (b > 0)
        for criterion in (
            Criterion.COEFFICIENT_SIGN,
            Criterion.KNHANES_VS_AGE_BMI,
            Criterion.HEALTH_AGE_FACTORS,
            Criterion.AGE_GROUP_CALIBRATION,
        ):
            judgements[criterion] = Judgement.PASS

    result = replace(final_result((), chosen, judgements, bias), **record_counts)
    if result.decision is not Decision.REPLACE:
        return result, None
    new_spec = {"intercept": new_intercept, "coefficients": new_coefficients}
    # 사용자 쌍은 사람마다 최신 쌍 (지금 답에 가장 가까움). export가 행을 섞어서 줄 순서가 아니라 is_latest 칸으로 고름 (#355)
    latest_pair = rows.loc[data.x.index, "is_latest"].to_numpy() == 1
    pairs_x = data.x[latest_pair]
    result = replace(
        result,
        level_changes_pairs=level_changes(
            server_probability(dict(current_spec), pairs_x), server_probability(new_spec, pairs_x)
        ),
        level_changes_knhanes=level_changes(
            server_probability(dict(current_spec), knhanes_x), server_probability(new_spec, knhanes_x)
        ),
    )
    return result, build_updated_json(
        current_spec, intercept=new_intercept, coefficients=new_coefficients, run_id=run_id
    )


# ───── 명령줄 ─────
# 실행 (레포 루트, 원본 위치는 envs/.local.env의 KNHANES_DIR. 쌍 CSV와 치우침 JSON은 둘 다 scripts/export_feedback.py가
# 같은 실행에서 만든 파일):
#   uv run --env-file envs/.local.env --group ml python -m ml.retrain --pairs 쌍.csv --disease diabetes \
#       --selection-bias selection_bias.json --exported-on 2026-12-10 --out-dir 레포밖폴더
# 교체면 새 JSON은 --out-dir에만 저장. 레포 model_files/ 교체는 사람이 결과를 보고 PR (train.py와 같음)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="재학습 비교: 사용자 쌍으로 지금 모델을 그대로 둘지, 어떻게 고칠지 고름"
    )
    parser.add_argument("--pairs", type=Path, required=True, help="쌍 CSV (scripts/export_feedback.py)")
    parser.add_argument("--disease", choices=tuple(DISEASES), required=True)
    parser.add_argument(
        "--selection-bias", type=Path, default=None, help="치우침 집계 JSON (없으면 치우침 판단 불가로 교체 안 됨)"
    )
    parser.add_argument(
        "--exported-on",
        type=date.fromisoformat,
        required=True,
        help="쌍 CSV를 꺼낸 날짜 YYYY-MM-DD (CSV에 날짜 칸이 없어서 직접 입력)",
    )
    parser.add_argument(
        "--out-dir", type=Path, default=None, help="교체일 때 새 서버 JSON을 저장할 폴더 (레포 밖 권장)"
    )
    return parser.parse_args(argv)


def run_from_files(
    pairs_path: Path,
    *,
    cfg: DiseaseConfig,
    current_spec: Mapping[str, Any],
    knhanes_x: pd.DataFrame,
    knhanes_y: pd.Series,
    bias_path: Path | None,
    exported_on: date,
    run_id: str,
    knhanes_body: pd.DataFrame | None = None,
    bootstrap_rounds: int = BOOTSTRAP_ROUNDS,
    brier_rounds: int = BRIER_ROUNDS,
    check_rounds: int = N_BOOTSTRAP,
    seed: int = SEED,
) -> tuple[RetrainResult, dict[str, Any], dict[str, Any] | None]:
    """파일로 한 질환 재학습 비교. (결과, MLflow 기록 모양, 교체일 때 새 서버 JSON 또는 None).

    쌍 CSV 내용은 이 안에서만 쓰고 기록에는 파일 지문(sha256)과 집계만 남김.
    파일은 한 번만 읽고, 그 바이트로 해시와 읽기를 같이 함 (다시 열면 그사이 덮어쓴 다른 파일의 지문이 남을 수 있음).
    새 JSON 저장은 여기서 하지 않음 → MLflow 기록이 끝난 뒤 record_then_save가 저장.
    """
    pairs_bytes = pairs_path.read_bytes()
    result, new_json = run_update_selection(
        pd.read_csv(io.BytesIO(pairs_bytes)),
        cfg,
        current_spec,
        knhanes_x,
        knhanes_y,
        read_selection_bias(bias_path),
        run_id,
        knhanes_body=knhanes_body,
        bootstrap_rounds=bootstrap_rounds,
        brier_rounds=brier_rounds,
        check_rounds=check_rounds,
        seed=seed,
    )
    record = mlflow_record(
        result,
        disease=cfg.code,
        pairs_sha256=hashlib.sha256(pairs_bytes).hexdigest(),
        exported_on=exported_on.isoformat(),
        settings={
            "seed": seed,
            "bootstrap_rounds": bootstrap_rounds,
            "brier_rounds": brier_rounds,
            "check_rounds": check_rounds,
        },
    )
    return result, record, new_json


def record_then_save(
    record: Mapping[str, Any],
    new_json: Mapping[str, Any] | None,
    cfg: DiseaseConfig,
    out_dir: Path | None,
    log_record: Callable[[Mapping[str, Any]], None],
) -> Path | None:
    """MLflow 기록(log_record)을 먼저 하고, 끝난 뒤에만 새 JSON을 out_dir에 저장. 저장한 경로 또는 None.

    기록이 실패하면 예외가 그대로 올라가고 파일은 안 남음 (기록 없는 모델은 배포하지 않음, AGENTS.md).
    """
    log_record(record)
    if new_json is None or out_dir is None:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    saved = out_dir / cfg.file_name
    write_text_atomically(saved, json.dumps(new_json, ensure_ascii=False, indent=2))
    return saved


def log_to_mlflow(record: Mapping[str, Any]) -> None:
    """지금 열린 MLflow 실행에 기록 모양을 그대로 남김.

    synchronous=True: MLFLOW_ENABLE_ASYNC_LOGGING이 켜져 있어도 기록이 끝난 뒤 돌아오고 실패하면 예외가 올라옴
    → record_then_save가 기록 실패 뒤에 JSON을 저장하지 않음 (#355 리뷰). log_dict는 원래 동기
    """
    mlflow.log_params(record["params"], synchronous=True)
    mlflow.log_metrics(record["metrics"], synchronous=True)
    mlflow.set_tags(record["tags"], synchronous=True)
    mlflow.log_dict(record["summary"], "retrain_summary.json")


def body_from_target(target: pd.DataFrame) -> pd.DataFrame:
    """국건영 대상 표(train.select_target 결과)에서 키, 몸무게를 x와 같은 순서로 (건강 나이 화면 바뀜에서 BMI 다시 계산)."""
    return target[["HE_ht", "HE_wt"]].rename(columns={"HE_ht": "height_cm", "HE_wt": "weight_kg"})


def summary_text(result: RetrainResult, cfg: DiseaseConfig) -> str:
    """터미널에 보일 집계 요약 한 줄 (행 내용 없음). 사람이 MIN_RECORD_PERSONS명 미만이면 실제 사람 수만."""
    persons = result.persons
    if persons is None:
        people = "사람 수 없음"
    elif has_enough_to_record(result):
        people = f"위험 {persons.positive} / 정상 {persons.negative} / 섞인 {persons.mixed}명"
    else:
        people = f"사람 {persons.total}명 (30명 미만이라 세부 숫자는 안 보임)"
    reasons = ",".join(str(reason) for reason in result.defer_reasons) or "-"
    pairs = f"쌍 {result.n_pairs}개, " if persons is None or has_enough_to_record(result) else ""
    return (
        f"{cfg.code}: 판정 {result.decision} | 고른 후보 {result.chosen or '-'} | 미룸 이유 {reasons} | {pairs}{people}"
    )


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    if "KNHANES_DIR" not in os.environ:
        raise SystemExit("KNHANES_DIR가 없음: envs/.local.env에 넣고 --env-file로 실행")
    cfg = DISEASES[args.disease]
    knhanes_dir = Path(os.environ["KNHANES_DIR"])
    # 국건영 자료 버전: train.py와 같은 연도별 원자료 sha256과 행 수 (같은 쌍 CSV라도 국건영이 바뀌면 결과가 달라짐, #355 리뷰)
    data_tags = {f"data_sha256_{year}": file_sha256(raw_path(knhanes_dir, year)) for year in YEARS}
    raw = load_raw(knhanes_dir)
    data_tags["data_rows_raw"] = str(len(raw))
    target = select_target(raw, args.disease)
    knhanes_x, knhanes_y = build_xy(target)
    current_spec = read_model_file(Disease(cfg.code))
    setup_mlflow()
    with mlflow.start_run(run_name=f"retrain:{cfg.code}") as run:
        result, record, new_json = run_from_files(
            args.pairs,
            cfg=cfg,
            current_spec=current_spec,
            knhanes_x=knhanes_x,
            knhanes_y=knhanes_y,
            bias_path=args.selection_bias,
            exported_on=args.exported_on,
            run_id=run.info.run_id,
            knhanes_body=body_from_target(target),
        )
        record["tags"].update(data_tags)
        saved = record_then_save(record, new_json, cfg, args.out_dir, log_to_mlflow)
    print(summary_text(result, cfg))
    if saved is not None:
        print(f"새 모델 JSON: {saved} (레포 model_files 교체는 결과를 보고 PR)")


if __name__ == "__main__":
    main()
