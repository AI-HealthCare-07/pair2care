"""식단 분류(food-cls) 학습 데이터: 사진 폴더 스캔, 분할, 지표. torch·PIL 없이 도는 순수 함수만.

학습 노트북(food18_dinov3_linear_probe v0.7, Colab) 5·6장을 레포로 옮긴 것.
torch가 필요한 특징 추출과 헤드 학습은 ml/meal_train.py. 이 파일은 CI test-ml(app + ml 그룹)에서 테스트됨.

원본 사진은 레포에 넣지 않음 (Kaggle "Korean Food Categories", 라이선스 Unknown, ml/README.md)
"""

import csv
import hashlib
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Final

import numpy as np
from sklearn.model_selection import train_test_split

from ai_worker.tasks.meal_candidates import TOP_K  # 서빙 후보 수 (torch 없는 파일)

N_LABELS: Final = 18
SEED: Final = 42  # 노트북 2장
# split.csv의 split 열 값 (노트북 6장)
SPLIT_NAMES: Final = ("train", "val", "test")
HOLDOUT_SIZE: Final = 0.2  # train 8 : (val + test) 2
TEST_SHARE_OF_HOLDOUT: Final = 0.5  # 나머지 2를 val 1 : test 1
SPLIT_CSV_COLUMNS: Final = ("path", "label", "split")
N_CONFUSED_PAIRS: Final = 5  # 헷갈린 쌍은 많은 순 5개만 기록
DEVICE: Final = "cpu"  # 워커와 같은 조건 (노트북은 Colab GPU float16)
# 노트북 체크포인트 food-cls-v1과 구분하는 MLflow 이름. 12/8 결정으로 이 결과를 food-cls-v2로 배포함
CANDIDATE_VERSION: Final = "food-cls-v2-candidate"
# 저장된 분할(MEAL_FIXED_SPLIT_PATH)로 음식을 늘려 학습한 결과의 MLflow 이름
FIXED_SPLIT_VERSION: Final = "food-cls-v3-candidate"
MIN_DROPPED_HITS: Final = 4  # 기존 음식이 배포 모델보다 이만큼 이상 덜 맞히면 "떨어진 음식"으로 기록
SOURCE_NOTEBOOK: Final = "food18_dinov3_linear_probe v0.7 (2·5·6·7·8·9·10·12장)"
# 노트북과 같은 확장자 (bmp 포함: train에 2장 있음, 빼면 5,383장이 안 맞음)
IMAGE_EXTENSIONS: Final = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp"})
# 맥이 zip이나 외장 디스크에 만드는 AppleDouble 파일 (사진 아님, Colab에선 압축 풀 때 뺌)
APPLE_DOUBLE_PREFIX: Final = "._"


@dataclass(frozen=True)
class ImageScan:
    labels: list[str]  # 라벨 순서 = 체크포인트 class_names (NFC)
    paths: list[Path]
    label_ids: list[int]  # paths와 같은 순서, labels의 번호
    n_unreadable: int  # is_readable이 거른 사진 수 (파일 이름은 남기지 않음)


def scan_images(image_dir: Path, is_readable: Callable[[Path], bool], *, n_labels: int = N_LABELS) -> ImageScan:
    """<음식 이름>/ 폴더들 → 사진 목록. 순서는 노트북과 같게 (같아야 분할이 같음)

    라벨 = 하위 폴더 이름 정렬, 폴더마다 rglob 결과를 Path로 정렬.
    is_readable은 밖에서 넘김 (학습 스크립트가 PIL verify를 넘김, 노트북처럼 분할 전에 거름)
    """
    folders = sorted((path for path in image_dir.iterdir() if path.is_dir()), key=lambda path: _nfc(path.name))
    labels = [_nfc(folder.name) for folder in folders]
    if len(labels) != n_labels:
        raise ValueError(f"음식 폴더가 {len(labels)}개예요 ({n_labels}개여야 해요)")

    paths: list[Path] = []
    label_ids: list[int] = []
    n_unreadable = 0
    for label_id, folder in enumerate(folders):
        for path in sorted(folder.rglob("*")):
            if not is_image_file(path):
                continue
            if not is_readable(path):
                n_unreadable += 1
                continue
            paths.append(path)
            label_ids.append(label_id)
    return ImageScan(labels=labels, paths=paths, label_ids=label_ids, n_unreadable=n_unreadable)


def make_split(label_ids: list[int], seed: int = SEED) -> list[str]:
    """사진마다 train/val/test. 노트북 6장과 같은 호출 순서와 인자 (같은 목록이면 같은 분할)"""
    labels = np.asarray(label_ids)
    index = np.arange(len(labels))
    train_index, holdout_index = train_test_split(index, test_size=HOLDOUT_SIZE, stratify=labels, random_state=seed)
    val_index, test_index = train_test_split(
        holdout_index, test_size=TEST_SHARE_OF_HOLDOUT, stratify=labels[holdout_index], random_state=seed
    )
    split = [""] * len(labels)
    for name, part in zip(SPLIT_NAMES, (train_index, val_index, test_index), strict=True):
        for position in part:
            split[int(position)] = name
    return split


def split_key(path: Path, image_dir: Path) -> str:
    """분할 비교 키 = 사진 폴더 기준 상대경로 ("음식 이름/…/파일 이름", NFC)"""
    return _nfc(path.relative_to(image_dir).as_posix())


def read_split_csv(path: Path) -> dict[str, str]:
    """노트북이 저장한 split.csv(path,label,split, BOM) → {비교 키: split}"""
    return dict(_read_split_rows(path))


def read_fixed_split(path: Path) -> dict[str, str]:
    """다시 섞지 않고 그대로 쓸 split.csv → {비교 키: split}. 잘못된 줄이 있으면 개수만 말하고 멈춤"""
    rows = _read_split_rows(path)
    saved = dict(rows)
    if n_repeated := len(rows) - len(saved):
        raise ValueError(f"split.csv에 두 번 적힌 사진 {n_repeated}장이 있어요")
    if n_unknown := sum(split not in SPLIT_NAMES for split in saved.values()):
        raise ValueError(f"split.csv에 분할 이름이 잘못된 사진 {n_unknown}장이 있어요")
    splits_by_label: defaultdict[str, set[str]] = defaultdict(set)
    for key, split in saved.items():
        splits_by_label[label_of_key(key)].add(split)
    n_incomplete = sum(splits != set(SPLIT_NAMES) for splits in splits_by_label.values())
    if n_incomplete or not saved:
        raise ValueError(f"split.csv에 사진이 없거나 train, val, test 중 빈 분할이 있는 음식 {n_incomplete}종이 있어요")
    return saved


def label_of_key(key: str) -> str:
    return key.split("/", 1)[0]


def _read_split_rows(path: Path) -> list[tuple[str, str]]:
    """path 열은 Colab 절대경로라서 라벨 폴더(/<label>/)부터 잘라 split_key와 같은 모양으로 맞춤"""
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not set(SPLIT_CSV_COLUMNS) <= set(reader.fieldnames or []):
            raise ValueError(f"split.csv에 {', '.join(SPLIT_CSV_COLUMNS)} 열이 있어야 해요")
        return [(_saved_key(row["path"], row["label"]), row["split"].strip()) for row in reader]


def _saved_key(saved_path: str, label: str) -> str:
    saved_path, label = _nfc(saved_path), _nfc(label)
    marker = f"/{label}/"
    start = saved_path.find(marker)
    if start < 0:
        raise ValueError("split.csv의 path에 label 폴더가 없어요")
    return saved_path[start + 1 :]


def compare_split(made: dict[str, str], saved: dict[str, str]) -> None:
    """다시 만든 분할이 split.csv와 같은지. 다르면 개수만 말함 (파일 이름은 남기지 않음)"""
    only_made = made.keys() - saved.keys()
    only_saved = saved.keys() - made.keys()
    changed = sum(1 for key in made.keys() & saved.keys() if made[key] != saved[key])
    if only_made or only_saved or changed:
        raise ValueError(
            f"분할이 split.csv와 달라요: split.csv에 없는 사진 {len(only_made)}장, "
            f"폴더에 없는 사진 {len(only_saved)}장, 분할이 다른 사진 {changed}장"
        )


@dataclass(frozen=True)
class MealMetrics:
    n_images: int
    top1: float
    top5: float
    per_label: dict[str, dict[str, float]]  # 라벨 → {"n": 장수, "top1": 정확도}
    confused_pairs: list[tuple[str, str, int]]  # (정답, 1위 예측, 장수), 많은 순


def summarize(true_labels: list[str], top5_labels: list[list[str]], labels: list[str]) -> MealMetrics:
    """정답과 top-5 예측 이름(확률 높은 순) → 집계 지표. 사진별 결과는 돌려주지 않음"""
    if not true_labels:
        raise ValueError("평가할 사진이 비어 있어요")
    if len(true_labels) != len(top5_labels):
        raise ValueError(f"정답 {len(true_labels)}개와 예측 {len(top5_labels)}개의 개수가 달라요")
    if unknown := set(true_labels) - set(labels):
        raise ValueError(f"라벨 목록에 없는 정답이 {len(unknown)}종 있어요")

    correct: Counter[str] = Counter()
    seen: Counter[str] = Counter()
    confused: Counter[tuple[str, str]] = Counter()
    n_top5 = 0
    for truth, predictions in zip(true_labels, top5_labels, strict=True):
        seen[truth] += 1
        top5 = predictions[:TOP_K]
        n_top5 += truth in top5
        if top5 and top5[0] == truth:
            correct[truth] += 1
        elif top5:
            confused[(truth, top5[0])] += 1

    n_images = len(true_labels)
    per_label = {label: {"n": seen[label], "top1": correct[label] / seen[label]} for label in labels if seen[label]}
    pairs = sorted(confused.items(), key=lambda item: (-item[1], item[0]))[:N_CONFUSED_PAIRS]
    return MealMetrics(
        n_images=n_images,
        top1=sum(correct.values()) / n_images,
        top5=n_top5 / n_images,
        per_label=per_label,
        confused_pairs=[(truth, predicted, count) for (truth, predicted), count in pairs],
    )


@dataclass(frozen=True)
class HeadConfig:
    """선형 헤드 학습 값 (노트북 2·9장 그대로)"""

    seed: int = SEED
    epochs: int = 100
    lr: float = 1e-3
    weight_decay: float = 1e-2
    label_smoothing: float = 0.1
    batch_size: int = 256
    flip_aug: bool = True  # 학습 사진을 좌우 반전한 특징도 같이 씀
    sd_epsilon: float = 1e-6  # 표준화할 때 0으로 나누지 않게


@dataclass(frozen=True)
class BackboneInfo:
    model_id: str
    revision: str
    img_size: int
    num_register_tokens: int


@dataclass(frozen=True)
class RunRecord:
    params: dict[str, str | int | float | bool]
    tags: dict[str, str]
    metrics: dict[str, float]
    summary: dict[str, Any]  # log_dict로 올릴 음식별 top-1, 헷갈린 쌍 (이름과 개수만)


def data_fingerprint(entries: list[tuple[str, str, str]]) -> str:
    """(split_key, split, 파일 sha256) 목록 → 해시 하나 = 데이터 버전 (파일, 분할, 내용 중 하나라도 바뀌면 달라짐)"""
    digest = hashlib.sha256()
    for key, split, file_hash in sorted(entries):
        digest.update(f"{key}\t{split}\t{file_hash}\n".encode())
    return digest.hexdigest()


def run_record(
    *,
    head: HeadConfig,
    backbone: BackboneInfo,
    split_counts: dict[str, int],
    n_unreadable: int,
    data_version: str,
    val_top1_best: float,
    test: MealMetrics,
    deployed: MealMetrics | None,
    extract_seconds: float,
    num_threads: int,
    package_versions: dict[str, str],
) -> RunRecord:
    """MLflow에 남길 값. 경로와 사진 파일 이름은 받지도 않음 (개수, 해시, 음식 이름별 집계만)"""
    params: dict[str, str | int | float | bool] = {
        **asdict(head),
        "model_id": backbone.model_id,
        "backbone_revision": backbone.revision,
        "img_size": backbone.img_size,
        "num_register_tokens": backbone.num_register_tokens,
        "device": DEVICE,
        "torch_num_threads": num_threads,
        **{f"n_{name}": split_counts[name] for name in SPLIT_NAMES},
    }
    tags = {
        "model_version": CANDIDATE_VERSION,
        "data_version": data_version,
        "n_unreadable": str(n_unreadable),
        "source_notebook": SOURCE_NOTEBOOK,
        **{f"{name}_version": version for name, version in package_versions.items()},
    }
    metrics = {
        "val_top1_best": val_top1_best,
        "test_top1": test.top1,
        "test_top5": test.top5,
        "extract_seconds": extract_seconds,
    }
    if deployed is not None:
        metrics |= {
            "deployed_test_top1": deployed.top1,
            "deployed_test_top5": deployed.top5,
            "test_top1_minus_deployed": test.top1 - deployed.top1,
        }
    summary = {
        "per_label": test.per_label,
        "confused_pairs": [list(pair) for pair in test.confused_pairs],
    }
    return RunRecord(params=params, tags=tags, metrics=metrics, summary=summary)


@dataclass(frozen=True)
class FixedSplitResult:
    """음식을 늘린 모델의 테스트 결과를 기존 음식과 새 음식으로 나눈 것. deployed는 같은 기존 음식 사진으로 잰 배포 모델"""

    existing: MealMetrics
    new: MealMetrics
    deployed: MealMetrics
    deployed_sha256: str


def dropped_foods(candidate: MealMetrics, deployed: MealMetrics) -> dict[str, int]:
    """배포 모델보다 MIN_DROPPED_HITS장 이상 덜 맞힌 음식 → 줄어든 장수"""
    drops = {label: _hits(deployed, label) - _hits(candidate, label) for label in deployed.per_label}
    return {label: drop for label, drop in drops.items() if drop >= MIN_DROPPED_HITS}


def _hits(metrics: MealMetrics, label: str) -> int:
    food = metrics.per_label[label]
    return round(food["top1"] * food["n"])


def fixed_split_record(record: RunRecord, result: FixedSplitResult) -> RunRecord:
    """run_record 결과에 기존 음식과 새 음식 점수를 나눠 넣음.

    전체 점수는 all_test_*로 이름을 바꿈: 18종 실행의 test_top1(539장)과 사진이 달라 같은 이름이면 잘못 비교함
    """
    metrics = {f"all_{name}" if name in ("test_top1", "test_top5") else name: v for name, v in record.metrics.items()}
    for prefix, part in (
        ("existing", result.existing),
        ("new", result.new),
        ("deployed_existing", result.deployed),
    ):
        metrics |= {f"{prefix}_test_top1": part.top1, f"{prefix}_test_top5": part.top5}
    metrics["existing_test_top1_minus_deployed"] = result.existing.top1 - result.deployed.top1
    return replace(
        record,
        params={**record.params, "n_existing_test": result.existing.n_images, "n_new_test": result.new.n_images},
        tags={
            **record.tags,
            "model_version": FIXED_SPLIT_VERSION,
            "deployed_model_sha256": result.deployed_sha256,
        },
        metrics=metrics,
        summary={
            **record.summary,
            "deployed_per_label": result.deployed.per_label,
            "dropped_foods": dropped_foods(result.existing, result.deployed),
        },
    )


def is_image_file(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS and not path.name.startswith(APPLE_DOUBLE_PREFIX)


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)
