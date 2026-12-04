import math
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

_RIG_CACHE: dict[tuple[int, bool], dict] = {}


def _split_character(img: Image.Image, hip_y_520: int, flip_h: bool) -> dict:
    key = (id(img), flip_h)
    cached = _RIG_CACHE.get(key)
    if cached is not None:
        return cached

    src = ImageOps.mirror(img) if flip_h else img
    w, h = src.size
    alpha = src.getchannel("A")
    px = alpha.load()

    # 1. Scan the lower leg region (68% to 92% height) where the real gap between legs exists
    y_gap_start = int(h * 0.68)
    y_gap_end = int(h * 0.92)
    x0, x1 = int(w * 0.34), int(w * 0.66)
    best_x, best_cnt = w // 2, 10**9
    for x in range(x0, x1):
        cnt = sum(1 for y in range(y_gap_start, y_gap_end, 2) if px[x, y] > 80)
        if cnt < best_cnt:
            best_cnt = cnt
            best_x = x
    split_x = best_x

    # 2. Auto-detect the shorts/dress hem (highest y where the gap between legs begins)
    hy_default = max(int(h * 0.60), min(int(h * 0.78), int(round(hip_y_520 * (h / 520.0)))))
    hem_y = hy_default
    for y in range(int(h * 0.58), int(h * 0.80)):
        if px[split_x, y] <= 60:
            hem_y = y
            break
    hy = max(int(h * 0.58), min(int(h * 0.78), hem_y))

    # 3. Find each leg's center pivot below the hem and the exact floor line (feet_y)
    l_xs, r_xs = [], []
    feet_y = h - 4
    for y in range(hy, h):
        for x in range(0, w, 2):
            if px[x, y] > 80:
                feet_y = y
                if y < min(h, hy + int(h * 0.12)):
                    (l_xs if x < split_x else r_xs).append(x)

    l_piv = int(sum(l_xs) / len(l_xs)) if l_xs else max(int(w * 0.34), split_x - int(w * 0.09))
    r_piv = int(sum(r_xs) / len(r_xs)) if r_xs else min(int(w * 0.66), split_x + int(w * 0.09))

    # 4. Keep shorts/dress intact on upper body; split left & right legs cleanly underneath
    upper = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    upper.paste(src.crop((0, 0, w, min(h, hy + 6))), (0, 0))

    leg_top = max(0, hy - 6)
    left_leg = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    left_leg.paste(src.crop((0, leg_top, split_x, h)), (0, leg_top))

    right_leg = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    right_leg.paste(src.crop((split_x, leg_top, w, h)), (split_x, leg_top))

    data = {
        "upper": upper,
        "left_leg": left_leg,
        "right_leg": right_leg,
        "hy": hy,
        "l_piv": l_piv,
        "r_piv": r_piv,
        "feet_y": feet_y,
    }
    if len(_RIG_CACHE) > 96:
        _RIG_CACHE.clear()
    _RIG_CACHE[key] = data
    return data


def render_walking_sprite(img: Image.Image, hip_y_520: int, phase: float, flip_h: bool = False) -> Image.Image:
    """Animates grounded two-leg opposite-phase walking with zero floating."""
    rig = _split_character(img, hip_y_520, flip_h)
    w, h = img.size
    scale = h / 520.0

    # Opposite-phase leg swing (left forward while right goes back)
    s = math.sin(phase)
    ang_l = s * 14.0
    ang_r = -s * 14.0

    # Only the forward-swinging foot lifts slightly; planted foot stays on the ground
    lift_l = -int(max(0.0, s) * 6.0 * scale)
    lift_r = -int(max(0.0, -s) * 6.0 * scale)

    # Natural hip dip at full stride (positive = down) so torso stays connected to legs
    stride_dip = int(abs(s) * 4.0 * scale)

    l_rot = rig["left_leg"].rotate(ang_l, resample=Image.Resampling.BILINEAR, center=(rig["l_piv"], rig["hy"]), expand=False)
    r_rot = rig["right_leg"].rotate(ang_r, resample=Image.Resampling.BILINEAR, center=(rig["r_piv"], rig["hy"]), expand=False)

    # Compose legs first
    legs_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if s >= 0:
        legs_layer.alpha_composite(r_rot, (0, lift_r))
        legs_layer.alpha_composite(l_rot, (0, lift_l))
    else:
        legs_layer.alpha_composite(l_rot, (0, lift_l))
        legs_layer.alpha_composite(r_rot, (0, lift_r))

    # Ground-lock: shift down so the lowest planted shoe pixel ALWAYS touches feet_y
    bbox = legs_layer.getbbox()
    ground_shift = max(0, rig["feet_y"] - bbox[3]) if bbox else 0

    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.alpha_composite(legs_layer, (0, ground_shift))

    # Subtle forward torso lean + grounded hip dip
    upper_tilted = rig["upper"].rotate(-1.5, resample=Image.Resampling.BILINEAR, center=(w // 2, rig["hy"]), expand=False)
    out.alpha_composite(upper_tilted, (0, ground_shift + stride_dip))
    return out


def compute_scene_tint(bg_stage: Image.Image) -> tuple[int, int, int]:
    tiny = bg_stage.resize((16, 9), Image.Resampling.BILINEAR)
    px = list(tiny.getdata())
    n = max(1, len(px))
    return (
        sum(p[0] for p in px) // n,
        sum(p[1] for p in px) // n,
        sum(p[2] for p in px) // n,
    )


def apply_scene_light(img: Image.Image, tint_rgb: tuple[int, int, int], strength: float = 0.11) -> Image.Image:
    """Blends subtle ambient scene color into the character so they sit naturally inside the world."""
    rgb = img.convert("RGB")
    overlay = Image.new("RGB", img.size, tint_rgb)
    lit = ImageChops.blend(rgb, overlay, strength)
    r, g, b = lit.split()
    return Image.merge("RGBA", (r, g, b, img.getchannel("A")))


def draw_grounded_shadow(stage: Image.Image, x: int, y: int, w: int, h: int, walking: bool, phase: float) -> None:
    """Draws a crisp contact shadow anchored directly beneath the shoes."""
    sw = int(w * (0.48 + (0.06 * abs(math.sin(phase)) if walking else 0.0)))
    sh = max(16, int(h * 0.055))
    sh_img = Image.new("RGBA", (sw + 24, sh + 24), (0, 0, 0, 0))
    d = ImageDraw.Draw(sh_img)
    d.ellipse([12, 12, sw + 12, sh + 12], fill=(14, 18, 28, 135))
    d.ellipse([24, 16, sw, sh + 8], fill=(8, 10, 18, 110))
    sh_img = sh_img.filter(ImageFilter.GaussianBlur(7))
    cx = x + w // 2
    foot_y = y + int(h * 0.965)
    stage.paste(sh_img, (cx - sh_img.width // 2, foot_y - sh_img.height // 2), sh_img)