"""ml/meal_data.py 식단 분류 학습 데이터 함수 (가상 파일만, 실제 사진 없음).

CI test 작업은 app 그룹만 설치해서 numpy·sklearn이 없음 → 없으면 건너뜀. test-ml 작업(app + ml)에선 다 돎.
"""

import unicodedata
from pathlib import Path

import pytest

pytest.importorskip("numpy")
pytest.importorskip("sklearn")

from ml.meal_data import (  # noqa: E402
    FIXED_SPLIT_VERSION,
    N_LABELS,
    SPLIT_NAMES,
    BackboneInfo,
    FixedSplitResult,
    HeadConfig,
    MealMetrics,
    RunRecord,
    compare_split,
    data_fingerprint,
    dropped_foods,
    fixed_split_record,
    make_split,
    read_fixed_split,
    read_split_csv,
    run_record,
    scan_images,
    split_key,
    summarize,
)

LABELS = [f"음식{i:02d}" for i in range(N_LABELS)]


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path


def _make_dataset(root: Path) -> None:
    """18종 폴더에 사진 한 장씩, 첫 폴더만 여러 경우를 넣음"""
    for name in LABELS:
        _touch(root / name / "a.jpg")
    first = root / LABELS[0]
    _touch(first / "c.PNG")  # 대문자 확장자도 사진
    _touch(first / "b.bmp")  # 노트북처럼 bmp 포함
    _touch(first / "sub" / "d.webp")  # 하위 폴더까지 (노트북 rglob)
    _touch(first / "note.txt")  # 사진 아님
    _touch(first / "._a.jpg")  # 맥이 만든 AppleDouble 파일
    _touch(root / "readme.txt")  # 맨 위 파일은 라벨 아님


def test_scan_images_orders_labels_and_files_like_notebook(tmp_path: Path) -> None:
    _make_dataset(tmp_path)

    scan = scan_images(tmp_path, is_readable=lambda path: True)

    assert scan.labels == LABELS
    first = [path.relative_to(tmp_path).as_posix() for path in scan.paths[:4]]
    # 폴더마다 rglob 결과를 Path로 정렬 (노트북 5장과 같은 순서라야 분할이 같음)
    assert first == [f"{LABELS[0]}/a.jpg", f"{LABELS[0]}/b.bmp", f"{LABELS[0]}/c.PNG", f"{LABELS[0]}/sub/d.webp"]
    assert scan.label_ids[:5] == [0, 0, 0, 0, 1]
    assert len(scan.paths) == len(scan.label_ids) == 4 + (N_LABELS - 1)
    assert scan.n_unreadable == 0


def test_scan_images_counts_unreadable_without_keeping_them(tmp_path: Path) -> None:
    _make_dataset(tmp_path)

    scan = scan_images(tmp_path, is_readable=lambda path: path.name != "c.PNG")

    assert scan.n_unreadable == 1
    assert all(path.name != "c.PNG" for path in scan.paths)


def test_scan_images_labels_are_nfc(tmp_path: Path) -> None:
    # 맥 zip에서 풀린 폴더는 자모가 나뉜 NFD일 수 있음 → 체크포인트 class_names는 NFC여야 foods와 맞음
    _make_dataset(tmp_path)
    nfd_name = unicodedata.normalize("NFD", "갈비탕")
    (tmp_path / LABELS[-1]).rename(tmp_path / nfd_name)

    scan = scan_images(tmp_path, is_readable=lambda path: True)

    assert "갈비탕" in scan.labels
    assert all(unicodedata.is_normalized("NFC", label) for label in scan.labels)


def test_scan_images_rejects_wrong_label_count(tmp_path: Path) -> None:
    _make_dataset(tmp_path)
    _touch(tmp_path / "음식99" / "a.jpg")

    with pytest.raises(ValueError, match=f"{N_LABELS + 1}개"):
        scan_images(tmp_path, is_readable=lambda path: True)


def test_scan_images_accepts_given_label_count(tmp_path: Path) -> None:
    _make_dataset(tmp_path)
    _touch(tmp_path / "음식99" / "a.jpg")

    scan = scan_images(tmp_path, is_readable=lambda path: True, n_labels=N_LABELS + 1)

    assert len(scan.labels) == N_LABELS + 1


def _label_ids(per_label: int) -> list[int]:
    return [label_id for label_id in range(N_LABELS) for _ in range(per_label)]


def test_make_split_is_stratified_8_1_1() -> None:
    label_ids = _label_ids(30)

    split = make_split(label_ids, seed=42)

    assert len(split) == len(label_ids)
    assert set(split) == set(SPLIT_NAMES)
    for label_id in range(N_LABELS):
        mine = [name for name, lid in zip(split, label_ids, strict=True) if lid == label_id]
        assert (mine.count("train"), mine.count("val"), mine.count("test")) == (24, 3, 3)


def test_make_split_is_same_for_same_seed_only() -> None:
    label_ids = _label_ids(30)

    assert make_split(label_ids, seed=42) == make_split(label_ids, seed=42)
    assert make_split(label_ids, seed=42) != make_split(label_ids, seed=7)


def _write_split_csv(path: Path, rows: list[tuple[str, str, str]]) -> Path:
    lines = ["path,label,split", *(",".join(row) for row in rows)]
    # 노트북은 utf-8-sig(BOM)로 저장
    path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    return path


def test_split_key_is_relative_nfc(tmp_path: Path) -> None:
    nfd_folder = unicodedata.normalize("NFD", "갈비탕")
    path = tmp_path / nfd_folder / "sub" / "a.jpg"

    assert split_key(path, tmp_path) == "갈비탕/sub/a.jpg"


def test_read_split_csv_cuts_colab_path_at_label(tmp_path: Path) -> None:
    csv_path = _write_split_csv(
        tmp_path / "split.csv",
        [
            ("/content/drive/MyDrive/음식이미지/갈비탕/a.jpg", "갈비탕", "train"),
            ("/content/food_images/음식이미지/냉면/sub/b.png", "냉면", "test"),
            (unicodedata.normalize("NFD", "/x/감자탕/c.jpg"), unicodedata.normalize("NFD", "감자탕"), "val"),
        ],
    )

    assert read_split_csv(csv_path) == {"갈비탕/a.jpg": "train", "냉면/sub/b.png": "test", "감자탕/c.jpg": "val"}


def test_read_split_csv_requires_columns(tmp_path: Path) -> None:
    csv_path = tmp_path / "split.csv"
    csv_path.write_text("file,split\n갈비탕/a.jpg,train\n", encoding="utf-8")

    with pytest.raises(ValueError, match="path, label, split"):
        read_split_csv(csv_path)


FIXED_ROWS = [
    (f"/images/{label}/{split}.jpg", label, split) for label in ("갈비탕", "김밥") for split in ("train", "val", "test")
]


def test_read_fixed_split_keeps_saved_names(tmp_path: Path) -> None:
    split = read_fixed_split(_write_split_csv(tmp_path / "split.csv", FIXED_ROWS))

    assert len(split) == 6
    assert split["김밥/val.jpg"] == "val"


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([*FIXED_ROWS, ("/images/김밥/test.jpg", "김밥", "train")], "두 번 적힌 사진 1장"),
        ([*FIXED_ROWS, ("/images/김밥/x.jpg", "김밥", "tset")], "분할 이름이 잘못된 사진 1장"),
        (FIXED_ROWS[:-1], "빈 분할이 있는 음식 1종"),
        ([], "빈 분할이 있는 음식 0종"),
    ],
)
def test_read_fixed_split_rejects_bad_file(tmp_path: Path, rows: list[tuple[str, str, str]], message: str) -> None:
    with pytest.raises(ValueError, match=message) as error:
        read_fixed_split(_write_split_csv(tmp_path / "split.csv", rows))

    assert ".jpg" not in str(error.value)  # 파일 이름은 남기지 않음


def test_compare_split_passes_when_same() -> None:
    split = {"갈비탕/a.jpg": "train", "냉면/b.jpg": "test"}

    compare_split(made=dict(split), saved=dict(split))


def test_compare_split_reports_counts_only() -> None:
    made = {"갈비탕/a.jpg": "train", "냉면/b.jpg": "val", "감자탕/new.jpg": "train"}
    saved = {"갈비탕/a.jpg": "train", "냉면/b.jpg": "test", "감자탕/old.jpg": "train"}

    with pytest.raises(ValueError) as error:
        compare_split(made=made, saved=saved)

    message = str(error.value)
    assert "split.csv에 없는 사진 1장" in message
    assert "폴더에 없는 사진 1장" in message
    assert "분할이 다른 사진 1장" in message
    assert "new.jpg" not in message  # 파일 이름은 남기지 않음


def test_summarize_top1_top5_per_label_and_confused_pairs() -> None:
    labels = ["갈비탕", "닭개장", "육개장"]
    true_labels = ["닭개장", "닭개장", "닭개장", "육개장", "육개장", "갈비탕"]
    top5_labels = [
        ["닭개장", "육개장"],  # 맞음
        ["육개장", "닭개장"],  # 틀림, top-5 안
        ["육개장", "갈비탕"],  # 틀림, top-5 밖
        ["육개장", "닭개장"],  # 맞음
        ["닭개장", "육개장"],  # 틀림, top-5 안
        ["갈비탕", "육개장"],  # 맞음
    ]

    metrics = summarize(true_labels, top5_labels, labels)

    assert metrics.n_images == 6
    assert metrics.top1 == pytest.approx(3 / 6)
    assert metrics.top5 == pytest.approx(5 / 6)
    assert metrics.per_label == {
        "갈비탕": {"n": 1, "top1": 1.0},
        "닭개장": {"n": 3, "top1": pytest.approx(1 / 3)},
        "육개장": {"n": 2, "top1": 0.5},
    }
    # (정답, 1위 예측, 장수), 많은 순 → 이름 순
    assert metrics.confused_pairs == [("닭개장", "육개장", 2), ("육개장", "닭개장", 1)]


def test_summarize_keeps_top_five_pairs_only() -> None:
    labels = [f"음식{i}" for i in range(7)]
    true_labels = [labels[0]] * 6
    top5_labels = [[label] for label in labels[1:]]

    metrics = summarize(true_labels, top5_labels, labels)

    assert len(metrics.confused_pairs) == 5
    assert metrics.confused_pairs[0] == (labels[0], labels[1], 1)


def test_summarize_rejects_empty_or_mismatched() -> None:
    with pytest.raises(ValueError, match="비어"):
        summarize([], [], ["갈비탕"])
    with pytest.raises(ValueError, match="개수"):
        summarize(["갈비탕"], [], ["갈비탕"])
    with pytest.raises(ValueError, match="라벨"):
        summarize(["없는음식"], [["갈비탕"]], ["갈비탕"])


def test_data_fingerprint_ignores_order_but_not_content() -> None:
    entries = [("갈비탕/a.jpg", "train", "aa"), ("냉면/b.jpg", "test", "bb")]

    base = data_fingerprint(entries)

    assert base == data_fingerprint(list(reversed(entries)))
    assert len(base) == 64
    assert base != data_fingerprint([("갈비탕/a.jpg", "train", "ab"), entries[1]])  # 사진 내용이 바뀜
    assert base != data_fingerprint([("갈비탕/a.jpg", "val", "aa"), entries[1]])  # 분할이 바뀜
    assert base != data_fingerprint([("갈비탕/c.jpg", "train", "aa"), entries[1]])  # 파일이 바뀜


def _metrics(top1_hits: int) -> MealMetrics:
    labels = ["갈비탕", "냉면"]
    true_labels = ["갈비탕", "갈비탕", "냉면", "냉면"]
    top5 = [[t] if i < top1_hits else [labels[1 - labels.index(t)], t] for i, t in enumerate(true_labels)]
    return summarize(true_labels, top5, labels)


def _record(deployed: MealMetrics | None = None) -> RunRecord:
    return run_record(
        head=HeadConfig(),
        backbone=BackboneInfo(
            model_id="facebook/dinov3-vits16-pretrain-lvd1689m",
            revision="114c1379950215c8b35dfcd4e90a5c251dde0d32",
            img_size=224,
            num_register_tokens=4,
        ),
        split_counts={"train": 4306, "val": 538, "test": 539},
        n_unreadable=0,
        data_version="f" * 64,
        val_top1_best=0.86,
        test=_metrics(top1_hits=3),
        deployed=deployed,
        extract_seconds=600.0,
        num_threads=8,
        package_versions={"torch": "2.9.0", "transformers": "4.57.0", "pillow": "12.0.0"},
    )


def test_run_record_has_notebook_hyperparameters_and_versions() -> None:
    record = _record()

    assert record.params["seed"] == 42
    assert record.params["epochs"] == 100
    assert record.params["lr"] == 1e-3
    assert record.params["backbone_revision"] == "114c1379950215c8b35dfcd4e90a5c251dde0d32"
    assert record.params["device"] == "cpu"
    assert record.params["torch_num_threads"] == 8
    assert (record.params["n_train"], record.params["n_val"], record.params["n_test"]) == (4306, 538, 539)
    assert record.tags["data_version"] == "f" * 64
    assert record.tags["torch_version"] == "2.9.0"
    assert record.metrics["test_top1"] == pytest.approx(0.75)
    assert record.metrics["val_top1_best"] == pytest.approx(0.86)
    assert "deployed_test_top1" not in record.metrics


def test_run_record_compares_with_deployed_checkpoint() -> None:
    record = _record(deployed=_metrics(top1_hits=2))

    assert record.metrics["deployed_test_top1"] == pytest.approx(0.5)
    assert record.metrics["test_top1_minus_deployed"] == pytest.approx(0.25)


def test_run_record_has_no_paths_or_file_names() -> None:
    # MLflow에 PC 경로(사용자 이름)나 사진 파일 이름이 들어가면 안 됨
    record = _record()
    values = [*record.params.values(), *record.tags.values(), str(record.summary)]

    assert not any(str(value).startswith("/") for value in values)
    assert not any(".jpg" in str(value) for value in values)
    assert record.summary["per_label"]["갈비탕"]["n"] == 2
    assert record.summary["confused_pairs"] == [["냉면", "갈비탕", 1]]


def _hits(per_label: dict[str, tuple[int, int]]) -> MealMetrics:
    """음식 이름 → (맞힌 장수, 전체 장수)"""
    truths: list[str] = []
    top5: list[list[str]] = []
    for label, (hits, n_images) in per_label.items():
        truths += [label] * n_images
        top5 += [[label]] * hits + [["다른 음식"]] * (n_images - hits)
    return summarize(truths, top5, list(per_label))


def test_dropped_foods_reports_four_or_more_fewer_hits() -> None:
    deployed = _hits({"냉면": (28, 30), "짬뽕": (28, 30), "칼국수": (20, 30)})
    candidate = _hits({"냉면": (24, 30), "짬뽕": (25, 30), "칼국수": (29, 30)})

    assert dropped_foods(candidate, deployed) == {"냉면": 4}


def test_fixed_split_record_compares_existing_foods_only() -> None:
    result = FixedSplitResult(
        existing=_hits({"냉면": (24, 30)}),
        new=_hits({"김밥": (15, 30)}),
        deployed=_hits({"냉면": (28, 30)}),
        deployed_sha256="a" * 64,
    )

    record = fixed_split_record(_record(), result)

    assert record.tags["model_version"] == FIXED_SPLIT_VERSION
    assert record.tags["deployed_model_sha256"] == "a" * 64
    assert (record.params["n_existing_test"], record.params["n_new_test"]) == (30, 30)
    assert record.metrics["existing_test_top1"] == pytest.approx(0.8)
    assert record.metrics["new_test_top1"] == pytest.approx(0.5)
    assert record.metrics["deployed_existing_test_top1"] == pytest.approx(28 / 30)
    assert record.metrics["existing_test_top1_minus_deployed"] == pytest.approx(-4 / 30)
    # 18종 실행의 test_top1(539장)과 섞이지 않게 전체 점수는 다른 이름
    assert "test_top1" not in record.metrics and record.metrics["all_test_top1"] == pytest.approx(0.75)
    assert record.summary["dropped_foods"] == {"냉면": 4}
    assert record.summary["deployed_per_label"]["냉면"]["n"] == 30
