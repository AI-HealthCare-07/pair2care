"""설문 답 보기 Tool (장성은). "내가 설문에 뭐라고 답했지?"에 최근 설문 답을 답한 날짜와 같이 돌려줌 (계약 문서 9절).

문항 이름과 답 글은 마이 "내 건강 정보"(frontend/src/survey/profileSummary.ts)와 같게 해서 화면과 다른 말을 하지 않게 함.
날짜는 문항마다 그 값을 실제로 물은 설문 날짜: 주간 설문은 키, 가족력 같은 문항을 안 묻고 직전 값을 복사해서,
최신 설문 날짜만 붙이면 그날 묻지 않은 답을 그날 답한 것처럼 말하게 됨 (12/15 멘토링 : 날짜는 메타데이터로).
넘기는 것 = 설문마다 언제 어떤 설문인지(source)와 문항 이름, 답 글, 오늘 날짜
안 넘기는 것 = 저장 코드(1, 2, 8, 9, 888), 설문 행 id, user_id, 관리 지수, 건강 나이(risk_explain 몫)
설문 전체, 진단, 임신 여부는 LLM 없이 서버 글로 답함 (12/16 운영 확인, 성은 확정): LLM은 공통 답 규칙("핵심만 2~3문장,
다 읊지 마", 300자) 때문에 21문항 중 뒤쪽(전자담배)을 빼고 답함. 진단 여부는 공통 금지어에 "진단"이 있어 LLM 답이 늘 막힘
"""

from collections.abc import Sequence
from datetime import date
from typing import Any, ClassVar, Final, Literal

from pydantic import Field, field_validator

from ai_worker.chatbot.tool_base import TOOLS, ToolArgs, ToolContext, ToolResult
from app.models.health_profiles import HealthProfile, SurveyKind
from app.repositories.health_profile_repository import HealthProfileRepository
from app.services.health_log_rules import KST
from app.services.health_profiles import MAX_LIMIT
from app.services.prediction.display_text import INDEX_NAME, survey_answer_text
from app.services.record_review_rules import WEEKDAY_NAMES, day_text
from app.services.survey.questions import (
    ASK_WHEN_APPLICABLE_FIELDS,
    FULL_SURVEY_KINDS,
    QUESTION_BY_FIELD,
    WEEKLY_COPIED_FIELDS,
    is_not_applicable_code,
    is_settled_answer,
)
from app.services.survey.validation import find_skipping_field

# v1.3(12/16) 전 주간 설문은 17, 18번도 직전 값을 복사했음 (#474 현영님 리뷰). 그 행은 survey_version으로 구분
COPIED_BEFORE_V1_3: Final = ("heated_tobacco", "liquid_ecig")
VERSIONS_BEFORE_V1_3: Final = ("v1.0", "v1.1", "v1.2")

Topic = Literal["BODY", "FAMILY", "ALCOHOL", "SMOKING", "CONDITION"]

# 마이 "내 건강 정보" 묶음 이름, 문항 짧은 이름 (profileSummary.ts GROUPS와 같은 순서, 같은 글). 질문 글은 안 씀:
# 가족력 질문에 공통 금지어 "진단", 13번에 facts 밖 숫자("7잔")가 있어서
TOPIC_FIELDS: Final[dict[str, tuple[tuple[str, str], ...]]] = {
    "BODY": (("height_cm", "키"), ("weight_kg", "몸무게"), ("waist_cm", "허리둘레")),
    "FAMILY": (
        ("father_diabetes_history", "아버지 당뇨"),
        ("mother_diabetes_history", "어머니 당뇨"),
        ("sibling_diabetes_history", "형제자매 당뇨"),
        ("father_hypertension_history", "아버지 고혈압"),
        ("mother_hypertension_history", "어머니 고혈압"),
        ("sibling_hypertension_history", "형제자매 고혈압"),
    ),
    "ALCOHOL": (
        ("alcohol_ever", "마셔 본 적"),
        ("alcohol_frequency", "마시는 횟수"),
        ("alcohol_amount", "한 번에 마시는 양"),
        ("binge_frequency", "많이 마시는 날"),
    ),
    "SMOKING": (
        ("smoking_lifetime", "일반담배 피운 양"),
        ("smoking_current", "지금 일반담배"),
        ("cigarettes_per_day", "하루 개비"),
        ("heated_tobacco", "궐련형 전자담배"),
        ("liquid_ecig", "액상형 전자담배"),
    ),
    "CONDITION": (
        ("is_hypertension_diagnosed", "고혈압 진단"),
        ("is_diabetes_diagnosed", "당뇨 진단"),
        ("is_pregnant", "임신 중"),
    ),
}
TOPIC_TITLE: Final = {
    "BODY": "신체 정보",
    "FAMILY": "가족력",
    "ALCOHOL": "음주",
    "SMOKING": "흡연",
    "CONDITION": "진단받은 병",
}
SERVER_TOPIC: Final = "CONDITION"  # 이 묶음이 들어간 질문은 서버 글로 (공통 금지어 "진단")

KIND_NAME: Final = {SurveyKind.ONBOARDING: "가입 설문", SurveyKind.WEEKLY: "주간 설문", SurveyKind.EDIT: "설문 고치기"}
UNKNOWN_SOURCE: Final = (
    "이전 설문"  # 읽은 행 안에서 물은 설문을 못 찾았을 때 (50행, 주간 설문 1년치 넘게). 날짜를 지어내지 않음
)
# 다음 행동 (12/15 멘토링). 마이 화면 버튼 이름 "건강 설문 수정"(MyPage.tsx)과 같게. not_counted로 답 끝에 늘 붙음
NEXT_ACTION: Final = "바뀐 내용은 마이의 '건강 설문 수정'에서 고칠 수 있어요."
NO_SURVEY_TEXT: Final = "아직 설문 기록이 없어요. 설문을 하면 답한 내용을 같이 볼 수 있어요."
ROW_LIMIT: Final = (
    MAX_LIMIT  # 3-3 목록 한 번 최대치. 주간 설문 50번(약 1년) 안에 가입 설문이나 설문 고치기가 없으면 날짜 모름
)


class SurveyAnswersArgs(ToolArgs):
    # 사용자는 ctx에서 받음 (IN-4). 물은 묶음만 (계약 4절 9번). 비우면 설문 전체
    # 여러 개를 받는 이유: "담배랑 술 뭐라고 했지?"에 전체를 다 말하지 않게 (12/16 성은 확정)
    topics: list[Topic] = Field(default_factory=list, max_length=len(TOPIC_FIELDS))

    @field_validator("topics", mode="before")
    @classmethod
    def one_topic_as_list(cls, value: Any) -> Any:
        """LLM이 "SMOKING"처럼 하나만 글자로 넣어도 받음 (허용 목록 검사는 그대로)."""
        return [value] if isinstance(value, str) else value


def was_asked(row: HealthProfile, previous: HealthProfile | None, field: str) -> bool | None:
    """row 설문에서 field를 물었는지. 바로 이전 행이 없어 알 수 없으면 None.

    app/services/survey/validation.py resolve_answers와 같은 규칙: 가입 설문, 설문 고치기는 21문항 다 물음.
    주간 설문은 복사 문항(키, 가족력)을 안 묻고, 10, 14번은 직전 답이 다시 바뀔 수 없는 값이면 복사,
    이번 주 답 때문에 건너뛴 문항은 그 주에 답한 것, 13, 16번은 직전에도 해당이었으면 복사.
    """
    if row.kind in FULL_SURVEY_KINDS:
        return True
    if previous is None:
        return None
    if field in WEEKLY_COPIED_FIELDS:
        return False
    if field in COPIED_BEFORE_V1_3 and row.survey_version in VERSIONS_BEFORE_V1_3:
        return False
    if is_settled_answer(field, getattr(previous, field)):
        return False
    values = {name: getattr(row, name) for name in QUESTION_BY_FIELD}
    if find_skipping_field(field, values) is not None:
        return True
    if field in ASK_WHEN_APPLICABLE_FIELDS and not is_not_applicable_code(field, getattr(previous, field)):
        return False
    return True


def answered_on(rows: Sequence[HealthProfile], field: str) -> HealthProfile | None:
    """최신순 rows에서 field 값을 실제로 물은 가장 최근 설문. 못 찾으면 None."""
    for index, row in enumerate(rows):
        previous = rows[index + 1] if index + 1 < len(rows) else None
        asked = was_asked(row, previous, field)
        if asked is None:
            return None
        if asked:
            return row
    return None


def survey_day(row: HealthProfile) -> date:
    """응답 시각을 KST 날짜로 (안 바꾸면 0~9시 설문이 전날로 나옴)."""
    return row.created_at.astimezone(KST).date()


def date_text(day: date, today: date) -> str:
    """ "12월 10일", 올해가 아니면 "2025년 12월 10일" (날짜 단위는 숫자 대조에서 빠짐)."""
    return day_text(day) if day.year == today.year else f"{day.year}년 {day_text(day)}"


def source_text(row: HealthProfile | None, today: date) -> str:
    if row is None:
        return UNKNOWN_SOURCE
    return f"{date_text(survey_day(row), today)} {KIND_NAME[row.kind]}"


def _asks(field: str, latest: HealthProfile) -> bool:
    """이 사람에게 묻는 문항인지. 21번 임신은 여성만 (남성은 저장 값이 없음)."""
    return not (QUESTION_BY_FIELD[field].get("only_for") and getattr(latest, field) is None)


def surveys_facts(rows: Sequence[HealthProfile], topics: Sequence[str], today: date) -> list[dict[str, Any]]:
    """설문(물은 날짜)마다 묶은 답. 최신 설문부터. 날짜를 다른 답에 잘못 붙이지 않게 날짜별로 묶음.

    answers 한 칸에 topic, quote도 담음 (서버 글이 묶음 이름, 따옴표를 정할 때 씀). LLM에는 name, value만 넘김
    """
    latest = rows[0]
    groups: dict[int | None, dict[str, Any]] = {}
    for topic in topics:
        for field, name in TOPIC_FIELDS[topic]:
            if not _asks(field, latest):
                continue
            row = answered_on(rows, field)
            key = row.id if row is not None else None
            group = groups.setdefault(key, {"source": source_text(row, today), "answers": []})
            raw = getattr(latest, field)
            quote = raw is not None and ("options" in QUESTION_BY_FIELD[field] or is_not_applicable_code(field, raw))
            group["answers"].append(
                {"topic": topic, "name": name, "value": survey_answer_text(field, raw), "quote": quote}
            )
    order = [row.id for row in rows]
    return [groups[key] for key in sorted(groups, key=lambda key: order.index(key) if key in order else len(order))]


def llm_surveys(surveys: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """LLM에 넘길 모양: 문항 이름과 답 글만 (topic, field 같은 내부 이름은 안 넘김)."""
    return [
        {"source": survey["source"], "answers": [{"name": a["name"], "value": a["value"]} for a in survey["answers"]]}
        for survey in surveys
    ]


def answer_item(answer: dict[str, Any]) -> str:
    """서버 글 한 칸. 보기 글, 비해당 글은 따옴표로(아버지 당뇨 '예'), 숫자 답과 빈칸은 그대로(키 170cm, 허리둘레 응답 없음)."""
    return f"{answer['name']} '{answer['value']}'" if answer["quote"] else f"{answer['name']} {answer['value']}"


def today_info(today: date) -> dict[str, str]:
    """LLM이 오늘을 알게 (record_review date_info와 같은 모양)."""
    return {"today": f"{day_text(today)} {WEEKDAY_NAMES[today.weekday()]}"}


def server_lines(surveys: list[dict[str, Any]], topics: Sequence[str]) -> list[str]:
    """LLM 없이 답하는 글 (설문 전체, 진단이 들어간 질문). 마이 "내 건강 정보"와 같은 묶음 순서.

    설문 하나: 날짜를 한 번만 말하고 묶음마다 한 줄. 여러 설문: 설문마다 한 줄 (날짜를 다른 답에 붙이지 않게).
    진단만 물으면 한 문장 ("12월 15일 가입 설문에서 고혈압 진단 '아니요', ...로 답하셨어요.")
    """
    if len(surveys) == 1:
        survey = surveys[0]
        if list(topics) == [SERVER_TOPIC]:
            return [f"{survey['source']}에서 {', '.join(map(answer_item, survey['answers']))}로 답하셨어요."]
        lines = [f"{survey['source']}에서 이렇게 답하셨어요."]
        for topic in topics:
            items = [answer_item(answer) for answer in survey["answers"] if answer["topic"] == topic]
            if items:
                lines.append(f"{TOPIC_TITLE[topic]}: {', '.join(items)}")
        return lines
    return ["설문마다 답하신 내용이에요."] + [
        f"{survey['source']}: {', '.join(map(answer_item, survey['answers']))}" for survey in surveys
    ]


def answers_fallback(result: ToolResult) -> str:
    """LLM 답이 막혔을 때 (not_counted는 공통 틀이 붙임)."""
    return "\n".join(
        f"{survey['source']}: " + ", ".join(f"{answer['name']} {answer['value']}" for answer in survey["answers"])
        for survey in result.facts["surveys"]
    )


class SurveyAnswersTool:
    name: ClassVar[str] = "survey_answers"
    description: ClassVar[str] = (
        "내가 설문에 답한 내용(키, 몸무게, 허리둘레, 가족력, 음주, 흡연, 전자담배, 진단 여부, 임신 여부)을 "
        "답한 날짜와 같이 돌려줘요. "
        "예 : '내가 설문에 뭐라고 답했지?', '나 담배 피운다고 했었나?', '내 키 몇으로 돼 있어?' "
        f"매일 잰 체중, 혈압 기록은 record_review, {INDEX_NAME}(위험도)와 건강 나이는 risk_explain으로 가요. "
        "topics : BODY 키, 몸무게, 허리둘레 / FAMILY 가족력 / ALCOHOL 음주 / SMOKING 흡연, 전자담배 / "
        "CONDITION 진단 여부, 임신 여부. 물은 것만 골라 한 번에 넣어요(예 : 담배랑 술이면 [SMOKING, ALCOHOL]). "
        "설문 전체를 물으면 비워요. "
        "surveys : 설문마다 source(언제 한 어떤 설문인지)와 answers(name 문항 이름, value 답). "
        "답을 말할 땐 그 답이 든 source를 꼭 같이 말하고, 다른 설문의 날짜를 붙이지 않아요. "
        "답이 좋다, 나쁘다는 말하지 않아요"
    )
    args_model: ClassVar[type[ToolArgs]] = SurveyAnswersArgs
    forbidden_phrases: ClassVar[tuple[str, ...]] = ()

    async def run(self, ctx: ToolContext, args: SurveyAnswersArgs) -> ToolResult:
        rows = await HealthProfileRepository().list_page(ctx.user_id, None, ROW_LIMIT, None)
        if not rows:
            return ToolResult(self.name, "no_data", reason="NO_SURVEY")
        topics = [topic for topic in TOPIC_FIELDS if topic in args.topics] or list(TOPIC_FIELDS)  # 화면 묶음 순서
        surveys = surveys_facts(rows, topics, ctx.today)
        if SERVER_TOPIC in topics:  # 설문 전체, 진단이 들어간 질문은 LLM 없이 서버 글로 (모듈 설명)
            return ToolResult(
                self.name, "no_data", {"lines": [*server_lines(surveys, topics), NEXT_ACTION]}, reason="SERVER_ONLY"
            )
        facts: dict[str, Any] = {"date_info": today_info(ctx.today), "surveys": llm_surveys(surveys)}
        # 공통 틀이 LLM 검사 뒤 답 끝에 그대로 붙이는 줄 (LLM에 안 감, 숫자 대조, 금지어 검사 밖)
        facts["not_counted"] = [NEXT_ACTION]
        return ToolResult(self.name, "ok", facts)

    def fallback_text(self, result: ToolResult) -> str:
        if result.status == "no_data":
            if result.facts.get("lines"):
                return "\n".join(result.facts["lines"])
            return NO_SURVEY_TEXT
        return answers_fallback(result)


TOOLS[SurveyAnswersTool.name] = SurveyAnswersTool()
