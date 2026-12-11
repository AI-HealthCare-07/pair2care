"""식단 사진 사전 점검 (api.md 10-1 "사진 사전 점검", 정할 것 33번).

10-1이 형식·크기 검사 뒤, 사진과 meals를 저장하기 전에 부르는 순수 함수 (DB, FastAPI 의존 없음).
- 통과: 저장할 바이트와 확장자(PrecheckedImage)를 돌려줌. 10-1은 그대로 meal_storage.put에 넘김
- 걸림: MealPrecheckError(detail). 10-1은 422 {"detail": detail}로 그대로 내보냄 (api.md 1장 #347: 보낸 값이 잘못됨은 422)
- CPU 작업이라 10-1은 run_in_threadpool로 부름
"""

import io
import math
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

# 화면 S-21이 사진을 고르기 전에 보여 주는 문장과 같음 (frontend/src/pages/MealsPage.tsx)
FORMAT_DETAIL: Final = "jpg, png, webp 사진만 올릴 수 있어요."
TOO_SMALL_DETAIL: Final = "사진이 너무 작아요. 다시 찍거나 더 큰 사진을 골라 주세요."
SELFIE_DETAIL: Final = "음식이 잘 보이게 다시 찍거나 다른 사진을 골라 주세요."
BLUR_DETAIL: Final = "사진이 흐려요. 초점을 맞춰 다시 찍거나 다른 사진을 골라 주세요."
BRIGHTNESS_DETAIL: Final = "사진이 너무 어둡거나 밝아요. 다시 찍거나 다른 사진을 골라 주세요."
TOO_LARGE_DETAIL: Final = "사진이 너무 커요. 더 작은 사진을 골라 주세요."

# 10MB는 파일 크기라, 잘 압축된 PNG는 풀면 수억 픽셀이 될 수 있음 (#262와 같은 값).
# 4,800만, 5,000만 화소 폰 사진은 통과
MAX_IMAGE_PIXELS: Final = 60_000_000

# 형식별 픽셀 상한 [후보값, 운영 메모리 확인 전] (12/10, api.md 10-1 "형식별 픽셀 상한")
# 일반 JPEG는 저장 크기로 작게 풀어서(draft) 6,000만 화소도 점검 중 메모리가 약 70MiB → 위 공통 상한만.
# 프로그레시브 JPEG, PNG, WebP는 작게 풀 수 없어서 메모리가 픽셀 수에 비례함 (로컬 측정, 12/10):
#   프로그레시브 JPEG 4:4:4 약 7바이트/픽셀, PNG·WebP 최악(16비트 회색+투명색, WebP 투명) 약 30~45바이트/픽셀
# 상한 = 사진 한 장 예산 ÷ 바이트/픽셀. 예산 = (available − 안전 여유분 − 대기·저장 대기 바이트) ÷ Uvicorn 프로세스 3개.
# 아래는 available 700MiB, 안전 여유분 300MiB로 가정한 후보값 (예산 약 118MiB). 운영 값을 잰 뒤 확정값으로 바꿈
PROGRESSIVE_JPEG_MAX_PIXELS: Final = 17_000_000
PNG_WEBP_MAX_PIXELS: Final = 2_700_000

# 모델 입력 크기 (분류는 224×224로 봄)
MIN_SHORT_SIDE: Final = 224

# 저장할 사진의 긴 변 (분류 입력은 224px라 충분, 용량도 줄어듦)
STORAGE_LONG_SIDE: Final = 1_280

# 사진을 열거나 풀다 나는 오류. DecompressionBombError는 OSError가 아니라서 따로 넣음 (워커 decode_image와 같음).
# SyntaxError는 PNG 청크가 깨졌을 때 Pillow가 냄 (헤더는 통과하고 픽셀을 풀 때)
READ_ERRORS: Final = (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError)

# 검사용으로 줄이는 크기 (api.md 10-1 검사 순서 4)
CHECK_SHORT_SIDE: Final = 640
CHECK_LONG_SIDE: Final = 1_280

# 기준값 근거: 음식 사진 5,328장 실험 (ml/meal_precheck_thresholds.py, 12/8).
# 밝기, 흐림, 셀카를 합쳐 잘못 막는 사진은 18장(0.34%)

# 평균 밝기(회색 0~255) 기준. 음식 사진 평균 밝기는 p0.1=46, p99.9=218이고 잘못 막는 사진은 4장(0.08%).
# 일부러 어둡게(×0.15), 밝게(흰색까지 남은 거리 ×0.1) 만든 사진은 모두 걸림
DARK_MEAN_MAX: Final = 40
BRIGHT_MEAN_MIN: Final = 225

# 라플라시안 분산 기준 (검사용 크기, 회색). 음식 사진은 p0.1=14, p1=40, 중앙값 680.
# 20이면 잘못 막는 사진은 13장(0.24%)이고, 대부분 맑은 국물, 흰 그릇처럼 무늬가 적은 사진.
# 일부러 흐리게 만든 사진(가우시안 σ=3)은 모두, σ=2는 98.9% 걸림
BLUR_VARIANCE_MIN: Final = 20.0

# 셀카: 가장 큰 얼굴 상자 ÷ 검사용 사진 면적. 셀카 실험 사진이 없어서 보수적으로(얼굴이 아주 클 때만, 12/8 결정).
# 정면 얼굴 검출기가 둥근 뚝배기, 그릇을 얼굴로 잡음: 기본 설정(minNeighbors 5)이면 음식 사진 5,328장 중
# 1,140장에서 얼굴이 잡히고 비율이 최대 0.63. minNeighbors 10, 비율 0.3이면 잘못 막는 사진은 1장 (12/8)
# 한계: 실제 셀카로는 확인하지 못함 (얼굴 사진은 커밋하지 않음, 테스트는 가짜 검출기로 비율 판단만).
# 셀카 사진을 구하면 ml/meal_precheck_thresholds.py로 다시 잼. 옆얼굴, 마스크는 정면 검출기가 놓침
FACE_AREA_RATIO_MIN: Final = 0.3
FACE_MIN_NEIGHBORS: Final = 10
FACE_CASCADE_FILE: Final = "haarcascade_frontalface_default.xml"

# 다시 저장할 때 품질 (JPEG, 손실 WebP). 12/8 결정
STORAGE_QUALITY: Final = 90
LOSSY_FORMATS: Final = frozenset({"JPEG", "WEBP"})
WEBP_HEADER_SIZE: Final = 12  # "RIFF" + 크기 + "WEBP"

# 투명색(tRNS)이 있을 때 알파 채널을 붙인 모드
WITH_ALPHA: Final = {"RGB": "RGBA", "L": "LA"}

# 바꾸지 않고 그대로 저장하는 모드
KEPT_MODES: Final = frozenset({"RGB", "RGBA", "L", "LA"})

# Pillow가 JPEG로 열었지만 다른 이름을 붙이는 형식. MPO는 폰 카메라가 JPEG 여러 장을 이어 붙인 것으로, JPEG로 첫 장만 저장
JPEG_ALIASES: Final = frozenset({"MPO"})

# Pillow 형식 이름 → 저장 키 확장자 (올린 파일 이름이 아니라 실제 형식 기준)
EXTENSIONS: Final = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}


# 회색 사진 → 얼굴 상자 (x, y, 가로, 세로) 목록
FaceDetector = Callable[[np.ndarray], list[tuple[int, int, int, int]]]

_thread_local = threading.local()


@dataclass(frozen=True)
class PrecheckedImage:
    image_bytes: bytes
    extension: str


class MealPrecheckError(Exception):
    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


def precheck_meal_image(image_bytes: bytes, *, face_detector: FaceDetector | None = None) -> PrecheckedImage:
    """face_detector는 테스트에서 가짜 검출기를 넣으려고 둠 (실제 얼굴 사진은 커밋하지 않음). 10-1은 넘기지 않음"""
    image = open_header(image_bytes)
    check_size(*image.size)
    image_format = "JPEG" if image.format in JPEG_ALIASES else image.format or ""
    # Pillow는 프로그레시브 JPEG(MPO 포함) 헤더에 progressive를 남김. 픽셀을 풀기 전에 형식별 상한
    check_format_pixels(*image.size, image_format, is_progressive=bool(image.info.get("progressive")))
    # JPEG는 저장 크기 이상으로만 작게 풂 (2의 거듭제곱 배율, 큰 폰 사진의 메모리와 시간을 줄임). 다른 형식은 그대로
    image.draft(None, storage_size(*image.size))
    load_pixels(image)
    upright = normalize_mode(apply_orientation(image))
    gray = gray_for_checks(upright)
    check_brightness(gray)  # 밝기 먼저: 어두운 사진은 경계도 약해서 흐림에도 걸리는데, "어두워요"가 맞는 안내
    check_blur(gray)
    check_selfie(gray, face_detector or detect_faces)
    upright = shrink_for_storage(upright)
    is_lossless = image_format == "WEBP" and is_lossless_webp(image_bytes)
    return PrecheckedImage(
        image_bytes=encode_for_storage(upright, image_format, is_lossless=is_lossless),
        extension=EXTENSIONS[image_format],
    )


def open_header(image_bytes: bytes) -> Image.Image:
    """헤더만 읽음 (Image.open은 픽셀을 아직 풀지 않음). 이미지가 아니거나 픽셀이 너무 많으면 형식 422."""
    try:
        image = Image.open(io.BytesIO(image_bytes), formats=list(EXTENSIONS))
    except READ_ERRORS as error:
        raise MealPrecheckError(FORMAT_DETAIL) from error
    width, height = image.size
    if width * height > MAX_IMAGE_PIXELS:
        raise MealPrecheckError(FORMAT_DETAIL)
    return image


def check_format_pixels(width: int, height: int, image_format: str, *, is_progressive: bool) -> None:
    """작게 풀 수 없는 형식(프로그레시브 JPEG, PNG, WebP)만 형식별 상한. 같으면 통과, 넘으면 큰 사진 오류.

    헤더 값만으로 봐서 픽셀을 풀기 전에 거절함 (메모리를 아끼는 게 목적). 일반 JPEG는 공통 6,000만 상한만
    """
    if image_format == "JPEG":
        limit = PROGRESSIVE_JPEG_MAX_PIXELS if is_progressive else MAX_IMAGE_PIXELS
    else:
        limit = PNG_WEBP_MAX_PIXELS
    if width * height > limit:
        raise MealPrecheckError(TOO_LARGE_DETAIL)


def check_size(width: int, height: int) -> None:
    """짧은 변 224px 미만이면 너무 작음. 헤더(원본) 크기로 봄: JPEG를 작게 풀면(draft) 풀린 크기는 원본보다 작아서"""
    if min(width, height) < MIN_SHORT_SIDE:
        raise MealPrecheckError(TOO_SMALL_DETAIL)


def load_pixels(image: Image.Image) -> None:
    """픽셀을 풂. 헤더는 멀쩡한데 중간에 끊긴 파일도 여기서 형식 422 (500이 나지 않게)"""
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

    - 16비트 회색(I;16 등) → 8비트 L (상위 8비트), tRNS 투명색이 있으면 LA. 그대로 두면 분류 워커의 convert("RGB")가
      255에서 잘라 흰 사진이 됨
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
        return gray_16_to_8(image)
    has_alpha = image.mode == "PA" or "transparency" in image.info
    return image.convert("RGBA" if has_alpha else "RGB")


def gray_16_to_8(image: Image.Image) -> Image.Image:
    """16비트 회색 → 8비트 L (상위 8비트). tRNS 투명색이 있으면 원본 16비트 값으로 투명한 곳을 찾아 LA로 (줄인 뒤엔 다른 값과 섞임)"""
    pixels = np.asarray(image, dtype=np.uint32)
    gray = Image.fromarray(np.clip(pixels >> 8, 0, 255).astype(np.uint8))  # uint8 2차원 → L
    transparent = image.info.get("transparency")
    if not isinstance(transparent, int):
        return gray
    gray.putalpha(Image.fromarray(np.where(pixels == transparent, 0, 255).astype(np.uint8)))
    return gray


def rgb_for_checks(image: Image.Image) -> Image.Image:
    """밝기, 흐림, 얼굴 검사용 RGB. 투명한 곳은 흰 배경에 얹음 (그대로 RGB로 바꾸면 검게 돼서 "너무 어두워요"로 잘못 걸림)"""
    if "A" not in image.getbands():
        return image.convert("RGB")
    background = Image.new("RGBA", image.size, (255, 255, 255, 255))
    return Image.alpha_composite(background, image.convert("RGBA")).convert("RGB")


def check_size_of(width: int, height: int) -> tuple[int, int]:
    """검사용 크기. 줄이기만 하고 키우지 않음: 배율 = min(1, 640 ÷ 짧은 변, 1,280 ÷ 긴 변) (api.md 10-1)

    응답 시간을 줄이려고 줄인 사진으로 검사하고, 기준값도 같은 크기로 정함. 가는 사진도 긴 변 기준으로 줄어서 커지지 않음
    """
    scale = min(1.0, CHECK_SHORT_SIDE / min(width, height), CHECK_LONG_SIDE / max(width, height))
    if scale == 1.0:
        return width, height
    return max(round(width * scale), 1), max(round(height * scale), 1)


def gray_for_checks(image: Image.Image) -> np.ndarray:
    """검사용 회색 배열 (0~255). 투명한 곳은 흰 배경 (rgb_for_checks)"""
    rgb = rgb_for_checks(image)
    size = check_size_of(*rgb.size)
    if size != rgb.size:
        rgb = rgb.resize(size, Image.Resampling.BILINEAR)
    return np.asarray(rgb.convert("L"))


def check_brightness(gray: np.ndarray) -> None:
    """평균 밝기가 너무 낮거나 높으면 걸림"""
    mean = float(gray.mean())
    if mean < DARK_MEAN_MAX or mean > BRIGHT_MEAN_MIN:
        raise MealPrecheckError(BRIGHTNESS_DETAIL)


def check_blur(gray: np.ndarray) -> None:
    """라플라시안 분산(경계가 얼마나 또렷한지)이 낮으면 흐림"""
    if float(cv2.Laplacian(gray, cv2.CV_64F).var()) < BLUR_VARIANCE_MIN:
        raise MealPrecheckError(BLUR_DETAIL)


def check_selfie(gray: np.ndarray, face_detector: FaceDetector) -> None:
    """가장 큰 얼굴 상자가 사진 면적의 FACE_AREA_RATIO_MIN 이상이면 셀카로 봄 (뒤에 작게 지나가는 사람은 통과)"""
    photo_area = gray.shape[0] * gray.shape[1]
    if any(width * height >= FACE_AREA_RATIO_MIN * photo_area for _, _, width, height in face_detector(gray)):
        raise MealPrecheckError(SELFIE_DETAIL)


def detect_faces(gray: np.ndarray) -> list[tuple[int, int, int, int]]:
    """OpenCV 기본 정면 얼굴 검출기 (x, y, 가로, 세로). 기준보다 작은 얼굴은 처음부터 찾지 않음 (빠르고 오탐도 줄어듦)"""
    min_side = int(math.sqrt(FACE_AREA_RATIO_MIN * gray.shape[0] * gray.shape[1]))
    faces = face_cascade().detectMultiScale(
        gray, scaleFactor=1.1, minNeighbors=FACE_MIN_NEIGHBORS, minSize=(min_side, min_side)
    )
    return [(int(x), int(y), int(width), int(height)) for x, y, width, height in faces]


def face_cascade() -> cv2.CascadeClassifier:
    """스레드마다 하나 (10-1은 run_in_threadpool로 여러 스레드에서 부르는데, CascadeClassifier는 동시 사용 보장이 없음)"""
    cascade = getattr(_thread_local, "face_cascade", None)
    if cascade is None:
        cascade = cv2.CascadeClassifier(os.path.join(cv2.data.haarcascades, FACE_CASCADE_FILE))  # type: ignore[attr-defined]  # cv2.data는 타입 정보에 없음
        if cascade.empty():
            raise RuntimeError(f"얼굴 검출기 파일을 읽지 못했어요 ({FACE_CASCADE_FILE})")
        _thread_local.face_cascade = cascade
    return cascade
