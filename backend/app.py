import threading
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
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
from backend.video_engine import generate_episode_pipeline


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Path("output").mkdir(exist_ok=True)
    init_db()
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(title="Kids AI Episode Studio", lifespan=lifespan)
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
