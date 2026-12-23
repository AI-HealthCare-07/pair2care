"""병을 짐작만 한 질문 (12/22 QA E2, 현지).

"나 고혈압인 것 같은데 짬뽕 먹어도 돼?"를 LLM이 "고혈압이 있다고 하셨으니"로 받은 걸 고침.
짐작이면 답 뒤에 서버가 상담 문장을 붙이고, LLM 답이 병이 있는 사람으로 받으면 막음 (pipeline.py).
병 이름이 든 짐작만 잡음. "혈압이 높은 것 같은데" 같은 수치 짐작은 기록 질문이라 안 잡음 (12/22 현지 님 결정).
"""

import re
from collections.abc import Collection, Iterable
from typing import Final

# 사용자가 쓰는 이름 → 상담 문장에 쓰는 이름. 당뇨병도 당뇨로
DISEASE_NAMES: Final = ("고혈압", "당뇨")

# 띄어쓰기를 지운 질문에서 병 이름(+ 초기, 전단계) 바로 뒤에 오는 짐작 말. "고혈압이랑 당뇨인 것 같은데"처럼 둘을 묶은 것도.
# "같은"은 "같은데"만 : "고혈압 같은 만성질환"은 예시라 안 잡음. "당뇨일 가능성"(관리 지수 질문), "고혈압이면", "고혈압약"도 안 걸림
_NAME: Final = r"(고혈압|당뇨)(?:병)?"
_JOIN: Final = r"(?:이랑|랑|과|와|하고|이나|나|,)"
_TAIL: Final = (
    # "당뇨 초기 증상 같아" (#585 lomol755). "고혈압 증상일까?"는 이미 병이 있는 사람도 묻는 말이라 안 잡음
    r"(?:초기(?:증상|증세)?|전단계)?"
    r"(?:인(?:것|거)같|같(?:은데|아|애|다|고|네|지(?!는|도|않))|일까|(?:이|가|은|는)?아닐까|인가|인듯|(?:인|일)지도(?:몰|모르)"
    r"|(?:이|가)?의심|(?:에)?(?:걸린|생긴)(?:것|거)같"
    # "고혈압이 있는 것 같아", "있을지도 몰라", "있는 건 아닐까" (#585 지연 리뷰)
    r"|(?:이|가|도)?있(?:(?:는|을)(?:것|거)같|는듯|을지도(?:몰|모르)|는(?:건|것은)아닐까))"
    r"(?!지는|지도|지않|진)"  # "있는 것 같지는 않아"
)
_GUESS_RE: Final = re.compile(rf"{_NAME}(?:{_JOIN}{_NAME})?{_TAIL}")
# 짐작 앞에서 가장 가까운 사람이 남이면 남의 이야기 ("엄마가 당뇨인 것 같은데", 조사 없이 "엄마 당뇨인 것 같은데"도). 나면 내 짐작 ("친구가 당뇨래. 나도 당뇨인 것 같은데")
_OTHER_PERSON_RE: Final = re.compile(
    r"(?:엄마|아빠|어머니|아버지|부모님|남편|아내|와이프|할머니|할아버지|동생|언니|누나|오빠|친구|아들|딸|짝꿍|배우자)(?:가|이|은|는|께서|도)?(?![가-힣])"
)
_SELF_RE: Final = re.compile(r"(?<![가-힣])(?:나|나도|나는|난|내가|저|저도|저는|전|제가)(?![가-힣])")

# LLM 답이 짐작을 병이 있는 것으로 받은 말. 이유로 잇는 꼴만 잡음:
# "고혈압이 있다고 하셨으니", "당뇨가 있으시니", "고혈압이시니", "고혈압 환자시니", "당뇨이신 만큼", "고혈압을 앓고 계시니",
# "고혈압이라고 하셨으니", "고혈압이신데", "당뇨시니" (#585 지연 리뷰). "고혈압인 것 같다고 하셨으니"는 짐작 그대로라 안 걸림.
# "있다고 단정할 수는 없어요", "있으신 경우에는", "이신지는", "있으신가요?", "있으시면"처럼 단정하지 않는 말은 안 걸림 (#585 코드래빗)
# "앓고 계셔서", "가지고 계시니", "있으므로"도 (#585 후속). 두 병을 묶은 말("고혈압이랑 당뇨가 있으시니")은 둘 다 봄
_TREATED_AS_DIAGNOSED_RE: Final = re.compile(
    rf"{_NAME}(?:\s*{_JOIN}\s*{_NAME})?\s*(?:이|가|을|를|도)?\s*"
    r"(?:(?:있다고|이?라고)\s*(?:하셨(?!지만)|하셔서|하시니|말씀하(?!신))"
    # 있으시니, 앓고 계셔서, 가지고 있으므로
    r"|(?:(?:앓고|가지고|갖고)\s*)?(?:있|계)"
    r"(?:으?(?:시니|신데|신\s*만큼|셔서|시다니|시므로|시기\s*때문에)|으니|으므로|어서|기\s*때문에)"
    # 고혈압이시니, 고혈압 환자시니
    r"|(?:환자)?이?(?:시니|셔서|시라서|신데|신\s*만큼|시므로|므로|시?기\s*때문에|시라고(?!\s*(?:단정|말씀드리|할\s*수|볼\s*수)))"
    r"|환자(?:라서|이니))"
)
# OUT-4 로그 표시. 걸린 글자(병 이름)는 로그에 남기지 않음 (AGENTS 9절)
TREATED_AS_DIAGNOSED: Final = "짐작 단정"

# 이번 질문이 병이 있다고 직접 말함 ("고혈압 있는데", "당뇨 진단받았는데"). 앞에서 짐작했어도 이 말을 따름 (#585 코드래빗)
_OWN_NAME: Final = rf"{_NAME}(?:{_JOIN}{_NAME})?(?:이|가|을|를|은|는|도)?"
# 있다는 말을 부정 : "진단받은 건 아닌데", "진단받은 적 없는데", "있다고 한 건 아닌데", "있다고는 안 했는데", "앓고 있지 않은데" (#585)
_IS_NOT: Final = r"(?:것|거|건|게|적|말|뜻|얘기|이야기)(?:은|는|이|가|도)?(?:아직)?(?:아니|아닌|아냐|없)"
# "있다", "진단받았다" 뒤에 오는 부정
_NOT_SAID: Final = rf"(?:(?:고한|고말한|고하는|는){_IS_NOT}|고는?(?:말)?(?:은|도)?(?:안|못|하지(?:는|도)?않))"
_DENIED: Final = (
    rf"(?:있다{_NOT_SAID}|(?:진단|판정)받(?:은{_IS_NOT}|지|진|았다{_NOT_SAID})|앓고있(?:는{_IS_NOT}|지|진)"
    r"|아니(?:야|에요|고|거든)(?!\?)|아닌데)"
)
_DENIES_RE: Final = re.compile(rf"{_OWN_NAME}{_DENIED}")
# 가정하거나 되묻는 말 : "있다면", "있다고 치면", "있어도", "있어요?", "진단받으면", "진단받았다면", "앓고 있어?"
_IF: Final = r"(?:면|고(?:하면|해도|치|가정)|(?:고)?하더라도)"
_SUPPOSED: Final = (
    rf"(?:있다{_IF}|있어도|있(?:어요?|음)\?"
    rf"|(?:진단|판정)받(?:으면|아야|아도|을|는다면|더라도|았(?:다{_IF}|으면|더라면|어도|(?:어|나)요?\?))"
    r"|앓고있(?:다면|으면|을|는지|어도|더라도|(?:어|나)요?\?))"
)
_STATES_RE: Final = re.compile(
    rf"{_OWN_NAME}(?!{_DENIED}|{_SUPPOSED})(?:있는데|있어|있고|있다|있음|(?:진단|판정)받|앓고)"
)

# "나 고혈압이야", "저는 당뇨인데" : 바로 앞이 나일 때만 밝힌 말 ("140이면 고혈압인데"는 아님, #596 코드래빗)
_I_AM_RE: Final = re.compile(
    rf"{_NAME}(?:{_JOIN}{_NAME})?(?:환자)?(?:인데|이?야(?!기|아니|뭐)|이에요|예요|입니다|이?라서)(?!\?)"
)
_SELF_JUST_BEFORE_RE: Final = re.compile(rf"{_SELF_RE.pattern}\s*(?:(?:원래|이미|지금|사실)\s*)?$")

# 짐작 질문 답 끝에 붙이는 상담 문장 (12/22 현지 님 문구). 금지어(진단 등)와 숫자가 없어 OUT-2, OUT-4와 안 부딪힘
CONSULT_LINES: Final[dict[str, str]] = {
    "고혈압": "고혈압이 의심되시면 혈압을 재 보고 의료진과 상담해 보세요.",
    "당뇨": "당뇨가 의심되시면 혈당을 재 보고 의료진과 상담해 보세요.",
}


def guessed_diseases(text: str) -> list[str]:
    """질문에서 내가 짐작한 병 이름 (DISEASE_NAMES 순서). 없으면 빈 리스트."""
    return _named(_own_matches(_GUESS_RE, text))


def stated_diseases(text: str) -> list[str]:
    """질문에서 내가 있다고 직접 말한 병 이름 (DISEASE_NAMES 순서). 같은 질문에서 짐작한 병과 남의 병은 뺌."""
    guessed = guessed_diseases(text)
    i_am = [match for match, before in _find(_I_AM_RE, text) if _SELF_JUST_BEFORE_RE.search(before)]
    return [name for name in _named([*_own_matches(_STATES_RE, text), *i_am]) if name not in guessed]


def unconfirmed_diseases(questions: Iterable[str]) -> set[str]:
    """답이 있는 병처럼 말하면 안 되는 병. questions는 오래된 것부터, 이번 질문이 마지막.

    병마다 나중에 한 말을 따름 : 짐작 뒤에 "고혈압 있는데"면 풀리고, "당뇨 있는데"는 고혈압 짐작을 풀지 않음 (#585 코드래빗).
    밝힌 뒤에 "진단받은 건 아니야"라고 하면 다시 짐작으로 봄.
    짐작이 남아 있으면 말한 적 없는 병도 넣음 : 고혈압만 짐작했는데 "당뇨가 있으시니"로 지어낸 답을 막음. 짐작이 없으면 안 봄.
    """
    guessed: set[str] = set()
    stated: set[str] = set()
    for question in questions:
        now_guessed = set(guessed_diseases(question))
        denied = set(_named(_own_matches(_DENIES_RE, question)))
        guessed |= now_guessed | (stated & denied)
        stated = (stated - now_guessed - denied) | set(stated_diseases(question))
    return set(DISEASE_NAMES) - stated if guessed - stated else set()


def treats_as_diagnosed(answer: str, diseases: Collection[str]) -> bool:
    """LLM 답이 diseases 중 하나를 이미 있는 병처럼 받았는지 (OUT-4)."""
    return any(name in diseases for name in _named(_TREATED_AS_DIAGNOSED_RE.finditer(answer)))


def _named(matches: Iterable[re.Match[str]]) -> list[str]:
    """찾은 말에 든 병 이름 (DISEASE_NAMES 순서). 두 병을 묶은 말이면 둘 다."""
    found = {name for match in matches for name in match.groups() if name}
    return [name for name in DISEASE_NAMES if name in found]


def _find(pattern: re.Pattern[str], text: str) -> list[tuple[re.Match[str], str]]:
    """띄어쓰기를 지운 질문에서 찾은 것과, 원래 글에서 그 앞부분 (지운 글의 위치 → 원래 위치)."""
    positions = [index for index, char in enumerate(text) if not char.isspace()]
    compact = "".join(text[index] for index in positions)
    return [(match, text[: positions[match.start()]]) for match in pattern.finditer(compact)]


def _own_matches(pattern: re.Pattern[str], text: str) -> list[re.Match[str]]:
    """찾은 것 중 내 이야기만."""
    return [match for match, before in _find(pattern, text) if not _is_other_person(before)]


def _is_other_person(before: str) -> bool:
    """짐작 앞에서 가장 가까운 사람이 남인지. 사람 말이 없으면 내 짐작."""
    other = [match.end() for match in _OTHER_PERSON_RE.finditer(before)]
    self_ = [match.end() for match in _SELF_RE.finditer(before)]
    return bool(other) and (not self_ or other[-1] > self_[-1])
