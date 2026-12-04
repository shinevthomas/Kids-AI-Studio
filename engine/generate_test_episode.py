import asyncio
import base64
import os
import subprocess
import time
from pathlib import Path

import edge_tts
import requests
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel

load_dotenv()

OUTPUT_DIR = Path("output/test_episode")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

CHARACTER_BIBLE = (
    "Pip, a small cheerful orange fox cub wearing a bright blue scarf and a tiny green backpack. "
    "2D Pixar-style colorful watercolor children's storybook illustration, soft warm lighting, "
    "clean details, no text, no watermark."
)

VOICE_NAME = "en-IN-NeerjaNeural"


class Scene(BaseModel):
    scene_number: int
    narration: str
    visual_prompt: str


class EpisodeScript(BaseModel):
    title: str
    moral: str
    scenes: list[Scene]


def generate_script(topic: str, num_scenes: int = 3) -> EpisodeScript:
    script_file = OUTPUT_DIR / "script.json"
    if script_file.exists():
        print("Reusing saved script.json...")
        return EpisodeScript.model_validate_json(script_file.read_text(encoding="utf-8"))

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = f"""
    Write a warm, safe, fun children's storybook episode (ages 4 to 8) about: "{topic}".
    Main character: Pip the little orange fox cub.
    Split the story into exactly {num_scenes} scenes.
    Each scene's narration should be 2 to 3 lively sentences (about 15 seconds when read aloud).
    Each scene's visual_prompt should describe Pip's action, expression, and background clearly.
    Keep everything gentle, positive, and 100% child-safe.
    """

    response = client.models.generate_content(
        model="gemini-3.8-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=EpisodeScript,
        ),
    )

    episode = EpisodeScript.model_validate_json(response.text)
    script_file.write_text(episode.model_dump_json(indent=2), encoding="utf-8")
    return episode


async def generate_audio(text: str, audio_path: Path) -> None:
    if audio_path.exists():
        return
    communicate = edge_tts.Communicate(text=text, voice=VOICE_NAME)
    await communicate.save(str(audio_path))


def generate_image(scene_prompt: str, image_path: Path) -> None:
    if image_path.exists():
        return

    account_id = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    api_token = os.environ["CLOUDFLARE_API_TOKEN"]
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/@cf/black-forest-labs/flux-1-schnell"

    full_prompt = f"{CHARACTER_BIBLE} Scene: {scene_prompt}"
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {api_token}"},
        json={"prompt": full_prompt, "steps": 4},
        timeout=60,
    )
    resp.raise_for_status()
    img_b64 = resp.json()["result"]["image"]
    image_path.write_bytes(base64.b64decode(img_b64))
    time.sleep(2)


def get_audio_duration(audio_path: Path) -> float:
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


def render_scene_clip(image_path: Path, audio_path: Path, clip_path: Path) -> None:
    if clip_path.exists():
        return

    duration = get_audio_duration(audio_path) + 0.5
    fps = 25
    total_frames = int(duration * fps)

    vf_filter = (
        f"scale=1920:1080:force_original_aspect_ratio=increase,"
        f"crop=1920:1080,"
        f"zoompan=z='min(zoom+0.0008,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":d={total_frames}:s=1280x720:fps={fps},"
        f"format=yuv420p"
    )

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(image_path),
            "-i",
            str(audio_path),
            "-vf",
            vf_filter,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-t",
            f"{duration:.2f}",
            str(clip_path),
        ],
        check=True,
    )


def stitch_episode(clip_paths: list[Path], final_output: Path) -> None:
    concat_file = OUTPUT_DIR / "concat.txt"
    lines = [f"file '{p.resolve()}'" for p in clip_paths]
    concat_file.write_text("\n".join(lines), encoding="utf-8")

    subprocess.run(
        [
            "ffmpeg",
            "-y",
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
            str(final_output),
        ],
        check=True,
    )


async def main() -> None:
    topic = "Pip the little fox learns the joy of sharing berries with a hungry hedgehog"
    print("1/4 Generating episode script with Gemini...")
    episode = generate_script(topic, num_scenes=3)
    print(f"    Title: {episode.title}")

    clip_paths = []
    for scene in episode.scenes:
        idx = scene.scene_number
        audio_path = OUTPUT_DIR / f"scene_{idx}.mp3"
        image_path = OUTPUT_DIR / f"scene_{idx}.jpg"
        clip_path = OUTPUT_DIR / f"scene_{idx}.mp4"

        print(f"2/4 Generating voice for Scene {idx}...")
        await generate_audio(scene.narration, audio_path)

        print(f"3/4 Generating illustration for Scene {idx}...")
        generate_image(scene.visual_prompt, image_path)

        print(f"    Rendering animated clip for Scene {idx}...")
        render_scene_clip(image_path, audio_path, clip_path)
        clip_paths.append(clip_path)

    final_video = OUTPUT_DIR / "final_episode.mp4"
    print("4/4 Stitching final episode...")
    stitch_episode(clip_paths, final_video)
    print(f"\nDone! Play your episode: {final_video.resolve()}")


if __name__ == "__main__":
    asyncio.run(main())
