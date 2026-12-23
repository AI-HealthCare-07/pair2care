"""위험도 설명 Tool (장성은). 예측 결과 화면(S-09)과 같은 문장을 facts로 돌려줌 (계약 문서 6절).

조회는 5-2, 5-3 API와 같은 함수(PredictionQueryService.get_latest, get_detail)를 그대로 부르고, 문장은 화면 문구
서버 사본(app/services/prediction/display_text.py)만 씀 → 화면과 다른 말을 하지 않게.
넘기는 것 = 질환 이름, 단계(코드와 글자), 단계 한 줄, 건강 나이(10살 단위 글), 영향을 준 요인 문장과 구간(최대 3개),
            요인마다 질병관리청 일반 건강정보 한 줄과 출처 이름(있는 요인만, resources/risk_factor_info.json, 12/21),
            지난번보다 높아짐, 낮아짐과 달라진 응답(change가 UP, DOWN일 때만), 검진 줄(앞에 검진 날짜), 병원 권유
안 넘기는 것 = 점수 숫자(화면에 숫자가 안 보이고 통계 문구가 팀 결정 전, 12/12 성은), 검진 수치 원값, 실제 나이,
              건강 나이 계산값, 계수, 확률, user_id
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar, Final, Literal

from fastapi import HTTPException, status

from ai_worker.chatbot.tool_base import TOOLS, NoDataReason, ToolArgs, ToolContext, ToolResult
from app.models.users import User
from app.services.prediction.display_text import (
    CHECKUP_ADVICE,
    DISEASE_LABEL,
    INDEX_NAME,
    INDEX_NAME_BY_DISEASE,
    KNHANES_SOURCE_NOTICE,
    LEVEL_LABEL,
    NO_DATA_TEXT,
    change_title,
    changed_input_text,
    checkup_date_text,
    checkup_lines,
    factor_text,
    health_age_text,
    level_message,
    low_but_older_note,
    not_shown_text,
    shows_checkup_advice,
    years_text,
)
from app.services.prediction.service import PredictionQueryService

DISEASE_ORDER: Final = ("HYPERTENSION", "DIABETES")  # 화면 카드 순서 (labels.ts DISEASE_ORDER)
FACTOR_LIMIT: Final = 3  # 화면 요인 카드와 같게 (view.ts factorLines)
# 요인별 질병관리청 국가건강정보포털 원문 한 줄 (12/21 원문 확인, 팀장님 요청). id = "질환.요인 묶음".
# 당뇨 음주는 음주, 당뇨병 페이지에 없어 "당뇨병전단계" 글에서 가져옴 (12/22). 링크 확인은 scripts/check_guide_links.py
GENERAL_INFO_FILE: Final = Path(__file__).resolve().parents[2] / "resources" / "risk_factor_info.json"
GENERAL_INFO: Final[dict[str, dict[str, str]]] = {
    item["id"]: item for item in json.loads(GENERAL_INFO_FILE.read_text(encoding="utf-8"))
}
# 대체 답변은 프롬프트를 안 거쳐 "내 점수 원인으로 단정하지 않음" 규칙이 없음 → 모든 일반 건강정보 줄 뒤에 한 번 (#566 CodeRabbit, 팀장님 리뷰)
GENERAL_INFO_NOTICE: Final = (
    f"위 질병관리청 내용은 일반 건강정보예요. 내 {INDEX_NAME}가 그 요인으로 정해졌다는 뜻은 아니에요."
)
_SENTENCE_END: Final = re.compile(r"(?<=\.)\s+")


@dataclass(frozen=True)
class RiskExplainResult(ToolResult):
    """facts는 LLM에 그대로 가서, 대체 답변만 쓰는 요인 방향(UP, DOWN)은 facts 밖에 둠 (#566 팀장님 리뷰).

    방향을 facts 요인 줄에 넣었더니 Haiku가 "(UP)", "담배를 끊고 계신"처럼 facts에 없는 말을 했음(12/22 비교).
    공통 틀은 run 결과를 그대로 fallback_text에 넘겨서 이 칸이 대체 답변까지 감. 질환 순서, 요인 순서는 facts와 같음
    """

    factor_directions: tuple[tuple[str, ...], ...] = ()


def factor_group(feature: str) -> str:
    """5-3 요인 이름 → 근거 묶음. 음주 횟수와 양은 alcohol, 가족력은 누구 것이든 family_history."""
    if feature.startswith("alcohol_"):
        return "alcohol"
    if feature.endswith("_history"):
        return "family_history"
    return feature


def general_info(disease: str, feature: str) -> dict[str, str] | None:
    """그 질환, 그 요인의 질병관리청 일반 건강정보 (text, title, url). 없으면 None."""
    return GENERAL_INFO.get(f"{disease}.{factor_group(feature)}")


def _fallback_info_line(factor: dict[str, str], direction: str | None, seen: set[str]) -> str | None:
    """대체 답변의 일반 건강정보 줄. 올린(UP) 요인만, 이미 나온 문장은 빼고 (#566 팀장님 리뷰).

    대체 답변은 질문을 모르고 나가서 "담배를 피우지 않아요" 뒤에 "위험을 높입니다"가 붙거나,
    고혈압 체중과 흡연에 같은 "주요 위험요인" 문장이 두 번 나왔음. LLM에 넘기는 facts는 그대로 둠
    """
    if direction != "UP" or not factor.get("general_info"):
        return None
    new = [sentence for sentence in _SENTENCE_END.split(factor["general_info"]) if sentence not in seen]
    if not new:
        return None
    seen.update(new)
    return f"{' '.join(new)} (출처: {factor['general_info_source']})"


class RiskExplainArgs(ToolArgs):
    # 사용자는 ctx에서 받음 (IN-4). 없으면 두 질환 다 한 번에 (같은 Tool을 두 번 부르면 공통 틀이 앞 결과를 덮어서)
    disease: Literal["DIABETES", "HYPERTENSION"] | None = None


def _row(latest: dict[str, Any], disease: str, method: str) -> dict[str, Any] | None:
    return next((p for p in latest["predictions"] if p["disease"] == disease and p["method"] == method), None)


def _criteria_level(latest: dict[str, Any], disease: str) -> str | None:
    """그 질환 검진 기준표 단계. checkup_bands가 null(1년 넘은 검진)이면 행이 있어도 안 씀 (view.ts criteriaOf)."""
    if not latest.get("checkup_bands"):
        return None
    row = _row(latest, disease, "CHECKUP_CRITERIA")
    return row["level"] if row else None


def _sentences(lines: list[str]) -> list[str]:
    """화면 줄(마침표 없음) → 답에 붙일 문장."""
    return [f"{line}." for line in lines]


def _general_checkup(latest: dict[str, Any]) -> list[str]:
    """나이 범위 밖 일반 안내의 검진 카드 줄 (view.ts generalCheckup). 고혈압 → 당뇨 줄, 한 질환이라도 권유면 끝에 권유."""
    bands = latest.get("checkup_bands")
    lines = [line for disease in DISEASE_ORDER for line in checkup_lines(disease, bands)]
    if not lines:
        return []
    advice = any(
        shows_checkup_advice(disease, _criteria_level(latest, disease), None, bands) for disease in DISEASE_ORDER
    )
    return _sentences(lines) + ([f"{CHECKUP_ADVICE}."] if advice else [])


def _factor_rows(disease: str, detail: dict[str, Any]) -> list[tuple[dict[str, str], str]]:
    """화면에 보이는 요인 줄(facts, 최대 3개)과 그 요인의 5-3 방향. 방향은 facts에 안 넣음 (RiskExplainResult)."""
    rows: list[tuple[dict[str, str], str]] = []
    for factor in detail.get("factors") or []:
        text = factor_text(factor["feature"], factor["direction"], factor.get("years"), detail.get("model_version"))
        if text is None:
            continue
        line = {"text": text}
        years = years_text(factor.get("years"))
        if years is not None:
            line["years"] = years
        # "왜 올려?"에 이유 없이 "직접 올린다고 말하기 어려워요"로 답하지 않게 일반 건강정보를 같이 (12/21).
        # 내 점수의 원인이라는 뜻은 아님 → 프롬프트(chatbot_answer.txt)가 단정하지 않게 함
        info = general_info(disease, factor["feature"])
        if info is not None:
            line["general_info"] = info["text"]
            line["general_info_source"] = info["title"]
        rows.append((line, factor["direction"]))
    return rows[:FACTOR_LIMIT]


def factor_directions(disease: str, detail: dict[str, Any]) -> tuple[str, ...]:
    """facts 요인 줄과 같은 순서의 방향 (대체 답변 전용)."""
    return tuple(direction for _, direction in _factor_rows(disease, detail))


def disease_facts(
    disease: str, detail: dict[str, Any], checkup_level: str | None, bands: dict[str, Any] | None
) -> dict[str, Any]:
    """질환 하나의 facts. 화면 질환 카드, 요인 카드, 지난번 비교 줄과 같은 글만."""
    level = detail["level"]
    facts: dict[str, Any] = {
        "disease": DISEASE_LABEL[disease],
        # 점수 이름 (12/14 "위험도" 대신, 화면과 같은 글). LLM이 "위험도"라고 하지 않고 이 이름을 쓰게 같이 넘김
        "index_name": INDEX_NAME_BY_DISEASE[disease],
        "level": level,
        "level_label": LEVEL_LABEL[level],
        "level_message": level_message(level, checkup_level),
    }
    age = health_age_text(detail.get("health_age"))
    if age is not None:
        facts["health_age"], facts["health_age_compare"] = age
    note = low_but_older_note(level, detail.get("health_age"))
    if note is not None:  # "낮음인데 왜 50대야?"에 답할 이유 (화면 카드와 같은 글, 12/22)
        facts["health_age_note"] = note

    factors = [line for line, _ in _factor_rows(disease, detail)]
    if factors:
        facts["factors"] = factors

    # 오르내림은 change가 UP, DOWN일 때만 달라진 응답과 같이 (REQ-NFR-003, 화면 S-09와 같은 기준). SAME, null이면 안 넣음.
    # 둘을 따로 넘기면 하이쿠가 "낮아졌어요"만 골라 말해서(12/14 운영 확인) 화면처럼 한 문장으로 묶음
    change = (detail.get("previous") or {}).get("change")
    if change in ("UP", "DOWN"):
        facts["change"] = change
        changed = [
            changed_input_text(item["feature"], item["before"], item["after"])
            for item in detail.get("changed_inputs") or []
        ]
        inputs = [line for line in changed if line is not None]
        title = change_title(change)
        facts["change_text"] = f"{title} 달라진 응답: {', '.join(inputs)}" if inputs else title

    # 검진 날짜는 검진 줄 앞에만 붙임. facts 맨 위에 따로 두면 LLM이 "검진 기준으로 관리 지수는 높음"처럼
    # 설문으로 계산한 관리 지수에 날짜를 붙여 말함 (12/15 운영 확인). 화면도 검진 줄 바로 위에 날짜 (labels.ts checkupHeading)
    lines = checkup_lines(disease, bands)
    if lines:
        checked_on = (bands or {}).get("checked_on")
        prefix = f"{checkup_date_text(checked_on)} 검진 수치 기준으로 " if checked_on else ""
        facts["checkup_lines"] = [f"{prefix}{line}" for line in lines]
    if shows_checkup_advice(disease, checkup_level, level, bands):
        facts["checkup_advice"] = CHECKUP_ADVICE
    return facts


def _health_age_lines(item: dict[str, Any]) -> list[str]:
    """대체 답변의 건강 나이 줄. 지수는 낮음인데 건강 나이가 높으면 이유 한 줄도 (health_age_note)."""
    if not item.get("health_age"):
        return []
    lines = [f"건강 나이는 {item['health_age']}이고, {item['health_age_compare']}."]
    if item.get("health_age_note"):
        lines.append(f"{item['health_age_note']}.")
    return lines


def _managed_checkup(latest: dict[str, Any], disease: str) -> list[str]:
    """관리 중 질환의 검진 줄. 화면 관리 중 카드도 검진 줄은 보여 줌, 병원 권유는 없음 (DiseaseCard.tsx MANAGED).
    혈압 매우 높음의 진료 권고가 빠지지 않게 (#384 리뷰 대조)."""
    return _sentences(checkup_lines(disease, latest.get("checkup_bands")))


def _skipped_facts(latest: dict[str, Any]) -> dict[str, Any]:
    """임신 중, 나이 범위 밖. 나이 범위 밖은 화면처럼 검진 줄도 (임신 중은 화면에 검진 카드 없음, api.md 5-1)."""
    skipped = latest["skipped_reason"]
    general = _general_checkup(latest) if skipped == "AGE_OUT_OF_RANGE" else []
    return {"lines": [NO_DATA_TEXT[skipped], *general]} if general else {}


async def _collect(
    service: PredictionQueryService, user: User, latest: dict[str, Any], diseases: list[str]
) -> tuple[list[dict[str, Any]], list[tuple[str, ...]], list[tuple[str, NoDataReason]]]:
    """질환마다 결과 facts 한 칸과 그 요인 방향(대체 답변 전용), 또는 결과가 없는 이유."""
    items: list[dict[str, Any]] = []
    directions: list[tuple[str, ...]] = []
    missing: list[tuple[str, NoDataReason]] = []
    for disease in diseases:
        if disease in latest["managed_diseases"]:
            missing.append((disease, "MANAGED_DISEASE"))
            continue
        model_row = _row(latest, disease, "MODEL")
        if model_row is None:
            missing.append((disease, "PREDICTION_MISSING"))
            continue
        detail = await service.get_detail(user, model_row["id"])
        items.append(disease_facts(disease, detail, _criteria_level(latest, disease), latest.get("checkup_bands")))
        directions.append(factor_directions(disease, detail))
    return items, directions, missing


def _missing_lines(latest: dict[str, Any], missing: list[tuple[str, NoDataReason]]) -> list[str]:
    """결과가 없는 질환마다 한 줄 + 관리 중이면 그 질환 검진 줄."""
    lines: list[str] = []
    for disease, reason in missing:
        lines.append(not_shown_text(disease, reason))
        if reason == "MANAGED_DISEASE":
            lines += _managed_checkup(latest, disease)
    return lines


def _no_result_lines(latest: dict[str, Any], missing: list[tuple[str, NoDataReason]]) -> list[str]:
    """결과 있는 질환이 0개일 때 답 줄 (fallback_text가 씀, LLM에는 안 감).

    이유가 하나면 화면과 같은 문장 한 번(+ 관리 중 검진 줄). 질환마다 이유가 다르면 질환별 문장.
    예측 실패의 다시 계산 안내는 화면이 FAILED(예측 0개, 관리 중 0개)일 때만, 그래야 다시 계산 버튼이 있음
    (view.ts buildPredictionView, #384 CodeRabbit). 아니면 질환별 문장("이번에는 관리 지수 결과를 만들지 못했어요.")
    """
    reasons = {reason for _, reason in missing}
    reason = missing[0][1]
    can_retry = not latest["predictions"] and not latest["managed_diseases"]
    if len(reasons) > 1 or (reason == "PREDICTION_MISSING" and not can_retry):
        return _missing_lines(latest, missing)
    if reason == "MANAGED_DISEASE":
        return [NO_DATA_TEXT[reason], *(line for disease, _ in missing for line in _managed_checkup(latest, disease))]
    return [NO_DATA_TEXT[reason]]


def _ok_facts(items: list[dict[str, Any]], not_counted: list[str]) -> dict[str, Any]:
    facts: dict[str, Any] = {"diseases": items}
    # 공통 틀이 LLM 검사 뒤 답 끝에 그대로 붙이는 줄: 결과가 없는 질환 줄 + 출처 한 줄 (결과 화면과 같게, 12/14).
    # 출처는 LLM이 바꿔 쓰지 않게 facts가 아니라 여기에 둠
    facts["not_counted"] = [*not_counted, f"{KNHANES_SOURCE_NOTICE}."]
    return facts


class RiskExplainTool:
    # 공통 틀이 이 이름일 때만 "위험도", INDEX_NAME(관리 지수), "위험 단계", "건강 나이"를 풀어 줌
    name: ClassVar[str] = "risk_explain"
    description: ClassVar[str] = (
        f"설문으로 계산한 {INDEX_NAME_BY_DISEASE['DIABETES']}(당뇨), {INDEX_NAME_BY_DISEASE['HYPERTENSION']}(고혈압) "
        "결과를 결과 화면과 같은 문장으로 돌려줘요. "
        "사용자가 '위험도'라고 물어도 이 Tool이에요. "
        "단계, 건강 나이, 영향을 준 요인, 지난번보다 높아졌는지 낮아졌는지, 검진 줄이 들어 있어요. "
        f"예 : '나 당뇨일 가능성 있어?', '내 {INDEX_NAME} 왜 높게 나왔어?', '내 위험도 왜 높게 나왔어?' "
        "한 질환만 물으면 disease를 고르고, 둘 다 물으면 disease 없이 한 번만 불러요. "
        "주간 기록(혈압, 걸음 수)은 record_review, 오늘 추천은 daily_action, 챌린지는 challenge_progress, "
        "설문에 뭐라고 답했는지는 survey_answers로 가요. "
        "level : LOW 낮음, CAUTION 주의, HIGH 높음. "
        "change : UP 지난번보다 높아짐, DOWN 낮아짐. change가 없으면 오르내림을 말하지 않고, "
        "말할 땐 change_text 문장(오르내림과 달라진 응답)을 줄이지 말고 같이 말해요. "
        "factors의 years는 같은 성별 평균인 사람보다 건강 나이를 더하거나 빼는 구간이에요. "
        "factors의 general_info는 그 요인에 대한 질병관리청 일반 건강정보예요. "
        "점수 숫자나 확률은 없으니 말하지 않아요"
    )
    args_model: ClassVar[type[ToolArgs]] = RiskExplainArgs
    # 개인 판정, 앞날 예측 말 (12/11 법률 검토: 개인 판정 문구 불가, 점수 숫자도 안 넘김)
    # "위험도": 12/14 이름을 관리 지수로 바꿈(복지부 가이드라인 20쪽). 답에 나오면 화면과 같은 대체 문장으로
    forbidden_phrases: ClassVar[tuple[str, ...]] = ("확률", "걸릴", "위험도")

    async def run(self, ctx: ToolContext, args: RiskExplainArgs) -> ToolResult:
        user = await User.get(id=ctx.user_id)
        service = PredictionQueryService()
        try:
            latest = await service.get_latest(user)
        except HTTPException as error:
            if error.status_code == status.HTTP_404_NOT_FOUND:  # 설문 없음 (5-2)
                return ToolResult(self.name, "no_data", reason="NO_SURVEY")
            raise
        if latest["skipped_reason"]:  # 임신 중, 나이 범위 밖 → 두 질환 다 예측 안 함
            return ToolResult(self.name, "no_data", _skipped_facts(latest), reason=latest["skipped_reason"])

        diseases: list[str] = [args.disease] if args.disease else list(DISEASE_ORDER)
        items, directions, missing = await _collect(service, user, latest, diseases)
        if not items:
            return ToolResult(self.name, "no_data", {"lines": _no_result_lines(latest, missing)}, reason=missing[0][1])
        facts = _ok_facts(items, _missing_lines(latest, missing))
        return RiskExplainResult(self.name, "ok", facts, factor_directions=tuple(directions))

    def fallback_text(self, result: ToolResult) -> str:
        if result.status == "no_data":
            if result.facts.get("lines"):
                return "\n".join(result.facts["lines"])
            return NO_DATA_TEXT[str(result.reason)]  # 설문 없음, 임신 중, 검진 줄 없는 나이 범위 밖
        lines: list[str] = []
        seen_info: set[str] = set()  # 이미 넣은 질병관리청 문장 (두 질환에 걸쳐 한 번씩)
        # 방향이 없으면(다른 곳에서 만든 ToolResult) 일반 건강정보를 안 붙임: 낮춘 요인에 "위험을 높입니다"가 붙는 것보다 나음
        directions = result.factor_directions if isinstance(result, RiskExplainResult) else ()
        for index, item in enumerate(result.facts["diseases"]):
            item_directions = directions[index] if index < len(directions) else ()
            lines.append(f"{item['index_name']}는 '{item['level_label']}' 단계예요. {item['level_message']}.")
            change_text = item.get("change_text")
            if change_text:  # "지난번보다 올랐어?"에 대체 답변이 나가도 오르내림은 답하게 (12/14 운영 확인)
                lines.append(change_text if change_text.endswith(".") else f"{change_text}.")
            # 건강 나이, 요인도 description이 약속한 질문이라 대체 답변에 같이 (12/14, 화면 카드와 같은 글)
            lines += _health_age_lines(item)
            for position, factor in enumerate(item.get("factors", [])):
                years = factor.get("years")
                lines.append(f"{factor['text']} (건강 나이 {years})." if years else f"{factor['text']}.")
                # "왜" 질문에 대체 답변이 나가도 이유가 빠지지 않게 (12/21)
                direction = item_directions[position] if position < len(item_directions) else None
                info_line = _fallback_info_line(factor, direction, seen_info)
                if info_line is not None:
                    lines.append(info_line)
            lines += _sentences(item.get("checkup_lines", []))
            if item.get("checkup_advice"):  # 화면처럼 검진 줄 뒤에 (#384 CodeRabbit)
                lines.append(f"{item['checkup_advice']}.")
        if seen_info:  # 두 질환의 질병관리청 문장을 다 덮게 맨 끝 문장 바로 앞에 한 번 (#566 팀장님 리뷰)
            lines.append(GENERAL_INFO_NOTICE)
        lines.append("자세한 내용은 결과 화면에서 볼 수 있어요.")
        return "\n".join(lines)


TOOLS[RiskExplainTool.name] = RiskExplainTool()
