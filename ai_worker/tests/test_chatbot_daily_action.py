"""오늘의 한 가지 Tool (ai_worker/chatbot/tools/daily_action.py). DB 없이 저장소를 바꿔치기해서 확인함."""

from datetime import date, datetime
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from ai_worker.chatbot.tool_base import ToolContext
from ai_worker.chatbot.tools.daily_action import DailyActionArgs, DailyActionTool
from app.models.recommendations import GenerationStatus

REPO = "ai_worker.chatbot.tools.daily_action"
CTX = ToolContext(user_id=1, today=date(2026, 12, 11), now=datetime(2026, 12, 11, 9, 0))
SOURCES = [{"number": 1, "guide_id": "prevention_walk", "title": "신체활동 가이드", "url": "https://example.com"}]


def rec(**overrides):
    data = {
        "id": 1,
        "status": GenerationStatus.COMPLETED,
        "content": "점심 뒤 10분 걸어 보세요 [1]",
        "sources": SOURCES,
    }
    data.update(overrides)
    return SimpleNamespace(**data)


class DailyActionToolTests(IsolatedAsyncioTestCase):
    async def run_tool(self, daily, feedback=None):
        with (
            patch(f"{REPO}.RecommendationRepository.daily", AsyncMock(return_value=daily)),
            patch(f"{REPO}.RecommendationFeedbackRepository.find", AsyncMock(return_value=feedback)),
        ):
            return await DailyActionTool().run(CTX, DailyActionArgs())

    async def test_no_recommendation(self):
        result = await self.run_tool(None)
        self.assertEqual((result.status, result.reason), ("no_data", "NO_RECORD"))

    async def test_not_completed_is_no_record(self):
        result = await self.run_tool(rec(status=GenerationStatus.PROCESSING))
        self.assertEqual((result.status, result.reason), ("no_data", "NO_RECORD"))

    async def test_held_when_no_sources(self):
        result = await self.run_tool(rec(sources=[]))
        self.assertEqual((result.status, result.reason), ("no_data", "RECOMMENDATION_HELD"))

    async def test_ok_strips_source_number(self):
        result = await self.run_tool(rec())
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.facts["content"], "점심 뒤 10분 걸어 보세요")
        self.assertEqual(result.facts["sources"], ["신체활동 가이드"])
        self.assertNotIn("feedback", result.facts)  # 피드백 안 남겼으면 키 없음

    async def test_ok_with_feedback(self):
        fb = SimpleNamespace(is_helpful=False, reason="TOO_HARD")
        result = await self.run_tool(rec(), fb)
        self.assertEqual(result.facts["feedback"], {"is_helpful": False, "reason": "TOO_HARD"})

    def test_fallback_text(self):
        tool = DailyActionTool()
        no_record = SimpleNamespace(reason="NO_RECORD", facts={})
        held = SimpleNamespace(reason="RECOMMENDATION_HELD", facts={})
        ok = SimpleNamespace(reason=None, facts={"content": "점심 뒤 10분 걸어 보세요"})
        self.assertIn("준비 중", tool.fallback_text(no_record))
        self.assertIn("쉬어 가요", tool.fallback_text(held))
        self.assertIn("점심 뒤 10분 걸어 보세요", tool.fallback_text(ok))


def test_tools_package_import_registers_daily_action() -> None:
    # 새 프로세스에서 tools 패키지만 불러와도 등록되는지 (공통 틀이 쓰는 경로, #320 CodeRabbit)
    import subprocess
    import sys

    code = (
        "import ai_worker.chatbot.tools; from ai_worker.chatbot.tool_base import TOOLS; assert 'daily_action' in TOOLS"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
