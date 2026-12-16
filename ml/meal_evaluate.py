"""배포한 식단 분류 모델 평가 → MLflow 기록 (docs/meal-model-evaluation.md의 표를 다시 계산).

실행 (레포 루트에서, 경로는 envs/.local.env. 자세한 건 ml/README.md "식단 분류 평가"):
    uv run --env-file envs/.local.env --group ai --group ml --group app python -m ml.meal_evaluate

흐름: 학습과 같은 스캔과 분할로 테스트 사진을 고름 → split.csv와 비교(주면) → 18종 밖 음식 사진 폴더를 읽음
      → 서빙 함수(load_classifier, classify)로 분류 → 지표(ml/meal_metrics.py) → MLflow
- 학습하지 않음. 모델은 파일 SHA-256으로 구분 (버전 이름은 파일에 없음)
- 사진, 경로, 파일 이름, 사진별 결과는 기록과 로그에 남기지 않음
"""

import os
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import mlflow
import PIL
import torch
import transformers

from ai_worker.core import config as worker_config
from ai_worker.core import default_logger as logger
from ai_worker.tasks.meal_classify import MealClassifier, MealImageError, MealModelError, load_classifier
from ml.meal_data import (
    ImageScan,
    RunRecord,
    compare_split,
    data_fingerprint,
    is_image_file,
    make_split,
    read_split_csv,
    scan_images,
    split_key,
)
from ml.meal_metrics import Prediction, evaluation_record
from ml.meal_train import (
    ENV_DEPLOYED_MODEL_PATH,
    ENV_IMAGE_DIR,
    ENV_SPLIT_PATH,
    EXPERIMENT,
    Classifier,
    MissingSettingError,
    is_readable_image,
)
from ml.train import file_sha256, setup_mlflow

RUN_NAME: Final = "meal-evaluation"
SOURCE_NAME: Final = "ml.meal_evaluate"
METRICS_ARTIFACT: Final = "meal_evaluation.json"
OUT_OF_CATALOG_SPLIT: Final = "out_of_catalog"  # 데이터 버전 해시를 만들 때 분할 자리에 넣는 이름
ENV_OUT_OF_CATALOG_DIR: Final = "MEAL_OUT_OF_CATALOG_DIR"


@dataclass(frozen=True)
class EvaluateSettings:
    image_dir: Path
    out_of_catalog_dir: Path
    model_path: Path
    split_path: Path | None  # 노트북 split.csv (주면 다시 만든 분할과 비교)


@dataclass(frozen=True)
class OutOfCatalogPhoto:
    food_name: str  # 폴더 이름 (NFC)
    path: Path


def read_settings(environ: Mapping[str, str]) -> EvaluateSettings:
    """env에서 경로를 읽음. 필수가 없으면 무엇이 없는지 이름으로 말함"""
    required = (ENV_IMAGE_DIR, ENV_OUT_OF_CATALOG_DIR, ENV_DEPLOYED_MODEL_PATH)
    missing = [name for name in required if not environ.get(name)]
    if missing:
        raise MissingSettingError(f"env가 없어요: {', '.join(missing)} (envs/example.local.env 참고)")
    split_path = environ.get(ENV_SPLIT_PATH)
    return EvaluateSettings(
        image_dir=Path(environ[ENV_IMAGE_DIR]),
        out_of_catalog_dir=Path(environ[ENV_OUT_OF_CATALOG_DIR]),
        model_path=Path(environ[ENV_DEPLOYED_MODEL_PATH]),
        split_path=Path(split_path) if split_path else None,
    )


def check_paths(settings: EvaluateSettings) -> None:
    """없는 경로를 env 이름으로만 말함 (파이썬 기본 오류는 내 PC 경로를 그대로 찍음)"""
    is_present = {
        ENV_IMAGE_DIR: settings.image_dir.is_dir(),
        ENV_OUT_OF_CATALOG_DIR: settings.out_of_catalog_dir.is_dir(),
        ENV_DEPLOYED_MODEL_PATH: settings.model_path.is_file(),
        ENV_SPLIT_PATH: settings.split_path is None or settings.split_path.is_file(),
    }
    if missing := [name for name, present in is_present.items() if not present]:
        raise ValueError(f"env에 적은 폴더나 파일이 없어요: {', '.join(missing)}")


def load_model(path: Path, revision: str) -> MealClassifier:
    """서빙 load_classifier 그대로. 실패하면 경로가 든 원래 오류 대신 env 이름만 말함"""
    try:
        return load_classifier(path, revision)
    except MealModelError:
        raise RuntimeError(f"모델 파일을 읽지 못했어요 ({ENV_DEPLOYED_MODEL_PATH} 확인)") from None


def model_sha256_of(path: Path) -> str:
    try:
        return file_sha256(path)
    except OSError:  # 글에 경로가 들어 있어 env 이름만 말함
        raise RuntimeError(f"모델 파일을 읽지 못했어요 ({ENV_DEPLOYED_MODEL_PATH} 확인)") from None


def check_model_unchanged(path: Path, sha256: str) -> None:
    """불러오기 전 해시와 지금 해시를 비교. 평가 중에 다시 학습해 덮어쓰면 점수와 모델이 어긋나므로 기록하지 않고 멈춤"""
    if model_sha256_of(path) != sha256:
        raise RuntimeError("평가하는 동안 모델 파일이 바뀌었어요. 다시 실행해 주세요")


def check_scan(scan: ImageScan) -> None:
    """깨진 사진이 하나라도 빠지면 분할이 달라져 학습에 쓴 사진이 테스트에 섞임 → 개수만 말하고 멈춤"""
    if scan.n_unreadable:
        raise RuntimeError(f"{ENV_IMAGE_DIR}에 읽지 못한 사진이 {scan.n_unreadable}장 있어요")


def fingerprint_photos(photos: Sequence[tuple[str, str, Path]]) -> str:
    """(비교 키, 분할, 사진) 목록 → 데이터 버전 해시. 사진을 못 열면 파일 이름 없이 멈춤"""
    try:
        return data_fingerprint([(key, split, file_sha256(path)) for key, split, path in photos])
    except OSError:
        raise RuntimeError("데이터 버전을 만들다가 사진을 읽지 못했어요 (파일 권한 확인)") from None


def list_out_of_catalog(image_dir: Path, labels: Sequence[str]) -> list[OutOfCatalogPhoto]:
    """<음식 이름>/ 폴더들 → 18종 밖 사진 목록. 18종에 있는 음식이 섞이면 멈춤 (정답이 있는 사진이라 지표가 틀어짐)"""
    photos: list[OutOfCatalogPhoto] = []
    for path in sorted(image_dir.rglob("*")):
        folders = split_key(path, image_dir).split("/")[:-1]
        if not folders or not is_image_file(path):
            continue
        if in_catalog := set(folders) & set(labels):  # 하위 폴더에 섞여 있어도 잡음
            raise ValueError(f"18종에 있는 음식 폴더가 있어요: {', '.join(sorted(in_catalog))}")
        photos.append(OutOfCatalogPhoto(folders[0], path))
    if not photos:
        raise ValueError(f"{ENV_OUT_OF_CATALOG_DIR}에 사진이 없어요")
    return photos


def predict_images(classifier: Classifier, paths: Sequence[Path], truths: Sequence[str]) -> list[Prediction]:
    """사진을 서빙 함수로 분류. 풀지 못한 사진을 조용히 빼면 장수가 달라지므로 개수만 말하고 멈춤"""
    predictions: list[Prediction] = []
    n_failed = 0
    for path, truth in zip(paths, truths, strict=True):
        try:
            predictions.append(Prediction(truth=truth, candidates=classifier.classify(path.read_bytes())))
        except (MealImageError, OSError):  # OSError 글에는 경로가 들어 있어 개수만 셈
            n_failed += 1
    if n_failed:
        raise RuntimeError(f"사진 {n_failed}장을 풀지 못했어요")
    return predictions


def save_record(record: RunRecord) -> str:
    """MLflow에 남기고 run id를 돌려줌"""
    setup_mlflow(EXPERIMENT)
    # source.name을 주지 않으면 MLflow가 실행 파일의 절대 경로를 태그로 남김
    with mlflow.start_run(run_name=RUN_NAME, tags={"mlflow.source.name": SOURCE_NAME}) as run:
        mlflow.log_params(record.params)
        mlflow.set_tags(record.tags)
        mlflow.log_metrics(record.metrics)
        mlflow.log_dict(record.summary, METRICS_ARTIFACT)
    return str(run.info.run_id)


def main() -> None:
    settings = read_settings(os.environ)
    check_paths(settings)
    revision = worker_config.MEAL_BACKBONE_REVISION

    scan = scan_images(settings.image_dir, is_readable_image)
    check_scan(scan)
    split = make_split(scan.label_ids)
    keys = [split_key(path, settings.image_dir) for path in scan.paths]
    if settings.split_path is not None:
        compare_split(dict(zip(keys, split, strict=True)), read_split_csv(settings.split_path))
        logger.info("분할이 split.csv와 같아요 (%d장)", len(keys))
    data_version = fingerprint_photos(list(zip(keys, split, scan.paths, strict=True)))
    test_positions = [position for position, name in enumerate(split) if name == "test"]
    other_photos = list_out_of_catalog(settings.out_of_catalog_dir, scan.labels)
    out_of_catalog_version = fingerprint_photos(
        [
            (split_key(photo.path, settings.out_of_catalog_dir), OUT_OF_CATALOG_SPLIT, photo.path)
            for photo in other_photos
        ]
    )

    model_sha256 = model_sha256_of(settings.model_path)
    classifier = load_model(settings.model_path, revision)
    if classifier.labels != scan.labels:
        raise RuntimeError("라벨 이름이나 순서가 모델 파일과 달라요")
    logger.info("테스트 %d장, 18종 밖 %d장을 분류해요", len(test_positions), len(other_photos))
    started = time.perf_counter()
    test = predict_images(
        classifier,
        [scan.paths[position] for position in test_positions],
        [scan.labels[scan.label_ids[position]] for position in test_positions],
    )
    out_of_catalog = predict_images(
        classifier, [photo.path for photo in other_photos], [photo.food_name for photo in other_photos]
    )
    milliseconds_per_image = (time.perf_counter() - started) * 1000 / (len(test) + len(out_of_catalog))
    check_model_unchanged(settings.model_path, model_sha256)

    record = evaluation_record(
        test=test,
        out_of_catalog=out_of_catalog,
        labels=scan.labels,
        model_sha256=model_sha256,
        backbone_revision=revision,
        data_version=data_version,
        out_of_catalog_version=out_of_catalog_version,
        milliseconds_per_image=milliseconds_per_image,
        package_versions={
            "torch": torch.__version__,
            "transformers": transformers.__version__,
            "pillow": PIL.__version__,
        },
    )
    run_id = save_record(record)
    logger.info(
        "상위 1개 %.4f, 5개 %.4f, AUROC %.3f, MLflow run %s",
        record.metrics["test_top1"],
        record.metrics["test_top5"],
        record.metrics["out_of_catalog_auroc"],
        run_id,
    )


if __name__ == "__main__":
    main()
