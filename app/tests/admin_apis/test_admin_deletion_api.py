"""14-5, 14-6 계정 삭제 요청 목록과 처리."""

from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.account_deletion_requests import AccountDeletionRequest
from app.models.challenge_checks import ChallengeCheck
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge, ChallengeStatus
from app.models.health_logs import HealthLog
from app.models.meals import Meal, MealStatus
from app.models.pairs import Pair, PairStatus
from app.models.user_consents import UserConsent
from app.models.users import AdminRole, User
from app.services.account_deletion import (
    ADMIN_ACCOUNT_DETAIL,
    ALREADY_DONE_DETAIL,
    ERASED_MODELS,
    MAIL_FAILED_DETAIL,
    PHOTO_FAILED_DETAIL,
)
from app.services.health_log_rules import KST
from app.services.mail import MailSendError
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

URL = "/api/v1/admin/deletion-requests"
SEND_MAIL = "app.services.account_deletion.send_mail"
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
        others_pair = await Pair.create(
            requester=buddy, partner=third, invite_code="c3", pair_key="k3", status=PairStatus.ACCEPTED
        )
        shared = await self.challenge(target, {target: JOINED, buddy: JOINED}, pair)
        group = await self.challenge(target, {target: JOINED, third: JOINED, buddy: JOINED})
        lonely_group = await self.challenge(target, {target: JOINED, buddy: INVITED})
        await ChallengeCheck.create(challenge=shared, user=buddy, checked_on=self.now.date())
        await ChallengeCheck.create(challenge=shared, user=target, checked_on=self.now.date())
        for user in (target, buddy):
            await HealthLog.create(user=user, log_type="WEIGHT", value=60, measured_at=self.now)
            await Meal.create(user=user, image_url="x", eaten_at=self.now, status=MealStatus.COMPLETED)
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
        self.delete_photos.assert_called_once_with(target.id)
        me = await self.client.get("/api/v1/users/me", headers=target_headers)
        assert me.status_code == status.HTTP_401_UNAUTHORIZED
        # 완료 메일은 원래 주소로, 보낸 뒤 주소는 남기지 않음
        self.mail.assert_awaited_once()
        assert self.mail.await_args.args[0] == target.email
        await request.refresh_from_db()
        assert request.notify_email is None and request.notified_at is not None
        # 짝꿍 것은 그대로
        assert await HealthLog.filter(user_id=buddy.id).count() == await Meal.filter(user_id=buddy.id).count() == 1
        assert await UserConsent.filter(user_id=buddy.id).exists()
        assert await ChallengeCheck.filter(challenge_id=shared.id).count() == 2
        assert await self.status_of(shared, buddy) == JOINED and await self.status_of(shared, target) == LEFT
        await pair.refresh_from_db()
        await invite.refresh_from_db()
        await others_pair.refresh_from_db()
        assert (pair.status, invite.status) == (PairStatus.ENDED, PairStatus.ENDED)
        assert others_pair.status == PairStatus.ACCEPTED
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
