import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
from google import genai
from PIL import Image, ImageDraw

load_dotenv(".env")
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"].strip())
MODELS = ["gemini-3.5-flash", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.1-flash-lite"]

PROMPT = """Locate BOTH eyes of this 480x520 cartoon character and return ONLY valid JSON with 0-1000 normalized boxes [ymin, xmin, ymax, xmax]:
{
  "left_eye": [ymin, xmin, ymax, xmax],
  "right_eye": [ymin, xmin, ymax, xmax]
}
Rules:
- Wrap each eye tightly including the iris and eyelashes, NOT the eyebrow above it.
- Return strictly JSON, no markdown."""


def detect_eyes(img_path: Path) -> list[list[int]]:
    src = Image.open(img_path).convert("RGBA")
    bg = Image.new("RGB", src.size, (225, 228, 235))
    bg.paste(src, (0, 0), src)
    w, h = src.size

    last_err = ""
    for m in MODELS:
        try:
            resp = client.models.generate_content(model=m, contents=[PROMPT, bg])
            match = re.search(r"\{.*\}", (resp.text or "").strip(), re.S)
            if not match:
                continue
            data = json.loads(match.group(0))
            boxes = []
            for key in ("left_eye", "right_eye"):
                ymin, xmin, ymax, xmax = data[key]
                x0, y0 = int(round(xmin / 1000.0 * w)), int(round(ymin / 1000.0 * h))
                x1, y1 = int(round(xmax / 1000.0 * w)), int(round(ymax / 1000.0 * h))
                if x1 > x0 + 4 and y1 > y0 + 4:
                    boxes.append([x0, y0, x1, y1])
            if boxes:
                return boxes
        except Exception as exc:
            last_err = str(exc)
    raise RuntimeError(f"Eye calibration failed for {img_path}: {last_err}")


def draw_closed_eyes(img: Image.Image, eye_boxes: list[list[int]]) -> None:
    d = ImageDraw.Draw(img, "RGBA")
    w, h = img.size
    for x0, y0, x1, y1 in eye_boxes:
        cx = (x0 + x1) // 2
        sy = max(4, min(h - 5, y0 - 5))
        skin = img.getpixel((max(4, min(w - 5, cx)), sy))
        if skin[3] < 180:
            skin = (234, 184, 146, 255)
        pad_x, pad_y = 3, 3
        d.ellipse([x0 - pad_x, y0 - pad_y, x1 + pad_x, y1 + pad_y], fill=(skin[0], skin[1], skin[2], 252))
        cy = int(y0 + (y1 - y0) * 0.62)
        d.arc([x0 - 1, cy - 8, x1 + 1, cy + 8], 10, 170, fill=(46, 28, 22, 255), width=3)


def main():
    sheet = Image.new("RGB", (480 * 4, 520 * 2), (24, 32, 52))
    for r_idx, role in enumerate(("kid", "friend")):
        rdir = Path("assets/characters") / role
        cfg_path = rdir / "config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
        poses = cfg.setdefault("poses", {})

        for c_idx, pose in enumerate(("base", "angry", "sad", "excited")):
            fp = rdir / f"{pose}.png"
            if not fp.exists():
                continue
            eyes = detect_eyes(fp)
            poses.setdefault(pose, {})["eyes"] = eyes
            print(f"Eyes {role}/{pose}.png -> {eyes}")

            preview = Image.open(fp).convert("RGBA")
            draw_closed_eyes(preview, eyes)
            ImageDraw.Draw(preview).text((12, 10), f"{role}/{pose} BLINK", fill=(250, 204, 21, 255))
            tile = Image.new("RGB", (480, 520), (32, 44, 68))
            tile.paste(preview, (0, 0), preview)
            sheet.paste(tile, (c_idx * 480, r_idx * 520))

        cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")

    out = Path("output/blink_check.jpg")
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, format="JPEG", quality=92)
    print(f"Saved blink preview -> {out} (http://localhost:8000/output/blink_check.jpg)")


if __name__ == "__main__":
    main()