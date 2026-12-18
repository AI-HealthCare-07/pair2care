"""scripts/seed_foods_on_server.sh 셸 테스트 기반 (REQ-FOOD-002 운영 음식 시드).

스크립트를 bash로 source해 함수만 불러 쓰거나, 직접 실행해 결과를 확인함.
실제 Docker·SSH·DB·네트워크에 닿지 않게 임시 폴더만 쓰고, PATH 맨 앞에 가짜 docker·ssh·scp를 둠
(불리면 호출 기록을 남기고 실패함). macOS 기본 bash 3.2와 리눅스(CI) bash 5에서 같은 테스트가 돌게 함.
"""

import hashlib
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pytest

REPO_ROOT: Final = Path(__file__).resolve().parents[2]
SERVER_SCRIPT: Final = REPO_ROOT / "scripts" / "seed_foods_on_server.sh"
BASH: Final = "/bin/bash" if Path("/bin/bash").exists() else (shutil.which("bash") or "bash")
SHELL_TIMEOUT_SECONDS: Final = 20
FAKE_COMMAND_EXIT_CODE: Final = 97
FAKE_COMMANDS: Final = ("docker", "ssh", "scp")
VALID_CSV_NAME: Final = "foods_seed_20261126.csv"
VALID_SHA256: Final = "0" * 64
# 맥이 넘기는 코드 정보 (M3): seed_foods.py 기대 SHA-256(make_run_dir의 가짜 파일 내용 기준)·커밋·브랜치·develop 포함 여부
FAKE_SEED_SCRIPT_TEXT: Final = "# fake\n"
VALID_SEED_SCRIPT_SHA256: Final = hashlib.sha256(FAKE_SEED_SCRIPT_TEXT.encode()).hexdigest()
VALID_COMMIT: Final = "0123456789abcdef0123456789abcdef01234567"
VALID_BRANCH: Final = "feature/meal-food-seed-remote"
MAC_INFO_ARGS: Final = (VALID_SEED_SCRIPT_SHA256, VALID_COMMIT, VALID_BRANCH, "yes")
ARG_COUNT_TEXT: Final = "인자 7개가 필요해요"

# 윈도우(PowerShell) 팀원 환경에는 bash가 없을 수 있음 → 셸 테스트만 건너뜀 (CI·맥에서는 실행)
pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or shutil.which(BASH) is None,
    reason="bash가 필요한 셸 스크립트 테스트",
)


@dataclass(frozen=True)
class ShellEnv:
    """테스트 하나가 쓰는 격리 환경 (모두 tmp_path 아래)."""

    root: Path
    project_dir: Path
    home_dir: Path
    fake_bin: Path
    call_log: Path

    def env(self) -> dict[str, str]:
        # 바깥 환경변수(DOCKER_HOST, COMPOSE_FILE 등)를 물려받지 않게 필요한 것만 새로 만듦
        return {
            "PATH": f"{self.fake_bin}{os.pathsep}/usr/bin{os.pathsep}/bin{os.pathsep}/usr/sbin{os.pathsep}/sbin",
            "HOME": str(self.home_dir),
            "SEED_PROJECT_DIR": str(self.project_dir),
            "FAKE_CALL_LOG": str(self.call_log),
            "LANG": os.environ.get("LANG", "en_US.UTF-8"),
        }

    def fake_calls(self) -> list[str]:
        if not self.call_log.exists():
            return []
        return self.call_log.read_text(encoding="utf-8").splitlines()


def write_fake_command(fake_bin: Path, name: str) -> None:
    """불리면 '이름 인자…'를 FAKE_CALL_LOG에 남기고 실패하는 가짜 명령."""
    path = fake_bin / name
    path.write_text(
        f'#!/bin/sh\nprintf \'%s\\n\' "$(basename "$0") $*" >> "$FAKE_CALL_LOG"\nexit {FAKE_COMMAND_EXIT_CODE}\n',
        encoding="utf-8",
    )
    path.chmod(0o755)


@pytest.fixture
def shell_env(tmp_path: Path) -> ShellEnv:
    fake_bin = tmp_path / "fake_bin"
    for directory in (tmp_path / "project", tmp_path / "home", fake_bin):
        directory.mkdir()
    for name in FAKE_COMMANDS:
        write_fake_command(fake_bin, name)
    return ShellEnv(
        root=tmp_path,
        project_dir=tmp_path / "project",
        home_dir=tmp_path / "home",
        fake_bin=fake_bin,
        call_log=tmp_path / "fake_calls.log",
    )


def write_driver(shell_env: ShellEnv, body: str) -> Path:
    """스크립트를 source한 뒤 body를 실행하는 파일. source는 set -e를 켜므로 body 앞에서 끔."""
    driver = shell_env.root / "driver.sh"
    driver.write_text(f'source "{SERVER_SCRIPT}"\nset +e\n{body}\n', encoding="utf-8")
    return driver


def source_and_run(
    shell_env: ShellEnv, body: str, extra_env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    driver = write_driver(shell_env, body)
    return subprocess.run(
        [BASH, "--noprofile", "--norc", str(driver)],
        env={**shell_env.env(), **(extra_env or {})},
        cwd=shell_env.root,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=SHELL_TIMEOUT_SECONDS,
        check=False,
    )


def run_script(
    shell_env: ShellEnv, *args: str, extra_env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """운영처럼 스크립트를 직접 실행 (stdin은 터미널이 아님)."""
    return subprocess.run(
        [BASH, "--noprofile", "--norc", str(SERVER_SCRIPT), *args],
        env={**shell_env.env(), **(extra_env or {})},
        cwd=shell_env.root,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=SHELL_TIMEOUT_SECONDS,
        check=False,
    )


def snapshot(directory: Path) -> dict[str, tuple[int, int]]:
    """폴더 안 모든 파일·폴더의 (크기, 수정 시각). 생성·삭제·변경을 한 번에 비교하려고 씀."""
    return {
        str(path.relative_to(directory)): (path.stat().st_size, path.stat().st_mtime_ns)
        for path in sorted(directory.rglob("*"))
    }


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------- 테스트 기반 자체 확인 ----------


def test_server_script_syntax_is_valid() -> None:
    result = subprocess.run(
        [BASH, "-n", str(SERVER_SCRIPT)], capture_output=True, text=True, timeout=SHELL_TIMEOUT_SECONDS, check=False
    )

    assert result.returncode == 0, result.stderr


def test_fake_commands_shadow_real_ones(shell_env: ShellEnv) -> None:
    result = source_and_run(shell_env, "docker compose ps; echo docker=$?; ssh host true; echo ssh=$?")

    assert "docker=97" in result.stdout and "ssh=97" in result.stdout
    assert shell_env.fake_calls() == ["docker compose ps", "ssh host true"]


def test_sourcing_does_not_run_main_or_register_traps(shell_env: ShellEnv) -> None:
    result = source_and_run(
        shell_env,
        'echo "EXIT=[$(trap -p EXIT)] HUP=[$(trap -p HUP)] INT=[$(trap -p INT)] TERM=[$(trap -p TERM)]"',
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "EXIT=[] HUP=[] INT=[] TERM=[]"  # main의 단계 출력·결과 출력 없음
    assert result.stderr == ""


def test_sourcing_defines_functions_and_initial_state(shell_env: ShellEnv) -> None:
    result = source_and_run(
        shell_env,
        "declare -F main validate_run_dir acquire_lock judge_apply_result on_signal on_exit cleanup >/dev/null"
        ' && echo "functions=ok"\n'
        'echo "state=$STAGE/$IS_LOCK_OWNED/$IS_RUN_DIR_OWNED/$IS_CONTAINER_DIR_CREATED/$IS_PYTHON_RUNNING"',
    )

    assert result.stdout.splitlines() == ["functions=ok", "state=START/0/0/0/0"]


def test_sourcing_changes_no_files_or_environment(shell_env: ShellEnv) -> None:
    before_env = dict(os.environ)
    before_script_hash = sha256_of(SERVER_SCRIPT)
    before_tree = snapshot(shell_env.root)

    result = source_and_run(shell_env, "true")

    after_tree = snapshot(shell_env.root)
    created = set(after_tree) - set(before_tree)
    assert result.returncode == 0, result.stderr
    assert created == {"driver.sh"}  # 테스트가 만든 실행 파일 말고는 아무것도 생기지 않음
    assert {key: after_tree[key] for key in before_tree} == before_tree
    assert shell_env.fake_calls() == []
    assert sha256_of(SERVER_SCRIPT) == before_script_hash
    assert dict(os.environ) == before_env


# ---------- 직접 실행은 그대로 (main·trap 동작) ----------


def test_direct_run_without_args_runs_main_and_exit_trap(shell_env: ShellEnv) -> None:
    before_tree = snapshot(shell_env.root)

    result = run_script(shell_env)

    assert result.returncode == 1
    assert "1) 실행 폴더 확인" in result.stdout
    assert f"[오류] {ARG_COUNT_TEXT}" in result.stdout
    assert "========== 결과 ==========" in result.stdout  # EXIT trap(on_exit)이 결과를 출력
    assert "종료 코드 : 1" in result.stdout
    assert snapshot(shell_env.root) == before_tree
    assert shell_env.fake_calls() == []


def test_direct_run_with_run_dir_outside_project_touches_nothing(shell_env: ShellEnv) -> None:
    outside_dir = shell_env.root / "outside" / "seed_foods_run_20261202_101500_abc123"
    outside_dir.mkdir(parents=True)
    before_tree = snapshot(shell_env.root)

    result = run_script(shell_env, str(outside_dir), VALID_CSV_NAME, VALID_SHA256, *MAC_INFO_ARGS)

    assert result.returncode == 1
    assert "바로 아래여야 해요" in result.stdout
    assert "정리 결과 : 지운 것 없음" in result.stdout
    assert snapshot(shell_env.root) == before_tree  # 실행 폴더·잠금을 만들거나 지우지 않음
    assert shell_env.fake_calls() == []


# ---------- H1: 실행 폴더는 새 폴더일 때만 쓰고, 잠금 뒤 .claimed로 소유를 확정 ----------

RUN_ID: Final = "20261203_101500_abc123"
OTHER_RUN_ID: Final = "20261202_090000_zzz999"
LOCK_NAME: Final = ".seed_foods.lock"
CLAIM_NAME: Final = ".claimed"
REUSE_REJECTED_TEXT: Final = "보존된 실행 폴더는 다시 쓰지 않아요"
LOCK_STEP_TEXT: Final = "2) 잠금"


def make_run_dir(shell_env: ShellEnv, run_id: str = RUN_ID, extra_files: dict[str, str] | None = None) -> Path:
    """맥 스크립트가 올린 것과 같은 실행 폴더 (필수 파일 3개 + 보존 흔적 파일)."""
    run_dir = shell_env.project_dir / f"seed_foods_run_{run_id}"
    (run_dir / "scripts").mkdir(parents=True)
    (run_dir / "scripts" / "__init__.py").write_text("", encoding="utf-8")
    (run_dir / "scripts" / "seed_foods.py").write_text(FAKE_SEED_SCRIPT_TEXT, encoding="utf-8")
    (run_dir / VALID_CSV_NAME).write_text("mfds_code\n", encoding="utf-8")
    for name, content in (extra_files or {}).items():
        (run_dir / name).write_text(content, encoding="utf-8")
    return run_dir


def test_reused_run_dir_with_previous_logs_is_rejected_and_kept(shell_env: ShellEnv) -> None:
    # 이전 실행이 "저장 결과 불명"(코드 6)으로 남긴 폴더를 그대로 다시 넘긴 경우 → 조사용 로그가 지워지면 안 됨
    run_dir = make_run_dir(
        shell_env,
        extra_files={
            "status": "2026-12-02 10:00:00 APPLYING\n2026-12-02 10:00:05 FINISHED:6\n",
            "dry_run.log": "previous dry-run\n",
            "apply.log": "previous apply\n",
        },
    )
    before_run_dir = snapshot(run_dir)

    result = run_script(shell_env, str(run_dir), VALID_CSV_NAME, VALID_SHA256, *MAC_INFO_ARGS)

    assert result.returncode == 1
    assert REUSE_REJECTED_TEXT in result.stdout
    assert snapshot(run_dir) == before_run_dir
    assert not (shell_env.project_dir / LOCK_NAME).exists()
    assert shell_env.fake_calls() == []


@pytest.mark.parametrize("trace_name", ["status", "dry_run.log", "apply.log", CLAIM_NAME])
def test_run_dir_with_any_previous_trace_is_rejected_before_lock(shell_env: ShellEnv, trace_name: str) -> None:
    run_dir = make_run_dir(shell_env, extra_files={trace_name: "previous\n"})
    before_tree = snapshot(shell_env.root)

    result = run_script(shell_env, str(run_dir), VALID_CSV_NAME, VALID_SHA256, *MAC_INFO_ARGS)

    assert result.returncode == 1
    assert REUSE_REJECTED_TEXT in result.stdout
    assert LOCK_STEP_TEXT not in result.stdout  # 잠금 단계까지 가지 않음
    assert "정리 결과 : 지운 것 없음" in result.stdout
    assert snapshot(shell_env.root) == before_tree
    assert shell_env.fake_calls() == []


def test_other_runs_lock_and_fresh_run_dir_are_kept(shell_env: ShellEnv) -> None:
    run_dir = make_run_dir(shell_env)
    lock_dir = shell_env.project_dir / LOCK_NAME
    lock_dir.mkdir()
    (lock_dir / "owner").write_text(f"run_id={OTHER_RUN_ID}\n", encoding="utf-8")
    before_tree = snapshot(shell_env.root)

    result = run_script(shell_env, str(run_dir), VALID_CSV_NAME, VALID_SHA256, *MAC_INFO_ARGS)

    assert result.returncode == 1
    assert f"run_id={OTHER_RUN_ID}" in result.stdout  # 잠금 정보를 보여 줌
    assert snapshot(shell_env.root) == before_tree  # 남의 잠금·실행 폴더 그대로, .claimed도 안 만듦
    assert shell_env.fake_calls() == []


@pytest.mark.parametrize("trace_name", ["status", "apply.log", CLAIM_NAME])
def test_run_dir_changed_after_precheck_is_not_claimed_and_only_own_lock_released(
    shell_env: ShellEnv, trace_name: str
) -> None:
    # 잠금 전 확인은 통과했지만, 잠금을 얻기 직전에 다른 실행이 같은 폴더에 흔적을 남긴 경우
    run_dir = make_run_dir(shell_env)
    trace_path = run_dir / trace_name

    result = source_and_run(
        shell_env,
        "trap on_exit EXIT\n"
        f'validate_run_dir "{run_dir}" {VALID_CSV_NAME} {VALID_SHA256}\n'
        f"printf 'run_id=%s\\n' {OTHER_RUN_ID} > \"{trace_path}\"\n"
        "acquire_lock\n"
        "echo REACHED_AFTER_LOCK",
    )

    assert result.returncode == 1
    assert "REACHED_AFTER_LOCK" not in result.stdout
    assert REUSE_REJECTED_TEXT in result.stdout
    assert trace_path.read_text(encoding="utf-8") == f"run_id={OTHER_RUN_ID}\n"  # 남의 흔적 그대로
    assert sorted(path.name for path in run_dir.iterdir()) == sorted([trace_name, VALID_CSV_NAME, "scripts"])
    assert not (shell_env.project_dir / LOCK_NAME).exists()  # 내 잠금만 해제
    assert "실행 폴더는 건드리지 않음" in result.stdout
    assert shell_env.fake_calls() == []


def test_fresh_run_dir_is_claimed_once_after_lock(shell_env: ShellEnv) -> None:
    run_dir = make_run_dir(shell_env)

    result = source_and_run(
        shell_env,
        f'validate_run_dir "{run_dir}" {VALID_CSV_NAME} {VALID_SHA256}\n'
        'echo "before=$IS_RUN_DIR_OWNED"\n'
        "acquire_lock\n"
        'echo "after=$IS_LOCK_OWNED/$IS_RUN_DIR_OWNED"\n'
        "create_run_dir_claim\n"
        'echo "second_claim=$?"',
    )

    assert "before=0" in result.stdout
    assert "after=1/1" in result.stdout
    assert "second_claim=1" in result.stdout  # 이미 표시된 폴더는 다시 차지할 수 없음
    assert (run_dir / CLAIM_NAME).read_text(encoding="utf-8").startswith(f"run_id={RUN_ID}\n")
    assert shell_env.fake_calls() == []


def test_fresh_run_dir_normal_path_removes_only_own_files(shell_env: ShellEnv) -> None:
    # 새 폴더 → 잠금·소유 확정 → 터미널 확인에서 멈춤(stdin이 터미널 아님, 코드 3) → 내 실행 폴더·잠금만 지움
    run_dir = make_run_dir(shell_env)
    preserved_dir = make_run_dir(shell_env, run_id=OTHER_RUN_ID, extra_files={"apply.log": "kept\n"})
    before_preserved = snapshot(preserved_dir)

    result = run_script(shell_env, str(run_dir), VALID_CSV_NAME, VALID_SHA256, *MAC_INFO_ARGS)

    assert result.returncode == 3
    assert LOCK_STEP_TEXT in result.stdout
    assert not run_dir.exists()
    assert not (shell_env.project_dir / LOCK_NAME).exists()
    assert snapshot(preserved_dir) == before_preserved  # 이전 실행이 남긴 폴더는 그대로
    assert shell_env.fake_calls() == []


def test_unknown_result_guide_says_rerun_from_mac_with_new_run_dir(shell_env: ShellEnv) -> None:
    result = source_and_run(
        shell_env,
        f'RUN_DIR="{shell_env.project_dir}/seed_foods_run_{RUN_ID}"\n'
        f'PROJECT_DIR_REAL="{shell_env.project_dir}"\n'
        "unknown_result_guide_text",
    )

    assert "같은 CSV로 처음부터 다시 실행해 APPLY까지 진행" not in result.stdout
    assert "seed_foods_remote.sh" in result.stdout
    assert "새 실행 폴더" in result.stdout


# ---------- H2: 실제 저장 단계(APPLYING·JUDGING) 신호는 Python 실행 여부와 상관없이 "저장 결과 불명" ----------

LOG_PREFIX: Final = "[2026-12-03 10:00:00]"
TARGET_DB_TEXT: Final = "대상 ENV=local DB=fake_db"
COMMITTED_LOG_LINES: Final = (
    f"{LOG_PREFIX} [INFO] [ai_worker] {TARGET_DB_TEXT}\n{LOG_PREFIX} [INFO] [ai_worker] foods 트랜잭션 커밋 완료\n"
)
ABORTED_LOG_LINES: Final = f"{LOG_PREFIX} [INFO] [ai_worker] {TARGET_DB_TEXT}\n{LOG_PREFIX} [ERROR] [ai_worker] foods 시드 중단 (저장 안 함):\n"
SEED_STARTED_FILE: Final = "seed_started"
UNKNOWN_RESULT_TEXT: Final = "저장 결과 불명"
CLEANUP_HELD_TEXT: Final = "정리 결과 : 보류"
SEED_CALL_MARK: Final = "scripts.seed_foods"

# 직접 실행(main)과 같은 trap + 새 실행 폴더 소유 확정(H1) + 실제 저장에 필요한 상태
APPLY_SETUP: Final = (
    "trap 'on_signal HUP' HUP\ntrap 'on_signal INT' INT\ntrap 'on_signal TERM' TERM\ntrap 'on_exit' EXIT\n"
    'validate_run_dir "$TEST_RUN_DIR" "$TEST_CSV_NAME" "$TEST_SHA256"\n'
    "acquire_lock\n"
    'CSV_NAME="$TEST_CSV_NAME"\n'
    f'DRY_RUN_TARGET_DB="{TARGET_DB_TEXT}"\n'
)


def write_seed_docker(shell_env: ShellEnv) -> None:
    """seed_foods 실행만 FAKE_SEED_MODE대로 흉내 내는 가짜 docker (그 밖의 호출은 기록 후 실패)."""
    path = shell_env.fake_bin / "docker"
    path.write_text(
        "#!/bin/sh\n"
        'printf \'%s\\n\' "docker $*" >> "$FAKE_CALL_LOG"\n'
        'case "$*" in\n'
        f"  *{SEED_CALL_MARK}*)\n"
        '    case "$FAKE_SEED_MODE" in\n'
        '      hang) : > "$FAKE_SEED_STARTED"; sleep 30; exit 0 ;;\n'
        f"      commit) printf '%s' '{COMMITTED_LOG_LINES}'; exit 0 ;;\n"
        f"      abort) printf '%s' '{ABORTED_LOG_LINES}'; exit 1 ;;\n"
        "      killed) exit 137 ;;\n"
        "    esac ;;\n"
        "esac\n"
        f"exit {FAKE_COMMAND_EXIT_CODE}\n",
        encoding="utf-8",
    )
    path.chmod(0o755)


def apply_env(shell_env: ShellEnv, run_dir: Path, seed_mode: str) -> dict[str, str]:
    return {
        "TEST_RUN_DIR": str(run_dir),
        "TEST_CSV_NAME": VALID_CSV_NAME,
        "TEST_SHA256": VALID_SHA256,
        "FAKE_SEED_MODE": seed_mode,
        "FAKE_SEED_STARTED": str(shell_env.root / SEED_STARTED_FILE),
    }


def lock_owner_text(shell_env: ShellEnv) -> str:
    owner_file = shell_env.project_dir / LOCK_NAME / "owner"
    return owner_file.read_text(encoding="utf-8") if owner_file.exists() else ""


def seed_calls(shell_env: ShellEnv) -> list[str]:
    return [call for call in shell_env.fake_calls() if SEED_CALL_MARK in call]


# 신호는 이름으로 넘김: Windows에는 signal.SIGHUP이 없어 수집 때 평가하면 pytest 수집 전체가 멈춤 (Windows는 pytestmark로 건너뜀)
@pytest.mark.parametrize("signal_name", ["HUP", "INT", "TERM"])
def test_signal_while_seed_python_runs_is_unknown_and_keeps_files_and_lock(
    shell_env: ShellEnv, signal_name: str
) -> None:
    # 실제 신호: 터미널 끊김·Ctrl+C처럼 프로세스 그룹 전체에 보냄 → docker exec 클라이언트도 끝나지만
    # 컨테이너 안 Python이 끝났는지는 알 수 없음 → 결과 불명, 실행 폴더·로그·잠금·컨테이너 폴더 모두 보존
    write_seed_docker(shell_env)
    run_dir = make_run_dir(shell_env)
    started_file = shell_env.root / SEED_STARTED_FILE
    driver = write_driver(shell_env, APPLY_SETUP + "IS_CONTAINER_DIR_CREATED=1\nrun_apply\necho REACHED")

    process = subprocess.Popen(
        [BASH, "--noprofile", "--norc", str(driver)],
        env={**shell_env.env(), **apply_env(shell_env, run_dir, "hang")},
        cwd=shell_env.root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        deadline = time.monotonic() + SHELL_TIMEOUT_SECONDS
        while not started_file.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert started_file.exists(), "가짜 seed 실행이 시작되지 않음"
        os.killpg(process.pid, getattr(signal, f"SIG{signal_name}"))
        stdout, _ = process.communicate(timeout=SHELL_TIMEOUT_SECONDS)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()

    status_text = (run_dir / "status").read_text(encoding="utf-8")
    assert process.returncode == 6
    assert "REACHED" not in stdout
    assert UNKNOWN_RESULT_TEXT in stdout
    assert CLEANUP_HELD_TEXT in stdout
    assert (run_dir / "apply.log").exists()
    assert f"INTERRUPTED_DURING_APPLYING_BY_{signal_name}" in status_text
    assert "FINISHED:6" in status_text
    assert f"run_id={RUN_ID}" in lock_owner_text(shell_env)  # 잠금 유지
    assert len(seed_calls(shell_env)) == 1
    assert not any(" rm " in call for call in shell_env.fake_calls())  # 컨테이너 폴더 삭제 시도 없음


def test_signal_in_applying_after_python_returned_is_unknown_and_keeps_run_dir(shell_env: ShellEnv) -> None:
    # docker exec가 정상 종료(Python 종료 확인)한 직후, 판정 전에 신호 → 저장됐을 수 있으므로 "저장 안 함"이 아니라 결과 불명
    write_seed_docker(shell_env)
    run_dir = make_run_dir(shell_env)

    result = source_and_run(
        shell_env,
        APPLY_SETUP
        + 'eval "original_$(declare -f run_seed_logged)"\n'
        + 'run_seed_logged() { original_run_seed_logged "$@"; kill -TERM $$; }\n'
        + "run_apply\necho REACHED",
        extra_env=apply_env(shell_env, run_dir, "commit"),
    )

    assert result.returncode == 6
    assert "REACHED" not in result.stdout
    assert UNKNOWN_RESULT_TEXT in result.stdout
    assert "DB에 쓰기 전" not in result.stdout
    assert (run_dir / "apply.log").read_text(encoding="utf-8") == COMMITTED_LOG_LINES  # 조사용 로그 보존
    assert "INTERRUPTED_DURING_APPLYING_BY_TERM" in (run_dir / "status").read_text(encoding="utf-8")
    assert not (shell_env.project_dir / LOCK_NAME).exists()  # Python 종료가 확인돼 내 잠금은 해제


def test_signal_in_applying_before_python_starts_is_unknown(shell_env: ShellEnv) -> None:
    run_dir = make_run_dir(shell_env)

    result = source_and_run(
        shell_env,
        APPLY_SETUP + 'write_status "APPLYING"\nIS_PYTHON_RUNNING=0\nkill -TERM $$\necho REACHED',
        extra_env=apply_env(shell_env, run_dir, "commit"),
    )

    assert result.returncode == 6
    assert UNKNOWN_RESULT_TEXT in result.stdout
    assert run_dir.exists()
    assert seed_calls(shell_env) == []


def test_signal_in_judging_after_result_judged_is_unknown(shell_env: ShellEnv) -> None:
    write_seed_docker(shell_env)
    run_dir = make_run_dir(shell_env)

    result = source_and_run(
        shell_env,
        APPLY_SETUP
        + 'eval "original_$(declare -f judge_apply_result)"\n'
        + 'judge_apply_result() { original_judge_apply_result "$@"; kill -INT $$; }\n'
        + "run_apply\necho REACHED",
        extra_env=apply_env(shell_env, run_dir, "commit"),
    )

    assert result.returncode == 6  # 판정이 "성공"이었어도 판정 단계 중단이면 확정하지 않음
    assert "중단 직전 판정: 저장 성공" in result.stdout
    assert (run_dir / "apply.log").exists()
    assert "INTERRUPTED_DURING_JUDGING_BY_INT" in (run_dir / "status").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("stage", "is_python_running", "expected_code", "is_everything_kept"),
    [
        ("PRECHECK", 0, 1, False),
        ("APPLY_RECHECK", 0, 1, False),
        ("AWAITING_APPLY", 0, 3, False),
        ("DRY_RUN", 0, 1, False),
        ("DRY_RUN", 1, 2, True),
    ],
)
def test_signal_before_save_keeps_existing_codes(
    shell_env: ShellEnv, stage: str, is_python_running: int, expected_code: int, is_everything_kept: bool
) -> None:
    run_dir = make_run_dir(shell_env)

    result = source_and_run(
        shell_env,
        APPLY_SETUP + f'write_status "{stage}"\nIS_PYTHON_RUNNING={is_python_running}\nkill -TERM $$\necho REACHED',
        extra_env=apply_env(shell_env, run_dir, "commit"),
    )

    assert result.returncode == expected_code
    assert UNKNOWN_RESULT_TEXT not in result.stdout
    assert run_dir.exists() is is_everything_kept
    assert (shell_env.project_dir / LOCK_NAME).exists() is is_everything_kept


@pytest.mark.parametrize(("seed_mode", "expected_running"), [("commit", 0), ("abort", 0), ("killed", 1)])
def test_exec_client_killed_leaves_python_exit_unconfirmed(
    shell_env: ShellEnv, seed_mode: str, expected_running: int
) -> None:
    # docker exec 클라이언트가 신호로 죽으면(128 이상) 컨테이너 안 Python 종료를 확인할 수 없음
    write_seed_docker(shell_env)
    run_dir = make_run_dir(shell_env)

    result = source_and_run(
        shell_env,
        APPLY_SETUP.replace("trap 'on_exit' EXIT\n", "")
        + 'run_seed_logged "$TEST_RUN_DIR/apply.log"\necho "running=$IS_PYTHON_RUNNING status=$PYTHON_STATUS"',
        extra_env=apply_env(shell_env, run_dir, seed_mode),
    )

    assert f"running={expected_running} " in result.stdout


@pytest.mark.parametrize(
    ("seed_mode", "expected_code", "expected_text", "is_run_dir_kept", "is_lock_kept"),
    [
        ("commit", 0, "저장 성공 (트랜잭션 커밋 확인)", False, False),
        ("abort", 4, "저장 실패 확정", False, False),
        ("killed", 6, UNKNOWN_RESULT_TEXT, True, True),
    ],
)
def test_apply_without_signal_keeps_result_and_cleanup_judged_separately(
    shell_env: ShellEnv,
    seed_mode: str,
    expected_code: int,
    expected_text: str,
    is_run_dir_kept: bool,
    is_lock_kept: bool,
) -> None:
    write_seed_docker(shell_env)
    run_dir = make_run_dir(shell_env)

    result = source_and_run(
        shell_env,
        APPLY_SETUP + 'run_apply\nexit "$FINAL_CODE"',
        extra_env=apply_env(shell_env, run_dir, seed_mode),
    )

    assert result.returncode == expected_code
    assert f"DB 결과   : {expected_text}" in result.stdout
    assert run_dir.exists() is is_run_dir_kept
    assert (shell_env.project_dir / LOCK_NAME).exists() is is_lock_kept


def test_unknown_result_guide_requires_checks_before_any_rerun(shell_env: ShellEnv) -> None:
    result = source_and_run(
        shell_env,
        f'RUN_DIR="{shell_env.project_dir}/seed_foods_run_{RUN_ID}"\n'
        f'PROJECT_DIR_REAL="{shell_env.project_dir}"\n'
        "unknown_result_guide_text",
    )
    guide = result.stdout

    assert "바로 다시 실행하지 마세요" in guide
    for required_check in ("status", "apply.log", "docker compose top fastapi", "foods 테이블"):
        assert required_check in guide
    assert "dry-run이 통과해도 이전 실행이 저장됐는지는 알 수 없어요" in guide
    rerun_line = next(line for line in guide.splitlines() if "seed_foods_remote.sh" in line)
    assert "확인" in rerun_line and "저장되지 않은 것" in rerun_line  # 확인 뒤 조건부로만 재실행
    assert "등록/갱신/그대로" not in guide  # 다시 실행해서 확인하라는 안내 없음


# ---------- docker exec 종료 근거: 종료 코드만으로 컨테이너 안 Python 종료를 단정하지 않음 ----------

TARGET_DB_LINE: Final = f"{LOG_PREFIX} [INFO] [ai_worker] {TARGET_DB_TEXT}"
COMMITTED_LINE: Final = f"{LOG_PREFIX} [INFO] [ai_worker] foods 트랜잭션 커밋 완료"
ABORTED_LINE: Final = f"{LOG_PREFIX} [ERROR] [ai_worker] foods 시드 중단 (저장 안 함):"
DATA_DATE_LINE: Final = f"{LOG_PREFIX} [INFO] [ai_worker] 데이터 기준일(data_date): 2026-09-29 (18행)"
DRY_RUN_OK_LINE: Final = f"{LOG_PREFIX} [INFO] [ai_worker] --dry-run: DB 충돌 없음, 저장하지 않음"
CONTAINER_RM_CALL: Final = f"docker compose exec -T fastapi rm -rf -- /tmp/seed_foods_run_{RUN_ID}"


def log_text(*lines: str) -> str:
    return "".join(f"{line}\n" for line in lines)


def write_scripted_docker(shell_env: ShellEnv) -> None:
    """seed 실행은 FAKE_SEED_OUTPUT을 출력하고 FAKE_SEED_EXIT로 끝남. 그 밖의 호출은 FAKE_OTHER_EXIT(기본 97)."""
    path = shell_env.fake_bin / "docker"
    path.write_text(
        "#!/bin/sh\n"
        'printf \'%s\\n\' "docker $*" >> "$FAKE_CALL_LOG"\n'
        'case "$*" in\n'
        f'  *{SEED_CALL_MARK}*) printf \'%s\' "$FAKE_SEED_OUTPUT"; exit "$FAKE_SEED_EXIT" ;;\n'
        "esac\n"
        f'exit "${{FAKE_OTHER_EXIT:-{FAKE_COMMAND_EXIT_CODE}}}"\n',
        encoding="utf-8",
    )
    path.chmod(0o755)


def scripted_env(
    run_dir: Path, seed_output: str, seed_exit: int, other_exit: int = FAKE_COMMAND_EXIT_CODE
) -> dict[str, str]:
    return {
        "TEST_RUN_DIR": str(run_dir),
        "TEST_CSV_NAME": VALID_CSV_NAME,
        "TEST_SHA256": VALID_SHA256,
        "FAKE_SEED_OUTPUT": seed_output,
        "FAKE_SEED_EXIT": str(seed_exit),
        "FAKE_OTHER_EXIT": str(other_exit),
    }


@pytest.mark.parametrize(
    ("mode_args", "seed_output", "seed_exit", "expected_running"),
    [
        # 근거 있음: 종료 코드와 맞는 Python 마지막 표지 줄
        ("", log_text(TARGET_DB_LINE, COMMITTED_LINE), 0, 0),
        ("", log_text(TARGET_DB_LINE, ABORTED_LINE, "- CSV 오류"), 1, 0),
        ("--dry-run", log_text(TARGET_DB_LINE, DATA_DATE_LINE, DRY_RUN_OK_LINE), 0, 0),
        ("--dry-run", log_text(TARGET_DB_LINE, ABORTED_LINE, "- DB 충돌"), 1, 0),
        # 근거 없음: Docker CLI·통신 오류와 Python 오류를 종료 코드로 구분할 수 없음
        ("", 'service "fastapi" is not running\n', 1, 1),
        ("", "", 125, 1),
        ("", "", 126, 1),
        ("", "", 127, 1),
        ("", log_text(TARGET_DB_LINE), 0, 1),  # 종료 0인데 끝 표지 없음
        ("", log_text(TARGET_DB_LINE, "Traceback (most recent call last):"), 1, 1),
        ("", log_text(TARGET_DB_LINE, COMMITTED_LINE), 1, 1),  # 커밋 뒤 오류: 프로세스 종료 근거 없음
        ("", log_text(TARGET_DB_LINE, ABORTED_LINE), 0, 1),  # 중단 표지 + 종료 0은 모순
        ("--dry-run", log_text(TARGET_DB_LINE, COMMITTED_LINE), 0, 1),  # dry-run에 커밋 표지는 근거 아님
        ("", log_text(TARGET_DB_LINE, DRY_RUN_OK_LINE), 0, 1),  # 저장 로그에 dry-run 통과 줄은 근거 아님
        ("", log_text(TARGET_DB_LINE, COMMITTED_LINE), 137, 1),
        # 근거 없음: 표지가 상충하거나 중복이면 어느 줄이 마지막 상태인지 알 수 없음
        ("", log_text(TARGET_DB_LINE, COMMITTED_LINE, ABORTED_LINE), 0, 1),
        ("", log_text(TARGET_DB_LINE, ABORTED_LINE, COMMITTED_LINE), 1, 1),
        ("", log_text(TARGET_DB_LINE, COMMITTED_LINE, COMMITTED_LINE), 0, 1),
        ("", log_text(TARGET_DB_LINE, ABORTED_LINE, ABORTED_LINE), 1, 1),
        ("--dry-run", log_text(TARGET_DB_LINE, DRY_RUN_OK_LINE, ABORTED_LINE), 0, 1),
        ("--dry-run", log_text(TARGET_DB_LINE, DRY_RUN_OK_LINE, ABORTED_LINE), 1, 1),
        ("--dry-run", log_text(TARGET_DB_LINE, DRY_RUN_OK_LINE, DRY_RUN_OK_LINE), 0, 1),
    ],
)
def test_python_exit_needs_matching_final_log_line_not_only_exit_code(
    shell_env: ShellEnv, mode_args: str, seed_output: str, seed_exit: int, expected_running: int
) -> None:
    write_scripted_docker(shell_env)
    run_dir = make_run_dir(shell_env)

    result = source_and_run(
        shell_env,
        APPLY_SETUP.replace("trap 'on_exit' EXIT\n", "")
        + f'run_seed_logged "$TEST_RUN_DIR/seed.log" {mode_args}\n'
        + 'echo "running=$IS_PYTHON_RUNNING status=$PYTHON_STATUS"',
        extra_env=scripted_env(run_dir, seed_output, seed_exit),
    )

    assert f"running={expected_running} status={seed_exit}" in result.stdout


@pytest.mark.parametrize(
    "seed_exit_and_output",
    [
        (1, 'service "fastapi" is not running\n'),
        (125, ""),
        (126, ""),
        (127, ""),
        (0, ""),
        (0, log_text(TARGET_DB_LINE, COMMITTED_LINE, ABORTED_LINE)),  # 상충 표지
        (1, log_text(TARGET_DB_LINE, COMMITTED_LINE, ABORTED_LINE)),
        (0, log_text(TARGET_DB_LINE, COMMITTED_LINE, COMMITTED_LINE)),  # 중복 표지
        (1, log_text(TARGET_DB_LINE, ABORTED_LINE, ABORTED_LINE)),
    ],
)
def test_apply_with_uncertain_python_exit_holds_files_and_lock(
    shell_env: ShellEnv, seed_exit_and_output: tuple[int, str]
) -> None:
    seed_exit, seed_output = seed_exit_and_output
    write_scripted_docker(shell_env)
    run_dir = make_run_dir(shell_env)

    result = source_and_run(
        shell_env,
        APPLY_SETUP + 'IS_CONTAINER_DIR_CREATED=1\nrun_apply\nexit "$FINAL_CODE"',
        extra_env=scripted_env(run_dir, seed_output, seed_exit, other_exit=0),
    )

    assert result.returncode == 6
    assert CLEANUP_HELD_TEXT in result.stdout
    assert (run_dir / "apply.log").exists()
    assert f"run_id={RUN_ID}" in lock_owner_text(shell_env)
    assert CONTAINER_RM_CALL not in shell_env.fake_calls()


@pytest.mark.parametrize(
    ("seed_output", "seed_exit", "is_held"),
    [
        (log_text(TARGET_DB_LINE, ABORTED_LINE, "- CSV 오류"), 1, False),  # 정상적인 검증 실패: 정리 진행
        ('service "fastapi" is not running\n', 1, True),  # 근거 없음: 정리 보류
        (log_text(TARGET_DB_LINE, DATA_DATE_LINE, DRY_RUN_OK_LINE, ABORTED_LINE), 0, True),  # 상충: 통과로 보지 않음
    ],
)
def test_dry_run_failure_cleanup_depends_on_python_exit_evidence(
    shell_env: ShellEnv, seed_output: str, seed_exit: int, is_held: bool
) -> None:
    write_scripted_docker(shell_env)
    run_dir = make_run_dir(shell_env)

    result = source_and_run(
        shell_env,
        APPLY_SETUP + "IS_CONTAINER_DIR_CREATED=1\nrun_dry_run\necho REACHED",
        extra_env=scripted_env(run_dir, seed_output, seed_exit, other_exit=0),
    )

    assert result.returncode == 2
    assert "REACHED" not in result.stdout
    assert "DB 결과   : 저장 안 함" in result.stdout
    assert run_dir.exists() is is_held
    assert (shell_env.project_dir / LOCK_NAME).exists() is is_held
    assert (CONTAINER_RM_CALL in shell_env.fake_calls()) is not is_held


def write_failing_tee(shell_env: ShellEnv) -> None:
    """내용은 실제 tee로 그대로 남기되 종료 코드 1을 돌려주는 가짜 tee (기록 도중 오류를 흉내)."""
    path = shell_env.fake_bin / "tee"
    path.write_text('#!/bin/sh\n/usr/bin/tee "$@"\nexit 1\n', encoding="utf-8")
    path.chmod(0o755)


@pytest.mark.parametrize(
    ("mode_args", "seed_output", "seed_exit"),
    [
        ("", log_text(TARGET_DB_LINE, COMMITTED_LINE), 0),
        ("", log_text(TARGET_DB_LINE, ABORTED_LINE, "- CSV 오류"), 1),
        ("--dry-run", log_text(TARGET_DB_LINE, DATA_DATE_LINE, DRY_RUN_OK_LINE), 0),
    ],
)
def test_python_exit_evidence_needs_complete_log_when_tee_fails(
    shell_env: ShellEnv, mode_args: str, seed_output: str, seed_exit: int
) -> None:
    write_scripted_docker(shell_env)
    write_failing_tee(shell_env)
    run_dir = make_run_dir(shell_env)

    result = source_and_run(
        shell_env,
        APPLY_SETUP.replace("trap 'on_exit' EXIT\n", "")
        + f'run_seed_logged "$TEST_RUN_DIR/seed.log" {mode_args}\n'
        + 'echo "running=$IS_PYTHON_RUNNING status=$PYTHON_STATUS tee=$TEE_STATUS"',
        extra_env=scripted_env(run_dir, seed_output, seed_exit),
    )

    # 로그에 맞는 표지가 그대로 있어도 tee가 실패했으면 로그 완전성을 믿을 수 없어 종료 근거로 쓰지 않음
    assert f"running=1 status={seed_exit} tee=1" in result.stdout
    assert (run_dir / "seed.log").read_text(encoding="utf-8") == seed_output


def test_apply_with_tee_failure_holds_files_and_lock(shell_env: ShellEnv) -> None:
    write_scripted_docker(shell_env)
    write_failing_tee(shell_env)
    run_dir = make_run_dir(shell_env)

    result = source_and_run(
        shell_env,
        APPLY_SETUP + 'IS_CONTAINER_DIR_CREATED=1\nrun_apply\nexit "$FINAL_CODE"',
        extra_env=scripted_env(run_dir, log_text(TARGET_DB_LINE, COMMITTED_LINE), 0, other_exit=0),
    )

    assert result.returncode == 6
    assert CLEANUP_HELD_TEXT in result.stdout
    assert f"run_id={RUN_ID}" in lock_owner_text(shell_env)
    assert CONTAINER_RM_CALL not in shell_env.fake_calls()


# ---------- 표지 판정 (judge_apply_result만, apply.log 내용을 만들어 검증) ----------

OTHER_TARGET_DB_LINE: Final = TARGET_DB_LINE.replace("fake_db", "other_db")


@pytest.mark.parametrize(
    ("apply_lines", "python_status", "tee_status", "expected_code"),
    [
        pytest.param([TARGET_DB_LINE, COMMITTED_LINE], 0, 0, 0, id="commit-exit0"),
        pytest.param([TARGET_DB_LINE, COMMITTED_LINE, "Traceback"], 1, 0, 7, id="commit-exit1"),
        pytest.param([TARGET_DB_LINE, COMMITTED_LINE], 137, 0, 7, id="commit-exit137"),
        pytest.param([TARGET_DB_LINE, ABORTED_LINE, "- DB 충돌"], 1, 0, 4, id="abort-exit1"),
        pytest.param([TARGET_DB_LINE], 0, 0, 6, id="no-marker-exit0"),
        pytest.param([TARGET_DB_LINE, "Traceback"], 1, 0, 6, id="no-marker-exit1"),
        pytest.param([TARGET_DB_LINE, COMMITTED_LINE, ABORTED_LINE], 1, 0, 6, id="both-exit1"),
        pytest.param([TARGET_DB_LINE, COMMITTED_LINE, ABORTED_LINE], 0, 0, 6, id="both-exit0"),
        pytest.param([TARGET_DB_LINE, COMMITTED_LINE, COMMITTED_LINE], 0, 0, 6, id="commit-twice"),
        pytest.param([TARGET_DB_LINE, ABORTED_LINE, ABORTED_LINE], 1, 0, 6, id="abort-twice"),
        pytest.param([TARGET_DB_LINE, ABORTED_LINE], 0, 0, 6, id="abort-exit0"),
        pytest.param([TARGET_DB_LINE, COMMITTED_LINE + " (추가)"], 0, 0, 6, id="partial-suffix"),
        pytest.param([TARGET_DB_LINE, "x " + COMMITTED_LINE], 0, 0, 6, id="partial-prefix"),
        pytest.param([TARGET_DB_LINE, "foods 트랜잭션 커밋 완료"], 0, 0, 6, id="no-log-prefix"),
        pytest.param([TARGET_DB_LINE, COMMITTED_LINE.replace("[INFO]", "[ERROR]")], 0, 0, 6, id="wrong-level"),
        pytest.param([TARGET_DB_LINE, COMMITTED_LINE.replace("ai_worker", "app")], 0, 0, 6, id="other-logger"),
        pytest.param([TARGET_DB_LINE, ABORTED_LINE.replace("[ERROR]", "[INFO]")], 1, 0, 6, id="abort-wrong-level"),
        pytest.param([TARGET_DB_LINE, COMMITTED_LINE], 0, 1, 6, id="tee-failed"),
        pytest.param([TARGET_DB_LINE, COMMITTED_LINE], 0, "", 6, id="tee-unknown"),
        pytest.param([], 0, 0, 6, id="empty-log"),
        pytest.param(None, 0, 0, 6, id="missing-log"),
        pytest.param([OTHER_TARGET_DB_LINE, COMMITTED_LINE], 0, 0, 6, id="target-db-mismatch"),
        pytest.param([COMMITTED_LINE], 0, 0, 6, id="target-db-missing"),
    ],
)
def test_judge_apply_result_by_markers_and_exit_code(
    shell_env: ShellEnv,
    apply_lines: list[str] | None,
    python_status: int,
    tee_status: int | str,
    expected_code: int,
) -> None:
    run_dir = make_run_dir(shell_env)
    if apply_lines is not None:
        (run_dir / "apply.log").write_text(log_text(*apply_lines), encoding="utf-8")

    result = source_and_run(
        shell_env,
        f'RUN_DIR="{run_dir}"\nDRY_RUN_TARGET_DB="{TARGET_DB_TEXT}"\n'
        f'PYTHON_STATUS="{python_status}"\nTEE_STATUS="{tee_status}"\n'
        'judge_apply_result "$RUN_DIR/apply.log" >/dev/null\necho "code=$FINAL_CODE"',
    )

    assert result.stdout.splitlines() == [f"code={expected_code}"]


def test_judge_ignores_marker_lines_in_dry_run_log(shell_env: ShellEnv) -> None:
    run_dir = make_run_dir(shell_env)
    (run_dir / "dry_run.log").write_text(log_text(TARGET_DB_LINE, COMMITTED_LINE), encoding="utf-8")
    (run_dir / "apply.log").write_text(log_text(TARGET_DB_LINE), encoding="utf-8")

    result = source_and_run(
        shell_env,
        f'RUN_DIR="{run_dir}"\nDRY_RUN_TARGET_DB="{TARGET_DB_TEXT}"\nPYTHON_STATUS=0\nTEE_STATUS=0\n'
        'judge_apply_result "$RUN_DIR/apply.log" >/dev/null\necho "code=$FINAL_CODE"',
    )

    assert result.stdout.splitlines() == ["code=6"]


# ---------- 정리 대상: 이번 실행 것만 지우고, DB 결과와 정리 결과는 따로 ----------

SAVED_TEXT: Final = "저장 성공 (트랜잭션 커밋 확인)"


def run_cleanup_case(
    shell_env: ShellEnv, final_code: int, extra_body: str = "", other_exit: int = 0, is_container_dir_created: int = 1
) -> subprocess.CompletedProcess[str]:
    run_dir = shell_env.project_dir / f"seed_foods_run_{RUN_ID}"
    return source_and_run(
        shell_env,
        APPLY_SETUP
        + f'FINAL_CODE={final_code}\nDB_RESULT_TEXT="결과-{final_code}"\n'
        + f"IS_CONTAINER_DIR_CREATED={is_container_dir_created}\n{extra_body}\nexit 0",
        extra_env=scripted_env(run_dir, "", 0, other_exit=other_exit),
    )


@pytest.fixture
def cleanup_env(shell_env: ShellEnv) -> ShellEnv:
    """이번 실행 폴더 + 다른 실행 폴더 + 프로젝트의 다른 파일."""
    write_scripted_docker(shell_env)
    make_run_dir(shell_env)
    make_run_dir(shell_env, run_id=OTHER_RUN_ID, extra_files={"apply.log": "other run\n"})
    (shell_env.project_dir / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    return shell_env


def protected_snapshot(shell_env: ShellEnv) -> dict[str, tuple[int, int]]:
    """이번 실행 폴더·잠금을 뺀 프로젝트 폴더 상태."""
    own_names = (f"seed_foods_run_{RUN_ID}", LOCK_NAME)
    return {key: value for key, value in snapshot(shell_env.project_dir).items() if not key.startswith(own_names)}


def test_cleanup_removes_only_own_run_dir_container_dir_and_lock(cleanup_env: ShellEnv) -> None:
    before = protected_snapshot(cleanup_env)

    result = run_cleanup_case(cleanup_env, final_code=0)

    assert result.returncode == 0
    assert "정리 결과 : 완료" in result.stdout
    assert not (cleanup_env.project_dir / f"seed_foods_run_{RUN_ID}").exists()
    assert not (cleanup_env.project_dir / LOCK_NAME).exists()
    assert protected_snapshot(cleanup_env) == before  # 다른 실행 폴더·프로젝트 파일 그대로
    assert [call for call in cleanup_env.fake_calls() if " rm " in call] == [CONTAINER_RM_CALL]


def test_cleanup_skips_container_dir_not_created_by_this_run(cleanup_env: ShellEnv) -> None:
    result = run_cleanup_case(cleanup_env, final_code=0, is_container_dir_created=0)

    assert result.returncode == 0
    assert cleanup_env.fake_calls() == []


def test_cleanup_refuses_container_path_outside_run_id_format(cleanup_env: ShellEnv) -> None:
    result = run_cleanup_case(cleanup_env, final_code=0, extra_body='CONTAINER_RUN_DIR="/tmp/other"')

    assert result.returncode == 5  # 저장 성공 + 정리 실패
    assert "DB 결과   : 결과-0" in result.stdout
    assert cleanup_env.fake_calls() == []


def test_cleanup_failure_changes_only_saved_code_and_keeps_db_result(cleanup_env: ShellEnv) -> None:
    saved = run_cleanup_case(cleanup_env, final_code=0, other_exit=FAKE_COMMAND_EXIT_CODE)

    assert saved.returncode == 5
    assert "DB 결과   : 결과-0" in saved.stdout
    assert "정리 결과 : 일부 실패" in saved.stdout
    assert not (cleanup_env.project_dir / LOCK_NAME).exists()  # 나머지 정리는 계속


def test_cleanup_failure_keeps_save_failed_code(cleanup_env: ShellEnv) -> None:
    failed = run_cleanup_case(cleanup_env, final_code=4, other_exit=FAKE_COMMAND_EXIT_CODE)

    assert failed.returncode == 4
    assert "정리 결과 : 일부 실패" in failed.stdout


def test_cleanup_keeps_lock_taken_over_by_other_run(cleanup_env: ShellEnv) -> None:
    result = run_cleanup_case(
        cleanup_env, final_code=0, extra_body=f"printf 'run_id=%s\\n' {OTHER_RUN_ID} > \"$LOCK_DIR/owner\""
    )

    assert result.returncode == 5
    assert "DB 결과   : 결과-0" in result.stdout
    assert lock_owner_text(cleanup_env) == f"run_id={OTHER_RUN_ID}\n"


@pytest.mark.parametrize(("final_code", "extra_body"), [(6, ""), (0, "IS_TERMINAL_LOST=1"), (7, "IS_RUN_DIR_KEPT=1")])
def test_cleanup_keeps_own_run_dir_for_investigation(cleanup_env: ShellEnv, final_code: int, extra_body: str) -> None:
    result = run_cleanup_case(cleanup_env, final_code=final_code, extra_body=extra_body)

    assert result.returncode == final_code
    assert (cleanup_env.project_dir / f"seed_foods_run_{RUN_ID}" / "status").exists()
    assert not (cleanup_env.project_dir / LOCK_NAME).exists()
    assert CONTAINER_RM_CALL in cleanup_env.fake_calls()


# ---------- 인자 검증: 잘못된 인자는 docker 호출 없이 코드 1 ----------


@pytest.mark.parametrize("arg_count", [0, 1, 2, 3, 4, 5, 6, 8])
def test_missing_args_stop_without_touching_anything(shell_env: ShellEnv, arg_count: int) -> None:
    run_dir = make_run_dir(shell_env)
    args = [str(run_dir), VALID_CSV_NAME, VALID_SHA256, *MAC_INFO_ARGS, "extra"][:arg_count]
    before_tree = snapshot(shell_env.root)

    result = run_script(shell_env, *args)

    assert result.returncode == 1
    assert ARG_COUNT_TEXT in result.stdout
    assert snapshot(shell_env.root) == before_tree
    assert shell_env.fake_calls() == []


def test_missing_project_dir_stops_without_touching_anything(shell_env: ShellEnv) -> None:
    run_dir = make_run_dir(shell_env)
    before_tree = snapshot(shell_env.root)

    result = run_script(
        shell_env,
        str(run_dir),
        VALID_CSV_NAME,
        VALID_SHA256,
        *MAC_INFO_ARGS,
        extra_env={"SEED_PROJECT_DIR": str(shell_env.root / "nope")},
    )

    assert result.returncode == 1
    assert "프로젝트 폴더가 없어요" in result.stdout
    assert snapshot(shell_env.root) == before_tree
    assert shell_env.fake_calls() == []


@pytest.mark.parametrize(
    "run_dir_case",
    ["bad-run-id", "uppercase-id", "short-id", "other-prefix", "nested", "missing", "symlink", "regular-file"],
)
def test_invalid_run_dir_stops_before_lock_and_deletes_nothing(shell_env: ShellEnv, run_dir_case: str) -> None:
    project_dir = shell_env.project_dir
    real_dir = make_run_dir(shell_env, run_id=OTHER_RUN_ID)
    run_dir_paths = {
        "bad-run-id": project_dir / "seed_foods_run_bad",
        "uppercase-id": project_dir / "seed_foods_run_20261203_101500_ABC123",
        "short-id": project_dir / "seed_foods_run_20261203_101500_abc12",
        "other-prefix": project_dir / f"foods_run_{RUN_ID}",
        "nested": project_dir / "sub" / f"seed_foods_run_{RUN_ID}",
        "missing": project_dir / f"seed_foods_run_{RUN_ID}",
        "symlink": project_dir / f"seed_foods_run_{RUN_ID}",
        "regular-file": project_dir / f"seed_foods_run_{RUN_ID}",
    }
    run_dir = run_dir_paths[run_dir_case]
    if run_dir_case in ("bad-run-id", "uppercase-id", "short-id", "other-prefix", "nested"):
        (run_dir / "scripts").mkdir(parents=True)
    elif run_dir_case == "symlink":
        run_dir.symlink_to(real_dir)
    elif run_dir_case == "regular-file":
        run_dir.write_text("not a dir\n", encoding="utf-8")
    before_tree = snapshot(shell_env.root)

    result = run_script(shell_env, str(run_dir), VALID_CSV_NAME, VALID_SHA256, *MAC_INFO_ARGS)

    assert result.returncode == 1
    assert LOCK_STEP_TEXT not in result.stdout
    assert "정리 결과 : 지운 것 없음" in result.stdout
    assert snapshot(shell_env.root) == before_tree
    assert shell_env.fake_calls() == []


@pytest.mark.parametrize(
    ("csv_name", "sha256", "expected_text"),
    [
        ("foods_seed_2026112.csv", VALID_SHA256, "형식이어야 해요"),
        ("foods_seed_20261126.CSV", VALID_SHA256, "형식이어야 해요"),
        ("foods_seed_20261126.csv.bak", VALID_SHA256, "형식이어야 해요"),
        ("../foods_seed_20261126.csv", VALID_SHA256, "형식이어야 해요"),
        ("foods_seed_20260230.csv", VALID_SHA256, "날짜가 달력에 없어요"),
        ("foods_seed_20261301.csv", VALID_SHA256, "날짜가 달력에 없어요"),
        (VALID_CSV_NAME, "A" * 64, "64자리 소문자 16진수"),
        (VALID_CSV_NAME, "0" * 63, "64자리 소문자 16진수"),
        (VALID_CSV_NAME, "g" * 64, "64자리 소문자 16진수"),
        ("foods_seed_20261127.csv", VALID_SHA256, "필요한 파일이 없거나 링크예요"),
        # 검색용 파일 이름도 형식·날짜 검사는 통과해서 파일 확인까지 감
        ("foods_search_20261217_v2.csv", VALID_SHA256, "필요한 파일이 없거나 링크예요"),
        ("foods_search_20260230_v2.csv", VALID_SHA256, "날짜가 달력에 없어요"),
        ("foods_search_20261217_v.csv", VALID_SHA256, "형식이어야 해요"),
        ("foods_other_20261217.csv", VALID_SHA256, "형식이어야 해요"),
    ],
)
def test_invalid_csv_or_sha256_stops_without_docker_and_cleans_only_own_files(
    shell_env: ShellEnv, csv_name: str, sha256: str, expected_text: str
) -> None:
    run_dir = make_run_dir(shell_env)
    other_dir = make_run_dir(shell_env, run_id=OTHER_RUN_ID, extra_files={"apply.log": "other run\n"})
    before_other = snapshot(other_dir)

    result = run_script(shell_env, str(run_dir), csv_name, sha256, *MAC_INFO_ARGS)

    assert result.returncode == 1
    assert expected_text in result.stdout
    assert shell_env.fake_calls() == []
    assert not run_dir.exists()  # 소유를 확정한 이번 실행 폴더만 정리
    assert not (shell_env.project_dir / LOCK_NAME).exists()
    assert snapshot(other_dir) == before_other


def test_required_file_as_symlink_is_rejected(shell_env: ShellEnv) -> None:
    run_dir = make_run_dir(shell_env)
    outside_file = shell_env.root / "outside.py"
    outside_file.write_text("# outside\n", encoding="utf-8")
    (run_dir / "scripts" / "seed_foods.py").unlink()
    (run_dir / "scripts" / "seed_foods.py").symlink_to(outside_file)

    result = run_script(shell_env, str(run_dir), VALID_CSV_NAME, VALID_SHA256, *MAC_INFO_ARGS)

    assert result.returncode == 1
    assert "필요한 파일이 없거나 링크예요" in result.stdout
    assert outside_file.read_text(encoding="utf-8") == "# outside\n"  # 링크 대상은 건드리지 않음
    assert shell_env.fake_calls() == []


# ---------- M2: 실행 대상을 바꾸는 환경변수 경고·민감정보 가림 ----------

OVERRIDE_ENV_NAMES: Final = (
    "SEED_PROJECT_DIR",
    "COMPOSE_FILE",
    "COMPOSE_PROJECT_NAME",
    "DOCKER_HOST",
    "DOCKER_CONTEXT",
)
SUMMARY_SETUP: Final = (
    'PROJECT_DIR_REAL="$SEED_PROJECT_DIR"\n'
    'CSV_NAME="$TEST_CSV_NAME"\n'
    'EXPECTED_CSV_SHA256="$TEST_SHA256"\n'
    f'DRY_RUN_TARGET_DB="{TARGET_DB_TEXT}"\n'
    'DRY_RUN_DATA_DATE="2026-09-29 (18행)"\n'
    f'EXPECTED_SEED_SCRIPT_SHA256="{VALID_SEED_SCRIPT_SHA256}"\n'
    f'SOURCE_COMMIT="{VALID_COMMIT}"\nSOURCE_BRANCH="{VALID_BRANCH}"\nSOURCE_IN_DEVELOP="yes"\n'
)
SUMMARY_ENV: Final = {"TEST_CSV_NAME": VALID_CSV_NAME, "TEST_SHA256": VALID_SHA256}


def test_summary_warns_each_override_env_with_credentials_masked(shell_env: ShellEnv) -> None:
    override_env = {
        "COMPOSE_FILE": "/srv/rehearsal/a.yml:/srv/rehearsal/b.yml",
        "COMPOSE_PROJECT_NAME": "seed_rehearsal",
        # 사용자 이름은 임시 경로(pytest-of-<OS 계정>)와 겹치지 않는 값 (admin 계정에서 경로가 유출로 잡히던 문제)
        "DOCKER_HOST": "tcp://fakeSeedUser9:S3cretPw@10.0.0.5:2376",
        "DOCKER_CONTEXT": "remote-ctx",
    }
    other_secret_env = {"DB_PASSWORD": "TopSecretDbPw", "CLAUDE_API_KEY": "sk-fake-key-123", "ENV": "prod"}

    result = source_and_run(
        shell_env,
        SUMMARY_SETUP + "show_summary",
        extra_env={**SUMMARY_ENV, **override_env, **other_secret_env},
    )

    assert result.returncode == 0
    for name in OVERRIDE_ENV_NAMES:
        assert f"[경고] 환경변수 {name}=" in result.stdout
    assert f"환경변수 SEED_PROJECT_DIR={shell_env.project_dir}" in result.stdout
    assert "환경변수 COMPOSE_FILE=/srv/rehearsal/a.yml:/srv/rehearsal/b.yml" in result.stdout
    assert "환경변수 DOCKER_HOST=tcp://***@10.0.0.5:2376" in result.stdout
    # 가린 사용자 정보와 정해 둔 5개 밖의 환경변수는 이름·값 모두 출력하지 않음
    for leaked in ("S3cretPw", "fakeSeedUser9", "DB_PASSWORD", "TopSecretDbPw", "CLAUDE_API_KEY", "sk-fake-key-123"):
        assert leaked not in result.stdout + result.stderr
    # 경고만 하고 막지 않음 (요약은 끝까지 출력)
    assert result.stdout.rstrip().endswith("==================================")


@pytest.mark.parametrize(
    ("csv_name", "file_version"),
    [(VALID_CSV_NAME, "2026-11-26"), ("foods_search_20261217_v2.csv", "2026-12-17")],
)
def test_summary_shows_file_date_from_csv_name(shell_env: ShellEnv, csv_name: str, file_version: str) -> None:
    result = source_and_run(
        shell_env, SUMMARY_SETUP + "show_summary", extra_env={**SUMMARY_ENV, "TEST_CSV_NAME": csv_name}
    )

    assert f"파일 버전(파일명): {file_version}\n" in result.stdout


def test_summary_has_no_env_warning_when_override_env_unset(shell_env: ShellEnv) -> None:
    result = source_and_run(
        shell_env,
        SUMMARY_SETUP + "unset SEED_PROJECT_DIR\nshow_summary",
        extra_env=SUMMARY_ENV,
    )

    assert result.returncode == 0
    assert "환경변수" not in result.stdout
    assert "[경고]" not in result.stdout


def test_summary_warns_override_env_set_to_empty_value(shell_env: ShellEnv) -> None:
    result = source_and_run(
        shell_env,
        SUMMARY_SETUP + "show_summary",
        extra_env={**SUMMARY_ENV, "DOCKER_CONTEXT": ""},
    )

    assert "[경고] 환경변수 DOCKER_CONTEXT=(빈 값)" in result.stdout


@pytest.mark.parametrize(
    ("raw_value", "expected_masked"),
    [
        ("tcp://admin:S3cret@host:2376", "tcp://***@host:2376"),
        ("ssh://deploy@host", "ssh://***@host"),
        ("tcp://u:pa/ss@host", "tcp://***@host"),  # 비밀번호 안 '/'
        ("tcp://u:p@ss@host", "tcp://***@host"),  # 비밀번호 안 '@'
        ("admin:S3cret@host:2376", "***@host:2376"),  # scheme 없이 사용자 정보
        ("unix:///var/run/docker.sock", "unix:///var/run/docker.sock"),
        ("/srv/a.yml:/srv/b.yml", "/srv/a.yml:/srv/b.yml"),
        ("seed_rehearsal", "seed_rehearsal"),
        ("line1\n[경고] 가짜 줄", "line1?[경고] 가짜 줄"),  # 줄바꿈으로 요약 줄을 꾸밀 수 없음
        ("\x1b[31mred", "?[31mred"),  # 터미널 제어 문자
        ("", ""),
    ],
)
def test_mask_env_value_hides_url_credentials_and_control_chars(
    shell_env: ShellEnv, raw_value: str, expected_masked: str
) -> None:
    result = source_and_run(
        shell_env,
        'printf "[%s]\\n" "$(mask_env_value "$TEST_VALUE")"',
        extra_env={"TEST_VALUE": raw_value},
    )

    assert result.stdout == f"[{expected_masked}]\n"


# ---------- M3(서버 쪽): 맥이 넘긴 코드 정보 검증·표시, seed_foods.py 해시 비교 ----------

INJECTION_MARK: Final = "pwned"


@pytest.mark.parametrize(
    ("position", "bad_value", "expected_text"),
    [
        (3, "A" * 64, "seed_foods.py 기대 SHA-256은 64자리 소문자 16진수"),
        (3, "0" * 63, "seed_foods.py 기대 SHA-256은 64자리 소문자 16진수"),
        (3, "g" * 64, "seed_foods.py 기대 SHA-256은 64자리 소문자 16진수"),
        (4, "0123456", "커밋 해시는 40자리 소문자 16진수"),  # 짧은 해시는 받지 않음
        (4, VALID_COMMIT.upper(), "커밋 해시는 40자리 소문자 16진수"),
        (4, VALID_COMMIT + "0", "커밋 해시는 40자리 소문자 16진수"),
        (4, f"{VALID_COMMIT}\n", "커밋 해시는 40자리 소문자 16진수"),
        (5, f"$(touch {INJECTION_MARK})", "브랜치 이름 형식이 아니에요"),
        (5, f"`touch {INJECTION_MARK}`", "브랜치 이름 형식이 아니에요"),
        (5, f"main;touch {INJECTION_MARK}", "브랜치 이름 형식이 아니에요"),
        (5, "-x", "브랜치 이름 형식이 아니에요"),
        (5, "feature/../main", "브랜치 이름 형식이 아니에요"),
        (5, "feature/a b", "브랜치 이름 형식이 아니에요"),
        (5, "feature/a\nb", "브랜치 이름 형식이 아니에요"),
        (5, "feature/\x1b[31mred", "브랜치 이름 형식이 아니에요"),
        (5, "a" * 101, "브랜치 이름 형식이 아니에요"),
        (6, "true", "develop 포함 여부는 yes·no·unknown 중 하나"),
        (6, "YES", "develop 포함 여부는 yes·no·unknown 중 하나"),
        (6, "yes ", "develop 포함 여부는 yes·no·unknown 중 하나"),
    ],
)
def test_invalid_mac_info_args_stop_without_docker_or_shell_execution(
    shell_env: ShellEnv, position: int, bad_value: str, expected_text: str
) -> None:
    run_dir = make_run_dir(shell_env)
    other_dir = make_run_dir(shell_env, run_id=OTHER_RUN_ID, extra_files={"apply.log": "other run\n"})
    before_other = snapshot(other_dir)
    args = [str(run_dir), VALID_CSV_NAME, VALID_SHA256, *MAC_INFO_ARGS]
    args[position] = bad_value

    result = run_script(shell_env, *args)

    assert result.returncode == 1
    assert expected_text in result.stdout
    assert shell_env.fake_calls() == []
    assert not (shell_env.root / INJECTION_MARK).exists()  # 받은 문자열을 셸 명령으로 실행하지 않음
    assert bad_value not in result.stdout + result.stderr  # 잘못된 값은 그대로 출력하지 않음
    assert "\x1b" not in result.stdout + result.stderr
    assert not run_dir.exists()  # 소유를 확정한 이번 실행 폴더·잠금만 정리
    assert not (shell_env.project_dir / LOCK_NAME).exists()
    assert snapshot(other_dir) == before_other


@pytest.mark.parametrize("position", [3, 4, 5, 6])
def test_empty_mac_info_arg_stops_before_lock(shell_env: ShellEnv, position: int) -> None:
    run_dir = make_run_dir(shell_env)
    args = [str(run_dir), VALID_CSV_NAME, VALID_SHA256, *MAC_INFO_ARGS]
    args[position] = ""
    before_tree = snapshot(shell_env.root)

    result = run_script(shell_env, *args)

    assert result.returncode == 1
    assert ARG_COUNT_TEXT in result.stdout
    assert LOCK_STEP_TEXT not in result.stdout
    assert snapshot(shell_env.root) == before_tree
    assert shell_env.fake_calls() == []


@pytest.mark.parametrize(
    ("run_dir_name", "csv_name"),
    [
        ("seed_foods_run_\x1b[31mX\nfake", VALID_CSV_NAME),
        (f"seed_foods_run_{RUN_ID}", "foods_seed_\x1b[2J\n.csv"),
    ],
)
def test_error_messages_do_not_print_control_chars_from_args(
    shell_env: ShellEnv, run_dir_name: str, csv_name: str
) -> None:
    run_dir = shell_env.project_dir / run_dir_name
    if run_dir_name.endswith(RUN_ID):
        make_run_dir(shell_env)
    else:
        run_dir.mkdir()

    result = run_script(shell_env, str(run_dir), csv_name, VALID_SHA256, *MAC_INFO_ARGS)

    assert result.returncode == 1
    assert "\x1b" not in result.stdout + result.stderr
    assert "\nfake" not in result.stdout
    assert shell_env.fake_calls() == []


MAIN_WITHOUT_TERMINAL_CHECK: Final = (
    "trap 'on_signal HUP' HUP\ntrap 'on_signal INT' INT\ntrap 'on_signal TERM' TERM\ntrap 'on_exit' EXIT\n"
    # 터미널 확인만 통과시키고 나머지는 운영과 같은 main 순서로 실행
    "require_interactive_terminal() { :; }\n"
    'main "$TEST_RUN_DIR" "$TEST_CSV_NAME" "$TEST_SHA256" "$TEST_SEED_SHA256" "$TEST_COMMIT" "$TEST_BRANCH" yes\n'
)


def main_env(run_dir: Path, csv_sha256: str, seed_sha256: str) -> dict[str, str]:
    return {
        "TEST_RUN_DIR": str(run_dir),
        "TEST_CSV_NAME": VALID_CSV_NAME,
        "TEST_SHA256": csv_sha256,
        "TEST_SEED_SHA256": seed_sha256,
        "TEST_COMMIT": VALID_COMMIT,
        "TEST_BRANCH": VALID_BRANCH,
    }


def test_seed_script_hash_mismatch_stops_before_any_docker_call(shell_env: ShellEnv) -> None:
    run_dir = make_run_dir(shell_env)
    csv_sha256 = sha256_of(run_dir / VALID_CSV_NAME)

    result = source_and_run(shell_env, MAIN_WITHOUT_TERMINAL_CHECK, extra_env=main_env(run_dir, csv_sha256, "f" * 64))

    assert result.returncode == 1
    assert "EC2 사본 SHA-256 일치" in result.stdout  # CSV는 맞음
    assert "seed_foods.py SHA-256이 맥과 달라요" in result.stdout
    assert "5) fastapi 컨테이너 확인" not in result.stdout
    assert shell_env.fake_calls() == []  # docker를 한 번도 부르지 않음
    assert not run_dir.exists()
    assert not (shell_env.project_dir / LOCK_NAME).exists()


def test_seed_script_hash_match_continues_to_container_check(shell_env: ShellEnv) -> None:
    run_dir = make_run_dir(shell_env)
    csv_sha256 = sha256_of(run_dir / VALID_CSV_NAME)

    result = source_and_run(
        shell_env, MAIN_WITHOUT_TERMINAL_CHECK, extra_env=main_env(run_dir, csv_sha256, VALID_SEED_SCRIPT_SHA256)
    )

    # 가짜 docker는 실패하므로 컨테이너 확인에서 코드 1 (해시 비교는 통과했다는 확인용)
    assert result.returncode == 1
    assert "EC2 seed_foods.py SHA-256 일치 (맥과 같음)" in result.stdout
    assert "5) fastapi 컨테이너 확인" in result.stdout
    assert shell_env.fake_calls() != []


def write_container_hash_docker(shell_env: ShellEnv) -> None:
    """컨테이너 sha256sum 호출에 경로별 해시(FAKE_SHA_CSV·FAKE_SHA_SEED·FAKE_SHA_INIT)를 돌려주는 가짜 docker."""
    path = shell_env.fake_bin / "docker"
    path.write_text(
        "#!/bin/sh\n"
        'printf \'%s\\n\' "docker $*" >> "$FAKE_CALL_LOG"\n'
        'case "$*" in\n'
        "  *sha256sum*seed_foods.py) printf '%s  x\\n' \"$FAKE_SHA_SEED\" ;;\n"
        "  *sha256sum*__init__.py) printf '%s  x\\n' \"$FAKE_SHA_INIT\" ;;\n"
        "  *sha256sum*.csv) printf '%s  x\\n' \"$FAKE_SHA_CSV\" ;;\n"
        f"  *) exit {FAKE_COMMAND_EXIT_CODE} ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    path.chmod(0o755)


@pytest.mark.parametrize(
    ("container_seed_sha256", "expected_code", "expected_text"),
    [
        (VALID_SEED_SCRIPT_SHA256, 0, "복사 직후: 컨테이너 사본 SHA-256 일치"),
        ("e" * 64, 1, "복사 직후: 컨테이너 seed_foods.py가 EC2 사본과 달라요"),
    ],
)
def test_container_seed_script_hash_is_still_verified(
    shell_env: ShellEnv, container_seed_sha256: str, expected_code: int, expected_text: str
) -> None:
    write_container_hash_docker(shell_env)
    init_sha256 = hashlib.sha256(b"").hexdigest()

    result = source_and_run(
        shell_env,
        f'CSV_NAME="{VALID_CSV_NAME}"\nCONTAINER_RUN_DIR="/tmp/seed_foods_run_{RUN_ID}"\n'
        f'EXPECTED_CSV_SHA256="{VALID_SHA256}"\nEXPECTED_SEED_SCRIPT_SHA256="{VALID_SEED_SCRIPT_SHA256}"\n'
        f'HOST_SEED_SCRIPT_SHA256="{VALID_SEED_SCRIPT_SHA256}"\nHOST_INIT_SHA256="{init_sha256}"\n'
        'verify_container_files "복사 직후"',
        extra_env={
            "FAKE_SHA_CSV": VALID_SHA256,
            "FAKE_SHA_SEED": container_seed_sha256,
            "FAKE_SHA_INIT": init_sha256,
        },
    )

    assert result.returncode == expected_code
    assert expected_text in result.stdout


NOT_PROOF_OF_MERGE_TEXT: Final = "develop에 머지된 코드라고 단정하지 마세요"


@pytest.mark.parametrize(
    ("in_develop", "expected_line", "is_warned"),
    [
        ("yes", "develop 포함   : origin/develop에 포함됨 (맥의 마지막 fetch 기준)", False),
        ("no", "origin/develop에 포함되지 않은 커밋이에요 (맥의 마지막 fetch 기준)", True),
        ("unknown", "origin/develop 포함 여부를 확인하지 못했어요", True),
    ],
)
def test_summary_shows_code_info_without_claiming_merge(
    shell_env: ShellEnv, in_develop: str, expected_line: str, is_warned: bool
) -> None:
    result = source_and_run(
        shell_env,
        SUMMARY_SETUP + f'SOURCE_IN_DEVELOP="{in_develop}"\nunset SEED_PROJECT_DIR\nshow_summary',
        extra_env=SUMMARY_ENV,
    )

    assert result.returncode == 0
    assert f"코드 커밋      : {VALID_COMMIT} (브랜치 {VALID_BRANCH})" in result.stdout
    assert f"seed_foods.py   : SHA-256 {VALID_SEED_SCRIPT_SHA256} (맥·EC2 일치)" in result.stdout
    assert expected_line in result.stdout
    assert ("[경고]" in result.stdout) is is_warned  # 포함 안 됨·불명은 경고만 하고 막지 않음
    assert NOT_PROOF_OF_MERGE_TEXT in result.stdout  # 포함됨이어도 머지 확인은 사람 몫
    assert result.stdout.rstrip().endswith("==================================")


def test_error_message_keeps_project_dir_before_korean_text(shell_env: ShellEnv) -> None:
    # bash 3.2(UTF-8)는 "$변수에서"의 한글 첫 바이트를 변수 이름으로 읽어 값이 빠지고 UTF-8이 깨졌음 → ${변수}로 감쌈
    result = source_and_run(
        shell_env,
        f'PROJECT_DIR_REAL="{shell_env.project_dir}"\ncheck_container',
    )

    assert result.returncode == 1
    assert f"({shell_env.project_dir}에서 docker compose ps 확인)" in result.stdout


# ---------- L2: 저장 직전 컨테이너 ID·시작 시각 재확인 / S1: 컨테이너 폴더는 mkdir 결과로만 판단 ----------

CONTAINER_ID_A: Final = "a" * 64
CONTAINER_ID_B: Final = "b" * 64
STARTED_AT_1: Final = "2026-12-03T01:00:00.123456789Z"
STARTED_AT_2: Final = "2026-12-03T02:30:00.987654321Z"
CONTAINER_CHANGED_TEXT: Final = "재시작·재생성·재배포"


def write_container_docker(shell_env: ShellEnv) -> Path:
    """컨테이너 확인·복사용 가짜 docker. 컨테이너 ID·시작 시각은 state 폴더의 파일에서 읽어 테스트 중간에 바꿀 수 있음."""
    state_dir = shell_env.root / "docker_state"
    state_dir.mkdir()
    (state_dir / "id").write_text(f"{CONTAINER_ID_A}\n", encoding="utf-8")
    (state_dir / "started").write_text(f"{STARTED_AT_1}\n", encoding="utf-8")
    path = shell_env.fake_bin / "docker"
    path.write_text(
        "#!/bin/sh\n"
        'printf \'%s\\n\' "docker $*" >> "$FAKE_CALL_LOG"\n'
        f'STATE="{state_dir}"\n'
        'case "$*" in\n'
        '  "compose ps --status running --services") echo fastapi ;;\n'
        '  "compose ps -q fastapi") cat "$STATE/id" ;;\n'
        '  "inspect -f {{.State.StartedAt}} "*) [ -f "$STATE/started" ] && cat "$STATE/started" || exit 1 ;;\n'
        '  *"sh -c"*/app/scripts) echo ABSENT ;;\n'
        '  *"sh -c"*) echo "${FAKE_RUN_DIR_ANSWER:-ABSENT}" ;;\n'
        '  "compose exec -T fastapi mkdir -- /tmp/seed_foods_run_"*) exit "${FAKE_MKDIR_EXIT:-0}" ;;\n'
        '  "compose cp "*) exit "${FAKE_CP_EXIT:-0}" ;;\n'
        "  *) exit 0 ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    path.chmod(0o755)
    return state_dir


RECHECK_BODY: Final = (
    # 사본 해시 재확인은 다른 테스트에서 검증 → 여기서는 호출 여부만 표시
    'verify_container_files() { echo "VERIFIED $1"; }\n'
    "check_container\n"
    'echo "recorded=$CONTAINER_ID/$CONTAINER_STARTED_AT"\n'
    'if [ -n "$CHANGE_ID" ]; then printf "%s\\n" "$CHANGE_ID" > "$STATE_DIR/id"; fi\n'
    'if [ -n "$CHANGE_STARTED" ]; then printf "%s\\n" "$CHANGE_STARTED" > "$STATE_DIR/started"; fi\n'
    'if [ -n "$REMOVE_STARTED" ]; then rm -f "$STATE_DIR/started"; fi\n'
    "recheck_before_apply\n"
    "echo RECHECK_PASSED\n"
)


def test_container_start_time_is_recorded_and_same_container_passes_recheck(shell_env: ShellEnv) -> None:
    state_dir = write_container_docker(shell_env)

    result = source_and_run(
        shell_env,
        f'CONTAINER_RUN_DIR="/tmp/seed_foods_run_{RUN_ID}"\n' + RECHECK_BODY,
        extra_env={"STATE_DIR": str(state_dir)},
    )

    assert result.returncode == 0
    assert f"recorded={CONTAINER_ID_A}/{STARTED_AT_1}" in result.stdout
    assert "VERIFIED 저장 직전" in result.stdout
    assert "RECHECK_PASSED" in result.stdout
    assert f"docker inspect -f {{{{.State.StartedAt}}}} {CONTAINER_ID_A}" in shell_env.fake_calls()


@pytest.mark.parametrize(
    "change_env",
    [
        pytest.param({"CHANGE_STARTED": STARTED_AT_2}, id="restart-same-id"),
        pytest.param({"CHANGE_ID": CONTAINER_ID_B}, id="recreate-new-id"),
        pytest.param({"CHANGE_ID": CONTAINER_ID_B, "CHANGE_STARTED": STARTED_AT_2}, id="redeploy"),
        pytest.param({"CHANGE_ID": "\n"}, id="container-gone"),
        pytest.param({"REMOVE_STARTED": "1"}, id="start-time-unreadable"),
    ],
)
def test_changed_container_before_apply_stops_saving(shell_env: ShellEnv, change_env: dict[str, str]) -> None:
    state_dir = write_container_docker(shell_env)

    result = source_and_run(
        shell_env,
        f'CONTAINER_RUN_DIR="/tmp/seed_foods_run_{RUN_ID}"\n' + RECHECK_BODY,
        extra_env={"STATE_DIR": str(state_dir), **change_env},
    )

    assert result.returncode == 1
    assert CONTAINER_CHANGED_TEXT in result.stdout
    assert "VERIFIED" not in result.stdout
    assert "RECHECK_PASSED" not in result.stdout
    assert not any(SEED_CALL_MARK in call for call in shell_env.fake_calls())


@pytest.mark.parametrize("started_value", ["", "not-a-time"])
def test_unreadable_start_time_stops_container_check(shell_env: ShellEnv, started_value: str) -> None:
    state_dir = write_container_docker(shell_env)
    (state_dir / "started").write_text(f"{started_value}\n", encoding="utf-8")

    result = source_and_run(
        shell_env,
        f'CONTAINER_RUN_DIR="/tmp/seed_foods_run_{RUN_ID}"\ncheck_container\necho CHECKED',
    )

    assert result.returncode == 1
    assert "시작 시각을 확인할 수 없어요" in result.stdout
    assert "CHECKED" not in result.stdout


COPY_BODY: Final = APPLY_SETUP + "check_container\ncopy_into_container\necho COPIED\n"
RUN_DIR_ABSENT_CHECK: Final = (
    f'sh -c if [ -e "$1" ] || [ -L "$1" ]; then echo PRESENT; else echo ABSENT; fi sh /tmp/seed_foods_run_{RUN_ID}'
)


def test_container_run_dir_is_judged_only_by_atomic_mkdir(shell_env: ShellEnv) -> None:
    write_container_docker(shell_env)
    run_dir = make_run_dir(shell_env)

    result = source_and_run(shell_env, COPY_BODY, extra_env=scripted_env(run_dir, "", 0))

    assert "COPIED" in result.stdout
    calls = shell_env.fake_calls()
    # 사전 존재 확인 없이 mkdir(-p 없음) 한 번으로 "이번 실행이 만든 폴더"를 정함 (확인~생성 사이 경쟁 없음)
    assert not any(call.endswith(RUN_DIR_ABSENT_CHECK) for call in calls)
    assert f"docker compose exec -T fastapi mkdir -- /tmp/seed_foods_run_{RUN_ID}" in calls
    assert CONTAINER_RM_CALL in calls  # 이번 실행이 만든 폴더는 정리


@pytest.mark.parametrize("mkdir_exit", [1, 125])
def test_existing_or_unknown_container_run_dir_is_never_deleted(shell_env: ShellEnv, mkdir_exit: int) -> None:
    # 1: 폴더가 이미 있음(mkdir 실패) / 125: Docker 오류로 생성 여부 불명 → 둘 다 이번 실행 것이 아니므로 지우지 않음
    write_container_docker(shell_env)
    run_dir = make_run_dir(shell_env)

    result = source_and_run(
        shell_env,
        COPY_BODY,
        extra_env={
            **scripted_env(run_dir, "", 0),
            "FAKE_MKDIR_EXIT": str(mkdir_exit),
            "FAKE_RUN_DIR_ANSWER": "PRESENT",
        },
    )

    assert result.returncode == 1
    assert "컨테이너 실행 폴더 생성 실패" in result.stdout
    assert "COPIED" not in result.stdout
    assert not any("rm -rf" in call for call in shell_env.fake_calls())
    assert not run_dir.exists()  # EC2 쪽 이번 실행 폴더·잠금은 기존대로 정리
    assert not (shell_env.project_dir / LOCK_NAME).exists()


def test_copy_failure_after_mkdir_cleans_only_created_container_dir(shell_env: ShellEnv) -> None:
    write_container_docker(shell_env)
    run_dir = make_run_dir(shell_env)

    result = source_and_run(shell_env, COPY_BODY, extra_env={**scripted_env(run_dir, "", 0), "FAKE_CP_EXIT": "1"})

    assert result.returncode == 1
    rm_calls = [call for call in shell_env.fake_calls() if "rm -rf" in call]
    assert rm_calls == [CONTAINER_RM_CALL]


# ---------- M1: 질문 전에 미리 친 입력은 승인으로 쓰지 않음 (가짜 터미널 PTY로 검증) ----------

PROMPT_TEXT: Final = "APPLY를 입력하세요"
DISCARDED_TEXT: Final = "질문 전에 입력된 내용은 승인으로 쓰지 않고 버렸어요"
APPROVAL_BODY: Final = (
    "before_tty=$(stty -g </dev/tty)\n"
    "echo READY\n"
    'sleep "${DRY_RUN_SECONDS:-1}"\n'  # dry-run이 도는 동안 (이때 친 입력은 터미널 입력 버퍼에 쌓임)
    "ask_approval\n"
    '[ "$(stty -g </dev/tty)" = "$before_tty" ] && echo TTY_RESTORED\n'
    "echo APPROVED\n"
)
PtyStep = tuple[str, bytes]


# 새 세션을 만들고 PTY 슬레이브를 제어 터미널(/dev/tty)로 잡은 뒤 bash 실행 (pytest가 스레드를 써도 안전하게 subprocess로 띄움)
PTY_LAUNCHER: Final = (
    "import fcntl, os, sys, termios\n"
    "os.setsid()\n"
    "fd = os.open(sys.argv[1], os.O_RDWR)\n"
    "fcntl.ioctl(fd, termios.TIOCSCTTY, 0)\n"
    "for target in (0, 1, 2):\n"
    "    os.dup2(fd, target)\n"
    "os.execv(sys.argv[2], sys.argv[2:])\n"
)


def run_in_pty(
    shell_env: ShellEnv, body: str, steps: list[PtyStep], extra_env: dict[str, str] | None = None
) -> tuple[int, str]:
    """body를 가짜 터미널(제어 터미널 = PTY)에서 실행. steps: 출력에 '기다릴 문구'가 나오면 '보낼 입력'을 씀."""
    driver = write_driver(shell_env, body)
    master_fd, slave_fd = os.openpty()
    slave_name = os.ttyname(slave_fd)
    process = subprocess.Popen(
        [sys.executable, "-c", PTY_LAUNCHER, slave_name, BASH, "--noprofile", "--norc", str(driver)],
        env={**shell_env.env(), **(extra_env or {})},
        cwd=shell_env.root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    # 슬레이브는 자식이 끝날 때까지 열어 둠 (먼저 닫으면 자식이 열기 전에 마스터 읽기가 EIO로 끝남)
    output = b""
    pending = list(steps)
    deadline = time.monotonic() + SHELL_TIMEOUT_SECONDS
    try:
        while time.monotonic() < deadline:
            if pending and pending[0][0].encode() in output:
                os.write(master_fd, pending.pop(0)[1])
            ready, _, _ = select.select([master_fd], [], [], 0.1)
            if not ready:
                if process.poll() is not None:
                    break
                continue
            try:
                chunk = os.read(master_fd, 4096)
            except OSError:  # 자식이 끝나 PTY가 닫힘
                break
            if not chunk:
                break
            output += chunk
    finally:
        if process.poll() is None:
            process.kill()
        os.close(master_fd)
        os.close(slave_fd)
    return process.wait(timeout=SHELL_TIMEOUT_SECONDS), output.decode("utf-8", errors="replace")


@pytest.mark.parametrize(
    "pre_typed",
    [
        pytest.param(b"APPLY\n", id="full-line"),
        pytest.param(b"APP", id="partial-line"),  # 질문 뒤 'LY⏎'와 합쳐져 APPLY가 되면 안 됨
        pytest.param(b"APPLY\nAPPLY\n", id="two-lines"),
    ],
)
def test_input_typed_before_prompt_is_not_used_as_approval(shell_env: ShellEnv, pre_typed: bytes) -> None:
    after_prompt = b"LY\n" if pre_typed == b"APP" else b"no\n"

    code, output = run_in_pty(shell_env, APPROVAL_BODY, [("READY", pre_typed), (PROMPT_TEXT, after_prompt)])

    assert code == 3
    assert DISCARDED_TEXT in output
    assert "APPROVED" not in output


def test_apply_typed_after_prompt_is_approved_and_tty_mode_restored(shell_env: ShellEnv) -> None:
    code, output = run_in_pty(shell_env, APPROVAL_BODY, [(PROMPT_TEXT, b"APPLY\n")])

    assert code == 0
    assert "APPROVED" in output
    assert "TTY_RESTORED" in output  # 버퍼를 비운 뒤 터미널 설정(정규 모드·에코)을 원래대로 돌림
    assert DISCARDED_TEXT not in output  # 미리 친 입력이 없으면 안내도 없음


def test_pre_typed_apply_then_apply_after_prompt_is_approved(shell_env: ShellEnv) -> None:
    code, output = run_in_pty(shell_env, APPROVAL_BODY, [("READY", b"APPLY\n"), (PROMPT_TEXT, b"APPLY\n")])

    assert code == 0
    assert DISCARDED_TEXT in output
    assert "APPROVED" in output


def test_tty_flush_failure_stops_without_approval(shell_env: ShellEnv) -> None:
    # stty가 실패하면 버퍼를 비웠는지 알 수 없으므로 승인 질문 없이 저장하지 않음
    stty_path = shell_env.fake_bin / "stty"
    stty_path.write_text('#!/bin/sh\ncase "$1" in -g) exec /bin/stty -g ;; esac\nexit 1\n', encoding="utf-8")
    stty_path.chmod(0o755)

    code, output = run_in_pty(shell_env, APPROVAL_BODY, [(PROMPT_TEXT, b"APPLY\n")], extra_env={"DRY_RUN_SECONDS": "0"})

    assert code == 3
    assert "입력 버퍼를 비울 수 없어" in output
    assert PROMPT_TEXT not in output
    assert "APPROVED" not in output


# ---------- R10 후속: owner 없이 남은 빈 잠금 폴더의 수동 정리 안내 ----------

EMPTY_LOCK_GUIDE_TEXT: Final = "owner 파일이 없어요"


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0, reason="root는 쓰기 금지 폴더도 지울 수 있어 재현 안 됨"
)
def test_lock_cleanup_failure_after_owner_removed_guides_empty_lock(shell_env: ShellEnv) -> None:
    # 프로젝트 폴더가 쓰기 금지면 owner는 지워지고 잠금 폴더 rmdir만 실패함 (리허설 R10에서 확인)
    run_dir = make_run_dir(shell_env)

    try:
        result = source_and_run(
            shell_env,
            APPLY_SETUP + 'chmod 555 "$SEED_PROJECT_DIR"\nFINAL_CODE=0\nexit 0',
            extra_env={"TEST_RUN_DIR": str(run_dir), "TEST_CSV_NAME": VALID_CSV_NAME, "TEST_SHA256": VALID_SHA256},
        )
    finally:
        shell_env.project_dir.chmod(0o755)

    lock_dir = shell_env.project_dir / LOCK_NAME
    assert result.returncode == 5
    assert lock_dir.is_dir() and not any(lock_dir.iterdir())  # owner 없는 빈 잠금
    assert EMPTY_LOCK_GUIDE_TEXT in result.stdout
    assert "docker compose top fastapi" in result.stdout  # 진행 중인 시드가 없는지 먼저 확인
    assert f'rmdir -- "{lock_dir}"' in result.stdout  # 빈 폴더만 지우는 명령 (rm -rf 아님)


def test_existing_lock_without_owner_is_kept_and_guided(shell_env: ShellEnv) -> None:
    run_dir = make_run_dir(shell_env)
    lock_dir = shell_env.project_dir / LOCK_NAME
    lock_dir.mkdir()
    before_tree = snapshot(shell_env.root)

    result = run_script(shell_env, str(run_dir), VALID_CSV_NAME, VALID_SHA256, *MAC_INFO_ARGS)

    assert result.returncode == 1
    assert EMPTY_LOCK_GUIDE_TEXT in result.stdout
    assert "docker compose top fastapi" in result.stdout
    assert f'rmdir -- "{lock_dir}"' in result.stdout
    assert snapshot(shell_env.root) == before_tree  # 잠금·실행 폴더 그대로
    assert shell_env.fake_calls() == []


def test_no_variable_directly_followed_by_non_ascii() -> None:
    # bash 3.2(UTF-8)는 "$변수에서"의 한글 첫 바이트를 변수 이름으로 읽어 값이 빠지고 UTF-8이 깨짐 → ${변수}로 감싸야 함
    pattern = re.compile(rb"\$[A-Za-z_][A-Za-z0-9_]*[\x80-\xff]")
    lines = SERVER_SCRIPT.read_bytes().splitlines()
    offenders = [
        number for number, line in enumerate(lines, 1) if not line.lstrip().startswith(b"#") and pattern.search(line)
    ]
    assert offenders == []
