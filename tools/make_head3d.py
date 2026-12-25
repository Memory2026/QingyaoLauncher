"""用用户皮肤渲染一个 3D 头（正面 + 侧面 + 顶面，含帽子层），透明底

输入 skin.png（128x128，64 网格）
输出 logo_head3d.png / logo_head3d.ico
"""
import math
import numpy as np
from PIL import Image

BASE = 512
SS = 3
C = BASE * SS
SKIN = Image.open("skin.png").convert("RGBA")
S = SKIN.size[0] // 64

YAW = math.radians(26)
PITCH = math.radians(16)


def tex(x, y, w=8, h=8):
    a = np.array(SKIN.crop((x * S, y * S, (x + w) * S, (y + h) * S)), dtype=np.uint8)
    # 放大到 8 倍，减少仿射采样锯齿
    return np.repeat(np.repeat(a, 8, axis=0), 8, axis=1)


def rot(p):
    x, y, z = p
    x1 = x * math.cos(YAW) + z * math.sin(YAW)
    z1 = -x * math.sin(YAW) + z * math.cos(YAW)
    y2 = y * math.cos(PITCH) - z1 * math.sin(PITCH)
    z2 = y * math.sin(PITCH) + z1 * math.cos(PITCH)
    return x1, y2, z2


def project(p, scale):
    x, y, z = rot(p)
    return (C / 2 + x * scale, C / 2 - y * scale), z


def sample_face(canvas, texture, origin3, du3, dv3, scale):
    """把二维贴图仿射贴到投影后的四边形上"""
    p0, _ = project(origin3, scale)
    p1, _ = project(tuple(o + d for o, d in zip(origin3, du3)), scale)
    p2, _ = project(tuple(o + d for o, d in zip(origin3, dv3)), scale)

    U = (p1[0] - p0[0], p1[1] - p0[1])
    V = (p2[0] - p0[0], p2[1] - p0[1])

    corners = [p0, p1, p2, (p0[0] + U[0] + V[0], p0[1] + U[1] + V[1])]
    xs = [c[0] for c in corners]
    ys = [c[1] for c in corners]
    x0, x1 = max(0, int(min(xs)) - 2), min(C, int(max(xs)) + 2)
    y0, y1 = max(0, int(min(ys)) - 2), min(C, int(max(ys)) + 2)

    th, tw = texture.shape[:2]
    M = np.array([[U[0], V[0]], [U[1], V[1]]], dtype=float)
    if abs(np.linalg.det(M)) < 1e-9:
        return
    Minv = np.linalg.inv(M)

    for y in range(y0, y1):
        for x in range(x0, x1):
            d = np.array([x + 0.5 - p0[0], y + 0.5 - p0[1]])
            s, t = Minv @ d
            if 0 <= s < 1 and 0 <= t < 1:
                px = texture[min(th - 1, int(t * th)), min(tw - 1, int(s * tw))]
                a = px[3] / 255.0
                if a > 0:
                    canvas[y, x, :3] = (px[:3] * a + canvas[y, x, :3] * (1 - a))
                    canvas[y, x, 3] = max(canvas[y, x, 3], px[3])


def head_cube(canvas, scale, half, faces):
    """faces: dict 面名 -> (贴图, 原点, du, dv)"""
    # 面排序：按投影后的平均深度，远的先画
    ordered = []
    for name, (tex_arr, o, du, dv) in faces.items():
        pts = [o,
               tuple(a + b for a, b in zip(o, du)),
               tuple(a + b for a, b in zip(o, dv)),
               tuple(a + b + c for a, b, c in zip(o, du, dv))]
        depth = sum(rot(p)[2] for p in pts) / 4
        ordered.append((depth, name, tex_arr, o, du, dv))
    ordered.sort(key=lambda r: r[0])
    for _, name, tex_arr, o, du, dv in ordered:
        sample_face(canvas, tex_arr, o, du, dv, scale)


def build():
    canvas = np.zeros((C, C, 4), dtype=np.uint8)
    scale = C * 0.50

    # 基础头（0.5 单位半边长），帽子层略大 1.0625
    for layer, h, texmap in (
        ("base", 0.5, {"front": (8, 8), "left": (0, 8), "top": (8, 0)}),
        ("hat", 0.5 * 1.0625, {"front": (40, 8), "left": (32, 8), "top": (40, 0)}),
    ):
        hh = h
        faces = {}
        # 正面 z = +hh
        faces["front"] = (
            tex(*texmap["front"]),
            (-hh, hh, hh), (2 * hh, 0, 0), (0, -2 * hh, 0),
        )
        # 左面 x = -hh（从正面看得到的那一侧）
        faces["left"] = (
            tex(*texmap["left"]),
            (-hh, hh, -hh), (0, 0, 2 * hh), (0, -2 * hh, 0),
        )
        # 顶面 y = +hh
        faces["top"] = (
            tex(*texmap["top"]),
            (-hh, hh, -hh), (2 * hh, 0, 0), (0, 0, 2 * hh),
        )
        head_cube(canvas, scale, hh, faces)

    img = Image.fromarray(canvas, "RGBA")
    img = img.resize((BASE, BASE), Image.LANCZOS)
    img.save("logo_head3d.png")
    img.save("logo_head3d.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("saved")


if __name__ == "__main__":
    build()
