"""UI19.7：账号页三 tab + 「验证会话」 + 登录弹窗布局对齐。

跑：QT_QPA_PLATFORM=offscreen python3 tests/test_ui19_7_accounts_tabs_and_login_layout.py
"""
import os
import sys
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


from launcher import account_check, external_auth, ms_auth, ms_login_simple as simple  # noqa: E402

VALID_ID = "12345678-1234-1234-1234-1234567890ab"

# ---------------- 1. account_check：离线 ----------------
kind, text = account_check.validate_account({"auth": {}}, {"mode": "offline", "name": "Steve"})
check(kind == "offline", f"离线账号直接标记无需验证（kind={kind}）")
check("无需验证" in text, "离线文案说明无需验证")

# ---------------- 2. account_check：微软 ----------------
kind, text = account_check.validate_account({"auth": {}}, {"mode": "microsoft", "name": "A"})
check(kind == "expired" and "重新登录" in text, "正版账号没有刷新令牌 → 需要重新登录")

kind, text = account_check.validate_account(
    {"auth": {"microsoft": {}}},
    {"mode": "microsoft", "refresh_token": "RT"},
)
check(kind == "unknown" and "应用 ID" in text, "没有应用 ID 时提示先配置，而不是瞎报有效")

fake_requests = types.ModuleType("requests")


class _Resp:
    def __init__(self, status, payload):
        self.status_code = status
        self._payload = payload

    def json(self):
        return self._payload


scenario = {"mode": "ok"}
fake_requests.post = lambda *a, **k: (
    _Resp(200, {"access_token": "AT"}) if scenario["mode"] == "ok"
    else _Resp(400, {"error": "invalid_grant"})
)


class _ConnError(Exception):
    pass


real_requests = sys.modules.get("requests")
sys.modules["requests"] = fake_requests
try:
    kind, text = account_check.validate_account(
        {"auth": {"microsoft": {"client_id": VALID_ID}}},
        {"mode": "microsoft", "refresh_token": "RT"},
    )
    check(kind == "valid", f"刷新令牌换到 access_token → 有效（kind={kind}）")
    scenario["mode"] = "expired"
    kind, text = account_check.validate_account(
        {"auth": {"microsoft": {"client_id": VALID_ID}}},
        {"mode": "microsoft", "refresh_token": "RT"},
    )
    check(kind == "expired" and "重新登录" in text, "invalid_grant → 会话过期，需要重新登录")

    def boom(*a, **k):
        raise _ConnError("connection aborted")

    fake_requests.post = boom
    kind, text = account_check.validate_account(
        {"auth": {"microsoft": {"client_id": VALID_ID}}},
        {"mode": "microsoft", "refresh_token": "RT"},
    )
    check(kind == "network" and "网络" in text, "刷新时网络异常 → 提示检查网络")
finally:
    if real_requests is not None:
        sys.modules["requests"] = real_requests
    else:
        sys.modules.pop("requests", None)

# ---------------- 3. account_check：外置 Yggdrasil ----------------
orig_validate, orig_refresh = external_auth.yggdrasil_validate, external_auth.yggdrasil_refresh
acc_ext = {"mode": "external", "server_url": "https://littleskin.cn/api/yggdrasil",
           "access_token": "AT", "client_token": "CT", "name": "GroveBamboo"}
try:
    external_auth.yggdrasil_validate = lambda *a, **k: True
    kind, text = account_check.validate_account({"auth": {}}, acc_ext)
    check(kind == "valid", "外置账号 validate 通过 → 有效")

    external_auth.yggdrasil_validate = lambda *a, **k: False
    external_auth.yggdrasil_refresh = lambda *a, **k: {"accessToken": "NEW"}
    kind, text = account_check.validate_account({"auth": {}}, acc_ext)
    check(kind == "refreshed" and "刷新" in text, "validate 失败但 refresh 成功 → 已刷新")

    external_auth.yggdrasil_refresh = lambda *a, **k: {}
    kind, text = account_check.validate_account({"auth": {}}, acc_ext)
    check(kind == "expired", "validate 与 refresh 都失败 → 需重新登录")

    def boom2(*a, **k):
        raise RuntimeError("timeout")

    external_auth.yggdrasil_validate = boom2
    kind, text = account_check.validate_account({"auth": {}}, acc_ext)
    check(kind == "network" and "网络" in text, "外置校验网络异常 → 提示网络")

    kind, text = account_check.validate_account({"auth": {}}, {"mode": "external", "server_url": ""})
    check(kind == "expired", "外置账号缺地址/令牌 → 需重新登录")
finally:
    external_auth.yggdrasil_validate = orig_validate
    external_auth.yggdrasil_refresh = orig_refresh

# ---------------- 4. Qt 登录弹窗布局与状态机 ----------------
try:
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLabel

    from launcher.ui_qt.ms_login import LINK_URL, MicrosoftLoginDialog
    from launcher import config as cfg_mod

    HAS_QT = True
except Exception as exc:  # noqa: BLE001
    HAS_QT = False
    print("SKIP - 未安装 PySide6：", exc)

if HAS_QT:
    app = QApplication.instance() or QApplication([])

    def pump(ms: int = 400) -> None:
        waited = 0
        while waited < ms:
            QTest.qWait(20)
            app.processEvents()
            waited += 20

    def fake_request(cid, scope=None):
        return {"device_code": "DC", "user_code": "mthpkswd",
                "verification_uri": "https://www.microsoft.com/link",
                "interval": 1, "expires_in": 60}

    def fake_poll(cid, device_code, interval=5, expires_in=900, cancel_event=None, status_callback=None):
        return {"access_token": "AT", "refresh_token": "RT"}

    def fake_profile(token, refresh=""):
        return {"name": "GroveBamboo", "id": "uuid-1", "access_token": token, "refresh_token": refresh}

    orig_request, orig_poll = ms_auth.request_device_code, ms_auth.poll_device_code_token
    orig_profile = ms_auth.complete_minecraft_profile_from_msa
    ms_auth.request_device_code = fake_request
    ms_auth.poll_device_code_token = fake_poll
    ms_auth.complete_minecraft_profile_from_msa = fake_profile
    try:
        opened, copied = [], []
        dialog = MicrosoftLoginDialog(
            {"auth": {"microsoft": {"client_id": VALID_ID}}},
            opener=lambda url: opened.append(url) or True,
            clipboard_writer=lambda text: copied.append(text) or True,
        )
        dialog.show()
        pump(300)  # showEvent 自动开始（有应用 ID 时不需要用户再点按钮）
        check(dialog.code_label.text() == "MTHPKSWD",
              f"验证码全大写且长度正确：{dialog.code_label.text()!r}")
        check(len(dialog.code_label.text()) == 8, "验证码 8 位，没被截断")
        check(dialog.code_label.wordWrap() is False, "验证码不换行（换行会断成两截）")
        check("monospace" in dialog.code_label.styleSheet(), "验证码用等宽字体")
        check("dashed" in dialog.code_frame.styleSheet(), "验证码外面有虚线框")
        check(copied and copied[-1] == "MTHPKSWD", f"自动复制被调用：{copied}")
        check("已自动复制到剪贴板" in dialog.copy_hint.text(), "复制成功有绿色提示文案")
        check("验证地址" in dialog.url_label.text(), f"显示协议返回的网址：{dialog.url_label.text()}")
        check(LINK_URL in dialog.link_hint.text(), "同时给出 microsoft.com/link 兜底入口")
        check(opened and opened[0] == "https://www.microsoft.com/link", f"自动打开浏览器：{opened}")
        check(not dialog.open_page_button.isHidden(), "有「打开验证页面」按钮可手动重开")
        dialog.open_page_button.click()
        pump(50)
        check(len(opened) >= 2, "点「打开验证页面」会再次拉起浏览器")
        check("登录成功" in dialog.status.text() or dialog.status.text() == simple.WAITING_TEXT,
              f"状态行是“等待授权/登录成功”人话：{dialog.status.text()}")
        dialog.close()
    finally:
        ms_auth.request_device_code = orig_request
        ms_auth.poll_device_code_token = orig_poll
        ms_auth.complete_minecraft_profile_from_msa = orig_profile

    # 复制失败 → 明确提示手动复制，不静默
    ms_auth.request_device_code = fake_request
    ms_auth.poll_device_code_token = lambda *a, **k: (_ for _ in ()).throw(_ConnError("stop"))
    try:
        dialog = MicrosoftLoginDialog(
            {"auth": {"microsoft": {"client_id": VALID_ID}}},
            opener=lambda url: True, clipboard_writer=lambda text: False,
        )
        dialog.show()
        pump(250)
        check("复制失败，请手动选择上方代码复制" in dialog.copy_hint.text(), "复制失败有明显提示")
        dialog.close()
    finally:
        ms_auth.request_device_code = orig_request
        ms_auth.poll_device_code_token = orig_poll

    # 取消：轮询停止、弹窗关闭
    ms_auth.request_device_code = fake_request

    def blocking_poll(cid, device_code, interval=5, expires_in=900, cancel_event=None, status_callback=None):
        if cancel_event is not None:
            cancel_event.wait(3)
        raise ms_auth.DeviceCodeCancelled("已取消设备码登录。")

    ms_auth.poll_device_code_token = blocking_poll
    try:
        dialog = MicrosoftLoginDialog(
            {"auth": {"microsoft": {"client_id": VALID_ID}}},
            opener=lambda url: True, clipboard_writer=lambda text: True,
        )
        dialog.show()
        pump(200)
        dialog.cancel_login()
        check(dialog._cancel_event.is_set(), "取消会置位 cancel_event（轮询立刻退出）")
        check(not dialog.isVisible(), "取消后弹窗关闭")
        check("取消" in dialog.status.text(), f"取消给出中文：{dialog.status.text()}")
    finally:
        ms_auth.request_device_code = orig_request
        ms_auth.poll_device_code_token = orig_poll

    # 主界面仍然不出现技术名词（含新增的网址行、兜底提示）
    dialog = MicrosoftLoginDialog({"auth": {"microsoft": {"client_id": VALID_ID}}})
    texts = []
    for cls in (QLabel,):
        texts.extend(w.text() for w in dialog.findChildren(cls) if not dialog.advanced_panel.isAncestorOf(w))
    blob = " ".join(texts).lower()
    check("client_id" not in blob and "tenant" not in blob and "重定向" not in blob,
          "登录窗主界面没有 client_id / tenant / 重定向")
    dialog.close()

# ---------------- 5. 账号页结构（Tk 源码级断言） ----------------
gui_src = open(os.path.join(ROOT, "launcher", "gui.py"), encoding="utf-8").read()
for needle, desc in [
    ('ttk.Notebook(add)', "账号页用 Notebook 分 tab"),
    ('text="Microsoft 正版登录"', "tab：Microsoft 正版登录"),
    ('text="离线登录"', "tab：离线登录"),
    ('text="外置 Yggdrasil 登录"', "tab：外置 Yggdrasil 登录"),
    ('text="验证会话"', "每个账号有「验证会话」"),
    ('text="使用中", style="Small.TButton", state="disabled"', "当前账号显示「使用中」且置灰"),
    ('text="创建并登录"', "离线 tab 是「创建并登录」"),
    ('https://littleskin.cn/api/yggdrasil', "LittleSkin 地址作为示例提示"),
    ('"我的账号"', "有「我的账号」列表区"),
    ('tk.Canvas(row, width=26, height=26', "账号行有头像（小画布）"),
    ('def _render_account_rows', "账号行渲染函数存在"),
    ('def _verify_account_by_id', "验证会话入口存在"),
    ('"account_verify"', "验证结果通过队列回到界面"),
]:
    check(needle in gui_src, desc)

check('client_id' not in gui_src.split('text="Microsoft 正版登录"')[1].split('text="离线登录"')[0],
      "Microsoft tab 里的说明不含 client_id 字样")

ms_src = open(os.path.join(ROOT, "launcher", "gui_ms_login_simple.py"), encoding="utf-8").read()
for needle, desc in [
    ('win.title("微软账号登录")', "Tk 登录窗标题为「微软账号登录」"),
    ("已自动复制到剪贴板", "Tk 也有自动复制成功提示"),
    ("复制失败，请手动选择上方代码复制", "Tk 复制失败不静默"),
    ("打开验证页面", "Tk 有「打开验证页面」按钮"),
    ("https://www.microsoft.com/link", "Tk 也给 microsoft.com/link 兜底"),
    ("dash=(6, 4)", "Tk 验证码虚线框"),
    ("等待验证码", "Tk 验证码占位"),
    ('text="取消登录"', "Tk 按钮文案是「取消登录」"),
]:
    check(needle in ms_src, desc)

doc = open(os.path.join(ROOT, "更新说明与快速开始_UI19_20261222.md"), encoding="utf-8").read()
check("外置登录" in doc and "不需要任何 Azure 配置" in doc, "文档写明外置登录不需要 Azure 配置")

print()
if FAILURES:
    print(f"FAILED {len(FAILURES)} 项：")
    for item in FAILURES:
        print(" -", item)
    raise SystemExit(1)
print("ALL PASS")
