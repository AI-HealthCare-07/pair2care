"""ml/meal_evaluate.py 식단 분류 평가 실행 (가짜 분류기와 빈 파일, 실제 DINOv3·사진 없음).

- torch·transformers(ai 그룹)와 mlflow·pyreadstat(ml 그룹)이 없으면 통째로 건너뜀 (CI test 작업은 app 그룹만)
- 맥: uv run --group ai --group app --group ml python -m pytest ai_worker/tests/test_meal_evaluate.py -rs --noconftest
"""

import hashlib
import unicodedata
from pathlib import Path

import pytest

pytest.importorskip("torch")
pytest.importorskip("transformers")
pytest.importorskip("mlflow")
pytest.importorskip("pyreadstat")
pytest.importorskip("sklearn")

import mlflow  # noqa: E402

from ai_worker.tasks.meal_candidates import Candidate, MealImageError  # noqa: E402
from ml.meal_data import ImageScan, RunRecord  # noqa: E402
from ml.meal_evaluate import (  # noqa: E402
    EvaluateSettings,
    check_model_unchanged,
    check_paths,
    check_scan,
    fingerprint_photos,
    list_out_of_catalog,
    load_model,
    predict_images,
    read_settings,
    save_record,
)
from ml.meal_metrics import Prediction  # noqa: E402
from ml.meal_train import MissingSettingError  # noqa: E402

LABELS = ["갈비탕", "냉면"]


class FakeClassifier:
    """파일 내용이 곧 1순위 이름. 'broken'이면 못 푼 사진"""

    def classify(self, image_bytes: bytes) -> list[Candidate]:
        if image_bytes == b"broken":
            raise MealImageError("사진을 열 수 없어요")
        return [Candidate(image_bytes.decode(), 0.9)]


def _photo(path: Path, content: str = "냉면") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode())
    return path


def test_list_out_of_catalog_reads_photos_with_nfc_food_names(tmp_path: Path) -> None:
    folder = unicodedata.normalize("NFD", "쫄면")
    _photo(tmp_path / folder / "a.jpg")
    _photo(tmp_path / folder / "b.bmp")  # 학습 데이터와 같은 확장자 (bmp 포함)
    _photo(tmp_path / folder / "c.gif")
    _photo(tmp_path / folder / "._a.jpg")
    _photo(tmp_path / ".DS_Store")

    photos = list_out_of_catalog(tmp_path, LABELS)

    assert [(photo.food_name, photo.path.name) for photo in photos] == [("쫄면", "a.jpg"), ("쫄면", "b.bmp")]


def test_list_out_of_catalog_rejects_catalog_food_and_empty_folder(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="사진이 없어요"):
        list_out_of_catalog(tmp_path, LABELS)

    _photo(tmp_path / unicodedata.normalize("NFD", "냉면") / "a.jpg")
    with pytest.raises(ValueError, match="분류 음식 폴더가 섞여"):
        list_out_of_catalog(tmp_path, LABELS)


def test_list_out_of_catalog_rejects_catalog_food_in_nested_folder(tmp_path: Path) -> None:
    _photo(tmp_path / "면 요리" / unicodedata.normalize("NFD", "냉면") / "a.jpg")

    with pytest.raises(ValueError, match="분류 음식 폴더가 섞여"):
        list_out_of_catalog(tmp_path, LABELS)


def test_check_scan_stops_when_a_training_photo_is_unreadable() -> None:
    """사진이 한 장만 빠져도 분할이 달라져 학습에 쓴 사진이 테스트에 섞임"""
    check_scan(ImageScan(labels=LABELS, paths=[], label_ids=[], n_unreadable=0))

    with pytest.raises(RuntimeError, match="2장"):
        check_scan(ImageScan(labels=LABELS, paths=[], label_ids=[], n_unreadable=2))


def test_unopenable_photo_is_reported_by_count_without_file_name(tmp_path: Path) -> None:
    gone = tmp_path / "secret-name.jpg"  # 읽는 사이에 없어졌거나 권한이 없는 사진

    with pytest.raises(RuntimeError, match="읽지 못했어요") as hashing:
        fingerprint_photos([("냉면/a.jpg", "test", gone)])
    with pytest.raises(RuntimeError, match="1장") as predicting:
        predict_images(FakeClassifier(), [gone], ["냉면"])

    for error in (hashing, predicting):
        assert "secret-name" not in str(error.value)
    assert hashing.value.__suppress_context__


def test_predict_images_keeps_truth_and_candidates(tmp_path: Path) -> None:
    paths = [_photo(tmp_path / "a.jpg", "냉면"), _photo(tmp_path / "b.jpg", "갈비탕")]

    predictions = predict_images(FakeClassifier(), paths, ["갈비탕", "갈비탕"])

    assert predictions == [
        Prediction("갈비탕", [Candidate("냉면", 0.9)]),
        Prediction("갈비탕", [Candidate("갈비탕", 0.9)]),
    ]


def test_predict_images_stops_on_broken_photo_without_file_name(tmp_path: Path) -> None:
    paths = [_photo(tmp_path / "secret-name.jpg", "broken"), _photo(tmp_path / "b.jpg")]

    with pytest.raises(RuntimeError, match="1장") as error:
        predict_images(FakeClassifier(), paths, ["냉면", "냉면"])

    assert "secret-name" not in str(error.value)


def test_read_settings_names_missing_env(tmp_path: Path) -> None:
    with pytest.raises(MissingSettingError, match="MEAL_IMAGE_DIR, MEAL_OUT_OF_CATALOG_DIR, MEAL_DEPLOYED_MODEL_PATH"):
        read_settings({})

    settings = read_settings(
        {
            "MEAL_IMAGE_DIR": str(tmp_path),
            "MEAL_OUT_OF_CATALOG_DIR": str(tmp_path / "other"),
            "MEAL_DEPLOYED_MODEL_PATH": str(tmp_path / "linear_head.pt"),
        }
    )
    assert settings.model_path == tmp_path / "linear_head.pt"
    assert settings.split_path is None


def test_missing_or_broken_files_are_reported_by_env_name_without_path(tmp_path: Path) -> None:
    broken = tmp_path / "secret-model.pt"
    settings = EvaluateSettings(tmp_path, tmp_path / "secret-dir", broken, split_path=None)
    with pytest.raises(ValueError, match="MEAL_OUT_OF_CATALOG_DIR, MEAL_DEPLOYED_MODEL_PATH") as missing:
        check_paths(settings)
    assert "secret" not in str(missing.value)

    broken.write_bytes(b"not a checkpoint")
    with pytest.raises(RuntimeError, match="MEAL_DEPLOYED_MODEL_PATH") as unreadable:
        load_model(broken, "a" * 40)
    assert "secret" not in str(unreadable.value)
    assert unreadable.value.__suppress_context__  # 원래 오류(경로 포함)를 이어서 보여 주지 않음


def test_check_model_unchanged_stops_when_file_is_replaced_or_gone(tmp_path: Path) -> None:
    """평가 중에 다시 학습하면 같은 파일을 덮어씀 → 이전 모델 점수에 새 모델 해시가 붙지 않게"""
    model = tmp_path / "secret-model.pt"
    model.write_bytes(b"old")
    sha256 = hashlib.sha256(b"old").hexdigest()
    check_model_unchanged(model, sha256)

    model.write_bytes(b"new")
    with pytest.raises(RuntimeError, match="평가하는 동안 모델 파일이 바뀌었어요") as replaced:
        check_model_unchanged(model, sha256)
    model.unlink()
    with pytest.raises(RuntimeError, match="MEAL_DEPLOYED_MODEL_PATH") as gone:
        check_model_unchanged(model, sha256)

    for error in (replaced, gone):
        assert "secret" not in str(error.value)
    assert gone.value.__suppress_context__


def test_save_record_stores_no_local_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    uri = f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}"
    monkeypatch.setenv("MLFLOW_TRACKING_URI", uri)
    original_uri = mlflow.get_tracking_uri()
    mlflow.set_tracking_uri(uri)
    try:
        mlflow.create_experiment("pair2care-meal", artifact_location=(tmp_path / "artifacts").as_uri())
        record = RunRecord(
            params={"n_test": 1}, tags={"data_version": "c"}, metrics={"test_top1": 1.0}, summary={"a": 1}
        )

        run = mlflow.get_run(save_record(record))
        summary = mlflow.artifacts.load_dict(f"{run.info.artifact_uri}/meal_evaluation.json")
    finally:
        mlflow.set_tracking_uri(original_uri)

    assert run.data.metrics == {"test_top1": 1.0}
    assert run.data.params == {"n_test": "1"}
    assert run.data.tags["data_version"] == "c"
    assert summary == {"a": 1}
    assert run.data.tags["mlflow.source.name"] == "ml.meal_evaluate"  # 기본값은 실행 파일의 절대 경로
    assert not [value for value in run.data.tags.values() if "/" in value]
