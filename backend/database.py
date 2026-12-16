import os
import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path(os.getenv("DB_PATH", "kids_studio.db"))

DEFAULT_CHARACTER_BIBLE = (
    "Pip, a cheerful little orange fox cub wearing a bright blue scarf and a tiny green backpack. "
    "2D Pixar-style colorful watercolor children's storybook illustration, soft warm lighting, "
    "clean details, no text, no watermark."
)


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                character_bible TEXT NOT NULL,
                voice_name TEXT NOT NULL,
                num_scenes INTEGER NOT NULL,
                daily_run_hour INTEGER NOT NULL,
                auto_enabled INTEGER NOT NULL,
                render_mode TEXT NOT NULL DEFAULT '2d'
            );

            CREATE TABLE IF NOT EXISTS trends (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                source TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS episodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                title TEXT DEFAULT '',
                moral TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'planned',
                scheduled_date TEXT NOT NULL,
                progress_text TEXT DEFAULT 'Waiting to start',
                video_path TEXT DEFAULT '',
                short_path TEXT DEFAULT '',
                error_msg TEXT DEFAULT '',
                youtube_video_id TEXT DEFAULT '',
                youtube_short_id TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );
            """
        )
        for alter_sql in (
            "ALTER TABLE settings ADD COLUMN render_mode TEXT NOT NULL DEFAULT '2d'",
            "ALTER TABLE episodes ADD COLUMN youtube_video_id TEXT DEFAULT ''",
            "ALTER TABLE episodes ADD COLUMN youtube_short_id TEXT DEFAULT ''",
        ):
            try:
                conn.execute(alter_sql)
            except sqlite3.OperationalError:
                pass
        conn.execute(
            """
            INSERT OR IGNORE INTO settings (id, character_bible, voice_name, num_scenes, daily_run_hour, auto_enabled, render_mode)
            VALUES (1, ?, 'en-IN-NeerjaNeural', 3, 2, 0, '2d')
            """,
            (DEFAULT_CHARACTER_BIBLE,),
        )


def get_settings() -> dict:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
        data = dict(row)
        data.setdefault("render_mode", "2d")
        return data


def update_settings(data: dict) -> dict:
    render_mode = "3d" if str(data.get("render_mode", "2d")).lower() == "3d" else "2d"
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE settings
            SET character_bible = ?, voice_name = ?, num_scenes = ?, daily_run_hour = ?, auto_enabled = ?, render_mode = ?
            WHERE id = 1
            """,
            (
                data["character_bible"],
                data["voice_name"],
                int(data["num_scenes"]),
                int(data["daily_run_hour"]),
                1 if data["auto_enabled"] else 0,
                render_mode,
            ),
        )
    return get_settings()


def list_trends() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM trends ORDER BY id DESC LIMIT 12").fetchall()
        return [dict(r) for r in rows]


def replace_trends(items: list[dict]) -> list[dict]:
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        conn.execute("DELETE FROM trends")
        for item in items:
            conn.execute(
                "INSERT INTO trends (title, source, created_at) VALUES (?, ?, ?)",
                (item["title"], item["source"], now),
            )
    return list_trends()


def list_episodes() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM episodes ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


def get_episode(episode_id: int) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM episodes WHERE id = ?", (episode_id,)).fetchone()
        return dict(row) if row else None


def create_episode(topic: str, scheduled_date: str) -> dict:
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO episodes (topic, scheduled_date, status, progress_text, created_at)
            VALUES (?, ?, 'planned', 'Queued in planner', ?)
            """,
            (topic.strip(), scheduled_date, now),
        )
        ep_id = cur.lastrowid
    return get_episode(ep_id)


def update_episode(episode_id: int, **fields) -> None:
    if not fields:
        return
    cols = ", ".join(f"{k} = ?" for k in fields.keys())
    vals = list(fields.values()) + [episode_id]
    with get_conn() as conn:
        conn.execute(f"UPDATE episodes SET {cols} WHERE id = ?", vals)


def delete_episode(episode_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM episodes WHERE id = ?", (episode_id,))
