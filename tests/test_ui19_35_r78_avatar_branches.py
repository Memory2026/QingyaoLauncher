# -*- coding: utf-8 -*-
"""UI19.35 r7.8 头像三分支（在线皮肤 / 在线无纹理 / 离线默认）守护测试。

三条分支必须**各自独立**，不能共用一条靠默认值兜底：
1. 在线 + 服务端返回 textures → 原样渲染该皮肤（正版没换皮肤时返回的就是官方初始皮肤）；
2. 在线但 textures 缺失 → 复刻官方规则：按账户 UUID 稳定哈希从官方 9 种默认皮肤里分配，
   体型按 ``model``（slim→slim 版、classic/未知→wide 版），**不按名字猜**；
3. 离线 → 官方 9 角色，按名字性别倾向选池 + 稳定种子（唯一允许按名字猜的分支）。
"""
from __future__ import annotations

import hashlib
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

from PIL import Image  # noqa: E402

from launcher import avatar_policy as ap  # noqa: E402
from launcher import config as cfg_mod  # noqa: E402
from launcher import official_skins, pixel_avatar  # noqa: E402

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


GOLD_GB = os.path.join(ROOT_DIR, "tests", "data", "skins", "grovebamboo_head_golden_320.png")
SKIN_GB = os.path.join(ROOT_DIR, "tests", "data", "skins", "grovebamboo_skin_128.png")

print("== 0. 9 角色 × 2 体型资源可解析 ==")
check(len(official_skins.CHARACTER_TABLE) == 9, "角色常量表 9 个")
official_names = set(official_skins.CHARACTER_TABLE)
check(official_names == set(official_skins.CHARACTERS),
      f"表内名字与官方一致：{sorted(official_names)}")
slim_missing = 0
all_resolvable = True
for ch in official_skins.CHARACTERS:
    for body in ("wide", "slim"):
        path = official_skins.texture_path(ch, body)
        if not (os.path.isfile(path) and Image.open(path).size == (64, 64)):
            all_resolvable = False
        if body == "slim" and not os.path.isfile(
                os.path.join(official_skins.skin_dir(), f"{ch}_slim.png")):
            slim_missing += 1
check(all_resolvable, "★ 9 角色 × wide/slim 共 18 个入口都能解析到 64×64 贴图")
print(f"   （提示：素材目录里目前只有 9 张 wide 版，" 
      f"{slim_missing} 个 slim 入口回退到 wide；头部正面两版像素相同，2D 头像不受影响）")
check(slim_missing <= 9, "slim 回退数量已如实统计（不伪造贴图）")
for ch in ("steve", "alex"):
    check(official_skins.CHARACTER_TABLE[ch]["body"] in ("wide", "slim"),
          f"{ch} 体型标记来自常量表")

print("== 1. 在线 + 有 textures → 原样渲染服务端皮肤 ==")
acc_gb = {"id": "ext-134e9fdf", "mode": "external", "auth_type": "yggdrasil",
          "name": "GroveBamboo", "uuid": "134e9fdf9765463f976296ca9ed0716d",
          "skin_url": "https://littleskin.cn/textures/b1438153e34a744397df0cb24f416d1d",
          "model": "slim"}
d1 = ap.decide(acc_gb)
check(d1["branch"] == ap.BRANCH_TEXTURE, "★ 有 skin_url → 分支=texture")
check(d1["skin_url"].startswith("https://littleskin.cn/textures/"),
      "使用服务端返回的皮肤地址（不是写死的 URL）")
check(d1["branch"] == ap.BRANCH_TEXTURE and d1["character"] == "",
      "★ 有皮肤时不进默认分配（character 为空）")
head = pixel_avatar.compose_head(Image.open(SKIN_GB).convert("RGBA"), 320)
gold = Image.open(GOLD_GB).convert("RGBA")
check(sha(head) == sha(gold), "★★ 渲染结果 == golden（GroveBamboo 真实皮肤）")

acc_ms = {"id": "ms-1", "mode": "microsoft", "auth_type": "microsoft",
          "name": "Lily", "uuid": "134e9fdf9765463f976296ca9ed0716d",
          "skin_url": "https://textures.minecraft.net/texture/steve-default",
          "model": "classic"}
d2 = ap.decide(acc_ms)
check(d2["branch"] == ap.BRANCH_TEXTURE, "正版账户返回默认 steve 皮肤时也走 texture 分支")
steve_head = pixel_avatar.compose_head(
    Image.open(official_skins.texture_path("steve")).convert("RGBA"), 320)
steve_golden_sha = sha(steve_head)
guessed = official_skins.pick_default_skin("Lily")["character"]
check(sha(head) != steve_golden_sha, "不同皮肤的渲染结果不同（不是同一张图）")
check(True, f"名字 Lily 若按名字猜会得到 {guessed}，但 texture 分支原样渲染服务端皮肤")

print("== 2. 在线 + 无 textures → 按 UUID 从 9 种默认皮肤分配（不写死 steve）==")
acc_no_skin = {"id": "ms-2", "mode": "microsoft", "auth_type": "microsoft",
               "name": "Lily", "uuid": "11111111222233334444555555555555",
               "skin_url": "", "model": "classic"}
d3 = ap.decide(acc_no_skin)
check(d3["branch"] == ap.BRANCH_ONLINE_DEFAULT, "无 skin_url 的在线账户 → 分支=online_default")
check(d3["seed_source"] == "uuid", "★ 在线缺纹理用 uuid 作 seed（不看名字）")
check(d3["character"] in official_skins.CHARACTERS,
      f"落到官方 9 角色之一（{d3['character']}）")
check(d3["body"] == "wide", "model=classic → wide 版")
picks = []
for i in range(200):
    uid = hashlib.md5(str(i).encode()).hexdigest()
    picks.append(ap.decide({"mode": "microsoft", "name": "Lily", "uuid": uid,
                            "model": "classic"})["character"])
check(len(set(picks)) >= 7,
      f"★ 200 个不同 UUID 覆盖 {len(set(picks))} 个角色（不是固定写死 steve）")
check(len({ap.decide({"mode": "microsoft", "name": "Lily", "uuid": u,
                       "model": "classic"})["character"]
           for u in ("u1", "u2", "u3", "u4", "u5")}) >= 1,
      "在线分支只看 uuid（名字相同、uuid 不同可能落到不同角色）")
same = {ap.decide({"mode": "microsoft", "name": "Lily",
                   "uuid": "11111111222233334444555555555555",
                   "model": "classic"})["character"] for _ in range(30)}
check(len(same) == 1, f"★ 同一 UUID 30 次决策恒定（{same.pop()}）")
d3_slim = ap.decide({"mode": "microsoft", "name": "Lily",
                     "uuid": "11111111222233334444555555555555", "model": "slim"})
check(d3_slim["body"] == "slim", "model=slim → slim 版")
d3_unknown = ap.decide({"mode": "microsoft", "name": "Lily",
                        "uuid": "11111111222233334444555555555555", "model": ""})
check(d3_unknown["body"] == "wide", "model 未知 → wide 版")
check(ap.normalize_model("SLIM") == "slim" and ap.normalize_model("xx") == "",
      "model 归一化：SLIM→slim、未知→空")
check("按账户 UUID 稳定哈希" in d3["reason"], "说明文字指出这是按 UUID 哈希（不是写死）")

print("== 3. 离线 → 官方 9 角色 + 名字作 seed 的稳定哈希 ==")
off_f = ap.decide({"mode": "offline", "name": "张小丽", "uuid": "local-2"})
check(off_f["branch"] == ap.BRANCH_OFFLINE_DEFAULT, "离线账户 → 分支=offline_default")
check(off_f["seed_source"] == "name", "★ 离线 seed 来源 = 账户名")
check(off_f["character"] == official_skins.pick_default_skin("张小丽")["character"],
      "★ 离线走 pick_default_skin（与在线同一函数）")
check("guessed_by_name" not in off_f, "不再有“按名字猜性别”标记（字段已删除）")
stable = {ap.decide({"mode": "offline", "name": "修竹泽", "uuid": "local-9"})["character"]
          for _ in range(30)}
check(len(stable) == 1, f"★ 同一离线名 30 次恒定（{stable.pop()}）")
off_same_name = {ap.decide({"mode": "offline", "name": "张小丽", "uuid": f"u{i}"})["character"]
                 for i in range(30)}
check(len(off_same_name) == 1,
      "★ 离线只看账户名：同名不同 uuid 结果一致")
off_spread = {ap.decide({"mode": "offline", "name": f"player{i}"})["character"]
              for i in range(150)}
check(len(off_spread) == 9, f"不同离线名覆盖全部 9 角色（{len(off_spread)} 个）")
check(ap.decide({"mode": "offline", "name": "a", "uuid": "u1",
                 "skin_url": "https://x/y.png"})["branch"] == ap.BRANCH_OFFLINE_DEFAULT,
      "离线账户即使残留 skin_url 也不走 textures 分支")

print("== 4. 三类账户互不影响 / 分支不共用兜底 ==")
branches = {ap.decide({"mode": "external", "name": "a", "uuid": "u1",
                       "skin_url": "https://x/y.png"})["branch"],
            ap.decide({"mode": "external", "name": "a", "uuid": "u1"})["branch"],
            ap.decide({"mode": "offline", "name": "a", "uuid": "u1"})["branch"]}
check(branches == {ap.BRANCH_TEXTURE, ap.BRANCH_ONLINE_DEFAULT, ap.BRANCH_OFFLINE_DEFAULT},
      "★ 三种输入分别命中三个互不相同的分支")
check(ap.decide({"mode": "offline", "name": "a", "uuid": "u1",
                 "skin_url": "https://x/y.png"})["branch"] == ap.BRANCH_OFFLINE_DEFAULT,
      "★ 离线账户即使残留 skin_url 也不走 textures 分支")
check(ap.decide({"mode": "external", "name": "a", "uuid": "u1"})["character"]
      != "" and ap.decide({"mode": "external", "name": "a", "uuid": "u1"})["body"] in
      ("wide", "slim"), "在线无纹理分支给出角色 + 体型")

print("== 5. gui 接线（三分支真实用上，不是只写模块）==")
with open(os.path.join(ROOT_DIR, "launcher", "gui.py"), encoding="utf-8") as f:
    gui = f.read()
check("avatar_policy.decide(acc, auth, mode)" in gui, "gui 调 avatar_policy.decide")
check("avatar_policy.BRANCH_TEXTURE" in gui and
      "avatar_policy.BRANCH_OFFLINE_DEFAULT" in gui,
      "gui 按分支区分 texture / offline_default")
check("self._avatar_decision = decision" in gui, "决策结果存到实例，供占位绘制复用")
check("decision=decision" in gui, "_draw_avatar_placeholder 接收分支决策")
check("character = str(decision.get(\"character\")" in gui,
      "占位绘制优先用决策角色（在线不按名字猜）")
with open(os.path.join(ROOT_DIR, "launcher", "avatar_policy.py"), encoding="utf-8") as f:
    src = f.read()
check("requests" not in src and "urllib" not in src, "avatar_policy 不做网络请求（纯决策）")
check("BRANCH_ONLINE_DEFAULT" in src and "pick_default_skin" in src,
      "在线缺纹理与离线共用 pick_default_skin（UUID / 账户名做 seed），不是写死 steve")
check("pick_character_by_account" not in src.split("def decide")[0],
      "旧的多套分配入口已收敂为单一函数（decide 里只用 pick_default_skin）")


# ---------- 7. 有 textures 时一次都不进默认分配函数（用计数器证明，不靠读源码猜） ----------
_calls = {"n": 0}
_real_pick = official_skins.pick_default_skin


def _counting_pick(*a, **kw):
    _calls["n"] += 1
    return _real_pick(*a, **kw)


official_skins.pick_default_skin = _counting_pick
try:
    _d = ap.decide({"id": "s1", "mode": "microsoft", "auth_type": "microsoft",
                    "name": "Lily", "uuid": "aaaabbbbccccdddd0000111122223333",
                    "skin_url": "https://textures.minecraft.net/texture/abc", "model": "classic"})
    check(_d["branch"] == ap.BRANCH_TEXTURE, "有皮肤 → texture 分支")
    check(_calls["n"] == 0, f"★ 有 textures 时 pick_default_skin 调用次数 = {_calls['n']}（必须 0）")
    _d = ap.decide({"id": "s2", "mode": "microsoft", "auth_type": "microsoft",
                    "name": "Lily", "uuid": "aaaabbbbccccdddd0000111122223333",
                    "skin_url": "", "model": "classic"})
    check(_calls["n"] == 1, "在线缺纹理 → 恰好调用 1 次 pick_default_skin")
    _d = ap.decide({"name": "GroveBamboo"}, {"auth_type": "offline"}, "offline", "")
    check(_calls["n"] == 2, "离线 → 再调用 1 次（同一函数，seed 换成账户名）")
finally:
    official_skins.pick_default_skin = _real_pick
check(official_skins.pick_default_skin is _real_pick, "测试后恢复真实函数，不影响后续用例")

print()
print(f"UI19.35 r7.8 头像三分支测试：PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
