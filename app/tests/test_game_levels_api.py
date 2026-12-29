"""미니게임 레벨 GET /games/levels, PUT /games/{game}/level (api.md 8-17)."""

import pytest
from fastapi import HTTPException
from tortoise.contrib.test import TestCase

from app.models.game_levels import GameLevel, MiniGame
from app.models.users import User
from app.services.account_deletion import ERASED_MODELS
from app.services.game_levels import GameLevelService
from app.tests.challenge_apis.test_challenge_invite_api import login, new_client

LEVELS = "/api/v1/games/levels"


class TestGameLevels(TestCase):
    async def test_same_account_sees_levels_on_another_device(self) -> None:
        async with new_client() as phone, new_client() as laptop, new_client() as other:
            await login(phone, "level-me@example.com")
            await login(other, "level-other@example.com")
            assert (await phone.get(LEVELS)).json() == {"levels": {}}

            assert (await phone.put("/api/v1/games/sudoku/level", json={"level": 3})).status_code == 204
            assert (await phone.put("/api/v1/games/cats/level", json={"level": 2})).status_code == 204
            laptop.headers.update(phone.headers)
            laptop.cookies.update(phone.cookies)
            assert (await laptop.get(LEVELS)).json() == {"levels": {"sudoku": 3, "cats": 2}}
            assert (await other.get(LEVELS)).json() == {"levels": {}}

    async def test_level_never_goes_down(self) -> None:
        async with new_client() as client:
            user = await login(client, "level-keep@example.com")
            for sent, kept in ((3, 3), (1, 3), (4, 4)):
                assert (await client.put("/api/v1/games/memory/level", json={"level": sent})).status_code == 204
                assert (await client.get(LEVELS)).json() == {"levels": {"memory": kept}}
            assert await GameLevel.filter(user_id=user.id).count() == 1

    async def test_rejects_unknown_values_and_guests(self) -> None:
        async with new_client() as client:
            assert (await client.get(LEVELS)).status_code == 401
            assert (await client.put("/api/v1/games/cats/level", json={"level": 2})).status_code == 401
            await login(client, "level-range@example.com")
            for game, level in (("cats", 0), ("cats", 6), ("chess", 2)):
                assert (await client.put(f"/api/v1/games/{game}/level", json={"level": level})).status_code == 422

    async def test_erased_with_account(self) -> None:
        assert GameLevel in ERASED_MODELS

    async def test_save_after_deletion_leaves_nothing(self) -> None:
        """인증을 통과한 뒤 계정 삭제가 먼저 끝난 경우."""
        async with new_client() as client:
            user = await login(client, "level-erased@example.com")
        await User.filter(id=user.id).update(is_active=False)
        with pytest.raises(HTTPException) as caught:
            await GameLevelService().save(user, MiniGame.CATS, 2)
        assert caught.value.status_code == 401
        assert not await GameLevel.filter(user_id=user.id).exists()
