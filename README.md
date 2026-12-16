# Kids AI Studio

**Live Application:** [https://kids-ai-studio.onrender.com](https://kids-ai-studio.onrender.com)

An automated AI kids' cartoon episode studio built with FastAPI, Gemini, Edge-TTS, Rhubarb Lip Sync, FFmpeg, and optional Blender 3D (EEVEE).

## Features
- **Production Desk & Autopilot:** Queue story ideas or fetch fresh topics via **Trend Radar** (`Google Trends` / `YouTube` + `Gemini`), with daily scheduled generation (`APScheduler`).
- **2D & 3D Render Modes:** Switch between **2D Lip-Sync Studio** and **3D Blender EEVEE** (`blender_studio/engine_3d.py`, local Blender runs).
- **Script & Scene Editor:** Draft, edit dialogue/morals, and re-render individual scenes without regenerating the whole episode.
- **Multi-Language Dubbing:** Dub existing episodes across English (`en-US`, `en-IN`), Hindi (`hi-IN`), and Malayalam (`ml-IN`).
- **Audio Polish:** Action/emotion SFX (`backend/ambience_sfx.py`) and automatic BGM sidechain ducking during speech.
- **16:9 + 9:16 Shorts & YouTube Upload:** Exports full episodes, vertical Shorts, custom thumbnails, SEO Upload Kits, and supports direct YouTube Data API v3 uploads (`client_secrets.json`).
- **Password Protection:** Built-in login page and signed session cookie (`STUDIO_USERNAME` / `STUDIO_PASSWORD`).

## Quick Start (Local)
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

## Environment Variables
Create a `.env` file (or set in your cloud host):
```env
GEMINI_API_KEY=your_gemini_api_key
STUDIO_USERNAME=admin
STUDIO_PASSWORD=your_password
# Optional:
# YOUTUBE_API_KEY=your_youtube_data_api_key
# DB_PATH=kids_studio.db
```

## Docker / Render Deployment
Includes [`Dockerfile`](Dockerfile), [`.dockerignore`](.dockerignore), and [`render.yaml`](render.yaml) with `/api/health` health checks.
