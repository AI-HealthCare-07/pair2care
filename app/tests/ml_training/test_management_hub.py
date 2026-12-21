"""ml/management_hub.py 관리 지수 모델 보관 (레포 JSON과 가짜 허깅페이스만, 실제로 올리지 않음).

CI test 작업은 app 그룹만 설치해서 huggingface_hub가 없음 → 없으면 건너뜀. test-ml 작업(app + ml)에선 다 돎.
올리는 순서(비공개 확인, 태그, 해시 비교)의 자세한 경우는 test_meal_hub.py가 같은 공통부(ml/hf_hub.py)로 확인함
"""

import json
import shutil
import traceback
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

pytest.importorskip("huggingface_hub")

from huggingface_hub import CommitOperationAdd, HfApi  # noqa: E402

from ml import hf_hub, management_hub  # noqa: E402

REPO_ID = "fake-team/fake-management-index"
TOKEN = "fake-upload-token"
ENVIRON = {"MANAGEMENT_HUB_REPO_ID": REPO_ID, "HF_UPLOAD_TOKEN": TOKEN}
NAMES = ("diabetes.json", "hypertension.json")


# 1. 설정
def test_upload_needs_repo_and_upload_token() -> None:
    settings = management_hub.read_settings({**ENVIRON, "HF_UPLOAD_TOKEN": f" {TOKEN}\n"}, True)

    assert (settings.repo_id, settings.token) == (REPO_ID, TOKEN)
    assert TOKEN not in repr(settings)
    for name in ENVIRON:
        with pytest.raises(hf_hub.HubUploadError, match=name):
            management_hub.read_settings({**ENVIRON, name: " "}, True)


def test_upload_does_not_fall_back_to_read_token() -> None:
    with pytest.raises(hf_hub.HubUploadError, match="HF_UPLOAD_TOKEN"):
        management_hub.read_settings({"MANAGEMENT_HUB_REPO_ID": REPO_ID, "HF_TOKEN": "fake-read-token"}, True)


def test_preview_needs_no_env() -> None:
    assert management_hub.read_settings({}, False) == management_hub.HubSettings("", "")


# 2. 올릴 파일 (레포의 서버 JSON)
def test_release_is_the_server_json() -> None:
    """서버가 읽는 model_files/ 파일이 정해 둔 v4와 같음. 서버 모델을 바꾸면 RELEASE와 설명서도 같이 새로 씀"""
    files = management_hub.read_files(management_hub.MODEL_DIR, management_hub.RELEASE)

    assert list(files) == [*NAMES, "README.md"]  # archive/ 옛 버전은 안 올림
    for name in NAMES:
        assert b"\r\n" not in files[name]
        assert json.loads(files[name])["model_version"].endswith(":v4")


@pytest.fixture
def model_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "model_files"
    folder.mkdir()
    for name in NAMES:
        shutil.copy(management_hub.MODEL_DIR / name, folder / name)
    return folder


def test_crlf_copy_gives_same_bytes(model_dir: Path) -> None:
    """Windows에서 꺼낸 파일(CRLF)도 GitHub, 서버와 같은 내용(LF)으로 올림"""
    expected = management_hub.read_files(model_dir, management_hub.RELEASE)
    for name in NAMES:
        path = model_dir / name
        path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))

    assert management_hub.read_files(model_dir, management_hub.RELEASE) == expected


def test_changed_file_is_refused(model_dir: Path) -> None:
    path = model_dir / "diabetes.json"
    path.write_bytes(path.read_bytes().replace(b"diabetes_risk:v4", b"diabetes_risk:v5"))

    with pytest.raises(hf_hub.HubUploadError, match="diabetes.json") as caught:
        management_hub.read_files(model_dir, management_hub.RELEASE)
    assert str(model_dir) not in str(caught.value)


def test_wrong_model_version_is_refused(model_dir: Path) -> None:
    """해시를 새로 적고 model_version을 그대로 두는 실수를 막음"""
    content = (model_dir / "diabetes.json").read_bytes().replace(b"\r\n", b"\n")
    release = management_hub.Release(
        version="v4",
        files=(management_hub.ModelFile("diabetes.json", hf_hub.sha256_of(content), "diabetes_risk:v5"),),
        card_path=management_hub.RELEASE.card_path,
    )

    with pytest.raises(hf_hub.HubUploadError, match="diabetes_risk:v5"):
        management_hub.read_files(model_dir, release)


def test_missing_file_hides_path(tmp_path: Path) -> None:
    with pytest.raises(hf_hub.HubUploadError, match="diabetes.json") as caught:
        management_hub.read_files(tmp_path / "private-folder", management_hub.RELEASE)
    assert "private-folder" not in str(caught.value)


# 3. 모델 설명서
def test_card_describes_the_release() -> None:
    """한쪽만 바뀌어 설명서와 파일이 어긋나는 것을 막음 (성적 숫자는 비교하지 않음)"""
    release = management_hub.RELEASE
    card = release.card_path.read_bytes().replace(b"\r\n", b"\n").decode("utf-8")

    assert card.startswith("---\n")  # 허깅페이스가 읽는 머리 정보
    assert "license: other" in card
    assert release.version in card
    for model in release.files:
        run_id = json.loads((management_hub.MODEL_DIR / model.name).read_bytes())["mlflow_run_id"]
        for value in (model.name, model.sha256, model.model_version, run_id):
            assert value in card
    for phrase in ("국민건강영양조사", "질병관리청", "진단이 아님", "비상업"):
        assert phrase in card


# 4. 미리 보기와 업로드 (가짜 허깅페이스)
class FakeHub:
    """HfApi 대신. 부른 순서를 calls에 남김"""

    def __init__(self, tags: Sequence[str] = ()) -> None:
        self.tags = {name: "old-commit" for name in tags}
        self.files: dict[str, bytes] = {}
        self.calls: list[str] = []

    def repo_info(self, repo_id: str) -> SimpleNamespace:
        self.calls.append("repo_info")
        return SimpleNamespace(private=True)

    def list_repo_refs(self, repo_id: str) -> SimpleNamespace:
        self.calls.append("list_repo_refs")
        return SimpleNamespace(
            tags=[SimpleNamespace(name=name, target_commit=commit) for name, commit in self.tags.items()]
        )

    def create_commit(
        self, repo_id: str, operations: Sequence[CommitOperationAdd], *, commit_message: str
    ) -> SimpleNamespace:
        self.calls.append("create_commit")
        self.files = {item.path_in_repo: cast(bytes, item.path_or_fileobj) for item in operations}
        return SimpleNamespace(oid="new-commit")

    def hf_hub_download(
        self, repo_id: str, filename: str, *, revision: str, local_dir: str, force_download: bool
    ) -> str:
        self.calls.append("hf_hub_download")
        path = Path(local_dir) / filename
        path.write_bytes(self.files[filename])
        return str(path)

    def create_tag(self, repo_id: str, *, tag: str, revision: str) -> None:
        self.calls.append("create_tag")
        self.tags[tag] = revision


def test_preview_never_connects(caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(token: str) -> HfApi:
        raise AssertionError("미리 보기가 허깅페이스에 연결함")

    monkeypatch.setattr(management_hub.logger, "propagate", True)
    with caplog.at_level("INFO"):
        management_hub.run(ENVIRON, False, connect=refuse)

    for model in management_hub.RELEASE.files:
        assert model.sha256 in caplog.text
    assert REPO_ID in caplog.text
    assert "--upload" in caplog.text
    assert TOKEN not in caplog.text


def test_both_diseases_go_in_one_commit_with_tag_v4() -> None:
    hub = FakeHub()

    management_hub.run(ENVIRON, True, connect=lambda token: cast(HfApi, hub))

    assert hub.calls.count("create_commit") == 1
    assert list(hub.files) == [*NAMES, "README.md"]
    assert hub.calls.index("create_tag") > max(i for i, call in enumerate(hub.calls) if call == "hf_hub_download")
    assert hub.tags == {"v4": "new-commit"}


def test_existing_tag_stops_before_writing() -> None:
    hub = FakeHub(tags=["v4"])

    with pytest.raises(hf_hub.HubUploadError, match="v4"):
        management_hub.run(ENVIRON, True, connect=lambda token: cast(HfApi, hub))
    assert "create_commit" not in hub.calls
    assert hub.tags == {"v4": "old-commit"}


def test_main_error_hides_token(caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(token: str) -> HfApi:
        raise ValueError(f"Illegal header value b'Bearer {token}'")

    monkeypatch.setattr(management_hub.logger, "propagate", True)
    monkeypatch.setattr(management_hub, "connect_hub", broken)
    for name, value in ENVIRON.items():
        monkeypatch.setenv(name, value)

    with caplog.at_level("INFO"), pytest.raises(SystemExit) as caught:
        management_hub.main(["--upload"])

    shown = caplog.text + "".join(traceback.format_exception(caught.value))
    assert caught.value.code == 1
    assert "ValueError" in shown
    assert TOKEN not in shown
