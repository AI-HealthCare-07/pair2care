from pydantic import BaseModel, Field

from app.models.game_levels import MiniGame


class GameLevelSaveRequest(BaseModel):
    level: int = Field(ge=1, le=5)  # 화면 maxGameLevel을 올리면 같이 올림


class GameLevelsResponse(BaseModel):
    levels: dict[MiniGame, int]  # 저장한 적 없는 게임은 빠짐
