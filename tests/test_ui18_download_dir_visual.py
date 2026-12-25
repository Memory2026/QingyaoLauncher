import os
import sys
import time
import tempfile
import tkinter as tk
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import launcher.gui as g  # noqa: E402
import launcher.config as cfg_mod  # noqa: E402
import launcher.disk_utils as disk_utils  # noqa: E402
import launcher.resource_browser as rb  # noqa: E402

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


def pump(root: tk.Tk, seconds: float = 0.35) -> None:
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


def find_button(root: tk.Tk, text: str):
    for w in walk(root):
        try:
            if w.winfo_class() == "TButton" and text in str(w.cget("text") or ""):
                return w
        except Exception:
            pass
    return None


def find_label(root: tk.Tk, text: str):
    for w in walk(root):
        try:
            if w.winfo_class() in ("TLabel", "Label") and text in str(w.cget("text") or ""):
                return w
        except Exception:
            pass
    return None


def safe_text(w: tk.Widget) -> str:
    try:
        return str(w.cget("text") or "")
    except Exception:
        return ""


# ---------------- 纯逻辑：D 盘专属目录 / 回退 / 风险检测 ----------------
with tempfile.TemporaryDirectory(prefix="ui18-disk-") as td:
    linux_preferred = disk_utils.preferred_dedicated_dir()
    check(linux_preferred.endswith(os.path.join(disk_utils.DEDICATED_APP_DIR, "游戏版本")),
          f"非 Windows 首选目录仍体现专属目录名（现在叫 {disk_utils.DEDICATED_APP_DIR}）")
    ok, msg, norm = disk_utils.ensure_game_layout(os.path.join(td, "游戏版本"), create=True)
    check(ok and os.path.isdir(os.path.join(norm, "versions")) and os.path.isdir(os.path.join(norm, "mods")),
          "专属目录布局创建 versions/mods 等子目录")
    check(disk_utils.detect_other_launcher_dir(os.path.join(td, ".minecraft")), "检测 .minecraft 其他启动器目录")
    check(any("pcl2" in x for x in disk_utils.detect_other_launcher_dir(os.path.join(td, "PCL2"))),
          "检测路径中的 PCL2 标记")
    check(not disk_utils.detect_other_launcher_dir(os.path.join(td, "MC离线启动器", "游戏版本")),
          "本启动器专属目录不误报为其他启动器目录")

cfg = {"download": {"install_game_dir": os.path.join(td, "saved-game-dir")}}
check(disk_utils.default_install_dir(cfg) == os.path.abspath(os.path.join(td, "saved-game-dir")),
      "配置持久化目录优先于默认目录")
if disk_utils.is_windows():
    check(disk_utils.path_matches_current_os(r"D:\MC离线启动器\游戏版本"), "Windows 保存盘符路径视为本机兼容")
else:
    check(not disk_utils.path_matches_current_os(r"D:\MC离线启动器\游戏版本"), "非 Windows 不把 Windows 盘符当作本机路径")
    cross_cfg = {"download": {"install_game_dir": r"D:\MC离线启动器\游戏版本"}}
    # r7.8：instance_game_dir 改为「每实例独立目录」，共享安装根语义移到 install_root。
    cross_root = cfg_mod.install_root(cross_cfg)
    check(not cross_root.startswith("D:"), "跨系统 Windows 保存目录不会被解析成 Linux 相对路径")
    check(cross_root.endswith(os.path.join(disk_utils.DEDICATED_APP_DIR, "游戏版本")),
          "跨系统无效盘符回退到本机专属目录（现名 Qingyao）")
    cross_dir = cfg_mod.instance_game_dir(cross_cfg, {"id": "default"})
    check(cross_dir != cross_root and "instances" in cross_dir.replace("\\", "/"),
          "实例运行目录 = 安装根/instances/<id>（版本隔离，不再与共享根混用）")

# ---------------- GUI 实例化 ----------------
tmp_cfg = tempfile.mkdtemp(prefix="ui18-config-")
cfg_mod.config_path = lambda: os.path.join(tmp_cfg, "config.json")
g.cfg_mod.save_config = lambda cfg, path=None: None
message_calls = []
g.messagebox.showinfo = lambda *a, **k: message_calls.append(("info", a))
g.messagebox.showwarning = lambda *a, **k: message_calls.append(("warning", a))
g.messagebox.showerror = lambda *a, **k: message_calls.append(("error", a))
g.messagebox.askyesno = lambda *a, **k: True

root = tk.Tk()
root.geometry("1240x780+80+60")
app = g.LauncherApp(root)
pump(root, 0.8)

check(app.download_entry_btn is not None and app.download_entry_badge is not None, "左下角下载中心草方块入口与角标存在")
check(not hasattr(app, "progress"), "底部装饰性空进度槽属性已移除")
bottom_texts = [safe_text(w) for w in walk(root) if w.winfo_class() in ("TLabel", "Label")]
check(any(t.strip() == "不含官方游戏文件" for t in bottom_texts), "底部文案精简为不含官方游戏文件")
check(not any("仅使用 Python 标准库" in t for t in bottom_texts), "底部旧“仅使用 Python 标准库”文案已删除")
check(app.download_progress.winfo_exists(), "下载中心真实任务进度条仍保留")
check(g.cfg_mod.DEFAULT_CONFIG["ui"]["background_preset"] == "bamboo_mist", "UI18 默认背景预设为竹雾中性渐变")
for key in ("home", "versions", "personalize", "settings"):
    check(key in app.nav_buttons, f"顶部导航包含 {key}")
# UI18.1.2：顶部去掉「资源」「账户」入口，但页面本身仍存在并可进入。
for key in ("resources", "accounts"):
    check(key not in app.nav_buttons, f"顶部导航不再包含 {key} 入口")
    check(key in app.pages, f"{key} 页面仍保留（只删导航入口，不删功能页）")

# ---------------- 下载中心：运行中任务、阶段分组、无伪造分母 ----------------
task_id = "dl_ui18_test"
task = {
    "id": task_id,
    "version": "26.4.1",
    "loader": "fabric",
    "game_dir": tmp_cfg,
    "status": "running",
    "stage": "下载中",
    "current_file": "fabric-loader-26.4.1.jar",
    "progress": 493,
    "max": 0,
    "completed_files": 493,
    "failed_files": 0,
    "error": "",
    "cancel_requested": False,
    "groups": {},
}
app.download_tasks[task_id] = task
app.download_current_id = task_id
app._open_download_center()
pump(root, 0.25)

check(app.download_panel.winfo_ismapped(), "下载任务卡片在底部显示")
check(app.download_detail_frame.winfo_ismapped(), "下载中心详情展开区可见")
check("Fabric · 26.4.1" in app.download_title_var.get(), "任务标题显示加载器与版本")
check(app.download_status_badge_var.get() == "下载中", "状态徽章不重复拼接相同阶段文案")
check("已处理 493 个文件" in app.download_count_var.get(), "无可靠分母时显示已处理文件数，不伪造 493/492")
check("493/492" not in app.download_count_var.get(), "不出现超过总数的阶段计数")
check("文件完成 493" not in app.download_count_var.get(), "进度与完成文件数相同时不重复显示")
check(tmp_cfg in app.download_target_var.get(), "详情显示真实目标目录")
check(len(app.download_stage_frame.winfo_children()) == len(g.DOWNLOAD_STAGE_GROUPS), "五个阶段分组均渲染")
check(str(app.download_cancel_btn.cget("state")) == "normal", "运行中任务可取消")
check(str(app.download_retry_btn.cget("state")) == "disabled", "运行中不显示重试")

app._handle_download_message(("dl_file_start", task_id, os.path.join(tmp_cfg, "fabric.jar"), "https://example/fabric.jar"))
app._handle_download_message(("dl_file_complete", task_id, os.path.join(tmp_cfg, "fabric.jar"), True))
pump(root, 0.15)
game_group = task["groups"].get("loader", {})
check(game_group.get("status") == "done" and game_group.get("files") == 1, "加载器文件完成后阶段状态为成功并计数")

count_task = {"groups": {}}
app._mark_task_group(count_task, "libraries", "running", "批量计数", increment_files=12)
check(count_task["groups"]["libraries"].get("files") == 12, "阶段文件计数支持批量增量，避免只加 1")

# 角标与悬停文本
app._update_download_entry(task)
check(app.download_entry_badge.cget("text") != "", "下载中入口显示角标")
tooltip = app._download_entry_tooltip_text()
check("Fabric" in tooltip and "26.4.1" in tooltip, "悬停提示包含真实任务名")

# UI18.1：切页自动收起下载中心面板，但后台任务不取消
app._show_page("versions")
pump(root, 0.25)
check(not app.download_panel.winfo_ismapped(), "切到版本页后下载中心面板自动收起")
check(app.download_tasks[task_id]["status"] == "running", "面板隐藏后后台下载任务仍保留运行状态")
app._open_download_center()
pump(root, 0.2)
check(app.download_panel.winfo_ismapped(), "再次点击下载中心入口可重新展开面板")
app._show_page("home")
pump(root, 0.2)
check(not app.download_panel.winfo_ismapped(), "切回首页后下载中心面板再次自动收起")

# ---------------- 失败 / 重试 / 取消 / 成功 ----------------
fail_id = "dl_ui18_fail"
fail_task = {
    "id": fail_id, "version": "26.4.1", "loader": "vanilla", "game_dir": tmp_cfg,
    "status": "running", "stage": "下载中", "current_file": "client.jar",
    "progress": 10, "max": 100, "completed_files": 1, "failed_files": 0,
    "error": "", "cancel_requested": False, "groups": {},
}
app.download_tasks[fail_id] = fail_task
app.download_current_id = fail_id
app._handle_download_message(("dl_file_error", fail_id, os.path.join(tmp_cfg, "client.jar"), RuntimeError("网络中断")))
app._handle_download_message(("dl_finished", fail_id, None, RuntimeError("网络中断")))
pump(root, 0.2)
check(fail_task["status"] == "failed", "失败任务状态为 failed")
check(str(app.download_retry_btn.cget("state")) == "normal", "失败后重试按钮可用")
check(find_label(app.download_stage_frame, "网络中断") is not None, "失败原因进入阶段详情")

started = []
app._start_version_install = lambda version_id, loader_id="vanilla", game_dir=None: started.append((version_id, loader_id, game_dir))
app._retry_current_download()
check(len(started) == 1 and started[0][0] == "26.4.1", "重试失败项重新发起同一版本安装")

cancel_id = "dl_ui18_cancel"
cancel_task = {
    "id": cancel_id, "version": "1.21.1", "loader": "fabric", "game_dir": tmp_cfg,
    "status": "running", "stage": "下载中", "current_file": "x.jar",
    "progress": 20, "max": 100, "completed_files": 2, "failed_files": 0,
    "error": "", "cancel_requested": False, "groups": {},
}
app.download_tasks[cancel_id] = cancel_task
app.download_current_id = cancel_id
app._cancel_current_download()
pump(root, 0.15)
check(cancel_task["status"] == "cancelled", "取消后状态为已取消，不再使用已停止跟踪")
check(str(app.download_cancel_btn.cget("state")) == "disabled", "已取消后取消按钮禁用")

success_id = "dl_ui18_success"
success_task = {
    "id": success_id, "version": "26.4.1", "loader": "vanilla", "game_dir": tmp_cfg,
    "status": "success", "stage": "安装完成", "current_file": "",
    "progress": 100, "max": 100, "completed_files": 10, "failed_files": 0,
    "error": "", "cancel_requested": False, "groups": {},
}
app.download_tasks[success_id] = success_task
app.download_current_id = success_id
app._on_version_installed = lambda t: None
app._render_download_panel(success_id)
pump(root, 0.15)
check(str(app.download_open_btn.cget("state")) == "normal", "成功后可前往版本选择")
check("安装完成" in app.download_current_file_var.get(), "成功状态显示可前往版本选择")
app._open_downloaded_version()
pump(root, 0.2)
check(app.current_page == "instances", "成功任务可进入版本选择页")

# 空状态
app.download_current_id = None
app._open_download_center()
app.download_current_id = None
app._render_download_panel(None)
pump(root, 0.15)
check(app.download_panel.winfo_ismapped(), "空状态测试前下载中心面板已展开")
check("暂无下载任务" in app.download_title_var.get(), "无任务时显示空状态标题")
if not app.download_empty_btn.winfo_ismapped():
    print("DEBUG empty detail mapped=", app.download_detail_frame.winfo_ismapped(),
          "panel mapped=", app.download_panel.winfo_ismapped(),
          "expanded=", app.download_panel_expanded,
          "btn manager=", app.download_empty_btn.winfo_manager(),
          "size=", app.download_empty_btn.winfo_width(), app.download_empty_btn.winfo_height(),
          "viewable=", app.download_empty_btn.winfo_viewable(),
          "parent=", app.download_empty_btn.winfo_parent(),
          "detail=", app.download_detail_frame.winfo_id(),
          "pack=", app.download_empty_btn.pack_info(),
          "panel_size=", app.download_panel.winfo_width(), app.download_panel.winfo_height(),
          "panel_viewable=", app.download_panel.winfo_viewable(),
          "detail_size=", app.download_detail_frame.winfo_width(), app.download_detail_frame.winfo_height(),
          "detail_viewable=", app.download_detail_frame.winfo_viewable(),
          "stage_row_size=", app.download_stage_row.winfo_width(), app.download_stage_row.winfo_height(),
          "stage_row_mapped=", app.download_stage_row.winfo_ismapped(),
          "stage_children=", [(c.winfo_class(), c.winfo_height(),
                               str(safe_text(c) if False else (c.cget("height") if "height" in c.keys() else "")),
                               c.winfo_ismapped())
                              for c in app.download_stage_row.winfo_children()],
          "root_viewable=", root.winfo_viewable(),
          "panel_pack=", app.download_panel.pack_info(),
          "detail_pack=", app.download_detail_frame.pack_info(),
          "bottom_pack=", app.bottom_bar.pack_info(),
          "root_children=", [(c.winfo_class(), c.winfo_manager(), c.winfo_height()) for c in root.winfo_children()],
          "req=", app.download_panel.winfo_reqheight(), app.download_detail_frame.winfo_reqheight(),
          app.download_stage_row.winfo_reqheight(), app.download_stage_row.winfo_children()[0].winfo_reqheight(),
          "propagate=", app.download_panel.pack_propagate(), app.download_detail_frame.pack_propagate())
check(app.download_empty_btn.winfo_ismapped(), "空状态显示去下载游戏版本按钮")
check(not app.download_stage_row.winfo_ismapped(), "空状态隐藏阶段列表，避免大块空白")
check(not app.download_progress_row.winfo_ismapped(), "空状态隐藏进度条，避免残留任务条观感")
check(not app.download_actions.winfo_ismapped(), "空状态隐藏取消/重试/详情等任务操作按钮")
app._toggle_download_panel()
pump(root, 0.15)
check(not app.download_panel.winfo_ismapped(), "无任务时收起详情会隐藏整个下载任务卡")

# ---------------- 下载中心入口 toggle / 切页自动收起 / 跳转 ----------------
check(not app.download_panel_visible, "下载中心初始为隐藏状态")
app.download_entry_btn.invoke()
pump(root, 0.2)
check(app.download_panel.winfo_ismapped() and app.download_panel_visible, "点击左下角入口一次展开下载中心")
app.download_entry_btn.invoke()
pump(root, 0.2)
check(not app.download_panel.winfo_ismapped() and not app.download_panel_visible, "再次点击同一入口隐藏下载中心")
check(app.download_tasks[task_id]["status"] == "running", "入口 toggle 隐藏面板不取消后台任务")
check(app.download_entry_badge.cget("text") != "", "隐藏后运行中任务仍在入口显示角标")

app.download_entry_btn.invoke()
pump(root, 0.2)
app._show_page("home")
pump(root, 0.2)
check(not app.download_panel.winfo_ismapped(), "展开状态点击顶部首页导航后自动收起")
check(app.current_page == "home", "切页目标为首页")

app.download_entry_btn.invoke()
pump(root, 0.2)
app._go_download_versions_from_center()
pump(root, 0.2)
check(not app.download_panel.winfo_ismapped(), "面板内“去下载游戏版本”先收起面板")
check(app.current_page == "versions", "面板内按钮跳转到版本下载页，而不是关闭启动器")

app.download_entry_btn.invoke()
pump(root, 0.2)
app._show_version_category("game")
pump(root, 0.2)
check(not app.download_panel.winfo_ismapped(), "展开状态切换版本页左侧分类后自动收起")
check(not any(isinstance(w, tk.Toplevel) for w in root.winfo_children()), "下载中心收起后不残留额外弹窗/遮罩")

# ---------------- D 盘目录确认弹窗 ----------------
original_default_dir = disk_utils.default_install_dir
original_status = disk_utils.dedicated_dir_status
original_validate = disk_utils.validate_game_dir
original_free = disk_utils.disk_free_bytes
original_detect = disk_utils.detect_other_launcher_dir
try:
    d_drive = r"D:\MC离线启动器\游戏版本"
    disk_utils.default_install_dir = lambda cfg=None: d_drive
    disk_utils.dedicated_dir_status = lambda: (d_drive, True, "")
    disk_utils.validate_game_dir = lambda path, create=True: (True, "目录可用", path)
    disk_utils.disk_free_bytes = lambda path: 1024 ** 3 * 120
    disk_utils.detect_other_launcher_dir = lambda path: []

    loader_dlg = tk.Toplevel(root)
    app._open_install_dir_dialog(loader_dlg, "26.4.1", "fabric")
    pump(root, 0.25)
    dlg = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w is not loader_dlg][-1]
    dlg_text = "\n".join(safe_text(w) for w in walk(dlg))
    check(d_drive in dlg_text, "安装目录确认窗口默认显示 D 盘专属目录")
    check("使用 D 盘专属目录（推荐）" in dlg_text, "窗口保留一键使用 D 盘专属目录主按钮")
    check("更改目录" in dlg_text, "窗口保留更改目录高级选项")

    # 手动选择 .minecraft：二次确认拒绝时不创建/不安装
    disk_utils.detect_other_launcher_dir = lambda path: ["目录名是 .minecraft，可能是官方启动器或其他启动器共用目录。"]
    ask_answers = iter([False])
    g.messagebox.askyesno = lambda *a, **k: next(ask_answers)
    combo = next(w for w in walk(dlg) if w.winfo_class() == "TCombobox")
    combo.set(r"C:\Users\test\AppData\Roaming\.minecraft")
    combo.event_generate("<<ComboboxSelected>>")
    pump(root, 0.1)
    prepare_calls = []
    app._prepare_install_target = lambda path: prepare_calls.append(path) or path
    start_calls = []
    app._start_version_install = lambda version_id, loader_id="vanilla", game_dir=None: start_calls.append((version_id, loader_id, game_dir))
    confirm_btn = find_button(dlg, "确认目录并开始下载")
    confirm_btn.invoke()
    pump(root, 0.15)
    check(not prepare_calls and not start_calls, "拒绝其他启动器目录风险提示后不继续安装")

    # 二次确认同意后才准备目录并启动下载
    ask_answers = iter([True])
    confirm_btn.invoke()
    pump(root, 0.2)
    check(len(prepare_calls) == 1 and prepare_calls[0].endswith(".minecraft"), "确认风险后准备用户选择目录")
    check(len(start_calls) == 1 and start_calls[0][2].endswith(".minecraft"), "确认后下载路径与安装路径一致")
finally:
    disk_utils.default_install_dir = original_default_dir
    disk_utils.dedicated_dir_status = original_status
    disk_utils.validate_game_dir = original_validate
    disk_utils.disk_free_bytes = original_free
    disk_utils.detect_other_launcher_dir = original_detect

# ---------------- 资源中心在线卡片 ----------------
fake_hit = {
    "id": "test-mod", "slug": "test-mod", "title": "测试模组", "description": "用于无头测试的公开资源卡片",
    "icon_url": "", "downloads": 12345, "downloads_text": "1.2 万", "date_modified": "2026-12-20T00:00:00Z",
    "updated_text": "2 天前", "updated_date": "2026-12-20", "versions": ["1.21.1"],
    "latest_version": "1.21.1", "categories": ["fabric"], "display_categories": ["Fabric"],
    "tags": ["fabric", "utility"], "project_type": "mod", "author": "tester", "source": "Modrinth",
}
original_search = rb.search_resources
try:
    rb.search_resources = lambda *a, **k: ([fake_hit], 1)
    app._show_page("resources")
    pump(root, 0.6)
    check(len(app._online_hits.get("mods", [])) == 1, "资源页默认加载在线模组列表")
    inner = app._online_browser_state["mods"]["inner"]
    check(len(inner.winfo_children()) >= 1, "在线资源卡片已渲染")
    check(find_label(inner, "测试模组") is not None, "资源卡片显示真实标题")
finally:
    rb.search_resources = original_search

# ---------------- 版本选择来源隔离与路径展示 ----------------
app._show_page("instances")
pump(root, 0.35)
source_labels = [app.version_source_listbox.get(i) for i in range(app.version_source_listbox.size())]
check(any("专属目录" in label and ":\\" not in label for label in source_labels), "版本选择左侧来源使用短标签，不在列表中挤压完整路径")
check(bool(app.version_source_path_var.get()), "选中来源的完整路径在列表下方单独显示")
check(not any("PCL2" in label or "HMCL" in label for label in source_labels), "版本选择不自动混入其他启动器来源")

# ---------------- D 盘不可用时明确禁用并提示回退 ----------------
original_status_for_fallback = disk_utils.dedicated_dir_status
original_validate_for_fallback = disk_utils.validate_game_dir
try:
    d_drive = r"D:\MC离线启动器\游戏版本"
    disk_utils.dedicated_dir_status = lambda: (d_drive, False, "未检测到 D: 盘；将回退到用户目录下的专属文件夹。")
    disk_utils.validate_game_dir = lambda path, create=True: (True, "目录尚不存在，安装前会自动创建。", path)
    fallback_var = tk.StringVar(value=d_drive)
    fallback_info = tk.StringVar()
    fallback_btn = tk.Button(root)
    ok, _norm = app._update_install_dir_info(fallback_var, fallback_info, fallback_btn)
    check(not ok, "D 盘不可用时确认按钮禁用，避免静默写入失败")
    check("未检测到 D:" in fallback_info.get(), "目录信息明确显示 D 盘不可用原因")
finally:
    disk_utils.dedicated_dir_status = original_status_for_fallback
    disk_utils.validate_game_dir = original_validate_for_fallback

# ---------------- 结果 ----------------
root.destroy()
if FAILURES:
    print(f"UI18_TEST_FAILED: {len(FAILURES)}")
    for item in FAILURES:
        print(" -", item)
    sys.exit(1)
print("UI18_DOWNLOAD_DIR_VISUAL_ALL_PASSED")
