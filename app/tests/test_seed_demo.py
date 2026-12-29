"""scripts/seed_demo.py: 데모 시드가 서비스 규칙이 바뀌어도 계속 돌아가는지 (가상 데이터, 테스트 DB)."""

import os
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from tortoise.contrib.test import TestCase

from ai_worker.tasks.meal_candidates import MODEL_VERSION
from app.core import default_logger
from app.core.config import Env
from app.models.challenge_checks import ChallengeCheck, RewardMode
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenge_templates import ChallengeTemplate
from app.models.challenges import Challenge
from app.models.drop_transactions import DropTransaction
from app.models.foods import Food
from app.models.health_logs import HealthLog, HealthLogType
from app.models.meals import Meal, MealStatus
from app.models.pairs import Pair, PairStatus
from app.models.risk_predictions import Disease, PredictionMethod, RiskPrediction
from app.models.users import User
from app.services.challenges import ChallengeService
from app.services.dashboard_rules import monday_of
from app.services.drop_reward_rules import SIGNUP_BONUS
from app.services.health_log_rules import KST
from app.services.prediction.service import explain_of
from scripts.seed_demo import (
    BUDDY_EMAIL,
    DEMO_DROPS,
    DEMO_EMAIL,
    DEMO_MEAL_FOODS,
    MEAL_MODEL_VERSION,
    check_seed_allowed,
    read_demo_password,
    seed,
)

NOW = datetime(2026, 11, 26, 10, 0, tzinfo=KST)


class TestSeedDemo(TestCase):
    async def test_seed_builds_improving_four_weeks_and_is_repeatable(self) -> None:
        first = await seed(NOW, "Demo1234!")
        second = await seed(NOW, "Demo1234!")  # 다시 돌리면 지우고 새로 만듦

        assert await User.filter(email=DEMO_EMAIL).count() == 1
        assert (second.health_profiles, second.risk_predictions, second.health_logs) == (
            first.health_profiles,
            first.risk_predictions,
            first.health_logs,
        )
        assert second.health_profiles == 5  # 가입 설문 + 재설문 4번

        for disease in Disease:
            rows = await RiskPrediction.filter(
                user_id=second.user_id, disease=disease, method=PredictionMethod.MODEL
            ).order_by("created_at", "id")
            scores = [row.score for row in rows]
            assert scores[0] > scores[-1], f"{disease} 위험도가 4주 동안 내려가야 데모 시나리오가 됨"
            assert rows[0].created_at.astimezone(KST).date() < rows[-1].created_at.astimezone(KST).date()

        # 챌린지 4개(혼자 2, 짝꿍과 1, 직접 만든 것 1), 다시 돌려도 같은 체크 수, 마지막 주가 첫 주보다 더 채움
        assert (second.challenges, second.challenge_checks) == (4, first.challenge_checks)
        assert await ChallengeTemplate.all().count() == 7  # 기본 템플릿도 같이, 두 번 돌려도 7개
        # values_list(flat=True)는 mypy가 tuple 목록으로 봐서 모델에서 날짜를 꺼냄 (타입만 맞춤, 값은 같음)
        checks = [check.checked_on for check in await ChallengeCheck.filter(user_id=second.user_id).only("checked_on")]
        first_week = sum(NOW.date() - timedelta(days=28) <= d < NOW.date() - timedelta(days=21) for d in checks)
        last_week = sum(NOW.date() - timedelta(days=6) <= d <= NOW.date() for d in checks)
        assert last_week > first_week and max(checks) <= NOW.date()

        # 발표 포인트 "가입 때 건강 나이 60대 → 지금 50대" (7-1 추이 health_age, 12/1)
        for disease in Disease:
            rows = await RiskPrediction.filter(
                user_id=second.user_id, disease=disease, method=PredictionMethod.MODEL
            ).order_by("created_at", "id")
            first_age, last_age = explain_of(rows[0]).health_age, explain_of(rows[-1]).health_age
            assert first_age is not None and last_age is not None
            assert (first_age["decade"], last_age["decade"]) == (60, 50), (
                f"{disease} 건강 나이 60대 → 50대가 데모 시나리오"
            )

        steps = await HealthLog.filter(user_id=second.user_id, log_type=HealthLogType.STEPS).count()
        assert steps == 29  # 28일 전 ~ 오늘, 하루 1행
        glucose = await HealthLog.filter(user_id=second.user_id, log_type=HealthLogType.BLOOD_GLUCOSE).order_by(
            "measured_at"
        )
        assert len(glucose) == 15  # 혈압 안 재는 날(이틀에 한 번) 14개 + 오늘
        assert all(70 <= log.value < 126 for log in glucose)  # 평소 범위 안 공복 혈당 (그래프 빨간 점 없음)
        assert glucose[0].value > glucose[-1].value
        assert all(log.measured_at <= NOW for log in await HealthLog.filter(user_id=second.user_id))

    async def test_seed_has_buddy_pair_challenge_and_custom_challenge(self) -> None:
        # 데모데이 핵심 "짝꿍과 함께" : 로그인하자마자 짝꿍, 1:1 챌린지, 함께 채운 칸(8-11)이 보이게 (12/17)
        await seed(NOW, "Demo1234!")
        summary = await seed(NOW, "Demo1234!")  # 다시 돌려도 짝꿍 계정, 짝꿍 관계가 하나씩

        demo = await User.get(email=DEMO_EMAIL)
        buddy = await User.get(email=BUDDY_EMAIL)
        assert await User.filter(email=BUDDY_EMAIL).count() == 1
        pair = await Pair.get(requester_id=demo.id)
        assert (pair.status, pair.partner_id) == (PairStatus.ACCEPTED, buddy.id)  # type: ignore[attr-defined]
        assert await Pair.filter(requester_id=demo.id).count() == 1

        together = await Challenge.get(pair_id=pair.id)
        members = await ChallengeParticipant.filter(challenge_id=together.id).order_by("user_id")
        assert {m.user_id for m in members} == {demo.id, buddy.id}  # type: ignore[attr-defined]
        assert all(m.status == ParticipantStatus.JOINED for m in members)
        progress = await ChallengeService().team_progress(demo, together.id, monday_of(NOW.date()))
        assert len(progress["members"]) == 2 and progress["filled"] > 0  # 둘 다 이번 주에 채운 칸이 있음

        custom = await Challenge.get(created_by_id=summary.user_id, challenge_template_id=None, pair_id=None)
        assert custom.title and await ChallengeParticipant.filter(challenge_id=custom.id).count() == 1

    async def test_seed_checks_carry_reward_mode_so_demo_gets_challenge_drops(self) -> None:
        # 물방울 원장(#629) 뒤 : 보상 유형이 빈 체크는 정산에서 빠져서 데모 계정에 챌린지 물방울이 안 생김.
        # 정산 자체는 app/tests/drop_settlement가 봄 → 여기선 실제 체크와 같은 유형이 들어갔는지만
        summary = await seed(NOW, "Demo1234!")
        demo = await User.get(email=DEMO_EMAIL)
        pair = await Pair.get(requester_id=demo.id)
        together = await Challenge.get(pair_id=pair.id)

        checks = await ChallengeCheck.filter(challenge__created_by_id=summary.user_id)
        assert checks and all(check.reward_mode is not None for check in checks)
        assert {c.reward_mode for c in checks if c.challenge_id == together.id} == {RewardMode.PAIR}  # type: ignore[attr-defined]
        assert {c.reward_mode for c in checks if c.challenge_id != together.id} == {RewardMode.SOLO}  # type: ignore[attr-defined]

    async def test_seed_gives_both_demo_accounts_plenty_of_drops(self) -> None:
        for _ in range(2):  # 다시 돌려도 쌓이지 않음
            await seed(NOW, "Demo1234!")
        for email in (DEMO_EMAIL, BUDDY_EMAIL):
            rows = await DropTransaction.filter(user__email=email)
            assert sum(row.amount for row in rows) == SIGNUP_BONUS + DEMO_DROPS

    async def test_meals_need_foods_and_stay_in_the_past(self) -> None:
        # 음식(foods)은 seed_foods로 따로 넣음. 없으면 식단만 건너뜀 (시드 전체는 그대로)
        summary = await seed(NOW, "Demo1234!")
        assert summary.meals == 0

        for name in DEMO_MEAL_FOODS:
            await Food.create(
                name=name, mfds_code=f"TEST-{name}", model_label=name, kcal=500, carbs_g=60, sugar_g=4, sodium_mg=1800
            )
        summary = await seed(NOW, "Demo1234!")
        meals = await Meal.filter(user_id=summary.user_id).order_by("eaten_at")
        assert summary.meals == len(meals) == len(DEMO_MEAL_FOODS)
        assert all(m.status == MealStatus.COMPLETED and m.food_id is not None for m in meals)  # type: ignore[attr-defined]
        assert meals[0].nutrients is not None and meals[0].nutrients["sodium_mg"] == 1800
        assert all(m.eaten_at <= NOW for m in meals) and meals[-1].eaten_at.astimezone(KST).date() == NOW.date()

    async def test_reseed_deletes_old_meal_photos_before_accounts(self) -> None:
        # 계정은 CASCADE로 지워져도 R2 사진은 남아서, 지우기 전에 그 사람 사진 폴더를 비움 (#508 지연 리뷰, 12/17)
        with patch("scripts.seed_demo.meal_storage.delete_user") as delete_user:
            first = await seed(NOW, "Demo1234!")
            delete_user.assert_not_called()  # 처음엔 지울 계정이 없음
            buddy_id = (await User.get(email=BUDDY_EMAIL)).id
            await seed(NOW, "Demo1234!")
        assert sorted(call.args[0] for call in delete_user.call_args_list) == sorted([first.user_id, buddy_id])

    async def test_reseed_goes_on_when_photo_delete_fails(self) -> None:
        await seed(NOW, "Demo1234!")
        failing = MagicMock(side_effect=RuntimeError("r2 down"))
        with (
            patch("scripts.seed_demo.meal_storage.delete_user", failing),
            self.assertLogs(default_logger, level="WARNING") as logs,
        ):
            summary = await seed(NOW, "Demo1234!")
        assert summary.health_profiles == 5  # 사진 정리가 실패해도 시드는 끝까지
        assert any("사진" in line for line in logs.output) and "r2 down" not in "\n".join(logs.output)

    async def test_monday_seed_still_has_glucose_this_week(self) -> None:
        # 월요일에 시드하면 어제(일요일)는 지난주라, 오늘 혈당이 없으면 이번 주 혈당이 0개 (#428 현영, CodeRabbit)
        monday = datetime(2026, 11, 23, 10, 0, tzinfo=KST)
        summary = await seed(monday, "Demo1234!")
        this_week = await HealthLog.filter(
            user_id=summary.user_id,
            log_type=HealthLogType.BLOOD_GLUCOSE,
            measured_at__gte=datetime(2026, 11, 23, tzinfo=KST),
        ).count()
        assert this_week == 1


def test_demo_meals_use_the_serving_model_version() -> None:
    """데모 식단의 model_version이 운영 워커 모델 버전과 같아야 백오피스와 상세 화면에 옛 버전이 안 보임."""
    assert MEAL_MODEL_VERSION == MODEL_VERSION


def test_read_demo_password_stops_without_env() -> None:
    # 공개 레포라 비밀번호 기본값을 두지 않음 → 없으면 DB에 닿기 전에 멈춤
    # main()을 asyncio.run으로 부르면 이벤트 루프가 닫혀 다른 테스트가 깨지므로 동기 함수만 확인
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("DEMO_PASSWORD", None)
        with pytest.raises(SystemExit, match="DEMO_PASSWORD"):
            read_demo_password()


def test_read_demo_password_returns_env_value() -> None:
    with patch.dict(os.environ, {"DEMO_PASSWORD": "virtual-pass-1"}):
        assert read_demo_password() == "virtual-pass-1"


def test_read_demo_password_stops_on_rule_violation_without_echoing_value() -> None:
    # seed()가 옛 데모 계정을 먼저 지우므로 규칙 위반은 DB에 닿기 전에 멈춰야 함
    with patch.dict(os.environ, {"DEMO_PASSWORD": "virtualpass1"}):
        with pytest.raises(SystemExit, match="가입 규칙") as exc_info:
            read_demo_password()
    assert "virtualpass1" not in str(exc_info.value)


def test_check_seed_allowed_blocks_prod_without_flag() -> None:
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("ALLOW_DEMO_SEED", None)
        with pytest.raises(SystemExit, match="ALLOW_DEMO_SEED"):
            check_seed_allowed(Env.PROD)


def test_check_seed_allowed_passes_prod_with_flag_and_local() -> None:
    with patch.dict(os.environ, {"ALLOW_DEMO_SEED": "1"}):
        check_seed_allowed(Env.PROD)
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("ALLOW_DEMO_SEED", None)
        check_seed_allowed(Env.LOCAL)
