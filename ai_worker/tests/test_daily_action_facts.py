from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from ai_worker.tasks.daily_action_facts import gather_daily_action_facts, week_start
from app.models.health_logs import HealthLogType
from app.models.risk_predictions import Disease, RiskLevel
from shared.tasks import KST


class DailyActionFactsTests(IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.target = date(2024, 11, 25)
        self.current = week_start(self.target)
        self.profile_repo = self.enterContext(
            patch("ai_worker.tasks.daily_action_facts.HealthProfileRepository")
        ).return_value
        self.walk_repo = self.enterContext(patch("ai_worker.tasks.daily_action_facts.HealthLogRepository")).return_value
        self.profile_repo.get_latest_as_of = AsyncMock(return_value=None)
        self.records: dict[tuple[HealthLogType, datetime], SimpleNamespace] = {}
        self.walk_repo.find_in_range = AsyncMock(side_effect=self._find_record)
        self.risk_levels = self.enterContext(
            patch("ai_worker.tasks.daily_action_facts.latest_risk_levels", new=AsyncMock(return_value={}))
        )

    async def _find_record(
        self, user_id: int, log_type: HealthLogType, start: datetime, end: datetime
    ) -> SimpleNamespace | None:
        self.assertEqual(user_id, 7)
        self.assertLess(start, end)
        return self.records.get((log_type, start))

    def _record(
        self, log_type: HealthLogType, value: str, *, previous: bool = False, value2: str | None = None
    ) -> None:
        start = self.current - timedelta(days=7) if previous else self.current
        self.records[log_type, start] = SimpleNamespace(
            value=Decimal(value), value2=Decimal(value2) if value2 is not None else None
        )

    def _profile(self, **overrides: object) -> SimpleNamespace:
        values = {
            "is_hypertension_diagnosed": False,
            "is_diabetes_diagnosed": False,
            "smoking_current": 8,
            "alcohol_ever": 1,
            "alcohol_frequency": 8,
        }
        return SimpleNamespace(**(values | overrides))

    async def test_missing_profile_and_record(self) -> None:
        self.assertEqual(await gather_daily_action_facts(7, self.target), {})
        self.profile_repo.get_latest_as_of.assert_awaited_once_with(7, datetime(2024, 11, 26, tzinfo=KST))
        calls = self.walk_repo.find_in_range.await_args_list
        self.assertEqual(calls[0].args, (7, HealthLogType.WALK_DAYS, self.current, self.current + timedelta(days=1)))
        self.assertEqual(calls[1].args, (7, HealthLogType.WALK_DAYS, self.current - timedelta(days=7), self.current))

    async def test_current_zero_is_evidence_and_does_not_fall_back(self) -> None:
        self._record(HealthLogType.WALK_DAYS, "0")
        self.profile_repo.get_latest_as_of.return_value = self._profile()
        facts = await gather_daily_action_facts(7, self.target)
        self.assertEqual(
            facts,
            {
                "is_hypertension_diagnosed": False,
                "is_diabetes_diagnosed": False,
                "walk_days_this_week": Decimal("0"),
                "has_zero_walk_days": True,
            },
        )
        self.assertEqual(
            sum(c.args[1] == HealthLogType.WALK_DAYS for c in self.walk_repo.find_in_range.await_args_list), 1
        )

    async def test_current_nonzero_blocks_previous_zero(self) -> None:
        self._record(HealthLogType.WALK_DAYS, "3")
        self._record(HealthLogType.WALK_DAYS, "0", previous=True)
        self.assertEqual(
            await gather_daily_action_facts(7, self.target),
            {"walk_days_this_week": Decimal("3"), "has_walk_days": True},
        )

    async def test_previous_zero_is_used_if_current_missing(self) -> None:
        self._record(HealthLogType.WALK_DAYS, "0.00", previous=True)
        self.assertEqual(await gather_daily_action_facts(7, self.target), {"has_zero_walk_days": True})

    async def test_risk_levels_become_elevated_signals(self) -> None:
        # 정할 것 31: 주의·높음 → is_*_risk_elevated, 단계 값은 서버 우선순위용. 예측 없는 질환은 키 없음
        self.profile_repo.get_latest_as_of.return_value = self._profile()
        self.risk_levels.return_value = {Disease.DIABETES: RiskLevel.HIGH, Disease.HYPERTENSION: RiskLevel.LOW}
        facts = await gather_daily_action_facts(7, self.target)
        self.assertTrue(facts["is_diabetes_risk_elevated"])
        self.assertEqual(facts["diabetes_risk_level"], "HIGH")
        self.assertEqual(facts["hypertension_risk_level"], "LOW")
        self.assertNotIn("is_hypertension_risk_elevated", facts)

        self.risk_levels.return_value = {Disease.HYPERTENSION: RiskLevel.CAUTION}  # 당뇨는 관리 중이라 예측 없음
        facts = await gather_daily_action_facts(7, self.target)
        self.assertTrue(facts["is_hypertension_risk_elevated"])
        self.assertNotIn("diabetes_risk_level", facts)

    async def test_risk_levels_use_target_day_not_later(self) -> None:
        self.profile_repo.get_latest_as_of.return_value = self._profile()
        await gather_daily_action_facts(7, self.target)
        risk_call, profile_call = self.risk_levels.await_args, self.profile_repo.get_latest_as_of.await_args
        assert risk_call is not None and profile_call is not None
        as_of = risk_call.kwargs["now"]
        self.assertEqual(as_of, datetime(2024, 11, 26, tzinfo=KST))  # 그날 끝까지의 예측만 (90일 기준점)
        # 흡연·음주 설문도 같은 기준 시각 (#141 신호도 그 날짜 뒤 설문을 안 봄)
        self.assertEqual(profile_call.args, (7, as_of))

    async def test_smoking_codes(self) -> None:
        for code in (1, 2, 3, 8, 888, None):
            self.profile_repo.get_latest_as_of.return_value = self._profile(
                smoking_current=code, is_diabetes_diagnosed=True
            )
            facts = await gather_daily_action_facts(7, self.target)
            self.assertEqual(facts.get("is_current_smoker", False), code in (1, 2))
            self.assertTrue(facts["is_diabetes_diagnosed"])

    async def test_alcohol_codes(self) -> None:
        for code in (1, 2, 3, 4, 5, 6, 8, 888, None):
            self.profile_repo.get_latest_as_of.return_value = self._profile(alcohol_ever=2, alcohol_frequency=code)
            facts = await gather_daily_action_facts(7, self.target)
            self.assertEqual(facts.get("has_reported_alcohol", False), code in (3, 4, 5, 6))
        self.profile_repo.get_latest_as_of.return_value = self._profile(alcohol_ever=1, alcohol_frequency=6)
        self.assertNotIn("has_reported_alcohol", await gather_daily_action_facts(7, self.target))

    async def test_weekly_fallback_is_per_type_and_strength_boundary(self) -> None:
        self._record(HealthLogType.WALK_DAYS, "4")
        self._record(HealthLogType.STRENGTH_DAYS, "1", previous=True)
        self._record(HealthLogType.SLEEP, "6", previous=True, value2="8")
        self.assertEqual(
            await gather_daily_action_facts(7, self.target),
            {
                "walk_days_this_week": Decimal("4"),
                "has_walk_days": True,
                "has_fewer_strength_days": True,
                "has_sleep_record": True,
            },
        )
        self._record(HealthLogType.STRENGTH_DAYS, "2")
        facts = await gather_daily_action_facts(7, self.target)
        self.assertNotIn("has_fewer_strength_days", facts)
        self.assertTrue(facts["has_sleep_record"])

    async def test_sleep_requires_complete_valid_record(self) -> None:
        for weekday, weekend in (("6", None), ("-1", "8"), ("6", "25"), ("6", "-1")):
            self._record(HealthLogType.SLEEP, weekday, value2=weekend)
            self.assertNotIn("has_sleep_record", await gather_daily_action_facts(7, self.target))

    async def test_sleep_weekday_threshold(self) -> None:
        for weekday in ("0", "6", "6.99", "7", "7.01", "8", "24", "25"):
            self._record(HealthLogType.SLEEP, weekday, value2="8")
            facts = await gather_daily_action_facts(7, self.target)
            self.assertEqual(
                facts.get("has_sleep_record", False),
                weekday in ("0", "6", "6.99"),
            )

    async def test_short_weekend_sleep_alone_does_not_trigger(self) -> None:
        self._record(HealthLogType.SLEEP, "8", value2="6")
        self.assertNotIn("has_sleep_record", await gather_daily_action_facts(7, self.target))

    async def test_current_sufficient_sleep_blocks_previous_short_sleep(self) -> None:
        self._record(HealthLogType.SLEEP, "6", previous=True, value2="8")
        self._record(HealthLogType.SLEEP, "7", value2="8")
        self.assertNotIn("has_sleep_record", await gather_daily_action_facts(7, self.target))

    def test_kst_week_boundary(self) -> None:
        self.assertEqual(week_start(date(2024, 11, 24)), datetime(2024, 11, 18, tzinfo=KST))
        self.assertEqual(week_start(date(2024, 11, 25)), datetime(2024, 11, 25, tzinfo=KST))
