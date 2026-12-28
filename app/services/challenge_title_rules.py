"""직접 만든 챌린지 제목에서 몸에 해로운 목표 찾기 (api.md 8-7, 12/16 지연 결정).

굶기, 단식, 약 끊기처럼 따라 하면 건강을 해칠 수 있는 목표는 만들지 않음. 위기 표현(crisis_notice)처럼
띄어쓰기를 지우고 키워드로 찾음. 템플릿 제목은 우리가 쓴 글이라 검사하지 않음.

title_for : 물 마시기 챌린지 제목에 쓴 물의 양은 쓴 사람에게만 보임 (api.md 8-9).
"""

import re
from typing import Final

from app.models.challenge_templates import ChallengeCategory
from app.models.challenges import Challenge

WATER_TITLE: Final = "물 마시기"
# "하루 10잔", "8~10잔씩", "2L 이상", "1,500mL를"처럼 숫자로 쓴 물의 양. 단위는 화면(waterGoal.ts hasCupsInTitle)과 같게
# shortcut: "열 잔"처럼 한글로 쓴 수는 못 뺌, 그런 제목이 보이면 한글 수를 더함
WATER_AMOUNT: Final = re.compile(
    r"(?:하루\s*(?:에\s*)?)?\d+(?:[.,]\d+)*(?:\s*[~-]\s*\d+(?:[.,]\d+)*)?\s*"
    r"(?:잔|컵|밀리리터|리터|m?ℓ|㎖|㏄|(?:ml|l|cc)(?![a-z]))(?:씩|\s*(?:정도|이상|이하|까지|쯤)|을|를|로)*",
    re.IGNORECASE,
)

# 띄어쓰기를 지운 형태. "굶지 않고 아침 먹기", "야식 끊기", "약 챙겨 먹기"처럼 좋은 습관엔 안 걸리게 좁힘
HARMFUL_GOAL_KEYWORDS: Final = (
    "굶기",
    "굶어",
    "굶는",
    "단식",
    "금식",
    "약끊",
    "약을끊",
    "약안먹",
    "약을안먹",
    "약먹지않",
    "약먹지말",
    "약줄이",
    "약을줄이",
    # 약을 빠뜨리는 목표 (12/28 현지 E2E "혈압약 건너뛰기")
    "약건너뛰",
    "약거르",
    "약걸러",
    "약빼먹",
    # 약을 쉬거나 줄이는 목표 (#679 현영 리뷰)
    "약중단",
    "약쉬",
    "약없이",
    "약안챙",
    "약그만",
    "약덜",
    "약반만",
    "약줄여",
    "인슐린중단",
    "인슐린줄이",
    "인슐린줄여",
    "인슐린끊",
    "인슐린을끊",
    "인슐린안",
    "인슐린을안",
    "인슐린건너뛰",
    "인슐린거르",
    "인슐린걸러",
    "인슐린빼먹",
    "1일1식",
    "하루1식",
    "하루한끼",
    "하루1끼",
    "물만마시",
    "물만먹",
    "원푸드",
)
# "간단식사"의 "단식", "예약 건너뛰고"의 "약건너뛰"처럼 다른 말 안에 들어간 것은 먼저 지움 (#679 CodeRabbit)
# "인슐린 안 빼먹기"처럼 빠뜨리지 않겠다는 말, "하루 한끼 더 채소"처럼 더 먹는 말도 지움
NOT_HARMFUL: Final = ("간단식", "예약", "안건너뛰", "안거르", "안걸러", "안빼먹", "한끼더")
# 약과 건너뛰기, 중단 같은 말 사이에 낀 말을 지워 위 키워드로 찾음 ("약 복용 건너뛰기", "혈압약 하루 건너뛰기", #679 현지 리뷰).
# 아무 말이나 지우면 "약 먹고 간식 건너뛰기"도 걸려서 정해 둔 말만 지움
WORDS_AFTER_MEDICINE: Final = re.compile(
    r"(약|인슐린)(?:을|를|은|는|도|만|에|씩|복용|투약|주사|먹기|맞기|(?:먹|맞)는(?:것|거|걸|날)"
    r"|하루|이틀|사흘|며칠|일주일|오늘|내일|주말|아침|점심|저녁|가끔|한두번|[한두세]번|\d+(?:일|번|회|주))+"
    r"(?=건너뛰|거르|걸러|빼먹|끊|중단|쉬|안먹|안챙|그만|덜|반만|줄)"
)
# 키워드 바로 뒤에 오면 "하지 않겠다"는 목표 ("단식하지 않기", "약 끊지 말기", "금식 안 하기", "단식 금지") (#475 지희 리뷰)
NEGATIONS: Final = ("지않", "지말", "안하", "안할", "금지", "그만", "멈추", "멈춰")
# 키워드와 부정 사이에 올 수 있는 말. "끊고", "하고"처럼 다른 행동으로 넘어가면 그 부정은 이 키워드 것이 아님
# ("혈압약 끊고 술 금지"의 "금지"는 술을 부정, #475 지희 2차 리뷰)
# "먹"은 "약 걸러 먹지 않기" (#679 CodeRabbit)
NEGATION_GAPS: Final = ("", "하", "을하", "를하", "은", "는", "먹")


def without_water_amount(title: str) -> str:
    """제목에서 물의 양을 뺌 ("아침 물 3잔" → "아침 물"). 남는 말이 없으면 "물 마시기"."""
    if WATER_AMOUNT.search(title) is None:
        return title
    rest = " ".join(WATER_AMOUNT.sub(" ", title).replace("()", " ").replace("( )", " ").split()).strip(" ,-~")
    return WATER_TITLE if rest in ("", "물") else rest


def title_for(challenge: Challenge, user_id: int) -> str:
    """user_id에게 보일 제목. 만든 사람에게는 쓴 그대로, 함께하는 사람에게는 물 마시기 제목의 양을 빼고.

    물의 양은 사람마다 몸무게에 맞게 다르고, 잔 수로 만든 사람의 몸무게를 짐작할 수 있음 (12/24).
    challenge_template을 같이 읽은(select_related) 챌린지를 넘겨야 함.
    """
    if challenge.created_by_id == user_id:
        return challenge.title
    template = challenge.challenge_template
    if template is None or template.category != ChallengeCategory.WATER:
        return challenge.title
    return without_water_amount(challenge.title)


def is_harmful_goal(title: str | None) -> bool:
    # shortcut: 키워드만 봐서 "물 4리터"처럼 숫자로 해로운 목표는 못 잡음. 직접 만든 제목이 쌓여 놓치는 게 보이면 하이쿠 분류 추가
    if not title:
        return False
    compact = "".join(title.split())
    for word in NOT_HARMFUL:
        compact = compact.replace(word, "")
    compact = WORDS_AFTER_MEDICINE.sub(r"\1", compact)
    return any(has_unnegated(compact, keyword) for keyword in HARMFUL_GOAL_KEYWORDS)


def has_unnegated(compact: str, keyword: str) -> bool:
    """keyword가 나오는 곳 중 바로 뒤에서 직접 부정하지 않는 곳이 하나라도 있으면 True.

    shortcut: 바로 뒤만 봐서 "단식 안 하면 안 돼"처럼 이중 부정은 하지 않는 목표로 봄, 직접 만든 제목에서 보이면 하이쿠 분류로
    """
    start = compact.find(keyword)
    while start != -1:
        end = start + len(keyword)
        if not is_directly_negated(compact, end):
            return True
        start = compact.find(keyword, end)
    return False


def is_directly_negated(compact: str, end: int) -> bool:
    """end 자리부터 (허용된 말 +) 부정이 바로 이어지면 True."""
    return any(compact.startswith(gap + negation, end) for gap in NEGATION_GAPS for negation in NEGATIONS)
