"""scripts/seed_foods.py: 음식 시드(분류 모델 58종 + 검색용 음식) 검증·등록·갱신 (REQ-FOOD-002).

모든 값은 가상 데이터 (가짜 식품코드·음식명·영양값). 실제 식약처 CSV는 쓰지 않음.
"""

import csv
import re
import sys
import tempfile
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from tortoise.contrib.test import TruncationTestCase

from ai_worker.tasks.meal_recommendation_facts import BROTH_MODEL_LABELS, NON_BROTH_MODEL_LABELS
from app.core import config
from app.core.config import Env
from app.models.foods import Food, ServingUnit
from app.models.meals import Meal
from app.models.users import User
from scripts import seed_foods
from scripts.seed_foods import (
    EXPECTED_MODEL_LABELS,
    TRANSACTION_COMMITTED_LOG,
    FoodSeedError,
    check_seed_allowed,
    count_data_dates,
    describe_target_db,
    load_food_rows,
    log_data_dates,
    main,
    run,
    upsert_foods,
)

HEADER = [
    "model_label",
    "variant_name",
    "is_default",
    "name",
    "mfds_code",
    "category",
    "origin_cd",
    "data_date",
    "serving_size",
    "serving_unit",
    "serving_source",
    "kcal",
    "protein_g",
    "fat_g",
    "carbs_g",
    "sugar_g",
    "sodium_mg",
    "check",
]
LABELS = sorted(EXPECTED_MODEL_LABELS)
LABEL_COUNT = len(LABELS)
# food-cls-v4에서 더한 31종 (12/31)
NEW_MODEL_LABELS = frozenset(
    (
        "쌀밥 잡곡밥 김치볶음밥 유부초밥 배추김치 깍두기 달걀말이 달걀프라이 멸치볶음 어묵볶음 콩나물무침 시금치나물 "
        "두부조림 장조림 콩자반 잡채 미역국 북어국 콩국수 소불고기 삼겹살구이 닭갈비 족발 양념치킨 프라이드치킨 떡갈비 "
        "고등어구이 만두 순대 김치전 파전"
    ).split()
)


def fake_rows() -> list[dict[str, str]]:
    """분류 모델 라벨 전부 + 가짜 식품코드·값. 0번 행은 탄수화물·지방 빈 칸(null), 당류 0.0(0)."""
    rows = []
    for index, label in enumerate(LABELS):
        rows.append(
            {
                "model_label": label,
                "variant_name": "",
                "is_default": "True",
                "name": f"가짜_{label}",
                "mfds_code": f"FAKE-{index:04d}",
                "category": "MEAL",
                "origin_cd": "4",
                "data_date": "2026-01-01",
                "serving_size": "500.0",
                "serving_unit": "ML" if index % 2 else "G",
                "serving_source": "가상 근거",
                "kcal": f"{100 + index}.5",
                "protein_g": "10.0",
                "fat_g": "5.0",
                "carbs_g": "20.0",
                "sugar_g": "1.0",
                "sodium_mg": "800.0",
                "check": "",
            }
        )
    rows[0].update({"carbs_g": "", "fat_g": "", "sugar_g": "0.0"})
    return rows


def fake_search_rows(count: int = 3) -> list[dict[str, str]]:
    """검색용 음식 : model_label 빈 칸, 나머지 열은 분류 음식 행과 같은 규칙 (가짜 식품코드·이름)."""
    return [
        {**fake_rows()[1], "model_label": "", "name": f"가짜검색음식{index}", "mfds_code": f"SEARCH-{index:04d}"}
        for index in range(count)
    ]


def write_csv(directory: Path, rows: list[dict[str, str]], header: list[str] | None = None) -> Path:
    path = directory / "fake_foods.csv"
    # 실제 파일처럼 BOM 포함 (utf-8-sig)
    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=header or HEADER, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return path


def write_raw_csv(directory: Path, lines: list[list[str]]) -> Path:
    """열 개수가 헤더와 다른 행을 그대로 쓰기 위해 DictWriter 대신 csv.writer 사용."""
    path = directory / "fake_foods_raw.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(HEADER)
        writer.writerows(lines)
    return path


def rows_as_lists(rows: list[dict[str, str]]) -> list[list[str]]:
    return [[row[column] for column in HEADER] for row in rows]


def load_with(tmp_path: Path, mutate: Callable[[list[dict[str, str]]], None]) -> None:
    rows = fake_rows()
    mutate(rows)
    load_food_rows(write_csv(tmp_path, rows))


# ---------- CSV 검증 (DB 접근 전) ----------


def test_old_27_label_file_stops_after_58_class_model(tmp_path: Path) -> None:
    """food-cls-v4(58종) 뒤에는 옛 27종만 있는 파일을 받지 않음 (새 31종 라벨이 비면 사진 후보를 foods에서 못 찾음)."""
    old_rows = [row for row in fake_rows() if row["model_label"] not in NEW_MODEL_LABELS]

    with pytest.raises(FoodSeedError) as error_info:
        load_food_rows(write_csv(tmp_path, old_rows))

    assert NEW_MODEL_LABELS < EXPECTED_MODEL_LABELS and len(EXPECTED_MODEL_LABELS) == 58
    assert "model_label이 있는 행이 58개가 아님 (27개)" in error_info.value.errors


def test_seed_labels_match_broth_lists() -> None:
    """시드 라벨과 식단 추천의 국물 목록이 같은 음식을 가리킴 (분류 음식을 늘릴 때 한쪽만 고치면 실패, #494)."""
    assert not BROTH_MODEL_LABELS & NON_BROTH_MODEL_LABELS
    assert EXPECTED_MODEL_LABELS == BROTH_MODEL_LABELS | NON_BROTH_MODEL_LABELS


def test_pick_screen_says_same_food_count() -> None:
    """음식 고르기 화면(S-22)의 "AI는 N가지 음식을 알아봐요"가 분류 음식 수와 같음."""
    page = Path(__file__).parents[2] / "frontend/src/pages/MealPickPage.tsx"
    assert f"AI는 {LABEL_COUNT}가지 음식을 알아봐요" in page.read_text(encoding="utf-8")


def test_search_file_with_new_label_name_stops(tmp_path: Path) -> None:
    """12/17 검색용 CSV(라벨 없이 떡볶이 등)는 분류 음식 이름이 들어 있어 그대로 다시 넣지 못함. 넣으면 사진 분류 라벨이 지워짐."""
    rows = fake_search_rows(2)
    rows[1]["name"] = "떡볶이"

    with pytest.raises(FoodSeedError) as error_info:
        load_food_rows(write_csv(tmp_path, rows))

    assert error_info.value.errors == ["3행 model_label: 분류 모델 음식('떡볶이')인데 라벨이 비어 있음"]


def test_load_keeps_null_and_zero_apart_without_rescaling(tmp_path: Path) -> None:
    rows = load_food_rows(write_csv(tmp_path, fake_rows()))

    assert len(rows) == LABEL_COUNT
    first = rows[0]
    assert first.carbs_g is None and first.fat_g is None  # 빈 칸 → 정보 없음
    assert first.sugar_g == Decimal("0.0") and first.sugar_g is not None  # 0은 0
    assert first.serving_size == Decimal("500.0")  # CSV 값 그대로 (재환산 없음)
    assert first.kcal == Decimal("100.5")
    assert rows[1].serving_unit is ServingUnit.ML


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda rows: rows.pop(), f"model_label이 있는 행이 {LABEL_COUNT}개가 아님"),
        (lambda rows: rows[1].update(mfds_code=rows[0]["mfds_code"]), "mfds_code: 2행과 중복"),
        (lambda rows: rows[1].update(model_label=rows[0]["model_label"]), "model_label: 2행과 중복"),
        (lambda rows: rows[0].update(model_label="가짜음식"), "분류 모델 음식에 없는 라벨"),
        (lambda rows: rows[0].update(name=""), "name: 필수 값이 비어 있음"),
        (lambda rows: rows[0].update(mfds_code=" "), "mfds_code: 필수 값이 비어 있음"),
        (lambda rows: rows[0].update(serving_unit="KG"), "serving_unit: G 또는 ML"),
        (lambda rows: rows[0].update(serving_unit="g"), "serving_unit: G 또는 ML"),
        (lambda rows: rows[0].update(serving_size=""), "serving_size: 필수 값이 비어 있음"),
        (lambda rows: rows[0].update(serving_size="0"), "serving_size: 0보다 커야 함"),
        (lambda rows: rows[0].update(kcal="abc"), "kcal: 숫자가 아님"),
        (lambda rows: rows[0].update(kcal="NaN"), "kcal: 유한한 숫자가 아님"),
        (lambda rows: rows[0].update(sodium_mg="-1"), "sodium_mg: 음수"),
        (lambda rows: rows[0].update(protein_g="1.234"), "protein_g: 소수 2자리를 넘음"),
        (lambda rows: rows[0].update(kcal="100000000"), "kcal: 값이 너무 큼"),
        (lambda rows: rows[0].update(is_default="False"), "is_default: True만 받음"),
    ],
)
def test_load_rejects_invalid_rows(
    tmp_path: Path, mutate: Callable[[list[dict[str, str]]], None], message: str
) -> None:
    with pytest.raises(FoodSeedError, match=message):
        load_with(tmp_path, mutate)


def test_load_accepts_search_only_file(tmp_path: Path) -> None:
    """model_label이 하나도 없는 검색용 파일은 분류 음식 검증(행 수, 라벨 누락)을 하지 않음."""
    rows = load_food_rows(write_csv(tmp_path, fake_search_rows(250)))

    assert len(rows) == 250
    assert {row.model_label for row in rows} == {None}


def test_load_accepts_labeled_rows_with_search_rows(tmp_path: Path) -> None:
    rows = load_food_rows(write_csv(tmp_path, [*fake_rows(), *fake_search_rows()]))

    assert len(rows) == LABEL_COUNT + 3
    assert sum(row.model_label is not None for row in rows) == LABEL_COUNT


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda rows: rows[0].update(model_label=""), f"model_label이 있는 행이 {LABEL_COUNT}개가 아님"),
        (lambda rows: rows[-1].update(model_label="가짜피자"), "분류 모델 음식에 없는 라벨"),
        (lambda rows: rows[-1].update(mfds_code="SEARCH-0000"), f"mfds_code: {LABEL_COUNT + 2}행과 중복"),
        (lambda rows: rows[-1].update(name=""), "name: 필수 값이 비어 있음"),
        (lambda rows: rows[-1].update(kcal="abc"), "kcal: 숫자가 아님"),
    ],
)
def test_load_checks_mixed_file(tmp_path: Path, mutate: Callable[[list[dict[str, str]]], None], message: str) -> None:
    """라벨이 있는 행은 분류 음식 검증을 그대로, 검색용 행도 이름·코드·영양값 검증은 똑같이 받음."""
    rows = [*fake_rows(), *fake_search_rows()]
    mutate(rows)

    with pytest.raises(FoodSeedError, match=message):
        load_food_rows(write_csv(tmp_path, rows))


def test_load_rejects_model_foods_file_with_all_labels_blank(tmp_path: Path) -> None:
    """라벨 열만 통째로 빈 분류 음식 파일은 검색용 파일로 보지 않음 (이름이 분류 음식과 같은 행으로 알아봄)."""

    def blank_all_labels(rows: list[dict[str, str]]) -> None:
        for row, label in zip(rows, LABELS, strict=True):
            row.update(model_label=" ", name=label)
        rows[0]["name"] = "게장_간장"  # 실제 파일처럼 이름이 라벨과 다른 음식이 섞여 있어도 나머지로 멈춤

    with pytest.raises(FoodSeedError) as error_info:
        load_with(tmp_path, blank_all_labels)

    assert len(error_info.value.errors) == LABEL_COUNT - 1
    assert error_info.value.errors[0] == f"3행 model_label: 분류 모델 음식({LABELS[1]!r})인데 라벨이 비어 있음"


def test_load_accepts_search_food_whose_name_contains_model_label(tmp_path: Path) -> None:
    """이름에 분류 음식 이름이 들어 있을 뿐 다른 음식이면 검색용으로 받음."""
    rows = fake_search_rows(3)
    for row, name in zip(rows, ("비빔냉면", "돼지고기 김치찌개", "짬뽕밥"), strict=True):
        row["name"] = name

    assert [row.model_label for row in load_food_rows(write_csv(tmp_path, rows))] == [None, None, None]


def test_load_rejects_file_without_rows(tmp_path: Path) -> None:
    with pytest.raises(FoodSeedError, match="데이터 행이 없음"):
        load_food_rows(write_csv(tmp_path, []))


def test_load_collects_all_errors_at_once(tmp_path: Path) -> None:
    def break_two_rows(rows: list[dict[str, str]]) -> None:
        rows[0]["kcal"] = "abc"
        rows[5]["serving_unit"] = "L"

    with pytest.raises(FoodSeedError) as error_info:
        load_with(tmp_path, break_two_rows)
    assert len(error_info.value.errors) == 2


def test_load_rejects_missing_column(tmp_path: Path) -> None:
    header = [column for column in HEADER if column != "sodium_mg"]
    with pytest.raises(FoodSeedError, match="CSV 열 누락: sodium_mg"):
        load_food_rows(write_csv(tmp_path, fake_rows(), header))


def test_load_rejects_row_with_missing_columns(tmp_path: Path) -> None:
    lines = rows_as_lists(fake_rows())
    lines[2] = lines[2][: HEADER.index("sugar_g")]  # sugar_g 뒤 열이 빠짐 → 빈 영양값(null)으로 받으면 안 됨

    with pytest.raises(FoodSeedError) as error_info:
        load_food_rows(write_raw_csv(tmp_path, lines))

    assert error_info.value.errors == [f"4행: 열 개수가 헤더({len(HEADER)}개)보다 적음 ({HEADER.index('sugar_g')}개)"]


def test_load_rejects_row_with_extra_columns(tmp_path: Path) -> None:
    lines = rows_as_lists(fake_rows())
    lines[0] = [*lines[0], "남는값1", "남는값2"]

    with pytest.raises(FoodSeedError) as error_info:
        load_food_rows(write_raw_csv(tmp_path, lines))

    assert error_info.value.errors == [f"2행: 열 개수가 헤더({len(HEADER)}개)보다 많음 ({len(HEADER) + 2}개)"]


def test_load_accepts_rows_matching_header(tmp_path: Path) -> None:
    rows = load_food_rows(write_raw_csv(tmp_path, rows_as_lists(fake_rows())))

    assert len(rows) == LABEL_COUNT


def test_check_seed_allowed_blocks_prod_without_flag() -> None:
    with pytest.raises(SystemExit, match="--allow-prod"):
        check_seed_allowed(Env.PROD, is_prod_allowed=False)
    check_seed_allowed(Env.PROD, is_prod_allowed=True)
    check_seed_allowed(Env.LOCAL, is_prod_allowed=False)


# ---------- data_date (실제 데이터 기준일, DB에는 저장 안 함) ----------


def mixed_date_rows() -> list[dict[str, str]]:
    """4행, 8행만 2026-10-15, 나머지는 2026-09-29 (가상 날짜)."""
    rows = fake_rows()
    for index, row in enumerate(rows):
        row["data_date"] = "2026-10-15" if index in (3, 7) else "2026-09-29"
    return rows


def logged_messages(log_method: MagicMock) -> list[str]:
    """logger.info("%s%s", a, b)처럼 남긴 호출을 실제 출력 문구로 바꿈 (default_logger는 propagate=False라 caplog 불가)."""
    return [call.args[0] % call.args[1:] for call in log_method.call_args_list]


def test_load_reads_data_date_as_date(tmp_path: Path) -> None:
    rows = fake_rows()
    rows[0]["data_date"] = " 2026-09-29 "  # 앞뒤 공백은 다른 텍스트 열처럼 무시

    loaded = load_food_rows(write_csv(tmp_path, rows))

    assert loaded[0].data_date == date(2026, 9, 29)
    assert all(row.data_date == date(2026, 1, 1) for row in loaded[1:])


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ("", "data_date: 필수 값이 비어 있음"),
        ("  ", "data_date: 필수 값이 비어 있음"),
        ("2026/09/29", "data_date: YYYY-MM-DD 형식이 아님"),
        ("20260929", "data_date: YYYY-MM-DD 형식이 아님"),  # fromisoformat은 받지만 형식 통일을 위해 거부
        ("2026-9-29", "data_date: YYYY-MM-DD 형식이 아님"),
        ("2026-09-29T00:00", "data_date: YYYY-MM-DD 형식이 아님"),
        ("2026-02-30", "data_date: 없는 날짜"),
        ("2026-13-01", "data_date: 없는 날짜"),
    ],
)
def test_load_rejects_invalid_data_date(tmp_path: Path, raw: str, message: str) -> None:
    with pytest.raises(FoodSeedError, match=message):
        load_with(tmp_path, lambda rows: rows[0].update(data_date=raw))


def test_load_rejects_missing_data_date_column(tmp_path: Path) -> None:
    header = [column for column in HEADER if column != "data_date"]
    with pytest.raises(FoodSeedError, match="CSV 열 누락: data_date"):
        load_food_rows(write_csv(tmp_path, fake_rows(), header))


def test_load_collects_data_date_errors_with_others(tmp_path: Path) -> None:
    def break_two_rows(rows: list[dict[str, str]]) -> None:
        rows[0]["kcal"] = "abc"
        rows[1]["data_date"] = "2026-02-30"

    with pytest.raises(FoodSeedError) as error_info:
        load_with(tmp_path, break_two_rows)
    assert len(error_info.value.errors) == 2
    assert error_info.value.errors[1] == "3행 data_date: 없는 날짜 (2026-02-30)"


def test_count_data_dates_groups_by_date_in_order(tmp_path: Path) -> None:
    rows = load_food_rows(write_csv(tmp_path, mixed_date_rows()))

    assert list(count_data_dates(rows).items()) == [(date(2026, 9, 29), LABEL_COUNT - 2), (date(2026, 10, 15), 2)]


def test_log_data_dates_single_date_has_no_warning(tmp_path: Path) -> None:
    rows = fake_rows()
    for row in rows:
        row["data_date"] = "2026-09-29"
    loaded = load_food_rows(write_csv(tmp_path, rows))

    with patch.object(seed_foods, "logger") as mock_logger:
        log_data_dates(loaded)

    assert logged_messages(mock_logger.info) == [f"데이터 기준일(data_date): 2026-09-29({LABEL_COUNT}행)"]
    mock_logger.warning.assert_not_called()


def test_log_data_dates_warns_when_dates_differ(tmp_path: Path) -> None:
    loaded = load_food_rows(write_csv(tmp_path, mixed_date_rows()))

    with patch.object(seed_foods, "logger") as mock_logger:
        log_data_dates(loaded)

    assert logged_messages(mock_logger.info) == [
        f"데이터 기준일(data_date): 2026-09-29({LABEL_COUNT - 2}행), 2026-10-15(2행)"
    ]
    assert logged_messages(mock_logger.warning) == [
        f"data_date가 행마다 다름: 2026-09-29({LABEL_COUNT - 2}행), 2026-10-15(2행)"
    ]


def test_data_date_is_not_saved_to_food(tmp_path: Path) -> None:
    loaded = load_food_rows(write_csv(tmp_path, fake_rows()))

    assert "data_date" not in loaded[0].to_food_values()


# ---------- 원격 실행 스크립트가 찾는 출력 형식 ----------
# 셸은 로그 줄 "[시각] [레벨] [ai_worker] 메시지"에서 메시지 첫 줄을 그대로 비교함.
# 문구가 바뀌면 셸 판정이 조용히 "결과 불명"이 되거나 저장 단계로 못 가므로 문자열 그대로 고정

TARGET_DB_LINE_PATTERN = re.compile(r"^대상 ENV=\S+ DB=\S+@\S+:\d+/\S+$")


def run_main(argv: list[str], asyncio_run: MagicMock) -> tuple[MagicMock, int | str | None]:
    """main()을 DB·이벤트 루프 없이 실행 (asyncio.run을 가짜로 바꿔 run()은 실제로 돌지 않음). (로거, 종료 코드)."""
    with (
        patch.object(sys, "argv", ["seed_foods", *argv]),
        patch.object(seed_foods, "logger") as mock_logger,
        patch.object(seed_foods, "asyncio") as mock_asyncio,
        patch.object(seed_foods, "run", MagicMock()),
    ):
        mock_asyncio.run = asyncio_run
        try:
            main()
        except SystemExit as exit_error:
            return mock_logger, exit_error.code
    return mock_logger, None


def test_main_logs_target_db_line_first(tmp_path: Path) -> None:
    mock_logger, exit_code = run_main([str(write_csv(tmp_path, fake_rows())), "--dry-run"], MagicMock())

    first_line = logged_messages(mock_logger.info)[0]
    assert exit_code is None
    assert first_line == f"대상 {describe_target_db()}"
    assert TARGET_DB_LINE_PATTERN.fullmatch(first_line)
    if config.DB_PASSWORD:
        assert config.DB_PASSWORD not in first_line  # 비밀번호는 찍지 않음


def test_main_abort_marker_is_first_line_of_error(tmp_path: Path) -> None:
    failing_run = MagicMock(side_effect=FoodSeedError(["2행 kcal: 숫자가 아님 ('abc')"]))

    mock_logger, exit_code = run_main([str(write_csv(tmp_path, fake_rows()))], failing_run)

    assert exit_code == 1
    mock_logger.exception.assert_not_called()  # logger.error 형식이어야 표지 줄이 그대로 남음
    assert logged_messages(mock_logger.error)[0].split("\n") == [
        "foods 시드 중단 (저장 안 함):",
        "2행 kcal: 숫자가 아님 ('abc')",
    ]


def test_shell_facing_log_constants_unchanged() -> None:
    # seed_foods_on_server.sh 정규식과 같은 값. 바꾸려면 셸 스크립트도 같은 PR에서 고침
    assert seed_foods.TARGET_DB_LOG_PREFIX == "대상 "
    assert seed_foods.DRY_RUN_PASSED_LOG == "--dry-run: DB 충돌 없음, 저장하지 않음"
    assert seed_foods.DATA_DATE_LOG_PREFIX == "데이터 기준일(data_date): "
    assert seed_foods.DATA_DATE_MIXED_WARNING_PREFIX == "data_date가 행마다 다름: "
    assert seed_foods.TRANSACTION_COMMITTED_LOG == "foods 트랜잭션 커밋 완료"
    assert seed_foods.SEED_ABORTED_LOG == "foods 시드 중단 (저장 안 함)"


# ---------- DB 등록·갱신 (테스트 DB, 실제 트랜잭션이라 TruncationTestCase) ----------


class TestSeedFoods(TruncationTestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp_dir.name)

    async def asyncTearDown(self) -> None:
        self._tmp_dir.cleanup()
        await super().asyncTearDown()

    def load(self, rows: list[dict[str, str]]) -> Any:
        return load_food_rows(write_csv(self.tmp_path, rows))

    async def test_first_run_creates_model_foods_with_null_and_zero(self) -> None:
        summary = await upsert_foods(self.load(fake_rows()))

        assert len(summary.created) == LABEL_COUNT and not summary.updated
        assert await Food.all().count() == LABEL_COUNT
        first = await Food.get(mfds_code="FAKE-0000")
        assert (first.carbs_g, first.fat_g) == (None, None)
        assert first.sugar_g == Decimal("0.00")
        assert first.serving_size == Decimal("500.00") and first.serving_unit is ServingUnit.G

    async def test_rerun_does_not_duplicate(self) -> None:
        rows = self.load(fake_rows())
        await upsert_foods(rows)
        ids_before = dict(await Food.all().values_list("mfds_code", "id"))

        summary = await upsert_foods(rows)

        assert len(summary.unchanged) == LABEL_COUNT and not summary.created and not summary.updated
        assert dict(await Food.all().values_list("mfds_code", "id")) == ids_before

    async def test_update_keeps_food_id(self) -> None:
        await upsert_foods(self.load(fake_rows()))
        before = await Food.get(mfds_code="FAKE-0003")

        changed_rows = fake_rows()
        changed_rows[3].update(kcal="999.9", sodium_mg="", name="가짜_새이름")
        summary = await upsert_foods(self.load(changed_rows))

        after = await Food.get(mfds_code="FAKE-0003")
        assert after.id == before.id
        assert (after.kcal, after.sodium_mg, after.name) == (Decimal("999.90"), None, "가짜_새이름")
        assert len(summary.updated) == 1 and len(summary.unchanged) == LABEL_COUNT - 1
        assert await Food.all().count() == LABEL_COUNT

    async def test_null_to_zero_is_an_update(self) -> None:
        await upsert_foods(self.load(fake_rows()))

        changed_rows = fake_rows()
        changed_rows[0]["carbs_g"] = "0"  # null → 0은 다른 값
        summary = await upsert_foods(self.load(changed_rows))

        assert len(summary.updated) == 1
        assert (await Food.get(mfds_code="FAKE-0000")).carbs_g == Decimal("0.00")

    async def test_label_taken_by_other_code_stops_without_changes(self) -> None:
        await Food.create(
            name="기존 행",
            mfds_code="OTHER-CODE",
            model_label=LABELS[0],
            serving_size=Decimal("1.00"),
            serving_unit=ServingUnit.G,
        )

        with pytest.raises(FoodSeedError, match="OTHER-CODE"):
            await upsert_foods(self.load(fake_rows()))

        assert await Food.all().count() == 1  # 나머지 행도 들어가지 않음
        existing = await Food.get(mfds_code="OTHER-CODE")
        assert existing.model_label == LABELS[0] and existing.name == "기존 행"

    async def test_code_linked_to_other_label_stops_without_changes(self) -> None:
        # 같은 식품코드가 DB에서 18종 밖의 다른 라벨에 붙어 있음 → 갱신하면 기존 Food ID가 다른 음식이 됨
        existing = await Food.create(
            name="기존 행",
            mfds_code="FAKE-0000",
            model_label="예전라벨",
            serving_size=Decimal("1.00"),
            serving_unit=ServingUnit.G,
        )

        with pytest.raises(FoodSeedError) as error_info:
            await upsert_foods(self.load(fake_rows()))

        assert len(error_info.value.errors) == 1
        assert "mfds_code 'FAKE-0000'" in error_info.value.errors[0] and "'예전라벨'" in error_info.value.errors[0]
        assert await Food.all().count() == 1  # 나머지 행도 들어가지 않음
        after = await Food.get(id=existing.id)
        assert (after.mfds_code, after.model_label, after.name) == ("FAKE-0000", "예전라벨", "기존 행")

    async def test_search_rows_are_added_without_touching_model_foods_and_meals(self) -> None:
        """검색용 파일만 넣어도 기존 18종의 id·값과 식단 참조는 그대로. 다시 넣어도 중복 없음."""
        await upsert_foods(self.load(fake_rows()))
        before = await Food.all().order_by("id").values()
        user = await User.create(
            email="seed-meal@example.com", hashed_password="!", nickname="주인", gender="MALE", birthday="1970-01-01"
        )
        meal = await Meal.create(
            user=user, food_id=before[0]["id"], image_url="k", eaten_at="2026-12-17T12:00:00+09:00"
        )

        first = await upsert_foods(self.load(fake_search_rows(250)))
        again = await upsert_foods(self.load(fake_search_rows(250)))

        assert (len(first.created), len(first.updated)) == (250, 0)
        assert first.created[0] == "가짜검색음식0"  # 라벨이 없으면 이름으로 남김
        assert (len(again.unchanged), len(again.created), len(again.updated)) == (250, 0, 0)
        assert await Food.filter(model_label__isnull=False).order_by("id").values() == before
        assert await Food.filter(model_label__isnull=True).count() == 250
        assert (await Meal.get(id=meal.id)).food_id == before[0]["id"]

    async def test_blank_label_never_clears_label_in_db(self) -> None:
        """18종 식품코드가 라벨 없이 들어오면 멈춤 (라벨이 지워지면 사진 분류가 그 음식을 못 찾음)."""
        await upsert_foods(self.load(fake_rows()))
        rows = fake_search_rows(1)
        rows[0]["mfds_code"] = "FAKE-0000"

        with pytest.raises(FoodSeedError, match="FAKE-0000"):
            await upsert_foods(self.load(rows))

        assert (await Food.get(mfds_code="FAKE-0000")).model_label == LABELS[0]

    async def test_label_can_be_added_to_search_food_keeping_id(self) -> None:
        """검색용으로 먼저 넣은 음식에 나중에 라벨을 붙일 수 있음. 이름과 라벨이 달라도 됨."""
        search_rows = fake_search_rows(1)
        search_rows[0]["mfds_code"] = "FAKE-0000"
        await upsert_foods(self.load(search_rows))
        before = await Food.get(mfds_code="FAKE-0000")

        await upsert_foods(self.load(fake_rows()))

        after = await Food.get(mfds_code="FAKE-0000")
        assert (after.id, after.model_label, after.name) == (before.id, LABELS[0], f"가짜_{LABELS[0]}")

    async def test_27_label_file_fills_labels_of_search_rows_keeping_ids(self) -> None:
        """운영 12/18 상태(분류 18행 + 라벨 없는 검색용 새 9종)에 27행 파일을 넣으면 새로 만들지 않고 9행 라벨만 채움.

        Food ID와 식단 참조는 그대로. 피자처럼 이름(콤비네이션피자)과 라벨이 달라도 됨.
        """
        rows = fake_rows()
        for row in rows:
            if row["model_label"] == "피자":
                row["name"] = "가짜_콤비네이션피자"
        # 운영은 18종 시드와 18종 시절 검색용 CSV로 들어감. 지금 검사는 두 파일을 다 막으므로 DB에 바로 만듦
        for seed_row in self.load(rows):
            is_new = seed_row.model_label in NEW_MODEL_LABELS
            await Food.create(**{**seed_row.to_food_values(), **({"model_label": None} if is_new else {})})
        before = dict(await Food.all().values_list("mfds_code", "id"))
        user = await User.create(
            email="seed-v3@example.com", hashed_password="!", nickname="주인", gender="MALE", birthday="1970-01-01"
        )
        pizza_id = before[next(row["mfds_code"] for row in rows if row["model_label"] == "피자")]
        meal = await Meal.create(user=user, food_id=pizza_id, image_url="k", eaten_at="2026-12-18T12:00:00+09:00")

        summary = await upsert_foods(self.load(rows))

        assert (len(summary.created), len(summary.updated)) == (0, len(NEW_MODEL_LABELS))
        assert dict(await Food.all().values_list("mfds_code", "id")) == before
        labels = await Food.filter(model_label__isnull=False).values_list("model_label", flat=True)
        assert sorted(labels) == LABELS
        assert (await Food.get(id=(await Meal.get(id=meal.id)).food_id)).model_label == "피자"

    async def test_failure_midway_rolls_back_everything(self) -> None:
        await upsert_foods(self.load(fake_rows()))
        await Food.filter(mfds_code__in=[f"FAKE-{i:04d}" for i in range(10, LABEL_COUNT)]).delete()  # 10행만 남김
        kcal_before = (await Food.get(mfds_code="FAKE-0001")).kcal

        changed_rows = fake_rows()
        changed_rows[1]["kcal"] = "555.5"  # 갱신 대상 (먼저 처리됨)
        original_create = Food.create
        call_count = 0

        async def failing_create(*args: Any, **kwargs: Any) -> Food:
            nonlocal call_count
            call_count += 1
            if call_count == 3:
                raise RuntimeError("가상 저장 실패")
            return await original_create(*args, **kwargs)

        with patch.object(Food, "create", side_effect=failing_create), pytest.raises(RuntimeError):
            await upsert_foods(self.load(changed_rows))

        assert await Food.all().count() == 10  # 새로 만든 2행도 되돌림
        assert (await Food.get(mfds_code="FAKE-0001")).kcal == kcal_before  # 갱신도 되돌림

    # ---------- run(): 커밋 완료 표지 (원격 실행 스크립트가 저장 결과 판정에 씀) ----------

    async def run_seed(self, rows: list[dict[str, str]], is_dry_run: bool) -> tuple[MagicMock, AsyncMock]:
        """run()을 테스트 DB로 실행. Tortoise.init·close_connections는 테스트 연결을 건드리지 않게 막음."""
        close_mock = AsyncMock()
        with (
            patch.object(seed_foods, "logger") as mock_logger,
            patch.object(seed_foods.Tortoise, "init", AsyncMock()),
            patch.object(seed_foods.Tortoise, "close_connections", close_mock),
        ):
            try:
                await run(write_csv(self.tmp_path, rows), is_dry_run)
            finally:
                self.last_info_messages = logged_messages(mock_logger.info)
        return mock_logger, close_mock

    async def test_run_dry_run_has_no_commit_log(self) -> None:
        await self.run_seed(fake_rows(), is_dry_run=True)

        assert TRANSACTION_COMMITTED_LOG not in self.last_info_messages
        assert await Food.all().count() == 0

    async def test_run_dry_run_logs_pass_line_once(self) -> None:
        # 셸은 이 줄이 정확히 1번 있어야 APPLY 질문으로 넘어감
        await self.run_seed(fake_rows(), is_dry_run=True)

        assert self.last_info_messages.count("--dry-run: DB 충돌 없음, 저장하지 않음") == 1

    async def test_run_dry_run_pass_line_absent_on_conflict(self) -> None:
        await Food.create(
            name="기존 행",
            mfds_code="OTHER-CODE",
            model_label=LABELS[0],
            serving_size=Decimal("1.00"),
            serving_unit=ServingUnit.G,
        )

        with pytest.raises(FoodSeedError):
            await self.run_seed(fake_rows(), is_dry_run=True)

        assert "--dry-run: DB 충돌 없음, 저장하지 않음" not in self.last_info_messages

    async def test_run_save_failure_has_no_commit_log(self) -> None:
        original_create = Food.create
        call_count = 0

        async def failing_create(*args: Any, **kwargs: Any) -> Food:
            nonlocal call_count
            call_count += 1
            if call_count == 3:
                raise RuntimeError("가상 저장 실패")
            return await original_create(*args, **kwargs)

        with patch.object(Food, "create", side_effect=failing_create), pytest.raises(RuntimeError):
            await self.run_seed(fake_rows(), is_dry_run=False)

        assert TRANSACTION_COMMITTED_LOG not in self.last_info_messages
        assert await Food.all().count() == 0  # 롤백

    async def test_run_conflict_has_no_commit_log(self) -> None:
        await Food.create(
            name="기존 행",
            mfds_code="OTHER-CODE",
            model_label=LABELS[0],
            serving_size=Decimal("1.00"),
            serving_unit=ServingUnit.G,
        )

        with pytest.raises(FoodSeedError):
            await self.run_seed(fake_rows(), is_dry_run=False)

        assert TRANSACTION_COMMITTED_LOG not in self.last_info_messages
        assert await Food.all().count() == 1

    async def test_run_logs_commit_even_if_followup_query_fails(self) -> None:
        # 커밋 뒤 추가 조회(warn_foods_not_in_csv)가 실패해도 저장은 끝났으므로 표지가 남아야 함
        with (
            patch.object(seed_foods, "warn_foods_not_in_csv", AsyncMock(side_effect=RuntimeError("가상 조회 실패"))),
            pytest.raises(RuntimeError, match="가상 조회 실패"),
        ):
            await self.run_seed(fake_rows(), is_dry_run=False)

        assert self.last_info_messages.count(TRANSACTION_COMMITTED_LOG) == 1
        assert await Food.all().count() == LABEL_COUNT  # 실제로 커밋됨
        assert not any(message.startswith("foods 시드 완료") for message in self.last_info_messages)

    async def test_run_success_logs_commit_before_summary(self) -> None:
        _, close_mock = await self.run_seed(fake_rows(), is_dry_run=False)

        messages = self.last_info_messages
        assert messages.count(TRANSACTION_COMMITTED_LOG) == 1
        summary_index = next(i for i, message in enumerate(messages) if message.startswith("foods 시드 완료"))
        assert messages.index(TRANSACTION_COMMITTED_LOG) < summary_index
        assert await Food.all().count() == LABEL_COUNT
        close_mock.assert_awaited_once()
