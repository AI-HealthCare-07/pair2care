"""물 마시기 제목에 쓴 잔 수는 쓴 사람에게만 보임 (api.md 8-9, 12/24). 모든 데이터는 가상 값."""

from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, patch

from httpx import AsyncClient
from tortoise.contrib.test import TestCase
from tortoise.transactions import in_transaction

from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenge_templates import ChallengeCategory, ChallengeTemplate
from app.models.challenges import Challenge
from app.models.drop_transactions import DropSource, DropTransaction
from app.models.users import User
from app.services.account_deletion import leave_group_challenges
from app.services.challenge_notifications import notify_after_check
from app.services.challenges import KST, ChallengeService
from app.services.pairs import PairService
from app.tests.challenge_apis.test_challenge_invite_api import URL, body, login, make_pair, make_user, new_client

MINE = "물 10잔 마시기"
PARTNERS = "물 마시기"


async def make_template(category: ChallengeCategory = ChallengeCategory.WATER) -> ChallengeTemplate:
    return await ChallengeTemplate.create(category=category, title="기본 습관", default_times_per_week=5)


async def create_pair(host: AsyncClient, partner_id: int, template: ChallengeTemplate, title: str) -> int:
    created = await host.post(
        URL, json=body("PAIR", [partner_id], challenge_template_id=template.id) | {"title": title}
    )
    assert created.status_code == 201, created.json()
    assert created.json()["title"] == title  # 만든 사람에게는 쓴 그대로
    return int(created.json()["id"])


async def make_group(members: list[User]) -> Challenge:
    """첫 사람이 호스트인 그룹 물 챌린지. 모두 참여 중이고 적은 순서대로 1분씩 늦게 들어옴."""
    base = datetime.now(KST) - timedelta(hours=1)
    challenge = await Challenge.create(
        created_by=members[0],
        challenge_template=await make_template(),
        title=MINE,
        times_per_week=3,
        starts_on=base.date(),
    )
    for minutes, user in enumerate(members):
        await ChallengeParticipant.create(
            challenge=challenge,
            user=user,
            status=ParticipantStatus.JOINED,
            joined_at=base + timedelta(minutes=minutes),
        )
    return challenge


async def titles_of(client: AsyncClient, challenge_id: int) -> set[str]:
    """상세, 목록, 홈 짝꿍 카드에 보이는 제목."""
    detail = (await client.get(f"{URL}/{challenge_id}")).json()["title"]
    listed = (await client.get(URL)).json()["items"][0]["title"]
    home = (await client.get("/api/v1/pairs/today")).json()["challenge"]["title"]
    return {detail, listed, home}


class TestWaterTitle(TestCase):
    async def test_partner_never_sees_my_cups(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "water-host@example.com")
            partner = await login(guest, "water-guest@example.com")
            await make_pair(me, partner)
            challenge_id = await create_pair(host, partner.id, await make_template(), MINE)

            invited = await titles_of(guest, challenge_id)
            joined = await guest.post(f"{URL}/{challenge_id}/join")
            await DropTransaction.create(
                user=partner,
                source=DropSource.CHALLENGE,
                amount=1,
                idempotency_key="challenge:water",
                challenge_id=challenge_id,
                reward_date=date(2026, 12, 21),
            )
            drops = (await guest.get("/api/v1/drops")).json()["history"]

            assert invited == {PARTNERS}
            assert joined.json()["title"] == PARTNERS
            assert await titles_of(guest, challenge_id) == {PARTNERS}
            assert [h["challenge_title"] for h in drops if h["challenge_id"] == challenge_id] == [PARTNERS]
            assert await titles_of(host, challenge_id) == {MINE}
        assert (await Challenge.get(id=challenge_id)).title == MINE

    async def test_week_goal_push_uses_title_of_receiver(self) -> None:
        async with new_client() as host:
            me = await login(host, "water-push@example.com")
            partner = await make_user("water-push-partner@example.com")
            await make_pair(me, partner)
            challenge_id = await create_pair(host, partner.id, await make_template(), MINE)

        today = datetime.now(KST).date()
        send = AsyncMock(return_value=1)
        with patch("app.services.challenge_notifications.send_push", send):
            for user in (partner, me):
                await notify_after_check(user.id, "가짜", challenge_id, today, {"checked": 3, "target": 3}, True)

        sent = {(call.args[0], call.args[2]) for call in send.await_args_list if call.args[2] in (MINE, PARTNERS)}
        assert sent == {(partner.id, PARTNERS), (me.id, MINE)}

    async def test_other_habits_keep_numbers(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "alcohol-host@example.com")
            partner = await login(guest, "alcohol-guest@example.com")
            await make_pair(me, partner)
            template = await make_template(ChallengeCategory.LESS_ALCOHOL)
            challenge_id = await create_pair(host, partner.id, template, "소주 1잔 이하")

            assert await titles_of(guest, challenge_id) == {"소주 1잔 이하"}

    async def test_partner_who_continues_solo_does_not_get_my_cups(self) -> None:
        """혼자 계속을 고르면 짝꿍이 새 호스트가 됨. 그때도 앞 호스트가 쓴 잔 수가 드러나지 않음."""
        async with new_client() as host, new_client() as guest:
            me = await login(host, "water-solo-host@example.com")
            partner = await login(guest, "water-solo-guest@example.com")
            pair = await make_pair(me, partner)
            challenge_id = await create_pair(host, partner.id, await make_template(), MINE)
            await guest.post(f"{URL}/{challenge_id}/join")
            await host.post(f"/api/v1/pairs/{pair.id}/end", json={"expected_status": "ACCEPTED"})

            continued = await guest.post(f"{URL}/{challenge_id}/continue-solo")

        assert continued.status_code == 200
        assert (continued.json()["is_owner"], continued.json()["title"]) == (True, PARTNERS)

    async def test_host_who_continues_solo_keeps_own_title(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "water-keep-host@example.com")
            partner = await login(guest, "water-keep-guest@example.com")
            pair = await make_pair(me, partner)
            challenge_id = await create_pair(host, partner.id, await make_template(), MINE)
            await guest.post(f"{URL}/{challenge_id}/join")
            await guest.post(f"/api/v1/pairs/{pair.id}/end", json={"expected_status": "ACCEPTED"})

            continued = await host.post(f"{URL}/{challenge_id}/continue-solo")

        assert continued.json()["title"] == MINE

    async def test_group_heir_does_not_get_cups_of_deleted_host(self) -> None:
        host = await make_user("water-group-host@example.com")
        heir = await make_user("water-group-heir@example.com")
        challenge = await make_group([host, heir])

        async with in_transaction() as conn:
            await leave_group_challenges(host.id, datetime.now(KST), conn)

        await challenge.refresh_from_db()
        assert (challenge.created_by_id, challenge.title) == (heir.id, PARTNERS)

    async def test_group_heir_does_not_get_cups_when_host_leaves(self) -> None:
        """나가기(8-8) : 새 호스트를 골라도, 안 골라 먼저 들어온 사람이 받아도 같음 (#650 리뷰)."""
        for index, is_chosen in enumerate((True, False)):
            host = await make_user(f"water-leave-host-{index}@example.com")
            heir = await make_user(f"water-leave-heir-{index}@example.com")
            other = await make_user(f"water-leave-other-{index}@example.com")
            challenge = await make_group([host, heir, other])

            await ChallengeService().leave(host, challenge.id, heir.id if is_chosen else None)

            await challenge.refresh_from_db()
            assert (challenge.created_by_id, challenge.title) == (heir.id, PARTNERS)

    async def test_group_heir_does_not_get_cups_when_host_ends_pair(self) -> None:
        """짝꿍 끊기(8-6)로 호스트가 그룹에서 빠질 때."""
        host = await make_user("water-end-host@example.com")
        heir = await make_user("water-end-heir@example.com")
        other = await make_user("water-end-other@example.com")
        pair = await make_pair(host, heir)
        challenge = await make_group([host, heir, other])

        await PairService().end_pair(host, pair.id, "ACCEPTED")

        await challenge.refresh_from_db()
        assert (challenge.created_by_id, challenge.title) == (heir.id, PARTNERS)
