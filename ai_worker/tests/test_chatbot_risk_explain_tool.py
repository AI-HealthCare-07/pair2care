"""위험도 설명 Tool (ai_worker/chatbot/tools/risk_explain.py). DB 없이 5-2, 5-3 조회 함수를 바꿔치기해서 확인함.

조회 응답 모양은 api.md 5-2, 5-3 예시와 같게 만듦 (가상 값).
"""

import json
from datetime import date, datetime
from types import SimpleNamespace
from typing import Any
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from ai_worker.chatbot.tool_base import ToolContext, ToolResult
from ai_worker.chatbot.tools.risk_explain import RiskExplainArgs, RiskExplainTool
from app.services.prediction.display_text import HIGH_MESSAGE_WITH_NORMAL_CHECKUP, NO_DATA_TEXT

MODULE = "ai_worker.chatbot.tools.risk_explain"
CTX = ToolContext(user_id=7, today=date(2026, 12, 12), now=datetime(2026, 12, 12, 9, 0))
# 공통 틀 공통 금지어 (#380 answer_check COMMON_FORBIDDEN과 같은 목록). LLM에 넘기는 facts에 있으면 따라 쓰다 막힘
COMMON_FORBIDDEN = ("진단", "처방", "치료", "복용", "약을", "발병", "때문에")


def model_row(disease: str, row_id: int, level: str = "CAUTION") -> dict[str, Any]:
    return {"id": row_id, "disease": disease, "method": "MODEL", "score": 34, "level": level}


def criteria_row(disease: str, level: str) -> dict[str, Any]:
    return {"id": 90, "disease": disease, "method": "CHECKUP_CRITERIA", "score": None, "level": level}


def latest(
    predictions: list[dict[str, Any]] | None = None,
    managed: list[str] | None = None,
    skipped: str | None = None,
    bands: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "health_profile_id": 31,
        "predictions": predictions
        if predictions is not None
        else [model_row("DIABETES", 51), model_row("HYPERTENSION", 52)],
        "managed_diseases": managed or [],
        "skipped_reason": skipped,
        "metabolic_syndrome": None,
        "checkup_bands": bands,
    }


def detail(row_id: int, level: str = "CAUTION", **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": row_id,
        "method": "MODEL",
        "score": 34,
        "level": level,
        "factors": [
            {"feature": "bmi", "direction": "UP", "years": 5},
            {"feature": "father_diabetes_history", "direction": "UP", "years": 5},
            {"feature": "alcohol_frequency", "direction": "DOWN", "years": None},
            {"feature": "smoking_current", "direction": "UP", "years": 1},
        ],
        "model_version": "diabetes_risk:v2",
        "changed_inputs": None,
        "previous": None,
        "health_age": {"decade": 50, "actual_age": 45, "out_of_range": None},
    }
    body.update(overrides)
    return body


class RiskExplainToolTests(IsolatedAsyncioTestCase):
    async def run_tool(
        self,
        latest_body: dict[str, Any] | Exception,
        details: dict[int, dict[str, Any]] | None = None,
        disease: str | None = None,
    ) -> ToolResult:
        get_latest = (
            AsyncMock(side_effect=latest_body)
            if isinstance(latest_body, Exception)
            else AsyncMock(return_value=latest_body)
        )
        details = details or {51: detail(51), 52: detail(52)}
        get_detail = AsyncMock(side_effect=lambda _user, row_id: details[row_id])
        with (
            patch(f"{MODULE}.User.get", AsyncMock(return_value=SimpleNamespace(id=CTX.user_id))),
            patch(f"{MODULE}.PredictionQueryService.get_latest", get_latest),
            patch(f"{MODULE}.PredictionQueryService.get_detail", get_detail),
        ):
            return await RiskExplainTool().run(CTX, RiskExplainArgs(disease=disease))

    async def test_no_survey_is_no_data(self) -> None:
        result = await self.run_tool(HTTPException(404, "아직 설문 기록이 없어요."))
        self.assertEqual((result.status, result.reason), ("no_data", "NO_SURVEY"))

    async def test_other_http_errors_are_raised(self) -> None:
        # 404 말고는 숨기지 않고 올림 (재시도, 실패 기록은 공통 틀, 계약 문서 4절 8번)
        with self.assertRaises(HTTPException):
            await self.run_tool(HTTPException(503, "x"))

    async def test_pregnant_and_age_out_of_range_are_no_data(self) -> None:
        for reason in ("PREGNANT", "AGE_OUT_OF_RANGE"):
            result = await self.run_tool(latest(predictions=[], skipped=reason))
            self.assertEqual((result.status, result.reason), ("no_data", reason))

    async def test_asked_disease_is_managed(self) -> None:
        body = latest(predictions=[model_row("DIABETES", 51)], managed=["HYPERTENSION"])
        result = await self.run_tool(body, disease="HYPERTENSION")
        self.assertEqual((result.status, result.reason), ("no_data", "MANAGED_DISEASE"))
        self.assertEqual(RiskExplainTool().fallback_text(result), NO_DATA_TEXT["MANAGED_DISEASE"])

    async def test_both_managed_uses_screen_sentence_once(self) -> None:
        result = await self.run_tool(latest(predictions=[], managed=["DIABETES", "HYPERTENSION"]))
        self.assertEqual((result.status, result.reason), ("no_data", "MANAGED_DISEASE"))
        self.assertEqual(RiskExplainTool().fallback_text(result), NO_DATA_TEXT["MANAGED_DISEASE"])

    async def test_missing_model_row_is_prediction_missing(self) -> None:
        result = await self.run_tool(latest(predictions=[]))
        self.assertEqual((result.status, result.reason), ("no_data", "PREDICTION_MISSING"))
        self.assertEqual(RiskExplainTool().fallback_text(result), NO_DATA_TEXT["PREDICTION_MISSING"])

    async def test_managed_and_missing_name_each_disease(self) -> None:
        # 두 질환 이유가 다르면 질환마다 한 줄 (진단받은 분께 "결과를 못 만들었어요"만 나가지 않게)
        result = await self.run_tool(latest(predictions=[], managed=["HYPERTENSION"]))
        text = RiskExplainTool().fallback_text(result)
        self.assertIn("당뇨는 이번에는 위험도 결과를 만들지 못했어요.", text)
        self.assertIn("고혈압은 이미 진단받은 질환이라", text)

    async def test_one_managed_other_ok_puts_managed_line_in_not_counted(self) -> None:
        body = latest(predictions=[model_row("DIABETES", 51)], managed=["HYPERTENSION"])
        result = await self.run_tool(body)
        self.assertEqual(result.status, "ok")
        self.assertEqual([item["disease"] for item in result.facts["diseases"]], ["당뇨"])
        self.assertEqual(len(result.facts["not_counted"]), 1)
        self.assertTrue(result.facts["not_counted"][0].startswith("고혈압은 이미 진단받은 질환이라"))

    async def test_ok_facts_are_screen_sentences(self) -> None:
        result = await self.run_tool(latest(), disease="DIABETES")
        self.assertEqual(result.status, "ok")
        (item,) = result.facts["diseases"]
        self.assertEqual(item["disease"], "당뇨")
        self.assertEqual((item["level"], item["level_label"]), ("CAUTION", "주의"))
        self.assertEqual(item["level_message"], "생활습관을 조금씩 바꿔 보면 좋아요")
        self.assertEqual((item["health_age"], item["health_age_compare"]), ("50대 수준", "실제 나이보다 높게 나왔어요"))
        # 요인은 화면처럼 최대 3개, years가 없으면 구간 없이 문장만
        self.assertEqual(
            item["factors"],
            [
                {"text": "체중(BMI)이 같은 성별 평균보다 높아요", "years": "+5~9살"},
                {"text": "아버지 가족력이 있어요", "years": "+5~9살"},
                {"text": "술 마시는 횟수가 평균보다 적어요"},
            ],
        )
        for key in ("change", "changed_inputs", "checkup_lines", "checkup_advice"):
            self.assertNotIn(key, item)
        self.assertNotIn("checkup_date", result.facts)
        self.assertNotIn("not_counted", result.facts)

    async def test_score_age_and_user_never_reach_facts(self) -> None:
        # 점수 숫자는 안 넘김 (12/12 성은: 화면에 숫자 없음, 통계 문구 팀 결정 전). 실제 나이, user_id도 안 넘김
        result = await self.run_tool(latest())
        dumped = json.dumps(result.facts, ensure_ascii=False)
        for key in ("score", "probability", "actual_age", "user_id", "model_version", "id"):
            self.assertNotIn(f'"{key}"', dumped)
        self.assertNotIn("34", dumped)
        self.assertNotIn("45", dumped)

    async def test_facts_for_llm_have_no_common_forbidden_words(self) -> None:
        # not_counted는 공통 틀이 검사 뒤에 붙이고 LLM에 쓰지 말라고 해서 뺌. 나머지에 금지어가 있으면 LLM이 따라 쓰다 막힘
        bands = {
            "checked_on": "2026-05-10",
            "blood_pressure": {"band": "SEVERE", "systolic_bp": "SEVERE", "diastolic_bp": "HIGH"},
            "fasting_glucose": "HIGH",
            "hba1c": "PRE",
        }
        body = latest(
            predictions=[model_row("DIABETES", 51), criteria_row("DIABETES", "HIGH")],
            managed=["HYPERTENSION"],
            bands=bands,
        )
        result = await self.run_tool(body)
        for_llm = json.dumps({k: v for k, v in result.facts.items() if k != "not_counted"}, ensure_ascii=False)
        for word in COMMON_FORBIDDEN:
            self.assertNotIn(word, for_llm)

    async def test_change_up_or_down_comes_with_changed_inputs(self) -> None:
        changed = [{"feature": "weight_kg", "before": 80.0, "after": 78.2, "direction": "DOWN"}]
        previous = {"id": 40, "score": 37, "level": "CAUTION", "comparable_score": 36, "change": "DOWN"}
        details = {51: detail(51, changed_inputs=changed, previous=previous), 52: detail(52)}
        result = await self.run_tool(latest(), details, disease="DIABETES")
        (item,) = result.facts["diseases"]
        self.assertEqual(item["change"], "DOWN")
        self.assertEqual(item["change_title"], "지난번보다 위험도가 낮아졌어요.")
        self.assertEqual(item["changed_inputs"], ["체중 80 → 78.2kg"])
        self.assertNotIn("37", json.dumps(result.facts))  # 지난 점수도 안 넘김

    async def test_same_or_unknown_change_is_not_said(self) -> None:
        # SAME이나 null이면 오르내림을 말하지 않음 (REQ-NFR-003, 화면 S-09와 같은 기준)
        for change in ("SAME", None):
            previous = {"id": 40, "score": 34, "level": "CAUTION", "comparable_score": 34, "change": change}
            changed = [{"feature": "weight_kg", "before": 80.0, "after": 80.5, "direction": "UP"}]
            details = {51: detail(51, changed_inputs=changed, previous=previous), 52: detail(52)}
            result = await self.run_tool(latest(), details, disease="DIABETES")
            (item,) = result.facts["diseases"]
            for key in ("change", "change_title", "changed_inputs"):
                self.assertNotIn(key, item)

    async def test_checkup_lines_and_level_message_follow_screen(self) -> None:
        # 모델 HIGH + 그 질환 검진 정상(LOW)이면 단계 한 줄이 바뀜 (view.ts levelMessage). 검진 줄은 그 질환 것만, 날짜는 한국어로
        bands = {
            "checked_on": "2026-05-10",
            "blood_pressure": {"band": "NORMAL", "systolic_bp": "NORMAL", "diastolic_bp": "NORMAL"},
            "fasting_glucose": "PRE",
            "hba1c": None,
        }
        body = latest(
            predictions=[
                model_row("DIABETES", 51, "CAUTION"),
                criteria_row("DIABETES", "CAUTION"),
                model_row("HYPERTENSION", 52, "HIGH"),
                criteria_row("HYPERTENSION", "LOW"),
            ],
            bands=bands,
        )
        result = await self.run_tool(body, {51: detail(51, "CAUTION"), 52: detail(52, "HIGH")})
        diabetes, hypertension = result.facts["diseases"]
        self.assertEqual(diabetes["checkup_lines"], ["공복혈당은 당뇨 전단계 범위예요"])
        self.assertEqual(diabetes["checkup_advice"], "보건소나 병원에서 한 번 확인해 보길 권해요")
        self.assertEqual(hypertension["level_message"], HIGH_MESSAGE_WITH_NORMAL_CHECKUP)
        self.assertEqual(hypertension["checkup_lines"], ["혈압은 정상 범위예요"])
        self.assertNotIn("checkup_advice", hypertension)
        self.assertEqual(result.facts["checkup_date"], "2026년 5월 10일")

    async def test_fallback_text_for_ok(self) -> None:
        bands = {
            "checked_on": "2026-05-10",
            "blood_pressure": {"band": "SEVERE", "systolic_bp": "SEVERE", "diastolic_bp": None},
        }
        body = latest(bands=bands)
        result = await self.run_tool(body, {51: detail(51, "LOW"), 52: detail(52, "HIGH")})
        text = RiskExplainTool().fallback_text(result)
        self.assertIn("당뇨 위험도는 '낮음' 단계예요. 상대적으로 낮은 편이에요.", text)
        self.assertIn("고혈압 위험도는 '높음' 단계예요.", text)
        self.assertIn("수축기 혈압이 매우 높아요. 가능한 빨리 진료를 받아 보세요.", text)  # 안전 문장은 기본 문장에도
        self.assertTrue(text.endswith("자세한 내용은 결과 화면에서 볼 수 있어요."))


def test_args_allow_only_two_diseases_and_no_user() -> None:
    assert RiskExplainArgs().disease is None
    with pytest.raises(ValidationError):
        RiskExplainArgs(disease="CANCER")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        RiskExplainArgs.model_validate({"user_id": 2})  # 모르는 키 거절 (IN-4)


def test_tool_shape() -> None:
    tool = RiskExplainTool()
    assert tool.name == "risk_explain"  # 공통 틀이 이 이름일 때만 위험도 말을 풀어 줌
    assert "disease 없이 한 번" in tool.description  # 같은 Tool 두 번이면 앞 결과가 덮여서


def test_tools_package_import_registers_risk_explain() -> None:
    # 새 프로세스에서 tools 패키지만 불러와도 등록되는지 (공통 틀이 쓰는 경로)
    import subprocess
    import sys

    code = (
        "import ai_worker.chatbot.tools; from ai_worker.chatbot.tool_base import TOOLS; assert 'risk_explain' in TOOLS"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
