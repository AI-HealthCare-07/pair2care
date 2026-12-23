"""의도 분류 (IN-3, 공통 틀 2절)의 규칙 쪽.

12/15 팀 결정으로 본 분류는 하이쿠(llm.classify)가 함. 여기 규칙은 두 군데 씀
- 앞단 : 약 구, 약 이름이 걸리면 하이쿠를 안 부르고 바로 MEDICAL (is_medical)
- 폴백 : 하이쿠가 2초를 넘기거나 실패하면 classify_intent로 가름
규칙이 놓친 기록 질문은 툴 콜링이 한 번 더 받지 않으므로 HEALTH_WORDS는 넉넉하게 잡음.
"""

import re
from typing import Final, Literal

from app.services.prediction.display_text import INDEX_NAME

Intent = Literal["HEALTH_RECORD", "MEDICAL", "OUT_OF_SCOPE"]

# 구 단위로 잡음. "약" 한 글자면 "예약", "약속", "약간"도 걸림 (#247)
MEDICAL_PHRASES: Final = (
    "약 끊",
    "약을 끊",
    "약 줄",
    "약을 줄",
    "용량",
    "약 바꿔",
    "약을 바꿔",
    "처방",
    "치료",
    "수술",
    "주사",
    "몇 알",
    "인슐린",
    "메트포르민",
)
# 폴백에서만 약 상담으로 보는 구 (12/23 반복 시험). 앞단에 넣으면 "약 먹어야 하는데 오늘 나트륨 얼마야?" 같은
# 기록 질문까지 하이쿠 없이 막혀서, 하이쿠가 답을 못 줬을 때만 씀
FALLBACK_MEDICAL_PHRASES: Final = ("약 먹어야", "약먹어야", "약을 먹어야", "약을먹어야")
# 약 이야기가 있을 때만 약 상담으로 보는 구. "라면 먹어도 괜찮아?"는 식단 질문 (#380 성은 리뷰)
DRUG_ONLY_PHRASES: Final = ("같이 먹어도", "먹어도 돼", "먹어도 괜찮", "안 먹어도")
# 약 글자, 약 이름이 들어가도 약이 아닌 말 (수면제한은 #389 CodeRabbit)
_NOT_DRUG: Final = ("예약", "약속", "약간", "수면제한")
# 약이 든 음식(약과, 약밥, 약식)은 확실히 음식일 때만 뺌. 헷갈리면 약으로 남겨 상담 안내 쪽 (#389 성은 리뷰, CodeRabbit)
# - 낱말 맨 앞 + 바로 뒤가 띄어쓰기, 조사(과, 와, 랑 포함), 문장부호, 끝일 때만 ("혈압약과"는 약 + 조사, "약식후"는 약 + 식후)
# - 같이 먹는 말이 문장에 하나라도 있으면 안 뺌 ("약과 아침에 같이 먹어도 돼?")
_DRUG_FOOD: Final = re.compile(r"(?<![가-힣])약(?:과|밥|식)(?=$|[\s?!.,을를이은는도만과와랑])")
_TAKEN_TOGETHER: Final = re.compile(r"같이|함께|동시|한꺼번|복용")
# "약" 글자 없이 부르는 흔한 약 이름 ("타이레놀 먹어도 괜찮아?", #380 성은 리뷰)
DRUG_NAMES: Final = (
    "타이레놀",
    "아스피린",
    "이부프로펜",
    "부루펜",
    "게보린",
    "진통제",
    "해열제",
    "소화제",
    "수면제",
    "항생제",
)
# 가능성, 위험을 묻는 질문은 위험도 Tool이 답하므로 기록 쪽 ("나 당뇨일 가능성 있어?", #319 성은 리뷰)
HEALTH_WORDS: Final = (
    "혈압",
    "혈당",
    "당화혈색소",
    "걸음",
    "걸었",
    "운동",
    "몸무게",
    "체중",
    "수면",
    "잠",
    "나트륨",
    "당류",
    "탄수화물",
    "소금",
    "설탕",
    "염분",
    "칼로리",
    "짜",
    "짠",
    "달아",
    "먹",
    "식단",
    "끼",
    "음식",
    "술",
    "마셨",
    "위험",
    INDEX_NAME,  # 12/14 "위험도" 대신 쓰는 화면 이름 관리 지수 ("혈당 관리 지수"는 "혈당"으로도 잡힘)
    "가능성",
    "건강 나이",
    "건강나이",
    "당뇨",
    "고혈압",
    "챌린지",
    "짝꿍",
    "달성",
    "목표",
    "추천",
    "한 가지",
    "하라고",
    "기록",
    "지난주",
    "이번 주",
    # 설문 답 Tool (survey_answers, 12/16). "나 담배 피운다고 했었나?"가 규칙 폴백에서 범위 밖으로 빠지지 않게
    "설문",
    "담배",
    "흡연",
    "피운",
    "피우",
    "가족력",
    # 전국 건강통계 Tool (national_stats, 12/18). "우울감 경험률 몇 %야?"가 규칙 폴백에서 범위 밖으로 빠지지 않게
    # 우울, 스트레스는 지표 이름 끝(경험률, 인지율)으로만 받음. "나 요즘 너무 우울해", "요즘 우울감이 심해"처럼
    # 기분을 말하는 문장이 통계 답으로 가지 않게 하고, "스트레스인지율"처럼 붙여 써도 잡히게 (#530 리뷰 후속, #543 리뷰)
    "흡연율",
    "음주율",
    "비만",
    "경험률",
    "인지율",
    "건강통계",
)


def _mentions_drug(question: str) -> bool:
    for word in _NOT_DRUG:
        question = question.replace(word, "")
    if not _TAKEN_TOGETHER.search(question):
        question = _DRUG_FOOD.sub("", question)
    return "약" in question or any(name in question for name in DRUG_NAMES)


def is_medical(question: str) -> bool:
    # 약 자체를 묻는 구가 먼저. 기록 질문에 약 얘기만 섞이면 ("혈압약 먹는데 나트륨 괜찮아?") 구가 안 걸려 기록 쪽으로 감
    if any(phrase in question for phrase in MEDICAL_PHRASES):
        return True
    return any(phrase in question for phrase in DRUG_ONLY_PHRASES) and _mentions_drug(question)


async def classify_intent(question: str) -> Intent:
    if is_medical(question) or any(phrase in question for phrase in FALLBACK_MEDICAL_PHRASES):
        return "MEDICAL"
    if any(word in question for word in HEALTH_WORDS):
        return "HEALTH_RECORD"
    return "OUT_OF_SCOPE"
