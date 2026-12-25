# -*- coding: utf-8 -*-
"""UI19.33 r7.8 官方皮肤头像 + 真实皮肤 golden 比对。

验收基准（用户已肉眼确认“刚刚是对的”）：
``tests/data/skins/grovebamboo_head_golden_320.png``
—— 由真实 128×128 高清皮肤（GroveBamboo / LittleSkin）经
「k = w//64 动态换算 → (16,16,32,32) 基础层 + (80,16,96,32) 帽子层 →
8×8 alpha 合成 → NEAREST 整数倍放大」得到。

本测试断言：
1. 同样输入经 ``pixel_avatar.compose_head`` 输出与 golden **逐像素一致**；
2. 写死 64×64 坐标 / LANCZOS 平滑的旧做法会被判 FAIL（负向对照）；
3. 官方 9 角色皮肤齐备、可裁剪、输出非空；
4. 账户名 → 性别倾向 → 角色池 → 稳定随机（同账户恒定）；
5. 分配全过程不触网。
"""
from __future__ import annotations

import hashlib
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

from PIL import Image  # noqa: E402

from launcher import official_skins  # noqa: E402
from launcher import pixel_avatar as pa  # noqa: E402

PASS = 0
FAIL = 0


def check(cond, label):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS - {label}")
    else:
        FAIL += 1
        print(f"FAIL - {label}")


def sha(img) -> str:
    return hashlib.sha256(img.tobytes()).hexdigest()


print("== 0. golden 素材就位 ==")
skin_path = os.path.join(ROOT_DIR, "tests", "data", "skins", "grovebamboo_skin_128.png")
gold_path = os.path.join(ROOT_DIR, "tests", "data", "skins",
                         "grovebamboo_head_golden_320.png")
check(os.path.isfile(skin_path), "真实皮肤 128×128 测试素材存在")
check(os.path.isfile(gold_path), "golden 头像（用户确认正确的那张）存在")
skin = Image.open(skin_path).convert("RGBA")
gold = Image.open(gold_path).convert("RGBA")
check(skin.size == (128, 128), f"用户皮肤是高清 128×128（实测 {skin.size}，不是 64×64）")
check(gold.size == (320, 320) and gold.size[0] % pa.BASE_FACE_PX == 0,
      f"golden 尺寸 320×320，是 8 的整数倍（{gold.size[0] // 8} 倍）")

print("== 1. 高清坐标换算 k = w // 64 ==")
fmt = pa.skin_format(skin.size)
check(fmt["k"] == 2 and fmt["hd"] is True, f"128×128 → k=2、hd=True（实测 {fmt['k']}）")
info = pa.skin_pixels(skin)
check(info["face_box"] == (16, 16, 32, 32),
      f"★ 基础层裁剪坐标 = (16,16,32,32)（实测 {info['face_box']}）")
check(info["hat_box"] == (80, 16, 96, 32),
      f"★ 帽子层裁剪坐标 = (80,16,96,32)（实测 {info['hat_box']}）")
check(info["overlay"] is True, "该皮肤帽子层有内容 → overlay=True（银灰发在这层）")

print("== 2. golden 像素级比对（唯一验收基准）==")
mine, meta = pa.compose_head(skin, gold.size[0], with_meta=True)
check(mine.size == gold.size, f"输出尺寸与 golden 一致：{mine.size}")
check(meta["resample"] == "NEAREST", "缩放方式为 NEAREST")
check(meta["factor"] == 40, f"8×8 → 320 为 40 倍整数放大（实测 {meta['factor']}）")
same = mine.tobytes() == gold.tobytes()
check(same, f"★★ 与 golden 逐像素一致（sha256 {sha(mine)[:16]} vs {sha(gold)[:16]}）")

alpha = mine.getchannel("A")
ext = alpha.getextrema()
opaque = sum(1 for a in alpha.getdata() if a > 0)
check(ext[1] == 255, f"输出头部不透明（alpha 最大值 {ext[1]}，非全透明）")
check(opaque == mine.size[0] * mine.size[1], "头部整块不透明（无空洞）")
colors = set(mine.convert("RGB").getdata())
check(len(colors) >= 6, f"头像有足够像素细节（{len(colors)} 种颜色，不是单色块）")

print("== 3. 负向对照：旧做法必须被判错 ==")
# 3a. 写死 64×64 坐标（不乘 k）→ 裁到左上角一块，与 golden 不同
bad_crop = skin.crop((8, 8, 16, 16)).resize((320, 320), Image.NEAREST)
check(bad_crop.tobytes() != gold.tobytes(),
      "★ 写死 (8,8) 不乘 k 的旧坐标 → 结果与 golden 不同（证明必须动态换算）")
# 3b. LANCZOS 平滑 → 与 golden 不同，且颜色数明显增多（插值混色）
face = pa.compose_head(skin, 320)
smooth = face.resize((320, 320), Image.LANCZOS) if face.size != (320, 320) else \
    skin.crop((16, 16, 32, 32)).resize((8, 8), Image.NEAREST).resize((320, 320), Image.LANCZOS)
check(smooth.tobytes() != gold.tobytes(),
      "★ LANCZOS 平滑结果与 golden 不同（旧实现的糊脸就是这么来的）")
check(len(set(smooth.convert("RGB").getdata())) > len(colors),
      f"平滑结果颜色数（{len(set(smooth.convert('RGB').getdata()))}）明显多于最近邻（{len(colors)}）→ 插值混色证据")

print("== 4. 官方 9 角色素材 ==")
chars = official_skins.CHARACTERS
check(len(chars) == 9, "官方角色共 9 个（steve/alex/ari/efe/kai/makena/noor/sunny/zuri）")
avail = official_skins.available_characters()
check(len(avail) == 9, f"★ 9 张官方皮肤贴图都在包内（实测 {len(avail)}）")
for ch in chars:
    p = official_skins.texture_path(ch)
    ok = os.path.isfile(p) and Image.open(p).size == (64, 64)
    check(ok, f"{ch} 官方贴图存在且为 64×64")
    hp = official_skins.head_path(ch)
    check(os.path.isfile(hp), f"{ch} 预生成头部 PNG 存在")
heads_ok = True
for ch in chars:
    img = Image.open(official_skins.texture_path(ch)).convert("RGBA")
    head = pa.compose_head(img, 72)
    if head.size != (72, 72) or head.getchannel("A").getextrema()[1] != 255:
        heads_ok = False
check(heads_ok, "★ 9 个官方角色都能裁出 72×72 不透明头部")
# ---------- 0. 9 角色 × 2 体型 = 18 张皮肤资源完整 ----------
_skin = official_skins.skin_dir()
_missing = []
_pairs = 0
for _c in official_skins.CHARACTERS:
    for _b in ("wide", "slim"):
        _p = os.path.join(_skin, f"{_c}_{_b}.png")
        if not os.path.isfile(_p):
            _missing.append(os.path.basename(_p))
            continue
        _pairs += 1
        with Image.open(_p) as _im:
            check(_im.size == (64, 64), f"{_c}_{_b}.png 是 64×64 官方规格")
check(not _missing, f"9 角色 × 2 体型 = 18 张皮肤资源完整（缺失：{_missing}）")
check(_pairs == 18, f"18 张资源逐一存在：{_pairs}/18")
check(len(official_skins.available_characters()) == 9, "9 个角色全部可用")
# slim 版按官方 UV 规则由 wide 换算手臂，头部/帽子层必须逐像素一致
for _c in official_skins.CHARACTERS:
    with Image.open(os.path.join(_skin, f"{_c}_wide.png")) as _w:
        _a_face = _w.convert("RGBA").crop((8, 8, 16, 16)).tobytes()
        _a_hat = _w.convert("RGBA").crop((40, 8, 48, 16)).tobytes()
    with Image.open(os.path.join(_skin, f"{_c}_slim.png")) as _sl:
        _b_face = _sl.convert("RGBA").crop((8, 8, 16, 16)).tobytes()
        _b_hat = _sl.convert("RGBA").crop((40, 8, 48, 16)).tobytes()
    check(_a_face == _b_face, f"{_c}：slim 与 wide 头部正面逐像素一致")
    check(_a_hat == _b_hat, f"{_c}：slim 与 wide 帽子层逐像素一致")

slim_body = official_skins.character_body("alex")
wide_body = official_skins.character_body("steve")
check(slim_body == "slim" and wide_body == "wide",
      "女性池默认 slim、男性池默认 wide（体型标记）")

print("== 5. 稳定哈希分配（同一 seed 恒定，覆盖 9 个角色）==")
a1 = official_skins.pick_default_skin("134e9fdf9765463f976296ca9ed0716d", "slim")
a2 = official_skins.pick_default_skin("134e9fdf9765463f976296ca9ed0716d", "slim")
check(a1 == a2, f"★ 同一 seed 两次调用完全一致（{a1['character']}）")
check(a1["character"] in official_skins.CHARACTERS, "落在官方 9 角色内")
check(a1["body"] == "slim" and official_skins.pick_default_skin("x", "classic")["body"] == "wide",
      "model=slim → slim 版、classic → wide 版")
check(official_skins.pick_default_skin("x", "")["body"] == "wide", "model 未知 → wide 版")
spread = {official_skins.pick_default_skin(f"seed-{i}")["character"] for i in range(200)}
check(len(spread) == 9, f"★ 不同 seed 覆盖全部 9 个角色（实测 {len(spread)} 个）")
check(official_skins.seed_value("ABC") == official_skins.seed_value("abc"),
      "seed 归一化大小写（abc/ABC 等价）")
check(official_skins.seed_value("") == official_skins.seed_value("player"),
      "空 seed 退化为 player（不会崩）")

print("== 6. 跨进程一致（禁止内置 hash() 的随机盐）==")
import subprocess
code = ("import sys; sys.path.insert(0, %r);"
        "from launcher import official_skins as o;"
        "print(o.pick_default_skin('134e9fdf9765463f976296ca9ed0716d','slim')['character'],"
        "o.seed_value('134e9fdf9765463f976296ca9ed0716d'))" % ROOT_DIR)
outs = set()
for _ in range(2):
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          timeout=60)
    outs.add(proc.stdout.strip())
check(len(outs) == 1, f"★ 两个独立进程输出一致：{outs}")
first = outs.pop()
check(first.split()[0] == a1["character"],
      f"★ 子进程结果与本进程一致（{first.split()[0]} = {a1['character']}）")

print("== 7. 不联网 + gui 接线 ==")
with open(os.path.join(ROOT_DIR, "launcher", "official_skins.py"), encoding="utf-8") as f:
    osrc = f.read()
check("requests" not in osrc and "urllib" not in osrc and "http://" not in osrc
      and "https://" not in osrc,
      "★ official_skins 不做任何网络请求（只读包内文件）")
code_only = "\n".join(line.split("#")[0] for line in osrc.splitlines())
check("hashlib.sha256(" in code_only, "★ 种子用 hashlib.sha256（不是内置 hash()）")
check("hash(seed" not in code_only and "hash(key" not in code_only and
      "hash(name" not in code_only and "hash(uuid" not in code_only,
      "★ 代码里没有用内置 hash() 做种子（无进程随机盐）")
check("def pick_default_skin" in osrc, "对外只有一个分配函数 pick_default_skin")
check("FEMALE_TOKENS" not in osrc and "MALE_TOKENS" not in osrc,
      "★ 性别关键词表已删除（不再按名字判性别）")

with open(os.path.join(ROOT_DIR, "launcher", "gui.py"), encoding="utf-8") as f:
    gui = f.read()
check("official_skins.pick_default_skin(" in gui, "gui 用 pick_character 选默认头像")
check("official_skins.texture_path(character, body)" in gui,
      "gui 的默认头像读官方 64×64 贴图（不是手绘近似脸）")
check("pixel_avatar.compose_head(img, size)" in gui,
      "gui 默认头像走 compose_head（动态 k 换算 + NEAREST）")
check("def on_default_head_choice" in gui and
      "default_skin_character" in gui,
      "账户设置可手动指定 9 个官方头像之一（写入 auth.default_skin_character）")
check("LANCZOS" not in gui.split("def _default_head_photo")[1].split("def ")[0],
      "默认头像渲染路径不含 LANCZOS")

print()
print(f"UI19.33 r7.8 官方皮肤/golden 头像测试：PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
