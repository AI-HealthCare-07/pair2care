"""식단 사진 사전 점검 (api.md 10-1 "사진 사전 점검", 정할 것 33번).

10-1이 형식·크기 검사 뒤, 사진과 meals를 저장하기 전에 부르는 순수 함수 (DB, FastAPI 의존 없음).
- 통과: 저장할 바이트와 확장자(PrecheckedImage)를 돌려줌. 10-1은 그대로 meal_storage.put에 넘김
- 걸림: MealPrecheckError(detail). 10-1은 400 {"detail": detail}로 그대로 내보냄
- CPU 작업이라 10-1은 run_in_threadpool로 부름
"""

import io
from dataclasses import dataclass
from typing import Final

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

# 화면 S-21이 사진을 고르기 전에 보여 주는 문장과 같음 (frontend/src/pages/MealsPage.tsx)
FORMAT_DETAIL: Final = "jpg, png, webp 사진만 올릴 수 있어요."
TOO_SMALL_DETAIL: Final = "사진이 너무 작아요. 다시 찍거나 더 큰 사진을 골라 주세요."

# 10MB는 파일 크기라, 잘 압축된 PNG는 풀면 수억 픽셀이 될 수 있음 (#262와 같은 값).
# 4,800만, 5,000만 화소 폰 사진은 통과
MAX_IMAGE_PIXELS: Final = 60_000_000

# 모델 입력 크기 (분류는 224×224로 봄)
MIN_SHORT_SIDE: Final = 224

# 저장할 사진의 긴 변 (분류 입력은 224px라 충분, 용량도 줄어듦)
STORAGE_LONG_SIDE: Final = 1_280

# 사진을 열거나 풀다 나는 오류. DecompressionBombError는 OSError가 아니라서 따로 넣음 (워커 decode_image와 같음)
READ_ERRORS: Final = (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError)

# 다시 저장할 때 품질 (JPEG, 손실 WebP). 12/8 결정
STORAGE_QUALITY: Final = 90
LOSSY_FORMATS: Final = frozenset({"JPEG", "WEBP"})
WEBP_HEADER_SIZE: Final = 12  # "RIFF" + 크기 + "WEBP"

# 투명색(tRNS)이 있을 때 알파 채널을 붙인 모드
WITH_ALPHA: Final = {"RGB": "RGBA", "L": "LA"}

# 바꾸지 않고 그대로 저장하는 모드
KEPT_MODES: Final = frozenset({"RGB", "RGBA", "L", "LA"})

# Pillow 형식 이름 → 저장 키 확장자 (올린 파일 이름이 아니라 실제 형식 기준)
EXTENSIONS: Final = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}


@dataclass(frozen=True)
class PrecheckedImage:
    image_bytes: bytes
    extension: str


class MealPrecheckError(Exception):
    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


def precheck_meal_image(image_bytes: bytes) -> PrecheckedImage:
    image = open_header(image_bytes)
    check_size(*image.size)
    image_format = image.format or ""
    # JPEG는 저장 크기 이상으로만 작게 풂 (2의 거듭제곱 배율, 큰 폰 사진의 메모리와 시간을 줄임). 다른 형식은 그대로
    image.draft(None, storage_size(*image.size))
    load_pixels(image)
    upright = shrink_for_storage(normalize_mode(apply_orientation(image)))
    is_lossless = image_format == "WEBP" and is_lossless_webp(image_bytes)
    return PrecheckedImage(
        image_bytes=encode_for_storage(upright, image_format, is_lossless=is_lossless),
        extension=EXTENSIONS[image_format],
    )


def open_header(image_bytes: bytes) -> Image.Image:
    """헤더만 읽음 (Image.open은 픽셀을 아직 풀지 않음). 이미지가 아니거나 픽셀이 너무 많으면 형식 400."""
    try:
        image = Image.open(io.BytesIO(image_bytes), formats=list(EXTENSIONS))
    except READ_ERRORS as error:
        raise MealPrecheckError(FORMAT_DETAIL) from error
    width, height = image.size
    if width * height > MAX_IMAGE_PIXELS:
        raise MealPrecheckError(FORMAT_DETAIL)
    return image


def check_size(width: int, height: int) -> None:
    """짧은 변 224px 미만이면 너무 작음. 헤더(원본) 크기로 봄: JPEG를 작게 풀면(draft) 풀린 크기는 원본보다 작아서"""
    if min(width, height) < MIN_SHORT_SIDE:
        raise MealPrecheckError(TOO_SMALL_DETAIL)


def load_pixels(image: Image.Image) -> None:
    """픽셀을 풂. 헤더는 멀쩡한데 중간에 끊긴 파일도 여기서 형식 400 (500이 나지 않게)"""
    try:
        image.load()
    except READ_ERRORS as error:
        raise MealPrecheckError(FORMAT_DETAIL) from error


def apply_orientation(image: Image.Image) -> Image.Image:
    """EXIF 방향 표시대로 픽셀을 돌림. 다시 저장하면 방향 표시가 없어져서, 안 돌리면 화면과 분류 워커가 누운 사진을 봄"""
    try:
        return ImageOps.exif_transpose(image)
    except READ_ERRORS as error:
        raise MealPrecheckError(FORMAT_DETAIL) from error


def encode_for_storage(image: Image.Image, image_format: str, *, is_lossless: bool = False) -> bytes:
    """올린 형식 그대로 다시 저장. EXIF, XMP(위치 포함)는 넘기지 않음: Pillow는 save에 직접 넘긴 것만 씀

    JPEG, 손실 WebP는 quality 90 (Pillow 기본값 JPEG 75, WebP 80은 화질이 꽤 떨어짐). 무손실 WebP는 무손실 그대로, PNG는 원래 무손실
    """
    params: dict[str, object] = {}
    if image_format in LOSSY_FORMATS:
        params = {"lossless": True} if is_lossless else {"quality": STORAGE_QUALITY}
    buffer = io.BytesIO()
    image.save(buffer, format=image_format, **params)
    return buffer.getvalue()


def is_lossless_webp(image_bytes: bytes) -> bool:
    """WebP가 무손실인지 (Pillow는 알려 주지 않아서 RIFF 청크로 봄). 첫 이미지 청크가 VP8L이면 무손실, VP8이면 손실

    구조: "RIFF" + 크기(4) + "WEBP" 뒤로 [이름(4) + 크기(4, 리틀 엔디언) + 내용(+ 홀수면 1바이트 채움)]이 이어짐
    """
    offset = WEBP_HEADER_SIZE
    while offset + 8 <= len(image_bytes):
        chunk_name = image_bytes[offset : offset + 4]
        chunk_size = int.from_bytes(image_bytes[offset + 4 : offset + 8], "little")
        if chunk_name == b"ANMF":  # 움직이는 WebP: 첫 장면 청크 안(장면 머리 16바이트 뒤)을 봄
            return is_lossless_webp(b"\x00" * WEBP_HEADER_SIZE + image_bytes[offset + 24 : offset + 8 + chunk_size])
        if chunk_name in (b"VP8L", b"VP8 "):
            return chunk_name == b"VP8L"
        offset += 8 + chunk_size + chunk_size % 2
    return False


def storage_size(width: int, height: int) -> tuple[int, int]:
    """저장할 크기. 긴 변 1,280px로 줄이되 짧은 변은 224px 아래로 안 내림, 키우지 않음 (12/8 결정, api.md 10-1).

    배율 = min(1, max(1,280 ÷ 긴 변, 224 ÷ 짧은 변)). 아주 가는 사진만 긴 변이 1,280을 넘음 (6,000×300 → 4,480×224)
    """
    long_side, short_side = max(width, height), min(width, height)
    scale = min(1.0, max(STORAGE_LONG_SIDE / long_side, MIN_SHORT_SIDE / short_side))
    if scale == 1.0:
        return width, height
    # 짧은 변이 반올림으로 223이 되지 않게 224를 바닥으로 둠
    return max(round(width * scale), MIN_SHORT_SIDE), max(round(height * scale), MIN_SHORT_SIDE)


def shrink_for_storage(image: Image.Image) -> Image.Image:
    size = storage_size(*image.size)
    return image if size == image.size else image.resize(size, Image.Resampling.LANCZOS)


def normalize_mode(image: Image.Image) -> Image.Image:
    """저장하고 줄이기 좋은 모드로. RGB, RGBA, L, LA는 그대로 (JPEG는 RGB, L만 나옴)

    - 16비트 회색(I;16 등) → 8비트 L (상위 8비트). 그대로 두면 분류 워커의 convert("RGB")가 255에서 잘라 흰 사진이 됨
    - CMYK, YCbCr → RGB (분류 워커가 RGB로 읽음)
    - 팔레트(P, PA), 1비트 → 풀색. P 그대로 줄이면 Pillow가 NEAREST로 줄여 계단이 생김. 투명색이 있으면 RGBA
    - 알파 채널 없이 "이 색은 투명"(PNG tRNS)만 적은 RGB, L → RGBA, LA. 그대로 두면 검사에서 투명한 곳이 그 색(흔히 검정)으로
      보여 밝기에 잘못 걸림 (#316 지희 님 리뷰)
    """
    if image.mode in WITH_ALPHA and "transparency" in image.info:
        return image.convert(WITH_ALPHA[image.mode])
    if image.mode in KEPT_MODES:
        return image
    if image.mode.startswith("I"):
        high_bytes = np.asarray(image, dtype=np.uint32) >> 8
        return Image.fromarray(np.clip(high_bytes, 0, 255).astype(np.uint8), mode="L")
    has_alpha = image.mode == "PA" or "transparency" in image.info
    return image.convert("RGBA" if has_alpha else "RGB")


def rgb_for_checks(image: Image.Image) -> Image.Image:
    """밝기, 흐림, 얼굴 검사용 RGB. 투명한 곳은 흰 배경에 얹음 (그대로 RGB로 바꾸면 검게 돼서 "너무 어두워요"로 잘못 걸림)"""
    if "A" not in image.getbands():
        return image.convert("RGB")
    background = Image.new("RGBA", image.size, (255, 255, 255, 255))
    return Image.alpha_composite(background, image.convert("RGBA")).convert("RGB")
