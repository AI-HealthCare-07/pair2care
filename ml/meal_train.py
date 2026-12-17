"""식단 분류 학습 → 체크포인트 + MLflow 기록 (학습 노트북 food18_dinov3_linear_probe v0.7 2·5·6·7·8·9·10·12장을 코드로 옮김).

실행 (레포 루트에서, 경로는 envs/.local.env. DINOv3는 Hugging Face 승인 모델이라 HF_TOKEN 필요):
    uv run --env-file envs/.local.env --group ai --group ml --group app python -m ml.meal_train

흐름: 사진 폴더 스캔(깨진 사진은 분할 전에 거름) → 노트북과 같은 8:1:1 분할(시드 42) → split.csv와 비교(주면)
      → 서빙과 같은 전처리·특징(decode_image, extract_features, CPU) → 선형 헤드 학습(노트북 값)
      → 테스트 top-1/top-5 + 배포 체크포인트 기준선(주면) → 체크포인트 저장 → 서빙 경로로 다시 읽어 1위가 같은지 → MLflow
- 사진, split.csv, 특징은 레포·MLflow에 남기지 않음. 기록은 개수, 해시, 지표, 음식 이름별 집계만
- 체크포인트는 MEAL_TRAIN_OUT_DIR과 MLflow artifacts(mlruns/, .gitignore)에 저장. 이 결과를 서버 ml_models/에 food-cls-v2로 배포하기로 12/8 결정
- MEAL_FIXED_SPLIT_PATH를 주면 다시 섞지 않고 그 파일의 분할을 그대로 씀 (음식을 늘릴 때). 배포 모델과는 기존 음식 사진으로만 비교
- 노트북과 다른 점: 서빙 전처리(JPEG draft + EXIF)를 그대로 씀, Colab GPU float16 대신 CPU float32, 백본 revision 고정
"""

import os
import time
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol

import mlflow
import PIL
import torch
import transformers
from PIL import Image
from torch import nn
from transformers import AutoModel

from ai_worker.core import config as worker_config
from ai_worker.core import default_logger as logger
from ai_worker.tasks.meal_candidates import Candidate, top_candidates
from ai_worker.tasks.meal_classify import (
    Backbone,
    Checkpoint,
    MealImageError,
    decode_image,
    extract_features,
    load_checkpoint,
    load_classifier,
)
from ml.meal_data import (
    SPLIT_NAMES,
    BackboneInfo,
    FixedSplitResult,
    HeadConfig,
    ImageScan,
    MealMetrics,
    compare_split,
    data_fingerprint,
    dropped_foods,
    fixed_split_record,
    label_of_key,
    make_split,
    read_fixed_split,
    read_split_csv,
    run_record,
    scan_images,
    split_key,
    summarize,
)
from ml.train import file_sha256, setup_mlflow

EXPERIMENT: Final = "pair2care-meal"
MODEL_ID: Final = "facebook/dinov3-vits16-pretrain-lvd1689m"  # ViT-S/16, 노트북 2장
IMG_SIZE: Final = 224
EXTRACT_BATCH: Final = 16  # 특징 추출 묶음 크기 (결과에는 영향 없음, 속도만)
CHECKPOINT_NAME: Final = "linear_head.pt"
METRICS_ARTIFACT: Final = "meal_metrics.json"
NOTEBOOK_TEST_TOP1: Final = 0.853  # 노트북 결과 (outputs/metrics.json), 로그에서 비교용
NOTEBOOK_TEST_TOP5: Final = 0.981

ENV_IMAGE_DIR: Final = "MEAL_IMAGE_DIR"
ENV_OUT_DIR: Final = "MEAL_TRAIN_OUT_DIR"
ENV_SPLIT_PATH: Final = "MEAL_SPLIT_PATH"
ENV_DEPLOYED_MODEL_PATH: Final = "MEAL_DEPLOYED_MODEL_PATH"
ENV_FIXED_SPLIT_PATH: Final = "MEAL_FIXED_SPLIT_PATH"


class MissingSettingError(ValueError):
    """실행에 필요한 env가 없음"""


@dataclass(frozen=True)
class TrainSettings:
    image_dir: Path
    out_dir: Path
    split_path: Path | None  # 노트북 split.csv (주면 다시 만든 분할과 비교)
    deployed_model_path: Path | None  # 지금 배포한 체크포인트 (주면 같은 특징으로 기준선을 잼)
    fixed_split_path: Path | None = None  # 그대로 쓸 split.csv (주면 8:1:1로 다시 섞지 않음)


@dataclass(frozen=True)
class SplitFeatures:
    features: torch.Tensor  # [사진 수, 특징 차원]
    flipped: torch.Tensor | None  # 좌우 반전한 사진의 특징 (flip일 때만)
    kept: list[int]  # 받은 목록에서 몇 번째 사진인지 (풀지 못한 사진은 빠짐)
    n_failed: int  # 풀지 못한 사진 수 (파일 이름은 남기지 않음)


@dataclass(frozen=True)
class HeadResult:
    weight: torch.Tensor  # [라벨 수, 특징 차원]
    bias: torch.Tensor  # [라벨 수]
    mu: torch.Tensor  # [1, 특징 차원] (노트북과 같은 모양, 서빙은 펴서 씀)
    sd: torch.Tensor  # [1, 특징 차원]
    val_top1_best: float


class Classifier(Protocol):
    def classify(self, image_bytes: bytes) -> list[Candidate]: ...


def read_settings(environ: Mapping[str, str]) -> TrainSettings:
    """env에서 경로를 읽음. 필수가 없으면 무엇이 없는지 이름으로 말함"""
    missing = [name for name in (ENV_IMAGE_DIR, ENV_OUT_DIR) if not environ.get(name)]
    if missing:
        raise MissingSettingError(f"env가 없어요: {', '.join(missing)} (envs/example.local.env 참고)")
    return TrainSettings(
        image_dir=Path(environ[ENV_IMAGE_DIR]),
        out_dir=Path(environ[ENV_OUT_DIR]),
        split_path=_optional_path(environ.get(ENV_SPLIT_PATH)),
        deployed_model_path=_optional_path(environ.get(ENV_DEPLOYED_MODEL_PATH)),
        fixed_split_path=_optional_path(environ.get(ENV_FIXED_SPLIT_PATH)),
    )


def check_fixed_split_settings(settings: TrainSettings) -> None:
    """고정 분할로 학습할 때만: 비교할 배포 모델이 있고, 그 파일을 덮어쓰지 않는지 (몇 분 걸리는 특징 추출 전에)"""
    if settings.fixed_split_path is None:
        return
    if settings.deployed_model_path is None:
        raise MissingSettingError(f"env가 없어요: {ENV_DEPLOYED_MODEL_PATH} ({ENV_FIXED_SPLIT_PATH}를 쓸 때 필요)")
    if settings.split_path is not None:
        raise ValueError(f"{ENV_SPLIT_PATH}와 {ENV_FIXED_SPLIT_PATH}는 같이 쓸 수 없어요")
    if not settings.deployed_model_path.is_file():  # 경로는 남기지 않고 env 이름만 말함
        raise ValueError(f"{ENV_DEPLOYED_MODEL_PATH}에 적은 파일이 없어요")
    target = settings.out_dir / CHECKPOINT_NAME
    # 경로 글자가 아니라 파일로 비교 (맥은 대소문자나 한글 자모만 다른 경로도 같은 파일)
    if target.exists() and target.samefile(settings.deployed_model_path):
        raise ValueError(f"{ENV_OUT_DIR}에 저장하면 배포 모델 파일을 덮어써요. 다른 폴더를 주세요")


def _optional_path(value: str | None) -> Path | None:
    return Path(value) if value else None


def is_readable_image(path: Path) -> bool:
    """노트북 5장처럼 PIL verify로 깨진 파일을 거름 (분할 전에)"""
    try:
        with Image.open(path) as image:
            image.verify()
    except Exception:  # verify는 파일 형식마다 다른 예외를 냄
        return False
    return True


def load_backbone(model_id: str, revision: str) -> tuple[Backbone, int]:
    """DINOv3 백본(고정) + 레지스터 토큰 수. revision은 서빙과 같은 config.MEAL_BACKBONE_REVISION"""
    backbone = AutoModel.from_pretrained(model_id, revision=revision).eval()
    for parameter in backbone.parameters():
        parameter.requires_grad = False
    return backbone, int(getattr(backbone.config, "num_register_tokens", 0))


def extract_split_features(
    backbone: Backbone,
    paths: Sequence[Path],
    *,
    img_size: int,
    num_register_tokens: int,
    flip: bool,
    batch_size: int = EXTRACT_BATCH,
) -> SplitFeatures:
    """사진 → 서빙과 같은 decode_image + extract_features. flip이면 정규화된 텐서를 좌우 반전한 특징도 (노트북 8장)

    사진은 한 번만 풀고 원본과 반전을 같이 뽑음. 풀지 못한 사진(MealImageError)은 개수만 셈
    """
    originals: list[torch.Tensor] = []
    flips: list[torch.Tensor] = []
    kept: list[int] = []
    n_failed = 0
    batch: list[torch.Tensor] = []

    def run_batch() -> None:
        pixels = torch.cat(batch)
        originals.append(extract_features(backbone, pixels, num_register_tokens))
        if flip:
            flips.append(extract_features(backbone, torch.flip(pixels, dims=[3]), num_register_tokens))
        batch.clear()

    with torch.inference_mode():
        for position, path in enumerate(paths):
            try:
                batch.append(decode_image(path.read_bytes(), img_size))
            except MealImageError:
                n_failed += 1
                continue
            kept.append(position)
            if len(batch) == batch_size:
                run_batch()
        if batch:
            run_batch()

    # inference_mode 밖에서 합쳐 일반 텐서로 (헤드 학습 때 autograd에 넣을 수 있게)
    features = torch.cat(originals) if originals else torch.empty(0)
    flipped = (torch.cat(flips) if flips else torch.empty(0)) if flip else None
    return SplitFeatures(features=features, flipped=flipped, kept=kept, n_failed=n_failed)


def fit_head(
    x_train: torch.Tensor,
    y_train: torch.Tensor,
    x_val: torch.Tensor,
    y_val: torch.Tensor,
    *,
    n_labels: int,
    config: HeadConfig,
) -> HeadResult:
    """노트북 9장: 학습 특징으로 표준화 → 선형 헤드(AdamW + Cosine + label smoothing) → 검증 정확도 최고 epoch의 헤드

    시드는 이 함수 안에서 줌 (밖에서 백본을 불러오며 쓴 난수와 상관없이 같은 입력이면 같은 결과)
    """
    mu = x_train.mean(dim=0, keepdim=True)
    sd = x_train.std(dim=0, keepdim=True) + config.sd_epsilon
    train_input = (x_train - mu) / sd
    val_input = (x_val - mu) / sd

    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(config.seed)
        head = nn.Linear(train_input.shape[1], n_labels)
        optimizer = torch.optim.AdamW(head.parameters(), lr=config.lr, weight_decay=config.weight_decay)
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=config.epochs)
        criterion = nn.CrossEntropyLoss(label_smoothing=config.label_smoothing)

        best_acc = -1.0  # 검증 정확도가 계속 0이어도 첫 epoch 헤드는 남게
        best_state: dict[str, torch.Tensor] = {}
        for _ in range(config.epochs):
            head.train()
            order = torch.randperm(len(train_input))
            for start in range(0, len(order), config.batch_size):
                rows = order[start : start + config.batch_size]
                loss = criterion(head(train_input[rows]), y_train[rows])
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()
            scheduler.step()

            head.eval()
            with torch.no_grad():
                val_acc = (head(val_input).argmax(dim=1) == y_val).float().mean().item()
            if val_acc > best_acc:
                best_acc = val_acc
                best_state = {name: value.detach().clone() for name, value in head.state_dict().items()}

    return HeadResult(
        weight=best_state["weight"], bias=best_state["bias"], mu=mu, sd=sd, val_top1_best=max(best_acc, 0.0)
    )


def head_from_checkpoint(checkpoint: Checkpoint) -> HeadResult:
    """배포 체크포인트를 같은 계산으로 평가하려고 HeadResult 모양으로 (검증 값은 없음)"""
    return HeadResult(
        weight=checkpoint.head_weight,
        bias=checkpoint.head_bias,
        mu=checkpoint.mu,
        sd=checkpoint.sd,
        val_top1_best=float("nan"),
    )


def predict_top5(head: HeadResult, features: torch.Tensor, labels: list[str]) -> list[list[str]]:
    """서빙 classify()와 같은 계산: (특징 - mu) / sd → 헤드 → softmax → top_candidates 순서"""
    with torch.no_grad():
        logits = ((features - head.mu) / head.sd) @ head.weight.T + head.bias
        probs = logits.softmax(dim=1)
    return [[candidate.model_label for candidate in top_candidates(row.tolist(), labels)] for row in probs]


def compare_existing_foods(
    truths: Sequence[str],
    candidate_top5: Sequence[list[str]],
    deployed_top5: Sequence[list[str]],
    labels: list[str],
    deployed_labels: list[str],
    deployed_sha256: str,
) -> FixedSplitResult:
    """테스트를 배포 모델이 아는 음식과 새 음식으로 나눠 집계. 새 모델은 늘어난 음식 전체에서, 배포 모델은 자기 음식에서 고름"""
    if missing := set(deployed_labels) - set(labels):
        raise RuntimeError(f"배포 모델의 음식 {len(missing)}종이 새 음식 목록에 없어요")
    known = set(deployed_labels)
    existing = [i for i, truth in enumerate(truths) if truth in known]
    new = [i for i, truth in enumerate(truths) if truth not in known]

    def part(positions: list[int], top5: Sequence[list[str]]) -> MealMetrics:
        return summarize([truths[i] for i in positions], [top5[i] for i in positions], labels)

    return FixedSplitResult(
        existing=part(existing, candidate_top5),
        new=part(new, candidate_top5),
        deployed=part(existing, deployed_top5),
        deployed_sha256=deployed_sha256,
    )


def save_checkpoint(path: Path, head: HeadResult, labels: list[str], backbone: BackboneInfo) -> None:
    """서빙 load_checkpoint가 읽는 키 그대로 + backbone_revision (체크포인트와 백본 버전을 묶어 둠)"""
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(
        {
            "head": {"weight": head.weight, "bias": head.bias},
            "mu": head.mu,
            "sd": head.sd,
            "class_names": [unicodedata.normalize("NFC", label) for label in labels],
            "model_id": backbone.model_id,
            "img_size": backbone.img_size,
            "num_register_tokens": backbone.num_register_tokens,
            "backbone_revision": backbone.revision,
        },
        path,
    )


def kept_counts(extracted: dict[str, SplitFeatures]) -> dict[str, int]:
    """분할마다 실제로 특징을 뽑은 사진 수 (풀지 못해 빠진 사진은 세지 않음)"""
    return {name: len(features.kept) for name, features in extracted.items()}


def count_serving_mismatches(classifier: Classifier, paths: Sequence[Path], expected_top1: Sequence[str]) -> int:
    """저장한 체크포인트를 서빙 경로로 다시 읽어 돌렸을 때 1위가 학습 직후와 다른 사진 수"""
    return sum(
        1
        for path, expected in zip(paths, expected_top1, strict=True)
        if classifier.classify(path.read_bytes())[0].model_label != expected
    )


def load_photos(settings: TrainSettings, seed: int) -> tuple[ImageScan, list[str], list[str]]:
    """사진 목록, 비교 키, 분할. 고정 분할을 주면 그대로 쓰고(음식 개수도 그 파일 기준), 없으면 18종을 8:1:1로 나눔"""
    if settings.fixed_split_path is not None:
        saved = read_fixed_split(settings.fixed_split_path)
        n_labels = len({label_of_key(key) for key in saved})
        scan = scan_images(settings.image_dir, is_readable_image, n_labels=n_labels)
        keys = [split_key(path, settings.image_dir) for path in scan.paths]
        split = [saved.get(key, "") for key in keys]  # 파일에 없는 사진은 바로 아래 비교에서 멈춤
        compare_split(dict(zip(keys, split, strict=True)), saved)
        return scan, keys, split

    scan = scan_images(settings.image_dir, is_readable_image)
    split = make_split(scan.label_ids, seed)
    keys = [split_key(path, settings.image_dir) for path in scan.paths]
    if settings.split_path is not None:
        compare_split(dict(zip(keys, split, strict=True)), read_split_csv(settings.split_path))
        logger.info("분할이 split.csv와 같아요 (%d장)", len(keys))
    return scan, keys, split


def log_result(
    test: MealMetrics, deployed: MealMetrics | None, fixed_result: FixedSplitResult | None, run_id: str
) -> None:
    if fixed_result is not None:
        parts = (
            ("기존 음식", fixed_result.existing),
            ("배포 모델", fixed_result.deployed),
            ("새 음식", fixed_result.new),
        )
        for name, part in parts:
            logger.info("%s %d장 top-1 %.4f, top-5 %.4f", name, part.n_images, part.top1, part.top5)
        drops = dropped_foods(fixed_result.existing, fixed_result.deployed)
        logger.info("배포 모델보다 많이 떨어진 음식: %s, MLflow run %s", drops or "없음", run_id)
        return
    baseline = (
        f", 배포 체크포인트 top-1 {deployed.top1:.4f} (차이 {test.top1 - deployed.top1:+.4f})"
        if deployed is not None
        else ""
    )
    logger.info(
        "test top-1 %.4f, top-5 %.4f (노트북 %.3f, %.3f)%s, 서빙 확인 1위 다른 사진 0장, MLflow run %s",
        test.top1,
        test.top5,
        NOTEBOOK_TEST_TOP1,
        NOTEBOOK_TEST_TOP5,
        baseline,
        run_id,
    )


def main() -> None:
    settings = read_settings(os.environ)
    check_fixed_split_settings(settings)
    revision = worker_config.MEAL_BACKBONE_REVISION
    head_config = HeadConfig()

    scan, keys, split = load_photos(settings, head_config.seed)
    data_version = data_fingerprint(
        [(key, name, file_sha256(path)) for key, name, path in zip(keys, split, scan.paths, strict=True)]
    )
    by_split = {name: [i for i, value in enumerate(split) if value == name] for name in SPLIT_NAMES}
    logger.info(
        "사진 %d장 (깨진 사진 %d장 제외), %s",
        len(scan.paths),
        scan.n_unreadable,
        ", ".join(f"{name} {len(by_split[name])}" for name in SPLIT_NAMES),
    )

    backbone, n_registers = load_backbone(MODEL_ID, revision)
    backbone_info = BackboneInfo(
        model_id=MODEL_ID, revision=revision, img_size=IMG_SIZE, num_register_tokens=n_registers
    )
    started = time.perf_counter()
    extracted = {
        name: extract_split_features(
            backbone,
            [scan.paths[i] for i in by_split[name]],
            img_size=IMG_SIZE,
            num_register_tokens=n_registers,
            flip=head_config.flip_aug and name == "train",
        )
        for name in SPLIT_NAMES
    }
    extract_seconds = time.perf_counter() - started
    if extracted["val"].n_failed or extracted["test"].n_failed:
        # 조용히 빼면 테스트 장수가 줄어 노트북·배포 체크포인트와 비교할 수 없음
        raise RuntimeError(f"val {extracted['val'].n_failed}장, test {extracted['test'].n_failed}장을 풀지 못했어요")

    def label_ids_of(name: str) -> torch.Tensor:
        return torch.tensor([scan.label_ids[by_split[name][i]] for i in extracted[name].kept])

    train = extracted["train"]
    y_train = label_ids_of("train")
    x_train = train.features if train.flipped is None else torch.cat([train.features, train.flipped])
    y_train = y_train if train.flipped is None else torch.cat([y_train, y_train])
    head = fit_head(
        x_train, y_train, extracted["val"].features, label_ids_of("val"), n_labels=len(scan.labels), config=head_config
    )

    test_features = extracted["test"].features
    test_truth = [scan.labels[i] for i in label_ids_of("test").tolist()]
    test_top5 = predict_top5(head, test_features, scan.labels)
    test_metrics = summarize(test_truth, test_top5, scan.labels)

    deployed_metrics = None
    fixed_result = None
    if settings.deployed_model_path is not None:
        deployed = load_checkpoint(settings.deployed_model_path)
        if settings.fixed_split_path is None and deployed.class_names != scan.labels:
            raise RuntimeError("라벨 이름이나 순서가 배포 체크포인트와 달라요")
        if (deployed.model_id, deployed.img_size, deployed.num_register_tokens) != (MODEL_ID, IMG_SIZE, n_registers):
            raise RuntimeError("배포 체크포인트의 백본 설정이 달라 같은 특징으로 비교할 수 없어요")
        deployed_top5 = predict_top5(head_from_checkpoint(deployed), test_features, deployed.class_names)
        if settings.fixed_split_path is None:
            deployed_metrics = summarize(test_truth, deployed_top5, scan.labels)
        else:
            fixed_result = compare_existing_foods(
                test_truth,
                test_top5,
                deployed_top5,
                scan.labels,
                deployed.class_names,
                file_sha256(settings.deployed_model_path),
            )

    checkpoint_path = settings.out_dir / CHECKPOINT_NAME
    save_checkpoint(checkpoint_path, head, scan.labels, backbone_info)

    classifier = load_classifier(checkpoint_path, revision)
    test_paths = [scan.paths[by_split["test"][i]] for i in extracted["test"].kept]
    mismatches = count_serving_mismatches(classifier, test_paths, [top5[0] for top5 in test_top5])
    if mismatches:
        raise RuntimeError(f"서빙 경로로 다시 읽으니 1위가 다른 사진이 {mismatches}장 있어요 (저장·불러오기 확인)")

    record = run_record(
        head=head_config,
        backbone=backbone_info,
        split_counts=kept_counts(extracted),
        n_unreadable=scan.n_unreadable + train.n_failed,
        data_version=data_version,
        val_top1_best=head.val_top1_best,
        test=test_metrics,
        deployed=deployed_metrics,
        extract_seconds=extract_seconds,
        num_threads=torch.get_num_threads(),
        package_versions={
            "torch": torch.__version__,
            "transformers": transformers.__version__,
            "pillow": PIL.__version__,
        },
    )
    if fixed_result is not None:
        record = fixed_split_record(record, fixed_result)
    setup_mlflow(EXPERIMENT)
    with mlflow.start_run(run_name=record.tags["model_version"]) as run:
        mlflow.log_params(record.params)
        mlflow.set_tags(record.tags)
        mlflow.log_metrics(record.metrics)
        mlflow.log_dict(record.summary, METRICS_ARTIFACT)
        mlflow.log_artifact(str(checkpoint_path))

    log_result(test_metrics, deployed_metrics, fixed_result, run.info.run_id)


if __name__ == "__main__":
    main()
