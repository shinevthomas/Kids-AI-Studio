import math
from PIL import Image


def animate_arms(img: Image.Image, neck_y: int, hip_y: int, t: float, speaking: bool, emotion: str) -> Image.Image:
    """
    Smoothly animates left & right arms using a continuous 2D mesh warp.
    Head (y <= neck_y) and legs/feet (y >= hip_y) stay 100% locked—no jumping or mouth drift.
    """
    w, h = img.size
    ny = max(int(h * 0.28), min(int(h * 0.50), int(neck_y * (h / 520.0))))
    hy = max(ny + int(h * 0.22), min(int(h * 0.82), int(hip_y * (h / 520.0))))
    my = (ny + hy) // 2

    if speaking:
        if emotion in ("angry", "arguing", "excited", "surprised"):
            amp_y, amp_x, speed = 22.0, 9.0, 8.5
        elif emotion in ("sad", "apologetic"):
            amp_y, amp_x, speed = 7.0, 3.0, 3.5
        else:
            amp_y, amp_x, speed = 15.0, 6.0, 6.2
    else:
        # Gentle natural idle breathing/hand micro-motion when listening
        amp_y, amp_x, speed = 3.5, 1.5, 2.0

    scale = h / 520.0
    l_lift = (math.sin(t * speed) * 0.5 + 0.5) * amp_y * scale
    r_lift = (math.sin(t * speed + 1.8) * 0.5 + 0.5) * amp_y * scale
    l_sway = math.sin(t * speed * 0.7) * amp_x * scale
    r_sway = math.sin(t * speed * 0.7 + 1.8) * amp_x * scale

    xs = [0, int(w * 0.29), int(w * 0.42), int(w * 0.58), int(w * 0.71), w]
    ys = [0, ny, my, hy, h]

    # Source vertex grid (move arm-center vertices downward in src to lift arms upward in dst)
    vx = [[float(x) for x in xs] for _ in ys]
    vy = [[float(y) for _ in xs] for y in ys]

    vy[2][1] += l_lift
    vx[2][1] += l_sway
    vy[2][4] += r_lift
    vx[2][4] -= r_sway

    mesh = []
    for r in range(len(ys) - 1):
        for c in range(len(xs) - 1):
            dst_box = (xs[c], ys[r], xs[c + 1], ys[r + 1])
            src_quad = (
                vx[r][c], vy[r][c],            # NW
                vx[r + 1][c], vy[r + 1][c],    # SW
                vx[r + 1][c + 1], vy[r + 1][c + 1],  # SE
                vx[r][c + 1], vy[r][c + 1],    # NE
            )
            mesh.append((dst_box, src_quad))

    return img.transform((w, h), Image.Transform.MESH, mesh, resample=Image.Resampling.BILINEAR)