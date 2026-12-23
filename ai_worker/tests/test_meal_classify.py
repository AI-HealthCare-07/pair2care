"""식단 사진 분류 (ai_worker/tasks/meal_classify.py) 테스트.

- torch, transformers가 없으면(서버 그룹만 깔린 CI) 이 파일은 통째로 건너뜀. 후보 고르기는 test_meal_candidates.py
- 로컬: `uv run --group ai --group app python -m pytest ai_worker/tests/test_meal_classify.py -rs --noconftest`
- 작은 가짜 체크포인트와 가짜 백본으로 체크포인트 검사, 특징, 전처리, 순위를 확인
- 실제 모델 테스트 하나: MEAL_MODEL_PATH 파일과 MEAL_TEST_IMAGE 사진이 있을 때만 (없으면 건너뜀).
  DINOv3 백본은 HF_TOKEN 또는 HF_HOME 캐시가 필요. 학습 사진은 라이선스 때문에 레포에 넣지 않아서 경로로 받음
    MEAL_MODEL_PATH=…/linear_head.pt MEAL_TEST_IMAGE=…/육개장/xxx.jpg MEAL_TEST_LABEL=육개장 \
      uv run --group ai --group app python -m pytest ai_worker/tests/test_meal_classify.py -k real -rs --noconftest
"""

import io
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("torch")
pytest.importorskip("transformers")

import torch  # noqa: E402
from PIL import Image  # noqa: E402

from ai_worker.core.config import Config  # noqa: E402
from ai_worker.tasks import meal_classify  # noqa: E402
from ai_worker.tasks.meal_candidates import Candidate  # noqa: E402
from ai_worker.tasks.meal_classify import (  # noqa: E402
    IMAGE_MEAN,
    IMAGE_STD,
    MealClassifier,
    MealImageError,
    MealModelError,
    decode_image,
    extract_features,
    load_checkpoint,
    load_classifier,
)
from ai_worker.tasks.meal_food_gate import FoodGate  # noqa: E402

# ── 가짜 체크포인트, 가짜 백본 ──

HIDDEN = 4  # 가짜 백본 차원 → 헤드 입력 8 (진짜는 384 → 768)
REGISTERS = 2
LABELS = ["간장게장", "갈비탕", "감자탕"]


def _checkpoint(**override):
    weight = torch.zeros(len(LABELS), HIDDEN * 2)
    weight[0, 0] = 1.0  # CLS 첫 칸이 크면 간장게장
    weight[1, HIDDEN] = 1.0  # 패치 평균 첫 칸이 크면 갈비탕
    data = {
        "head": {"weight": weight, "bias": torch.zeros(len(LABELS))},
        "mu": torch.zeros(1, HIDDEN * 2),
        "sd": torch.ones(1, HIDDEN * 2),
        "class_names": list(LABELS),
        "model_id": "fake/backbone",
        "img_size": 32,
        "num_register_tokens": REGISTERS,
    }
    data.update(override)
    return data


def _save(tmp_path: Path, data) -> Path:
    path = tmp_path / "linear_head.pt"
    torch.save(data, path)
    return path


def _jpeg(color=(200, 80, 40), size=(64, 48), exif_orientation: int | None = None) -> bytes:
    image = Image.new("RGB", size, color)
    buffer = io.BytesIO()
    if exif_orientation is None:
        image.save(buffer, format="JPEG")
    else:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation  # Orientation
        image.save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


def _png(color=(200, 80, 40), size=(64, 48)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


class FakeBackbone:
    """토큰 = CLS 1개 + 레지스터 REGISTERS개 + 패치 3개. 정해 둔 hidden을 돌려주고 받은 입력을 기록"""

    def __init__(self, cls, registers, patches, pooled=None) -> None:
        self.hidden = torch.tensor([[cls, *registers, *patches]], dtype=torch.float32)
        self.pooled = None if pooled is None else torch.tensor([pooled], dtype=torch.float32)
        self.seen: list = []

    def __call__(self, *, pixel_values):
        self.seen.append(pixel_values)
        return SimpleNamespace(last_hidden_state=self.hidden, pooler_output=self.pooled)


def test_load_checkpoint_reads_notebook_bundle(tmp_path: Path) -> None:
    ckpt = load_checkpoint(_save(tmp_path, _checkpoint()))
    assert ckpt.class_names == LABELS
    assert tuple(ckpt.head_weight.shape) == (3, 8)
    assert ckpt.mu.shape == (8,)  # 노트북은 [1, 768]로 저장 → 한 줄로 펴서 씀
    assert (ckpt.img_size, ckpt.num_register_tokens, ckpt.model_id) == (32, REGISTERS, "fake/backbone")


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"mu": None}, "없는 키"),
        ({"class_names": ["간장게장", "갈비탕"]}, "라벨 2개"),
        ({"class_names": ["간장게장", "갈비탕", "갈비탕"]}, "같은 이름"),
        ({"head": {"weight": [[1.0]]}}, "weight·bias"),
    ],
)
def test_load_checkpoint_rejects_wrong_shape(tmp_path: Path, override, message) -> None:
    with pytest.raises(MealModelError, match=message):
        load_checkpoint(_save(tmp_path, _checkpoint(**override)))


def test_load_checkpoint_rejects_mu_size_and_zero_sd(tmp_path: Path) -> None:
    with pytest.raises(MealModelError, match="mu"):
        load_checkpoint(_save(tmp_path, _checkpoint(mu=torch.zeros(5))))
    with pytest.raises(MealModelError, match="sd에 0"):
        load_checkpoint(_save(tmp_path, _checkpoint(sd=torch.zeros(8))))


def _with_bad_value(name: str, bad: float) -> dict:
    """체크포인트의 name 텐서 첫 칸만 bad(NaN·inf)로 바꿈"""
    data = _checkpoint()
    if name in ("weight", "bias"):
        tensor = data["head"][name].clone()
        tensor.view(-1)[0] = bad
        data["head"] = {**data["head"], name: tensor}
    else:
        tensor = data[name].clone()
        tensor.view(-1)[0] = bad
        data[name] = tensor
    return data


@pytest.mark.parametrize("name", ["weight", "bias", "mu", "sd"])
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_load_checkpoint_rejects_non_finite(tmp_path: Path, name: str, bad: float) -> None:
    # NaN·inf가 통과하면 정상 사진에도 score가 NaN으로 나옴 → 워커 시작 때 막음
    with pytest.raises(MealModelError, match=f"{name}에 NaN이나 inf"):
        load_checkpoint(_save(tmp_path, _with_bad_value(name, bad)))


def test_load_checkpoint_missing_file(tmp_path: Path) -> None:
    with pytest.raises(MealModelError, match="파일이 없어요"):
        load_checkpoint(tmp_path / "nope.pt")


def test_extract_features_skips_register_tokens() -> None:
    backbone = FakeBackbone(
        cls=[1, 2, 3, 4],
        registers=[[1000, 1000, 1000, 1000]] * REGISTERS,  # 섞이면 평균이 크게 틀어짐
        patches=[[0, 0, 0, 0], [2, 2, 2, 2], [4, 4, 4, 4]],
    )
    features = extract_features(backbone, torch.zeros(1, 3, 32, 32), REGISTERS)
    assert features.tolist() == [[1, 2, 3, 4, 2, 2, 2, 2]]


def test_extract_features_prefers_pooler_output() -> None:
    backbone = FakeBackbone(cls=[1, 1, 1, 1], registers=[[0] * 4] * REGISTERS, patches=[[0] * 4], pooled=[9, 9, 9, 9])
    assert extract_features(backbone, torch.zeros(1, 3, 32, 32), REGISTERS)[0, :4].tolist() == [9, 9, 9, 9]


def test_decode_image_matches_training_transform() -> None:
    pixels = decode_image(_jpeg(color=(255, 255, 255)), 32)
    assert tuple(pixels.shape) == (1, 3, 32, 32)
    # 흰색 = (1 - 평균) / 표준편차
    expected = torch.tensor([(1 - m) / s for m, s in zip(IMAGE_MEAN, IMAGE_STD, strict=True)])
    assert torch.allclose(pixels[0, :, 0, 0], expected, atol=1e-5)


def test_decode_image_applies_exif_orientation() -> None:
    # 왼쪽 반은 빨강, 오른쪽 반은 파랑인 가로 사진 + "90도 돌려 보기"(6) → 세로로 서야 함
    image = Image.new("RGB", (64, 32), (255, 0, 0))
    image.paste((0, 0, 255), (32, 0, 64, 32))
    exif = Image.Exif()
    exif[0x0112] = 6
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", exif=exif)
    pixels = decode_image(buffer.getvalue(), 32)
    top, bottom = pixels[0, :, 2, 16], pixels[0, :, 29, 16]
    # 돌린 뒤엔 위·아래로 색이 나뉨 (돌리지 않았으면 위·아래가 같은 색)
    assert not bool((top - bottom).abs().lt(0.5).all())


def test_decode_image_broken_bytes() -> None:
    with pytest.raises(MealImageError):
        decode_image(b"not an image", 32)


def test_decode_image_rejects_too_many_pixels(monkeypatch: pytest.MonkeyPatch) -> None:
    # 진짜 상한(6,000만)짜리 사진을 만들지 않고 상한을 낮춰서 확인. 64×48 = 3,072픽셀
    monkeypatch.setattr(meal_classify, "MAX_IMAGE_PIXELS", 64 * 48 - 1)
    with pytest.raises(MealImageError, match="너무 커요"):
        decode_image(_png(size=(64, 48)), 32)
    monkeypatch.setattr(meal_classify, "MAX_IMAGE_PIXELS", 64 * 48)
    assert tuple(decode_image(_png(size=(64, 48)), 32).shape) == (1, 3, 32, 32)  # 딱 상한이면 통과


def test_decode_image_decompression_bomb_is_image_error(monkeypatch: pytest.MonkeyPatch) -> None:
    # Pillow는 MAX_IMAGE_PIXELS의 2배가 넘으면 열 때 DecompressionBombError(OSError 아님)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)  # 64×48 = 3,072 > 2,000
    with pytest.raises(MealImageError, match="DecompressionBombError"):
        decode_image(_jpeg(size=(64, 48)), 32)


def test_decode_image_drafts_large_jpeg(monkeypatch: pytest.MonkeyPatch) -> None:
    # 1,600×1,200 JPEG → img_size 32면 128×128 이상으로만 풀어야 함 (전체 크기로 풀지 않음)
    decoded_sizes: list[tuple[int, int]] = []
    original_convert = Image.Image.convert

    def spy_convert(self: Image.Image, *args: Any, **kwargs: Any) -> Image.Image:
        decoded_sizes.append(self.size)
        return original_convert(self, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "convert", spy_convert)
    pixels = decode_image(_jpeg(color=(255, 255, 255), size=(1600, 1200)), 32)

    width, height = decoded_sizes[0]
    assert 128 <= min(width, height) and max(width, height) < 1600
    assert tuple(pixels.shape) == (1, 3, 32, 32)
    expected = torch.tensor([(1 - m) / s for m, s in zip(IMAGE_MEAN, IMAGE_STD, strict=True)])
    assert torch.allclose(pixels[0, :, 16, 16], expected, atol=0.05)  # 색은 그대로 (JPEG 오차만큼)


def test_decode_image_cmyk_jpeg_becomes_rgb() -> None:
    # 인쇄용으로 저장된 CMYK JPEG: draft("RGB")는 크기만 줄이고 모드는 CMYK 그대로 → 뒤 convert("RGB")가 맞춤 (#297 리뷰)
    color = (200, 80, 40)
    buffer = io.BytesIO()
    Image.new("RGB", (1600, 1200), color).convert("CMYK").save(buffer, format="JPEG")

    pixels = decode_image(buffer.getvalue(), 32)

    assert tuple(pixels.shape) == (1, 3, 32, 32)
    expected = torch.tensor([(c / 255 - m) / s for c, m, s in zip(color, IMAGE_MEAN, IMAGE_STD, strict=True)])
    assert torch.allclose(pixels[0, :, 16, 16], expected, atol=0.05)  # 색이 뒤집히지 않음 (JPEG 오차만큼)


def test_classifier_standardizes_then_ranks(tmp_path: Path) -> None:
    # 패치 평균 첫 칸이 커서 원래는 갈비탕. 그런데 mu가 그 칸을 빼고 CLS 첫 칸 sd가 작아서 간장게장이 1위가 돼야 함
    mu = torch.zeros(8)
    mu[HIDDEN] = 5.0
    sd = torch.ones(8)
    sd[0] = 0.5
    ckpt = load_checkpoint(_save(tmp_path, _checkpoint(mu=mu, sd=sd)))
    backbone = FakeBackbone(cls=[1, 0, 0, 0], registers=[[0] * 4] * REGISTERS, patches=[[5, 0, 0, 0]])

    result = MealClassifier(ckpt, backbone).classify(_jpeg())

    # 표준화 뒤 특징: CLS 첫 칸 (1-0)/0.5 = 2, 패치 첫 칸 (5-5)/1 = 0 → 로짓 [2, 0, 0]
    probs = torch.tensor([2.0, 0.0, 0.0]).softmax(dim=0).tolist()
    assert result == [
        Candidate("간장게장", round(probs[0], 3)),
        Candidate("갈비탕", round(probs[1], 3)),
        Candidate("감자탕", round(probs[2], 3)),
    ]
    assert tuple(backbone.seen[0].shape) == (1, 3, 32, 32)  # 체크포인트 img_size로 줄여서 넣음


def test_classifier_returns_no_candidates_when_gate_says_not_food(tmp_path: Path) -> None:
    ckpt = load_checkpoint(_save(tmp_path, _checkpoint(mu=torch.zeros(8), sd=torch.ones(8))))
    backbone = FakeBackbone(cls=[1, 0, 0, 0], registers=[[0] * 4] * REGISTERS, patches=[[0, 0, 0, 0]])
    classifier = MealClassifier(ckpt, backbone)
    assert classifier.food_gate is None  # 학습, 평가 코드는 판별 없이 늘 후보를 받음
    assert len(classifier.classify(_jpeg())) == 3

    # 표준화한 특징 첫 칸이 1 → 로짓 -2 (확률 약 0.12) / 2 (약 0.88)
    classifier.food_gate = FoodGate(weight=(-2.0,) + (0.0,) * 7, bias=0.0, threshold=0.4, version="test")
    assert classifier.classify(_jpeg()) == []
    classifier.food_gate = FoodGate(weight=(2.0,) + (0.0,) * 7, bias=0.0, threshold=0.4, version="test")
    assert len(classifier.classify(_jpeg())) == 3


def test_classifier_rejects_backbone_size_mismatch(tmp_path: Path) -> None:
    ckpt = load_checkpoint(_save(tmp_path, _checkpoint()))
    backbone = FakeBackbone(cls=[0, 0], registers=[[0, 0]] * REGISTERS, patches=[[0, 0]])  # 2차원 백본
    with pytest.raises(MealModelError, match="차원"):
        MealClassifier(ckpt, backbone).classify(_jpeg())


def test_load_classifier_pins_backbone_revision(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, dict]] = []

    class FakeAutoModel:
        @staticmethod
        def from_pretrained(model_id: str, **kwargs: Any) -> SimpleNamespace:
            calls.append((model_id, kwargs))
            config = SimpleNamespace(hidden_size=HIDDEN, num_register_tokens=REGISTERS)
            return SimpleNamespace(config=config, eval=lambda: SimpleNamespace(config=config))

    monkeypatch.setattr(meal_classify, "AutoModel", FakeAutoModel)
    path = _save(tmp_path, _checkpoint())

    load_classifier(path, "abc123")
    assert calls == [("fake/backbone", {"revision": "abc123"})]

    with pytest.raises(MealModelError, match="revision"):
        load_classifier(path, "")
    assert len(calls) == 1  # 빈 값이면 받으러 가지도 않음


def test_config_backbone_revision_is_full_commit_hash() -> None:
    # 브랜치 이름("main")이면 고정 효과가 없음 → 40자리 커밋 해시만
    revision = Config().MEAL_BACKBONE_REVISION
    assert len(revision) == 40 and all(ch in "0123456789abcdef" for ch in revision)


# ── 실제 모델 (파일과 사진이 있을 때만) ──


def test_real_model_top5_shape() -> None:
    model_path = os.environ.get("MEAL_MODEL_PATH", "")
    image_path = os.environ.get("MEAL_TEST_IMAGE", "")
    if not (model_path and Path(model_path).is_file() and image_path and Path(image_path).is_file()):
        pytest.skip("MEAL_MODEL_PATH 모델 파일과 MEAL_TEST_IMAGE 사진이 있을 때만 (학습 사진은 레포에 없음)")

    classifier = load_classifier(model_path, Config().MEAL_BACKBONE_REVISION)
    assert len(classifier.labels) == 18
    result = classifier.classify(Path(image_path).read_bytes())

    assert len(result) == 5
    assert all(c.model_label in classifier.labels for c in result)
    assert [c.score for c in result] == sorted((c.score for c in result), reverse=True)
    assert all(0 <= c.score <= 1 for c in result)
    assert sum(c.score for c in result) <= 1.005  # 셋째 자리 반올림 오차만큼
    expected = os.environ.get("MEAL_TEST_LABEL")
    if expected:
        assert result[0].model_label == expected
