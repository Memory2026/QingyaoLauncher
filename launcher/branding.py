"""Qingyao 品牌常量与图标加载。

名字口径（用户原话：“名字别太长就行”“界面显示名只用 Qingyao”）：

* 对外显示只有 **Qingyao** —— 窗口标题、导航品牌区、关于/启动署名、日志前缀、自检报告标题；
* 中文名 **青瑶** 只作小字点缀，出现一次，不拼成任何长名字；
* 配置目录 ``qingyao``，旧目录 ``mc_offline_launcher`` 自动迁移（见 ``config.migrate_data_dir``）；
* logo 是用户自己皮肤渲染的 3D 头像（``assets/logo/logo_head3d.png`` / ``.ico``），
  居中占画布约 52%，不加圆角、投影、发光、描边、渐变底。

这个模块不 import Qt：Tk 界面、自检、打包脚本都能安全引用。
"""
from __future__ import annotations

import hashlib
import os
import sys

APP_NAME = "Qingyao"
#: 界面/标题/日志/自检共用同一个版本号（只在这里写死一处）
APP_VERSION = "19.11"
#: 窗口标题与关于页用的完整显示名：Qingyao 19.11
VERSION_LABEL = f"{APP_NAME} {APP_VERSION}"
APP_NAME_CN = "青瑶"
LOG_PREFIX = "Qingyao"
DATA_DIR_NAME = "qingyao"
#: 旧版本用过的数据目录名（按顺序尝试迁移）
LEGACY_DATA_DIR_NAMES = ("mc_offline_launcher", "mc-offline-launcher")
CONFIG_FILENAME = "config.json"

#: 发布标识（r8.0 起统一放这里，Tk 与 Qt 两个界面共用同一个来源）
APP_RELEASE = "r9.16"
#: 构建标识里参与哈希的文件：Tk 入口 + Qt 视图层全部 .py（任何一处改动都会换标识）
STAMP_SOURCES = ("launcher/gui.py", "launcher/ui_qt")


def _stamp_files() -> list[str]:
    root = project_root()
    files: list[str] = []
    for item in STAMP_SOURCES:
        path = os.path.join(root, item)
        if os.path.isfile(path):
            files.append(path)
        elif os.path.isdir(path):
            for name in sorted(os.listdir(path)):
                if name.endswith(".py"):
                    files.append(os.path.join(path, name))
    return files


def build_stamp() -> str:
    """返回 ``r8.5 · <短哈希>``：哈希覆盖 Tk 入口与 Qt 视图层源码，改代码必换标识。"""
    digest = hashlib.sha256()
    try:
        for path in _stamp_files():
            digest.update(name_bytes(path))
            with open(path, "rb") as fh:
                digest.update(fh.read())
        short = digest.hexdigest()[:8]
    except Exception:  # noqa: BLE001 - 读取失败不影响启动，只降级显示
        short = "unknown"
    return f"{APP_RELEASE} · {short}"


def name_bytes(path: str) -> bytes:
    return os.path.basename(path).encode("utf-8", "ignore")


def program_dir() -> str:
    """程序所在目录（用户一看路径就知道自己开的是哪个解压文件夹）。"""
    return project_root()


def project_root() -> str:
    """工程根目录；PyInstaller 冻结后是 exe 所在目录。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def assets_dir() -> str:
    """打包后资源在 ``_MEIPASS/assets``，源码运行时在工程根 ``assets``。"""
    bundled = getattr(sys, "_MEIPASS", "")
    if bundled:
        candidate = os.path.join(bundled, "assets")
        if os.path.isdir(candidate):
            return candidate
    return os.path.join(project_root(), "assets")


def logo_dir() -> str:
    return os.path.join(assets_dir(), "logo")


def logo_head_path() -> str:
    """3D 头像（导航品牌区、关于页、启动页用）。"""
    return os.path.join(logo_dir(), "logo_head3d.png")


def logo_head_flat_path() -> str:
    """旧的平铺头像：仍留在包里，但界面不再引用。"""
    return os.path.join(logo_dir(), "logo_head.png")


def logo_solid_path() -> str:
    """旧名字兼容：等价于 :func:`logo_head_path`。"""
    return logo_head_path()


def logo_line_path() -> str:
    """旧名字兼容：等价于 :func:`logo_head_path`。"""
    return logo_head_path()


def logo_ico_path() -> str:
    """多尺寸图标（窗口/任务栏/安装包/exe）。"""
    return os.path.join(logo_dir(), "logo_head3d.ico")


def pickaxe_path() -> str:
    """下载中心入口前的镐子图标（r5 起为 Mojang 官方钻石镐 64×64 NEAREST 放大版）。"""
    return os.path.join(logo_dir(), "pickaxe.png")


def pickaxe_size_path(size: int) -> str:
    """按请求尺寸返回官方镐子多尺寸资源 ``pickaxe_{size}.png``；无精确尺寸返回空串。

    多尺寸文件由官方 16×16 源图 NEAREST 放大生成（见 ``assets/logo/official/PICKAXE_SOURCE.md``）。
    """
    try:
        s = int(size)
    except (TypeError, ValueError):
        return ""
    path = os.path.join(logo_dir(), f"pickaxe_{s}.png")
    return path if os.path.isfile(path) else ""


def block_icon_path(name: str) -> str:
    """版本列表方块图标：grass_block/command_block/cobblestone/gold_block/stone_block。"""
    return os.path.join(logo_dir(), name)


def face_placeholder_path() -> str:
    """账户卡无皮肤时的中性像素脸占位图（最后兜底，不是品牌 3D 头像）。"""
    return os.path.join(logo_dir(), "face_placeholder.png")


def default_head_path(kind: str) -> str:
    """无皮肤账户的原版默认脸部头像：steve_head.png / alex_head.png。

    由 ``launcher.default_skin.choose_default_skin`` 按名字稳定选择；
    图片为原创像素绘制（见 tools/make_default_skins.py），不依赖网络。
    """
    fname = "alex_head.png" if str(kind).lower() == "alex" else "steve_head.png"
    return os.path.join(logo_dir(), fname)


def size_style(size: int) -> str:
    """小尺寸提示：<=32px 走 ico 里对应尺寸，别硬缩 PNG。"""
    return "ico" if size <= 32 else "png"


def load_pixmap(size: int, crop_padding: bool = False):
    """按尺寸返回 QPixmap；Qt 不可用时返回 None（Tk/自检路径不报错）。

    ``crop_padding=True``：先裁掉透明留白再缩放。只在“导航 28px 这种小位置”用——
    原图里头像只占 52%，直接缩到 28px 会糊成一团；裁掉留白后脸能看清。
    窗口/任务栏图标仍走 ico 原图，不裁。
    """
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QIcon, QPixmap
    except Exception:  # noqa: BLE001
        return None
    if size <= 32 and os.path.isfile(logo_ico_path()):
        icon = QIcon(logo_ico_path())
        pixmap = icon.pixmap(size, size)
        if not pixmap.isNull() and not crop_padding:
            return pixmap
    path = logo_head_path() if os.path.isfile(logo_head_path()) else logo_ico_path()
    if not os.path.isfile(path):
        return None
    pixmap = QPixmap(path)
    if pixmap.isNull():
        return None
    if crop_padding:
        image = pixmap.toImage()
        rect = image.rect()
        # 用 alpha 找内容边界（Qt 没有现成 bbox，手写一次）
        left, top, right, bottom = rect.width(), rect.height(), -1, -1
        for y in range(rect.height()):
            for x in range(rect.width()):
                if image.pixelColor(x, y).alpha() > 8:
                    left = min(left, x)
                    right = max(right, x)
                    top = min(top, y)
                    bottom = max(bottom, y)
        if right > left and bottom > top:
            pixmap = pixmap.copy(left, top, right - left + 1, bottom - top + 1)
    return pixmap.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def window_icon():
    """QApplication.setWindowIcon 用。

    Windows 优先 ``.ico``（多尺寸，任务栏清晰）；macOS 优先 512×512 PNG
    （Dock 图标要高清，Qt 读 ico 只有小尺寸会糊）。
    """
    try:
        from PySide6.QtGui import QIcon
    except Exception:  # noqa: BLE001
        return None
    candidates = (logo_head_path(), logo_ico_path()) if sys.platform == "darwin" else (
        logo_ico_path(), logo_head_path())
    for path in candidates:
        if os.path.isfile(path):
            icon = QIcon(path)
            if not icon.isNull():
                return icon
    return None
