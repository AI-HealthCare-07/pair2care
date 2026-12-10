"""워커 시작 검사 (#326 CodeRabbit 지적 2): 설정이 틀리면 Redis 작업을 받기 전에 끝나야 함.

예전 워커는 추천 작업이 들어올 때 처음 app 설정을 불러서, 운영 설정이 틀리면 작업을 받은 뒤 3번 실패하고
마무리(finish_message) import에서 또 터져 ACK, 발행 없이 처리 루프가 죽었음.
새 파이썬 프로세스로 워커를 띄움. Redis 포트는 닫힌 곳으로 줌 → 설정 검사 없이 Redis까지 가면 다른 오류로 끝나서 테스트가 실패함.
"""

import os
import subprocess
import sys

SECRET_KEY = "startup-check-secret-" + "k" * 32  # 32자 이상이라 SECRET_KEY 검사는 통과, 출력에 나오면 안 됨


def start_worker(**overrides: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "ENV": "prod", "SECRET_KEY": SECRET_KEY, "REDIS_HOST": "127.0.0.1", "REDIS_PORT": "1"}
    env.update(overrides)
    return subprocess.run([sys.executable, "-m", "ai_worker.main"], env=env, capture_output=True, text=True, timeout=60)


def test_prod_with_local_photo_storage_stops_before_taking_work() -> None:
    result = start_worker(MEAL_STORAGE="local")

    assert result.returncode != 0
    assert "식단 사진을 R2에 저장해야 해요" in result.stderr
    assert "Connection" not in result.stderr  # Redis까지 가지 않음
    assert SECRET_KEY not in result.stderr + result.stdout


def test_r2_with_empty_settings_stops_and_names_only_missing_keys() -> None:
    result = start_worker(
        MEAL_STORAGE="r2",
        R2_ENDPOINT="https://r2.example.com",
        R2_ACCESS_KEY_ID="",
        R2_SECRET_ACCESS_KEY="fake-secret-for-startup-test",
        R2_BUCKET="meals-test",
    )

    assert result.returncode != 0
    assert "R2 설정이 비어 있어요: R2_ACCESS_KEY_ID" in result.stderr
    assert "Connection" not in result.stderr
    assert "fake-secret-for-startup-test" not in result.stderr + result.stdout


def test_r2_with_http_endpoint_stops_without_showing_values() -> None:
    """R2_ENDPOINT가 https가 아니면 워커도 시작 때 끝남 (#326 리뷰, 서버 시작 검사와 같은 is_r2_endpoint)."""
    endpoint = "http://r2-startup-check.example.com"
    result = start_worker(
        MEAL_STORAGE="r2",
        R2_ENDPOINT=endpoint,
        R2_ACCESS_KEY_ID="fake-access-key-for-startup-test",
        R2_SECRET_ACCESS_KEY="fake-secret-for-startup-test",
        R2_BUCKET="meals-test",
    )
    output = result.stderr + result.stdout

    assert result.returncode != 0
    assert "R2_ENDPOINT는 https 주소여야 해요 (스킴 https는 소문자로만" in result.stderr
    assert "Connection" not in result.stderr
    assert all(value not in output for value in (endpoint, "fake-secret-for-startup-test", SECRET_KEY))
