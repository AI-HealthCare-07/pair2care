"""식단 사진 사전 점검 기준값 실험 (app/services/meal_precheck.py의 밝기, 흐림, 셀카 기준).

음식 사진 폴더(레포 밖)를 서버와 같은 순서로 열어 검사용 회색 사진을 만들고, 검사별 값의 분포와
지금 기준으로 잘못 막는 비율을 봄. 일부러 흐리게, 어둡게, 밝게 만든 사진이 걸리는지도 같이 봄.
사진과 결과 CSV는 커밋하지 않음 (라이선스 Unknown).

    uv run python -m ml.meal_precheck_thresholds <사진 폴더> [--csv 결과.csv]
"""

import argparse
import csv
import logging
import math
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Final

import cv2
import numpy as np

from app.services import meal_precheck
from app.services.meal_precheck import MealPrecheckError

logger = logging.getLogger(__name__)

# 사진으로 보는 확장자 (형식은 Pillow가 실제 내용으로 판단, 10-1이 받지 않는 형식은 따로 셈)
IMAGE_SUFFIXES: Final = frozenset({".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"})

# 얼굴 분포를 보려고 기준보다 훨씬 작은 얼굴까지 찾음 (검사용 사진 면적의 0.5%)
SURVEY_FACE_RATIO: Final = 0.005

# 일부러 망가뜨린 사진: 흐림(가우시안 σ, 검사용 크기 기준), 어둡게(밝기 × 배율), 밝게(흰색 쪽으로 남은 거리 × 배율)
BLUR_SIGMA: Final = 4.0
DARK_FACTOR: Final = 0.15
BRIGHT_FACTOR: Final = 0.1

PERCENTILES: Final = (0.1, 0.5, 1, 5, 50, 95, 99, 99.5, 99.9)


@dataclass(frozen=True)
class Measurement:
    path: str
    status: str  # measured / format / too_small / unreadable
    mean: float = math.nan
    blur_variance: float = math.nan
    face_ratio: float = 0.0
    blurred_variance: float = math.nan
    darkened_mean: float = math.nan
    brightened_mean: float = math.nan


def measure(path: Path) -> Measurement:
    """서버와 같은 순서로 검사용 회색 사진을 만들고 값을 잼 (기준 판정은 하지 않음)"""
    try:
        image = meal_precheck.open_header(path.read_bytes())
        meal_precheck.check_size(*image.size)
        image.draft(None, meal_precheck.storage_size(*image.size))
        meal_precheck.load_pixels(image)
    except MealPrecheckError as error:
        status = "too_small" if error.detail == meal_precheck.TOO_SMALL_DETAIL else "format"
        return Measurement(str(path), status)
    gray = meal_precheck.gray_for_checks(meal_precheck.normalize_mode(meal_precheck.apply_orientation(image)))
    blurred = cv2.GaussianBlur(gray, (0, 0), BLUR_SIGMA)
    return Measurement(
        path=str(path),
        status="measured",
        mean=float(gray.mean()),
        blur_variance=laplacian_variance(gray),
        face_ratio=largest_face_ratio(gray),
        blurred_variance=laplacian_variance(blurred),
        darkened_mean=float(gray.mean()) * DARK_FACTOR,
        brightened_mean=255 - (255 - float(gray.mean())) * BRIGHT_FACTOR,
    )


def laplacian_variance(gray: np.ndarray) -> float:
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def largest_face_ratio(gray: np.ndarray) -> float:
    """가장 큰 얼굴 상자 ÷ 사진 면적 (서버 검출기와 같은 설정, 최소 크기만 작게)"""
    photo_area = gray.shape[0] * gray.shape[1]
    min_side = int(math.sqrt(SURVEY_FACE_RATIO * photo_area))
    faces = meal_precheck.face_cascade().detectMultiScale(
        gray, scaleFactor=1.1, minNeighbors=meal_precheck.FACE_MIN_NEIGHBORS, minSize=(min_side, min_side)
    )
    return max((float(width * height) / photo_area for _, _, width, height in faces), default=0.0)


def find_images(folder: Path) -> list[Path]:
    return sorted(path for path in folder.rglob("*") if path.suffix.lower() in IMAGE_SUFFIXES)


def report(results: list[Measurement]) -> None:
    measured = [result for result in results if result.status == "measured"]
    for status in ("format", "too_small", "unreadable"):
        logger.info("%s: %d장", status, sum(result.status == status for result in results))
    logger.info("잰 사진: %d장", len(measured))
    if not measured:  # 다 작거나 못 읽으면 백분위를 낼 값이 없음
        return

    means = np.array([result.mean for result in measured])
    variances = np.array([result.blur_variance for result in measured])
    face_ratios = np.array([result.face_ratio for result in measured])
    log_percentiles("평균 밝기", means)
    log_percentiles("라플라시안 분산", variances)
    logger.info(
        "얼굴 검출: %d장, 비율 상위 %s",
        int((face_ratios > 0).sum()),
        ", ".join(f"{ratio:.3f}" for ratio in sorted(face_ratios, reverse=True)[:10]),
    )

    is_dark = means < meal_precheck.DARK_MEAN_MAX
    is_bright = means > meal_precheck.BRIGHT_MEAN_MIN
    is_blurry = variances < meal_precheck.BLUR_VARIANCE_MIN
    is_selfie = face_ratios >= meal_precheck.FACE_AREA_RATIO_MIN
    is_rejected = is_dark | is_bright | is_blurry | is_selfie
    logger.info(
        "지금 기준으로 잘못 막음: 어두움 %d, 밝음 %d, 흐림 %d, 셀카 %d → 합 %d장 (%.2f%%)",
        is_dark.sum(),
        is_bright.sum(),
        is_blurry.sum(),
        is_selfie.sum(),
        is_rejected.sum(),
        100 * is_rejected.mean(),
    )
    caught_blur = np.array([result.blurred_variance for result in measured]) < meal_precheck.BLUR_VARIANCE_MIN
    caught_dark = np.array([result.darkened_mean for result in measured]) < meal_precheck.DARK_MEAN_MAX
    caught_bright = np.array([result.brightened_mean for result in measured]) > meal_precheck.BRIGHT_MEAN_MIN
    logger.info(
        "망가뜨린 사진을 잡음: 흐림(σ=%.0f) %.1f%%, 어둡게(×%.2f) %.1f%%, 밝게(×%.1f) %.1f%%",
        BLUR_SIGMA,
        100 * caught_blur.mean(),
        DARK_FACTOR,
        100 * caught_dark.mean(),
        BRIGHT_FACTOR,
        100 * caught_bright.mean(),
    )


def log_percentiles(name: str, values: np.ndarray) -> None:
    logger.info(
        "%s 백분위: %s",
        name,
        ", ".join(
            f"p{percentile:g}={value:.1f}"
            for percentile, value in zip(PERCENTILES, np.percentile(values, PERCENTILES), strict=True)
        ),
    )


def write_csv(results: list[Measurement], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=[field.name for field in fields(Measurement)])
        writer.writeheader()
        writer.writerows(asdict(result) for result in results)
    logger.info("저장: %s", path)


def measure_safely(path: Path) -> Measurement:
    """한 장이 예상 못 한 이유로 깨져도 전체 실험은 계속함"""
    try:
        return measure(path)
    except Exception:  # noqa: BLE001 - 실험 스크립트, 깨진 사진은 따로 셈
        logger.exception("못 읽음: %s", path)
        return Measurement(str(path), "unreadable")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--csv", type=Path, help="사진별 값 CSV (레포 밖에 저장)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    paths = find_images(args.folder)
    logger.info("사진 %d장", len(paths))
    if not paths:
        logger.info("사진이 없어서 끝냄 (확장자: %s)", ", ".join(sorted(IMAGE_SUFFIXES)))
        return
    with ProcessPoolExecutor() as executor:
        results = list(executor.map(measure_safely, paths, chunksize=32))
    report(results)
    if args.csv:
        write_csv(results, args.csv)


if __name__ == "__main__":
    main()
