import json
import math
import shutil
import struct
import subprocess
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from backend.emotion_fx import detect_set_location, draw_emotion_brows, draw_foreground_prop, draw_reaction_badge

STAGE_W, STAGE_H = 1600, 900
OUT_W, OUT_H = 1280, 720
FPS = 24


def find_rhubarb_bin() -> Path | None:
    candidates = [
        Path("tools/rhubarb/rhubarb"),
        Path("tools/Rhubarb-Lip-Sync-1.14.0-Linux/rhubarb"),
    ]
    for p in candidates:
        if p.exists():
            return p.resolve()
    sys_bin = shutil.which("rhubarb")
    return Path(sys_bin) if sys_bin else None


def extract_lipsync_cues(mp3_path: Path, dialog_text: str, language_code: str, work_dir: Path) -> list[tuple[float, float, str]]:
    """Returns [(start_sec, end_sec, mouth_shape)] where shape is one of X,A,B,C,D,E,F,G,H."""
    cache_json = work_dir / f"{mp3_path.stem}_cues.json"
    if cache_json.exists():
        raw = json.loads(cache_json.read_text(encoding="utf-8"))
        return [(float(a), float(b), str(c)) for a, b, c in raw]

    wav_path = work_dir / f"{mp3_path.stem}.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(mp3_path),
            "-ac",
            "1",
            "-ar",
            "16000",
            str(wav_path),
        ],
        check=True,
        capture_output=True,
    )

    cues: list[tuple[float, float, str]] = []
    rhubarb = find_rhubarb_bin()

    if rhubarb:
        out_json = work_dir / f"{mp3_path.stem}_rhubarb.json"
        recognizer = "pocketSphinx" if language_code.startswith("en") else "phonetic"
        cmd = [str(rhubarb), "-f", "json", "-r", recognizer, "-o", str(out_json)]
        if recognizer == "pocketSphinx" and dialog_text.strip():
            txt_path = work_dir / f"{mp3_path.stem}_dialog.txt"
            txt_path.write_text(dialog_text.strip(), encoding="utf-8")
            cmd.extend(["-d", str(txt_path)])
        cmd.append(str(wav_path))

        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0 and out_json.exists():
            data = json.loads(out_json.read_text(encoding="utf-8"))
            cues = [(float(c["start"]), float(c["end"]), str(c["value"])) for c in data.get("mouthCues", [])]

    if not cues:
        cues = _fallback_wav_lipsync(wav_path)

    cache_json.write_text(json.dumps(cues), encoding="utf-8")
    return cues


def _fallback_wav_lipsync(wav_path: Path) -> list[tuple[float, float, str]]:
    """Fast pure-Python RMS energy lip-sync fallback if Rhubarb is unavailable."""
    cues: list[tuple[float, float, str]] = []
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)
    samples = struct.unpack(f"<{len(raw) // 2}h", raw)
    step = max(int(sr * 0.06), 1)
    peak = max((abs(s) for s in samples), default=1) or 1

    shapes = ["C", "D", "E", "B", "F"]
    t = 0.0
    idx = 0
    for i in range(0, len(samples), step):
        chunk = samples[i : i + step]
        rms = math.sqrt(sum(s * s for s in chunk) / max(len(chunk), 1)) / peak
        dur = len(chunk) / sr
        if rms < 0.04:
            sh = "X"
        elif rms < 0.12:
            sh = "A"
        elif rms < 0.24:
            sh = "B"
        elif rms < 0.42:
            sh = shapes[idx % len(shapes)]
        else:
            sh = "D"
        cues.append((t, t + dur, sh))
        t += dur
        idx += 1
    return cues


def detect_cast_style(character_bible: str) -> str:
    txt = (character_bible or "").lower()
    if any(k in txt for k in ("aarav", "diya", "human", "school kid", "boy and", "girl and", "indian kids")):
        return "kids"
    return "animals"


def _draw_mouth(draw: ImageDraw.ImageDraw, cx: int, cy: int, shape: str, scale: float = 1.0) -> None:
    s = scale
    outline = (45, 22, 18, 255)
    inner = (135, 28, 42, 255)
    tongue = (242, 118, 134, 255)
    teeth = (255, 255, 255, 255)
    w = max(int(4 * s), 2)

    if shape == "X":
        draw.arc([cx - 34 * s, cy - 16 * s, cx + 34 * s, cy + 16 * s], 18, 162, fill=outline, width=w + 1)
    elif shape == "A":
        draw.line([cx - 32 * s, cy + 2 * s, cx + 32 * s, cy + 2 * s], fill=outline, width=w + 2)
    elif shape == "B":
        box = [cx - 34 * s, cy - 10 * s, cx + 34 * s, cy + 16 * s]
        draw.rounded_rectangle(box, radius=int(10 * s), fill=teeth, outline=outline, width=w)
        draw.line([cx - 30 * s, cy + 3 * s, cx + 30 * s, cy + 3 * s], fill=outline, width=max(int(2 * s), 1))
    elif shape == "C":
        box = [cx - 36 * s, cy - 16 * s, cx + 36 * s, cy + 26 * s]
        draw.rounded_rectangle(box, radius=int(16 * s), fill=inner, outline=outline, width=w)
        draw.rectangle([cx - 26 * s, cy - 13 * s, cx + 26 * s, cy - 3 * s], fill=teeth)
        draw.pieslice([cx - 22 * s, cy + 6 * s, cx + 22 * s, cy + 34 * s], 180, 360, fill=tongue)
    elif shape == "D":
        box = [cx - 40 * s, cy - 20 * s, cx + 40 * s, cy + 38 * s]
        draw.rounded_rectangle(box, radius=int(24 * s), fill=inner, outline=outline, width=w)
        draw.rounded_rectangle([cx - 28 * s, cy - 17 * s, cx + 28 * s, cy - 5 * s], radius=int(4 * s), fill=teeth)
        draw.ellipse([cx - 24 * s, cy + 12 * s, cx + 24 * s, cy + 34 * s], fill=tongue)
    elif shape == "E":
        box = [cx - 28 * s, cy - 16 * s, cx + 28 * s, cy + 26 * s]
        draw.ellipse(box, fill=inner, outline=outline, width=w)
        draw.ellipse([cx - 16 * s, cy + 8 * s, cx + 16 * s, cy + 24 * s], fill=tongue)
    elif shape == "F":
        box = [cx - 19 * s, cy - 14 * s, cx + 19 * s, cy + 22 * s]
        draw.ellipse(box, fill=inner, outline=outline, width=w)
    elif shape == "G":
        box = [cx - 30 * s, cy - 10 * s, cx + 30 * s, cy + 14 * s]
        draw.rounded_rectangle(box, radius=int(8 * s), fill=inner, outline=outline, width=w)
        draw.rectangle([cx - 24 * s, cy - 8 * s, cx + 24 * s, cy + 4 * s], fill=teeth)
    else:  # H (tongue up)
        box = [cx - 32 * s, cy - 14 * s, cx + 32 * s, cy + 22 * s]
        draw.rounded_rectangle(box, radius=int(14 * s), fill=inner, outline=outline, width=w)
        draw.ellipse([cx - 18 * s, cy - 4 * s, cx + 18 * s, cy + 18 * s], fill=tongue)


def _draw_cartoon_eyes(
    draw: ImageDraw.ImageDraw,
    lx: int,
    rx: int,
    ey: int,
    look_dir: int,
    iris_color: tuple[int, int, int, int],
    blink: bool,
    emotion: str,
    brow_color: tuple[int, int, int, int],
) -> None:
    outline = (38, 24, 18, 255)
    erx, ery = 34, 42
    if emotion == "surprised":
        ery = 48

    for ex in (lx, rx):
        if blink:
            draw.arc([ex - erx, ey - 12, ex + erx, ey + 24], 15, 165, fill=outline, width=7)
        elif emotion == "giggling":
            draw.arc([ex - erx, ey - 18, ex + erx, ey + 26], 195, 345, fill=outline, width=8)
        else:
            draw.ellipse([ex - erx, ey - ery, ex + erx, ey + ery], fill=(255, 255, 255, 255), outline=outline, width=5)
            px = ex + look_dir * 8
            py = ey + 4
            draw.ellipse([px - 20, py - 24, px + 20, py + 24], fill=iris_color)
            draw.ellipse([px - 11, py - 14, px + 11, py + 14], fill=(24, 18, 22, 255))
            # Glossy cartoon catchlights
            draw.ellipse([px - 12, py - 18, px - 1, py - 7], fill=(255, 255, 255, 255))
            draw.ellipse([px + 5, py + 4, px + 11, py + 10], fill=(255, 255, 255, 220))

    # Expressive eyebrows
    by = ey - ery - 18
    draw_emotion_brows(draw, lx, rx, by, emotion, brow_color)

def _render_pip_fox(emotion: str, blink: bool, mouth_shape: str) -> Image.Image:
    """2x supersampled cartoon Pip the Fox (facing slightly right)."""
    W, H = 960, 1040
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    out = (52, 26, 16, 255)
    fur = (242, 126, 38, 255)
    fur_hi = (252, 158, 72, 255)
    cream = (255, 244, 224, 255)
    blue = (37, 99, 235, 255)
    blue_lt = (96, 165, 250, 255)

    # Fluffy tail behind left hip
    d.polygon([(220, 790), (80, 680), (110, 560), (270, 650), (310, 810)], fill=fur, outline=out, width=8)
    d.polygon([(80, 680), (110, 560), (175, 600), (145, 700)], fill=cream, outline=out, width=6)

    # Torso & legs
    d.rounded_rectangle([350, 840, 445, 995], radius=34, fill=fur, outline=out, width=8)
    d.rounded_rectangle([515, 840, 610, 995], radius=34, fill=fur, outline=out, width=8)
    d.rounded_rectangle([335, 945, 455, 1005], radius=26, fill=(75, 42, 28, 255), outline=out, width=7)
    d.rounded_rectangle([505, 945, 625, 1005], radius=26, fill=(75, 42, 28, 255), outline=out, width=7)

    d.ellipse([300, 565, 660, 915], fill=fur, outline=out, width=8)
    d.ellipse([375, 635, 595, 885], fill=cream)

    # Cute arms (slightly raised if excited)
    arm_lift = -45 if emotion in ("excited", "surprised") else 0
    d.rounded_rectangle([245, 630 + arm_lift, 345, 795 + arm_lift], radius=45, fill=fur, outline=out, width=8)
    d.rounded_rectangle([615, 625 + arm_lift, 720, 785 + arm_lift], radius=45, fill=fur, outline=out, width=8)

    # Bright blue scarf
    d.rounded_rectangle([325, 555, 635, 645], radius=36, fill=blue, outline=out, width=8)
    d.rounded_rectangle([350, 572, 610, 600], radius=14, fill=blue_lt)
    d.polygon([(555, 620), (630, 620), (665, 755), (585, 765)], fill=blue, outline=out, width=8)

    # Fox Ears
    d.polygon([(295, 290), (250, 95), (430, 195)], fill=fur, outline=out, width=8)
    d.polygon([(312, 260), (282, 140), (398, 205)], fill=(255, 204, 188, 255))
    d.polygon([(665, 290), (710, 95), (530, 195)], fill=fur, outline=out, width=8)
    d.polygon([(648, 260), (678, 140), (562, 205)], fill=(255, 204, 188, 255))

    # Head base
    d.ellipse([240, 175, 720, 605], fill=fur, outline=out, width=8)
    d.ellipse([310, 200, 645, 340], fill=fur_hi)  # soft forehead highlight

    # Cream fox cheeks / lower muzzle
    d.ellipse([246, 380, 515, 595], fill=cream)
    d.ellipse([445, 380, 714, 595], fill=cream)
    d.ellipse([345, 420, 625, 600], fill=cream)
    d.arc([240, 175, 720, 605], 15, 165, fill=out, width=8)

    # Rosy cheeks
    d.ellipse([295, 435, 370, 480], fill=(255, 138, 128, 150))
    d.ellipse([595, 435, 670, 480], fill=(255, 138, 128, 150))

    # Eyes & eyebrows
    _draw_cartoon_eyes(d, 405, 575, 365, look_dir=1, iris_color=(148, 74, 24, 255), blink=blink, emotion=emotion, brow_color=(120, 48, 14, 255))

    # Button nose
    d.ellipse([462, 425, 526, 468], fill=(42, 24, 20, 255))
    d.ellipse([478, 432, 496, 444], fill=(255, 255, 255, 200))

    # Lip-synced mouth
    _draw_mouth(d, 494, 518, mouth_shape, scale=1.15)
    return img.resize((480, 520), Image.Resampling.LANCZOS)


def _render_milo_turtle(emotion: str, blink: bool, mouth_shape: str) -> Image.Image:
    """2x supersampled cartoon Milo the Turtle with red goggles (facing slightly left)."""
    W, H = 960, 1040
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    out = (26, 54, 30, 255)
    green = (92, 192, 98, 255)
    green_hi = (130, 218, 132, 255)
    shell = (46, 125, 50, 255)
    shell_rim = (245, 214, 118, 255)
    belly = (254, 238, 168, 255)
    red = (229, 57, 53, 255)

    # Shell behind torso
    d.ellipse([330, 520, 770, 920], fill=shell, outline=out, width=8)
    d.ellipse([400, 575, 720, 865], fill=(58, 148, 62, 255), outline=(32, 92, 36, 255), width=6)

    # Sturdy turtle legs
    d.rounded_rectangle([340, 845, 445, 998], radius=38, fill=green, outline=out, width=8)
    d.rounded_rectangle([515, 845, 620, 998], radius=38, fill=green, outline=out, width=8)

    # Rounded belly & shell rim
    d.ellipse([285, 570, 650, 920], fill=shell_rim, outline=out, width=8)
    d.ellipse([315, 600, 615, 895], fill=belly, outline=out, width=6)

    # Arms
    arm_lift = -45 if emotion in ("excited", "surprised") else 0
    d.rounded_rectangle([215, 635 + arm_lift, 325, 790 + arm_lift], radius=46, fill=green, outline=out, width=8)
    d.rounded_rectangle([600, 640 + arm_lift, 705, 790 + arm_lift], radius=46, fill=green, outline=out, width=8)

    # Neck & head
    d.rounded_rectangle([415, 520, 545, 620], radius=30, fill=green, outline=out, width=8)
    d.ellipse([245, 195, 715, 600], fill=green, outline=out, width=8)
    d.ellipse([320, 215, 640, 345], fill=green_hi)

    # Red cartoon goggles resting on forehead
    d.rectangle([255, 225, 705, 265], fill=(64, 38, 38, 255), outline=out, width=5)
    for gx in (375, 555):
        d.ellipse([gx - 68, 168, gx + 68, 286], fill=red, outline=out, width=7)
        d.ellipse([gx - 46, 190, gx + 46, 264], fill=(129, 212, 250, 255), outline=out, width=5)
        d.ellipse([gx - 28, 202, gx - 6, 224], fill=(255, 255, 255, 220))

    # Rosy cheeks
    d.ellipse([285, 445, 360, 490], fill=(255, 148, 140, 145))
    d.ellipse([580, 445, 655, 490], fill=(255, 148, 140, 145))

    # Eyes looking left toward Pip
    _draw_cartoon_eyes(d, 385, 555, 385, look_dir=-1, iris_color=(46, 110, 62, 255), blink=blink, emotion=emotion, brow_color=(28, 86, 36, 255))

    # Lip-synced mouth
    _draw_mouth(d, 466, 515, mouth_shape, scale=1.18)
    return img.resize((480, 520), Image.Resampling.LANCZOS)


def _render_human_kid(is_girl: bool, emotion: str, blink: bool, mouth_shape: str) -> Image.Image:
    from backend.human_rig import render_human_kid
    return render_human_kid(is_girl, emotion, blink, mouth_shape, _draw_cartoon_eyes, _draw_mouth)


CUSTOM_CHAR_DIR = Path("assets/characters")


def _fit_custom_layer(img_path: Path, size: tuple[int, int] = (480, 520)) -> Image.Image:
    raw = Image.open(img_path).convert("RGBA")
    if raw.size == size:
        return raw
    raw.thumbnail((size[0] - 20, size[1] - 16), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    canvas.paste(raw, ((size[0] - raw.width) // 2, size[1] - raw.height - 6), raw)
    return canvas


class SpriteCache:
    """Loads multi-emotion human PNG packs from assets/characters/{kid,friend}/ with seamless mouth lip-sync."""

    def __init__(self, cast_style: str, scale: float = 1.0, debug_grid: bool = False):
        self.cast_style = cast_style
        self.scale = max(0.55, min(1.5, float(scale)))
        self.debug_grid = debug_grid
        self._cache: dict[tuple[str, str, bool, str], Image.Image] = {}
        self._custom = {"kid": self._load_role("kid"), "friend": self._load_role("friend")}

    def _load_role(self, role: str) -> dict | None:
        rdir = CUSTOM_CHAR_DIR / role
        base = rdir / "base.png"
        if not base.exists():
            return None
        cfg = json.loads((rdir / "config.json").read_text(encoding="utf-8")) if (rdir / "config.json").exists() else {}
        poses = {"base": _fit_custom_layer(base)}
        for nm in ("angry", "sad", "excited"):
            fp = rdir / f"{nm}.png"
            if fp.exists():
                poses[nm] = _fit_custom_layer(fp)
        mouths = {sh: _fit_custom_layer(rdir / f"mouth_{sh}.png") for sh in ("X", "A", "B", "C", "D", "E", "F", "G", "H") if (rdir / f"mouth_{sh}.png").exists()}
        blink = _fit_custom_layer(rdir / "blink.png") if (rdir / "blink.png").exists() else None
        return {"poses": poses, "blink": blink, "mouths": mouths, "cfg": cfg}

    def _pick_pose_name(self, poses: dict, emotion: str) -> str:
        if emotion in ("angry", "arguing", "annoyed") and "angry" in poses:
            return "angry"
        if emotion in ("sad", "apologetic", "embarrassed") and "sad" in poses:
            return "sad"
        if emotion in ("excited", "surprised", "giggling") and "excited" in poses:
            return "excited"
        return "base"

    def pose_metrics(self, role: str, emotion: str) -> tuple[int, int]:
        c = self._custom.get(role)
        if not c:
            return 195, 370
        pname = self._pick_pose_name(c["poses"], emotion)
        pcfg = c["cfg"].get("poses", {}).get(pname, c["cfg"])
        return int(pcfg.get("neck_y", 195)), int(pcfg.get("hip_y", 370))

    def get(self, role: str, emotion: str, blink: bool, mouth_shape: str) -> Image.Image:
        key = (role, emotion, blink, mouth_shape)
        if key not in self._cache:
            c = self._custom.get(role)
            if c:
                pname = self._pick_pose_name(c["poses"], emotion)
                img = c["poses"][pname].copy()
                pcfg = c["cfg"].get("poses", {}).get(pname, c["cfg"])
                if blink and c["blink"] is not None:
                    img.alpha_composite(c["blink"])
                elif blink and pcfg.get("eyes"):
                    bd = ImageDraw.Draw(img, "RGBA")
                    for ex0, ey0, ex1, ey1 in pcfg["eyes"]:
                        ecx = (ex0 + ex1) // 2
                        esy = max(4, min(515, ey0 - 5))
                        eskin = img.getpixel((max(4, min(475, ecx)), esy))
                        if eskin[3] < 180:
                            eskin = (234, 184, 146, 255)
                        bd.ellipse([ex0 - 3, ey0 - 3, ex1 + 3, ey1 + 3], fill=(eskin[0], eskin[1], eskin[2], 252))
                        ecy = int(ey0 + (ey1 - ey0) * 0.62)
                        bd.arc([ex0 - 1, ecy - 8, ex1 + 1, ecy + 8], 10, 170, fill=(46, 28, 22, 255), width=3)
                if mouth_shape in c["mouths"]:
                    img.alpha_composite(c["mouths"][mouth_shape])
                elif c["cfg"].get("use_vector_mouth") and mouth_shape != "X":
                    mx = int(pcfg.get("mouth_x", c["cfg"].get("mouth_x", 240)))
                    my = int(pcfg.get("mouth_y", c["cfg"].get("mouth_y", 175)))
                    ms = float(pcfg.get("mouth_scale", c["cfg"].get("mouth_scale", 0.36)))
                    d = ImageDraw.Draw(img, "RGBA")
                    if c["cfg"].get("mask_mouth"):
                        sx = min(475, max(5, mx + (16 if role == "kid" else -16)))
                        sy = min(515, max(5, my - 4))
                        skin = img.getpixel((sx, sy))
                        if skin[3] > 180:
                            rx, ry = int(20 * ms), int(12 * ms)
                            d.ellipse([mx - rx, my - ry, mx + rx, my + ry], fill=(skin[0], skin[1], skin[2], 245))
                    _draw_mouth(d, mx, my, mouth_shape, scale=ms)
            elif self.cast_style == "kids":
                img = _render_human_kid(is_girl=(role == "friend"), emotion=emotion, blink=blink, mouth_shape=mouth_shape)
            else:
                img = _render_milo_turtle(emotion, blink, mouth_shape) if role == "friend" else _render_pip_fox(emotion, blink, mouth_shape)

            if self.debug_grid:
                gd = ImageDraw.Draw(img, "RGBA")
                for gx in range(0, 480, 40):
                    gd.line([(gx, 0), (gx, 520)], fill=(255, 255, 0, 120), width=1)
                    gd.text((gx + 2, 4), str(gx), fill=(255, 255, 0, 230))
                for gy in range(0, 520, 40):
                    gd.line([(0, gy), (480, gy)], fill=(0, 255, 255, 120), width=1)
                    gd.text((4, gy + 2), str(gy), fill=(0, 255, 255, 230))

            if abs(self.scale - 1.0) > 0.01:
                img = img.resize((max(60, int(round(480 * self.scale))), max(65, int(round(520 * self.scale)))), Image.Resampling.LANCZOS)
            self._cache[key] = img
        return self._cache[key]


def _mouth_at_time(cues: list[tuple[float, float, str]], local_t: float) -> str:
    for start, end, val in cues:
        if start <= local_t < end:
            return val
    return "X"


def _make_shadow(width: int, height: int) -> Image.Image:
    sh = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse([12, 8, width - 12, height - 8], fill=(12, 18, 28, 115))
    return sh.filter(ImageFilter.GaussianBlur(10))


def _build_watermark(cfg: dict) -> Image.Image | None:
    from PIL import ImageFont
    logo_path = Path(cfg.get("watermark_logo") or "assets/logo.png")
    if logo_path.exists():
        try:
            logo = Image.open(logo_path).convert("RGBA")
            logo.thumbnail((180, 64), Image.Resampling.LANCZOS)
            r, g, b, a = logo.split()
            return Image.merge("RGBA", (r, g, b, a.point(lambda px: int(px * 0.90))))
        except Exception:
            pass
    text = (cfg.get("watermark_text") or "").strip()
    if not text:
        return None
    font = ImageFont.load_default()
    for fp in ("/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if Path(fp).exists():
            font = ImageFont.truetype(fp, size=26)
            break
    bb = ImageDraw.Draw(Image.new("RGBA", (600, 90))).textbbox((0, 0), text, font=font)
    w, h = (bb[2] - bb[0]) + 36, (bb[3] - bb[1]) + 22
    badge = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bd = ImageDraw.Draw(badge)
    bd.rounded_rectangle([0, 0, w - 1, h - 1], radius=16, fill=(15, 23, 42, 195), outline=(250, 204, 21, 240), width=3)
    bd.text((18 - bb[0], 11 - bb[1]), text, font=font, fill=(255, 255, 255, 250))
    return badge


def _compute_layout(cfg: dict) -> dict:
    scale = max(0.55, min(1.5, float(cfg.get("character_scale", 1.0))))
    y_off = int(cfg.get("character_y_offset", 0))
    x_inset = int(cfg.get("character_x_inset", 0))
    sw, sh = int(round(480 * scale)), int(round(520 * scale))
    left_cx, right_cx, feet_y = 430 + x_inset, 1170 - x_inset, 846 + y_off
    return {
        "scale": scale, "sw": sw, "sh": sh,
        "left_x": left_cx - sw // 2, "right_x": right_cx - sw // 2,
        "base_y": feet_y - int(round(502 * scale)),
        "left_cx": left_cx, "right_cx": right_cx, "feet_y": feet_y,
        "wide_zoom": max(1.0, min(1.3, float(cfg.get("wide_zoom", 1.03)))),
        "speaker_zoom": max(1.05, min(1.5, float(cfg.get("speaker_zoom", 1.28)))),
    }


def render_cartoon_scene(
    bg_image_path: Path,
    audio_path: Path,
    ass_path: Path,
    scene_duration: float,
    turn_timeline: list[dict],
    cast_style: str,
    out_path: Path,
    set_location: str = "outdoor",
    scenery_hint: str = "",
    scene_action: str = "standing",
) -> None:
    if out_path.exists():
        return
    from backend.living_world import build_scrolling_stage, detect_environment, draw_living_world, sample_scrolling_frame
    from backend.studio_config import load_studio_config

    cfg = load_studio_config()
    lay = _compute_layout(cfg)
    watermark = _build_watermark(cfg)
    env = detect_environment(set_location, scenery_hint)
    prop_loc = detect_set_location(set_location, scenery_hint)
    is_walking = (scene_action or "").strip().lower() == "walking" and env not in ("classroom", "living_room", "dining_table")

    bg_stage = ImageOps.fit(Image.open(bg_image_path).convert("RGB"), (STAGE_W, STAGE_H), method=Image.Resampling.LANCZOS)
    bg_stage = ImageEnhance.Color(bg_stage).enhance(1.08)
    from backend.walk_rig import apply_scene_light, compute_scene_tint, draw_grounded_shadow, render_walking_sprite
    wide_bg = build_scrolling_stage(bg_stage) if is_walking else None
    scene_tint = compute_scene_tint(bg_stage)

    sh_w, sh_h = max(80, int(round(330 * lay["scale"]))), max(24, int(round(56 * lay["scale"])))
    shadow = _make_shadow(sh_w, sh_h)
    sprites = SpriteCache(cast_style, scale=lay["scale"])
    total_frames = max(int(round(scene_duration * FPS)), 1)
    ffmpeg_log = out_path.with_suffix(".ffmpeg.log")

    from backend.ambience_sfx import generate_scene_ambience
    amb_path = out_path.with_suffix(".amb.wav")
    generate_scene_ambience(env, scene_duration + 0.5, amb_path)

    cmd = [
        "ffmpeg", "-y", "-nostats", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{OUT_W}x{OUT_H}", "-r", str(FPS), "-i", "-",
        "-i", str(audio_path), "-i", str(amb_path),
        "-filter_complex",
        f"[0:v]ass={ass_path.as_posix()},format=yuv420p[vout];"
        "[1:a]volume=1.0[vo];[2:a]volume=0.22[amb];"
        "[vo][amb]amix=inputs=2:duration=first:normalize=0[aout]",
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-r", str(FPS), "-video_track_timescale", "24000", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
        "-t", f"{scene_duration:.3f}", str(out_path),
    ]

    cam_cx, cam_cy, cam_zoom, bond_shift = STAGE_W / 2.0, STAGE_H / 2.0, lay["wide_zoom"], 0.0

    with open(ffmpeg_log, "wb") as log_fh:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log_fh)
        try:
            assert proc.stdin is not None
            for f_idx in range(total_frames):
                t = f_idx / FPS
                active = next((tr for tr in turn_timeline if tr["start"] <= t < tr["end"]), None)
                active_role = active["role"] if active else "narrator"
                active_emotion = active["emotion"] if active else "cheerful"

                kid_mouth = _mouth_at_time(active["cues"], t - active["speech_start"]) if (active and active_role == "kid") else "X"
                friend_mouth = _mouth_at_time(active["cues"], t - active["speech_start"]) if (active and active_role == "friend") else "X"
                kid_emotion = active_emotion if active_role == "kid" else ("warm" if active_emotion in ("sad", "apologetic") else "cheerful")
                friend_emotion = active_emotion if active_role == "friend" else ("warm" if active_emotion in ("sad", "apologetic") else "cheerful")

                kid_blink = (t % 3.7) > 3.55
                friend_blink = ((t + 1.6) % 4.1) > 3.95

                # Emotional bond distance: move closer when comforting/warm, step apart when arguing
                target_bond = 46.0 if active_emotion in ("warm", "apologetic", "sad") else (-28.0 if active_emotion in ("angry", "arguing") else 0.0)
                bond_shift += (target_bond - bond_shift) * 0.07

                # Walk-and-talk vs grounded face-to-face standing/seated
                walk_phase = t * 6.4
                stage = sample_scrolling_frame(wide_bg, t, speed=96.0) if wide_bg is not None else bg_stage.copy()
                draw_living_world(stage, env, t)

                if is_walking:
                    # Stroll side-by-side left-to-right in natural depth stagger
                    kx = int(lay["left_x"] + 90 + bond_shift * 0.5)
                    fx = int(lay["left_x"] + 390 - bond_shift * 0.5)
                    ky_base = lay["base_y"] + 8
                    fy_base = lay["base_y"] - 10
                else:
                    kx = int(lay["left_x"] + bond_shift + (int(math.sin(t * 26) * 4) if (active_role == "kid" and active_emotion in ("angry", "arguing")) else 0))
                    fx = int(lay["right_x"] - bond_shift + (int(math.sin(t * 26) * 4) if (active_role == "friend" and active_emotion in ("angry", "arguing")) else 0))
                    ky_base = lay["base_y"]
                    fy_base = lay["base_y"]

                from backend.arm_motion import animate_arms
                k_ny, k_hy = sprites.pose_metrics("kid", kid_emotion)
                f_ny, f_hy = sprites.pose_metrics("friend", friend_emotion)

                kid_raw = sprites.get("kid", kid_emotion, kid_blink, kid_mouth)
                fr_raw = sprites.get("friend", friend_emotion, friend_blink, friend_mouth)

                if is_walking:
                    kid_sp = render_walking_sprite(kid_raw, k_hy, walk_phase, flip_h=False)
                    fr_sp = render_walking_sprite(fr_raw, f_hy, walk_phase + 2.6, flip_h=True)
                else:
                    kid_sp = kid_raw
                    fr_sp = fr_raw

                kid_sp = animate_arms(kid_sp, k_ny, k_hy, t, (active_role == "kid" and kid_mouth != "X") or is_walking, kid_emotion)
                fr_sp = animate_arms(fr_sp, f_ny, f_hy, t + 0.8, (active_role == "friend" and friend_mouth != "X") or is_walking, friend_emotion)
                kid_sp = apply_scene_light(kid_sp, scene_tint, 0.11)
                fr_sp = apply_scene_light(fr_sp, scene_tint, 0.11)

                # Grounded shoe shadows + depth-ordered paste (rear character first when walking)
                if is_walking:
                    draw_grounded_shadow(stage, fx, fy_base, fr_sp.width, fr_sp.height, True, walk_phase + 2.6)
                    stage.paste(fr_sp, (fx, fy_base), fr_sp)
                    draw_grounded_shadow(stage, kx, ky_base, kid_sp.width, kid_sp.height, True, walk_phase)
                    stage.paste(kid_sp, (kx, ky_base), kid_sp)
                else:
                    draw_grounded_shadow(stage, kx, ky_base, kid_sp.width, kid_sp.height, False, 0.0)
                    draw_grounded_shadow(stage, fx, fy_base, fr_sp.width, fr_sp.height, False, 0.0)
                    stage.paste(kid_sp, (kx, ky_base), kid_sp)
                    stage.paste(fr_sp, (fx, fy_base), fr_sp)

                if active_role == "kid" and active_emotion in ("angry", "arguing", "sad", "apologetic", "embarrassed", "excited", "surprised", "curious"):
                    draw_reaction_badge(stage, kx + lay["sw"] - 70, lay["base_y"] + 85, active_emotion, t)
                elif active_role == "friend" and active_emotion in ("angry", "arguing", "sad", "apologetic", "embarrassed", "excited", "surprised", "curious"):
                    draw_reaction_badge(stage, fx + 70, lay["base_y"] + 85, active_emotion, t)

                if not is_walking:
                    draw_foreground_prop(stage, prop_loc)

                if t < 1.2 or active_role == "narrator" or is_walking:
                    target_cx, target_cy, target_zoom = 800.0, 450.0, lay["wide_zoom"]
                elif active_role == "kid":
                    target_cx, target_cy, target_zoom = float(lay["left_cx"] + 195), float(lay["feet_y"] - int(378 * lay["scale"])), lay["speaker_zoom"]
                else:
                    target_cx, target_cy, target_zoom = float(lay["right_cx"] - 195), float(lay["feet_y"] - int(378 * lay["scale"])), lay["speaker_zoom"]

                cam_cx += (target_cx - cam_cx) * 0.085
                cam_cy += (target_cy - cam_cy) * 0.085
                cam_zoom += (target_zoom - cam_zoom) * 0.085

                cw, ch = STAGE_W / cam_zoom, STAGE_H / cam_zoom
                x0 = max(0.0, min(STAGE_W - cw, cam_cx - cw / 2.0))
                y0 = max(0.0, min(STAGE_H - ch, cam_cy - ch / 2.0))
                frame = stage.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((OUT_W, OUT_H), Image.Resampling.BILINEAR)
                if watermark is not None:
                    frame.paste(watermark, (OUT_W - watermark.width - 28, 22), watermark)
                proc.stdin.write(frame.tobytes())
            proc.stdin.close()
            proc.wait()
        except Exception:
            proc.kill()
            proc.wait()
            raise
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg cartoon render error: {ffmpeg_log.read_text(encoding='utf-8', errors='ignore')[-300:]}")
