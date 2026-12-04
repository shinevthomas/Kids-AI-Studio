import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageOps
from backend.cartoon_stage import OUT_H, OUT_W, STAGE_H, STAGE_W, SpriteCache, _build_watermark, _compute_layout, _make_shadow, detect_cast_style
from backend.database import get_settings
from backend.local_scenery import paint_local_cartoon_scenery
from backend.studio_config import load_studio_config

use_grid = "--grid" in sys.argv
cfg = load_studio_config()
lay = _compute_layout(cfg)
settings = get_settings()
cast_style = detect_cast_style(settings["character_bible"])

bgs = sorted(Path("output").glob("ep_*/scene_1_scenery.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
bg_path = Path("output/_preview_bg.jpg")
if bgs:
    bg_src = bgs[0]
else:
    paint_local_cartoon_scenery("sunny colorful woodland park meadow", bg_path)
    bg_src = bg_path

stage = ImageOps.fit(Image.open(bg_src).convert("RGB"), (STAGE_W, STAGE_H), method=Image.Resampling.LANCZOS)
sh_w = max(80, int(round(330 * lay["scale"])))
sh_h = max(24, int(round(56 * lay["scale"])))
shadow = _make_shadow(sh_w, sh_h)
stage.paste(shadow, (lay["left_cx"] - sh_w // 2, lay["feet_y"] - sh_h // 2), shadow)
stage.paste(shadow, (lay["right_cx"] - sh_w // 2, lay["feet_y"] - sh_h // 2), shadow)

sprites = SpriteCache(cast_style, scale=lay["scale"], debug_grid=use_grid)
stage.paste(sprites.get("kid", "cheerful", False, "C"), (lay["left_x"], lay["base_y"]), sprites.get("kid", "cheerful", False, "C"))
stage.paste(sprites.get("friend", "curious", False, "X"), (lay["right_x"], lay["base_y"]), sprites.get("friend", "curious", False, "X"))

crop_w, crop_h = STAGE_W / lay["wide_zoom"], STAGE_H / lay["wide_zoom"]
x0, y0 = (STAGE_W - crop_w) / 2, (STAGE_H - crop_h) / 2
frame = stage.crop((int(x0), int(y0), int(x0 + crop_w), int(y0 + crop_h))).resize((OUT_W, OUT_H), Image.Resampling.LANCZOS)

wm = _build_watermark(cfg)
if wm is not None:
    frame.paste(wm, (OUT_W - wm.width - 28, 22), wm)

out = Path("output/stage_preview.jpg")
frame.save(out, format="JPEG", quality=92)
print("PREVIEW SAVED ->", out.resolve(), "| Watermark size:", wm.size if wm else None)
