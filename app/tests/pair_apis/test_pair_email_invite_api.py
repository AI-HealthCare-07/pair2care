"""이메일 짝꿍 초대 (api.md 8-2 email, 8-3b, 8-4b, 8-5, 8-6). 메일은 모킹, 이메일 주소는 모두 가짜."""

import hashlib
import logging
import re
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.core import config, default_logger
from app.main import app
from app.models.pairs import Pair, PairStatus
from app.models.users import User
from app.repositories.pair_repository import PairRepository
from app.services.health_log_rules import KST
from app.services.mail import MailSendError
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

INVITES_URL = "/api/v1/pairs/invites"
PREVIEW_URL = f"{INVITES_URL}/preview"
ACCEPT_URL = f"{INVITES_URL}/accept"
PAIRS_URL = "/api/v1/pairs"
TEST_FRONTEND_BASE_URL = "http://pair2care.test"
SEND_MAIL = "app.services.pairs.send_mail"
NOW_KST = "app.services.pairs.now_kst"
EMAIL_INVITE_DAILY_LIMIT = 10
MAX_VALID_INVITES = 5
INVITE_TTL = timedelta(days=7)
INVITE_NOT_FOUND = "초대를 찾을 수 없어요."
INVITE_USED = "이미 사용된 초대예요."
INVITE_EXPIRED = "초대 링크가 만료됐어요. 새 링크를 받아 주세요."
ALREADY_PAIRED = "이미 짝꿍이에요."
OWN_EMAIL = "내 이메일로는 초대할 수 없어요."
TOO_MANY_INVITES = "보낸 초대가 많아요. 안 쓰는 초대를 먼저 취소해 주세요."
DAILY_LIMIT = {
    "detail": "오늘 보낼 수 있는 초대 메일을 다 보냈어요. 내일 다시 보내 주세요.",
    "code": "PAIR_INVITE_DAILY_LIMIT",
}


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def token_of(mail: AsyncMock) -> str:
    """마지막으로 보낸 메일 본문의 링크에서 토큰 (응답에는 안 나옴)."""
    assert mail.await_args is not None
    found = re.search(re.escape(f"{TEST_FRONTEND_BASE_URL}/invite#t=") + r"(\S+)", mail.await_args.kwargs["body"])
    assert found is not None
    return found.group(1)


class TestPairEmailInviteAPI(TestCase):
    async def login(self, client: AsyncClient, email: str, nickname: str = "테스터") -> User:
        await client.post("/api/v1/auth/signup", json=make_signup_data(email, nickname=nickname))
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        return await User.get(email=email)

    async def signup(self, email: str, nickname: str = "받는이") -> User:
        async with new_client() as client:
            await client.post("/api/v1/auth/signup", json=make_signup_data(email, nickname=nickname))
        return await User.get(email=email)

    async def send(self, client: AsyncClient, email: str, mail: AsyncMock | None = None) -> Any:
        with patch.object(config, "FRONTEND_BASE_URL", TEST_FRONTEND_BASE_URL), patch(SEND_MAIL, mail or AsyncMock()):
            return await client.post(INVITES_URL, json={"email": email})

    async def email_invite(self, inviter_email: str, invitee_email: str) -> tuple[AsyncClient, str, dict[str, Any]]:
        """보낸 사람 로그인 클라이언트(닫힘)·토큰·응답 본문."""
        async with new_client() as client:
            await self.login(client, inviter_email, nickname="민준")
            mail = AsyncMock()
            response = await self.send(client, invitee_email, mail)
        assert response.status_code == status.HTTP_201_CREATED, response.text
        return client, token_of(mail), response.json()

    # ---------- 8-2 만들기 ----------

    async def test_email_invite_stores_only_hash(self) -> None:
        """토큰 원문은 DB 어디에도 없고 token_hash = sha256(token). invite_code는 토큰과 무관한 자리값."""
        invitee = await self.signup("mail-to@example.com")
        mail = AsyncMock()
        async with new_client() as client:
            me = await self.login(client, "mail-from@example.com", nickname="민준")
            with patch.object(config, "FRONTEND_BASE_URL", TEST_FRONTEND_BASE_URL), patch(SEND_MAIL, mail):
                response = await client.post(INVITES_URL, json={"email": "mail-to@example.com"})

        assert response.status_code == status.HTTP_201_CREATED
        body = response.json()
        assert set(body) == {"pair_id", "invite_code", "invite_url", "status", "created_at"}
        assert body["invite_code"] is None
        assert body["invite_url"] is None  # 토큰은 메일에만 (보낸 사람에게도 안 줌)
        assert body["status"] == "PENDING"
        token = token_of(mail)
        assert len(token) >= 43
        row = (await Pair.filter(id=body["pair_id"]).values())[0]
        assert row["token_hash"] == hashlib.sha256(token.encode()).hexdigest()
        assert row["is_email_invite"] is True
        assert row["invitee_user_id"] == invitee.id
        assert row["requester_id"] == me.id
        assert row["partner_id"] is None
        assert row["invite_code"].startswith("email/")
        assert token not in row["invite_code"] and row["token_hash"] not in row["invite_code"]
        assert all(token not in str(value) for value in row.values())
        mail.assert_awaited_once()
        sent = mail.await_args
        assert sent is not None
        assert sent.kwargs["to"] == "mail-to@example.com"
        assert "민준" in sent.kwargs["subject"]

    async def test_share_link_unchanged(self) -> None:
        """본문 없음·{}은 지금 그대로 공유 링크 (원문 invite_code, /invite/{code}), 새 컬럼은 비어 있음."""
        async with new_client() as client:
            await self.login(client, "share-from@example.com")
            with patch.object(config, "FRONTEND_BASE_URL", TEST_FRONTEND_BASE_URL):
                responses = [await client.post(INVITES_URL), await client.post(INVITES_URL, json={})]

        for response in responses:
            assert response.status_code == status.HTTP_201_CREATED
            body = response.json()
            assert body["invite_url"] == f"{TEST_FRONTEND_BASE_URL}/invite/{body['invite_code']}"
            row = (await Pair.filter(id=body["pair_id"]).values("token_hash", "invitee_user_id", "is_email_invite"))[0]
            assert row["token_hash"] is None and row["invitee_user_id"] is None
            assert not row["is_email_invite"]

    async def test_response_same_for_member_and_non_member(self) -> None:
        """가입·미가입·비활성 대상 모두 같은 201·같은 값 모양에 메일도 감. 가입·활성 회원만 대상 저장."""
        await self.signup("member@example.com")
        inactive = await self.signup("inactive@example.com")
        await User.filter(id=inactive.id).update(is_active=False)
        cases = [
            ("member@example.com", True),
            ("  MEMBER@Example.com ", True),
            ("nobody@example.com", False),
            ("inactive@example.com", False),
        ]
        async with new_client() as client:
            await self.login(client, "same-from@example.com")
            for email, is_member in cases:
                with self.subTest(email), patch.object(config, "FRONTEND_BASE_URL", TEST_FRONTEND_BASE_URL):
                    mail = AsyncMock()
                    with patch(SEND_MAIL, mail):
                        response = await client.post(INVITES_URL, json={"email": email})
                    assert response.status_code == status.HTTP_201_CREATED
                    body = response.json()
                    assert set(body) == {"pair_id", "invite_code", "invite_url", "status", "created_at"}
                    assert body["invite_code"] is None and body["invite_url"] is None and body["status"] == "PENDING"
                    mail.assert_awaited_once()
                    assert mail.await_args is not None
                    assert mail.await_args.kwargs["to"].lower() == email.strip().lower()
                    row = (await Pair.filter(id=body["pair_id"]).values("invitee_user_id", "is_email_invite"))[0]
                    assert row["is_email_invite"] is True
                    assert (row["invitee_user_id"] is not None) is is_member
                    await Pair.filter(id=body["pair_id"]).update(status=PairStatus.ENDED)  # 5개 상한 피함

    async def test_invalid_request_is_422(self) -> None:
        async with new_client() as client:
            me = await self.login(client, "bad-from@example.com")
            for payload in ({"email": None}, {"email": "not-an-email"}, {"emial": "a@example.com"}, {"email": ""}):
                with self.subTest(payload):
                    response = await client.post(INVITES_URL, json=payload)
                    assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        assert await Pair.filter(requester_id=me.id).count() == 0

    async def test_own_email_is_409(self) -> None:
        async with new_client() as client:
            me = await self.login(client, "self@example.com")
            response = await self.send(client, " SELF@example.com")
        assert response.status_code == status.HTTP_409_CONFLICT
        assert response.json() == {"detail": OWN_EMAIL}
        assert await Pair.filter(requester_id=me.id).count() == 0

    async def test_mail_failure_still_201_and_logs_nothing_private(self) -> None:
        """메일 실패(MailSendError·그 밖의 예외)도 201. 로그에 토큰·이메일 원문 없음."""
        await self.signup("fail-to@example.com")
        async with new_client() as client:
            await self.login(client, "fail-from@example.com")
            for error in (MailSendError(), RuntimeError("smtp down")):
                with self.subTest(type(error).__name__):
                    mail = AsyncMock(side_effect=error)
                    with (
                        patch.object(config, "FRONTEND_BASE_URL", TEST_FRONTEND_BASE_URL),
                        patch(SEND_MAIL, mail),
                        self.assertLogs(default_logger, level=logging.WARNING) as logs,  # propagate=False라 직접 지정
                    ):
                        response = await client.post(INVITES_URL, json={"email": "fail-to@example.com"})
                    assert response.status_code == status.HTTP_201_CREATED
                    token = token_of(mail)
                    text = "\n".join(logs.output)
                    assert "fail-to@example.com" not in text and token not in text

    async def test_mail_subject_folds_line_breaks_in_nickname(self) -> None:
        """닉네임에 줄바꿈이 있어도 제목은 한 줄(공백으로)이라 메일이 실제 발송 단계까지 감. 글자 본문과 HTML 본문이 같이 들어감.

        공통 메일 모듈의 메시지 만들기까지 실제로 돌리고 SMTP 연결(_send_once)만 막음 (실제 발송 없음).
        """
        await self.signup("fold-to@example.com")
        send_once = MagicMock()
        async with new_client() as client:
            me = await self.login(client, "fold-from@example.com")
            await User.filter(id=me.id).update(nickname="민\r\n준 ")
            with (
                patch.object(config, "FRONTEND_BASE_URL", TEST_FRONTEND_BASE_URL),
                patch.object(config, "SMTP_USER", "sender@example.com"),
                patch("app.services.mail._send_once", send_once),
            ):
                response = await client.post(INVITES_URL, json={"email": "fold-to@example.com"})

        assert response.status_code == status.HTTP_201_CREATED
        send_once.assert_called_once()
        message = send_once.call_args.args[0]
        subject = str(message["Subject"])
        assert "\n" not in subject and "\r" not in subject
        assert "민 준님이 짝꿍 초대를 보냈어요" in subject
        assert message["To"] == "fold-to@example.com"
        assert message.get_content_type() == "multipart/alternative"
        plain = message.get_body(("plain",)).get_content()
        html = message.get_body(("html",)).get_content()
        url = next(line for line in plain.splitlines() if line.startswith(f"{TEST_FRONTEND_BASE_URL}/invite#t="))
        assert html.count(f'href="{url}"') == 2  # 버튼과 복사용 주소가 글자 본문의 링크와 같음
        assert "민 준</span>님이" in html and "민 준님이" in plain

    async def test_invitee_changed_before_lock_gets_no_invite(self) -> None:
        """대상 조회 뒤 잠금 전에 대상이 비활성·이메일 변경·삭제되면 미가입과 똑같이: 201·같은 키, 대상 null, 입력한 주소로 메일."""
        lookup = PairRepository.find_active_invitee

        async def deactivate(user_id: int) -> None:
            await User.filter(id=user_id).update(is_active=False)

        async def change_email(user_id: int) -> None:  # 탈퇴 처리와 같은 모양 (docs/operations.md)
            await User.filter(id=user_id).update(email=f"deleted_{user_id}@invalid")

        async def delete(user_id: int) -> None:
            await User.filter(id=user_id).delete()

        changes = {"inactive": deactivate, "email_changed": change_email, "deleted": delete}
        async with new_client() as client:
            await self.login(client, "change-from@example.com")
            for name, change in changes.items():
                with self.subTest(name):
                    target = await self.signup(f"change-{name}@example.com")

                    async def lookup_then_change(repository: PairRepository, email: str) -> Any:
                        found = await lookup(repository, email)
                        await change(target.id)  # noqa: B023 - subTest마다 그 자리에서 바로 씀
                        return found

                    mail = AsyncMock()
                    with (
                        patch.object(PairRepository, "find_active_invitee", lookup_then_change),
                        patch.object(config, "FRONTEND_BASE_URL", TEST_FRONTEND_BASE_URL),
                        patch(SEND_MAIL, mail),
                    ):
                        response = await client.post(INVITES_URL, json={"email": f"change-{name}@example.com"})

                    assert response.status_code == status.HTTP_201_CREATED, response.text
                    body = response.json()
                    assert set(body) == {"pair_id", "invite_code", "invite_url", "status", "created_at"}
                    assert body["invite_code"] is None and body["status"] == "PENDING"
                    row = (await Pair.filter(id=body["pair_id"]).values("invitee_user_id", "is_email_invite"))[0]
                    assert row["is_email_invite"] is True and row["invitee_user_id"] is None
                    mail.assert_awaited_once()
                    assert mail.await_args is not None
                    assert mail.await_args.kwargs["to"] == f"change-{name}@example.com"
                    await Pair.filter(id=body["pair_id"]).update(status=PairStatus.ENDED)  # 5개 상한 피함

    async def test_daily_limit(self) -> None:
        """KST 하루 이메일 초대 10번(취소 포함) → 11번째 429. 공유 링크는 안 셈, 어제 것도 안 셈."""
        today = datetime.now(KST).replace(hour=0, minute=0, second=0, microsecond=0)
        async with new_client() as client:
            me = await self.login(client, "daily-from@example.com")
            yesterday = await Pair.create(
                requester=me, invite_code="email/old", is_email_invite=True, status=PairStatus.ENDED
            )
            await Pair.filter(id=yesterday.id).update(created_at=today - timedelta(seconds=1))  # 어제 23:59:59
            for _ in range(EMAIL_INVITE_DAILY_LIMIT):
                response = await self.send(client, "nobody@example.com")
                assert response.status_code == status.HTTP_201_CREATED
                await Pair.filter(id=response.json()["pair_id"]).update(status=PairStatus.ENDED)  # 취소도 셈
            over = await self.send(client, "nobody@example.com")
            share = await client.post(INVITES_URL)  # 공유 링크는 하루 상한과 무관

        assert over.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        assert over.json() == DAILY_LIMIT
        assert share.status_code == status.HTTP_201_CREATED
        assert await Pair.filter(requester_id=me.id, is_email_invite=True).count() == EMAIL_INVITE_DAILY_LIMIT + 1

    async def test_valid_invite_limit_counts_both_kinds(self) -> None:
        """5개 상한은 공유 링크·이메일 초대 합산이고, 하루 상한보다 먼저 봄."""
        async with new_client() as client:
            me = await self.login(client, "five-from@example.com")
            for _ in range(3):
                await client.post(INVITES_URL)
            for _ in range(2):
                assert (await self.send(client, "nobody@example.com")).status_code == status.HTTP_201_CREATED
            response = await self.send(client, "nobody@example.com")
        assert response.status_code == status.HTTP_409_CONFLICT
        assert response.json() == {"detail": TOO_MANY_INVITES}
        assert await Pair.filter(requester_id=me.id).count() == MAX_VALID_INVITES

    # ---------- 8-3b·8-4b 대상 확인 ----------

    async def test_invitee_previews_and_accepts(self) -> None:
        invitee_email = "accept-to@example.com"
        await self.signup(invitee_email, nickname="서연")
        _, token, created = await self.email_invite("accept-from@example.com", invitee_email)
        inviter = await User.get(email="accept-from@example.com")
        async with new_client() as client:
            me = await self.login(client, invitee_email)
            preview = await client.post(PREVIEW_URL, json={"token": token})
            accepted = await client.post(ACCEPT_URL, json={"token": token})
            again = await client.post(ACCEPT_URL, json={"token": token})
            listed = await client.get(PAIRS_URL)

        assert preview.status_code == status.HTTP_200_OK
        expires_at = datetime.fromisoformat(created["created_at"]) + INVITE_TTL
        assert preview.json() == {
            "requester_nickname": "민준",
            "status": "PENDING",
            "expires_at": expires_at.isoformat(),
        }
        assert accepted.status_code == status.HTTP_200_OK
        assert accepted.json()["partner"] == {"user_id": inviter.id, "nickname": "민준"}
        assert accepted.json()["pair_id"] == created["pair_id"]
        row = (await Pair.filter(id=created["pair_id"]).values("partner_id", "status", "pair_key"))[0]
        assert row["partner_id"] == me.id and row["status"] == PairStatus.ACCEPTED
        assert again.status_code == status.HTTP_409_CONFLICT and again.json() == {"detail": INVITE_USED}
        assert [item["pair_id"] for item in listed.json()["items"]] == [created["pair_id"]]

    async def test_not_invitee_gets_same_404(self) -> None:
        """대상 아님·보낸 본인(미가입 초대 포함)·없는 토큰·해시를 토큰으로 → 모두 같은 404, 상태가 바뀌어도 404."""
        await self.signup("target@example.com")
        _, token, created = await self.email_invite("nf-from@example.com", "target@example.com")
        _, orphan_token, _ = await self.email_invite("nf-from@example.com", "nobody@example.com")
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        async with new_client() as stranger, new_client() as inviter:
            await self.login(stranger, "stranger@example.com")
            await self.login(inviter, "nf-from@example.com")
            cases = [
                ("다른 사람", stranger, token),
                ("보낸 본인", inviter, token),
                ("미가입 초대를 보낸 본인", inviter, orphan_token),
                ("없는 토큰", stranger, "x" * 43),
                ("해시를 토큰으로", stranger, token_hash),
            ]
            for pair_status in (PairStatus.PENDING, PairStatus.ACCEPTED, PairStatus.ENDED):
                await Pair.filter(id=created["pair_id"]).update(status=pair_status)
                for label, client, value in cases:
                    with self.subTest(f"{label} {pair_status}"):
                        for url in (PREVIEW_URL, ACCEPT_URL):
                            response = await client.post(url, json={"token": value})
                            assert response.status_code == status.HTTP_404_NOT_FOUND
                            assert response.json() == {"detail": INVITE_NOT_FOUND}
        row = (await Pair.filter(id=created["pair_id"]).values("partner_id", "pair_key"))[0]
        assert row == {"partner_id": None, "pair_key": None}

    async def test_new_member_accepts_invite_sent_before_signup(self) -> None:
        """가입 전에 받은 메일 : 그 링크로 가입한 뒤 미리보기·수락. 한 번 쓰면 다른 사람은 409 (12/21)."""
        _, token, created = await self.email_invite("new-from@example.com", "newbie@example.com")
        async with new_client() as client, new_client() as late:
            me = await self.login(client, "newbie@example.com")  # 초대를 받은 뒤 가입
            await self.login(late, "late@example.com")
            preview = await client.post(PREVIEW_URL, json={"token": token})
            accepted = await client.post(ACCEPT_URL, json={"token": token})
            second = await late.post(ACCEPT_URL, json={"token": token})
        assert preview.status_code == status.HTTP_200_OK
        assert preview.json()["requester_nickname"] == "민준" and preview.json()["status"] == "PENDING"
        assert accepted.status_code == status.HTTP_200_OK
        assert second.status_code == status.HTTP_409_CONFLICT and second.json() == {"detail": INVITE_USED}
        row = (await Pair.filter(id=created["pair_id"]).values("partner_id", "status"))[0]
        assert row == {"partner_id": me.id, "status": PairStatus.ACCEPTED}

    async def test_invitee_null_after_user_deleted(self) -> None:
        """대상 회원 행이 지워져 invitee가 null이 되면 미가입 초대와 같음: 메일 링크로만 열리고 경로 API로는 안 열림."""
        target = await self.signup("gone@example.com")
        _, token, created = await self.email_invite("gone-from@example.com", "gone@example.com")
        await target.delete()
        row = (await Pair.filter(id=created["pair_id"]).values("invitee_user_id", "is_email_invite", "invite_code"))[0]
        assert row["invitee_user_id"] is None and row["is_email_invite"] is True
        async with new_client() as client:
            await self.login(client, "gone-other@example.com")
            legacy = await client.post(f"{INVITES_URL}/{row['invite_code']}/accept")
            by_token = await client.post(PREVIEW_URL, json={"token": token})
        assert legacy.status_code == status.HTTP_404_NOT_FOUND
        assert by_token.status_code == status.HTTP_200_OK

    async def test_expired_and_already_paired(self) -> None:
        await self.signup("exp-to@example.com")
        _, token, created = await self.email_invite("exp-from@example.com", "exp-to@example.com")
        later = datetime.fromisoformat(created["created_at"]) + INVITE_TTL
        async with new_client() as client:
            await self.login(client, "exp-to@example.com")
            with patch(NOW_KST, return_value=later):
                preview = await client.post(PREVIEW_URL, json={"token": token})
                expired = await client.post(ACCEPT_URL, json={"token": token})
        assert preview.json()["status"] == "EXPIRED"
        assert expired.status_code == status.HTTP_410_GONE and expired.json() == {"detail": INVITE_EXPIRED}

        # 이미 짝꿍인 두 사람: 공유 링크로 먼저 맺은 뒤 이메일 초대 수락 → 409
        _, token2, _ = await self.email_invite("exp-from@example.com", "exp-to@example.com")
        async with new_client() as inviter, new_client() as invitee:
            await self.login(inviter, "exp-from@example.com")
            await self.login(invitee, "exp-to@example.com")
            code = (await inviter.post(INVITES_URL)).json()["invite_code"]
            assert (await invitee.post(f"{INVITES_URL}/{code}/accept")).status_code == status.HTTP_200_OK
            response = await invitee.post(ACCEPT_URL, json={"token": token2})
        assert response.status_code == status.HTTP_409_CONFLICT and response.json() == {"detail": ALREADY_PAIRED}

    # ---------- 8-4c 연결, 8-5b 받은 목록, 8-4d 수락 ----------

    async def received(self, client: AsyncClient) -> list[dict[str, Any]]:
        response = await client.get(f"{INVITES_URL}/received")
        assert response.status_code == status.HTTP_200_OK
        items: list[dict[str, Any]] = response.json()["items"]
        return items

    async def test_claimed_invite_stays_after_login_again(self) -> None:
        """가입 전에 받은 초대를 연결하면 다시 로그인해도 목록에 남고, 토큰 없이 수락할 수 있음."""
        _, token, body = await self.email_invite("claim-from@example.com", "claim-to@example.com")
        async with new_client() as client:
            me = await self.login(client, "claim-to@example.com")
            assert await self.received(client) == []
            for _ in range(2):  # 다시 해도 같음
                claimed = await client.post(f"{INVITES_URL}/claim", json={"token": token})
                assert claimed.status_code == status.HTTP_204_NO_CONTENT
            assert (await Pair.get(id=body["pair_id"])).status == PairStatus.PENDING  # 연결은 수락이 아님
        async with new_client() as again:
            await self.login(again, "claim-to@example.com")
            [item] = await self.received(again)
            assert set(item) == {"pair_id", "requester_nickname", "status", "expires_at"}
            assert (item["pair_id"], item["requester_nickname"]) == (body["pair_id"], "민준")
            accepted = await again.post(f"{INVITES_URL}/received/{body['pair_id']}/accept")
            assert accepted.status_code == status.HTTP_200_OK
            assert await self.received(again) == []
            assert (await Pair.get(id=body["pair_id"])).partner_id == me.id  # type: ignore[attr-defined]

    async def test_claim_rejections_are_same_404(self) -> None:
        """보낸 본인, 이미 다른 회원 것, 없는 토큰, 취소, 만료는 모두 같은 404이고 남의 초대는 수락할 수 없음."""
        _, token, body = await self.email_invite("cl-from@example.com", "cl-to@example.com")
        _, ended_token, ended = await self.email_invite("cl-from2@example.com", "cl-to2@example.com")
        _, old_token, old = await self.email_invite("cl-from3@example.com", "cl-to3@example.com")
        await Pair.filter(id=ended["pair_id"]).update(status=PairStatus.ENDED)
        await Pair.filter(id=old["pair_id"]).update(created_at=datetime.now(KST) - INVITE_TTL)

        async def claim(client: AsyncClient, value: str) -> tuple[int, Any]:
            response = await client.post(f"{INVITES_URL}/claim", json={"token": value})
            return response.status_code, response.json() if response.content else None

        not_found = (status.HTTP_404_NOT_FOUND, {"detail": INVITE_NOT_FOUND})
        async with new_client() as sender, new_client() as first, new_client() as second:
            await self.login(sender, "cl-from@example.com")
            await self.login(first, "cl-first@example.com")
            await self.login(second, "cl-second@example.com")
            assert await claim(sender, token) == not_found
            assert (await claim(first, token))[0] == status.HTTP_204_NO_CONTENT
            for value in (token, "no-such-token", ended_token, old_token):
                assert await claim(second, value) == not_found
            stolen = await second.post(f"{INVITES_URL}/received/{body['pair_id']}/accept")
            assert (stolen.status_code, stolen.json()) == not_found
            assert await self.received(second) == []
            assert len(await self.received(first)) == 1

    async def test_received_hides_unusable_invites(self) -> None:
        """이미 회원이면 연결 없이도 목록에 나옴. 만료, 탈퇴한 사람, 이미 짝꿍이 보낸 초대는 뺌."""
        me = await self.signup("rc-to@example.com")
        sent = [await self.email_invite(f"rc-from{i}@example.com", "rc-to@example.com") for i in range(4)]
        ids = [body["pair_id"] for _, _, body in sent]
        await Pair.filter(id=ids[1]).update(created_at=datetime.now(KST) - INVITE_TTL)
        await User.filter(email="rc-from2@example.com").update(is_active=False)
        partner = await User.get(email="rc-from3@example.com")
        await Pair.create(
            requester_id=me.id,
            partner_id=partner.id,
            invite_code="rc-pair",
            pair_key=f"{me.id}:{partner.id}",
            status=PairStatus.ACCEPTED,
            accepted_at=datetime.now(KST),
        )
        async with new_client() as client:
            await self.login(client, "rc-to@example.com")
            assert [item["pair_id"] for item in await self.received(client)] == [ids[0]]

    async def test_received_requires_login(self) -> None:
        async with new_client() as client:
            assert (await client.get(f"{INVITES_URL}/received")).status_code == status.HTTP_401_UNAUTHORIZED

    async def test_token_body_validation(self) -> None:
        async with new_client() as client:
            await self.login(client, "tok@example.com")
            for payload in ({}, {"token": ""}, {"token": None}, {"token": "x" * 129}, {"token": "a", "x": 1}):
                with self.subTest(payload):
                    for url in (PREVIEW_URL, ACCEPT_URL):
                        response = await client.post(url, json=payload)
                        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        async with new_client() as anonymous:
            unauthenticated = await anonymous.post(PREVIEW_URL, json={"token": "a"})
        assert unauthenticated.status_code == status.HTTP_401_UNAUTHORIZED

    # ---------- 기존 경로 API와 경계 ----------

    async def test_legacy_path_api_cannot_reach_email_invite(self) -> None:
        """8-3·8-4 경로로 자리값·토큰·해시·인코딩한 슬래시를 넣어도 이메일 초대는 404, 대상 본인이어도."""
        await self.signup("path-to@example.com")
        _, token, created = await self.email_invite("path-from@example.com", "path-to@example.com")
        row = (await Pair.filter(id=created["pair_id"]).values("invite_code", "token_hash"))[0]
        placeholder = row["invite_code"]
        values = [
            token,
            row["token_hash"],
            placeholder.replace("/", "%2F"),
            placeholder.replace("/", "%252F"),
            placeholder.removeprefix("email/"),
        ]
        async with new_client() as client:
            await self.login(client, "path-to@example.com")
            for value in values:
                with self.subTest(value[:12]):
                    preview = await client.get(f"{INVITES_URL}/{value}")
                    accept = await client.post(f"{INVITES_URL}/{value}/accept")
                    assert preview.status_code == status.HTTP_404_NOT_FOUND
                    assert accept.status_code == status.HTTP_404_NOT_FOUND
        assert (await Pair.get(id=created["pair_id"])).status == PairStatus.PENDING

    async def test_legacy_rows_with_null_columns_still_work(self) -> None:
        """새 컬럼이 모두 NULL인 기존 공유 링크 행: 8-3 미리보기·8-5 재복사·8-4 수락·8-6 취소가 그대로."""
        async with new_client() as inviter, new_client() as viewer:
            me = await self.login(inviter, "legacy-from@example.com", nickname="민준")
            await self.login(viewer, "legacy-to@example.com")
            await Pair.create(requester=me, invite_code="legacy-code-1", status=PairStatus.PENDING)
            await Pair.create(requester=me, invite_code="legacy-code-2", status=PairStatus.PENDING)
            raw = await Pair.filter(requester_id=me.id).values("token_hash", "invitee_user_id", "is_email_invite")
            assert all(value is None for row in raw for value in row.values())
            with patch.object(config, "FRONTEND_BASE_URL", TEST_FRONTEND_BASE_URL):
                listed = await inviter.get(PAIRS_URL, params={"status": "PENDING"})
            preview = await viewer.get(f"{INVITES_URL}/legacy-code-1")
            accept = await viewer.post(f"{INVITES_URL}/legacy-code-1/accept")
            other = await Pair.get(invite_code="legacy-code-2")
            cancel = await inviter.post(f"{PAIRS_URL}/{other.id}/end", json={"expected_status": "PENDING"})

        urls = sorted(item["invite_url"] for item in listed.json()["items"])
        assert urls == [f"{TEST_FRONTEND_BASE_URL}/invite/legacy-code-{n}" for n in (1, 2)]
        assert preview.status_code == status.HTTP_200_OK and preview.json()["requester_nickname"] == "민준"
        assert accept.status_code == status.HTTP_200_OK
        assert cancel.status_code == status.HTTP_200_OK

    # ---------- 8-5·8-6 ----------

    async def test_pending_list_and_cancel(self) -> None:
        """8-5에서 이메일 초대는 invite_url null·partner null·대상 정보 없음, 공유 링크는 재복사 그대로. 8-6으로 취소."""
        await self.signup("list-to@example.com")
        async with new_client() as client:
            await self.login(client, "list-from@example.com")
            with patch.object(config, "FRONTEND_BASE_URL", TEST_FRONTEND_BASE_URL):
                share = (await client.post(INVITES_URL)).json()
            email = (await self.send(client, "list-to@example.com")).json()
            with patch.object(config, "FRONTEND_BASE_URL", TEST_FRONTEND_BASE_URL):
                listed = (await client.get(PAIRS_URL, params={"status": "PENDING"})).json()["items"]
            cancel = await client.post(f"{PAIRS_URL}/{email['pair_id']}/end", json={"expected_status": "PENDING"})
            after = (await client.get(PAIRS_URL, params={"status": "PENDING"})).json()["items"]

        by_id = {item["pair_id"]: item for item in listed}
        assert set(by_id[email["pair_id"]]) == {"pair_id", "partner", "status", "invite_url", "created_at"}
        assert by_id[email["pair_id"]]["invite_url"] is None
        assert by_id[email["pair_id"]]["partner"] is None
        assert by_id[share["pair_id"]]["invite_url"] == share["invite_url"]
        assert cancel.status_code == status.HTTP_200_OK
        assert [item["pair_id"] for item in after] == [share["pair_id"]]
