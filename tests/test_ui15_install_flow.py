import os
import sys
import tempfile
import time
import tkinter as tk
from tkinter import ttk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import launcher.gui as g  # noqa: E402
import launcher.config as cfg_mod  # noqa: E402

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
        time.sleep(0.015)


def walk_widgets(widget: tk.Widget):
    yield widget
    try:
        children = widget.winfo_children()
    except Exception:
        return
    for child in children:
        yield from walk_widgets(child)


def toplevels(root: tk.Tk) -> list[tk.Toplevel]:
    return [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]


def find_toplevel(root: tk.Tk, title_part: str) -> tk.Toplevel | None:
    for dlg in toplevels(root):
        try:
            if title_part in dlg.title():
                return dlg
        except tk.TclError:
            pass
    return None


def find_button(widget: tk.Widget, text: str) -> ttk.Button | None:
    for w in walk_widgets(widget):
        try:
            if w.winfo_class() in ("TButton", "Button") and str(w.cget("text") or "") == text:
                return w
        except tk.TclError:
            pass
    return None


def find_loader_button(loader_dlg: tk.Toplevel, loader_name: str) -> ttk.Button | None:
    for w in walk_widgets(loader_dlg):
        try:
            if w.winfo_class() not in ("TButton", "Button") or str(w.cget("text") or "") != "安装":
                continue
            parent = w.master
            texts = []
            for child in walk_widgets(parent):
                try:
                    texts.append(str(child.cget("text") or ""))
                except tk.TclError:
                    pass
            if any(loader_name in text for text in texts):
                return w
        except tk.TclError:
            pass
    return None


def find_combobox(widget: tk.Widget) -> ttk.Combobox | None:
    for w in walk_widgets(widget):
        try:
            if w.winfo_class() == "TCombobox":
                return w
        except tk.TclError:
            pass
    return None


# 不污染工程 config.json；消息框静默。
cfg_mod.save_config = lambda cfg, path=None: None
g.cfg_mod.save_config = cfg_mod.save_config
g.messagebox.showinfo = lambda *a, **k: None
g.messagebox.showwarning = lambda *a, **k: None
g.messagebox.showerror = lambda *a, **k: None
g.messagebox.askyesno = lambda *a, **k: True

root = tk.Tk()
app = g.LauncherApp(root)
pump(root, 0.8)

tmp = tempfile.mkdtemp(prefix="mc-ui15-flow-")
app.cfg["download"] = {"install_game_dir": tmp}

install_calls = []
app._start_version_install = lambda version_id, loader_id="vanilla", game_dir=None: install_calls.append(
    (version_id, loader_id, game_dir)
)

# ---------------- 1. 成功链路：安装 -> 加载器 -> 目录 -> 启动 ----------------
app._choose_loader_for_version("1.21.1")
pump(root)
loader_dlg = find_toplevel(root, "要安装哪种加载器")
dir_dlg = find_toplevel(root, "专属游戏目录")
check(loader_dlg is not None, "点击安装后首先出现加载器选择窗口")
check(dir_dlg is None, "加载器未选择前不出现目录窗口")
check("1.21.1" in loader_dlg.title(), "加载器窗口标题包含版本号")

fabric_btn = find_loader_button(loader_dlg, "Fabric")
check(fabric_btn is not None, "加载器窗口包含 Fabric 安装按钮")
fabric_btn.invoke()
pump(root)
dir_dlg = find_toplevel(root, "专属游戏目录")
check(dir_dlg is not None, "选择 Fabric 后弹出目录确认窗口")
check(find_toplevel(root, "要安装哪种加载器") is not None, "目录窗口打开时加载器窗口保留，便于返回")

dir_combo = find_combobox(dir_dlg)
check(dir_combo is not None, "目录窗口包含目录下拉框")
check(os.path.abspath(dir_combo.get()) == os.path.abspath(tmp), "目录窗口默认读取已持久化安装目录")

confirm_btn = find_button(dir_dlg, "确认目录并开始下载")
check(confirm_btn is not None, "目录窗口包含确认目录并开始下载按钮")
confirm_btn.invoke()
pump(root, 0.4)
check(len(install_calls) == 1, "目录确认后只启动一次安装任务")
check(install_calls[0] == ("1.21.1", "fabric", os.path.abspath(tmp)), "安装任务携带版本、加载器和有效目录")
check(find_toplevel(root, "专属游戏目录") is None, "确认后目录窗口关闭")
check(find_toplevel(root, "要安装哪种加载器") is None, "确认后加载器窗口同步关闭")

# ---------------- 2. 目录窗口返回加载器，不启动安装 ----------------
app._choose_loader_for_version("1.21.2")
pump(root)
loader_dlg = find_toplevel(root, "要安装哪种加载器")
vanilla_btn = find_loader_button(loader_dlg, "原版")
check(vanilla_btn is not None, "加载器窗口包含原版安装按钮")
vanilla_btn.invoke()
pump(root)
dir_dlg = find_toplevel(root, "专属游戏目录")
check(dir_dlg is not None, "选择原版后进入目录窗口")

back_btn = find_button(dir_dlg, "返回加载器")
check(back_btn is not None, "目录窗口包含返回加载器按钮")
back_btn.invoke()
pump(root)
check(find_toplevel(root, "专属游戏目录") is None, "返回后目录窗口关闭")
check(find_toplevel(root, "要安装哪种加载器") is not None, "返回后加载器窗口仍在")
check(len(install_calls) == 1, "返回加载器不启动安装")

loader_cancel = find_button(loader_dlg, "取消")
loader_cancel.invoke()
pump(root)
check(find_toplevel(root, "要安装哪种加载器") is None, "加载器窗口取消后关闭")
check(len(install_calls) == 1, "加载器取消不启动安装")

# ---------------- 3. 目录取消也不启动，可回到加载器 ----------------
app._choose_loader_for_version("1.21.3")
pump(root)
loader_dlg = find_toplevel(root, "要安装哪种加载器")
find_loader_button(loader_dlg, "Forge").invoke()
pump(root)
dir_dlg = find_toplevel(root, "专属游戏目录")
cancel_dir_btn = find_button(dir_dlg, "取消")
check(cancel_dir_btn is not None, "目录窗口包含取消按钮")
cancel_dir_btn.invoke()
pump(root)
check(find_toplevel(root, "专属游戏目录") is None, "目录取消后目录窗口关闭")
check(find_toplevel(root, "要安装哪种加载器") is not None, "目录取消后回到加载器窗口")
check(len(install_calls) == 1, "目录取消不启动安装")
find_button(loader_dlg, "取消").invoke()
pump(root)

# ---------------- 4. 无效目录阻止开始 ----------------
app._choose_loader_for_version("1.21.4")
pump(root)
loader_dlg = find_toplevel(root, "要安装哪种加载器")
find_loader_button(loader_dlg, "NeoForge").invoke()
pump(root)
dir_dlg = find_toplevel(root, "专属游戏目录")
dir_combo = find_combobox(dir_dlg)
dir_combo.set("/usr")
pump(root, 0.1)
find_button(dir_dlg, "确认目录并开始下载").invoke()
pump(root, 0.3)
check(find_toplevel(root, "专属游戏目录") is not None, "无效目录时目录窗口保持打开")
check(len(install_calls) == 1, "无效目录阻止安装任务启动")
find_button(dir_dlg, "取消").invoke()
pump(root)
find_button(loader_dlg, "取消").invoke()
pump(root)

# ---------------- 5. 旧安装入口也走新流程 ----------------
app.version_var.set("1.21.5")
app.on_install_version()
pump(root)
check(find_toplevel(root, "要安装哪种加载器") is not None, "启动提示中的旧安装入口也进入加载器选择")
check(find_toplevel(root, "专属游戏目录") is None, "旧入口不会直接进入目录或下载")
find_button(find_toplevel(root, "要安装哪种加载器"), "取消").invoke()
pump(root)
check(len(install_calls) == 1, "旧入口取消后仍未启动安装")

for dlg in toplevels(root):
    try:
        dlg.destroy()
    except tk.TclError:
        pass
root.destroy()

if FAILURES:
    print(f"UI15_FLOW_FAILED: {len(FAILURES)} failures")
    for msg in FAILURES:
        print(" -", msg)
    sys.exit(1)
print("UI15_FLOW_ALL_PASSED")
