"""음식 사진인지 보는 층 (ai_worker/tasks/meal_food_gate.py). torch 없이 돎 → CI(app 그룹)에서도 실행"""

import json
import math
from pathlib import Path
from typing import Any

import pytest

from ai_worker.core import default_logger
from ai_worker.tasks.meal_food_gate import FOOD_GATE_PATH, FoodGate, load_food_gate

REVISION = "a" * 40
SHA256 = "b" * 64


def _write(tmp_path: Path, **override: Any) -> Path:
    data: dict[str, Any] = {
        "version": "food-gate-v1",
        "backbone_revision": REVISION,
        "checkpoint_sha256": SHA256,
        "mlflow_run_id": "c" * 32,
        "threshold": 0.4,
        "weight": [1.0, -2.0],
        "bias": 0.5,
    }
    data.update(override)
    path = tmp_path / "food_gate.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _load(path: Path) -> FoodGate | None:
    return load_food_gate(path, backbone_revision=REVISION, checkpoint_sha256=SHA256, n_features=2)


def test_food_probability_is_logistic() -> None:
    gate = FoodGate(weight=(1.0, -2.0), bias=0.5, threshold=0.4, version="v")
    assert gate.food_probability([2.0, 1.0]) == pytest.approx(1 / (1 + math.exp(-0.5)))
    assert gate.food_probability([-5000.0, 0.0]) == pytest.approx(0.0)  # 아주 작아도 넘침 오류가 없음
    assert gate.food_probability([5000.0, 0.0]) == pytest.approx(1.0)


def test_is_food_at_or_above_threshold() -> None:
    gate = FoodGate(weight=(1.0,), bias=0.0, threshold=0.5, version="v")
    assert gate.is_food([0.0])  # 딱 기준값이면 음식
    assert not gate.is_food([-0.1])


def test_broken_calculation_is_treated_as_food() -> None:
    # 계산이 NaN이면 판별을 못 한 것 → 후보를 그대로 보여 줌
    gate = FoodGate(weight=(1e308, -1e308), bias=0.0, threshold=0.4, version="v")
    assert gate.is_food([1e10, 1e10])


def test_load_reads_values(tmp_path: Path) -> None:
    assert _load(_write(tmp_path)) == FoodGate(weight=(1.0, -2.0), bias=0.5, threshold=0.4, version="food-gate-v1")


def test_committed_file_matches_served_model() -> None:
    """저장소의 food_gate.json이 food-cls-v3에 맞는지. 분류 모델을 바꾸면 여기서 드러남 → 판별도 다시 학습"""
    gate = load_food_gate(
        FOOD_GATE_PATH,
        backbone_revision="114c1379950215c8b35dfcd4e90a5c251dde0d32",
        checkpoint_sha256="54dd1ad87fc25f99191a8eefc8c7d319ca91c0c62c9553b2211a68baddd47111",
        n_features=768,
    )
    assert gate is not None
    assert (gate.version, gate.threshold) == ("food-gate-v1", 0.4)
    assert json.loads(FOOD_GATE_PATH.read_text(encoding="utf-8"))["mlflow_run_id"]  # 기록 없는 모델은 배포하지 않음


def test_missing_file_turns_gate_off(tmp_path: Path) -> None:
    assert _load(tmp_path / "food_gate.json") is None


@pytest.mark.parametrize(
    "override",
    [
        {"backbone_revision": "d" * 40},  # 백본이 바뀜 → 특징이 달라져 계수를 못 씀
        {"checkpoint_sha256": "d" * 64},  # 분류 모델(mu, sd)이 바뀜
        {"weight": [1.0]},
        {"weight": [1.0, float("nan")]},
        {"weight": "글자"},
        {"weight": "11"},  # 글자를 숫자 두 개로 읽지 않음
        {"weight": {"1": 0, "2": 0}},
        {"weight": [True, 1.0]},
        {"weight": [10**400, 1.0]},  # float으로 못 바꾸는 큰 정수
        {"bias": 10**400},
        {"threshold": "0.4"},
        {"version": None},
        {"bias": None},
        {"threshold": 0},
        {"threshold": 1},
        {"version": ""},
    ],
)
def test_mismatched_file_turns_gate_off_with_warning(
    tmp_path: Path, override: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    warnings: list[str] = []
    monkeypatch.setattr(default_logger, "warning", lambda message, *args: warnings.append(message % args))
    assert _load(_write(tmp_path, **override)) is None
    assert len(warnings) == 1


def test_unreadable_folder_turns_gate_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 권한이 없으면 파일이 있는지 보는 것부터 PermissionError가 남 → 분류까지 멈추면 안 됨 (#612 리뷰)
    def denied(self: Path) -> bool:
        raise PermissionError("권한 없음")

    path = _write(tmp_path)
    monkeypatch.setattr(Path, "is_file", denied)
    assert _load(path) is None


def test_broken_json_turns_gate_off(tmp_path: Path) -> None:
    path = tmp_path / "food_gate.json"
    path.write_text("{", encoding="utf-8")
    assert _load(path) is None
    path.write_text("[]", encoding="utf-8")
    assert _load(path) is None
    path.write_text("[" * 200_000, encoding="utf-8")
    assert _load(path) is None
