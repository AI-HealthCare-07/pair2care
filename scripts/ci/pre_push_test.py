"""pre-push 훅: 백엔드 테스트를 돌리기 전에 MySQL, Redis가 떠 있는지 먼저 확인함."""

import os
import socket
import subprocess
import sys

from app.core import config

LOCAL_HOST = "localhost"


def is_port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


def reachable_host(host: str, port: int) -> str | None:
    # .env는 컨테이너 이름(mysql, redis)일 때가 많아서, 호스트에서 안 닿으면 CI처럼 localhost로 붙음
    for candidate in (host, LOCAL_HOST):
        if is_port_open(candidate, port):
            return candidate
    return None


def main() -> int:
    targets = {
        "MySQL": ("DB_HOST", config.DB_HOST, config.DB_PORT),
        "Redis": ("REDIS_HOST", config.REDIS_HOST, config.REDIS_PORT),
    }
    env = os.environ.copy()
    # 윈도우 기본 인코딩(cp949)으로 한국어 파일을 읽다 깨지지 않게 (성은 12/1 PowerShell 확인)
    env["PYTHONUTF8"] = "1"
    missing: list[str] = []
    for name, (env_key, host, port) in targets.items():
        found = reachable_host(host, port)
        if found is None:
            missing.append(f"{name} {host}:{port}")
        else:
            env[env_key] = found
    if missing:
        print(f"✖ 백엔드 테스트에 필요한 서버가 꺼져 있음: {', '.join(missing)}")
        print("→ docker compose up -d mysql redis 로 켠 뒤 다시 push 하기")
        print("→ 급하면 git push --no-verify (CI에서 다시 검사함)")
        return 1
    code = subprocess.call([sys.executable, "-m", "pytest", "app", "ai_worker/tests", "-q"], env=env)
    if code != 0:
        # 로컬 ai-worker 컨테이너가 떠 있으면 테스트보다 먼저 Stream 작업을 가져가서 추천 테스트가 실패함
        print("→ 추천 테스트만 실패했다면 docker stop ai-worker 뒤 다시 push 하기")
    return code


if __name__ == "__main__":
    sys.exit(main())
