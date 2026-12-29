"""추천 근거, 요인 일반 건강정보 링크가 살아 있는지 확인 (ai_worker/resources/health_guides.json, risk_factor_info.json의 url).

12/9 : 당뇨환자의 식이요법(cntnts_sn=3388) 글이 사라져서 링크를 누르면 국가건강정보포털 첫 화면이 열렸음.
포털은 없는 글도 200으로 첫 화면(/healthinfo/)을 돌려주므로 상태 코드만으로는 못 잡음 → 마지막 주소와 제목을 봄.
네트워크가 필요해서 CI에는 안 넣고, 가이드를 고칠 때와 배포 전에 손으로 돌림.

실행 : uv run python -m scripts.check_guide_links
"""

import json
import re
import sys
import urllib.request
from pathlib import Path

from app.core import default_logger as logger

RESOURCES = Path(__file__).resolve().parents[1] / "ai_worker" / "resources"
# 둘 다 [{"id", "url", ...}] 목록. risk_factor_info.json은 챗봇 위험도 Tool의 요인별 질병관리청 문장 (12/21)
GUIDE_FILES = (RESOURCES / "health_guides.json", RESOURCES / "risk_factor_info.json")
KDCA_HOME_PATH = "/healthinfo/"


def is_dead(final_url: str, html: str) -> bool:
    """첫 화면으로 튕겼거나 제목이 비어 있으면 죽은 링크로 봄."""
    if final_url.split("?")[0].endswith(KDCA_HOME_PATH):
        return True
    title = re.search(r"<title>([^<]*)", html)
    text = title.group(1).strip() if title else ""
    return not text or text.startswith("|")


def fetch(url: str) -> tuple[str, str]:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=15) as response:
        return response.geturl(), response.read().decode("utf-8", errors="replace")


def main() -> int:
    guides = [guide for path in GUIDE_FILES for guide in json.loads(path.read_text(encoding="utf-8"))]
    ids_by_url: dict[str, list[str]] = {}
    for guide in guides:
        ids_by_url.setdefault(guide["url"], []).append(guide["id"])
    dead = 0
    for url, ids in ids_by_url.items():
        try:
            final_url, html = fetch(url)
            is_ok = not is_dead(final_url, html)
        except OSError as error:
            is_ok = False
            logger.warning("열기 실패 %s : %s", ids, error)
        logger.info("%s %s %s", "OK  " if is_ok else "DEAD", ", ".join(ids), url)
        dead += not is_ok
    logger.info("가이드 링크 %d개 중 죽은 링크 %d개", len(ids_by_url), dead)
    return 1 if dead else 0


if __name__ == "__main__":
    sys.exit(main())
