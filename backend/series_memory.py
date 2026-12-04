import json
from datetime import date
from pathlib import Path

MEMORY_PATH = Path("assets/series_memory.json")

DEFAULT_MEMORY = {
    "season": 1,
    "show_name": "Kids Studio Daily",
    "characters": {
        "kid": "Aarav — energetic, expressive, sometimes stubborn or quick to jump to conclusions, but deeply caring.",
        "friend": "Diya — sharp, playful, dramatic when annoyed, great at explaining things, always loyal."
    },
    "episodes": []
}


def load_series_memory() -> dict:
    MEMORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not MEMORY_PATH.exists():
        MEMORY_PATH.write_text(json.dumps(DEFAULT_MEMORY, indent=2), encoding="utf-8")
        return dict(DEFAULT_MEMORY)
    try:
        data = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
        for k, v in DEFAULT_MEMORY.items():
            data.setdefault(k, v)
        return data
    except Exception:
        return dict(DEFAULT_MEMORY)


def build_memory_context() -> str:
    mem = load_series_memory()
    eps = mem.get("episodes", [])
    next_num = len(eps) + 1
    lines = [
        f"SERIES CONTINUITY: Season {mem.get('season', 1)}, Episode {next_num}.",
        f"Personality of 'kid': {mem['characters']['kid']}",
        f"Personality of 'friend': {mem['characters']['friend']}",
    ]
    if eps:
        lines.append("RECENT EPISODES (reference naturally in 1-2 lines so viewers feel continuity):")
        for ep in eps[-5:]:
            lines.append(
                f"- Ep {ep.get('ep_num')}: {ep.get('title')} — {ep.get('summary')} "
                f"(Hook: {ep.get('next_hook', '')})"
            )
    else:
        lines.append("This is Episode 1 of Season 1 — establish their fun everyday friendship dynamic.")
    return "\n".join(lines)


def record_episode_memory(episode_id: int, title: str, summary: str, moral: str, next_hook: str) -> None:
    mem = load_series_memory()
    eps = [e for e in mem.get("episodes", []) if e.get("episode_id") != episode_id]
    eps.append({
        "episode_id": episode_id,
        "ep_num": len(eps) + 1,
        "date": str(date.today()),
        "title": title,
        "summary": summary or moral,
        "moral": moral,
        "next_hook": next_hook,
    })
    mem["episodes"] = eps[-30:]
    MEMORY_PATH.write_text(json.dumps(mem, indent=2, ensure_ascii=False), encoding="utf-8")
