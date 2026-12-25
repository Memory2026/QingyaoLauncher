"""启动参数组装、命令后处理与游戏进程管理。

mclib 8.0 已核实：
- command.get_minecraft_command(version, minecraft_directory, options) -> list[str]
- options 至少需要 username / uuid / token；可选 executablePath、jvmArguments、
  gameDirectory、nativesDirectory、launcherName、launcherVersion 等。
- mclib 内部把 ${user_type} 硬编码为 "msa"、${user_properties} 硬编码为 "{}"，
  外置登录（V3）需在生成命令后用 external_auth.apply_external_to_command 后处理。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading

from . import config as config_mod
from . import external_auth


def _coerce_arg(value) -> str:
    """把命令行单个元素规范化为字符串（最后一道防线）。

    mclib 8.0 正常只产出 str；但 Java 探测/配置链路可能混入 dict
    （例如误把 java_detect.resolve_java 返回的候选 dict 当作可执行路径）。
    dict 优先提取常见路径/参数键，其余标量按字符串转换，避免 subprocess 崩溃。
    """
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


def normalize_command(command) -> list[str]:
    """把启动命令规范化为纯字符串列表，供日志展示与 subprocess 使用。

    - 接受 list/tuple 等可迭代对象；None/字符串/字节串或不可迭代对象抛 TypeError，
      给出明确错误而不是在 subprocess 内部产生晦涩异常；
    - 每个元素经 :func:`_coerce_arg` 转为 str，dict 候选会尝试提取 path 等键。
    """
    if command is None or isinstance(command, (str, bytes)):
        raise TypeError(f"启动命令必须是字符串列表，收到 {type(command).__name__}")
    try:
        items = list(command)
    except TypeError as exc:
        raise TypeError(f"启动命令不可迭代：{exc}") from exc
    return [_coerce_arg(item) for item in items]


def _java_executable(java_path) -> str:
    """把 Java 路径入参规范化为可执行文件字符串；兼容误传候选 dict 的情况。"""
    if isinstance(java_path, dict):
        for key in ("path", "executablePath", "executable"):
            cand = java_path.get(key)
            if isinstance(cand, str) and cand.strip():
                return cand
        return "java"
    if isinstance(java_path, str) and java_path.strip():
        return java_path
    return "java"


def build_options(
    auth_cfg: dict,
    username: str,
    uuid: str,
    game_dir: str,
    java_path: str,
    memory_mb: int,
    jvm_args: list[str],
    version: str,
    install_root: str | None = None,
) -> dict:
    """根据 auth.mode 组装 mclib options。V1/MVP 仅 offline 真正可用。

    r7.8 版本隔离：``game_dir`` 是**实例运行目录**（--gameDir），``install_root`` 是
    游戏安装根（versions/libraries/assets 所在目录，即 mclib 的 minecraft_directory）。
    两者分开后，多个实例可以共用同一份游戏本体，但模组/存档/配置互不可见。
    """
    mode = (auth_cfg or {}).get("mode", "offline")
    natives_root = os.path.abspath(install_root) if install_root else game_dir
    memory_mb = int(memory_mb or 2048)
    jvm_args_str = [_coerce_arg(a) for a in (jvm_args or [])]
    jvm = [f"-Xms{max(512, memory_mb // 2)}m", f"-Xmx{memory_mb}m"] + jvm_args_str

    if mode == "offline":
        return {
            "username": username,
            "uuid": uuid,
            # 离线模式占位 token：mclib 会替换 ${auth_access_token}，游戏离线校验不使用它
            "token": "0",
            "executablePath": _java_executable(java_path),
            "defaultExecutablePath": "java",
            "gameDirectory": game_dir,
            "nativesDirectory": os.path.join(natives_root, "versions", version, "natives"),
            "jvmArguments": jvm,
            "launcherName": config_mod.APP_NAME,
            "launcherVersion": "1.0.0-mvp",
        }

    if mode == "external":
        ext = (auth_cfg or {}).get("external", {}) or {}
        username = username or str(ext.get("username") or "")
        uuid = uuid or str(ext.get("profile_uuid") or "")
        access_token = str(ext.get("access_token") or "")
        if not access_token:
            raise ValueError("外置账户尚未登录：请先在「账户」页完成 Yggdrasil 登录。")
        if not username or not uuid:
            raise ValueError("外置账户角色信息不完整：缺少用户名或 profile UUID。")
        return external_auth.build_external_options(
            username=username,
            uuid=uuid,
            access_token=access_token,
            game_dir=game_dir,
            java_path=java_path,
            memory_mb=memory_mb,
            jvm_args=jvm_args_str,
            version=version,
            install_root=natives_root,
            agent_jar=ext.get("agent_jar", ""),
            server_url=ext.get("server_url", ""),
            user_properties=ext.get("user_properties", "{}"),
        )

    if mode == "microsoft":
        ms = (auth_cfg or {}).get("microsoft", {}) or {}
        access_token = ms.get("access_token", "")
        if not access_token:
            raise ValueError("微软账户尚未登录：请先在「账户」页完成微软授权登录。")
        return {
            "username": username,
            "uuid": uuid,
            # mclib 命令模板会把该值替换到 ${auth_access_token}；user_type 固定为 msa。
            "token": access_token,
            "executablePath": _java_executable(java_path),
            "defaultExecutablePath": "java",
            "gameDirectory": game_dir,
            "nativesDirectory": os.path.join(natives_root, "versions", version, "natives"),
            "jvmArguments": jvm,
            "launcherName": config_mod.APP_NAME,
            "launcherVersion": "1.0.0-mvp",
        }

    raise ValueError(f"未知 auth.mode: {mode}")


def build_command(version: str, minecraft_directory: str, options: dict) -> list[str]:
    """生成启动命令。

    ``minecraft_directory`` 必须是**版本定义根**（含 versions/<版本>/<版本>.json、libraries、
    assets 的目录）；游戏实际运行目录由 ``options["gameDirectory"]`` 决定（实例目录）。
    mclib 的 ``get_minecraft_command`` 会按前者解析版本 JSON 与库路径，并把后者写进
    ``--gameDir``，所以这两个参数不能混用。
    """
    from minecraft_launcher_lib import command as mcl_command

    command = mcl_command.get_minecraft_command(version, minecraft_directory, options)
    return apply_platform_jvm_args(command)


#: macOS 上 LWJGL 3 / GLFW 必须在主线程启动，否则游戏窗口一出来就崩（GLFW 官方要求）。
#: PCL2、HMCL 这类启动器同样会补这一条，mclib 自己不补。
MACOS_FIRST_THREAD_ARG = "-XstartOnFirstThread"


def apply_platform_jvm_args(command: list[str]) -> list[str]:
    """按平台补 JVM 参数。目前只处理 macOS 的 ``-XstartOnFirstThread``。

    ``command[0]`` 是 java 可执行文件，JVM 参数必须插在它后面、主类前面。
    已经带了这个参数就不重复加（用户可能在「版本设置」里自己写过）。
    """
    if sys.platform != "darwin" or not command:
        return command
    if MACOS_FIRST_THREAD_ARG in command:
        return command
    return [command[0], MACOS_FIRST_THREAD_ARG, *command[1:]]


def post_process_command(command: list[str], auth_cfg: dict) -> list[str]:
    """认证相关命令后处理。offline 原样返回；external 替换 userType/userProperties。"""
    mode = (auth_cfg or {}).get("mode", "offline")
    if mode == "external":
        props = ((auth_cfg or {}).get("external", {}) or {}).get("user_properties", "{}")
        return external_auth.apply_external_to_command(command, props)
    return command


def launch_game(command: list[str], cwd: str, log_queue) -> subprocess.Popen:
    """启动游戏进程并把 stdout/stderr 逐行放入队列。"""
    # 启动前最后一道防线：subprocess 只接收纯字符串列表，dict 元素在此被规范化
    command = normalize_command(command)
    if not command:
        raise ValueError("启动命令为空，无法启动游戏")
    creationflags = 0
    if os.name == "nt":
        # 隐藏 mclib/Java 子进程可能弹出的多余控制台窗口（游戏窗口本身不受影响）
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        command,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=creationflags,
    )

    def reader() -> None:
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                log_queue.put(("log", line.rstrip("\n")))
        except Exception as exc:  # noqa: BLE001
            log_queue.put(("log", f"[日志读取异常] {exc}"))
        finally:
            code = proc.wait()
            log_queue.put(("exit", code))

    threading.Thread(target=reader, daemon=True).start()
    return proc


def stop_process(proc: subprocess.Popen, timeout: float = 5.0) -> None:
    """优雅终止；超时后强制 kill。"""
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass
