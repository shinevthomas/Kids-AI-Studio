import asyncio
import re
from pathlib import Path
import edge_tts

_ORIG_COMM = edge_tts.Communicate
_MALE_HINTS = ("Andrew", "Guy", "Prabhat", "Madhur", "Midhun", "Christopher", "Eric", "Steffan")


def _fallback_voice(voice: str) -> str:
    is_male = any(k in voice for k in _MALE_HINTS)
    if voice.startswith("hi-IN"):
        return "hi-IN-MadhurNeural" if is_male else "hi-IN-SwaraNeural"
    if voice.startswith("ml-IN"):
        return "ml-IN-MidhunNeural" if is_male else "ml-IN-SobhanaNeural"
    if voice.startswith("en-IN"):
        return "en-IN-PrabhatNeural" if is_male else "en-IN-NeerjaNeural"
    return "en-US-GuyNeural" if is_male else "en-US-JennyNeural"


def _clean_text(text: str) -> str:
    s = re.sub(r"[*_`#~<>|]+", " ", str(text or ""))
    s = re.sub(r"\s+", " ", s).strip()
    return s if re.search(r"\w", s) else "Hmm."


class SafeCommunicate:
    def __init__(self, text: str, voice: str = "en-US-AriaNeural", rate: str = "+0%", pitch: str = "+0Hz", **kwargs):
        self.text = _clean_text(text)
        self.voice = voice
        self.rate = rate or "+0%"
        self.pitch = pitch or "+0Hz"
        self.kwargs = kwargs

    def _attempts(self) -> list[tuple[str, str, str]]:
        fb = _fallback_voice(self.voice)
        raw = [
            (self.voice, self.rate, self.pitch),
            (self.voice, self.rate, "+0Hz"),
            (self.voice, "+0%", "+0Hz"),
            (fb, "+0%", "+0Hz"),
        ]
        seen, out = set(), []
        for item in raw:
            if item not in seen:
                seen.add(item)
                out.append(item)
        return out

    async def save(self, audio_fname, metadata_fname=None):
        last_err = None
        for v, r, p in self._attempts():
            try:
                comm = _ORIG_COMM(self.text, v, rate=r, pitch=p, **self.kwargs)
                if metadata_fname is not None:
                    await comm.save(audio_fname, metadata_fname)
                else:
                    await comm.save(audio_fname)
                if Path(audio_fname).exists() and Path(audio_fname).stat().st_size > 200:
                    return
                Path(audio_fname).unlink(missing_ok=True)
            except Exception as exc:
                Path(audio_fname).unlink(missing_ok=True)
                last_err = exc
                await asyncio.sleep(0.5)
        raise last_err or RuntimeError("Edge-TTS returned no audio after all fallbacks.")

    async def stream(self):
        last_err = None
        for v, r, p in self._attempts():
            try:
                comm = _ORIG_COMM(self.text, v, rate=r, pitch=p, **self.kwargs)
                chunks, got_audio = [], False
                async for ch in comm.stream():
                    if ch.get("type") == "audio":
                        got_audio = True
                    chunks.append(ch)
                if got_audio:
                    for ch in chunks:
                        yield ch
                    return
            except Exception as exc:
                last_err = exc
                await asyncio.sleep(0.5)
        raise last_err or RuntimeError("Edge-TTS stream returned no audio after all fallbacks.")


def install_safe_tts() -> None:
    edge_tts.Communicate = SafeCommunicate
