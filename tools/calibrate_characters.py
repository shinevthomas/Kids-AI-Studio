import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
from google import genai
from PIL import Image, ImageDraw

from backend.cartoon_stage import _draw_mouth

load_dotenv(".env")
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"].strip())
MODELS = ["gemini-3.5-flash", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.1-flash-lite"]

PROMPT = """Analyze this cartoon character image (480x520) and return ONLY valid JSON with integer 0-1000 normalized coordinates:
{
  "mouth_box": [ymin, xmin, ymax, xmax],
  "neck_y": int,
  "hip_y": int
}
Rules:
- mouth_box must tightly wrap ONLY the character's lips/mouth (NOT the nose, NOT the eyes, NOT the cheek).
- neck_y is the vertical position of the neck/collar just below the chin.
- hip_y is the vertical position of the waist/hips just below the hands/elbows.
Return strictly JSON, no markdown."""


def detect_pose(img_path: Path) -> dict:
    # Composite on light gray so Gemini sees transparent edges clearly
    src = Image.open(img_path).convert("RGBA")
    bg = Image.new("RGB", src.size, (225, 228, 235))
    bg.paste(src, (0, 0), src)

    last_err = ""
    for m in MODELS:
        try:
            resp = client.models.generate_content(model=m, contents=[PROMPT, bg])
            raw = (resp.text or "").strip()
            match = re.search(r"\{.*\}", raw, re.S)
            if not match:
                continue
            data = json.loads(match.group(0))
            ymin, xmin, ymax, xmax = data["mouth_box"]
            w, h = src.size
            mx = int(round(((xmin + xmax) / 2.0) / 1000.0 * w))
            my = int(round(((ymin + ymax) / 2.0) / 1000.0 * h))
            mw_px = max(14.0, ((xmax - xmin) / 1000.0) * w)
            mscale = round(max(0.26, min(0.46, mw_px / 88.0)), 2)
            neck_y = int(round(max(120, min(260, (data.get("neck_y", 360) / 1000.0) * h))))
            hip_y = int(round(max(neck_y + 90, min(430, (data.get("hip_y", 720) / 1000.0) * h))))
            return {"mouth_x": mx, "mouth_y": my, "mouth_scale": mscale, "neck_y": neck_y, "hip_y": hip_y}
        except Exception as exc:
            last_err = str(exc)
    raise RuntimeError(f"Vision calibration failed for {img_path}: {last_err}")


def main():
    sheet = Image.new("RGB", (480 * 4, 520 * 2), (24, 32, 52))
    for r_idx, role in enumerate(("kid", "friend")):
        rdir = Path("assets/characters") / role
        poses_cfg = {}
        for c_idx, pose in enumerate(("base", "angry", "sad", "excited")):
            fp = rdir / f"{pose}.png"
            if not fp.exists():
                continue
            info = detect_pose(fp)
            poses_cfg[pose] = info
            print(f"Calibrated {role}/{pose}.png -> {info}")

            # Draw open mouth preview onto verification contact sheet
            preview = Image.open(fp).convert("RGBA")
            d = ImageDraw.Draw(preview, "RGBA")
            mx, my, ms = info["mouth_x"], info["mouth_y"], info["mouth_scale"]
            sx = min(475, max(5, mx + (16 if role == "kid" else -16)))
            sy = min(515, max(5, my - 4))
            skin = preview.getpixel((sx, sy))
            if skin[3] > 180:
                rx, ry = int(20 * ms), int(12 * ms)
                d.ellipse([mx - rx, my - ry, mx + rx, my + ry], fill=(skin[0], skin[1], skin[2], 245))
            _draw_mouth(d, mx, my, "C", scale=ms)
            d.text((12, 10), f"{role}/{pose} ({mx},{my}) s={ms}", fill=(250, 204, 21, 255))

            tile = Image.new("RGB", (480, 520), (32, 44, 68))
            tile.paste(preview, (0, 0), preview)
            sheet.paste(tile, (c_idx * 480, r_idx * 520))

        base_info = poses_cfg.get("base", {"mouth_x": 240, "mouth_y": 175, "mouth_scale": 0.36, "neck_y": 195, "hip_y": 370})
        cfg = {
            "use_vector_mouth": True,
            "mask_mouth": True,
            "mouth_x": base_info["mouth_x"],
            "mouth_y": base_info["mouth_y"],
            "mouth_scale": base_info["mouth_scale"],
            "neck_y": base_info["neck_y"],
            "hip_y": base_info["hip_y"],
            "poses": poses_cfg,
        }
        (rdir / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")

    out = Path("output/mouth_check.jpg")
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, format="JPEG", quality=92)
    print(f"Saved visual check -> {out} (open http://localhost:8000/output/mouth_check.jpg)")


if __name__ == "__main__":
    main()