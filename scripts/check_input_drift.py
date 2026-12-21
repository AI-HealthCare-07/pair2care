"""서비스 사용자 입력이 학습 데이터(국건영)와 얼마나 다른지 (흐름도 예측 상세도 "입력 분포" 항목, 12/3).

사용자 설문 값(risk_predictions MODEL 행의 input_snapshot.inputs)을 지금 변환(features.to_model_inputs)으로 다시 바꾼 모델 입력을
모델 파일에 든 학습 평균(means, 국건영 집계값)과 질환별, 입력별로 비교함. 국건영 원본은 쓰지 않음.
  - 사용자마다 질환별 가장 최근 MODEL 행 1개 (설문을 여러 번 한 사람이 여러 번 세지지 않게)
  - 제외: @example.com 계정(데모·테스트), 탈퇴(비활성) 계정. 진단·임신·나이 밖은 원래 MODEL 행이 없어서 학습 대상과 같은 범위
  - 차이 크기: 표준화 평균 차(SMD). 0/1 값(가족력·흡연·성별)은 두 비율로 바로 계산
    (v4부터 가족력 모름은 0과 1 사이의 "예" 비율로 들어감. 그런 값이 있으면 가족력은 연속값처럼 실제 표준편차로 나눔),
    나이·BMI·음주 코드는 학습 표준편차가 모델 파일에 없어서 사용자 쪽 표준편차로 나눔(참고값)
  - |SMD| 0.1 이상이면 "다름" 표시 (집단 비교에서 흔히 쓰는 기준). 재학습·배포를 자동으로 막지는 않음, 사람이 봄
  - 사용자가 MIN_USERS명보다 적으면 평균도 출력하지 않음 (적은 인원의 평균은 개인 값을 짐작하게 할 수 있어서)
  - 그 질환 모델이 안 쓰는 입력(계수 0, 예: 당뇨 모델의 고혈압 가족력)은 판단 칸을 "모델 미사용"으로 둠 (#249 성은 리뷰)
  - 예전 모델 버전(v1, v2) 행도 같이 비교함: 저장된 model_inputs 대신 inputs를 지금 변환으로 다시 계산해서 지금 means와 같은 뜻으로 맞춤.
    v3(12/16)에서 현재 흡연에 궐련형 전자담배가 들어가 means의 smoking_current가 바뀜 (v1, v2 means는 서로 같았음, #254).
    예전 행의 inputs에 heated_tobacco가 없으면 그 설문 행의 17번 답으로 채우고, 그래도 없으면 그 사람만 빼고 개수를 로그에 남김 (#486)
두 번째 표: 재학습 쌍에 들어간 사람 vs 전체 사용자 (12/7 Talos 특강 후속 "재학습 이탈 편향")
  - 쌍은 export_feedback과 같은 함수로 셈 (모델 개선 동의 + 설문 앞뒤 30일 안 검진). 동의 안 한 사람,
    떠나서 검진을 안 넣은 사람이 빠지면서 남은 사람 쪽으로 얼마나 치우치는지를 입력 평균 차이로 봄
  - SMD 기준은 위와 같음. 나이·BMI·음주 코드는 전체 사용자 표준편차로 나눔. 쌍 있는 사람이 MIN_USERS명보다 적으면 숫자 안 보임
  - 치우침이 크면 재학습 전에 가중치나 보정을 검토 (docs/feedback-loop.md 한계). 자동으로 막지는 않음
출력: 집계 표만 (user_id·이메일·개별 값 없음).
  - 재학습용 집계 JSON은 export_feedback이 쌍 CSV와 같은 실행에서 쌍을 만든 그 사람 목록으로 같이 씀 (#355, build_group_sections를
    같이 씀). 이 스크립트는 입력 분포만 따로 볼 때 혼자 돌리는 길이고, 그때는 쌍 있는 사람을 다시 셈
  - --summary 경로를 주면 두 번째 표를 집계 JSON으로도 저장 (혼자 돌릴 때, 12/8 현영님 조건).
    질환별 전체 사람 수, 쌍 있는 사람 수, 입력별 SMD, 모델 버전, 실행 날짜(KST). 쌍 있는 사람이 MIN_USERS명보다 적으면 inputs는 null

실행
  - 로컬: DB_HOST=localhost uv run --env-file envs/.local.env python -m scripts.check_input_drift [--summary selection_bias.json]
  - 운영 서버 (#249 지연 리뷰): 운영 이미지에는 scripts/가 없어서 데모 시드(seed_demo_on_server.sh)처럼 잠깐 넣고 돌린 뒤 지움.
    맥에서 `scp scripts/__init__.py scripts/check_input_drift.py scripts/export_feedback.py ubuntu@<EC2>:~/project/drift/scripts/`
    뒤 EC2에서 (쌍 계산에 export_feedback.py가 같이 필요)
    `cd ~/project && { STAMP=$(date +%Y%m%d%H%M%S)-$$; DRIFT_RUN=; CLEAN=0; { docker compose exec -T fastapi test -f /app/shared/atomic_file.py || { echo "이미지에 shared/atomic_file.py가 없음: #383 뒤 이미지를 배포한 다음 실행" >&2; false; }; } && { docker compose exec -T fastapi sh -c '[ ! -e /app/scripts ] && [ ! -L /app/scripts ]' || { echo "컨테이너에 /app/scripts가 이미 있거나(끊어진 링크 포함) 확인할 수 없음: 다른 작업 것일 수 있어 건드리지 않고 멈춤" >&2; false; }; } && DRIFT_RUN=$STAMP && echo "이번 실행: DRIFT_RUN=$DRIFT_RUN" && echo "$STAMP" > drift/scripts/.drift_run && docker compose cp drift/scripts fastapi:/app/scripts && docker compose exec -T fastapi uv run --no-sync python -m scripts.check_input_drift --summary /tmp/selection_bias_$STAMP.json && docker compose cp fastapi:/tmp/selection_bias_$STAMP.json ./selection_bias_$STAMP.json.part && mv ./selection_bias_$STAMP.json.part ./selection_bias_$STAMP.json; STATUS=$?; rm -f ./selection_bias_$STAMP.json.part; [ -z "$DRIFT_RUN" ] || docker compose exec -T fastapi sh -c 'rm -f "/tmp/selection_bias_$1.json"; if [ -e /app/scripts ] || [ -L /app/scripts ]; then [ "$(cat /app/scripts/.drift_run 2>/dev/null)" = "$1" ] || { echo "/app/scripts에 이번 실행 표식이 없음: 다른 작업 것일 수 있어 지우지 않음" >&2; exit 1; }; rm -rf /app/scripts; fi' _ "$STAMP" || { echo "정리 실패: 컨테이너에 /app/scripts가 남았을 수 있음 (아래 수동 정리)" >&2; CLEAN=1; }; rm -rf drift || { echo "정리 실패: ~/project/drift가 남음" >&2; CLEAN=1; }; [ "$STATUS" -eq 0 ] || echo "실패(코드 $STATUS): 집계 JSON 없음" >&2; [ "$STATUS" -eq 0 ] || (exit "$STATUS") && [ "$CLEAN" -eq 0 ]; }`
    이름(STAMP)은 시각 + 셸 번호($$)라 같은 초에 다른 터미널에서 돌려도 겹치지 않음 (#388 CodeRabbit).
    집계 JSON은 실행이 성공했을 때만 컨테이너 밖으로 꺼냄 (실패하면 지난번 파일을 이번 결과로 잘못 쓰지 않게, #355 리뷰).
    꺼낼 때는 .part 이름으로 받은 뒤 다 받으면 이름을 바꾸고, 실패하면 이 실행의 .part만 지움
    컨테이너에 /app/scripts가 이미 있으면(끊어진 링크 포함, 식단 시드 등 다른 작업 것일 수 있음) 넣지도 지우지도 않고 멈춤
    (seed_foods_on_server.sh 사전 검사와 같은 규칙, #388 CodeRabbit). 통과하면 "이번 실행: DRIFT_RUN=..."을 출력하고
    /app/scripts 안에 이번 실행 표식(.drift_run, 값 = DRIFT_RUN)을 같이 넣음. 컨테이너 정리는 이 표식이 이번 실행 값과
    같을 때만 /app/scripts를 지움 (남의 폴더를 지우지 않게, #383, #388 CodeRabbit)
    전제: scripts/는 app/, shared/를 서버 fastapi 이미지에서 가져다 쓰므로, 복사하는 스크립트는 지금 떠 있는 이미지와
    같은 시점 코드여야 함 (롤백했으면 스크립트도 그 시점으로). 맨 앞 test -f는 그중 #383에서 생긴 shared/atomic_file.py가
    이미지에 있는지만 봄. 없으면(#383 전 이미지) 이유를 출력하고 아무것도 넣지 않고 멈춤 → 새 이미지 배포 뒤 실행 (#383 CodeRabbit)
    어느 단계가 실패해도 정리는 하고, 마지막에 실패 메시지와 실패 코드로 끝남(정리 명령이 성공해도 전체가 성공으로 보이지 않게,
    #383 CodeRabbit). 정리가 실패하면 실행이 성공했어도 무엇이 남았는지 출력하고 실패 코드로 끝남(남은 /app/scripts가
    식단 시드 사전 검사를 멈추므로, #383 CodeRabbit). 실행이 실패했으면 그 실패 코드가 먼저.
    cd가 실패하면 아무것도 지우지 않음. 어느 이유로 멈춰도 ~/project/drift는 지우므로 다시 돌릴 때는 scp부터.
    정리 실패가 나왔거나 실행 중 Ctrl+C로 끊었으면 EC2 같은 터미널에서 (새 터미널이면 출력된 DRIFT_RUN=값을 먼저 입력)
    `cd ~/project && : "${DRIFT_RUN:?'이번 실행' 줄의 값을 DRIFT_RUN=값으로 넣고 다시. 그 줄이 없었으면 /app/scripts는 이 실행 것이 아니라 지우지 않음}" && docker compose exec -T fastapi sh -c 'rm -f "/tmp/selection_bias_$1.json"; if [ -e /app/scripts ] || [ -L /app/scripts ]; then [ "$(cat /app/scripts/.drift_run 2>/dev/null)" = "$1" ] || { echo "/app/scripts에 이번 실행 표식이 없음: 다른 작업 것일 수 있어 지우지 않음" >&2; exit 1; }; rm -rf /app/scripts; fi' _ "$DRIFT_RUN" && rm -rf drift "./selection_bias_$DRIFT_RUN.json.part" && echo "정리 끝"`
    만 다시 실행. 본 명령의 정리와 같은 규칙이라 이 실행이 만든 것만 지움: /tmp 집계는 이 실행 이름 하나만(다른 내보내기 집계는 그대로),
    /app/scripts는 표식이 이 실행 값일 때만 (그사이 다른 작업이 만든 폴더는 지우지 않음, #388 CodeRabbit). "정리 끝"이 안 나오면
    아직 남아 있음. "표식이 없음"이 나오면 /app/scripts 주인을 사람이 확인하고, ~/project/drift는 `rm -rf drift`로 따로 지움
"""

import argparse
import asyncio
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path
from typing import Any, Final

from tortoise import Tortoise

from app.core import default_logger as logger
from app.core.db.databases import TORTOISE_ORM
from app.models.risk_predictions import Disease, PredictionMethod, RiskPrediction
from app.models.users import User
from app.services.health_log_rules import KST
from app.services.prediction.features import FAMILY_HISTORY_FIELDS, FEATURE_NAMES, to_model_inputs
from app.services.prediction.model import read_model_file
from scripts.export_feedback import consent_times_by_user, fill_missing_heated_tobacco, pairs_for_user
from shared.atomic_file import write_text_atomically  # export_feedback을 거치지 않고 바로 (#383 리뷰)

TEST_EMAIL_DOMAIN: Final = "@example.com"
MIN_USERS: Final = 30
SMD_FLAG: Final = 0.1
MIN_SD: Final = 1e-9  # 이보다 작으면 값이 모두 같은 것 (부동소수 오차로 0이 아닌 SD가 나와 SMD가 튀는 것 방지)
# 0/1 값 (성별은 1 남 / 2 여라 1을 빼서 여성 비율로 봄)
BINARY_FEATURES: Final = frozenset(
    {
        "father_diabetes_history",
        "mother_diabetes_history",
        "sibling_diabetes_history",
        "father_hypertension_history",
        "mother_hypertension_history",
        "sibling_hypertension_history",
        "smoking_current",
    }
)
SEX_FEATURE: Final = "sex"
FEATURE_LABELS: Final[Mapping[str, str]] = {
    "sex": "여성 비율",
    "age": "나이",
    "bmi": "BMI",
    "father_diabetes_history": "아버지 당뇨",
    "mother_diabetes_history": "어머니 당뇨",
    "sibling_diabetes_history": "형제자매 당뇨",
    "father_hypertension_history": "아버지 고혈압",
    "mother_hypertension_history": "어머니 고혈압",
    "sibling_hypertension_history": "형제자매 고혈압",
    "alcohol_frequency": "음주 빈도 코드",
    "alcohol_amount": "음주량 코드",
    "smoking_current": "현재 흡연",
}


@dataclass(frozen=True)
class DriftRow:
    feature: str
    train_mean: float
    user_mean: float
    smd: float | None  # 나눌 표준편차가 0이면 None
    is_used: bool = True  # 이 질환 모델이 쓰는 입력인지 (계수 0이면 점수에 영향 없음)

    @property
    def is_flagged(self) -> bool:
        return self.is_used and self.smd is not None and abs(self.smd) >= SMD_FLAG


# ───── 계산 (순수 함수) ─────
def is_proportion(feature: str) -> bool:
    return feature in BINARY_FEATURES or feature == SEX_FEATURE


def uses_proportion_smd(feature: str, values: Sequence[float]) -> bool:
    """두 비율 공식 p(1−p)를 쓸지. 가족력에 0, 1 말고 다른 값(v4부터 모름 = "예" 비율)이 있으면 실제 퍼짐이
    p(1−p)보다 작아 SMD를 작게 잡으므로, 그때는 연속값처럼 실제 표준편차로 나눔 (#564 리뷰)."""
    if not is_proportion(feature):
        return False
    return feature not in FAMILY_HISTORY_FIELDS or all(value in (0.0, 1.0) for value in values)


def as_proportion_value(feature: str, value: float) -> float:
    """성별 코드(1 남 / 2 여)는 여성이면 1로, 나머지는 그대로."""
    return value - 1 if feature == SEX_FEATURE else value


def mean_and_sd(values: Sequence[float]) -> tuple[float, float]:
    """평균과 표본 표준편차 (값이 1개면 표준편차 0)."""
    mean = sum(values) / len(values)
    if len(values) < 2:
        return mean, 0.0
    variance = sum((value - mean) ** 2 for value in values) / (len(values) - 1)
    return mean, math.sqrt(variance)


def proportion_smd(train: float, user: float) -> float | None:
    """두 비율의 표준화 차: (사용자 − 학습) / √((p₁(1−p₁) + p₀(1−p₀)) / 2)."""
    pooled = math.sqrt((train * (1 - train) + user * (1 - user)) / 2)
    return (user - train) / pooled if pooled > MIN_SD else None


def compare_feature(feature: str, train_mean: float, user_values: Sequence[float]) -> DriftRow:
    if uses_proportion_smd(feature, user_values):
        train = as_proportion_value(feature, train_mean)
        user = sum(as_proportion_value(feature, value) for value in user_values) / len(user_values)
        return DriftRow(feature, train, user, proportion_smd(train, user))
    user_mean, user_sd = mean_and_sd(user_values)
    smd = (user_mean - train_mean) / user_sd if user_sd > MIN_SD else None  # 학습 SD가 없어 사용자 SD로 (참고값)
    return DriftRow(feature, train_mean, user_mean, smd)


def compare_inputs(
    train_means: Mapping[str, float],
    user_inputs: Sequence[Mapping[str, float]],
    coefficients: Mapping[str, float] | None = None,
) -> list[DriftRow]:
    """질환 하나: 입력마다 학습 평균 vs 사용자 평균 (FEATURE_NAMES 순서). 계수가 0인 입력은 모델 미사용으로 표시."""
    rows = []
    for name in FEATURE_NAMES:
        row = compare_feature(name, float(train_means[name]), [float(item[name]) for item in user_inputs])
        is_used = coefficients is None or float(coefficients.get(name, 0.0)) != 0.0
        rows.append(replace(row, is_used=is_used))
    return rows


def compare_groups(
    all_inputs: Sequence[Mapping[str, float]],
    group_inputs: Sequence[Mapping[str, float]],
    coefficients: Mapping[str, float] | None = None,
) -> list[DriftRow]:
    """질환 하나: 전체 사용자 평균(train_mean 칸) vs 쌍 있는 사람 평균(user_mean 칸). 연속값은 전체 표준편차로 나눔."""
    rows = []
    for name in FEATURE_NAMES:
        all_values = [float(item[name]) for item in all_inputs]
        group_values = [float(item[name]) for item in group_inputs]
        if uses_proportion_smd(name, all_values):  # 쌍 있는 사람은 전체 사용자 안에 있어서 전체 값만 보면 됨
            all_mean = sum(as_proportion_value(name, v) for v in all_values) / len(all_values)
            group_mean = sum(as_proportion_value(name, v) for v in group_values) / len(group_values)
            smd = proportion_smd(all_mean, group_mean)
        else:
            all_mean, all_sd = mean_and_sd(all_values)
            group_mean, _ = mean_and_sd(group_values)
            smd = (group_mean - all_mean) / all_sd if all_sd > MIN_SD else None
        is_used = coefficients is None or float(coefficients.get(name, 0.0)) != 0.0
        rows.append(DriftRow(name, all_mean, group_mean, smd, is_used))
    return rows


def format_value(feature: str, value: float) -> str:
    return f"{value * 100:.1f}%" if is_proportion(feature) else f"{value:.2f}"


def table_lines(rows: Iterable[DriftRow], left: str, right: str) -> list[str]:
    lines = [f"| 입력 | {left} | {right} | SMD | 판단 |", "|---|---|---|---|---|"]
    for row in rows:
        smd = "-" if row.smd is None else f"{row.smd:+.2f}"
        verdict = (
            "모델 미사용"
            if not row.is_used
            else "판단 불가"
            if row.smd is None
            else "다름"
            if row.is_flagged
            else "비슷"
        )
        lines.append(
            f"| {FEATURE_LABELS[row.feature]} | {format_value(row.feature, row.train_mean)} | "
            f"{format_value(row.feature, row.user_mean)} | {smd} | {verdict} |"
        )
    return lines


def report(disease: Disease, n_users: int, rows: Iterable[DriftRow]) -> str:
    if n_users < MIN_USERS:
        return f"### {disease.value}\n사용자 {n_users}명이라 비교하지 않음 ({MIN_USERS}명 이상부터)\n"
    lines = [f"### {disease.value} (사용자 {n_users}명)", *table_lines(rows, "학습(국건영)", "사용자")]
    lines.append(
        f"\n|SMD| {SMD_FLAG} 이상이면 다름. 나이·BMI·음주 코드는 사용자 표준편차로 나눈 참고값, "
        "사용자 값이 모두 같으면 판단 불가, 계수 0인 입력은 모델 미사용"
    )
    return "\n".join(lines) + "\n"


def group_report(disease: Disease, n_all: int, n_paired: int, rows: Iterable[DriftRow]) -> str:
    """재학습 쌍에 들어간 사람 vs 전체 사용자 표. 쌍 있는 사람이 적으면 숫자를 안 보임."""
    coverage = f"쌍 있는 사람 {n_paired}명 / 전체 {n_all}명"
    if n_paired < MIN_USERS:
        return f"### {disease.value}\n{coverage}이라 비교하지 않음 ({MIN_USERS}명 이상부터)\n"
    ratio = n_paired / n_all * 100 if n_all else 0.0
    lines = [f"### {disease.value} ({coverage}, {ratio:.0f}%)", *table_lines(rows, "전체 사용자", "쌍 있는 사람")]
    lines.append(
        f"\n|SMD| {SMD_FLAG} 이상이면 다름 (쌍 있는 사람 쪽으로 치우침). 나이·BMI·음주 코드는 전체 표준편차로 나눈 참고값"
    )
    return "\n".join(lines) + "\n"


def group_summary(
    disease: Disease, n_all: int, n_paired: int, rows: Iterable[DriftRow], model_version: str
) -> dict[str, Any]:
    """group_report와 같은 내용을 retrain.py가 읽을 집계로. 쌍 있는 사람이 적으면 inputs=None (표처럼 숫자 안 남김)."""
    inputs = {row.feature: {"smd": row.smd, "is_used": row.is_used} for row in rows} if n_paired >= MIN_USERS else None
    return {
        "disease": disease.value,
        "model_version": model_version,
        "n_all": n_all,
        "n_paired": n_paired,
        "inputs": inputs,
    }


def write_summary(path: Path, summaries: Sequence[Mapping[str, Any]], run_date: date, mode: int | None = None) -> None:
    """질환별 집계를 실행 날짜와 함께 JSON 파일로 (user_id·이메일·개별 값 없음).

    쓰다 실패해도 옛 파일 그대로. mode를 주면 그 권한으로 (export가 지우기 전에 보관한 옛 요약 권한)."""
    payload = {"run_date": run_date.isoformat(), "diseases": list(summaries)}
    write_text_atomically(path, json.dumps(payload, ensure_ascii=False, indent=2), mode=mode)


# ───── DB 읽기 ─────
async def service_user_ids() -> list[int]:
    """데모·테스트(@example.com)와 탈퇴 계정을 뺀 사용자."""
    rows = await User.filter(is_active=True).values_list("id", "email")
    return [user_id for user_id, email in rows if not str(email).endswith(TEST_EMAIL_DOMAIN)]


async def latest_model_inputs(disease: Disease, user_ids: Sequence[int]) -> list[Mapping[str, float]]:
    """사용자마다 이 질환의 가장 최근 MODEL 행의 model_inputs."""
    return list((await latest_model_inputs_by_user(disease, user_ids)).values())


async def latest_model_inputs_by_user(disease: Disease, user_ids: Sequence[int]) -> dict[int, Mapping[str, float]]:
    """latest_model_inputs와 같고 user_id를 남김 (쌍 있는 사람을 같은 조회 결과에서 고르려고, #296 CodeRabbit)."""
    if not user_ids:
        return {}
    rows = await RiskPrediction.filter(user_id__in=list(user_ids), disease=disease, method=PredictionMethod.MODEL)
    latest: dict[int, RiskPrediction] = {}
    for row in rows:
        user_id = row.user_id  # type: ignore[attr-defined]
        current = latest.get(user_id)
        if current is None or (row.created_at, row.id) > (current.created_at, current.id):
            latest[user_id] = row
    kept = {row.id for row in await fill_missing_heated_tobacco(list(latest.values()))}  # 17번 답을 못 찾은 사람은 빠짐
    inputs: dict[int, Mapping[str, float]] = {}
    for user_id, row in latest.items():
        if row.id not in kept:
            continue
        snapshot: Any = row.input_snapshot
        if isinstance(snapshot, dict) and isinstance(snapshot.get("inputs"), dict):
            inputs[user_id] = current_model_inputs(snapshot["inputs"])
    return inputs


def current_model_inputs(survey_inputs: Mapping[str, Any]) -> dict[str, int | float]:
    """저장된 설문 값(inputs) → 지금 변환의 모델 입력. 예전 버전 행도 지금 학습 평균과 같은 뜻으로 비교하려고 (v3, 12/16)."""
    return to_model_inputs(survey_inputs["sex"], int(survey_inputs["age"]), survey_inputs)


async def paired_user_ids(user_ids: Sequence[int]) -> dict[Disease, set[int]]:
    """질환별로 재학습 쌍이 1개 이상 생기는 사용자 (export_feedback과 같은 조건, 서비스 사용자 안에서만)."""
    consents = await consent_times_by_user()
    by_disease: dict[Disease, set[int]] = {Disease.DIABETES: set(), Disease.HYPERTENSION: set()}
    for user_id in set(user_ids) & set(consents):
        for pair in await pairs_for_user(user_id, consents[user_id]):
            by_disease[pair.disease].add(user_id)
    return by_disease


GROUP_DISEASES: Final = (Disease.DIABETES, Disease.HYPERTENSION)


async def inputs_by_disease(user_ids: Sequence[int]) -> dict[Disease, dict[int, Mapping[str, float]]]:
    """질환마다 사용자별 가장 최근 MODEL 행의 model_inputs."""
    return {disease: await latest_model_inputs_by_user(disease, user_ids) for disease in GROUP_DISEASES}


async def build_group_report(user_ids: Sequence[int]) -> tuple[str, list[dict[str, Any]]]:
    """두 번째 표와 같은 내용의 집계(group_summary)를 같이 돌려줌. 혼자 돌릴 때 쓰는 길 (쌍 있는 사람을 여기서 다시 셈)."""
    paired = await paired_user_ids(user_ids)
    return build_group_sections(await inputs_by_disease(user_ids), paired)


async def selection_bias_summaries(paired: Mapping[Disease, set[int]]) -> list[dict[str, Any]]:
    """export_feedback이 쌍을 만든 그 사람 목록(paired)으로 집계만 만듦 (#355: 따로 실행하면 그사이 참여자가 바뀔 수 있음)."""
    user_ids = await service_user_ids()
    _, summaries = build_group_sections(await inputs_by_disease(user_ids), paired)
    return summaries


def build_group_sections(
    inputs: Mapping[Disease, Mapping[int, Mapping[str, float]]], paired: Mapping[Disease, set[int]]
) -> tuple[str, list[dict[str, Any]]]:
    """질환마다 전체 사용자(inputs) vs 쌍 있는 사람(paired) 표와 집계. DB를 읽지 않음.

    쌍 있는 사람이 MIN_USERS명 미만이면 표와 집계에 숫자를 안 남김 (group_report, group_summary).
    """
    sections = []
    summaries = []
    for disease in GROUP_DISEASES:
        # 전체와 쌍 있는 사람을 한 번 조회한 결과에서 나눔 (두 번 조회하면 그 사이 새 설문으로 같은 사람 값이 어긋남, #296 CodeRabbit).
        # 쌍 있는 사람 값도 쌍을 만든 그때 설문이 아니라 가장 최근 설문 값 → "지금 누가 남았나"를 봄.
        # 재설문이 쌓이면 학습에 실제로 들어간 값과는 조금 다를 수 있음 (#296 지연 리뷰)
        inputs_by_user = inputs.get(disease, {})
        all_inputs = list(inputs_by_user.values())
        paired_ids = paired.get(disease, set())
        group_inputs = [values for user_id, values in inputs_by_user.items() if user_id in paired_ids]
        model_file = read_model_file(disease)
        rows = (
            compare_groups(all_inputs, group_inputs, model_file["coefficients"])
            if len(group_inputs) >= MIN_USERS
            else []
        )
        sections.append(group_report(disease, len(all_inputs), len(group_inputs), rows))
        summaries.append(
            group_summary(disease, len(all_inputs), len(group_inputs), rows, str(model_file["model_version"]))
        )
        logger.info("쌍 있는 사람 비교 %s: %d명 / %d명", disease.value, len(group_inputs), len(all_inputs))
    text = "## 재학습 쌍에 들어간 사람 vs 전체 사용자 (이탈, 동의, 검진 입력 편향)\n\n" + "\n".join(sections)
    return text, summaries


async def build_report() -> tuple[str, list[dict[str, Any]]]:
    user_ids = await service_user_ids()
    sections = []
    for disease in (Disease.DIABETES, Disease.HYPERTENSION):
        model_file = read_model_file(disease)
        user_inputs = await latest_model_inputs(disease, user_ids)
        rows = (
            compare_inputs(model_file["means"], user_inputs, model_file["coefficients"])
            if len(user_inputs) >= MIN_USERS
            else []
        )
        sections.append(report(disease, len(user_inputs), rows))
        logger.info("입력 분포 비교 %s: 사용자 %d명", disease.value, len(user_inputs))
    knhanes = "## 서비스 입력 vs 학습 데이터(국건영)\n\n" + "\n".join(sections)
    group_text, summaries = await build_group_report(user_ids)
    return knhanes + "\n" + group_text, summaries


async def main(summary_path: Path | None = None) -> None:
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        text, summaries = await build_report()
        print(text)  # 사람이 읽는 표 (집계값만, measure_latency와 같은 방식)
        if summary_path is not None:
            write_summary(summary_path, summaries, datetime.now(KST).date())
            logger.info("집계 JSON 저장: %s", summary_path.name)
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="서비스 입력 vs 학습 평균, 재학습 쌍 치우침 비교")
    parser.add_argument(
        "--summary", type=Path, default=None, help="집계 JSON 저장 경로 (retrain.py --selection-bias용)"
    )
    asyncio.run(main(parser.parse_args().summary))
