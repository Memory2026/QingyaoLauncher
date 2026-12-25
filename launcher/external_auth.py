"""V3 预留：外置账户（Yggdrasil / Authlib Injector / 皮肤站）登录骨架。

本模块在 MVP 中【不会被 GUI 实际调用】，也没有对真实皮肤站联调；
它把 V3 需要的请求函数、启动参数组装与命令后处理先写好并通过静态检查，
方便后续接入。所有端点以所用皮肤站官方文档 / Yggdrasil 规范为准，不要把这里的
示例地址当成通用真理。

已核实来源（2026-12-21）：
- authlib-injector 官方仓库 https://github.com/yushijinhun/authlib-injector
- LittleSkin 外置登录手册 https://manual.littleskin.cn/yggdrasil/
  （Yggdrasil API 地址示例 https://littleskin.cn/api/yggdrasil ）
- 启动器接入社区文档 https://authlib.angelic.industries/
- mclib 8.0 源码：microsoft_account.py 仅微软 OAuth；包导出无 external/yggdrasil 模块；
  command.py 中 ${user_type} 硬编码为 "msa"、${user_properties} 硬编码为 "{}"，
  因此外置登录必须在 mclib 生成命令后做后处理。

安全与合规：
- 不内置任何他人皮肤站账号/密码；密码与 access_token 不得明文写入 config.json，
  V3 应使用 keyring/DPAPI 等系统密钥存储。
- 外置登录是皮肤站/服务端自愿的 Yggdrasil 认证体系，不能绕过正版验证，
  也不能用来登录正版服务器；外置账户与微软正版账户并存、互不替代。
"""
from __future__ import annotations

import base64
import json
import os

import requests

from . import config as config_mod

# 标准 Yggdrasil 路径（以皮肤站文档为准；不同站点可能有前缀差异）
#: r9.16：默认皮肤站（LittleSkin 公开 API 根，2026-12-25 实测 200 且返回 meta）
DEFAULT_SERVER = "https://littleskin.cn/api/yggdrasil"
#: 注册页（用户消息里给的就是这个地址）
REGISTER_URL = "https://littleskin.cn/auth/register"
#: 随包内置的 authlib-injector 文件名（assets/authlib 下）
AGENT_JAR_NAME = "authlib-injector-1.2.8.jar"

#: r9.16 实测修正：LittleSkin 走标准 Blessing Skin 路由
#: /authserver/authenticate 而不是 /auth/authenticate（后者实测 404）
PATH_AUTHENTICATE = "/authserver/authenticate"
PATH_REFRESH = "/authserver/refresh"
PATH_VALIDATE = "/authserver/validate"
PATH_INVALIDATE = "/authserver/invalidate"
PATH_PROFILE = "/sessionserver/session/minecraft/profile/{uuid}"


def bundled_agent_jar() -> str:
    """包内自带的 authlib-injector 绝对路径；找不到返回空串（界面会如实提示）。"""
    try:
        from . import branding

        path = os.path.join(branding.assets_dir(), "authlib", AGENT_JAR_NAME)
        return path if os.path.isfile(path) else ""
    except Exception:  # noqa: BLE001
        return ""


def resolve_agent_jar(user_value: str = "") -> str:
    """优先用用户填的路径；没填或文件不存在就用包内自带的那份。"""
    cand = (user_value or "").strip()
    if cand:
        cand_abs = os.path.abspath(cand)
        if os.path.isfile(cand_abs):
            return cand_abs
    return bundled_agent_jar()


def _root(server_url: str) -> str:
    return (server_url or "").rstrip("/")


def _coerce_arg(value) -> str:
    """与 launcher._coerce_arg 同构的轻量兜底，避免循环导入。"""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, dict):
        for key in ("path", "executablePath", "executable", "value", "arg", "command", "cmd"):
            cand = value.get(key)
            if isinstance(cand, str) and cand.strip():
                return cand
        try:
            return json.dumps(value, ensure_ascii=False)
        except Exception:  # noqa: BLE001
            return str(value)
    if value is None:
        return ""
    return str(value)


def _java_executable(java_path) -> str:
    """兼容误传 Java 候选 dict 的情况，取其中的可执行路径字符串。"""
    if isinstance(java_path, dict):
        for key in ("path", "executablePath", "executable"):
            cand = java_path.get(key)
            if isinstance(cand, str) and cand.strip():
                return cand
        return "java"
    if isinstance(java_path, str) and java_path.strip():
        return java_path
    return "java"


def yggdrasil_authenticate(server_url: str, username: str, password: str, timeout: int = 20) -> dict:
    """账号密码登录（Yggdrasil Authenticate）。

    返回皮肤站 JSON，通常含 accessToken/clientToken/selectedProfile/availableProfiles。
    注意：密码仅在本次请求中使用，调用方不得持久化明文密码。
    """
    payload = {
        "username": username,
        "password": password,
        "agent": {"name": "Minecraft", "version": 1},
        "requestUser": True,
    }
    resp = requests.post(_root(server_url) + PATH_AUTHENTICATE, json=payload, timeout=timeout)
    resp.raise_for_status()
    return resp.json()


def yggdrasil_refresh(server_url: str, access_token: str, client_token: str, timeout: int = 20) -> dict:
    """刷新 accessToken（Yggdrasil Refresh）。"""
    payload = {"accessToken": access_token, "clientToken": client_token, "requestUser": True}
    resp = requests.post(_root(server_url) + PATH_REFRESH, json=payload, timeout=timeout)
    resp.raise_for_status()
    return resp.json()


def yggdrasil_validate(server_url: str, access_token: str, client_token: str, timeout: int = 20) -> bool:
    """校验 token 是否有效（Yggdrasil Validate）。"""
    payload = {"accessToken": access_token, "clientToken": client_token}
    resp = requests.post(_root(server_url) + PATH_VALIDATE, json=payload, timeout=timeout)
    return resp.status_code == 204


def yggdrasil_profile(server_url: str, uuid: str, timeout: int = 20) -> dict:
    """获取角色资料（含 textures base64，可解码出皮肤/披风 URL）。"""
    resp = requests.get(_root(server_url) + PATH_PROFILE.format(uuid=uuid), timeout=timeout)
    resp.raise_for_status()
    return resp.json()


def login_and_store(cfg: dict, server: str, username: str, password: str,
                    agent_hint: str = "") -> tuple:
    """登录皮肤站并把令牌写进 ``cfg``（**不保存密码**）。

    返回 ``(ok, 给人看的一句话, 账户条目)``。网络/账号问题时 ok=False 且带中文原因。
    """
    server = (server or DEFAULT_SERVER).strip() or DEFAULT_SERVER
    username = (username or "").strip()
    try:
        response = yggdrasil_authenticate(server, username, password)
    except Exception as exc:  # noqa: BLE001
        code = getattr(getattr(exc, "response", None), "status_code", 0)
        detail = ""
        try:
            detail = str((exc.response.json() or {}).get("errorMessage") or "")
        except Exception:  # noqa: BLE001
            detail = ""
        if code == 403:
            return False, "账号或密码不对。还没注册过就先点「去 LittleSkin 注册」。", {}
        if code == 404:
            return False, "服务器地址不对：LittleSkin 要填 https://littleskin.cn/api/yggdrasil", {}
        if code:
            return False, f"皮肤站返回 {code}：{detail or '登录失败'}", {}
        return False, f"连不上皮肤站：{type(exc).__name__}: {exc}", {}

    profile = selected_profile_from_response(response) or {}
    uuid = str(profile.get("id") or "")
    skin_url, skin_model = "", ""
    if uuid:
        try:
            full = yggdrasil_profile(server, uuid)
            skin_url = skin_url_from_profile(full)
            skin_model = skin_model_from_profile(full) or "classic"
        except Exception:  # noqa: BLE001
            pass

    auth = cfg.setdefault("auth", {})
    ext = auth.setdefault("external", {})
    ext.update({
        "server_url": server, "username": username,
        "access_token": str(response.get("accessToken") or ""),
        "client_token": str(response.get("clientToken") or ""),
        "uuid": uuid, "profile_uuid": uuid,
        "agent_jar": resolve_agent_jar(agent_hint),
        "skin_url": skin_url, "model": skin_model or "classic",
    })
    auth["mode"] = "external"
    acc_id = f"external-{uuid or username}"
    entry = {
        "id": acc_id, "mode": "external",
        "name": str(profile.get("name") or username), "uuid": uuid,
        "skin_url": skin_url, "model": skin_model or "classic", "cape_url": "",
    }
    accounts = auth.setdefault("accounts", [])
    for i, acc in enumerate(list(accounts)):
        if isinstance(acc, dict) and (acc.get("id") == acc_id or (uuid and acc.get("uuid") == uuid)):
            accounts[i] = entry
            break
    else:
        accounts.append(entry)
    auth["active_account_id"] = acc_id
    return True, f"已登录：{entry['name']}（LittleSkin 皮肤站）", entry


def selected_profile_from_response(response: dict) -> dict:
    """从 Authenticate/Refresh 响应中取当前角色；没有 selectedProfile 时取第一个可用角色。"""
    profile = response.get("selectedProfile")
    if isinstance(profile, dict) and profile.get("id"):
        return profile
    profiles = response.get("availableProfiles") or []
    for item in profiles:
        if isinstance(item, dict) and item.get("id"):
            return item
    return {}


def skin_url_from_profile(profile: dict | None) -> str:
    """从 Yggdrasil profile 的 properties.textures 解码当前皮肤 URL；失败返回空串。"""
    if not isinstance(profile, dict):
        return ""
    props = profile.get("properties") or {}
    textures = props.get("textures")
    if isinstance(textures, list):
        textures = textures[0] if textures else ""
    if not isinstance(textures, str) or not textures:
        return ""
    try:
        decoded = base64.b64decode(textures + "==").decode("utf-8", errors="ignore")
        data = json.loads(decoded)
        return str(data.get("textures", {}).get("SKIN", {}).get("url") or "")
    except Exception:
        return ""


def skin_model_from_profile(profile: dict | None) -> str:
    """从 Yggdrasil profile 的 textures 元数据取皮肤模型：``slim`` / ``classic`` / ``""``。

    依据 ``textures.SKIN.metadata.model``，**不靠文件名/账户名猜**。
    """
    if not isinstance(profile, dict):
        return ""
    props = profile.get("properties") or {}
    textures = props.get("textures")
    if isinstance(textures, list):
        textures = textures[0] if textures else ""
    if not isinstance(textures, str) or not textures:
        return ""
    try:
        decoded = base64.b64decode(textures + "==").decode("utf-8", errors="ignore")
        data = json.loads(decoded)
        model = str((data.get("textures", {}).get("SKIN", {}) or {}).get(
            "metadata", {}).get("model") or "").strip().lower()
        if model in ("slim", "classic"):
            return model
        return ""
    except Exception:
        return ""


def user_properties_json(response: dict) -> str:
    """把 Yggdrasil 响应中的 user.properties 转成启动命令可使用的 JSON 字符串。"""
    user = response.get("user") or {}
    props = user.get("properties") or {}
    if isinstance(props, str):
        return props
    try:
        return json.dumps(props, ensure_ascii=False)
    except Exception:  # noqa: BLE001
        return "{}"


def external_jvm_arguments(agent_jar: str, server_url: str, prefetched: str | None = None) -> list[str]:
    """组装 authlib-injector Java Agent 参数。

    标准形式：-javaagent:<agent_jar 路径>=<认证服务器 API 根地址>
    可选：-Dauthlibinjector.yggdrasil.prefetched=<Base64(API 元数据 JSON)>
    """
    agent_jar = _coerce_arg(agent_jar)
    server_url = _coerce_arg(server_url)
    args = [f"-javaagent:{os.path.abspath(agent_jar)}={_root(server_url)}"]
    if prefetched:
        args.append(f"-Dauthlibinjector.yggdrasil.prefetched={prefetched}")
    return args


def build_external_options(
    username: str,
    uuid: str,
    access_token: str,
    game_dir: str,
    java_path: str,
    memory_mb: int,
    jvm_args: list[str],
    version: str,
    agent_jar: str = "",
    install_root: str = "",
    server_url: str = "",
    user_properties: dict | str | None = None,
) -> dict:
    """组装外置账户启动 options（供 launcher.build_options 的 external 分支调用）。

    与离线分支的差异：token 用皮肤站 accessToken；jvmArguments 注入 agent；
    user_properties 由 post_process_command 写入命令行。
    """
    agent_jar = resolve_agent_jar(agent_jar)
    props = user_properties
    if isinstance(props, dict):
        props = json.dumps(props, ensure_ascii=False)
    props = props or "{}"
    jvm = [f"-Xms{max(512, memory_mb // 2)}m", f"-Xmx{memory_mb}m"] + [
        _coerce_arg(a) for a in (jvm_args or [])
    ]
    if agent_jar and server_url:
        jvm += external_jvm_arguments(agent_jar, server_url)
    return {
        "username": username,
        "uuid": uuid,
        "token": access_token,
        "executablePath": _java_executable(java_path),
        "defaultExecutablePath": "java",
        "gameDirectory": game_dir,
        "nativesDirectory": os.path.join(install_root or game_dir, "versions", version, "natives"),
        "jvmArguments": jvm,
        "launcherName": config_mod.APP_NAME,
        "launcherVersion": "1.0.0-mvp",
        "_external_user_properties": props,
    }


def apply_external_to_command(command: list[str], user_properties_json: str) -> list[str]:
    """对 mclib 生成的命令列表做外置登录后处理（原地修改并返回）。

    - --userType 后的值改为 "mojang"（Yggdrasil 体系）；
    - --userProperties 后的值改为皮肤站返回的属性 JSON 字符串（通常为 "{}"）。
    注意：mclib 8.0 把这两个值硬编码为 msa / {}，所以必须在 get_minecraft_command 之后替换。
    """
    result = list(command)
    for i, token in enumerate(result):
        if token == "--userType" and i + 1 < len(result):
            result[i + 1] = "mojang"
        elif token == "--userProperties" and i + 1 < len(result):
            result[i + 1] = user_properties_json or "{}"
    # 兜底：保证返回值是纯字符串列表（防御命令中混入 dict 元素）
    return [_coerce_arg(t) for t in result]
