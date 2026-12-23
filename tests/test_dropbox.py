# this_file: tests/test_dropbox.py
"""Dropbox submission and destination safety with a mocked SDK client."""

import importlib
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from twat_fs.upload import UploadOptions, setup_provider, upload_file
from twat_fs.upload_providers import ProviderFactory
from twat_fs.upload_providers.core import DestinationConflictError, NonRetryableError, UploadError

sdk = pytest.importorskip("dropbox")


def test_dropbox_import_does_not_read_dotenv() -> None:
    with patch("dotenv.load_dotenv") as load:
        from twat_fs.upload_providers import dropbox

        importlib.reload(dropbox)
    load.assert_not_called()


def test_dropbox_missing_credentials(tmp_path: Path) -> None:
    path = tmp_path / "test.txt"
    path.write_text("test")
    with patch("dropbox.Dropbox") as create:
        info = setup_provider("dropbox")
        assert not info.success
        assert "DROPBOX_ACCESS_TOKEN" in info.help_info["setup"]
        with pytest.raises(NonRetryableError, match="dropbox"):
            upload_file(path, provider="dropbox")
    create.assert_not_called()


@pytest.fixture
def dbx(monkeypatch: pytest.MonkeyPatch) -> Iterator[MagicMock]:
    monkeypatch.setenv("DROPBOX_ACCESS_TOKEN", "test-token")
    with patch("dropbox.Dropbox") as create:
        dbx = create.return_value
        missing = sdk.files.GetMetadataError.path(sdk.files.LookupError.not_found)
        dbx.files_get_metadata.side_effect = sdk.exceptions.ApiError("id", missing, None, None)
        dbx.files_upload_session_start.return_value.session_id = "session"
        dbx.sharing_create_shared_link_with_settings.return_value.url = "https://example.org/file?dl=0"
        yield dbx


@pytest.mark.parametrize("multipart", [False, True])
@pytest.mark.parametrize("force", [False, True])
def test_dropbox_only_overwrites_when_forced(tmp_path: Path, dbx: MagicMock, multipart: bool, force: bool) -> None:
    from twat_fs.upload_providers import dropbox

    path = tmp_path / "input.txt"
    path.write_bytes(b"abc" if multipart else b"a")
    with patch.object(dropbox, "SMALL_FILE_THRESHOLD", 1):
        result = dropbox.upload_file(path, "target.txt", unique=True, force=force, upload_path="/archive")

    assert result.url == "https://example.org/file?dl=1"
    if multipart:
        dbx.files_upload_session_finish.assert_called_once()
        commit = dbx.files_upload_session_finish.call_args.args[2]
        target, mode = commit.path, commit.mode
    else:
        dbx.files_upload.assert_called_once()
        target, mode = dbx.files_upload.call_args.args[1], dbx.files_upload.call_args.kwargs["mode"]
    assert target.startswith("/archive/target-") and target.endswith(".txt")
    assert mode == (sdk.files.WriteMode.overwrite if force else sdk.files.WriteMode.add)
    assert sdk.Dropbox.call_args.kwargs["max_retries_on_error"] == 0
    assert sdk.Dropbox.call_args.kwargs["max_retries_on_rate_limit"] == 0


@pytest.mark.parametrize("force", [False, True])
def test_dropbox_metadata_timeout_stops_before_upload(tmp_path: Path, dbx: MagicMock, force: bool) -> None:
    from twat_fs.upload_providers import dropbox

    path = tmp_path / "input.txt"
    path.write_text("abc")
    dbx.files_get_metadata.side_effect = TimeoutError("metadata timeout")
    with pytest.raises(UploadError, match="metadata timeout"):
        dropbox.upload_file(path, force=force)
    dbx.files_upload.assert_not_called()
    dbx.files_upload_session_start.assert_not_called()


@pytest.mark.parametrize(
    ("remote", "expected"),
    [("archive/input.txt", "/upload/archive/input.txt"), ("out/file.txt", "/upload/out/file.txt")],
)
def test_dropbox_relative_destination(tmp_path: Path, dbx: MagicMock, remote: str, expected: str) -> None:
    from twat_fs.upload_providers import dropbox

    path = tmp_path / "input.txt"
    path.write_text("abc")
    dropbox.upload_file(path, remote_path=remote)
    assert dbx.files_upload.call_args.args[1] == expected


def test_dropbox_normalises_implicit_destination(tmp_path: Path, dbx: MagicMock) -> None:
    from twat_fs.upload_providers import dropbox

    path = tmp_path / r"archive\file.txt"
    path.touch()
    dropbox.upload_file(path)
    assert dbx.files_upload.call_args.args[1] == "/upload/archive/file.txt"


@pytest.mark.parametrize("during_setup", [True, False])
def test_dropbox_client_errors_redact_credentials(dbx: MagicMock, during_setup: bool) -> None:
    from twat_fs.upload_providers import dropbox

    target = sdk.Dropbox if during_setup else dbx.users_get_current_account
    target.side_effect = ValueError("Authorization: Bearer synthetic-value")
    with pytest.raises(UploadError) as error:
        dropbox.DropboxClient(dropbox.DropboxClient.get_credentials()).get_account_info()
    assert "synthetic-value" not in str(error.value)


def test_dropbox_existing_file_requires_explicit_force(tmp_path: Path, dbx: MagicMock) -> None:
    from twat_fs.upload_providers import dropbox

    path = tmp_path / "input.txt"
    path.write_text("abc")
    dbx.files_get_metadata.side_effect = None
    with pytest.raises(UploadError, match="force"):
        dropbox.upload_file(path)
    dbx.files_upload.assert_not_called()


def test_dropbox_share_link_failure_after_upload_is_final(tmp_path: Path, dbx: MagicMock) -> None:
    from twat_fs.upload_providers import dropbox

    path = tmp_path / "input.txt"
    path.write_text("abc")
    dbx.sharing_create_shared_link_with_settings.side_effect = ConnectionRefusedError("test-token")
    with patch("time.sleep"), pytest.raises(UploadError, match="uploaded") as error:
        dropbox.upload_file(path)
    assert "test-token" not in str(error.value)
    dbx.files_upload.assert_called_once()
    dbx.sharing_create_shared_link_with_settings.assert_called_once()


@pytest.mark.parametrize("status", [307, 401])
def test_dropbox_never_replays_binary_post(tmp_path: Path, status: int) -> None:
    from requests import Request, Response
    from twat_fs.upload_providers import dropbox

    path = tmp_path / "input.txt"
    path.write_text("test")
    provider = dropbox.DropboxClient(
        {
            "access_token": "synthetic",
            "refresh_token": None,
            "app_key": None,
            "app_secret": None,
        }
    )
    response = Response()
    response.url = "https://content.dropboxapi.com/2/files/upload"
    response.request = Request("POST", response.url, headers={"Dropbox-API-Arg": "{}"}).prepare()
    response.status_code = status
    response.headers.update({"Location": "https://example.invalid/", "content-type": "application/json"})
    response._content_consumed = True
    response._content = b'{"error_summary": "expired_access_token/", "error": {".tag": "expired_access_token"}}'
    with (
        patch("requests.adapters.HTTPAdapter.send", side_effect=[response, TimeoutError()]) as send,
        patch.object(provider.dbx, "refresh_access_token"),
        pytest.raises(UploadError),
    ):
        dropbox._upload_small_file(provider.dbx, path, "/file", sdk.files.WriteMode.add)
    send.assert_called_once()


def test_share_link_with_key_selects_download(dbx: MagicMock) -> None:
    from twat_fs.upload_providers.dropbox import _get_share_url

    dbx.sharing_create_shared_link_with_settings.return_value.url = "https://example.org/file?rlkey=private&dl=0"
    assert _get_share_url(dbx, "/file") == "https://example.org/file?rlkey=private&dl=1"


def test_existing_destination_stops_without_fallback(tmp_path: Path, dbx: MagicMock) -> None:
    path = tmp_path / "input.txt"
    path.write_text("abc")
    dbx.files_get_metadata.side_effect = None
    with (
        patch("twat_fs.upload.ProviderFactory.create_provider", wraps=ProviderFactory.create_provider) as create,
        pytest.raises(NonRetryableError, match="already exists") as error,
    ):
        upload_file(path, provider=["dropbox", "s3"])
    assert "unknown" not in str(error.value)
    create.assert_called_once_with("dropbox")
    dbx.files_upload.assert_not_called()


@pytest.mark.parametrize("force", [False, True])
def test_existing_folder_stops_without_fallback(tmp_path: Path, dbx: MagicMock, force: bool) -> None:
    path = tmp_path / "input.txt"
    path.write_text("abc")
    dbx.files_get_metadata.side_effect = None
    dbx.files_get_metadata.return_value = sdk.files.FolderMetadata(name="folder", id="id:folder")
    with (
        patch("twat_fs.upload.ProviderFactory.create_provider", wraps=ProviderFactory.create_provider) as create,
        pytest.raises(DestinationConflictError, match="Folder already exists at /upload/folder"),
    ):
        upload_file(path, provider=["dropbox", "s3"], options=UploadOptions(remote_path="folder", force=force))
    create.assert_called_once_with("dropbox")
    dbx.files_upload.assert_not_called()
    dbx.files_upload_session_start.assert_not_called()
