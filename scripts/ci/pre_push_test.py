"""pre-push 훅: 백엔드 테스트를 돌리기 전에 MySQL, Redis가 떠 있는지 확인하고 테스트 DB 권한을 준비함."""

import os
import shutil
import socket
import subprocess
import sys

from app.core import config
from app.tests.conftest import TEST_DB_NAME

LOCAL_HOST = "localhost"
MYSQL_CONTAINER = "mysql"  # docker-compose.yml container_name


def is_port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


def reachable(host: str, port: int, local_port: int) -> tuple[str, int] | None:
    # .env는 컨테이너 이름(mysql, redis)과 컨테이너 안 포트일 때가 많아서, 안 닿으면 CI처럼 localhost + 노출 포트로 붙음
    for candidate in ((host, port), (LOCAL_HOST, local_port)):
        if is_port_open(*candidate):
            return candidate
    return None


def grant_test_db(user: str) -> None:
    """compose는 DB_USER에 DB_NAME 권한만 줌 → 테스트 DB 하나에만 권한을 더 줌 (scripts/ci/run_test.sh와 같은 목적)."""
    root_password = (config.model_extra or {}).get("db_root_password")
    if user == "root" or not root_password or shutil.which("docker") is None:
        return
    sql = f"GRANT ALL PRIVILEGES ON `{TEST_DB_NAME}`.* TO '{user}'@'%'; FLUSH PRIVILEGES;"
    result = subprocess.run(
        ["docker", "exec", "-e", "MYSQL_PWD", MYSQL_CONTAINER, "mysql", "-uroot", "-e", sql],
        env={**os.environ, "MYSQL_PWD": str(root_password)},  # 비밀번호를 명령줄에 안 남김
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print(f"⚠️ 테스트 DB 권한을 못 줌 ({MYSQL_CONTAINER} 컨테이너 확인): {result.stderr.strip()[:200]}")


def main() -> int:
    db_expose_port = int((config.model_extra or {}).get("db_expose_port") or config.DB_PORT)
    targets = {
        "MySQL": ("DB_HOST", "DB_PORT", config.DB_HOST, config.DB_PORT, db_expose_port),
        "Redis": ("REDIS_HOST", "REDIS_PORT", config.REDIS_HOST, config.REDIS_PORT, config.REDIS_PORT),
    }
    env = os.environ.copy()
    # 윈도우 기본 인코딩(cp949)으로 한국어 파일을 읽다 깨지지 않게 (성은 12/1 PowerShell 확인)
    env["PYTHONUTF8"] = "1"
    missing: list[str] = []
    for name, (host_key, port_key, host, port, local_port) in targets.items():
        found = reachable(host, port, local_port)
        if found is None:
            missing.append(f"{name} {host}:{port}")
        else:
            env[host_key], env[port_key] = found[0], str(found[1])
    if missing:
        print(f"✖ 백엔드 테스트에 필요한 서버가 꺼져 있음: {', '.join(missing)}")
        print("→ docker compose up -d mysql redis 로 켠 뒤 다시 push 하기")
        print("→ 급하면 git push --no-verify (CI에서 다시 검사함)")
        return 1
    grant_test_db(config.DB_USER)
    code = subprocess.call([sys.executable, "-m", "pytest", "app", "ai_worker/tests", "-q"], env=env)
    if code != 0:
        # 로컬 ai-worker 컨테이너가 떠 있으면 테스트보다 먼저 Stream 작업을 가져가서 추천 테스트가 실패함
        print("→ 추천 테스트만 실패했다면 docker stop ai-worker 뒤 다시 push 하기")
    return code


if __name__ == "__main__":
    sys.exit(main())
