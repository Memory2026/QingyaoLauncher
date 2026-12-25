"""账号「验证会话」：判断已保存的账号令牌是否还能用（只读校验，不写配置）。

三种账号各有各的校验方式：

* ``offline``：本地用户名 + 固定算法 UUID，不经过任何服务器 → 直接告诉用户“无需验证”。
* ``microsoft``：用刷新令牌去微软 token 端点换一次 access_token。换得到就是有效；
  返回 ``invalid_grant`` 之类就是过期/被撤销，需要重新登录。
* ``external``（Yggdrasil / LittleSkin 等）：先 ``authserver/validate``；
  过期再试一次 ``authserver/refresh``，刷新成功也算有效。

返回值统一是 ``(kind, text)``，``kind`` 取值：
``valid`` / ``refreshed`` / ``expired`` / ``offline`` / ``network`` / ``unknown``。
界面只显示 ``text``，不显示令牌。
"""
from __future__ import annotations

from . import external_auth

MS_TOKEN_URL = "https://login.microsoftonline.com/common/oauth2/v2.0/token"
MS_SCOPE = "XboxLive.signin offline_access"

TEXTS = {
    "offline": "离线账号无需验证：用户名与 UUID 都在本地生成，不经过任何服务器。",
    "valid": "会话有效，可以继续使用。",
    "refreshed": "原会话已过期，已自动刷新成功，可以继续使用。",
    "expired": "会话已过期，需要重新登录这个账号。",
    "network": "网络不通，暂时无法验证会话；检查网络后再试。",
    "no_token": "这个账号没有保存令牌，请重新登录。",
    "no_client_id": "还没有配置应用 ID，无法验证正版会话；先在「高级选项」里填一次。",
    "unknown": "验证会话失败。",
}


def _microsoft_refresh(client_id: str, refresh_token: str, timeout: int = 20) -> tuple[str, str]:
    """用刷新令牌换 access_token；返回 (kind, text)。"""
    try:
        import requests
    except ImportError:  # pragma: no cover - 依赖缺失属环境问题
        return "unknown", "缺少 requests 依赖，无法验证正版会话。"
    try:
        resp = requests.post(
            MS_TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "client_id": client_id,
                "refresh_token": refresh_token,
                "scope": MS_SCOPE,
            },
            timeout=timeout,
        )
    except Exception as exc:  # noqa: BLE001 - 网络层统一按网络失败处理
        return "network", f"{TEXTS['network']}（{type(exc).__name__}）"
    if resp.status_code == 200:
        try:
            data = resp.json()
        except Exception:  # noqa: BLE001
            data = {}
        if data.get("access_token"):
            return "valid", TEXTS["valid"]
        return "unknown", TEXTS["unknown"]
    code = ""
    try:
        code = str((resp.json() or {}).get("error", ""))
    except Exception:  # noqa: BLE001
        code = ""
    if code in ("invalid_grant", "interaction_required", "invalid_request"):
        return "expired", TEXTS["expired"]
    return "unknown", f"{TEXTS['unknown']}（HTTP {resp.status_code}{('，' + code) if code else ''}）"


def validate_account(cfg: dict, acc: dict, timeout: int = 20) -> tuple[str, str]:
    """校验一个账号的会话是否还有效。不会修改 cfg。"""
    acc = acc or {}
    mode = str(acc.get("mode") or "offline")
    if mode == "offline":
        return "offline", TEXTS["offline"]

    if mode == "microsoft":
        refresh_token = str(acc.get("refresh_token") or "").strip()
        if not refresh_token:
            return "expired", TEXTS["no_token"]
        client_id = str(acc.get("client_id") or "").strip()
        if not client_id:
            try:
                from . import config as cfg_mod

                client_id = str(getattr(cfg_mod, "DEFAULT_MICROSOFT_CLIENT_ID", "") or "").strip()
            except Exception:  # noqa: BLE001
                client_id = ""
        if not client_id:
            try:
                from .ms_login_simple import get_client_id

                client_id = get_client_id(cfg)
            except Exception:  # noqa: BLE001
                client_id = ""
        if not client_id:
            return "unknown", TEXTS["no_client_id"]
        return _microsoft_refresh(client_id, refresh_token, timeout=timeout)

    if mode == "external":
        server_url = str(acc.get("server_url") or "").strip()
        access_token = str(acc.get("access_token") or "").strip()
        client_token = str(acc.get("client_token") or "").strip()
        if not server_url or not access_token:
            return "expired", TEXTS["no_token"]
        try:
            ok = external_auth.yggdrasil_validate(server_url, access_token, client_token, timeout=timeout)
        except Exception as exc:  # noqa: BLE001
            return "network", f"{TEXTS['network']}（{type(exc).__name__}）"
        if ok:
            return "valid", TEXTS["valid"]
        try:
            refreshed = external_auth.yggdrasil_refresh(server_url, access_token, client_token, timeout=timeout)
        except Exception as exc:  # noqa: BLE001
            return "network", f"{TEXTS['network']}（{type(exc).__name__}）"
        if refreshed and (refreshed.get("accessToken") or refreshed.get("access_token")):
            return "refreshed", TEXTS["refreshed"]
        return "expired", TEXTS["expired"]

    return "unknown", f"{TEXTS['unknown']}（未知账号类型 {mode}）"
