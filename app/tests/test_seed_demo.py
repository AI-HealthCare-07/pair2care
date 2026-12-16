"""scripts/seed_demo.py: 데모 시드가 서비스 규칙이 바뀌어도 계속 돌아가는지 (가상 데이터, 테스트 DB)."""

import os
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from tortoise.contrib.test import TestCase

from app.core.config import Env
from app.models.challenge_checks import ChallengeCheck
from app.models.challenge_templates import ChallengeTemplate
from app.models.health_logs import HealthLog, HealthLogType
from app.models.risk_predictions import Disease, PredictionMethod, RiskPrediction
from app.models.users import User
from app.services.health_log_rules import KST
from app.services.prediction.service import explain_of
from scripts.seed_demo import DEMO_EMAIL, check_seed_allowed, read_demo_password, seed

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

        # 챌린지 2개, 다시 돌려도 같은 체크 수, 마지막 주가 첫 주보다 더 채움 (4주 동안 좋아짐)
        assert (second.challenges, second.challenge_checks) == (2, first.challenge_checks)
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
