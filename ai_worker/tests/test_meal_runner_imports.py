"""워커(ai_worker.main)와 식단 runner를 불러와도 torch가 따라오지 않아야 함.

CI의 test 작업은 app 그룹만 깔아 torch가 없음 → 맨 위에서 torch 모듈을 불러오면 추천 워커 테스트까지 깨짐.
다른 테스트가 이미 torch를 불렀을 수 있어 새 파이썬 프로세스에서 확인함.
"""

import subprocess
import sys

CHECK = "import sys, ai_worker.main, ai_worker.tasks.meal_runner; print('torch' in sys.modules)"


def test_worker_import_does_not_load_torch() -> None:
    result = subprocess.run([sys.executable, "-c", CHECK], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "False"
