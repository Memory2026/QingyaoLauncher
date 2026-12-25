import os
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import launcher.gui as g  # noqa: E402
import launcher.config as cfg_mod  # noqa: E402
import launcher.ms_auth as ms_auth  # noqa: E402

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


def pump(root: tk.Tk, seconds: float = 0.1) -> None:
    end = time.time() + seconds
    while time.time() < end:
        root.update_idletasks()
        root.update()
        time.sleep(0.015)


def walk(widget: tk.Widget):
    yield widget
    try:
        children = widget.winfo_children()
    except Exception:
        return
    for child in children:
        yield from walk(child)


def find_button(widget: tk.Widget, text: str) -> ttk.Button | None:
    for w in walk(widget):
        try:
            if w.winfo_class() in ("TButton", "Button") and str(w.cget("text") or "") == text:
                return w
        except tk.TclError:
            pass
    return None


def find_checkbutton(widget: tk.Widget, text: str) -> ttk.Checkbutton | None:
    for w in walk(widget):
        try:
            if w.winfo_class() == "TCheckbutton" and str(w.cget("text") or "") == text:
                return w
        except tk.TclError:
            pass
    return None


def find_dialog(root: tk.Tk, title: str) -> tk.Toplevel | None:
    for w in root.winfo_children():
        if isinstance(w, tk.Toplevel):
            try:
                if title in w.title():
                    return w
            except tk.TclError:
                pass
    return None


def exists(w: tk.Toplevel) -> bool:
    try:
        return bool(w.winfo_exists())
    except tk.TclError:
        return False


def wait_until(root: tk.Tk, predicate, timeout: float = 6.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        pump(root, 0.05)
        try:
            if predicate():
                return True
        except Exception:
            pass
    return False


def dialog_text(win: tk.Toplevel) -> str:
    parts = []
    for w in walk(win):
        try:
            var = w.cget("textvariable")
            if var:
                parts.append(str(win.tk.globalgetvar(var) or ""))
            text = str(w.cget("text") or "")
            if text:
                parts.append(text)
        except tk.TclError:
            pass
    return "\n".join(parts)


cfg_mod.save_config = lambda cfg, path=None: None
g.cfg_mod.save_config = cfg_mod.save_config
g.messagebox.showinfo = lambda *a, **k: None
g.messagebox.showwarning = lambda *a, **k: None
g.messagebox.showerror = lambda *a, **k: None
g.messagebox.askyesno = lambda *a, **k: True

root = tk.Tk()
app = g.LauncherApp(root)
pump(root, 0.8)

valid_cid = "11111111-1111-1111-1111-111111111111"
app.cfg["auth"]["microsoft"] = {
    "client_id": valid_cid,
    "redirect_uri": "http://localhost:8080/callback",
}

clipboard = []
browser_opens = []
app.root.clipboard_clear = lambda: clipboard.append("clear")
app.root.clipboard_append = lambda text: clipboard.append(str(text))
g.webbrowser.open = lambda url: browser_opens.append(str(url)) or True

request_calls = []
poll_events = []
save_calls = []
orig_save = app._save_microsoft_login_result


def fake_request(client_id: str):
    request_calls.append(client_id)
    n = len(request_calls)
    return {
        "device_code": f"device-{n}",
        "user_code": f"CODE-{n}",
        "verification_uri": "https://microsoft.com/devicelogin",
        "expires_in": 900,
        "interval": 1,
    }


def fake_poll(client_id, device_code, interval=5, expires_in=900, cancel_event=None, status_callback=None):
    poll_events.append({"device_code": device_code, "cancel_event": cancel_event})
    if device_code in {"device-2", "device-3"}:
        while cancel_event is not None and not cancel_event.is_set():
            time.sleep(0.02)
        raise ms_auth.DeviceCodeCancelled("已取消")
    return {"access_token": f"access-{device_code}", "refresh_token": f"refresh-{device_code}"}


def fake_complete(access_token: str, refresh_token: str = ""):
    name = "MsPlayer2" if "device-4" in access_token else "MsPlayer1"
    return {
        "id": "22222222-2222-2222-2222-222222222222",
        "name": name,
        "access_token": f"MC-{access_token}",
        "refresh_token": refresh_token,
        "skins": [],
    }


def tracking_save(result):
    save_calls.append(result)
    return orig_save(result)


g.ms_auth.request_device_code = fake_request
g.ms_auth.poll_device_code_token = fake_poll
g.ms_auth.complete_minecraft_profile_from_msa = fake_complete
app._save_microsoft_login_result = tracking_save

# ---------------- 1. 初始弹窗：不自动请求，主按钮确认后成功 ----------------
app._home_ms_login()
win = wait_until(root, lambda: find_dialog(root, "登录 Minecraft") is not None)
win = find_dialog(root, "登录 Minecraft")
check(win is not None, "打开登录 Minecraft 弹窗")
check("登录 Minecraft" in win.title(), "窗口标题为登录 Minecraft")
check(request_calls == [], "打开弹窗时不自动请求设备码")
start_btn = find_button(win, "确认并打开登录页")
check(start_btn is not None, "初始弹窗显示确认并打开登录页按钮")
check(find_button(win, "复制验证码") is not None, "保留复制验证码按钮")
check(find_button(win, "复制网址") is not None, "保留复制网址按钮")
check(find_button(win, "重新打开网页") is not None, "保留重新打开网页按钮")
check(find_button(win, "刷新验证码") is not None, "保留刷新验证码按钮")
check(find_button(win, "取消登录") is not None, "保留取消登录按钮")
check("https://www.microsoft.com/link" in dialog_text(win), "提示其他设备可打开 microsoft.com/link")
check(find_checkbutton(win, "高级设置 / 授权码备用（默认收起）") is None, "UI16 已移除设备码弹窗高级折叠开关")
check(find_button(win, "授权码 / 本地回调备用流程") is None, "UI16 设备码弹窗不并列展示授权码备用入口")
client_entry = None
for w in walk(win):
    try:
        if w.winfo_class() == "TEntry" and str(w.cget("state")) != "readonly":
            client_entry = w
            break
    except tk.TclError:
        pass
check(client_entry is not None and client_entry.winfo_ismapped(), "主弹窗保留 client_id 输入框")

start_btn.invoke()
check(wait_until(root, lambda: len(request_calls) == 1), "点击确认后请求设备码")
check(wait_until(root, lambda: any("CODE-1" in x for x in clipboard)), "验证码自动复制")
check(any("https://microsoft.com/devicelogin" in x for x in browser_opens), "自动打开设备码授权页")
check(wait_until(root, lambda: not exists(win), 8), "轮询成功后弹窗自动关闭")
check(len(save_calls) == 1 and save_calls[0]["name"] == "MsPlayer1", "成功后保存账户并刷新首页")
check(app.cfg["auth"].get("mode") == "microsoft", "登录成功切换微软账户模式")

# ---------------- 2. 取消登录停止轮询且不保存 ----------------
app._home_ms_login()
win2 = find_dialog(root, "登录 Minecraft")
find_button(win2, "确认并打开登录页").invoke()
check(wait_until(root, lambda: len(poll_events) >= 1 and poll_events[-1]["device_code"] == "device-2"), "取消测试进入轮询")
cancel_btn = find_button(win2, "取消登录")
cancel_btn.invoke()
pump(root, 0.4)
check(not exists(win2), "取消后弹窗关闭")
check(poll_events[-1]["cancel_event"].is_set(), "取消会停止旧轮询事件")
check(len(save_calls) == 1, "取消路径不保存登录结果")

# ---------------- 3. 刷新验证码使旧轮询失效，新轮询成功 ----------------
app._home_ms_login()
win3 = find_dialog(root, "登录 Minecraft")
find_button(win3, "确认并打开登录页").invoke()
check(wait_until(root, lambda: len(poll_events) >= 2 and poll_events[-1]["device_code"] == "device-3"), "刷新前进入第一轮轮询")
old_event = poll_events[-1]["cancel_event"]
refresh_btn = find_button(win3, "刷新验证码")
check(refresh_btn is not None and str(refresh_btn.cget("state")) == "normal", "等待授权时可刷新验证码")
refresh_btn.invoke()
check(wait_until(root, lambda: len(request_calls) == 4), "刷新会重新请求设备码")
check(old_event.is_set(), "刷新使旧轮询取消事件失效")
check(wait_until(root, lambda: not exists(win3), 8), "新轮询成功后弹窗关闭")
check(len(save_calls) == 2 and save_calls[1]["name"] == "MsPlayer2", "刷新后的新轮询结果保存成功")

# ---------------- 4. UI16 收敛：设备码弹窗不展示授权码并列入口，旧模块保留 ----------------
app._home_ms_login()
win4 = find_dialog(root, "登录 Minecraft")
check(find_checkbutton(win4, "高级设置 / 授权码备用（默认收起）") is None, "设备码弹窗不再显示高级折叠开关")
check(find_button(win4, "授权码 / 本地回调备用流程") is None, "设备码弹窗不展示授权码备用按钮")
check(callable(app.on_microsoft_login), "旧授权码登录方法仍保留在代码中")
find_button(win4, "取消登录").invoke()
pump(root, 0.2)
check(not exists(win4), "无并列备用入口时取消仍可关闭弹窗")

# ---------------- 5. 无效 client_id 阻止设备码请求，且不弹出旧高级区 ----------------
app.cfg["auth"]["microsoft"] = {"client_id": "", "redirect_uri": "http://localhost:8080/callback"}
app._home_ms_login()
win5 = find_dialog(root, "登录 Minecraft")
before_requests = len(request_calls)
find_button(win5, "确认并打开登录页").invoke()
pump(root, 0.5)
check(len(request_calls) == before_requests, "无效 client_id 不发起设备码请求")
check("有效 Azure client_id" in dialog_text(win5), "无效 client_id 显示中文原因")
entry_mapped = False
for w in walk(win5):
    try:
        if w.winfo_class() == "TEntry" and str(w.cget("state")) != "readonly" and w.winfo_ismapped():
            entry_mapped = True
            break
    except tk.TclError:
        pass
check(entry_mapped, "无效配置时 client_id 输入框仍可见可填写")
check(find_checkbutton(win5, "高级设置 / 授权码备用（默认收起）") is None, "无效配置不弹出旧高级折叠区")
find_button(win5, "取消登录").invoke()
pump(root, 0.2)

for w in root.winfo_children():
    if isinstance(w, tk.Toplevel):
        try:
            w.destroy()
        except tk.TclError:
            pass
root.destroy()

if FAILURES:
    print(f"UI15_MS_DIALOG_FAILED: {len(FAILURES)} failures")
    for msg in FAILURES:
        print(" -", msg)
    sys.exit(1)
print("UI15_MS_DIALOG_ALL_PASSED")
