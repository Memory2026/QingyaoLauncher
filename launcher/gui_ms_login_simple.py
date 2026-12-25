"""UI19.7 微软登录（Tk 版）：大号验证码 + 自动复制 + 打开验证页面。

结构对齐主流启动器的设备代码窗（标题 → 说明 → 大号验证码 → 复制提示 →
网址 + 「打开验证页面」→ 状态行 → 「取消登录」），界面素材都是自己画的。
打开窗口即自动开始登录；没有应用 ID 时先提示填一次（只填一次）。
"""
from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk

from . import ms_login_simple as simple

#: 微软通用的“输入代码”入口，换设备时用
LINK_URL = "https://www.microsoft.com/link"

# 颜色取自主界面调色板；单独取不到时用中性值兜底
try:  # pragma: no cover - 只在真实 Tk 界面下有值
    from .gui import PALETTE as _P

    PALETTE_CARD = _P.get("card", "#fbfcfb")
    PALETTE_LINE = _P.get("line", "#d8ded9")
    PALETTE_INK = _P.get("ink", "#12201a")
    PALETTE_MUTED = _P.get("muted", "#66736b")
except Exception:  # noqa: BLE001
    PALETTE_CARD = "#fbfcfb"
    PALETTE_LINE = "#d8ded9"
    PALETTE_INK = "#12201a"
    PALETTE_MUTED = "#66736b"


def open_simple_ms_login(app) -> None:
    """由主界面调用：打开设备代码登录窗（应用 ID 只填一次）。"""
    win = tk.Toplevel(app.root)
    win.title("微软账号登录")
    win.transient(app.root)
    win.grab_set()
    win.geometry("620x500")
    win.minsize(560, 470)

    state = {"cancel": threading.Event(), "thread": None, "device": None}

    ttk.Label(win, text="微软账号登录", style="CardTitle.TLabel",
              font=getattr(app, "FONT_TITLE", None)).pack(anchor="w", padx=24, pady=(18, 4))
    ttk.Label(
        win, text="请在浏览器中打开验证地址，输入下方代码完成授权。登录成功后本窗口会自动关闭。",
        style="CardMuted.TLabel", wraplength=540, justify="left",
    ).pack(anchor="w", padx=24)

    # ---- 大号验证码：虚线框 + 等宽字体，不换行不截断 ----
    code_box = tk.Canvas(win, height=96, highlightthickness=0, bg=PALETTE_CARD)
    code_box.pack(fill="x", padx=24, pady=(12, 4))
    code_state = {"text": ""}

    def draw_code(code: str) -> None:
        code_state["text"] = code
        code_box.delete("all")
        width = max(code_box.winfo_width(), 480)
        code_box.create_rectangle(4, 4, width - 4, 92, outline=PALETTE_LINE, dash=(6, 4),
                                  width=2, tags="frame")
        if not code:
            code_box.create_text(width / 2, 48, text="等待验证码…", fill=PALETTE_MUTED,
                                 font=("Microsoft YaHei UI", 11), tags="code")
            return
        size = 26 if len(code) <= 8 else (22 if len(code) <= 10 else 18)
        code_box.create_text(width / 2, 48, text=code.upper(), fill=PALETTE_INK,
                             font=("Consolas", size, "bold"), tags="code")

    code_box.bind("<Configure>", lambda _e: draw_code(code_state["text"]))
    draw_code("")

    copy_var = tk.StringVar(value="")
    copy_label = ttk.Label(win, textvariable=copy_var, style="CardMuted.TLabel")

    url_var = tk.StringVar(value="")
    url_row = ttk.Frame(win)
    url_text = ttk.Label(url_row, textvariable=url_var, style="CardMuted.TLabel",
                         wraplength=380, justify="left")
    url_text.pack(side="left", fill="x", expand=True)
    open_page_btn = ttk.Button(url_row, text="打开验证页面", style="Accent.TButton")
    open_page_btn.pack(side="right", padx=(10, 0))

    link_var = tk.StringVar(value="")
    link_label = ttk.Label(win, textvariable=link_var, style="CardMuted.TLabel",
                           wraplength=540, justify="left")

    status_var = tk.StringVar(value="正在准备登录…")
    ttk.Label(win, textvariable=status_var, style="CardMuted.TLabel",
              wraplength=540, justify="left").pack(anchor="w", padx=24, pady=(6, 0))

    review_btn = ttk.Button(win, text="去提交申请（微软表单）")

    bottom = ttk.Frame(win)
    bottom.pack(fill="x", padx=24, pady=(10, 14), side="bottom")
    adv_visible = tk.BooleanVar(value=False)
    adv_btn = ttk.Checkbutton(bottom, text="高级选项", variable=adv_visible)
    adv_btn.pack(side="left")
    retry_btn = ttk.Button(bottom, text="用浏览器登录微软账号", style="Accent.TButton")
    cancel_btn = ttk.Button(bottom, text="取消登录")
    cancel_btn.pack(side="right")

    prefill_hint = ttk.Label(win, text="需要先配置应用 ID（只填一次，点下面的「高级选项」）",
                             style="CardMuted.TLabel")

    adv = ttk.Frame(win)
    adv_id_var = tk.StringVar(value=simple.get_client_id(app.cfg) or simple.default_client_id())

    def toggle_adv() -> None:
        if adv_visible.get():
            adv.pack(fill="x", padx=24, pady=(0, 8), before=bottom)
        else:
            adv.pack_forget()

    adv_btn.configure(command=toggle_adv)
    ttk.Label(adv, text="应用 ID（只填一次，保存在 config.json；以后不再问）",
              style="CardMuted.TLabel").pack(anchor="w")
    row = ttk.Frame(adv)
    row.pack(fill="x", pady=(2, 2))
    entry = ttk.Entry(row, textvariable=adv_id_var)
    entry.pack(side="left", fill="x", expand=True)

    def save_id() -> bool:
        if not simple.save_client_id(app.cfg, adv_id_var.get()):
            status_var.set(simple.ERROR_TEXT["invalid_id"][1])
            return False
        status_var.set("应用 ID 已保存，正在用浏览器登录…")
        try:
            prefill_hint.pack_forget()
        except Exception:  # noqa: BLE001
            pass
        start()
        return True

    ttk.Button(row, text="保存", command=save_id).pack(side="left", padx=(6, 0))
    ttk.Button(adv, text="打开微软官方注册指引",
               command=lambda: simple.open_browser(simple.REGISTER_URL)).pack(anchor="w")
    ttk.Button(adv, text="申请 Minecraft API 权限（表单）",
               command=lambda: simple.open_browser(simple.REVIEW_URL)).pack(anchor="w")
    adv_hint_var = tk.StringVar(value=simple.FIRST_TIME_HINT)
    ttk.Label(adv, textvariable=adv_hint_var, style="CardMuted.TLabel", wraplength=520,
              justify="left").pack(anchor="w")

    def show_adv(hint: str | None = None) -> None:
        adv_visible.set(True)
        if hint:
            adv_hint_var.set(hint)
        toggle_adv()
        entry.focus_set()

    def show_review(visible: bool) -> None:
        if visible:
            review_btn.pack(anchor="w", padx=24, pady=(4, 0), before=bottom)
        else:
            review_btn.pack_forget()

    def open_review() -> None:
        simple.open_browser(simple.REVIEW_URL)
        status_var.set(simple.PERMISSION_TEXT + f"\n请手动在浏览器打开：{simple.REVIEW_URL}")

    review_btn.configure(command=open_review)

    def show_retry(visible: bool, text: str = "重新生成验证码") -> None:
        if visible:
            retry_btn.configure(text=text)
            retry_btn.pack(side="right", padx=(0, 8))
        else:
            retry_btn.pack_forget()

    def finish(profile: dict) -> None:
        status_var.set("登录成功，正在保存账户…")
        if hasattr(app, "_apply_ms_profile_simple"):
            app._apply_ms_profile_simple(profile)  # noqa: SLF001
        win.after(300, win.destroy)

    def fail(exc: BaseException) -> None:
        kind, text = simple.describe_error(exc)
        if kind in ("expired", "bad_code"):
            draw_code("")
            copy_var.set("")
            show_retry(True)
        elif kind == "permission":
            show_retry(True, "重新登录")
        show_review(kind == "permission")
        status_var.set(text)

    def worker(client_id: str) -> None:
        try:
            device = simple.start_session(client_id)
        except BaseException as exc:  # noqa: BLE001
            app.root.after(0, lambda e=exc: fail(e))
            return
        if state["cancel"].is_set():
            return
        state["device"] = device
        app.root.after(0, lambda d=device: show_code(d))
        try:
            profile = simple.login(
                client_id, device, state["cancel"],
                on_status=lambda text: app.root.after(0, lambda t=str(text): status_var.set(t)),
            )
        except BaseException as exc:  # noqa: BLE001
            app.root.after(0, lambda e=exc: fail(e))
            return
        app.root.after(0, lambda p=profile: finish(p))

    def current_url() -> str:
        text = url_var.get().strip()
        return text.split("验证地址：", 1)[-1].strip() or LINK_URL

    def reopen_page() -> None:
        ok = simple.open_browser(current_url())
        status_var.set(simple.WAITING_TEXT if ok else simple.OPEN_FAILED_TEXT)

    def show_code(device: dict) -> None:
        code = str(device.get("user_code") or "")
        url = str(device.get("verification_uri") or LINK_URL)
        draw_code(code)
        if simple.copy_to_clipboard(code):
            copy_var.set("✓ 已自动复制到剪贴板，到验证页直接粘贴即可")
        else:
            copy_var.set("复制失败，请手动选择上方代码复制")
        copy_label.pack(anchor="w", padx=24, pady=(0, 4))
        url_var.set(f"验证地址：{url}")
        url_row.pack(fill="x", padx=24, pady=(2, 2))
        link_var.set(f"也可以在任意设备打开 {LINK_URL} 输入上面的代码。")
        link_label.pack(anchor="w", padx=24, pady=(0, 2))
        opened = simple.open_browser(url)
        status_var.set(simple.WAITING_TEXT if opened
                       else simple.OPEN_FAILED_TEXT + "\n点「打开验证页面」再试一次。")

    def start() -> None:
        client_id = (simple.get_client_id(app.cfg) or simple.default_client_id()
                     or adv_id_var.get().strip())
        probe = {"auth": {"microsoft": {"client_id": client_id}}}
        if not simple.has_client_id(probe):
            show_retry(True, "先填一次应用 ID")
            show_adv(simple.FIRST_TIME_HINT)
            prefill_hint.pack(anchor="w", padx=24, pady=(0, 4), before=bottom)
            status_var.set(simple.FIRST_TIME_HINT)
            return
        simple.save_client_id(app.cfg, client_id)
        show_retry(False)
        show_review(False)
        copy_var.set("")
        state["cancel"].clear()
        status_var.set("正在生成验证码…")
        state["thread"] = threading.Thread(target=worker, args=(client_id,), daemon=True)
        state["thread"].start()

    def cancel() -> None:
        """立刻停轮询、清临时状态、关窗；不留后台线程。"""
        state["cancel"].set()
        state["device"] = None
        draw_code("")
        copy_var.set("")
        status_var.set(simple.ERROR_TEXT["cancelled"][1])
        try:
            win.grab_release()
        except Exception:  # noqa: BLE001
            pass
        win.destroy()

    open_page_btn.configure(command=reopen_page)
    retry_btn.configure(command=start)
    cancel_btn.configure(command=cancel)
    win.protocol("WM_DELETE_WINDOW", cancel)
    win.after(120, start)
