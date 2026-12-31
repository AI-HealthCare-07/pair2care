import json
import unittest
from unittest.mock import AsyncMock

from ai_worker.tasks.llm_recommendation import (
    MEAL_PROMPT_VERSION,
    NO_EVIDENCE,
    generate_recommendation,
    load_guides,
    retrieve_guides,
)
from ai_worker.tasks.meal_recommendation_facts import (
    BROTH_MODEL_LABELS,
    NON_BROTH_MODEL_LABELS,
    is_broth_model_label,
    is_non_broth_model_label,
)


class MealRecommendationFactsTests(unittest.IsolatedAsyncioTestCase):
    def test_model_labels_from_erd(self) -> None:
        broth = (
            "갈비탕",
            "감자탕",
            "김치찌개",
            "냉면",
            "닭개장",
            "된장찌개",
            "떡만두국",
            "삼계탕",
            "설렁탕",
            "수제비",
            "순두부찌개",
            "육개장",
            "잔치국수",
            "짬뽕",
            "칼국수",
            "콩나물국",
        )
        for label in broth:
            with self.subTest(label=label):
                self.assertTrue(is_broth_model_label(label))
                self.assertFalse(is_non_broth_model_label(label))
        for label in ("간장게장", "닭볶음탕", "냉면_물냉면", "미등록", None):
            with self.subTest(label=label):
                self.assertFalse(is_broth_model_label(label))
                self.assertEqual(is_non_broth_model_label(label), label in ("간장게장", "닭볶음탕"))

    def test_sodium_boundary_and_missing(self) -> None:
        guides = load_guides()
        for sodium, expected in ((0, False), (664.9, False), (665, True), (666.9, True), (667, True), (900, True)):
            with self.subTest(sodium=sodium):
                ids = {
                    guide.id
                    for guide in retrieve_guides(
                        "MEAL_ALTERNATIVE", {"is_broth_dish": True, "sodium_mg": sodium}, guides
                    )
                }
                self.assertEqual("htn_less_salt" in ids, expected)
        self.assertEqual(retrieve_guides("MEAL_ALTERNATIVE", {"is_broth_dish": True}, guides), [])

    async def test_below_threshold_abstains_without_model(self) -> None:
        result = await generate_recommendation("MEAL_ALTERNATIVE", {"is_broth_dish": True, "sodium_mg": 664.9})
        self.assertEqual(result.content, NO_EVIDENCE)
        self.assertEqual(result.prompt_version, MEAL_PROMPT_VERSION)
        self.assertFalse(result.called_model)

    async def test_known_non_broth_sodium_candidate(self) -> None:
        selector = AsyncMock()
        selector.choose.return_value = ("meal_less_salty_seasoning", {"input_tokens": 7})
        result = await generate_recommendation(
            "MEAL_ALTERNATIVE",
            {"is_non_broth_dish": True, "is_broth_dish": False, "sodium_mg": 665},
            selector=selector,
        )
        self.assertTrue(result.called_model)
        self.assertIn("연하게", result.content)
        prompt, ids = selector.choose.await_args.args
        self.assertEqual(ids, ["meal_less_salty_seasoning"])
        self.assertNotIn("is_non_broth_dish", prompt)
        self.assertEqual(json.loads(prompt)["meal_facts"], {"sodium_mg": 665})

    def test_non_broth_boundary_and_unknown_labels(self) -> None:
        guides = load_guides()
        for label in ("간장게장", "닭볶음탕", "미등록", None):
            for sodium in (None, 664.9, 665, 900):
                with self.subTest(label=label, sodium=sodium):
                    facts = {
                        "is_broth_dish": is_broth_model_label(label),
                        "is_non_broth_dish": is_non_broth_model_label(label),
                        "sodium_mg": sodium,
                    }
                    ids = {g.id for g in retrieve_guides("MEAL_ALTERNATIVE", facts, guides)}
                    expected = (
                        {"meal_less_salty_seasoning"}
                        if label in ("간장게장", "닭볶음탕") and sodium is not None and sodium >= 665
                        else set()
                    )
                    self.assertEqual(ids, expected)
                    self.assertEqual(retrieve_guides("MEAL_ALTERNATIVE", {**facts, "is_drink": True}, guides), [])

    def test_non_broth_and_daily_regression(self) -> None:
        guides = load_guides()
        self.assertEqual(retrieve_guides("MEAL_ALTERNATIVE", {"is_broth_dish": False, "sodium_mg": 900}, guides), [])
        daily_ids = {guide.id for guide in retrieve_guides("DAILY_ACTION", {"is_hypertension_diagnosed": True}, guides)}
        self.assertIn("htn_less_salt", daily_ids)
        self.assertNotIn("meal_less_salty_seasoning", daily_ids)

    def _sodium_guide_ids(self, label: str, sodium: float) -> set[str]:
        facts = {
            "is_broth_dish": is_broth_model_label(label),
            "is_non_broth_dish": is_non_broth_model_label(label),
            "sodium_mg": sodium,
        }
        return {guide.id for guide in retrieve_guides("MEAL_ALTERNATIVE", facts, load_guides())}

    def test_new_broth_food_gets_leave_broth_guide(self) -> None:
        """27종 모델에서 더한 라면은 국물 남기기만, 경계 아래면 후보 없음 (REQ-LLM-002)."""
        self.assertEqual(self._sodium_guide_ids("라면", 665), {"htn_less_salt"})
        self.assertEqual(self._sodium_guide_ids("라면", 664.9), set())

    def test_new_non_broth_foods_get_less_salty_guide(self) -> None:
        """27종 모델에서 더한 나머지 8종은 간을 연하게만, 경계 아래면 후보 없음 (REQ-LLM-002)."""
        for label in ("김밥", "돈가스", "떡볶이", "비빔밥", "제육볶음", "짜장면", "쫄면", "피자"):
            with self.subTest(label=label):
                self.assertEqual(self._sodium_guide_ids(label, 665), {"meal_less_salty_seasoning"})
                self.assertEqual(self._sodium_guide_ids(label, 664.9), set())

    def test_v4_broth_foods_get_leave_broth_guide(self) -> None:
        """58종 모델에서 더한 국물 음식은 국물 남기기만 (REQ-LLM-002)."""
        for label in ("미역국", "북어국", "콩국수"):
            with self.subTest(label=label):
                self.assertEqual(self._sodium_guide_ids(label, 665), {"htn_less_salt"})
                self.assertEqual(self._sodium_guide_ids(label, 664.9), set())

    def test_v4_non_broth_foods_get_less_salty_guide(self) -> None:
        """58종 모델에서 더한 밥, 반찬, 고기는 간을 연하게만 (REQ-LLM-002)."""
        for label in ("쌀밥", "배추김치", "멸치볶음", "장조림", "소불고기", "프라이드치킨", "만두", "파전"):
            with self.subTest(label=label):
                self.assertEqual(self._sodium_guide_ids(label, 665), {"meal_less_salty_seasoning"})
                self.assertEqual(self._sodium_guide_ids(label, 664.9), set())

    def test_58_labels_are_in_exactly_one_group(self) -> None:
        self.assertEqual((len(BROTH_MODEL_LABELS), len(NON_BROTH_MODEL_LABELS)), (20, 38))
        self.assertEqual(BROTH_MODEL_LABELS & NON_BROTH_MODEL_LABELS, frozenset())

    def test_names_outside_model_labels_get_no_sodium_guide(self) -> None:
        """검색으로만 고르는 음식과 식약처 이름은 아직 추정하지 않음."""
        for label in ("비빔냉면", "콤비네이션피자", "뼈다귀해장국", ""):
            with self.subTest(label=label):
                self.assertEqual(self._sodium_guide_ids(label, 900), set())
