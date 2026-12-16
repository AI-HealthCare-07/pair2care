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


def is_harmful_goal(title: str | None) -> bool:
    # shortcut: 키워드만 봐서 "물 4리터"처럼 숫자로 해로운 목표는 못 잡음. 직접 만든 제목이 쌓여 놓치는 게 보이면 하이쿠 분류 추가
    if not title:
        return False
    compact = "".join(title.split())
    for word in NOT_HARMFUL:
        compact = compact.replace(word, "")
    return any(keyword in compact for keyword in HARMFUL_GOAL_KEYWORDS)
