import os
import sys
import time
import tkinter as tk
from tkinter import ttk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import launcher.gui as g  # noqa: E402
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


def find_client_entry(win: tk.Toplevel) -> ttk.Entry | None:
    for w in walk(win):
        try:
            if w.winfo_class() == "TEntry" and str(w.cget("state")) != "readonly":
                return w
        except tk.TclError:
            pass
    return None


g.cfg_mod.save_config = lambda cfg, path=None: None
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


def fake_request(client_id: str, scope: str = ms_auth.DEVICE_CODE_SCOPE):
    request_calls.append({"client_id": client_id, "scope": scope})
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
    if device_code == "device-5":
        raise RuntimeError("微软无法识别本次设备码，请刷新验证码后重试。")
    return {"access_token": f"access-{device_code}", "refresh_token": f"refresh-{device_code}"}


def fake_complete(access_token: str, refresh_token: str = ""):
    return {
        "id": "22222222-2222-2222-2222-222222222222",
        "name": "MsPlayer1",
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

# 1. 初始弹窗：官方设备码主流程，无授权码并列入口；确认后成功保存
app._home_ms_login()
win = wait_until(root, lambda: find_dialog(root, "登录 Minecraft") is not None)
win = find_dialog(root, "登录 Minecraft")
check(win is not None, "打开登录 Minecraft 弹窗")
check(request_calls == [], "打开弹窗时不自动请求设备码")
check(find_button(win, "确认并打开登录页") is not None, "显示确认并打开登录页按钮")
check(find_button(win, "复制验证码") is not None, "保留复制验证码")
check(find_button(win, "复制网址") is not None, "保留复制网址")
check(find_button(win, "重新打开网页") is not None, "保留重新打开网页")
check(find_button(win, "刷新验证码") is not None, "保留刷新验证码")
check(find_button(win, "取消登录") is not None, "保留取消登录")
check("https://www.microsoft.com/link" in dialog_text(win), "保留 microsoft.com/link 备用提示")
check("common" in dialog_text(win), "界面说明使用官方 common 租户")
check(find_client_entry(win) is not None, "主弹窗保留 client_id 输入框")
check(find_checkbutton(win, "高级设置 / 授权码备用（默认收起）") is None, "不再显示高级折叠开关")
check(find_button(win, "授权码 / 本地回调备用流程") is None, "设备码弹窗不并列展示授权码备用入口")
check(find_button(win, "保存高级配置") is None, "设备码弹窗不展示旧高级保存按钮")
check("重定向 URI" not in dialog_text(win), "设备码主弹窗不展示 redirect_uri 输入")

start_btn = find_button(win, "确认并打开登录页")
start_btn.invoke()
check(wait_until(root, lambda: len(request_calls) == 1), "点击确认后请求设备码")
check(request_calls[0]["client_id"] == valid_cid, "设备码请求使用弹窗中的 client_id")
check("openid" in request_calls[0]["scope"] and "profile" in request_calls[0]["scope"], "设备码请求 scope 含 openid/profile")
check(wait_until(root, lambda: any("CODE-1" in x for x in clipboard)), "user_code 自动复制")
check(any("https://microsoft.com/devicelogin" in x for x in browser_opens), "打开官方 verification_uri")
check(not any("verification_uri_complete" in x for x in browser_opens), "不依赖 verification_uri_complete 打开浏览器")
check(wait_until(root, lambda: not exists(win), 8), "成功后弹窗自动关闭")
check(len(save_calls) == 1 and save_calls[0]["name"] == "MsPlayer1", "成功 token 后完成 MC 交换并保存账户")
check(app.cfg["auth"].get("mode") == "microsoft", "登录成功切换微软账户模式")
check(app.cfg["auth"]["microsoft"].get("client_id") == valid_cid, "client_id 持久化到配置")

# 2. 取消登录停止轮询且不保存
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

# 3. 刷新验证码使旧轮询失效，新轮询成功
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
check(len(save_calls) == 2, "刷新后的新轮询结果保存成功")

# 4. bad_verification_code 错误停止并允许重试
app.cfg["auth"]["microsoft"]["client_id"] = valid_cid
app._home_ms_login()
win4 = find_dialog(root, "登录 Minecraft")
find_button(win4, "确认并打开登录页").invoke()
check(wait_until(root, lambda: "无法识别本次设备码" in dialog_text(win4), 6), "bad_verification_code 显示中文错误")
check("RuntimeError:" not in dialog_text(win4), "错误文案不暴露异常类名")
check(str(find_button(win4, "重试并打开登录页").cget("state")) == "normal", "错误后允许重试")
check(str(find_client_entry(win4).cget("state")) == "normal", "错误后 client_id 输入框恢复可编辑")
check(len(save_calls) == 2, "错误轮询不保存账户")
find_button(win4, "取消登录").invoke()
pump(root, 0.2)
check(not exists(win4), "错误状态可取消关闭")

# 5. 空 client_id 阻止设备码请求，且不展开旧高级区
app.cfg["auth"]["microsoft"] = {"client_id": "", "redirect_uri": "http://localhost:8080/callback"}
app._home_ms_login()
win5 = find_dialog(root, "登录 Minecraft")
before_requests = len(request_calls)
find_button(win5, "确认并打开登录页").invoke()
pump(root, 0.5)
check(len(request_calls) == before_requests, "空 client_id 不发起设备码请求")
check("有效 Azure client_id" in dialog_text(win5), "空 client_id 显示中文原因")
client_entry = find_client_entry(win5)
check(client_entry is not None and client_entry.winfo_ismapped(), "client_id 输入框可见且可填写")
check(find_checkbutton(win5, "高级设置 / 授权码备用（默认收起）") is None, "无效配置不弹出旧高级折叠区")
find_button(win5, "取消登录").invoke()
pump(root, 0.2)

# 6. 旧授权码模块仍保留在代码中，但不作为设备码弹窗并列入口
check(callable(app.on_microsoft_login), "旧授权码登录方法仍保留在代码中")
check(callable(ms_auth.local_callback_spec), "旧本地回调规格函数仍保留在 ms_auth 模块")

for w in root.winfo_children():
    if isinstance(w, tk.Toplevel):
        try:
            w.destroy()
        except tk.TclError:
            pass
root.destroy()

if FAILURES:
    print(f"UI16_MS_GUI_FAILED: {len(FAILURES)} failures")
    for msg in FAILURES:
        print(" -", msg)
    sys.exit(1)
print("UI16_MS_DEVICE_CODE_GUI_ALL_PASSED")
