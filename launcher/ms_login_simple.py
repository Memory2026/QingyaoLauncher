"""微软登录“极简版”公共逻辑（UI 无关，Tk / Qt 共用）。

用户要求：不要 client_id / tenant / 验证码区这些技术名词，**点一下就开浏览器登录**。

这里只做四件事，界面对它没有别的依赖：

1. ``get_client_id`` / ``save_client_id``：client_id 存在 ``config.json``，填一次以后不再问；
   我们**没有**可以合法预置的应用 ID（不能挪用 PCL/HMCL/其它启动器的 id），
   所以第一次必须由用户填一次，但这一步藏在「高级选项」里。
2. ``start_session``：拿设备码 → 给出 ``user_code`` 与 ``verification_uri``（由界面负责
   复制验证码、打开浏览器、显示大号验证码）。
3. ``login``：轮询 token + 换 Minecraft 档案（复用 ``ms_auth``，不改核心逻辑）。
4. ``describe_error``：把微软错误码翻成人话，界面直接显示。

微软 OAuth 必须带 client_id，这是协议要求、省不掉；能省掉的是“让用户看着它”。
"""
from __future__ import annotations

import threading

from . import ms_auth

#: 应用注册指引（微软官方文档，非第三方站点）
REGISTER_URL = "https://learn.microsoft.com/entra/identity-platform/quickstart-register-app"

#: Minecraft API 权限申请表单（微软官方 aka.ms 短链，不是启动器自建页面）
REVIEW_URL = "https://aka.ms/mce-reviewappid"
PERMISSION_TEXT = (
    "当前应用 ID 还没有 Minecraft API 权限。请到 " + REVIEW_URL +
    " 提交一次申请（免费，需等待审核），通过后即可登录。"
    "这是微软对第三方启动器的要求，不是启动器故障。"
)
NO_GAME_TEXT = "这个微软账号看起来没有购买 Minecraft（Java 版），或者档案还没建好。"

FIRST_TIME_HINT = "首次使用需要在「高级选项」里填一次应用 ID（只填一次，以后不再问）。"
WAITING_TEXT = "已打开浏览器，正在等待你在网页中完成登录…"
OPEN_FAILED_TEXT = "浏览器没能自动打开，请在浏览器里手动访问下面的网址。"

#: 错误 → (kind, 给用户看的一句话)
ERROR_TEXT: dict[str, tuple[str, str]] = {
    "cancelled": ("cancelled", "已取消登录。"),
    "declined": ("declined", "你在网页里点了拒绝，登录已停止；可以重新登录。"),
    "expired": ("expired", "验证码过期了，点「重新生成」再试。"),
    "bad_code": ("bad_code", "验证码输错了，点「重新生成」拿一个新的。"),
    "network": ("network", "网络连不上微软服务器，检查网络，或换成手机热点再试。"),
    "invalid_id": ("invalid_id", "应用 ID 格式不对（应是一串 UUID，例如 xxxxxxxx-xxxx-…）。"),
    "permission": ("permission", PERMISSION_TEXT),
    "no_game": ("no_game", NO_GAME_TEXT),
    "unknown": ("unknown", "登录失败，稍后重试。"),
}


def default_client_id() -> str:
    """预置应用 ID（config.DEFAULT_MICROSOFT_CLIENT_ID；通常为空）。"""
    try:
        from . import config as cfg_mod

        return str(getattr(cfg_mod, "DEFAULT_MICROSOFT_CLIENT_ID", "") or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def get_client_id(cfg: dict | None) -> str:
    """读取已保存的应用 ID（没有就返回空串）。"""
    try:
        return str(((cfg or {}).get("auth", {}) or {}).get("microsoft", {}).get("client_id") or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def save_client_id(cfg: dict, value: str) -> bool:
    """把应用 ID 写进 ``cfg`` 并落盘；格式不合法则不保存。"""
    value = str(value or "").strip()
    if not ms_auth.is_valid_azure_client_id(value):
        return False
    cfg.setdefault("auth", {}).setdefault("microsoft", {})["client_id"] = value
    try:
        from . import config as cfg_mod

        cfg_mod.save_config(cfg)
    except Exception:  # noqa: BLE001 - 保存失败不影响本次登录
        return True
    return True


def effective_client_id(cfg: dict | None) -> str:
    """实际使用的应用 ID：配置里填过就用配置，否则用维护者预置的默认值。"""
    return get_client_id(cfg) or default_client_id()


def has_client_id(cfg: dict | None) -> bool:
    return ms_auth.is_valid_azure_client_id(effective_client_id(cfg))


def is_prefilled() -> bool:
    """是否已预置应用 ID（True 时用户完全看不到这一步）。"""
    return ms_auth.is_valid_azure_client_id(default_client_id())


def start_session(client_id: str) -> dict:
    """拿设备码：返回 device_code / user_code / verification_uri / interval / expires_in。"""
    return ms_auth.request_device_code(str(client_id or "").strip())


def login(client_id: str, device: dict, cancel_event: threading.Event | None = None,
          on_status=None) -> dict:
    """轮询授权 → 换取 Minecraft 档案；返回 profile（含 name/id/access_token/refresh_token）。"""
    token = ms_auth.poll_device_code_token(
        str(client_id or "").strip(),
        device["device_code"],
        int(device.get("interval", 5) or 5),
        int(device.get("expires_in", 900) or 900),
        cancel_event,
        status_callback=on_status,
    )
    return ms_auth.complete_minecraft_profile_from_msa(
        token.get("access_token", ""), token.get("refresh_token", "")
    )


def is_app_not_permitted(exc: BaseException) -> bool:
    """是否“应用 ID 没有 Minecraft API 权限”。

    mclib 的 ``AzureAppNotPermitted`` 在本机可能没装，所以按类名 + 错误码字符串双判断，
    不依赖 import 成功。
    """
    names = {cls.__name__ for cls in type(exc).__mro__}
    if "AzureAppNotPermitted" in names:
        return True
    text = str(exc or "").lower()
    return any(token in text for token in (
        "azureappnotpermitted", "app_not_permitted", "appnotpermitted",
        "has not been granted permission", "not allowed to access minecraft",
    ))


def describe_error(exc: BaseException) -> tuple[str, str]:
    """把异常翻成「人话」：返回 (kind, 文案)。"""
    if is_app_not_permitted(exc):
        return ERROR_TEXT["permission"]
    if "AccountNotOwnMinecraft" in {cls.__name__ for cls in type(exc).__mro__}:
        return ERROR_TEXT["no_game"]
    if isinstance(exc, ms_auth.DeviceCodeCancelled):
        return ERROR_TEXT["cancelled"]
    if isinstance(exc, PermissionError):
        return ERROR_TEXT["declined"]
    if isinstance(exc, TimeoutError):
        return ERROR_TEXT["expired"]
    if isinstance(exc, ValueError):
        return ERROR_TEXT["invalid_id"]
    text = str(exc or "")
    if "无法识别" in text or "bad_verification_code" in text:
        return ERROR_TEXT["bad_code"]
    if "过期" in text or "expired_token" in text:
        return ERROR_TEXT["expired"]
    try:
        import requests

        if isinstance(exc, (requests.ConnectionError, requests.Timeout, requests.RequestException)):
            return ERROR_TEXT["network"]
    except Exception:  # noqa: BLE001
        pass
    if "网络" in text or "timed out" in text.lower() or "connection" in text.lower():
        return ERROR_TEXT["network"]
    kind, hint = ERROR_TEXT["unknown"]
    first_line = text.splitlines()[0] if text else ""
    return kind, f"{hint}（{first_line}）" if first_line else hint


def copy_to_clipboard(text: str) -> bool:
    """自动复制验证码：Tk 在跑就用 Tk 剪贴板，否则试 Qt，最后失败返回 False。"""
    text = str(text or "")
    if not text:
        return False
    try:
        import tkinter

        root = tkinter._default_root  # noqa: SLF001 - 只借用已有默认根窗口
        if root is not None:
            root.clipboard_clear()
            root.clipboard_append(text)
            root.update_idletasks()
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.clipboard().setText(text)
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


def open_browser(url: str) -> bool:
    """用系统默认浏览器打开微软登录页。"""
    if not url:
        return False
    try:
        import webbrowser

        return bool(webbrowser.open(url, new=2))
    except Exception:  # noqa: BLE001
        return False
