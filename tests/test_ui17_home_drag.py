import os
import sys
import time
import tempfile
import tkinter as tk
import zipfile
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import launcher.gui as g  # noqa: E402
import launcher.config as cfg_mod  # noqa: E402
import launcher.resource_drag as rd  # noqa: E402

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


def pump(root: tk.Tk, seconds: float = 0.25) -> None:
    end = time.time() + seconds
    while time.time() < end:
        root.update_idletasks()
        root.update()
        time.sleep(0.012)


def walk(widget: tk.Widget):
    yield widget
    try:
        children = widget.winfo_children()
    except Exception:
        return
    for child in children:
        yield from walk(child)


def widget_visible(widget: tk.Widget, min_size: int = 1) -> bool:
    try:
        return bool(widget.winfo_ismapped()) and widget.winfo_width() > min_size and widget.winfo_height() > min_size
    except Exception:
        return False


# ---------------- 纯逻辑：拖放解析与分类 ----------------
parsed = rd.parse_drop_data('{/tmp/a.jar} /tmp/b.zip')
check(parsed == ["/tmp/a.jar", "/tmp/b.zip"], "parse_drop_data 支持 Tk 花括号与多文件")
check(rd.is_url("https://example.com/mod.jar"), "http(s) 链接识别为 URL")
check(not rd.is_url("C:\\\\tmp\\\\mod.jar"), "本地路径不识别为 URL")

with tempfile.TemporaryDirectory(prefix="ui17-drag-") as td:
    jar = os.path.join(td, "mod.jar")
    plain_zip = os.path.join(td, "plain-mod.zip")
    modpack_zip = os.path.join(td, "modpack.zip")
    mrpack = os.path.join(td, "pack.mrpack")
    txt = os.path.join(td, "note.txt")
    for path in (jar, plain_zip, modpack_zip, mrpack, txt):
        with open(path, "wb") as f:
            f.write(b"placeholder")
    with zipfile.ZipFile(modpack_zip, "w") as zf:
        zf.writestr("modrinth.index.json", '{"name":"test"}')
    with zipfile.ZipFile(plain_zip, "w") as zf:
        zf.writestr("mods/inner-mod.jar", b"PK\x03\x04inner-fake-jar")
        zf.writestr("readme.txt", "inner jar test")

    check(rd.classify_path(jar) == "mod", "jar 分类为模组")
    check(rd.classify_path(mrpack) == "modpack", "mrpack 分类为整合包")
    check(rd.classify_path(modpack_zip) == "modpack", "含 modrinth.index.json 的 zip 分类为整合包")
    check(rd.classify_path(plain_zip) == "mod_zip_candidate", "普通 zip 分类为模组压缩包候选")
    check(rd.classify_path(txt) == "unsupported", "txt 分类为不支持类型")
    check(rd.classify_path("https://example.com/a") == "url", "URL 分类")
    check(rd.classify_path(os.path.join(td, "missing.jar")) == "missing", "缺失文件分类")

    items, routed, unsupported = rd.mod_items_from_paths([jar, plain_zip, modpack_zip, mrpack, txt, "https://x/y.jar"])
    item_paths = {os.path.abspath(i["path"]) for i in items}
    check(os.path.abspath(jar) in item_paths, "模组 jar 进入安装条目")
    check(os.path.abspath(plain_zip) in item_paths, "普通模组 zip 进入候选条目")
    check(os.path.abspath(modpack_zip) in routed and os.path.abspath(mrpack) in routed, "整合包进入路由列表")
    check(len(unsupported) == 2, "不支持文件与 URL 进入 unsupported 列表")

    game_dir = os.path.join(td, "instance")
    report = rd.install_mod_items(items[:2], game_dir)
    installed = os.path.join(game_dir, "mods", "mod.jar")
    check(os.path.isfile(installed), "模组 jar 复制到目标实例 mods 目录")
    check(len(report["imported"]) == 2 and not report["failed"], "模组安装报告成功且无失败项")
    check("成功 2 个" in rd.report_summary(report), "安装摘要包含成功数量")

    try:
        rd.install_mod_items([], game_dir)
        check(False, "空模组条目应报错")
    except ValueError:
        check(True, "空模组条目拒绝安装")
    try:
        rd.install_mod_items(items[:1], "")
        check(False, "空目标目录应报错")
    except ValueError:
        check(True, "空目标目录拒绝安装")

# ---------------- GUI：首页状态、布局、切页、渲染模式 ----------------
tmp_cfg = tempfile.mkdtemp(prefix="ui17-home-config-")
cfg_mod.config_path = lambda: os.path.join(tmp_cfg, "config.json")
g.cfg_mod.save_config = lambda cfg, path=None: None
message_calls = []
g.messagebox.showinfo = lambda *a, **k: message_calls.append(("info", a))
g.messagebox.showwarning = lambda *a, **k: message_calls.append(("warning", a))
g.messagebox.showerror = lambda *a, **k: message_calls.append(("error", a))
g.messagebox.askyesno = lambda *a, **k: True

root = tk.Tk()
root.geometry("1180x720+80+60")
app = g.LauncherApp(root)
pump(root, 1.0)

check(str(app.launch_btn.cget("state")) == "normal", "未启动时主启动按钮可用")
check(str(app.stop_btn.cget("state")) == "disabled", "未启动时停止按钮禁用")
for name in ["launch_btn", "stop_btn", "home_avatar_canvas", "home_account_detail", "home_version_var", "home_loader_var", "home_diag_var"]:
    value = getattr(app, name, None)
    if hasattr(value, "winfo_class"):
        check(widget_visible(value), f"首页关键控件可见且非零尺寸：{name}")
    else:
        check(value is not None, f"首页关键变量存在：{name}")

version_buttons = [w for w in walk(app.page_inners["home"]) if getattr(w, "winfo_class", lambda: "")() == "TButton" and "版本选择" in str(w.cget("text") or "")]
settings_buttons = [w for w in walk(app.page_inners["home"]) if getattr(w, "winfo_class", lambda: "")() == "TButton" and "版本设置" in str(w.cget("text") or "")]
check(bool(version_buttons and widget_visible(version_buttons[0])), "版本选择入口可见")
check(bool(settings_buttons and widget_visible(settings_buttons[0])), "版本设置入口可见")

app._sync_launch_buttons(running=True)
check(str(app.launch_btn.cget("state")) == "disabled", "运行中启动按钮禁用")
check(str(app.stop_btn.cget("state")) == "normal", "运行中停止按钮可用")
app._sync_launch_buttons(running=False)
check(str(app.launch_btn.cget("state")) == "normal" and str(app.stop_btn.cget("state")) == "disabled", "停止后按钮状态恢复")

app._show_page("versions")
pump(root, 0.25)
app._show_page("home")
pump(root, 0.35)
check(app.current_page == "home" and widget_visible(app.launch_btn), "切走再切回首页后启动按钮仍可见")
check(widget_visible(app.home_account_detail), "切走再切回首页后账户区仍可见")

root.geometry("1180x720+80+60")
app._force_page_redraw("home")
pump(root, 0.25)
check(widget_visible(app.launch_btn) and widget_visible(app.home_avatar_canvas), "窗口几何同步后首页关键控件仍可见")

for mode in ("compatibility", "performance", "light_list", "standard"):
    app.render_mode_var.set(mode)
    app._on_render_mode_change()
    pump(root, 0.35)
    check(app.render_mode == mode, f"渲染模式切换生效：{mode}")
    check(widget_visible(app.launch_btn) and str(app.launch_btn.cget("state")) == "normal", f"{mode} 模式重建首页后启动按钮正常")
    check(str(app.stop_btn.cget("state")) == "disabled", f"{mode} 模式重建首页后停止按钮禁用")

app._set_page_bg_image("home", None)
app.cfg.setdefault("ui", {})["background_mode"] = "none"
app._apply_bg_to_page("home")
pump(root, 0.2)
check(widget_visible(app.home_right_frame), "无背景图时右侧状态卡仍可见")

original_summary = app._update_home_summary
app._update_home_summary = lambda: (_ for _ in ()).throw(RuntimeError("mock summary failure"))
app._refresh_home_page()
pump(root, 0.15)
check("首页刷新失败" in app.home_diag_var.get(), "首页刷新异常时显示中文失败提示而不是空白")
app._update_home_summary = original_summary
app._refresh_home_page()
pump(root, 0.2)
check("首页就绪" in app.home_diag_var.get(), "恢复后首页诊断行重新显示就绪状态")

app._rebuild_home_page("ui17_test")
pump(root, 0.4)
check(widget_visible(app.launch_btn) and str(app.stop_btn.cget("state")) == "disabled", "首页重建后按钮状态正确")

try:
    from PIL import ImageGrab
    log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
    os.makedirs(log_dir, exist_ok=True)
    shot = os.path.join(log_dir, "ui17-home-regression.png")
    ImageGrab.grab().save(shot)
    check(os.path.isfile(shot) and os.path.getsize(shot) > 10000, f"首页回归截图已保存：{shot}")
except Exception as exc:
    check(False, f"首页回归截图失败：{type(exc).__name__}: {exc}")

# ---------------- GUI：模组/整合包拖拽处理 ----------------
with tempfile.TemporaryDirectory(prefix="ui17-gui-drag-") as td:
    game_dir = os.path.join(td, "instance")
    os.makedirs(game_dir, exist_ok=True)
    jar = os.path.join(td, "gui-mod.jar")
    mrpack = os.path.join(td, "gui-pack.mrpack")
    txt = os.path.join(td, "bad.txt")
    for path in (jar, mrpack, txt):
        with open(path, "wb") as f:
            f.write(b"placeholder")

    refresh_calls = []
    app.refresh_local = lambda: refresh_calls.append("local")
    app.refresh_resources = lambda: refresh_calls.append("resources")
    app._current_game_dir = lambda: game_dir
    message_calls.clear()
    app._handle_mod_drop_paths([jar])
    pump(root, 0.15)
    check(os.path.isfile(os.path.join(game_dir, "mods", "gui-mod.jar")), "GUI 模组拖入后复制到当前实例 mods 目录")
    check("local" in refresh_calls and "resources" in refresh_calls, "模组安装后刷新本地列表与资源页")
    check(any(kind == "info" for kind, _ in message_calls), "模组安装完成显示中文结果")

    message_calls.clear()
    app._handle_mod_drop_paths([txt])
    check(any(kind == "warning" and "不支持的文件类型" in str(args) for kind, args in message_calls), "不支持类型显示中文警告")

    message_calls.clear()
    app._handle_mod_drop_paths(["https://example.com/mod.jar"])
    check(any(kind == "info" and "http(s) 链接" in str(args) for kind, args in message_calls), "URL 拖入显示暂不直接下载提示")

    modpack_calls = []
    app.on_import_modpack = lambda path=None: modpack_calls.append(path)
    app._handle_modpack_drop_paths([mrpack])
    check(modpack_calls == [mrpack], "整合包拖入复用现有 on_import_modpack 链路")

    message_calls.clear()
    app._handle_modpack_drop_paths([os.path.join(td, "missing.mrpack")])
    check(any(kind == "error" and "文件不存在" in str(args) for kind, args in message_calls), "缺失整合包路径显示错误")

    game_dir2 = os.path.join(td, "instance2")
    app._current_game_dir = lambda: ""
    app._ask_import_target = lambda name: (game_dir2, {"id": "instance2"})
    app._handle_mod_drop_paths([jar])
    check(os.path.isfile(os.path.join(game_dir2, "mods", "gui-mod.jar")), "目标实例无效时走最小目标选择并安装到新目录")

# tkinterdnd2 不可用分支：保留点击选择提示
app._dnd_available = lambda: False
drop_label = tk.Label(root, text="before")
app._enable_drop_zone(drop_label, kind="mods", fallback_text="拖拽不可用：请点击选择")
check("拖拽不可用" in drop_label.cget("text"), "tkinterdnd2 不可用时显示点击选择兜底文案")

# tkinterdnd2 可用分支：用假模块验证注册与悬停反馈路径，不依赖真实 Windows 拖放
import sys as _sys
import types as _types
fake_dnd = _types.ModuleType("tkinterdnd2")
fake_dnd.DND_FILES = "DND_FILES"
class _FakeTkinterDnD:
    @staticmethod
    def _require(_root):
        tk.Widget.drop_target_register = lambda self, *a, **k: None
        tk.Widget.dnd_bind = lambda self, *a, **k: None
fake_dnd.TkinterDnD = _FakeTkinterDnD
_sys.modules["tkinterdnd2"] = fake_dnd
try:
    app._dnd_available = lambda: True
    drop_label2 = tk.Label(root, text="before")
    app._enable_drop_zone(drop_label2, kind="mods", enabled_text="已启用拖拽")
    check("已启用拖拽" in drop_label2.cget("text"), "tkinterdnd2 可用时注册 Drop 目标并显示拖入提示")
    app._set_drop_highlight(drop_label2, True)
    check(str(drop_label2.cget("bg")).lower() == "#d8efe5", "拖入悬停显示高亮底色")
    app._set_drop_highlight(drop_label2, False)
    check(str(drop_label2.cget("bg")).lower() != "#d8efe5", "拖出后恢复底色")
finally:
    _sys.modules.pop("tkinterdnd2", None)

# 事件入口解析：不依赖真实 OS 拖放，直接构造 event.data
event = SimpleNamespace(data='{C:\\\\tmp\\\\event-mod.jar}')
app._current_game_dir = lambda: game_dir
app._handle_mod_drop_paths = lambda paths: event_paths.append(paths)
event_paths = []
app._on_drop_files(event, "mods")
check(bool(event_paths) and len(event_paths[0]) == 1 and event_paths[0][0].endswith("event-mod.jar"), "_on_drop_files 解析 event.data 并分流到模组处理")

root.destroy()

if FAILURES:
    print(f"\nUI17_HOME_DRAG_FAILED: {len(FAILURES)} failures")
    for msg in FAILURES:
        print(" -", msg)
    raise SystemExit(1)
print("\nUI17_HOME_DRAG_ALL_PASSED")
