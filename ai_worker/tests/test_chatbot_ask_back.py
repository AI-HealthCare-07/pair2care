"""챗봇이 답 끝에 되묻고 "응"을 알아듣는지 (ask_back). 실제 LLM, DB 없이 스텁으로 확인함."""

from decimal import Decimal
from typing import Any
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import pytest

import ai_worker.chatbot.tools  # noqa: F401  Tool을 TOOLS에 등록
from ai_worker.chatbot.answer_check import forbidden_hits
from ai_worker.chatbot.ask_back import (
    BP_RECORD,
    CHALLENGE,
    CRITERIA,
    DAILY,
    DECLINED_ANSWER,
    EATEN_TODAY,
    LOW_FOODS,
    OFFERS,
    REDUCE,
    WEEK_RECORD,
    next_question,
    reply_to_offer,
)
from ai_worker.chatbot.fixed_answers import input_hold
from ai_worker.chatbot.intent import is_medical
from ai_worker.chatbot.llm import ToolCall
from ai_worker.chatbot.pipeline import answer_question
from ai_worker.chatbot.tool_base import TOOLS, ToolResult
from ai_worker.tests.test_chatbot_meal_tools import FOODS
from ai_worker.tests.test_chatbot_pipeline import CTX, FakeTool, StubLLM
from app.services.meal_chat_rules import catalog_from_foods, food_rank, food_reference, food_values
from app.services.prediction.display_text import checkup_lines


def ok(tool: str, **facts: Any) -> ToolResult:
    return ToolResult(tool, "ok", facts)


def meal(**percents: float) -> ToolResult:
    return ok("meal_record", items=[{"key": key, "percent": value} for key, value in percents.items()])


def said(text: str) -> list[dict[str, str]]:
    return [{"question": "앞 질문", "answer": f"앞 답이에요.\n{text}"}]


@pytest.mark.parametrize("offer", OFFERS, ids=lambda offer: offer.text)
def test_offer_can_always_be_answered(offer: Any) -> None:
    tool = TOOLS[offer.call.name]
    tool.args_model.model_validate(offer.call.args)  # 인자가 Tool 허용 값
    assert input_hold(offer.question) is None and not is_medical(offer.question)
    assert forbidden_hits(offer.text, [], []) == []  # 진단, 치료, 약 이야기를 꺼내지 않음


def test_offer_texts_do_not_end_with_each_other() -> None:
    texts = [offer.text for offer in OFFERS]
    assert not [(a, b) for a in texts for b in texts if a != b and a.endswith(b)]


@pytest.mark.parametrize(
    ("result", "log_type", "expected"),
    [
        (meal(sodium_mg=120.0, sugar_g=130.0), None, REDUCE["sodium_mg"]),
        (meal(sodium_mg=100.0, sugar_g=130.0), None, REDUCE["sugar_g"]),  # 딱 100%는 기준 안
        (meal(sodium_mg=91.0), None, LOW_FOODS["나트륨"]),  # 넘은 게 없으면 줄이라고 하지 않음
        (ok("meal_record", items=[{"key": "sodium_mg", "judgment": "영양 정보 없음"}]), None, LOW_FOODS["나트륨"]),
        (ok("nutrient_guide", nutrient="당류"), None, EATEN_TODAY["당류"]),
        (ok("food_facts"), None, EATEN_TODAY["나트륨"]),
        (ok("record_review", severe_bp_count=0), "BLOOD_PRESSURE", CRITERIA["BLOOD_PRESSURE"]),
        (ok("record_review"), "STEPS", CHALLENGE),
        (ok("health_criteria", measure="혈압"), None, BP_RECORD),
        (ok("risk_explain"), None, CHALLENGE),
        (ok("challenge_progress"), None, WEEK_RECORD),
    ],
)
def test_next_question(result: ToolResult, log_type: str | None, expected: Any) -> None:
    assert next_question([result], log_type, []) == [expected.text]


CATALOG = catalog_from_foods(FOODS)


@pytest.mark.parametrize(
    ("facts", "name"),
    [
        (food_rank("sugar_g", "low", CATALOG).facts, "당류"),
        (food_rank("carbs_g", "high", CATALOG).facts, "탄수화물"),
        (food_rank("sodium_mg", "low", CATALOG).facts, "나트륨"),
        (food_values(["육개장"], Decimal(1), "sugar_g", CATALOG).facts, "당류"),
        (food_values(["육개장"], Decimal(1), None, CATALOG).facts, "나트륨"),  # 셋 다 답했으면 나트륨
        (food_reference().facts, "나트륨"),
    ],
)
def test_food_answer_asks_same_nutrient(facts: dict[str, Any], name: str) -> None:
    # 당류 순위를 물었는데 나트륨을 권하던 것 (#638 현지 리뷰). 손으로 쓴 facts가 아니라 실제 서버 계산으로 확인
    assert facts.get("foods") or name == "나트륨"
    assert next_question([ok("food_facts", **facts)], None, []) == [EATEN_TODAY[name].text]


def test_does_not_repeat_or_go_back() -> None:
    guide = ok("nutrient_guide", nutrient="나트륨")
    after_meal = said(REDUCE["sodium_mg"].text)
    assert next_question([guide], None, after_meal) == [LOW_FOODS["나트륨"].text]  # 방금 본 식단으로 안 돌아감
    asked = [turn for offer in (LOW_FOODS["나트륨"], CHALLENGE, WEEK_RECORD) for turn in said(offer.text)]
    assert next_question([guide], None, [*after_meal, *asked]) == [DAILY.text]  # 오늘의 한 가지는 맨 뒤
    assert next_question([guide], None, [*after_meal, *asked, *said(DAILY.text)]) == []
    assert next_question([ok("daily_action")], None, []) == [CHALLENGE.text]


def test_low_foods_follow_over_nutrient_without_carbs() -> None:
    # 당류가 넘은 날 줄이는 방법까지 물었으면 당류 적은 음식. 탄수화물은 적은 음식을 권하지 않음 (#663 리뷰)
    sugar = meal(sodium_mg=50.0, sugar_g=130.0)
    assert next_question([sugar], None, said(REDUCE["sugar_g"].text)) == [LOW_FOODS["당류"].text]
    carbs = ok("nutrient_guide", nutrient="carbs_g")
    assert "탄수화물" not in LOW_FOODS
    assert next_question([carbs], None, said(EATEN_TODAY["탄수화물"].text)) == [CHALLENGE.text]


def test_criteria_after_being_offered_leads_to_meal() -> None:
    # "혈압 기준도 알려 드릴까요?" 뒤 기준을 답하면 늘 "오늘의 한 가지"만 묻던 것 (12/25 멘토링)
    criteria = ok("health_criteria", measure="혈압")
    assert next_question([criteria], None, said(CRITERIA["BLOOD_PRESSURE"].text)) == [EATEN_TODAY["나트륨"].text]
    glucose = ok("health_criteria", measure="공복혈당")
    assert next_question([glucose], None, said(CRITERIA["BLOOD_GLUCOSE"].text)) == [EATEN_TODAY["당류"].text]


@pytest.mark.parametrize("offer", OFFERS, ids=lambda offer: offer.text)
def test_button_text_means_yes(offer: Any) -> None:
    assert offer.accept.endswith(("볼래요", "알려 주세요")) and "드신" not in offer.accept
    assert reply_to_offer(offer.accept, said(offer.text)) == ("yes", offer)
    assert reply_to_offer(offer.accept, []) is None


def test_button_text_matches_screen() -> None:
    # frontend nextActions.test.ts의 askReply와 같은 예시
    assert EATEN_TODAY["나트륨"].accept == "오늘 먹은 나트륨도 볼래요"
    assert REDUCE["sodium_mg"].accept == "나트륨 줄이는 방법도 알려 주세요"


@pytest.mark.parametrize("key", ["severe_bp_count", "glucose_high_count", "glucose_low_count"])
def test_no_question_after_alert(key: str) -> None:
    assert next_question([ok("record_review", **{key: 1})], "BLOOD_PRESSURE", []) == []


def risk(**facts: Any) -> ToolResult:
    return ok("risk_explain", diseases=[{"disease": "HYPERTENSION", **facts}], not_counted=["출처."])


def test_no_question_after_severe_checkup() -> None:
    # "가능한 빨리 진료를 받아 보세요" 뒤에 다른 이야기를 꺼내지 않음 (#638 성은 리뷰)
    line = f"{checkup_lines('HYPERTENSION', {'blood_pressure': {'band': 'SEVERE'}})[0]}."
    assert next_question([risk(checkup_lines=[line])], None, []) == []
    managed = ok("risk_explain", diseases=[], not_counted=[line])  # 관리 중이면 서버가 답 뒤에 붙이는 줄
    assert next_question([managed], None, []) == []
    empty = ToolResult("risk_explain", "no_data", {"lines": [line]}, "MANAGED_DISEASE")
    assert next_question([meal(sodium_mg=120.0), empty], None, []) == []
    normal = checkup_lines("HYPERTENSION", {"blood_pressure": {"band": "HIGH"}})
    assert next_question([risk(checkup_lines=normal)], None, []) == [CHALLENGE.text]


@pytest.mark.parametrize(
    "word", ["응", "응!", "네~", "네 알려주세요", "좋아요", "ㅇㅇ", "응 ㅋㅋ", "볼래", "네 볼게요", "알려 줘"]
)
def test_yes(word: str) -> None:
    assert reply_to_offer(word, said(DAILY.text)) == ("yes", DAILY)


@pytest.mark.parametrize(
    "word", ["아니", "아니요.", "괜찮아요", "아뇨 괜찮아요", "나중에", "됐어", "아니야", "아니에요", "아니예요", "싫어"]
)
def test_no(word: str) -> None:
    assert reply_to_offer(word, said(DAILY.text)) == ("no", DAILY)


@pytest.mark.parametrize(
    "word", ["네?", "응 근데 어제는?", "응 BMI", "약 끊어도 돼?", "?", "죽고 싶어", "아니 어제 말고 오늘"]
)
def test_other_words_are_plain_questions(word: str) -> None:
    assert reply_to_offer(word, said(DAILY.text)) is None


def test_yes_without_offer_is_plain_question() -> None:
    assert reply_to_offer("응", []) is None
    assert reply_to_offer("응", said("나트륨은 1,820mg이에요.")) is None
    assert reply_to_offer("응", [*said(DAILY.text), *said("다른 답이에요.")]) is None  # 바로 앞 답만


class AskBackPipelineTests(IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        over = {"items": [{"key": "sodium_mg", "total": 2400, "percent": 120.0}]}
        self.guide = FakeTool("nutrient_guide", ok("nutrient_guide", nutrient="나트륨"))
        self.guide.args_model = TOOLS["nutrient_guide"].args_model  # type: ignore[misc]
        tools = {"meal_record": FakeTool("meal_record", ok("meal_record", **over)), "nutrient_guide": self.guide}
        self.enterContext(patch.dict("ai_worker.chatbot.pipeline.TOOLS", tools, clear=True))

    async def first_turn(self) -> dict[str, str]:
        question = "오늘 나트륨 얼마나 먹었어?"
        result = await answer_question(CTX, question, [], StubLLM([ToolCall("meal_record")], "나트륨은 2,400mg이에요."))
        assert result.answer == "나트륨은 2,400mg이에요.\n나트륨 줄이는 방법도 알려 드릴까요?"
        return {"question": question, "answer": result.history_answer or ""}

    async def test_yes_runs_offered_tool_without_intent_or_tool_picking(self) -> None:
        history = [await self.first_turn()]
        llm = StubLLM([], "국물을 조금 남겨 보는 건 어때요?")
        result = await answer_question(CTX, "응", history, llm)
        assert result.hold_reason is None and result.tools == ["nutrient_guide"]
        assert self.guide.seen[0][1].nutrient == "sodium_mg"
        assert llm.classified == [] and llm.seen_history == [] and len(result.usages) == 1  # 답 쓰기 한 번만
        assert result.answer.endswith(LOW_FOODS["나트륨"].text)

    async def test_no_ends_politely_without_llm(self) -> None:
        llm = StubLLM()
        result = await answer_question(CTX, "아니", [await self.first_turn()], llm)
        assert (result.answer, result.hold_reason, result.tools) == (DECLINED_ANSWER, None, [])
        assert result.history_answer == DECLINED_ANSWER and result.usages == []

    async def test_failed_check_and_safety_answers_do_not_ask(self) -> None:
        history = [await self.first_turn()]
        failed = await answer_question(
            CTX, "나트륨은?", [], StubLLM([ToolCall("meal_record")], "나트륨은 999mg이에요.")
        )
        crisis = await answer_question(CTX, "죽고 싶어", history, StubLLM())
        medical = await answer_question(CTX, "약 끊어도 돼?", history, StubLLM())
        assert [r.hold_reason for r in (failed, crisis, medical)] == ["answer_check_failed", "crisis", "medical"]
        assert not [r for r in (failed, crisis, medical) for offer in OFFERS if offer.text in r.answer]

    async def test_yes_answer_still_goes_through_answer_check(self) -> None:
        result = await answer_question(CTX, "응", [await self.first_turn()], StubLLM([], "하루 777mg으로 줄여요."))
        assert result.hold_reason == "answer_check_failed"
