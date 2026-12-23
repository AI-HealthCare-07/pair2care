"""정원 PUT /garden/me, GET /garden/partners (api.md 8-14), 비밀 열매 (8-15)."""

from datetime import datetime
from typing import Any

import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from tortoise.contrib.test import TestCase
from tortoise.transactions import in_transaction

from app.dtos.gardens import GardenSaveRequest
from app.models.gardens import Garden, GardenFruit
from app.models.pairs import Pair, PairStatus
from app.models.users import User
from app.services.account_deletion import ERASED_MODELS, erase_rows
from app.services.gardens import GardenService
from app.services.health_log_rules import KST
from app.tests.challenge_apis.test_challenge_invite_api import login, make_pair, new_client

MINE = "/api/v1/garden/me"
PARTNERS = "/api/v1/garden/partners"
NEW_FRUIT = {
    "mode": "GIFT",
    "is_mode_locked": False,
    "my_choice": None,
    "is_my_fruit_open": False,
    "partner_choice": None,
    "is_partner_fruit_open": False,
}


def fruit_url(user: User) -> str:
    return f"{PARTNERS}/{user.id}/fruit"


async def seen_fruit(client: AsyncClient) -> dict[str, Any]:
    return (await client.get(PARTNERS)).json()["items"][0]["fruit"]


class TestGardens(TestCase):
    async def test_partner_sees_only_tree_and_pet(self) -> None:
        async with new_client() as host, new_client() as guest, new_client() as stranger:
            me = await login(host, "garden-me@example.com")
            partner = await login(guest, "garden-partner@example.com")
            await login(stranger, "garden-stranger@example.com")
            await User.filter(id=partner.id).update(nickname="민수")
            pair = await make_pair(me, partner)

            empty = {
                "items": [{"user_id": partner.id, "nickname": "민수", "stage": None, "pet": None, "fruit": NEW_FRUIT}]
            }
            assert (await host.get(PARTNERS)).json() == empty

            assert (await guest.put(MINE, json={"stage": 2, "pet": 9})).status_code == 204
            assert (await guest.put(MINE, json={"stage": 3, "pet": None})).status_code == 204
            assert await Garden.filter(user_id=partner.id).count() == 1
            seen = {"items": [{"user_id": partner.id, "nickname": "민수", "stage": 3, "pet": None, "fruit": NEW_FRUIT}]}
            assert (await host.get(PARTNERS)).json() == seen
            assert (await stranger.get(PARTNERS)).json() == {"items": []}

            await Pair.filter(id=pair.id).update(status=PairStatus.ENDED)
            assert (await host.get(PARTNERS)).json() == {"items": []}

    async def test_rejects_unknown_values_and_guests(self) -> None:
        async with new_client() as client:
            assert (await client.put(MINE, json={"stage": 1, "pet": None})).status_code == 401
            assert (await client.get(PARTNERS)).status_code == 401
            await login(client, "garden-range@example.com")
            for body in ({"stage": 5, "pet": None}, {"stage": -1, "pet": None}, {"stage": 1, "pet": 10}, {"stage": 1}):
                assert (await client.put(MINE, json=body)).status_code == 422

    async def test_erased_with_account(self) -> None:
        assert Garden in ERASED_MODELS

    async def test_save_after_deletion_leaves_nothing(self) -> None:
        """인증을 통과한 뒤 계정 삭제가 먼저 끝난 경우."""
        async with new_client() as client:
            user = await login(client, "garden-erased@example.com")
        await User.filter(id=user.id).update(is_active=False)
        with pytest.raises(HTTPException) as caught:
            await GardenService().save(user, GardenSaveRequest(stage=1, pet=None))
        assert caught.value.status_code == 401
        assert not await Garden.filter(user_id=user.id).exists()

    async def test_gift_opens_when_receivers_tree_is_full(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "fruit-gift-me@example.com")
            partner = await login(guest, "fruit-gift-partner@example.com")
            await make_pair(me, partner)
            assert (await host.put(fruit_url(partner), json={"mode": "GIFT", "choice": 2})).status_code == 200
            await host.put(MINE, json={"stage": 4, "pet": None})

            hidden = await seen_fruit(guest)  # 숨긴 사람 나무만 다 자람
            assert (hidden["partner_choice"], hidden["is_partner_fruit_open"]) == (None, False)
            await guest.put(MINE, json={"stage": 3, "pet": None})
            assert (await seen_fruit(guest))["partner_choice"] is None

            await guest.put(MINE, json={"stage": 4, "pet": None})
            opened = await seen_fruit(guest)
            assert (opened["partner_choice"], opened["is_partner_fruit_open"], opened["is_mode_locked"]) == (
                2,
                True,
                True,
            )
            changed = await host.put(fruit_url(partner), json={"mode": "GIFT", "choice": 0})
            assert changed.status_code == 409
            assert (await guest.put(fruit_url(me), json={"mode": "PENALTY"})).status_code == 409
            # 아직 안 고른 쪽은 열린 뒤에도 한 번 고를 수 있음
            assert (await guest.put(fruit_url(me), json={"mode": "GIFT", "choice": 1})).status_code == 200
            assert (await seen_fruit(host))["partner_choice"] == 1

    async def test_penalty_opens_when_hiders_tree_is_full(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "fruit-penalty-me@example.com")
            partner = await login(guest, "fruit-penalty-partner@example.com")
            await make_pair(me, partner)
            await host.put(fruit_url(partner), json={"mode": "PENALTY", "choice": 1})
            assert (await seen_fruit(guest))["mode"] == "PENALTY"
            await guest.put(MINE, json={"stage": 4, "pet": None})  # 벌칙을 할 사람 나무로는 안 열림
            assert (await seen_fruit(guest))["partner_choice"] is None
            await host.put(MINE, json={"stage": 4, "pet": None})
            assert (await seen_fruit(guest))["partner_choice"] == 1

    async def test_mode_is_shared_and_keeps_each_choice(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "fruit-mode-me@example.com")
            partner = await login(guest, "fruit-mode-partner@example.com")
            await make_pair(me, partner)
            await host.put(fruit_url(partner), json={"mode": "GIFT", "choice": 2})
            await guest.put(fruit_url(me), json={"mode": "PENALTY", "choice": 1})
            mine = await seen_fruit(host)
            assert (mine["mode"], mine["my_choice"]) == ("PENALTY", None)
            back = (await guest.put(fruit_url(me), json={"mode": "GIFT"})).json()
            assert (back["mode"], back["my_choice"]) == ("GIFT", None)
            assert (await seen_fruit(host))["my_choice"] == 2
            assert await GardenFruit.all().count() == 1

    async def test_fruit_needs_current_partner_and_known_choice(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "fruit-stranger-me@example.com")
            partner = await login(guest, "fruit-stranger-partner@example.com")
            body = {"mode": "GIFT", "choice": 0}
            assert (await host.put(fruit_url(partner), json=body)).status_code == 404
            assert (await host.put(fruit_url(me), json=body)).status_code == 404
            pair = await make_pair(me, partner)
            for wrong in ({"mode": "GIFT", "choice": 3}, {"mode": "gift", "choice": 0}, {"choice": 0}):
                assert (await host.put(fruit_url(partner), json=wrong)).status_code == 422
            await Pair.filter(id=pair.id).update(status=PairStatus.ENDED)
            assert (await host.put(fruit_url(partner), json=body)).status_code == 404

    async def test_fruit_erased_with_account(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "fruit-erase-me@example.com")
            partner = await login(guest, "fruit-erase-partner@example.com")
            await make_pair(me, partner)
            await host.put(fruit_url(partner), json={"mode": "GIFT", "choice": 0})
        async with in_transaction() as conn:
            await erase_rows(partner.id, datetime.now(KST), conn)
        assert not await GardenFruit.all().exists()

    async def test_opened_fruit_stays_open_after_smaller_tree_is_saved(self) -> None:
        """새 기기에서 다시 키우기 시작해 낮은 단계가 저장된 경우."""
        async with new_client() as host, new_client() as guest:
            me = await login(host, "fruit-again-me@example.com")
            partner = await login(guest, "fruit-again-partner@example.com")
            await make_pair(me, partner)
            await host.put(fruit_url(partner), json={"mode": "GIFT", "choice": 2})
            await guest.put(MINE, json={"stage": 4, "pet": None})
            await guest.put(MINE, json={"stage": 0, "pet": None})
            assert (await host.get(PARTNERS)).json()["items"][0]["stage"] == 0
            assert (await seen_fruit(guest))["partner_choice"] == 2
            for body in ({"mode": "GIFT", "choice": 0}, {"mode": "PENALTY"}):
                assert (await host.put(fruit_url(partner), json=body)).status_code == 409
