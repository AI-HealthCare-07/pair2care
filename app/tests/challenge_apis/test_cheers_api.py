"""홈 짝꿍 카드 GET /pairs/today (8-5c)와 응원 GET·POST /challenges/{id}/cheers (8-12)."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

from httpx import AsyncClient, Response
from tortoise.contrib.test import TestCase, TruncationTestCase
from tortoise.exceptions import IntegrityError

from app.models.challenge_checks import ChallengeCheck
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge, ChallengeStatus
from app.models.cheers import Cheer
from app.models.notification_settings import NotificationSetting, NotificationType
from app.models.pairs import Pair, PairStatus
from app.models.users import User
from app.repositories.cheer_repository import CheerRepository
from app.services.challenges import KST
from app.services.cheer_texts import BOTH_DONE, NOT_YET, PARTNER_DONE, WEEK_FILLED
from app.services.pair_today import PairTodayService
from app.tests.challenge_apis.race_helpers import Gate, race
from app.tests.challenge_apis.test_challenge_invite_api import URL, body, login, make_pair, make_user, new_client
from app.tests.clock_helpers import FakeClock

TODAY_URL = "/api/v1/pairs/today"
SEND_PUSH = "app.services.challenge_notifications.send_push"
PRESET = NOT_YET[0]


@dataclass
class Duo:
    host: AsyncClient
    guest: AsyncClient
    me: User
    partner: User
    pair: Pair

    async def challenge(self, joined: bool = True, by_partner: bool = False, title: str = "점심 먹고 걷기") -> int:
        maker, other, invited = (
            (self.guest, self.host, self.me) if by_partner else (self.host, self.guest, self.partner)
        )
        created = await maker.post(URL, json={**body("PAIR", [invited.id]), "title": title})
        assert created.status_code == 201
        challenge_id = int(created.json()["id"])
        if joined:
            assert (await other.post(f"{URL}/{challenge_id}/join")).status_code == 200
        return challenge_id

    async def today(self) -> dict:
        response = await self.host.get(TODAY_URL)
        assert response.status_code == 200
        return dict(response.json())


async def cheer(client: AsyncClient, challenge_id: int, message: str = PRESET) -> Response:
    return await client.post(f"{URL}/{challenge_id}/cheers", json={"message": message})


@asynccontextmanager
async def duo(name: str) -> AsyncGenerator[Duo]:
    async with new_client() as host, new_client() as guest:
        me = await login(host, f"{name}-me@example.com")
        partner = await login(guest, f"{name}-partner@example.com")
        await User.filter(id=me.id).update(nickname="지연")
        await User.filter(id=partner.id).update(nickname="민수")
        yield Duo(host, guest, me, partner, await make_pair(me, partner))


class TestPairToday(TestCase):
    async def test_no_pair(self) -> None:
        async with new_client() as client:
            assert (await client.get(TODAY_URL)).status_code == 401
            await login(client, "today-alone@example.com")
            response = await client.get(TODAY_URL)

        assert response.json() == {
            "state": "NO_PAIR",
            "partner": None,
            "challenge": None,
            "i_checked_today": None,
            "partner_checked_today": None,
            "cheer_options": [],
            "sent_cheer": None,
            "received_cheer": None,
            "is_received_yesterday": False,
        }

    async def test_pair_without_challenge(self) -> None:
        async with duo("today-none") as d:
            got = await d.today()

        assert (got["state"], got["challenge"]) == ("NO_CHALLENGE", None)
        assert got["partner"] == {"user_id": d.partner.id, "nickname": "민수"}

    async def test_waiting_then_invited_wins(self) -> None:
        async with duo("today-invite") as d:
            waiting_id = await d.challenge(joined=False)
            waiting = await d.today()
            await d.challenge()  # 둘 다 참여 중인 것이 생겨도
            invited_id = await d.challenge(joined=False, by_partner=True)
            invited = await d.today()

        assert (waiting["state"], waiting["challenge"]["id"]) == ("WAITING", waiting_id)
        assert waiting["cheer_options"] == []
        assert (invited["state"], invited["challenge"]["id"]) == ("INVITED", invited_id)

    async def test_together_shows_checks_and_filled_without_health_values(self) -> None:
        async with duo("today-together") as d:
            challenge_id = await d.challenge()
            before = await d.today()
            await d.guest.post(f"{URL}/{challenge_id}/checks", json={})
            partner_done = await d.today()
            await d.host.post(f"{URL}/{challenge_id}/checks", json={})
            both_done = await d.today()

        assert before["cheer_options"] == list(NOT_YET)
        assert partner_done == {
            "state": "TOGETHER",
            "partner": {"user_id": d.partner.id, "nickname": "민수"},
            "challenge": {"id": challenge_id, "title": "점심 먹고 걷기", "filled": 1, "total": 6},
            "i_checked_today": False,
            "partner_checked_today": True,
            "cheer_options": list(PARTNER_DONE),
            "sent_cheer": None,
            "received_cheer": None,
            "is_received_yesterday": False,
        }
        assert both_done["i_checked_today"] is True
        assert both_done["cheer_options"] == list(BOTH_DONE)

    async def test_filled_counts_personal_target_only_up_to_target(self) -> None:
        async with duo("today-filled") as d:
            challenge_id = await d.challenge()
            await ChallengeParticipant.filter(challenge_id=challenge_id).update(times_per_week=1)
            monday = datetime(2026, 12, 21, 10, tzinfo=KST)
            for user in (d.me, d.partner):
                for days in range(2):
                    await ChallengeCheck.create(
                        challenge_id=challenge_id, user=user, checked_on=(monday + timedelta(days=days)).date()
                    )
            await Challenge.filter(id=challenge_id).update(ends_on=None)
            clock = FakeClock(monday + timedelta(days=3))
            with patch("app.services.pair_today.datetime", clock.datetime_class()):
                got = await d.today()

        assert (got["challenge"]["filled"], got["challenge"]["total"]) == (2, 2)
        assert got["cheer_options"] == list(WEEK_FILLED)

    async def test_picks_received_cheer_then_partner_checked_then_newest(self) -> None:
        async with duo("today-pick") as d:
            cheered = await d.challenge(title="응원 받은 것")
            checked = await d.challenge(title="짝꿍이 한 것")
            newest = await d.challenge(title="최근 것")
            picked = [(await d.today())["challenge"]["id"]]
            await d.guest.post(f"{URL}/{checked}/checks", json={})
            picked.append((await d.today())["challenge"]["id"])
            await cheer(d.guest, cheered)
            got = await d.today()
            picked.append(got["challenge"]["id"])

        assert picked == [newest, checked, cheered]
        assert got["received_cheer"] == PRESET

    async def test_yesterdays_cheer_is_picked_after_partner_checked_today(self) -> None:
        async with duo("today-pick-old") as d:
            cheered = await d.challenge(title="어제 응원 받은 것")
            newest = await d.challenge(title="최근 것")
            await cheer(d.guest, cheered)
            await Cheer.all().update(sent_on=datetime.now(KST).date() - timedelta(days=1))
            picked = [(await d.today())["challenge"]["id"]]
            await d.guest.post(f"{URL}/{newest}/checks", json={})
            picked.append((await d.today())["challenge"]["id"])

        assert picked == [cheered, newest]

    async def test_ended_left_and_group_challenges_are_not_shown(self) -> None:
        async with duo("today-skip") as d:
            ended = await d.challenge()
            await Challenge.filter(id=ended).update(status=ChallengeStatus.ENDED)
            over = await d.challenge()
            yesterday = datetime.now(KST).date() - timedelta(days=1)
            await Challenge.filter(id=over).update(starts_on=yesterday, ends_on=yesterday)
            declined = await d.challenge(joined=False)
            await d.guest.post(f"{URL}/{declined}/decline")
            await d.host.post(URL, json=body("GROUP", [d.partner.id]))
            without_running = (await d.today())["state"]
            await d.challenge()
            await Pair.filter(id=d.pair.id).update(status=PairStatus.ENDED, pair_key=None)
            after_pair_end = (await d.today())["state"]

        assert (without_running, after_pair_end) == ("NO_CHALLENGE", "NO_PAIR")


class TestCheers(TestCase):
    async def test_send_once_a_day_and_both_see_it(self) -> None:
        async with duo("cheer-send") as d:
            challenge_id = await d.challenge()
            first = await cheer(d.host, challenge_id)
            again = await cheer(d.host, challenge_id, "직접 쓴 말도 합쳐서 한 번")
            back = await cheer(d.guest, challenge_id, "고마워요")
            mine = await d.host.get(f"{URL}/{challenge_id}/cheers")
            home = await d.today()

        assert (first.status_code, first.json()) == (201, {"sent_cheer": PRESET})
        assert (again.status_code, again.json()["detail"]) == (429, "오늘은 이미 응원을 보냈어요.")
        assert back.status_code == 201
        assert mine.json() == {
            "cheer_options": list(NOT_YET),
            "sent_cheer": PRESET,
            "received_cheer": "고마워요",
            "is_received_yesterday": False,
        }
        assert (home["sent_cheer"], home["received_cheer"]) == (PRESET, "고마워요")
        saved = await Cheer.get(from_user_id=d.me.id)
        assert (saved.to_user_id, saved.challenge_id) == (d.partner.id, challenge_id)

    async def test_todays_cheers_stay_after_partner_leaves(self) -> None:
        async with duo("cheer-left") as d:
            challenge_id = await d.challenge()
            await cheer(d.host, challenge_id, "고마워요")
            await cheer(d.guest, challenge_id)
            assert (
                await d.guest.post(f"/api/v1/pairs/{d.pair.id}/end", json={"expected_status": "ACCEPTED"})
            ).status_code == 200
            got = await d.host.get(f"{URL}/{challenge_id}/cheers")

        assert got.json() == {
            "cheer_options": [],
            "sent_cheer": "고마워요",
            "received_cheer": PRESET,
            "is_received_yesterday": False,
        }

    async def test_can_send_again_after_midnight_kst(self) -> None:
        async with duo("cheer-midnight") as d:
            challenge_id = await d.challenge()
            clock = FakeClock(datetime.now(KST).replace(hour=23, minute=59))
            with patch("app.services.pair_today.datetime", clock.datetime_class()):
                codes = [(await cheer(d.host, challenge_id)).status_code]
                clock.current += timedelta(minutes=2)
                shown = (await d.host.get(f"{URL}/{challenge_id}/cheers")).json()["sent_cheer"]
                codes.append((await cheer(d.host, challenge_id)).status_code)

        assert codes == [201, 201]
        assert shown is None  # 어제 보낸 것은 오늘 화면에 없음

    async def test_yesterdays_received_cheer_shows_until_a_new_one(self) -> None:
        """밤에 온 응원을 다음 날 열어도 보임. 보낸 말은 오늘 것만 (다시 보낼 수 있게)."""
        async with duo("cheer-yesterday") as d:
            challenge_id = await d.challenge()
            clock = FakeClock(datetime.now(KST).replace(hour=23, minute=59))
            url = f"{URL}/{challenge_id}/cheers"
            with patch("app.services.pair_today.datetime", clock.datetime_class()):
                await cheer(d.host, challenge_id)
                await cheer(d.guest, challenge_id, "밤에 보낸 말")
                clock.current += timedelta(minutes=2)
                next_day = (await d.host.get(url)).json()
                home = await d.today()
                await cheer(d.guest, challenge_id, "새로 보낸 말")
                newer = (await d.host.get(url)).json()
                clock.current += timedelta(days=2)
                later = (await d.host.get(url)).json()

        assert (next_day["sent_cheer"], next_day["received_cheer"]) == (None, "밤에 보낸 말")
        assert home["received_cheer"] == "밤에 보낸 말"
        assert newer["received_cheer"] == "새로 보낸 말"
        assert later["received_cheer"] is None
        # 어제 것인지 화면이 구분할 수 있게 (#595 현지 리뷰)
        assert [got["is_received_yesterday"] for got in (next_day, home, newer, later)] == [True, True, False, False]

    async def test_message_length_and_whitespace(self) -> None:
        async with duo("cheer-length") as d:
            challenge_id = await d.challenge()
            wrong = [await cheer(d.host, challenge_id, text) for text in ("", "  \n ", "가" * 51)]
            sent = await cheer(d.host, challenge_id, "  " + "가" * 24 + "\r\n" + "나" * 25 + " ")

        assert [response.status_code for response in wrong] == [422, 422, 422]
        assert (sent.status_code, sent.json()["sent_cheer"]) == (201, "가" * 24 + " " + "나" * 25)

    async def test_crisis_expression_is_not_saved_or_sent(self) -> None:
        """이미 응원을 보낸 날에도 429보다 상담 안내가 먼저."""
        send = AsyncMock(return_value=1)
        async with duo("cheer-crisis") as d:
            challenge_id = await d.challenge()
            await cheer(d.host, challenge_id)
            with patch(SEND_PUSH, send), self.assertNoLogs("app.services.pair_today", level="WARNING"):
                response = await cheer(d.host, challenge_id, "요즘 죽고\n싶어")

        assert response.status_code == 422
        assert response.json()["code"] == "CRISIS_CHEER"
        assert response.json()["crisis_notice"]["phone"] == "109"
        assert await Cheer.all().count() == 1
        send.assert_not_awaited()

    async def test_not_joined_is_404(self) -> None:
        async with duo("cheer-404") as d, new_client() as stranger:
            await login(stranger, "cheer-stranger@example.com")
            challenge_id = await d.challenge()
            invited_id = await d.challenge(joined=False, by_partner=True)
            responses = [
                await cheer(stranger, challenge_id),
                await stranger.get(f"{URL}/{challenge_id}/cheers"),
                await cheer(d.host, invited_id),  # 내가 수락 전
                await d.host.get(f"{URL}/{invited_id}/cheers"),
                await cheer(d.host, 999999),
            ]

        assert {response.status_code for response in responses} == {404}
        assert {response.json()["detail"] for response in responses} == {"챌린지를 찾을 수 없어요."}

    async def test_partner_not_joined_or_not_running_is_409(self) -> None:
        async with duo("cheer-409") as d:
            waiting = await d.challenge(joined=False)
            left = await d.challenge()
            await ChallengeParticipant.filter(challenge_id=left, user_id=d.partner.id).update(
                status=ParticipantStatus.LEFT
            )
            ended = await d.challenge()
            await Challenge.filter(id=ended).update(status=ChallengeStatus.ENDED)
            solo = (await d.host.post(URL, json=body("SOLO", []))).json()["id"]
            ids = (waiting, left, ended, solo)
            posted = [(await cheer(d.host, challenge_id)).status_code for challenge_id in ids]
            options = [
                (await d.host.get(f"{URL}/{challenge_id}/cheers")).json()["cheer_options"] for challenge_id in ids
            ]
            pair_ended = await d.challenge()
            await Pair.filter(id=d.pair.id).update(status=PairStatus.ENDED, pair_key=None)
            after_pair_end = await cheer(d.host, pair_ended)

        assert posted == [409, 409, 409, 409]
        assert options == [[], [], [], []]
        assert after_pair_end.status_code == 409
        assert await Cheer.all().count() == 0


class TestCheerPush(TestCase):
    async def test_preset_is_in_push_but_own_words_are_not(self) -> None:
        send = AsyncMock(return_value=1)
        async with duo("cheer-push") as d:
            challenge_id = await d.challenge()
            with patch(SEND_PUSH, send), self.assertNoLogs(level="WARNING"):
                await cheer(d.host, challenge_id)
                await cheer(d.host, challenge_id)  # 429면 안 보냄
                await cheer(d.guest, challenge_id, "비밀 이야기")

        url = f"/challenges/{challenge_id}#cheer"
        assert [call.args for call in send.await_args_list] == [
            (d.partner.id, "지연님이 응원을 보냈어요", PRESET, url),
            (d.me.id, "민수님이 응원을 보냈어요", "눌러서 확인해 보세요.", url),
        ]

    async def test_partner_alert_off_saves_without_push(self) -> None:
        send = AsyncMock(return_value=1)
        async with duo("cheer-off") as d:
            challenge_id = await d.challenge()
            await NotificationSetting.create(
                user=d.partner, noti_type=NotificationType.PARTNER_ACTIVITY, is_enabled=False
            )
            with patch(SEND_PUSH, send):
                response = await cheer(d.host, challenge_id)

        assert response.status_code == 201
        assert await Cheer.all().count() == 1
        send.assert_not_awaited()


class TestCheerRace(TruncationTestCase):
    async def test_double_tap_saves_one(self) -> None:
        me = await make_user("cheer-race-me@example.com")
        partner = await make_user("cheer-race-partner@example.com")
        pair = await make_pair(me, partner)
        now = datetime.now(KST)
        challenge = await Challenge.create(
            created_by=me, pair=pair, title="걷기", times_per_week=3, starts_on=now.date()
        )
        for user in (me, partner):
            await ChallengeParticipant.create(
                challenge=challenge, user=user, status=ParticipantStatus.JOINED, joined_at=now
            )
        gate = Gate()
        with patch.object(CheerRepository, "create", gate.hold(CheerRepository.create)):
            results = await race(
                PairTodayService().cheer(me, challenge.id, PRESET),
                gate,
                lambda: PairTodayService().cheer(me, challenge.id, PRESET),
                "challenges",
            )

        assert results == [200, 429]
        assert await Cheer.all().count() == 1

    async def test_db_rejects_second_cheer_of_the_day(self) -> None:
        me = await make_user("cheer-unique-me@example.com")
        partner = await make_user("cheer-unique-partner@example.com")
        today = datetime.now(KST).date()
        challenge = await Challenge.create(created_by=me, title="걷기", times_per_week=3, starts_on=today)
        row: dict[str, Any] = {
            "from_user": me,
            "to_user": partner,
            "challenge": challenge,
            "message": PRESET,
            "sent_on": today,
        }
        await Cheer.create(**row)
        with self.assertRaises(IntegrityError):
            await Cheer.create(**row)
