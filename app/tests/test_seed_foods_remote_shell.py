"""scripts/seed_foods_remote.sh(맥 쪽) 셸 테스트 (REQ-FOOD-002 운영 음식 시드).

임시 폴더에 Git 저장소를 새로 만들어 스크립트를 복사해 넣고, PATH 맨 앞의 가짜 ssh·scp로 실행함.
실제 네트워크·EC2·DB에 닿지 않음. 터미널이 필요한 경로는 가짜 터미널(PTY)에서 실행.
"""

import os
import re
import select
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pytest

from app.tests.test_seed_foods_shell import BASH, PTY_LAUNCHER, SERVER_SCRIPT, sha256_of

REPO_ROOT: Final = Path(__file__).resolve().parents[2]
REMOTE_SCRIPT: Final = REPO_ROOT / "scripts" / "seed_foods_remote.sh"
TIMEOUT_SECONDS: Final = 20
KEY_NAME: Final = "test_key.pem"
# 테스트 전용 가짜 키 파일 내용 (실제 키 형식·머리말 아님). 스크립트가 키 내용을 읽거나 출력하지 않는지 확인용
KEY_TEXT: Final = "TEST-ONLY-FAKE-SSH-KEY-CONTENT-NOT-A-REAL-KEY\nFAKE-KEY-LINE-2-FOR-OUTPUT-CHECK\n"
EC2_IP: Final = "192.0.2.1"  # TEST-NET (실제 서버 아님)
CSV_NAME: Final = "foods_seed_20261126.csv"
BRANCH: Final = "feature/test-seed"
REMOTE_HOME: Final = "/home/ubuntu"
SENT_FILES: Final = ("scripts/__init__.py", "scripts/seed_foods.py", "scripts/seed_foods_on_server.sh")
KEY_PROMPT: Final = "SSH 키 파일명"
RUN_ID_PATTERN: Final = r"[0-9]{8}_[0-9]{6}_[0-9a-f]{6}"

pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or shutil.which(BASH) is None or shutil.which("git") is None,
    reason="bash·git이 필요한 셸 스크립트 테스트",
)


@dataclass(frozen=True)
class RemoteEnv:
    """테스트 하나가 쓰는 격리 환경 (모두 tmp_path 아래)."""

    root: Path
    repo: Path
    home: Path
    fake_bin: Path
    call_log: Path
    csv_path: Path

    @property
    def script(self) -> Path:
        return self.repo / "scripts" / "seed_foods_remote.sh"

    def env(self, extra_env: dict[str, str] | None = None) -> dict[str, str]:
        # 바깥 환경(SSH_AUTH_SOCK, GIT_* 등)을 물려받지 않게 필요한 것만 새로 만듦
        return {
            "PATH": f"{self.fake_bin}{os.pathsep}/usr/bin{os.pathsep}/bin{os.pathsep}/usr/sbin{os.pathsep}/sbin",
            "HOME": str(self.home),
            "LANG": os.environ.get("LANG", "en_US.UTF-8"),
            "GIT_CONFIG_NOSYSTEM": "1",
            "FAKE_CALL_LOG": str(self.call_log),
            **(extra_env or {}),
        }

    def calls(self) -> list[str]:
        if not self.call_log.exists():
            return []
        return self.call_log.read_text(encoding="utf-8").splitlines()

    def git(self, *args: str) -> str:
        result = subprocess.run(
            ["git", "-c", "user.name=tester", "-c", "user.email=tester@example.com", *args],
            cwd=self.repo,
            env=self.env(),
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.strip()


FAKE_SSH: Final = r"""#!/bin/sh
if [ -t 0 ]; then stdin_tty=1; else stdin_tty=0; fi
printf 'ssh %s | stdin_tty=%s\n' "$*" "$stdin_tty" >> "$FAKE_CALL_LOG"
for arg in "$@"; do remote_command="$arg"; done
case "$remote_command" in
  'mkdir -- ~/project/seed_foods_run_'*'pwd -P')
    run_name=$(printf '%s' "$remote_command" | sed -E 's#^mkdir -- ~/project/(seed_foods_run_[^ ]+) .*#\1#')
    if [ "${FAKE_SSH_MKDIR_EXIT:-0}" = 0 ]; then printf '%s/project/%s\n' "$FAKE_REMOTE_HOME" "$run_name"; fi
    exit "${FAKE_SSH_MKDIR_EXIT:-0}" ;;
  'mkdir -- '*) exit "${FAKE_SSH_SUBDIR_EXIT:-0}" ;;
  'rm -rf -- '*) exit "${FAKE_SSH_RM_EXIT:-0}" ;;
  'bash '*)
    echo FAKE_SERVER_RUNNING
    if [ -n "$FAKE_SERVER_SLEEP" ]; then sleep "$FAKE_SERVER_SLEEP"; fi
    exit "${FAKE_SSH_SERVER_EXIT:-0}" ;;
esac
exit 99
"""

FAKE_SCP: Final = r"""#!/bin/sh
printf 'scp %s\n' "$*" >> "$FAKE_CALL_LOG"
count_file="$FAKE_CALL_LOG.scp_count"
count=$(( $(cat "$count_file" 2>/dev/null || echo 0) + 1 ))
echo "$count" > "$count_file"
if [ -n "$FAKE_SCP_SLEEP" ]; then echo FAKE_SCP_RUNNING; sleep "$FAKE_SCP_SLEEP"; fi
if [ "${FAKE_SCP_FAIL_ON:-0}" = "$count" ]; then exit 1; fi
exit 0
"""


@pytest.fixture
def remote_env(tmp_path: Path) -> RemoteEnv:
    repo = tmp_path / "repo"
    home = tmp_path / "home"
    fake_bin = tmp_path / "fake_bin"
    for directory in (repo / "scripts", home / ".ssh", fake_bin, tmp_path / "csv"):
        directory.mkdir(parents=True)
    (home / ".ssh" / KEY_NAME).write_text(KEY_TEXT, encoding="utf-8")
    (fake_bin / "ssh").write_text(FAKE_SSH, encoding="utf-8")
    (fake_bin / "scp").write_text(FAKE_SCP, encoding="utf-8")
    for fake in ("ssh", "scp"):
        (fake_bin / fake).chmod(0o755)
    (repo / "scripts" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "scripts" / "seed_foods.py").write_text("# seed module\n", encoding="utf-8")
    shutil.copy2(SERVER_SCRIPT, repo / "scripts" / "seed_foods_on_server.sh")
    shutil.copy2(REMOTE_SCRIPT, repo / "scripts" / "seed_foods_remote.sh")
    csv_path = tmp_path / "csv" / CSV_NAME
    csv_path.write_text("mfds_code,data_date\nD000001,2026-09-29\n", encoding="utf-8")
    env = RemoteEnv(tmp_path, repo, home, fake_bin, tmp_path / "calls.log", csv_path)
    env.git("init", "-q", "-b", BRANCH)
    env.git("add", ".")
    env.git("commit", "-q", "-m", "init")
    env.git("update-ref", "refs/remotes/origin/develop", "HEAD")
    return env


def run_in_pty(
    remote_env: RemoteEnv,
    answers: str,
    extra_env: dict[str, str] | None = None,
    signal_on: tuple[str, int] | None = None,
) -> tuple[int, str]:
    """가짜 터미널에서 맥 스크립트 실행. 첫 질문이 보이면 answers(줄마다 한 답)를 보냄. signal_on 문구가 보이면 신호."""
    master_fd, slave_fd = os.openpty()
    process = subprocess.Popen(
        [
            sys.executable,
            "-c",
            PTY_LAUNCHER,
            os.ttyname(slave_fd),
            BASH,
            "--noprofile",
            "--norc",
            str(remote_env.script),
        ],
        env=remote_env.env(extra_env),
        cwd=remote_env.root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    output = b""
    is_answered = False
    is_signaled = False
    deadline = time.monotonic() + TIMEOUT_SECONDS
    try:
        while time.monotonic() < deadline:
            if not is_answered and KEY_PROMPT.encode() in output:
                os.write(master_fd, answers.encode())
                is_answered = True
            if signal_on and not is_signaled and signal_on[0].encode() in output:
                os.killpg(process.pid, signal_on[1])
                is_signaled = True
            ready, _, _ = select.select([master_fd], [], [], 0.1)
            if not ready:
                if process.poll() is not None:
                    break
                continue
            try:
                chunk = os.read(master_fd, 4096)
            except OSError:
                break
            if not chunk:
                break
            output += chunk
    finally:
        if process.poll() is None:
            process.kill()
        os.close(master_fd)
        os.close(slave_fd)
    return process.wait(timeout=TIMEOUT_SECONDS), output.decode("utf-8", errors="replace")


def answers_for(key_name: str = KEY_NAME, ec2_ip: str = EC2_IP, csv_path: str | Path = "") -> str:
    return f"{key_name}\n{ec2_ip}\n{csv_path}\n"


def run_ok_inputs(remote_env: RemoteEnv, extra_env: dict[str, str] | None = None) -> tuple[int, str]:
    return run_in_pty(remote_env, answers_for(csv_path=remote_env.csv_path), extra_env=extra_env)


def ssh_calls(remote_env: RemoteEnv) -> list[str]:
    return [call for call in remote_env.calls() if call.startswith("ssh ")]


def scp_calls(remote_env: RemoteEnv) -> list[str]:
    return [call for call in remote_env.calls() if call.startswith("scp ")]


def created_run_dir(remote_env: RemoteEnv) -> str:
    match = re.search(rf"~/project/seed_foods_run_({RUN_ID_PATTERN}) ", "\n".join(ssh_calls(remote_env)))
    assert match, remote_env.calls()
    return f"{REMOTE_HOME}/project/seed_foods_run_{match.group(1)}"


BASE_ENV: Final = {"FAKE_REMOTE_HOME": REMOTE_HOME}


# ---------- H3: 터미널이 아니면 ssh 없이 코드 3 ----------


@pytest.mark.parametrize("stdin_text", [None, "APPLY\n"])
def test_non_terminal_stdin_stops_without_ssh(remote_env: RemoteEnv, stdin_text: str | None) -> None:
    result = subprocess.run(
        [BASH, "--noprofile", "--norc", str(remote_env.script)],
        env=remote_env.env(BASE_ENV),
        cwd=remote_env.root,
        input=stdin_text,
        stdin=subprocess.DEVNULL if stdin_text is None else None,
        capture_output=True,
        text=True,
        timeout=TIMEOUT_SECONDS,
        check=False,
        start_new_session=True,  # 제어 터미널 없음 (/dev/tty 못 엶)
    )

    assert result.returncode == 3
    assert "터미널에서 직접 실행" in result.stdout + result.stderr
    assert remote_env.calls() == []


# ---------- 입력 검증: ssh·scp 없이 코드 1 ----------


@pytest.mark.parametrize(
    ("case", "expected_text"),
    [
        ("empty-key", "SSH 키 파일명"),
        ("empty-ip", "EC2 IP"),
        ("empty-csv", "CSV 경로"),
        ("missing-key", "SSH 키 파일이 없어요"),
        ("key-with-slash", "SSH 키 파일명"),
        ("key-injection", "SSH 키 파일명"),
        ("ip-hostname", "EC2 IP"),
        ("ip-out-of-range", "EC2 IP"),
        ("ip-injection", "EC2 IP"),
        ("missing-csv", "CSV 파일이 없어요"),
        ("csv-dir", "CSV 파일이 없어요"),
        ("bad-name", "foods_seed_YYYYMMDD.csv"),
        ("bad-date", "날짜가 달력에 없어요"),
    ],
)
def test_invalid_inputs_stop_without_ssh_or_scp(remote_env: RemoteEnv, case: str, expected_text: str) -> None:
    csv_dir = remote_env.csv_path.parent
    bad_name = csv_dir / "foods_seed_2026-11-26.csv"
    bad_date = csv_dir / "foods_seed_20260230.csv"
    for path in (bad_name, bad_date):
        path.write_text("x\n", encoding="utf-8")
    (csv_dir / "foods_seed_20261127.csv").mkdir()
    answers = {
        "empty-key": answers_for(key_name="", csv_path=remote_env.csv_path),
        "empty-ip": answers_for(ec2_ip="", csv_path=remote_env.csv_path),
        "empty-csv": answers_for(csv_path=""),
        "missing-key": answers_for(key_name="nope.pem", csv_path=remote_env.csv_path),
        "key-with-slash": answers_for(key_name="../.ssh/test_key.pem", csv_path=remote_env.csv_path),
        "key-injection": answers_for(key_name="k.pem;touch pwned", csv_path=remote_env.csv_path),
        "ip-hostname": answers_for(ec2_ip="example.com", csv_path=remote_env.csv_path),
        "ip-out-of-range": answers_for(ec2_ip="192.0.2.256", csv_path=remote_env.csv_path),
        "ip-injection": answers_for(ec2_ip="192.0.2.1 -oProxyCommand=touch_pwned", csv_path=remote_env.csv_path),
        "missing-csv": answers_for(csv_path=csv_dir / "foods_seed_20261125.csv"),
        "csv-dir": answers_for(csv_path=csv_dir / "foods_seed_20261127.csv"),
        "bad-name": answers_for(csv_path=bad_name),
        "bad-date": answers_for(csv_path=bad_date),
    }[case]

    code, output = run_in_pty(remote_env, answers, extra_env=BASE_ENV)

    assert code == 1
    assert expected_text in output
    assert remote_env.calls() == []
    assert not (remote_env.root / "pwned").exists()


# ---------- M3: 보낼 파일 3개가 Git 추적 중이고 HEAD와 같아야 함 ----------


@pytest.mark.parametrize(
    "change",
    [
        "untracked",
        "untracked-not-committed",
        "modified",
        "staged",
        "deleted",
        "assume-unchanged",
        "skip-worktree",
        "server-script-modified",
    ],
)
def test_git_dirty_or_untracked_sent_file_stops_before_ssh(remote_env: RemoteEnv, change: str) -> None:
    seed_file = remote_env.repo / "scripts" / "seed_foods.py"
    if change == "untracked":
        remote_env.git("rm", "-q", "--cached", "scripts/seed_foods.py")
        remote_env.git("commit", "-q", "-m", "untrack")
    elif change == "untracked-not-committed":
        remote_env.git("rm", "-q", "--cached", "scripts/seed_foods.py")  # HEAD에는 있지만 추적 해제 예정
    elif change == "modified":
        seed_file.write_text("# changed\n", encoding="utf-8")
    elif change == "staged":
        seed_file.write_text("# changed\n", encoding="utf-8")
        remote_env.git("add", "scripts/seed_foods.py")
    elif change == "deleted":
        seed_file.unlink()
    elif change in ("assume-unchanged", "skip-worktree"):
        # git diff·status에는 안 보이게 숨긴 변경도 잡아야 함
        remote_env.git("update-index", f"--{change}", "scripts/seed_foods.py")
        seed_file.write_text("# hidden change\n", encoding="utf-8")
    elif change == "server-script-modified":
        server_copy = remote_env.repo / "scripts" / "seed_foods_on_server.sh"
        server_copy.write_text(server_copy.read_text(encoding="utf-8") + "# local edit\n", encoding="utf-8")

    code, output = run_ok_inputs(remote_env, BASE_ENV)

    assert code == 1
    assert "Git" in output
    assert remote_env.calls() == []


def test_not_a_git_repository_stops_before_ssh(remote_env: RemoteEnv) -> None:
    shutil.rmtree(remote_env.repo / ".git")

    code, output = run_ok_inputs(remote_env, BASE_ENV)

    assert code == 1
    assert "Git" in output
    assert remote_env.calls() == []


def test_branch_name_server_cannot_accept_stops_before_ssh(remote_env: RemoteEnv) -> None:
    remote_env.git("checkout", "-q", "-b", "feature/한글")

    code, output = run_ok_inputs(remote_env, BASE_ENV)

    assert code == 1
    assert "브랜치 이름" in output
    assert remote_env.calls() == []


# ---------- 정상 흐름: 원격 폴더 생성 → 필요한 파일만 scp → ssh -t로 서버 파일 직접 실행 ----------


def server_call(remote_env: RemoteEnv) -> str:
    calls = [call for call in ssh_calls(remote_env) if " bash " in call]
    assert len(calls) == 1, remote_env.calls()
    return calls[0]


def test_search_csv_name_is_accepted(remote_env: RemoteEnv) -> None:
    """검색용 음식 파일(foods_search_YYYYMMDD_v2.csv)도 같은 절차로 보냄."""
    search_csv = remote_env.csv_path.rename(remote_env.csv_path.with_name("foods_search_20261217_v2.csv"))

    code, output = run_in_pty(remote_env, answers_for(csv_path=search_csv), extra_env=BASE_ENV)

    assert code == 0, output
    assert "'foods_search_20261217_v2.csv'" in server_call(remote_env)


def test_normal_flow_sends_only_needed_files_and_runs_server_file_with_ssh_t(remote_env: RemoteEnv) -> None:
    code, output = run_ok_inputs(remote_env, BASE_ENV)

    assert code == 0, output
    run_dir = created_run_dir(remote_env)
    key_path = remote_env.home / ".ssh" / KEY_NAME
    commit = remote_env.git("rev-parse", "HEAD")
    calls = remote_env.calls()
    run_name = run_dir.rsplit("/", 1)[1]
    # 1) 원격 실행 폴더: mkdir(-p 없음)로 새로 만들고 홈을 펼친 절대 경로를 받음, 터미널 입력은 넘기지 않음
    assert calls[0] == (
        f"ssh -i {key_path} -- ubuntu@{EC2_IP} "
        f"mkdir -- ~/project/{run_name} && cd -- ~/project/{run_name} && pwd -P | stdin_tty=0"
    )
    assert calls[1] == f"ssh -i {key_path} -- ubuntu@{EC2_IP} mkdir -- '{run_dir}/scripts' | stdin_tty=0"
    # 2) 필요한 파일 4개만, 절대 경로로 전송
    assert scp_calls(remote_env) == [
        f"scp -i {key_path} -- {remote_env.repo}/scripts/__init__.py {remote_env.repo}/scripts/seed_foods.py "
        f"ubuntu@{EC2_IP}:{run_dir}/scripts/",
        f"scp -i {key_path} -- {remote_env.repo}/scripts/seed_foods_on_server.sh {remote_env.csv_path} "
        f"ubuntu@{EC2_IP}:{run_dir}/",
    ]
    # 3) 서버 파일을 경로로 직접 실행 (stdin 실행 금지), ssh -t(-tt 아님), 인자 7개 순서·형식
    expected_command = (
        f"bash '{run_dir}/seed_foods_on_server.sh' '{run_dir}' '{CSV_NAME}' "
        f"'{sha256_of(remote_env.csv_path)}' '{sha256_of(remote_env.repo / 'scripts' / 'seed_foods.py')}' "
        f"'{commit}' '{BRANCH}' 'yes'"
    )
    assert server_call(remote_env) == f"ssh -i {key_path} -t -- ubuntu@{EC2_IP} {expected_command} | stdin_tty=1"
    assert "-tt" not in server_call(remote_env)
    assert "bash -s" not in "\n".join(calls)
    assert len(commit) == 40
    # 서버를 부른 뒤에는 맥에서 원격 폴더를 지우지 않음
    assert not any("rm -rf" in call for call in calls)
    assert "저장 성공" in output


@pytest.mark.parametrize(("develop_state", "expected"), [("behind", "no"), ("missing", "unknown")])
def test_develop_inclusion_is_reported_not_judged(remote_env: RemoteEnv, develop_state: str, expected: str) -> None:
    if develop_state == "behind":
        (remote_env.repo / "README.md").write_text("new\n", encoding="utf-8")
        remote_env.git("add", "README.md")
        remote_env.git("commit", "-q", "-m", "local only")  # 보낼 파일은 그대로, HEAD만 develop보다 앞섬
    else:
        remote_env.git("update-ref", "-d", "refs/remotes/origin/develop")

    code, output = run_ok_inputs(remote_env, BASE_ENV)

    assert code == 0, output
    assert server_call(remote_env).endswith(f" '{BRANCH}' '{expected}' | stdin_tty=1")
    assert "단정하지 마세요" in output


def test_detached_head_is_sent_as_head(remote_env: RemoteEnv) -> None:
    remote_env.git("checkout", "-q", "--detach")

    code, output = run_ok_inputs(remote_env, BASE_ENV)

    assert code == 0, output
    assert server_call(remote_env).endswith(" 'HEAD' 'yes' | stdin_tty=1")


def test_csv_path_with_shell_characters_is_used_literally(remote_env: RemoteEnv) -> None:
    odd_dir = remote_env.root / "csv $(touch pwned) `id` ;x"
    odd_dir.mkdir()
    odd_csv = odd_dir / CSV_NAME
    shutil.copy2(remote_env.csv_path, odd_csv)

    code, output = run_in_pty(remote_env, answers_for(csv_path=odd_csv), extra_env=BASE_ENV)

    assert code == 0, output
    assert not (remote_env.root / "pwned").exists()
    assert str(odd_csv) in scp_calls(remote_env)[1]
    assert f"'{CSV_NAME}'" in server_call(remote_env)  # 서버에는 검증된 파일명만 넘김


def test_private_key_content_is_never_printed(remote_env: RemoteEnv) -> None:
    code, output = run_ok_inputs(remote_env, BASE_ENV)

    assert code == 0
    for key_line in KEY_TEXT.splitlines():
        assert key_line not in output


# ---------- 서버 종료 코드 해석 ----------


@pytest.mark.parametrize(
    ("server_exit", "expected_text"),
    [
        (0, "저장 성공"),
        (
            1,
            "코드 1: 저장 전 검사 실패 — 저장하지 않았어요",
        ),  # 저장 직전 재확인 실패도 코드 1 → DB 미접근으로 단정 안 함
        (2, "dry-run 실패"),
        (3, "승인하지 않음"),
        (4, "저장 실패 확정"),
        (5, "임시 파일 정리 실패"),
        (6, "저장 결과 불명"),
        (7, "이후 단계 오류"),
        (255, "연결이 끊겼어요"),
        (42, "알 수 없는 종료 코드"),
    ],
)
def test_server_exit_code_is_explained_and_returned(
    remote_env: RemoteEnv, server_exit: int, expected_text: str
) -> None:
    code, output = run_ok_inputs(remote_env, {**BASE_ENV, "FAKE_SSH_SERVER_EXIT": str(server_exit)})

    assert code == server_exit
    assert expected_text in output
    assert not any("rm -rf" in call for call in remote_env.calls())  # 부른 뒤에는 어떤 코드여도 지우지 않음
    if server_exit in (6, 255, 42):
        assert "바로 다시 실행하지 마세요" in output
        assert "status" in output
        # 서버가 저장·정리를 마친 뒤 끊기면 실행 폴더(status)가 이미 없을 수 있음 → 없다고 미실행으로 보지 않게
        assert "status 파일이 없어도 실행되지 않았다고 판단하지 마세요" in output


# ---------- 서버 호출 전 실패만 이번 원격 폴더 삭제 ----------


@pytest.mark.parametrize(
    ("failure_env", "is_removed"),
    [
        pytest.param({"FAKE_SCP_FAIL_ON": "1"}, True, id="first-scp-fails"),
        pytest.param({"FAKE_SCP_FAIL_ON": "2"}, True, id="second-scp-fails"),
        pytest.param({"FAKE_SSH_SUBDIR_EXIT": "1"}, True, id="scripts-subdir-fails"),
        pytest.param({"FAKE_SSH_MKDIR_EXIT": "1"}, False, id="run-dir-mkdir-fails"),  # 만들었는지 모름 → 안 지움
        pytest.param({"FAKE_SSH_MKDIR_EXIT": "255"}, False, id="run-dir-ssh-lost"),
    ],
)
def test_failure_before_server_call_removes_only_created_run_dir(
    remote_env: RemoteEnv, failure_env: dict[str, str], is_removed: bool
) -> None:
    code, output = run_ok_inputs(remote_env, {**BASE_ENV, **failure_env})

    assert code == 1
    assert not any(" bash " in call for call in ssh_calls(remote_env))
    rm_calls = [call for call in ssh_calls(remote_env) if "rm -rf" in call]
    if is_removed:
        run_dir = created_run_dir(remote_env)
        assert rm_calls == [
            f"ssh -i {remote_env.home / '.ssh' / KEY_NAME} -- ubuntu@{EC2_IP} rm -rf -- '{run_dir}' | stdin_tty=0"
        ]
    else:
        assert rm_calls == []
        assert "직접 확인" in output


def test_remote_cleanup_failure_before_server_call_shows_manual_command(remote_env: RemoteEnv) -> None:
    code, output = run_ok_inputs(remote_env, {**BASE_ENV, "FAKE_SCP_FAIL_ON": "1", "FAKE_SSH_RM_EXIT": "1"})

    assert code == 1
    assert "원격 실행 폴더 정리 실패" in output
    assert f"rm -rf -- '{created_run_dir(remote_env)}'" in output


# 신호는 이름으로 넘김: Windows에는 signal.SIGHUP이 없어 수집 때 평가하면 pytest 수집 전체가 멈춤 (Windows는 pytestmark로 건너뜀)
@pytest.mark.parametrize("signal_name", ["HUP", "INT", "TERM"])
def test_signal_during_upload_removes_created_run_dir(remote_env: RemoteEnv, signal_name: str) -> None:
    code, _ = run_in_pty(
        remote_env,
        answers_for(csv_path=remote_env.csv_path),
        extra_env={**BASE_ENV, "FAKE_SCP_SLEEP": "5"},
        signal_on=("FAKE_SCP_RUNNING", getattr(signal, f"SIG{signal_name}")),
    )

    assert code == 1
    assert not any(" bash " in call for call in ssh_calls(remote_env))
    assert any("rm -rf" in call for call in ssh_calls(remote_env))


@pytest.mark.parametrize("signal_name", ["HUP", "TERM"])
def test_signal_during_server_call_never_removes_remote_files(remote_env: RemoteEnv, signal_name: str) -> None:
    code, _ = run_in_pty(
        remote_env,
        answers_for(csv_path=remote_env.csv_path),
        extra_env={**BASE_ENV, "FAKE_SERVER_SLEEP": "5"},
        signal_on=("FAKE_SERVER_RUNNING", getattr(signal, f"SIG{signal_name}")),
    )

    assert code == 255  # 결과 불명: 서버 작업이 계속될 수 있음
    assert len([call for call in ssh_calls(remote_env) if " bash " in call]) == 1
    assert not any("rm -rf" in call for call in remote_env.calls())


def iter_remote_script_lines() -> Iterator[str]:
    yield from REMOTE_SCRIPT.read_text(encoding="utf-8").splitlines()


def test_remote_script_never_runs_server_script_via_stdin_or_tt() -> None:
    code_lines = [line for line in iter_remote_script_lines() if not line.lstrip().startswith("#")]
    code_text = "\n".join(code_lines)
    assert "bash -s" not in code_text
    assert "-tt" not in code_text
    assert "set -x" not in code_text


def test_no_variable_directly_followed_by_non_ascii() -> None:
    # bash 3.2(UTF-8)는 "$변수에서"의 한글 첫 바이트를 변수 이름으로 읽어 값이 빠지고 UTF-8이 깨짐 → ${변수}로 감싸야 함
    pattern = re.compile(rb"\$[A-Za-z_][A-Za-z0-9_]*[\x80-\xff]")
    lines = REMOTE_SCRIPT.read_bytes().splitlines()
    offenders = [
        number for number, line in enumerate(lines, 1) if not line.lstrip().startswith(b"#") and pattern.search(line)
    ]
    assert offenders == []
