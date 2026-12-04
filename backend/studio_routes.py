import json
import subprocess
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.studio_config import CONFIG_PATH, DEFAULT_CONFIG, load_studio_config


class StudioConfigUpdate(BaseModel):
    intro_badge: str | None = None
    outro_heading: str | None = None
    outro_cta: str | None = None
    watermark_text: str | None = None
    watermark_logo: str | None = None
    character_scale: float | None = None
    character_y_offset: int | None = None
    character_x_inset: int | None = None
    wide_zoom: float | None = None
    speaker_zoom: float | None = None


def mount_studio_ui(app: FastAPI) -> None:
    static_dir = Path("frontend/static")
    static_dir.mkdir(parents=True, exist_ok=True)

    already_mounted = any(getattr(r, "path", None) == "/static" for r in app.routes)
    if not already_mounted:
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.get("/api/studio-config")
    def get_studio_config():
        return load_studio_config()

    @app.post("/api/studio-config")
    def save_studio_config(payload: StudioConfigUpdate):
        cfg = load_studio_config()
        updates = payload.model_dump(exclude_none=True)
        cfg.update(updates)
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        return cfg

    @app.post("/api/studio-config/reset")
    def reset_studio_config():
        cfg = dict(DEFAULT_CONFIG)
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        return cfg

    @app.post("/api/stage-preview")
    def render_stage_preview(grid: bool = False):
        script = Path("tools/preview_stage.py")
        if not script.exists():
            raise HTTPException(status_code=404, detail="tools/preview_stage.py not found")
        cmd = [sys.executable, str(script)]
        if grid:
            cmd.append("--grid")
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise HTTPException(status_code=500, detail=res.stderr[-300:] or "Preview render failed")
        return {"ok": True, "url": "/output/stage_preview.jpg"}
