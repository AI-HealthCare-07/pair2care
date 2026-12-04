"""ml/retrain_compare.py: 재학습 교체 판정 규칙 (docs/feedback-loop.md ④, 가상 값만).

CI test 작업은 app 그룹만 설치해서 sklearn이 없음 → 없으면 건너뜀. 로컬은 --group ml로 실행.
"""

import pytest

pytest.importorskip("numpy")
pytest.importorskip("sklearn")

import numpy as np  # noqa: E402

from ml.retrain_compare import (  # noqa: E402
    REQUIRED_CRITERIA,
    Criterion,
    Decision,
    Judgement,
    combine,
    decide,
    has_enough_pairs,
    judge_auroc_gain,
    judge_inside,
    judge_level_order,
    judge_mean_gap,
    judge_not_worse,
    judge_slope,
    judge_upper,
)

PASS, FAIL, UNDECIDED = Judgement.PASS, Judgement.FAIL, Judgement.UNDECIDED


def test_judge_inside() -> None:
    assert judge_inside((0.9, 1.1), 0.8, 1.2) == PASS
    assert judge_inside((0.8, 1.2), 0.8, 1.2) == PASS  # 경계는 안으로
    assert judge_inside((1.25, 1.4), 0.8, 1.2) == FAIL  # 통째로 밖
    assert judge_inside((0.5, 0.7), 0.8, 1.2) == FAIL
    assert judge_inside((0.9, 1.3), 0.8, 1.2) == UNDECIDED  # 걸침
    assert judge_inside((np.nan, np.nan), 0.8, 1.2) == UNDECIDED
    assert judge_inside((np.nan, 1.1), 0.8, 1.2) == UNDECIDED  # 한쪽만 nan이어도 통과로 보지 않음
    assert judge_inside((0.9, np.nan), 0.8, 1.2) == UNDECIDED
    assert judge_inside((1.1, 0.9), 0.8, 1.2) == UNDECIDED  # 위아래가 뒤집힌 구간


def test_judge_upper() -> None:
    assert judge_upper((-0.02, 0.05), 0.05) == PASS
    assert judge_upper((0.06, 0.1), 0.05) == FAIL
    assert judge_upper((0.0, 0.08), 0.05) == UNDECIDED
    assert judge_upper((np.nan, np.nan), 0.05) == UNDECIDED
    assert judge_upper((np.nan, 0.03), 0.05) == UNDECIDED
    assert judge_upper((0.06, np.nan), 0.05) == UNDECIDED
    assert judge_upper((0.04, 0.02), 0.05) == UNDECIDED


def test_combine() -> None:
    assert combine([PASS, PASS]) == PASS
    assert combine([PASS, UNDECIDED, FAIL]) == FAIL  # 탈락이 판단 불가보다 먼저
    assert combine([PASS, UNDECIDED]) == UNDECIDED
    assert combine([]) == UNDECIDED  # 판정이 없으면 통과가 아님


def test_judge_auroc_gain_needs_lower_end_above_zero() -> None:
    assert judge_auroc_gain((0.001, 0.03)) == PASS
    assert judge_auroc_gain((0.0, 0.03)) == UNDECIDED  # 위 끝이 0보다 커서 탈락도 아님
    assert judge_auroc_gain((-0.02, 0.03)) == UNDECIDED  # 0에 걸침
    assert judge_auroc_gain((-0.03, 0.0)) == FAIL  # 위 끝 0도 탈락
    assert judge_auroc_gain((-0.05, -0.01)) == FAIL
    assert judge_auroc_gain((np.nan, np.nan)) == UNDECIDED
    assert judge_auroc_gain((0.01, np.nan)) == UNDECIDED  # 아래 끝만 보고 통과시키지 않음
    assert judge_auroc_gain((0.03, 0.01)) == UNDECIDED


def test_calibration_thresholds_follow_feedback_loop() -> None:
    assert judge_slope((0.85, 1.18)) == PASS
    assert judge_slope((0.93, 1.22)) == UNDECIDED  # 400 + 400에서도 위 끝이 1.2를 넘을 수 있음
    assert judge_mean_gap((-0.02, 0.029)) == PASS
    assert judge_mean_gap((-0.02, 0.04)) == UNDECIDED
    assert judge_mean_gap((0.031, 0.06)) == FAIL
    assert judge_not_worse((-0.01, 0.04), (-0.005, 0.009)) == PASS
    assert judge_not_worse((-0.01, 0.04), (0.011, 0.02)) == FAIL  # 평균 오차가 1%p 넘게 확실히 나빠짐
    assert judge_not_worse((-0.01, 0.06), (-0.005, 0.009)) == UNDECIDED


def level_data(rates: tuple[float, float, float], n_each: int = 40) -> tuple[np.ndarray, np.ndarray]:
    """낮음(점수 10)·주의(45)·높음(80) 단계에 n_each쌍씩, 단계별 실제 위험 비율이 rates인 가상 쌍."""
    y, probability = [], []
    for rate, p in zip(rates, (0.10, 0.45, 0.80), strict=True):
        positives = round(rate * n_each)
        y += [1] * positives + [0] * (n_each - positives)
        probability += [p] * n_each
    return np.array(y), np.array(probability)


def test_judge_level_order() -> None:
    assert judge_level_order(*level_data((0.15, 0.45, 0.70))) == PASS
    assert judge_level_order(*level_data((0.15, 0.50, 0.45))) == FAIL  # 주의 > 높음
    assert judge_level_order(*level_data((0.20, 0.20, 0.70))) == FAIL  # 같으면 순서가 아님
    assert judge_level_order(*level_data((0.15, 0.45, 0.70), n_each=19)) == UNDECIDED  # 단계마다 20쌍 미만
    y, probability = level_data((0.15, 0.45, 0.70))
    probability[0] = np.nan
    assert judge_level_order(y, probability) == UNDECIDED  # 예측 확률에 nan


def test_has_enough_pairs_needs_100_each() -> None:
    assert has_enough_pairs(np.array([1] * 100 + [0] * 100))
    assert not has_enough_pairs(np.array([1] * 99 + [0] * 500))
    assert not has_enough_pairs(np.array([1] * 500 + [0] * 99))
    assert not has_enough_pairs(np.array([1] * 100 + [0] * 99 + [2]))  # 0·1이 아닌 값은 정상으로 세지 않음


ALL_PASS = dict.fromkeys(Criterion, PASS)


def test_required_criteria_cover_feedback_loop() -> None:
    assert len(REQUIRED_CRITERIA) == 9  # ④ 사용자 쌍 5 + 국건영 2 + 계수 2


def test_decide() -> None:
    assert decide(ALL_PASS, enough_pairs=True) == Decision.REPLACE
    assert decide({**ALL_PASS, Criterion.COEFFICIENT_SIGN: FAIL}, enough_pairs=True) == Decision.KEEP
    assert decide({**ALL_PASS, Criterion.SLOPE: UNDECIDED}, enough_pairs=True) == Decision.KEEP_UNDECIDED
    assert (
        decide({**ALL_PASS, Criterion.SLOPE: UNDECIDED, Criterion.AUROC_GAIN: FAIL}, enough_pairs=True) == Decision.KEEP
    )
    assert decide(ALL_PASS, enough_pairs=False) == Decision.NOT_JUDGED  # 다 통과여도 쌍이 부족하면 판정 안 함


def test_decide_missing_criteria_never_replace() -> None:
    assert decide({}, enough_pairs=True) == Decision.KEEP_UNDECIDED  # 빈 판정은 교체가 아님
    user_pairs_only = {
        criterion: PASS
        for criterion in (
            Criterion.AUROC_GAIN,
            Criterion.SLOPE,
            Criterion.MEAN_GAP,
            Criterion.NOT_WORSE,
            Criterion.LEVEL_ORDER,
        )
    }
    assert decide(user_pairs_only, enough_pairs=True) == Decision.KEEP_UNDECIDED  # 국건영·계수 확인 전엔 교체 안 함
    assert decide({Criterion.SLOPE: FAIL}, enough_pairs=True) == Decision.KEEP  # 빠진 게 있어도 탈락이 먼저


def test_decide_rejects_unknown_criterion() -> None:
    with pytest.raises(ValueError, match="모르는 기준"):
        decide({**ALL_PASS, "sign": PASS}, enough_pairs=True)  # 오타 이름을 조용히 넘기지 않음
