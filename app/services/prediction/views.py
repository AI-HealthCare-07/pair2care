"""5장 조회 응답 만들기 (api.md 5-2·5-3). DB 없이 쓰는 순수 함수."""

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any, Final
from zoneinfo import ZoneInfo

from app.models.risk_predictions import PredictionMethod, RiskPrediction
from app.services.prediction.criteria import MetabolicSyndromeResult
from app.services.prediction.features import SURVEY_INPUT_FIELDS, smoking_includes_heated, to_model_inputs
from app.services.prediction.model import LogisticModel, to_score
from app.services.prediction.plan import DISEASE_ORDER

KST = ZoneInfo("Asia/Seoul")
# 기준표 input_snapshot에서 수치가 아닌 키
CRITERIA_META_KEYS = frozenset({"checked_on", "criteria_version"})


def to_kst_iso(value: datetime) -> str:
    return value.astimezone(KST).isoformat()


def summarize_row(row: RiskPrediction, health_age: dict[str, Any] | None = None) -> dict[str, Any]:
    """5-2 predictions 한 줄. checkup_record_id는 기준표 행에만, health_age는 모든 행에 (기준표 행은 항상 null)."""
    body: dict[str, Any] = {
        "id": row.id,
        "disease": row.disease.value,
        "method": row.method.value,
        "score": row.score,
        "level": row.level.value,
    }
    if row.method == PredictionMethod.CHECKUP_CRITERIA:
        body["checkup_record_id"] = row.checkup_record_id
    body["health_age"] = health_age
    body["created_at"] = to_kst_iso(row.created_at)
    return body


def pick_latest_rows(rows: Iterable[RiskPrediction]) -> list[RiskPrediction]:
    """질환별 가장 최근 MODEL 1개 + CHECKUP_CRITERIA 1개, 당뇨 → 고혈압, MODEL → 기준표 순서."""
    latest: dict[tuple[str, str], RiskPrediction] = {}
    for row in rows:
        key = (row.disease.value, row.method.value)
        current = latest.get(key)
        if current is None or (row.created_at, row.id) > (current.created_at, current.id):
            latest[key] = row
    # 기준표 행은 최신 MODEL 행과 같은 예측 때 만든 것만 (예측은 항상 MODEL → 기준표 순서로 같이 저장).
    # 최신 MODEL 행보다 오래됐으면 지난 판정 → 숨김 (가장 최근 검진을 지웠거나 1년이 지나 기준표 없이 다시 예측한 경우)
    for disease in DISEASE_ORDER:
        model_row = latest.get((disease.value, PredictionMethod.MODEL.value))
        criteria_row = latest.get((disease.value, PredictionMethod.CHECKUP_CRITERIA.value))
        if model_row is not None and criteria_row is not None:
            if (criteria_row.created_at, criteria_row.id) < (model_row.created_at, model_row.id):
                del latest[(disease.value, PredictionMethod.CHECKUP_CRITERIA.value)]

    keys = [
        (disease.value, method.value)
        for disease in DISEASE_ORDER
        for method in (PredictionMethod.MODEL, PredictionMethod.CHECKUP_CRITERIA)
    ]
    return [latest[key] for key in keys if key in latest]


def drop_stale_criteria(rows: list[RiskPrediction], current_checkup_id: int | None) -> list[RiskPrediction]:
    """기준표 행은 지금 유효한 최근 검진(오늘 기준 1년 안)으로 만든 것만 남김. MODEL 행은 그대로.

    - MODEL 행이 없는 질환(관리 중·나이 범위 밖, 12/1): 비교할 MODEL 행이 없어서 검진 id로 거름
    - MODEL 행이 있는 질환도 같은 기준 (#371 리뷰): 검진이 1년 지나면 구간·대사증후군은 숨는데 판정만 남으면
      "검진 기준 판정은 있는데 검진 줄은 없는" 카드가 됨. 다음 설문 때 다시 예측하면 기준표 없이 새로 만들어지는 것과 같은 결과
    (가장 최근 검진을 지우면 checkup_record_id가 null이 되고, 새 검진을 넣으면 다시 예측해서 새 행이 생김)
    """
    return [
        row
        for row in rows
        if row.method == PredictionMethod.MODEL
        or (current_checkup_id is not None and row.checkup_record_id == current_checkup_id)
    ]


def metabolic_to_response(result: MetabolicSyndromeResult | None) -> dict[str, Any] | None:
    """5-2 metabolic_syndrome. missing = 값이 없어 판단 못 한 기준."""
    if result is None:
        return None
    return {
        "status": result.status.value,
        "met_count": result.met_count,
        "missing": [name for name, value in result.criteria.items() if value is None],
    }


# 설문 값 → 모델 변수 (키·몸무게는 BMI로 들어감)
# 궐련형 전자담배는 v3(12/16)부터 일반담배와 합쳐 smoking_current 하나로 들어감 (features.to_smoking_flag)
_MODEL_FEATURE_OF: Final = {"height_cm": "bmi", "weight_kg": "bmi", "heated_tobacco": "smoking_current"}


def used_survey_fields(coefficients: Mapping[str, float], model_version: str | None = None) -> frozenset[str]:
    """그 모델 점수에 실제로 들어가는(계수가 0이 아닌) 설문 값. 예: v2 고혈압은 당뇨 가족력 3개를 안 씀 (계수 0).

    v1, v2는 흡연 계수가 있어도 궐련형 전자담배(17번)를 안 썼으므로 뺌 (#474 리뷰, 버전을 모르면 지금 모델 기준).
    """
    heated_used = smoking_includes_heated(model_version)
    return frozenset(
        field
        for field in SURVEY_INPUT_FIELDS
        if (heated_used or field != "heated_tobacco")
        and coefficients.get(_MODEL_FEATURE_OF.get(field, field), 0.0) != 0.0
    )


def find_changed_inputs(
    before: Mapping[str, Any], after: Mapping[str, Any], used_fields: frozenset[str] | None = None
) -> list[dict[str, Any]]:
    """설문 값 11개만 비교 (sex·age 제외 — 생일이 지나도 변화로 안 보이게). 변환 전 값 그대로.

    used_fields가 있으면 그 질환 점수에 들어가는 값만 (12/1 성은 리뷰: 고혈압 카드에 "아버지 당뇨"가 나와
    그 값 때문에 낮아진 것처럼 읽히지 않게). 기준은 서버의 모델 계수 한 곳 → 화면은 거르지 않아도 됨.
    """
    fields = SURVEY_INPUT_FIELDS if used_fields is None else [f for f in SURVEY_INPUT_FIELDS if f in used_fields]
    return [
        {"feature": field, "before": before.get(field), "after": after.get(field)}
        for field in fields
        if before.get(field) != after.get(field)
    ]


def model_inputs_of(
    snapshot: Mapping[str, Any], survey: Mapping[str, Any], model_version: str | None
) -> dict[str, int | float]:
    """지금 행의 성별·나이 + 주어진 설문 값 → 모델 입력 (#271: 직전 응답을 지금 나이로 다시 계산할 때).

    model_version = 지금 행의 모델 버전. 가족력 모름(9)을 그 버전 규칙으로 바꿔야(v3까지 0, v4부터 "예" 비율)
    저장된 점수와 같은 계산이 되어, 응답이 같을 때 높아짐, 낮아짐이 나오지 않음.
    """
    current = snapshot["model_inputs"]
    return to_model_inputs(int(current["sex"]), int(current["age"]), survey, model_version)


def direction_of(difference: float) -> str:
    return "UP" if difference > 0 else "DOWN" if difference < 0 else "NONE"


def compare_with_previous(
    model: LogisticModel | None,
    row: RiskPrediction,
    previous: RiskPrediction,
    changed: list[dict[str, Any]],
) -> tuple[int | None, str | None, list[str | None]]:
    """#271 위험도가 응답 때문에 높아졌는지 낮아졌는지 (api.md 5-3).

    기준 = 직전 응답을 **지금 나이 + 지금 행의 모델**로 다시 계산한 점수(comparable_score).
    나이만 오른 경우와 모델 버전만 바뀐 경우는 응답이 같아서 SAME이 됨.
    항목별 방향 = 직전 응답에서 그 항목 하나만 이번 값으로 바꿔 다시 계산한 확률이 오르면 UP, 내리면 DOWN,
    확률이 그대로면(모델 입력이 같거나 계수가 0) NONE (흡연 3 → 1처럼 설문 코드는 크기 순서가 아니라서 코드 차이로 정하지 않음).
    모델이 없거나 계산이 안 되면 전부 None (화면은 높아짐·낮아짐 문구도 색도 안 씀).
    """
    if model is None or row.score is None:
        return None, None, [None] * len(changed)
    try:
        before_survey = dict(previous.input_snapshot["inputs"])
        base_inputs = model_inputs_of(row.input_snapshot, before_survey, row.model_version)
        base_probability = model.probability(base_inputs)
        comparable_score = to_score(base_probability)
        directions: list[str | None] = []
        for item in changed:
            swapped = model_inputs_of(
                row.input_snapshot, {**before_survey, item["feature"]: item["after"]}, row.model_version
            )
            directions.append(direction_of(model.probability(swapped) - base_probability))
    except (KeyError, TypeError, ValueError):
        return None, None, [None] * len(changed)
    change = "UP" if row.score > comparable_score else "DOWN" if row.score < comparable_score else "SAME"
    return comparable_score, change, directions


def stored_factors(row: RiskPrediction) -> list[dict[str, Any]]:
    """예측 때 저장한 factors(옛 기준)를 years 없이. 같은 성별 평균을 못 쓸 때만 (api.md 5-3)."""
    return [{**factor, "years": None} for factor in (row.factors or [])]


def build_detail(
    row: RiskPrediction,
    previous: RiskPrediction | None,
    health_age: dict[str, Any] | None = None,
    factors: list[dict[str, Any]] | None = None,
    used_fields: frozenset[str] | None = None,
    model: LogisticModel | None = None,
) -> dict[str, Any]:
    """5-3 예측 상세. 기준표 행은 factors·changed_inputs·previous 대신 판정 수치.

    used_fields: 이 행 모델이 실제로 쓰는 설문 값 (changed_inputs를 그 질환 것만). None이면 11개 전부.

    factors: 조회 때 계산한 가감 나이 요인 (#114). None이면 저장된 factors를 years: null로 (방향만).

    model: 이 행을 계산한 모델 (#271 직전과 비교, changed_inputs 방향). None이면 비교 값이 null.
    """
    body: dict[str, Any] = {
        "id": row.id,
        "disease": row.disease.value,
        "method": row.method.value,
        "score": row.score,
        "level": row.level.value,
        "factors": None,
        "model_version": row.model_version,
        "changed_inputs": None,
        "previous": None,
        "health_age": health_age,
    }
    if row.method == PredictionMethod.CHECKUP_CRITERIA:
        snapshot = row.input_snapshot
        body["used_values"] = {key: value for key, value in snapshot.items() if key not in CRITERIA_META_KEYS}
        body["checked_on"] = snapshot.get("checked_on")
    else:
        body["factors"] = factors if factors is not None else stored_factors(row)
        if previous is not None:
            changed = find_changed_inputs(
                previous.input_snapshot.get("inputs", {}), row.input_snapshot.get("inputs", {}), used_fields
            )
            comparable_score, change, directions = compare_with_previous(model, row, previous, changed)
            body["changed_inputs"] = [
                {**item, "direction": direction} for item, direction in zip(changed, directions, strict=True)
            ]
            body["previous"] = {
                "id": previous.id,
                "score": previous.score,
                "level": previous.level.value,
                "comparable_score": comparable_score,
                "change": change,
                "created_at": to_kst_iso(previous.created_at),
            }
    body["created_at"] = to_kst_iso(row.created_at)
    return body
