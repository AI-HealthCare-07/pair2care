"""식단 사진 분류 (MEAL_CLASSIFY, api.md 10-2): 사진 바이트 → 18종 top-5 후보.

모델 food-cls-v1 = DINOv3 ViT-S/16(고정) + 선형 헤드 (근거와 성능은 docs/api.md 10장, 정할 것 19·21)
  - 체크포인트 하나(MEAL_MODEL_PATH, 보통 /app/ml_models/meal/linear_head.pt)에 다 들어 있음:
    head(선형 헤드 weight·bias) · mu/sd(특징 표준화) · class_names(라벨 순서) · model_id · img_size · num_register_tokens
    → 백본 이름, 입력 크기, 라벨 순서를 코드에 박지 않고 파일 값을 씀 (label_map.json 필요 없음)
  - 전처리와 특징은 학습 노트북과 로컬 확인 스크립트(run_food_cls.py, 테스트 539장 top-1 0.853 재현)와 똑같이:
    EXIF 방향 반영 → RGB → 224×224 BICUBIC → ImageNet 평균·표준편차
    → 특징 = CLS(pooler_output) + 패치 평균(CLS 뒤 레지스터 토큰은 건너뜀) → (특징 - mu) / sd → 헤드 → softmax
  - 모델은 워커 시작 때 한 번만 불러옴(load_classifier). classify()는 CPU를 오래 쓰는 동기 함수라
    워커에서는 asyncio.to_thread로 부름 (이벤트 루프를 막지 않게)

이 모듈이 하지 않는 것 (워커 연결 단계에서)
  - 사진 읽기(meal_storage.get), model_label → foods.id 바꾸기(시작 때 foods를 한 번 읽고 18종 확인),
    meals.candidates·status 저장. 여기서는 이름과 확률만 돌려줌
  - torch·transformers는 함수 안에서 import: 서버(app) 그룹만 깔린 CI에서도 이 파일의 순수 함수는 테스트됨
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    import torch

MODEL_VERSION = "food-cls-v1"  # meals.model_version (10-2)
TOP_K = 5  # meals.candidates는 상위 5개 (ERD, 10-4)
SCORE_DIGITS = 3  # candidates[].score는 소수 셋째 자리 (10-4)

# ImageNet 평균·표준편차 (DINOv3 기본 전처리, 학습 때와 같음)
IMAGE_MEAN = (0.485, 0.456, 0.406)
IMAGE_STD = (0.229, 0.224, 0.225)

CHECKPOINT_KEYS = ("head", "mu", "sd", "class_names", "model_id", "img_size", "num_register_tokens")


class MealModelError(Exception):
    """체크포인트가 없거나 모양이 맞지 않음 → 워커 시작 때 바로 멈춰야 하는 오류"""


class MealImageError(Exception):
    """사진을 열 수 없음(깨진 파일 등) → 다시 해도 같으니 재시도할 필요 없는 오류"""


@dataclass(frozen=True)
class Candidate:
    model_label: str  # foods.model_label (18종 이름)
    score: float  # softmax 확률, 소수 셋째 자리


def top_candidates(probs: list[float], labels: list[str], k: int = TOP_K) -> list[Candidate]:
    """확률이 높은 순서로 k개. 확률이 같으면 라벨 순서가 앞인 것부터 (매번 같은 결과)"""
    if len(probs) != len(labels):
        raise ValueError(f"확률 {len(probs)}개와 라벨 {len(labels)}개 수가 달라요")
    order = sorted(range(len(probs)), key=lambda i: (-probs[i], i))
    return [Candidate(labels[i], round(float(probs[i]), SCORE_DIGITS)) for i in order[:k]]


@dataclass(frozen=True)
class Checkpoint:
    head_weight: torch.Tensor  # [라벨 수, 특징 차원]
    head_bias: torch.Tensor  # [라벨 수]
    mu: torch.Tensor  # [특징 차원]
    sd: torch.Tensor  # [특징 차원]
    class_names: list[str]
    model_id: str
    img_size: int
    num_register_tokens: int


def load_checkpoint(path: str | Path) -> Checkpoint:
    """linear_head.pt를 읽고 모양을 확인. 틀리면 MealModelError (조용히 다른 값으로 넘어가지 않음)"""
    import torch

    path = Path(path)
    if not path.is_file():
        raise MealModelError(f"식단 분류 모델 파일이 없어요: {path} (MEAL_MODEL_PATH)")
    try:
        # weights_only=True: 텐서·숫자·글자만 읽음 (파일 안의 임의 코드를 실행하지 않음)
        obj = torch.load(path, map_location="cpu", weights_only=True)
    except Exception as error:
        raise MealModelError(f"식단 분류 모델 파일을 읽지 못했어요: {path} ({type(error).__name__})") from error

    if not isinstance(obj, dict) or missing_keys(obj):
        raise MealModelError(f"체크포인트에 없는 키: {missing_keys(obj) if isinstance(obj, dict) else '전부'}")
    head = obj["head"]
    if not isinstance(head, dict) or "weight" not in head or "bias" not in head:
        raise MealModelError("체크포인트 head에 weight·bias가 없어요")

    weight = torch.as_tensor(head["weight"], dtype=torch.float32)
    bias = torch.as_tensor(head["bias"], dtype=torch.float32).flatten()
    mu = torch.as_tensor(obj["mu"], dtype=torch.float32).flatten()
    sd = torch.as_tensor(obj["sd"], dtype=torch.float32).flatten()
    names = [str(name) for name in obj["class_names"]]
    check_shapes(weight, bias, mu, sd, names)

    return Checkpoint(
        head_weight=weight,
        head_bias=bias,
        mu=mu,
        sd=sd,
        class_names=names,
        model_id=str(obj["model_id"]),
        img_size=int(obj["img_size"]),
        num_register_tokens=int(obj["num_register_tokens"]),
    )


def check_shapes(
    weight: torch.Tensor, bias: torch.Tensor, mu: torch.Tensor, sd: torch.Tensor, names: list[str]
) -> None:
    if weight.dim() != 2:
        raise MealModelError(f"head weight는 2차원이어야 해요: {tuple(weight.shape)}")
    n_labels, n_features = weight.shape
    if len(names) != n_labels or bias.numel() != n_labels:
        raise MealModelError(f"라벨 {len(names)}개, 헤드 출력 {n_labels}개, bias {bias.numel()}개가 달라요")
    if len(set(names)) != len(names):
        raise MealModelError("class_names에 같은 이름이 두 번 있어요")
    if mu.numel() != n_features or sd.numel() != n_features:
        raise MealModelError(f"mu {mu.numel()}·sd {sd.numel()}가 헤드 입력 {n_features}와 달라요")
    if n_features % 2:
        raise MealModelError(f"헤드 입력 {n_features}이 홀수예요 (CLS + 패치 평균이면 백본 차원 × 2)")
    if bool((sd == 0).any()):
        raise MealModelError("sd에 0이 있어요 (표준화할 때 0으로 나눔)")


def missing_keys(obj: dict[str, Any]) -> list[str]:
    return [key for key in CHECKPOINT_KEYS if obj.get(key) is None]


def decode_image(image_bytes: bytes, img_size: int) -> torch.Tensor:
    """사진 바이트 → [1, 3, img_size, img_size] 텐서 (학습 때와 같은 전처리)"""
    from PIL import Image, ImageOps, UnidentifiedImageError
    from torchvision import transforms

    try:
        with Image.open(io.BytesIO(image_bytes)) as opened:
            # 10-1 사전 점검이 방향을 맞춰 다시 저장하지만, 한 번 더 해도 결과는 같음 (EXIF가 없으면 그대로)
            image = ImageOps.exif_transpose(opened).convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError) as error:
        raise MealImageError(f"사진을 열 수 없어요 ({type(error).__name__})") from error

    transform = transforms.Compose(
        [
            transforms.Resize((img_size, img_size), interpolation=transforms.InterpolationMode.BICUBIC),
            transforms.ToTensor(),
            transforms.Normalize(IMAGE_MEAN, IMAGE_STD),
        ]
    )
    return transform(image).unsqueeze(0)


class Backbone(Protocol):
    """transformers AutoModel처럼 model(pixel_values=…)가 last_hidden_state(와 pooler_output)를 돌려주는 것"""

    def __call__(self, *, pixel_values: torch.Tensor) -> Any: ...


def extract_features(backbone: Backbone, pixels: torch.Tensor, num_register_tokens: int) -> torch.Tensor:
    """CLS + 패치 평균 [B, 백본 차원 × 2]. 토큰 순서 = CLS 1개 → 레지스터 → 패치"""
    import torch

    out = backbone(pixel_values=pixels)
    hidden = out.last_hidden_state
    pooled = getattr(out, "pooler_output", None)
    cls = pooled if pooled is not None else hidden[:, 0]
    patch_mean = hidden[:, 1 + num_register_tokens :].mean(dim=1)
    return torch.cat([cls, patch_mean], dim=1)


class MealClassifier:
    def __init__(self, checkpoint: Checkpoint, backbone: Backbone) -> None:
        self.checkpoint = checkpoint
        self.backbone = backbone
        self.labels = list(checkpoint.class_names)

    def classify(self, image_bytes: bytes) -> list[Candidate]:
        """사진 바이트 → top-5 후보 (확률 높은 순). 사진을 못 열면 MealImageError"""
        import torch

        ckpt = self.checkpoint
        pixels = decode_image(image_bytes, ckpt.img_size)
        with torch.inference_mode():
            features = extract_features(self.backbone, pixels, ckpt.num_register_tokens)
            if features.shape[1] != ckpt.mu.numel():
                raise MealModelError(f"백본 특징 {features.shape[1]}차원이 체크포인트 {ckpt.mu.numel()}차원과 달라요")
            features = (features - ckpt.mu) / ckpt.sd
            logits = features @ ckpt.head_weight.T + ckpt.head_bias
            probs = logits.softmax(dim=1)[0].tolist()
        return top_candidates(probs, self.labels)


def load_classifier(path: str | Path) -> MealClassifier:
    """워커 시작 때 한 번: 체크포인트 + DINOv3 백본 (백본은 HF_HOME 캐시, 처음 한 번만 받음, HF_TOKEN 필요)"""
    from transformers import AutoModel

    checkpoint = load_checkpoint(path)
    backbone = AutoModel.from_pretrained(checkpoint.model_id).eval()
    hidden_size = getattr(backbone.config, "hidden_size", None)
    if hidden_size is not None and hidden_size * 2 != checkpoint.mu.numel():
        raise MealModelError(
            f"백본 {checkpoint.model_id}({hidden_size}차원)과 헤드 입력 {checkpoint.mu.numel()}이 안 맞아요"
        )
    registers = getattr(backbone.config, "num_register_tokens", None)
    if registers is not None and registers != checkpoint.num_register_tokens:
        raise MealModelError(
            f"레지스터 토큰 수가 달라요: 백본 {registers}, 체크포인트 {checkpoint.num_register_tokens}"
        )
    return MealClassifier(checkpoint, backbone)
