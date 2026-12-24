"""많이 찾는 일반의약품의 식약처 e약은요 문장을 받아 ai_worker/resources/drug_info.json에 저장.

문장은 고치지 않고 태그와 줄바꿈만 정리함. 제품이 하나로 정해지지 않으면 저장하지 않고 후보 이름만 보여 줌 (WANTED를 고쳐 다시 돌림).
공공데이터포털에서 "의약품개요정보(e약은요)" 활용신청을 한 뒤 .env의 DATA_GO_KR_SERVICE_KEY(디코딩 키)로 부름. 받을 때만 쓰고 챗봇은 이 API를 부르지 않음.
날씨 키와 다른 키로 신청했으면 .env는 두고 이 실행에만 환경 변수로 넣음.
이용허락범위 제한 없음 : https://www.data.go.kr/data/15075057/openapi.do

실행 : uv run python -m scripts.fetch_drug_info
"""

import html
import json
import re
import sys
from datetime import datetime
from typing import Any, Final
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from ai_worker.chatbot.drug_info import DRUG_INFO_FILE
from app.core import config
from app.core import default_logger as logger

API_URL: Final = "https://apis.data.go.kr/1471000/DrbEasyDrugInfoService/getDrbEasyDrugList"
# 사람들이 부르는 이름 → 제품명 앞부분. 처방받아 먹기도 하는 약(아스피린)은 넣지 않음
# 같은 이름에 성분이 다른 제품이 여럿이면("이지엔6", "판콜", "마데카솔") 제품이 하나로 정해지는 이름만 넣음
# 지르텍(세티리진)은 e약은요 주의 문장이 "크레아티닌 청소율"에서 잘려 있어 뺌 (12/24 원문 확인, #656 성은 리뷰)
WANTED: Final[dict[tuple[str, ...], str]] = {
    ("타이레놀",): "타이레놀정500밀리그",
    ("게보린",): "게보린정",
    ("펜잘큐", "펜잘"): "펜잘큐정",
    ("이지엔6애니",): "이지엔6애니",
    ("이지엔6프로",): "이지엔6프로",
    ("이지엔6이브",): "이지엔6이브연질",
    ("이지엔6스트롱",): "이지엔6스트롱",
    ("탁센",): "탁센연질캡슐",
    ("판콜에스",): "판콜에스",
    ("판콜에이",): "판콜에이내복",
    ("판피린큐",): "판피린큐",
    ("테라플루나이트타임",): "테라플루나이트",
    ("테라플루데이타임",): "테라플루데이",
    ("훼스탈플러스",): "훼스탈플러스",
    ("훼스탈골드",): "훼스탈골드",
    ("닥터베아제",): "닥터베아제",
    ("베아제",): "베아제정",
    ("까스활명수", "활명수"): "까스활명수",
    ("베나치오",): "베나치오액",
    ("겔포스엠",): "겔포스엠",
    ("겔포스엘",): "겔포스엘",
    ("둘코락스에스",): "둘코락스에스",
    ("클라리틴",): "클라리틴정",
    ("스트렙실",): "스트렙실",
    ("후시딘연고", "후시딘"): "후시딘연고",
    ("마데카솔케어",): "마데카솔케어",
    ("비판텐",): "비판텐",
}
# e약은요 응답 칸 → 우리 칸
FIELDS: Final = {
    "efcyQesitm": "efficacy",
    "atpnWarnQesitm": "warning",
    "atpnQesitm": "caution",
    "intrcQesitm": "interaction",
    "seQesitm": "side_effect",
}


def clean(text: str | None) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def pick(rows: list[dict[str, Any]], prefix: str) -> dict[str, Any] | None:
    """제품명이 prefix로 시작하는 것이 하나일 때만."""
    matched = [row for row in rows if "".join(row["itemName"].split()).startswith(prefix)]
    return matched[0] if len(matched) == 1 else None


def to_record(names: tuple[str, ...], row: dict[str, Any], fetched_on: str) -> dict[str, Any]:
    item_name = re.sub(r"\(수출명[^)]*\)", "", clean(row["itemName"]))
    record = {"names": list(names), "item_name": item_name, "item_seq": str(row["itemSeq"])}
    return {**record, **{ours: clean(row.get(theirs)) for theirs, ours in FIELDS.items()}, "fetched_on": fetched_on}


def fetch(item_name: str, service_key: str) -> list[dict[str, Any]]:
    params = urlencode({"serviceKey": service_key, "itemName": item_name, "type": "json", "numOfRows": 100})
    # 주소에 키가 있어 HTTP 요청을 로그로 남기지 않는 표준 라이브러리를 씀 (garden_weather.py와 같음)
    with urlopen(f"{API_URL}?{params}", timeout=15) as response:
        return json.load(response)["body"].get("items") or []


def main() -> int:
    service_key = config.DATA_GO_KR_SERVICE_KEY.get_secret_value()
    if not service_key:
        logger.error(".env에 DATA_GO_KR_SERVICE_KEY가 없음")
        return 1
    fetched_on = datetime.now(config.TIMEZONE).date().isoformat()
    records = []
    for names, prefix in WANTED.items():
        try:
            rows = fetch(names[0], service_key)
        except HTTPError as error:  # 403이면 활용신청이 안 됐거나 아직 반영 전
            logger.error("e약은요 응답 %s, 아무것도 저장하지 않음", error.code)
            return 1
        row = pick(rows, prefix)
        if row is None or not clean(row.get("efcyQesitm")):
            logger.warning("%s 못 정함, 후보 : %s", names[0], [clean(item["itemName"]) for item in rows])
            continue
        records.append(to_record(names, row, fetched_on))
    if not records:
        logger.error("받은 약이 없어 저장하지 않음")
        return 1
    DRUG_INFO_FILE.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    logger.info("약 %d개 중 %d개 저장", len(WANTED), len(records))
    return 0


if __name__ == "__main__":
    sys.exit(main())
