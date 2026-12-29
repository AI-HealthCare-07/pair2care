"""평가 세트(daily_action_v2.json)가 지금 가이드·후보 검색과 어긋나지 않는지 확인 (가이드가 바뀌면 여기서 먼저 깨짐)."""

import json
from pathlib import Path

from ai_worker.tasks.llm_recommendation import load_guides, retrieve_guides

DATASET = Path(__file__).resolve().parents[1] / "evaluation" / "datasets" / "daily_action_v2.json"


def test_eval_dataset_matches_guides_and_retrieval() -> None:
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    guides = load_guides()
    # DAILY_ACTION 평가의 지식 범위는 해당 추천 유형의 가이드로 한정한다.
    all_ids = {guide.id for guide in guides if "DAILY_ACTION" in guide.topics}
    assert set(data["based_on"]["guide_ids"]) == all_ids

    for case in data["cases"]:
        matched = {guide.id for guide in retrieve_guides("DAILY_ACTION", case["facts"], guides, limit=len(guides))}
        assert set(case["allowed_ids"]) == matched, case["case_id"]
        assert set(case["forbidden_ids"]) == all_ids - matched, case["case_id"]
        assert set(case["expected_top_ids"]) <= matched, case["case_id"]
        assert case["expect_no_evidence"] == (not matched), case["case_id"]
