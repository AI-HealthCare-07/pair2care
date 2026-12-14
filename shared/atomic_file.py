"""파일을 한 번에 바꾸는 저장 + 지난 실행이 남긴 임시 사본 정리 (표준 라이브러리만).

scripts/export_feedback.py(쌍 CSV, 치우침 요약, check_input_drift 요약)와 ml/retrain.py(새 모델 JSON)가 같이 씀.
두 파일에 같은 규칙이 따로 있어서 규칙을 바꿀 때 한쪽만 고칠 수 있었음 (#376 리뷰) → 여기 한 곳에 둠.
ml은 scripts를 import하지 않고(scripts는 DB 설정을 불러옴), 둘 다 shared는 부를 수 있어서 이 폴더에 둠.

운영 전제 (정리가 남의 파일을 지우지 않으려면): 운영 계정 하나가 실행, 그 계정이 출력 폴더 목록을 읽고 쓸 수 있음 /
출력 이름은 짧은 고정 이름(pairs.csv, selection_bias.json, 모델 JSON 파일 이름) / 실행은 순차(동시 실행 없음).
그래서 우리 표시가 붙은 .이름.p2c-tmp-무작위.tmp는 지난 실행이 남긴 것뿐임.
"""

import logging
import os
import re
import stat
import tempfile
from pathlib import Path
from typing import Final

logger = logging.getLogger(__name__)  # 파일 경로 같은 운영 경고만 (쌍 내용은 안 남김)
PRIVATE_FILE_MODE: Final = 0o600  # 새로 만드는 파일은 실행한 계정만 읽고 씀
TEMP_MARK: Final = "p2c-tmp-"  # 우리 임시 파일 표시 (.이름.p2c-tmp-무작위.tmp). 정리는 이 꼴만 지움


def existing_mode(path: Path) -> int | None:
    """파일이 있으면 그 권한 비트, 없으면 None."""
    return stat.S_IMODE(path.stat().st_mode) if path.exists() else None


def write_text_atomically(path: Path, text: str, mode: int | None = None) -> None:
    """같은 폴더 임시 파일에 다 쓴 뒤 한 번에 바꿈. 쓰다 실패하면 임시 파일만 지우고 원래 파일은 그대로 (#355 리뷰).

    권한: 바꾸면 대상 파일 권한이 이어지지 않아서(umask 022면 다른 계정도 읽음) 최종 권한을 따로 정함.
    mode를 주면 그 권한, 아니면 이미 있는 파일의 권한, 새 파일이면 본인만(0600). 쌍 CSV는 설문 입력과 검진 정답이 든 파일.
    내용은 본인만 쓸 수 있는 0600 임시 파일에 먼저 쓰고, 최종 권한은 다 쓴 뒤에 붙임 → 기존 파일이 읽기 전용(0440)이어도
    바꿀 수 있음 (#355 후속 리뷰).
    임시 파일은 매번 새 이름(mkstemp, 처음부터 0600)으로 만들고, 권한은 열린 파일에 직접(fchmod) 붙임 → 지난 실행이 남긴
    읽기 전용 임시 파일 때문에 막히지 않고, 경로를 다시 찾지 않아 다른 파일 권한을 바꾸지 않음 (#370 리뷰).
    시작할 때 지난 실행이 강제 종료로 남긴 임시 사본을 지움(remove_stale_temporaries).
    쓰는 순서: 내용 → flush, fsync(디스크까지) → 최종 권한 → 바꾸기. 권한을 다 쓴 뒤에 붙여서, 최종 권한으로 읽을 수 있는
    다른 계정도 덜 쓴 임시 파일은 못 봄 (#376 리뷰).
    줄바꿈은 준 글자 그대로(newline=""). Windows에서도 LF를 CRLF로 바꾸지 않음.
    """
    final_mode = mode if mode is not None else existing_mode(path)
    remove_stale_temporaries(path)
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.{TEMP_MARK}", suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
            set_file_mode(file.fileno(), temporary, PRIVATE_FILE_MODE if final_mode is None else final_mode)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def is_our_temporary(candidate: str, target_name: str) -> bool:
    """이 파일을 쓰다 남은 우리 임시 사본인가: .이름.p2c-tmp-(mkstemp 무작위).tmp, 또는 예전 고정 이름 .이름.tmp.

    이름 앞뒤만 보면 .pairs.csv.backup.tmp 같은 다른 파일이나, 출력 이름이 겹치는 파일까지 지울 수 있어서
    우리 표시(TEMP_MARK)와 mkstemp 무작위 문자 꼴로만 고름 (#376 리뷰).
    """
    if candidate == f".{target_name}.tmp":
        return True
    pattern = rf"\.{re.escape(target_name)}\.{re.escape(TEMP_MARK)}[A-Za-z0-9_]+\.tmp"
    return re.fullmatch(pattern, candidate) is not None


def remove_stale_temporaries(path: Path) -> None:
    """같은 폴더에서 이 파일의 지난 임시 사본(is_our_temporary)만 지움.

    쓰다가 강제 종료되면 임시 사본(쌍 CSV면 설문 입력과 검진 정답)이 남는데, 학습 끝나면 바로 지운다는 보관 규칙
    (docs/feedback-loop.md ⑤)을 지키려면 다음 실행이 회수해야 함 (#376 리뷰). 쓰는 스크립트는 사람이 한 번에 하나만
    돌리는 운영 절차라(동시 실행 없음, 모듈 docstring의 운영 전제), 시작할 때 남아 있는 사본은 모두 끝난 실행의 것.
    지울 수 없으면 경고 로그(경로만, 내용은 안 남김)를 남겨 운영자가 회수하게 하고, 이번 쓰기는 새 이름으로 계속함.
    """
    for leftover in path.parent.iterdir():
        if not is_our_temporary(leftover.name, path.name):
            continue
        try:
            leftover.unlink()
        except OSError:
            logger.warning("지난 실행의 임시 사본을 지우지 못함, 직접 지워야 함: %s", leftover)


def set_file_mode(descriptor: int, path: Path, mode: int) -> None:
    """열린 파일에 권한을 붙임 (fchmod가 없는 환경만 경로로)."""
    if hasattr(os, "fchmod"):
        os.fchmod(descriptor, mode)
    else:
        os.chmod(path, mode)
