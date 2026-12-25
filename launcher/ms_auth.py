"""微软 OAuth 本地回调监听辅助。

mclib 8.0 的 microsoft_account 只负责生成 PKCE 登录 URL、解析授权码和换取令牌，
不启动本地 HTTP 服务。这里仅在用户配置的 redirect_uri 是本机 HTTP 地址时，
启动一个临时、仅监听 127.0.0.1 的回调服务器；不收集令牌、不写日志。
"""
from __future__ import annotations

import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import requests

# 微软官方设备授权流默认使用 common 租户；UI16 不额外暴露 tenant 输入框。
TENANT = "common"
DEVICE_CODE_URL = f"https://login.microsoftonline.com/{TENANT}/oauth2/v2.0/devicecode"
TOKEN_URL = f"https://login.microsoftonline.com/{TENANT}/oauth2/v2.0/token"
# XboxLive.signin 用于后续 Xbox/Minecraft 交换；openid/profile/offline_access
# 对应官方设备码响应中的 id_token、用户资料和刷新令牌能力。
DEVICE_CODE_SCOPE = "XboxLive.signin offline_access openid profile"
_CLIENT_ID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


class DeviceCodeCancelled(Exception):
    """用户取消设备码轮询。"""


def is_valid_azure_client_id(value: str | None) -> bool:
    """Azure 应用（客户端）ID 通常是 UUID；短昵称/`gvds` 不应被当作有效凭据。"""
    return bool(value and _CLIENT_ID_RE.fullmatch(str(value).strip()))


def request_device_code(client_id: str, scope: str = DEVICE_CODE_SCOPE) -> dict:
    """请求微软设备码。成功返回 device_code/user_code/verification_uri/expires_in/interval。"""
    client_id = str(client_id or "").strip()
    if not is_valid_azure_client_id(client_id):
        raise ValueError("client_id 不是有效的 Azure 应用 ID（通常为 UUID 格式）。")
    response = requests.post(
        DEVICE_CODE_URL,
        data={"client_id": client_id, "scope": scope},
        timeout=15,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        data = response.json()
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"设备码请求失败（HTTP {response.status_code}），请检查网络后重试。") from exc
    if not isinstance(data, dict) or "device_code" not in data:
        raise RuntimeError(str(data.get("error_description") or data.get("error") or "微软未返回设备码。"))
    return data


def poll_device_code_token(
    client_id: str,
    device_code: str,
    interval: int = 5,
    expires_in: int = 900,
    cancel_event: threading.Event | None = None,
    status_callback=None,
) -> dict:
    """轮询微软 token 端点；只返回令牌响应，不记录令牌。"""
    deadline = time.monotonic() + max(30, int(expires_in or 900))
    current_interval = max(1, int(interval or 5))
    def wait_interval(seconds: int) -> bool:
        """等待轮询间隔；有取消事件时可立即被唤醒。返回 True 表示已取消。"""
        wait_seconds = max(1, int(seconds or 1))
        if cancel_event is not None:
            return bool(cancel_event.wait(wait_seconds))
        time.sleep(wait_seconds)
        return False

    while True:
        if cancel_event is not None and cancel_event.is_set():
            raise DeviceCodeCancelled("已取消设备码登录。")
        if time.monotonic() >= deadline:
            raise TimeoutError("验证码已过期，请重新获取。")
        response = requests.post(
            TOKEN_URL,
            data={
                "client_id": client_id,
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "device_code": device_code,
            },
            timeout=15,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        try:
            data = response.json()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"设备码轮询响应解析失败（HTTP {response.status_code}）。") from exc
        if isinstance(data, dict) and data.get("access_token"):
            return data
        error = str(data.get("error") or "") if isinstance(data, dict) else ""
        if error == "authorization_pending":
            if status_callback is not None:
                status_callback("正在等待你在网页中完成登录和授权…")
            if wait_interval(current_interval):
                raise DeviceCodeCancelled("已取消设备码登录。")
            continue
        if error == "slow_down":
            # RFC 8628 / 微软错误要求客户端降低轮询频率；至少在当前间隔上增加 5 秒。
            try:
                suggested_interval = int(data.get("interval") or 0)
            except (TypeError, ValueError):
                suggested_interval = 0
            current_interval = max(current_interval + 5, suggested_interval)
            if wait_interval(current_interval):
                raise DeviceCodeCancelled("已取消设备码登录。")
            continue
        if error == "authorization_declined":
            raise PermissionError("你已拒绝授权，设备码登录已停止；可重新获取验证码再试。")
        if error == "bad_verification_code":
            raise RuntimeError("微软无法识别本次设备码，请刷新验证码后重试。")
        if error == "expired_token":
            raise TimeoutError("设备码已过期，请重新获取验证码。")
        raise RuntimeError(str(data.get("error_description") or error or "设备码登录失败。"))


def complete_minecraft_profile_from_msa(access_token: str, refresh_token: str = "") -> dict:
    """用设备码/刷新得到的 MSA access_token 复用 mclib 的 Xbox/Minecraft 交换链路。"""
    from minecraft_launcher_lib import microsoft_account as ma

    xbl_request = ma.authenticate_with_xbl(access_token)
    xbl_token = xbl_request["Token"]
    userhash = xbl_request["DisplayClaims"]["xui"][0]["uhs"]
    xsts_request = ma.authenticate_with_xsts(xbl_token)
    xsts_token = xsts_request["Token"]
    account_request = ma.authenticate_with_minecraft(userhash, xsts_token)
    if "access_token" not in account_request:
        raise ma.AzureAppNotPermitted()
    profile = ma.get_profile(account_request["access_token"])
    if isinstance(profile, dict) and profile.get("error") == "NOT_FOUND":
        raise ma.AccountNotOwnMinecraft()
    profile["access_token"] = account_request["access_token"]
    profile["refresh_token"] = refresh_token
    return profile


class CallbackState:
    def __init__(self, expected_state: str, host: str, port: int, path: str) -> None:
        self.expected_state = expected_state
        self.host = host
        self.port = port
        self.path = path
        self.event = threading.Event()
        self.code: str | None = None
        self.state: str | None = None
        self.error: str | None = None
        self.server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def stop(self) -> None:
        server = self.server
        if server is not None:
            try:
                server.shutdown()
            except Exception:
                pass
            try:
                server.server_close()
            except Exception:
                pass
        self.server = None


def local_callback_spec(redirect_uri: str) -> tuple[str, int, str] | None:
    """返回可监听的 (host, port, path)；非本机 HTTP 回调返回 None。"""
    parsed = urlparse(redirect_uri or "")
    if parsed.scheme != "http":
        return None
    host = (parsed.hostname or "127.0.0.1").lower()
    if host not in {"localhost", "127.0.0.1", "::1"}:
        return None
    # 80 端口在多数系统需要管理员权限，且常见 Azure 桌面应用使用随机高端口。
    port = parsed.port or 80
    if port == 80:
        return None
    path = parsed.path or "/callback"
    return host, port, path


def start_callback_server(redirect_uri: str, expected_state: str) -> CallbackState | None:
    spec = local_callback_spec(redirect_uri)
    if spec is None:
        return None
    host, port, path = spec
    state = CallbackState(expected_state, host, port, path)

    def handler_factory() -> type[BaseHTTPRequestHandler]:
        class CallbackHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                request_path = urlparse(self.path).path
                if request_path != path:
                    self.send_response(404)
                    self.end_headers()
                    self.wfile.write(b"Not Found")
                    return
                query = parse_qs(urlparse(self.path).query)
                if "error" in query:
                    state.error = str(query.get("error_description") or query.get("error") or "授权被拒绝")
                    state.event.set()
                    self._respond(False, "授权失败，可返回启动器查看错误。")
                    return
                if "code" in query:
                    state.code = str(query["code"][0])
                    state.state = str(query.get("state", [""])[0])
                    state.event.set()
                    self._respond(True, "授权成功，请返回启动器完成登录。")
                    return
                self._respond(False, "未收到授权码。")

            def _respond(self, ok: bool, message: str) -> None:
                body = message.encode("utf-8")
                self.send_response(200 if ok else 400)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: object) -> None:
                # 回调 URL 可能含 code，禁止写入控制台/日志。
                return

        return CallbackHandler

    server = ThreadingHTTPServer((host, port), handler_factory())
    server.daemon_threads = True
    state.server = server
    state._thread = threading.Thread(target=server.serve_forever, daemon=True)
    state._thread.start()
    return state
