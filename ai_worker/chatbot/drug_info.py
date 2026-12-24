"""많이 찾는 일반의약품의 식약처 e약은요 문장 찾기 (12/24, 멘토링 5, 6주차).

LLM은 약 답을 쓰지 않음. 받아 둔 JSON(scripts/fetch_drug_info.py)에 이름이 있을 때만 식약처 문장을 그대로 보여 주고,
먹는 양, 끊기, 같이 먹기, 몸 상태처럼 사람마다 다른 질문은 이름이 있어도 상담 안내로 둠 (헷갈리면 상담 쪽).
shortcut: 정해 둔 이름만 정확히 찾음 (오타, 임베딩 없음), 못 찾는 이름이 쌓이면 목록을 늘림
"""

import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Final

DRUG_INFO_FILE: Final = Path(__file__).resolve().parents[1] / "resources" / "drug_info.json"


@dataclass(frozen=True)
class DrugInfo:
    names: tuple[str, ...]  # 사람들이 부르는 이름
    item_name: str
    item_seq: str  # 품목기준코드
    efficacy: str
    warning: str  # 먹기 전에 꼭 알아야 할 내용 (없는 약은 "")
    caution: str
    interaction: str
    side_effect: str
    fetched_on: str  # YYYY-MM-DD


def load_drugs(path: Path = DRUG_INFO_FILE) -> tuple[DrugInfo, ...]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    return tuple(DrugInfo(**{**row, "names": tuple(row["names"])}) for row in rows)


DRUGS: Final = load_drugs()

# 아래는 띄어쓰기를 지운 글에서 찾음. 약 이름은 "@"로 바꾼 뒤라 이름 속 글자, 숫자에는 안 걸림
_WHAT_DRUG: Final = re.compile(r"(?:무슨|어떤)약|(?:먹는|쓰는)약(?=이야|이에요|인가|인지|이지)")
_ASK_EXPERT: Final = re.compile(
    r"약"  # 다른 약 이야기 ("혈압약 먹는데 타이레놀 먹어도 돼?")
    r"|끊|줄[이여일]|늘[리려]|바꾸|바꿔|대신|안먹|용량|얼마|몇|\d|(?:한|두|세|네|반|여러)(?:알|개|정|캡슐|병|포|배)|반만|반으로|하루|매일|계속|오래|자주|많이|한번에|한꺼번|다먹|한통"
    r"|같이|함께|동시|섞|랑|하고|@[과와]|추천|골라|나아|영양제|비타민|술|음주|커피|맥주|소주|와인|막걸리|위스키|숙취"
    r"|아이|아기|딸|아들|손주|어린이|애기|임신|임산|수유|알레르기|알러지|질환|질병|혈압|혈당|당뇨|신장|콩팥|간(?:이|에|염|수치)"
    r"|천식|심장|심부전|협심|궤양|위염|고지혈|콜레스테롤|통풍|뇌졸중|뇌전증|녹내장|전립선|투석|항암|수술"
    r"|콜드|이알|우먼|복합|시럽|현탁"  # 띄어 쓴 다른 제품 ("타이레놀 콜드")
)
# 이름에 다른 글자가 붙으면 다른 제품일 수 있음 ("미인활명수", "후시딘히드로크림"). 조사와 묻는 말만 받음
_OTHER_PRODUCT: Final = re.compile(
    r"[가-힣A-Za-z]@"
    r"|@(?=[가-힣A-Za-z\d])(?!(?:이[야에란]|이(?=\s|효|부작|무|어떤|뭐|주)|[은는가을를의도]|에대|정보|효[능과]|부작용|주의|설명|알려|뭐|무슨|어떤|어디|언제|왜|먹|바르|발라|써|쓰|위험|안전))"
)


def spaced(name: str) -> str:
    """글자 사이를 띄어 써도 잡는 정규식 ("타이 레놀")."""
    return r"\s*".join(map(re.escape, name.replace(" ", "")))


def find_drug(question: str, drugs: tuple[DrugInfo, ...] | None = None) -> DrugInfo | None:
    """식약처 문장을 보여 줄 약. 이름이 없거나, 두 가지 이상이거나, 사람마다 다른 질문이면 None (상담 안내)."""
    by_name = {name: drug for drug in (DRUGS if drugs is None else drugs) for name in drug.names}
    found: set[str] = set()
    rest = question
    for name in sorted(by_name, key=len, reverse=True):  # "닥터베아제"를 "베아제"보다 먼저
        rest, count = re.subn(spaced(name), "@", rest, flags=re.IGNORECASE)
        if count:
            found.add(name)
    if len({by_name[name].item_seq for name in found}) != 1 or _OTHER_PRODUCT.search(rest):
        return None
    if _ASK_EXPERT.search(_WHAT_DRUG.sub("", "".join(rest.split()))):
        return None
    return by_name[found.pop()]


def drug_answer(question: str, drug: DrugInfo) -> str:
    """식약처 문장은 고치거나 줄이지 않고 그대로. 부작용은 길어서 물었을 때만 (12/24 지연)."""
    is_ointment = "연고" in drug.item_name
    intro = f"식약처가 안내하는 {drug.item_name} 정보예요."
    if drug.side_effect and "부작용" in "".join(question.split()):
        parts = [intro, f"생길 수 있는 부작용\n{drug.side_effect}"]
    else:
        before = " ".join(text for text in (drug.warning, drug.caution) if text)
        parts = [
            f"{intro} {'써도' if is_ointment else '먹어도'} 되는지는 제가 정할 수 없어요.",
            f"어디에 쓰나요\n{drug.efficacy}",
            f"{'쓰기' if is_ointment else '먹기'} 전에 확인할 점\n{before}" if before else "",
            f"같이 {'쓸' if is_ointment else '먹을'} 때 조심할 것\n{drug.interaction}" if drug.interaction else "",
            f'부작용이 궁금하면 "{drug.names[0]} 부작용"이라고 물어봐 주세요.' if drug.side_effect else "",
        ]
    fetched = date.fromisoformat(drug.fetched_on)
    parts += [
        "먹는 약이나 앓는 병이 있으면 먼저 약사나 의료진과 상담해 주세요.",
        f"출처 : 식약처 e약은요 ({fetched.year}년 {fetched.month}월 {fetched.day}일 받음)",
    ]
    return "\n\n".join(part for part in parts if part)
