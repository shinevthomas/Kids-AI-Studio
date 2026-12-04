import threading
from datetime import date, datetime

from apscheduler.schedulers.background import BackgroundScheduler

from backend.database import create_episode, get_settings, list_episodes, list_trends
from backend.trends import refresh_trending_ideas
from backend.video_engine import generate_episode_pipeline

_scheduler = BackgroundScheduler()


def _daily_check() -> None:
    settings = get_settings()
    if not settings["auto_enabled"]:
        return

    now = datetime.now()
    if now.hour != int(settings["daily_run_hour"]):
        return

    today_str = date.today().isoformat()
    episodes = list_episodes()

    # Do not start a second job if one is already running or finished today
    for ep in episodes:
        if ep["status"] == "generating":
            return
        if ep["scheduled_date"] == today_str and ep["status"] == "ready":
            return

    # Pick the oldest planned episode, or auto-create one from trends
    planned = [ep for ep in reversed(episodes) if ep["status"] == "planned"]
    if planned:
        target = planned[0]
    else:
        trends = list_trends() or refresh_trending_ideas()
        topic = trends[0]["title"] if trends else "Pip the Fox Discovers a Magical Rainbow"
        target = create_episode(topic=topic, scheduled_date=today_str)

    threading.Thread(target=generate_episode_pipeline, args=(target["id"],), daemon=True).start()


def start_scheduler() -> None:
    if not _scheduler.running:
        _scheduler.add_job(_daily_check, "interval", minutes=20, id="daily_episode_check", replace_existing=True)
        _scheduler.start()


def stop_scheduler() -> None:
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
