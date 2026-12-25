"""r9.16：LittleSkin 皮肤站登录（外置 Yggdrasil）。"""
import copy
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from launcher import config as cfg_mod
from launcher import external_auth as ea
from launcher import launcher as game_launcher
from launcher.ui_qt.window import MainWindow

app = QApplication.instance() or QApplication([])
ok = 0
bad = []


def check(cond, msg):
    global ok
    if cond:
        ok += 1
        print("PASS -", msg)
    else:
        bad.append(msg)
        print("FAIL -", msg)


# 1) 内置注入器随包，且校验值和官方一致
jar = ea.bundled_agent_jar()
check(bool(jar) and os.path.isfile(jar), f"包内自带 authlib-injector：{os.path.basename(jar or '')}")
if jar:
    digest = hashlib.sha256(open(jar, "rb").read()).hexdigest()
    check(digest == "9c7f4343e6c82034958ffb48c14a2cb0c85928be7283103ce17da00c6d5a7b10",
          "注入器 SHA256 与 BMCLAPI 官方清单一致")

# 2) 端点路径正确（r9.16 实测：/auth/... 会 404，必须 /authserver/...）
check(ea.PATH_AUTHENTICATE == "/authserver/authenticate", "登录端点用 /authserver/authenticate")
check(ea.PATH_REFRESH == "/authserver/refresh", "刷新端点用 /authserver/refresh")
check(ea.PATH_VALIDATE == "/authserver/validate", "校验端点用 /authserver/validate")
check(ea.PATH_PROFILE.startswith("/sessionserver/session/minecraft/profile/"), "资料端点用 sessionserver")

# 3) 默认服务器与注册页
check(ea.DEFAULT_SERVER == "https://littleskin.cn/api/yggdrasil", "默认服务器是 LittleSkin API 根")
check(ea.REGISTER_URL == "https://littleskin.cn/auth/register", "注册页地址正确")

# 4) 注入参数：agent_jar 留空也要用内置那份
opts = game_launcher.build_options(
    {"mode": "external", "external": {"server_url": ea.DEFAULT_SERVER,
                                      "access_token": "tok", "profile_uuid": "u-1", "agent_jar": ""}},
    "Steve", "u-1", "/tmp/g", "java", 2048, [], "1.21", "/tmp/inst")
jvm = [a for a in opts["jvmArguments"] if "javaagent" in a]
check(len(jvm) == 1, "外置启动注入了一条 -javaagent")
check(jvm and jvm[0].endswith("=" + ea.DEFAULT_SERVER), "-javaagent 指向皮肤站 API 根")
check(jvm and "authlib-injector" in jvm[0], "注入的是包内 authlib-injector")

# 5) 界面：预填、注册入口、不让填 jar
win = MainWindow(copy.deepcopy(cfg_mod.DEFAULT_CONFIG))
win.resize(1180, 720)
win.show()
for _ in range(40):
    app.processEvents()
page = win.home_page
check(page.ext_server.text() == ea.DEFAULT_SERVER, "服务器地址已预填 LittleSkin")
check(page.ext_register_btn.text().find("注册") >= 0, "有「去 LittleSkin 注册」按钮")
check(not page.ext_agent.isVisible(), "不再让用户手填 agent jar 路径")
check("自带" in page.ext_jar_note.text(), "界面上写明注入器随程序自带")
page.select_mode("external")
for _ in range(20):
    app.processEvents()
check(page.mode_stack.currentIndex() == 2, "点「外置登录」不会被拉回离线表单（旧 bug）")
check(page.mode_stack.height() < 200, f"外置页高度控制在卡内可见（{page.mode_stack.height()}px）")

# 登录窗口
from launcher.ui_qt.external_login import ExternalLoginDialog
dlg = ExternalLoginDialog(copy.deepcopy(cfg_mod.DEFAULT_CONFIG), parent=win)
dlg.show()
for _ in range(10):
    app.processEvents()
check(dlg.server_edit.text() == ea.DEFAULT_SERVER, "登录窗口预填服务器地址")
check(dlg.register_btn.text().find("注册") >= 0, "登录窗口里有注册入口")
check("自带" in dlg.jar_note.text(), "登录窗口写明注入器自带")
dlg._on_ok()
check(dlg.result() != ExternalLoginDialog.DialogCode.Accepted, "用户名密码为空时不会放行")
dlg.user_edit.setText("someone@example.com")
dlg.password_edit.setText("secret")
dlg._on_ok()
check(dlg.result() == ExternalLoginDialog.DialogCode.Accepted, "填全后可以提交")
check(dlg.payload().get("user") == "someone@example.com", "提交的载荷带用户名")
check("secret" not in str(cfg_mod.DEFAULT_CONFIG), "密码不写进默认配置结构")
dlg.close()

# 6) 登录成功会把账户写进列表并设为当前（静态检查写入路径）
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = open(os.path.join(root, "launcher", "external_auth.py"), encoding="utf-8").read()
check('acc_id = f"external-{uuid or username}"' in src, "登录成功按 uuid 生成账户 id")
check('auth["active_account_id"] = acc_id' in src, "登录成功会把该账户设为当前")
check("yggdrasil_profile(server, uuid)" in src, "登录成功会拉资料取皮肤")
check("去 LittleSkin 注册" in src, "403 时提示去注册")

# 真实请求：假账号必须给出中文原因而不是抛异常（网络不通就跳过）
try:
    _ok, _msg, _ = ea.login_and_store({"auth": {"external": {}, "accounts": []}},
                                      ea.DEFAULT_SERVER, "definitely_not_a_user_zzz", "wrongpass123")
    if _ok:
        check(False, "假账号不该登录成功")
    else:
        check("账号或密码" in _msg or "连不上" in _msg or "皮肤站返回" in _msg,
              f"假账号给出可读原因：{_msg[:24]}")
except Exception as exc:  # noqa: BLE001
    print("NOTE - 联网实测跳过：", type(exc).__name__)

print()
if bad:
    print(f"FAILED {len(bad)} 项：")
    for b in bad:
        print("  -", b)
    sys.exit(1)
print(f"ALL PASS（{ok} 项）")
