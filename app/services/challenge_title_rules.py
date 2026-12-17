"""직접 만든 챌린지 제목에서 몸에 해로운 목표 찾기 (api.md 8-7, 12/16 지연 결정).

굶기, 단식, 약 끊기처럼 따라 하면 건강을 해칠 수 있는 목표는 만들지 않음. 위기 표현(crisis_notice)처럼
띄어쓰기를 지우고 키워드로 찾음. 템플릿 제목은 우리가 쓴 글이라 검사하지 않음.
"""

from typing import Final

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
    "인슐린끊",
    "인슐린안",
    "1일1식",
    "하루1식",
    "하루한끼",
    "하루1끼",
    "물만마시",
    "물만먹",
    "원푸드",
)
# "간단식사"의 "단식"처럼 다른 말 안에 들어간 것은 먼저 지움
NOT_HARMFUL: Final = ("간단식",)
# 키워드 바로 뒤에 오면 "하지 않겠다"는 목표 ("단식하지 않기", "약 끊지 말기", "금식 안 하기", "단식 금지") (#475 지희 리뷰)
NEGATIONS: Final = ("지않", "지말", "안하", "안할", "금지", "그만", "멈추", "멈춰")
# 키워드와 부정 사이에 올 수 있는 말. "끊고", "하고"처럼 다른 행동으로 넘어가면 그 부정은 이 키워드 것이 아님
# ("혈압약 끊고 술 금지"의 "금지"는 술을 부정, #475 지희 2차 리뷰)
NEGATION_GAPS: Final = ("", "하", "을하", "를하", "은", "는")


def is_harmful_goal(title: str | None) -> bool:
    # shortcut: 키워드만 봐서 "물 4리터"처럼 숫자로 해로운 목표는 못 잡음. 직접 만든 제목이 쌓여 놓치는 게 보이면 하이쿠 분류 추가
    if not title:
        return False
    compact = "".join(title.split())
    for word in NOT_HARMFUL:
        compact = compact.replace(word, "")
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
