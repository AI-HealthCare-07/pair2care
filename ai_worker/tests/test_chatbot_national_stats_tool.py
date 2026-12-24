"""전국 건강통계 Tool (ai_worker/chatbot/tools/national_stats.py). DB, 실제 LLM 없이 확인함."""

import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, get_args

import pytest
from pydantic import ValidationError

from ai_worker.chatbot.answer_check import allowed_numbers, forbidden_hits, is_bad_shape, unknown_numbers
from ai_worker.chatbot.intent import classify_intent, is_medical
from ai_worker.chatbot.llm import ToolCall
from ai_worker.chatbot.pipeline import answer_question
from ai_worker.chatbot.tool_base import ToolContext
from ai_worker.chatbot.tools.national_stats import (
    DATA,
    INDICATORS,
    Indicator,
    NationalStatsArgs,
    NationalStatsTool,
    Region,
)
from ai_worker.tests.test_chatbot_pipeline import StubLLM
from app.services.health_log_rules import KST

CTX = ToolContext(user_id=7, today=date(2026, 12, 18), now=datetime(2026, 12, 18, 13, 0, tzinfo=KST))
INTENT_PROMPT = Path("ai_worker/prompts/chatbot_intent.txt").read_text(encoding="utf-8")


async def run(**raw: Any) -> Any:
    return await NationalStatsTool().run(CTX, NationalStatsArgs.model_validate(raw))


@pytest.mark.parametrize(
    ("indicator", "year", "value", "previous"),
    [
        ("current_smoking", 2024, 18.9, 20.3),  # PDF 8쪽, 사용자가 준 확인 기준값
        ("depression", 2024, 6.2, 7.3),
        ("high_risk_drinking", 2024, 12.6, 13.2),
        ("obesity", 2024, 34.4, 33.7),
    ],
)
async def test_latest_national_median(indicator: str, year: int, value: float, previous: float) -> None:
    result = await run(indicator=indicator)

    assert result.status == "ok"
    assert (result.facts["year"], result.facts["value"], result.facts["region"]) == (year, value, "전국")
    assert result.facts["basis"] == "258개 시군구 중앙값"
    assert f"{year - 1}년 {previous}%" in result.facts["change_text"]
    assert result.facts["not_counted"][0].startswith("출처 : 질병관리청 2024 지역사회건강조사, 258개 시군구 중앙값")


async def test_change_text_direction() -> None:
    smoking = await run(indicator="current_smoking")
    obesity = await run(indicator="obesity")

    assert smoking.facts["change_text"] == "2023년 20.3%보다 1.4%p 낮아요"
    assert obesity.facts["change_text"] == "2023년 33.7%보다 0.7%p 높아요"


async def test_region_and_past_year() -> None:
    result = await run(indicator="current_smoking", region="세종", year=2023)

    assert (result.facts["region"], result.facts["value"], result.facts["basis"]) == ("세종", 13.2, "세종 지역 평균값")
    assert "15쪽" in result.facts["not_counted"][0]


@pytest.mark.parametrize(
    "raw",
    [
        {"indicator": "current_smoking", "year": 2025},  # 자료 다음 해
        {"indicator": "current_smoking", "year": 2010},  # 자료 전
        {"indicator": "moderate_physical_activity", "year": 2018},  # 그 해만 결과 없음 (PDF "-")
        {"indicator": "tobacco_product_use", "year": 2016, "region": "서울"},
    ],
)
async def test_missing_year_says_not_in_data(raw: dict[str, Any]) -> None:
    tool = NationalStatsTool()
    result = await run(**raw)

    assert (result.status, result.reason) == ("no_data", "NOT_IN_CATALOG")
    assert "값이 없어요" in tool.fallback_text(result)


async def test_unknown_indicator_lists_what_we_have() -> None:
    tool = NationalStatsTool()
    result = await run(indicator="unknown")
    text = tool.fallback_text(result)

    assert (result.status, result.reason) == ("no_data", "NOT_IN_CATALOG")
    assert text.startswith("그 통계는 제가 가진 자료에 없어요")
    assert "현재흡연율" in text and "우울감 경험률" in text


@pytest.mark.parametrize("indicator", [name for name in get_args(Indicator) if name != "unknown"])
async def test_fallback_passes_answer_check(indicator: str) -> None:
    tool = NationalStatsTool()
    result = await run(indicator=indicator)
    text = tool.fallback_text(result)
    llm_facts = {key: value for key, value in result.facts.items() if key != "not_counted"}

    assert unknown_numbers(text, allowed_numbers([llm_facts])) == []
    assert forbidden_hits(text, [tool.name], tool.forbidden_phrases) == []
    assert not is_bad_shape(text)


@pytest.mark.parametrize(
    "raw",
    [
        {},
        {"indicator": "hypertension_diagnosed"},
        {"indicator": "depression", "region": "서울시"},
        {"indicator": "depression", "user_id": 1},
    ],
)
def test_args_reject_values_outside_allow_list(raw: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        NationalStatsArgs.model_validate(raw)


def test_allow_lists_match_data_file() -> None:
    assert set(get_args(Indicator)) - {"unknown"} == set(INDICATORS)
    for indicator in INDICATORS.values():
        assert list(indicator["by_region"]) == list(get_args(Region))


def test_region_gap_matches_pdf_gap_rows() -> None:
    # JSON 시도 값을 PDF 15~23쪽 "격차"(17개 시도 최댓값 - 최솟값) 줄과 대조. 옮기다 한 칸이 틀리면 대부분 여기서 깨짐
    gaps = {  # PDF 2024 격차 줄 그대로
        "current_smoking": 7.9, "monthly_drinking": 8.9, "high_risk_drinking": 6.4, "walking": 28.5,
        "obesity": 7.8, "stress": 5.4, "depression": 2.7,
    }  # fmt: skip
    for key, gap in gaps.items():
        values = [region["2024"] for region in INDICATORS[key]["by_region"].values()]
        assert abs(max(values) - min(values) - gap) <= 0.11, key


def test_data_file_has_source_and_license() -> None:
    assert DATA["source"].startswith("질병관리청, 2024 지역건강통계 한눈에 보기(요약)")
    assert "공공누리" in DATA["license"] and DATA["unit"] == "%"


STATS_QUESTIONS = [
    "한국 성인 흡연율은?",
    "우울감 경험률 몇 %야?",
    "스트레스 인지율은 몇 %야?",
    "내 흡연은 전국이랑 비교하면 어때?",
    "서울 비만율은 얼마야?",
]
STILL_OUT = ["오늘 날씨 어때?", "주식 뭐 사면 좋을까?", "재밌는 얘기 해 줘", "한국 인구 몇 명이야?"]
# 내 기분을 말하는 문장은 통계 질문이 아님. 힘들다는 사람에게 "전국 우울감 경험률은 6.2%예요"라고 답하지 않게
# #530 전처럼 범위 밖으로 둠 (#530 리뷰 후속). 위기 표현("죽고 싶어")은 이보다 앞 단계(IN-1)에서 109 안내
FEELING_OUT = ["나 요즘 너무 우울해", "스트레스 너무 받아", "요즘 우울하고 힘들어", "요즘 우울감이 심해"]
# 규칙 폴백만 보는 통계 질문 표기 변형 (붙여 쓰기, "우울감" 대신 "우울"). 지표 이름 끝("경험률", "인지율")으로 잡음 (#543 리뷰)
RULE_ONLY_STATS = ["스트레스인지율은?", "우울 경험률 몇 %야?", "우울감경험률은?"]
# "파이썬 코드 짜 줘"는 규칙 폴백에선 원래 "짜"(짠 음식)에 걸려 기록 쪽으로 감 (이 PR 전부터, 툴 콜링이 안 골라 범위 밖). 하이쿠 프롬프트 예시만 확인
PROMPT_ONLY_OUT = ["파이썬 코드 짜 줘"]


@pytest.mark.parametrize("question", STATS_QUESTIONS)
async def test_stats_questions_go_to_tools_in_rules(question: str) -> None:
    # 하이쿠가 2초 넘기거나 실패했을 때 규칙 폴백도 통계 질문을 범위 밖으로 막지 않음
    assert not is_medical(question)
    assert await classify_intent(question) == "HEALTH_RECORD"


@pytest.mark.parametrize("question", STILL_OUT)
async def test_other_out_of_scope_questions_stay_blocked_in_rules(question: str) -> None:
    assert await classify_intent(question) == "OUT_OF_SCOPE"


@pytest.mark.parametrize("question", RULE_ONLY_STATS)
async def test_stats_spelling_variants_go_to_tools_in_rules(question: str) -> None:
    assert await classify_intent(question) == "HEALTH_RECORD"


@pytest.mark.parametrize("question", FEELING_OUT)
async def test_feelings_are_not_stats_questions_in_rules(question: str) -> None:
    # 규칙 폴백 HEALTH_WORDS는 "우울감", "스트레스 인지율"처럼 통계 지표 이름만 받음
    assert await classify_intent(question) == "OUT_OF_SCOPE"


def test_stats_tool_description_skips_feelings() -> None:
    # 툴 콜링이 "나 우울해"에 national_stats(depression)를 고르지 않게 설명에 적어 둠
    assert "기분을 말하는 문장에는 고르지 않아요" in NationalStatsTool.description


@pytest.mark.parametrize(
    ("question", "intent"),
    [
        *((q, "HEALTH_RECORD") for q in STATS_QUESTIONS),
        *((q, "OUT_OF_SCOPE") for q in STILL_OUT + PROMPT_ONLY_OUT + FEELING_OUT),
    ],
)
def test_intent_prompt_examples(question: str, intent: str) -> None:
    # 하이쿠 분류 프롬프트에 통계 질문은 HEALTH_RECORD, 다른 범위 밖 질문은 OUT_OF_SCOPE 예시로 박혀 있는지
    assert f"\n{question} → {intent}\n" in INTENT_PROMPT


async def test_pipeline_appends_source_line() -> None:
    llm = StubLLM(
        [ToolCall("national_stats", {"indicator": "current_smoking"})], "2024년 전국 성인 현재흡연율은 18.9%예요."
    )
    result = await answer_question(CTX, "한국 성인 흡연율은?", [], llm)

    assert result.tools == ["national_stats"] and result.hold_reason is None
    assert result.answer.splitlines()[-2].startswith("출처 : 질병관리청 2024 지역사회건강조사")
    assert "not_counted" not in llm.facts["national_stats"][0]  # 출처 줄은 LLM에 안 감


async def test_pipeline_blocks_made_up_number() -> None:
    llm = StubLLM([ToolCall("national_stats", {"indicator": "depression"})], "우울감 경험률은 10.5%예요.")
    result = await answer_question(CTX, "우울감 경험률 몇 %야?", [], llm)

    assert result.hold_reason == "answer_check_failed"
    assert result.answer.startswith("2024년 전국 우울감 경험률은 6.2%예요")


def test_tools_package_import_registers_national_stats() -> None:
    code = "import ai_worker.chatbot.tools; from ai_worker.chatbot.tool_base import TOOLS; assert 'national_stats' in TOOLS"
    subprocess.run([sys.executable, "-c", code], check=True)
