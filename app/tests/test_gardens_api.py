"""정원 PUT /garden/me, GET /garden/partners (api.md 8-14)."""

import pytest
from fastapi import HTTPException
from tortoise.contrib.test import TestCase

from app.dtos.gardens import GardenSaveRequest
from app.models.gardens import Garden
from app.models.pairs import Pair, PairStatus
from app.models.users import User
from app.services.account_deletion import ERASED_MODELS
from app.services.gardens import GardenService
from app.tests.challenge_apis.test_challenge_invite_api import login, make_pair, new_client

MINE = "/api/v1/garden/me"
PARTNERS = "/api/v1/garden/partners"


class TestGardens(TestCase):
    async def test_partner_sees_only_tree_and_pet(self) -> None:
        async with new_client() as host, new_client() as guest, new_client() as stranger:
            me = await login(host, "garden-me@example.com")
            partner = await login(guest, "garden-partner@example.com")
            await login(stranger, "garden-stranger@example.com")
            await User.filter(id=partner.id).update(nickname="민수")
            pair = await make_pair(me, partner)

            empty = {"items": [{"user_id": partner.id, "nickname": "민수", "stage": None, "pet": None}]}
            assert (await host.get(PARTNERS)).json() == empty

            assert (await guest.put(MINE, json={"stage": 2, "pet": 9})).status_code == 204
            assert (await guest.put(MINE, json={"stage": 3, "pet": None})).status_code == 204
            assert await Garden.filter(user_id=partner.id).count() == 1
            seen = {"items": [{"user_id": partner.id, "nickname": "민수", "stage": 3, "pet": None}]}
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
