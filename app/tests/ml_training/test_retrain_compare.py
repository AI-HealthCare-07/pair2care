"""ml/retrain_compare.py: 재학습 교체 판정 규칙 (docs/feedback-loop.md ④, 가상 값만).

CI test 작업은 app 그룹만 설치해서 sklearn이 없음 → 없으면 건너뜀. 로컬은 --group ml로 실행.
"""

import pytest

pytest.importorskip("numpy")
pytest.importorskip("sklearn")

import numpy as np  # noqa: E402

from ml import retrain_compare  # noqa: E402
from ml.retrain_compare import (  # noqa: E402
    REQUIRED_CRITERIA,
    Criterion,
    Decision,
    Judgement,
    combine,
    decide,
    judge_age_groups,
    judge_auroc_gain,
    judge_inside,
    judge_mean_gap,
    judge_slope,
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


ALL_PASS = dict.fromkeys(Criterion, PASS)


def test_required_criteria_follow_update_selection() -> None:
    # 12/8 업데이트 고르기로 바꾼 기준: 사용자 쌍 3 + 국건영 1 + 계수 2 + 치우침 1. 고르기(Brier)가 이미 비교를 하므로
    # AUROC 유의 상승, 지금 모델보다 안 나빠짐은 뺌. 국건영 보정 v2 수준은 치우침 검사로 바꿈 (Van Calster 2019, Austin 2009)
    # 12/14 국건영 나이대별 상대 기울기 추가 (나이대 쏠림)
    assert REQUIRED_CRITERIA == {
        Criterion.SLOPE,
        Criterion.MEAN_GAP,
        Criterion.LEVEL_ORDER,
        Criterion.KNHANES_VS_AGE_BMI,
        Criterion.AGE_GROUP_CALIBRATION,
        Criterion.COEFFICIENT_SIGN,
        Criterion.HEALTH_AGE_FACTORS,
        Criterion.SELECTION_BIAS,
    }


def test_age_groups_fail_only_when_candidate_alone_has_a_definite_problem() -> None:
    # "확실한 문제" = 상대 기울기 구간이 통째로 0.8 아래 또는 1.2 위 (보정 기울기 기준과 같은 구간)
    fine, too_wide, too_flat = (0.9, 1.1), (1.25, 1.5), (0.4, 0.75)
    assert judge_age_groups({30: fine, 60: fine}, {30: too_wide, 60: fine}, uncomputable_rounds=0) == FAIL
    assert (
        judge_age_groups({60: too_flat}, {60: too_flat}, uncomputable_rounds=0) == PASS
    )  # 지금도 문제 → 더 나빠지진 않음
    assert judge_age_groups({60: too_flat}, {60: fine}, uncomputable_rounds=0) == PASS  # 후보가 고침
    assert judge_age_groups({30: fine}, {30: (0.9, 1.3)}, uncomputable_rounds=0) == PASS  # 걸침은 확실한 문제 아님


def test_age_groups_undecided_when_rounds_are_uncomputable_but_fail_wins() -> None:
    fine = (0.9, 1.1)
    assert judge_age_groups({30: fine}, {30: fine}, uncomputable_rounds=3) == UNDECIDED
    assert judge_age_groups({30: fine, 40: fine}, {30: (1.3, 1.6), 40: fine}, uncomputable_rounds=3) == FAIL
    assert judge_age_groups({30: fine}, {30: (np.nan, 1.1)}, uncomputable_rounds=0) == UNDECIDED  # 잘못된 구간


def test_age_groups_need_the_same_decades() -> None:
    with pytest.raises(ValueError):
        judge_age_groups({30: (0.9, 1.1)}, {40: (0.9, 1.1)}, uncomputable_rounds=0)


def test_old_rules_are_removed() -> None:
    # 옛 기준과 규칙이 남아 있으면 새 절차 결과를 옛 기준으로 다시 막음. 단계 순서는 구간 방식(retrain.check_level_order),
    # 최소 인원은 사람 수(retrain.has_enough_persons)로 바뀜. 단계마다 20쌍은 근거 없는 숫자라 폐지 (12/8)
    for name in ("AUROC_GAIN", "NOT_WORSE", "KNHANES_CALIBRATION"):
        assert name not in Criterion.__members__
    for name in (
        "MIN_PAIRS_PER_LEVEL",
        "judge_level_order",
        "has_enough_pairs",
        "judge_not_worse",
        "judge_upper",
        "SLOPE_WORSE_MARGIN",
        "MEAN_GAP_WORSE_MARGIN",
    ):
        assert not hasattr(retrain_compare, name)


def test_decide() -> None:
    assert decide(ALL_PASS, enough_pairs=True) == Decision.REPLACE
    assert decide({**ALL_PASS, Criterion.COEFFICIENT_SIGN: FAIL}, enough_pairs=True) == Decision.KEEP
    assert decide({**ALL_PASS, Criterion.SLOPE: UNDECIDED}, enough_pairs=True) == Decision.KEEP_UNDECIDED
    assert (
        decide({**ALL_PASS, Criterion.SLOPE: UNDECIDED, Criterion.LEVEL_ORDER: FAIL}, enough_pairs=True)
        == Decision.KEEP
    )
    assert decide({**ALL_PASS, Criterion.SELECTION_BIAS: UNDECIDED}, enough_pairs=True) == Decision.KEEP_UNDECIDED
    assert decide(ALL_PASS, enough_pairs=False) == Decision.NOT_JUDGED  # 다 통과여도 사람이 부족하면 판정 안 함


def test_decide_missing_criteria_never_replace() -> None:
    assert decide({}, enough_pairs=True) == Decision.KEEP_UNDECIDED  # 빈 판정은 교체가 아님
    user_pairs_only = {
        criterion: PASS
        for criterion in (
            Criterion.SLOPE,
            Criterion.MEAN_GAP,
            Criterion.LEVEL_ORDER,
        )
    }
    assert decide(user_pairs_only, enough_pairs=True) == Decision.KEEP_UNDECIDED  # 국건영·계수 확인 전엔 교체 안 함
    assert decide({Criterion.SLOPE: FAIL}, enough_pairs=True) == Decision.KEEP  # 빠진 게 있어도 탈락이 먼저


def test_decide_rejects_unknown_criterion() -> None:
    with pytest.raises(ValueError, match="모르는 기준"):
        decide({**ALL_PASS, "sign": PASS}, enough_pairs=True)  # 오타 이름을 조용히 넘기지 않음
