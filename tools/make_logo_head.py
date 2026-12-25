"""把用户自己的皮肤头做成 Qingyao 的 logo

输入：skin.png（128x128，LittleSkin 2 倍分辨率现代皮肤）
输出：
  logo_head.png        平铺头贴图方块（居中，和原方块同一位置/大小）
  logo_head_cube.png   等距方块：正面=脸、顶面=头顶、左右=头侧
  logo_head.ico        多尺寸图标
"""
import math
import numpy as np
from PIL import Image

SCALE = 3            # 超采样
BASE = 512
C = BASE * SCALE
CX = CY = C // 2

skin = Image.open("skin.png").convert("RGBA")
S = skin.size[0] // 64      # 皮肤坐标是 64 网格；128px 图 -> 每格 2px


def face(x, y, w=8, h=8):
    """取皮肤上的一块（皮肤像素坐标），转成 numpy"""
    box = (x * S, y * S, (x + w) * S, (y + h) * S)
    arr = np.array(skin.crop(box), dtype=np.uint8)
    return arr


def flat_head(size_px):
    """直接取脸部 8x8 贴图，最近邻放大，保持像素感"""
    f = skin.crop((8 * S, 8 * S, 16 * S, 16 * S))
    return f.resize((size_px, size_px), Image.NEAREST)


def draw_parallelogram(canvas, tex, origin, uvec, vvec):
    """把方形贴图仿射贴到平行四边形上（精确像素映射）"""
    p0 = np.array(origin, dtype=float)
    U = np.array(uvec, dtype=float)
    V = np.array(vvec, dtype=float)

    # 目标平行四边形的包围盒
    corners = [p0, p0 + U, p0 + V, p0 + U + V]
    xs = [c[0] for c in corners]
    ys = [c[1] for c in corners]
    x0, x1 = int(math.floor(min(xs))), int(math.ceil(max(xs)))
    y0, y1 = int(math.floor(min(ys))), int(math.ceil(max(ys)))

    th, tw = tex.shape[:2]
    M = np.array([[U[0], V[0]], [U[1], V[1]]], dtype=float)
    Minv = np.linalg.inv(M)

    out = canvas
    for y in range(max(0, y0), min(out.shape[0], y1)):
        for x in range(max(0, x0), min(out.shape[1], x1)):
            d = np.array([x + 0.5 - p0[0], y + 0.5 - p0[1]], dtype=float)
            st = Minv @ d
            s, t = st
            if 0 <= s < 1 and 0 <= t < 1:
                sy = min(th - 1, int(t * th))
                sx = min(tw - 1, int(s * tw))
                px = tex[sy, sx]
                if px[3] > 0:
                    a = px[3] / 255.0
                    out[y, x, :3] = (px[:3] * a + out[y, x, :3] * (1 - a)).astype(np.uint8)
                    out[y, x, 3] = max(out[y, x, 3], px[3])


def make_cube():
    side = C * 0.34
    w = side * math.sqrt(3) / 2
    h = side
    T = (CX, CY - h)
    UR = (CX + w, CY - h / 2)
    LR = (CX + w, CY + h / 2)
    B = (CX, CY + h)
    LL = (CX - w, CY + h / 2)
    UL = (CX - w, CY - h / 2)
    CTR = (CX, CY)

    canvas = np.zeros((C, C, 4), dtype=np.uint8)

    # 先把每张 8x8 面放大到 128x128，减少仿射采样时的锯齿
    big = lambda a: np.repeat(np.repeat(a, 16, axis=0), 16, axis=1)

    top_tex = big(face(8, 0))     # 头顶
    left_tex = big(face(8, 8))    # 正面（脸）——等距视角下位于左前面
    right_tex = big(face(0, 8))   # 右侧面（角色右脸侧面）

    # 若是旧版 64x32 皮肤，右侧是空白，用脸的半边兜底
    if right_tex[:, :, 3].max() == 0:
        fb = face(8, 8)
        right_tex = big(np.hstack([fb[:, :4], fb[:, :4]]))
    if left_tex[:, :, 3].max() == 0:
        fb = face(8, 8)
        left_tex = big(np.hstack([fb[:, 4:], fb[:, 4:]]))
    if top_tex[:, :, 3].max() == 0:
        fb = face(8, 8)
        top_tex = big(fb)

    # 顶面：T -> UL -> CTR -> UR（origin=T, u=UL-T, v=UR-T）
    draw_parallelogram(canvas, top_tex, T, (UL[0] - T[0], UL[1] - T[1]), (UR[0] - T[0], UR[1] - T[1]))
    # 左面：UL -> LL -> B -> CTR
    draw_parallelogram(canvas, left_tex, UL, (LL[0] - UL[0], LL[1] - UL[1]), (CTR[0] - UL[0], CTR[1] - UL[1]))
    # 右面：CTR -> B -> LR -> UR
    draw_parallelogram(canvas, right_tex, CTR, (B[0] - CTR[0], B[1] - CTR[1]), (UR[0] - CTR[0], UR[1] - CTR[1]))

    img = Image.fromarray(canvas, "RGBA")
    return img


def make_flat():
    canvas = Image.new("RGBA", (C, C), (0, 0, 0, 0))
    size = int(C * 0.52)
    head = flat_head(size)
    canvas.paste(head, ((C - size) // 2, (C - size) // 2), head)
    return canvas


if __name__ == "__main__":
    flat = make_flat().resize((BASE, BASE), Image.LANCZOS)
    flat.save("logo_head.png")

    cube = make_cube().resize((BASE, BASE), Image.LANCZOS)
    cube.save("logo_head_cube.png")

    cube.save(
        "logo_head.ico",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print("done")
