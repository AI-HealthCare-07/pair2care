import json
import sys
import unittest
from dataclasses import replace
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from ai_worker.tasks.llm_recommendation import (
    NO_EVIDENCE,
    AnthropicSelector,
    ClaudeCallError,
    build_prompt,
    clean_facts,
    generate_recommendation,
    load_guides,
    output_failure_check,
    retrieve_guides,
)


class FakeSelector:
    def __init__(self, selected_id=None):
        self.selected_id = selected_id
        self.calls = 0

    async def choose(self, prompt, allowed_ids):
        self.calls += 1
        assert "@example.com" not in prompt
        return self.selected_id or allowed_ids[0], {"input_tokens": 30, "output_tokens": 12}


class RecommendationTests(unittest.IsolatedAsyncioTestCase):
    def test_decimal_as_numeric(self):
        self.assertEqual(clean_facts({"portion": Decimal("0.5")}), {"portion": 0.5})

    def test_filter_personal_identifiers(self):
        facts = clean_facts(
            {
                "email": "abc@example.com",
                "name": "실명",
                "phone_number": "010-1234-5678",
                "is_hypertension_diagnosed": True,
                "sodium_mg": 800,
                "meal_name": "국밥",
                "notes": "진료기록 내용",
            }
        )
        self.assertEqual(facts, {"is_hypertension_diagnosed": True, "sodium_mg": 800})

    def test_server_only_facts_validated(self):
        # 정할 것 31: 걷기 일수 0~7 정수(기록 없음은 키 없음 → 0과 구분), 위험 단계는 세 값만
        facts = clean_facts(
            {
                "walk_days_this_week": Decimal("3.00"),
                "hypertension_risk_level": "CAUTION",
                "diabetes_risk_level": "VERY_HIGH",
                "is_diabetes_risk_elevated": True,
            }
        )
        self.assertEqual(
            facts, {"walk_days_this_week": 3, "hypertension_risk_level": "CAUTION", "is_diabetes_risk_elevated": True}
        )
        self.assertEqual(clean_facts({"walk_days_this_week": 0}), {"walk_days_this_week": 0})
        for bad in (8, -1, Decimal("2.5"), True, "3", Decimal("NaN")):
            self.assertEqual(clean_facts({"walk_days_this_week": bad}), {}, bad)

    def test_server_only_and_risk_facts_never_reach_claude(self):
        facts = clean_facts(
            {
                "walk_days_this_week": 5,
                "hypertension_risk_level": "HIGH",
                "is_hypertension_risk_elevated": True,
                "sodium_mg": 900,
            }
        )
        guides = load_guides()[:1]
        for kind in ("DAILY_ACTION", "MEAL_ALTERNATIVE"):
            prompt = json.loads(build_prompt(kind, facts, guides))
            text = json.dumps(prompt, ensure_ascii=False)
            for key in ("walk_days_this_week", "risk_level", "risk_elevated", "HIGH"):
                self.assertNotIn(key, text, (kind, key))
        self.assertEqual(
            json.loads(build_prompt("MEAL_ALTERNATIVE", facts, guides))["meal_facts"], {"sodium_mg": 900.0}
        )

    def test_retrieval_by_recommendation_type(self):
        guides = load_guides()
        selected = retrieve_guides("MEAL_ALTERNATIVE", {"sodium_mg": 900, "is_broth_dish": True}, guides)
        self.assertTrue(selected)
        self.assertTrue(all("MEAL_ALTERNATIVE" in g.topics for g in selected))
        self.assertTrue(all(g.id != "htn_movement" for g in selected))

    async def test_no_data_abstains_without_api(self):
        selector = FakeSelector()
        result = await generate_recommendation("DAILY_ACTION", {}, selector=selector)
        self.assertEqual(result.content, NO_EVIDENCE)
        self.assertFalse(result.called_model)
        self.assertEqual(result.sources, [])
        self.assertEqual(selector.calls, 0)

    async def test_output_uses_verified_source_not_model_text(self):
        selector = FakeSelector("htn_less_salt")
        facts = {"is_hypertension_diagnosed": True, "email": "abc@example.com"}
        result = await generate_recommendation("DAILY_ACTION", facts, selector=selector)
        self.assertEqual(selector.calls, 1)
        self.assertEqual(result.content, "다음 식사에서 국물 음식이 있다면 국물을 조금 남겨 보는 건 어때요? [1]")
        self.assertEqual(result.sources[0]["number"], 1)
        self.assertTrue(result.sources[0]["url"].startswith("https://health.kdca.go.kr/"))
        self.assertEqual(result.input_tokens, 30)
        self.assertEqual(result.output_tokens, 12)

    async def test_source_says_why_and_what_guide_says(self):
        # 멘토링 8번: 근거에 "왜 나에게?"(맞은 신호)와 가이드 요약을 같이 실음
        facts = {
            "is_hypertension_diagnosed": False,
            "is_hypertension_risk_elevated": True,
            "hypertension_risk_level": "CAUTION",
        }
        result = await generate_recommendation("DAILY_ACTION", facts, selector=FakeSelector("htn_movement"))
        source = result.sources[0]
        self.assertEqual(source["reasons"], ["고혈압 위험도 참고값이 주의로 나왔어요."])
        self.assertIn("걷기", source["summary"])

        result = await generate_recommendation(
            "MEAL_ALTERNATIVE", {"sodium_mg": 1200, "is_broth_dish": True}, selector=FakeSelector("htn_less_salt")
        )
        self.assertEqual(result.sources[0]["reasons"], [])  # 식단 화면은 이유를 안 씀

    async def test_reject_invalid_source_id(self):
        with self.assertRaises(ValueError):
            await generate_recommendation(
                "MEAL_ALTERNATIVE", {"sodium_mg": 1200, "is_broth_dish": True}, selector=FakeSelector("invented_source")
            )

    async def test_missing_relevant_evidence(self):
        result = await generate_recommendation("DAILY_ACTION", {"height_cm": 168}, selector=FakeSelector())
        self.assertEqual(result.content, NO_EVIDENCE)

    async def test_non_meal_guide_excluded(self):
        guide = load_guides()[0]
        custom = [replace(guide, topics=("DAILY_ACTION",))]
        result = await generate_recommendation(
            "MEAL_ALTERNATIVE", {"sodium_mg": 1200, "is_broth_dish": True}, selector=FakeSelector(), guides=custom
        )
        self.assertEqual(result.content, NO_EVIDENCE)

    async def test_negative_and_unrelated_facts_do_not_trigger_guides(self):
        for facts in (
            {"is_diabetes_diagnosed": 0, "is_hypertension_diagnosed": False},
            {"is_hypertension_diagnosed": "someone@example.com"},
        ):
            selector = FakeSelector()
            result = await generate_recommendation("DAILY_ACTION", facts, selector=selector)
            self.assertEqual(result.content, NO_EVIDENCE)
            self.assertEqual(selector.calls, 0)

    async def test_prevention_for_negative_diagnoses_with_walk_signal(self):
        selector = AsyncMock()
        selector.choose.return_value = ("prevention_walk", {"input_tokens": 7})
        facts = {
            "is_hypertension_diagnosed": False,
            "is_diabetes_diagnosed": False,
            "has_zero_walk_days": True,
            "walk_days": 0,
            "sodium_mg": 900,
            "memo": "private memo",
            "email": "private@example.com",
        }
        result = await generate_recommendation("DAILY_ACTION", facts, selector=selector)
        selector.choose.assert_awaited_once()
        prompt, ids = selector.choose.await_args.args
        payload = json.loads(prompt)
        self.assertEqual(payload["meal_facts"], {})
        self.assertIn("prevention_walk", ids)
        for private in ("walk_days", "sodium_mg", "diagnosed", "private", "has_zero_walk_days"):
            self.assertNotIn(private, prompt)
        self.assertTrue(result.called_model)
        self.assertEqual(
            result.sources[0]["url"],
            "https://health.kdca.go.kr/healthinfo/biz/health/gnrlzHealthInfo/gnrlzHealthInfo/gnrlzHealthInfoView.do?cntnts_sn=5293",
        )

    async def test_prevention_signals_are_daily_only(self):
        facts = {"has_zero_walk_days": True, "is_current_smoker": True}
        guides = load_guides()
        daily = retrieve_guides("DAILY_ACTION", facts, guides)
        self.assertEqual({guide.id for guide in daily}, {"prevention_walk", "prevention_tobacco_support"})
        self.assertEqual(retrieve_guides("MEAL_ALTERNATIVE", facts, guides), [])

    async def test_missing_or_false_walk_signal_abstains(self):
        for facts in ({"has_zero_walk_days": False}, {"walk_days": 0}, {"has_zero_walk_days": "0"}):
            selector = FakeSelector()
            result = await generate_recommendation("DAILY_ACTION", facts, selector=selector)
            self.assertEqual(result.content, NO_EVIDENCE)
            self.assertEqual(selector.calls, 0)

    async def test_general_prevention_candidates_and_privacy(self):
        expected = {
            "has_walk_days": "prevention_keep_walking",
            "has_fewer_strength_days": "prevention_strength_plan",
            "has_short_weekday_sleep": "prevention_sleep_routine",
            "has_reported_alcohol": "prevention_alcohol_plan",
        }
        for signal, guide_id in expected.items():
            selector = AsyncMock()
            selector.choose.return_value = (guide_id, {})
            facts = {"is_hypertension_diagnosed": False, "is_diabetes_diagnosed": False, signal: True}
            result = await generate_recommendation("DAILY_ACTION", facts, selector=selector)
            self.assertTrue(result.called_model)
            prompt, allowed = selector.choose.await_args.args
            self.assertEqual(allowed, [guide_id])
            self.assertNotIn(signal, prompt)
            self.assertEqual(json.loads(prompt)["meal_facts"], {})
            self.assertEqual(retrieve_guides("MEAL_ALTERNATIVE", facts, load_guides()), [])

    async def test_anthropic_adapter_parses_response_and_rejects_unknown_id(self):
        response = SimpleNamespace(
            stop_reason="end_turn",
            content=[SimpleNamespace(type="text", text='{"selected_id":"verified"}')],
            usage=SimpleNamespace(input_tokens=9, output_tokens=4, cache_read_input_tokens=2),
        )
        create = AsyncMock(return_value=response)
        sdk = MagicMock()
        sdk.return_value.__aenter__.return_value = SimpleNamespace(messages=SimpleNamespace(create=create))
        with (
            patch.dict(sys.modules, {"anthropic": SimpleNamespace(AsyncAnthropic=sdk)}),
            patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-only"}),
        ):
            selector = AnthropicSelector()
            selected, usage = await selector.choose("mock prompt", ["verified"])
            self.assertEqual(selected, "verified")
            self.assertEqual(usage["cache_read_tokens"], 2)
            self.assertEqual(create.await_args.kwargs["messages"][0]["content"], "mock prompt")
            self.assertEqual(sdk.call_args.kwargs["max_retries"], 0)
            self.assertNotIn("temperature", create.await_args.kwargs)
            self.assertNotIn("output_config", create.await_args.kwargs)
            self.assertEqual(create.await_args.kwargs["max_tokens"], 1024)
            with self.assertRaises(ClaudeCallError):
                await selector.choose("mock prompt", ["different"])


class SelectorResponseTests(unittest.IsolatedAsyncioTestCase):
    async def choose_response(self, blocks, stop_reason="end_turn"):
        response = SimpleNamespace(
            content=blocks,
            stop_reason=stop_reason,
            usage=SimpleNamespace(
                input_tokens=9,
                output_tokens=40,
                cache_creation_input_tokens=3,
                cache_read_input_tokens=2,
            ),
        )
        create = AsyncMock(return_value=response)
        sdk = MagicMock()
        sdk.return_value.__aenter__.return_value = SimpleNamespace(messages=SimpleNamespace(create=create))
        with (
            patch.dict(sys.modules, {"anthropic": SimpleNamespace(AsyncAnthropic=sdk)}),
            patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-only"}),
        ):
            return await AnthropicSelector().choose("synthetic prompt", ["verified"])

    async def test_thinking_and_text_preserve_usage(self):
        selected, usage = await self.choose_response(
            [
                SimpleNamespace(type="thinking", thinking="not JSON"),
                SimpleNamespace(type="redacted_thinking", data="redacted"),
                SimpleNamespace(type="text", text='```json\n{"selected_id":"verified"}\n```'),
            ]
        )
        self.assertEqual(selected, "verified")
        self.assertEqual(
            usage,
            {
                "input_tokens": 9,
                "output_tokens": 40,
                "cache_creation_tokens": 3,
                "cache_read_tokens": 2,
            },
        )

    async def test_missing_text_is_explicit_error(self):
        for blocks in (
            [],
            [SimpleNamespace(type="thinking", thinking="private")],
            [SimpleNamespace(type="text", text=" ")],
        ):
            with self.subTest(blocks=blocks), self.assertRaisesRegex(ClaudeCallError, "text"):
                await self.choose_response(blocks)

    async def test_token_limit_rejects_even_valid_json(self):
        with self.assertRaisesRegex(ClaudeCallError, "max_tokens"):
            await self.choose_response([SimpleNamespace(type="text", text='{"selected_id":"verified"}')], "max_tokens")

    async def test_malformed_json_and_invalid_ids(self):
        for text in ("not JSON", "{}", '{"selected_id":"unknown"}', '{"selected_id":123}'):
            with self.subTest(text=text), self.assertRaises(ClaudeCallError):
                await self.choose_response([SimpleNamespace(type="text", text=text)])

    async def test_non_string_id_is_format_rule_not_allowed_rule(self):
        # selected_id가 null이면 형식 문제(G-OUT-1), 문자열인데 후보 밖이면 G-OUT-2 (#247 CodeRabbit)
        expected = {'{"selected_id":null}': "G-OUT-1", '{"selected_id":"unknown"}': "G-OUT-2"}
        for text, rule_id in expected.items():
            with self.subTest(text=text), self.assertRaises(ClaudeCallError) as caught:
                await self.choose_response([SimpleNamespace(type="text", text=text)])
            self.assertEqual(output_failure_check(caught.exception).rule_id, rule_id)

    async def test_real_sdk_signature_and_both_kinds(self):
        # ai dependency가 없는 기본 CI에서는 건너뛰고, ai 환경에서는 실제 SDK로 검사한다.
        import inspect

        import pytest

        pytest.importorskip("anthropic")
        from anthropic.resources.messages import AsyncMessages

        signature = inspect.signature(AsyncMessages.create)
        cases = [
            ("DAILY_ACTION", {"has_zero_walk_days": True}, 1),
            ("DAILY_ACTION", {"is_hypertension_diagnosed": True}, 2),
            ("MEAL_ALTERNATIVE", {"sodium_mg": 900, "is_broth_dish": True}, 1),
            ("MEAL_ALTERNATIVE", {"sodium_mg": 900, "carbs_g": 80, "is_broth_dish": True}, 2),
        ]

        async def respond(client, **kwargs):
            # bind는 임의 **kwargs mock과 달리 실제 SDK가 받지 않는 인자를 거부한다.
            signature.bind(client, **kwargs)
            self.assertNotIn("temperature", kwargs)
            self.assertNotIn("output_config", kwargs)
            self.assertEqual(kwargs["max_tokens"], 1024)
            payload = json.loads(kwargs["messages"][0]["content"])
            for private in ("email", "name", "phone_number", "diagnosed"):
                self.assertNotIn(private, kwargs["messages"][0]["content"])
            candidates = payload["candidates"]
            self.assertEqual(len(candidates), expected_count)
            return SimpleNamespace(
                stop_reason="end_turn",
                content=[
                    SimpleNamespace(type="thinking", thinking="synthetic"),
                    SimpleNamespace(type="text", text=json.dumps({"selected_id": candidates[0]["id"]})),
                ],
                usage=SimpleNamespace(input_tokens=12, output_tokens=20),
            )

        with (
            patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-only"}),
            patch.object(AsyncMessages, "create", autospec=True, side_effect=respond) as create,
        ):
            for kind, facts, expected_count in cases:
                with self.subTest(kind=kind, count=expected_count):
                    result = await generate_recommendation(
                        kind, {**facts, "email": "private@example.com", "name": "private"}
                    )
                    self.assertTrue(result.called_model)
                    self.assertEqual(result.input_tokens, 12)
                    self.assertEqual(result.output_tokens, 20)
                    if kind == "MEAL_ALTERNATIVE":
                        self.assertEqual(result.prompt_version, "llm_meal_verified_actions_v6")
                    else:
                        self.assertEqual(result.prompt_version, "llm_verified_actions_v6")
                    self.assertEqual(len(result.sources), 1)
            self.assertEqual(create.call_count, 4)


if __name__ == "__main__":
    unittest.main()
