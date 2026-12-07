"""식단 사진 분류 (ai_worker/tasks/meal_classify.py) 테스트.

- 순수 함수(top_candidates)는 torch 없이 돎 → CI(app 그룹)에서도 실행
- torch 테스트는 작은 가짜 체크포인트와 가짜 백본으로 (torch가 없으면 건너뜀, 로컬은 `uv run --group ai --group app pytest …`)
- 실제 모델 테스트 하나: MEAL_MODEL_PATH 파일과 MEAL_TEST_IMAGE 사진이 있을 때만 (없으면 건너뜀).
  DINOv3 백본은 HF_TOKEN 또는 HF_HOME 캐시가 필요. 학습 사진은 라이선스 때문에 레포에 넣지 않아서 경로로 받음
    MEAL_MODEL_PATH=…/linear_head.pt MEAL_TEST_IMAGE=…/육개장/xxx.jpg MEAL_TEST_LABEL=육개장 \
      uv run --group ai --group app pytest ai_worker/tests/test_meal_classify.py -k real -rs
"""

from __future__ import annotations

import io
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from ai_worker.tasks.meal_classify import Candidate, top_candidates

# ── torch 없이 도는 것 ──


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


# ── torch로 도는 것 (가짜 체크포인트·가짜 백본) ──

HIDDEN = 4  # 가짜 백본 차원 → 헤드 입력 8 (진짜는 384 → 768)
REGISTERS = 2
LABELS = ["간장게장", "갈비탕", "감자탕"]


def _checkpoint(torch, **override):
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


def _save(torch, tmp_path: Path, data) -> Path:
    path = tmp_path / "linear_head.pt"
    torch.save(data, path)
    return path


def _jpeg(color=(200, 80, 40), size=(64, 48), exif_orientation: int | None = None) -> bytes:
    from PIL import Image

    image = Image.new("RGB", size, color)
    buffer = io.BytesIO()
    if exif_orientation is None:
        image.save(buffer, format="JPEG")
    else:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation  # Orientation
        image.save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


class FakeBackbone:
    """토큰 = CLS 1개 + 레지스터 REGISTERS개 + 패치 3개. 정해 둔 hidden을 돌려주고 받은 입력을 기록"""

    def __init__(self, torch, cls, registers, patches, pooled=None) -> None:
        self.hidden = torch.tensor([[cls, *registers, *patches]], dtype=torch.float32)
        self.pooled = None if pooled is None else torch.tensor([pooled], dtype=torch.float32)
        self.seen: list = []

    def __call__(self, *, pixel_values):
        self.seen.append(pixel_values)
        return SimpleNamespace(last_hidden_state=self.hidden, pooler_output=self.pooled)


def test_load_checkpoint_reads_notebook_bundle(tmp_path: Path) -> None:
    torch = pytest.importorskip("torch")
    from ai_worker.tasks.meal_classify import load_checkpoint

    ckpt = load_checkpoint(_save(torch, tmp_path, _checkpoint(torch)))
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
    torch = pytest.importorskip("torch")
    from ai_worker.tasks.meal_classify import MealModelError, load_checkpoint

    with pytest.raises(MealModelError, match=message):
        load_checkpoint(_save(torch, tmp_path, _checkpoint(torch, **override)))


def test_load_checkpoint_rejects_mu_size_and_zero_sd(tmp_path: Path) -> None:
    torch = pytest.importorskip("torch")
    from ai_worker.tasks.meal_classify import MealModelError, load_checkpoint

    with pytest.raises(MealModelError, match="mu"):
        load_checkpoint(_save(torch, tmp_path, _checkpoint(torch, mu=torch.zeros(5))))
    with pytest.raises(MealModelError, match="sd에 0"):
        load_checkpoint(_save(torch, tmp_path, _checkpoint(torch, sd=torch.zeros(8))))


def test_load_checkpoint_missing_file(tmp_path: Path) -> None:
    pytest.importorskip("torch")
    from ai_worker.tasks.meal_classify import MealModelError, load_checkpoint

    with pytest.raises(MealModelError, match="파일이 없어요"):
        load_checkpoint(tmp_path / "nope.pt")


def test_extract_features_skips_register_tokens() -> None:
    torch = pytest.importorskip("torch")
    from ai_worker.tasks.meal_classify import extract_features

    backbone = FakeBackbone(
        torch,
        cls=[1, 2, 3, 4],
        registers=[[1000, 1000, 1000, 1000]] * REGISTERS,  # 섞이면 평균이 크게 틀어짐
        patches=[[0, 0, 0, 0], [2, 2, 2, 2], [4, 4, 4, 4]],
    )
    features = extract_features(backbone, torch.zeros(1, 3, 32, 32), REGISTERS)
    assert features.tolist() == [[1, 2, 3, 4, 2, 2, 2, 2]]


def test_extract_features_prefers_pooler_output() -> None:
    torch = pytest.importorskip("torch")
    from ai_worker.tasks.meal_classify import extract_features

    backbone = FakeBackbone(
        torch, cls=[1, 1, 1, 1], registers=[[0] * 4] * REGISTERS, patches=[[0] * 4], pooled=[9, 9, 9, 9]
    )
    assert extract_features(backbone, torch.zeros(1, 3, 32, 32), REGISTERS)[0, :4].tolist() == [9, 9, 9, 9]


def test_decode_image_matches_training_transform() -> None:
    torch = pytest.importorskip("torch")
    from ai_worker.tasks.meal_classify import IMAGE_MEAN, IMAGE_STD, decode_image

    pixels = decode_image(_jpeg(color=(255, 255, 255)), 32)
    assert tuple(pixels.shape) == (1, 3, 32, 32)
    # 흰색 = (1 - 평균) / 표준편차
    expected = torch.tensor([(1 - m) / s for m, s in zip(IMAGE_MEAN, IMAGE_STD, strict=True)])
    assert torch.allclose(pixels[0, :, 0, 0], expected, atol=1e-5)


def test_decode_image_applies_exif_orientation() -> None:
    pytest.importorskip("torch")
    from PIL import Image

    from ai_worker.tasks.meal_classify import decode_image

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
    pytest.importorskip("torch")
    from ai_worker.tasks.meal_classify import MealImageError, decode_image

    with pytest.raises(MealImageError):
        decode_image(b"not an image", 32)


def test_classifier_standardizes_then_ranks(tmp_path: Path) -> None:
    torch = pytest.importorskip("torch")
    from ai_worker.tasks.meal_classify import MealClassifier, load_checkpoint

    # 패치 평균 첫 칸이 커서 원래는 갈비탕. 그런데 mu가 그 칸을 빼고 CLS 첫 칸 sd가 작아서 간장게장이 1위가 돼야 함
    mu = torch.zeros(8)
    mu[HIDDEN] = 5.0
    sd = torch.ones(8)
    sd[0] = 0.5
    ckpt = load_checkpoint(_save(torch, tmp_path, _checkpoint(torch, mu=mu, sd=sd)))
    backbone = FakeBackbone(torch, cls=[1, 0, 0, 0], registers=[[0] * 4] * REGISTERS, patches=[[5, 0, 0, 0]])

    result = MealClassifier(ckpt, backbone).classify(_jpeg())

    # 표준화 뒤 특징: CLS 첫 칸 (1-0)/0.5 = 2, 패치 첫 칸 (5-5)/1 = 0 → 로짓 [2, 0, 0]
    probs = torch.tensor([2.0, 0.0, 0.0]).softmax(dim=0).tolist()
    assert result == [
        Candidate("간장게장", round(probs[0], 3)),
        Candidate("갈비탕", round(probs[1], 3)),
        Candidate("감자탕", round(probs[2], 3)),
    ]
    assert tuple(backbone.seen[0].shape) == (1, 3, 32, 32)  # 체크포인트 img_size로 줄여서 넣음


def test_classifier_rejects_backbone_size_mismatch(tmp_path: Path) -> None:
    torch = pytest.importorskip("torch")
    from ai_worker.tasks.meal_classify import MealClassifier, MealModelError, load_checkpoint

    ckpt = load_checkpoint(_save(torch, tmp_path, _checkpoint(torch)))
    backbone = FakeBackbone(torch, cls=[0, 0], registers=[[0, 0]] * REGISTERS, patches=[[0, 0]])  # 2차원 백본
    with pytest.raises(MealModelError, match="차원"):
        MealClassifier(ckpt, backbone).classify(_jpeg())


# ── 실제 모델 (파일과 사진이 있을 때만) ──


def test_real_model_top5_shape() -> None:
    pytest.importorskip("torch")
    pytest.importorskip("transformers")
    model_path = os.environ.get("MEAL_MODEL_PATH", "")
    image_path = os.environ.get("MEAL_TEST_IMAGE", "")
    if not (model_path and Path(model_path).is_file() and image_path and Path(image_path).is_file()):
        pytest.skip("MEAL_MODEL_PATH 모델 파일과 MEAL_TEST_IMAGE 사진이 있을 때만 (학습 사진은 레포에 없음)")
    from ai_worker.tasks.meal_classify import load_classifier

    classifier = load_classifier(model_path)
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
