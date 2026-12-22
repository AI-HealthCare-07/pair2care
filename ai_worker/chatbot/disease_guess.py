"""병을 짐작만 한 질문 (12/22 QA E2, 현지).

"나 고혈압인 것 같은데 짬뽕 먹어도 돼?"를 LLM이 "고혈압이 있다고 하셨으니"로 받은 걸 고침.
짐작이면 답 뒤에 서버가 상담 문장을 붙이고, LLM 답이 병이 있는 사람으로 받으면 막음 (pipeline.py).
병 이름이 든 짐작만 잡음. "혈압이 높은 것 같은데" 같은 수치 짐작은 기록 질문이라 안 잡음 (12/22 현지 님 결정).
"""

import re
from typing import Final

# 사용자가 쓰는 이름 → 상담 문장에 쓰는 이름. 당뇨병도 당뇨로
DISEASE_NAMES: Final = ("고혈압", "당뇨")

# 띄어쓰기를 지운 질문에서 병 이름(+ 초기, 전단계) 바로 뒤에 오는 짐작 말. "고혈압이랑 당뇨인 것 같은데"처럼 둘을 묶은 것도.
# "같은"은 "같은데"만 : "고혈압 같은 만성질환"은 예시라 안 잡음. "당뇨일 가능성"(관리 지수 질문), "고혈압이면", "고혈압약"도 안 걸림
_NAME: Final = r"(고혈압|당뇨)(?:병)?"
_JOIN: Final = r"(?:이랑|랑|과|와|하고|이나|나)"
_TAIL: Final = (
    r"(?:초기|전단계)?"
    r"(?:인것같|인거같|같(?:은데|아|애|다|고|네|지)|일까|아닐까|인가|인듯|인지도몰|(?:이|가)?의심|(?:에)?(?:걸린|생긴)(?:것|거)같)"
)
_GUESS_RE: Final = re.compile(rf"{_NAME}(?:{_JOIN}{_NAME})?{_TAIL}")
# 짐작 앞에서 가장 가까운 사람이 남이면 남의 이야기 ("엄마가 당뇨인 것 같은데", 조사 없이 "엄마 당뇨인 것 같은데"도). 나면 내 짐작 ("친구가 당뇨래. 나도 당뇨인 것 같은데")
_OTHER_PERSON_RE: Final = re.compile(
    r"(?:엄마|아빠|어머니|아버지|부모님|남편|아내|와이프|할머니|할아버지|동생|언니|누나|오빠|친구|아들|딸)(?:가|이|는|께서|도)?(?![가-힣])"
)
_SELF_RE: Final = re.compile(r"(?<![가-힣])(?:나|나도|나는|난|내가|저|저도|저는|전|제가)(?![가-힣])")

# LLM 답이 짐작을 병이 있는 것으로 받은 말. 이유로 잇는 꼴만 잡음:
# "고혈압이 있다고 하셨으니", "당뇨가 있으시니", "고혈압이시니", "고혈압 환자시니", "당뇨이신 만큼", "고혈압을 앓고 계시니".
# "있다고 단정할 수는 없어요", "있으신 경우에는", "이신지는", "있으신가요?", "있으시면"처럼 단정하지 않는 말은 안 걸림 (#585 코드래빗)
_TREATED_AS_DIAGNOSED_RE: Final = re.compile(
    r"(?:고혈압|당뇨)(?:병)?\s*(?:이|가|을|를)?\s*"
    r"(?:있다고\s*(?:하셨|말씀)|있으시니|있으셔서|있으시다니|있으니|이시니|이셔서|이시라서|이시라고|이신\s*만큼"
    r"|환자(?:시니|이시니|라서|이니)|앓고\s*계시니)"
)
# OUT-4 로그 표시. 걸린 글자(병 이름)는 로그에 남기지 않음 (AGENTS 9절)
TREATED_AS_DIAGNOSED: Final = "짐작 단정"

# 이번 질문이 병이 있다고 직접 말함 ("고혈압 있는데", "당뇨 진단받았는데"). 앞에서 짐작했어도 이 말을 따름 (#585 코드래빗)
_STATES_RE: Final = re.compile(
    r"(?:고혈압|당뇨)(?:병)?(?:이|가|을|를)?(?:있는데|있어|있고|있다|있음|진단받|판정받|앓고)"
)

# 짐작 질문 답 끝에 붙이는 상담 문장 (12/22 현지 님 문구). 금지어(진단 등)와 숫자가 없어 OUT-2, OUT-4와 안 부딪힘
CONSULT_LINES: Final[dict[str, str]] = {
    "고혈압": "고혈압이 의심되시면 혈압을 재 보고 의료진과 상담해 보세요.",
    "당뇨": "당뇨가 의심되시면 혈당을 재 보고 의료진과 상담해 보세요.",
}


def guessed_diseases(text: str) -> list[str]:
    """질문에서 내가 짐작한 병 이름 (DISEASE_NAMES 순서). 없으면 빈 리스트."""
    # 띄어쓰기를 지우고 찾되, 앞에 누가 있는지는 원래 글에서 봄 (지운 글의 위치 → 원래 위치)
    positions = [index for index, char in enumerate(text) if not char.isspace()]
    compact = "".join(text[index] for index in positions)
    found: set[str] = set()
    for match in _GUESS_RE.finditer(compact):
        if not _is_other_person(text[: positions[match.start()]]):
            found.update(name for name in match.groups() if name)
    return [name for name in DISEASE_NAMES if name in found]


def _is_other_person(before: str) -> bool:
    """짐작 앞에서 가장 가까운 사람이 남인지. 사람 말이 없으면 내 짐작."""
    other = [match.end() for match in _OTHER_PERSON_RE.finditer(before)]
    self_ = [match.end() for match in _SELF_RE.finditer(before)]
    return bool(other) and (not self_ or other[-1] > self_[-1])


def treats_as_diagnosed(answer: str) -> bool:
    """짐작한 병을 LLM 답이 이미 있는 병처럼 받았는지 (OUT-4, 짐작 질문이나 그 이어 묻기에서만 봄)."""
    return bool(_TREATED_AS_DIAGNOSED_RE.search(answer))


def states_disease(text: str) -> bool:
    """질문이 병이 있다고 직접 말했는지 (짐작이면 False)."""
    compact = "".join(text.split())
    return bool(_STATES_RE.search(compact)) and not guessed_diseases(text)
