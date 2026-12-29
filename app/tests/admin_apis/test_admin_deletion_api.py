"""14-5, 14-6 계정 삭제 요청 목록과 처리."""

import asyncio
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import BackgroundTasks, HTTPException
from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.core import config
from app.core.config import Env
from app.dtos.auth import ConsentItem
from app.dtos.challenges import ChallengeCreateRequest
from app.dtos.checkup_records import CheckupRecordCreateRequest, CheckupRecordUpdateRequest
from app.dtos.health_logs import HealthLogCreateRequest, WeeklyLogRequest
from app.dtos.notification_settings import NotificationSettingsUpdateRequest
from app.dtos.push_subscriptions import PushSubscriptionRequest
from app.dtos.recommendations import FeedbackRequest
from app.dtos.users import UserUpdateRequest
from app.main import app
from app.models.account_deletion_requests import AccountDeletionRequest
from app.models.admin_access_logs import AdminAccessLog, AdminAction
from app.models.challenge_checks import ChallengeCheck
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge, ChallengeStatus
from app.models.checkup_records import CheckupRecord
from app.models.cheers import Cheer
from app.models.health_logs import HealthLog, HealthLogType
from app.models.llm_usage_logs import LlmFeature, LlmUsageLog
from app.models.meals import Meal, MealStatus
from app.models.pairs import Pair, PairStatus
from app.models.push_subscriptions import PushSubscription
from app.models.recommendation_feedbacks import RecommendationFeedback
from app.models.recommendations import GenerationStatus, Recommendation, RecommendationType
from app.models.user_consents import Agreement, UserConsent
from app.models.users import AdminRole, User
from app.repositories.notification_setting_repository import NotificationSettingRepository
from app.repositories.push_subscription_repository import PushSubscriptionRepository
from app.services.account_deletion import (
    ADMIN_ACCOUNT_DETAIL,
    ALREADY_DONE_DETAIL,
    ERASED_MODELS,
    IN_PROGRESS_DETAIL,
    MAIL_CHECK_DETAIL,
    MAIL_FAILED_DETAIL,
    NOT_MAIL_CHECK_DETAIL,
    PHOTO_FAILED_DETAIL,
    UPLOADING_DETAIL,
)
from app.services.challenges import ChallengeService
from app.services.checkup_records import CheckupRecordService
from app.services.consents import ConsentService
from app.services.events import redis_client
from app.services.health_log_rules import KST
from app.services.health_logs import HealthLogService
from app.services.llm_usage import save_usage_log
from app.services.mail import MailSendError
from app.services.meal_upload import UPLOADING_KEY_PREFIX, is_uploading, mark_uploading
from app.services.notification_settings import NotificationSettingService
from app.services.pair_today import PairTodayService
from app.services.pairs import PairService
from app.services.push_subscriptions import PushSubscriptionService
from app.services.recommendations import RecommendationService
from app.services.users import UserManageService
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

URL = "/api/v1/admin/deletion-requests"
SEND_MAIL = "app.services.account_deletion.send_mail"
IS_UPLOADING = "app.services.account_deletion.is_uploading"
DELETE_PHOTOS = "app.services.account_deletion.meal_storage.delete_user"
JOINED, INVITED, LEFT = ParticipantStatus.JOINED, ParticipantStatus.INVITED, ParticipantStatus.LEFT


class TestAdminDeletionAPI(TestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.mail = AsyncMock()
        self.delete_photos = MagicMock()
        for target, mock in ((SEND_MAIL, self.mail), (DELETE_PHOTOS, self.delete_photos)):
            patcher = patch(target, mock)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.now = datetime.now(KST)

    async def signup(self, name: str, role: AdminRole | None = None) -> tuple[User, dict[str, str]]:
        email = f"{name}-del@example.com"
        response = await self.client.post("/api/v1/auth/signup", json=make_signup_data(email))
        assert response.status_code == status.HTTP_201_CREATED, response.json()
        if role is not None:
            await User.filter(email=email).update(admin_role=role)
        return await User.get(email=email), {"Authorization": f"Bearer {response.json()['access_token']}"}

    async def challenge(
        self, owner: User, members: dict[User, ParticipantStatus], pair: Pair | None = None
    ) -> Challenge:
        challenge = await Challenge.create(
            created_by=owner, pair=pair, title="같이 걷기", times_per_week=3, starts_on=self.now.date()
        )
        for order, (member, member_status) in enumerate(members.items()):
            await ChallengeParticipant.create(
                challenge=challenge, user=member, status=member_status, joined_at=self.now + timedelta(minutes=order)
            )
        return challenge

    async def status_of(self, challenge: Challenge, user: User) -> ParticipantStatus:
        return (await ChallengeParticipant.get(challenge_id=challenge.id, user_id=user.id)).status

    async def test_only_super_admin(self) -> None:
        target, _ = await self.signup("target")
        request = await AccountDeletionRequest.create(user=target)
        for name, role in (("normal", None), ("viewer", AdminRole.VIEWER), ("operator", AdminRole.ADMIN)):
            _, headers = await self.signup(name, role)
            listed = await self.client.get(URL, headers=headers)
            processed = await self.client.post(f"{URL}/{request.id}/process", headers=headers)
            assert listed.status_code == processed.status_code == status.HTTP_403_FORBIDDEN, name
        await target.refresh_from_db()
        assert target.is_active

    async def test_erases_person_mails_them_and_keeps_partner_data(self) -> None:
        target, target_headers = await self.signup("target")
        buddy, _ = await self.signup("buddy")
        third, _ = await self.signup("third")
        _, admin = await self.signup("boss", AdminRole.SUPER_ADMIN)
        pair = await Pair.create(
            requester=target, partner=buddy, invite_code="c1", pair_key="k1", status=PairStatus.ACCEPTED
        )
        invite = await Pair.create(requester=target, invite_code="c2")
        received = await Pair.create(requester=buddy, invitee_user=target, invite_code="c4", is_email_invite=True)
        others_invite = await Pair.create(requester=buddy, invitee_user=third, invite_code="c5", is_email_invite=True)
        others_pair = await Pair.create(
            requester=buddy, partner=third, invite_code="c3", pair_key="k3", status=PairStatus.ACCEPTED
        )
        shared = await self.challenge(target, {target: JOINED, buddy: JOINED}, pair)
        group = await self.challenge(target, {target: JOINED, third: JOINED, buddy: JOINED})
        lonely_group = await self.challenge(target, {target: JOINED, buddy: INVITED})
        await ChallengeCheck.create(challenge=shared, user=buddy, checked_on=self.now.date())
        await ChallengeCheck.create(challenge=shared, user=target, checked_on=self.now.date())
        for sender, receiver in ((target, buddy), (buddy, target)):
            await Cheer.create(
                challenge=shared, from_user=sender, to_user=receiver, message="같이 걸어요", sent_on=self.now.date()
            )
        for user in (target, buddy):
            await HealthLog.create(user=user, log_type="WEIGHT", value=60, measured_at=self.now)
            meal = await Meal.create(user=user, image_url="x", eaten_at=self.now, status=MealStatus.COMPLETED)
            await LlmUsageLog.create(
                user=user, meal_id=meal.id, feature=LlmFeature.MEAL_VISION, model="m", input_tokens=7
            )
        request = await AccountDeletionRequest.create(user=target)

        listed = (await self.client.get(URL, headers=admin)).json()["items"]
        assert listed[0]["status"] == "REQUESTED" and listed[0]["masked_email"] == "ta***@example.com"

        response = await self.client.post(f"{URL}/{request.id}/process", headers=admin)

        assert response.status_code == status.HTTP_200_OK, response.json()
        assert response.json()["status"] == "DONE" and response.json()["masked_email"] is None
        # 본인 것은 모두 지워지고 가려짐
        for model in ERASED_MODELS:
            assert not await model.filter(user_id=target.id).exists(), model.__name__
        erased = await User.get(id=target.id)
        assert not erased.is_active and erased.email == f"deleted_{target.id}@invalid"
        assert (erased.nickname, erased.hashed_password) == ("탈퇴한 사용자", "!")
        assert erased.birthday == date(1900, 1, 1)
        assert erased.gender is None
        self.delete_photos.assert_called_once_with(target.id)
        me = await self.client.get("/api/v1/users/me", headers=target_headers)
        assert me.status_code == status.HTTP_401_UNAUTHORIZED
        # 완료 메일은 원래 주소로, 보낸 뒤 주소는 남기지 않음
        self.mail.assert_awaited_once()
        assert self.mail.await_args.args[0] == target.email
        await request.refresh_from_db()
        assert request.notify_email is None and request.notified_at is not None
        html = self.mail.await_args.kwargs["html"]
        for text in ("지운 것", "남는 것", f"{self.now.year}년 {self.now.month}월 {self.now.day}일"):
            assert text in html
        # AI 사용량은 번호만 떼고 남김, 짝꿍 것은 그대로
        logs = await LlmUsageLog.all().order_by("id").values("user_id", "meal_id", "input_tokens")
        assert logs[0] == {"user_id": None, "meal_id": None, "input_tokens": 7}
        assert logs[1]["user_id"] == buddy.id and logs[1]["meal_id"] is not None
        # 짝꿍 것은 그대로
        assert await HealthLog.filter(user_id=buddy.id).count() == await Meal.filter(user_id=buddy.id).count() == 1
        assert await UserConsent.filter(user_id=buddy.id).exists()
        assert await ChallengeCheck.filter(challenge_id=shared.id).count() == 2
        # 응원은 직접 쓴 글이라 본인이 쓴 것만 지움. 짝꿍이 쓴 것은 짝꿍 것이라 남음 (12/23 지연)
        # 인증을 먼저 통과한 응원이 늦게 와도, 챌린지에서 나간 상태라 저장되지 않음
        with pytest.raises(HTTPException) as caught:
            await PairTodayService().cheer(target, shared.id, "늦은 응원")
        assert caught.value.status_code == status.HTTP_404_NOT_FOUND
        assert await Cheer.all().values_list("from_user_id", flat=True) == [buddy.id]
        assert await self.status_of(shared, buddy) == JOINED and await self.status_of(shared, target) == LEFT
        await pair.refresh_from_db()
        await invite.refresh_from_db()
        await received.refresh_from_db()
        await others_pair.refresh_from_db()
        await others_invite.refresh_from_db()
        assert (pair.status, invite.status) == (PairStatus.ENDED, PairStatus.ENDED)
        assert received.status == PairStatus.ENDED  # 수락 전 받은 이메일 초대도 끝내 보낸 사람의 5개 제한에서 빠짐
        assert (others_pair.status, others_invite.status) == (PairStatus.ACCEPTED, PairStatus.PENDING)
        # 1:N은 먼저 들어온 사람이 호스트, 아무도 안 남으면 끝남
        await group.refresh_from_db()
        await lonely_group.refresh_from_db()
        assert group.created_by_id == third.id and group.status == ChallengeStatus.ACTIVE
        assert await self.status_of(group, target) == LEFT
        assert lonely_group.status == ChallengeStatus.ENDED
        # 같은 이메일로 다시 가입 가능
        again = await self.client.post("/api/v1/auth/signup", json=make_signup_data(target.email))
        assert again.status_code == status.HTTP_201_CREATED

    async def test_failed_photo_or_mail_can_be_finished_by_pressing_again(self) -> None:
        target, _ = await self.signup("target")
        _, admin = await self.signup("boss", AdminRole.SUPER_ADMIN)
        request = await AccountDeletionRequest.create(user=target)
        url = f"{URL}/{request.id}/process"

        self.delete_photos.side_effect = [OSError, None, None]
        self.mail.side_effect = [MailSendError, None]
        photo_failed = await self.client.post(url, headers=admin)
        assert (photo_failed.status_code, photo_failed.json()["detail"]) == (503, PHOTO_FAILED_DETAIL)
        self.mail.assert_not_awaited()  # 사진이 남았으면 "마쳤어요" 메일을 안 보냄
        mail_failed = await self.client.post(url, headers=admin)
        assert (mail_failed.status_code, mail_failed.json()["detail"]) == (503, MAIL_FAILED_DETAIL)
        listed = (await self.client.get(URL, headers=admin)).json()["items"]
        assert listed[0]["status"] == "INCOMPLETE"
        done = await self.client.post(url, headers=admin)
        assert done.json()["status"] == "DONE"
        assert self.delete_photos.call_count == 2  # 실패 한 번, 성공 한 번. 메일만 남았을 때는 다시 안 지움
        assert self.mail.await_args.args[0] == target.email
        again = await self.client.post(url, headers=admin)
        assert (again.status_code, again.json()["detail"]) == (409, ALREADY_DONE_DETAIL)

    async def test_admin_account_and_unknown_request_are_refused(self) -> None:
        boss, admin = await self.signup("boss", AdminRole.SUPER_ADMIN)
        request = await AccountDeletionRequest.create(user=boss)
        refused = await self.client.post(f"{URL}/{request.id}/process", headers=admin)
        missing = await self.client.post(f"{URL}/{request.id + 1000}/process", headers=admin)
        assert (refused.status_code, refused.json()["detail"]) == (409, ADMIN_ACCOUNT_DETAIL)
        assert missing.status_code == status.HTTP_404_NOT_FOUND
        login = await self.client.post("/api/v1/auth/login", json={"email": boss.email, "password": DEFAULT_PASSWORD})
        assert login.status_code == status.HTTP_200_OK

    async def test_second_press_while_processing_is_refused_and_mail_goes_once(self) -> None:
        target, _ = await self.signup("target")
        _, admin = await self.signup("boss", AdminRole.SUPER_ADMIN)
        request = await AccountDeletionRequest.create(user=target)
        url = f"{URL}/{request.id}/process"
        second = []

        async def press_again(_user_id: int) -> bool:
            second.append(await self.client.post(url, headers=admin))
            return False

        with patch(IS_UPLOADING, press_again):
            first = await self.client.post(url, headers=admin)
        assert first.json()["status"] == "DONE"
        assert (second[0].status_code, second[0].json()["detail"]) == (409, IN_PROGRESS_DETAIL)
        self.mail.assert_awaited_once()

    async def test_unknown_mail_result_is_not_sent_again(self) -> None:
        """메일을 보내기 시작한 뒤 알 수 없는 오류(서버, DB) : 다시 보내지 않고 사람이 확인."""
        target, _ = await self.signup("target")
        _, admin = await self.signup("boss", AdminRole.SUPER_ADMIN)
        request = await AccountDeletionRequest.create(user=target)
        url = f"{URL}/{request.id}/process"
        self.mail.side_effect = RuntimeError
        with pytest.raises(RuntimeError):
            await self.client.post(url, headers=admin)
        listed = (await self.client.get(URL, headers=admin)).json()["items"]
        assert listed[0]["status"] == "MAIL_CHECK"
        again = await self.client.post(url, headers=admin)
        assert (again.status_code, again.json()["detail"]) == (409, MAIL_CHECK_DETAIL)
        self.mail.assert_awaited_once()

    async def make_mail_check(self, name: str) -> AccountDeletionRequest:
        target, _ = await self.signup(name)
        return await AccountDeletionRequest.create(
            user=target,
            erased_at=self.now,
            photos_erased_at=self.now,
            mail_started_at=self.now,
            notify_email=f"{name}@mail.test",
        )

    async def test_person_resolves_mail_check(self) -> None:
        """갔으면 메일 없이 끝내고, 안 갔으면 원래 주소로 한 번 더 보냄. 두 번 누르면 409."""
        _, admin = await self.signup("boss", AdminRole.SUPER_ADMIN)
        sent, unsent = await self.make_mail_check("sent"), await self.make_mail_check("unsent")
        listed = (await self.client.get(URL, headers=admin)).json()["items"]
        assert [(row["status"], row["masked_email"]) for row in listed] == [
            ("MAIL_CHECK", "se***@mail.test"),
            ("MAIL_CHECK", "un***@mail.test"),
        ]

        done = await self.client.post(f"{URL}/{sent.id}/mail-check", json={"was_sent": True}, headers=admin)
        assert (done.status_code, done.json()["status"], done.json()["masked_email"]) == (200, "DONE", None)
        self.mail.assert_not_awaited()

        again = await self.client.post(f"{URL}/{unsent.id}/mail-check", json={"was_sent": False}, headers=admin)
        assert (again.status_code, again.json()["status"]) == (200, "DONE")
        self.mail.assert_awaited_once()
        assert self.mail.await_args.args[0] == "unsent@mail.test"

        for request in (sent, unsent):
            await request.refresh_from_db()
            assert request.notify_email is None and request.notified_at is not None
            repeated = await self.client.post(f"{URL}/{request.id}/mail-check", json={"was_sent": False}, headers=admin)
            assert (repeated.status_code, repeated.json()["detail"]) == (409, ALREADY_DONE_DETAIL)
        self.mail.assert_awaited_once()

    async def test_resend_failure_can_be_finished_by_pressing_again(self) -> None:
        _, admin = await self.signup("boss", AdminRole.SUPER_ADMIN)
        request = await self.make_mail_check("target")
        self.mail.side_effect = MailSendError
        failed = await self.client.post(f"{URL}/{request.id}/mail-check", json={"was_sent": False}, headers=admin)
        assert (failed.status_code, failed.json()["detail"]) == (503, MAIL_FAILED_DETAIL)
        assert (await self.client.get(URL, headers=admin)).json()["items"][0]["status"] == "INCOMPLETE"
        self.mail.side_effect = None
        finished = await self.client.post(f"{URL}/{request.id}/process", headers=admin)
        assert finished.json()["status"] == "DONE"

    async def test_mail_check_is_refused_when_not_needed_or_not_super(self) -> None:
        _, admin = await self.signup("boss", AdminRole.SUPER_ADMIN)
        _, operator = await self.signup("operator", AdminRole.ADMIN)
        target, _ = await self.signup("target")
        waiting = await AccountDeletionRequest.create(user=target)
        sending = await self.make_mail_check("sending")
        await AccountDeletionRequest.filter(id=sending.id).update(processing_started_at=self.now)
        body = {"was_sent": True}
        for request in (waiting, sending):  # 아직 안 지운 요청, 지금 보내고 있는 요청
            refused = await self.client.post(f"{URL}/{request.id}/mail-check", json=body, headers=admin)
            assert (refused.status_code, refused.json()["detail"]) == (409, NOT_MAIL_CHECK_DETAIL)
        check = await self.make_mail_check("check")
        url = f"{URL}/{check.id}/mail-check"
        assert (await self.client.post(url, json=body, headers=operator)).status_code == 403
        assert (await self.client.post(url, json={"was_sent": "no"}, headers=admin)).status_code == 422
        assert (
            await self.client.post(f"{URL}/{check.id + 1000}/mail-check", json=body, headers=admin)
        ).status_code == 404
        await check.refresh_from_db()
        assert check.notified_at is None and check.notify_email is not None
        log = await AdminAccessLog.filter(action=AdminAction.RESOLVE_MAIL_CHECK, status_code=403).get()
        assert log.target_id == check.user_id

    async def test_waits_for_photo_being_uploaded(self) -> None:
        target, _ = await self.signup("target")
        _, admin = await self.signup("boss", AdminRole.SUPER_ADMIN)
        request = await AccountDeletionRequest.create(user=target)
        url = f"{URL}/{request.id}/process"
        async with mark_uploading(target.id):
            waiting = await self.client.post(url, headers=admin)
        assert (waiting.status_code, waiting.json()["detail"]) == (503, UPLOADING_DETAIL)
        self.delete_photos.assert_not_called()
        self.mail.assert_not_awaited()
        assert (await self.client.post(url, headers=admin)).json()["status"] == "DONE"

    async def test_long_or_cancelled_upload_still_counts(self) -> None:
        """10분 넘게 걸려도 표시를 새로 쓰고, 요청이 취소되면 저장 스레드가 남아 있어 표시를 지우지 않음."""
        user_id = 987654321  # Redis에만 쓰는 번호
        key = f"{UPLOADING_KEY_PREFIX}{user_id}"
        async with redis_client() as redis:
            await redis.delete(key)
            try:
                with patch("app.services.meal_upload.UPLOADING_REFRESH_SECONDS", 0.05):
                    async with mark_uploading(user_id):
                        [upload_id] = await redis.zrange(key, 0, -1)
                        await redis.zadd(key, {upload_id: 0})  # 오래전에 시작한 것처럼
                        assert not await is_uploading(user_id)
                        async with asyncio.timeout(5):
                            while not await is_uploading(user_id):
                                await asyncio.sleep(0.02)
                assert not await is_uploading(user_id)  # 끝나면 바로 지움

                started = asyncio.Event()

                async def uploading() -> None:
                    async with mark_uploading(user_id):
                        started.set()
                        await asyncio.Event().wait()

                task = asyncio.create_task(uploading())
                await started.wait()
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
                assert await is_uploading(user_id)
            finally:
                await redis.delete(key)

    async def test_missing_mail_setting_is_not_done(self) -> None:
        """운영에서 SMTP_USER가 비면 완료로 적지 않고, 설정한 뒤 다시 누르면 원래 주소로 보냄."""
        target, _ = await self.signup("target")
        _, admin = await self.signup("boss", AdminRole.SUPER_ADMIN)
        request = await AccountDeletionRequest.create(user=target)
        url = f"{URL}/{request.id}/process"
        with patch("app.services.account_deletion.config", MagicMock(ENV=Env.PROD, SMTP_USER="")):
            refused = await self.client.post(url, headers=admin)
        assert (refused.status_code, refused.json()["detail"]) == (503, MAIL_FAILED_DETAIL)
        self.mail.assert_not_awaited()
        listed = (await self.client.get(URL, headers=admin)).json()["items"]
        assert listed[0]["status"] == "INCOMPLETE"
        assert (await self.client.post(url, headers=admin)).json()["status"] == "DONE"
        assert self.mail.await_args.args[0] == target.email

    async def test_rows_written_during_processing_are_erased_before_mail(self) -> None:
        """막기 직전에 인증을 통과한 저장이 커밋 뒤에 끼어든 경우."""
        target, _ = await self.signup("target")
        _, admin = await self.signup("boss", AdminRole.SUPER_ADMIN)
        request = await AccountDeletionRequest.create(user=target)

        async def late_writes(user_id: int) -> bool:
            await HealthLog.create(user_id=user_id, log_type="WEIGHT", value=60, measured_at=self.now)
            await User.filter(id=user_id).update(nickname="늦은이름")
            return False

        with patch(IS_UPLOADING, late_writes):
            await self.client.post(f"{URL}/{request.id}/process", headers=admin)
        assert not await HealthLog.filter(user_id=target.id).exists()
        assert (await User.get(id=target.id)).nickname == "탈퇴한 사용자"

    async def test_late_saves_after_erase_leave_no_trace(self) -> None:
        """인증 때 읽은 사용자 객체는 아직 활성이지만 DB에서는 이미 탈퇴한 경우."""
        stale_user, _ = await self.signup("target")
        await User.filter(id=stale_user.id).update(is_active=False)
        service = HealthLogService()
        weight = HealthLogCreateRequest(log_type=HealthLogType.WEIGHT, value=Decimal(60))
        monday = self.now.date() - timedelta(days=self.now.weekday())
        for saving in (
            service.create(stale_user, weight),
            service.put_weekly(stale_user, monday, WeeklyLogRequest(sleep_weekday_hours=7, sleep_weekend_hours=8)),
        ):
            with pytest.raises(HTTPException) as caught:
                await saving
            assert caught.value.status_code == status.HTTP_401_UNAUTHORIZED
        assert not await HealthLog.filter(user_id=stale_user.id).exists()

        # 프로필, 검진, 동의, 알림, 푸시, 피드백, 짝꿍, 챌린지도 같음 (#572 코드래빗)
        buddy, _ = await self.signup("buddy")
        await Pair.create(requester=buddy, invite_code="late")
        checkup = await CheckupRecord.create(user=stale_user, checked_on=self.now.date(), systolic_bp=120)
        rec = await Recommendation.create(
            user=stale_user,
            rec_type=RecommendationType.DAILY_ACTION,
            target_on=self.now.date(),
            status=GenerationStatus.COMPLETED,
            content="걷기",
            sources=[{"number": 1}],
        )
        consent_count = await UserConsent.filter(user_id=stale_user.id).count()
        bp = {"systolic_bp": 130, "diastolic_bp": 80}
        push = PushSubscriptionRequest.model_validate(
            {"endpoint": "https://fcm.googleapis.com/fcm/send/late", "keys": {"p256dh": "p", "auth": "a"}}
        )
        pairs = PairService()
        for name, saving in {
            "프로필": UserManageService().update_user(stale_user, UserUpdateRequest(nickname="늦은이름")),
            "검진 추가": CheckupRecordService().create(
                stale_user, CheckupRecordCreateRequest(checked_on=self.now.date(), **bp)
            ),
            "검진 수정": CheckupRecordService().update(stale_user, checkup.id, CheckupRecordUpdateRequest(**bp)),
            "동의": ConsentService().save_consent(
                stale_user.id,
                ConsentItem(agreement=Agreement.MODEL_IMPROVEMENT, version=config.TERMS_VERSION, is_agreed=True),
            ),
            "알림 설정": NotificationSettingService(NotificationSettingRepository()).update(
                stale_user, NotificationSettingsUpdateRequest(quiet_start=time(22), quiet_end=time(7))
            ),
            "푸시": PushSubscriptionService(PushSubscriptionRepository()).subscribe(stale_user.id, push, None),
            "피드백": RecommendationService().put_feedback(stale_user.id, rec.id, FeedbackRequest(is_helpful=True)),
            "초대 링크": pairs.create_invite(stale_user),
            "이메일 초대": pairs.create_email_invite(stale_user, buddy.email, BackgroundTasks()),
            "초대 수락": pairs.accept_invite(stale_user, "late"),
            "챌린지": ChallengeService().create(
                stale_user, ChallengeCreateRequest(title="걷기", times_per_week=3, mode="SOLO")
            ),
        }.items():
            with pytest.raises(HTTPException) as caught:
                await saving
            assert caught.value.status_code == status.HTTP_401_UNAUTHORIZED, name
        await stale_user.refresh_from_db()
        assert stale_user.nickname != "늦은이름" and stale_user.quiet_start is None
        await checkup.refresh_from_db()
        assert checkup.systolic_bp == 120 and await CheckupRecord.filter(user_id=stale_user.id).count() == 1
        assert await UserConsent.filter(user_id=stale_user.id).count() == consent_count
        for model in (PushSubscription, RecommendationFeedback):
            assert not await model.filter(user_id=stale_user.id).exists(), model.__name__
        assert not await Pair.filter(requester_id=stale_user.id).exists()
        assert (await Pair.get(invite_code="late")).status == PairStatus.PENDING
        assert not await Challenge.filter(created_by_id=stale_user.id).exists()

        await save_usage_log(stale_user.id, meal_id=5, feature=LlmFeature.CHATBOT_ANSWER, model="m", input_tokens=3)
        log = (await LlmUsageLog.all().values("user_id", "meal_id", "input_tokens"))[0]
        assert log == {"user_id": None, "meal_id": None, "input_tokens": 3}
