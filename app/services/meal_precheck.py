"""식단 사진 사전 점검 (api.md 10-1 "사진 사전 점검", 정할 것 33번).

10-1이 형식·크기 검사 뒤, 사진과 meals를 저장하기 전에 부르는 순수 함수 (DB, FastAPI 의존 없음).
- 통과: 저장할 바이트와 확장자(PrecheckedImage)를 돌려줌. 10-1은 그대로 meal_storage.put에 넘김
- 걸림: MealPrecheckError(detail). 10-1은 400 {"detail": detail}로 그대로 내보냄
- CPU 작업이라 10-1은 run_in_threadpool로 부름
"""

import io
from dataclasses import dataclass
from typing import Final

from PIL import Image, UnidentifiedImageError

# 화면 S-21이 사진을 고르기 전에 보여 주는 문장과 같음 (frontend/src/pages/MealsPage.tsx)
FORMAT_DETAIL: Final = "jpg, png, webp 사진만 올릴 수 있어요."
TOO_SMALL_DETAIL: Final = "사진이 너무 작아요. 다시 찍거나 더 큰 사진을 골라 주세요."

# 10MB는 파일 크기라, 잘 압축된 PNG는 풀면 수억 픽셀이 될 수 있음 (#262와 같은 값).
# 4,800만, 5,000만 화소 폰 사진은 통과
MAX_IMAGE_PIXELS: Final = 60_000_000

# 모델 입력 크기 (분류는 224×224로 봄)
MIN_SHORT_SIDE: Final = 224

# 사진을 열거나 풀다 나는 오류. DecompressionBombError는 OSError가 아니라서 따로 넣음 (워커 decode_image와 같음)
READ_ERRORS: Final = (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError)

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
    load_pixels(image)
    return PrecheckedImage(image_bytes=image_bytes, extension=EXTENSIONS[image.format or ""])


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
