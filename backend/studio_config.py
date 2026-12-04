import json
from pathlib import Path

CONFIG_PATH = Path("assets/studio_config.json")

DEFAULT_CONFIG = {
    "intro_badge": "KIDS STUDIO",
    "outro_heading": "THANKS FOR WATCHING KIDS STUDIO!",
    "outro_cta": "LIKE  •  SHARE  •  SUBSCRIBE",
    "watermark_text": "Kids Studio",
    "watermark_logo": "assets/logo.png",
    "character_scale": 1.0,
    "character_y_offset": 0,
    "character_x_inset": 0,
    "wide_zoom": 1.03,
    "speaker_zoom": 1.28,
}


def load_studio_config() -> dict:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not CONFIG_PATH.exists():
        CONFIG_PATH.write_text(json.dumps(DEFAULT_CONFIG, indent=2), encoding="utf-8")
        return dict(DEFAULT_CONFIG)
    try:
        user_cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        user_cfg = {}
    merged = dict(DEFAULT_CONFIG)
    merged.update(user_cfg)
    return merged
