"""UI19.9 品牌断言：名字只用 Qingyao、中文「青瑶」只出现一次、logo 是代码绘制的原图。

跑法：``QT_QPA_PLATFORM=offscreen python3 tests/test_ui19_9_branding.py``
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from launcher import branding, disk_utils  # noqa: E402
from launcher import config as cfg_mod  # noqa: E402
from launcher.ui_qt import theme  # noqa: E402
from launcher.ui_qt.window import MainWindow  # noqa: E402

results: list[tuple[bool, str]] = []


def check(ok: bool, message: str) -> None:
    results.append((bool(ok), message))
    print(("PASS - " if ok else "FAIL - ") + message)


# ---------------- 1. 名字常量 ----------------
check(branding.APP_NAME == "Qingyao", f"对外名是 Qingyao（实际 {branding.APP_NAME}）")
check(branding.APP_NAME_CN == "青瑶", f"中文名是青瑶（实际 {branding.APP_NAME_CN}）")
check(cfg_mod.APP_NAME == "Qingyao", "config.APP_NAME 跟着 branding 走")
check(branding.APP_NAME != cfg_mod.CONFIG_FILENAME.lower(), "名字不是配置文件名（防呆）")
check(len(branding.APP_NAME) <= 10, "名字短（≤10 字符），不拼长尾巴")

# ---------------- 2. logo 文件 ----------------
from PIL import Image  # noqa: E402

head = Path(branding.logo_head_path())
ico = Path(branding.logo_ico_path())
check(head.is_file(), f"logo_head3d.png 在工程里：{head.relative_to(ROOT)}")
check(ico.is_file(), f"logo_head3d.ico 在工程里：{ico.relative_to(ROOT)}")
check(head.name == "logo_head3d.png", "界面引用的是 3D 头版本")
check(branding.logo_head_flat_path().endswith("logo_head.png"), "旧的平铺头像仍可访问（只是不再引用）")
check((ROOT / "assets" / "logo" / "skin.png").is_file(), "源皮肤 skin.png 一起放着（生成脚本可复跑）")

with Image.open(head) as image:
    check(image.size == (512, 512), f"logo_head3d 是 512×512（实际 {image.size}）")
    check(image.mode == "RGBA", f"logo_head 带 alpha 通道（{image.mode}）")
    bbox = image.getchannel("A").getbbox()
    check(bbox is not None, "logo_head 有实际内容")
    width = bbox[2] - bbox[0]
    ratio = width / image.width
    check(0.45 <= ratio <= 0.60, f"头像约占画布 52%（实测 {ratio:.0%}）")
    check(abs((bbox[0] + bbox[2]) / 2 - image.width / 2) <= 2, "头像水平居中")
    check(abs((bbox[1] + bbox[3]) / 2 - image.height / 2) <= 2, "头像垂直居中")
    colors = {color for _count, color in image.convert("RGBA").getcolors(maxcolors=200000) if color[3] > 200}
    check(len(colors) >= 4, f"头像是皮肤原色（{len(colors)} 种颜色），没有被去色/上色")
    # 3D 头应该能看到不只一个面：左上/右上/正面区域的颜色应各不相同
    probe = image.convert("RGBA")
    p_face = probe.getpixel((256, 300))
    p_top = probe.getpixel((256, 210))
    check(p_face != p_top, f"能看到正面与顶面两个面（{p_face} vs {p_top}）")

with Image.open(ico) as image:
    sizes = set(image.info.get("sizes") or ())
    check(image.size == (256, 256), f"ico 最大尺寸 256（{image.size}）")
    check({(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)} <= sizes,
          f"ico 含 16/24/32/48/64/128/256：{sorted(sizes)}")

check(branding.size_style(28) == "ico", "≤32px 走 ico 里的对应尺寸")
check(branding.size_style(64) == "png", "大尺寸用 PNG")

script = ROOT / "tools" / "make_head3d.py"
check(script.is_file(), "生成脚本 tools/make_head3d.py 在工程里（正交投影，yaw/pitch 可调）")

# ---------------- 3. 配置目录 qingyao + 旧目录迁移 ----------------
tmp = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = tmp
os.environ.pop("APPDATA", None)
check(cfg_mod.data_dir().endswith(os.path.join("", "qingyao")), f"配置目录叫 qingyao：{cfg_mod.data_dir()}")

# 隔离：假装 exe/工程根没有旧 config.json，只验证“旧数据目录 → qingyao”这条迁移路径
_real_project_root = cfg_mod.project_root
cfg_mod.project_root = lambda: os.path.join(tmp, "app-root")
check(cfg_mod.CONFIG_FILENAME == "config.json", "配置文件名仍是 config.json")

legacy = os.path.join(tmp, "mc_offline_launcher")
os.makedirs(legacy, exist_ok=True)
with open(os.path.join(legacy, "config.json"), "w", encoding="utf-8") as handle:
    json.dump({"launch": {"memory_mb": 6144}, "appearance": {"theme": "mist"}}, handle)

migrated = cfg_mod.migrate_data_dir()
check(migrated == os.path.join(legacy, "config.json"), f"从旧目录迁移：{migrated}")
check(os.path.isfile(cfg_mod.config_path()), "迁移后 qingyao/config.json 存在")
check(os.path.isfile(os.path.join(legacy, "config.json")), "旧配置只复制不删除（还能回退旧包）")
cfg_migrated = cfg_mod.load_config()
check(cfg_migrated["launch"]["memory_mb"] == 6144, "迁移后内存设置没丢")
# UI19.11 起：旧配置（没有 appearance.schema）一律归位到「明亮」并写回，schema 记 2
check(cfg_migrated["appearance"]["theme"] == "bright",
      f"旧配置主题值 mist 归位为 bright（实际 {cfg_migrated['appearance'].get('theme')}）")
check(cfg_migrated["appearance"].get("schema") == 2, "归位后写入 appearance.schema=2（不再被反复迁移）")
check(cfg_mod.migrate_data_dir() is None, "已经迁移过就不会重复覆盖")
cfg_mod.project_root = _real_project_root

check(disk_utils.DEDICATED_APP_DIR == "Qingyao", "默认游戏目录改用 Qingyao")
check("MC离线启动器" in disk_utils.LEGACY_DEDICATED_APP_DIRS, "旧游戏目录仍被识别，不搬用户文件")

# ---------------- 4. 窗口：标题/图标/品牌区/中文名只一次 ----------------
app = QApplication.instance() or QApplication([])
win = MainWindow(cfg_mod.load_config("/nonexistent-ui19-9.json"))
win.show()
app.processEvents()

check(win.windowTitle().startswith("Qingyao") and "构建" in win.windowTitle(),
      f"窗口标题含品牌名与构建标识（实际 {win.windowTitle()}）")
check("Qt 界面" in win.windowTitle(), "窗口标题标明当前是 Qt 界面")
check("Minecraft" not in win.windowTitle(), "窗口标题没有 Minecraft Launcher 长尾巴")
check(not win.windowIcon().isNull(), "窗口设了图标（taskbar 不会是默认 Python 图标）")
check(not win.brand_logo.pixmap().isNull(), "导航品牌区显示了 3D 头像 logo")
check(win.brand_logo.width() == 28, f"品牌区 logo 28px（实际 {win.brand_logo.width()})")
brands = [label.text() for label in win.findChildren(QLabel) if label.objectName() == "Brand"]
check(brands == ["Qingyao"], f"品牌区文字只有 Qingyao（实际 {brands}）")

cn_labels = [label.text() for label in win.findChildren(QLabel) if "青瑶" in label.text()]
# UI19.11：账户卡一处小字 + 设置页「关于」卡一处小字，都必须是独立的「青瑶」两个字
check(cn_labels == ["青瑶", "青瑶"], f"中文名只以独立小字出现两处（账户卡＋关于卡）（实际 {cn_labels}）")
check(all(text == "青瑶" for text in cn_labels), "中文名都是干净的「青瑶」，没有长名尾巴")
sign = [label for label in win.findChildren(QLabel) if "青瑶" in label.text()][0]
check(sign.parent() is not None, "中文名有父控件（不是散落文本）")

# 配色没被 logo 带跑：仍是白底 + 中性墨灰强调
palette = theme.palette(win.theme_name)
check(palette["base"].upper() == "#FFFFFF", "底色仍是纯白")
check(palette["accent"].upper() == "#2B2F33", "强调色仍是中性深墨灰")

# ---------------- 5. 源码/打包配置里的品牌一致性 ----------------
launcher_src = "\n".join(
    path.read_text(encoding="utf-8", errors="ignore")
    for path in (ROOT / "launcher").rglob("*.py")
)
check("暂名" not in launcher_src, "launcher/ 代码里没有“暂名”")
check("MC 离线启动器" not in launcher_src, "launcher/ 代码里没有旧产品名")
check("MC 启动器" not in launcher_src, "launcher/ 代码里没有旧产品名（短写）")

spec = (ROOT / "mc_offline_launcher.spec").read_text(encoding="utf-8")
check('name="Qingyao"' in spec, "spec 里 exe/目录名是 Qingyao")
check('icon="assets/logo/logo_head3d.ico"' in spec, "spec 里 icon 指向 logo_head3d.ico")
check('("assets/logo", "assets/logo")' in spec, "spec 的 datas 带上了 assets/logo")

root_doc = (ROOT / "更新说明与快速开始_UI19_20261222.md").read_text(encoding="utf-8")
check("Qingyao" in root_doc, "说明文档写了新名字")
check("暂名" not in root_doc, "说明文档正文没有“暂名”")

# ---------------- 汇总 ----------------
failed = [message for ok, message in results if not ok]
print()
if failed:
    print(f"FAILED {len(failed)} 项：")
    for item in failed:
        print("  -", item)
    sys.exit(1)
print(f"ALL PASS（{len(results)} 项）")
