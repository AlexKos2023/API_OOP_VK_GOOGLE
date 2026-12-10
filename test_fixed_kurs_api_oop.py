import builtins
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests

REPO_DIR = Path(__file__).resolve().parent
if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))

import fixed_kurs_API_OOP as app


def make_mock_response(payload=None, status_code=200, content=b"", http_error=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = payload
    resp.content = content
    if http_error is not None:
        resp.raise_for_status.side_effect = http_error
    else:
        resp.raise_for_status.return_value = None
    return resp


def test_import_has_no_side_effects(monkeypatch):
    monkeypatch.setattr(builtins, "input", MagicMock(side_effect=AssertionError("input() called at import")))
    monkeypatch.setattr(requests, "get", MagicMock(side_effect=AssertionError("requests.get() called at import")))

    assert hasattr(app, "VK")
    assert hasattr(app, "YANDEX")
    assert hasattr(app, "GOOGLE")
    assert hasattr(app, "main")


def test_vk_give_me_users_info(monkeypatch):
    expected = {"response": [{"id": 123, "first_name": "Test", "last_name": "User"}]}
    mock_get = MagicMock(return_value=make_mock_response(expected))
    monkeypatch.setattr(app.requests, "get", mock_get)

    vk = app.VK("fake_vk_token", "123")
    assert vk.give_me_users_info() == expected
    mock_get.assert_called_once_with(
        "https://api.vk.com/method/users.get",
        params={"access_token": "fake_vk_token", "v": "5.199", "user_ids": "123"},
        timeout=app.DEFAULT_TIMEOUT,
    )


def test_vk_give_me_folders_id_and_error(monkeypatch):
    ok_resp = make_mock_response({"response": {"items": [{"id": -6}, {"id": 42}]}})
    err_resp = make_mock_response({"error": {"error_code": 5, "error_msg": "User authorization failed"}})
    monkeypatch.setattr(app.requests, "get", MagicMock(side_effect=[ok_resp, err_resp]))

    vk = app.VK("fake_vk_token", "123")
    assert vk.give_me_folders_id() == [-6, 42]

    with pytest.raises(RuntimeError, match=r"VK API error \(5\): User authorization failed"):
        vk.give_me_folders_id()


def test_vk_give_me_photos_uses_count_and_writes_report(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    albums_resp = make_mock_response({"response": {"items": [{"id": 1}]}})
    photos_resp = make_mock_response(
        {
            "response": {
                "items": [
                    {
                        "date": 1700000000,
                        "likes": {"count": 99, "user_likes": 0},
                        "sizes": [
                            {"type": "s", "width": 75, "height": 50, "url": "https://example.com/s.jpg"},
                            {"type": "w", "width": 2560, "height": 1707, "url": "https://example.com/w.jpg"},
                            {"type": "m", "width": 130, "height": 100, "url": "https://example.com/m.jpg"},
                        ],
                    }
                ]
            }
        }
    )
    monkeypatch.setattr(app.requests, "get", MagicMock(side_effect=[albums_resp, photos_resp]))

    vk = app.VK("fake_vk_token", "123")
    info = vk.give_me_photos()

    assert len(info) == 1
    assert info[0]["type"] == "w"
    assert info[0]["file_name"] == "99.jpg"

    report_path = tmp_path / "report.json"
    assert report_path.exists()
    assert json.loads(report_path.read_text(encoding="utf-8")) == info


def test_vk_give_me_photos_resolves_filename_collisions(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    albums_resp = make_mock_response({"response": {"items": [{"id": 1}]}})
    same_date = 1699778823
    photos_resp = make_mock_response(
        {
            "response": {
                "items": [
                    {
                        "date": same_date,
                        "likes": {"count": 10, "user_likes": 0},
                        "sizes": [{"type": "w", "width": 1000, "height": 800, "url": "https://example.com/1.jpg"}],
                    },
                    {
                        "date": same_date,
                        "likes": {"count": 10, "user_likes": 0},
                        "sizes": [{"type": "w", "width": 1000, "height": 800, "url": "https://example.com/2.jpg"}],
                    },
                    {
                        "date": same_date,
                        "likes": {"count": 10, "user_likes": 0},
                        "sizes": [{"type": "w", "width": 1000, "height": 800, "url": "https://example.com/3.jpg"}],
                    },
                ]
            }
        }
    )
    monkeypatch.setattr(app.requests, "get", MagicMock(side_effect=[albums_resp, photos_resp]))

    vk = app.VK("fake_vk_token", "123")
    info = vk.give_me_photos()

    assert [item["file_name"] for item in info] == [
        "10.jpg",
        "10_1699778823.jpg",
        "10_1699778823_1.jpg",
    ]


def test_yandex_token_prefix_normalization():
    ya_raw = app.YANDEX("  raw_token_123  ")
    assert ya_raw.headers["Authorization"] == "OAuth raw_token_123"

    ya_prefixed = app.YANDEX("oauth already_prefixed")
    assert ya_prefixed.headers["Authorization"] == "oauth already_prefixed"


def test_yandex_send_photo_success_conflict_skip_and_error(monkeypatch):
    mock_put = MagicMock(side_effect=[make_mock_response(status_code=409), make_mock_response(status_code=201)])
    mock_post = MagicMock(return_value=make_mock_response({"href": "https://disk.yandex.ru/op"}, status_code=202))
    monkeypatch.setattr(app.requests, "put", mock_put)
    monkeypatch.setattr(app.requests, "post", mock_post)

    ya = app.YANDEX("fake_ya_token")
    res = ya.send_photo_in_yandex(
        "Animals",
        [
            {"file_name": "10.jpg", "url": "https://example.com/10.jpg"},
            {"file_name": "broken_no_url"},
        ],
    )
    assert res == {"folder": "Animals", "uploaded": 1, "skipped": 1}
    mock_put.assert_any_call(
        "https://cloud-api.yandex.net/v1/disk/resources",
        params={"path": "Animals"},
        headers={"Accept": "application/json", "Authorization": "OAuth fake_ya_token"},
        timeout=app.DEFAULT_TIMEOUT,
    )
    mock_post.assert_called_once_with(
        "https://cloud-api.yandex.net/v1/disk/resources/upload",
        params={"path": "Animals/10.jpg", "url": "https://example.com/10.jpg"},
        headers={"Accept": "application/json", "Authorization": "OAuth fake_ya_token"},
        timeout=app.DEFAULT_TIMEOUT,
    )

    # HTTP 401 failure on folder creation raises HTTPError instead of proceeding silently.
    monkeypatch.setattr(
        app.requests,
        "put",
        MagicMock(return_value=make_mock_response(status_code=401, http_error=requests.HTTPError("401 Unauthorized"))),
    )
    with pytest.raises(requests.HTTPError):
        ya.send_photo_in_yandex("Animals", [])


def test_google_oauth_missing_refresh_and_new_flow(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    g = app.GOOGLE(1)

    # 1. Missing credentials.json raises clear FileNotFoundError (no AttributeError).
    with pytest.raises(FileNotFoundError, match="credentials.json"):
        g.getFileList(10)

    # 2. Expired token refreshes and writes UTF-8 token.json via creds.to_json().
    token_path = tmp_path / "token.json"
    token_path.write_text("{}", encoding="utf-8")
    expired_creds = MagicMock(valid=False, expired=True, refresh_token="refresh-tok")
    expired_creds.to_json.return_value = '{"token": "refreshed"}'
    monkeypatch.setattr(app.Credentials, "from_authorized_user_file", MagicMock(return_value=expired_creds))
    mock_req_cls = MagicMock(return_value="req-instance")
    monkeypatch.setattr(app, "Request", mock_req_cls)

    creds = g._get_credentials()
    assert creds is expired_creds
    expired_creds.refresh.assert_called_once_with("req-instance")
    assert token_path.read_text(encoding="utf-8") == '{"token": "refreshed"}'

    # 3. Missing token.json with existing credentials.json uses InstalledAppFlow with minimal scope.
    token_path.unlink()
    (tmp_path / "credentials.json").write_text('{"installed": {}}', encoding="utf-8")
    new_creds = MagicMock(valid=True)
    new_creds.to_json.return_value = '{"token": "new"}'
    mock_flow = MagicMock()
    mock_flow.run_local_server.return_value = new_creds
    mock_from_secrets = MagicMock(return_value=mock_flow)
    monkeypatch.setattr(app.InstalledAppFlow, "from_client_secrets_file", mock_from_secrets)

    creds2 = g._get_credentials()
    assert creds2 is new_creds
    mock_from_secrets.assert_called_once_with(
        "credentials.json",
        ["https://www.googleapis.com/auth/drive.file"],
    )
    assert token_path.read_text(encoding="utf-8") == '{"token": "new"}'


def test_google_get_file_list_filters_folders(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "token.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(app.Credentials, "from_authorized_user_file", MagicMock(return_value=MagicMock(valid=True)))

    mock_files = MagicMock()
    mock_files.list.return_value.execute.return_value = {
        "files": [{"id": "dir-1", "name": "Animals"}]
    }
    mock_service = MagicMock()
    mock_service.files.return_value = mock_files
    monkeypatch.setattr(app, "build", MagicMock(return_value=mock_service))

    g = app.GOOGLE(1)
    assert g.getFileList(25) == {"Animals": "dir-1"}
    mock_files.list.assert_called_once_with(
        q="mimeType='application/vnd.google-apps.folder' and trashed=false",
        pageSize=25,
        fields="files(id, name)",
    )


def test_google_give_me_folder_reuse_and_create(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "token.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(app.Credentials, "from_authorized_user_file", MagicMock(return_value=MagicMock(valid=True)))

    mock_files = MagicMock()
    mock_files.list.return_value.execute.return_value = {"files": [{"id": "existing-id", "name": "Animals"}]}
    mock_files.create.return_value.execute.return_value = {"id": "created-id"}
    mock_service = MagicMock()
    mock_service.files.return_value = mock_files
    monkeypatch.setattr(app, "build", MagicMock(return_value=mock_service))

    g = app.GOOGLE(1)
    assert g.give_me_folder_google("Animals") == "existing-id"
    mock_files.create.assert_not_called()

    assert g.give_me_folder_google("Photos2026", {"Animals": "existing-id"}) == "created-id"
    mock_files.create.assert_called_once_with(
        body={"name": "Photos2026", "mimeType": "application/vnd.google-apps.folder"},
        fields="id",
    )


def test_google_upload_file_and_empty_input(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "token.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(app.Credentials, "from_authorized_user_file", MagicMock(return_value=MagicMock(valid=True)))
    mock_get = MagicMock(return_value=make_mock_response(content=b"jpeg-bytes"))
    monkeypatch.setattr(app.requests, "get", mock_get)

    mock_files = MagicMock()
    mock_files.create.return_value.execute.return_value = {"id": "uploaded-123"}
    mock_service = MagicMock()
    mock_service.files.return_value = mock_files
    monkeypatch.setattr(app, "build", MagicMock(return_value=mock_service))

    g = app.GOOGLE(1)
    assert g.upload_file([], folder_id="folder-1") is None
    assert g.upload_file([{"file_name": "no_url"}], folder_id="folder-1") is None

    last_id = g.upload_file(
        [{"file_name": "5.jpg", "url": "https://example.com/5.jpg"}],
        folder_id="folder-1",
    )
    assert last_id == "uploaded-123"
    mock_get.assert_called_once_with("https://example.com/5.jpg", timeout=app.DEFAULT_TIMEOUT)
    assert mock_files.create.call_args.kwargs["body"] == {"name": "5.jpg", "parents": ["folder-1"]}


def test_main_e2e_single_vk_fetch_and_consistent_folder(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "token.json").write_text("{}", encoding="utf-8")

    monkeypatch.setenv("VK_ID", "12345")
    monkeypatch.setenv("VK_TOKEN", "fake_vk_token")
    monkeypatch.setenv("YANDEX_TOKEN", "fake_ya_token")
    monkeypatch.setenv("BACKUP_FOLDER", "Animals")

    albums_calls = []

    def fake_get(url, params=None, timeout=None):
        assert timeout == app.DEFAULT_TIMEOUT
        if url.endswith("/photos.getAlbums"):
            albums_calls.append(params)
            return make_mock_response({"response": {"items": [{"id": 7}]}})
        if url.endswith("/photos.get"):
            return make_mock_response(
                {
                    "response": {
                        "items": [
                            {
                                "date": 1700000123,
                                "likes": {"count": 42, "user_likes": 1},
                                "sizes": [{"type": "z", "width": 1080, "height": 720, "url": "https://example.com/z.jpg"}],
                            }
                        ]
                    }
                }
            )
        if url == "https://example.com/z.jpg":
            return make_mock_response(content=b"img-bytes")
        raise AssertionError(f"Unexpected GET URL: {url}")

    ya_folders = []
    monkeypatch.setattr(app.requests, "get", fake_get)
    monkeypatch.setattr(
        app.requests,
        "put",
        lambda _u, params=None, **_kw: (ya_folders.append(params["path"]), make_mock_response(status_code=201))[1],
    )
    monkeypatch.setattr(app.requests, "post", lambda *_a, **_kw: make_mock_response({"href": "ok"}, status_code=202))
    monkeypatch.setattr(app.Credentials, "from_authorized_user_file", MagicMock(return_value=MagicMock(valid=True)))

    drive_folders = []
    mock_files = MagicMock()
    mock_files.list.return_value.execute.return_value = {"files": []}

    def fake_drive_create(body=None, **_kw):
        call = MagicMock()
        if body and body.get("mimeType") == "application/vnd.google-apps.folder":
            drive_folders.append(body["name"])
            call.execute.return_value = {"id": "drive-folder-id"}
        else:
            call.execute.return_value = {"id": "drive-file-id"}
        return call

    mock_files.create.side_effect = fake_drive_create
    mock_service = MagicMock()
    mock_service.files.return_value = mock_files
    monkeypatch.setattr(app, "build", MagicMock(return_value=mock_service))

    app.main()

    out = capsys.readouterr().out
    assert len(albums_calls) == 1
    assert ya_folders == ["Animals"]
    assert drive_folders == ["Animals"]
    assert "{'folder': 'Animals', 'uploaded': 1, 'skipped': 0}" in out
    assert "Files uploaded successfully with last ID: drive-file-id" in out
