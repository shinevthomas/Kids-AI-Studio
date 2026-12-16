import base64
import hashlib
import hmac
import os
import secrets
import threading
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

from urllib.parse import parse_qs

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

load_dotenv()

from backend.database import (
    create_episode,
    delete_episode,
    get_episode,
    get_settings,
    init_db,
    list_episodes,
    list_trends,
    update_settings,
)
from backend.scheduler import start_scheduler, stop_scheduler
from backend.trends import refresh_trending_ideas
from backend.video_engine import (
    EpisodeScript,
    dub_episode,
    generate_episode_pipeline,
    generate_script_only,
    regenerate_single_scene,
)
from backend.youtube_uploader import upload_episode_to_youtube, youtube_status


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Path("output").mkdir(exist_ok=True)
    init_db()
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(title="Kids AI Episode Studio", lifespan=lifespan)


def _session_token(user: str, pwd: str) -> str:
    return hmac.new(pwd.encode("utf-8"), f"kids-studio:{user}".encode("utf-8"), hashlib.sha256).hexdigest()


def _login_html(error: str = "") -> str:
    err_html = f'<div class="err">{error}</div>' if error else ""
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>Kids AI Studio — Login</title>
  <style>
    body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b1020;color:#e8eefc;font-family:system-ui,-apple-system,sans-serif}}
    .card{{width:100%;max-width:360px;background:#131b31;border:1px solid rgba(255,255,255,.1);border-radius:16px;padding:28px;box-shadow:0 20px 50px rgba(0,0,0,.45)}}
    h1{{margin:0 0 6px;font-size:20px}}
    p{{margin:0 0 18px;font-size:13px;color:#93a3c8}}
    label{{display:block;font-size:12px;color:#93a3c8;margin:12px 0 6px}}
    input{{width:100%;box-sizing:border-box;padding:10px 12px;border-radius:10px;border:1px solid rgba(255,255,255,.14);background:#0b1020;color:#fff;font-size:14px}}
    button{{width:100%;margin-top:18px;padding:11px;border:0;border-radius:10px;background:#f5c451;color:#111;font-weight:700;font-size:14px;cursor:pointer}}
    .err{{background:rgba(239,68,68,.15);border:1px solid rgba(239,68,68,.4);color:#fca5a5;padding:8px 10px;border-radius:8px;font-size:12.5px;margin-bottom:10px}}
  </style>
</head>
<body>
  <form class="card" method="post" action="/login">
    <h1>Kids AI Studio</h1>
    <p>Sign in to access your animation workspace</p>
    {err_html}
    <label>Username</label>
    <input name="username" autocomplete="username" required autofocus />
    <label>Password</label>
    <input name="password" type="password" autocomplete="current-password" required />
    <button type="submit">Sign In</button>
  </form>
</body>
</html>"""


@app.middleware("http")
async def studio_auth_middleware(request: Request, call_next):
    studio_pass = os.getenv("STUDIO_PASSWORD", "").strip()
    if not studio_pass or request.url.path in ("/api/health", "/login"):
        return await call_next(request)

    studio_user = os.getenv("STUDIO_USERNAME", "admin").strip() or "admin"
    expected_cookie = _session_token(studio_user, studio_pass)
    cookie_val = request.cookies.get("studio_session", "")
    if cookie_val and secrets.compare_digest(cookie_val, expected_cookie):
        return await call_next(request)

    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Basic "):
        try:
            decoded = base64.b64decode(auth_header[6:]).decode("utf-8")
            user, _, pwd = decoded.partition(":")
            if secrets.compare_digest(user, studio_user) and secrets.compare_digest(pwd, studio_pass):
                return await call_next(request)
        except Exception:
            pass

    if request.url.path.startswith("/api/"):
        return Response(
            content="Authentication required",
            status_code=401,
            headers={"WWW-Authenticate": 'Basic realm="Kids AI Studio"'},
        )
    return HTMLResponse(_login_html(), status_code=401)


@app.get("/login")
def login_page():
    return HTMLResponse(_login_html())


@app.post("/login")
async def login_submit(request: Request):
    raw = (await request.body()).decode("utf-8")
    form = parse_qs(raw)
    username = (form.get("username") or [""])[0]
    password = (form.get("password") or [""])[0]
    studio_pass = os.getenv("STUDIO_PASSWORD", "").strip()
    studio_user = os.getenv("STUDIO_USERNAME", "admin").strip() or "admin"
    if not studio_pass or (secrets.compare_digest(username.strip(), studio_user) and secrets.compare_digest(password, studio_pass)):
        resp = RedirectResponse(url="/", status_code=303)
        if studio_pass:
            resp.set_cookie(
                "studio_session",
                _session_token(studio_user, studio_pass),
                httponly=True,
                samesite="lax",
                max_age=60 * 60 * 24 * 7,
            )
        return resp
    return HTMLResponse(_login_html("Invalid username or password."), status_code=401)


@app.get("/api/health")
def api_health():
    return {"status": "ok"}


app.mount("/output", StaticFiles(directory="output"), name="output")


class EpisodeCreate(BaseModel):
    topic: str
    scheduled_date: str = ""


class SettingsUpdate(BaseModel):
    character_bible: str
    voice_name: str
    num_scenes: int
    daily_run_hour: int
    auto_enabled: bool
    render_mode: str = "2d"


class DubRequest(BaseModel):
    voice_name: str


class YouTubeUploadRequest(BaseModel):
    privacy: str = "private"
    include_short: bool = True


@app.get("/")
def home():
    return FileResponse("frontend/index.html")


@app.get("/api/episodes")
def api_list_episodes():
    return list_episodes()


@app.post("/api/episodes")
def api_create_episode(payload: EpisodeCreate):
    if not payload.topic.strip():
        raise HTTPException(status_code=400, detail="Topic cannot be empty")
    sched = payload.scheduled_date.strip() or date.today().isoformat()
    return create_episode(payload.topic, sched)


@app.delete("/api/episodes/{episode_id}")
def api_delete_episode(episode_id: int):
    delete_episode(episode_id)
    return {"ok": True}


@app.post("/api/episodes/{episode_id}/generate")
def api_generate_episode(episode_id: int):
    ep = get_episode(episode_id)
    if not ep:
        raise HTTPException(status_code=404, detail="Episode not found")
    if ep["status"] == "generating":
        return {"status": "already_running"}
    threading.Thread(target=generate_episode_pipeline, args=(episode_id,), daemon=True).start()
    return {"status": "started"}


@app.post("/api/episodes/{episode_id}/script")
def api_generate_script_only(episode_id: int):
    ep = get_episode(episode_id)
    if not ep:
        raise HTTPException(status_code=404, detail="Episode not found")
    if ep["status"] == "generating":
        return {"status": "already_running"}
    threading.Thread(target=generate_script_only, args=(episode_id,), daemon=True).start()
    return {"status": "started"}


@app.get("/api/episodes/{episode_id}/script")
def api_get_script(episode_id: int):
    script_path = Path("output") / f"ep_{episode_id}" / "script.json"
    if not script_path.exists():
        raise HTTPException(status_code=404, detail="Script not generated yet")
    import json
    return json.loads(script_path.read_text(encoding="utf-8"))


@app.put("/api/episodes/{episode_id}/script")
def api_save_script(episode_id: int, payload: EpisodeScript):
    ep = get_episode(episode_id)
    if not ep:
        raise HTTPException(status_code=404, detail="Episode not found")
    ep_dir = Path("output") / f"ep_{episode_id}"
    ep_dir.mkdir(parents=True, exist_ok=True)
    (ep_dir / "script.json").write_text(payload.model_dump_json(indent=2), encoding="utf-8")
    from backend.database import update_episode
    update_episode(episode_id, title=payload.title, moral=payload.moral, progress_text="Script ready to edit & render")
    return {"ok": True}


@app.post("/api/episodes/{episode_id}/scenes/{scene_num}/regenerate")
def api_regenerate_scene(episode_id: int, scene_num: int):
    ep = get_episode(episode_id)
    if not ep:
        raise HTTPException(status_code=404, detail="Episode not found")
    if ep["status"] == "generating":
        return {"status": "already_running"}
    threading.Thread(target=regenerate_single_scene, args=(episode_id, scene_num), daemon=True).start()
    return {"status": "started"}


@app.post("/api/episodes/{episode_id}/dub")
def api_dub_episode(episode_id: int, payload: DubRequest):
    ep = get_episode(episode_id)
    if not ep:
        raise HTTPException(status_code=404, detail="Episode not found")
    if ep["status"] == "generating":
        return {"status": "already_running"}
    threading.Thread(target=dub_episode, args=(episode_id, payload.voice_name), daemon=True).start()
    return {"status": "started"}


@app.get("/api/youtube/status")
def api_youtube_status():
    return youtube_status()


@app.post("/api/episodes/{episode_id}/youtube-upload")
def api_youtube_upload(episode_id: int, payload: YouTubeUploadRequest):
    try:
        return upload_episode_to_youtube(episode_id, privacy=payload.privacy, include_short=payload.include_short)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/trends")
def api_list_trends():
    return list_trends()


@app.post("/api/trends/refresh")
def api_refresh_trends():
    return refresh_trending_ideas()


@app.get("/api/settings")
def api_get_settings():
    return get_settings()


@app.post("/api/settings")
def api_update_settings(payload: SettingsUpdate):
    return update_settings(payload.model_dump())

from backend.studio_routes import mount_studio_ui
mount_studio_ui(app)
