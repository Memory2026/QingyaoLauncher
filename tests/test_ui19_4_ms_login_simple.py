"""UI19.4 微软登录极简化：无头测试。

用户要求：不要 client_id / tenant / 验证码区，**一个按钮就开浏览器登录**。

覆盖：
* 主界面文案不含 client_id / tenant / 重定向 URI / 验证码 等术语（只在「高级选项」里）；
* 没配置应用 ID → 点按钮只展开高级选项并提示，不发起网络；
* 有应用 ID → 请求设备码 → 自动复制验证码 + 打开浏览器 → 轮询 → 成功保存账户并关闭；
* 各错误码 → 对应中文人话；取消会停止轮询；
* Tk 侧首页入口已切到极简窗（旧的复杂弹窗只作为 legacy 保留）。

跑：QT_QPA_PLATFORM=offscreen python3 tests/test_ui19_4_ms_login_simple.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


try:
    from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QToolButton

    HAS_QT = True
except Exception as exc:  # noqa: BLE001
    HAS_QT = False
    print("SKIP - 未安装 PySide6：", exc)

VALID_ID = "12345678-1234-1234-1234-1234567890ab"

if HAS_QT:
    from PySide6.QtTest import QTest

    from launcher import ms_auth, ms_login_simple as simple
    from launcher.ui_qt.ms_login import MicrosoftLoginDialog

    app = QApplication.instance() or QApplication([])

    def pump(ms: int = 300) -> None:
        waited = 0
        while waited < ms:
            QTest.qWait(20)
            app.processEvents()
            waited += 20

    def make_dialog(cfg=None, **kwargs):
        cfg = cfg if cfg is not None else {"auth": {"microsoft": {}}}
        dialog = MicrosoftLoginDialog(cfg, **kwargs)
        dialog.show()
        app.processEvents()
        return dialog, cfg

    # ---------------- 1. 主界面不含技术术语 ----------------
    dialog = MicrosoftLoginDialog({"auth": {"microsoft": {}}})  # 不 show：验证“默认收起”
    cfg = dialog.cfg
    widgets = []
    for cls in (QLabel, QPushButton, QToolButton):
        widgets.extend(dialog.findChildren(cls))
    main_texts = [
        widget.text() for widget in widgets
        if not dialog.advanced_panel.isAncestorOf(widget)
    ]
    main_blob = " ".join(main_texts).lower()
    check("client_id" not in main_blob, "主界面无 client_id")
    check("tenant" not in main_blob, "主界面无 tenant")
    check("重定向" not in main_blob, "主界面无「重定向」")
    check("验证码" not in main_blob or "会自动" in main_blob, "主界面不摆设验证码输入区")
    check(any("浏览器登录微软账号" in text for text in main_texts), "主界面有唯一主按钮「用浏览器登录微软账号」")
    check(any("自动关闭" in text for text in main_texts), "主界面有一句说明（登录完成后自动关闭）")
    check(dialog.advanced_panel.isHidden(), "「高级选项」默认收起")
    adv_widgets = []
    for cls in (QLabel, QPushButton):
        adv_widgets.extend(dialog.advanced_panel.findChildren(cls))
    adv_texts = " ".join(w.text() for w in adv_widgets)
    check(any("应用 ID" in text for text in [adv_texts]), "高级选项里才出现「应用 ID」")
    check(bool(dialog.client_id_edit) and not dialog.client_id_edit.isVisible(),
          "client_id 输入框存在但默认不可见（藏在收起的高级选项里）")
    dialog.close()

    # ---------------- 2. 没配置应用 ID：只提示，不发网络 ----------------
    called = {"device": 0}
    orig_request = ms_auth.request_device_code
    ms_auth.request_device_code = lambda cid, scope=None: called.__setitem__("device", called["device"] + 1) or {}
    try:
        dialog, cfg = make_dialog({"auth": {"microsoft": {}}})
        pump(200)
        check(called["device"] == 0, "没应用 ID 时不请求设备码（不发网络）")
        check(not dialog.advanced_panel.isHidden(), "点登录后自动展开「高级选项」")
        check("应用 ID" in dialog.status.text(), f"状态提示要填一次：{dialog.status.text()}")
        check(dialog.started is False, "没有启动后台线程")
        dialog.close()
    finally:
        ms_auth.request_device_code = orig_request

    # ---------------- 3. 有应用 ID：全流程自动跑完 ----------------
    events = {"clipboard": [], "opened": [], "status": [], "poll_cancel": None}

    def fake_request(cid, scope=None):
        events["status"].append(("request", cid))
        return {"device_code": "DC", "user_code": "AB12-CD34",
                "verification_uri": "https://microsoft.com/devicelogin",
                "interval": 1, "expires_in": 60}

    def fake_poll(cid, device_code, interval=5, expires_in=900, cancel_event=None, status_callback=None):
        events["poll_cancel"] = cancel_event
        if status_callback:
            status_callback("正在等待你在网页中完成登录和授权…")
        return {"access_token": "AT", "refresh_token": "RT"}

    def fake_profile(token, refresh=""):
        return {"name": "修竹泽", "id": "uuid-1234", "access_token": token, "refresh_token": refresh}

    orig_poll, orig_profile = ms_auth.poll_device_code_token, ms_auth.complete_minecraft_profile_from_msa
    ms_auth.request_device_code = fake_request
    ms_auth.poll_device_code_token = fake_poll
    ms_auth.complete_minecraft_profile_from_msa = fake_profile
    saved = {"count": 0}
    orig_save = simple.save_client_id

    def fake_save(cfg_dict, value):
        result = orig_save(cfg_dict, value)
        saved["count"] += 1
        return result

    simple.save_client_id = fake_save
    try:
        dialog, cfg = make_dialog({"auth": {"microsoft": {"client_id": VALID_ID}}},
                                  opener=lambda url: events["opened"].append(url) or True,
                                  clipboard_writer=lambda text: events["clipboard"].append(text) or True,
                                  on_success=lambda profile: events.update(success=profile))
        pump(600)
        check(events["clipboard"] == ["AB12-CD34"], f"自动复制验证码：{events['clipboard']}")
        check(events["opened"] == ["https://microsoft.com/devicelogin"],
              f"自动打开浏览器登录页：{events['opened']}")
        check(dialog.code_label.text() == "AB12-CD34", "弹窗显示大号验证码")
        check(events.get("success", {}).get("name") == "修竹泽", "成功后回调拿到 profile")
        ms_cfg = cfg["auth"]["microsoft"]
        check(ms_cfg.get("username") == "修竹泽" and ms_cfg.get("uuid") == "uuid-1234", "账户已写入配置")
        check(cfg["auth"]["mode"] == "microsoft", "auth.mode 已切到 microsoft")
        check(ms_cfg.get("client_id") == VALID_ID, "应用 ID 保存在配置里（下次不再问）")
        check(saved["count"] >= 1, "保存过应用 ID")
        check(events["poll_cancel"] is not None, "轮询带 cancel_event（可取消）")
        check(not dialog.isVisible(), "成功后弹窗自动关闭")
    finally:
        ms_auth.request_device_code = orig_request
        ms_auth.poll_device_code_token = orig_poll
        ms_auth.complete_minecraft_profile_from_msa = orig_profile
        simple.save_client_id = orig_save

    # ---------------- 4. 错误码 → 中文人话 ----------------
    cases = [
        (ms_auth.DeviceCodeCancelled("cancelled"), "取消"),
        (PermissionError("authorization_declined"), "拒绝"),
        (TimeoutError("expired_token"), "过期"),
        (RuntimeError("微软无法识别本次设备码，请刷新验证码后重试。"), "输错"),
        (ValueError("client_id 不是有效的 Azure 应用 ID"), "格式"),
    ]
    for exc, keyword in cases:
        kind, text = simple.describe_error(exc)
        check(keyword in text, f"{type(exc).__name__} → 中文含「{keyword}」：{text}")
    try:
        import requests

        network = requests.ConnectionError("connection aborted")
        kind, text = simple.describe_error(network)
        check("网络" in text, f"网络异常 → 提示检查网络：{text}")
    except ImportError:
        print("SKIP - 未安装 requests")

    # ---------------- 5. 失败分支：过期后按钮变「重新生成验证码」 ----------------
    def fake_poll_expired(*args, **kwargs):
        raise TimeoutError("设备码已过期，请重新获取验证码。")

    ms_auth.request_device_code = fake_request
    ms_auth.poll_device_code_token = fake_poll_expired
    try:
        dialog, cfg = make_dialog({"auth": {"microsoft": {"client_id": VALID_ID}}},
                                  opener=lambda url: True, clipboard_writer=lambda text: True)
        pump(500)
        check("过期" in dialog.status.text(), f"状态给出过期中文：{dialog.status.text()}")
        check("重新生成" in dialog.login_button.text(), "按钮变为「重新生成验证码」")
        check(dialog.login_button.isEnabled(), "失败后按钮重新可用")
        dialog.close()
    finally:
        ms_auth.poll_device_code_token = orig_poll

    # ---------------- 6. 取消：停止轮询 ----------------
    import threading as _threading

    def fake_poll_blocking(cid, device_code, interval=5, expires_in=900, cancel_event=None, status_callback=None):
        if cancel_event is not None:
            cancel_event.wait(2)
        raise ms_auth.DeviceCodeCancelled("已取消设备码登录。")

    ms_auth.request_device_code = fake_request
    ms_auth.poll_device_code_token = fake_poll_blocking
    try:
        dialog, cfg = make_dialog({"auth": {"microsoft": {"client_id": VALID_ID}}},
                                  opener=lambda url: True, clipboard_writer=lambda text: True)
        pump(150)
        dialog.cancel_login()
        check(dialog.result() == int(MicrosoftLoginDialog.Rejected), "取消后弹窗 rejected")
        check("取消" in dialog.status.text(), f"状态提示已取消：{dialog.status.text()}")
        check(dialog._cancel_event.is_set(), "取消事件已置位（轮询会立刻退出）")
    finally:
        ms_auth.request_device_code = orig_request
        ms_auth.poll_device_code_token = orig_poll

    # ---------------- 7. 应用 ID 校验与保存 ----------------
    cfg2 = {"auth": {"microsoft": {}}}
    check(simple.save_client_id(cfg2, "not-a-uuid") is False, "非法应用 ID 不保存")
    check(simple.get_client_id(cfg2) == "", "非法值不写入配置")
    check(simple.save_client_id(cfg2, VALID_ID) is True, "合法 UUID 会保存")
    check(simple.has_client_id(cfg2) is True, "has_client_id 识别已保存")

    # ---------------- 8. Tk 侧入口已切到极简窗 ----------------
    gui_src = open(os.path.join(ROOT, "launcher", "gui.py"), encoding="utf-8").read()
    check("gui_ms_login_simple" in gui_src, "Tk 首页入口改用极简登录模块")
    check("def _apply_ms_profile_simple" in gui_src, "Tk 侧有极简落库方法")
    check("def _open_ms_login_center_legacy" in gui_src, "旧复杂弹窗保留为 legacy（可回退）")
    tk_src = open(os.path.join(ROOT, "launcher", "gui_ms_login_simple.py"), encoding="utf-8").read()
    check("用浏览器登录微软账号" in tk_src, "Tk 极简窗也有一个大按钮")
    check("高级选项" in tk_src, "Tk 极简窗有高级选项折叠")
    check("Azure 应用客户端 ID" not in tk_src, "Tk 极简窗主界面无「Azure 应用客户端 ID」字样")

    # ---------------- 9. 预置应用 ID 形态：用户只看得到一个按钮 ----------------
    from launcher import config as cfg_mod

    original_default = getattr(cfg_mod, "DEFAULT_MICROSOFT_CLIENT_ID", "")
    cfg_mod.DEFAULT_MICROSOFT_CLIENT_ID = VALID_ID
    try:
        check(simple.is_prefilled() is True, "预置后 is_prefilled()=True")
        check(simple.effective_client_id({"auth": {"microsoft": {}}}) == VALID_ID,
              "预置值作为默认应用 ID 生效")
        called = {"n": 0}
        ms_auth.request_device_code = lambda cid, scope=None: (
            called.__setitem__("n", called["n"] + 1) or
            {"device_code": "DC", "user_code": "ZZ99-ZZ99",
             "verification_uri": "https://microsoft.com/devicelogin", "interval": 1, "expires_in": 60})
        ms_auth.poll_device_code_token = fake_poll
        ms_auth.complete_minecraft_profile_from_msa = fake_profile
        dialog, cfg = make_dialog({"auth": {"microsoft": {}}},
                                  opener=lambda url: True, clipboard_writer=lambda text: True)
        texts = []
        for cls in (QLabel, QPushButton, QToolButton):
            texts.extend(w.text() for w in dialog.findChildren(cls)
                         if not dialog.advanced_panel.isAncestorOf(w))
        blob = " ".join(texts).lower()
        check("client_id" not in blob and "tenant" not in blob and "重定向" not in blob,
              "预置形态下主界面仍无技术名词")
        check(dialog.prefill_hint.isVisible() is False, "预置后主界面不再提示“需要先配置应用 ID”")
        pump(500)
        check(called["n"] == 1, "预置形态下点按钮直接请求设备码（无需任何输入）")
        check(cfg["auth"]["microsoft"].get("username") == "修竹泽", "预置形态也能直接登录成功")
        dialog.close()
    finally:
        cfg_mod.DEFAULT_MICROSOFT_CLIENT_ID = original_default
        ms_auth.request_device_code = orig_request
        ms_auth.poll_device_code_token = orig_poll
        ms_auth.complete_minecraft_profile_from_msa = orig_profile

    # ---------------- 10. 空预置位：文档与配置都说明“需自己注册” ----------------
    check(getattr(cfg_mod, "DEFAULT_MICROSOFT_CLIENT_ID", None) == "",
          "当前预置位为空（没有可合法使用的应用 ID，等维护者填）")
    doc_text = open(os.path.join(ROOT, "更新说明与快速开始_UI19_20261222.md"), encoding="utf-8").read()
    check("怎么拿到自己的应用 ID" in doc_text, "说明文档含「怎么拿到自己的应用 ID」一节")
    check("预留位" in doc_text or "预留" in doc_text, "文档写明本版是预留位、不是开箱即用")

    # ---------------- 11. 应用 ID 没有 Minecraft API 权限（AzureAppNotPermitted） ----------------
    class AzureAppNotPermitted(Exception):
        """模拟 mclib 的异常类名。"""

    kind, text = simple.describe_error(AzureAppNotPermitted())
    check(kind == "permission", "AzureAppNotPermitted → kind=permission")
    check("Minecraft API 权限" in text, f"文案说清是权限问题：{text}")
    check(simple.REVIEW_URL in text, "文案给出 aka.ms/mce-reviewappid 表单链接")
    check("不是启动器故障" in text, "文案说明这是微软要求、不是启动器坏")
    check(simple.describe_error(RuntimeError("APP_NOT_PERMITTED"))[0] == "permission",
          "错误码字符串 APP_NOT_PERMITTED 也能识别（不依赖 mclib 在场）")
    class AccountNotOwnMinecraft(Exception):
        pass
    check(simple.describe_error(AccountNotOwnMinecraft())[0] == "no_game",
          "AccountNotOwnMinecraft → 提示没买游戏")

    def fake_poll_permitted(*args, **kwargs):
        raise AzureAppNotPermitted()

    ms_auth.request_device_code = fake_request
    ms_auth.poll_device_code_token = fake_poll
    ms_auth.complete_minecraft_profile_from_msa = lambda *a, **k: (_ for _ in ()).throw(AzureAppNotPermitted())
    try:
        opened = []
        dialog, cfg = make_dialog({"auth": {"microsoft": {"client_id": VALID_ID}}},
                                  opener=lambda url: opened.append(url) or True,
                                  clipboard_writer=lambda text: True)
        pump(500)
        check(dialog.review_button.isVisible(), "权限不足时出现「去提交申请（微软表单）」按钮")
        check("Minecraft API 权限" in dialog.status.text(), "状态栏给出权限说明")
        dialog.review_button.click()
        pump(50)
        check(opened and opened[-1] == simple.REVIEW_URL, f"点按钮打开申请表单：{opened}")
        dialog.close()
    finally:
        ms_auth.request_device_code = orig_request
        ms_auth.poll_device_code_token = orig_poll
        ms_auth.complete_minecraft_profile_from_msa = orig_profile

    # 其他错误不出现该按钮
    ms_auth.request_device_code = fake_request
    ms_auth.poll_device_code_token = fake_poll_expired
    try:
        dialog, cfg = make_dialog({"auth": {"microsoft": {"client_id": VALID_ID}}},
                                  opener=lambda url: True, clipboard_writer=lambda text: True)
        pump(400)
        check(dialog.review_button.isVisible() is False, "普通错误（过期）不显示申请按钮")
        dialog.close()
    finally:
        ms_auth.request_device_code = orig_request
        ms_auth.poll_device_code_token = orig_poll

    # 文档写到“审核不通过只能用离线/外置登录”
    doc = open(os.path.join(ROOT, "更新说明与快速开始_UI19_20261222.md"), encoding="utf-8").read()
    check("mce-reviewappid" in doc, "文档含申请表单链接")
    check("AzureAppNotPermitted" in doc, "文档写明未过审会报 AzureAppNotPermitted")
    check("LittleSkin" in doc and "离线账户" in doc, "文档给出审核不通过时的替代方案")
    tk_text = open(os.path.join(ROOT, "launcher", "gui_ms_login_simple.py"), encoding="utf-8").read()
    check("去提交申请（微软表单）" in tk_text, "Tk 极简窗也有申请入口")

print()
if FAILURES:
    print(f"FAILED {len(FAILURES)} 项：")
    for item in FAILURES:
        print(" -", item)
    raise SystemExit(1)
print("ALL PASS")
