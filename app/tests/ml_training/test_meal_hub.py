"""ml/meal_hub.py 식단 모델 보관 (가짜 파일과 가짜 허깅페이스만, 실제로 올리지 않음).

CI test 작업은 app 그룹만 설치해서 huggingface_hub가 없음 → 없으면 건너뜀. test-ml 작업(app + ml)에선 다 돎.
"""

import hashlib
import traceback
import warnings
from collections.abc import Callable, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

pytest.importorskip("huggingface_hub")

import httpx  # noqa: E402
from huggingface_hub import CommitOperationAdd, HfApi  # noqa: E402
from huggingface_hub.errors import HfHubHTTPError, RepositoryNotFoundError  # noqa: E402

from ml import meal_hub  # noqa: E402

REPO_ID = "fake-team/fake-model"
TOKEN = "fake-upload-token"


def _environ(**overrides: str) -> dict[str, str]:
    return {
        "MEAL_DEPLOYED_MODEL_PATH": "/fake/linear_head.pt",
        "MEAL_HUB_REPO_ID": REPO_ID,
        "HF_UPLOAD_TOKEN": TOKEN,
        **overrides,
    }


# 1. 설정
def test_settings_are_read_and_trimmed() -> None:
    settings = meal_hub.read_settings(_environ(HF_UPLOAD_TOKEN=f" {TOKEN}\n", MEAL_HUB_REPO_ID=f"{REPO_ID} "), True)

    assert settings.model_path == Path("/fake/linear_head.pt")
    assert settings.repo_id == REPO_ID
    assert settings.token == TOKEN  # 줄바꿈이 남으면 http 오류 글에 토큰이 통째로 찍힘
    assert TOKEN not in repr(settings)


@pytest.mark.parametrize("name", ["MEAL_DEPLOYED_MODEL_PATH", "MEAL_HUB_REPO_ID", "HF_UPLOAD_TOKEN"])
def test_upload_stops_with_missing_env_name(name: str) -> None:
    with pytest.raises(meal_hub.MealHubError, match=name):
        meal_hub.read_settings(_environ(**{name: "  "}), True)


def test_upload_does_not_fall_back_to_read_token() -> None:
    environ = _environ(HF_UPLOAD_TOKEN="", HF_TOKEN="fake-read-token")

    with pytest.raises(meal_hub.MealHubError, match="HF_UPLOAD_TOKEN"):
        meal_hub.read_settings(environ, True)


def test_preview_needs_only_model_path() -> None:
    settings = meal_hub.read_settings({"MEAL_DEPLOYED_MODEL_PATH": "/fake/linear_head.pt"}, False)

    assert (settings.repo_id, settings.token) == ("", "")
    with pytest.raises(meal_hub.MealHubError, match="MEAL_DEPLOYED_MODEL_PATH"):
        meal_hub.read_settings({}, False)


# 2. 파일 해시
MODEL_BYTES = b"fake checkpoint"
CARD_TEXT = "# 가짜 설명서\n"


@pytest.fixture
def model_path(tmp_path: Path) -> Path:
    path = tmp_path / "private-folder" / "linear_head.pt"
    path.parent.mkdir()
    path.write_bytes(MODEL_BYTES)
    return path


@pytest.fixture
def release(tmp_path: Path) -> "meal_hub.Release":
    card_path = tmp_path / "card.md"
    card_path.write_bytes(CARD_TEXT.encode())  # write_text는 Windows에서 줄바꿈을 CRLF로 바꿔 아래 바이트 비교가 틀어짐
    return meal_hub.Release(
        version="fake-v1",
        model_sha256=hashlib.sha256(MODEL_BYTES).hexdigest(),
        backbone_revision="fake-revision",
        card_path=card_path,
    )


def test_files_are_model_and_card_only(model_path: Path, release: "meal_hub.Release") -> None:
    (model_path.parent / "split.csv").write_text("사진 목록")

    files = meal_hub.read_files(model_path, release)

    assert files == {"linear_head.pt": MODEL_BYTES, "README.md": CARD_TEXT.encode()}


def test_other_model_file_is_refused(model_path: Path, release: "meal_hub.Release") -> None:
    model_path.write_bytes(b"another checkpoint")

    with pytest.raises(meal_hub.MealHubError, match="fake-v1") as caught:
        meal_hub.read_files(model_path, release)
    assert "private-folder" not in str(caught.value)


def test_unreadable_model_file_is_named_by_env(model_path: Path, release: "meal_hub.Release") -> None:
    model_path.unlink()

    with pytest.raises(meal_hub.MealHubError, match="MEAL_DEPLOYED_MODEL_PATH") as caught:
        meal_hub.read_files(model_path, release)
    assert "private-folder" not in str(caught.value)


def test_release_matches_evaluation_document() -> None:
    """평가 문서에 적은 모델 파일과 백본 버전을 올림"""
    document = (Path(__file__).parents[3] / "docs" / "meal-model-evaluation.md").read_text(encoding="utf-8")

    assert meal_hub.RELEASE.version == "food-cls-v2"
    assert meal_hub.RELEASE.model_sha256 in document
    assert meal_hub.RELEASE.backbone_revision in document


# 3. 미리 보기
def test_preview_never_connects(
    model_path: Path, release: "meal_hub.Release", caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(token: str) -> HfApi:
        raise AssertionError("미리 보기가 허깅페이스에 연결함")

    monkeypatch.setattr(meal_hub.logger, "propagate", True)
    with caplog.at_level("INFO"):
        meal_hub.run(_environ(MEAL_DEPLOYED_MODEL_PATH=str(model_path)), False, release=release, connect=refuse)

    assert "linear_head.pt" in caplog.text
    assert release.model_sha256 in caplog.text
    assert REPO_ID in caplog.text  # 잘못된 저장소를 올리기 전에 알아채게
    assert "--upload" in caplog.text
    assert TOKEN not in caplog.text
    assert "private-folder" not in caplog.text


class FakeHub:
    """HfApi 대신. 부른 순서를 calls에 남김"""

    def __init__(self, is_private: bool | None = True, tags: Sequence[str] = ()) -> None:
        self.is_private = is_private
        self.tags = {name: "old-commit" for name in tags}
        self.files: dict[str, bytes] = {}
        self.calls: list[str] = []
        self.errors: dict[str, Exception] = {}  # 함수 이름 → 던질 오류
        self.is_download_broken = False

    def _record(self, name: str) -> None:
        self.calls.append(name)
        if name in self.errors:
            raise self.errors[name]

    def repo_info(self, repo_id: str) -> SimpleNamespace:
        self._record("repo_info")
        return SimpleNamespace(private=self.is_private)

    def list_repo_refs(self, repo_id: str) -> SimpleNamespace:
        self._record("list_repo_refs")
        return SimpleNamespace(
            tags=[SimpleNamespace(name=name, target_commit=commit) for name, commit in self.tags.items()]
        )

    def create_commit(
        self, repo_id: str, operations: Sequence[CommitOperationAdd], *, commit_message: str
    ) -> SimpleNamespace:
        self._record("create_commit")
        self.files = {item.path_in_repo: cast(bytes, item.path_or_fileobj) for item in operations}
        return SimpleNamespace(oid="new-commit")

    def hf_hub_download(
        self, repo_id: str, filename: str, *, revision: str, local_dir: str, force_download: bool
    ) -> str:
        self._record("hf_hub_download")
        assert (revision, force_download) == ("new-commit", True)
        path = Path(local_dir) / filename
        path.write_bytes(b"broken" if self.is_download_broken else self.files[filename])
        return str(path)

    def create_tag(self, repo_id: str, *, tag: str, revision: str) -> None:
        self._record("create_tag")
        self.tags[tag] = revision


WRITES = {"create_commit", "create_tag"}


@pytest.fixture
def upload(model_path: Path, release: "meal_hub.Release") -> Callable[[FakeHub], None]:
    def _upload(hub: FakeHub) -> None:
        environ = _environ(MEAL_DEPLOYED_MODEL_PATH=str(model_path))
        meal_hub.run(environ, True, release=release, connect=lambda token: cast(HfApi, hub))

    return _upload


# 4. 비공개 저장소만
@pytest.mark.parametrize("is_private", [False, None])
def test_upload_stops_unless_repo_is_private(upload: Callable[[FakeHub], None], is_private: bool | None) -> None:
    hub = FakeHub(is_private=is_private)

    with pytest.raises(meal_hub.MealHubError, match="비공개"):
        upload(hub)
    assert hub.calls == ["repo_info"]


def test_missing_repo_mentions_permission(upload: Callable[[FakeHub], None]) -> None:
    hub = FakeHub()
    response = httpx.Response(404, request=httpx.Request("GET", "https://example.test"))
    hub.errors["repo_info"] = RepositoryNotFoundError("없음", response=response)

    with pytest.raises(meal_hub.MealHubError, match="권한"):  # 없을 때와 권한이 없을 때 오류가 같음
        upload(hub)
    assert not WRITES & set(hub.calls)


# 5. 있는 태그는 덮어쓰지 않음
def test_existing_tag_stops_upload(upload: Callable[[FakeHub], None]) -> None:
    hub = FakeHub(tags=["fake-v1"])

    with pytest.raises(meal_hub.MealHubError, match="fake-v1"):
        upload(hub)
    assert not WRITES & set(hub.calls)


# 6. 업로드
def test_upload_commits_two_files_once(upload: Callable[[FakeHub], None]) -> None:
    hub = FakeHub()

    upload(hub)

    assert hub.calls.count("create_commit") == 1
    assert hub.files == {"linear_head.pt": MODEL_BYTES, "README.md": CARD_TEXT.encode()}


# 7. 다시 받아 확인한 뒤에만 태그
def test_tag_is_added_after_download_check(upload: Callable[[FakeHub], None]) -> None:
    hub = FakeHub()

    upload(hub)

    assert hub.tags == {"fake-v1": "new-commit"}
    last_download = len(hub.calls) - 1 - hub.calls[::-1].index("hf_hub_download")
    assert hub.calls.count("hf_hub_download") == 2
    assert hub.calls.index("create_commit") < last_download < hub.calls.index("create_tag")


def test_broken_upload_gets_no_tag(upload: Callable[[FakeHub], None]) -> None:
    """태그를 먼저 붙이면 다음 실행이 '태그가 이미 있어요'에 막힘"""
    hub = FakeHub()
    hub.is_download_broken = True

    with pytest.raises(meal_hub.MealHubError, match="linear_head.pt"):
        upload(hub)
    assert hub.tags == {}

    hub.is_download_broken = False
    upload(hub)
    assert hub.tags == {"fake-v1": "new-commit"}


def test_tag_on_other_commit_fails(upload: Callable[[FakeHub], None], monkeypatch: pytest.MonkeyPatch) -> None:
    hub = FakeHub()
    monkeypatch.setattr(hub, "create_tag", lambda repo_id, *, tag, revision: hub.tags.update({tag: "other-commit"}))

    with pytest.raises(meal_hub.MealHubError, match="태그"):
        upload(hub)


# 8. 토큰과 경로 가리기
@pytest.mark.parametrize("step", ["repo_info", "list_repo_refs", "create_commit", "hf_hub_download", "create_tag"])
def test_hub_errors_hide_token_and_path(
    step: str,
    model_path: Path,
    release: "meal_hub.Release",
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hub = FakeHub()
    hub.errors[step] = ValueError(f"Illegal header value b'Bearer {TOKEN}' {model_path}")
    monkeypatch.setattr(meal_hub.logger, "propagate", True)
    monkeypatch.setattr(meal_hub, "RELEASE", release)
    monkeypatch.setattr(meal_hub, "connect_hub", lambda token: cast(HfApi, hub))
    for name, value in _environ(MEAL_DEPLOYED_MODEL_PATH=str(model_path)).items():
        monkeypatch.setenv(name, value)

    with caplog.at_level("INFO"), pytest.raises(SystemExit) as caught:
        meal_hub.main(["--upload"])

    shown = caplog.text + "".join(traceback.format_exception(caught.value))
    assert caught.value.code == 1
    assert "ValueError" in shown  # 원인을 짐작할 수 있게 종류는 남김
    assert TOKEN not in shown
    assert "private-folder" not in shown


def test_connect_error_hides_token(model_path: Path, release: "meal_hub.Release") -> None:
    def broken(token: str) -> HfApi:
        raise ValueError(token)

    with pytest.raises(meal_hub.MealHubError) as caught:
        meal_hub.run(_environ(MEAL_DEPLOYED_MODEL_PATH=str(model_path)), True, release=release, connect=broken)
    assert TOKEN not in "".join(traceback.format_exception(caught.value))


@pytest.mark.parametrize("status_code", [401, 403])
def test_permission_error_says_token(upload: Callable[[FakeHub], None], status_code: int) -> None:
    """쓰기 권한이 없는 토큰은 조회까지 되고 커밋에서 막힘. 다시 실행해도 안 되므로 권한을 보라고 함"""
    hub = FakeHub()
    response = httpx.Response(status_code, request=httpx.Request("POST", "https://example.test"))
    hub.errors["create_commit"] = HfHubHTTPError("거절", response=response)

    with pytest.raises(meal_hub.MealHubError, match=f"HTTP {status_code}.*HF_UPLOAD_TOKEN"):
        upload(hub)


def test_library_warning_hides_path(
    upload: Callable[[FakeHub], None],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    recwarn: pytest.WarningsRecorder,
) -> None:
    """설명서 머리 정보에 경고가 있으면 라이브러리가 warnings로 알림 (파이썬이 PC 경로를 같이 찍음)"""
    hub = FakeHub()
    create_commit = hub.create_commit

    def warn_and_commit(*args: Any, **kwargs: Any) -> SimpleNamespace:
        warnings.warn("private-folder", stacklevel=1)
        return create_commit(*args, **kwargs)

    monkeypatch.setattr(hub, "create_commit", warn_and_commit)
    monkeypatch.setattr(meal_hub.logger, "propagate", True)
    with caplog.at_level("INFO"):
        upload(hub)

    assert hub.tags == {"fake-v1": "new-commit"}
    assert len(recwarn) == 0
    assert "경고 1개" in caplog.text
    assert "private-folder" not in caplog.text


# 9. 모델 설명서
def test_card_describes_the_release() -> None:
    """한쪽만 바뀌어 설명서와 파일이 어긋나는 것을 막음 (성적 숫자는 비교하지 않음)"""
    release = meal_hub.RELEASE
    card = release.card_path.read_text(encoding="utf-8")

    assert card.startswith("---\n")  # 허깅페이스가 읽는 머리 정보
    assert "license: other" in card
    for value in (release.version, release.model_sha256, release.backbone_revision):
        assert value in card
