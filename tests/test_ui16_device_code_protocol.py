import os
import sys
import threading
import time
import types
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import launcher.ms_auth as ms_auth  # noqa: E402

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


class FakeResponse:
    def __init__(self, status_code: int = 200, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self) -> dict:
        return self._payload


VALID_CID = "11111111-1111-1111-1111-111111111111"

# 1. 设备码请求：common 租户、表单、scope、响应字段解析
with patch("launcher.ms_auth.requests.post") as post:
    post.return_value = FakeResponse(200, {
        "device_code": "device-abc",
        "user_code": "USER-CODE",
        "verification_uri": "https://microsoft.com/devicelogin",
        "expires_in": 900,
        "interval": 5,
        "message": "To sign in, use a web browser...",
    })
    data = ms_auth.request_device_code(VALID_CID)
    args, kwargs = post.call_args
    check(args[0] == ms_auth.DEVICE_CODE_URL, "设备码请求使用 common 租户官方端点")
    check(args[0] == "https://login.microsoftonline.com/common/oauth2/v2.0/devicecode", "设备码端点 URL 正确")
    check(kwargs["data"]["client_id"] == VALID_CID, "设备码请求携带 client_id")
    check(kwargs["data"]["scope"] == ms_auth.DEVICE_CODE_SCOPE, "设备码请求携带完整 scope")
    check("XboxLive.signin" in kwargs["data"]["scope"], "scope 包含 XboxLive.signin")
    check("offline_access" in kwargs["data"]["scope"], "scope 包含 offline_access")
    check("openid" in kwargs["data"]["scope"] and "profile" in kwargs["data"]["scope"], "scope 包含 openid/profile")
    check(kwargs["headers"]["Content-Type"] == "application/x-www-form-urlencoded", "设备码请求为表单编码")
    check(data["user_code"] == "USER-CODE" and data["device_code"] == "device-abc", "解析 user_code/device_code")
    check(data["verification_uri"] == "https://microsoft.com/devicelogin", "解析 verification_uri")
    check("verification_uri_complete" not in data, "不依赖 verification_uri_complete 字段")

# 2. 空/非 UUID client_id 不发起请求
with patch("launcher.ms_auth.requests.post") as post:
    try:
        ms_auth.request_device_code("gvds")
        check(False, "非 UUID client_id 应被阻止")
    except ValueError:
        check(True, "非 UUID client_id 被阻止且不请求")
    check(post.call_count == 0, "无效 client_id 不发起 HTTP 请求")

# 3. authorization_pending 后成功轮询
with patch("launcher.ms_auth.requests.post") as post, patch("launcher.ms_auth.time.sleep") as sleep:
    post.side_effect = [
        FakeResponse(200, {"error": "authorization_pending"}),
        FakeResponse(200, {"access_token": "at-1", "refresh_token": "rt-1", "id_token": "id-1"}),
    ]
    token = ms_auth.poll_device_code_token(
        VALID_CID, "device-abc", interval=5, expires_in=900,
        status_callback=lambda msg: None,
    )
    check(token["access_token"] == "at-1", "pending 后成功返回 token")
    check(post.call_count == 2, "pending 后继续轮询一次")
    second_data = post.call_args_list[1].kwargs["data"]
    check(second_data["grant_type"] == "urn:ietf:params:oauth:grant-type:device_code", "token 请求使用设备码 grant_type")
    check(second_data["client_id"] == VALID_CID, "轮询 client_id 与初始请求一致")
    check(second_data["device_code"] == "device-abc", "轮询 device_code 与初始响应一致")
    check(sleep.call_args_list[0].args[0] == 5, "authorization_pending 至少等待 interval 秒")

# 4. slow_down 增加间隔
with patch("launcher.ms_auth.requests.post") as post, patch("launcher.ms_auth.time.sleep") as sleep:
    post.side_effect = [
        FakeResponse(200, {"error": "slow_down", "interval": 7}),
        FakeResponse(200, {"access_token": "at-2"}),
    ]
    ms_auth.poll_device_code_token(VALID_CID, "device-slow", interval=5, expires_in=900)
    check(sleep.call_args_list[0].args[0] == 10, "slow_down 按要求增加等待间隔（5+5，且不小于建议值）")

# 5. 官方停止错误分支
for error_code, expected_type, expected_text in [
    ("authorization_declined", PermissionError, "拒绝授权"),
    ("bad_verification_code", RuntimeError, "无法识别本次设备码"),
    ("expired_token", TimeoutError, "已过期"),
]:
    with patch("launcher.ms_auth.requests.post") as post:
        post.return_value = FakeResponse(200, {"error": error_code, "error_description": "detail"})
        try:
            ms_auth.poll_device_code_token(VALID_CID, "device-x", interval=1, expires_in=900)
            check(False, f"{error_code} 应停止轮询")
        except expected_type as exc:
            check(expected_text in str(exc), f"{error_code} 抛出对应中文提示")

# 6. 取消事件立即停止且不请求
cancel_event = threading.Event()
cancel_event.set()
with patch("launcher.ms_auth.requests.post") as post:
    try:
        ms_auth.poll_device_code_token(VALID_CID, "device-cancel", cancel_event=cancel_event)
        check(False, "已取消的轮询应抛出 DeviceCodeCancelled")
    except ms_auth.DeviceCodeCancelled:
        check(True, "取消事件停止设备码轮询")
    check(post.call_count == 0, "取消后不发起 token 请求")

# 7. 成功 token 后继续 Xbox/XSTS/Minecraft/profile 交换并返回启动器所需 profile
fake_parent = types.ModuleType("minecraft_launcher_lib")
fake_ma = types.ModuleType("minecraft_launcher_lib.microsoft_account")
fake_ma.authenticate_with_xbl = lambda access_token: {
    "Token": "xbl-token",
    "DisplayClaims": {"xui": [{"uhs": "user-hash"}]},
}
fake_ma.authenticate_with_xsts = lambda xbl_token: {"Token": "xsts-token"}
fake_ma.authenticate_with_minecraft = lambda userhash, xsts_token: {"access_token": "mc-access"}
fake_ma.get_profile = lambda access_token: {
    "id": "profile-uuid",
    "name": "MsPlayer",
    "skins": [{"state": "ACTIVE", "url": "https://example.invalid/skin.png"}],
}
fake_parent.microsoft_account = fake_ma
old_modules = {
    "minecraft_launcher_lib": sys.modules.get("minecraft_launcher_lib"),
    "minecraft_launcher_lib.microsoft_account": sys.modules.get("minecraft_launcher_lib.microsoft_account"),
}
sys.modules["minecraft_launcher_lib"] = fake_parent
sys.modules["minecraft_launcher_lib.microsoft_account"] = fake_ma
try:
    profile = ms_auth.complete_minecraft_profile_from_msa("msa-access", "msa-refresh")
    check(profile["id"] == "profile-uuid", "设备码 token 后获取 Minecraft profile id")
    check(profile["name"] == "MsPlayer", "设备码 token 后获取 Minecraft 用户名")
    check(profile["access_token"] == "mc-access", "保留 Minecraft access_token")
    check(profile["refresh_token"] == "msa-refresh", "保留 MSA refresh_token")
    check(len(profile["skins"]) == 1, "保留 profile skins 供后续账户保存")
finally:
    for name, module in old_modules.items():
        if module is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = module

if FAILURES:
    print(f"UI16_PROTOCOL_FAILED: {len(FAILURES)} failures")
    for msg in FAILURES:
        print(" -", msg)
    sys.exit(1)
print("UI16_DEVICE_CODE_PROTOCOL_ALL_PASSED")
