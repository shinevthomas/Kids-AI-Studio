import math
from PIL import Image, ImageDraw


def _limb(d: ImageDraw.ImageDraw, p1: tuple, p2: tuple, r1: int, r2: int, fill: tuple, out: tuple) -> None:
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    dist = max(math.hypot(dx, dy), 1.0)
    nx, ny = -dy / dist, dx / dist
    pts = [
        (p1[0] + nx * r1, p1[1] + ny * r1),
        (p2[0] + nx * r2, p2[1] + ny * r2),
        (p2[0] - nx * r2, p2[1] - ny * r2),
        (p1[0] - nx * r1, p1[1] - ny * r1),
    ]
    d.polygon(pts, fill=fill, outline=out, width=5)
    d.ellipse([p1[0] - r1, p1[1] - r1, p1[0] + r1, p1[1] + r1], fill=fill)
    d.ellipse([p2[0] - r2, p2[1] - r2, p2[0] + r2, p2[1] + r2], fill=fill)


def _hand(d: ImageDraw.ImageDraw, x: int, y: int, pose: str, skin: tuple, out: tuple, flip: int) -> None:
    # Palm
    d.ellipse([x - 24, y - 22, x + 24, y + 22], fill=skin, outline=out, width=5)
    # Thumb
    d.ellipse([x + flip * 14 - 10, y - 10, x + flip * 14 + 10, y + 12], fill=skin, outline=out, width=4)
    if pose == "point":
        # Raised index finger (explaining gesture) + curled fingers
        d.rounded_rectangle([x - 8, y - 58, x + 10, y - 8], radius=8, fill=skin, outline=out, width=4)
        for fx in (-16, 4, 16):
            d.ellipse([x + fx - 7, y - 16, x + fx + 7, y + 2], fill=skin, outline=out, width=3)
    elif pose == "fist":
        for fx in (-15, -5, 5, 15):
            d.ellipse([x + fx - 7, y - 12, x + fx + 7, y + 6], fill=skin, outline=out, width=3)
    else:
        # Open natural cartoon fingers
        for fx, fy in [(-16, -24), (-5, -30), (7, -28), (17, -20)]:
            d.rounded_rectangle([x + fx - 6, y + fy, x + fx + 6, y - 4], radius=5, fill=skin, outline=out, width=3)


def render_human_kid(is_girl: bool, emotion: str, blink: bool, mouth_shape: str, draw_eyes_fn, draw_mouth_fn) -> Image.Image:
    W, H = 960, 1040
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    out = (44, 28, 22, 255)
    skin = (238, 190, 152, 255)
    skin_sh = (212, 158, 118, 255)
    hair = (118, 72, 38, 255) if is_girl else (34, 30, 36, 255)
    hair_hi = (164, 112, 68, 255) if is_girl else (74, 70, 84, 255)
    look = -1 if is_girl else 1

    # High side ponytail behind head for Diya
    if is_girl:
        d.polygon([(640, 210), (775, 225), (810, 385), (710, 445), (655, 345)], fill=hair, outline=out, width=7)
        d.ellipse([630, 185, 688, 245], fill=(244, 63, 94, 255), outline=out, width=5)

    # Human legs (thighs, knees, calves, white socks, sneakers)
    for lx in (425, 535):
        _limb(d, (lx, 765), (lx - 4, 875), 34, 26, skin, out)
        _limb(d, (lx - 4, 875), (lx, 960), 25, 20, skin, out)
        d.rounded_rectangle([lx - 24, 912, lx + 24, 964], radius=10, fill=(252, 252, 255, 255), outline=out, width=5)
        shoe_col = (236, 72, 120, 255) if is_girl else (37, 99, 235, 255)
        toe = lx + look * 22
        d.rounded_rectangle([min(lx - 32, toe - 28), 954, max(lx + 32, toe + 28), 1006], radius=20, fill=shoe_col, outline=out, width=6)
        d.rectangle([min(lx - 30, toe - 26), 990, max(lx + 30, toe + 26), 1006], fill=(248, 250, 252, 255), outline=out, width=4)

    # Articulated human arms & hand poses based on emotion
    sleeve_col = (244, 114, 152, 255) if is_girl else (46, 134, 222, 255)
    if emotion in ("angry", "arguing"):
        l_arm, r_arm, l_pose, r_pose = ((375, 565), (275, 655), (355, 725)), ((585, 565), (685, 655), (605, 725)), "fist", "fist"
    elif emotion in ("excited", "surprised"):
        l_arm, r_arm, l_pose, r_pose = ((375, 565), (275, 600), (245, 480)), ((585, 565), (685, 600), (715, 480)), "open", "open"
    elif emotion in ("curious", "cheerful", "warm"):
        if is_girl:
            l_arm, r_arm, l_pose, r_pose = ((375, 565), (305, 665), (285, 545)), ((585, 565), (645, 675), (620, 760)), "point", "open"
        else:
            l_arm, r_arm, l_pose, r_pose = ((375, 565), (315, 675), (340, 760)), ((585, 565), (655, 665), (675, 545)), "open", "point"
    elif emotion in ("sad", "apologetic"):
        l_arm, r_arm, l_pose, r_pose = ((380, 575), (335, 695), (395, 750)), ((580, 575), (625, 695), (565, 750)), "open", "open"
    else:
        l_arm, r_arm, l_pose, r_pose = ((375, 565), (300, 675), (315, 765)), ((585, 565), (660, 675), (645, 765)), "open", "open"

    for (sh, el, wr), pose, fl in [(l_arm, l_pose, 1), (r_arm, r_pose, -1)]:
        _limb(d, sh, el, 30, 24, skin, out)
        mid = ((sh[0] + el[0]) // 2, (sh[1] + el[1]) // 2)
        _limb(d, sh, mid, 35, 31, sleeve_col, out)
        _limb(d, el, wr, 23, 19, skin, out)
        _hand(d, wr[0], wr[1], pose, skin, out, fl)

    # Human tapered torso & clothing (classroom cartoon style)
    if is_girl:
        # Pink shirt + pastel green pinafore dress
        d.polygon([(375, 545), (585, 545), (610, 745), (350, 745)], fill=(244, 114, 152, 255), outline=out, width=7)
        d.polygon([(390, 615), (570, 615), (645, 845), (315, 845)], fill=(163, 212, 134, 255), outline=out, width=7)
        d.rectangle([402, 545, 434, 625], fill=(163, 212, 134, 255), outline=out, width=5)
        d.rectangle([526, 545, 558, 625], fill=(163, 212, 134, 255), outline=out, width=5)
        d.ellipse([410, 608, 426, 624], fill=(254, 240, 138, 255), outline=out, width=3)
        d.ellipse([534, 608, 550, 624], fill=(254, 240, 138, 255), outline=out, width=3)
    else:
        # Blue collared school shirt + red scarf/tie + shorts
        d.polygon([(365, 545), (595, 545), (580, 765), (380, 765)], fill=(46, 134, 222, 255), outline=out, width=7)
        d.polygon([(380, 755), (580, 755), (595, 855), (495, 855), (480, 810), (465, 855), (365, 855)], fill=(51, 65, 85, 255), outline=out, width=7)
        # Collar & red tie
        d.polygon([(435, 542), (480, 588), (410, 578)], fill=(147, 197, 253, 255), outline=out, width=5)
        d.polygon([(525, 542), (480, 588), (550, 578)], fill=(147, 197, 253, 255), outline=out, width=5)
        d.polygon([(466, 576), (494, 576), (506, 678), (480, 712), (454, 678)], fill=(220, 38, 38, 255), outline=out, width=5)

    # Neck with subtle chin shadow
    d.rounded_rectangle([442, 488, 518, 564], radius=20, fill=skin, outline=out, width=6)
    d.arc([444, 492, 516, 542], 15, 165, fill=skin_sh, width=10)

    # Ears
    for ex in (282, 678):
        d.ellipse([ex - 30, 330, ex + 30, 412], fill=skin, outline=out, width=6)
        d.arc([ex - 14, 350, ex + 14, 392], 20, 170, fill=skin_sh, width=4)

    # Contoured human head & jawline (tapered chin instead of a round ball)
    d.ellipse([288, 175, 672, 505], fill=skin, outline=out, width=7)
    d.polygon([(310, 370), (355, 485), (445, 535), (515, 535), (605, 485), (650, 370)], fill=skin)
    d.line([(306, 390), (355, 488), (445, 534), (515, 534), (605, 488), (654, 390)], fill=out, width=7, joint="curve")

    # Layered cartoon hair + bangs + shine highlight
    d.pieslice([272, 132, 688, 430], 172, 368, fill=hair, outline=out, width=7)
    if is_girl:
        d.polygon([(292, 275), (345, 225), (385, 290), (440, 220), (485, 285), (535, 220), (585, 288), (668, 272), (655, 200), (305, 200)], fill=hair, outline=out, width=5)
        d.polygon([(278, 275), (322, 280), (325, 430), (288, 410)], fill=hair, outline=out, width=5)
        d.polygon([(682, 275), (638, 280), (635, 430), (672, 410)], fill=hair, outline=out, width=5)
    else:
        d.polygon([(282, 265), (345, 195), (380, 285), (435, 190), (485, 275), (535, 185), (595, 275), (676, 258), (652, 165), (310, 165)], fill=hair, outline=out, width=5)
    d.arc([345, 165, 615, 255], 200, 335, fill=hair_hi, width=10)

    # Blush, eyes, small human nose & lip-synced mouth
    blush = (255, 118, 128, 175) if emotion in ("angry", "embarrassed") else (255, 138, 138, 120)
    d.ellipse([330, 405, 392, 438], fill=blush)
    d.ellipse([568, 405, 630, 438], fill=blush)

    iris = (58, 128, 208, 255) if is_girl else (74, 46, 28, 255)
    draw_eyes_fn(d, 408, 552, 355, look_dir=look, iris_color=iris, blink=blink, emotion=emotion, brow_color=hair)
    d.arc([468, 396, 492, 422], 15, 165, fill=skin_sh, width=5)
    draw_mouth_fn(d, 480, 468, mouth_shape, scale=1.02)

    return img.resize((480, 520), Image.Resampling.LANCZOS)
