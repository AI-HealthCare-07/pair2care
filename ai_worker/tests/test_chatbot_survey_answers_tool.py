"""설문 답 보기 Tool (ai_worker/chatbot/tools/survey_answers.py). DB 없이 저장소를 바꿔치기해서 확인함 (가상 값).

설문 행은 validation.py resolve_answers가 저장하는 모양 그대로 만듦 (주간 설문은 복사 문항을 직전 값으로, 건너뛴 문항은 8, 888).
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import pytest
from pydantic import ValidationError

from ai_worker.chatbot.answer_check import COMMON_FORBIDDEN, RISK_ONLY_PHRASES, allowed_numbers, forbidden_hits
from ai_worker.chatbot.intent import classify_intent
from ai_worker.chatbot.llm import ToolCall, Usage
from ai_worker.chatbot.pipeline import HISTORY_SERVER_ANSWER, answer_question
from ai_worker.chatbot.tool_base import TOOLS, ToolContext, ToolResult
from ai_worker.chatbot.tools.survey_answers import (
    NEXT_ACTION,
    NO_SURVEY_TEXT,
    ROW_LIMIT,
    SurveyAnswersArgs,
    SurveyAnswersTool,
)
from ai_worker.tasks.guardrails import format_guardrail_log
from ai_worker.tests.test_chatbot_pipeline import MEAL_OK, FakeTool
from app.models.health_profiles import HealthProfile, SurveyKind
from app.services.health_log_rules import KST
from app.services.prediction.display_text import survey_answer_text

MODULE = "ai_worker.chatbot.tools.survey_answers"
LLM_ALL = ["BODY", "FAMILY", "ALCOHOL", "SMOKING"]  # 진단 묶음 없이 여러 묶음 = LLM으로 답하는 경우
CTX = ToolContext(user_id=7, today=date(2026, 12, 16), now=datetime(2026, 12, 16, 13, 0, tzinfo=KST))

# 가입 설문 한 번 (남성, 술은 월 2~4회, 담배는 지금은 안 피움 → 16번 888)
BASE: dict[str, Any] = {
    "height_cm": Decimal("172.5"),
    "weight_kg": Decimal("80.0"),
    "waist_cm": None,
    "father_diabetes_history": 1,
    "mother_diabetes_history": 0,
    "sibling_diabetes_history": 8,
    "father_hypertension_history": 9,
    "mother_hypertension_history": 0,
    "sibling_hypertension_history": 8,
    "alcohol_ever": 2,
    "alcohol_frequency": 4,
    "alcohol_amount": 2,
    "binge_frequency": 1,
    "smoking_lifetime": 2,
    "smoking_current": 3,
    "cigarettes_per_day": 888,
    "heated_tobacco": 8,
    "liquid_ecig": 8,
    "is_hypertension_diagnosed": False,
    "is_diabetes_diagnosed": False,
    "is_pregnant": None,
}


def row(row_id: int, kind: SurveyKind, when: datetime, **changes: Any) -> HealthProfile:
    return HealthProfile(
        id=row_id,
        user_id=CTX.user_id,
        kind=kind,
        survey_version="v1.2",
        created_at=when,
        **{**BASE, **changes},
    )


ONBOARDING = row(1, SurveyKind.ONBOARDING, datetime(2026, 12, 1, 9, tzinfo=KST))


def surveys(result: ToolResult) -> dict[str, dict[str, str]]:
    """{source: {문항 이름: 답}}"""
    return {
        survey["source"]: {answer["name"]: answer["value"] for answer in survey["answers"]}
        for survey in result.facts["surveys"]
    }


def source_of(result: ToolResult, name: str) -> str:
    return next(source for source, answers in surveys(result).items() if name in answers)


class SurveyAnswersToolTests(IsolatedAsyncioTestCase):
    def repo(self, rows: list[HealthProfile]) -> AsyncMock:
        """최신순 rows (list_page와 같은 순서)."""
        list_page = AsyncMock(return_value=rows)
        item = patch(f"{MODULE}.HealthProfileRepository.list_page", list_page)
        item.start()
        self.addCleanup(item.stop)
        return list_page

    async def run_tool(self, rows: list[HealthProfile], **args: Any) -> ToolResult:
        self.repo(rows)
        return await SurveyAnswersTool().run(CTX, SurveyAnswersArgs(**args))

    async def test_no_survey_is_no_data_with_survey_guide(self) -> None:
        result = await self.run_tool([])

        assert (result.status, result.reason) == ("no_data", "NO_SURVEY")
        assert SurveyAnswersTool().fallback_text(result) == NO_SURVEY_TEXT

    async def test_reads_only_ctx_user_newest_first(self) -> None:
        list_page = self.repo([ONBOARDING])

        await SurveyAnswersTool().run(CTX, SurveyAnswersArgs(topics=["BODY"]))

        list_page.assert_awaited_once_with(CTX.user_id, None, ROW_LIMIT, None)

    def test_args_have_no_user_and_reject_unknown_keys(self) -> None:
        with pytest.raises(ValidationError):
            SurveyAnswersArgs.model_validate({"user_id": 8})
        with pytest.raises(ValidationError):
            SurveyAnswersArgs.model_validate({"topics": ["PREDICTION"]})
        assert SurveyAnswersArgs.model_validate({"topics": "SMOKING"}).topics == ["SMOKING"]  # 하나만 글자로 와도 받음
        with pytest.raises(ValidationError):  # 옛 이름 topic은 모르는 키
            SurveyAnswersArgs.model_validate({"topic": "SMOKING"})

    async def test_answers_are_screen_words_not_codes(self) -> None:
        result = await self.run_tool([ONBOARDING], topics=LLM_ALL)

        answers = surveys(result)["12월 1일 가입 설문"]
        assert answers["키"] == "172.5cm"
        assert answers["몸무게"] == "80kg"
        assert answers["아버지 당뇨"] == "예"
        assert answers["아버지 고혈압"] == "모름"
        assert answers["마시는 횟수"] == "월 2~4회"
        assert answers["일반담배 피운 양"] == "5갑(100개비) 이상"

    async def test_skipped_and_blank_answers_use_my_page_words(self) -> None:
        result = await self.run_tool([ONBOARDING], topics=LLM_ALL)

        answers = surveys(result)["12월 1일 가입 설문"]
        assert answers["형제자매 당뇨"] == "형제자매 없음"  # 보기에 있는 8
        assert answers["궐련형 전자담배"] == "사용한 적 없음"  # 보기에 있는 8
        assert answers["하루 개비"] == "해당 없음"  # 지금은 안 피워서 건너뛴 888
        assert answers["허리둘레"] == "응답 없음"  # 선택 문항 비움

    def test_survey_answer_text_matches_my_page_rules(self) -> None:
        assert survey_answer_text("alcohol_frequency", 8) == "마셔 본 적 없음"
        assert survey_answer_text("binge_frequency", 8) == "해당 없음"
        assert survey_answer_text("cigarettes_per_day", 8) == "8개비"  # 숫자 문항의 8은 진짜 답
        assert survey_answer_text("cigarettes_per_day", 888) == "해당 없음"

    async def test_weekly_copied_answers_keep_the_date_they_were_asked(self) -> None:
        weekly = row(2, SurveyKind.WEEKLY, datetime(2026, 12, 10, 20, tzinfo=KST), weight_kg=Decimal("78.2"))

        result = await self.run_tool([weekly, ONBOARDING], topics=LLM_ALL)

        assert source_of(result, "몸무게") == "12월 10일 주간 설문"
        assert surveys(result)["12월 10일 주간 설문"]["몸무게"] == "78.2kg"
        for name in ("키", "아버지 당뇨"):  # 주간 설문이 안 묻고 복사함
            assert source_of(result, name) == "12월 1일 가입 설문"

    async def test_settled_answers_keep_the_date_until_edit_asks_again(self) -> None:
        weekly = row(2, SurveyKind.WEEKLY, datetime(2026, 12, 10, 9, tzinfo=KST))
        result = await self.run_tool([weekly, ONBOARDING], topics=LLM_ALL)
        # 10번 "있다", 14번 "5갑 이상"은 다시 바뀔 수 없어서 주간 설문이 복사
        assert source_of(result, "마셔 본 적") == "12월 1일 가입 설문"
        assert source_of(result, "일반담배 피운 양") == "12월 1일 가입 설문"

        edit = row(
            3,
            SurveyKind.EDIT,
            datetime(2026, 12, 12, 9, tzinfo=KST),
            alcohol_ever=1,
            alcohol_frequency=8,
            alcohol_amount=8,
            binge_frequency=8,
        )
        result = await self.run_tool([edit, weekly, ONBOARDING], topics=LLM_ALL)
        answers = surveys(result)["12월 12일 설문 고치기"]
        assert answers["마셔 본 적"] == "없다"
        assert answers["마시는 횟수"] == "마셔 본 적 없음"

    async def test_weekly_asks_again_only_when_previously_not_applicable(self) -> None:
        # 16번: 직전이 888(안 피움)이었고 이번 주 다시 피움 → 이번 주에 물음
        smoking = row(
            2, SurveyKind.WEEKLY, datetime(2026, 12, 10, 9, tzinfo=KST), smoking_current=1, cigarettes_per_day=5
        )
        result = await self.run_tool([smoking, ONBOARDING], topics=LLM_ALL)
        assert source_of(result, "하루 개비") == "12월 10일 주간 설문"

        # 그다음 주: 직전에도 피웠으니 안 묻고 복사 → 날짜는 그대로
        again = row(
            3, SurveyKind.WEEKLY, datetime(2026, 12, 14, 9, tzinfo=KST), smoking_current=1, cigarettes_per_day=5
        )
        result = await self.run_tool([again, smoking, ONBOARDING], topics=LLM_ALL)
        assert source_of(result, "하루 개비") == "12월 10일 주간 설문"
        assert source_of(result, "지금 일반담배") == "12월 14일 주간 설문"

    async def test_answer_skipped_by_this_weeks_answer_is_dated_this_week(self) -> None:
        quit_smoking = row(2, SurveyKind.WEEKLY, datetime(2026, 12, 10, 9, tzinfo=KST))
        started = row(
            3, SurveyKind.WEEKLY, datetime(2026, 12, 14, 9, tzinfo=KST), smoking_current=2, cigarettes_per_day=3
        )

        result = await self.run_tool([quit_smoking, started, ONBOARDING], topics=LLM_ALL)

        assert surveys(result)["12월 10일 주간 설문"]["하루 개비"] == "해당 없음"

    async def test_weekly_before_v1_3_did_not_ask_e_cigarettes(self) -> None:
        # v1.3(12/16) 전 주간 설문은 17, 18번을 안 묻고 복사함 → 날짜는 그 전에 물은 설문 (#474 현영님 리뷰)
        old_weekly = row(2, SurveyKind.WEEKLY, datetime(2026, 12, 10, 9, tzinfo=KST))  # survey_version v1.2
        result = await self.run_tool([old_weekly, ONBOARDING], topics=LLM_ALL)
        assert source_of(result, "궐련형 전자담배") == "12월 1일 가입 설문"
        assert source_of(result, "액상형 전자담배") == "12월 1일 가입 설문"

    async def test_weekly_from_v1_3_asks_e_cigarettes(self) -> None:
        new_weekly = row(2, SurveyKind.WEEKLY, datetime(2026, 12, 17, 9, tzinfo=KST))
        new_weekly.survey_version = "v1.3"
        result = await self.run_tool([new_weekly, ONBOARDING], topics=LLM_ALL)
        assert source_of(result, "궐련형 전자담배") == "12월 17일 주간 설문"
        assert source_of(result, "액상형 전자담배") == "12월 17일 주간 설문"

    async def test_waist_is_not_copied_from_older_survey(self) -> None:
        first = row(1, SurveyKind.ONBOARDING, datetime(2026, 12, 1, 9, tzinfo=KST), waist_cm=Decimal("85.0"))
        weekly = row(2, SurveyKind.WEEKLY, datetime(2026, 12, 10, 9, tzinfo=KST))

        result = await self.run_tool([weekly, first], topics=LLM_ALL)

        assert surveys(result)["12월 10일 주간 설문"]["허리둘레"] == "응답 없음"

    async def test_kst_date_and_other_year(self) -> None:
        # DB는 UTC로 돌려줌: 12월 9일 15시 30분 UTC = KST 12월 10일 0시 30분
        early = row(1, SurveyKind.ONBOARDING, datetime.fromisoformat("2026-12-09T15:30:00+00:00"))
        result = await self.run_tool([early], topics=LLM_ALL)
        assert "12월 10일 가입 설문" in surveys(result)

        old = row(1, SurveyKind.ONBOARDING, datetime(2025, 12, 30, 9, tzinfo=KST))
        result = await self.run_tool([old], topics=LLM_ALL)
        assert "2025년 12월 30일 가입 설문" in surveys(result)

    async def test_date_is_not_invented_when_asked_survey_is_beyond_rows(self) -> None:
        # 읽은 행이 주간 설문뿐(가입 설문이 50행 밖)이면 복사 문항은 날짜 모름
        weekly = row(2, SurveyKind.WEEKLY, datetime(2026, 12, 10, 9, tzinfo=KST))

        result = await self.run_tool([weekly], topics=LLM_ALL)

        assert source_of(result, "키") == "이전 설문"
        assert source_of(result, "몸무게") == "이전 설문"  # 바로 이전 행이 없어 물었는지 모름

    async def test_topic_returns_only_that_group(self) -> None:
        result = await self.run_tool([ONBOARDING], topics=["SMOKING"])

        names = {name for answers in surveys(result).values() for name in answers}
        assert names == {"일반담배 피운 양", "지금 일반담배", "하루 개비", "궐련형 전자담배", "액상형 전자담배"}
        assert result.facts["not_counted"] == [NEXT_ACTION]

    async def test_several_topics_go_to_llm_without_condition_line(self) -> None:
        result = await self.run_tool([ONBOARDING], topics=["ALCOHOL", "SMOKING"])

        assert result.status == "ok"
        assert [answer["name"] for answer in result.facts["surveys"][0]["answers"]][:1] == ["마셔 본 적"]  # 화면 순서
        names = {name for answers in surveys(result).values() for name in answers}
        assert "키" not in names and "고혈압 진단" not in names
        assert result.facts["not_counted"] == [NEXT_ACTION]  # 진단 줄은 안 붙음 (12/16 성은 확정)
        assert all(set(answer) == {"name", "value"} for s in result.facts["surveys"] for answer in s["answers"])

    async def test_whole_survey_is_server_text_with_every_answer(self) -> None:
        """설문 전체는 LLM 없이: 12/16 운영에서 LLM이 2~3문장 규칙 때문에 전자담배를 뺌."""
        female = row(1, SurveyKind.ONBOARDING, datetime(2026, 12, 1, 9, tzinfo=KST), is_pregnant=False)

        result = await self.run_tool([female])

        assert (result.status, result.reason) == ("no_data", "SERVER_ONLY")
        assert SurveyAnswersTool().fallback_text(result) == "\n".join(
            [
                "12월 1일 가입 설문에서 이렇게 답하셨어요.",
                "신체 정보: 키 172.5cm, 몸무게 80kg, 허리둘레 응답 없음",
                "가족력: 아버지 당뇨 '예', 어머니 당뇨 '아니요', 형제자매 당뇨 '형제자매 없음', "
                "아버지 고혈압 '모름', 어머니 고혈압 '아니요', 형제자매 고혈압 '형제자매 없음'",
                "음주: 마셔 본 적 '있다', 마시는 횟수 '월 2~4회', 한 번에 마시는 양 '3~4잔', 많이 마시는 날 '전혀 없음'",
                "흡연: 일반담배 피운 양 '5갑(100개비) 이상', 지금 일반담배 '과거엔 피웠으나 지금은 안 피움', "
                "하루 개비 '해당 없음', 궐련형 전자담배 '사용한 적 없음', 액상형 전자담배 '사용한 적 없음'",
                "진단받은 병: 고혈압 진단 '아니요', 당뇨 진단 '아니요', 임신 중 '아니요'",
                NEXT_ACTION,
            ]
        )

    async def test_whole_survey_over_several_surveys_is_one_line_per_survey(self) -> None:
        weekly = row(2, SurveyKind.WEEKLY, datetime(2026, 12, 10, 9, tzinfo=KST), weight_kg=Decimal("78.2"))

        lines = SurveyAnswersTool().fallback_text(await self.run_tool([weekly, ONBOARDING])).split("\n")

        assert lines[0] == "설문마다 답하신 내용이에요."
        assert lines[1].startswith("12월 10일 주간 설문: 몸무게 78.2kg, ")
        assert "고혈압 진단 '아니요'" in lines[1]  # 19~21번은 주간 설문도 매번 물음
        assert lines[2].startswith("12월 1일 가입 설문: 키 172.5cm, ")
        assert "임신 중" not in "\n".join(lines)  # 남성은 안 물음
        assert lines[-1] == NEXT_ACTION

    async def test_condition_only_is_one_sentence_with_date(self) -> None:
        result = await self.run_tool([ONBOARDING], topics=["CONDITION"])

        assert (result.status, result.reason) == ("no_data", "SERVER_ONLY")
        assert SurveyAnswersTool().fallback_text(result) == (
            f"12월 1일 가입 설문에서 고혈압 진단 '아니요', 당뇨 진단 '아니요'로 답하셨어요.\n{NEXT_ACTION}"
        )

    async def test_condition_with_other_topic_is_server_text_of_those_topics(self) -> None:
        result = await self.run_tool([ONBOARDING], topics=["CONDITION", "SMOKING"])

        lines = SurveyAnswersTool().fallback_text(result).split("\n")
        assert [line.split(":")[0] for line in lines[1:-1]] == ["흡연", "진단받은 병"]  # 화면 묶음 순서

    async def test_facts_pass_output_checks(self) -> None:
        """LLM이 facts 글을 그대로 옮겨도 공통 금지어, 관리 지수 말, 숫자 대조에 안 걸림."""
        weekly = row(2, SurveyKind.WEEKLY, datetime(2026, 12, 10, 9, tzinfo=KST), weight_kg=Decimal("78.2"))
        result = await self.run_tool([weekly, ONBOARDING], topics=LLM_ALL)
        llm_facts = {key: value for key, value in result.facts.items() if key != "not_counted"}
        text = str(llm_facts)

        assert not [phrase for phrase in (*COMMON_FORBIDDEN, *RISK_ONLY_PHRASES) if phrase in text]
        answer = (
            "12월 10일 주간 설문에서 몸무게는 78.2kg, 12월 1일 가입 설문에서 키는 172.5cm, 술은 월 2~4회라고 답했어요."
        )
        assert forbidden_hits(answer, ["survey_answers"], SurveyAnswersTool.forbidden_phrases) == []
        allowed = allowed_numbers([llm_facts])
        assert {Decimal("78.2"), Decimal("172.5"), Decimal(2), Decimal(4)} <= allowed

    async def test_fallback_lists_answers_by_survey(self) -> None:
        weekly = row(2, SurveyKind.WEEKLY, datetime(2026, 12, 10, 9, tzinfo=KST), weight_kg=Decimal("78.2"))
        result = await self.run_tool([weekly, ONBOARDING], topics=["BODY"])

        assert SurveyAnswersTool().fallback_text(result) == (
            "12월 10일 주간 설문: 몸무게 78.2kg, 허리둘레 응답 없음\n12월 1일 가입 설문: 키 172.5cm"
        )

    def test_registered(self) -> None:
        assert isinstance(TOOLS["survey_answers"], SurveyAnswersTool)


class StubLLM:
    """툴 콜링은 survey_answers를 고르고, 답은 정해 둔 문장 (LLM 안 부름)."""

    def __init__(self, answer: str, topics: list[str] | None = None) -> None:
        self.answer = answer
        self.args = {"topics": topics} if topics is not None else {}

    async def classify(self, question: str) -> tuple[str, Usage]:
        return "HEALTH_RECORD", Usage()

    async def pick_tools(
        self, question: str, history: list[dict[str, str]], tools: list[Any]
    ) -> tuple[list[ToolCall], Usage]:
        return [ToolCall("survey_answers", self.args)], Usage()

    async def write_answer(
        self, question: str, history: list[dict[str, str]], facts: dict[str, Any]
    ) -> tuple[str, Usage]:
        return self.answer, Usage()


class SurveyAnswersLogTests(IsolatedAsyncioTestCase):
    """설문 답은 로그에 안 남음 (AGENTS.md 9절 "개인 건강정보를 로그에 남기지 않음"). 가드레일 로그 한 줄까지 봄."""

    # 답에 나오는 건강 값과 답 글 (가상 값)
    HEALTH_WORDS = ("78.2", "172.5", "80", "월 2~4회", "5갑", "아니요", "가족력", "몸무게")

    def setUp(self) -> None:
        weekly = row(2, SurveyKind.WEEKLY, datetime(2026, 12, 10, 9, tzinfo=KST), weight_kg=Decimal("78.2"))
        item = patch(f"{MODULE}.HealthProfileRepository.list_page", AsyncMock(return_value=[weekly, ONBOARDING]))
        item.start()
        self.addCleanup(item.stop)

    async def test_tool_run_writes_no_log(self) -> None:
        with self.assertNoLogs(level="DEBUG"):
            await SurveyAnswersTool().run(CTX, SurveyAnswersArgs())
            await SurveyAnswersTool().run(CTX, SurveyAnswersArgs(topics=["SMOKING"]))

    async def test_guardrail_log_has_no_survey_values(self) -> None:
        # 지어낸 숫자(81kg)로 숫자 대조에 걸린 경우와, 통과한 경우, 진단만 물은 경우
        cases = [
            StubLLM("12월 10일 주간 설문에서 몸무게는 81kg이라고 답했어요.", topics=["BODY"]),
            StubLLM("12월 10일 주간 설문에서 몸무게는 78.2kg이라고 답했어요.", topics=["BODY"]),
            StubLLM(""),  # 설문 전체 = 서버 글
        ]
        for llm in cases:
            result = await answer_question(CTX, "내가 설문에 뭐라고 답했지?", [], llm)  # type: ignore[arg-type]
            line = format_guardrail_log(tuple(result.guardrails))
            assert not [word for word in self.HEALTH_WORDS if word in line], line


class HistoryLLM:
    """툴 콜링, 답 쓰기에 들어온 history를 모두 남김 (#498). calls 순서대로 Tool을 고름."""

    def __init__(self, calls: list[ToolCall], answer: str) -> None:
        self.calls, self.answer = calls, answer
        self.seen: list[list[dict[str, str]]] = []

    async def classify(self, question: str) -> tuple[str, Usage]:
        return "HEALTH_RECORD", Usage()

    async def pick_tools(
        self, question: str, history: list[dict[str, str]], tools: list[Any]
    ) -> tuple[list[ToolCall], Usage]:
        self.seen.append(history)
        return self.calls, Usage()

    async def write_answer(
        self, question: str, history: list[dict[str, str]], facts: dict[str, Any]
    ) -> tuple[str, Usage]:
        self.seen.append(history)
        return self.answer, Usage()


def next_history(question: str, history_answer: str | None) -> list[dict[str, str]]:
    """화면(chat.ts historyOf)이 다음 질문에 붙이는 history : 답 대신 13-2 history_answer, null이면 뺌."""
    return [] if history_answer is None else [{"question": question, "answer": history_answer}]


class ServerAnswerHistoryTests(IsolatedAsyncioTestCase):
    """서버 글 답(설문 전체, 진단)이 다음 턴 history로 외부 LLM에 가지 않음 (#498)."""

    # 서버 글에만 있고 LLM에는 한 번도 안 보낸 건강 정보
    SERVER_ONLY_WORDS = ("고혈압 진단", "당뇨 진단", "임신 중")

    def setUp(self) -> None:
        female = row(1, SurveyKind.ONBOARDING, datetime(2026, 12, 1, 9, tzinfo=KST), is_pregnant=False)
        item = patch(f"{MODULE}.HealthProfileRepository.list_page", AsyncMock(return_value=[female]))
        item.start()
        self.addCleanup(item.stop)

    def assert_no_server_words(self, llm: HistoryLLM) -> None:
        text = str(llm.seen)
        assert llm.seen and not [word for word in self.SERVER_ONLY_WORDS if word in text], text

    async def follow_up(self, question: str, history_answer: str | None) -> HistoryLLM:
        llm = HistoryLLM(
            [ToolCall("survey_answers", {"topics": ["SMOKING"]})], "흡연은 '5갑(100개비) 이상'이라고 답하셨어요."
        )
        await answer_question(CTX, "그럼 담배는?", next_history(question, history_answer), llm)  # type: ignore[arg-type]
        return llm

    async def test_whole_survey_answer_is_shown_but_not_sent_next_turn(self) -> None:
        question = "내가 설문에 뭐라고 답했지?"
        first = await answer_question(CTX, question, [], HistoryLLM([ToolCall("survey_answers", {})], ""))  # type: ignore[arg-type]

        assert first.hold_reason == "no_evidence"
        assert "고혈압 진단 '아니요'" in first.answer and "임신 중 '아니요'" in first.answer  # 화면엔 그대로
        assert first.history_answer == HISTORY_SERVER_ANSWER
        llm = await self.follow_up(question, first.history_answer)
        assert llm.seen[0] == [{"question": question, "answer": HISTORY_SERVER_ANSWER}]  # 질문은 남아 이어 묻기 문맥
        self.assert_no_server_words(llm)

    async def test_condition_only_answer_is_not_sent_next_turn(self) -> None:
        question = "나 진단 뭐라고 답했어?"
        llm = HistoryLLM([ToolCall("survey_answers", {"topics": ["CONDITION"]})], "")
        first = await answer_question(CTX, question, [], llm)  # type: ignore[arg-type]

        assert first.answer.startswith("12월 1일 가입 설문에서 고혈압 진단 '아니요'")
        self.assert_no_server_words(await self.follow_up(question, first.history_answer))

    async def test_server_lines_after_other_tools_llm_answer_stay_out(self) -> None:
        # 식단 Tool은 LLM 답, 설문 진단은 서버 글이 뒤에 붙음 → history엔 LLM이 쓴 답만
        tools = {"survey_answers": TOOLS["survey_answers"], "meal_record": FakeTool("meal_record", MEAL_OK)}
        self.enterContext(patch.dict("ai_worker.chatbot.pipeline.TOOLS", tools, clear=True))
        question = "오늘 나트륨이랑 내 진단 답 알려 줘"
        calls = [ToolCall("meal_record", {}), ToolCall("survey_answers", {"topics": ["CONDITION"]})]
        first = await answer_question(CTX, question, [], HistoryLLM(calls, "오늘 나트륨은 1,820mg이에요."))  # type: ignore[arg-type]

        assert first.hold_reason is None
        assert "고혈압 진단 '아니요'" in first.answer  # 화면엔 서버 글도 보임
        assert (
            first.history_answer == "오늘 나트륨은 1,820mg이에요.\n나트륨 적은 음식도 알려 드릴까요?"
        )  # 되묻기는 정해 둔 글
        self.assert_no_server_words(await self.follow_up(question, first.history_answer))


@pytest.mark.parametrize(
    "question", ["내가 설문에 뭐라고 답했지?", "나 담배 피운다고 했었나?", "우리 아빠 가족력 뭐라고 했지?"]
)
async def test_rule_fallback_keeps_survey_questions_in_scope(question: str) -> None:
    assert await classify_intent(question) == "HEALTH_RECORD"
