"""위험도 설명 Tool (ai_worker/chatbot/tools/risk_explain.py). DB 없이 5-2, 5-3 조회 함수를 바꿔치기해서 확인함.

조회 응답 모양은 api.md 5-2, 5-3 예시와 같게 만듦 (가상 값).
"""

import json
import re
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from ai_worker.chatbot.tool_base import ToolContext, ToolResult
from ai_worker.chatbot.tools.risk_explain import (
    GENERAL_INFO,
    GENERAL_INFO_NOTICE,
    RiskExplainArgs,
    RiskExplainResult,
    RiskExplainTool,
    disease_facts,
    general_info,
)
from app.services.prediction.display_text import (
    CHECKUP_ADVICE,
    HIGH_MESSAGE_WITH_NORMAL_CHECKUP,
    KNHANES_SOURCE_NOTICE,
    LEVEL_MESSAGE,
    LOW_BUT_OLDER_NOTE,
    NO_DATA_TEXT,
    changed_input_text,
)

MODULE = "ai_worker.chatbot.tools.risk_explain"
CTX = ToolContext(user_id=7, today=date(2026, 12, 12), now=datetime(2026, 12, 12, 9, 0))
# 공통 틀 공통 금지어 (#380 answer_check COMMON_FORBIDDEN과 같은 목록). LLM에 넘기는 facts에 있으면 따라 쓰다 막힘
COMMON_FORBIDDEN = ("진단", "처방", "치료", "복용", "약을", "발병", "때문에")
SOURCE_LINE = f"{KNHANES_SOURCE_NOTICE}."  # 답 끝 출처 한 줄 (labels.ts KNHANES_SOURCE_NOTICE와 같은 문장)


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


def test_smoking_factor_follows_the_row_model_version() -> None:
    # v2 행은 일반담배만 흡연으로 셌음 → 챗봇도 화면처럼 "일반담배" 문장 (#474 리뷰)
    smoking = [{"feature": "smoking_current", "direction": "DOWN", "years": -1}]
    old = disease_facts("DIABETES", detail(51, factors=smoking, model_version="diabetes_risk:v2"), None, None)
    new = disease_facts("DIABETES", detail(51, factors=smoking, model_version="diabetes_risk:v3"), None, None)
    assert old["factors"][0]["text"] == "지금 일반담배를 피우지 않아요"
    assert new["factors"][0]["text"] == "지금 담배(궐련형 전자담배 포함)를 피우지 않아요"


def test_smoking_reason_for_diabetes_is_kdca_general_info() -> None:
    # "담배가 왜 당뇨지수를 올려?"에 "직접 올린다고 말하기 어려워요"로 시작하던 문제 (12/21 팀장님 확인)
    # → 요인 줄에 질병관리청 흡연 페이지 원문 한 줄을 일반 건강정보로 같이 넘김
    smoking = [{"feature": "smoking_current", "direction": "UP", "years": 1}]
    (line,) = disease_facts("DIABETES", detail(51, factors=smoking, model_version="diabetes_risk:v3"), None, None)[
        "factors"
    ]
    assert "당뇨병 발생 위험을 높입니다" in line["general_info"]
    assert line["general_info_source"] == "질병관리청 국가건강정보포털 흡연"


def test_general_info_texts_have_no_numbers() -> None:
    # 숫자 대조(OUT-2)는 그 턴 facts의 숫자를 모두 허용함. 근거 문장에 "3.5배" 같은 집단 통계 숫자가 있으면
    # LLM이 그 숫자를 개인 수치처럼 써도 통과함 (#566 CodeRabbit) → 근거 문장은 숫자 없는 원문만 씀.
    # 당뇨 가족력은 같은 페이지 유전적 요인 칸의 숫자 없는 문장으로 (우리 모델 오즈비 1.4~1.6배와 "3.5배"가 달라 오해도 막음)
    for item in GENERAL_INFO.values():
        assert not any(char.isdigit() for char in item["text"]), item["id"]


def test_general_info_notice_has_no_forbidden_words() -> None:
    # 대체 답변 안내 문장도 공통 금지어, 위험도 Tool 금지어("확률", "걸릴", "위험도"), "때문"을 쓰지 않음
    for word in (*COMMON_FORBIDDEN, *RiskExplainTool.forbidden_phrases, "때문"):
        assert word not in GENERAL_INFO_NOTICE


def answer_prompt_line(word: str) -> str:
    prompt = (Path(__file__).parents[1] / "prompts" / "chatbot_answer.txt").read_text(encoding="utf-8")
    (line,) = [line for line in prompt.splitlines() if word in line]
    return line


def test_answer_prompt_keeps_age_words_for_health_age_only() -> None:
    # "혈당 관리 지수는 50대 수준"처럼 관리 지수를 나이로 말하던 문제 (12/22)
    line = answer_prompt_line("[health_age_compare]")
    assert "건강 나이에만 쓰는 말" in line
    assert "관리 지수가 몇 살이냐고 물어도" in line
    # 예시에 실제 값을 넣으면 Haiku가 facts 대신 예시를 베껴도 알 수 없음
    assert re.search(r"\d", line) is None
    assert not any(label in line for label in ("낮음", "주의", "높음"))


def test_answer_prompt_does_not_name_whose_record() -> None:
    # "제 기록", "제 점수"는 챗봇 자기 것처럼 들림 → 누구 것인지 빼고 말함 (#576 팀장님)
    assert "누구 것인지 빼고" in answer_prompt_line('"회원님"')
    # 프롬프트에 "내 점수"가 있으면 "제 점수를 올렸다고 단정할 수 없어요"로 따라 씀 (12/22 비교)
    assert "내 점수" not in answer_prompt_line("factors의 general_info는")


def test_answer_prompt_uses_health_age_note() -> None:
    # "두 결과를 원인과 결과로 잇지 마" 규칙이 있어서, 이유 문장은 그대로 말해도 된다고 따로 적음 (12/22)
    assert "그대로 말해" in answer_prompt_line("health_age_note")


def test_general_info_by_factor_group() -> None:
    # 당뇨 음주: 음주, 당뇨병 페이지에는 없고 "당뇨병전단계" 글에 있음. 근거가 없을 때는 챗봇이
    # "질병관리청 일반 건강정보는 제공되지 않아서"라고 틀리게 말했음 (12/22 운영 확인)
    alcohol = general_info("DIABETES", "alcohol_frequency")
    assert alcohol is not None and "음주는 특히 유의할 당뇨병의 위험요소입니다" in alcohol["text"]
    assert general_info("DIABETES", "alcohol_amount") == alcohol
    # 음주는 횟수와 양이 같은 문장, 가족력은 누구 것이든 같은 문장
    assert general_info("HYPERTENSION", "alcohol_amount") == general_info("HYPERTENSION", "alcohol_frequency")
    assert general_info("HYPERTENSION", "mother_hypertension_history") == general_info(
        "HYPERTENSION", "sibling_hypertension_history"
    )
    # 고혈압 흡연은 위험요인 목록과 "직접 원인 근거는 제한적" 문장을 같이 (모델도 오즈비 구간이 1을 걸침)
    smoking = general_info("HYPERTENSION", "smoking_current")
    assert smoking is not None and "근거는 제한적" in smoking["text"]


def test_general_info_file_is_kdca_and_has_no_blocked_words() -> None:
    # 출처는 질병관리청 국가건강정보포털만. 원문에 답 검사 금지어가 있으면 LLM이 옮겨 쓰다 막힘 (OUT-4)
    # 흡연 페이지의 "2형 당뇨병 위험도가 30~40% 증가" 문장은 "위험도" 때문에 안 씀 (12/14 이름 결정)
    blocked = (*COMMON_FORBIDDEN, *RiskExplainTool.forbidden_phrases)
    for item_id, item in GENERAL_INFO.items():
        disease, group = item_id.split(".")
        assert disease in ("DIABETES", "HYPERTENSION")
        assert group in ("bmi", "family_history", "smoking_current", "alcohol")
        assert item["url"].startswith("https://health.kdca.go.kr/healthinfo/")
        assert item["title"].startswith("질병관리청 국가건강정보포털")
        for word in blocked:
            assert word not in item["text"], (item_id, word)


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
        self.assertIn("당뇨는 이번에는 관리 지수 결과를 만들지 못했어요.", text)
        self.assertIn("고혈압은 이미 진단받은 질환이라", text)

    async def test_one_managed_other_ok_puts_managed_line_in_not_counted(self) -> None:
        body = latest(predictions=[model_row("DIABETES", 51)], managed=["HYPERTENSION"])
        result = await self.run_tool(body)
        self.assertEqual(result.status, "ok")
        self.assertEqual([item["disease"] for item in result.facts["diseases"]], ["당뇨"])
        self.assertEqual(len(result.facts["not_counted"]), 2)
        self.assertTrue(result.facts["not_counted"][0].startswith("고혈압은 이미 진단받은 질환이라"))
        self.assertEqual(result.facts["not_counted"][-1], SOURCE_LINE)

    async def test_ok_facts_are_screen_sentences(self) -> None:
        result = await self.run_tool(latest(), disease="DIABETES")
        self.assertEqual(result.status, "ok")
        (item,) = result.facts["diseases"]
        self.assertEqual(item["disease"], "당뇨")
        self.assertEqual(item["index_name"], "혈당 관리 지수")  # 12/14 "위험도" 대신 화면 이름
        self.assertEqual((item["level"], item["level_label"]), ("CAUTION", "주의"))
        self.assertEqual(item["level_message"], "생활습관을 조금씩 바꿔 보면 좋아요")
        self.assertEqual((item["health_age"], item["health_age_compare"]), ("50대 수준", "실제 나이보다 높게 나왔어요"))
        # 요인은 화면처럼 최대 3개, years가 없으면 구간 없이 문장만.
        # 요인마다 질병관리청 일반 건강정보(general_info)와 출처 이름(general_info_source)
        bmi, family = general_info("DIABETES", "bmi"), general_info("DIABETES", "father_diabetes_history")
        alcohol = general_info("DIABETES", "alcohol_frequency")
        assert bmi is not None and family is not None and alcohol is not None
        self.assertEqual(
            item["factors"],
            [
                {
                    "text": "체중(BMI)이 같은 성별 평균보다 높아요",
                    "years": "+5~9살",
                    "general_info": bmi["text"],
                    "general_info_source": bmi["title"],
                },
                {
                    "text": "아버지 가족력이 있어요",
                    "years": "+5~9살",
                    "general_info": family["text"],
                    "general_info_source": family["title"],
                },
                {
                    "text": "술 마시는 횟수가 평균보다 적어요",
                    "general_info": alcohol["text"],
                    "general_info_source": alcohol["title"],
                },
            ],
        )
        for key in ("change", "change_text", "checkup_lines", "checkup_advice"):
            self.assertNotIn(key, item)
        self.assertNotIn("checkup_date", result.facts)
        # 결과가 있으면 출처 한 줄만 답 끝에 붙음 (결과 화면과 같은 문장, 질병관리청 회신 12/14)
        self.assertEqual(result.facts["not_counted"], [SOURCE_LINE])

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

    async def test_change_up_or_down_comes_with_changed_inputs_in_one_sentence(self) -> None:
        # 낮아짐, 높아짐과 달라진 응답을 따로 넘기면 하이쿠가 "낮아졌어요"만 골라 말함 (12/14 운영 확인)
        # → 화면처럼 둘을 한 문장으로 묶어 넘김. 따로 떼어 쓸 칸(change_title, changed_inputs)은 두지 않음
        changed = [
            {"feature": "weight_kg", "before": 80.0, "after": 78.2, "direction": "DOWN"},
            {"feature": "smoking_current", "before": 1, "after": 3, "direction": "DOWN"},
        ]
        previous = {"id": 40, "score": 37, "level": "CAUTION", "comparable_score": 36, "change": "DOWN"}
        details = {51: detail(51, changed_inputs=changed, previous=previous), 52: detail(52)}
        result = await self.run_tool(latest(), details, disease="DIABETES")
        (item,) = result.facts["diseases"]
        self.assertEqual(item["change"], "DOWN")
        inputs = [changed_input_text(c["feature"], c["before"], c["after"]) for c in changed]
        self.assertEqual(
            item["change_text"], f"지난번보다 관리 지수가 낮아졌어요. 달라진 응답: {inputs[0]}, {inputs[1]}"
        )
        for key in ("change_title", "changed_inputs"):
            self.assertNotIn(key, item)
        self.assertNotIn("37", json.dumps(result.facts))  # 지난 점수도 안 넘김

    async def test_change_without_changed_inputs_says_only_the_change(self) -> None:
        # 설문 답은 같은데 모델이 바뀌어 오르내린 경우 등: 달라진 응답이 없으면 낮아짐, 높아짐만
        previous = {"id": 40, "score": 30, "level": "CAUTION", "comparable_score": 30, "change": "UP"}
        details = {51: detail(51, changed_inputs=[], previous=previous), 52: detail(52)}
        result = await self.run_tool(latest(), details, disease="DIABETES")
        (item,) = result.facts["diseases"]
        self.assertEqual(item["change_text"], "지난번보다 관리 지수가 높아졌어요.")

    async def test_same_or_unknown_change_is_not_said(self) -> None:
        # SAME이나 null이면 오르내림을 말하지 않음 (REQ-NFR-003, 화면 S-09와 같은 기준)
        for change in ("SAME", None):
            previous = {"id": 40, "score": 34, "level": "CAUTION", "comparable_score": 34, "change": change}
            changed = [{"feature": "weight_kg", "before": 80.0, "after": 80.5, "direction": "UP"}]
            details = {51: detail(51, changed_inputs=changed, previous=previous), 52: detail(52)}
            result = await self.run_tool(latest(), details, disease="DIABETES")
            (item,) = result.facts["diseases"]
            for key in ("change", "change_text"):
                self.assertNotIn(key, item)

    async def test_checkup_lines_and_level_message_follow_screen(self) -> None:
        # 모델 HIGH + 그 질환 검진 정상(LOW)이면 단계 한 줄이 바뀜 (view.ts levelMessage). 검진 줄은 그 질환 것만, 날짜는 검진 줄 앞에 한국어로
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
        hypertension, diabetes = result.facts["diseases"]  # 화면 카드 순서 (labels.ts DISEASE_ORDER)
        self.assertEqual(
            diabetes["checkup_lines"], ["2026년 5월 10일 검진 수치 기준으로 공복혈당은 당뇨 전단계 범위예요"]
        )
        self.assertEqual(diabetes["checkup_advice"], "보건소나 병원에서 한 번 확인해 보길 권해요")
        self.assertEqual(hypertension["level_message"], HIGH_MESSAGE_WITH_NORMAL_CHECKUP)
        self.assertEqual(hypertension["checkup_lines"], ["2026년 5월 10일 검진 수치 기준으로 혈압은 정상 범위예요"])
        self.assertNotIn("checkup_advice", hypertension)
        # 날짜를 facts 맨 위에 따로 두면 LLM이 "검진 기준으로 관리 지수는 높음"처럼 관리 지수에 붙여 말함 (12/15 운영 확인)
        self.assertNotIn("checkup_date", result.facts)

    async def test_checkup_lines_without_date_have_no_prefix(self) -> None:
        # checked_on은 DB에서 필수라 실제로는 늘 있음. 없으면 화면(checkupHeading)처럼 날짜 없이 줄만 (방어용)
        bands = {"blood_pressure": {"band": "NORMAL", "systolic_bp": "NORMAL", "diastolic_bp": "NORMAL"}}
        body = latest(predictions=[model_row("HYPERTENSION", 52), criteria_row("HYPERTENSION", "LOW")], bands=bands)
        result = await self.run_tool(body, disease="HYPERTENSION")
        (item,) = result.facts["diseases"]
        self.assertEqual(item["checkup_lines"], ["혈압은 정상 범위예요"])
        self.assertNotIn("checkup_date", result.facts)

    async def test_fallback_text_for_ok(self) -> None:
        bands = {
            "checked_on": "2026-05-10",
            "blood_pressure": {"band": "SEVERE", "systolic_bp": "SEVERE", "diastolic_bp": None},
        }
        body = latest(bands=bands)
        result = await self.run_tool(body, {51: detail(51, "LOW"), 52: detail(52, "HIGH")})
        text = RiskExplainTool().fallback_text(result)
        self.assertIn("혈당 관리 지수는 '낮음' 단계예요. 상대적으로 낮은 편이에요.", text)
        self.assertIn("혈압 관리 지수는 '높음' 단계예요.", text)
        self.assertIn("수축기 혈압이 매우 높아요. 가능한 빨리 진료를 받아 보세요.", text)  # 안전 문장은 기본 문장에도
        self.assertTrue(text.endswith("자세한 내용은 결과 화면에서 볼 수 있어요."))

    async def test_fallback_text_keeps_change_text(self) -> None:
        # 운영(v1.5.13)에서 "지난번보다 위험도가 올랐어?"에 대체 답변이 나갔는데 오르내림이 빠져 질문에 답을 못 함 (12/14)
        # → 대체 답변에도 단계 줄 바로 뒤에 change_text를 문장으로 붙임
        changed = [{"feature": "weight_kg", "before": 80.0, "after": 78.2, "direction": "DOWN"}]
        down = {"id": 40, "score": 37, "level": "CAUTION", "comparable_score": 36, "change": "DOWN"}
        up = {"id": 41, "score": 30, "level": "CAUTION", "comparable_score": 30, "change": "UP"}
        details = {
            51: detail(51, changed_inputs=changed, previous=down),
            52: detail(52, changed_inputs=[], previous=up),
        }
        result = await self.run_tool(latest(), details)
        text = RiskExplainTool().fallback_text(result)
        input_text = changed_input_text("weight_kg", 80.0, 78.2)
        level_line = f"혈당 관리 지수는 '주의' 단계예요. {LEVEL_MESSAGE['CAUTION']}."
        self.assertIn(f"{level_line}\n지난번보다 관리 지수가 낮아졌어요. 달라진 응답: {input_text}.\n", text)
        self.assertIn("\n지난번보다 관리 지수가 높아졌어요.\n", text)  # 이미 마침표로 끝나면 하나 더 붙이지 않음

    async def test_fallback_text_answers_health_age_and_factors(self) -> None:
        # Tool 설명이 약속한 질문(단계, 건강 나이, 요인, 오르내림, 검진)은 대체 답변으로도 답해야 함
        # "건강 나이가 왜 이렇게 나왔어?"에 대체 답변이 나가면 건강 나이, 요인이 빠져 답을 못 함 (12/14 셋째 질문과 같은 구멍)
        result = await self.run_tool(latest(), {51: detail(51), 52: detail(52)}, disease="DIABETES")
        text = RiskExplainTool().fallback_text(result)
        self.assertIn("건강 나이는 50대 수준이고, 실제 나이보다 높게 나왔어요.", text)
        self.assertIn("체중(BMI)이 같은 성별 평균보다 높아요 (건강 나이 +5~9살).", text)
        self.assertIn("아버지 가족력이 있어요 (건강 나이 +5~9살).", text)
        self.assertIn("술 마시는 횟수가 평균보다 적어요.", text)  # 구간이 없는 요인은 문장만
        # "왜" 질문에 대체 답변이 나가도 이유가 빠지지 않게 일반 건강정보와 출처를 요인 줄 뒤에 (12/21)
        bmi = general_info("DIABETES", "bmi")
        assert bmi is not None
        self.assertIn(f"{bmi['text']} (출처: {bmi['title']})", text)
        self.assertNotIn("담배", text)  # 요인은 화면처럼 3개까지 (FACTOR_LIMIT), 4번째 흡연은 안 나옴
        # 대체 답변은 프롬프트를 안 거침 → "내 점수 원인 아님" 안내를 끝 문장 바로 앞에 한 번 (#566 CodeRabbit, 팀장님 리뷰)
        self.assertTrue(text.endswith(f"{GENERAL_INFO_NOTICE}\n자세한 내용은 결과 화면에서 볼 수 있어요."))
        self.assertEqual(text.count(GENERAL_INFO_NOTICE), 1)

    async def test_low_index_with_older_health_age_explains_why(self) -> None:
        # "낮음인데 건강 나이는 왜 50대야?"에 답할 이유가 facts에 없었음 (12/22) → 화면 카드와 같은 한 줄 (#590)
        body = latest(predictions=[model_row("DIABETES", 51, "LOW"), model_row("HYPERTENSION", 52)])
        result = await self.run_tool(body, {51: detail(51, "LOW"), 52: detail(52)})
        hypertension, diabetes = result.facts["diseases"]
        self.assertEqual(diabetes["health_age_note"], LOW_BUT_OLDER_NOTE)
        self.assertNotIn("health_age_note", hypertension)  # 주의 단계는 건강 나이가 높아도 안 넣음
        text = RiskExplainTool().fallback_text(result)
        self.assertIn(f"실제 나이보다 높게 나왔어요.\n{LOW_BUT_OLDER_NOTE}.\n", text)
        self.assertEqual(text.count(LOW_BUT_OLDER_NOTE), 1)

    async def test_general_info_notice_after_last_kdca_line_for_both_diseases(self) -> None:
        # 두 질환 다 붙으면 안내가 첫 질환 뒤에 있어서 둘째 질환 문장을 덮지 못했음 (#566 팀장님 리뷰) → 모든 질병관리청 문장 뒤에 한 번
        result = await self.run_tool(latest(), {51: detail(51), 52: detail(52)})
        text = RiskExplainTool().fallback_text(result)
        self.assertEqual(text.count(GENERAL_INFO_NOTICE), 1)
        last_source = text.rfind("(출처: ")
        self.assertNotEqual(last_source, -1)
        self.assertGreater(text.index(GENERAL_INFO_NOTICE), last_source)
        # 두 질환 출처가 각각 나와야 "두 질환을 다 덮는다"가 확인됨 (#566 CodeRabbit)
        for disease in ("HYPERTENSION", "DIABETES"):
            info = general_info(disease, "bmi")
            assert info is not None
            self.assertIn(f"(출처: {info['title']})", text)

    async def test_fallback_general_info_only_for_up_factors(self) -> None:
        # "담배를 피우지 않아요" 뒤에 "당뇨병 발생 위험을 높입니다"가 붙던 것 (#566 팀장님 리뷰) → 대체 답변은 올린(UP) 요인에만
        smoking = [{"feature": "smoking_current", "direction": "DOWN", "years": -1}]
        body = detail(51, factors=smoking, model_version="diabetes_risk:v3")
        result = await self.run_tool(latest(), {51: body}, disease="DIABETES")
        text = RiskExplainTool().fallback_text(result)
        self.assertIn("지금 담배(궐련형 전자담배 포함)를 피우지 않아요", text)
        self.assertNotIn("출처:", text)
        self.assertNotIn(GENERAL_INFO_NOTICE, text)
        # LLM에 넘기는 facts는 고치기 전과 같음: 일반 건강정보는 그대로, 방향은 facts 밖(RiskExplainResult)에만.
        # 방향을 facts에 넣었더니 Haiku가 "(UP)", "담배를 끊고 계신"처럼 facts에 없는 말을 했음 (12/22 비교)
        (line,) = result.facts["diseases"][0]["factors"]
        self.assertNotIn("direction", line)
        self.assertIn("general_info", line)
        assert isinstance(result, RiskExplainResult)
        self.assertEqual(result.factor_directions, (("DOWN",),))

    async def test_fallback_without_directions_adds_no_general_info(self) -> None:
        # 방향을 모르는 ToolResult(공통 틀이 다시 만든 경우 등)면 일반 건강정보를 안 붙임: 낮춘 요인에 잘못 붙지 않게
        result = await self.run_tool(latest(), {51: detail(51)}, disease="DIABETES")
        plain = ToolResult(result.tool, result.status, result.facts, result.reason)
        text = RiskExplainTool().fallback_text(plain)
        self.assertNotIn("출처:", text)
        self.assertNotIn(GENERAL_INFO_NOTICE, text)

    async def test_fallback_same_kdca_sentence_only_once(self) -> None:
        # 고혈압 체중, 흡연이 같은 "주요 위험요인으로는 ~" 문장을 두 번 넣던 것 (#566 팀장님 리뷰) → 이미 나온 문장은 빼고
        factors = [
            {"feature": "bmi", "direction": "UP", "years": 5},
            {"feature": "smoking_current", "direction": "UP", "years": 1},
        ]
        body = detail(52, factors=factors, model_version="hypertension_risk:v3")
        result = await self.run_tool(latest(), {52: body}, disease="HYPERTENSION")
        text = RiskExplainTool().fallback_text(result)
        self.assertEqual(text.count("주요 위험요인으로는"), 1)
        self.assertIn("만성 고혈압의 직접 원인이라는 근거는 제한적입니다.", text)  # 흡연에만 있는 문장은 남김

    async def test_no_general_info_notice_without_general_info(self) -> None:
        # 일반 건강정보가 없는 요인만 있으면 안내도 없음 (지금은 모든 요인에 근거가 있어서 없는 경우를 만들어 봄)
        alcohol = [{"feature": "alcohol_frequency", "direction": "UP", "years": None}]
        with patch(f"{MODULE}.general_info", return_value=None):
            result = await self.run_tool(latest(), {51: detail(51, factors=alcohol)}, disease="DIABETES")
        text = RiskExplainTool().fallback_text(result)
        self.assertNotIn(GENERAL_INFO_NOTICE, text)

    async def test_diseases_follow_screen_order(self) -> None:
        # 결과 화면 카드는 고혈압 → 당뇨 (labels.ts DISEASE_ORDER, #384 리뷰 대조)
        result = await self.run_tool(latest())
        self.assertEqual([item["disease"] for item in result.facts["diseases"]], ["고혈압", "당뇨"])

    async def test_fallback_keeps_checkup_advice(self) -> None:
        # 모델 낮음 + 검진 기준 높음이면 화면에 병원 권유가 있음 → 대체 답변에도 검진 줄 뒤에 (#384 CodeRabbit)
        bands = {"checked_on": "2026-05-10", "blood_pressure": None, "fasting_glucose": "HIGH", "hba1c": None}
        body = latest(predictions=[model_row("DIABETES", 51, "LOW"), criteria_row("DIABETES", "HIGH")], bands=bands)
        result = await self.run_tool(body, {51: detail(51, "LOW")}, disease="DIABETES")
        text = RiskExplainTool().fallback_text(result)
        self.assertIn(f"공복혈당은 당뇨 범위예요.\n{CHECKUP_ADVICE}.", text)

    async def test_old_checkup_is_not_used_for_level_message_or_advice(self) -> None:
        # checkup_bands가 null(1년 넘은 검진)이면 화면은 기준표 행이 있어도 안 씀 (view.ts criteriaOf)
        body = latest(predictions=[model_row("HYPERTENSION", 52, "HIGH"), criteria_row("HYPERTENSION", "LOW")])
        result = await self.run_tool(body, {52: detail(52, "HIGH")}, disease="HYPERTENSION")
        (item,) = result.facts["diseases"]
        self.assertEqual(item["level_message"], LEVEL_MESSAGE["HIGH"])
        body = latest(predictions=[model_row("DIABETES", 51, "LOW"), criteria_row("DIABETES", "HIGH")])
        result = await self.run_tool(body, {51: detail(51, "LOW")}, disease="DIABETES")
        self.assertNotIn("checkup_advice", result.facts["diseases"][0])

    async def test_missing_with_managed_disease_does_not_promise_retry(self) -> None:
        # 관리 중 질환이 있으면 화면은 FAILED(다시 계산 버튼)를 안 열고 "계산하지 못했어요" 카드만 (view.ts, #384 CodeRabbit)
        result = await self.run_tool(latest(predictions=[], managed=["HYPERTENSION"]), disease="DIABETES")
        self.assertEqual(result.reason, "PREDICTION_MISSING")
        text = RiskExplainTool().fallback_text(result)
        self.assertEqual(text, "당뇨는 이번에는 관리 지수 결과를 만들지 못했어요.")
        self.assertNotIn("다시 시도", text)

    async def test_failed_screen_keeps_retry_sentence(self) -> None:
        # 예측 0개, 관리 중 0개면 화면이 FAILED + 다시 계산 버튼 → 한 질환만 물어도 다시 시도 안내
        result = await self.run_tool(latest(predictions=[]), disease="DIABETES")
        self.assertEqual(RiskExplainTool().fallback_text(result), NO_DATA_TEXT["PREDICTION_MISSING"])

    async def test_managed_disease_keeps_its_checkup_lines(self) -> None:
        # 관리 중 카드도 검진 줄은 보여 줌, 병원 권유는 없음 (DiseaseCard.tsx MANAGED). 매우 높음의 진료 권고가 빠지면 안 됨
        bands = {
            "checked_on": "2026-05-10",
            "blood_pressure": {"band": "SEVERE", "systolic_bp": "SEVERE", "diastolic_bp": "SEVERE"},
            "fasting_glucose": None,
            "hba1c": None,
        }
        managed_line = (
            "고혈압은 이미 진단받은 질환이라 관리 지수를 보여 드리지 않아요. 담당 의료진과 꾸준히 관리해 보세요."
        )
        severe_line = "혈압이 매우 높아요. 가능한 빨리 진료를 받아 보세요."
        body = latest(predictions=[model_row("DIABETES", 51)], managed=["HYPERTENSION"], bands=bands)
        result = await self.run_tool(body)
        self.assertEqual(result.facts["not_counted"], [managed_line, severe_line, SOURCE_LINE])
        result = await self.run_tool(body, disease="HYPERTENSION")
        text = RiskExplainTool().fallback_text(result)
        self.assertEqual(text, f"{NO_DATA_TEXT['MANAGED_DISEASE']}\n{severe_line}")
        self.assertNotIn(CHECKUP_ADVICE, text)

    async def test_age_out_of_range_keeps_general_checkup(self) -> None:
        # 나이 범위 밖도 화면은 일반 안내 + 검진 카드(고혈압 → 당뇨 줄, 권유) (view.ts generalCheckup). 임신 중은 검진 카드 없음
        bands = {
            "checked_on": "2026-05-10",
            "blood_pressure": {"band": "HIGH", "systolic_bp": "HIGH", "diastolic_bp": "PRE"},
            "fasting_glucose": "HIGH",
            "hba1c": None,
        }
        criteria = [criteria_row("HYPERTENSION", "HIGH"), criteria_row("DIABETES", "HIGH")]
        result = await self.run_tool(latest(predictions=criteria, skipped="AGE_OUT_OF_RANGE", bands=bands))
        self.assertEqual(result.reason, "AGE_OUT_OF_RANGE")
        self.assertEqual(
            RiskExplainTool().fallback_text(result).split("\n"),
            [
                NO_DATA_TEXT["AGE_OUT_OF_RANGE"],
                "혈압은 고혈압 범위예요.",
                "공복혈당은 당뇨 범위예요.",
                f"{CHECKUP_ADVICE}.",
            ],
        )
        result = await self.run_tool(latest(predictions=[], skipped="PREGNANT", bands=bands))
        self.assertEqual(RiskExplainTool().fallback_text(result), NO_DATA_TEXT["PREGNANT"])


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
