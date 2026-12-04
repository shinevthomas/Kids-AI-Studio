import math
import re
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

CHAR_DIR = Path("assets/characters")
FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
)


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in FONT_CANDIDATES:
        if Path(fp).exists():
            return ImageFont.truetype(fp, size=size)
    return ImageFont.load_default()


def _clean_hook(title: str, thumb_hook: str = "") -> str:
    raw = (thumb_hook or "").strip()
    if raw:
        words = re.findall(r"[A-Za-z0-9'!?-]+", raw)[:4]
        return " ".join(words).upper()
    stop = {"aarav", "diya", "and", "the", "of", "a", "an", "in", "on", "to", "for", "with"}
    words = [w for w in re.findall(r"[A-Za-z0-9']+", title or "BIG SURPRISE") if w.lower() not in stop]
    pick = (words or ["BIG", "SURPRISE"])[:3]
    return (" ".join(pick) + "?!").upper()


def _pick_poses(scenes: list | None) -> tuple[str, str]:
    emos = set()
    for sc in scenes or []:
        lines = sc.get("dialogue", []) if isinstance(sc, dict) else getattr(sc, "dialogue", [])
        for ln in lines:
            e = (ln.get("emotion") if isinstance(ln, dict) else getattr(ln, "emotion", "")) or ""
            emos.add(e.lower())
    if emos & {"angry", "arguing", "annoyed"}:
        return "angry", "excited"
    if emos & {"sad", "apologetic"}:
        return "sad", "excited"
    return "excited", "base"


def _load_closeup_sticker(role: str, pose: str, target_h: int, outline_passes: int = 2) -> Image.Image | None:
    rdir = CHAR_DIR / role
    fp = rdir / f"{pose}.png"
    if not fp.exists():
        fp = rdir / "base.png"
    if not fp.exists():
        return None

    img = Image.open(fp).convert("RGBA")
    bbox = img.getbbox()
    if bbox:
        img = img.crop(bbox)
    # Waist-up close-up crop so facial expressions look huge on mobile screens
    cw, ch = img.size
    img = img.crop((0, 0, cw, int(ch * 0.72)))
    scale = target_h / max(1, img.height)
    img = img.resize((max(1, int(img.width * scale)), target_h), Image.Resampling.LANCZOS)

    pad = 28
    padded = Image.new("RGBA", (img.width + pad * 2, img.height + pad * 2), (0, 0, 0, 0))
    padded.paste(img, (pad, pad), img)

    alpha = padded.getchannel("A")
    dilated = alpha
    for _ in range(outline_passes):
        dilated = dilated.filter(ImageFilter.MaxFilter(9))

    shadow_a = dilated.filter(ImageFilter.GaussianBlur(8)).point(lambda p: int(p * 0.58))
    shadow = Image.merge("RGBA", (
        Image.new("L", padded.size, 8),
        Image.new("L", padded.size, 12),
        Image.new("L", padded.size, 24),
        shadow_a,
    ))
    sticker = Image.merge("RGBA", (
        Image.new("L", padded.size, 255),
        Image.new("L", padded.size, 255),
        Image.new("L", padded.size, 255),
        dilated,
    ))

    out = Image.new("RGBA", padded.size, (0, 0, 0, 0))
    out.alpha_composite(shadow, (7, 9))
    out.alpha_composite(sticker, (0, 0))
    out.alpha_composite(padded, (0, 0))
    return out


def _draw_sunburst(canvas: Image.Image, cx: int, cy: int) -> None:
    w, h = canvas.size
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    radius = int(math.hypot(w, h))
    for i in range(0, 360, 20):
        a0, a1 = math.radians(i), math.radians(i + 9)
        pts = [
            (cx, cy),
            (cx + int(math.cos(a0) * radius), cy + int(math.sin(a0) * radius)),
            (cx + int(math.cos(a1) * radius), cy + int(math.sin(a1) * radius)),
        ]
        d.polygon(pts, fill=(255, 238, 120, 42))
    # Subtle dark top/edge vignette for strong text contrast
    for y in range(0, int(h * 0.34)):
        a = int(125 * (1.0 - y / (h * 0.34)))
        d.line([(0, y), (w, y)], fill=(8, 12, 26, a))
    canvas.paste(Image.alpha_composite(canvas.convert("RGBA"), ov).convert("RGB"))


def _draw_bold_headline(canvas: Image.Image, text: str, cx: int, y_top: int, max_w: int, max_size: int) -> int:
    d = ImageDraw.Draw(canvas, "RGBA")
    words = text.split()
    lines = [text]
    if len(words) >= 3:
        mid = len(words) // 2
        lines = [" ".join(words[:mid]), " ".join(words[mid:])]

    size = max_size
    while size > 36:
        f = _font(size)
        if all((d.textbbox((0, 0), ln, font=f, stroke_width=10)[2] - d.textbbox((0, 0), ln, font=f, stroke_width=10)[0]) <= max_w for ln in lines):
            break
        size -= 4
    f = _font(size)
    stroke = max(6, size // 10)
    y = y_top
    palette = [(255, 232, 46, 255), (255, 255, 255, 255)]
    for idx, ln in enumerate(lines):
        bb = d.textbbox((0, 0), ln, font=f, stroke_width=stroke)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        tx = cx - tw // 2 - bb[0]
        ty = y - bb[1]
        # Thick drop shadow + crisp dark outline + bright yellow/white fill
        d.text((tx, ty + 8), ln, font=f, fill=(10, 14, 28, 235), stroke_width=stroke + 2, stroke_fill=(10, 14, 28, 235))
        d.text((tx, ty), ln, font=f, fill=palette[idx % 2], stroke_width=stroke, stroke_fill=(15, 23, 42, 255))
        y += th + 12
    return y


def _prepare_bg(ep_dir: Path, size: tuple[int, int]) -> Image.Image:
    bgs = sorted(ep_dir.glob("scene_*_bg.jpg"))
    src = bgs[0] if bgs else (Path("output/stage_preview.jpg") if Path("output/stage_preview.jpg").exists() else None)
    if src is not None:
        bg = ImageOps.fit(Image.open(src).convert("RGB"), size, method=Image.Resampling.LANCZOS)
        bg = bg.filter(ImageFilter.GaussianBlur(4.5))
        bg = ImageEnhance.Color(bg).enhance(1.25)
        bg = ImageEnhance.Contrast(bg).enhance(1.12)
        return bg
    return Image.new("RGB", size, (30, 64, 140))


def generate_catchy_thumbnails(ep_dir: Path, title: str, thumb_hook: str = "", scenes: list | None = None) -> tuple[Path, Path]:
    hook = _clean_hook(title, thumb_hook)
    kid_pose, fr_pose = _pick_poses(scenes)

    # 1) 16:9 YouTube Episode Thumbnail (1280x720)
    t16 = _prepare_bg(ep_dir, (1280, 720))
    _draw_sunburst(t16, 640, 420)
    kid_sp = _load_closeup_sticker("kid", kid_pose, target_h=565)
    fr_sp = _load_closeup_sticker("friend", fr_pose, target_h=565)
    if kid_sp is not None:
        t16.paste(kid_sp, (25, 720 - kid_sp.height + 24), kid_sp)
    if fr_sp is not None:
        t16.paste(fr_sp, (1280 - fr_sp.width - 25, 720 - fr_sp.height + 24), fr_sp)

    # Top-center hook text (kept clear of bottom-right duration badge)
    _draw_bold_headline(t16, hook, cx=640, y_top=24, max_w=1120, max_size=108)
    # Channel brand badge in top-left corner
    d16 = ImageDraw.Draw(t16, "RGBA")
    bf = _font(24)
    d16.rounded_rectangle([24, 22, 212, 66], radius=14, fill=(15, 23, 42, 220), outline=(250, 204, 21, 255), width=3)
    d16.text((42, 30), "KIDS STUDIO", font=bf, fill=(250, 204, 21, 255))

    thumb_16 = ep_dir / "thumbnail.jpg"
    t16.save(thumb_16, format="JPEG", quality=92, optimize=True)

    # 2) 9:16 YouTube Shorts Custom Cover (1080x1920)
    t9 = _prepare_bg(ep_dir, (1080, 1920))
    _draw_sunburst(t9, 540, 1020)
    kid_v = _load_closeup_sticker("kid", kid_pose, target_h=690)
    fr_v = _load_closeup_sticker("friend", fr_pose, target_h=690)
    if kid_v is not None:
        t9.paste(kid_v, (-20, 740), kid_v)
    if fr_v is not None:
        t9.paste(fr_v, (1080 - fr_v.width + 20, 740), fr_v)

    _draw_bold_headline(t9, hook, cx=540, y_top=330, max_w=960, max_size=118)
    d9 = ImageDraw.Draw(t9, "RGBA")
    d9.rounded_rectangle([290, 1460, 790, 1545], radius=26, fill=(250, 204, 21, 250), outline=(15, 23, 42, 255), width=5)
    pf = _font(38)
    bb = d9.textbbox((0, 0), "AARAV & DIYA", font=pf)
    d9.text((540 - (bb[2] - bb[0]) // 2, 1480), "AARAV & DIYA", font=pf, fill=(15, 23, 42, 255))

    thumb_9 = ep_dir / "short_thumbnail.jpg"
    t9.save(thumb_9, format="JPEG", quality=92, optimize=True)
    return thumb_16, thumb_9


def _probe_duration(video_path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
        text=True,
    ).strip()
    return float(out or 0.0)


def build_viral_short(full_mp4: Path, out_short_mp4: Path, title: str, thumb_hook: str = "") -> Path:
    """Renders a vertical 1080x1920 YouTube Short with top hook banner + Related Video CTA."""
    if not full_mp4.exists():
        return out_short_mp4
    dur = _probe_duration(full_mp4)
    start_s = 4.2 if dur > 22.0 else 0.0
    clip_len = min(46.0, max(8.0, dur - start_s - 3.5)) if dur > 15.0 else max(5.0, dur)

    hook = _clean_hook(title, thumb_hook)
    ov = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov, "RGBA")

    # Top hook text inside Shorts safe zone (y=210..480)
    _draw_bold_headline(ov, hook, cx=540, y_top=225, max_w=960, max_size=92)

    # Gold frame border around the 1040x652 sharp action window (x=20..1060, y=540..1192)
    d.rounded_rectangle([14, 534, 1066, 1198], radius=22, outline=(250, 204, 21, 245), width=7)

    # Bottom CTA pill positioned safely above YouTube Shorts' bottom text overlay
    d.rounded_rectangle([180, 1245, 900, 1335], radius=28, fill=(250, 204, 21, 245), outline=(15, 23, 42, 255), width=5)
    cf = _font(34)
    cta = "WATCH FULL EPISODE BELOW"
    bb = d.textbbox((0, 0), cta, font=cf)
    d.text((540 - (bb[2] - bb[0]) // 2, 1270), cta, font=cf, fill=(15, 23, 42, 255))

    ov_path = out_short_mp4.with_suffix(".overlay.png")
    ov.save(ov_path, format="PNG")

    try:
        cmd = [
            "ffmpeg", "-y", "-nostats", "-loglevel", "error",
            "-ss", f"{start_s:.2f}", "-t", f"{clip_len:.2f}", "-i", str(full_mp4),
            "-i", str(ov_path),
            "-filter_complex",
            "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=18:2,eq=brightness=-0.12:saturation=1.2[bg];"
            "[0:v]scale=1160:-2,crop=1040:652[fg];"
            "[bg][fg]overlay=20:540[comp];"
            "[comp][1:v]overlay=0:0,format=yuv420p[vout]",
            "-map", "[vout]", "-map", "0:a?",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-r", "24", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
            str(out_short_mp4),
        ]
        subprocess.run(cmd, check=True)
    finally:
        ov_path.unlink(missing_ok=True)
    return out_short_mp4