"""ml/meal_train.py 식단 분류 학습 (가짜 백본과 가짜 사진, 실제 DINOv3·학습 사진 없음).

- torch·transformers(ai 그룹)와 mlflow·pyreadstat(ml 그룹)이 없으면 통째로 건너뜀 (CI test 작업은 app 그룹만)
- 맥: uv run --group ai --group app --group ml python -m pytest ai_worker/tests/test_meal_train.py -rs --noconftest
"""

import unicodedata
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("torch")
pytest.importorskip("transformers")
pytest.importorskip("mlflow")
pytest.importorskip("pyreadstat")
pytest.importorskip("sklearn")

import torch  # noqa: E402
from PIL import Image  # noqa: E402

from ai_worker.tasks.meal_candidates import Candidate  # noqa: E402
from ai_worker.tasks.meal_classify import load_checkpoint  # noqa: E402
from ml.meal_data import BackboneInfo, HeadConfig  # noqa: E402
from ml.meal_train import (  # noqa: E402
    HeadResult,
    MissingSettingError,
    SplitFeatures,
    count_serving_mismatches,
    extract_split_features,
    fit_head,
    is_readable_image,
    kept_counts,
    predict_top5,
    read_settings,
    save_checkpoint,
)

IMG_SIZE = 8
REGISTERS = 1
WIDTH = 4  # 가짜 백본 차원 → 특징 8


@pytest.fixture(autouse=True)
def single_torch_thread() -> Iterator[None]:
    """torch 계산을 스레드 1개로 (끝나면 원래대로).

    맥에서 전체 테스트(push 훅)를 돌리면 app/tests/ml_training이 xgboost·sklearn을 torch보다 먼저 불러와
    OpenMP 런타임이 두 개가 됨 → 여러 스레드로 헤드를 학습할 때 세그폴트. 가짜 데이터라 스레드 1개면 충분
    """
    original = torch.get_num_threads()
    torch.set_num_threads(1)
    yield
    torch.set_num_threads(original)


class FakeBackbone:
    """첫 채널 맨 윗줄 8칸을 토큰 4개 × 2차원으로 펴서 돌려줌 → 좌우 반전하면 특징이 달라짐. 호출 상태를 기록"""

    def __init__(self) -> None:
        self.calls: list[tuple[bool, bool]] = []  # (inference_mode였나, grad가 켜져 있었나)

    def eval(self) -> "FakeBackbone":
        return self

    def __call__(self, *, pixel_values: torch.Tensor) -> SimpleNamespace:
        self.calls.append((torch.is_inference_mode_enabled(), torch.is_grad_enabled()))
        row = pixel_values[:, 0, 0, :]  # [B, 8]
        tokens = torch.cat([row, row], dim=1).reshape(len(pixel_values), 4, WIDTH)  # CLS 1 + 레지스터 1 + 패치 2
        return SimpleNamespace(last_hidden_state=tokens, pooler_output=None)


def _image_file(path: Path, left: tuple[int, int, int], right: tuple[int, int, int]) -> Path:
    """왼쪽 절반과 오른쪽 절반 색이 다른 사진 (좌우 반전하면 달라짐)"""
    image = Image.new("RGB", (16, 16), left)
    image.paste(Image.new("RGB", (8, 16), right), (8, 0))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG")
    return path


def test_is_readable_image(tmp_path: Path) -> None:
    good = _image_file(tmp_path / "good.png", (255, 0, 0), (0, 0, 255))
    broken = tmp_path / "broken.jpg"
    broken.write_bytes(b"not an image")

    assert is_readable_image(good)
    assert not is_readable_image(broken)


def test_extract_split_features_flips_without_grad_and_counts_broken(tmp_path: Path) -> None:
    paths = [
        _image_file(tmp_path / "a.png", (255, 0, 0), (0, 0, 255)),
        _image_file(tmp_path / "b.png", (0, 255, 0), (255, 255, 0)),
    ]
    broken = tmp_path / "c.jpg"
    broken.write_bytes(b"not an image")
    backbone = FakeBackbone()

    result = extract_split_features(
        backbone, [paths[0], broken, paths[1]], img_size=IMG_SIZE, num_register_tokens=REGISTERS, flip=True
    )

    assert result.kept == [0, 2]  # 깨진 사진은 빼고 몇 번째였는지 기록
    assert result.n_failed == 1
    assert tuple(result.features.shape) == (2, WIDTH * 2)
    assert result.flipped is not None and result.flipped.shape == result.features.shape
    assert not torch.equal(result.features, result.flipped)
    assert not result.features.requires_grad
    assert backbone.calls and all(inference and not grad for inference, grad in backbone.calls)


def test_extract_split_features_without_flip(tmp_path: Path) -> None:
    path = _image_file(tmp_path / "a.png", (255, 0, 0), (0, 0, 255))

    result = extract_split_features(
        FakeBackbone(), [path], img_size=IMG_SIZE, num_register_tokens=REGISTERS, flip=False
    )

    assert result.flipped is None
    assert result.n_failed == 0


def _separable(n_per_label: int, seed: int) -> tuple[torch.Tensor, torch.Tensor]:
    """라벨마다 다른 축이 큰 특징 3종 (선형으로 잘 나뉨)"""
    generator = torch.Generator().manual_seed(seed)
    labels = torch.arange(3).repeat_interleave(n_per_label)
    features = torch.randn(len(labels), 6, generator=generator) * 0.1
    features[torch.arange(len(labels)), labels] += 3.0
    return features, labels


def test_fit_head_learns_separable_features_and_is_repeatable() -> None:
    x_train, y_train = _separable(20, seed=0)
    x_val, y_val = _separable(5, seed=1)
    config = HeadConfig(epochs=30, lr=0.1)  # 가짜 60장은 epoch마다 한 걸음뿐이라 lr을 키움

    first = fit_head(x_train, y_train, x_val, y_val, n_labels=3, config=config)
    second = fit_head(x_train, y_train, x_val, y_val, n_labels=3, config=config)

    assert first.val_top1_best == 1.0
    assert tuple(first.weight.shape) == (3, 6)
    assert tuple(first.mu.shape) == (1, 6) and tuple(first.sd.shape) == (1, 6)  # 노트북처럼 [1, D]로 저장
    # 함수 안에서 시드를 주므로 밖의 난수 상태와 상관없이 같은 결과
    torch.rand(10)
    assert torch.equal(first.weight, second.weight) and torch.equal(first.bias, second.bias)


def test_fit_head_keeps_a_head_when_val_is_always_wrong() -> None:
    x_train, y_train = _separable(20, seed=0)
    x_val, y_val = _separable(5, seed=1)
    wrong_val = (y_val + 1) % 3  # 검증 정답을 일부러 틀리게 → 정확도가 계속 0이어도 헤드는 남아야 함

    result = fit_head(x_train, y_train, x_val, wrong_val, n_labels=3, config=HeadConfig(epochs=3))

    assert result.val_top1_best == 0.0
    assert result.weight is not None


def _head(n_labels: int = 3, dim: int = 6) -> HeadResult:
    weight = torch.zeros(n_labels, dim)
    for label in range(n_labels):
        weight[label, label] = 1.0
    return HeadResult(
        weight=weight, bias=torch.zeros(n_labels), mu=torch.zeros(1, dim), sd=torch.ones(1, dim), val_top1_best=1.0
    )


def test_predict_top5_orders_like_serving() -> None:
    features = torch.tensor([[0.0, 3.0, 1.0, 0.0, 0.0, 0.0]])

    assert predict_top5(_head(), features, ["갈비탕", "냉면", "감자탕"]) == [["냉면", "감자탕", "갈비탕"]]


def test_save_checkpoint_is_readable_by_serving(tmp_path: Path) -> None:
    labels = [unicodedata.normalize("NFD", "갈비탕"), "냉면", "감자탕"]
    backbone = BackboneInfo(model_id="fake/backbone", revision="a" * 40, img_size=IMG_SIZE, num_register_tokens=1)
    path = tmp_path / "out" / "linear_head.pt"

    save_checkpoint(path, _head(dim=8), labels, backbone)

    checkpoint = load_checkpoint(path)
    assert checkpoint.class_names == ["갈비탕", "냉면", "감자탕"]  # NFC로 저장
    assert (checkpoint.model_id, checkpoint.img_size, checkpoint.num_register_tokens) == ("fake/backbone", 8, 1)
    saved = torch.load(path, map_location="cpu", weights_only=True)
    assert saved["backbone_revision"] == "a" * 40


def test_read_settings_names_missing_env(tmp_path: Path) -> None:
    with pytest.raises(MissingSettingError, match="MEAL_IMAGE_DIR, MEAL_TRAIN_OUT_DIR"):
        read_settings({})

    settings = read_settings({"MEAL_IMAGE_DIR": str(tmp_path), "MEAL_TRAIN_OUT_DIR": str(tmp_path / "out")})
    assert settings.image_dir == tmp_path
    assert settings.split_path is None and settings.deployed_model_path is None


class FakeClassifier:
    def __init__(self, answers: dict[bytes, str]) -> None:
        self.answers = answers

    def classify(self, image_bytes: bytes) -> list[Candidate]:
        return [Candidate(self.answers[image_bytes], 0.9)]


def test_count_serving_mismatches(tmp_path: Path) -> None:
    paths = []
    for name in ("a", "b", "c"):
        path = tmp_path / f"{name}.jpg"
        path.write_bytes(name.encode())
        paths.append(path)
    classifier = FakeClassifier({b"a": "갈비탕", b"b": "냉면", b"c": "냉면"})

    assert count_serving_mismatches(classifier, paths, ["갈비탕", "냉면", "냉면"]) == 0
    assert count_serving_mismatches(classifier, paths, ["갈비탕", "냉면", "감자탕"]) == 1


def test_kept_counts_excludes_images_that_failed_to_decode() -> None:
    def split_of(kept: list[int], n_failed: int) -> SplitFeatures:
        return SplitFeatures(features=torch.zeros(len(kept), 2), flipped=None, kept=kept, n_failed=n_failed)

    extracted = {"train": split_of([0, 2], 1), "val": split_of([0], 0), "test": split_of([0, 1], 0)}

    assert kept_counts(extracted) == {"train": 2, "val": 1, "test": 2}
