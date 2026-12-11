"""재학습용 (입력, 정답) 쌍 뽑기 (REQ-NFR-018, docs/feedback-loop.md).

새 테이블 없이 뽑는 순간에 기존 테이블에서 만듦:
  user_consents(MODEL_IMPROVEMENT 동의) + risk_predictions(MODEL 행 input_snapshot.inputs) + checkup_records
규칙 (#148, 11/27 지연·성은):
  - 동의: 가장 최근 동의 행이 "동의"일 때만, **그 시각 이후에 입력한** 설문·검진만 (철회 후 재동의면 마지막 동의 시각 이후)
  - 짝: 검진 1건마다 앞뒤 30일 안 가장 가까운 설문 1개 (같은 거리면 앞쪽). 같은 설문의 여러 MODEL 행은 첫 행만
  - 정답: 하나라도 기준 이상 → 1, 0은 수치가 둘 다 있고 둘 다 정상일 때만, 그 외는 쌍 안 만듦
  - 제외: @example.com 계정(데모·테스트), 탈퇴(비활성) 계정. 진단·임신·나이 밖은 원래 MODEL 행이 없음
출력: user_id 없이 seq(행 순번)·person(사람 번호)만 쓴 CSV (레포·공개 저장소에 올리지 않음, 학습 끝나면 바로 지움). 로그엔 개수만.
  - person은 뽑을 때마다 시드 없이 사람 목록을 무작위로 섞어 1부터 매김 (④ 사람 단위로 나눌 때 씀)
  - 해시·고정 시드가 아니라 person만으로는 다른 날 뽑은 파일의 같은 사람을 맞출 수 없음. 입력값·정답 같은 내용을 비교하면 맞출 수도 있어서
    파일은 서버 안에서만 쓰고 학습이 끝나면 바로 지움 (docs/feedback-loop.md ⑤)
  - 행도 섞은 뒤 seq를 매겨서 seq 순서로 같은 사람·가입 순서가 보이지 않음
  - 칸: seq, person, disease, 입력 12개, label(정답 1/0), is_latest(그 사람, 그 질환의 최신 쌍이면 1, 아니면 0), gap_days
    is_latest는 검진일이 가장 늦은 쌍(같은 날이면 검진 행이 나중에 생긴 쌍)이고 사람 x 질환마다 1이 하나.
    같은 사람 안 순서 한 칸만 알려 주고 검진일이나 전체 순서는 남기지 않음 (재학습 비교의 단계 바뀜 기록용, #355)

치우침 요약: 쌍을 만든 그 사람 목록으로 같은 실행 안에서 별도 JSON(SELECTION_BIAS_PATH, 기본 /tmp/selection_bias.json)도 씀.
  쌍 있는 사람 vs 전체 사용자 입력 SMD, 쌍 있는 사람 30명 미만이면 숫자 없음 (check_input_drift와 같은 계산, retrain.py --selection-bias가 읽음).
  따로 실행하면 그사이 참여자가 바뀌어도 사람 수가 같으면 못 잡아서 한 번에 만듦 (#355). 사람 번호, user_id는 요약에 안 들어감

실행 (서버, 데모 시드와 같은 방식):
  EXPORT_PATH=/tmp/feedback.csv SELECTION_BIAS_PATH=/tmp/selection_bias.json uv run python -m scripts.export_feedback
  서버 이미지에 scripts/가 없으면 check_input_drift.py도 같이 넣어야 함 (요약 계산을 가져다 씀)
"""

import asyncio
import csv
import io
import os
import random
import re
import stat
import tempfile
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

from tortoise import Tortoise

from app.core import default_logger as logger
from app.core.db.databases import TORTOISE_ORM
from app.models.checkup_records import CheckupRecord
from app.models.risk_predictions import Disease, PredictionMethod, RiskPrediction
from app.models.user_consents import Agreement, UserConsent
from app.models.users import User
from app.services.health_log_rules import KST
from app.services.prediction.features import FEATURE_NAMES, to_model_inputs

FEEDBACK_AGREEMENT: Final = Agreement.MODEL_IMPROVEMENT  # 선택 동의 (#163, 가입 체크박스·마이 켜기/끄기)
MAX_GAP_DAYS: Final = 30
TEST_EMAIL_DOMAIN: Final = "@example.com"
DEFAULT_EXPORT_PATH: Final = "/tmp/feedback_pairs.csv"
PRIVATE_FILE_MODE: Final = 0o600  # 새로 만드는 쌍 CSV, 요약 JSON은 실행한 계정만 읽고 씀
TEMP_MARK: Final = "p2c-tmp-"  # 우리 임시 파일 표시 (.이름.p2c-tmp-무작위.tmp). 정리는 이 꼴만 지움
DEFAULT_SELECTION_BIAS_PATH: Final = (
    "/tmp/selection_bias.json"  # 같은 실행의 치우침 요약 (집계만, retrain.py --selection-bias)
)
CSV_COLUMNS: Final = ("seq", "person", "disease", *FEATURE_NAMES, "label", "is_latest", "gap_days")

SYSTOLIC_MIN: Final = 130
DIASTOLIC_MIN: Final = 80
FASTING_GLUCOSE_MIN: Final = 100
HBA1C_MIN: Final = Decimal("5.7")


@dataclass(frozen=True)
class CheckupValues:
    """정답에 쓰는 검진 수치 (없으면 None)."""

    checked_on: date
    systolic_bp: int | None = None
    diastolic_bp: int | None = None
    fasting_glucose: int | None = None
    hba1c: Decimal | None = None
    record_id: int = 0  # 검진 행 id. 검진일이 같으면 나중에 생긴 행(id가 큰 행)이 최신 (is_latest)


@dataclass(frozen=True)
class SurveyCandidate:
    """짝 후보 설문 1개: 설문 시각과 질환별 첫 MODEL 행의 inputs(변환 전)."""

    surveyed_at: datetime
    inputs_by_disease: Mapping[Disease, Mapping[str, Any]]


@dataclass(frozen=True)
class FeedbackPair:
    disease: Disease
    model_inputs: Mapping[str, int | float]
    label: int
    gap_days: int
    checked_on: date = date.min  # 쌍을 만든 검진의 검진일과 행 id (최신 쌍 고르기에만 씀, CSV에는 안 씀)
    record_id: int = 0


# ───── 규칙 (순수 함수) ─────
def is_at_least(value: int | Decimal | None, minimum: int | Decimal) -> bool:
    return value is not None and value >= minimum


def two_value_label(first_high: bool, second_high: bool, has_both: bool) -> int | None:
    """하나라도 기준 이상 → 1, 둘 다 있고 둘 다 정상 → 0, 그 외(하나만 있고 정상·둘 다 없음) → None."""
    if first_high or second_high:
        return 1
    return 0 if has_both else None


def hypertension_label(checkup: CheckupValues) -> int | None:
    return two_value_label(
        is_at_least(checkup.systolic_bp, SYSTOLIC_MIN),
        is_at_least(checkup.diastolic_bp, DIASTOLIC_MIN),
        checkup.systolic_bp is not None and checkup.diastolic_bp is not None,
    )


def diabetes_label(checkup: CheckupValues) -> int | None:
    return two_value_label(
        is_at_least(checkup.fasting_glucose, FASTING_GLUCOSE_MIN),
        is_at_least(checkup.hba1c, HBA1C_MIN),
        checkup.fasting_glucose is not None and checkup.hba1c is not None,
    )


LABELERS: Final = {Disease.DIABETES: diabetes_label, Disease.HYPERTENSION: hypertension_label}


def is_test_account(email: str) -> bool:
    return email.lower().endswith(TEST_EMAIL_DOMAIN)


def consented_since(consents: Iterable[tuple[int, datetime, bool]]) -> datetime | None:
    """(id, 시각, 동의 여부) 기록 중 가장 최근 행(id가 가장 큰 행, 2-6 조회와 같은 순서)이 동의면 그 시각.

    철회했거나 기록이 없으면 None. 같은 시각에 두 행이 있어도 id로 순서가 정해짐 (#162 지연 리뷰).
    """
    latest = max(consents, key=lambda consent: consent[0], default=None)
    if latest is None or not latest[2]:
        return None
    return latest[1]


def gap_days(checked_on: date, surveyed_at: datetime) -> int:
    return abs((checked_on - surveyed_at.astimezone(KST).date()).days)


def nearest_survey(
    checked_on: date, candidates: Sequence[SurveyCandidate], max_gap_days: int = MAX_GAP_DAYS
) -> tuple[SurveyCandidate, int] | None:
    """검진일과 가장 가까운 설문 (앞뒤 max_gap_days 안). 같은 거리면 앞쪽(먼저 한) 설문."""
    in_range = [(gap_days(checked_on, c.surveyed_at), c.surveyed_at, c) for c in candidates]
    in_range = [item for item in in_range if item[0] <= max_gap_days]
    if not in_range:
        return None
    gap, _, candidate = min(in_range, key=lambda item: (item[0], item[1]))
    return candidate, gap


def build_pairs(checkups: Iterable[CheckupValues], candidates: Sequence[SurveyCandidate]) -> list[FeedbackPair]:
    """한 사용자의 검진·설문 후보 → 쌍 목록. 검진 1건마다 질환별 최대 1쌍."""
    pairs = []
    for checkup in checkups:
        found = nearest_survey(checkup.checked_on, candidates)
        if found is None:
            continue
        candidate, gap = found
        for disease, inputs in candidate.inputs_by_disease.items():
            label = LABELERS[disease](checkup)
            if label is None:
                continue
            model_inputs = to_model_inputs(inputs["sex"], int(inputs["age"]), inputs)  # 학습과 같은 변환 (#68)
            pairs.append(
                FeedbackPair(
                    disease=disease,
                    model_inputs=model_inputs,
                    label=label,
                    gap_days=gap,
                    checked_on=checkup.checked_on,
                    record_id=checkup.record_id,
                )
            )
    return pairs


def latest_flags(pairs: Sequence[FeedbackPair]) -> list[int]:
    """한 사람의 쌍마다 그 질환의 최신 쌍이면 1, 아니면 0. 질환마다 1은 정확히 하나.

    최신: 검진일이 가장 늦은 쌍, 같은 날이면 검진 행이 나중에 생긴 쌍(id가 큰 쪽) (#355 현영 조건).
    질환마다 따로 고름: 혈압만 넣은 검진은 고혈압 쌍만 만들어서, 당뇨의 최신은 그 전 검진일 수 있음.
    """
    latest_index: dict[Disease, int] = {}
    for index, pair in enumerate(pairs):
        best = latest_index.get(pair.disease)
        if best is None or (pair.checked_on, pair.record_id) > (pairs[best].checked_on, pairs[best].record_id):
            latest_index[pair.disease] = index
    chosen = set(latest_index.values())
    return [1 if index in chosen else 0 for index in range(len(pairs))]


def candidates_from_rows(rows: Iterable[RiskPrediction], since: datetime) -> list[SurveyCandidate]:
    """MODEL 행 → 설문별 후보. 같은 설문·질환의 여러 행은 첫 행만, 설문 시각이 동의 전이면 뺌."""
    first_rows: dict[int, dict[Disease, RiskPrediction]] = {}
    for row in sorted(rows, key=lambda r: r.created_at):
        first_rows.setdefault(row.health_profile_id, {}).setdefault(row.disease, row)
    candidates = []
    for by_disease in first_rows.values():
        surveyed_at = min(row.created_at for row in by_disease.values())
        if surveyed_at < since:
            continue
        inputs = {disease: row.input_snapshot["inputs"] for disease, row in by_disease.items()}
        candidates.append(SurveyCandidate(surveyed_at=surveyed_at, inputs_by_disease=inputs))
    return candidates


def to_csv_rows(
    pairs_by_person: Iterable[Sequence[FeedbackPair]], rng: random.Random | None = None
) -> list[dict[str, Any]]:
    """사람별 쌍 목록 → CSV 행. user_id는 쓰지 않음 (docs/feedback-loop.md ⑤).

    - person: 뽑을 때마다 사람 목록을 무작위로 섞어 1부터 매긴 번호. ④ 사람 단위 부트스트랩·학습/평가 나누기용이고,
      user_id 해시가 아니라서 번호만으로는 다른 날 뽑은 파일의 같은 사람을 맞출 수 없음 (내용 비교로는 가능해서 파일은 바로 지움, 12/4 현영)
    - seq: 행 순서도 섞은 뒤 1부터. seq 순서로 같은 사람의 쌍이나 가입 순서가 보이지 않음
    - 쌍이 없는 사람은 번호를 받지 않음
    - is_latest: 그 사람, 그 질환의 최신 쌍이면 1 (latest_flags). 행을 섞어서 줄 순서로는 최신을 알 수 없어서 칸으로 알려 줌.
      같은 사람 안 순서 한 칸만 알려 주고, 사람끼리 순서나 날짜는 남기지 않음 (#355)
    """
    rng = rng or random.SystemRandom()
    people = [list(pairs) for pairs in pairs_by_person if pairs]
    rng.shuffle(people)
    rows = [
        (person, pair, flag)
        for person, pairs in enumerate(people, start=1)
        for pair, flag in zip(pairs, latest_flags(pairs), strict=True)
    ]
    rng.shuffle(rows)
    return [
        {
            "seq": seq,
            "person": person,
            "disease": pair.disease.value,
            **pair.model_inputs,
            "label": pair.label,
            "is_latest": flag,
            "gap_days": pair.gap_days,
        }
        for seq, (person, pair, flag) in enumerate(rows, start=1)
    ]


# ───── DB 읽기 ─────
async def consent_times_by_user() -> dict[int, datetime]:
    """지금 동의 중인 사용자 → 마지막 동의 시각 (철회했으면 빠짐, 2-6과 같은 id 순서)."""
    rows = await UserConsent.filter(agreement=FEEDBACK_AGREEMENT).values_list(
        "id", "user_id", "created_at", "is_agreed"
    )
    by_user: dict[int, list[tuple[int, datetime, bool]]] = {}
    for consent_id, user_id, created_at, is_agreed in rows:
        by_user.setdefault(user_id, []).append((consent_id, created_at, is_agreed))
    times = {user_id: consented_since(consents) for user_id, consents in by_user.items()}
    return {user_id: since for user_id, since in times.items() if since is not None}


async def pairs_for_user(user_id: int, since: datetime) -> list[FeedbackPair]:
    rows = await RiskPrediction.filter(user_id=user_id, method=PredictionMethod.MODEL)
    # 검진도 동의한 뒤에 입력한 것만 (검진일이 아니라 입력 시각 기준, #162 성은 리뷰)
    records = await CheckupRecord.filter(user_id=user_id, created_at__gte=since).order_by("checked_on", "id")
    checkups = [
        CheckupValues(r.checked_on, r.systolic_bp, r.diastolic_bp, r.fasting_glucose, r.hba1c, record_id=r.id)
        for r in records
    ]
    return build_pairs(checkups, candidates_from_rows(rows, since))


def paired_users_by_disease(pairs_by_user: Mapping[int, Sequence[FeedbackPair]]) -> dict[Disease, set[int]]:
    """질환마다 이번에 쌍이 1개 이상 생긴 사용자. 치우침 요약이 CSV와 같은 사람을 쓰게 함 (서버 안에서만, 파일엔 안 씀)."""
    by_disease: dict[Disease, set[int]] = {Disease.DIABETES: set(), Disease.HYPERTENSION: set()}
    for user_id, pairs in pairs_by_user.items():
        for pair in pairs:
            by_disease[pair.disease].add(user_id)
    return by_disease


def existing_mode(path: Path) -> int | None:
    """파일이 있으면 그 권한 비트, 없으면 None."""
    return stat.S_IMODE(path.stat().st_mode) if path.exists() else None


def write_text_atomically(path: Path, text: str, mode: int | None = None) -> None:
    """같은 폴더 임시 파일에 다 쓴 뒤 한 번에 바꿈. 쓰다 실패하면 임시 파일만 지우고 원래 파일은 그대로 (#355 리뷰).

    권한: 바꾸면 대상 파일 권한이 이어지지 않아서(umask 022면 다른 계정도 읽음) 최종 권한을 따로 정함.
    mode를 주면 그 권한, 아니면 이미 있는 파일의 권한, 새 파일이면 본인만(0600). 쌍 CSV는 설문 입력과 검진 정답이 든 파일.
    내용은 본인만 쓸 수 있는 0600 임시 파일에 먼저 쓰고, 최종 권한은 다 쓴 뒤에 붙임 → 기존 파일이 읽기 전용(0440)이어도
    바꿀 수 있음 (#355 후속 리뷰).
    임시 파일은 매번 새 이름(mkstemp, 처음부터 0600)으로 만들고, 권한은 열린 파일에 직접(fchmod) 붙임 → 지난 실행이 남긴
    읽기 전용 임시 파일 때문에 막히지 않고, 경로를 다시 찾지 않아 다른 파일 권한을 바꾸지 않음 (#370 리뷰).
    시작할 때 지난 실행이 강제 종료로 남긴 임시 사본을 지움(remove_stale_temporaries).
    쓰는 순서: 내용 → flush, fsync(디스크까지) → 최종 권한 → 바꾸기. 권한을 다 쓴 뒤에 붙여서, 최종 권한으로 읽을 수 있는
    다른 계정도 덜 쓴 임시 파일은 못 봄 (#376 리뷰).
    """
    final_mode = mode if mode is not None else existing_mode(path)
    remove_stale_temporaries(path)
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.{TEMP_MARK}", suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
            set_file_mode(file.fileno(), temporary, PRIVATE_FILE_MODE if final_mode is None else final_mode)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def is_our_temporary(candidate: str, target_name: str) -> bool:
    """이 파일을 쓰다 남은 우리 임시 사본인가: .이름.p2c-tmp-(mkstemp 무작위).tmp, 또는 예전 고정 이름 .이름.tmp.

    이름 앞뒤만 보면 .pairs.csv.backup.tmp 같은 다른 파일이나, 출력 이름이 겹치는 파일까지 지울 수 있어서
    우리 표시(TEMP_MARK)와 mkstemp 무작위 문자 꼴로만 고름 (#376 리뷰).
    """
    if candidate == f".{target_name}.tmp":
        return True
    pattern = rf"\.{re.escape(target_name)}\.{re.escape(TEMP_MARK)}[A-Za-z0-9_]+\.tmp"
    return re.fullmatch(pattern, candidate) is not None


def remove_stale_temporaries(path: Path) -> None:
    """같은 폴더에서 이 파일의 지난 임시 사본(is_our_temporary)만 지움.

    쓰다가 강제 종료되면 임시 사본(쌍 CSV면 설문 입력과 검진 정답)이 남는데, 학습 끝나면 바로 지운다는 보관 규칙
    (docs/feedback-loop.md ⑤)을 지키려면 다음 실행이 회수해야 함 (#376 리뷰). 이 스크립트는 서버에서 사람이 한 번에 하나만
    돌리는 운영 절차라(동시 실행 없음), 시작할 때 남아 있는 사본은 모두 끝난 실행의 것.
    지울 수 없으면 경고 로그(경로만, 내용은 안 남김)를 남겨 운영자가 회수하게 하고, 이번 쓰기는 새 이름으로 계속함.

    운영 전제 (이 정리가 남의 파일을 지우지 않으려면): 운영 계정 하나가 실행하고, 그 계정이 출력 폴더의 목록을 읽고 쓸 수
    있음 / 출력 이름은 짧은 고정 이름(pairs.csv, selection_bias.json, 모델 JSON 파일 이름) / 실행은 순차(동시 실행 없음).
    그래서 우리 표시가 붙은 .이름.p2c-tmp-무작위.tmp는 지난 실행이 남긴 것뿐임.
    """
    for leftover in path.parent.iterdir():
        if not is_our_temporary(leftover.name, path.name):
            continue
        try:
            leftover.unlink()
        except OSError:
            logger.warning("지난 실행의 임시 사본을 지우지 못함, 직접 지워야 함: %s", leftover)


def set_file_mode(descriptor: int, path: Path, mode: int) -> None:
    """열린 파일에 권한을 붙임 (fchmod가 없는 환경만 경로로)."""
    if hasattr(os, "fchmod"):
        os.fchmod(descriptor, mode)
    else:
        os.chmod(path, mode)


Summarize = Callable[[Mapping[Disease, set[int]]], Awaitable[list[dict[str, Any]]]]


async def write_outputs(
    path: Path,
    pairs_by_user: Mapping[int, Sequence[FeedbackPair]],
    summary_path: Path | None = None,
    summarize: Summarize | None = None,
) -> None:
    """쌍 CSV와 (summary_path가 있으면) 같은 사람 목록의 치우침 요약 JSON을 씀.

    옛 요약을 CSV보다 먼저 지우고, 새 요약은 집계가 끝난 뒤에 씀 → 집계가 실패하면 새 CSV 옆에 지난번 요약이 남지 않고
    요약이 없어서 재학습은 치우침 판단 불가 (#355 리뷰). 두 파일 모두 임시 파일에 다 쓴 뒤 한 번에 바꿈.
    옛 요약의 권한은 지우기 전에 보관했다가 새 요약에 그대로 씀 (재학습 계정이 읽던 권한, #355 후속 리뷰).
    """
    summary_mode = None
    if summary_path is not None:
        summary_mode = existing_mode(summary_path)
        summary_path.unlink(missing_ok=True)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS)
    writer.writeheader()
    writer.writerows(to_csv_rows(list(pairs_by_user.values())))
    write_text_atomically(path, buffer.getvalue())
    if summary_path is None:
        return
    # check_input_drift가 이 파일을 가져다 쓰므로(쌍 규칙) 위에서 가져오면 서로 물림 → 여기서 가져옴
    from scripts.check_input_drift import selection_bias_summaries, write_summary

    summaries = await (summarize or selection_bias_summaries)(paired_users_by_disease(pairs_by_user))
    write_summary(summary_path, summaries, datetime.now(KST).date(), mode=summary_mode)


async def export(path: Path, summary_path: Path | None = None) -> dict[str, int]:
    """쌍 CSV를 path에 씀. summary_path를 주면 같은 사람 목록으로 치우침 요약 JSON도 씀 (retrain.py --selection-bias).

    요약을 따로 실행(check_input_drift --summary)하면 그사이 참여자가 바뀌어도 사람 수가 같으면 못 잡음 (#355) →
    이번에 쌍을 만든 그 사람들로 같은 실행 안에서 만듦. 요약은 CSV 칸이 아니라 별도 JSON(집계만, 보관 규칙이 다름).
    """
    consents = await consent_times_by_user()
    users = await User.filter(id__in=list(consents), is_active=True).values_list("id", "email")
    pairs_by_user: dict[int, list[FeedbackPair]] = {}
    skipped_test = 0
    for user_id, email in users:
        if is_test_account(email):
            skipped_test += 1
            continue
        pairs_by_user[user_id] = await pairs_for_user(user_id, consents[user_id])
    pairs = [pair for user_pairs in pairs_by_user.values() for pair in user_pairs]
    await write_outputs(path, pairs_by_user, summary_path)
    return {
        "consented_users": len(consents),
        "skipped_test_accounts": skipped_test,
        "pairs_diabetes": sum(p.disease == Disease.DIABETES for p in pairs),
        "pairs_hypertension": sum(p.disease == Disease.HYPERTENSION for p in pairs),
    }


async def main() -> None:
    path = Path(os.environ.get("EXPORT_PATH", DEFAULT_EXPORT_PATH))
    summary_path = Path(os.environ.get("SELECTION_BIAS_PATH", DEFAULT_SELECTION_BIAS_PATH))
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        summary = await export(path, summary_path)
    finally:
        await Tortoise.close_connections()
    logger.info("재학습 쌍 뽑기 완료 (%s, 치우침 요약 %s): %s", path, summary_path, summary)  # 개수만


if __name__ == "__main__":
    asyncio.run(main())
