import math
from PIL import Image, ImageDraw, ImageOps

STAGE_W, STAGE_H = 1600, 900


def detect_environment(set_location: str, scenery_hint: str) -> str:
    txt = f"{set_location or ''} {scenery_hint or ''}".lower()
    if any(k in txt for k in ("city", "market", "traffic", "town", "bazaar", "mall", "street")):
        return "city"
    if any(k in txt for k in ("village", "farm", "paddy", "field", "rural", "mango", "river", "countryside")):
        return "village"
    if any(k in txt for k in ("bus", "stop", "station")):
        return "bus_stop"
    if any(k in txt for k in ("play", "park", "swing", "ground", "garden", "cricket")):
        return "playground"
    if any(k in txt for k in ("class", "school", "desk", "chalkboard", "study")):
        return "classroom"
    if any(k in txt for k in ("living", "sofa", "home", "room", "kitchen", "dining")):
        return "living_room"
    return "city"


def build_scrolling_stage(bg_stage: Image.Image) -> Image.Image:
    """Seamless 2x-wide mirrored backdrop so walk-and-talk panning never shows a seam."""
    wide = Image.new("RGB", (STAGE_W * 2, STAGE_H))
    wide.paste(bg_stage, (0, 0))
    wide.paste(ImageOps.mirror(bg_stage), (STAGE_W, 0))
    return wide


def sample_scrolling_frame(wide_bg: Image.Image, t: float, speed: float = 96.0) -> Image.Image:
    span = STAGE_W * 2
    ox = int(t * speed) % span
    if ox + STAGE_W <= span:
        return wide_bg.crop((ox, 0, ox + STAGE_W, STAGE_H))
    first_w = span - ox
    out = Image.new("RGB", (STAGE_W, STAGE_H))
    out.paste(wide_bg.crop((ox, 0, span, STAGE_H)), (0, 0))
    out.paste(wide_bg.crop((0, 0, STAGE_W - first_w, STAGE_H)), (first_w, 0))
    return out


def draw_living_world(stage: Image.Image, env: str, t: float) -> None:
    """Subtle painted-anime atmospheric FX (sunbeams, drifting leaves, birds, light motes)—zero flat stickers."""
    d = ImageDraw.Draw(stage, "RGBA")

    # Gentle diagonal warm sunlight rays in top sky/window zone
    ray_shift = int(math.sin(t * 0.45) * 28)
    for rx in (240, 740, 1180):
        x = rx + ray_shift
        d.polygon([(x, 0), (x + 110, 0), (x - 140, 520), (x - 240, 520)], fill=(255, 246, 200, 14))

    # Warm floating sunlit dust / pollen motes
    for i in range(14):
        mx = int((110 + i * 118 + t * (16 + (i % 3) * 6)) % STAGE_W)
        my = int(110 + (i % 5) * 135 + math.sin(t * 1.5 + i) * 18)
        r = 3 + (i % 3)
        d.ellipse([mx - r, my - r, mx + r, my + r], fill=(255, 248, 210, 75))

    if env in ("classroom", "living_room", "dining_table"):
        return

    # Softly drifting leaves in outdoor scenes
    for i in range(6):
        lx = int(STAGE_W - ((t * (72 + i * 11) + i * 290) % (STAGE_W + 120)))
        ly = int(140 + (i * 95) + math.sin(t * 2.4 + i) * 32)
        d.ellipse([lx - 7, ly - 3, lx + 7, ly + 3], fill=(116, 178, 72, 165))

    # Distant tiny bird silhouettes high in the sky
    for bx0, by0, bspd in [(210, 120, 44), (255, 136, 42), (980, 96, 38)]:
        bx = int((bx0 + t * bspd) % (STAGE_W + 120)) - 60
        flap = int(math.sin(t * 8.5 + bx0) * 6)
        d.line([(bx - 9, by0 + flap), (bx, by0), (bx + 9, by0 + flap)], fill=(48, 56, 70, 140), width=2)