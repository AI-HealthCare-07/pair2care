"""shared/atomic_file.py: 파일을 한 번에 바꾸는 저장과 남은 임시 사본 정리 (가상 파일만).

scripts/export_feedback.py(쌍 CSV, 치우침 요약)와 ml/retrain.py(새 모델 JSON)가 같이 씀.
전에는 두 파일에 같은 규칙이 따로 있었음 (#376 리뷰) → 테스트도 test_export_feedback.py에서 이쪽으로 옮김.
"""

import logging
import os
import stat
import sys
from pathlib import Path

import pytest

from shared.atomic_file import is_our_temporary, write_text_atomically

LOGGER_NAME = "shared.atomic_file"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows는 파일 권한 비트(0600)가 없음 → CI(Linux)에서 확인")
def test_atomic_write_keeps_files_owner_only(tmp_path: Path) -> None:
    # 임시 파일에 쓰고 바꾸면 대상 파일 권한이 이어지지 않아 umask 022면 다른 계정이 쌍 CSV를 읽을 수 있음 (#355 리뷰)
    # → 새 파일은 본인만(0600), 이미 있는 파일은 그 권한 그대로
    old_umask = os.umask(0o022)
    try:
        new_file = tmp_path / "new.csv"
        write_text_atomically(new_file, "seq,person\n")
        assert stat.S_IMODE(new_file.stat().st_mode) == 0o600

        existing = tmp_path / "pairs.csv"
        existing.write_text("old", encoding="utf-8")
        existing.chmod(0o640)
        write_text_atomically(existing, "new")
        assert stat.S_IMODE(existing.stat().st_mode) == 0o640
        assert existing.read_text(encoding="utf-8") == "new"

        # 읽기 전용(0440) 기존 파일도 바꿀 수 있어야 함: 내용은 0600 임시 파일에 쓰고, 최종 권한은 쓴 뒤에 (#355 후속 리뷰)
        read_only = tmp_path / "read_only.csv"
        read_only.write_text("old", encoding="utf-8")
        read_only.chmod(0o440)
        write_text_atomically(read_only, "new")
        assert read_only.read_text(encoding="utf-8") == "new"
        assert stat.S_IMODE(read_only.stat().st_mode) == 0o440
    finally:
        os.umask(old_umask)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows는 파일 권한 비트가 없음 → CI(Linux)에서 확인")
def test_atomic_write_uses_given_mode(tmp_path: Path) -> None:
    # mode를 주면 있던 파일 권한보다 그 값이 먼저 (export_feedback 요약은 지우기 전 권한을 따로 보관했다가 넘김)
    target = tmp_path / "selection_bias.json"
    target.write_text("old", encoding="utf-8")
    target.chmod(0o600)
    write_text_atomically(target, "new", mode=0o640)
    assert stat.S_IMODE(target.stat().st_mode) == 0o640


def test_atomic_write_keeps_newlines_as_given(tmp_path: Path) -> None:
    # 바뀌는 동작: 전에 ml/retrain.py는 newline 없이 열어서 Windows에서 모델 JSON이 CRLF로 저장됐고,
    # export_feedback은 newline=""(준 글자 그대로)였음. 하나로 합치며 newline=""로 통일 → 어느 OS에서든 준 LF 그대로
    target = tmp_path / "diabetes.json"
    write_text_atomically(target, '{\n  "model_version": "diabetes_risk:v3"\n}')
    assert target.read_bytes() == b'{\n  "model_version": "diabetes_risk:v3"\n}'


def test_atomic_write_is_not_blocked_by_leftover_read_only_temp_file(tmp_path: Path) -> None:
    # 지난 실행이 최종 권한(0440)을 붙인 뒤 바꾸기 전에 멈추면 고정 이름 임시 파일이 읽기 전용으로 남아 다음 실행이 막혔음
    # (#370 리뷰) → 임시 파일은 매번 새 이름이라 남은 파일과 상관없이 써짐
    target = tmp_path / "pairs.csv"
    leftover = tmp_path / ".pairs.csv.tmp"
    leftover.write_text("stale", encoding="utf-8")
    leftover.chmod(0o440)
    try:
        write_text_atomically(target, "new")
        assert target.read_text(encoding="utf-8") == "new"
    finally:
        if leftover.exists():  # Linux에선 다음 실행이 지움, Windows 읽기 전용 파일은 못 지워 남을 수 있음
            leftover.chmod(0o600)


def test_atomic_write_keeps_old_file_when_replace_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 다 쓴 뒤 바꾸는 단계에서 실패해도(용량 등) 옛 파일은 그대로, 임시 파일은 안 남음 (#355 리뷰)
    target = tmp_path / "pairs.csv"
    target.write_text("old", encoding="utf-8")

    def broken_replace(*_: object) -> None:
        raise OSError(27, "File too large")

    monkeypatch.setattr(os, "replace", broken_replace)
    with pytest.raises(OSError):
        write_text_atomically(target, "new")
    monkeypatch.undo()

    assert target.read_text(encoding="utf-8") == "old"
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize(
    ("candidate", "expected"),
    [
        (".pairs.csv.p2c-tmp-a1b2c3_d.tmp", True),  # 지금 꼴: 우리 표시 + mkstemp 무작위 문자
        (".pairs.csv.tmp", True),  # 예전 고정 이름
        (".pairs.csv.backup.tmp", False),  # 운영자가 둔 백업
        (".pairs.csv.p2c-tmp-.tmp", False),  # 무작위 부분이 없음
        (".pairs.csvtmp", False),
        (".selection_bias.json.p2c-tmp-k3.tmp", False),  # 다른 파일의 임시 사본
        (".pairs.csv.p2c-tmp-a.b.tmp", False),  # 무작위 부분에 점이 들어감 (mkstemp는 영문, 숫자, _만 씀)
    ],
)
def test_is_our_temporary(candidate: str, expected: bool) -> None:
    assert is_our_temporary(candidate, "pairs.csv") is expected


def test_atomic_write_removes_copies_left_by_an_interrupted_run(tmp_path: Path) -> None:
    # 쓰다가 강제 종료되면 임시 사본(쌍 CSV면 설문 입력, 검진 정답)이 남음. 학습 끝나면 바로 지운다는 보관 규칙을 지키려면
    # 다음 실행이 회수해야 함 (#376 리뷰) → 시작할 때 우리 임시 사본(.이름.p2c-tmp-무작위.tmp, 예전 .이름.tmp)만 지움.
    # 이름 앞뒤만 같은 다른 파일(백업, 이름이 겹치는 다른 출력)은 남김 (#376 후속 리뷰)
    target = tmp_path / "pairs.csv"
    ours = [tmp_path / ".pairs.csv.p2c-tmp-a1b2c3_d.tmp", tmp_path / ".pairs.csv.tmp"]
    kept = [
        ".pairs.csv.backup.tmp",  # 운영자가 둔 백업
        ".pairs.csv.p2c-tmp-.tmp",  # 무작위 부분이 없음
        ".pairs.csvtmp",
        ".selection_bias.json.p2c-tmp-k3.tmp",  # 다른 파일의 임시 사본
        ".selection_bias.json.pairs.tmp",  # 출력 이름이 겹치는 다른 파일
    ]
    for copy in ours:
        copy.write_text("seq,person\n1,1\n", encoding="utf-8")
    for name in kept:
        (tmp_path / name).write_text("keep", encoding="utf-8")

    write_text_atomically(target, "new")

    assert sorted(item.name for item in tmp_path.iterdir()) == sorted([*kept, "pairs.csv"])


def test_summary_write_keeps_output_whose_name_overlaps_its_temp_area(tmp_path: Path) -> None:
    # 리뷰 예: 같은 폴더에서 쌍 CSV 이름을 .selection_bias.json.pairs.tmp로 두고 요약을 selection_bias.json으로 쓰면,
    # 요약 저장 직전 정리가 방금 만든 CSV를 지우면 안 됨 (#376 리뷰) → 우리 표시가 붙은 이름만 지움
    csv_output = tmp_path / ".selection_bias.json.pairs.tmp"
    csv_output.write_text("seq,person\n1,1\n", encoding="utf-8")

    write_text_atomically(tmp_path / "selection_bias.json", '{"diseases": []}')

    assert csv_output.read_text(encoding="utf-8") == "seq,person\n1,1\n"
    assert sorted(item.name for item in tmp_path.iterdir()) == [".selection_bias.json.pairs.tmp", "selection_bias.json"]


def test_leftover_copy_that_cannot_be_removed_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # 지울 수 없는 임시 사본은 조용히 넘기지 않고 경고(경로만)를 남겨 운영자가 회수하게 함. 이번 쓰기는 계속 (#376 리뷰)
    # 바뀌는 동작: shared는 app을 못 불러 app 로거(stdout) 대신 표준 logging 로거를 씀. 핸들러가 없으면 stderr로 나감.
    # 이 로거는 루트로 전달하므로(propagate 기본값) caplog로 받음
    target = tmp_path / "pairs.csv"
    stuck = tmp_path / ".pairs.csv.p2c-tmp-x9.tmp"
    stuck.write_text("seq,person\n1,1\n", encoding="utf-8")
    original_unlink = Path.unlink

    def refuse_stuck(self: Path, missing_ok: bool = False) -> None:
        if self == stuck:
            raise PermissionError("denied")
        original_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse_stuck)
    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        write_text_atomically(target, "new")

    warnings = [record.getMessage() for record in caplog.records if record.name == LOGGER_NAME]
    assert target.read_text(encoding="utf-8") == "new"
    assert len(warnings) == 1 and str(stuck) in warnings[0]
    assert "seq,person" not in warnings[0]  # 내용은 안 남김
