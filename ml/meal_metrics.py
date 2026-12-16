"""식단 분류 평가 지표 (docs/meal-model-evaluation.md의 표). torch 없이 도는 순수 함수만.

모델을 돌려 예측을 모으는 부분은 ml/meal_evaluate.py. 이 파일은 CI test-ml(app + ml 그룹)에서 테스트됨.
확률은 서빙 classify()가 돌려주는 값(소수 셋째 자리) 그대로 비교함
"""

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from typing import Any, Final

from sklearn.metrics import roc_auc_score

from ai_worker.tasks.meal_candidates import Candidate
from ml.meal_data import DEVICE, RunRecord, summarize

WILSON_Z: Final = 1.959964  # 95% 신뢰구간
TOP_KS: Final = (1, 2, 3, 5)
THRESHOLDS: Final = (0.3, 0.5, 0.7, 0.9)
CONFIDENT_SCORE: Final = 0.5  # 18종 밖 음식을 "자신 있게" 답했다고 보는 기준


@dataclass(frozen=True)
class Prediction:
    truth: str  # 실제 음식 이름
    candidates: list[Candidate]  # 확률 높은 순


@dataclass(frozen=True)
class Accuracy:
    hits: int
    n_images: int
    rate: float
    ci_low: float
    ci_high: float


@dataclass(frozen=True)
class FoodMetrics:
    n_images: int
    recall: float  # 1순위로 맞힌 비율
    precision: float | None  # 이 음식이라고 답한 것 중 맞은 비율. 한 번도 답하지 않으면 None
    top5: float


@dataclass(frozen=True)
class ThresholdMetrics:
    """1순위 확률이 threshold보다 낮으면 안내를 띄운다고 가정한 결과 (같은 값은 통과)"""

    threshold: float
    n_flagged: int
    n_wrong_flagged: int
    n_passed: int
    passed_accuracy: float | None  # 통과한 사진이 없으면 None
    out_of_catalog_filtered: float


@dataclass(frozen=True)
class OutOfCatalogFood:
    n_images: int
    confident_share: float
    top_answer: str
    n_top_answer: int


def wilson_interval(hits: int, n_images: int) -> tuple[float, float]:
    """비율의 95% 신뢰구간 (Wilson)"""
    if n_images <= 0:
        raise ValueError("평가할 사진이 비어 있어요")
    rate = hits / n_images
    z_squared = WILSON_Z**2
    denominator = 1 + z_squared / n_images
    center = (rate + z_squared / (2 * n_images)) / denominator
    margin = WILSON_Z * ((rate * (1 - rate) + z_squared / (4 * n_images)) / n_images) ** 0.5 / denominator
    return center - margin, center + margin


def top_k_accuracy(predictions: list[Prediction], k: int) -> Accuracy:
    _require_images(predictions)
    hits = sum(_is_in_top_k(prediction, k) for prediction in predictions)
    low, high = wilson_interval(hits, len(predictions))
    return Accuracy(hits=hits, n_images=len(predictions), rate=hits / len(predictions), ci_low=low, ci_high=high)


def food_metrics(predictions: list[Prediction], labels: list[str]) -> dict[str, FoodMetrics]:
    """음식 이름 → 재현율, 정밀도, 상위 5개. 테스트 사진이 없는 음식은 빠짐"""
    _require_images(predictions)
    by_truth: defaultdict[str, list[Prediction]] = defaultdict(list)
    for prediction in predictions:
        by_truth[prediction.truth].append(prediction)
    answered = Counter(_top_answer(prediction) for prediction in predictions)
    result: dict[str, FoodMetrics] = {}
    for label in labels:
        images = by_truth.get(label)
        if not images:
            continue
        correct = sum(_is_correct(prediction) for prediction in images)
        result[label] = FoodMetrics(
            n_images=len(images),
            recall=correct / len(images),
            precision=correct / answered[label] if answered[label] else None,
            top5=sum(_is_in_top_k(prediction, 5) for prediction in images) / len(images),
        )
    return result


def threshold_metrics(
    test: list[Prediction], out_of_catalog: list[Prediction], *, threshold: float
) -> ThresholdMetrics:
    _require_images(test)
    _require_images(out_of_catalog)
    flagged = [prediction for prediction in test if _top_score(prediction) < threshold]
    n_passed = len(test) - len(flagged)
    n_wrong_flagged = sum(not _is_correct(prediction) for prediction in flagged)
    n_correct_passed = sum(_is_correct(prediction) for prediction in test) - (len(flagged) - n_wrong_flagged)
    return ThresholdMetrics(
        threshold=threshold,
        n_flagged=len(flagged),
        n_wrong_flagged=n_wrong_flagged,
        n_passed=n_passed,
        passed_accuracy=n_correct_passed / n_passed if n_passed else None,
        out_of_catalog_filtered=sum(_top_score(item) < threshold for item in out_of_catalog) / len(out_of_catalog),
    )


def out_of_catalog_foods(predictions: list[Prediction]) -> dict[str, OutOfCatalogFood]:
    """18종 밖 음식 이름 → 자신 있게 답한 비율과 가장 많은 답 (비율 높은 순)"""
    _require_images(predictions)
    by_food: defaultdict[str, list[Prediction]] = defaultdict(list)
    for prediction in predictions:
        by_food[prediction.truth].append(prediction)
    foods: dict[str, OutOfCatalogFood] = {}
    for name, images in by_food.items():
        answers = Counter(_top_answer(prediction) for prediction in images)
        # 장수가 같으면 이름 순 (매번 같은 결과)
        top_answer, n_top_answer = min(answers.items(), key=lambda item: (-item[1], item[0]))
        n_confident = sum(_top_score(prediction) >= CONFIDENT_SCORE for prediction in images)
        foods[name] = OutOfCatalogFood(len(images), n_confident / len(images), top_answer, n_top_answer)
    return dict(sorted(foods.items(), key=lambda item: (-item[1].confident_share, item[0])))


def out_of_catalog_auroc(test: list[Prediction], out_of_catalog: list[Prediction]) -> float:
    """1순위 확률로 18종 사진(1)과 18종 밖 사진(0)을 구분하는 힘. 0.5면 구분 못 함"""
    _require_images(test)
    _require_images(out_of_catalog)
    is_in_catalog = [1] * len(test) + [0] * len(out_of_catalog)
    return float(roc_auc_score(is_in_catalog, [_top_score(prediction) for prediction in test + out_of_catalog]))


def evaluation_record(
    *,
    test: list[Prediction],
    out_of_catalog: list[Prediction],
    labels: list[str],
    model_sha256: str,
    backbone_revision: str,
    data_version: str,
    out_of_catalog_version: str,
    milliseconds_per_image: float,
    package_versions: dict[str, str],
) -> RunRecord:
    """MLflow에 남길 값. 경로와 사진 파일 이름은 받지도 않음 (개수, 해시, 음식 이름별 집계만)"""
    accuracy = {f"top{k}": top_k_accuracy(test, k) for k in TOP_KS}
    thresholds = [threshold_metrics(test, out_of_catalog, threshold=threshold) for threshold in THRESHOLDS]
    truths = [prediction.truth for prediction in test]
    answers = [[candidate.model_label for candidate in prediction.candidates] for prediction in test]
    summary: dict[str, Any] = {
        "accuracy": {name: asdict(value) for name, value in accuracy.items()},
        "per_food": {name: asdict(value) for name, value in food_metrics(test, labels).items()},
        "confused_pairs": [list(pair) for pair in summarize(truths, answers, labels).confused_pairs],
        "thresholds": [asdict(value) for value in thresholds],
        "out_of_catalog_foods": {name: asdict(value) for name, value in out_of_catalog_foods(out_of_catalog).items()},
    }
    metrics = {
        **{f"test_{name}": value.rate for name, value in accuracy.items()},
        "out_of_catalog_auroc": out_of_catalog_auroc(test, out_of_catalog),
        "milliseconds_per_image": milliseconds_per_image,
    }
    tags = {
        "model_sha256": model_sha256,
        "backbone_revision": backbone_revision,
        "data_version": data_version,
        "out_of_catalog_version": out_of_catalog_version,
        **{f"{name}_version": version for name, version in package_versions.items()},
    }
    params: dict[str, str | int | float | bool] = {
        "n_test": len(test),
        "n_out_of_catalog": len(out_of_catalog),
        "device": DEVICE,
    }
    return RunRecord(params=params, tags=tags, metrics=metrics, summary=summary)


def _require_images(predictions: list[Prediction]) -> None:
    if not predictions:
        raise ValueError("평가할 사진이 비어 있어요")


def _top_answer(prediction: Prediction) -> str:
    return prediction.candidates[0].model_label


def _top_score(prediction: Prediction) -> float:
    return prediction.candidates[0].score


def _is_correct(prediction: Prediction) -> bool:
    return _top_answer(prediction) == prediction.truth


def _is_in_top_k(prediction: Prediction, k: int) -> bool:
    return prediction.truth in [candidate.model_label for candidate in prediction.candidates[:k]]
