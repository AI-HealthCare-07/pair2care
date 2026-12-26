"""scripts/deploy_notify.py 글 (디스코드 없이 도는 순수 테스트)."""

import pytest

from scripts.deploy_notify import deploy_message

URL = "https://github.com/o/r/actions/runs/1"


def message(build: str, deploy: str, **changes: object) -> str:
    values = {"app": "v1.9.0", "ai": "v1.9.0", "has_frontend": True, "actor": "elin-115", "minutes": 6, "url": URL}
    return deploy_message(build, deploy, **{**values, **changes})  # type: ignore[arg-type]


def test_success_message() -> None:
    assert message("success", "success").splitlines() == [
        "**✅ 배포 성공**",
        "→ 서버 v1.9.0, AI 워커 v1.9.0, 화면 포함",
        "→ 실행 elin-115, 걸린 시간 6분",
        f"→ [기록](<{URL}>)",
    ]


@pytest.mark.parametrize(
    ("build", "deploy", "title", "warning"),
    [
        ("failure", "skipped", "❌ 배포 실패", "서버는 그대로예요"),
        ("success", "failure", "❌ 배포 실패", "서버 상태를 먼저 확인해 주세요"),
        ("success", "cancelled", "⚪ 배포 취소", "서버 상태를 확인해 주세요"),
        ("cancelled", "skipped", "⚪ 배포 취소", None),  # 서버에 손대기 전
    ],
)
def test_failed_or_cancelled(build: str, deploy: str, title: str, warning: str | None) -> None:
    lines = message(build, deploy).splitlines()
    assert lines[0] == f"**{title}**"
    assert ("서버는" in lines[2] or "서버 상태" in lines[2]) == (warning is not None)
    assert warning is None or lines[2].endswith(warning)


def test_only_what_was_chosen_and_unknown_time() -> None:
    lines = message("success", "success", app="", has_frontend=False, minutes=None).splitlines()
    assert lines[1:3] == ["→ AI 워커 v1.9.0", "→ 실행 elin-115"]


@pytest.mark.parametrize("wrong", ["1.9.0", "v1.9.0\n**✅ 배포 성공**", "x" * 3000, "v" + "1" * 3000 + ".0.0"])
def test_wrong_version_is_not_copied(wrong: str) -> None:
    lines = message("failure", "skipped", app=wrong, ai=wrong).splitlines()
    assert lines[1] == "→ 서버 (버전 모양이 틀림), AI 워커 (버전 모양이 틀림), 화면 포함"
    assert len(lines) == 5
