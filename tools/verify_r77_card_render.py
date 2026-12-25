"""r7.7 实例列表卡片行「真实 Tk 控件」自检（可安装版可在 Windows 直接运行）。

与 tests/ 下的静态/mock 测试不同，本脚本会真正创建 Tk 窗口、真正构建
``_build_version_select_panel``，然后统计界面里实际存在的控件、文本，并真实派发一次
``<Button-1>`` 点击验证整行选中。

用法：
    python -m tools.verify_r77_card_render

退出码：0 = 全部通过（或无可显示环境的环境阻塞）；1 = 有断言失败。
无可显示环境时会打印 ``ENV_BLOCKED`` 并返回 0，绝不伪装成“通过”。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import tkinter as tk
from tkinter import ttk

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from launcher import gui as gui_mod  # noqa: E402

PASS = 0
FAIL = 0


def check(cond: bool, message: str) -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS - {message}")
    else:
        FAIL += 1
        print(f"FAIL - {message}")


def walk(widget) -> list:
    out = [widget]
    for child in widget.winfo_children():
        out.extend(walk(child))
    return out


def make_game_dir(base: str) -> str:
    game_dir = os.path.join(base, "game")
    for name, loader_json in (("26.4.1", {}), ("fabric-loader-0.20.1-26.4.1", {"inheritsFrom": "26.4.1"})):
        vdir = os.path.join(game_dir, "versions", name)
        os.makedirs(vdir, exist_ok=True)
        with open(os.path.join(vdir, f"{name}.json"), "w", encoding="utf-8") as f:
            json.dump(loader_json, f, ensure_ascii=False)
    inst = os.path.join(game_dir, "instances", "我的中文整合包")
    os.makedirs(inst, exist_ok=True)
    with open(os.path.join(inst, "instance.json"), "w", encoding="utf-8") as f:
        json.dump({"name": "我的中文整合包", "versionId": "26.4.1"}, f, ensure_ascii=False)
    return game_dir


PROBE_CODE = (
    "import tkinter as tk\n"
    "r=tk.Tk(); r.withdraw();\n"
    "f=tk.Frame(r); f.pack(); tk.Label(f, text='probe').pack();\n"
    "r.update(); print('PROBE_OK'); r.destroy()\n"
)


def display_probe() -> tuple[bool, str]:
    """在子进程里探测真实 Tk 是否可用；本机 xcb 崩溃只会杀掉子进程，不会拖垮本脚本。"""
    import subprocess
    try:
        done = subprocess.run([sys.executable, "-c", PROBE_CODE],
                              capture_output=True, text=True, timeout=90)
    except Exception as exc:  # noqa: BLE001
        return False, f"探针执行异常：{type(exc).__name__}: {exc}"
    if done.returncode == 0 and "PROBE_OK" in (done.stdout or ""):
        return True, ""
    detail = ((done.stderr or "") + (done.stdout or "")).strip().splitlines()
    return False, f"returncode={done.returncode}；{(detail[-1] if detail else '无输出')}"


def main() -> int:
    ok, reason = display_probe()
    if not ok:
        print("ENV_BLOCKED - 当前环境无法真实渲染 Tk 控件（{}）。".format(reason))
        print("            请在 Windows 实机运行：python -m tools.verify_r77_card_render")
        print("            本脚本不会把环境阻塞算成通过，也不会算成失败。")
        return 0
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        print(f"ENV_BLOCKED - 无法创建 Tk 窗口（{exc}）；请在 Windows 实机运行本脚本。")
        return 0
    root.withdraw()

    tmp = tempfile.mkdtemp(prefix="qy_r77_render_")
    game_dir = make_game_dir(tmp)

    app = object.__new__(gui_mod.LauncherApp)
    app.root = root
    app.cfg = {"instances": [], "active_instance_id": "default", "version_profiles": {}}
    app.versions = []
    app._current_game_dir = lambda: game_dir
    app._selected_version_id = lambda: ""
    app._selected_instance_id = lambda: "default"
    app._log = lambda text: None
    app.version_select_source_path = game_dir
    app.refresh_installed = lambda: None
    app.refresh_instances = lambda: None
    app._render_version_cards = lambda versions: None

    parent = ttk.Frame(root)
    parent.pack(fill="both", expand=True)
    try:
        app._build_version_select_panel(parent)
        app.refresh_version_select_list()
        root.update_idletasks()
        root.update()
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL - 构建版本选择页异常：{type(exc).__name__}: {exc}")
        import traceback
        traceback.print_exc()
        return 1

    check(getattr(app, "version_select_inner", None) is not None, "列表中控件 version_select_inner 已创建")
    check(app.version_select_tree is None, "旧 Treeview 不再创建（已替换为卡片行）")

    rows = app.version_select_display_rows
    check(len(rows) == 3, f"真实扫描出 3 行（原版/Fabric/中文整合包）：{len(rows)}")

    row_frames = app.version_select_inner.winfo_children()
    check(len(row_frames) == len(rows), f"界面里真实存在 {len(rows)} 个行 Frame（实际 {len(row_frames)}）")

    all_widgets = []
    for frame in row_frames:
        all_widgets.extend(walk(frame))
    texts = [str(w.cget("text")) for w in all_widgets if "text" in w.keys()]
    joined = " | ".join(texts)
    check(texts.count("设置") == len(rows), f"每行都有「设置」按钮：{texts.count('设置')} 个")
    check(texts.count("删除") == len(rows), f"每行都有「删除」按钮：{texts.count('删除')} 个")
    check("0.20.1" in joined and "26.4.1" in joined, "行内文本真实显示游戏版本与加载器版本")
    check("我的中文整合包" in joined, "行内文本真实显示导入整合包的中文名称（未乱码）")

    images = [w for w in all_widgets if "image" in w.keys() and str(w.cget("image"))]
    check(len(images) >= len(rows), f"每行都有类型图标（{len(images)} 个带 image 的控件）")

    # 真实点击派发：整行可点击选中
    first_frame = row_frames[0]
    app.version_select_selected_index = None
    try:
        first_frame.event_generate("<Button-1>", x=30, y=20)
        root.update()
        clicked = app.version_select_selected_index
    except Exception as exc:  # noqa: BLE001
        clicked = f"ERROR:{type(exc).__name__}"
    check(clicked == 0, f"真实派发 <Button-1> 后第 0 行被选中：{clicked}")
    check("已选中" in app.version_select_status_var.get(),
          f"选中后状态行给出明确反馈：{app.version_select_status_var.get()[:40]}")

    # 选中行底色与未选中行不同（可见的选中态）
    try:
        bg_selected = row_frames[0].cget("bg")
        bg_other = row_frames[1].cget("bg")
    except Exception:  # noqa: BLE001
        bg_selected, bg_other = "", ""
    check(bg_selected and bg_selected != bg_other,
          f"选中行底色与未选中行不同（{bg_selected} vs {bg_other}）")

    # 左侧入口真实存在
    left_buttons = [str(w.cget("text")) for w in walk(parent) if "text" in w.keys()]
    check(any("添加已有文件夹" in t for t in left_buttons), "左侧「＋ 添加已有文件夹」按钮真实存在")
    check(any("导入整合包" in t for t in left_buttons), "左侧「⬇ 导入整合包 / 实例」按钮真实存在")

    print(f"\nr7.7 卡片列表真实 Tk 渲染自检：PASS={PASS} FAIL={FAIL}")
    try:
        root.destroy()
    except Exception:  # noqa: BLE001
        pass
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
