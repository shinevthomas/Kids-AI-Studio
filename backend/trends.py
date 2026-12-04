from backend.gemini_helper import generate_json_with_retry
import os
import xml.etree.ElementTree as ET

import requests
from google import genai
from google.genai import types
from pydantic import BaseModel

from backend.database import replace_trends


class TrendIdeaList(BaseModel):
    ideas: list[str]


def _fetch_google_trends_keywords() -> list[str]:
    try:
        resp = requests.get("https://trends.google.com/trending/rss?geo=IN", timeout=10)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        titles = [el.text.strip() for el in root.findall(".//item/title") if el.text]
        return titles[:8]
    except Exception:
        return []


def _fetch_youtube_kids_titles() -> list[str]:
    yt_key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not yt_key or yt_key == "optional_leave_empty_for_now":
        return []
    try:
        resp = requests.get(
            "https://www.googleapis.com/youtube/v3/search",
            params={
                "part": "snippet",
                "q": "kids moral bedtime story animation",
                "type": "video",
                "order": "viewCount",
                "maxResults": 6,
                "safeSearch": "strict",
                "key": yt_key,
            },
            timeout=10,
        )
        resp.raise_for_status()
        return [item["snippet"]["title"] for item in resp.json().get("items", [])]
    except Exception:
        return []


def refresh_trending_ideas() -> list[dict]:
    google_keywords = _fetch_google_trends_keywords()
    yt_titles = _fetch_youtube_kids_titles()

    source_label = "YouTube + Gemini" if yt_titles else "Google Trends + Gemini"
    api_key = os.getenv("GEMINI_API_KEY", "").strip()

    if not api_key or api_key == "paste_your_gemini_key_here":
        fallback = [
            {"title": "Pip the Fox and the Whispering Raincloud (Kindness Story)", "source": "Starter Idea"},
            {"title": "The Little Firefly Who Forgot How to Glow (Courage Story)", "source": "Starter Idea"},
            {"title": "Pip Builds a Tiny Bridge for the Lost Baby Turtle (Teamwork)", "source": "Starter Idea"},
            {"title": "Why the Moon Changes Shape Every Night (Fun Kids Science)", "source": "Starter Idea"},
            {"title": "The Secret Garden of Singing Sunflowers (Sharing Story)", "source": "Starter Idea"},
            {"title": "Pip's Midnight Train to Dreamland (Calming Bedtime Tale)", "source": "Starter Idea"},
        ]
        return replace_trends(fallback)

    client = genai.Client(api_key=api_key)
    prompt = f"""
    Generate 6 fresh, fun, 100% child-safe (ages 4 to 8) YouTube episode topic ideas
    for an animated storybook show featuring a friendly main character.
    Inspiration from current YouTube kids titles (if any): {yt_titles}
    Current general trends in India (only use safe themes like seasons, festivals, sports, space, animals): {google_keywords}
    Make each idea a catchy episode topic with a positive moral or fun learning angle.
    """

    response = generate_json_with_retry(api_key, prompt, TrendIdeaList)

    parsed = TrendIdeaList.model_validate_json(response.text)
    items = [{"title": idea.strip(), "source": source_label} for idea in parsed.ideas[:6]]
    return replace_trends(items)
