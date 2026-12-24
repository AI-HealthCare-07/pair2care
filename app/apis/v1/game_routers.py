from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.dependencies.security import get_request_user
from app.dtos.game_drops import GameDropRequest, GameDropResponse
from app.dtos.game_levels import GameLevelSaveRequest, GameLevelsResponse
from app.models.game_levels import MiniGame
from app.models.users import User
from app.services.game_drops import GameDropService
from app.services.game_levels import GameLevelService

game_router = APIRouter(prefix="/games", tags=["game"])


@game_router.get("/levels")
async def read_game_levels(
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[GameLevelService, Depends(GameLevelService)],
) -> GameLevelsResponse:
    """8-17 게임마다 열린 가장 높은 레벨."""
    return await service.read(user)


@game_router.put("/{game}/level", status_code=status.HTTP_204_NO_CONTENT)
async def save_game_level(
    game: MiniGame,
    data: GameLevelSaveRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[GameLevelService, Depends(GameLevelService)],
) -> None:
    """8-17 열린 레벨 저장. 저장된 값보다 낮으면 그대로 둠."""
    await service.save(user, game, data.level)


@game_router.post("/drops")
async def spend_game_drops(
    data: GameDropRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[GameDropService, Depends(GameDropService)],
) -> GameDropResponse:
    """8-18 물방울로 하트 채우기, 레벨 건너뛰기."""
    return await service.spend(user, data)
