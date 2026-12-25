"""UI22-B（r8.4）：角色名规则 + 账户卡副行换登录态 + 退出登录/删除离线账户。

用户原话：
「角色名创建是英文或拼音或数字 / 然后名称下面那个实例去掉，换个其他 /
 然后注册的离线账户是可以删除的，就不要了，正版和外置账户是直接退出登录，离线也是退出登录」

断言：
1. 角色名只收英文 / 拼音 / 数字（可加下划线连字符），3–16 位；中文、空格、两点中间等一律拒；
2. 账户卡第二行不再写「实例 …」，改成「离线账户 · 已登录」/「未登录」；
3. 离线账户「退出登录」= 从本机删除（offline_username 清空、账户条目消失、角色行回到未创建）；
4. 正版 / 外置「退出登录」= 清令牌，但账户条目保留（不是删除）；
5. 没有账户时「退出登录」按钮不可见，点了也不会有副作用。
"""
from __future__ import annotations

import copy
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication

from launcher import config as cfg_mod
from launcher import ui_text
from launcher.ui_qt.window import MainWindow

PASS = 0
FAIL = 0


def check(ok, message):
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"PASS - {message}")
    else:
        FAIL += 1
        print(f"FAIL - {message}")


app = QApplication.instance() or QApplication([])


def settle(n=15):
    for _ in range(n):
        app.processEvents()


def build(cfg):
    win = MainWindow(copy.deepcopy(cfg))
    win.resize(1240, 800)
    win.show()
    settle(20)
    return win


print("=" * 70)
print("一、角色名规则：英文 / 拼音 / 数字")
print("=" * 70)

for good in ("xiuzhuze", "XiuZhuZe", "xiu_zhu_ze", "xzz2026", "abc", "a" * 16):
    check(bool(ui_text.ROLE_NAME_RE.fullmatch(good)), f"接受 {good!r}")
for bad in ("修竹泽", "xiu zhu", "", "ab", "a" * 17, "名字abc", "-abc", "abc!", "_ab"):
    check(not ui_text.ROLE_NAME_RE.fullmatch(bad), f"拒绝 {bad!r}")
check("拼音" in ui_text.ROLE_NAME_RULE and "数字" in ui_text.ROLE_NAME_RULE,
      f"提示文案说明了规则：{ui_text.ROLE_NAME_RULE}")

print()
print("=" * 70)
print("二、离线账户：副行是登录态，退出=删除")
print("=" * 70)

cfg_off = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
cfg_off.setdefault("auth", {})
cfg_off["auth"].update({
    "mode": "offline",
    "offline_username": "xiuzhuze",
    "offline_uuid": "uuid-off",
    "accounts": [{"id": "offline-default", "mode": "offline", "auth_type": "offline",
                  "name": "xiuzhuze", "uuid": "uuid-off"}],
    "active_account_id": "offline-default",
})
win = build(cfg_off)
home = win.home_page
check(home.hero_sub.text() == ui_text.acct_sub("offline", "xiuzhuze"),
      f"副行 = {home.hero_sub.text()!r}（不是「实例 …」）")
check("实例" not in home.hero_sub.text(), "副行里没有「实例」字样")
check(home.hero_title.text() == "xiuzhuze",
      f"大字标题 = 用户名 {home.hero_title.text()!r}")
check(home.logout_btn.isVisible(), "有账户时「退出登录」按钮可见")

done = home.on_logout(ask=False)
check(done is True, "离线账户退出成功")
check(home.cfg["auth"]["offline_username"] == "", "offline_username 已清空")
check(home.cfg["auth"]["offline_uuid"] == "", "offline_uuid 已清空")
check(home.cfg["auth"]["accounts"] == [], "账户条目已从列表删除（离线=删除，不留占位）")
check(home.hero_sub.text() == ui_text.HERO_NO_ACCOUNT,
      f"副行回到未登录指引：{home.hero_sub.text()!r}")
check(home.hero_title.text() == ui_text.ACCT_NONE, f"大字标题回到未登录：{home.hero_title.text()!r}")
check(not home.logout_btn.isVisible(), "退出后「退出登录」按钮隐藏")
check(home.on_logout(ask=False) is False, "没有账户时再点退出：返回 False，不报错")

print()
print("=" * 70)
print("三、正版 / 外置：退出=清令牌，条目保留")
print("=" * 70)

cfg_ms = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
cfg_ms.setdefault("auth", {})
cfg_ms["auth"].update({
    "mode": "microsoft",
    "accounts": [{"id": "ms-1", "mode": "microsoft", "auth_type": "microsoft",
                  "name": "Notch", "uuid": "uuid-ms"}],
    "active_account_id": "ms-1",
    "microsoft": {"access_token": "TOKEN", "refresh_token": "RTOKEN",
                  "username": "Notch", "uuid": "uuid-ms"},
})
win_ms = build(cfg_ms)
home_ms = win_ms.home_page
check(home_ms.hero_sub.text() == ui_text.acct_sub("microsoft", "Notch"),
      f"副行 = {home_ms.hero_sub.text()!r}")
check(home_ms.on_logout(ask=False) is True, "正版账户退出成功")
ms = home_ms.cfg["auth"]["microsoft"]
check(ms.get("access_token") == "" and ms.get("refresh_token") == "",
      "access_token / refresh_token 已清空")
check(len(home_ms.cfg["auth"]["accounts"]) == 1,
      f"正版账户条目保留（不是删除）：{len(home_ms.cfg['auth']['accounts'])} 条")
check(home_ms.hero_title.text() == ui_text.ACCT_NONE, "大字标题回到未登录")
check("令牌" not in home_ms.log_view.toPlainText(), "日志里不打印令牌内容")

cfg_ext = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
cfg_ext.setdefault("auth", {})
cfg_ext["auth"].update({
    "mode": "external",
    "accounts": [{"id": "ext-1", "mode": "external", "auth_type": "yggdrasil",
                  "name": "Steve", "uuid": "uuid-ext"}],
    "active_account_id": "ext-1",
    "external": {"server_url": "https://littleskin.cn/api/yggdrasil", "username": "Steve",
                 "access_token": "TOKEN", "client_token": "CTOKEN"},
})
win_ext = build(cfg_ext)
home_ext = win_ext.home_page
check(home_ext.on_logout(ask=False) is True, "外置账户退出成功")
ext = home_ext.cfg["auth"]["external"]
check(ext.get("access_token") == "" and ext.get("client_token") == "", "外置令牌已清空")
check(len(home_ext.cfg["auth"]["accounts"]) == 1, "外置账户条目保留")

print()
print("=" * 70)
print(f"UI22-B（r8.4）PASS={PASS} FAIL={FAIL}")
print("=" * 70)
sys.exit(1 if FAIL else 0)
