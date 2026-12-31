"""음식 사진인지 보는 층(food_gate.json) 학습 → 교차 검증 + MLflow 기록 (REQ-FOOD-001, api.md 10-2).

실행 (레포 루트에서, 경로는 envs/.local.env):
    uv run --env-file envs/.local.env --group ai --group ml --group app python -m ml.meal_food_gate

사진 폴더 (레포 밖, FOOD_GATE_IMAGE_DIR). 묶음 = 같은 음식, 같은 물건이라 학습과 검증에 나눠 넣으면 안 되는 사진들
    train/food/<음식>/        분류 음식(지금 58종) 학습 사진
    train/food_other/<음식>/  분류 음식에 없는 음식 (물냉면처럼 분류 음식과 사실상 같은 음식은 넣지 않음)
    train/not_food/<출처>/    QR, 글자 화면, 풍경 등
    phone/food/<묶음>/, phone/not_food/<묶음>/   폰으로 찍은 사진
    test/food/<음식>/         분류 음식 테스트 사진. 학습에 절대 안 씀

흐름: 워커와 같은 전처리와 특징(표준화까지) → 묶음 단위 교차 검증 → test 확인 → 전체로 다시 학습 → JSON + MLflow
- 음식을 잘못 거르는 쪽이 더 불편함 → 애매하면 음식으로 보게 기준값을 낮게 둠 (THRESHOLD)
- 배포 기준(failed_criteria)을 못 맞추면 기록만 남기고 JSON은 저장하지 않음
- 사진과 파일 이름은 레포, MLflow에 남기지 않음 (개수, 해시, 지표만)
"""

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import mlflow
import numpy as np
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold

from ai_worker.core import config as worker_config
from ai_worker.core import default_logger as logger
from ai_worker.tasks.meal_classify import MealClassifier, load_classifier
from ai_worker.tasks.meal_food_gate import FOOD_GATE_PATH
from ml.meal_data import data_fingerprint, is_image_file
from ml.meal_evaluate import check_model_unchanged, model_sha256_of
from ml.meal_train import ENV_DEPLOYED_MODEL_PATH, EXPERIMENT, MissingSettingError, extract_split_features
from ml.train import file_sha256, setup_mlflow
from shared.atomic_file import write_text_atomically

GATE_VERSION: Final = "food-gate-v2"
THRESHOLD: Final = 0.4  # 음식일 확률이 이보다 낮아야 거름. 0.5보다 낮춰 애매하면 음식으로 봄 (12/23 팀 의견)
REPORT_THRESHOLDS: Final = (0.3, 0.4, 0.5)
REGULARIZATION_C: Final = 0.01  # 사진 수가 특징 수(768)와 비슷해 규제를 세게
MAX_ITER: Final = 3000
CV_FOLDS: Final = 5
CV_SEEDS: Final = (0, 1, 2, 3, 4)

# 폴더 → 음식인지. 이 순서로 읽음
SOURCES: Final = {
    "train/food": True,
    "train/food_other": True,
    "train/not_food": False,
    "phone/food": True,
    "phone/not_food": False,
    "test/food": True,
}
TEST_SOURCE: Final = "test/food"
CV_SOURCES: Final = ("train/food_other", "phone/food", "phone/not_food")  # 교차 검증으로 재는 출처

# 배포 기준 (12/23 가능성 확인 시험을 본 뒤 정함): 잘못 거른 음식은 이 비율 이하, 거른 물건은 이 비율 이상
MAX_TEST_FOOD_BLOCKED: Final = 0.005
MAX_OTHER_FOOD_BLOCKED: Final = 0.02
MAX_PHONE_FOOD_BLOCKED: Final = 1 / 38
MIN_PHONE_NOT_FOOD_CAUGHT: Final = 0.8

OUT_FILE_MODE: Final = 0o644  # 워커 컨테이너의 다른 계정도 읽어야 함

ENV_IMAGE_DIR: Final = "FOOD_GATE_IMAGE_DIR"
ENV_OUT_PATH: Final = "FOOD_GATE_OUT_PATH"


@dataclass(frozen=True)
class Photo:
    path: Path
    source: str  # SOURCES의 폴더 이름
    group: str  # 묶음 이름 (출처까지 붙임)
    is_food: bool


@dataclass(frozen=True)
class Dataset:
    features: np.ndarray  # 워커와 같은 표준화한 특징
    is_food: np.ndarray
    sources: np.ndarray
    groups: np.ndarray

    def pick(self, mask: np.ndarray) -> "Dataset":
        return Dataset(self.features[mask], self.is_food[mask], self.sources[mask], self.groups[mask])


@dataclass(frozen=True)
class BlockCount:
    """기준값보다 낮아 음식이 아니라고 본 장수. 음식이면 잘못 거른 수, 물건이면 잘 거른 수"""

    n_blocked: int
    n_images: int

    @property
    def rate(self) -> float:
        return self.n_blocked / self.n_images


def list_photos(image_dir: Path) -> list[Photo]:
    photos: list[Photo] = []
    for source, is_food in SOURCES.items():
        found = sorted(path for path in (image_dir / source).glob("*/*") if is_image_file(path))
        if not found:
            raise ValueError(f"사진이 없음: {source}")
        photos.extend(Photo(path, source, f"{source}/{path.parent.name}", is_food) for path in found)
    return photos


def build_dataset(classifier: MealClassifier, photos: list[Photo]) -> tuple[Dataset, int]:
    """사진 → 워커가 판별에 넣는 것과 같은 특징. 못 연 사진 수도 돌려줌"""
    checkpoint = classifier.checkpoint
    extracted = extract_split_features(
        classifier.backbone,
        [photo.path for photo in photos],
        img_size=checkpoint.img_size,
        num_register_tokens=checkpoint.num_register_tokens,
        flip=False,
    )
    kept = [photos[position] for position in extracted.kept]
    dataset = Dataset(
        features=((extracted.features - checkpoint.mu) / checkpoint.sd).numpy(),
        is_food=np.array([photo.is_food for photo in kept]),
        sources=np.array([photo.source for photo in kept]),
        groups=np.array([photo.group for photo in kept]),
    )
    return dataset, extracted.n_failed


def fit_gate(data: Dataset) -> LogisticRegression:
    model = LogisticRegression(C=REGULARIZATION_C, max_iter=MAX_ITER, class_weight="balanced")
    return model.fit(data.features, data.is_food)


def food_probabilities(model: LogisticRegression, features: np.ndarray) -> np.ndarray:
    return model.predict_proba(features)[:, 1]


def cross_validate(data: Dataset) -> np.ndarray:
    """CV_SOURCES 사진마다 그 묶음을 학습에 안 쓴 모델의 음식 확률 (시드 5개 평균). 나머지 사진은 NaN

    train/food, train/not_food는 늘 학습에 넣음 (배포할 모델과 같은 자료로 재려고)
    """
    held = np.flatnonzero(np.isin(data.sources, CV_SOURCES))
    always = np.flatnonzero(~np.isin(data.sources, (*CV_SOURCES, TEST_SOURCE)))
    totals = np.zeros(len(data.sources))
    for seed in CV_SEEDS:
        splitter = StratifiedGroupKFold(CV_FOLDS, shuffle=True, random_state=seed)
        for train, valid in splitter.split(held, data.sources[held], data.groups[held]):
            rows = np.sort(np.concatenate([always, held[train]]))
            model = fit_gate(data.pick(rows))
            totals[held[valid]] += food_probabilities(model, data.features[held[valid]])
    probabilities = np.full(len(data.sources), np.nan)
    probabilities[held] = totals[held] / len(CV_SEEDS)
    return probabilities


def unseen_source_catch(data: Dataset, threshold: float) -> dict[str, BlockCount]:
    """음식이 아닌 출처(QR, 글자 화면 등) 하나를 통째로 빼고 학습해 그 출처를 얼마나 거르는지"""
    trainable = data.sources != TEST_SOURCE
    caught: dict[str, BlockCount] = {}
    for group in sorted(set(data.groups[data.sources == "train/not_food"])):
        target = data.groups == group
        model = fit_gate(data.pick(trainable & ~target))
        caught[group.rsplit("/", 1)[1]] = count_blocked(food_probabilities(model, data.features[target]), threshold)
    return caught


def count_blocked(probabilities: np.ndarray, threshold: float) -> BlockCount:
    return BlockCount(n_blocked=int((probabilities < threshold).sum()), n_images=len(probabilities))


def count_by_source(sources: np.ndarray, probabilities: np.ndarray, threshold: float) -> dict[str, BlockCount]:
    return {source: count_blocked(probabilities[sources == source], threshold) for source in (*CV_SOURCES, TEST_SOURCE)}


def failed_criteria(counts: Mapping[str, BlockCount]) -> list[str]:
    """못 맞춘 배포 기준. 빈 목록이면 배포해도 됨"""
    checks = {
        "분류 음식 테스트": counts[TEST_SOURCE].rate <= MAX_TEST_FOOD_BLOCKED,
        "분류 음식에 없는 음식": counts["train/food_other"].rate <= MAX_OTHER_FOOD_BLOCKED,
        "폰 음식 사진": counts["phone/food"].rate <= MAX_PHONE_FOOD_BLOCKED,
        "폰 물건 사진": counts["phone/not_food"].rate >= MIN_PHONE_NOT_FOOD_CAUGHT,
    }
    return [name for name, is_passed in checks.items() if not is_passed]


def gate_json(
    model: LogisticRegression, *, backbone_revision: str, checkpoint_sha256: str, mlflow_run_id: str
) -> dict[str, Any]:
    """워커의 load_food_gate가 읽는 모양"""
    return {
        "version": GATE_VERSION,
        "backbone_revision": backbone_revision,
        "checkpoint_sha256": checkpoint_sha256,
        "mlflow_run_id": mlflow_run_id,
        "threshold": THRESHOLD,
        "bias": float(model.intercept_[0]),
        "weight": [float(value) for value in model.coef_[0]],
    }


def flat_metrics(
    all_counts: Mapping[float, Mapping[str, BlockCount]], unseen: Mapping[str, BlockCount]
) -> dict[str, float]:
    metrics: dict[str, float] = {}
    for threshold, counts in all_counts.items():
        for source, count in counts.items():
            key = f"{source.replace('/', '_')}_blocked_at_{round(threshold * 100)}"
            metrics[f"{key}_n"] = float(count.n_blocked)
            metrics[f"{key}_rate"] = count.rate
    return metrics | {f"unseen_{name}_caught_rate": count.rate for name, count in unseen.items()}


def _required(environ: Mapping[str, str], name: str) -> str:
    if not environ.get(name):
        raise MissingSettingError(f"{name}가 없음: envs/.local.env에 넣고 --env-file로 실행")
    return environ[name]


def main() -> None:
    image_dir = Path(_required(os.environ, ENV_IMAGE_DIR))
    out_path = Path(os.environ.get(ENV_OUT_PATH) or FOOD_GATE_PATH)
    model_path = Path(_required(os.environ, ENV_DEPLOYED_MODEL_PATH))  # 지금 서버에 있는 linear_head.pt
    revision = worker_config.MEAL_BACKBONE_REVISION

    checkpoint_sha256 = model_sha256_of(model_path)  # 불러오기 전 해시
    photos = list_photos(image_dir)
    data, n_unreadable = build_dataset(load_classifier(model_path, revision), photos)
    trainable = data.pick(data.sources != TEST_SOURCE)
    model = fit_gate(trainable)
    probabilities = cross_validate(data)
    is_test = data.sources == TEST_SOURCE
    probabilities[is_test] = food_probabilities(model, data.features[is_test])

    all_counts = {value: count_by_source(data.sources, probabilities, value) for value in REPORT_THRESHOLDS}
    unseen = unseen_source_catch(data, THRESHOLD)
    failed = failed_criteria(all_counts[THRESHOLD])
    check_model_unchanged(model_path, checkpoint_sha256)  # 학습하는 동안 바뀌었으면 기록하지 않고 멈춤

    setup_mlflow(EXPERIMENT)
    with mlflow.start_run(run_name=GATE_VERSION) as run:
        mlflow.log_params(
            {
                "model": "logistic_regression",
                "C": REGULARIZATION_C,
                "threshold": THRESHOLD,
                "cv_folds": CV_FOLDS,
                "cv_seeds": len(CV_SEEDS),
                **{f"n_{source.replace('/', '_')}": int((data.sources == source).sum()) for source in SOURCES},
            }
        )
        mlflow.set_tags(
            {
                "kind": "food_gate",
                "model_version": GATE_VERSION,
                "data_version": data_fingerprint(
                    [(str(p.path.relative_to(image_dir)), p.source, file_sha256(p.path)) for p in photos]
                ),
                "backbone_revision": revision,
                "checkpoint_sha256": checkpoint_sha256,
                "n_unreadable": str(n_unreadable),
                "failed_criteria": ", ".join(failed) or "없음",
                "sklearn_version": sklearn.__version__,
            }
        )
        mlflow.log_metrics(flat_metrics(all_counts, unseen))
        spec = gate_json(
            model, backbone_revision=revision, checkpoint_sha256=checkpoint_sha256, mlflow_run_id=run.info.run_id
        )
        mlflow.log_dict(spec, FOOD_GATE_PATH.name)

    for threshold, counts in all_counts.items():
        text = ", ".join(f"{source} {count.n_blocked}/{count.n_images}" for source, count in counts.items())
        logger.info("기준 %.1f에서 음식 아님으로 본 사진: %s", threshold, text)
    logger.info("처음 보는 출처를 거른 비율: %s", {name: f"{c.n_blocked}/{c.n_images}" for name, c in unseen.items()})
    if failed:
        raise SystemExit(f"배포 기준을 못 맞춰 JSON을 저장하지 않음: {', '.join(failed)}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomically(out_path, json.dumps(spec, ensure_ascii=False, indent=1) + "\n", mode=OUT_FILE_MODE)
    logger.info("저장함: %s (MLflow run %s)", out_path.name, run.info.run_id)


if __name__ == "__main__":
    main()
