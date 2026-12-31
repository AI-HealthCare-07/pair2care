"""음식 영양 초기 데이터 등록·갱신 : 분류 모델 58종 + 검색용 음식 (REQ-FOOD-002, docs/erd.md 식단 메모).

식약처 통합식품영양성분정보(음식)에서 뽑아 1인분으로 환산해 둔 CSV(여현지 검증)를 `foods`에 넣음.
CSV 값은 이미 1인분 값이라 여기서 다시 환산하지 않음. CSV 원본은 레포에 커밋하지 않음.

- 전체 행을 먼저 검증하고, 하나라도 틀리면 DB에 손대지 않고 멈춤
- `model_label`이 빈 행은 검색용 음식 (DB에 null). 라벨이 있는 행은 분류 모델 음식이 빠짐없이 한 번씩 있어야 하고,
  라벨이 하나도 없는 검색용 파일은 분류 음식 검증을 하지 않음. `model_label` 열 자체는 항상 있어야 함.
  이름이 분류 음식과 같은데 라벨이 비어 있으면 라벨이 빠진 것으로 보고 오류
- 데이터 행의 열 개수가 헤더와 다르면 오류 (모자란 열을 빈 영양값 null로 받지 않음)
- `mfds_code`(식약처 식품코드) 기준으로 있으면 갱신, 없으면 등록 → 기존 Food ID 유지 (meals.food_id가 가리킴)
- DELETE 후 INSERT 안 함. CSV에 없는 기존 행도 지우지 않고 경고만 남김
- 다른 식품코드 행이 이미 같은 `model_label`을 쓰고 있으면 고치지 않고 오류로 멈춤
- 같은 식품코드 행이 DB에서 다른 `model_label`을 쓰고 있어도 오류로 멈춤 (기존 Food ID가 다른 음식이 되는 것 방지).
  라벨이 있던 행에 빈 라벨이 들어와도 멈춤. 반대로 라벨이 없던 검색용 음식에 라벨을 붙이는 것은 됨 (Food ID 유지)
- 12/18 운영에 넣은 검색용 CSV(250행)는 그대로 다시 넣지 못함 (라벨 없는 떡볶이, 쌀밥 등 분류 음식 이름에서 멈춤).
  라벨이 있는 행은 0개나 분류 음식 수와 같아야 해서 새 음식 행에만 라벨을 채운 파일도 멈춤 (`check_row_count`).
  검색용 음식을 고칠 때는 분류 음식 행까지 합쳐 라벨이 모두 든 파일을 쓰거나, 분류 음식 행을 뺀 검색용 파일을 씀
- 등록·갱신은 한 트랜잭션 → 중간에 실패하면 전부 되돌림
- `data_date`(실제 데이터 기준일, YYYY-MM-DD)는 검증·로그만 하고 DB에 저장하지 않음 (Food 모델·ERD에 컬럼 없음).
  파일명 날짜(파일 버전)와 다를 수 있으니 대신 쓰지 않음. 행마다 다르면 경고와 날짜별 행 수를 남김

실행 (대상 DB를 로그로 먼저 보여 줌):
    uv run python -m scripts.seed_foods /path/to/foods_seed.csv --dry-run   # 검증만
    uv run python -m scripts.seed_foods /path/to/foods_seed.csv
ENV=prod에서는 `--allow-prod`를 같이 줄 때만 실행함.
"""

import argparse
import asyncio
import csv
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final

from tortoise import Tortoise
from tortoise.transactions import in_transaction

from app.core import config
from app.core import default_logger as logger
from app.core.config import Env
from app.core.db.databases import TORTOISE_ORM
from app.models.foods import Food, ServingUnit

# 분류 모델 클래스 58종 = 서빙 체크포인트 class_names (food-cls-v4, docs/erd.md). 27종 + 12/31에 더한 31종
EXPECTED_MODEL_LABELS: Final[frozenset[str]] = frozenset(
    {
        "간장게장",
        "갈비탕",
        "감자탕",
        "고등어구이",
        "김밥",
        "김치볶음밥",
        "김치전",
        "김치찌개",
        "깍두기",
        "냉면",
        "달걀말이",
        "달걀프라이",
        "닭갈비",
        "닭개장",
        "닭볶음탕",
        "돈가스",
        "된장찌개",
        "두부조림",
        "떡갈비",
        "떡만두국",
        "떡볶이",
        "라면",
        "만두",
        "멸치볶음",
        "미역국",
        "배추김치",
        "북어국",
        "비빔밥",
        "삼겹살구이",
        "삼계탕",
        "설렁탕",
        "소불고기",
        "수제비",
        "순대",
        "순두부찌개",
        "시금치나물",
        "쌀밥",
        "양념치킨",
        "어묵볶음",
        "유부초밥",
        "육개장",
        "잔치국수",
        "잡곡밥",
        "잡채",
        "장조림",
        "제육볶음",
        "족발",
        "짜장면",
        "짬뽕",
        "쫄면",
        "칼국수",
        "콩국수",
        "콩나물국",
        "콩나물무침",
        "콩자반",
        "파전",
        "프라이드치킨",
        "피자",
    }
)

NUTRIENT_FIELDS: Final[tuple[str, ...]] = ("kcal", "carbs_g", "sugar_g", "sodium_mg", "protein_g", "fat_g")
REQUIRED_TEXT_FIELDS: Final[tuple[str, ...]] = ("name", "mfds_code")
MODEL_LABEL_COLUMN: Final[str] = "model_label"  # 열은 필수, 값은 검색용 음식이면 빈 칸
DATA_DATE_COLUMN: Final[str] = "data_date"
# fromisoformat은 3.11+에서 "20260929" 같은 형식도 받으므로 YYYY-MM-DD 모양을 먼저 확인 (\d는 전각 숫자도 받아 [0-9] 사용)
DATA_DATE_PATTERN: Final[re.Pattern[str]] = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
# 원격 실행 스크립트(seed_foods_on_server.sh)가 출력에서 찾는 문구라 바꾸면 스크립트도 같이 고침
DATA_DATE_LOG_PREFIX: Final[str] = "데이터 기준일(data_date): "
DATA_DATE_MIXED_WARNING_PREFIX: Final[str] = "data_date가 행마다 다름: "
# 요약에 보여 줄 대상 DB 줄("대상 ENV=… DB=…")과 dry-run 통과 줄. 통과 줄이 정확히 1번 있어야 APPLY 질문으로 넘어감
TARGET_DB_LOG_PREFIX: Final[str] = "대상 "
DRY_RUN_PASSED_LOG: Final[str] = "--dry-run: DB 충돌 없음, 저장하지 않음"
# 원격 실행 스크립트가 저장 결과를 판정하는 표지 (바꾸면 seed_foods_on_server.sh도 같이 고침)
# - 커밋 완료: upsert_foods()가 정상 반환 = 트랜잭션 커밋 끝. 이후 단계(추가 조회·연결 종료)가 실패해도 저장은 된 것
# - 시드 중단: 쓰기 전 검증·DB 충돌(FoodSeedError)로 멈춤 = 저장 안 함.
#   logger.error("%s:\n%s")로 남겨 메시지 첫 줄이 "<표지>:"가 되게 함 (logger.exception으로 바꾸면 셸이 못 찾음)
TRANSACTION_COMMITTED_LOG: Final[str] = "foods 트랜잭션 커밋 완료"
SEED_ABORTED_LOG: Final[str] = "foods 시드 중단 (저장 안 함)"
# CSV에 꼭 있어야 하는 열 (variant_name·category·serving_source 등 나머지 열은 Food 모델에 없어 읽지 않음)
REQUIRED_COLUMNS: Final[tuple[str, ...]] = (
    *REQUIRED_TEXT_FIELDS,
    MODEL_LABEL_COLUMN,
    DATA_DATE_COLUMN,
    "is_default",
    "serving_size",
    "serving_unit",
    *NUTRIENT_FIELDS,
)
TEXT_MAX_LENGTHS: Final[dict[str, int]] = {"name": 150, "mfds_code": 100}
# Food의 DecimalField(max_digits=10, decimal_places=2)
DECIMAL_PLACES: Final[int] = 2
MAX_INTEGER_DIGITS: Final[int] = 8
CSV_ENCODING: Final[str] = "utf-8-sig"  # 엑셀에서 저장한 BOM 포함 파일
# csv.DictReader는 헤더보다 긴 행의 남는 값을 restkey 키 아래 리스트로 모음
EXTRA_VALUES_KEY: Final[str] = "__extra_values__"


class FoodSeedError(Exception):
    """CSV 검증 또는 DB 충돌로 시드를 멈춤. 메시지에 문제를 모두 모아 보여 줌."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("\n".join(errors))


@dataclass(frozen=True)
class FoodSeedRow:
    """Food 모델에 저장하는 필드만 담은 1행 (CSV 원문 행 번호는 오류 안내용)."""

    line_no: int
    name: str
    mfds_code: str
    model_label: str | None  # 검색용 음식은 None
    data_date: date  # 실제 데이터 기준일 (로그용, DB 저장 안 함 → to_food_values에 없음)
    serving_size: Decimal
    serving_unit: ServingUnit
    kcal: Decimal | None
    carbs_g: Decimal | None
    sugar_g: Decimal | None
    sodium_mg: Decimal | None
    protein_g: Decimal | None
    fat_g: Decimal | None

    @property
    def display_name(self) -> str:
        """로그에 쓰는 이름 (Food.display_name과 같은 규칙)."""
        return self.model_label or self.name

    def to_food_values(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "serving_size": self.serving_size,
            "serving_unit": self.serving_unit,
            "mfds_code": self.mfds_code,
            "model_label": self.model_label,
            **{nutrient: getattr(self, nutrient) for nutrient in NUTRIENT_FIELDS},
        }


@dataclass
class SeedSummary:
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)


def parse_decimal(raw: str, column: str, line_no: int, errors: list[str]) -> Decimal | None:
    """빈 칸은 None(값 없음), "0"은 Decimal 0으로 구분. 환산·반올림하지 않고 형식만 확인."""
    text = raw.strip()
    if text == "":
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        errors.append(f"{line_no}행 {column}: 숫자가 아님 ({text!r})")
        return None
    if not value.is_finite():
        errors.append(f"{line_no}행 {column}: 유한한 숫자가 아님 ({text!r})")
        return None
    if value < 0:
        errors.append(f"{line_no}행 {column}: 음수 ({text})")
        return None
    exponent = value.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -DECIMAL_PLACES and value != value.quantize(Decimal("0.01")):
        errors.append(f"{line_no}행 {column}: 소수 {DECIMAL_PLACES}자리를 넘음 ({text}) — 임의로 반올림하지 않음")
        return None
    if value >= Decimal(10) ** MAX_INTEGER_DIGITS:
        errors.append(f"{line_no}행 {column}: 값이 너무 큼 ({text})")
        return None
    return value


def parse_data_date(raw: str, line_no: int, errors: list[str]) -> date | None:
    """YYYY-MM-DD이고 달력에 있는 날짜만 받음 (2026-02-30, 20260929 거부)."""
    text = raw.strip()
    if not text:
        errors.append(f"{line_no}행 {DATA_DATE_COLUMN}: 필수 값이 비어 있음")
        return None
    if not DATA_DATE_PATTERN.fullmatch(text):
        errors.append(f"{line_no}행 {DATA_DATE_COLUMN}: YYYY-MM-DD 형식이 아님 ({text!r})")
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        errors.append(f"{line_no}행 {DATA_DATE_COLUMN}: 없는 날짜 ({text})")
        return None


def read_model_label(raw_row: dict[str, Any]) -> str | None:
    """빈 칸은 None (검색용 음식). 빈 문자열로 저장하면 UNIQUE에 걸리고 라벨이 있는 것처럼 보임."""
    return (raw_row.get(MODEL_LABEL_COLUMN) or "").strip() or None


def parse_row(raw_row: dict[str, str], line_no: int, errors: list[str]) -> FoodSeedRow | None:
    row_errors: list[str] = []
    texts: dict[str, str] = {}
    for column in REQUIRED_TEXT_FIELDS:
        text = (raw_row.get(column) or "").strip()
        if not text:
            row_errors.append(f"{line_no}행 {column}: 필수 값이 비어 있음")
        elif len(text) > TEXT_MAX_LENGTHS[column]:
            row_errors.append(f"{line_no}행 {column}: {TEXT_MAX_LENGTHS[column]}자를 넘음")
        texts[column] = text

    # Food는 음식당 1행이라 기본 변형(is_default=True) 행만 받음 (docs/erd.md 정할 것: variant는 1차 범위 밖)
    is_default = (raw_row.get("is_default") or "").strip()
    if is_default.lower() != "true":
        row_errors.append(f"{line_no}행 is_default: True만 받음 ({is_default!r})")

    model_label = read_model_label(raw_row)
    if model_label is not None and model_label not in EXPECTED_MODEL_LABELS:
        row_errors.append(f"{line_no}행 model_label: 분류 모델 음식에 없는 라벨 ({model_label!r})")

    unit_text = (raw_row.get("serving_unit") or "").strip()
    serving_unit: ServingUnit | None = None
    if unit_text not in {unit.value for unit in ServingUnit}:
        row_errors.append(f"{line_no}행 serving_unit: G 또는 ML이어야 함 ({unit_text!r})")
    else:
        serving_unit = ServingUnit(unit_text)

    serving_size_text = (raw_row.get("serving_size") or "").strip()
    serving_size = parse_decimal(serving_size_text, "serving_size", line_no, row_errors)
    if not serving_size_text:
        row_errors.append(f"{line_no}행 serving_size: 필수 값이 비어 있음")
    elif serving_size is not None and serving_size == 0:
        row_errors.append(f"{line_no}행 serving_size: 0보다 커야 함")

    data_date = parse_data_date(raw_row.get(DATA_DATE_COLUMN) or "", line_no, row_errors)

    nutrients = {
        nutrient: parse_decimal(raw_row.get(nutrient) or "", nutrient, line_no, row_errors)
        for nutrient in NUTRIENT_FIELDS
    }

    if row_errors:
        errors.extend(row_errors)
        return None
    # row_errors가 비면 셋 다 채워짐
    assert serving_size is not None and serving_unit is not None and data_date is not None
    return FoodSeedRow(
        line_no=line_no,
        name=texts["name"],
        mfds_code=texts["mfds_code"],
        model_label=model_label,
        data_date=data_date,
        serving_size=serving_size,
        serving_unit=serving_unit,
        **nutrients,
    )


def check_column_count(raw_row: dict[str, Any], header_size: int, line_no: int, errors: list[str]) -> bool:
    """행의 열 개수가 헤더와 같은지 확인. DictReader는 모자란 열을 None, 남는 열을 restkey로 채우므로 그걸로 판단."""
    extra_values = raw_row.get(EXTRA_VALUES_KEY)
    if extra_values is not None:
        errors.append(f"{line_no}행: 열 개수가 헤더({header_size}개)보다 많음 ({header_size + len(extra_values)}개)")
        return False
    filled_count = sum(1 for value in raw_row.values() if value is not None)
    if filled_count != header_size:
        errors.append(f"{line_no}행: 열 개수가 헤더({header_size}개)보다 적음 ({filled_count}개)")
        return False
    return True


def check_duplicates(rows: list[FoodSeedRow], errors: list[str]) -> None:
    for key in ("mfds_code", "model_label"):
        seen: dict[str, int] = {}
        for row in rows:
            value = getattr(row, key)
            if value is None:
                continue  # 검색용 음식의 빈 라벨은 여러 행이어도 됨
            if value in seen:
                errors.append(f"{row.line_no}행 {key}: {seen[value]}행과 중복 ({value!r})")
            else:
                seen[value] = row.line_no


def check_row_count(raw_rows: list[dict[str, Any]], errors: list[str]) -> None:
    """라벨이 있는 행은 분류 모델 음식 수여야 함. 하나도 없으면 검색용 파일로 보고 행 수를 따지지 않음."""
    if not raw_rows:
        errors.append("데이터 행이 없음")
        return
    labeled_count = sum(read_model_label(raw_row) is not None for raw_row in raw_rows)
    if labeled_count not in (0, len(EXPECTED_MODEL_LABELS)):
        errors.append(f"model_label이 있는 행이 {len(EXPECTED_MODEL_LABELS)}개가 아님 ({labeled_count}개)")


def check_blank_labels(rows: list[FoodSeedRow], errors: list[str]) -> None:
    """분류 음식인데 라벨이 빈 행을 막음 (라벨 열만 통째로 빈 분류 음식 파일이 검색용으로 들어가는 것 방지).

    이름이 분류 음식과 정확히 같은 행만 봄. 이름이 라벨과 다른 음식(게장_간장, 콤비네이션피자 등)은 못 잡지만 나머지에서 멈춤.
    """
    for row in rows:
        if row.model_label is None and row.name in EXPECTED_MODEL_LABELS:
            errors.append(f"{row.line_no}행 model_label: 분류 모델 음식({row.name!r})인데 라벨이 비어 있음")


def check_label_coverage(rows: list[FoodSeedRow], errors: list[str]) -> None:
    labels = {row.model_label for row in rows if row.model_label is not None}
    if not labels:
        return  # 검색용 음식만 있는 파일
    missing = sorted(EXPECTED_MODEL_LABELS - labels)
    if missing:
        errors.append(f"model_label 누락: {', '.join(missing)}")


def load_food_rows(csv_path: Path) -> list[FoodSeedRow]:
    """CSV 전체를 읽고 검증. 하나라도 틀리면 FoodSeedError (DB 접근 전)."""
    with csv_path.open(encoding=CSV_ENCODING, newline="") as csv_file:
        reader = csv.DictReader(csv_file, restkey=EXTRA_VALUES_KEY)
        header = list(reader.fieldnames or [])
        missing_columns = [column for column in REQUIRED_COLUMNS if column not in header]
        if missing_columns:
            raise FoodSeedError([f"CSV 열 누락: {', '.join(missing_columns)}"])
        raw_rows: list[dict[str, Any]] = list(reader)

    errors: list[str] = []
    check_row_count(raw_rows, errors)

    rows: list[FoodSeedRow] = []
    for line_no, raw_row in enumerate(raw_rows, start=2):  # 1행은 헤더
        if not check_column_count(raw_row, len(header), line_no, errors):
            continue  # 열이 밀린 행은 값 검증 없이 오류만 남김
        parsed = parse_row(raw_row, line_no, errors)
        if parsed is not None:
            rows.append(parsed)

    check_duplicates(rows, errors)
    check_blank_labels(rows, errors)
    if not errors:
        check_label_coverage(rows, errors)
    if errors:
        raise FoodSeedError(errors)
    return rows


def count_data_dates(rows: list[FoodSeedRow]) -> dict[date, int]:
    """data_date별 행 수 (날짜 오름차순)."""
    counts = Counter(row.data_date for row in rows)
    return dict(sorted(counts.items()))


def format_data_date_counts(counts: dict[date, int]) -> str:
    return ", ".join(f"{data_date.isoformat()}({count}행)" for data_date, count in counts.items())


def log_data_dates(rows: list[FoodSeedRow]) -> None:
    """실제 데이터 기준일을 로그로 남김. 행마다 다르면 오류로 멈추지 않고 경고 + 날짜별 행 수."""
    counts = count_data_dates(rows)
    summary = format_data_date_counts(counts)
    logger.info("%s%s", DATA_DATE_LOG_PREFIX, summary)
    if len(counts) > 1:
        logger.warning("%s%s", DATA_DATE_MIXED_WARNING_PREFIX, summary)


async def check_db_conflicts(rows: list[FoodSeedRow]) -> None:
    """식품코드·라벨 짝이 DB와 어긋나면 멈춤 (라벨을 임의로 옮기거나 고치지 않음).

    - 다른 식품코드 행이 같은 model_label을 이미 씀
    - 같은 식품코드 행이 다른 model_label을 씀 → 갱신하면 기존 Food ID가 다른 음식이 됨
      (CSV 라벨이 빈 칸이어도 멈춤. 지워지면 사진 분류가 그 음식을 못 찾음. DB 라벨이 null이면 새로 붙이는 것이라 통과)
    """
    labels = [row.model_label for row in rows if row.model_label is not None]
    existing_by_label = await Food.filter(model_label__in=labels)
    code_by_label = {food.model_label: food.mfds_code for food in existing_by_label}
    existing_by_code = await Food.filter(mfds_code__in=[row.mfds_code for row in rows])
    label_by_code = {food.mfds_code: food.model_label for food in existing_by_code if food.model_label is not None}
    errors: list[str] = []
    for row in rows:
        if row.model_label in code_by_label and code_by_label[row.model_label] != row.mfds_code:
            errors.append(
                f"{row.line_no}행 model_label {row.model_label!r}: DB의 다른 식품코드 {code_by_label[row.model_label]!r}가 "
                f"이미 사용 중 (CSV 식품코드 {row.mfds_code!r}) — 담당자와 확인 후 직접 정리해 주세요"
            )
        if row.mfds_code in label_by_code and label_by_code[row.mfds_code] != row.model_label:
            errors.append(
                f"{row.line_no}행 mfds_code {row.mfds_code!r}: DB에서 다른 model_label {label_by_code[row.mfds_code]!r}에 "
                f"연결됨 (CSV model_label {row.model_label!r}) — 담당자와 확인 후 직접 정리해 주세요"
            )
    if errors:
        raise FoodSeedError(errors)


async def upsert_foods(rows: list[FoodSeedRow]) -> SeedSummary:
    """mfds_code 기준 등록·갱신. 한 트랜잭션이라 중간 실패 시 전부 되돌림."""
    summary = SeedSummary()
    async with in_transaction():
        await check_db_conflicts(rows)
        foods_by_code = {food.mfds_code: food for food in await Food.filter(mfds_code__in=[r.mfds_code for r in rows])}
        for row in rows:
            values = row.to_food_values()
            food = foods_by_code.get(row.mfds_code)
            if food is None:
                await Food.create(**values)
                summary.created.append(row.display_name)
                continue
            changed = [name for name, value in values.items() if getattr(food, name) != value]
            if not changed:
                summary.unchanged.append(row.display_name)
                continue
            for name in changed:
                setattr(food, name, values[name])
            await food.save(update_fields=changed)
            summary.updated.append(f"{row.display_name}({', '.join(changed)})")
    return summary


async def warn_foods_not_in_csv(rows: list[FoodSeedRow]) -> None:
    codes = [row.mfds_code for row in rows]
    extra = [(food.display_name, food.mfds_code) for food in await Food.exclude(mfds_code__in=codes)]
    if extra:
        logger.warning("CSV에 없는 기존 foods 행 %d개 (지우지 않음): %s", len(extra), extra)


def check_seed_allowed(env: Env, is_prod_allowed: bool) -> None:
    if env == Env.PROD and not is_prod_allowed:
        raise SystemExit("ENV=prod에서는 --allow-prod를 같이 줄 때만 음식 시드를 넣어요.")


def describe_target_db() -> str:
    return f"ENV={config.ENV.value} DB={config.DB_USER}@{config.DB_HOST}:{config.DB_PORT}/{config.DB_NAME}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="음식 영양 시드(foods, 분류 모델 음식과 검색용 음식) 등록·갱신")
    parser.add_argument("csv_path", type=Path, help="식약처 기반 1인분 환산 CSV 경로 (레포 밖 파일)")
    parser.add_argument("--dry-run", action="store_true", help="CSV와 DB 충돌만 확인하고 저장하지 않음")
    parser.add_argument("--allow-prod", action="store_true", help="ENV=prod에서 실행할 때 필요")
    return parser


async def run(csv_path: Path, is_dry_run: bool) -> None:
    rows = load_food_rows(csv_path)
    logger.info("CSV 검증 통과: %d행 (%s)", len(rows), csv_path.name)
    labeled_count = sum(row.model_label is not None for row in rows)
    logger.info("분류 모델 음식 %d행, 검색용 음식(model_label 없음) %d행", labeled_count, len(rows) - labeled_count)
    log_data_dates(rows)
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        if is_dry_run:
            await check_db_conflicts(rows)
            logger.info(DRY_RUN_PASSED_LOG)
            return
        summary = await upsert_foods(rows)
        logger.info(TRANSACTION_COMMITTED_LOG)
        await warn_foods_not_in_csv(rows)
    finally:
        await Tortoise.close_connections()
    logger.info(
        "foods 시드 완료: 등록 %d, 갱신 %d, 그대로 %d",
        len(summary.created),
        len(summary.updated),
        len(summary.unchanged),
    )
    if summary.updated:
        logger.info("갱신: %s", "; ".join(summary.updated))


def main() -> None:
    args = build_parser().parse_args()
    logger.info("%s%s", TARGET_DB_LOG_PREFIX, describe_target_db())
    check_seed_allowed(config.ENV, args.allow_prod)
    if not args.csv_path.is_file():
        raise SystemExit(f"CSV 파일이 없어요: {args.csv_path}")
    try:
        asyncio.run(run(args.csv_path, args.dry_run))
    except FoodSeedError as error:
        logger.error("%s:\n%s", SEED_ABORTED_LOG, error)
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
