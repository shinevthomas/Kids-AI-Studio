import json
from pathlib import Path

from backend.database import get_episode, update_episode

CLIENT_SECRETS_FILE = Path("client_secrets.json")
TOKEN_FILE = Path("youtube_token.json")
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def youtube_status() -> dict:
    deps_ok = True
    try:
        import googleapiclient.discovery  # noqa: F401
        import google_auth_oauthlib.flow  # noqa: F401
    except ImportError:
        deps_ok = False
    return {
        "deps_installed": deps_ok,
        "client_secrets_exists": CLIENT_SECRETS_FILE.exists(),
        "authenticated": TOKEN_FILE.exists(),
        "ready": deps_ok and CLIENT_SECRETS_FILE.exists(),
    }


def _get_youtube_service():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    if not CLIENT_SECRETS_FILE.exists():
        raise RuntimeError(
            "Missing client_secrets.json in project root. Download OAuth Desktop credentials from Google Cloud Console."
        )

    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRETS_FILE), SCOPES)
            creds = flow.run_local_server(port=0)
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")

    return build("youtube", "v3", credentials=creds)


def _upload_file(
    youtube,
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    privacy: str = "private",
    thumbnail_path: Path | None = None,
) -> str:
    from googleapiclient.http import MediaFileUpload

    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:5000],
            "tags": tags[:15],
            "categoryId": "1",  # Film & Animation
        },
        "status": {
            "privacyStatus": privacy if privacy in ("private", "unlisted", "public") else "private",
            "selfDeclaredMadeForKids": True,
        },
    }
    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        _, response = request.next_chunk()
    video_id = response["id"]

    if thumbnail_path and thumbnail_path.exists():
        try:
            thumb_media = MediaFileUpload(str(thumbnail_path), mimetype="image/jpeg")
            youtube.thumbnails().set(videoId=video_id, media_body=thumb_media).execute()
        except Exception:
            pass
    return video_id


def upload_episode_to_youtube(episode_id: int, privacy: str = "private", include_short: bool = True) -> dict:
    ep = get_episode(episode_id)
    if not ep:
        raise RuntimeError("Episode not found")

    ep_dir = Path("output") / f"ep_{episode_id}"
    full_mp4 = ep_dir / "final_episode.mp4"
    short_mp4 = ep_dir / "short_teaser.mp4"
    thumb_jpg = ep_dir / "thumbnail.jpg"
    kit_json = ep_dir / "youtube_kit.json"

    if not full_mp4.exists():
        raise RuntimeError("final_episode.mp4 not found. Generate the episode first.")

    kit = {}
    if kit_json.exists():
        try:
            kit = json.loads(kit_json.read_text(encoding="utf-8"))
        except Exception:
            kit = {}

    title = kit.get("youtube_title") or ep.get("title") or ep.get("topic") or f"Kids Story Episode {episode_id}"
    desc = kit.get("youtube_description") or f"{title}\n\nMoral: {ep.get('moral', '')}"
    tags = kit.get("youtube_tags") or ["kids story", "cartoon", "moral story", "kids animation"]

    youtube = _get_youtube_service()
    video_id = _upload_file(youtube, full_mp4, title, desc, tags, privacy=privacy, thumbnail_path=thumb_jpg)

    short_id = ""
    if include_short and short_mp4.exists():
        short_title = (kit.get("shorts_caption") or title)[:90] + " #Shorts"
        short_id = _upload_file(youtube, short_mp4, short_title, desc, tags + ["shorts"], privacy=privacy)

    update_episode(episode_id, youtube_video_id=video_id, youtube_short_id=short_id)
    return {"video_id": video_id, "short_id": short_id}
