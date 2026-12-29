"""정원과 미니게임에서 물방울 쓰기 (api.md 8-14, 8-18, 8-16 "쓰기 API가 지킬 것"). 모든 데이터는 가상 값."""

import asyncio
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi import HTTPException
from httpx import AsyncClient, Response
from tortoise.contrib.test import TestCase, TruncationTestCase
from tortoise.exceptions import OperationalError

from app.dtos.game_drops import GameDropRequest, GameDropUse
from app.models.drop_transactions import DropSource, DropTransaction
from app.models.gardens import Garden
from app.models.users import User
from app.repositories.drop_spending_repository import DropSpendingRepository
from app.repositories.drop_transaction_repository import DropTransactionRepository
from app.services.game_drops import GameDropService
from app.services.gardens import PET_COSTS, GardenService
from app.tests.challenge_apis.race_helpers import Gate, outcome, race
from app.tests.challenge_apis.test_challenge_invite_api import login, new_client
from app.tests.drop_settlement.helpers import make_user
from app.tests.drop_settlement.test_settlement_concurrency import erase_holding

GARDEN = "/api/v1/garden/me"
WATER = "/api/v1/garden/water"
GAME = "/api/v1/games/drops"
SIGNUP_DROPS = 10


def pet_url(pet: int) -> str:
    return f"/api/v1/garden/pets/{pet}"


async def send(client: AsyncClient, url: str, request_id: str | None = None, **body: Any) -> Response:
    return await client.post(url, json={"request_id": request_id or str(uuid4()), **body})


async def give(user: User, amount: int) -> None:
    await DropTransaction.create(user=user, source=DropSource.CHALLENGE, amount=amount, idempotency_key=f"t:{uuid4()}")


async def spent_amounts(user: User) -> list[int]:
    return [row.amount for row in await DropTransaction.filter(user_id=user.id, amount__lt=0).order_by("id")]


class TestGardenSpending(TestCase):
    async def test_same_account_sees_same_garden_and_balance_on_two_devices(self) -> None:
        async with new_client() as phone, new_client() as laptop, new_client() as other:
            user = await login(phone, "spend-two@example.com")
            await login(other, "spend-other@example.com")
            laptop.headers.update(phone.headers)
            fresh = {"balance": SIGNUP_DROPS, "water": 0, "stage": 0, "pets": [], "pet": None, "pet_names": {}}
            assert (await phone.get(GARDEN)).json() == fresh
            assert not await Garden.filter(user_id=user.id).exists()  # 보기만 하면 만들지 않음

            for _ in range(4):
                watered = await send(phone, WATER)
            assert watered.json() == {**fresh, "balance": 6, "water": 4, "stage": 1}
            assert (await send(laptop, pet_url(5))).json()["pets"] == [5]
            assert (await laptop.put(GARDEN, json={"pet": 5})).status_code == 200

            seen = {"balance": 1, "water": 4, "stage": 1, "pets": [5], "pet": 5, "pet_names": {}}
            assert (await phone.get(GARDEN)).json() == (await laptop.get(GARDEN)).json() == seen
            assert (await phone.get("/api/v1/drops")).json()["balance"] == 1
            assert (await other.get(GARDEN)).json() == fresh
            sources = await DropTransaction.filter(user_id=user.id, amount__lt=0).values_list("source", flat=True)
            assert set(sources) == {DropSource.GARDEN}

    async def test_tree_grows_to_full_and_then_stops_taking_drops(self) -> None:
        async with new_client() as client:
            user = await login(client, "spend-full@example.com")
            await give(user, 15)
            stages = [(await send(client, WATER)).json()["stage"] for _ in range(20)]
            assert stages == [0] * 3 + [1] * 4 + [2] * 6 + [3] * 6 + [4]
            assert (await Garden.get(user_id=user.id)).has_grown
            refused = await send(client, WATER)
            assert (refused.status_code, refused.json()["detail"]) == (409, "나무가 이미 다 자랐어요.")
            assert (await client.get(GARDEN)).json()["balance"] == 5

    async def test_pet_prices_and_ownership(self) -> None:
        async with new_client() as client:
            user = await login(client, "spend-pet@example.com")
            not_owned = await client.put(GARDEN, json={"pet": 0})
            assert (not_owned.status_code, not_owned.json()["detail"]) == (409, "아직 사지 않은 펫이에요.")
            await give(user, sum(PET_COSTS))
            for pet in range(len(PET_COSTS)):
                assert (await send(client, pet_url(pet))).status_code == 200
            assert await spent_amounts(user) == [-cost for cost in PET_COSTS]
            again = await send(client, pet_url(0))
            assert (again.status_code, again.json()["detail"]) == (409, "이미 산 펫이에요.")
            assert (await client.put(GARDEN, json={"pet": 9})).json()["pet"] == 9
            assert (await client.put(GARDEN, json={"pet": None})).json()["pet"] is None

    async def test_retry_after_lost_response_does_not_spend_twice(self) -> None:
        """잔액을 다 쓴 요청의 응답이 사라져 다시 보내도 "모자람"이 아니라 처리한 결과가 옴."""
        async with new_client() as client:
            user = await login(client, "spend-retry@example.com")
            await give(user, PET_COSTS[1] - SIGNUP_DROPS)
            request_id = str(uuid4())
            first = await send(client, pet_url(1), request_id)
            assert first.json()["balance"] == 0
            assert (await send(client, pet_url(1), request_id)).json() == first.json()
            assert await spent_amounts(user) == [-PET_COSTS[1]]
            for url in (WATER, pet_url(2)):  # 개수가 다르거나, 개수는 같고 펫이 다름
                reused = await send(client, url, request_id)
                assert (reused.status_code, reused.json()["detail"]) == (
                    409,
                    "다른 요청에 쓴 번호예요. 다시 눌러 주세요.",
                )

    async def test_same_id_for_another_use_is_refused(self) -> None:
        """물 주기와 하트는 모두 1개라 개수로는 구분이 안 됨 (#634 지희 리뷰). 값이 다른 펫도 같이 봄."""
        uses: list[tuple[str, dict[str, str], int]] = [
            (WATER, {}, 1),
            (pet_url(5), {}, PET_COSTS[5]),
            (GAME, {"use": "HEART"}, 1),
        ]
        for number, (first_url, first_body, cost) in enumerate(uses):
            async with new_client() as client:
                user = await login(client, f"spend-same-cost-{number}@example.com")
                request_id = str(uuid4())
                assert (await send(client, first_url, request_id, **first_body)).status_code == 200
                garden = (await client.get(GARDEN)).json()
                for url, body, _ in uses:
                    expected = 200 if url == first_url else 409
                    assert (await send(client, url, request_id, **body)).status_code == expected, (first_url, url)
                assert (await client.get(GARDEN)).json() == garden
                assert await spent_amounts(user) == [-cost]

    async def test_not_enough_drops(self) -> None:
        async with new_client() as client:
            user = await login(client, "spend-poor@example.com")
            await give(user, -SIGNUP_DROPS)
            for url, body in ((WATER, {}), (pet_url(5), {}), (GAME, {"use": "HEART"})):
                poor = await send(client, url, **body)
                assert (poor.status_code, poor.json()["detail"]) == (409, "물방울이 모자라요.")
            assert not await Garden.filter(user_id=user.id).exists()
            assert (await client.get(GARDEN)).json()["balance"] == 0

    async def test_rejects_unknown_values_and_guests(self) -> None:
        async with new_client() as client:
            assert (await client.get(GARDEN)).status_code == 401
            assert (await client.put(GARDEN, json={"pet": None})).status_code == 401
            for url in (WATER, pet_url(0), GAME):
                assert (await send(client, url, use="HEART")).status_code == 401
            await login(client, "spend-range@example.com")
            assert (await send(client, WATER, "again")).status_code == 422
            assert (await send(client, pet_url(10))).status_code == 422
            assert (await send(client, GAME, use="COIN")).status_code == 422
            assert (await client.put(GARDEN, json={"pet": 10})).status_code == 422
            assert (await client.put(GARDEN, json={})).status_code == 422

    async def test_erased_account_cannot_spend(self) -> None:
        """인증을 통과한 뒤 계정 삭제가 먼저 끝난 경우."""
        async with new_client() as client:
            user = await login(client, "spend-erased@example.com")
        await User.filter(id=user.id).update(is_active=False)
        for work in (
            GardenService().water(user, uuid4()),
            GardenService().buy_pet(user, 0, uuid4()),
            GardenService().place_pet(user, None),
            GameDropService().spend(user, GameDropRequest(use=GameDropUse.SKIP, request_id=uuid4())),
        ):
            with pytest.raises(HTTPException) as caught:
                await work
            assert caught.value.status_code == 401
        assert await spent_amounts(user) == []
        assert not await Garden.filter(user_id=user.id).exists()


class TestGameSpending(TestCase):
    async def test_heart_and_skip_costs_and_retry(self) -> None:
        async with new_client() as client:
            user = await login(client, "spend-game@example.com")
            assert (await send(client, GAME, use="HEART")).json() == {"balance": 9}
            request_id = str(uuid4())
            for _ in range(2):
                assert (await send(client, GAME, request_id, use="SKIP")).json() == {"balance": 7}
            assert (await send(client, GAME, request_id, use="HEART")).status_code == 409
            rows = await DropTransaction.filter(user_id=user.id, amount__lt=0).order_by("id")
            assert [(row.source, row.amount) for row in rows] == [(DropSource.GAME, -1), (DropSource.GAME, -2)]


class TestConcurrentSpending(TruncationTestCase):
    """실제 트랜잭션끼리 겹치게 함 (TestCase는 한 연결이라 잠금이 안 걸림)."""

    async def test_second_spend_waits_and_sees_what_is_left(self) -> None:
        user = await make_user("race-spend@example.com")
        await give(user, 1)
        gate = Gate()
        add = DropSpendingRepository.add
        with patch.object(DropSpendingRepository, "add", gate.hold(add)):
            results = await race(
                GardenService().water(user, uuid4()), gate, lambda: GardenService().water(user, uuid4()), "users"
            )
        assert results == [200, 409]
        assert await DropTransactionRepository().balance_of(user.id) == 0
        assert (await Garden.get(user_id=user.id)).water == 1

    async def test_same_request_twice_at_once_spends_once(self) -> None:
        user = await make_user("race-same@example.com")
        await give(user, 5)
        request_id = uuid4()
        results = await asyncio.gather(*(outcome(GardenService().water(user, request_id)) for _ in range(5)))
        assert results == [200] * 5
        assert await spent_amounts(user) == [-1]
        assert (await Garden.get(user_id=user.id)).water == 1

    async def test_spend_after_deletion_leaves_nothing(self) -> None:
        user = await make_user("race-erase@example.com")
        await give(user, 5)
        gate = Gate()
        await User.filter(id=user.id).update(is_active=False)  # 삭제 처리는 잠근 채로 비활성으로 바꿈
        assert await race(
            erase_holding(user.id, gate)(), gate, lambda: GardenService().water(user, uuid4()), "users"
        ) == [200, 401]
        assert not await DropTransaction.filter(user_id=user.id).exists()
        assert not await Garden.filter(user_id=user.id).exists()

    async def test_deadlock_is_retried_once_without_double_spending(self) -> None:
        user = await make_user("race-deadlock@example.com")
        await give(user, 5)
        original = DropSpendingRepository.add
        calls = 0

        async def fail_after_first_insert(*args: Any, **kwargs: Any) -> None:
            nonlocal calls
            calls += 1
            await original(*args, **kwargs)
            if calls == 1:
                raise OperationalError("Deadlock found (테스트)")

        with patch.object(DropSpendingRepository, "add", fail_after_first_insert):
            garden = await GardenService().water(user, uuid4())
        assert (calls, garden.balance, garden.water) == (2, 4, 1)
        assert await spent_amounts(user) == [-1]
