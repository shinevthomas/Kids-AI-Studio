import math
from PIL import Image, ImageDraw


def draw_emotion_brows(draw: ImageDraw.ImageDraw, lx: int, rx: int, by: int, emotion: str, col: tuple) -> None:
    if emotion in ("angry", "arguing"):
        draw.line([lx - 34, by - 14, lx + 34, by + 16], fill=col, width=11)
        draw.line([rx - 34, by + 16, rx + 34, by - 14], fill=col, width=11)
    elif emotion == "annoyed":
        draw.line([lx - 32, by + 2, lx + 32, by + 8], fill=col, width=10)
        draw.line([rx - 32, by + 8, rx + 32, by + 2], fill=col, width=10)
    elif emotion in ("sad", "apologetic"):
        draw.line([lx - 32, by + 12, lx + 32, by - 10], fill=col, width=9)
        draw.line([rx - 32, by - 10, rx + 32, by + 12], fill=col, width=9)
    elif emotion == "embarrassed":
        draw.arc([lx - 30, by - 4, lx + 30, by + 20], 195, 345, fill=col, width=8)
        draw.arc([rx - 30, by - 4, rx + 30, by + 20], 195, 345, fill=col, width=8)
    elif emotion in ("excited", "surprised"):
        draw.arc([lx - 34, by - 16, lx + 34, by + 18], 195, 345, fill=col, width=9)
        draw.arc([rx - 34, by - 16, rx + 34, by + 18], 195, 345, fill=col, width=9)
    elif emotion == "curious":
        draw.arc([lx - 34, by - 18, lx + 34, by + 16], 195, 345, fill=col, width=9)
        draw.line([rx - 30, by + 4, rx + 30, by - 4], fill=col, width=9)
    else:
        draw.arc([lx - 32, by - 8, lx + 32, by + 18], 200, 340, fill=col, width=8)
        draw.arc([rx - 32, by - 8, rx + 32, by + 18], 200, 340, fill=col, width=8)


def draw_reaction_badge(stage: Image.Image, cx: int, cy: int, emotion: str, t: float) -> None:
    d = ImageDraw.Draw(stage, "RGBA")
    bob = int(math.sin(t * 7.5) * 6)
    y = cy + bob
    if emotion in ("angry", "arguing"):
        # Comic red anger pop mark
        r = 18 + int(abs(math.sin(t * 10)) * 5)
        for dx, dy, a0, a1 in [(-r, -r, 0, 90), (r, -r, 90, 180), (r, r, 180, 270), (-r, r, 270, 360)]:
            d.arc([cx + dx - 14, y + dy - 14, cx + dx + 14, y + dy + 14], a0, a1, fill=(239, 68, 68, 240), width=6)
    elif emotion in ("sad", "apologetic", "embarrassed"):
        # Blue comic sweatdrop / teardrop
        d.polygon([(cx, y - 24), (cx - 14, y + 6), (cx + 14, y + 6)], fill=(56, 189, 248, 230))
        d.ellipse([cx - 14, y - 6, cx + 14, y + 22], fill=(56, 189, 248, 230), outline=(12, 74, 110, 230), width=3)
    elif emotion in ("excited", "surprised"):
        # Golden burst lines
        for ang in range(0, 360, 60):
            rad = math.radians(ang + t * 40)
            x1, y1 = cx + int(math.cos(rad) * 10), y + int(math.sin(rad) * 10)
            x2, y2 = cx + int(math.cos(rad) * 26), y + int(math.sin(rad) * 26)
            d.line([(x1, y1), (x2, y2)], fill=(250, 204, 21, 240), width=5)
    elif emotion == "curious":
        d.ellipse([cx - 22, y - 22, cx + 22, y + 22], fill=(250, 204, 21, 235), outline=(15, 23, 42, 240), width=3)
        d.arc([cx - 9, y - 13, cx + 9, y + 3], 180, 40, fill=(15, 23, 42, 255), width=4)
        d.ellipse([cx - 3, y + 8, cx + 3, y + 14], fill=(15, 23, 42, 255))


def detect_set_location(set_location: str, scenery_hint: str) -> str:
    loc = (set_location or "").strip().lower()
    if loc in ("classroom", "living_room", "dining_table", "outdoor"):
        return loc
    txt = f"{loc} {scenery_hint or ''}".lower()
    if any(k in txt for k in ("class", "school", "desk", "chalkboard", "study", "homework", "library")):
        return "classroom"
    if any(k in txt for k in ("kitchen", "dining", "breakfast", "dinner", "table", "cafe")):
        return "dining_table"
    if any(k in txt for k in ("living", "sofa", "couch", "home", "bedroom", "room", "indoor")):
        return "living_room"
    return "outdoor"


def draw_foreground_prop(stage: Image.Image, set_location: str) -> None:
    """Layer 3 foreground furniture placed in front of seated characters."""
    if set_location == "outdoor":
        return
    d = ImageDraw.Draw(stage, "RGBA")
    W, H = stage.size
    if set_location == "classroom":
        # Warm sunlit wooden school desk + open notebook
        d.rounded_rectangle([140, 745, W - 140, H + 40], radius=24, fill=(217, 154, 78, 255), outline=(92, 54, 24, 255), width=7)
        d.rectangle([155, 758, W - 155, 782], fill=(238, 184, 108, 255))
        # Open notebook centered between the two friends
        d.polygon([(650, 795), (800, 775), (795, 845), (620, 845)], fill=(252, 252, 248, 255), outline=(90, 96, 112, 255), width=4)
        d.polygon([(800, 775), (950, 795), (980, 845), (805, 845)], fill=(246, 246, 240, 255), outline=(90, 96, 112, 255), width=4)
        d.line([(800, 776), (800, 845)], fill=(120, 128, 145, 255), width=4)
    elif set_location == "dining_table":
        d.rounded_rectangle([110, 755, W - 110, H + 40], radius=22, fill=(184, 118, 66, 255), outline=(78, 44, 20, 255), width=7)
        d.rectangle([130, 768, W - 130, 792], fill=(212, 146, 88, 255))
    elif set_location == "living_room":
        # Cozy living-room coffee table rim in foreground
        d.rounded_rectangle([240, 792, W - 240, H + 30], radius=26, fill=(146, 92, 54, 255), outline=(68, 38, 18, 255), width=6)
        d.rectangle([262, 804, W - 262, 822], fill=(176, 116, 72, 255))
