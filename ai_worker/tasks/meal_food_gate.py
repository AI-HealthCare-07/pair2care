"""음식 사진인지 보는 작은 층 (api.md 10-2 is_food_suspect, 12/23 팀 회의).

분류가 이미 뽑은 DINOv3 특징(표준화한 값)에 로지스틱 회귀 하나를 더함 → 모델을 더 불러오지 않음.
  - 계수는 food_gate.json (예측 모델 계수 JSON과 같은 방식). 특징이 백본과 체크포인트의 mu, sd에 묶여 있어서
    둘 중 하나라도 학습 때와 다르면 쓰지 않음
  - 파일이 없거나 틀리면 None → 판별 없이 후보를 그대로 보여 줌 (끄는 방법 = 파일 빼고 배포)
  - torch 없이 돎 → 서버(app) 그룹만 깔린 CI에서도 테스트됨
"""

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from ai_worker.core import default_logger as logger

FOOD_GATE_PATH: Final = Path(__file__).parent / "model_files" / "food_gate.json"


@dataclass(frozen=True)
class FoodGate:
    weight: tuple[float, ...]
    bias: float
    threshold: float  # 음식일 확률이 이 값보다 낮으면 음식 사진이 아닌 것 같다고 봄
    version: str

    def food_probability(self, features: Sequence[float]) -> float:
        """표준화한 특징 → 음식일 확률 (0~1)"""
        logit = self.bias + sum(w * x for w, x in zip(self.weight, features, strict=True))
        # 음수면 exp(-logit)이 넘칠 수 있어 식을 바꿔 계산
        return 1 / (1 + math.exp(-logit)) if logit >= 0 else math.exp(logit) / (1 + math.exp(logit))

    def is_food(self, features: Sequence[float]) -> bool:
        # NaN이면 비교가 늘 거짓 → 음식으로 봐서 후보를 그대로 보여 줌
        return not self.food_probability(features) < self.threshold


def load_food_gate(path: Path, *, backbone_revision: str, checkpoint_sha256: str, n_features: int) -> FoodGate | None:
    """지금 서빙하는 모델에 맞는 파일이면 FoodGate, 없거나 틀리면 None (식단 분류는 계속됨)"""
    try:
        if not path.is_file():  # 폴더 권한이 없으면 여기서도 PermissionError가 남
            logger.info("음식 판별 파일이 없어 판별 없이 분류함")
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        gate = _parse(data, n_features)
        if data["backbone_revision"] != backbone_revision or data["checkpoint_sha256"] != checkpoint_sha256:
            raise ValueError("학습할 때와 다른 분류 모델")
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as error:
        logger.warning("음식 판별 파일을 쓰지 못해 판별 없이 분류함: %s %s", type(error).__name__, error)
        return None
    return gate


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError("숫자가 아닌 값")
    return float(value)


def _parse(data: Any, n_features: int) -> FoodGate:
    if not isinstance(data, dict):
        raise ValueError("JSON 객체가 아님")
    if not isinstance(data["weight"], list) or not isinstance(data["version"], str):
        raise TypeError("계수 목록이나 버전 글자가 아님")
    gate = FoodGate(
        weight=tuple(_number(value) for value in data["weight"]),
        bias=_number(data["bias"]),
        threshold=_number(data["threshold"]),
        version=data["version"],
    )
    if len(gate.weight) != n_features:
        raise ValueError(f"계수 {len(gate.weight)}개, 특징 {n_features}개")
    if not all(math.isfinite(value) for value in (*gate.weight, gate.bias)):
        raise ValueError("계수에 NaN이나 inf가 있음")
    if not 0 < gate.threshold < 1 or not gate.version:
        raise ValueError("기준값이나 버전이 틀림")
    return gate
