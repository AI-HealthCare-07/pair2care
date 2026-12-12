"""위험도 설명 Tool (장성은). 예측 결과 화면(S-09)과 같은 문장을 facts로 돌려줌 (계약 문서 6절).

조회는 5-2, 5-3 API와 같은 함수(PredictionQueryService.get_latest, get_detail)를 그대로 부르고, 문장은 화면 문구
서버 사본(app/services/prediction/display_text.py)만 씀 → 화면과 다른 말을 하지 않게.
넘기는 것 = 질환 이름, 단계(코드와 글자), 단계 한 줄, 건강 나이(10살 단위 글), 영향을 준 요인 문장과 구간(최대 3개),
            지난번보다 높아짐, 낮아짐과 달라진 응답(change가 UP, DOWN일 때만), 검진 줄, 병원 권유, 검진 날짜
안 넘기는 것 = 점수 숫자(화면에 숫자가 안 보이고 통계 문구가 팀 결정 전, 12/12 성은), 검진 수치 원값, 실제 나이,
              건강 나이 계산값, 계수, 확률, user_id
"""

from typing import Any, ClassVar, Final, Literal

from fastapi import HTTPException, status

from ai_worker.chatbot.tool_base import TOOLS, NoDataReason, ToolArgs, ToolContext, ToolResult
from app.models.users import User
from app.services.prediction.display_text import (
    CHECKUP_ADVICE,
    DISEASE_LABEL,
    LEVEL_LABEL,
    NO_DATA_TEXT,
    change_title,
    changed_input_text,
    checkup_date_text,
    checkup_lines,
    factor_text,
    health_age_text,
    level_message,
    not_shown_text,
    shows_checkup_advice,
    years_text,
)
from app.services.prediction.service import PredictionQueryService

DISEASE_ORDER: Final = ("DIABETES", "HYPERTENSION")  # 화면 카드 순서
FACTOR_LIMIT: Final = 3  # 화면 요인 카드와 같게 (view.ts factorLines)


class RiskExplainArgs(ToolArgs):
    # 사용자는 ctx에서 받음 (IN-4). 없으면 두 질환 다 한 번에 (같은 Tool을 두 번 부르면 공통 틀이 앞 결과를 덮어서)
    disease: Literal["DIABETES", "HYPERTENSION"] | None = None


def _row(latest: dict[str, Any], disease: str, method: str) -> dict[str, Any] | None:
    return next((p for p in latest["predictions"] if p["disease"] == disease and p["method"] == method), None)


def disease_facts(
    disease: str, detail: dict[str, Any], checkup_level: str | None, bands: dict[str, Any] | None
) -> dict[str, Any]:
    """질환 하나의 facts. 화면 질환 카드, 요인 카드, 지난번 비교 줄과 같은 글만."""
    level = detail["level"]
    facts: dict[str, Any] = {
        "disease": DISEASE_LABEL[disease],
        "level": level,
        "level_label": LEVEL_LABEL[level],
        "level_message": level_message(level, checkup_level),
    }
    age = health_age_text(detail.get("health_age"))
    if age is not None:
        facts["health_age"], facts["health_age_compare"] = age

    factors: list[dict[str, str]] = []
    for factor in detail.get("factors") or []:
        text = factor_text(factor["feature"], factor["direction"], factor.get("years"))
        if text is None:
            continue
        line = {"text": text}
        years = years_text(factor.get("years"))
        if years is not None:
            line["years"] = years
        factors.append(line)
    if factors:
        facts["factors"] = factors[:FACTOR_LIMIT]

    # 오르내림은 change가 UP, DOWN일 때만 달라진 응답과 같이 (REQ-NFR-003, 화면 S-09와 같은 기준). SAME, null이면 안 넣음
    change = (detail.get("previous") or {}).get("change")
    if change in ("UP", "DOWN"):
        facts["change"] = change
        facts["change_title"] = change_title(change)
        changed = [
            changed_input_text(item["feature"], item["before"], item["after"])
            for item in detail.get("changed_inputs") or []
        ]
        facts["changed_inputs"] = [line for line in changed if line is not None]

    lines = checkup_lines(disease, bands)
    if lines:
        facts["checkup_lines"] = lines
    if shows_checkup_advice(disease, checkup_level, level, bands):
        facts["checkup_advice"] = CHECKUP_ADVICE
    return facts


class RiskExplainTool:
    name: ClassVar[str] = "risk_explain"  # 공통 틀이 이 이름일 때만 "위험도", "위험 단계", "건강 나이"를 풀어 줌
    description: ClassVar[str] = (
        "설문으로 계산한 당뇨, 고혈압 위험도 결과를 결과 화면과 같은 문장으로 돌려줘요. "
        "단계, 건강 나이, 영향을 준 요인, 지난번보다 높아졌는지 낮아졌는지, 검진 줄이 들어 있어요. "
        "예 : '나 당뇨일 가능성 있어?', '내 위험도 왜 높게 나왔어?' "
        "한 질환만 물으면 disease를 고르고, 둘 다 물으면 disease 없이 한 번만 불러요. "
        "주간 기록(혈압, 걸음 수)은 record_review, 오늘 추천은 daily_action, 챌린지는 challenge_progress로 가요. "
        "level : LOW 낮음, CAUTION 주의, HIGH 높음. "
        "change : UP 지난번보다 높아짐, DOWN 낮아짐. change가 없으면 오르내림을 말하지 않고, "
        "말할 땐 changed_inputs(달라진 응답)를 같이 말해요. "
        "factors의 years는 같은 성별 평균인 사람보다 건강 나이를 더하거나 빼는 구간이에요. "
        "점수 숫자나 확률은 없으니 말하지 않아요"
    )
    args_model: ClassVar[type[ToolArgs]] = RiskExplainArgs
    # 개인 판정, 앞날 예측 말 (12/11 법률 검토: 개인 판정 문구 불가, 점수 숫자도 안 넘김)
    forbidden_phrases: ClassVar[tuple[str, ...]] = ("확률", "걸릴")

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
            return ToolResult(self.name, "no_data", reason=latest["skipped_reason"])

        bands = latest.get("checkup_bands")
        diseases = [args.disease] if args.disease else list(DISEASE_ORDER)
        items: list[dict[str, Any]] = []
        missing: list[tuple[str, NoDataReason]] = []  # 결과가 없는 질환과 이유
        for disease in diseases:
            if disease in latest["managed_diseases"]:
                missing.append((disease, "MANAGED_DISEASE"))
                continue
            model_row = _row(latest, disease, "MODEL")
            if model_row is None:
                missing.append((disease, "PREDICTION_MISSING"))
                continue
            detail = await service.get_detail(user, model_row["id"])
            criteria_row = _row(latest, disease, "CHECKUP_CRITERIA")
            checkup_level = criteria_row["level"] if criteria_row else None
            items.append(disease_facts(disease, detail, checkup_level, bands))

        lines = [not_shown_text(disease, reason) for disease, reason in missing]
        if not items:
            reasons = {reason for _, reason in missing}
            # 이유가 하나면 화면과 같은 문장, 질환마다 다르면 질환별 문장 (fallback_text가 씀, LLM에는 안 감)
            no_data_facts = {} if len(reasons) == 1 else {"lines": lines}
            return ToolResult(self.name, "no_data", no_data_facts, reason=missing[0][1])

        facts: dict[str, Any] = {"diseases": items}
        if any("checkup_lines" in item for item in items) and bands and bands.get("checked_on"):
            facts["checkup_date"] = checkup_date_text(bands["checked_on"])
        if lines:
            facts["not_counted"] = lines  # 결과가 없는 질환 한 줄. 공통 틀이 답 끝에 붙임
        return ToolResult(self.name, "ok", facts)

    def fallback_text(self, result: ToolResult) -> str:
        if result.status == "no_data":
            if result.facts.get("lines"):
                return "\n".join(result.facts["lines"])
            return NO_DATA_TEXT[str(result.reason)]
        lines: list[str] = []
        for item in result.facts["diseases"]:
            lines.append(f"{item['disease']} 위험도는 '{item['level_label']}' 단계예요. {item['level_message']}.")
            lines += [f"{line}." for line in item.get("checkup_lines", [])]
        lines.append("자세한 내용은 결과 화면에서 볼 수 있어요.")
        return "\n".join(lines)


TOOLS[RiskExplainTool.name] = RiskExplainTool()
