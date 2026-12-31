"""식단 분류 후보 고르기 (ai_worker/tasks/meal_candidates.py). torch 없이 돎 → CI(app 그룹)에서도 실행"""

import pytest

from ai_worker.tasks.meal_candidates import (
    MODEL_CLASS_COUNT,
    MODEL_VERSION,
    Candidate,
    MealImageError,
    MealModelError,
    top_candidates,
)
from ai_worker.tasks.meal_recommendation_facts import BROTH_MODEL_LABELS, NON_BROTH_MODEL_LABELS


def test_top_candidates_keeps_five_in_score_order() -> None:
    labels = ["가", "나", "다", "라", "마", "바", "사"]
    probs = [0.05, 0.40, 0.02, 0.25, 0.10, 0.15, 0.03]
    result = top_candidates(probs, labels)
    assert [c.model_label for c in result] == ["나", "라", "바", "마", "가"]
    assert len(result) == 5


def test_top_candidates_rounds_score_to_three_digits() -> None:
    result = top_candidates([0.81234, 0.18766], ["육개장", "닭개장"])
    assert result == [Candidate("육개장", 0.812), Candidate("닭개장", 0.188)]


def test_top_candidates_ties_follow_label_order() -> None:
    # 확률이 같으면 매번 같은 순서 (라벨 순서가 앞인 것 먼저)
    result = top_candidates([0.25, 0.25, 0.25, 0.25], ["가", "나", "다", "라"])
    assert [c.model_label for c in result] == ["가", "나", "다", "라"]


def test_top_candidates_fewer_labels_than_k() -> None:
    assert len(top_candidates([0.7, 0.3], ["가", "나"])) == 2


def test_top_candidates_rejects_length_mismatch() -> None:
    with pytest.raises(ValueError):
        top_candidates([0.5, 0.5], ["가"])


def test_model_version_is_v4_with_58_foods() -> None:
    # 12/31 결정: 31종을 더한 58종 체크포인트로 바꿈 → 새 기록은 v4. 수는 라벨 목록에서 셈
    assert (MODEL_VERSION, MODEL_CLASS_COUNT) == ("food-cls-v4", 58)
    assert len(BROTH_MODEL_LABELS | NON_BROTH_MODEL_LABELS) == MODEL_CLASS_COUNT


def test_meal_errors_import_without_torch() -> None:
    # 워커 연결(meal_runner)이 torch 없이 이 예외로 실패 종류를 가름 → CI(app 그룹)에서도 import돼야 함
    assert issubclass(MealImageError, Exception)
    assert issubclass(MealModelError, Exception)
    assert not issubclass(MealImageError, MealModelError)
