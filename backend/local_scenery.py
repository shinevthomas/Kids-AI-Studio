import hashlib
import math
import random
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

W, H = 1600, 900


def _bg_kid(d: ImageDraw.ImageDraw, x: int, y: int, s: float, shirt: tuple, hair: tuple) -> None:
    """Draws a small cartoon kid silhouette in the distant background."""
    hr = int(18 * s)
    d.ellipse([x - hr, y - int(66 * s), x + hr, y - int(30 * s)], fill=(232, 184, 144, 235), outline=(55, 38, 28, 200), width=2)
    d.pieslice([x - hr - 2, y - int(70 * s), x + hr + 2, y - int(38 * s)], 175, 365, fill=hair)
    d.rounded_rectangle([x - int(18 * s), y - int(30 * s), x + int(18 * s), y + int(14 * s)], radius=8, fill=shirt, outline=(45, 35, 35, 190), width=2)
    d.line([(x - int(8 * s), y + int(14 * s)), (x - int(10 * s), y + int(44 * s))], fill=(52, 65, 85, 220), width=max(3, int(6 * s)))
    d.line([(x + int(8 * s), y + int(14 * s)), (x + int(10 * s), y + int(44 * s))], fill=(52, 65, 85, 220), width=max(3, int(6 * s)))


def _paint_classroom(img: Image.Image, rng: random.Random) -> None:
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, 0, W, 640], fill=(246, 226, 188))
    d.rectangle([0, 640, W, H], fill=(198, 152, 102))
    # Sunlit left window + trees outside
    d.rectangle([40, 75, 340, 445], fill=(162, 222, 255), outline=(146, 94, 48), width=12)
    d.ellipse([65, 250, 290, 435], fill=(92, 178, 86))
    d.line([(190, 75), (190, 445)], fill=(146, 94, 48), width=8)
    d.line([(40, 260), (340, 260)], fill=(146, 94, 48), width=8)
    # Green chalkboard with chalk scribbles
    d.rounded_rectangle([420, 85, 1340, 435], radius=14, fill=(36, 96, 62), outline=(156, 102, 52), width=14)
    for y in (155, 215, 275):
        d.line([(480, y), (760 + rng.randint(0, 180), y)], fill=(235, 245, 230, 140), width=4)
    # Background classmates sitting at back-row desks
    shirts = [(59, 130, 246), (236, 72, 153), (245, 158, 11), (34, 197, 94), (139, 92, 246)]
    for i, bx in enumerate((250, 560, 860, 1140, 1380)):
        _bg_kid(d, bx, 555, 1.1, shirts[i % len(shirts)], (42, 30, 26))
        d.rounded_rectangle([bx - 88, 558, bx + 88, 635], radius=10, fill=(214, 154, 86), outline=(112, 72, 34), width=4)


def _paint_bus_stop(img: Image.Image, rng: random.Random) -> None:
    d = ImageDraw.Draw(img, "RGBA")
    for y in range(560):
        t = y / 560
        d.line([(0, y), (W, y)], fill=(int(96 + 98 * t), int(186 + 52 * t), 252))
    # Distant buildings & trees
    for bx, bw, bh, col in [(60, 190, 240, (240, 210, 175)), (270, 210, 280, (226, 200, 180)), (1220, 260, 260, (232, 216, 186))]:
        d.rectangle([bx, 540 - bh, bx + bw, 540], fill=col, outline=(138, 112, 92), width=4)
    # Road & sidewalk
    d.rectangle([0, 540, W, 710], fill=(82, 88, 102))
    for rx in range(40, W, 170):
        d.rectangle([rx, 618, rx + 95, 630], fill=(250, 224, 110))
    d.rectangle([0, 710, W, H], fill=(208, 204, 194))
    # Yellow school bus on road
    d.rounded_rectangle([840, 360, 1490, 595], radius=26, fill=(250, 196, 24), outline=(74, 52, 16), width=7)
    d.rectangle([865, 405, 1465, 495], fill=(186, 232, 255), outline=(74, 52, 16), width=5)
    for wx in (960, 1345):
        d.ellipse([wx - 48, 548, wx + 48, 644], fill=(38, 42, 50), outline=(18, 20, 26), width=6)
        d.ellipse([wx - 22, 574, wx + 22, 620], fill=(210, 216, 224))
    # Bus stop shelter & kids waiting in background
    d.rectangle([120, 325, 590, 360], fill=(37, 99, 235), outline=(22, 46, 98), width=5)
    d.rectangle([140, 360, 160, 680], fill=(72, 85, 106))
    d.rectangle([550, 360, 570, 680], fill=(72, 85, 106))
    for i, kx in enumerate((230, 330, 480, 710)):
        _bg_kid(d, kx, 635, 1.0, [(239, 68, 68), (34, 197, 94), (168, 85, 247), (59, 130, 246)][i], (36, 26, 24))


def _paint_playground(img: Image.Image, rng: random.Random) -> None:
    d = ImageDraw.Draw(img, "RGBA")
    for y in range(470):
        t = y / 470
        d.line([(0, y), (W, y)], fill=(int(72 + 122 * t), int(176 + 62 * t), 252))
    d.ellipse([1260, 65, 1390, 195], fill=(255, 238, 128))
    d.rectangle([0, 460, W, H], fill=(102, 194, 92))
    d.ellipse([-140, 720, W + 140, 990], fill=(232, 202, 146))
    # Swing set (left) & slide (right)
    d.line([(160, 540), (240, 310), (320, 540)], fill=(196, 62, 54), width=10)
    d.line([(240, 310), (520, 310)], fill=(196, 62, 54), width=10)
    d.line([(440, 540), (520, 310), (600, 540)], fill=(196, 62, 54), width=10)
    for sx in (310, 430):
        d.line([(sx, 310), (sx, 470)], fill=(88, 92, 100), width=4)
        d.rectangle([sx - 26, 468, sx + 26, 482], fill=(250, 204, 21))
    d.polygon([(1120, 355), (1205, 355), (1380, 555), (1305, 555)], fill=(239, 68, 68), outline=(120, 28, 28), width=5)
    d.rectangle([1125, 355, 1195, 555], fill=(59, 130, 246), outline=(28, 62, 120), width=5)
    # Several kids playing in the playground background
    colors = [(236, 72, 153), (245, 158, 11), (59, 130, 246), (139, 92, 246), (239, 68, 68)]
    for i, (kx, ky) in enumerate([(310, 480), (680, 555), (810, 565), (960, 545), (1345, 555)]):
        _bg_kid(d, kx, ky, 0.95, colors[i], (40, 28, 24))
    d.ellipse([735, 578, 765, 608], fill=(255, 255, 255), outline=(30, 30, 30), width=3)


def _paint_living_room(img: Image.Image) -> None:
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, 0, W, 660], fill=(252, 198, 152))
    d.rectangle([0, 660, W, H], fill=(182, 126, 82))
    # Window & warm floor lamp
    d.rectangle([520, 60, 1080, 360], fill=(166, 224, 255), outline=(255, 246, 232), width=14)
    d.ellipse([610, 190, 960, 350], fill=(96, 182, 92))
    d.polygon([(70, 270), (200, 270), (235, 420), (35, 420)], fill=(219, 68, 92), outline=(112, 28, 46), width=5)
    # Cozy blue living-room sofa behind characters
    d.rounded_rectangle([240, 430, 1360, 780], radius=42, fill=(37, 99, 235), outline=(22, 54, 136), width=8)
    d.rounded_rectangle([290, 585, 1310, 770], radius=28, fill=(59, 130, 246), outline=(22, 54, 136), width=6)


def paint_local_cartoon_scenery(prompt_text: str, image_path: Path) -> None:
    seed = int(hashlib.md5(prompt_text.encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed)
    low = prompt_text.lower()
    img = Image.new("RGB", (W, H), (120, 190, 245))

    if any(k in low for k in ("class", "school", "chalkboard", "homework", "teacher", "desk")):
        _paint_classroom(img, rng)
    elif any(k in low for k in ("bus", "stop", "street", "road", "station")):
        _paint_bus_stop(img, rng)
    elif any(k in low for k in ("play", "park", "swing", "slide", "cricket", "football", "ground")):
        _paint_playground(img, rng)
    elif any(k in low for k in ("living", "sofa", "couch", "home", "room", "kitchen", "dining", "indoor")):
        _paint_living_room(img)
    else:
        _paint_playground(img, rng)

    img = img.filter(ImageFilter.GaussianBlur(0.7))
    img.save(image_path, format="JPEG", quality=92)
