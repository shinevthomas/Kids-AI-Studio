import base64
import json
import os
import time
from collections import deque
from pathlib import Path

import requests
from dotenv import load_dotenv
from PIL import Image

load_dotenv(".env")
ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
URL = f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/ai/run/@cf/black-forest-labs/flux-1-schnell"

CHARACTERS = {
    "kid": {
        "desc": (
            "Full-body 2D anime cartoon Indian boy named Aarav, age 10, realistic human cartoon proportions, "
            "messy short black hair, warm brown skin, blue collared school shirt with red tie, dark navy shorts, "
            "white socks and blue sneakers, anatomically accurate human hands with five fingers and proportioned legs, "
            "clean Studio Ghibli cel-shaded animation character sheet style, facing three-quarter right"
        ),
        "poses": {
            "base": "friendly warm closed-mouth smile, natural relaxed talking stance, one hand gesturing softly",
            "angry": "angry furrowed eyebrows, puffed annoyed expression with closed mouth, hands on hips leaning slightly forward",
            "sad": "sad downcast eyes, closed worried mouth, slumped shoulders with hands lowered in front",
            "excited": "bright wide joyful eyes, happy closed smile, both hands raised enthusiastically",
        },
    },
    "friend": {
        "desc": (
            "Full-body 2D anime cartoon Indian girl named Diya, age 10, realistic human cartoon proportions, "
            "brown hair in a lively side ponytail with pink hair tie, warm light brown skin, pastel pink t-shirt under "
            "a light green pinafore dress, white socks and pink sneakers, anatomically accurate human hands with five fingers "
            "and proportioned legs, clean Studio Ghibli cel-shaded animation character sheet style, facing three-quarter left"
        ),
        "poses": {
            "base": "friendly warm closed-mouth smile, natural talking pose with one index finger gently raised explaining",
            "angry": "annoyed furrowed eyebrows, stern closed mouth, arms crossed firmly across chest",
            "sad": "soft sad eyebrows, closed upset mouth, hands clasped gently in front looking sympathetic",
            "excited": "sparkling joyful eyes, happy closed smile, hands clasped warmly near chest",
        },
    },
}


def generate_png(prompt: str) -> Image.Image:
    from io import BytesIO
    full_prompt = (
        f"{prompt}. Single centered character standing head-to-toe with full shoes visible, "
        "isolated on a completely flat pure solid white background (#FFFFFF), zero background objects, "
        "no floor shadow, no text, no watermark, crisp dark cartoon outlines."
    )
    last_err = ""
    for attempt in range(1, 5):
        try:
            resp = requests.post(
                URL,
                headers={"Authorization": f"Bearer {API_TOKEN}"},
                json={"prompt": full_prompt, "steps": 4},
                timeout=90,
            )
            if resp.ok:
                raw = base64.b64decode(resp.json()["result"]["image"])
                return Image.open(BytesIO(raw)).convert("RGBA")
            last_err = f"Cloudflare API ({resp.status_code}): {resp.text[:240]}"
            if resp.status_code not in (500, 502, 503, 504):
                break
        except Exception as exc:
            last_err = str(exc)
        wait_s = attempt * 4
        print(f"  Temporary error (attempt {attempt}/4), retrying in {wait_s}s...")
        time.sleep(wait_s)
    raise RuntimeError(last_err)


def remove_white_bg(img: Image.Image, thresh: int = 38) -> Image.Image:
    w, h = img.size
    px = img.load()
    corners = [px[2, 2][:3], px[w - 3, 2][:3], px[2, h - 3][:3], px[w - 3, h - 3][:3]]
    bg = tuple(sum(c[i] for c in corners) // 4 for i in range(3))

    def dist(rgb):
        return abs(rgb[0] - bg[0]) + abs(rgb[1] - bg[1]) + abs(rgb[2] - bg[2])

    visited = bytearray(w * h)
    q = deque()
    for x in range(w):
        q.append((x, 0))
        q.append((x, h - 1))
    for y in range(h):
        q.append((0, y))
        q.append((w - 1, y))

    while q:
        x, y = q.popleft()
        idx = y * w + x
        if visited[idx]:
            continue
        visited[idx] = 1
        r, g, b, a = px[x, y]
        d = dist((r, g, b))
        if d <= thresh * 3:
            px[x, y] = (r, g, b, 0)
            if x > 0: q.append((x - 1, y))
            if x < w - 1: q.append((x + 1, y))
            if y > 0: q.append((x, y - 1))
            if y < h - 1: q.append((x, y + 1))
        elif d <= thresh * 4:
            px[x, y] = (r, g, b, int(a * 0.45))

    bbox = img.getbbox()
    if bbox:
        img = img.crop(bbox)
    img.thumbnail((450, 505), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (480, 520), (0, 0, 0, 0))
    canvas.paste(img, ((480 - img.width) // 2, 520 - img.height - 4), img)
    return canvas


def main():
    if not ACCOUNT_ID or not API_TOKEN:
        raise SystemExit("Missing CLOUDFLARE_ACCOUNT_ID or CLOUDFLARE_API_TOKEN in .env")
    for role, info in CHARACTERS.items():
        role_dir = Path("assets/characters") / role
        role_dir.mkdir(parents=True, exist_ok=True)
        for pose_name, pose_desc in info["poses"].items():
            out_path = role_dir / f"{pose_name}.png"
            if out_path.exists():
                print(f"Skipping existing {role}/{pose_name}.png")
                continue
            print(f"Generating {role}/{pose_name}.png ...")
            raw = generate_png(f"{info['desc']}, {pose_desc}")
            clean = remove_white_bg(raw)
            clean.save(out_path, format="PNG")
            time.sleep(1.5)
        cfg = {"use_vector_mouth": True, "mask_mouth": True, "mouth_x": 240, "mouth_y": 148, "mouth_scale": 0.48}
        (role_dir / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        print(f"Saved {role} character pack -> {role_dir}")


if __name__ == "__main__":
    main()