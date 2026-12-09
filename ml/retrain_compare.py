"""재학습 비교: 새 모델로 바꿀지 판정 (REQ-NFR-018, docs/feedback-loop.md ④).

이 파일은 판정 규칙만 먼저 둠 (데이터 없이 테스트). 사용자 쌍 사람 단위 부트스트랩, 국건영 평가 세트 비교,
MLflow 기록은 다음 단계에서 이 규칙을 불러 씀.
- 구간 판정: 95% 신뢰구간이 기준 안에 다 들어오면 통과, 기준 밖에 다 있으면 탈락, 걸치면 판단 불가
- 하나라도 탈락이면 유지, 탈락 없이 판단 불가가 있어도 유지 (확실하지 않으면 지금 모델 유지, #240)
- 구간 끝에 nan이 있거나 위아래가 뒤집혔으면 판단 불가 (부트스트랩이 한쪽 클래스만 뽑는 등 계산이 안 된 경우)
- 최종 판정은 ④의 기준 9개(REQUIRED_CRITERIA)가 모두 있어야 교체. 빠진 기준은 통과로 보지 않음 (판단 불가)
- 기준값은 ④ 그대로: 보정 기울기 0.8–1.2, 평균 예측 − 실제 ±3%p, 지금 모델 대비 나빠진 정도 기울기 0.05·평균 오차 1%p,
  위험·정상 각 100쌍 미만이면 판정 안 함
- 단계별 최소 20쌍은 ④ "단계마다 쌍이 적으면 판단 불가"를 위해 정한 값
"""

from collections.abc import Iterable, Mapping
from enum import StrEnum
from typing import Final

import numpy as np

from ml.evaluate import to_level, to_score

SLOPE_RANGE: Final = (0.8, 1.2)  # ① 보정 기울기
MEAN_GAP_LIMIT: Final = 0.03  # ② 평균 예측 − 실제 위험 비율 ±3%p
SLOPE_WORSE_MARGIN: Final = 0.05  # ③ |기울기 − 1|이 지금 모델보다 나빠져도 되는 폭
MEAN_GAP_WORSE_MARGIN: Final = 0.01  # ③ |평균 예측 − 실제|가 나빠져도 되는 폭 (1%p)
MIN_PERSONS_EACH: Final = 100  # 위험, 정상 각각 사람 수가 이보다 적으면 판정 안 함 (12/8, 쌍 수가 아니라 사람 수)
MIN_PAIRS_PER_LEVEL: Final = 20  # ④ 단계마다 이보다 적으면 판단 불가

Interval = tuple[float, float]  # 95% 신뢰구간 (아래 끝, 위 끝)


class Judgement(StrEnum):
    PASS = "pass"  # 통과
    FAIL = "fail"  # 탈락
    UNDECIDED = "undecided"  # 판단 불가 (구간이 넓거나 쌍이 적음)


class Criterion(StrEnum):
    """④ 교체 기준 전체. 하나라도 빠지면 교체하지 않음."""

    # 사용자 쌍 (사람 단위 부트스트랩)
    AUROC_GAIN = "auroc_gain"  # 새 모델 AUROC가 유의하게 높음
    SLOPE = "slope"  # ① 보정 기울기
    MEAN_GAP = "mean_gap"  # ② 평균 예측 − 실제
    NOT_WORSE = "not_worse"  # ③ 지금 모델보다 안 나빠짐
    LEVEL_ORDER = "level_order"  # ④ 단계 순서
    # 국건영 평가 세트
    KNHANES_VS_AGE_BMI = "knhanes_vs_age_bmi"  # 나이+BMI 모델보다 여전히 유의하게 나음
    KNHANES_CALIBRATION = "knhanes_calibration"  # 보정 기울기·보정 곡선 v2 수준
    # 계수
    COEFFICIENT_SIGN = "coefficient_sign"  # 진료지침과 방향이 맞음 (부호 위반 0)
    HEALTH_AGE_FACTORS = "health_age_factors"  # 건강 나이·요인 계산 v2 수준


REQUIRED_CRITERIA: Final = frozenset(Criterion)


class Decision(StrEnum):
    REPLACE = "replace"  # 모두 통과 → 새 model_version
    KEEP = "keep"  # 하나라도 탈락 → 지금 모델 유지
    KEEP_UNDECIDED = "keep_undecided"  # 탈락은 없지만 판단 불가가 있음 → 지금 모델 유지
    NOT_JUDGED = "not_judged"  # 위험·정상 각 100쌍 미만 → 판정하지 않고 유지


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


def judge_upper(interval: Interval, margin: float) -> Judgement:
    """비열등: 위 끝이 margin 이하면 통과, 아래 끝부터 margin을 넘으면 탈락, 걸치면 판단 불가 (잘못된 구간도 판단 불가)."""
    if not is_valid_interval(interval):
        return Judgement.UNDECIDED
    low, high = interval
    if high <= margin:
        return Judgement.PASS
    if low > margin:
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
    """① 새 모델 보정 기울기 구간이 0.8–1.2 안."""
    return judge_inside(slope, *SLOPE_RANGE)


def judge_mean_gap(mean_gap: Interval) -> Judgement:
    """② 새 모델 평균 예측 확률 − 실제 위험 비율 구간이 ±3%p 안."""
    return judge_inside(mean_gap, -MEAN_GAP_LIMIT, MEAN_GAP_LIMIT)


def judge_not_worse(slope_worse: Interval, mean_gap_worse: Interval) -> Judgement:
    """③ 지금 모델 대비 나빠진 정도: |기울기 − 1| 차이 위 끝 ≤ 0.05, |평균 예측 − 실제| 차이 위 끝 ≤ 1%p."""
    return combine((judge_upper(slope_worse, SLOPE_WORSE_MARGIN), judge_upper(mean_gap_worse, MEAN_GAP_WORSE_MARGIN)))


def judge_level_order(y: np.ndarray, probability: np.ndarray) -> Judgement:
    """④ 위험 단계(서버와 같은 30/60)별 실제 위험 비율이 낮음 < 주의 < 높음. 단계마다 20쌍 미만이면 판단 불가.

    예측 확률에 nan·무한대가 있으면 단계를 정할 수 없어 판단 불가.
    """
    if not np.all(np.isfinite(probability)):
        return Judgement.UNDECIDED
    level = to_level(to_score(probability))
    rates = []
    for code in (0, 1, 2):
        in_level = level == code
        if in_level.sum() < MIN_PAIRS_PER_LEVEL:
            return Judgement.UNDECIDED
        rates.append(float(y[in_level].mean()))
    return Judgement.PASS if rates[0] < rates[1] < rates[2] else Judgement.FAIL


def has_enough_pairs(y: np.ndarray) -> bool:
    """위험(1)·정상(0) 쌍이 각각 100개 이상인가 (0·1이 아닌 값은 어느 쪽에도 세지 않음)."""
    positives = int(np.sum(y == 1))
    negatives = int(np.sum(y == 0))
    return positives >= MIN_PERSONS_EACH and negatives >= MIN_PERSONS_EACH


def decide(judgements: Mapping[str, Judgement], enough_pairs: bool) -> Decision:
    """기준별 판정 → 최종. 쌍이 부족하면 판정하지 않음, ④ 기준 9개가 모두 통과일 때만 교체.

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
