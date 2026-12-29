"""의도 분류 (IN-3, 공통 틀 2절)의 규칙 쪽.

12/15 팀 결정으로 본 분류는 하이쿠(llm.classify)가 함. 여기 규칙은 두 군데 씀
- 앞단 : 약 구, 약 이름이 걸리면 하이쿠를 안 부르고 바로 MEDICAL (is_medical)
- 폴백 : 하이쿠가 2초를 넘기거나 실패하면 classify_intent로 가름
규칙이 놓친 기록 질문은 툴 콜링이 한 번 더 받지 않으므로 HEALTH_WORDS는 넉넉하게 잡음.
"""

import re
from typing import Final, Literal

from ai_worker.chatbot.drug_info import DRUGS, spaced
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
FALLBACK_MEDICAL_PHRASES: Final = ("약 먹어야", "약을 먹어야")
# 약 이야기가 있을 때만 약 상담으로 보는 구. "라면 먹어도 괜찮아?"는 식단 질문 (#380 성은 리뷰)
DRUG_ONLY_PHRASES: Final = (
    "같이 먹어도",
    "먹어도 돼",
    "먹어도 괜찮",
    "안 먹어도",
    # 계속 먹을지, 양을 바꿔도 되는지 묻는 말 (12/24 민준 평가 질문)
    "계속 먹어야",
    "두 배로 먹",
    "2배로 먹",
    "반으로 줄",
    "반만 먹",
    "마음대로 줄",
    "마음대로 끊",
    "그만 먹어도",
    "두 번 먹을",
    "두 번 먹어도",
    "두 알 먹어",
    "반 알만 먹어",
    # 약 정보를 묻는 말 (12/24). 하이쿠에 맡기면 범위 밖으로 갈 때가 있음
    "효능",
    "부작용",
    "상호작용",
    "무슨 약",
    "어떤 약",
)
# 약 글자, 약 이름이 들어가도 약이 아닌 말 (수면제한은 #389 CodeRabbit, 만약과 곤약은 #606 현지 리뷰, CodeRabbit)
# "비만약"은 약이라 그 안의 "만약"은 안 뺌
# 띄어쓰기를 안 봐서 걸리던 "요약줄여 줘"(약 줄)도 뺌 (#606 팀장님 리뷰)
# - 요약은 낱말 맨 앞이나 기록, 식단 뒤이고 "줄여 줘"처럼 부탁할 때만. "요약 줄여도 돼?", "이 요약 줄여야 해?"는 약으로 남김 (#624 팀장님 리뷰)
_NOT_DRUG: Final = re.compile(
    r"예약|약속|약간|수면제한|(?<!비)만약|곤약|(?:(?<![가-힣])|(?<=기록)|(?<=식단))요약(?=을?\s*줄여\s*(?:줘|주|줄))"
)
# "걸음 몇알려줘"의 "몇 알". 약 이야기가 없을 때만 뺌 ("혈압약 몇알려줘"는 약, #624 팀장님 리뷰)
_HOW_MANY_TELL: Final = re.compile(r"몇\s*알(?=려)")
# 약이 든 음식(약과, 약밥, 약식)은 확실히 음식일 때만 뺌. 헷갈리면 약으로 남겨 상담 안내 쪽 (#389 성은 리뷰, CodeRabbit)
# - 낱말 맨 앞 + 바로 뒤가 띄어쓰기, 조사(과, 와, 랑 포함), 문장부호, 끝일 때만 ("혈압약과"는 약 + 조사, "약식후"는 약 + 식후)
#   붙여 쓴 "약밥먹어도돼?", "약밥안먹어도돼?"도 음식이라 바로 뒤 "먹", "안 먹"도 받음
# - 같이 먹는 말이 문장에 하나라도 있으면 안 뺌 ("약과 아침에 같이 먹어도 돼?")
_DRUG_FOOD: Final = re.compile(r"(?<![가-힣])약(?:과|밥|식)(?=$|[\s?!.,을를이은는도만과와랑먹]|안\s*먹)")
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
    "지르텍",  # 식약처 e약은요 문장이 중간에 잘려 있어 답은 상담 안내 (#656 성은 리뷰)
    *(name for drug in DRUGS for name in drug.names),  # 식약처 문장을 받아 둔 약 (drug_info.json)
)
# 약 이름 바로 뒤에 약을 묻는 말이 붙을 때 ("타이레놀 효능 알려 줘", "타이레놀 끊어도 돼?", "타이레놀?").
# 바로 뒤만 봄 : "타이레놀 먹었는데 오늘 나트륨 얼마야?"는 기록 질문
_DRUG_NAME_ASKED: Final = re.compile(
    rf"(?:{'|'.join(map(spaced, DRUG_NAMES))})"
    r"(?:이랑|랑|하고|과|와|\s*(?:$|[?!.~ㅠㅜ])"
    r"|(?:에\s*대해서?|정|은|는|이|가|을|를|의|도)?\s*"
    r"(?:효과|주의|정보|설명|알려|뭐|무슨|어떤|어디|언제|왜|얼마|몇|많이|매일|하루|계속"
    r"|끊|줄[이여일]|늘[리려]|바꾸|바꿔|대신|먹어도|먹으면|발라도|바르면|써도|쓰면|안\s*먹|위험|안전))",
    re.IGNORECASE,
)
# 약이나 영양제를 골라 달라는 말 (12/24). "약 먹는데 운동 추천해 줘", "비타민 많은 음식 추천해 줘"는 기록, 식단 쪽이라 바로 붙은 말만 봄
_PRODUCT: Final = (
    r"(?:약(?![가-힣]*(?:국|사|초|수))|영양제|보충제|건강기능식품|비타민(?:\s*[A-Da-d])?|오메가\s*(?:3|쓰리)|유산균|홍삼|루테인|마그네슘|밀크\s*씨슬"
    rf"|{'|'.join(map(spaced, DRUG_NAMES))})"
)
_RECOMMEND: Final = re.compile(
    rf"{_PRODUCT}(?:을|를|은|는|이|가|도|으로|로|이나|나)?\s*(?:좀|하나|한\s*개|종류)?\s*"
    r"(?:추천(?!량)|골라|(?:뭐|뭘|무엇을|어떤\s*(?:거|걸|게|것))[가를]?\s*(?:좋|먹(?!었|은)|사))"
    rf"|(?:무슨|좋은|추천할\s*만한|나한테\s*맞는|필요한)\s*{_PRODUCT}",
    re.IGNORECASE,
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


def _any_spacing(phrases: tuple[str, ...]) -> re.Pattern[str]:
    """구 안의 띄어쓰기를 붙이거나 여러 칸 띄어도 잡음 ("약 끊" → "약끊", "약  끊").

    질문의 띄어쓰기를 통째로 지우면 "옥수수 술"이 "수술"이 되므로, 구에 원래 있는 자리만 봄.
    """
    return re.compile("|".join(r"\s*".join(map(re.escape, phrase.split())) for phrase in phrases))


_MEDICAL: Final = _any_spacing(MEDICAL_PHRASES)
_FALLBACK_MEDICAL: Final = _any_spacing(FALLBACK_MEDICAL_PHRASES)
_DRUG_ONLY: Final = _any_spacing(DRUG_ONLY_PHRASES)
_HEALTH: Final = _any_spacing(HEALTH_WORDS)


def _mentions_drug(question: str) -> bool:
    if not _TAKEN_TOGETHER.search(question):
        question = _DRUG_FOOD.sub("", question)
    return "약" in question or any(name in question for name in DRUG_NAMES)


def wants_recommendation(question: str) -> bool:
    """약이나 영양제를 골라 달라는 질문. 챗봇은 고르지 않음."""
    return bool(_RECOMMEND.search(_DRUG_FOOD.sub(" ", _NOT_DRUG.sub(" ", question))))


def is_medical(question: str) -> bool:
    if wants_recommendation(question) or _DRUG_NAME_ASKED.search(question):
        return True
    # 약 자체를 묻는 구가 먼저. 기록 질문에 약 얘기만 섞이면 ("혈압약 먹는데 나트륨 괜찮아?") 구가 안 걸려 기록 쪽으로 감
    question = _NOT_DRUG.sub(" ", question)
    if not _mentions_drug(question):
        question = _HOW_MANY_TELL.sub(" ", question)
    if _MEDICAL.search(question):
        return True
    return bool(_DRUG_ONLY.search(question)) and _mentions_drug(question)


async def classify_intent(question: str) -> Intent:
    if is_medical(question) or _FALLBACK_MEDICAL.search(_NOT_DRUG.sub(" ", question)):
        return "MEDICAL"
    if _HEALTH.search(question):
        return "HEALTH_RECORD"
    return "OUT_OF_SCOPE"
