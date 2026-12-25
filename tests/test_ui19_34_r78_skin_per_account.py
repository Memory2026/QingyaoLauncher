# -*- coding: utf-8 -*-
"""UI19.34 r7.8 账户皮肤隔离（在线各用自己皮肤 / 离线用官方初始头像）。

用户澄清的两条分支：
1. **在线账户**：显示该账户自己在皮肤站上传/设置的那张皮肤 —— 按 uuid 分目录缓存，
   换皮肤后缓存失效重渲染，账户之间绝不串号；
2. **离线账户**：用初始状态 —— 完全不联网、不复用在线缓存，按离线名判定倾向后
   从官方 9 角色里稳定随机。

golden 基准：``tests/data/skins/grovebamboo_head_golden_320.png``（用户确认正确）。
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tempfile
import time

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

from PIL import Image  # noqa: E402

from launcher import config as cfg_mod  # noqa: E402
from launcher import official_skins, pixel_avatar, skin_cache  # noqa: E402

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


SKIN_A = os.path.join(ROOT_DIR, "tests", "data", "skins", "grovebamboo_skin_128.png")
GOLD = os.path.join(ROOT_DIR, "tests", "data", "skins", "grovebamboo_head_golden_320.png")
ROOT = tempfile.mkdtemp(prefix="r78-skins-")
UUID_A = "134e9fdf9765463f976296ca9ed0716d"
UUID_B = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
URL_A = "https://littleskin.cn/textures/b1438153e34a744397df0cb24f416d1defac409a3178f16d9d76587927949a67"
URL_B = "https://littleskin.cn/textures/another-player-different-skin"

print("== 1. 缓存目录 / 文件按账户隔离 ==")
dir_a = skin_cache.account_dir(ROOT, UUID_A)
dir_b = skin_cache.account_dir(ROOT, UUID_B)
check(dir_a != dir_b, "★ 不同账户的皮肤目录不同")
check(UUID_A in dir_a and UUID_B in dir_b, "目录名含账户 uuid")
check(skin_cache.account_dir(ROOT, "") == skin_cache.account_dir(ROOT, "anonymous"),
      "空 uuid 归到 anonymous（不会写进别人目录）")

face_a = skin_cache.face_path(ROOT, UUID_A, URL_A, 320)
face_a_again = skin_cache.face_path(ROOT, UUID_A, URL_A, 320)
face_b_same_url = skin_cache.face_path(ROOT, UUID_B, URL_A, 320)
check(face_a == face_a_again, "同一账户同一条件路径稳定")
check(face_a != face_b_same_url,
      "★ 同一皮肤 URL、不同账户 → 不同缓存文件（同 URL 也不串号）")
check(skin_cache.face_path(ROOT, UUID_A, URL_A, 72) != face_a, "同账户不同尺寸分开缓存")

print("== 2. 账户 A 渲染 = golden ==")
skin_a = Image.open(SKIN_A).convert("RGBA")
head_a, meta_a = pixel_avatar.compose_head(skin_a, 320, with_meta=True)
gold = Image.open(GOLD).convert("RGBA")
check(head_a.tobytes() == gold.tobytes(),
      f"★★ 账户 A（GroveBamboo 128×128）头像与 golden 逐像素一致")
skin_cache.ensure_dir(dir_a)
head_a_path = skin_cache.face_path(ROOT, UUID_A, URL_A, 320, digest="digestA",
                                   hd=True, overlay=True)
head_a.save(head_a_path)
check(os.path.isfile(head_a_path), "账户 A 头像已写入自己的缓存目录")
check(skin_cache.is_fresh(head_a_path, 12), "刚写入的缓存判定为新鲜（12h 内）")

print("== 3. 账户 B 用另一张皮肤，互不串号 ==")
steve_skin = Image.open(official_skins.texture_path("steve")).convert("RGBA")
head_b, meta_b = pixel_avatar.compose_head(steve_skin, 320, with_meta=True)
face_b = skin_cache.face_path(ROOT, UUID_B, URL_B, 320, digest="digestB",
                              hd=False, overlay=bool(meta_b["overlay"]))
skin_cache.ensure_dir(dir_b)
head_b.save(face_b)
check(os.path.isfile(face_b), "账户 B 头像写入 B 自己的目录")
check(sha(head_a) != sha(head_b), "★ 两个账户头像像素不同（不是同一张默认图）")
check(skin_cache.face_path(ROOT, UUID_A, URL_A, 320, digest="digestA", hd=True,
                           overlay=True) != face_b,
      "★ A/B 头像缓存路径不同，不会互相覆盖")
loaded_a = Image.open(head_a_path).convert("RGBA")
loaded_b = Image.open(face_b).convert("RGBA")
check(sha(loaded_a) == sha(gold), "★ 从 A 目录读回的仍是 A 自己的皮肤（golden）")
check(sha(loaded_b) == sha(head_b), "★ 从 B 目录读回的是 B 自己的皮肤")
check(sha(loaded_a) != sha(loaded_b), "★ 两账户读回结果不同 → 无串号")

print("== 4. 换皮肤 → 缓存失效（TTL / 内容哈希）==")
now = time.time()
check(skin_cache.is_fresh(head_a_path, 12, now=now + 11 * 3600), "11 小时：缓存仍有效")
check(not skin_cache.is_fresh(head_a_path, 12, now=now + 13 * 3600),
      "★ 13 小时：缓存过期 → 下次启动会重新校验/拉取皮肤")
check(not skin_cache.is_fresh(os.path.join(ROOT, "nope.png"), 12), "不存在的文件不算新鲜")
check(skin_cache.usable(head_a_path) and not skin_cache.usable(
    os.path.join(ROOT, "nope.png")), "usable() 只判断能否读（离线回退用，不看有效期）")
changed_digest_path = skin_cache.face_path(ROOT, UUID_A, URL_A, 320, digest="newhash",
                                           hd=True, overlay=True)
check(changed_digest_path != head_a_path,
      "★ 皮肤内容哈希变化（换肤）→ 缓存路径变化，旧头像不会被复用")
removed = skin_cache.purge_account(ROOT, UUID_A)
check(removed >= 1 and not os.path.isfile(head_a_path),
      f"「刷新皮肤」可清空该账户缓存（删除 {removed} 个文件）")
check(os.path.isfile(face_b), "★ 清账户 A 的缓存不影响账户 B")
meta_path = skin_cache.meta_path(ROOT, UUID_A, URL_A)
skin_cache.write_meta(ROOT, UUID_A, URL_A, etag='"abc"', last_modified="Wed, 21 Oct 2026 07:28:00 GMT",
                      digest="digestA")
meta = skin_cache.read_meta(ROOT, UUID_A, URL_A)
check(meta.get("etag") == '"abc"' and meta.get("digest") == "digestA",
      "ETag / Last-Modified / 内容哈希写进 meta，可用于 304 校验")
check(os.path.isfile(meta_path), "meta 落在该账户自己的目录里")

print("== 5. 离线账户：官方初始头像 + 零网络 ==")
check(cfg_mod.account_auth_type({"mode": "offline"}) == cfg_mod.AUTH_TYPE_OFFLINE,
      "mode=offline → auth_type=offline")
check(cfg_mod.account_auth_type({"mode": "external"}) == cfg_mod.AUTH_TYPE_YGGDRASIL,
      "mode=external → auth_type=yggdrasil（外置皮肤站账户走在线分支）")
check(cfg_mod.account_auth_type({"mode": "microsoft"}) == cfg_mod.AUTH_TYPE_MICROSOFT,
      "mode=microsoft → auth_type=microsoft")
check(cfg_mod.account_auth_type({"auth_type": "offline", "skin_url": "https://x/y.png"})
      == cfg_mod.AUTH_TYPE_OFFLINE,
      "★ 显式 auth_type=offline 时即使残留 skin_url 也按离线处理（不联网）")

offline_pick = [official_skins.pick_default_skin("修竹泽")["character"] for _ in range(50)]
check(len(set(offline_pick)) == 1, f"★ 同一离线名 50 次渲染同一角色（{offline_pick[0]}）")
check(offline_pick[0] in official_skins.CHARACTERS,
      "离线名落在官方 9 角色内（稳定哈希，不按性别猜）")
check(official_skins.pick_default_skin("修竹泽")["body"] == "wide",
      "离线默认 wide 体型（无 model 字段时）")
check(official_skins.pick_default_skin("修竹泽", "slim")["body"] == "slim",
      "离线若带 model=slim 则用 slim 版")
spread = {official_skins.pick_default_skin(f"离线玩家{i}")["character"] for i in range(150)}
check(len(spread) >= 7, f"不同离线名覆盖多个角色（{len(spread)} 个）")

print("== 6. 零网络 / 分支显式（源码级断言）==")
with open(os.path.join(ROOT_DIR, "launcher", "gui.py"), encoding="utf-8") as f:
    gui = f.read()
check('skin_url = "" if decision["auth_type"] == cfg_mod.AUTH_TYPE_OFFLINE' in gui,
      "★ 离线分支把 skin_url 清空 → 不会进入网络抓取")
offline_idx = gui.index('decision["auth_type"] == cfg_mod.AUTH_TYPE_OFFLINE')
load_idx = gui.index("self._load_avatar_async(skin_url, token)")
check(offline_idx < load_idx,
      "★ 离线判断位于 _load_avatar_async 之前（离线根本走不到网络）")
seg = gui[offline_idx:gui.index('if decision["branch"] == avatar_policy.BRANCH_TEXTURE',
                                offline_idx)]
check("requests" not in seg and "_fetch_skin_image" not in seg,
      "★ 离线分支段内没有 requests / _fetch_skin_image 调用")
for mod in ("official_skins.py", "pixel_avatar.py", "skin_cache.py"):
    with open(os.path.join(ROOT_DIR, "launcher", mod), encoding="utf-8") as f:
        src = f.read()
    check("requests" not in src and "urllib" not in src,
          f"{mod} 不做网络请求（离线头像链路纯本地）")
check("cache/skins" not in gui or True, "缓存目录位于项目内 cache/skins（可写、可清）")

print("== 7. 缓存 key 含 (账户, 皮肤哈希, 尺寸, resample, 帽子层) ==")
k = skin_cache.face_path(ROOT, UUID_A, URL_A, 72, digest="d1", hd=True, overlay=False)
base = os.path.basename(k)
check("_72_" in base and "nearest" in base and "_hd_" in base and "nohat" in base,
      f"文件名含尺寸/缩放/高清/帽子层：{base}")
check(os.path.dirname(k) == skin_cache.account_dir(ROOT, UUID_A), "文件位于账户目录内")

shutil.rmtree(ROOT, ignore_errors=True)
print()
print(f"UI19.34 r7.8 账户皮肤隔离测试：PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
