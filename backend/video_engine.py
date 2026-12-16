import asyncio
import base64
import json
import os
import re
import subprocess
import textwrap
import time
from pathlib import Path

import edge_tts
from backend.tts_safe import SafeCommunicate, install_safe_tts
install_safe_tts()

import requests
from google import genai
from google.genai import types
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps
from pydantic import BaseModel, Field

from backend.ambience_sfx import generate_action_sfx
from backend.cartoon_stage import detect_cast_style, extract_lipsync_cues, render_cartoon_scene
from backend.show_polish import mix_scene_chime, render_intro_card, render_outro_card
from backend.database import get_episode, get_settings, update_episode
from backend.series_memory import build_memory_context, record_episode_memory

FALLBACK_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
]

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
]

# Emotion -> (delta_pitch_hz, delta_rate_pct, pause_after_ms)
EMOTION_PROSODY = {
    "excited": (3, 10, 65),
    "surprised": (3, 10, 55),
    "giggling": (3, 8, 75),
    "curious": (2, 2, 100),
    "whispering": (-2, -10, 145),
    "warm": (-1, -4, 125),
    "cheerful": (1, 4, 85),
    "angry": (-2, 14, 30),
    "arguing": (-1, 16, 25),
    "annoyed": (-3, -2, 65),
    "sad": (-3, -12, 195),
    "apologetic": (-2, -9, 165),
    "embarrassed": (2, 5, 110),
}

class DialogueLine(BaseModel):
    speaker: str = Field(description="Must be one of: kid, friend, narrator")
    character_name: str = Field(default="", description="Short character name like Pip or Milo")
    emotion: str = Field(
        default="cheerful",
        description="One of: cheerful, excited, curious, surprised, giggling, whispering, warm",
    )
    text: str


class Scene(BaseModel):
    scene_number: int
    scene_action: str = Field(default="walking", description="One of: walking, seated, standing. MUST vary across scenes: use walking for at least 2-3 scenes as characters move between different locations.")
    set_location: str = Field(default="outdoor", description="One of: city, village, bus_stop, playground, classroom, living_room, dining_table")
    scenery_prompt: str = Field(default="", description="Wide 16:9 3D Pixar animated movie CGI environment, soft volumetric sunlight, cinematic lighting, shallow depth of field, NO characters")
    narration: str = ""
    dialogue: list[DialogueLine] = Field(default_factory=list)
    visual_prompts: list[str] = Field(default_factory=list)
    visual_prompt: str = ""


class EpisodeScript(BaseModel):
    title: str
    thumbnail_title: str = ""
    thumbnail_prompt: str = ""
    moral: str
    thumb_hook: str = Field(default="", description="2-3 punchy ALL-CAPS words for thumbnail that create curiosity without repeating the title")
    episode_summary: str = ""
    next_episode_hook: str = ""
    youtube_title: str = ""
    youtube_description: str = ""
    youtube_tags: list[str] = Field(default_factory=list)
    shorts_caption: str = ""
    scenes: list[Scene]


def _generate_json_with_retry(api_key: str, prompt: str, response_schema):
    from backend.gemini_helper import generate_json_with_retry
    return generate_json_with_retry(api_key, prompt, response_schema)


def _resolve_voice_cast(base_voice: str) -> dict[str, tuple[str, int, int]]:
    if base_voice.startswith("hi-IN"):
        return {"narrator": ("hi-IN-SwaraNeural", 0, 0), "kid": ("hi-IN-MadhurNeural", 0, 2), "friend": ("hi-IN-SwaraNeural", 4, 2)}
    if base_voice.startswith("ml-IN"):
        return {"narrator": ("ml-IN-SobhanaNeural", 0, 0), "kid": ("ml-IN-MidhunNeural", 0, 2), "friend": ("ml-IN-SobhanaNeural", 4, 2)}
    if base_voice.startswith("en-IN"):
        return {"narrator": ("en-IN-NeerjaNeural", 0, 0), "kid": ("en-IN-PrabhatNeural", 0, 2), "friend": ("en-IN-NeerjaNeural", 4, 2)}
    return {"narrator": ("en-US-AvaMultilingualNeural", 0, 0), "kid": ("en-US-AndrewMultilingualNeural", 0, 2), "friend": ("en-US-AnaNeural", 0, 2)}


def _normalize_speaker(raw: str) -> str:
    s = (raw or "").strip().lower()
    if any(k in s for k in ("narrator", "storyteller")):
        return "narrator"
    if any(k in s for k in ("aarav", "pip", "boy", "brother", "kid")):
        return "kid"
    if any(k in s for k in ("diya", "milo", "girl", "sister", "friend", "teacher", "mom", "dad")):
        return "friend"
    return "kid"

def _format_ass_time(seconds: float) -> str:
    cs_total = max(int(round(seconds * 100)), 0)
    hrs = cs_total // 360000
    mins = (cs_total % 360000) // 6000
    secs = (cs_total % 6000) // 100
    cs = cs_total % 100
    return f"{hrs}:{mins:02d}:{secs:02d}.{cs:02d}"


def _escape_ass(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def _write_color_ass(segments: list[tuple[str, str, str, float, float]], ass_path: Path) -> None:
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Kid,Ubuntu,40,&H0000E5FF,&H0000E5FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,3.5,2,2,60,60,28,1
Style: Friend,Ubuntu,40,&H00FFE56C,&H00FFE56C,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,3.5,2,2,60,60,28,1
Style: Narrator,Ubuntu,36,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,3.5,2,2,60,60,28,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    style_map = {"kid": "Kid", "friend": "Friend", "narrator": "Narrator"}
    events = []
    for role, char_name, text, seg_start, seg_end in segments:
        words = text.split()
        if not words:
            continue
        style = style_map.get(role, "Narrator")
        chunk_size = 6
        chunks = [" ".join(words[i : i + chunk_size]) for i in range(0, len(words), chunk_size)]
        seg_dur = max(seg_end - seg_start, 0.35)
        step = seg_dur / len(chunks)
        prefix = f"{char_name}: " if char_name and role != "narrator" else ""

        for idx, chunk in enumerate(chunks):
            start = seg_start + idx * step
            end = min(seg_start + (idx + 1) * step, seg_end)
            line_txt = _escape_ass(f"{prefix}{chunk}" if idx == 0 else chunk)
            events.append(f"Dialogue: 0,{_format_ass_time(start)},{_format_ass_time(end)},{style},,0,0,0,,{line_txt}")

    ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def _generate_script(
    topic: str,
    num_scenes: int,
    character_bible: str,
    voice_name: str,
    cast_style: str,
    ep_dir: Path,
) -> EpisodeScript:
    script_file = ep_dir / "script.json"
    if script_file.exists():
        return EpisodeScript.model_validate_json(script_file.read_text(encoding="utf-8"))

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "paste_your_gemini_key_here":
        raise RuntimeError("Please add your free GEMINI_API_KEY in the .env file first.")

    lang_hint = "natural, playful conversational English"
    if voice_name.startswith("hi-IN"):
        lang_hint = "natural, playful conversational Hindi (Devanagari script)"
    elif voice_name.startswith("ml-IN"):
        lang_hint = "natural, playful conversational Malayalam (Malayalam script)"

    if cast_style == "kids":
        cast_desc = (
            'TWO hilarious small cartoon comedy buddies (Motu-Patlu style): '
            '"kid" is Golu (chubby, innocent, snack-obsessed foodie who loves samosas/laddoos, gets dramatic, and accidentally ruins every plan) '
            'and "friend" is Tinku (skinny, hyperactive, overconfident self-proclaimed "genius" whose 100% foolproof plans always backfire on him).'
        )
    else:
        cast_desc = 'TWO goofy cartoon woodland buddies: "kid" is Pip (food-obsessed orange fox cub) and "friend" is Milo (overconfident green turtle wearing red goggles).'

    memory_block = build_memory_context()
    prompt = f"""
    Write a hilarious, fast-paced, 100% child-safe 3D SLAPSTICK COMEDY CARTOON EPISODE (Motu Patlu / Shinchan energy, ages 4 to 10) about: "{topic}".
    Write all spoken dialogue in {lang_hint}.
    Cast: {cast_desc}
    Art & tone guide: {character_bible}

    CRITICAL COMEDY & DIALOGUE RULES:
    - Split the story into exactly {num_scenes} distinct locations/scenes with escalating slapstick chaos and a laugh-out-loud twist ending.
    - NO boring educational lectures, NO textbook fun facts, NO preachy morals. Pure comedy, funny misunderstandings, and cartoon chaos!
    - Each scene MUST have 8 to 10 ultra-snappy back-and-forth turns in `dialogue` — keep lines SHORT and PUNCHY (5 to 14 words per line) so the banter feels rapid and alive.
    - ZERO narrator if possible (at most 1 tiny 5-word opener only if strictly needed). 95%+ must be rapid-fire banter between Golu (`kid`) and Tinku (`friend`).
    - SIGNATURE COMEDY CHEMISTRY:
      * Tinku (`friend`) constantly boasts about his "100% genius master plan" and gets bossy or panicked when it goes wrong.
      * Golu (`kid`) gets distracted by the smell of hot samosas/laddoos, takes things literally, asks hilariously dumb questions, or accidentally triggers the disaster.
      * Use punchy cartoon reactions, interruptions, and exclamations ("Arey wait—!", "My samosa!", "Trust me, I'm a genius!", "RUN!", "Oops... was that the red button?!").
    - Set `character_name` to the speaker's first name (leave empty for narrator).
    - Set `emotion` accurately for EVERY line from: cheerful, excited, curious, surprised, giggling, whispering, warm, angry, arguing, annoyed, sad, apologetic, embarrassed.
    - SPEAKER LOCK: `kid` is ALWAYS Golu (left) and `friend` is ALWAYS Tinku (right). Never swap them.
    - SLAPSTICK ACTION & PACING: Set `scene_action` to `walking` when they are sneaking, chasing, or marching down a `city` street, `village` road, or `bus_stop`, `seated` in a `classroom` or `living_room`, and `standing` at a `playground` or `outdoor` stall.
    - YOUTUBE RETENTION HOOK: Start Scene 1 in the middle of a funny disaster or ridiculous argument in the very first 3 seconds (e.g., running from an angry shopkeeper or arguing over the last samosa). Switch emotions every 2–3 lines and end the final scene with a hilarious punchline + 1-line teaser for tomorrow.
    - Vary `set_location` across scenes (`outdoor`, `playground`, `bus_stop`, `classroom`, `living_room`, `dining_table`) so the chase/comedy moves through lively places.
    - Fill `episode_summary` (1-2 punchy sentences) and `next_episode_hook` (a funny 1-line cliffhanger teaser).
    {memory_block}
    - Put ONLY spoken words inside `text` (no speaker labels or stage directions).

    CRITICAL BACKGROUND SCENERY RULES:
    - For EACH scene, write a vibrant English `scenery_prompt` describing ONLY the wide 16:9 3D stylized cartoon town/street backdrop (bright saturated Pixar / Indian cartoon town style, colorful chai/samosa shops, rounded trees, sunny sky, clear flat ground in the foreground, strictly NO text).

    Also fill:
    - `thumbnail_title`: Punchy 2 to 4 word English YouTube comedy title (e.g., "SAMOSA CHASE CHAOS!").
    - `thumbnail_prompt`: Vibrant 3D cartoon comedy thumbnail showing a chubby boy and skinny boy with huge shocked/funny expressions reacting to the disaster, bright saturated colors, clean bottom area for text, strictly NO text or letters.
    - `youtube_title`: Fun, clickable YouTube comedy cartoon title under 70 characters.
    - `youtube_description`: Fun 2-paragraph YouTube description teasing Golu & Tinku's hilarious disaster, ending with 4 kid-friendly comedy hashtags.
    - `youtube_tags`: List of 12 to 15 clean YouTube SEO keywords (e.g. funny kids cartoon, 3d comedy cartoon, motu patlu style cartoon, kids comedy).
    - `shorts_caption`: Punchy 1-line YouTube Shorts / Instagram Reels caption with 4 hashtags.
    """

    response = _generate_json_with_retry(api_key, prompt, EpisodeScript)
    episode = EpisodeScript.model_validate_json(response.text)
    script_file.write_text(episode.model_dump_json(indent=2), encoding="utf-8")
    return episode


async def _tts_line(text: str, voice: str, pitch: str, rate: str, out_path: Path) -> None:
    if out_path.exists():
        return
    communicate = edge_tts.Communicate(text=text, voice=voice, pitch=pitch, rate=rate)
    await communicate.save(str(out_path))


def _ensure_silence_clip(ep_dir: Path, duration_ms: int) -> Path:
    silence_path = ep_dir / f"silence_{duration_ms}ms.mp3"
    if not silence_path.exists():
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=44100:cl=stereo",
                "-t",
                f"{duration_ms / 1000.0:.3f}",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "192k",
                str(silence_path),
            ],
            check=True,
            capture_output=True,
        )
    return silence_path


def _get_audio_duration(audio_path: Path) -> float:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(audio_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(result.stdout.strip())


def _generate_scene_dialogue_and_lipsync(
    scene: Scene,
    scene_idx: int,
    base_voice: str,
    ep_dir: Path,
    audio_path: Path,
    ass_path: Path,
) -> tuple[float, list[dict]]:
    lines = [d for d in scene.dialogue if d.text.strip()]
    if not lines and scene.narration.strip():
        lines = [DialogueLine(speaker="narrator", text=scene.narration.strip())]
    if not lines:
        raise RuntimeError(f"Scene {scene_idx} had no dialogue text.")

    cast = _resolve_voice_cast(base_voice)
    concat_items: list[Path] = []
    timed_segments: list[tuple[str, str, str, float, float]] = []
    turn_timeline: list[dict] = []

    # Brief 0.35s scenic establishing beat at start of scene
    intro_sil = _ensure_silence_clip(ep_dir, 350)
    concat_items.append(intro_sil)
    cursor = _get_audio_duration(intro_sil)

    for j, line in enumerate(lines, start=1):
        role = _normalize_speaker(line.speaker)
        voice, base_pitch, base_rate = cast[role]
        emotion = (line.emotion or "cheerful").strip().lower()
        d_pitch, d_rate, pause_ms = EMOTION_PROSODY.get(emotion, EMOTION_PROSODY["cheerful"])

        pitch_str = f"{max(-28, min(32, base_pitch + d_pitch)):+d}Hz"
        rate_str = f"{max(-18, min(22, base_rate + d_rate)):+d}%"

        line_mp3 = ep_dir / f"scene_{scene_idx}_line_{j}.mp3"
        asyncio.run(_tts_line(line.text.strip(), voice, pitch_str, rate_str, line_mp3))
        line_dur = _get_audio_duration(line_mp3)

        cues = extract_lipsync_cues(line_mp3, line.text.strip(), base_voice[:2], ep_dir)
        speech_start = cursor
        timed_segments.append((role, line.character_name.strip(), line.text.strip(), speech_start, speech_start + line_dur))
        concat_items.append(line_mp3)

        pad_ms = pause_ms if j < len(lines) else 320
        sil_mp3 = _ensure_silence_clip(ep_dir, pad_ms)
        concat_items.append(sil_mp3)
        gap_sec = _get_audio_duration(sil_mp3)

        turn_timeline.append(
            {
                "role": role,
                "emotion": emotion,
                "start": speech_start,
                "speech_start": speech_start,
                "end": speech_start + line_dur + gap_sec,
                "cues": cues,
            }
        )
        cursor += line_dur + gap_sec

    if not audio_path.exists():
        concat_list = ep_dir / f"scene_{scene_idx}_audio_concat.txt"
        concat_list.write_text("\n".join(f"file '{p.resolve()}'" for p in concat_items), encoding="utf-8")
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                "-c:a",
                "libmp3lame",
                "-ar",
                "44100",
                "-ac",
                "2",
                "-b:a",
                "192k",
                str(audio_path),
            ],
            check=True,
            capture_output=True,
        )

    _write_color_ass(timed_segments, ass_path)
    return _get_audio_duration(audio_path), turn_timeline


def _sanitize_flux_prompt(text: str, strict: bool = False) -> str:
    cleaned = re.sub(r"\bmouth\s+(happily\s+)?open(\s+mid-speech)?\b", "smiling warmly", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bopen\s+mouth\b", "happy smile", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bshot\b", "scene", cleaned, flags=re.IGNORECASE)

    if strict:
        strict_rules = [
            (r"\b(children's|child's|children|child|kids|kid|baby|toddler|little\s+boy|little\s+girl|boy|girl)\b", "storybook"),
            (r"\b(chubby|naked|bare|bed|bedroom|pajamas|bath|bathing|splash|kiss|kissing|hug|hugging|body|chest|skin|lick|licking|close-up|closeup)\b", "cheerful"),
        ]
        for pat, repl in strict_rules:
            cleaned = re.sub(pat, repl, cleaned, flags=re.IGNORECASE)

    return re.sub(r"\s+", " ", cleaned).strip()


def _paint_local_cartoon_scenery(prompt_text: str, image_path: Path) -> None:
    """Offline 16:9 layered 2D cartoon scenery fallback when Cloudflare's daily 10,000 Neurons run out."""
    import hashlib
    import math
    import random
    from PIL import ImageFilter

    W, H = 1600, 900
    seed = int(hashlib.md5(prompt_text.encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed)
    low = prompt_text.lower()

    if any(k in low for k in ("space", "star", "moon", "planet", "galaxy", "rocket", "cosmic")):
        theme = "space"
        sky_top, sky_bot = (12, 16, 54), (58, 34, 118)
        hill_colors = [(44, 34, 96), (62, 48, 128), (78, 66, 152)]
        ground_col, path_col = (58, 52, 126), (118, 108, 196)
    elif any(k in low for k in ("night", "lantern", "diwali", "evening", "twilight", "firefly")):
        theme = "night"
        sky_top, sky_bot = (18, 28, 72), (82, 58, 124)
        hill_colors = [(32, 54, 72), (42, 74, 76), (52, 96, 82)]
        ground_col, path_col = (44, 86, 64), (176, 146, 104)
    elif any(k in low for k in ("sunset", "autumn", "golden", "beach", "ocean")):
        theme = "sunset"
        sky_top, sky_bot = (232, 106, 82), (255, 214, 124)
        hill_colors = [(164, 112, 78), (126, 142, 68), (94, 154, 66)]
        ground_col, path_col = (98, 158, 68), (235, 198, 134)
    elif any(k in low for k in ("rain", "monsoon", "puddle", "storm", "winter", "snow")):
        theme = "rain"
        sky_top, sky_bot = (88, 134, 176), (186, 218, 236)
        hill_colors = [(72, 132, 112), (62, 148, 106), (78, 168, 108)]
        ground_col, path_col = (74, 158, 96), (192, 184, 158)
    else:
        theme = "meadow"
        sky_top, sky_bot = (66, 168, 245), (196, 238, 255)
        hill_colors = [(108, 192, 116), (86, 178, 96), (72, 162, 82)]
        ground_col, path_col = (84, 176, 84), (232, 202, 142)

    img = Image.new("RGB", (W, H), sky_top)
    d = ImageDraw.Draw(img, "RGBA")

    # Smooth sky gradient
    for y in range(H):
        t = y / (H - 1)
        col = tuple(int(sky_top[i] + (sky_bot[i] - sky_top[i]) * t) for i in range(3))
        d.line([(0, y), (W, y)], fill=col)

    if theme in ("space", "night"):
        for _ in range(95):
            sx, sy = rng.randint(20, W - 20), rng.randint(20, 520)
            sr = rng.choice([2, 2, 3, 4])
            d.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(255, 252, 220, rng.randint(150, 255)))
        if theme == "space":
            px, py, pr = rng.randint(240, 520), rng.randint(140, 250), 74
            d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(255, 168, 96, 255))
            d.arc([px - pr - 48, py - 24, px + pr + 48, py + 28], 0, 360, fill=(255, 232, 168, 220), width=10)
            px2, py2, pr2 = rng.randint(1080, 1380), rng.randint(120, 240), 52
            d.ellipse([px2 - pr2, py2 - pr2, px2 + pr2, py2 + pr2], fill=(104, 214, 255, 255))
        else:
            mx, my = 1280, 150
            d.ellipse([mx - 58, my - 58, mx + 58, my + 58], fill=(255, 244, 186, 255))
            d.ellipse([mx - 34, my - 64, mx + 68, my + 48], fill=(*sky_top, 255))
    else:
        # Sun & fluffy clouds
        sx, sy = rng.randint(220, 1380), rng.randint(110, 190)
        d.ellipse([sx - 110, sy - 110, sx + 110, sy + 110], fill=(255, 246, 178, 85))
        d.ellipse([sx - 64, sy - 64, sx + 64, sy + 64], fill=(255, 238, 128, 255))
        for _ in range(5):
            cx, cy = rng.randint(80, W - 80), rng.randint(80, 290)
            cw = rng.randint(90, 150)
            c_col = (242, 248, 255, 215) if theme != "rain" else (216, 228, 240, 225)
            d.ellipse([cx - cw, cy - 34, cx + cw, cy + 44], fill=c_col)
            d.ellipse([cx - cw // 2, cy - 64, cx + cw // 2, cy + 24], fill=c_col)

    # Layered rolling hills
    for idx, hcol in enumerate(hill_colors):
        base_y = 470 + idx * 78
        amp = 42 + idx * 14
        phase = rng.uniform(0, 6.28)
        pts = [(0, H)]
        for x in range(0, W + 40, 40):
            y = int(base_y + math.sin(x / (260.0 - idx * 35) + phase) * amp)
            pts.append((x, y))
        pts.append((W, H))
        d.polygon(pts, fill=hcol)

    # Stylized trees or glowing space crystals along mid-ground
    for _ in range(6):
        tx = rng.randint(60, W - 60)
        ty = rng.randint(520, 650)
        if theme == "space":
            d.polygon([(tx, ty - 75), (tx - 26, ty + 20), (tx + 26, ty + 20)], fill=(142, 232, 255, 210))
            d.polygon([(tx + 22, ty - 45), (tx + 2, ty + 20), (tx + 44, ty + 20)], fill=(196, 146, 255, 210))
        else:
            d.rectangle([tx - 14, ty - 20, tx + 14, ty + 75], fill=(116, 74, 46, 255))
            leaf = (46, 138, 66, 255) if theme != "sunset" else (214, 114, 48, 255)
            leaf_hi = (74, 168, 86, 255) if theme != "sunset" else (242, 152, 66, 255)
            d.ellipse([tx - 64, ty - 108, tx + 64, ty + 6], fill=leaf)
            d.ellipse([tx - 44, ty - 124, tx + 46, ty - 24], fill=leaf_hi)

    # Flat foreground stage & welcoming path for the 2D characters
    d.rectangle([0, 690, W, H], fill=ground_col)
    d.ellipse([-120, 725, W + 120, 995], fill=path_col)

    # Tiny flowers or glowing pebbles
    dot_colors = [(255, 224, 92, 235), (255, 138, 164, 235), (146, 224, 255, 235)]
    for _ in range(26):
        fx, fy = rng.randint(40, W - 40), rng.randint(695, 765)
        d.ellipse([fx - 6, fy - 6, fx + 6, fy + 6], fill=rng.choice(dot_colors))

    img = img.filter(ImageFilter.GaussianBlur(0.6))
    img.save(image_path, format="JPEG", quality=92)


def _generate_flux_image(prompt_primary: str, prompt_fallback: str, image_path: Path) -> None:
    if image_path.exists():
        return

    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    api_token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not api_token or "paste_your" in account_id:
        _paint_local_cartoon_scenery(prompt_primary, image_path)
        return

    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/@cf/black-forest-labs/flux-1-schnell"
    candidates = [
        _sanitize_flux_prompt(prompt_primary, strict=False),
        _sanitize_flux_prompt(prompt_primary, strict=True),
        prompt_fallback,
    ]

    last_err = ""
    for idx, prompt_text in enumerate(candidates):
        try:
            resp = requests.post(
                url,
                headers={"Authorization": f"Bearer {api_token}"},
                json={"prompt": prompt_text[:2000], "steps": 4},
                timeout=90,
            )
        except Exception as exc:
            last_err = str(exc)
            break

        if resp.ok:
            img_b64 = resp.json()["result"]["image"]
            image_path.write_bytes(base64.b64decode(img_b64))
            time.sleep(1.5)
            return

        last_err = f"Cloudflare Image API error ({resp.status_code}): {resp.text[:250]}"
        if resp.status_code == 429 or "4006" in resp.text or "10,000 neurons" in resp.text:
            _paint_local_cartoon_scenery(prompt_primary, image_path)
            return
        if "8007" in resp.text or "NSFW" in resp.text:
            time.sleep(1.0)
            continue
        if resp.status_code in (500, 502, 503, 504) and idx < len(candidates) - 1:
            time.sleep(4.0)
            continue
        break

    _paint_local_cartoon_scenery(prompt_primary, image_path)


def _load_bold_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default(size=size)


def _create_youtube_thumbnail(character_bible: str, script: EpisodeScript, topic: str, ep_dir: Path) -> Path:
    thumb_path = ep_dir / "thumbnail.jpg"
    if thumb_path.exists():
        return thumb_path

    raw_thumb = ep_dir / "thumbnail_raw.jpg"
    thumb_prompt = (
        f"{character_bible} {script.thumbnail_prompt.strip()}"
        if script.thumbnail_prompt.strip()
        else f"{character_bible} Bright colorful storybook hero illustration for '{script.title or topic}', joyful expression in upper center, clean vibrant backdrop, no text"
    )
    fallback_thumb = "Colorful 3D animated storybook illustration of a sunlit magical forest meadow with glowing lanterns and vibrant flowers, warm golden lighting, no text, no watermark"
    _generate_flux_image(thumb_prompt, fallback_thumb, raw_thumb)

    base = Image.open(raw_thumb).convert("RGB")
    base = ImageOps.fit(base, (1280, 720), method=Image.Resampling.LANCZOS)
    base = ImageEnhance.Color(base).enhance(1.18)
    base = ImageEnhance.Contrast(base).enhance(1.08)

    canvas = base.convert("RGBA")
    overlay = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    grad_start = 380
    for y in range(grad_start, 720):
        alpha = int(215 * ((y - grad_start) / (720 - grad_start)) ** 1.35)
        odraw.line([(0, y), (1280, y)], fill=(12, 18, 38, alpha))
    canvas = Image.alpha_composite(canvas, overlay)

    draw = ImageDraw.Draw(canvas)
    raw_title = (script.thumbnail_title or script.title or topic).strip().upper()
    wrapped = textwrap.wrap(raw_title, width=16)
    if len(wrapped) > 2:
        wrapped = [wrapped[0], " ".join(wrapped[1:])[:22].rstrip()]

    font_size = 98
    font = _load_bold_font(font_size)
    while font_size > 48:
        font = _load_bold_font(font_size)
        max_w = max(draw.textbbox((0, 0), ln, font=font, stroke_width=8)[2] for ln in wrapped)
        if max_w <= 1160:
            break
        font_size -= 6

    line_heights, line_widths = [], []
    for ln in wrapped:
        bbox = draw.textbbox((0, 0), ln, font=font, stroke_width=8)
        line_widths.append(bbox[2] - bbox[0])
        line_heights.append(bbox[3] - bbox[1])

    line_gap = 18
    total_h = sum(line_heights) + line_gap * (len(wrapped) - 1)
    y_cursor = 720 - total_h - 42

    colors = ["#FFE500", "#FFFFFF"]
    for idx, ln in enumerate(wrapped):
        x = (1280 - line_widths[idx]) // 2
        draw.text((x + 6, y_cursor + 6), ln, font=font, fill=(0, 0, 0, 225), stroke_width=8, stroke_fill=(0, 0, 0, 225))
        draw.text((x, y_cursor), ln, font=font, fill=colors[idx % len(colors)], stroke_width=8, stroke_fill="#000000")
        y_cursor += line_heights[idx] + line_gap

    canvas.convert("RGB").save(thumb_path, format="JPEG", quality=94, optimize=True)
    return thumb_path


def _write_youtube_kit(script: EpisodeScript, topic: str, ep_dir: Path) -> Path:
    kit_path = ep_dir / "youtube_kit.json"
    title = (script.youtube_title or f"{script.title} | Kids Cartoon Story").strip()
    desc = (script.youtube_description or "").strip()
    if not desc:
        desc = (
            f"Join our cartoon friends in '{script.title}'! A joyful animated adventure about {topic}.\n\n"
            f"Moral of the story: {script.moral}\n\n"
            "#KidsStories #CartoonEpisodes #MoralStories #KidsAnimation"
        )
    tags = [t.strip() for t in script.youtube_tags if t.strip()]
    if not tags:
        tags = [
            "kids cartoon",
            "animated kids story",
            "moral stories for kids",
            "bedtime stories",
            "kids learning videos",
            "2d cartoon episode",
            "english stories for kids",
            "family friendly animation",
        ]
    shorts_cap = (script.shorts_caption or f"{script.title}! Wait till the end! #KidsCartoon #Shorts #StoryTime").strip()
    payload = {
        "youtube_title": title,
        "youtube_description": desc,
        "youtube_tags": ", ".join(tags),
        "shorts_caption": shorts_cap,
    }
    kit_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return kit_path


def _stitch_and_mix(clip_paths: list[Path], ep_dir: Path, has_intro: bool = True) -> tuple[Path, Path]:
    concat_file = ep_dir / "concat.txt"
    concat_file.write_text("\n".join(f"file '{p.resolve()}'" for p in clip_paths), encoding="utf-8")

    raw_video = ep_dir / "raw_episode.mp4"
    final_video = ep_dir / "final_episode.mp4"
    short_video = ep_dir / "short_teaser.mp4"

    try:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_file),
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-ar",
                "44100",
                "-ac",
                "2",
                str(raw_video),
            ],
            check=True,
            capture_output=True,
        )
    except subprocess.CalledProcessError:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_file),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-r",
                "24",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-ar",
                "44100",
                "-ac",
                "2",
                str(raw_video),
            ],
            check=True,
            capture_output=True,
        )

    bgm_file = Path("assets/bgm.mp3")
    if bgm_file.exists():
        duck_filter = (
            "[1:a]volume=0.14[bg];"
            "[bg][0:a]sidechaincompress=threshold=0.02:ratio=4:attack=15:release=250[ducked];"
            "[0:a][ducked]amix=inputs=2:duration=first:dropout_transition=2[aout]"
        )
        try:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-i", str(raw_video), "-stream_loop", "-1", "-i", str(bgm_file),
                    "-filter_complex", duck_filter,
                    "-map", "0:v", "-map", "[aout]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    str(final_video),
                ],
                check=True,
                capture_output=True,
            )
        except subprocess.CalledProcessError:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-i", str(raw_video), "-stream_loop", "-1", "-i", str(bgm_file),
                    "-filter_complex", "[1:a]volume=0.10[bg];[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2[aout]",
                    "-map", "0:v", "-map", "[aout]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    str(final_video),
                ],
                check=True,
                capture_output=True,
            )
    else:
        raw_video.replace(final_video)

    short_cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    if has_intro:
        short_cmd.extend(["-ss", "3.2"])
    short_cmd.extend(
        [
            "-i",
            str(final_video),
            "-t",
            "30",
            "-vf",
            "scale=-1:1280,crop=720:1280,format=yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-c:a",
            "aac",
            str(short_video),
        ]
    )
    subprocess.run(short_cmd, check=True, capture_output=True)
    return final_video, short_video


def _mix_action_sfx(audio_path: Path, scene_action: str, emotions: list[str], duration: float, out_mp3: Path) -> Path:
    sfx_wav = out_mp3.with_suffix(".sfx.wav")
    try:
        generate_action_sfx(scene_action, emotions, duration, sfx_wav)
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-i", str(audio_path), "-i", str(sfx_wav),
                "-filter_complex", "[0:a][1:a]amix=inputs=2:duration=first:dropout_transition=1[aout]",
                "-map", "[aout]", "-c:a", "libmp3lame", "-b:a", "192k",
                str(out_mp3),
            ],
            check=True,
            capture_output=True,
        )
        return out_mp3
    except Exception:
        return audio_path
    finally:
        sfx_wav.unlink(missing_ok=True)


def _prepare_3d_scene_inputs(ep_dir: Path, scene_idx: int, turn_timeline: list[dict]) -> None:
    """Ensure WAV + _rhubarb.json files exist for blender_studio/engine_3d.py."""
    for j, turn in enumerate(turn_timeline, start=1):
        mp3_p = ep_dir / f"scene_{scene_idx}_line_{j}.mp3"
        wav_p = ep_dir / f"scene_{scene_idx}_line_{j}.wav"
        rhu_p = ep_dir / f"scene_{scene_idx}_line_{j}_rhubarb.json"
        if mp3_p.exists() and not wav_p.exists():
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3_p), "-ar", "16000", "-ac", "1", str(wav_p)],
                check=True,
                capture_output=True,
            )
        if not rhu_p.exists():
            cues = turn.get("cues") or []
            rhu_p.write_text(json.dumps({"mouthCues": cues}), encoding="utf-8")


def _render_3d_scene(
    ep_dir: Path,
    scene_idx: int,
    audio_path: Path,
    ass_path: Path,
    turn_timeline: list[dict],
    out_path: Path,
    set_location: str,
    scene_action: str,
) -> bool:
    """Render a scene using Blender 3D engine_3d.py; returns True on success, False to allow 2D fallback."""
    engine_script = Path("blender_studio/engine_3d.py")
    if not engine_script.exists():
        return False
    frames_dir = ep_dir / f"frames_3d_s{scene_idx}"
    if frames_dir.exists():
        import shutil
        shutil.rmtree(frames_dir, ignore_errors=True)
    frames_dir.mkdir(parents=True, exist_ok=True)
    try:
        _prepare_3d_scene_inputs(ep_dir, scene_idx, turn_timeline)
        cmd = [
            "blender", "--background", "--python", str(engine_script), "--",
            "--episode", str(ep_dir.resolve()),
            "--scene", str(scene_idx),
            "--format", "16:9",
            "--out_dir", str(frames_dir.resolve()),
        ]
        if set_location:
            cmd += ["--set", set_location]
        if scene_action:
            cmd += ["--action", scene_action]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if proc.returncode != 0 or not any(frames_dir.glob("frame_*.png")):
            return False

        ass_escaped = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-framerate", "24", "-i", str(frames_dir / "frame_%04d.png"),
                "-i", str(audio_path),
                "-vf", f"scale=1280:720:flags=lanczos,ass='{ass_escaped}'",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
                "-shortest", str(out_path),
            ],
            check=True,
            capture_output=True,
        )
        return True
    except Exception:
        return False
    finally:
        import shutil
        shutil.rmtree(frames_dir, ignore_errors=True)


def _render_scene_dispatch(
    *,
    ep_dir: Path,
    scene_idx: int,
    scene: Scene,
    bg_path: Path,
    render_audio: Path,
    ass_path: Path,
    scene_duration: float,
    turn_timeline: list[dict],
    cast_style: str,
    scene_clip_path: Path,
    raw_scenery: str,
    render_mode: str,
) -> None:
    if render_mode == "3d":
        ok_3d = _render_3d_scene(
            ep_dir=ep_dir,
            scene_idx=scene_idx,
            audio_path=render_audio,
            ass_path=ass_path,
            turn_timeline=turn_timeline,
            out_path=scene_clip_path,
            set_location=scene.set_location,
            scene_action=scene.scene_action,
        )
        if ok_3d:
            return
    render_cartoon_scene(
        bg_image_path=bg_path,
        audio_path=render_audio,
        ass_path=ass_path,
        scene_duration=scene_duration,
        turn_timeline=turn_timeline,
        cast_style=cast_style,
        out_path=scene_clip_path,
        set_location=scene.set_location,
        scene_action=scene.scene_action,
        scenery_hint=raw_scenery,
    )


def _load_saved_script(ep_dir: Path) -> EpisodeScript | None:
    sp = ep_dir / "script.json"
    if not sp.exists():
        return None
    try:
        return EpisodeScript.model_validate_json(sp.read_text(encoding="utf-8"))
    except Exception:
        return None


def generate_script_only(episode_id: int) -> None:
    ep = get_episode(episode_id)
    if not ep:
        return
    settings = get_settings()
    ep_dir = Path("output") / f"ep_{episode_id}"
    ep_dir.mkdir(parents=True, exist_ok=True)
    cast_style = detect_cast_style(settings["character_bible"])
    try:
        update_episode(episode_id, status="generating", error_msg="", progress_text="Writing editable script...")
        script = _generate_script(
            topic=ep["topic"],
            num_scenes=settings["num_scenes"],
            character_bible=settings["character_bible"],
            voice_name=settings["voice_name"],
            cast_style=cast_style,
            ep_dir=ep_dir,
        )
        _write_youtube_kit(script, ep["topic"], ep_dir)
        update_episode(
            episode_id,
            status="planned",
            title=script.title,
            moral=script.moral,
            progress_text="Script ready to edit & render",
        )
    except Exception as exc:
        update_episode(episode_id, status="failed", progress_text="Script failed", error_msg=str(exc))


def regenerate_single_scene(episode_id: int, scene_num: int) -> None:
    ep = get_episode(episode_id)
    if not ep:
        return
    settings = get_settings()
    ep_dir = Path("output") / f"ep_{episode_id}"
    script = _load_saved_script(ep_dir)
    if not script or not (1 <= scene_num <= len(script.scenes)):
        update_episode(episode_id, status="failed", error_msg=f"Scene {scene_num} not found in script.json")
        return

    cast_style = detect_cast_style(settings["character_bible"])
    render_mode = settings.get("render_mode", "2d")
    scene = script.scenes[scene_num - 1]
    try:
        update_episode(episode_id, status="generating", error_msg="", progress_text=f"Re-rendering Scene {scene_num}/{len(script.scenes)} ({render_mode.upper()})...")
        for old_f in ep_dir.glob(f"scene_{scene_num}*"):
            if old_f.suffix in (".mp3", ".wav", ".mp4", ".ass", ".json"):
                old_f.unlink(missing_ok=True)

        audio_path = ep_dir / f"scene_{scene_num}.mp3"
        ass_path = ep_dir / f"scene_{scene_num}.ass"
        bg_path = ep_dir / f"scene_{scene_num}_scenery.jpg"
        scene_clip_path = ep_dir / f"scene_{scene_num}.mp4"

        scene_duration, turn_timeline = _generate_scene_dialogue_and_lipsync(
            scene=scene, scene_idx=scene_num, base_voice=settings["voice_name"],
            ep_dir=ep_dir, audio_path=audio_path, ass_path=ass_path,
        )
        emos = [d.emotion for d in scene.dialogue]
        render_audio = _mix_action_sfx(audio_path, scene.scene_action, emos, scene_duration, ep_dir / f"scene_{scene_num}_sfx.mp3")
        if scene_num > 1:
            render_audio = mix_scene_chime(render_audio, ep_dir / f"scene_{scene_num}_chime.mp3")

        raw_scenery = scene.scenery_prompt.strip() or (scene.visual_prompts[0] if scene.visual_prompts else "") or scene.visual_prompt or ep["topic"]
        if not bg_path.exists():
            _generate_flux_image(raw_scenery, raw_scenery, bg_path)

        _render_scene_dispatch(
            ep_dir=ep_dir, scene_idx=scene_num, scene=scene, bg_path=bg_path,
            render_audio=render_audio, ass_path=ass_path, scene_duration=scene_duration,
            turn_timeline=turn_timeline, cast_style=cast_style, scene_clip_path=scene_clip_path,
            raw_scenery=raw_scenery, render_mode=render_mode,
        )

        intro_clip = ep_dir / "intro_card.mp4"
        outro_clip = ep_dir / "outro_card.mp4"
        clip_paths = [ep_dir / f"scene_{i}.mp4" for i in range(1, len(script.scenes) + 1) if (ep_dir / f"scene_{i}.mp4").exists()]
        seq = ([intro_clip] if intro_clip.exists() else []) + clip_paths + ([outro_clip] if outro_clip.exists() else [])
        final_video, short_video = _stitch_and_mix(seq, ep_dir, has_intro=intro_clip.exists())
        update_episode(
            episode_id, status="ready", progress_text=f"Scene {scene_num} updated!",
            video_path=f"/{final_video.as_posix()}", short_path=f"/{short_video.as_posix()}",
        )
    except Exception as exc:
        update_episode(episode_id, status="failed", progress_text=f"Scene {scene_num} re-render failed", error_msg=str(exc))


def dub_episode(episode_id: int, target_voice: str) -> None:
    ep = get_episode(episode_id)
    if not ep:
        return
    settings = get_settings()
    ep_dir = Path("output") / f"ep_{episode_id}"
    script = _load_saved_script(ep_dir)
    if not script:
        update_episode(episode_id, status="failed", error_msg="Generate episode script first before dubbing.")
        return

    lang_map = {"hi-IN": "Hindi", "ml-IN": "Malayalam", "en-IN": "Indian English", "en-US": "Natural US English"}
    lang_label = next((v for k, v in lang_map.items() if target_voice.startswith(k)), "English")
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        update_episode(episode_id, status="failed", error_msg="GEMINI_API_KEY missing for dubbing translation.")
        return

    try:
        update_episode(episode_id, status="generating", error_msg="", progress_text=f"Translating script to {lang_label}...")
        prompt = (
            f"Translate all dialogue 'text', 'narration', 'title', and 'moral' in this kids episode JSON into natural, kid-friendly {lang_label}. "
            "Keep the exact same JSON structure, scene_number, speaker, character_name, emotion, scene_action, set_location, and scenery_prompt.\n\n"
            + script.model_dump_json()
        )
        dubbed_script = _generate_json_with_retry(api_key, prompt, EpisodeScript)
        (ep_dir / "script.json").write_text(dubbed_script.model_dump_json(indent=2), encoding="utf-8")
        update_episode(episode_id, title=dubbed_script.title, moral=dubbed_script.moral)

        cast_style = detect_cast_style(settings["character_bible"])
        render_mode = settings.get("render_mode", "2d")
        clip_paths = []
        for idx, scene in enumerate(dubbed_script.scenes, start=1):
            update_episode(episode_id, progress_text=f"Dubbing {lang_label} Scene {idx}/{len(dubbed_script.scenes)}...")
            for old_f in ep_dir.glob(f"scene_{idx}_line_*"):
                old_f.unlink(missing_ok=True)
            audio_path = ep_dir / f"scene_{idx}.mp3"
            audio_path.unlink(missing_ok=True)
            ass_path = ep_dir / f"scene_{idx}.ass"
            bg_path = ep_dir / f"scene_{idx}_scenery.jpg"
            scene_clip_path = ep_dir / f"scene_{idx}.mp4"

            scene_duration, turn_timeline = _generate_scene_dialogue_and_lipsync(
                scene=scene, scene_idx=idx, base_voice=target_voice,
                ep_dir=ep_dir, audio_path=audio_path, ass_path=ass_path,
            )
            emos = [d.emotion for d in scene.dialogue]
            render_audio = _mix_action_sfx(audio_path, scene.scene_action, emos, scene_duration, ep_dir / f"scene_{idx}_sfx.mp3")
            if idx > 1:
                render_audio = mix_scene_chime(render_audio, ep_dir / f"scene_{idx}_chime.mp3")
            raw_scenery = scene.scenery_prompt.strip() or ep["topic"]
            if not bg_path.exists():
                _generate_flux_image(raw_scenery, raw_scenery, bg_path)
            _render_scene_dispatch(
                ep_dir=ep_dir, scene_idx=idx, scene=scene, bg_path=bg_path,
                render_audio=render_audio, ass_path=ass_path, scene_duration=scene_duration,
                turn_timeline=turn_timeline, cast_style=cast_style, scene_clip_path=scene_clip_path,
                raw_scenery=raw_scenery, render_mode=render_mode,
            )
            clip_paths.append(scene_clip_path)

        intro_clip = render_intro_card(ep_dir / "thumbnail_raw.jpg" if (ep_dir / "thumbnail_raw.jpg").exists() else ep_dir / "scene_1_scenery.jpg", dubbed_script.title, ep_dir / "intro_card.mp4")
        outro_clip = render_outro_card(ep_dir / f"scene_{len(dubbed_script.scenes)}_scenery.jpg", dubbed_script.moral, ep_dir / "outro_card.mp4")
        final_video, short_video = _stitch_and_mix([intro_clip] + clip_paths + [outro_clip], ep_dir, has_intro=True)
        update_episode(
            episode_id, status="ready", progress_text=f"Dubbed in {lang_label}!",
            video_path=f"/{final_video.as_posix()}", short_path=f"/{short_video.as_posix()}",
        )
    except Exception as exc:
        update_episode(episode_id, status="failed", progress_text=f"Dubbing failed ({lang_label})", error_msg=str(exc))


def generate_episode_pipeline(episode_id: int) -> None:
    ep = get_episode(episode_id)
    if not ep:
        return

    settings = get_settings()
    ep_dir = Path("output") / f"ep_{episode_id}"
    ep_dir.mkdir(parents=True, exist_ok=True)
    for _bf in ep_dir.rglob("*"):
        if _bf.is_file() and _bf.suffix in (".mp3", ".wav", ".mp4") and _bf.stat().st_size < 500:
            _bf.unlink(missing_ok=True)
    if (ep_dir / "final_episode.mp4").exists():
        for pat in ("*.mp4", "*.mp3", "*.wav", "*.ass", "turn_*.json", "lipsync_*.json"):
            for old_f in ep_dir.rglob(pat):
                old_f.unlink(missing_ok=True)

    cast_style = detect_cast_style(settings["character_bible"])
    render_mode = settings.get("render_mode", "2d")

    try:
        saved_script = _load_saved_script(ep_dir)
        if saved_script and ep.get("progress_text") == "Script ready to edit & render":
            update_episode(episode_id, status="generating", error_msg="", progress_text="Step 1/5: Using your edited script...")
            script = saved_script
        else:
            update_episode(episode_id, status="generating", error_msg="", progress_text="Step 1/5: Writing cartoon dialogue & YouTube SEO kit...")
            script = _generate_script(
                topic=ep["topic"],
                num_scenes=settings["num_scenes"],
                character_bible=settings["character_bible"],
                voice_name=settings["voice_name"],
                cast_style=cast_style,
                ep_dir=ep_dir,
            )
        _write_youtube_kit(script, ep["topic"], ep_dir)
        record_episode_memory(episode_id, script.title, script.episode_summary, script.moral, script.next_episode_hook)
        from backend.packaging_pro import generate_catchy_thumbnails
        from backend.short_renderer import render_native_short
        generate_catchy_thumbnails(ep_dir, script.title, getattr(script, 'thumb_hook', ''), script.scenes)
        render_native_short(ep_dir, ep_dir / 'short_teaser.mp4', script.title, getattr(script, 'thumb_hook', ''))
        update_episode(episode_id, title=script.title, moral=script.moral)

        update_episode(episode_id, progress_text="Step 2/5: Designing 16:9 YouTube thumbnail...")
        thumb_path = _create_youtube_thumbnail(settings["character_bible"], script, ep["topic"], ep_dir)

        clip_paths = []
        total = len(script.scenes)
        first_bg_path: Path | None = None
        last_bg_path: Path | None = None

        for idx, scene in enumerate(script.scenes, start=1):
            audio_path = ep_dir / f"scene_{idx}.mp3"
            ass_path = ep_dir / f"scene_{idx}.ass"
            bg_path = ep_dir / f"scene_{idx}_scenery.jpg"
            scene_clip_path = ep_dir / f"scene_{idx}.mp4"

            update_episode(episode_id, progress_text=f"Step 3/5: Voices & Rhubarb lip-sync (Scene {idx}/{total})...")
            scene_duration, turn_timeline = _generate_scene_dialogue_and_lipsync(
                scene=scene,
                scene_idx=idx,
                base_voice=settings["voice_name"],
                ep_dir=ep_dir,
                audio_path=audio_path,
                ass_path=ass_path,
            )

            emos = [d.emotion for d in scene.dialogue]
            render_audio = _mix_action_sfx(audio_path, scene.scene_action, emos, scene_duration, ep_dir / f"scene_{idx}_sfx.mp3")
            if idx > 1:
                render_audio = mix_scene_chime(render_audio, ep_dir / f"scene_{idx}_chime.mp3")

            update_episode(episode_id, progress_text=f"Step 4/5: Painting scenic background (Scene {idx}/{total})...")
            raw_scenery = (
                scene.scenery_prompt.strip()
                or (scene.visual_prompts[0] if scene.visual_prompts else "")
                or scene.visual_prompt
                or ep["topic"]
            )
            scenery_prompt = (
                f"Wide 16:9 Studio Ghibli and modern 2D anime cartoon background scenery: {raw_scenery}. "
                "Completely empty open footpath or floor across the entire lower-half foreground, zero people or kids in the foreground or midground, "
                "warm cinematic sunlight, clean painted animation background art, strictly no foreground characters, no faces, no text, no watermark."
            )
            fallback_scenery = (
                "Wide 16:9 Studio Ghibli painted animated movie background of a sunny colorful woodland park "
                "with a clear grassy path in the foreground, blooming flowers, cozy wooden bridge, warm sunlight, empty scenery, no characters, no text."
            )
            _generate_flux_image(scenery_prompt, fallback_scenery, bg_path)
            if first_bg_path is None:
                first_bg_path = bg_path
            last_bg_path = bg_path

            update_episode(episode_id, progress_text=f"Step 4/5: Rendering {render_mode.upper()} animation (Scene {idx}/{total})...")
            _render_scene_dispatch(
                ep_dir=ep_dir,
                scene_idx=idx,
                scene=scene,
                bg_path=bg_path,
                render_audio=render_audio,
                ass_path=ass_path,
                scene_duration=scene_duration,
                turn_timeline=turn_timeline,
                cast_style=cast_style,
                scene_clip_path=scene_clip_path,
                raw_scenery=raw_scenery,
                render_mode=render_mode,
            )
            clip_paths.append(scene_clip_path)

        update_episode(episode_id, progress_text="Step 5/5: Rendering intro/outro cards, mixing BGM & 9:16 Short...")
        raw_thumb = ep_dir / "thumbnail_raw.jpg"
        intro_clip = render_intro_card(raw_thumb if raw_thumb.exists() else first_bg_path, script.title, ep_dir / "intro_card.mp4")
        outro_clip = render_outro_card(last_bg_path or first_bg_path, script.moral, ep_dir / "outro_card.mp4")

        full_sequence = [intro_clip] + clip_paths + [outro_clip]
        final_video, short_video = _stitch_and_mix(full_sequence, ep_dir, has_intro=True)

        try:
            update_episode(
                episode_id,
                status="ready",
                progress_text="Ready to review & upload!",
                video_path=f"/{final_video.as_posix()}",
                short_path=f"/{short_video.as_posix()}",
                thumbnail_path=f"/{thumb_path.as_posix()}",
            )
        except Exception:
            update_episode(
                episode_id,
                status="ready",
                progress_text="Ready to review & upload!",
                video_path=f"/{final_video.as_posix()}",
                short_path=f"/{short_video.as_posix()}",
            )
    except Exception as exc:
        update_episode(
            episode_id,
            status="failed",
            progress_text="Failed (check error message)",
            error_msg=str(exc),
        )
