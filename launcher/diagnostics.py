"""UI17 启动器本地诊断日志。

只记录启动器自身状态、渲染环境、首页构建阶段和控件可见性；
不记录微软/外置账户令牌，所有疑似密钥字段在写盘前脱敏。
"""
from __future__ import annotations

import glob
import json
import os
import platform
import re
import sys
import threading
import time
import traceback
from datetime import datetime
from typing import Any

from . import config as cfg_mod

_SECRET_RE = re.compile(
    r"(?i)(access_token|refresh_token|client_token|password|secret|token)(\"?\s*[:=]\s*\"?)([^\"'\s,}]+)"
)


def redact_text(text: Any) -> str:
    """把日志中的令牌/密码替换为 ***，避免诊断文件泄露凭据。"""
    try:
        s = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, default=str)
    except Exception:
        s = str(text)
    return _SECRET_RE.sub(r"\1\2***", s)


class Diagnostics:
    """每个启动进程一个日志文件；写入失败只静默降级，不影响 GUI。"""

    #: 高频渲染/切页调试消息：默认只写 JSONL 文件，不刷黑窗口控制台。
    #: 需要真机排查时可设置环境变量 QINGYAO_DIAG_VERBOSE=1，或在 config.ui.diagnostic_verbose=true。
    CONSOLE_DEBUG_MESSAGES = frozenset({
        "渲染帧",
        "切页",
        "切页一致性",
        "切页绘制泵",
        "首页控件可见性",
    })

    def __init__(self, project_root: str | None = None, app: Any = None) -> None:
        self.project_root = project_root or cfg_mod.project_root()
        self.log_dir = os.path.join(self.project_root, "logs")
        self.started_at = time.time()
        self.session_id = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.log_path = os.path.join(self.log_dir, f"launcher-{self.session_id}.log")
        self._lock = threading.Lock()
        self._fh = None
        try:
            os.makedirs(self.log_dir, exist_ok=True)
            self._fh = open(self.log_path, "a", encoding="utf-8", buffering=1)
        except Exception:
            self._fh = None
        self.console_verbose = self._resolve_console_verbose(app)
        self.write(
            "info",
            "诊断日志已初始化",
            log_path=self.log_path,
            python=sys.version.split()[0],
            platform=platform.platform(),
            frozen=bool(getattr(sys, "frozen", False)),
        )
        if app is not None:
            self.startup_environment(app)

    def write(self, level: str, message: str, **fields: Any) -> None:
        record = {
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
            "thread": threading.current_thread().name,
            "level": level.upper(),
            "message": redact_text(message),
        }
        safe_fields = {}
        for key, value in fields.items():
            try:
                safe_fields[key] = redact_text(value) if isinstance(value, str) else value
            except Exception:
                safe_fields[key] = repr(value)
        record.update(safe_fields)
        line = json.dumps(record, ensure_ascii=False, default=str)
        with self._lock:
            try:
                if self._fh is not None:
                    self._fh.write(line + "\n")
            except Exception:
                pass
        # 控制台同步输出，方便 run.bat 黑窗口直接复制；不打印完整令牌。
        # r6：渲染帧/切页绘制泵等高频调试消息默认不刷控制台，避免空闲/滚动时黑窗口持续刷屏；
        # 错误、警告、启动与关键状态仍直接打印，显式诊断开关可恢复全部控制台输出。
        level = record["level"]
        noisy = record["message"] in self.CONSOLE_DEBUG_MESSAGES
        if level in ("ERROR", "WARNING") or self.console_verbose or not noisy:
            try:
                print(f"[诊断 {record['level']}] {record['message']}", flush=True)
            except Exception:
                pass

    @staticmethod
    def _resolve_console_verbose(app: Any) -> bool:
        env_value = os.environ.get("QINGYAO_DIAG_VERBOSE", "").strip().lower()
        if env_value in ("1", "true", "yes", "on"):
            return True
        try:
            cfg = getattr(app, "cfg", None) or {}
            ui = (cfg.get("ui", {}) or {}) if isinstance(cfg, dict) else {}
            return bool(ui.get("diagnostic_verbose"))
        except Exception:
            return False

    def set_console_verbose(self, value: bool) -> None:
        """运行时切换控制台高频诊断输出；文件日志不受影响。"""
        self.console_verbose = bool(value)

    def stage(self, stage: str, elapsed_ms: float | None = None, ok: bool = True,
              error: Any = None, **extra: Any) -> None:
        fields = dict(extra)
        if elapsed_ms is not None:
            fields["elapsed_ms"] = round(float(elapsed_ms), 2)
        if error is not None:
            fields["error"] = redact_text(f"{type(error).__name__}: {error}")
            fields["traceback"] = redact_text("".join(traceback.format_exception(type(error), error, error.__traceback__)))
        self.write("info" if ok else "error", f"阶段 {stage}", **fields)

    def startup_environment(self, app: Any) -> None:
        root = getattr(app, "root", None)
        ui_cfg = {}
        try:
            ui_cfg = (getattr(app, "cfg", {}) or {}).get("ui", {}) or {}
        except Exception:
            ui_cfg = {}
        info: dict[str, Any] = {
            "render_mode": getattr(app, "render_mode", ""),
            "config_path": cfg_mod.config_path(),
            "cwd": os.getcwd(),
            "background_image": ui_cfg.get("background_image", "") or "",
            "background_preset": ui_cfg.get("background_preset", "none"),
            "background_mode": ui_cfg.get("background_mode", "cover"),
            "background_overlay": ui_cfg.get("background_overlay", 0),
            "background_photo_count": len(getattr(app, "bg_photos", {}) or {}),
        }
        try:
            import tkinter as tk

            info["tkinter_version"] = tk.TkVersion
            if root is not None:
                info["tk_patchlevel"] = root.tk.call("info", "patchlevel")
                info["tk_scaling"] = float(root.tk.call("tk", "scaling"))
                info["screen_width"] = int(root.winfo_screenwidth())
                info["screen_height"] = int(root.winfo_screenheight())
                info["dpi_fpixels_per_inch"] = float(root.winfo_fpixels("1i"))
                try:
                    info["window_width"] = int(root.winfo_width())
                    info["window_height"] = int(root.winfo_height())
                except Exception:
                    pass
        except Exception as exc:
            info["tk_error"] = f"{type(exc).__name__}: {exc}"
        try:
            import PIL

            info["pillow_version"] = getattr(PIL, "__version__", "unknown")
        except Exception:
            info["pillow_version"] = "missing"
        try:
            import tkinterdnd2

            info["tkinterdnd2_version"] = getattr(tkinterdnd2, "__version__", "installed")
        except Exception:
            info["tkinterdnd2_version"] = "missing"
        try:
            if sys.platform.startswith("win"):
                import ctypes

                try:
                    info["windows_system_dpi"] = int(ctypes.windll.user32.GetDpiForSystem())
                except Exception:
                    info["windows_system_dpi"] = "unavailable"
        except Exception:
            pass
        self.write("info", "启动渲染环境", **info)

    def home_snapshot(self, app: Any) -> dict[str, Any]:
        """采集首页关键控件映射、尺寸和状态；供日志与无头测试共用。"""
        snapshot: dict[str, Any] = {"current_page": getattr(app, "current_page", "")}
        root = getattr(app, "root", None)
        inner = getattr(app, "page_inners", {}).get("home")
        canvas = getattr(app, "page_canvases", {}).get("home")
        if inner is not None:
            try:
                snapshot["inner_mapped"] = bool(inner.winfo_ismapped())
                snapshot["inner_width"] = int(inner.winfo_width())
                snapshot["inner_height"] = int(inner.winfo_height())
            except Exception:
                pass
        if canvas is not None:
            try:
                snapshot["canvas_mapped"] = bool(canvas.winfo_ismapped())
                snapshot["canvas_width"] = int(canvas.winfo_width())
                snapshot["canvas_height"] = int(canvas.winfo_height())
            except Exception:
                pass

        total = mapped = zero_size = 0
        if inner is not None:
            stack = [inner]
            while stack:
                widget = stack.pop()
                try:
                    children = widget.winfo_children()
                except Exception:
                    children = []
                stack.extend(children)
                if widget is inner:
                    continue
                total += 1
                try:
                    if widget.winfo_ismapped():
                        mapped += 1
                    if int(widget.winfo_width()) <= 1 or int(widget.winfo_height()) <= 1:
                        zero_size += 1
                except Exception:
                    pass
        snapshot["total_widgets"] = total
        snapshot["mapped_widgets"] = mapped
        snapshot["zero_size_widgets"] = zero_size

        key_names = [
            "home_account_buttons", "home_avatar_canvas", "home_account_name_var",
            "home_account_status_var", "home_account_detail", "launch_btn", "stop_btn",
            "home_version_var", "home_loader_var", "home_diag_var", "home_right_frame",
            "log_text",
        ]
        key_state: dict[str, Any] = {}
        for name in key_names:
            value = getattr(app, name, None)
            if value is None:
                continue
            if isinstance(value, dict):
                key_state[name] = {
                    k: self._widget_summary(w) for k, w in value.items() if hasattr(w, "winfo_class")
                }
            elif hasattr(value, "winfo_class"):
                key_state[name] = self._widget_summary(value)
            else:
                try:
                    key_state[name] = str(value.get())[:120]
                except Exception:
                    key_state[name] = repr(value)[:120]
        snapshot["key_widgets"] = key_state
        return snapshot

    @staticmethod
    def _widget_summary(widget: Any) -> dict[str, Any]:
        try:
            data = {
                "class": widget.winfo_class(),
                "mapped": bool(widget.winfo_ismapped()),
                "width": int(widget.winfo_width()),
                "height": int(widget.winfo_height()),
                "x": int(widget.winfo_x()),
                "y": int(widget.winfo_y()),
            }
            if "state" in widget.keys():
                data["state"] = str(widget.cget("state"))
            if "text" in widget.keys():
                data["text"] = str(widget.cget("text"))[:80]
            return data
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}

    def close(self) -> None:
        with self._lock:
            try:
                if self._fh is not None:
                    self._fh.close()
            except Exception:
                pass
            self._fh = None


def _ui18_directory_lines() -> list[str]:
    """UI18 专属游戏目录、D 盘状态、回退目录和持久化配置的非破坏性自检。"""
    lines: list[str] = []
    try:
        from . import disk_utils

        cfg = cfg_mod.load_config()
        preferred = disk_utils.preferred_dedicated_dir()
        _status_path, preferred_ok, reason = disk_utils.dedicated_dir_status()
        lines.append(f"默认专属游戏目录：{preferred}")

        drive = os.path.splitdrive(preferred)[0]
        drive_exists = (not disk_utils.is_windows()) or (
            bool(drive) and os.path.exists(drive + os.sep)
        )
        free_bytes = disk_utils.disk_free_bytes(preferred) if drive_exists else None
        if free_bytes is None:
            lines.append("首选盘剩余空间：未知（盘符不存在或无法读取）")
        else:
            lines.append(f"首选盘剩余空间：{disk_utils.format_bytes(free_bytes)}")

        if preferred_ok:
            precheck_ok, precheck_msg, _norm = disk_utils.validate_game_dir(preferred, create=False)
            lines.append(
                f"首选目录创建/写入预检：{'通过' if precheck_ok else '需安装时确认'}：{precheck_msg}"
            )
        else:
            fallback = disk_utils.fallback_dedicated_dir()
            lines.append(f"首选目录不可直接使用：{reason}")
            lines.append(f"安装回退目录：{fallback}")
            fallback_ok, fallback_msg, _norm = disk_utils.validate_game_dir(fallback, create=False)
            lines.append(
                f"回退目录创建/写入预检：{'通过' if fallback_ok else '需安装时确认'}：{fallback_msg}"
            )

        saved = str((cfg.get("download") or {}).get("install_game_dir") or "").strip()
        lines.append(
            f"配置持久化游戏目录：{saved or '未保存（首次安装使用默认专属目录）'}"
        )
    except Exception as exc:  # noqa: BLE001
        lines.append(f"专属目录诊断失败：{type(exc).__name__}: {exc}")
    return lines


def _empty_cache_hint(count: int, what: str) -> str:
    """缓存为空时给出“首次联网后自动下载”的说明，避免误判为故障。"""
    if count > 0:
        return "已缓存"
    return f"当前为空属正常：首次打开启动器/首次联网后自动下载{what}"


def _ui18_material_lines() -> list[str]:
    """检查 NOTICE、运行时图标缓存和当前游戏目录内的本机素材；不声称素材已内置。"""
    lines: list[str] = []
    try:
        from . import mc_icons, resource_browser

        project_root = cfg_mod.project_root()
        notice_path = os.path.join(project_root, "NOTICE_素材来源_UI18.md")
        lines.append(
            f"NOTICE 素材来源文件：{'存在' if os.path.isfile(notice_path) else '缺失'}：{notice_path}"
        )

        official_cache = mc_icons.official_icon_cache_dir()
        official_count = (
            len(glob.glob(os.path.join(official_cache, "*")))
            if os.path.isdir(official_cache)
            else 0
        )
        lines.append(
            f"官方图标运行时缓存：{official_cache}（{official_count} 个条目；"
            f"{_empty_cache_hint(official_count, '官方图标')}；官方图标未内置进 zip）"
        )

        resource_cache = resource_browser.ICON_CACHE_DIR
        resource_count = (
            len(glob.glob(os.path.join(resource_cache, "*")))
            if os.path.isdir(resource_cache)
            else 0
        )
        lines.append(
            f"资源图标运行时缓存：{resource_cache}（{resource_count} 个条目；"
            f"{_empty_cache_hint(resource_count, '第三方项目图标')}；第三方项目图标未内置）"
        )

        cfg = cfg_mod.load_config()
        game_dir = cfg_mod.instance_game_dir(cfg)
        lines.append(f"当前解析游戏目录：{game_dir}")
        lines.append(
            "当前目录 assets/versions："
            f"{'存在' if os.path.isdir(os.path.join(game_dir, 'assets')) else '不存在'} / "
            f"{'存在' if os.path.isdir(os.path.join(game_dir, 'versions')) else '不存在'}"
        )
        grass_ref = mc_icons.find_version_texture_ref(
            game_dir, "minecraft/textures/block/grass_block_top.png"
        )
        lines.append(
            "当前目录草方块贴图："
            + (grass_ref or "未找到（安装游戏后可读取；运行时官方缓存兜底）")
        )

        # 原版（无加载器）图标实际来源：本机贴图 / 官方运行时缓存 / 泥土像素占位。
        try:
            from . import loader_icons

            lines.append(
                f"原版加载器图标来源：{loader_icons.vanilla_icon_source_label(game_dir)}"
            )
        except Exception as exc:  # noqa: BLE001
            lines.append(f"原版加载器图标来源：检查失败（{type(exc).__name__}: {exc}）")

        if sys.platform.startswith("win"):
            appdata = os.environ.get("APPDATA")
            default_minecraft = os.path.join(appdata, ".minecraft") if appdata else ""
        else:
            default_minecraft = os.path.expanduser("~/.minecraft")
        if default_minecraft and os.path.isdir(default_minecraft):
            default_grass = mc_icons.find_version_texture_ref(
                default_minecraft, "minecraft/textures/block/grass_block_top.png"
            )
            lines.append(
                f"系统默认 .minecraft 素材探测：{default_minecraft}（仅读取素材，不作为本启动器安装目录）；"
                f"草方块：{'找到' if default_grass else '未找到'}"
            )
        else:
            lines.append("系统默认 .minecraft：未发现（不影响本启动器专属目录安装）")
    except Exception as exc:  # noqa: BLE001
        lines.append(f"素材层诊断失败：{type(exc).__name__}: {exc}")
    return lines


def _ui18_download_center_lines() -> list[str]:
    """确认下载中心模块和五个阶段分组可导入；不发起网络下载。"""
    try:
        from . import gui

        group_labels = "、".join(label for _key, label, _desc in gui.DOWNLOAD_STAGE_GROUPS)
        return [
            f"下载中心模块：可导入；阶段分组 {len(gui.DOWNLOAD_STAGE_GROUPS)} 个：{group_labels}",
            "下载中心交互：左下角草方块入口、底部紧凑任务条、展开详情抽屉由 GUI 运行时渲染",
        ]
    except Exception as exc:  # noqa: BLE001
        return [f"下载中心模块诊断失败：{type(exc).__name__}: {exc}"]


def _ui18_resource_browser_lines() -> list[str]:
    """确认资源浏览器分类和在线数据源声明；不发起搜索请求。"""
    try:
        from . import resource_browser

        online_labels = [
            resource_browser.CATEGORY_LABELS[key]
            for key in resource_browser.CATEGORY_ORDER
            if resource_browser.CATEGORY_META.get(key, {}).get("online")
        ]
        return [
            f"资源浏览器：{len(resource_browser.CATEGORY_ORDER)} 个分类；"
            f"在线分类 {len(online_labels)} 个：{'、'.join(online_labels)}",
            "资源图标：运行时缓存到 cache/resource_icons，不内置第三方项目图标",
        ]
    except Exception as exc:  # noqa: BLE001
        return [f"资源浏览器诊断失败：{type(exc).__name__}: {exc}"]


def _ui18_theme_lines() -> list[str]:
    """报告 UI18 默认主题、背景、渲染模式和窗口配置。"""
    try:
        cfg = cfg_mod.load_config()
        ui = cfg.get("ui", {}) or {}
        return [
            f"UI18 主题：{ui.get('theme', '未设置')}；默认背景：{ui.get('background_preset', '未设置')}；"
            f"渲染模式：{ui.get('render_mode', '未设置')}",
            f"窗口配置：{ui.get('window_width', '未设置')}x{ui.get('window_height', '未设置')}；"
            f"自定义背景：{'已设置' if ui.get('background_image') else '未设置'}",
        ]
    except Exception as exc:  # noqa: BLE001
        return [f"主题配置诊断失败：{type(exc).__name__}: {exc}"]


def _ui18_render_pipeline_lines() -> list[str]:
    """UI18.1.2：渲染管线是否启用帧调度、是否还有 Motion 驱动的全量重绘。"""
    lines = ["", "【UI18.1.2 渲染管线】"]
    try:
        from . import render_pipeline as rp_mod

        mode = (cfg_mod.load_config().get("ui", {}) or {}).get("render_mode", "")
        behavior = rp_mod.mode_behavior(mode)
        lines.append(
            f"帧调度：已启用（RenderPipeline 单一定时器合并窗口 {behavior['coalesce_ms']}ms；"
            "切页/状态变更/日志/滚动都只标脏，不直接绘制）"
        )
        lines.append(
            "Motion 驱动的全量重绘：否（源码无 <Motion> 绑定；<Enter> 仅用于 tooltip 悬停）"
        )
        lines.append(
            f"分层：背景层 / 内容层 / 覆盖层；当前模式 {rp_mod.normalize_mode(mode)}"
            f"（分层={behavior['layered']}，切页整屏重绘={behavior['full_redraw_on_switch']}，"
            f"绘制背景={behavior['draw_background']}）"
        )
        lines.append(
            "双缓冲：背景层离屏 PhotoImage 一次性贴到 Canvas；控件层按帧单次提交"
            "（Tk 无法把控件树整体栅格化，这是等价做法）"
        )
        lines.append(
            "图片引用：ImageRefCache 常驻强引用，切页不重建 PhotoImage；"
            "运行时命中/未命中见 logs 的“渲染帧”“切页一致性”"
        )
    except Exception as exc:  # noqa: BLE001
        lines.append(f"渲染管线信息读取失败：{type(exc).__name__}: {exc}")
    return lines


def render_environment_report() -> str:
    """供 `python main.py --check` 使用：不启动主窗口，只短暂创建 Tk 根窗口采集。"""
    lines = ["", "【UI17 渲染诊断】"]
    try:
        import tkinter as tk

        root = tk.Tk()
        root.withdraw()
        try:
            lines.append(f"Tk 版本：{tk.TkVersion} / patchlevel {root.tk.call('info', 'patchlevel')}")
            lines.append(f"Tk 缩放：{float(root.tk.call('tk', 'scaling')):.3f}")
            lines.append(f"屏幕：{root.winfo_screenwidth()}x{root.winfo_screenheight()}；DPI：{root.winfo_fpixels('1i'):.1f}")
            try:
                import tkinter.font as tkfont

                default_font = tkfont.nametofont("TkDefaultFont")
                lines.append(
                    f"Tk 默认字体：{default_font.actual('family')} {default_font.actual('size')}pt"
                )
            except Exception:  # noqa: BLE001
                pass
            try:
                ui_cfg = cfg_mod.load_config().get("ui", {}) or {}
                win_w = max(1080, min(1240, int(ui_cfg.get("window_width", 1180))))
                win_h = max(680, min(780, int(ui_cfg.get("window_height", 720))))
                screen_w = int(root.winfo_screenwidth())
                screen_h = int(root.winfo_screenheight())
                fits = win_w <= screen_w and win_h <= screen_h
                lines.append(
                    f"配置窗口尺寸：{win_w}x{win_h}；当前屏幕：{screen_w}x{screen_h}；"
                    f"Tk 报告可容纳：{'是' if fits else '否'}（Windows 缩放后的物理占用以实机为准）"
                )
            except Exception:  # noqa: BLE001
                pass
        finally:
            root.destroy()
    except Exception as exc:
        lines.append(f"Tk 渲染环境采集失败：{type(exc).__name__}: {exc}")
    try:
        import PIL

        lines.append(f"Pillow：{getattr(PIL, '__version__', 'unknown')}")
    except Exception:
        lines.append("Pillow：未安装（可选，不影响核心启动）")
    try:
        import tkinterdnd2

        lines.append(f"tkinterdnd2：{getattr(tkinterdnd2, '__version__', 'installed')}")
    except Exception:
        lines.append("tkinterdnd2：未安装（拖拽导入不可用，仍可点击选择文件）")

    lines.append("")
    lines.append("【UI18 专属目录 / 素材 / 下载中心 / 资源浏览器】")
    lines.extend(_ui18_directory_lines())
    lines.extend(_ui18_material_lines())
    lines.extend(_ui18_download_center_lines())
    lines.extend(_ui18_resource_browser_lines())
    lines.extend(_ui18_theme_lines())
    lines.extend(_ui18_render_pipeline_lines())
    return "\n".join(lines)

QT_PROBE_MARKER = "MCQT_PROBE_JSON:"
QT_PROBE_TIMEOUT = 15

#: 探测代码在**子进程**里跑：本进程绝不构造 QGuiApplication。
#: 平台插件加载失败时 Qt 走 qFatal()/abort()，Python 的 try/except 抓不住，
#: 只能靠子进程隔离，把退出码和 stderr 带回父进程。
QT_PROBE_CODE = r"""
import json
info = {"ok": False}
try:
    import PySide6
    from PySide6 import QtCore
    try:
        from . import ui_deps

        info["pyside"] = ui_deps.installed_pyside_version()
    except Exception:  # noqa: BLE001
        info["pyside"] = str(getattr(PySide6, "__version__", ""))
    info["qt"] = QtCore.qVersion()
    info["plugin_path"] = QtCore.QLibraryInfo.path(QtCore.QLibraryInfo.LibraryPath.PluginsPath)
except BaseException as exc:
    info["stage"] = "import"
    info["error"] = "%s: %s" % (type(exc).__name__, exc)
    print("__MARK__" + json.dumps(info, ensure_ascii=False))
    raise SystemExit(3)
try:
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication([])
    info["platform"] = app.platformName() or ""
    screen = app.primaryScreen()
    if screen is not None:
        size = screen.size()
        info["screen"] = "%dx%d" % (size.width(), size.height())
        info["dpi"] = round(float(screen.logicalDotsPerInch()), 2)
        info["ratio"] = round(float(screen.devicePixelRatio()), 3)
        info["physical_dpi"] = round(float(screen.physicalDotsPerInch()), 2)
    info["ok"] = True
except BaseException as exc:
    info["stage"] = "platform"
    info["error"] = "%s: %s" % (type(exc).__name__, exc)
print("__MARK__" + json.dumps(info, ensure_ascii=False))
"""


def _pyside_meta() -> dict[str, Any]:
    """只 import 版本与路径，不构造 QGuiApplication（安全，不会 abort）。"""
    meta: dict[str, Any] = {"installed": False}
    try:
        import PySide6
        from PySide6 import QtCore

        meta["installed"] = True
        try:
            from . import ui_deps

            meta["pyside"] = ui_deps.installed_pyside_version() or "unknown"
        except Exception:  # noqa: BLE001
            meta["pyside"] = str(getattr(PySide6, "__version__", "unknown"))
        try:
            from . import ui_deps

            meta["pyside_support"] = ui_deps.pyside_version_support(meta["pyside"])
            meta["pyside_hint"] = ui_deps.pyside_version_hint(meta["pyside"])
            meta["pyside_range"] = (ui_deps.PYSIDE_MIN_VERSION,
                                    ui_deps.PYSIDE_MAX_EXCLUSIVE)
        except Exception:  # noqa: BLE001
            meta["pyside_support"] = "unknown"
        meta["qt"] = QtCore.qVersion()
        try:
            meta["plugin_path"] = QtCore.QLibraryInfo.path(QtCore.QLibraryInfo.LibraryPath.PluginsPath)
        except BaseException:  # noqa: BLE001
            meta["plugin_path"] = ""
    except BaseException as exc:  # noqa: BLE001 - 缺依赖或异常都不该让自检中断
        meta["error"] = f"{type(exc).__name__}: {exc}"
    return meta


def qt_platform_dirs() -> list[str]:
    """Qt 平台插件目录（PySide6 6.x 实际在 PySide6/Qt/plugins/platforms）。"""
    dirs: list[str] = []
    try:
        import PySide6

        base = os.path.dirname(os.path.abspath(PySide6.__file__))
        for cand in (
            os.path.join(base, "plugins", "platforms"),
            os.path.join(base, "Qt", "plugins", "platforms"),
        ):
            if os.path.isdir(cand) and cand not in dirs:
                dirs.append(cand)
    except BaseException:  # noqa: BLE001
        pass
    try:
        from PySide6 import QtCore

        extra = QtCore.QLibraryInfo.path(QtCore.QLibraryInfo.LibraryPath.PluginsPath)
        if extra:
            cand = os.path.join(extra, "platforms")
            if os.path.isdir(cand) and cand not in dirs:
                dirs.append(cand)
    except BaseException:  # noqa: BLE001
        pass
    return dirs


def qt_platform_plugin_files() -> list[str]:
    """平台插件文件清单（用来确认 qwindows.dll / libqxcb.so 是否存在）。"""
    names: list[str] = []
    for directory in qt_platform_dirs():
        try:
            for entry in sorted(os.listdir(directory)):
                if entry.lower().endswith((".dll", ".so", ".dylib")) and entry not in names:
                    names.append(entry)
        except OSError:
            continue
    return names


def probe_qt_platform(force_offscreen: bool = True, timeout: int = QT_PROBE_TIMEOUT,
                      use_env: bool = False) -> dict[str, Any]:
    """在子进程里探测 Qt 平台插件，返回三态结果。

    state: "missing"（没装 PySide6）/ "broken"（装了但平台插件初始化失败）/ "ok"（可用）。
    子进程 abort（退出码 134 等）不会影响调用方进程。
    """
    import subprocess

    env = os.environ.copy()
    if force_offscreen and not use_env:
        env["QT_QPA_PLATFORM"] = "offscreen"
    elif use_env and not env.get("QT_QPA_PLATFORM") and sys.platform != "darwin" and not (
        env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")
    ):
        # macOS 没有 DISPLAY 这个概念，但 cocoa 平台插件本来就是可用的
        env["QT_QPA_PLATFORM"] = "offscreen"
    code = QT_PROBE_CODE.replace("__MARK__", QT_PROBE_MARKER)
    result: dict[str, Any] = {
        "state": "broken",
        "returncode": None,
        "reason": "",
        "stderr_tail": "",
        "stdout": "",
        "plugins": qt_platform_plugin_files(),
        "platform_dirs": qt_platform_dirs(),
        "offscreen": bool(force_offscreen and not use_env),
    }
    try:
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired:
        result["reason"] = f"探测子进程超时（>{timeout}s），Qt 平台插件可能卡在初始化"
        result["returncode"] = "timeout"
        return result
    except BaseException as exc:  # noqa: BLE001
        result["reason"] = f"无法启动探测子进程：{type(exc).__name__}: {exc}"
        result["returncode"] = "spawn-failed"
        return result

    stdout = proc.stdout or ""
    stderr = proc.stderr or ""
    result["returncode"] = proc.returncode
    result["stdout"] = stdout
    result["stderr_tail"] = "".join(stderr.strip().splitlines(keepends=True)[-6:]).strip()

    payload: dict[str, Any] = {}
    for line in stdout.splitlines():
        if line.startswith(QT_PROBE_MARKER):
            try:
                payload = json.loads(line[len(QT_PROBE_MARKER):])
            except (TypeError, ValueError):
                payload = {}
    if payload:
        for key, value in payload.items():
            result.setdefault(key, value)
        result["payload"] = payload

    if proc.returncode == 0 and payload.get("ok"):
        result["state"] = "ok"
        return result

    if payload.get("stage") == "import":
        result["state"] = "missing"
        result["reason"] = f"导入 PySide6 失败：{payload.get('error', '未知错误')}"
        return result

    detail = payload.get("error") or ""
    tail = result["stderr_tail"]
    if "platform plugin" in tail.lower() or "xcb" in tail.lower() or "could not load" in tail.lower():
        reason = "Qt 平台插件初始化失败（abort，进程被 Qt 直接结束）"
    elif tail:
        reason = "Qt 子进程异常退出"
    else:
        reason = "Qt 子进程无输出退出（疑似平台插件初始化失败）"
    result["reason"] = reason + (f"；{detail}" if detail else "")
    result["state"] = "broken"
    return result


def qt_state_label(state: str) -> str:
    return {
        "missing": "未安装（PySide6 缺失）",
        "broken": "已安装，但平台插件初始化失败",
        "ok": "可用",
    }.get(state, f"未知（{state}）")


def qt_real_platform_probe(timeout: int = QT_PROBE_TIMEOUT) -> dict[str, Any] | None:
    """真实窗口平台探测（Windows 用 qwindows，Linux 有显示时用 xcb/wayland）。

    无显示环境返回 None（此时启动器本身也用 offscreen，谈不上“真实平台”）。
    """
    has_display = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    if not (sys.platform.startswith("win") or sys.platform == "darwin" or has_display):
        return None
    return probe_qt_platform(force_offscreen=False, use_env=True, timeout=timeout)


def _plugin_file_lines(plugins: list[str]) -> list[str]:
    lines = [f"平台插件文件：{'、'.join(plugins) if plugins else '无'}"]
    for wanted, label in (("qwindows.dll", "Windows"), ("libqcocoa.dylib", "macOS"),
                          ("libqxcb.so", "Linux X11"), ("libqoffscreen.so", "offscreen")):
        hit = any(name.lower() == wanted for name in plugins)
        lines.append(f"  - {label} 插件 {wanted}：{'存在' if hit else '不存在'}")
    if sys.platform.startswith("win") and not any(
        name.lower() == "qwindows.dll" for name in plugins
    ):
        lines.append("  ！Windows 上缺 qwindows.dll：PyInstaller 打包需收集 PySide6/Qt/plugins/platforms")
    return lines


def _probe_failure_lines(probe: dict[str, Any], label: str) -> list[str]:
    rc = probe.get("returncode")
    rc_text = f"退出码 {128 - rc}（信号 {-rc}）" if isinstance(rc, int) and rc < 0 else f"退出码 {rc}"
    lines = [f"{label}：{rc_text}；{probe.get('reason') or '未知原因'}"]
    tail = probe.get("stderr_tail") or ""
    if tail:
        lines.append("Qt 原始报错（最后几行）：")
        for row in tail.splitlines():
            lines.append(f"  {row.strip()}")
    return lines


def _ui_install_hint_lines() -> list[str]:
    """缺 PySide6 时的提示：r8.x 起 Qt 是唯一主线界面，所以这里如实说要补依赖。"""
    install = "双击「安装依赖.command」或执行 ./run.sh 装上即可。" if sys.platform == "darwin" \
        else "双击「安装界面依赖.bat」装上即可。"
    fallback = "macOS 上没有 Tk 回退（Python 一般不自带 tkinter）。" if sys.platform == "darwin" \
        else "旧 Tk 界面已停止迭代，仅作临时回退：run.bat --ui tk。"
    return [
        f"本版界面是 Qt（PySide6），缺 PySide6 就起不来；{install}",
        fallback,
        "自检仅做环境诊断，不会自动安装任何依赖。",
    ]


def runtime_location_report() -> str:
    """【运行环境定位】：程序目录、配置文件、迁移情况、当前主题、版本。

    用户机器上可能同时存在好几个同名解压目录（bc802706…、8a956a00…），
    这段就是让他一眼看出「我开的到底是哪一份、配置读的是哪个文件、主题为什么是这个」。
    """
    from launcher import branding

    lines = ["", "【运行环境定位】"]
    try:
        lines.append(f"版本：{branding.VERSION_LABEL}")
    except Exception:  # noqa: BLE001
        lines.append("版本：未知")
    try:
        lines.append(f"程序目录：{branding.program_dir()}")
    except Exception:  # noqa: BLE001
        lines.append("程序目录：未知")
    try:
        from launcher import config as cfg_mod

        cfg_path = cfg_mod.config_path()
        lines.append(f"配置文件：{cfg_path}")
        lines.append(f"配置文件存在：{'是' if __import__('os').path.isfile(cfg_path) else '否（首次运行会用默认值）'}")
        notes = list(getattr(cfg_mod, "MIGRATION_NOTES", []) or [])
        if notes:
            lines.append("本次配置迁移：")
            for note in notes:
                lines.append(f"  - {note}")
        else:
            lines.append("本次配置迁移：无")
        cfg = cfg_mod.load_config()
        theme = str((cfg.get("appearance") or {}).get("theme") or "bright")
        lines.append(f"当前主题：{theme}")
    except Exception as exc:  # noqa: BLE001
        lines.append(f"配置读取失败：{type(exc).__name__}: {exc}")
    try:
        import subprocess
        import sys

        out = subprocess.run(
            [sys.executable, "-c",
             "from launcher import ui_deps; "
             "import sys; sys.stdout.write(ui_deps.installed_pyside_version() or '?')"],
            capture_output=True, text=True, timeout=30,
        )
        lines.append(f"PySide6（本解释器）：{out.stdout.strip() or '未安装'}")
    except Exception:  # noqa: BLE001
        lines.append("PySide6（本解释器）：检测失败")
    lines.append("说明：程序目录与上面这份配置文件路径，就是当前真正在跑的那一份；"
                 "如果和你以为的文件夹不一样，说明你打开的是另一个解压目录。")
    return "\n".join(lines)


QT_VIEW_STATUS_LINE = (
    "界面完成度（r9.6）：界面只有 Qt 一套主线，五个一级页面全是真实页面，没有占位页 —— "
    "首页/启动（账户列表 + 启动 + 版本设置 + 崩溃分析）、游戏版本下载（左栏游戏版本/社区资源分组 + "
    "分组折叠 + 点安装弹「选加载器 + 选目录」+ 页内安装进度 + 下载中心）、"
    "资源下载（分类检索 → 点条目弹版本框 → 前置提示 → 安装）、外观（配色/背景图/遮罩/卡片底色/背景音乐设置）、设置。"
    + ("双击 Qingyao.app 或 启动.command 直接进 Qt 界面" if sys.platform == "darwin"
       else "双击 run.bat 直接进 Qt 界面")
    + "，右下角会标当前构建（如 r9.6 · 构建哈希）。"
)


def parse_version_safe(text) -> tuple[int, ...]:
    """本地兜底解析（diagnostics 不 import 第三方），用于和 6.10 这类阈值比较。"""
    parts: list[int] = []
    for chunk in str(text or "").split("."):
        digits = ""
        for ch in chunk:
            if ch.isdigit():
                digits += ch
            else:
                break
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts)


def _qt_environment_report_body() -> str:
    """`python main.py --check` 的 Qt 环境段。

    关键约束：**本进程绝不构造 QGuiApplication**——平台插件加载失败时 Qt 会
    qFatal()/abort()，`except Exception` 抓不住，整个自检会被静默杀掉。
    所有需要 Qt 对象的采集都放到子进程（probe_qt_platform）。
    """
    lines = ["", "【UI19 Qt 环境】"]
    meta = _pyside_meta()
    if not meta.get("installed"):
        from . import ui_deps

        lines.append(f"Qt 界面状态：{qt_state_label('missing')}")
        lines.append(f"导入错误：{meta.get('error', '未知')}")
        lines.append(f"依赖要求：PySide6 >={ui_deps.PYSIDE_MIN_VERSION},<{ui_deps.PYSIDE_MAX_EXCLUSIVE}"
                     f"（Python 3.10–3.14 通用；不要用 6.8.x，它的 Requires-Python 是 <3.14）")
        lines.append(f"当前解释器 Python：{platform.python_version()}")
        lines.extend(_ui_install_hint_lines())
        lines.append("如确需 Qt 可选界面，可运行：python -m pip install -r requirements-ui.txt"
                     "（或双击「安装界面依赖.bat」）")
        lines.append("macOS 上没有 Tk 兜底；装好 PySide6 后重新打开即可" if sys.platform == "darwin"
                     else "应急兜底：run.bat --ui tk（缺依赖时临时用，不是主线）")
        return "\n".join(lines)

    lines.append(f"PySide6：{meta.get('pyside', 'unknown')}；Qt：{meta.get('qt', 'unknown')}")
    support = str(meta.get("pyside_support") or "unknown")
    _range = meta.get("pyside_range") or ("6.11.3", "6.13")
    lines.append(f"版本区间：{_range[0]} ≤ PySide6 < {_range[1]}；"
                 f"当前判定：{'在区间内' if support == 'ok' else ('偏旧' if support == 'too_old' else ('偏新（未验证）' if support == 'too_new' else '无法解析'))}")
    if support == "too_old":
        lines.append(f"  ！建议升级：python -m pip install -U -r requirements-ui.txt"
                     f"（{meta.get('pyside_hint')}）")
    elif support == "too_new":
        lines.append(f"  ！{meta.get('pyside_hint')}")
    if support == "too_old" and parse_version_safe(meta.get("pyside")) < (6, 10):
        lines.append("  ！低于 6.10 的 PySide6 已不在验证范围，Qt 界面可能出现样式/API 差异，请先升级。")
    if meta.get("plugin_path"):
        lines.append(f"Qt 插件根目录：{meta['plugin_path']}")
    dirs = qt_platform_dirs()
    if dirs:
        for directory in dirs:
            lines.append(f"平台插件目录：{directory}")
    else:
        lines.append("平台插件目录：未找到（打包时 Qt 插件可能没被收集）")
    plugins = qt_platform_plugin_files()
    lines.extend(_plugin_file_lines(plugins))
    lines.append("说明：本段用子进程探测；Qt 平台插件初始化失败时 Qt 会 abort，"
                 "子进程隔离保证自检不中断")

    offscreen = probe_qt_platform(force_offscreen=True)
    real = qt_real_platform_probe()

    if offscreen["state"] != "ok":
        lines.append(f"Qt 界面状态：{qt_state_label(offscreen['state'])}")
        lines.extend(_probe_failure_lines(offscreen, "offscreen 探测"))
        if offscreen["state"] == "missing":
            lines.extend(_ui_install_hint_lines())
            lines.append("如确需 Qt 可选界面，可运行：python -m pip install -r requirements-ui.txt"
                         "（或双击「安装界面依赖.bat」）")
        lines.append("常见处理：")
        lines.append("  - 缺系统库（Linux）：apt install libxcb-cursor0 libxkbcommon-x11-0")
        lines.append("  - 装了多个 Qt / 环境变量冲突：清掉 QT_PLUGIN_PATH、QT_QPA_PLATFORM 后重试")
        lines.append("  - 打包版缺插件：确认 dist 下有 PySide6/Qt/plugins/platforms/qwindows.dll")
        lines.append("macOS 上没有 Tk 兜底；装好 PySide6 后重新打开即可" if sys.platform == "darwin"
                     else "应急兜底：run.bat --ui tk（缺依赖时临时用，不是主线）")
        return "\n".join(lines)

    if real is not None and real["state"] != "ok":
        lines.append("Qt 界面状态：已安装，平台插件初始化失败（真实窗口无法创建）")
        lines.extend(_probe_failure_lines(real, "真实平台探测"))
        lines.append("启动器行为：main.py 启动时用同样的子进程预检，失败会自动回退 Tk 界面并打印原因")
        lines.append("常见处理：")
        lines.append("  - Linux 缺 xcb-cursor：apt install libxcb-cursor0 libxkbcommon-x11-0")
        lines.append("  - 远程桌面/无显示会话：先 set QT_QPA_PLATFORM=offscreen 验证，再到本机桌面运行")
        lines.append("  - 打包版缺插件：确认 dist 下有 PySide6/Qt/plugins/platforms/qwindows.dll")
        lines.append("macOS 上没有 Tk 兜底；装好 PySide6 后重新打开即可" if sys.platform == "darwin"
                     else "应急兜底：run.bat --ui tk（缺依赖时临时用，不是主线）")
        return "\n".join(lines)

    lines.append("Qt 界面状态：可用")
    lines.append(f"offscreen 探测：退出码 {offscreen['returncode']}，平台插件 {offscreen.get('platform') or '未加载'}")
    if real is None:
        lines.append("真实平台探测：跳过（当前会话没有图形显示，启动器自身也用 offscreen）")
    else:
        lines.append(f"真实平台探测：退出码 {real['returncode']}，平台插件 {real.get('platform') or '未加载'}")
    active = real or offscreen
    if active.get("screen"):
        lines.append(
            f"屏幕：{active['screen']}；逻辑 DPI {active.get('dpi', 0):.1f}；"
            f"设备像素比 {active.get('ratio', 0):.3f}；物理 DPI {active.get('physical_dpi', 0):.1f}"
        )
    lines.append(
        f"渲染后端：Qt {meta.get('qt', '')} / 平台 {active.get('platform') or 'offscreen'}"
        "（Qt6 默认 RHI：Windows 用 Direct3D，失败回退 OpenGL / 软件渲染）"
    )
    try:
        from .ui_qt import theme as _theme

        try:
            from . import config as _cfg_mod

            _cfg = _cfg_mod.load_config()
        except Exception:  # noqa: BLE001
            _cfg = {}
        _name = str(((_cfg.get("appearance") or {}).get("theme")) or _theme.DEFAULT_THEME)
        _pal = _theme.palette(_name)
        lines.append(
            f"QSS 主题：{_theme.THEME_LABELS.get(_name, _name)}"
            f"（底色 {_pal['base']} + 强调色 {_pal['accent']}，launcher/ui_qt/theme.py）"
        )
    except Exception:  # noqa: BLE001
        lines.append("QSS 主题：读取失败（launcher/ui_qt/theme.py 不可用）")
    lines.append("说明：自检可用只代表依赖与插件齐备；真实窗口观感、DPI 清晰度仍需实机确认")
    return "\n".join(lines)

def qt_environment_report() -> str:
    """对外入口：在每一份 Qt 环境报告末尾统一补一条「界面完成度」说明。

    为什么必须统一补：r8.0 起五页都已是真页，这条说明要如实写清「不是占位页了」。
    以前自检只说「可用/不可用」，容易让人以为这就是完整的新界面。
    """
    body = _qt_environment_report_body()
    return body.rstrip() + "\n" + QT_VIEW_STATUS_LINE

