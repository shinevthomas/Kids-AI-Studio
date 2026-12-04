import math
import struct
import subprocess
import textwrap
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from backend.studio_config import load_studio_config

OUT_W, OUT_H = 1280, 720
FPS = 24
SFX_DIR = Path("assets/sfx")

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
]


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default(size=size)


def _synth_melody_wav(notes: list[tuple[float, float, float]], total_sec: float, out_path: Path, gain: float = 0.24) -> Path:
    if out_path.exists():
        return out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sr = 44100
    n_samples = int(total_sec * sr)
    buf = [0.0] * n_samples

    for freq, start_s, dur_s in notes:
        i0 = max(0, int(start_s * sr))
        i1 = min(n_samples, int((start_s + dur_s) * sr))
        for i in range(i0, i1):
            t = (i - i0) / sr
            attack = min(1.0, t / 0.015)
            decay = math.exp(-4.2 * (t / max(dur_s, 0.05)))
            val = math.sin(2.0 * math.pi * freq * t) + 0.28 * math.sin(4.0 * math.pi * freq * t)
            buf[i] += val * attack * decay * gain

    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for s in buf:
            pcm = int(max(-0.95, min(0.95, s)) * 32767)
            frames.extend(struct.pack("<hh", pcm, pcm))
        wf.writeframes(bytes(frames))
    return out_path


def ensure_show_sfx() -> dict[str, Path]:
    intro_wav = _synth_melody_wav(
        [(523.25, 0.05, 0.55), (659.25, 0.28, 0.55), (783.99, 0.52, 0.65), (1046.50, 0.78, 1.35), (783.99, 0.78, 1.20), (659.25, 0.78, 1.10)],
        total_sec=3.0,
        out_path=SFX_DIR / "intro_jingle.wav",
        gain=0.22,
    )
    chime_wav = _synth_melody_wav(
        [(880.00, 0.00, 0.28), (1174.66, 0.09, 0.32), (1318.51, 0.18, 0.40)],
        total_sec=0.60,
        out_path=SFX_DIR / "chime.wav",
        gain=0.14,
    )
    outro_wav = _synth_melody_wav(
        [(783.99, 0.05, 0.50), (659.25, 0.30, 0.50), (783.99, 0.55, 0.50), (1046.50, 0.85, 1.80), (523.25, 0.85, 1.80), (659.25, 0.85, 1.80)],
        total_sec=4.0,
        out_path=SFX_DIR / "outro_jingle.wav",
        gain=0.20,
    )
    return {"intro": intro_wav, "chime": chime_wav, "outro": outro_wav}


def mix_scene_chime(scene_audio_path: Path, out_audio_path: Path) -> Path:
    if out_audio_path.exists():
        return out_audio_path
    sfx = ensure_show_sfx()
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(scene_audio_path), "-i", str(sfx["chime"]),
            "-filter_complex", "[1:a]volume=0.55[ch];[0:a][ch]amix=inputs=2:duration=first:normalize=0[aout]",
            "-map", "[aout]", "-c:a", "libmp3lame", "-ar", "44100", "-ac", "2", "-b:a", "192k",
            str(out_audio_path),
        ],
        check=True,
        capture_output=True,
    )
    return out_audio_path


def _prepare_card_bg(bg_path: Path | None) -> Image.Image:
    if bg_path and bg_path.exists():
        base = Image.open(bg_path).convert("RGB")
        base = ImageOps.fit(base, (OUT_W, OUT_H), method=Image.Resampling.LANCZOS)
        base = base.filter(ImageFilter.GaussianBlur(7))
        return ImageEnhance.Brightness(base).enhance(0.62)
    img = Image.new("RGB", (OUT_W, OUT_H), (22, 34, 76))
    d = ImageDraw.Draw(img)
    for y in range(OUT_H):
        t = y / (OUT_H - 1)
        d.line([(0, y), (OUT_W, y)], fill=(int(24 + 34 * t), int(38 + 46 * t), int(86 + 68 * t)))
    return img


def _pipe_frames_to_mp4(frames: list[Image.Image], audio_path: Path, duration: float, out_path: Path) -> None:
    cmd = [
        "ffmpeg", "-y", "-nostats", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{OUT_W}x{OUT_H}", "-r", str(FPS), "-i", "-",
        "-i", str(audio_path),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-r", str(FPS), "-video_track_timescale", "24000", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
        "-t", f"{duration:.3f}", str(out_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        assert proc.stdin is not None
        for fr in frames:
            proc.stdin.write(fr.convert("RGB").tobytes())
        proc.stdin.close()
        proc.stdin = None
        _, err = proc.communicate()
    except Exception:
        proc.kill()
        proc.wait()
        raise
    if proc.returncode != 0:
        raise RuntimeError(f"Card render error: {err.decode('utf-8', errors='ignore')[-250:]}")


def render_intro_card(bg_path: Path | None, title: str, out_path: Path) -> Path:
    if out_path.exists():
        return out_path
    cfg = load_studio_config()
    b_txt = (cfg.get("intro_badge") or "KIDS STUDIO").strip().upper()
    sfx = ensure_show_sfx()
    duration = 3.0
    total_frames = int(duration * FPS)
    bg = _prepare_card_bg(bg_path)

    badge_font = _load_font(30)
    clean_title = (title or "Story Time!").strip().upper()
    wrapped = textwrap.wrap(clean_title, width=20)[:2]
    title_font_size = 76
    title_font = _load_font(title_font_size)
    probe = ImageDraw.Draw(bg)
    while title_font_size > 44:
        title_font = _load_font(title_font_size)
        if max(probe.textbbox((0, 0), ln, font=title_font, stroke_width=6)[2] for ln in wrapped) <= 1040:
            break
        title_font_size -= 6

    frames: list[Image.Image] = []
    for f in range(total_frames):
        t = f / FPS
        zoom = 1.0 + 0.06 * (t / duration)
        cw, ch = int(OUT_W / zoom), int(OUT_H / zoom)
        x0, y0 = (OUT_W - cw) // 2, (OUT_H - ch) // 2
        frame = bg.crop((x0, y0, x0 + cw, y0 + ch)).resize((OUT_W, OUT_H), Image.Resampling.BILINEAR).convert("RGBA")
        d = ImageDraw.Draw(frame, "RGBA")

        for s_idx in range(10):
            sx = int((140 + s_idx * 118 + math.sin(t * 2 + s_idx) * 24) % OUT_W)
            sy = int(90 + (s_idx % 3) * 230 + math.cos(t * 2.5 + s_idx) * 16)
            sr = 6 + (s_idx % 3) * 3
            d.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(255, 236, 140, 170))

        ease = min(1.0, t / 0.55)
        y_off = int((1.0 - ease) ** 3 * 120)

        bb = d.textbbox((0, 0), b_txt, font=badge_font)
        pw = max(320, (bb[2] - bb[0]) + 72)
        pill = [(OUT_W - pw) // 2, 170 + y_off, (OUT_W + pw) // 2, 226 + y_off]
        d.rounded_rectangle(pill, radius=28, fill=(250, 204, 21, 245), outline=(15, 23, 42, 255), width=4)
        d.text(((OUT_W - (bb[2] - bb[0])) // 2, 180 + y_off), b_txt, font=badge_font, fill=(15, 23, 42, 255))

        y_cur = 275 + y_off
        for idx, ln in enumerate(wrapped):
            tb = d.textbbox((0, 0), ln, font=title_font, stroke_width=6)
            tx = (OUT_W - (tb[2] - tb[0])) // 2
            col = "#FFE500" if idx == 0 else "#FFFFFF"
            d.text((tx + 5, y_cur + 5), ln, font=title_font, fill=(0, 0, 0, 210), stroke_width=6, stroke_fill=(0, 0, 0, 210))
            d.text((tx, y_cur), ln, font=title_font, fill=col, stroke_width=6, stroke_fill="#000000")
            y_cur += (tb[3] - tb[1]) + 22

        frames.append(frame)

    _pipe_frames_to_mp4(frames, sfx["intro"], duration, out_path)
    return out_path


def render_outro_card(bg_path: Path | None, moral: str, out_path: Path) -> Path:
    if out_path.exists():
        return out_path
    cfg = load_studio_config()
    htxt = (cfg.get("outro_heading") or "THANKS FOR WATCHING KIDS STUDIO!").strip().upper()
    ctxt = (cfg.get("outro_cta") or "LIKE  •  SHARE  •  SUBSCRIBE").strip().upper()
    sfx = ensure_show_sfx()
    duration = 4.0
    total_frames = int(duration * FPS)
    bg = _prepare_card_bg(bg_path)

    head_size = 56
    head_font = _load_font(head_size)
    probe = ImageDraw.Draw(bg)
    while head_size > 34:
        head_font = _load_font(head_size)
        if probe.textbbox((0, 0), htxt, font=head_font, stroke_width=5)[2] <= 940:
            break
        head_size -= 4

    moral_font = _load_font(34)
    cta_font = _load_font(36)
    clean_moral = (moral or "Kindness and teamwork make every adventure brighter!").strip()
    moral_lines = textwrap.wrap(f"Moral: {clean_moral}", width=44)[:3]

    frames: list[Image.Image] = []
    for f in range(total_frames):
        t = f / FPS
        frame = bg.copy().convert("RGBA")
        d = ImageDraw.Draw(frame, "RGBA")

        d.rounded_rectangle([140, 105, 1140, 615], radius=36, fill=(15, 23, 42, 205), outline=(250, 204, 21, 240), width=5)

        hb = d.textbbox((0, 0), htxt, font=head_font, stroke_width=5)
        d.text(((OUT_W - (hb[2] - hb[0])) // 2, 160), htxt, font=head_font, fill="#FFE500", stroke_width=5, stroke_fill="#000000")

        y_m = 275
        for ln in moral_lines:
            mb = d.textbbox((0, 0), ln, font=moral_font)
            d.text(((OUT_W - (mb[2] - mb[0])) // 2, y_m), ln, font=moral_font, fill="#F8FAFC")
            y_m += 46

        pulse = int(math.sin(t * 5.0) * 6)
        cb = d.textbbox((0, 0), ctxt, font=cta_font)
        cw = max(540, (cb[2] - cb[0]) + 88)
        cta_box = [(OUT_W - cw) // 2 - pulse, 470 - pulse // 2, (OUT_W + cw) // 2 + pulse, 550 + pulse // 2]
        d.rounded_rectangle(cta_box, radius=40, fill=(220, 38, 38, 250), outline=(255, 255, 255, 255), width=4)
        d.text(((OUT_W - (cb[2] - cb[0])) // 2, 490), ctxt, font=cta_font, fill="#FFFFFF")

        frames.append(frame)

    _pipe_frames_to_mp4(frames, sfx["outro"], duration, out_path)
    return out_path
