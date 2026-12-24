"""짝꿍 정원 GET /garden/partners (api.md 8-14), 비밀 열매 (8-15). 물 주기와 펫은 drop_apis/test_drop_spending.py."""

from datetime import datetime
from typing import Any

from httpx import AsyncClient
from tortoise.contrib.test import TestCase
from tortoise.transactions import in_transaction

from app.models.gardens import Garden, GardenFruit
from app.models.pairs import Pair, PairStatus
from app.models.users import User
from app.services.account_deletion import ERASED_MODELS, erase_rows
from app.services.gardens import STAGE_WATERS
from app.services.health_log_rules import KST
from app.tests.challenge_apis.test_challenge_invite_api import login, make_pair, new_client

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


async def grow(user: User, stage: int, pet: int | None = None) -> None:
    """그 단계까지 물을 준 정원."""
    pets = None if pet is None else [pet]
    values = {"water": STAGE_WATERS[stage], "stage": stage, "pets": pets, "pet": pet, "has_grown": stage == 4}
    await Garden.update_or_create(defaults=values, user_id=user.id)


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
                "user_id": partner.id,
                "nickname": "민수",
                "stage": None,
                "pet": None,
                "pet_name": None,
                "fruit": NEW_FRUIT,
            }
            assert (await host.get(PARTNERS)).json() == {"items": [empty]}

            await grow(partner, 3, pet=9)
            assert (await host.get(PARTNERS)).json() == {"items": [empty | {"stage": 3, "pet": 9}]}
            assert (await stranger.get(PARTNERS)).json() == {"items": []}

            await Pair.filter(id=pair.id).update(status=PairStatus.ENDED)
            assert (await host.get(PARTNERS)).json() == {"items": []}

    async def test_pet_name_is_mine_to_change_and_partner_sees_only_the_placed_one(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "pet-name-me@example.com")
            partner = await login(guest, "pet-name-partner@example.com")
            await make_pair(me, partner)
            await grow(me, 1, pet=0)
            await Garden.filter(user_id=me.id).update(pets=[0, 3])

            async def name(pet: int, text: str) -> Any:
                return await host.put(f"/api/v1/garden/pets/{pet}/name", json={"name": text})

            async def seen_by_partner() -> str | None:
                return (await guest.get(PARTNERS)).json()["items"][0]["pet_name"]

            await name(3, "하늘이")
            assert await seen_by_partner() is None  # 둔 펫(0)은 아직 이름이 없고, 안 둔 펫 이름은 안 보임
            assert (await name(0, "  초코  ")).json()["pet_names"] == {"0": "초코", "3": "하늘이"}
            assert await seen_by_partner() == "초코"
            assert (await host.get("/api/v1/garden/me")).json()["pet_names"] == {"0": "초코", "3": "하늘이"}

            assert (await name(0, " ")).json()["pet_names"] == {"3": "하늘이"}  # 비우면 원래 이름으로
            assert (await name(0, "가" * 10)).status_code == 200
            assert (await name(0, "가" * 11)).status_code == 422
            await name(0, "초코")
            crisis = await name(0, "죽고 싶어")  # 저장하지 않고 109 안내 (REQ-NFR-015, #655 성은 리뷰)
            assert (crisis.status_code, crisis.json()["code"]) == (422, "CRISIS_PET_NAME")
            assert crisis.json()["crisis_notice"]["phone"] == "109"
            assert await seen_by_partner() == "초코"
            not_owned = await name(1, "나비")
            assert (not_owned.status_code, not_owned.json()["detail"]) == (409, "아직 사지 않은 펫이에요.")

    async def test_rejects_guests(self) -> None:
        async with new_client() as client:
            assert (await client.get(PARTNERS)).status_code == 401

    async def test_erased_with_account(self) -> None:
        assert Garden in ERASED_MODELS

    async def test_gift_opens_when_receivers_tree_is_full(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "fruit-gift-me@example.com")
            partner = await login(guest, "fruit-gift-partner@example.com")
            await make_pair(me, partner)
            assert (await host.put(fruit_url(partner), json={"mode": "GIFT", "choice": 2})).status_code == 200
            await grow(me, 4)

            hidden = await seen_fruit(guest)  # 숨긴 사람 나무만 다 자람
            assert (hidden["partner_choice"], hidden["is_partner_fruit_open"]) == (None, False)
            await grow(partner, 3)
            assert (await seen_fruit(guest))["partner_choice"] is None

            await grow(partner, 4)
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
            await grow(partner, 4)  # 벌칙을 할 사람 나무로는 안 열림
            assert (await seen_fruit(guest))["partner_choice"] is None
            await grow(me, 4)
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

    async def test_opened_fruit_cannot_be_changed(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "fruit-again-me@example.com")
            partner = await login(guest, "fruit-again-partner@example.com")
            await make_pair(me, partner)
            await host.put(fruit_url(partner), json={"mode": "GIFT", "choice": 2})
            await grow(partner, 4)
            assert (await seen_fruit(guest))["partner_choice"] == 2
            for body in ({"mode": "GIFT", "choice": 0}, {"mode": "PENALTY"}):
                assert (await host.put(fruit_url(partner), json=body)).status_code == 409
