"""병을 짐작만 한 질문 찾기 (E2, 12/22 QA). 진단받은 것처럼 답하지 않고 상담 문장을 붙이는 데 씀."""

from unittest import TestCase

from ai_worker.chatbot.disease_guess import guessed_diseases, states_disease, treats_as_diagnosed


class TestGuessedDiseases(TestCase):
    def test_finds_own_guess(self) -> None:
        cases = {
            "나 고혈압인 것 같은데 짬뽕 먹어도 돼?": ["고혈압"],
            "당뇨인 것 같아": ["당뇨"],
            "나 고혈압일까?": ["고혈압"],
            "혹시 당뇨 아닐까?": ["당뇨"],
            "나 당뇨병인가 봐": ["당뇨"],
            "고혈압 같은데 라면 괜찮아?": ["고혈압"],
            "고혈압이랑 당뇨인 것 같은데 뭐 먹지?": ["고혈압", "당뇨"],
            "당뇨인가?": ["당뇨"],
            "당뇨 의심돼": ["당뇨"],
            "고혈압이 의심되는데 오늘 나트륨 알려 줘": ["고혈압"],  # #585 코드래빗
            "당뇨 걸린 것 같아": ["당뇨"],
            "고혈압 생긴 것 같아": ["고혈압"],
            "고혈압 초기인 것 같은데": ["고혈압"],
            "당뇨 전단계 같은데": ["당뇨"],
            "고혈압 같아서 걱정이야": ["고혈압"],
            # 남 얘기가 섞여도 가장 가까운 사람이 나면 내 짐작
            "딸이 사 온 짬뽕, 나 고혈압인 것 같은데": ["고혈압"],
            "동생이랑 나 둘 다 당뇨인 것 같은데": ["당뇨"],
            "아들이 아니라 내가 고혈압인 것 같아": ["고혈압"],
            "친구가 당뇨래. 나도 당뇨인 것 같은데": ["당뇨"],
        }
        for question, diseases in cases.items():
            with self.subTest(question=question):
                assert guessed_diseases(question) == diseases

    def test_ignores_diagnosis_condition_risk_and_others(self) -> None:
        for question in (
            "고혈압 있는데 짬뽕 먹어도 돼?",
            "당뇨 있으면 당류 기준이 달라져?",
            "나 당뇨일 가능성 있어?",  # 관리 지수 질문
            "고혈압이면 기준이 낮아져?",
            "당뇨면 더 먹어도 되나?",
            "고혈압은 아닌 것 같은데",
            "엄마가 당뇨인 것 같은데",
            "어제 혈압이 좀 높은 것 같은데",  # 수치 짐작은 안 잡음 (12/22 현지 님)
            "짬뽕 먹어도 돼?",
            "고혈압 같은 만성질환 예방하려면 뭐 먹어?",  # 예시로 든 "같은"
            "당뇨 같은 거 예방하려면",
            "고혈압약 먹는데 괜찮아?",
            "엄마가 고혈압인가 봐",
            "엄마 당뇨인 것 같은데 오늘 내 혈당 알려 줘",  # 조사 없는 남 얘기 (#585 코드래빗)
        ):
            with self.subTest(question=question):
                assert guessed_diseases(question) == []


class TestTreatsAsDiagnosed(TestCase):
    def test_catches_having_disease(self) -> None:
        for answer in (
            "고혈압이 있다고 하셨으니 짜요.",
            "당뇨가 있으시니 줄여 보세요.",
            "고혈압이시니 국물은 덜 드세요.",
            "고혈압이 있으니 줄이세요.",
            "당뇨가 있으니까 줄이세요.",
            "고혈압 환자시니 줄이세요.",
            "당뇨이신 만큼 줄이세요.",
            "고혈압을 앓고 계시니 줄이세요.",
        ):
            with self.subTest(answer=answer):
                assert treats_as_diagnosed(answer)

    def test_lets_condition_and_other_words_pass(self) -> None:
        for answer in (
            "고혈압이 있으시면 나트륨을 신경 써 보세요.",
            "당뇨이시면 당류를 봐요.",
            "기록이 있으시니 1820mg이에요.",
        ):
            with self.subTest(answer=answer):
                assert not treats_as_diagnosed(answer)


class TestStatesDisease(TestCase):
    def test_question_that_says_having_disease(self) -> None:
        assert states_disease("고혈압 있는데 짬뽕 먹어도 돼?")
        assert states_disease("당뇨 진단받았는데 라면은?")
        for question in ("그럼 라면은?", "나 고혈압인 것 같은데", "고혈압 같은 만성질환"):
            with self.subTest(question=question):
                assert not states_disease(question)
