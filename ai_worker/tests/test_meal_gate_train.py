"""음식 판별 층 학습 (ml/meal_food_gate.py). 작은 가짜 특징으로 묶음, 테스트 사진이 학습에 새지 않는지 봄"""

import json
from pathlib import Path

import pytest

pytest.importorskip("torch")
pytest.importorskip("transformers")
pytest.importorskip("sklearn")
pytest.importorskip("mlflow")

import numpy as np  # noqa: E402

from ai_worker.tasks.meal_food_gate import load_food_gate  # noqa: E402
from ml import meal_food_gate as gate  # noqa: E402

REVISION = "a" * 40
SHA256 = "b" * 64


def _dataset(n_groups: int = 10, per_group: int = 3) -> gate.Dataset:
    """음식은 첫 칸이 +2, 물건은 -2 근처. 나머지 칸은 잡음"""
    random = np.random.default_rng(0)
    features, is_food, sources, groups = [], [], [], []
    for source, food in gate.SOURCES.items():
        for group in range(n_groups):
            for _ in range(per_group):
                row = random.normal(0, 0.3, 4)
                row[0] += 2 if food else -2
                features.append(row)
                is_food.append(food)
                sources.append(source)
                groups.append(f"{source}/{group}")
    return gate.Dataset(np.array(features), np.array(is_food), np.array(sources), np.array(groups))


def test_list_photos_reads_source_group_and_label(tmp_path: Path) -> None:
    for source in gate.SOURCES:
        folder = tmp_path / source / "묶음"
        folder.mkdir(parents=True)
        (folder / "1.jpg").write_bytes(b"x")
        (folder / "메모.txt").write_text("사진 아님", encoding="utf-8")
    photos = gate.list_photos(tmp_path)
    assert [(photo.source, photo.group, photo.is_food) for photo in photos] == [
        (source, f"{source}/묶음", food) for source, food in gate.SOURCES.items()
    ]


def test_list_photos_stops_when_source_is_empty(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="사진이 없음"):
        gate.list_photos(tmp_path)


def test_cross_validation_never_trains_on_same_group_or_test_photos(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _dataset()
    fitted: list[gate.Dataset] = []
    checked: list[set[str]] = []
    real_fit = gate.fit_gate
    real_probabilities = gate.food_probabilities

    def spy_fit(train: gate.Dataset) -> object:
        fitted.append(train)
        return real_fit(train)

    def spy_probabilities(model: object, features: np.ndarray) -> np.ndarray:
        rows = [int(np.flatnonzero((data.features == row).all(axis=1))[0]) for row in features]
        checked.append(set(data.groups[rows]))
        return real_probabilities(model, features)

    monkeypatch.setattr(gate, "fit_gate", spy_fit)
    monkeypatch.setattr(gate, "food_probabilities", spy_probabilities)
    probabilities = gate.cross_validate(data)

    assert len(fitted) == gate.CV_FOLDS * len(gate.CV_SEEDS)
    for train, valid_groups in zip(fitted, checked, strict=True):
        assert not valid_groups & set(train.groups)
        assert gate.TEST_SOURCE not in set(train.sources)
        assert {"train/food", "train/not_food"} <= set(train.sources)
    held = np.isin(data.sources, gate.CV_SOURCES)
    assert not np.isnan(probabilities[held]).any()
    assert np.isnan(probabilities[~held]).all()
    counts = {
        source: gate.count_blocked(probabilities[data.sources == source], 0.4)
        for source in ("phone/food", "phone/not_food")
    }
    assert (counts["phone/food"].n_blocked, counts["phone/not_food"].rate) == (0, 1.0)


def test_unseen_source_is_left_out_of_training() -> None:
    caught = gate.unseen_source_catch(_dataset(), 0.4)
    assert set(caught) == {str(number) for number in range(10)}
    assert all(count == gate.BlockCount(3, 3) for count in caught.values())


def _counts(**override: gate.BlockCount) -> dict[str, gate.BlockCount]:
    counts = {
        "test/food": gate.BlockCount(0, 809),
        "train/food_other": gate.BlockCount(2, 640),
        "phone/food": gate.BlockCount(1, 38),
        "phone/not_food": gate.BlockCount(25, 31),
    }
    return counts | {key.replace("__", "/"): value for key, value in override.items()}


@pytest.mark.parametrize(
    ("override", "failed"),
    [
        ({}, []),
        ({"test__food": gate.BlockCount(5, 809)}, ["분류 음식 테스트"]),
        ({"train__food_other": gate.BlockCount(13, 640)}, ["분류 음식에 없는 음식"]),
        ({"phone__food": gate.BlockCount(2, 38)}, ["폰 음식 사진"]),
        ({"phone__not_food": gate.BlockCount(24, 31)}, ["폰 물건 사진"]),
    ],
)
def test_failed_criteria(override: dict[str, gate.BlockCount], failed: list[str]) -> None:
    assert gate.failed_criteria(_counts(**override)) == failed


def test_stops_before_recording_when_model_file_changes_during_training(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 계수는 옛 모델의 mu, sd로 만들었는데 해시만 새 모델 것이면 워커가 잘못 켬 (#612 리뷰)
    model_path = tmp_path / "linear_head.pt"
    model_path.write_bytes(b"old")
    out_path = tmp_path / "food_gate.json"
    monkeypatch.setenv(gate.ENV_IMAGE_DIR, str(tmp_path))
    monkeypatch.setenv(gate.ENV_DEPLOYED_MODEL_PATH, str(model_path))
    monkeypatch.setenv(gate.ENV_OUT_PATH, str(out_path))
    monkeypatch.setattr(gate, "list_photos", lambda image_dir: [])
    monkeypatch.setattr(gate, "load_classifier", lambda path, revision: None)

    def replaced_while_training(classifier: object, photos: object) -> tuple[gate.Dataset, int]:
        model_path.write_bytes(b"new")
        return _dataset(), 0

    monkeypatch.setattr(gate, "build_dataset", replaced_while_training)
    monkeypatch.setattr(gate, "setup_mlflow", lambda experiment: pytest.fail("기록하면 안 됨"))
    with pytest.raises(RuntimeError, match="모델 파일이 바뀌었어요"):
        gate.main()
    assert not out_path.exists()


def test_saved_json_gives_same_probability_in_worker(tmp_path: Path) -> None:
    data = _dataset()
    model = gate.fit_gate(data)
    spec = gate.gate_json(model, backbone_revision=REVISION, checkpoint_sha256=SHA256, mlflow_run_id="run")
    path = tmp_path / "food_gate.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    loaded = load_food_gate(path, backbone_revision=REVISION, checkpoint_sha256=SHA256, n_features=4)
    assert loaded is not None
    assert loaded.threshold == gate.THRESHOLD
    expected = gate.food_probabilities(model, data.features[:5])
    assert [loaded.food_probability(row.tolist()) for row in data.features[:5]] == pytest.approx(expected.tolist())
