"""재학습 비교: 새 모델로 바꿀지 판정 (REQ-NFR-018, docs/feedback-loop.md ④).

판정 규칙만 둠 (데이터 없이 테스트). 계산은 ml/retrain.py (업데이트 고르기, Davis 2019)가 하고 이 규칙을 불러 씀.
- 구간 판정: 95% 신뢰구간이 기준 안에 다 들어오면 통과, 기준 밖에 다 있으면 탈락, 걸치면 판단 불가
- 하나라도 탈락이면 유지, 탈락 없이 판단 불가가 있어도 유지 (확실하지 않으면 지금 모델 유지, #240)
- 구간 끝에 nan이 있거나 위아래가 뒤집혔으면 판단 불가 (부트스트랩이 한쪽 클래스만 뽑는 등 계산이 안 된 경우)
- 최종 판정은 기준 8개(REQUIRED_CRITERIA)가 모두 통과여야 교체. 빠진 기준은 통과로 보지 않음 (판단 불가)
- 12/14 더함: 국건영 나이대별 상대 기울기 (나이대 쏠림이 지금 모델보다 확실히 나빠지면 탈락, judge_age_groups)
- 12/8 바뀜: 후보끼리는 Brier로 이미 비교해 고르므로 AUROC 유의 상승, 지금 모델보다 안 나빠짐은 뺌.
  국건영 보정 v2 수준은 치우침 검사(쌍 있는 사람 vs 전체 사용자 SMD)로 바꿈. 단계 순서는 구간 방식(retrain.py)
- 기준값: 보정 기울기 0.8–1.2, 평균 예측 − 실제 ±3%p, 위험·정상 각 100명 미만이면 판정 안 함 (사람 수)
"""

from collections.abc import Iterable, Mapping
from enum import StrEnum
from typing import Final

import numpy as np

SLOPE_RANGE: Final = (0.8, 1.2)  # 보정 기울기
MEAN_GAP_LIMIT: Final = 0.03  # 평균 예측 − 실제 위험 비율 ±3%p
MIN_PERSONS_EACH: Final = 100  # 위험, 정상 각각 사람 수가 이보다 적으면 판정 안 함 (12/8, 쌍 수가 아니라 사람 수)

Interval = tuple[float, float]  # 95% 신뢰구간 (아래 끝, 위 끝)


class Judgement(StrEnum):
    PASS = "pass"  # 통과
    FAIL = "fail"  # 탈락
    UNDECIDED = "undecided"  # 판단 불가 (구간이 넓거나 쌍이 적음)


class Criterion(StrEnum):
    """교체 기준 전체 (고른 후보의 안전 검사). 하나라도 빠지면 교체하지 않음."""

    # 사용자 쌍 (쌓은 예측, 사람 단위 다시 뽑기)
    SLOPE = "slope"  # 보정 기울기
    MEAN_GAP = "mean_gap"  # 평균 예측 − 실제
    LEVEL_ORDER = "level_order"  # 단계 순서 (단계 간 실제 위험 비율 차이 구간)
    # 국건영 평가 세트
    KNHANES_VS_AGE_BMI = "knhanes_vs_age_bmi"  # 나이+BMI 모델보다 여전히 유의하게 나음
    AGE_GROUP_CALIBRATION = "age_group_calibration"  # 나이대별 상대 기울기가 지금 모델보다 확실히 나빠지지 않음 (12/14)
    # 계수
    COEFFICIENT_SIGN = "coefficient_sign"  # 진료지침과 방향이 맞음 (부호 위반 0)
    HEALTH_AGE_FACTORS = "health_age_factors"  # 건강 나이 검사 (정확도 지금 모델보다 안 나빠짐, 단조 위반 0)
    # 쌍에 들어간 사람
    SELECTION_BIAS = "selection_bias"  # 쌍 있는 사람이 전체 사용자와 입력이 다르지 않음 (모든 |SMD| < 0.1)


REQUIRED_CRITERIA: Final = frozenset(Criterion)


class Decision(StrEnum):
    REPLACE = "replace"  # 고친 후보가 기준 모두 통과 → 새 model_version
    KEEP_CURRENT_BEST = "keep_current_best"  # 고르기에서 "그대로 쓰기"가 가장 좋음 → 지금 모델 유지
    KEEP = "keep"  # 기준 하나라도 탈락 → 지금 모델 유지
    KEEP_UNDECIDED = "keep_undecided"  # 탈락은 없지만 판단 불가가 있음 → 지금 모델 유지
    NOT_JUDGED = "not_judged"  # 판정 미룸 (이유는 DeferReason) → 판정하지 않고 유지


class DeferReason(StrEnum):
    """판정 미룸 이유. 데이터가 더 쌓이거나 쌍이 전체를 대표하면 다시 판정할 수 있는 경우."""

    TOO_FEW_PERSONS = "too_few_persons"  # 위험, 정상 중 하나라도 100명 미만
    EMPTY_ROUNDS = "empty_rounds"  # 안 뽑힌 쪽에 위험이나 정상이 0인 회차가 1번 이상
    SELECTION_BIAS = "selection_bias"  # 쌍 있는 사람이 전체 사용자와 입력이 다름 (|SMD| 0.1 이상)


def is_valid_interval(interval: Interval) -> bool:
    """양 끝이 모두 유한한 수이고 아래 끝 ≤ 위 끝인가. 아니면 판정하지 않음 (판단 불가)."""
    low, high = interval
    return bool(np.isfinite(low) and np.isfinite(high) and low <= high)


def judge_inside(interval: Interval, low_ok: float, high_ok: float) -> Judgement:
    """구간이 [low_ok, high_ok] 안에 다 있으면 통과, 밖에 다 있으면 탈락, 걸치면 판단 불가 (잘못된 구간도 판단 불가)."""
    if not is_valid_interval(interval):
        return Judgement.UNDECIDED
    low, high = interval
    if low >= low_ok and high <= high_ok:
        return Judgement.PASS
    if high < low_ok or low > high_ok:
        return Judgement.FAIL
    return Judgement.UNDECIDED


def combine(judgements: Iterable[Judgement]) -> Judgement:
    """모두 통과 → 통과, 하나라도 탈락 → 탈락, 그 외 → 판단 불가. 판정이 하나도 없으면 판단 불가."""
    values = list(judgements)
    if not values:
        return Judgement.UNDECIDED
    if all(value == Judgement.PASS for value in values):
        return Judgement.PASS
    if Judgement.FAIL in values:
        return Judgement.FAIL
    return Judgement.UNDECIDED


def judge_auroc_gain(difference: Interval) -> Judgement:
    """(새 − 지금) AUROC 차이 구간의 아래 끝 > 0이면 통과, 위 끝 ≤ 0이면 탈락, 0에 걸치면 판단 불가. 잘못된 구간도 판단 불가."""
    if not is_valid_interval(difference):
        return Judgement.UNDECIDED
    if difference[0] > 0:
        return Judgement.PASS
    if difference[1] <= 0:
        return Judgement.FAIL
    return Judgement.UNDECIDED


def judge_slope(slope: Interval) -> Judgement:
    """새 모델 보정 기울기 구간이 0.8–1.2 안."""
    return judge_inside(slope, *SLOPE_RANGE)


def judge_mean_gap(mean_gap: Interval) -> Judgement:
    """새 모델 평균 예측 확률 − 실제 위험 비율 구간이 ±3%p 안."""
    return judge_inside(mean_gap, -MEAN_GAP_LIMIT, MEAN_GAP_LIMIT)


def judge_age_groups(
    current: Mapping[int, Interval], candidate: Mapping[int, Interval], *, uncomputable_rounds: int
) -> Judgement:
    """국건영 나이대별 상대 기울기(나이대 기울기 ÷ 그 모델 전체 기울기) 구간으로 후보가 확실히 나빠졌는지 (12/14).

    "확실한 문제" = 구간이 통째로 0.8–1.2 밖 (judge_inside 탈락, 보정 기울기 기준 SLOPE_RANGE를 상대값에 씀).
    지금 모델은 아닌데 후보만 확실한 문제인 나이대가 있으면 탈락 (계산 불가 회차가 있어도 탈락이 이김).
    지금 모델도 문제인 나이대는 "더 나빠지진 않음"으로 봄. 탈락이 아니고 계산 불가 회차나 잘못된 구간이 있으면 판단 불가.
    """
    if set(current) != set(candidate):
        raise ValueError(f"나이대가 다름: {sorted(current)} vs {sorted(candidate)}")
    worse = any(
        judge_slope(candidate[decade]) == Judgement.FAIL and judge_slope(current[decade]) != Judgement.FAIL
        for decade in candidate
    )
    if worse:
        return Judgement.FAIL
    every = [*current.values(), *candidate.values()]
    if uncomputable_rounds > 0 or not all(is_valid_interval(interval) for interval in every):
        return Judgement.UNDECIDED
    return Judgement.PASS


def decide(judgements: Mapping[str, Judgement], enough_pairs: bool) -> Decision:
    """기준별 판정 → 최종. 사람이 부족하면 판정하지 않음, 기준 8개가 모두 통과일 때만 교체.

    빠진 기준은 판단 불가로 셈 (통과로 보지 않음). 모르는 기준 이름은 오타일 수 있어서 바로 에러.
    """
    unknown = set(judgements) - REQUIRED_CRITERIA
    if unknown:
        raise ValueError(f"모르는 기준: {sorted(unknown)}")
    if not enough_pairs:
        return Decision.NOT_JUDGED
    overall = combine(judgements.get(criterion, Judgement.UNDECIDED) for criterion in sorted(REQUIRED_CRITERIA))
    if overall == Judgement.PASS:
        return Decision.REPLACE
    if overall == Judgement.FAIL:
        return Decision.KEEP
    return Decision.KEEP_UNDECIDED
