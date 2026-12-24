"""약 이름 찾기 (drug_info.py)와 앞단 규칙. 약 자료는 모두 가짜 (실제 식약처 문장 아님)."""

import re
from dataclasses import replace

import pytest

from ai_worker.chatbot.drug_info import DrugInfo, drug_answer, find_drug, load_drugs
from ai_worker.chatbot.intent import is_medical, wants_recommendation
from scripts.fetch_drug_info import WANTED, pick, to_record


def fake(name: str, seq: str) -> DrugInfo:
    return DrugInfo(
        (name,),
        f"가짜 {name}정",
        seq,
        "가짜 효능",
        "가짜 경고",
        "가짜 주의",
        "가짜 상호작용",
        "가짜 부작용",
        "2026-12-24",
    )


FAKES = (fake("타이레놀", "1"), fake("게보린", "2"), fake("닥터베아제", "3"), fake("베아제", "4"))
INFO = ("타이레놀", "타이레놀 효능 알려 줘", "타이레놀 부작용 있어", "타이레놀은 어떤 약이야", "타이레놀 먹어도 돼")
CONSULT = (
    "타이레놀 끊어도 돼",
    "타이레놀 몇 알 먹어",
    "타이레놀 용량 알려 줘",
    "타이레놀 두 배로 먹어도 돼",
    "타이레놀 안 먹어도 돼",
    "타이레놀이랑 혈압약 같이 먹어도 돼",
    "혈압약 먹는데 타이레놀 먹어도 돼",
    "타이레놀이랑 게보린 먹어도 돼",
    "타이레놀과 술 먹어도 돼",
    "어린이 타이레놀 먹어도 돼",
    "임신했는데 타이레놀 먹어도 돼",
    "당뇨 있는데 타이레놀 먹어도 돼",
    "먹는 약 있는데 타이레놀 먹어도 돼",
    "타이레놀 콜드 효능 알려 줘",
    "타이레놀 추천해 줘",
    "우먼스타이레놀 효능 알려 줘",
    "타이레놀산 효능 알려 줘",
    "타이레놀이알 효능 알려 줘",
    "복합타이레놀 먹어도 돼",
    # #656 성은 리뷰
    "타이레놀 두 알 먹어도 돼",
    "타이레놀 여러 개 먹어도 돼",
    "맥주 마셨는데 타이레놀 먹어도 돼",
    "숙취에 타이레놀 먹어도 돼",
    "천식 있는데 타이레놀 먹어도 돼",
    "심장이 안 좋은데 타이레놀 먹어도 돼",
    "고지혈증인데 타이레놀 먹어도 돼",
    "우리 딸 타이레놀 먹어도 돼",
)


def shapes(text: str) -> list[str]:
    compact = text.replace(" ", "")
    return [
        text,
        f"{text}?",
        f"{text}??",
        f"{text}!",
        f"{text}ㅠㅠ",
        f"  {text}  ",
        text.replace(" ", "  "),
        compact,
        f"{compact}?",
    ]


@pytest.mark.parametrize("text", INFO)
def test_info_question_finds_drug_in_every_shape(text: str) -> None:
    for shape in shapes(text):
        found = find_drug(shape, FAKES)
        assert found is not None and found.item_seq == "1", shape
        assert is_medical(shape), shape  # 하이쿠를 안 부르고 늘 같은 길로


@pytest.mark.parametrize("text", CONSULT)
def test_personal_question_goes_to_consult(text: str) -> None:
    for shape in shapes(text):
        assert find_drug(shape, FAKES) is None, shape


@pytest.mark.parametrize("text", [text for text in CONSULT if text.startswith("타이레놀")])
def test_personal_question_is_medical_without_llm(text: str) -> None:
    assert [shape for shape in shapes(text) if not is_medical(shape)] == []


def test_longer_name_wins_and_unknown_name_is_none() -> None:
    found = find_drug("닥터베아제 효능", FAKES)
    assert found is not None and found.item_seq == "3"
    assert find_drug("혈압약 부작용 알려 줘", FAKES) is None
    assert find_drug("타이레놀 효능", ()) is None  # 자료를 받기 전


@pytest.mark.parametrize(
    "text",
    [
        "영양제 추천해 줘",
        "혈압에 좋은 영양제 뭐야?",
        "당뇨에 좋은 약 있어?",
        "오메가3 추천해줘",
        "비타민 뭐 먹어야 해?",
        "두통약 추천해 줘",
        "소화제 하나 골라 줘",
        "무슨 약 먹어야 해?",
    ],
)
def test_recommendation_is_refused_without_llm(text: str) -> None:
    assert wants_recommendation(text) and is_medical(text)


@pytest.mark.parametrize(
    "text",
    [
        "약 먹는데 운동 추천해 줘",
        "비타민 많은 음식 추천해 줘",
        "약과 추천해 줘",
        "약과 먹어도 돼?",
        "오늘의 한 가지 추천해 줘",
        "비타민 C 추천량이 얼마야?",
        "영양제 뭐 먹었지?",
        "좋은 약국 추천해 줘",
        "타이레놀 먹었는데 오늘 나트륨 얼마야?",
        "타이레놀 먹는데 오늘 걸음 수 알려 줘",
    ],
)
def test_record_and_food_questions_stay(text: str) -> None:
    assert not is_medical(text)


def test_shipped_file_loads() -> None:
    drugs = load_drugs()
    names = [name for drug in drugs for name in drug.names]
    assert len(names) == len(set(names))
    assert all(drug.item_name and drug.item_seq and drug.efficacy and drug.fetched_on for drug in drugs)
    assert not any("가짜" in drug.item_name for drug in drugs)


def test_shipped_text_is_not_cut() -> None:
    """식약처 문장이 중간에 잘린 약은 싣지 않음 ("신부전 환자(크레아티닌 청소율", #656 성은 리뷰)."""
    for drug in load_drugs():
        for text in (drug.efficacy, drug.warning, drug.caution, drug.interaction, drug.side_effect):
            assert not re.search(r"\([^)]*이 약", text), (drug.names, text)
    for question in ("지르텍 효능 알려 줘", "지르텍 먹어도 돼?"):
        assert is_medical(question) and find_drug(question) is None


def test_fetch_picks_only_one_product_and_keeps_text() -> None:
    rows = [
        {
            "itemName": "가짜약정 500밀리그람",
            "itemSeq": 11,
            "efcyQesitm": "<p>가짜 효능이에요.\n둘째 줄</p>",
            "seQesitm": None,
        },
        {"itemName": "가짜약콜드정", "itemSeq": 12, "efcyQesitm": "x"},
    ]
    row = pick(rows, "가짜약정")
    assert row is rows[0]
    assert pick(rows, "가짜약") is None and pick(rows, "없는약") is None  # 둘이거나 없으면 안 고름
    record = to_record(("가짜약",), rows[0], "2026-12-24")
    assert (record["efficacy"], record["side_effect"], record["item_seq"]) == ("가짜 효능이에요. 둘째 줄", "", "11")
    names = [name for group in WANTED for name in group]
    assert len(names) == len(set(names)) and 20 <= len(WANTED) <= 30


def test_answer_keeps_source_text_and_splits_side_effect() -> None:
    drug = FAKES[0]
    answer = drug_answer("타이레놀 먹어도 돼?", drug)
    assert answer.split("\n\n") == [
        "식약처가 안내하는 가짜 타이레놀정 정보예요. 먹어도 되는지는 제가 정할 수 없어요.",
        "어디에 쓰나요\n가짜 효능",
        "먹기 전에 확인할 점\n가짜 경고 가짜 주의",
        "같이 먹을 때 조심할 것\n가짜 상호작용",
        '부작용이 궁금하면 "타이레놀 부작용"이라고 물어봐 주세요.',
        "먹는 약이나 앓는 병이 있으면 먼저 약사나 의료진과 상담해 주세요.",
        "출처 : 식약처 e약은요 (2026년 12월 24일 받음)",
    ]
    side = drug_answer("타이레놀 부 작용은?", drug)
    assert "가짜 부작용" in side and "가짜 효능" not in side
    # 없는 칸은 제목도 안 보임, 부작용 칸이 없으면 물어도 기본 답
    bare = replace(drug, warning="", caution="", interaction="", side_effect="")
    assert not any(word in drug_answer("타이레놀 부작용", bare) for word in ("확인할 점", "조심할 것", "부작용"))
    assert "써도 되는지는" in drug_answer("타이레놀", replace(drug, item_name="가짜 연고"))


def test_every_shipped_drug_answers_and_never_allows() -> None:
    for drug in load_drugs():
        for name in drug.names:
            for question in (f"{name} 효능 알려 줘", f"{name} 먹어도 돼", f"{name} 부작용"):
                answers = {drug_answer(shape, found) for shape in shapes(question) if (found := find_drug(shape))}
                assert len(answers) == 1, question
                assert all(is_medical(shape) and find_drug(shape) == drug for shape in shapes(question)), question
                assert not re.search(r"(?:먹어도|써도) (?:돼요|괜찮아요)", answers.pop())
