"""미니게임에서 열린 레벨 모델 (docs/erd.dbml, api.md 8-16)."""

from enum import StrEnum

from tortoise import fields, models


class MiniGame(StrEnum):
    """화면 GamesPage의 games id와 같음."""

    CATS = "cats"
    MEMORY = "memory"
    DIFFERENCES = "differences"
    SUDOKU = "sudoku"


class GameLevel(models.Model):
    id = fields.BigIntField(primary_key=True)
    user = fields.ForeignKeyField("models.User", related_name="game_levels", on_delete=fields.CASCADE)
    game = fields.CharEnumField(MiniGame, max_length=20)
    level = fields.SmallIntField()  # 열린 가장 높은 레벨 1~5. 낮은 레벨을 다시 해도 내려가지 않음
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    user_id: int  # 외래키 id 칸 (타입 검사용 선언만)

    class Meta:
        table = "game_levels"
        unique_together = (("user_id", "game"),)
