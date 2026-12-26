"""짝꿍이 내 기록이나 토닥과 한 대화를 볼 수 있는지 묻는 질문 (12/26 QA : 범위 밖 안내만 나와 대화 전에 공개 여부를 알 수 없었음).

공개 범위는 정해진 사실이라 LLM 없이 고정 문장으로 답함. 보이는 것이 바뀌면(api.md 8장 공통 원칙, 8-12 응원, 8-15 정원) 문장도 고침.
"""

import re
from typing import Final

PARTNER_VIEW_ANSWER: Final = (
    "짝꿍은 회원님의 건강 기록과 저와 나눈 대화를 볼 수 없어요. 혈압, 혈당, 체중, 식단, 검진 결과, 설문 답, 관리 지수도 마찬가지예요.\n\n"
    "짝꿍에게 보이는 건 닉네임, 보낸 응원, 같이 하는 챌린지(이름, 날짜별 완료 여부, 주간 목표 횟수), "
    "정원의 나무와 펫(펫 이름도), 나무가 다 자라면 열리는 선물이나 벌칙이에요."
)

# 보는 사람이 짝꿍일 때만. "짝꿍한테"는 그대로 보고, "짝꿍이, 도, 은"은 짝꿍의 기록을 묻는 말("짝꿍도 혈압 기록하는데
# 내가 볼 수 있어?")일 수 있어서 내 것이라는 말이 같이 있을 때만 (#671 현지 님, 성은 님 리뷰)
_PARTNER: Final = r"(?:짝꿍|상대방?|파트너)(?:님)?"
_TO_PARTNER: Final = rf"{_PARTNER}(?:한테|에게|께)(?:도|는|서)?(?=[\s,])"
_PARTNER_SEES: Final = rf"{_PARTNER}(?:이|가|도|은|는)(?=[\s,])"
_MY_OWN: Final = re.compile(
    rf"(?<![가-힣])(?:내|제)\s+(?!{_PARTNER})"
    r"|(?<![가-힣])(?:내|제)가\s+(?:\S+\s+)?(?:쓴|한|적은|먹은|말한|물어본|기록한|남긴|올린|잰)(?![가-힣])"
    rf"|여기|이\s*(?:대화|채팅)|(?:대화|채팅|챗봇|토닥).*{_PARTNER}"  # "토닥이랑 한 대화 짝꿍이 볼 수 있어?"
)
_MINE: Final = r"기록|대화|채팅|챗봇|질문|물어본|말한|혈압|혈당|체중|몸무게|식단|먹은|건강|검진|결과지|설문|관리\s*지수|위험도|개인\s*정보|내\s*정보"
_SEEN: Final = (
    r"볼\s*수|보(?:여|이나|이는|이니|일까|나\s*요|나\?|니\?|는지|는\s*거)|봐(?:요)?\s*\?|읽(?:어|을|나|는)|알\s*(?:수|게\s*(?:돼|되))"
    r"|공유\s*(?:돼|되|가|될)|공개\s*(?:돼|되|가|될)|전달\s*(?:돼|되|될)|(?:넘어|노출)\s*(?:가|돼|되)"
)


def _asks_view(viewer: str) -> re.Pattern[str]:
    return re.compile(rf"{viewer}(?=.*(?:{_MINE})).*?(?:{_SEEN})|(?:{_MINE}).*{viewer}.*?(?:{_SEEN})")


_SHOWN_TO_PARTNER: Final = _asks_view(_TO_PARTNER)
_PARTNER_LOOKS: Final = _asks_view(_PARTNER_SEES)
# 짝꿍 쪽을 보여 달라거나("짝꿍이 한 챌린지 기록 보여 줘") 내가 보여 주려는 말. "보여 주는 거야?", "보여 주나요?"는 묻는 말이라 뺌
_NOT_ASKING: Final = re.compile(
    r"보여\s*(?:줘|줄|달|주(?!는\s*(?:거|건|지)|나요|나\?|니\?))"
    rf"|{_PARTNER}(?:이|가)\s*(?:한|먹은|보낸|쓴|적은|키운|기록한)\s"
)


def asks_partner_view(question: str) -> bool:
    """짝꿍이 내 것을 볼 수 있는지 묻는 질문."""
    if _NOT_ASKING.search(question):
        return False
    is_about_me = _PARTNER_LOOKS.search(question) and _MY_OWN.search(question)
    return bool(_SHOWN_TO_PARTNER.search(question) or is_about_me)
