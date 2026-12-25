"""安装目录、盘符、剩余空间与写入权限校验。

设计边界：
- 只做路径/磁盘/权限检查，不下载游戏文件，不删除或移动用户已有目录。
- 云端 Linux 可运行基础路径检查；Windows 盘符枚举和真实磁盘空间需在 Windows 实机复测。
- 无法从版本清单准确获得安装体积时，不伪造所需空间数字。
"""
from __future__ import annotations

import os
import re
import shutil
import string
import sys
from typing import Any

_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]?$")
_ILLEGAL_WIN_CHARS_RE = re.compile(r'[<>:"|?*]')

# UI18 最终目录策略：本启动器专属目录，不与 PCL2/HMCL/Prism/官方启动器共用 .minecraft。
# UI19.8：品牌改为 Qingyao，新装默认目录跟着改名；旧目录若已存在则继续用，不搬用户的游戏文件。
DEDICATED_APP_DIR = "Qingyao"
LEGACY_DEDICATED_APP_DIRS = ("MC离线启动器",)
DEDICATED_GAME_DIR = "游戏版本"
DEDICATED_SUBDIRS = (
    "versions",
    "libraries",
    "assets",
    "mods",
    "resourcepacks",
    "shaderpacks",
    "datapacks",
    "saves",
    "skins",
)
OTHER_LAUNCHER_EXE_MARKERS = (
    "pcl.exe",
    "pcl2.exe",
    "hmcl.exe",
    "prismlauncher.exe",
    "minecraftlauncher.exe",
)
OTHER_LAUNCHER_DIR_MARKERS = (
    "pcl2",
    "hmcl",
    "prismlauncher",
    "prism-launcher",
)


def is_windows() -> bool:
    return sys.platform.startswith("win")


def list_drives() -> list[str]:
    """返回当前系统可识别的盘符/根目录。

    Windows 枚举 A-Z 中存在的盘符；非 Windows 返回常见根目录，便于云端测试。
    """
    if is_windows():
        return [f"{letter}:\\" for letter in string.ascii_uppercase if os.path.exists(f"{letter}:\\")]
    roots: list[str] = []
    for candidate in ("/", "/mnt", "/media", "/run/media", os.path.expanduser("~")):
        if os.path.isdir(candidate):
            abs_path = os.path.abspath(candidate)
            if abs_path not in roots:
                roots.append(abs_path)
    return roots


def suggested_data_dir(drive_or_root: str) -> str:
    """为盘符或根目录生成专用数据子文件夹，避免把游戏文件散落在盘根。"""
    raw = str(drive_or_root or "").strip()
    if is_windows() and _WINDOWS_DRIVE_RE.match(raw):
        drive = raw.rstrip("/\\")
        return os.path.join(drive + os.sep, "MCLauncherData")
    return os.path.join(os.path.abspath(raw or "/"), "MCLauncherData")


def preferred_dedicated_dir() -> str:
    """返回 UI18 默认专属游戏目录。

    Windows 优先 ``D:\\Qingyao\\游戏版本``；非 Windows 或 D 盘不可用时，
    由 :func:`ensure_dedicated_dir` 回退到用户目录，避免在云端/无 D 盘环境写死失败。
    旧版目录 ``MC离线启动器`` 若已存在且新版目录还不存在，继续沿用旧目录（不搬动游戏文件）。
    """
    if is_windows():
        base = "D:" + os.sep
        new = os.path.join(base, DEDICATED_APP_DIR, DEDICATED_GAME_DIR)
        if not os.path.isdir(new):
            for legacy in LEGACY_DEDICATED_APP_DIRS:
                old = os.path.join(base, legacy, DEDICATED_GAME_DIR)
                if os.path.isdir(old):
                    return old
        return new
    return os.path.join(os.path.expanduser("~"), DEDICATED_APP_DIR, DEDICATED_GAME_DIR)


def fallback_dedicated_dir() -> str:
    """D 盘不存在/不可写时的用户目录回退位置。"""
    return os.path.join(os.path.expanduser("~"), DEDICATED_APP_DIR, DEDICATED_GAME_DIR)


def dedicated_dir_status() -> tuple[str, bool, str]:
    """只检查默认专属目录/盘符状态，不创建目录。返回 (路径, 是否可直接使用, 中文原因)。"""
    preferred = preferred_dedicated_dir()
    if is_windows():
        drive = os.path.splitdrive(preferred)[0]
        if not drive or not os.path.exists(drive + os.sep):
            return preferred, False, f"未检测到 {drive or 'D:'} 盘；将回退到用户目录下的专属文件夹。"
        if not os.access(drive + os.sep, os.W_OK):
            return preferred, False, f"{drive} 盘根目录当前不可写；将回退到用户目录下的专属文件夹。"
    return preferred, True, ""


def ensure_game_layout(path: str, create: bool = True) -> tuple[bool, str, str]:
    """创建/检查本启动器专属目录结构；不触碰其他启动器目录。"""
    norm = os.path.abspath(str(path or "").strip().strip('"'))
    if not norm:
        return False, "安装目录为空。", ""
    if create:
        try:
            os.makedirs(norm, exist_ok=True)
            for sub in DEDICATED_SUBDIRS:
                os.makedirs(os.path.join(norm, sub), exist_ok=True)
            test_file = os.path.join(norm, f".mc_launcher_write_{os.getpid()}.tmp")
            with open(test_file, "wb") as handle:
                handle.write(b"ok")
            os.remove(test_file)
        except OSError as exc:
            return False, f"无法创建或写入专属目录：{exc}", norm
    return True, "专属目录结构可用。", norm


def ensure_dedicated_dir() -> tuple[str, bool, str]:
    """首次安装时确保默认专属目录可用；D 盘异常则回退用户目录。

    返回 ``(实际目录, 是否使用了首选 D 盘, 中文说明)``。
    """
    preferred, preferred_ok, reason = dedicated_dir_status()
    if preferred_ok:
        ok, message, norm = ensure_game_layout(preferred, create=True)
        if ok:
            return norm, True, ("已使用 D 盘专属目录。" if is_windows() else "已使用默认专属目录。")
        reason = message
    fallback = fallback_dedicated_dir()
    ok, message, norm = ensure_game_layout(fallback, create=True)
    if not ok:
        where = "D 盘专属目录" if is_windows() else "默认专属目录"
        return preferred, False, f"{where}不可用（{reason}）；回退目录也失败：{message}"
    return norm, False, f"{reason} 已回退到：{norm}"


def detect_other_launcher_dir(path: str) -> list[str]:
    """检测用户手动选择的目录是否像官方/第三方启动器目录；只提示，不删除、不合并。"""
    if not path:
        return []
    norm = os.path.abspath(str(path))
    reasons: list[str] = []
    base = os.path.basename(norm.rstrip(os.sep)).lower()
    if base == ".minecraft":
        reasons.append("目录名是 .minecraft，可能是官方启动器或其他启动器共用目录。")
    for marker in OTHER_LAUNCHER_DIR_MARKERS:
        if marker in norm.lower():
            reasons.append(f"路径中包含“{marker}”，可能属于其他启动器。")
    for exe in OTHER_LAUNCHER_EXE_MARKERS:
        if os.path.isfile(os.path.join(norm, exe)):
            reasons.append(f"发现 {exe}，可能是其他启动器程序目录。")
    if os.path.isfile(os.path.join(norm, "launcher_profiles.json")):
        reasons.append("包含 launcher_profiles.json，通常是官方 Minecraft 启动器目录。")
    return reasons


def path_matches_current_os(path: str) -> bool:
    """判断保存的路径是否属于当前操作系统；跨系统迁移的 Windows 盘符不能在 Linux 上直接使用。"""
    raw = str(path or "").strip()
    if not raw:
        return False
    if is_windows():
        drive = os.path.splitdrive(raw)[0]
        if drive and not os.path.exists(drive + os.sep):
            return False
        return True
    return not bool(re.match(r"^[A-Za-z]:[\\/]", raw))


def default_install_dir(cfg: dict[str, Any] | None = None) -> str:
    """读取上次选择的安装目录；未配置或当前系统不可用时使用 UI18 D 盘专属默认目录。"""
    cfg = cfg or {}
    download_cfg = cfg.get("download") or {}
    saved = str(download_cfg.get("install_game_dir") or "").strip()
    if saved and path_matches_current_os(saved):
        return os.path.abspath(saved)
    preferred, preferred_ok, _reason = dedicated_dir_status()
    return preferred if preferred_ok else fallback_dedicated_dir()


def protected_paths() -> list[str]:
    if is_windows():
        system_root = os.environ.get("SystemRoot", r"C:\Windows")
        return [
            r"C:\Windows",
            r"C:\Program Files",
            r"C:\Program Files (x86)",
            r"C:\ProgramData",
            system_root,
        ]
    return ["/usr", "/bin", "/sbin", "/etc", "/var", "/opt", "/boot", "/sys", "/proc"]


def _is_protected_path(path: str) -> bool:
    norm = os.path.normpath(path)
    for protected in protected_paths():
        protected_norm = os.path.normpath(protected)
        if protected_norm == os.path.normpath("/"):
            if norm == os.path.normpath("/"):
                return True
            continue
        if is_windows() and _WINDOWS_DRIVE_RE.match(protected_norm):
            if norm.lower() == protected_norm.lower():
                return True
            continue
        try:
            if norm == protected_norm or norm.startswith(protected_norm.rstrip(os.sep) + os.sep):
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def validate_game_dir(path: str, create: bool = True) -> tuple[bool, str, str]:
    """校验安装目录。

    返回 ``(是否可用, 中文说明, 规范化绝对路径)``。
    ``create=True`` 时会创建目录并做一次写入测试；``create=False`` 只做静态/父目录检查。
    """
    raw = str(path or "").strip().strip('"')
    if not raw:
        return False, "请选择游戏安装目录。", ""
    if not os.path.isabs(raw):
        return False, "安装目录必须是绝对路径，例如 D:\\MCLauncherData。", ""

    if is_windows():
        _drive, rest = os.path.splitdrive(raw)
        if not _drive:
            return False, "未识别到 Windows 盘符，请使用类似 C:\\MCLauncherData 的路径。", ""
        if _ILLEGAL_WIN_CHARS_RE.search(rest):
            return False, "路径包含 Windows 不允许的字符：< > : \" | ? *。", ""
        norm_drive_root = os.path.normpath(_drive + os.sep)
        if os.path.normpath(raw) == norm_drive_root:
            return False, "不要直接使用盘根目录（如 C:\\），请选择或新建专用子文件夹，例如 C:\\MCLauncherData。", ""

    norm = os.path.abspath(raw)
    if _is_protected_path(norm):
        return False, "为避免权限和系统文件风险，不能写入 Windows 系统目录或 Program Files 等受保护目录。", norm

    if create:
        try:
            os.makedirs(norm, exist_ok=True)
        except OSError as exc:
            return False, f"无法创建安装目录：{exc}", norm
        test_file = os.path.join(norm, f".mc_launcher_write_{os.getpid()}.tmp")
        try:
            with open(test_file, "wb") as handle:
                handle.write(b"ok")
            os.remove(test_file)
        except OSError as exc:
            return False, f"安装目录不可写：{exc}", norm
        return True, "目录可用；安装时会在该目录下写入 versions、libraries、assets、mods 等游戏文件。", norm

    if os.path.exists(norm):
        if not os.path.isdir(norm):
            return False, "该路径已存在，但不是文件夹。", norm
        if not os.access(norm, os.W_OK):
            return False, "该文件夹当前不可写，请更换目录或检查权限。", norm
        return True, "目录已存在且可写。", norm

    parent = os.path.dirname(norm)
    if parent and not os.path.isdir(parent):
        return True, "目录尚不存在，安装前会自动创建。", norm
    if parent and not os.access(parent, os.W_OK):
        return False, "父目录不可写，请更换位置或检查权限。", norm
    return True, "目录尚不存在，安装前会自动创建。", norm


def disk_free_bytes(path: str) -> int | None:
    """返回目标路径所在磁盘的剩余字节数；目录尚不存在时向上找最近的存在父目录。"""
    try:
        target = os.path.abspath(path)
        while target and not os.path.exists(target):
            parent = os.path.dirname(target)
            if parent == target:
                break
            target = parent
        if not target or not os.path.exists(target):
            target = os.path.abspath(os.sep)
        return shutil.disk_usage(target).free
    except Exception:  # noqa: BLE001
        return None


def format_bytes(num: int | float | None) -> str:
    if num is None:
        return "未知"
    value = float(num)
    units = ("B", "KB", "MB", "GB", "TB")
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{int(value)} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{value:.1f} PB"


def required_space_note(version_id: str = "", version_data: dict[str, Any] | None = None) -> str:
    """只在版本 JSON 明确声明下载大小的时候汇总；否则明确说明无法准确估算。"""
    if isinstance(version_data, dict):
        total = 0
        downloads = version_data.get("downloads") or {}
        if isinstance(downloads, dict):
            for info in downloads.values():
                if isinstance(info, dict):
                    try:
                        total += int(info.get("size") or 0)
                    except (TypeError, ValueError):
                        pass
        if total > 0:
            return f"版本 JSON 声明主文件下载约 {format_bytes(total)}；不含加载器、依赖库和资源文件。"
    return "当前版本清单未提供可靠的完整安装体积；安装器会按实际文件下载，不预估虚假数字。"
