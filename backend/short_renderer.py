import json
import math
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from backend.arm_motion import animate_arms
from backend.cartoon_stage import SpriteCache
from backend.database import get_settings
from backend.living_world import detect_environment, draw_living_world
from backend.packaging_pro import _clean_hook, _font
from backend.walk_rig import apply_scene_light, compute_scene_tint, draw_grounded_shadow

W, H = 720, 1280  # Fast CPU render, upscaled cleanly to 1080x1920
FPS = 24


def _probe_dur(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        text=True,
    ).strip()
    return float(out or 0.0)


def _find_scene_bg(ep_dir: Path, scene_idx: int) -> Path | None:
    """Finds the actual painted Flux background regardless of naming convention."""
    candidates = [
        ep_dir / f"scene_{scene_idx}_scenery.jpg",
        ep_dir / f"scene_{scene_idx}_scenery.png",
        ep_dir / f"scene_{scene_idx}_bg.jpg",
        ep_dir / f"scene_{scene_idx}_bg.png",
        ep_dir / f"scene_{scene_idx}.jpg",
        ep_dir / f"scene_{scene_idx}.png",
        ep_dir / f"bg_{scene_idx}.jpg",
        ep_dir / f"bg_{scene_idx}.png",
    ]
    for c in candidates:
        if c.exists() and c.stat().st_size > 2000:
            return c
    # Fallback: any background image in the episode folder
    for pat in ("*bg*.jpg", "*bg*.png", "scene_*.jpg", "scene_*.png"):
        matches = sorted(ep_dir.glob(pat))
        if matches:
            return matches[min(scene_idx - 1, len(matches) - 1)]
    return None


def _load_cues(rhubarb_json: Path) -> list[tuple[float, float, str]]:
    if not rhubarb_json.exists():
        return []
    try:
        data = json.loads(rhubarb_json.read_text(encoding="utf-8"))
        return [(float(c["start"]), float(c["end"]), str(c["value"])) for c in data.get("mouthCues", [])]
    except Exception:
        return []


def _mouth_at(cues: list[tuple[float, float, str]], t: float) -> str:
    for s, e, v in cues:
        if s <= t <= e:
            return v
    return "X"


def _wrap_caption(text: str, font: ImageFont.FreeTypeFont, max_w: int, draw: ImageDraw.ImageDraw) -> list[str]:
    words = text.split()
    lines, cur = [], []
    for w in words:
        test = " ".join(cur + [w])
        bb = draw.textbbox((0, 0), test, font=font, stroke_width=4)
        if bb[2] - bb[0] <= max_w or not cur:
            cur.append(w)
        else:
            lines.append(" ".join(cur))
            cur = [w]
    if cur:
        lines.append(" ".join(cur))
    return lines[:3]


def _collect_hook_lines(ep_dir: Path, max_sec: float = 44.0) -> list[dict]:
    script_path = ep_dir / "script.json"
    if not script_path.exists():
        return []
    sc = json.loads(script_path.read_text(encoding="utf-8"))
    picked, total = [], 0.0

    for s_idx, scene in enumerate(sc.get("scenes", []), start=1):
        bg_path = _find_scene_bg(ep_dir, s_idx)
        env = detect_environment(scene.get("location", ""), scene.get("scenery", ""))
        for l_idx, line in enumerate(scene.get("dialogue", []), start=1):
            wav = ep_dir / f"scene_{s_idx}_line_{l_idx}.wav"
            mp3 = ep_dir / f"scene_{s_idx}_line_{l_idx}.mp3"
            audio = wav if (wav.exists() and wav.stat().st_size > 500) else (mp3 if (mp3.exists() and mp3.stat().st_size > 500) else None)
            if audio is None:
                continue
            dur = _probe_dur(audio)
            if dur <= 0.15:
                continue
            if total >= 38.0 and (total + dur) > max_sec:
                return picked
            role_raw = str(line.get("speaker") or line.get("role") or "kid").lower()
            role = "friend" if ("diya" in role_raw or "friend" in role_raw) else ("narrator" if "narrator" in role_raw else "kid")
            picked.append({
                "scene_idx": s_idx,
                "bg_path": bg_path,
                "env": env,
                "audio": audio,
                "dur": dur,
                "role": role,
                "emotion": str(line.get("emotion") or "happy").lower(),
                "text": str(line.get("text") or "").strip(),
                "cues": _load_cues(ep_dir / f"scene_{s_idx}_line_{l_idx}_rhubarb.json"),
            })
            total += dur
            if total >= max_sec:
                return picked
    return picked


def _build_ui_overlay(title: str, thumb_hook: str) -> Image.Image:
    hook = _clean_hook(title, thumb_hook)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov, "RGBA")

    # Soft cinematic top & bottom vignette so text pops without ugly boxes
    for y in range(260):
        d.line([(0, y), (W, y)], fill=(8, 12, 24, int(155 * (1.0 - y / 260))))
    for y in range(H - 340, H):
        a = int(175 * ((y - (H - 340)) / 340))
        d.line([(0, y), (W, y)], fill=(8, 12, 24, a))

    # Small crisp channel tag at top
    bf = _font(20)
    tag = "ZAZZYTALES  •  AARAV & DIYA"
    tbb = d.textbbox((0, 0), tag, font=bf)
    tw = tbb[2] - tbb[0]
    d.rounded_rectangle([W // 2 - tw // 2 - 18, 56, W // 2 + tw // 2 + 18, 90], radius=16, fill=(15, 23, 42, 200), outline=(250, 204, 21, 220), width=2)
    d.text((W // 2 - tw // 2, 62), tag, font=bf, fill=(250, 204, 21, 255))

    # Punchy hook headline
    hf = _font(54)
    words = hook.split()
    h_lines = [" ".join(words[:2]), " ".join(words[2:])] if len(words) >= 3 else [hook]
    hy = 108
    for idx, hl in enumerate(h_lines):
        if not hl:
            continue
        bb = d.textbbox((0, 0), hl, font=hf, stroke_width=6)
        cx = W // 2 - (bb[2] - bb[0]) // 2
        fill = (255, 230, 60, 255) if idx == 0 else (255, 255, 255, 255)
        d.text((cx, hy + 5), hl, font=hf, fill=(10, 14, 28, 220), stroke_width=7, stroke_fill=(10, 14, 28, 220))
        d.text((cx, hy), hl, font=hf, fill=fill, stroke_width=6, stroke_fill=(15, 23, 42, 255))
        hy += (bb[3] - bb[1]) + 10

    # Sleek bottom CTA pill (compact, modern, above Shorts UI)
    cf = _font(22)
    cta = "▶  WATCH FULL EPISODE BELOW"
    cbb = d.textbbox((0, 0), cta, font=cf)
    cw = cbb[2] - cbb[0]
    d.rounded_rectangle([W // 2 - cw // 2 - 26, 1058, W // 2 + cw // 2 + 26, 1106], radius=24, fill=(250, 204, 21, 240), outline=(15, 23, 42, 255), width=3)
    d.text((W // 2 - cw // 2, 1070), cta, font=cf, fill=(15, 23, 42, 255))
    return ov


def render_native_short(ep_dir: Path, out_short_mp4: Path, title: str, thumb_hook: str = "", max_sec: float = 44.0) -> Path:
    """Renders a broadcast-quality native 9:16 (1080x1920) 40-45s hook Short."""
    lines = _collect_hook_lines(ep_dir, max_sec=max_sec)
    if not lines:
        from backend.packaging_pro import build_viral_short
        return build_viral_short(ep_dir / "final_episode.mp4", out_short_mp4, title, thumb_hook)

    concat_txt = ep_dir / "_short_audio_list.txt"
    concat_txt.write_text("\n".join(f"file '{ln['audio'].resolve().as_posix()}'" for ln in lines), encoding="utf-8")
    short_wav = ep_dir / "_short_voice.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-nostats", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-ar", "44100", "-ac", "2", str(short_wav)],
        check=True,
    )

    overlay = _build_ui_overlay(title, thumb_hook)

    # Pre-load slightly oversized backgrounds (1.08x) for smooth Ken Burns camera push-in
    bg_cache: dict[int, tuple[Image.Image, tuple[int, int, int]]] = {}
    bw, bh = int(W * 1.08), int(H * 1.08)
    for ln in lines:
        si = ln["scene_idx"]
        if si not in bg_cache:
            bp = ln["bg_path"]
            if bp is not None and bp.exists():
                bg = ImageOps.fit(Image.open(bp).convert("RGB"), (bw, bh), method=Image.Resampling.LANCZOS)
                bg = ImageEnhance.Color(bg).enhance(1.15).filter(ImageFilter.GaussianBlur(radius=1.8))
            else:
                # Warm sunset sky gradient fallback (never flat ugly blue)
                bg = Image.new("RGB", (bw, bh), (255, 198, 120))
            bg_cache[si] = (bg, compute_scene_tint(bg))

    sprites = SpriteCache(get_settings().get("cast_style", "anime"))
    cap_font = _font(32)
    total_dur = sum(ln["dur"] for ln in lines)

    cmd = [
        "ffmpeg", "-y", "-nostats", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", str(short_wav),
        "-vf", "scale=1080:1920:flags=lanczos,setsar=1,setdar=9/16,format=yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-r", str(FPS), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
        "-t", f"{total_dur:.3f}", str(out_short_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    kid_emo, fr_emo = "happy", "happy"
    global_t = 0.0
    try:
        for ln in lines:
            bg_big, tint = bg_cache[ln["scene_idx"]]
            role = ln["role"]
            if role == "kid":
                kid_emo = ln["emotion"]
            elif role == "friend":
                fr_emo = ln["emotion"]

            k_ny, k_hy = sprites.pose_metrics("kid", kid_emo)
            f_ny, f_hy = sprites.pose_metrics("friend", fr_emo)

            n_frames = max(1, int(round(ln["dur"] * FPS)))
            for f in range(n_frames):
                lt = f / FPS
                t = global_t + lt

                # Gentle cinematic camera pan/zoom on the real painted background
                pan_x = int((bw - W) * (0.5 + 0.35 * math.sin(t * 0.25)))
                pan_y = int((bh - H) * (0.5 + 0.20 * math.cos(t * 0.20)))
                frame = bg_big.crop((pan_x, pan_y, pan_x + W, pan_y + H)).copy()
                draw_living_world(frame, ln["env"], t)

                mouth = _mouth_at(ln["cues"], lt) if ln["cues"] else ("C" if int(lt * 10) % 2 == 0 else "B")
                kid_mouth = mouth if role == "kid" else "X"
                fr_mouth = mouth if role == "friend" else "X"
                kid_blink = (int(t * 24) % 97) in (0, 1, 2)
                fr_blink = (int((t + 1.3) * 24) % 103) in (0, 1, 2)

                k_sp = sprites.get("kid", kid_emo, kid_blink, kid_mouth)
                f_sp = sprites.get("friend", fr_emo, fr_blink, fr_mouth)
                k_sp = animate_arms(k_sp, k_ny, k_hy, t, role == "kid" and kid_mouth != "X", kid_emo)
                f_sp = animate_arms(f_sp, f_ny, f_hy, t + 0.8, role == "friend" and fr_mouth != "X", fr_emo)

                # Larger, closer framing so both fill the vertical screen nicely
                k_scale = 0.88 * (1.03 if role == "kid" else 0.98)
                f_scale = 0.88 * (1.03 if role == "friend" else 0.98)
                k_sp = k_sp.resize((int(k_sp.width * k_scale), int(k_sp.height * k_scale)), Image.Resampling.BILINEAR)
                f_sp = f_sp.resize((int(f_sp.width * f_scale), int(f_sp.height * f_scale)), Image.Resampling.BILINEAR)

                k_sp = apply_scene_light(k_sp, tint, 0.12)
                f_sp = apply_scene_light(f_sp, tint, 0.12)

                kbob = -int(abs(math.sin(t * 9.0)) * 5) if role == "kid" else 0
                fbob = -int(abs(math.sin(t * 9.0)) * 5) if role == "friend" else 0

                kx, ky = -28, 435 + kbob
                fx, fy = W - f_sp.width + 28, 435 + fbob

                draw_grounded_shadow(frame, kx, 435, k_sp.width, k_sp.height, False, 0.0)
                draw_grounded_shadow(frame, fx, 435, f_sp.width, f_sp.height, False, 0.0)
                frame.paste(k_sp, (kx, ky), k_sp)
                frame.paste(f_sp, (fx, fy), f_sp)

                frame.paste(overlay, (0, 0), overlay)

                # Crisp centered captions with subtle dark pill backing
                if ln["text"]:
                    fd = ImageDraw.Draw(frame, "RGBA")
                    cap_lines = _wrap_caption(ln["text"], cap_font, 620, fd)
                    cy = 910
                    for cl in cap_lines:
                        cbb = fd.textbbox((0, 0), cl, font=cap_font, stroke_width=4)
                        cw, ch = cbb[2] - cbb[0], cbb[3] - cbb[1]
                        cx = W // 2 - cw // 2
                        fd.rounded_rectangle([cx - 14, cy - 4, cx + cw + 14, cy + ch + 10], radius=12, fill=(10, 15, 30, 165))
                        fd.text((cx, cy), cl, font=cap_font, fill=(255, 255, 255, 255), stroke_width=4, stroke_fill=(12, 18, 34, 255))
                        cy += ch + 12

                proc.stdin.write(frame.tobytes())
            global_t += ln["dur"]
    finally:
        if proc.stdin:
            proc.stdin.close()
        proc.wait()
        concat_txt.unlink(missing_ok=True)
        short_wav.unlink(missing_ok=True)

    return out_short_mp4