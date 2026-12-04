import array
import math
import random
import wave
from pathlib import Path

SR = 16000


def _build_loop_samples(env: str, loop_sec: float = 6.0) -> list[float]:
    n = int(SR * loop_sec)
    rng = random.Random(hash(env) & 0xFFFF)
    buf = [0.0] * n

    # Smooth low-pass filtered air/wind bed (warm room tone or outdoor breeze)
    lp = 0.0
    alpha = 0.025 if env in ("classroom", "living_room", "dining_table") else 0.045
    base_gain = 0.09 if env in ("classroom", "living_room", "dining_table") else 0.14
    for i in range(n):
        t = i / SR
        sway = 0.75 + 0.25 * math.sin(2.0 * math.pi * t / loop_sec)
        lp += alpha * (rng.uniform(-1.0, 1.0) - lp)
        buf[i] = lp * base_gain * sway

    if env in ("village", "playground", "outdoor"):
        # Cheerful soft cartoon bird chirps spaced naturally across the 6s loop
        chirps = [(0.6, 2600, 3300, 0.14), (0.82, 2900, 2400, 0.12), (2.7, 2500, 3400, 0.16), (4.4, 3000, 2650, 0.13)]
        for start_s, f0, f1, dur in chirps:
            s0, count = int(start_s * SR), int(dur * SR)
            for k in range(count):
                idx = (s0 + k) % n
                u = k / max(1, count - 1)
                env_amp = math.sin(math.pi * u) * 0.12
                freq = f0 + (f1 - f0) * u
                buf[idx] += math.sin(2.0 * math.pi * freq * (k / SR)) * env_amp

    elif env in ("city", "bus_stop"):
        # Warm distant traffic hum (soft low harmonics + gentle swell)
        for i in range(n):
            t = i / SR
            swell = 0.65 + 0.35 * math.sin(2.0 * math.pi * t / 3.0)
            hum = (math.sin(2.0 * math.pi * 88.0 * t) * 0.035 + math.sin(2.0 * math.pi * 132.0 * t) * 0.02) * swell
            buf[i] += hum

    else:
        # Cozy indoor subtle wall-clock tick every 1.0s
        for sec in range(int(loop_sec)):
            s0 = int(sec * SR)
            for k in range(int(0.018 * SR)):
                idx = (s0 + k) % n
                decay = math.exp(-k / 45.0)
                buf[idx] += math.sin(2.0 * math.pi * 1150.0 * (k / SR)) * 0.06 * decay

    return buf


def generate_scene_ambience(env: str, duration: float, out_wav: Path) -> Path:
    loop = _build_loop_samples(env, loop_sec=6.0)
    ln = len(loop)
    total = max(SR, int(math.ceil(duration * SR)))
    fade = min(int(0.35 * SR), total // 4)

    pcm = array.array("h")
    for i in range(total):
        v = loop[i % ln]
        if i < fade:
            v *= i / fade
        elif i > total - fade:
            v *= (total - i) / fade
        pcm.append(max(-32767, min(32767, int(v * 32767.0))))

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    return out_wav