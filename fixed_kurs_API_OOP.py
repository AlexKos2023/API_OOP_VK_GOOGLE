import getpass
import json
import os
from io import BytesIO

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseUpload
from tqdm import tqdm

DEFAULT_TIMEOUT = 15
DEFAULT_FOLDER_NAME = "Animals"
CREDENTIALS_FILE = "credentials.json"
TOKEN_FILE = "token.json"
REPORT_FILE = "report.json"
GOOGLE_SCOPES = ["https://www.googleapis.com/auth/drive.file"]


class VK:
    """Client for fetching user info, photo albums, and largest photo URLs from VK API."""

    API_BASE_URL = "https://api.vk.com/method"

    def __init__(self, access_token, user_id, version="5.199", timeout=DEFAULT_TIMEOUT):
        self.token = access_token
        self.id = user_id
        self.version = version
        self.timeout = timeout
        self.params = {
            "access_token": self.token,
            "v": self.version,
        }

    def _build_url(self, api_method):
        return f"{self.API_BASE_URL}/{api_method}"

    def _request(self, api_method, extra_params=None):
        params = {**self.params, **(extra_params or {})}
        response = requests.get(self._build_url(api_method), params=params, timeout=self.timeout)
        response.raise_for_status()
        data = response.json()
        if "error" in data:
            err = data["error"]
            raise RuntimeError(
                f"VK API error ({err.get('error_code', 'unknown')}): {err.get('error_msg', 'Unknown error')}"
            )
        return data

    def give_me_users_info(self):
        """Return VK user profile payload."""
        return self._request("users.get", {"user_ids": self.id})

    def give_me_folders_id(self):
        """Return list of photo album IDs for the configured VK owner."""
        data = self._request(
            "photos.getAlbums",
            {
                "owner_id": self.id,
                "extended": 1,
                "need_system": 1,
                "photo_sizes": 1,
            },
        )
        items = data.get("response", {}).get("items", [])
        return [item["id"] for item in items]

    def give_me_photos(self, report_path=REPORT_FILE):
        """Collect largest photo variants across albums, ensure unique names, and save report.json."""
        information = []
        used_names = set()

        for album_id in self.give_me_folders_id():
            data = self._request(
                "photos.get",
                {
                    "owner_id": self.id,
                    "album_id": str(album_id),
                    "extended": 1,
                    "rev": 0,
                    "photo_sizes": 1,
                },
            )
            photos = data.get("response", {}).get("items", [])
            for photo in photos:
                sizes = photo.get("sizes") or []
                if not sizes:
                    continue

                largest = dict(
                    max(sizes, key=lambda s: int(s.get("height", 0)) * int(s.get("width", 0)))
                )
                likes_count = photo.get("likes", {}).get("count", 0)
                base_name = f"{likes_count}"
                file_name = f"{base_name}.jpg"

                if file_name in used_names:
                    date_part = photo.get("date", 0)
                    file_name = f"{base_name}_{date_part}.jpg"
                    counter = 1
                    while file_name in used_names:
                        file_name = f"{base_name}_{date_part}_{counter}.jpg"
                        counter += 1

                used_names.add(file_name)
                largest["file_name"] = file_name
                information.append(largest)

        with open(report_path, "w", encoding="utf-8") as report_file:
            json.dump(information, report_file, indent=2, ensure_ascii=False)

        return information


class YANDEX:
    """Client for creating folders and uploading photos by URL to Yandex.Disk."""

    YA_URL = "https://cloud-api.yandex.net/v1/disk/resources"

    def __init__(self, authorization, timeout=DEFAULT_TIMEOUT):
        token = authorization.strip()
        if token and not token.lower().startswith("oauth "):
            token = f"OAuth {token}"
        self.token = token
        self.timeout = timeout
        self.headers = {
            "Accept": "application/json",
            "Authorization": self.token,
        }

    def _build_url(self, api_method=""):
        return self.YA_URL if not api_method else f"{self.YA_URL}/{api_method}"

    def send_photo_in_yandex(self, folder_name, information):
        """Create target folder (ignoring 409 conflict) and upload photos by URL."""
        self.folder_name = folder_name
        folder_resp = requests.put(
            self._build_url(),
            params={"path": folder_name},
            headers=self.headers,
            timeout=self.timeout,
        )
        if folder_resp.status_code not in (201, 409):
            folder_resp.raise_for_status()

        uploaded = 0
        skipped = 0
        for photo in tqdm(information, desc="Uploading to Yandex.Disk"):
            file_name = photo.get("file_name")
            url = photo.get("url")
            if not file_name or not url:
                skipped += 1
                continue

            upload_resp = requests.post(
                self._build_url("upload"),
                params={"path": f"{folder_name}/{file_name}", "url": url},
                headers=self.headers,
                timeout=self.timeout,
            )
            upload_resp.raise_for_status()
            uploaded += 1

        return {"folder": folder_name, "uploaded": uploaded, "skipped": skipped}


class GOOGLE:
    """Client for authenticating and uploading backup photos to Google Drive."""

    def __init__(
        self,
        user_id=None,
        credentials_file=CREDENTIALS_FILE,
        token_file=TOKEN_FILE,
        scopes=None,
        timeout=DEFAULT_TIMEOUT,
    ):
        self.user_id = user_id
        self.credentials_file = credentials_file
        self.token_file = token_file
        self.scopes = scopes or list(GOOGLE_SCOPES)
        self.timeout = timeout

    def _get_credentials(self):
        creds = None
        if os.path.exists(self.token_file):
            creds = Credentials.from_authorized_user_file(self.token_file, self.scopes)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                if not os.path.exists(self.credentials_file):
                    raise FileNotFoundError(
                        f"Google OAuth client secrets file '{self.credentials_file}' not found."
                    )
                flow = InstalledAppFlow.from_client_secrets_file(self.credentials_file, self.scopes)
                creds = flow.run_local_server(port=0)

            with open(self.token_file, "w", encoding="utf-8") as token:
                token.write(creds.to_json())

        return creds

    def _build_service(self):
        return build("drive", "v3", credentials=self._get_credentials())

    def give_me_token_google(self):
        """Authenticate against Google Drive and print the first accessible file if any."""
        try:
            service = self._build_service()
            results = (
                service.files()
                .list(pageSize=1, fields="nextPageToken, files(id, name)")
                .execute()
            )
            items = results.get("files", [])
            if not items:
                print("No files found.")
                return
            print("Files:")
            for item in items:
                print(f"{item['name']} ({item['id']})")
        except HttpError as error:
            print(f"An error occurred: {error}")

    def getFileList(self, N=100):
        """Return mapping of non-trashed Google Drive folder names to their IDs."""
        self.N = N
        service = self._build_service()
        result = (
            service.files()
            .list(
                q="mimeType='application/vnd.google-apps.folder' and trashed=false",
                pageSize=N,
                fields="files(id, name)",
            )
            .execute()
        )
        return {file["name"]: file["id"] for file in result.get("files", [])}

    def give_me_folder_google(self, folder_name, existed_folders=None):
        """Return existing folder ID or create a new Google Drive folder."""
        self.folder_name = folder_name
        if existed_folders is None:
            existed_folders = self.getFileList()
        self.existed_folders = existed_folders

        if folder_name in existed_folders:
            return str(existed_folders[folder_name])

        drive_service = self._build_service()
        folder_metadata = {
            "name": folder_name,
            "mimeType": "application/vnd.google-apps.folder",
        }
        folder = drive_service.files().create(body=folder_metadata, fields="id").execute()
        folder_id = folder.get("id")
        print(f"Создана папка с ID: {folder_id}")
        return folder_id

    def upload_file(self, information, folder_id=None):
        """Download photos and upload them to Google Drive; return last uploaded file ID or None."""
        drive_service = self._build_service()
        self.information = information
        uploaded_ids = []

        for photo in tqdm(information, desc="Uploading to Google Drive"):
            file_name = photo.get("file_name")
            url = photo.get("url")
            if not file_name or not url:
                continue

            response = requests.get(url, timeout=self.timeout)
            response.raise_for_status()

            file_metadata = {"name": file_name}
            if folder_id is not None:
                file_metadata["parents"] = [folder_id]

            media = MediaIoBaseUpload(BytesIO(response.content), mimetype="image/jpeg", resumable=True)
            uploaded = (
                drive_service.files()
                .create(body=file_metadata, media_body=media, fields="id")
                .execute()
            )
            uploaded_ids.append(uploaded.get("id"))

        return uploaded_ids[-1] if uploaded_ids else None


def main():
    """Run VK photo backup to Yandex.Disk and Google Drive using env vars or interactive input."""
    vk_id = os.getenv("VK_ID") or input("Введите VK_ID: ").strip()
    vk_token = os.getenv("VK_TOKEN") or getpass.getpass("Введите TOKEN VK: ").strip()
    ya_token = os.getenv("YANDEX_TOKEN") or getpass.getpass("Введите YANDEX: ").strip()
    folder_name = os.getenv("BACKUP_FOLDER", DEFAULT_FOLDER_NAME)

    try:
        vk = VK(vk_token, vk_id)
        photos = vk.give_me_photos()

        ya = YANDEX(ya_token)
        print(ya.send_photo_in_yandex(folder_name, photos))

        google = GOOGLE()
        google.give_me_token_google()
        folder_id = google.give_me_folder_google(folder_name)
        file_id = google.upload_file(photos, folder_id)
        print(f"Files uploaded successfully with last ID: {file_id}")
    except (RuntimeError, requests.RequestException, FileNotFoundError, HttpError) as exc:
        print(f"Ошибка выполнения: {exc}")
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
