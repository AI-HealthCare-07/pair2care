"""scripts/export_feedback.py: 재학습 쌍 규칙 (#148) — 순수 규칙은 DB 없이, 뽑기는 데모 시드(가상 데이터)로."""

import csv
import json
import os
import random
import stat
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from tortoise.contrib.test import TestCase

from app.core import config
from app.models.checkup_records import CheckupRecord
from app.models.risk_predictions import Disease
from app.models.users import User
from app.services.health_log_rules import KST
from app.services.prediction.features import FEATURE_NAMES
from app.tests.factories import DEFAULT_PASSWORD, make_consents, make_signup_data
from app.tests.prediction_apis.test_risk_prediction_api import SURVEY_URL, new_client, onboarding_body
from scripts import export_feedback as export_module
from scripts.check_input_drift import build_group_sections
from scripts.export_feedback import (
    CSV_COLUMNS,
    CheckupValues,
    FeedbackPair,
    SurveyCandidate,
    build_pairs,
    consented_since,
    diabetes_label,
    export,
    hypertension_label,
    is_test_account,
    latest_flags,
    nearest_survey,
    paired_users_by_disease,
    pairs_for_user,
    to_csv_rows,
    write_outputs,
    write_text_atomically,
)
from scripts.seed_demo import seed

DAY = date(2026, 11, 20)
INPUTS = {
    "sex": "MALE",
    "age": 52,
    "height_cm": 172.0,
    "weight_kg": 80.0,
    "father_diabetes_history": 0,
    "mother_diabetes_history": 0,
    "sibling_diabetes_history": 0,
    "father_hypertension_history": 1,
    "mother_hypertension_history": 0,
    "sibling_hypertension_history": 0,
    "alcohol_frequency": 3,
    "alcohol_amount": 2,
    "smoking_current": 1,
}


def at(day: date, hour: int = 10) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=KST)


def survey(day: date, hour: int = 10) -> SurveyCandidate:
    return SurveyCandidate(at(day, hour), {Disease.DIABETES: INPUTS, Disease.HYPERTENSION: INPUTS})


# ───── 정답: 하나라도 넘으면 1, 0은 둘 다 있고 둘 다 정상일 때만 ─────
def test_hypertension_label() -> None:
    assert hypertension_label(CheckupValues(DAY, 130, 70)) == 1
    assert hypertension_label(CheckupValues(DAY, 120, 80)) == 1
    assert hypertension_label(CheckupValues(DAY, 131, None)) == 1  # 하나만 있어도 넘으면 1
    assert hypertension_label(CheckupValues(DAY, 129, 79)) == 0
    assert hypertension_label(CheckupValues(DAY, 120, None)) is None  # 하나만 있고 정상 → 쌍 안 만듦
    assert hypertension_label(CheckupValues(DAY)) is None


def test_diabetes_label() -> None:
    assert diabetes_label(CheckupValues(DAY, fasting_glucose=100)) == 1
    assert diabetes_label(CheckupValues(DAY, hba1c=Decimal("5.7"))) == 1
    assert diabetes_label(CheckupValues(DAY, fasting_glucose=99, hba1c=Decimal("5.6"))) == 0
    # 공복혈당만 정상: 국건영에선 이런 사람의 13.7%가 당화혈색소로 실제 1 → 0으로 두지 않음 (성은)
    assert diabetes_label(CheckupValues(DAY, fasting_glucose=90)) is None
    assert diabetes_label(CheckupValues(DAY, hba1c=Decimal("5.2"))) is None


# ───── 동의·제외 ─────
def test_consented_since_uses_latest_row() -> None:
    first, withdrawn, again = at(DAY), at(DAY + timedelta(days=1)), at(DAY + timedelta(days=2))
    assert consented_since([(1, first, True)]) == first
    assert consented_since([(1, first, True), (2, withdrawn, False)]) is None
    assert consented_since([(3, again, True), (1, first, True), (2, withdrawn, False)]) == again  # 재동의 → 마지막
    assert consented_since([]) is None


def test_consented_since_same_time_uses_id_order() -> None:
    # 같은 시각에 동의·철회가 찍혀도 id가 큰 행(나중 행)이 기준
    moment = at(DAY)
    assert consented_since([(5, moment, True), (6, moment, False)]) is None
    assert consented_since([(6, moment, True), (5, moment, False)]) == moment


def test_is_test_account() -> None:
    assert is_test_account("demo@example.com") and is_test_account("A@Example.COM")
    assert not is_test_account("someone@gmail.com")


# ───── 짝 고르기: 검진마다 앞뒤 30일 안 가장 가까운 설문, 같은 거리면 앞쪽 ─────
def test_nearest_survey_picks_closest_within_30_days() -> None:
    before, after = survey(DAY - timedelta(days=5)), survey(DAY + timedelta(days=2))
    assert nearest_survey(DAY, [before, after]) == (after, 2)
    assert nearest_survey(DAY, [survey(DAY - timedelta(days=31))]) is None
    assert nearest_survey(DAY, [survey(DAY + timedelta(days=30))]) is not None


def test_nearest_survey_tie_prefers_earlier() -> None:
    before, after = survey(DAY - timedelta(days=3)), survey(DAY + timedelta(days=3))
    assert nearest_survey(DAY, [after, before]) == (before, 3)


def test_nearest_survey_uses_kst_date() -> None:
    # 11/19 23:30 KST 설문 = 11/19 → 11/20 검진과 1일 차이 (UTC로 보면 같은 날이 아님에 주의)
    late_night = SurveyCandidate(at(DAY - timedelta(days=1), 23).replace(minute=30), {})
    assert nearest_survey(DAY, [late_night]) == (late_night, 1)


def test_build_pairs_one_pair_per_checkup_and_disease() -> None:
    checkups = [
        CheckupValues(DAY, 136, 86, fasting_glucose=90),  # 고혈압 1, 당뇨는 하나만 있고 정상 → 없음
        CheckupValues(DAY + timedelta(days=60), 120, 75, 95, Decimal("5.4")),  # 30일 안에 설문 없음 → 없음
    ]
    pairs = build_pairs(checkups, [survey(DAY - timedelta(days=1)), survey(DAY - timedelta(days=7))])
    assert [(p.disease, p.label, p.gap_days) for p in pairs] == [(Disease.HYPERTENSION, 1, 1)]
    assert list(pairs[0].model_inputs) == list(FEATURE_NAMES)  # 학습과 같은 12개 입력


def test_latest_flags_mark_the_latest_checkup_once_per_disease() -> None:
    # 재학습 비교는 사람마다 지금 답에 가장 가까운 쌍 하나를 씀 (#355). 행을 섞어서 줄 순서로는 알 수 없으므로 칸으로 알려 줌
    # 현영님 조건: 사람 x 질환마다 1이 딱 하나, 검진일이 가장 늦은 쌍, 같은 날이면 검진 행이 나중에 생긴 쌍
    later = DAY + timedelta(days=5)
    checkups = [
        CheckupValues(DAY, 136, 86, 95, Decimal("5.4"), record_id=1),  # 고혈압, 당뇨 둘 다
        CheckupValues(later, 120, 75, record_id=3),  # 혈압만 → 고혈압만 (당뇨 마지막은 위 검진)
        CheckupValues(later, 140, 90, record_id=2),  # 같은 날, 먼저 생긴 행
    ]
    pairs = build_pairs(checkups, [survey(DAY)])

    flags = latest_flags(pairs)

    latest = [(p.disease, p.checked_on, p.record_id) for p, flag in zip(pairs, flags, strict=True) if flag == 1]
    assert sorted(latest) == sorted([(Disease.DIABETES, DAY, 1), (Disease.HYPERTENSION, later, 3)])
    assert set(flags) <= {0, 1}


def test_csv_rows_have_is_latest_once_per_person_and_disease() -> None:
    later = DAY + timedelta(days=3)
    people = [
        build_pairs(
            [
                CheckupValues(DAY, 136, 86, 95, Decimal("5.4"), record_id=10 * i + 1),
                CheckupValues(later, 120, 75, record_id=10 * i + 2),
            ],
            [survey(DAY)],
        )
        for i in range(10)
    ]

    rows = to_csv_rows(people, random.Random(0))

    ones = Counter((row["person"], row["disease"]) for row in rows if row["is_latest"] == 1)
    keys = {(row["person"], row["disease"]) for row in rows}
    assert set(ones) == keys and set(ones.values()) == {1}  # 사람 x 질환마다 딱 하나
    assert all(row["is_latest"] in (0, 1) for row in rows)
    for row in rows:  # 고혈압은 나중 검진(3일 뒤), 당뇨는 첫 검진만 있음
        if row["is_latest"] == 1 and row["disease"] == Disease.HYPERTENSION.value:
            assert row["gap_days"] == 3


def pair_of(person: int, disease: Disease = Disease.DIABETES) -> FeedbackPair:
    """gap_days에 원래 사람(목록 순서)을 넣어 두고, 번호를 매긴 뒤에도 같은 사람끼리 묶이는지 봄."""
    return FeedbackPair(disease, dict.fromkeys(FEATURE_NAMES, 0), 1, person)


def fake_model_inputs(rng: random.Random) -> dict[str, float]:
    """가상 사용자 한 명의 모델 입력 (값 범위만 그럴듯하게)."""
    values = {name: float(rng.randint(0, 1)) for name in FEATURE_NAMES}
    values.update(
        sex=float(rng.choice([1, 2])),
        age=float(rng.randint(30, 69)),
        bmi=rng.uniform(18, 32),
        alcohol_frequency=float(rng.randint(1, 6)),
        alcohol_amount=float(rng.randint(1, 5)),
    )
    return values


def test_selection_bias_summary_counts_the_same_persons_as_the_csv() -> None:
    # 현영님 조건 (#355 C안): 요약의 쌍 있는 사람 수 == CSV 안 서로 다른 person 수.
    # 고혈압 40명, 당뇨는 그중 20명(30명 미만이라 숫자 안 남김), 쌍 없는 사람 1명, 전체 사용자 100명
    rng = random.Random(3)
    pairs_by_user = {
        user_id: [pair_of(user_id, Disease.HYPERTENSION)]
        + ([pair_of(user_id, Disease.DIABETES), pair_of(user_id, Disease.DIABETES)] if user_id <= 20 else [])
        for user_id in range(1, 41)
    }
    pairs_by_user[41] = []
    inputs = {user_id: fake_model_inputs(rng) for user_id in range(1, 101)}
    rows = to_csv_rows(list(pairs_by_user.values()), random.Random(0))

    paired = paired_users_by_disease(pairs_by_user)
    _, summaries = build_group_sections({Disease.DIABETES: inputs, Disease.HYPERTENSION: inputs}, paired)

    assert 41 not in paired[Disease.DIABETES] | paired[Disease.HYPERTENSION]
    by_disease = {summary["disease"]: summary for summary in summaries}
    for disease in ("DIABETES", "HYPERTENSION"):
        persons_in_csv = len({row["person"] for row in rows if row["disease"] == disease})
        assert by_disease[disease]["n_paired"] == persons_in_csv
        assert by_disease[disease]["n_all"] == 100
    assert by_disease["HYPERTENSION"]["inputs"] is not None
    assert by_disease["DIABETES"]["inputs"] is None  # MIN_USERS 30명 미만 규칙 그대로


async def test_failed_summary_leaves_no_old_summary_next_to_new_csv(tmp_path: Path) -> None:
    # asyncio.run 대신 async def + await (레포 asyncio_mode auto, 세션 루프를 닫지 않음, #355 CI)
    # 같은 경로로 다시 뽑다 요약 집계가 실패하면, 새 CSV 옆에 지난번 요약이 남아 재학습이 옛 SMD를 씀 (#355 리뷰)
    # → CSV를 쓰기 전에 옛 요약을 지우고, 새 요약은 집계가 끝난 뒤에 씀. 실패하면 요약 없음(재학습은 판단 불가)
    path, summary_path = tmp_path / "pairs.csv", tmp_path / "selection_bias.json"
    summary_path.write_text('{"run_date": "2026-12-01", "diseases": []}', encoding="utf-8")
    pairs_by_user = {1: [pair_of(1, Disease.HYPERTENSION)]}

    async def failing_summary(_: Any) -> list[dict[str, Any]]:
        raise RuntimeError("집계 실패")

    with pytest.raises(RuntimeError):
        await write_outputs(path, pairs_by_user, summary_path, failing_summary)
    assert not summary_path.exists()
    assert path.exists()

    async def good_summary(_: Any) -> list[dict[str, Any]]:
        return [{"disease": "HYPERTENSION", "n_paired": 1, "inputs": None}]

    await write_outputs(path, pairs_by_user, summary_path, good_summary)
    assert json.loads(summary_path.read_text(encoding="utf-8"))["diseases"][0]["n_paired"] == 1
    assert sorted(item.name for item in tmp_path.iterdir()) == ["pairs.csv", "selection_bias.json"]  # 임시 파일 없음


@pytest.mark.skipif(sys.platform == "win32", reason="Windows는 파일 권한 비트(0600)가 없음 → CI(Linux)에서 확인")
def test_atomic_write_keeps_files_owner_only(tmp_path: Path) -> None:
    # 임시 파일에 쓰고 바꾸면 대상 파일 권한이 이어지지 않아 umask 022면 다른 계정이 쌍 CSV를 읽을 수 있음 (#355 리뷰)
    # → 새 파일은 본인만(0600), 이미 있는 파일은 그 권한 그대로
    old_umask = os.umask(0o022)
    try:
        new_file = tmp_path / "new.csv"
        write_text_atomically(new_file, "seq,person\n")
        assert stat.S_IMODE(new_file.stat().st_mode) == 0o600

        existing = tmp_path / "pairs.csv"
        existing.write_text("old", encoding="utf-8")
        existing.chmod(0o640)
        write_text_atomically(existing, "new")
        assert stat.S_IMODE(existing.stat().st_mode) == 0o640
        assert existing.read_text(encoding="utf-8") == "new"

        # 읽기 전용(0440) 기존 파일도 바꿀 수 있어야 함: 내용은 0600 임시 파일에 쓰고, 최종 권한은 쓴 뒤에 (#355 후속 리뷰)
        read_only = tmp_path / "read_only.csv"
        read_only.write_text("old", encoding="utf-8")
        read_only.chmod(0o440)
        write_text_atomically(read_only, "new")
        assert read_only.read_text(encoding="utf-8") == "new"
        assert stat.S_IMODE(read_only.stat().st_mode) == 0o440
    finally:
        os.umask(old_umask)


def test_atomic_write_is_not_blocked_by_leftover_read_only_temp_file(tmp_path: Path) -> None:
    # 지난 실행이 최종 권한(0440)을 붙인 뒤 바꾸기 전에 멈추면 고정 이름 임시 파일이 읽기 전용으로 남아 다음 실행이 막혔음
    # (#370 리뷰) → 임시 파일은 매번 새 이름이라 남은 파일과 상관없이 써짐
    target = tmp_path / "pairs.csv"
    leftover = tmp_path / ".pairs.csv.tmp"
    leftover.write_text("stale", encoding="utf-8")
    leftover.chmod(0o440)
    try:
        write_text_atomically(target, "new")
        assert target.read_text(encoding="utf-8") == "new"
    finally:
        if leftover.exists():  # Linux에선 다음 실행이 지움, Windows 읽기 전용 파일은 못 지워 남을 수 있음
            leftover.chmod(0o600)


def test_atomic_write_removes_copies_left_by_an_interrupted_run(tmp_path: Path) -> None:
    # 쓰다가 강제 종료되면 임시 사본(쌍 CSV면 설문 입력, 검진 정답)이 남음. 학습 끝나면 바로 지운다는 보관 규칙을 지키려면
    # 다음 실행이 회수해야 함 (#376 리뷰) → 시작할 때 우리 임시 사본(.이름.p2c-tmp-무작위.tmp, 예전 .이름.tmp)만 지움.
    # 이름 앞뒤만 같은 다른 파일(백업, 이름이 겹치는 다른 출력)은 남김 (#376 후속 리뷰)
    target = tmp_path / "pairs.csv"
    ours = [tmp_path / ".pairs.csv.p2c-tmp-a1b2c3_d.tmp", tmp_path / ".pairs.csv.tmp"]
    kept = [
        ".pairs.csv.backup.tmp",  # 운영자가 둔 백업
        ".pairs.csv.p2c-tmp-.tmp",  # 무작위 부분이 없음
        ".pairs.csvtmp",
        ".selection_bias.json.p2c-tmp-k3.tmp",  # 다른 파일의 임시 사본
        ".selection_bias.json.pairs.tmp",  # 출력 이름이 겹치는 다른 파일
    ]
    for copy in ours:
        copy.write_text("seq,person\n1,1\n", encoding="utf-8")
    for name in kept:
        (tmp_path / name).write_text("keep", encoding="utf-8")

    write_text_atomically(target, "new")

    assert sorted(item.name for item in tmp_path.iterdir()) == sorted([*kept, "pairs.csv"])


def test_summary_write_keeps_output_whose_name_overlaps_its_temp_area(tmp_path: Path) -> None:
    # 리뷰 예: 같은 폴더에서 쌍 CSV 이름을 .selection_bias.json.pairs.tmp로 두고 요약을 selection_bias.json으로 쓰면,
    # 요약 저장 직전 정리가 방금 만든 CSV를 지우면 안 됨 (#376 리뷰) → 우리 표시가 붙은 이름만 지움
    csv_output = tmp_path / ".selection_bias.json.pairs.tmp"
    csv_output.write_text("seq,person\n1,1\n", encoding="utf-8")

    write_text_atomically(tmp_path / "selection_bias.json", '{"diseases": []}')

    assert csv_output.read_text(encoding="utf-8") == "seq,person\n1,1\n"
    assert sorted(item.name for item in tmp_path.iterdir()) == [".selection_bias.json.pairs.tmp", "selection_bias.json"]


def test_leftover_copy_that_cannot_be_removed_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 지울 수 없는 임시 사본은 조용히 넘기지 않고 경고(경로만)를 남겨 운영자가 회수하게 함. 이번 쓰기는 계속 (#376 리뷰)
    target = tmp_path / "pairs.csv"
    stuck = tmp_path / ".pairs.csv.p2c-tmp-x9.tmp"
    stuck.write_text("seq,person\n1,1\n", encoding="utf-8")
    original_unlink = Path.unlink

    def refuse_stuck(self: Path, missing_ok: bool = False) -> None:
        if self == stuck:
            raise PermissionError("denied")
        original_unlink(self, missing_ok=missing_ok)

    warnings: list[str] = []
    monkeypatch.setattr(Path, "unlink", refuse_stuck)
    # app 로거는 루트로 전달하지 않아서(propagate False) caplog 대신 warning을 바꿔 받음
    monkeypatch.setattr(export_module.logger, "warning", lambda message, *args: warnings.append(message % args))

    write_text_atomically(target, "new")

    assert target.read_text(encoding="utf-8") == "new"
    assert len(warnings) == 1 and str(stuck) in warnings[0]
    assert "seq,person" not in warnings[0]  # 내용은 안 남김


@pytest.mark.skipif(sys.platform == "win32", reason="Windows는 파일 권한 비트가 없음 → CI(Linux)에서 확인")
async def test_write_outputs_keeps_old_summary_permission(tmp_path: Path) -> None:
    # 옛 요약은 CSV 쓰기 전에 지우지만, 그 권한은 보관했다가 새 요약에 그대로 씀 (재학습 계정이 읽던 권한, #355 후속 리뷰)
    path, summary_path = tmp_path / "pairs.csv", tmp_path / "selection_bias.json"
    summary_path.write_text('{"run_date": "2026-12-01", "diseases": []}', encoding="utf-8")
    summary_path.chmod(0o640)

    async def good_summary(_: Any) -> list[dict[str, Any]]:
        return [{"disease": "HYPERTENSION", "n_paired": 1, "inputs": None}]

    await write_outputs(path, {1: [pair_of(1, Disease.HYPERTENSION)]}, summary_path, good_summary)

    assert stat.S_IMODE(summary_path.stat().st_mode) == 0o640
    assert json.loads(summary_path.read_text(encoding="utf-8"))["diseases"][0]["n_paired"] == 1


def test_csv_rows_have_no_user_id() -> None:
    rows = to_csv_rows([[pair_of(0)], [pair_of(1)]], random.Random(0))
    assert all(set(row) == set(CSV_COLUMNS) for row in rows)
    assert "user_id" not in CSV_COLUMNS and "user_id" not in rows[0]


def test_same_person_pairs_get_same_number() -> None:
    by_person = [[pair_of(i, Disease.DIABETES), pair_of(i, Disease.HYPERTENSION)] for i in range(20)]
    rows = to_csv_rows([*by_person, []], random.Random(0))  # 쌍이 없는 사람은 번호 없음
    numbers: dict[int, set[int]] = {}
    for row in rows:
        numbers.setdefault(row["gap_days"], set()).add(row["person"])
    assert all(len(found) == 1 for found in numbers.values())  # 같은 사람 → 같은 번호
    assert sorted(found.pop() for found in numbers.values()) == list(range(1, 21))  # 1부터 빈틈없이
    assert [row["seq"] for row in rows] == list(range(1, 41))


def test_person_numbers_and_rows_are_shuffled() -> None:
    by_person = [[pair_of(i), pair_of(i)] for i in range(30)]
    rows = to_csv_rows(by_person, random.Random(0))
    original = [row["gap_days"] for row in rows]
    assert original != sorted(original)  # seq 순서로 목록(가입) 순서가 보이지 않음
    assert [row["person"] for row in rows] != sorted(row["person"] for row in rows)  # 같은 사람 행이 붙어 있지 않음
    numbering = {row["gap_days"]: row["person"] for row in rows}
    assert numbering != {i: i + 1 for i in range(30)}  # 목록 순서대로 번호를 매기지 않음
    other = {row["gap_days"]: row["person"] for row in to_csv_rows(by_person, random.Random(1))}
    assert numbering != other  # 섞는 난수가 다르면 번호도 달라짐 (번호가 사람에 고정되지 않음)


# ───── DB에서 뽑기 (데모 시드 가상 사용자) ─────
class TestExportFeedback(TestCase):
    async def test_pairs_for_user_from_seed(self) -> None:
        now = datetime(2026, 11, 26, 10, 0, tzinfo=KST)
        summary = await seed(now, "Demo1234!")
        checkup = await CheckupRecord.get(user_id=summary.user_id)

        pairs = await pairs_for_user(summary.user_id, since=now - timedelta(days=365))

        # 시드 검진 136/86 → 고혈압 1, 공복혈당 104 → 당뇨 1 (당화혈색소 없어도 넘었으니 1)
        assert sorted((p.disease.value, p.label) for p in pairs) == [("DIABETES", 1), ("HYPERTENSION", 1)]
        assert all(p.gap_days <= 30 for p in pairs)
        assert checkup.checked_on <= now.date()

    async def test_pairs_exclude_surveys_before_consent(self) -> None:
        now = datetime(2026, 11, 26, 10, 0, tzinfo=KST)
        summary = await seed(now, "Demo1234!")
        assert await pairs_for_user(summary.user_id, since=now + timedelta(days=1)) == []

    async def test_checkup_entered_before_consent_is_excluded(self) -> None:
        # 검진 입력 → 동의 → 그 뒤 설문만 있어도, 동의 전에 입력한 검진은 쌍이 안 됨
        now = datetime(2026, 11, 26, 10, 0, tzinfo=KST)
        summary = await seed(now, "Demo1234!")
        checkup = await CheckupRecord.get(user_id=summary.user_id)
        assert await pairs_for_user(summary.user_id, since=checkup.created_at + timedelta(seconds=1)) == []

    async def test_demo_account_is_never_exported(self) -> None:
        # 데모 시드는 동의 항목 전부(선택 동의 포함)에 동의하지만 @example.com이라 뽑기에서 빠짐 → 헤더만
        await seed(datetime(2026, 11, 26, 10, 0, tzinfo=KST), "Demo1234!")
        path = Path(self._testMethodName + ".csv")
        try:
            summary = await export(path)
            assert (summary["consented_users"], summary["skipped_test_accounts"]) == (1, 1)
            assert summary["pairs_diabetes"] == summary["pairs_hypertension"] == 0
            assert path.read_text(encoding="utf-8").splitlines() == [",".join(CSV_COLUMNS)]
        finally:
            path.unlink(missing_ok=True)


class TestExportFeedbackWithConsent(TestCase):
    """#163 동의(가입 체크박스 → 마이에서 끄기)부터 CSV까지 끝까지 (가상 사용자)."""

    async def signup_with_consent(self, client: AsyncClient, email: str) -> None:
        consents = [
            *make_consents(),
            {"agreement": "MODEL_IMPROVEMENT", "version": config.TERMS_VERSION, "is_agreed": True},
        ]
        assert (
            await client.post("/api/v1/auth/signup", json=make_signup_data(email, consents=consents))
        ).status_code == 201
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        assert (await client.post(SURVEY_URL, json=onboarding_body())).status_code == 201
        user = await User.get(email=email)
        # 동의·설문 뒤에 입력한 검진: 혈압 136/86 → 고혈압 1, 공복혈당만 90 → 당뇨는 쌍 없음
        await CheckupRecord.create(
            user=user, checked_on=datetime.now(KST).date(), systolic_bp=136, diastolic_bp=86, fasting_glucose=90
        )

    async def export_rows(self) -> tuple[dict[str, int], list[dict[str, str]]]:
        path = Path(f"{self._testMethodName}.csv")
        try:
            summary = await export(path)
            with path.open(encoding="utf-8") as file:
                return summary, list(csv.DictReader(file))
        finally:
            path.unlink(missing_ok=True)

    async def test_consented_user_is_exported_then_removed_after_withdrawal(self) -> None:
        async with new_client() as client:
            await self.signup_with_consent(client, "feedback-user@pair-test.kr")
            summary, rows = await self.export_rows()

            assert summary == {
                "consented_users": 1,
                "skipped_test_accounts": 0,
                "pairs_diabetes": 0,
                "pairs_hypertension": 1,
            }
            assert [(row["seq"], row["person"], row["disease"], row["label"], row["gap_days"]) for row in rows] == [
                ("1", "1", "HYPERTENSION", "1", "0")
            ]
            assert "user_id" not in rows[0] and "email" not in rows[0]

            # 마이에서 끄기(2-6) → 다음 뽑기부터 자동으로 빠짐
            off = {"agreement": "MODEL_IMPROVEMENT", "version": config.TERMS_VERSION, "is_agreed": False}
            assert (await client.post("/api/v1/users/me/consents", json=off)).status_code == 201
        summary, rows = await self.export_rows()
        assert summary["consented_users"] == 0 and rows == []

    async def test_export_writes_selection_bias_summary_for_the_same_persons(self) -> None:
        # #355 C안: 쌍 CSV를 만든 그 사람 목록으로 치우침 요약 JSON도 같이 씀 (따로 실행하면 그사이 사람이 바뀔 수 있음)
        async with new_client() as client:
            await self.signup_with_consent(client, "feedback-bias@pair-test.kr")
        path, summary_path = Path(f"{self._testMethodName}.csv"), Path(f"{self._testMethodName}.json")
        try:
            await export(path, summary_path)
            with path.open(encoding="utf-8") as file:
                rows = list(csv.DictReader(file))
            written = json.loads(summary_path.read_text(encoding="utf-8"))
        finally:
            path.unlink(missing_ok=True)
            summary_path.unlink(missing_ok=True)

        by_disease = {item["disease"]: item for item in written["diseases"]}
        for disease in ("DIABETES", "HYPERTENSION"):
            persons_in_csv = len({row["person"] for row in rows if row["disease"] == disease})
            assert by_disease[disease]["n_paired"] == persons_in_csv
        assert by_disease["HYPERTENSION"]["n_paired"] == 1
        assert by_disease["HYPERTENSION"]["inputs"] is None  # 30명 미만이라 숫자 안 남김

    async def test_test_account_is_skipped_even_with_consent(self) -> None:
        async with new_client() as client:
            await self.signup_with_consent(client, "feedback-test@example.com")
        summary, rows = await self.export_rows()
        assert (summary["consented_users"], summary["skipped_test_accounts"], rows) == (1, 1, [])
