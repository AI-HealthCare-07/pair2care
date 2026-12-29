"""ml/meal_metrics.py 식단 분류 평가 지표 (가짜 예측만, 실제 사진과 모델 없음).

CI test 작업은 app 그룹만 설치해서 sklearn이 없음 → 없으면 건너뜀. test-ml 작업(app + ml)에선 다 돎.
"""

import pytest

pytest.importorskip("numpy")
pytest.importorskip("sklearn")

from ai_worker.tasks.meal_candidates import Candidate  # noqa: E402
from ml.meal_metrics import (  # noqa: E402
    FoodMetrics,
    OutOfCatalogFood,
    Prediction,
    ThresholdMetrics,
    evaluation_record,
    food_metrics,
    out_of_catalog_auroc,
    out_of_catalog_foods,
    threshold_metrics,
    top_k_accuracy,
    wilson_interval,
)

LABELS = ["갈비탕", "냉면", "닭개장", "육개장"]


def _prediction(truth: str, *candidates: tuple[str, float]) -> Prediction:
    return Prediction(truth=truth, candidates=[Candidate(label, score) for label, score in candidates])


TEST = [
    _prediction("갈비탕", ("갈비탕", 0.9), ("육개장", 0.1)),
    _prediction("갈비탕", ("육개장", 0.5), ("냉면", 0.3), ("갈비탕", 0.2)),
    _prediction("닭개장", ("육개장", 0.4), ("닭개장", 0.3)),
    _prediction("육개장", ("육개장", 0.7), ("닭개장", 0.2)),
]
OUT_OF_CATALOG = [
    _prediction("쫄면", ("냉면", 0.5), ("갈비탕", 0.1)),
    _prediction("쫄면", ("냉면", 0.2), ("갈비탕", 0.1)),
    _prediction("추어탕", ("육개장", 0.3), ("닭개장", 0.1)),
]


def test_top_k_accuracy_counts_truth_within_k() -> None:
    assert top_k_accuracy(TEST, 1).hits == 2
    assert top_k_accuracy(TEST, 2).hits == 3
    assert top_k_accuracy(TEST, 3).hits == 4
    assert top_k_accuracy(TEST, 1).rate == pytest.approx(0.5)


def test_wilson_interval_matches_known_values() -> None:
    """평가 문서의 전체 1순위(462/539)와 닭개장(17/30) 신뢰구간"""
    assert wilson_interval(462, 539) == pytest.approx((0.825, 0.884), abs=5e-4)
    assert wilson_interval(17, 30) == pytest.approx((0.392, 0.726), abs=5e-4)


def test_food_metrics_recall_precision_top5() -> None:
    metrics = food_metrics(TEST, LABELS)

    assert metrics["갈비탕"] == FoodMetrics(n_images=2, recall=0.5, precision=1.0, top5=1.0)
    assert metrics["육개장"] == FoodMetrics(n_images=1, recall=1.0, precision=pytest.approx(1 / 3), top5=1.0)
    assert metrics["닭개장"].precision is None  # 한 번도 1순위로 답하지 않음 → 0%와 구분
    assert "냉면" not in metrics  # 테스트 사진이 없는 음식

    missed = _prediction("닭개장", ("육개장", 0.6), ("갈비탕", 0.2))  # 후보 안에 정답이 없음
    assert food_metrics([*TEST, missed], LABELS)["닭개장"].top5 == pytest.approx(0.5)


def test_threshold_metrics_treats_equal_score_as_passed() -> None:
    result = threshold_metrics(TEST, OUT_OF_CATALOG, threshold=0.5)

    # 0.4 한 장만 안내, 0.5는 통과. 통과 3장 중 2장 맞음. 18종 밖은 3장 중 2장(0.2, 0.3) 걸러짐
    assert result == ThresholdMetrics(
        threshold=0.5,
        n_flagged=1,
        n_wrong_flagged=1,
        n_passed=3,
        passed_accuracy=pytest.approx(2 / 3),
        out_of_catalog_filtered=pytest.approx(2 / 3),
    )


def test_threshold_metrics_without_passed_images_has_no_accuracy() -> None:
    assert threshold_metrics(TEST, OUT_OF_CATALOG, threshold=0.95).passed_accuracy is None


def test_out_of_catalog_foods_by_confident_share() -> None:
    foods = out_of_catalog_foods(list(reversed(OUT_OF_CATALOG)))

    assert list(foods) == ["쫄면", "추어탕"]  # 들어온 순서와 상관없이 비율 높은 순
    assert foods == {
        "쫄면": OutOfCatalogFood(n_images=2, confident_share=0.5, top_answer="냉면", n_top_answer=2),
        "추어탕": OutOfCatalogFood(n_images=1, confident_share=0.0, top_answer="육개장", n_top_answer=1),
    }


def test_out_of_catalog_auroc_counts_ties_as_half() -> None:
    # 테스트 0.9·0.5·0.4·0.7 대 18종 밖 0.5·0.2·0.3 → 12쌍 중 10.5쌍이 테스트가 높음 (0.5끼리는 반)
    assert out_of_catalog_auroc(TEST, OUT_OF_CATALOG) == pytest.approx(10.5 / 12)


def test_metrics_reject_empty_predictions() -> None:
    with pytest.raises(ValueError, match="비어"):
        top_k_accuracy([], 1)
    with pytest.raises(ValueError, match="비어"):
        threshold_metrics(TEST, [], threshold=0.5)
    with pytest.raises(ValueError, match="비어"):
        wilson_interval(0, 0)


def test_evaluation_record_has_counts_hashes_and_food_names_only() -> None:
    record = evaluation_record(
        test=TEST,
        out_of_catalog=OUT_OF_CATALOG,
        labels=LABELS,
        model_sha256="a" * 64,
        backbone_revision="b" * 40,
        data_version="c" * 64,
        out_of_catalog_version="d" * 64,
        milliseconds_per_image=55.0,
        package_versions={"torch": "2.11.0"},
    )

    assert record.params == {"n_test": 4, "n_out_of_catalog": 3, "device": "cpu"}
    assert record.tags["model_sha256"] == "a" * 64
    assert record.tags["data_version"] == "c" * 64
    assert record.tags["out_of_catalog_version"] == "d" * 64
    assert record.metrics["test_top1"] == 0.5
    assert record.metrics["test_top2"] == 0.75
    assert record.metrics["out_of_catalog_auroc"] == pytest.approx(10.5 / 12)
    assert {"per_food", "thresholds", "out_of_catalog_foods", "confused_pairs", "accuracy"} == set(record.summary)
    assert record.summary["confused_pairs"][0] == ["갈비탕", "육개장", 1]
    assert [row["threshold"] for row in record.summary["thresholds"]] == [0.3, 0.5, 0.7, 0.9]
