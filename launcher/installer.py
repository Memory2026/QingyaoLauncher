"""安装封装：原版、模组加载器、mrpack 整合包。

所有 mclib 导入均为懒加载，保证 `python main.py --check` 在未安装依赖时也能运行。
API 名称与签名以 minecraft-launcher-lib 8.0 包源码为准（2026-12-21 核对）：
- install.install_minecraft_version(version, minecraft_directory, callback=None)
- mod_loader.get_mod_loader(id) -> ModLoader；.install(mc_version, dir, *, loader_version=None, callback=None, java=None)
  支持 id: forge / neoforge / fabric / quilt；.get_loader_versions(mc_version, stable_only)
- mrpack.get_mrpack_information(path) -> dict(name/summary/versionId/formatVersion/minecraftVersion/optionalFiles)
- mrpack.install_mrpack(path, minecraft_directory, modpack_directory=None, callback=None, mrpack_install_options=None)
- mrpack.get_mrpack_launch_version(path) -> str
"""
from __future__ import annotations

import os
import sys
import traceback

_PATCHED_DOWNLOAD = False


def _patch_download_file_events() -> None:
    """包装 mclib 的 download_file，补充 onFileStart/onFileComplete/onFileError 回调。

    mclib 8.0 原生 callback 只有 setStatus/setProgress/setMax，没有速度和逐文件完成事件；
    这里只转发真实下载函数的开始/返回/异常，不伪造文件大小或速度。
    """
    global _PATCHED_DOWNLOAD
    if _PATCHED_DOWNLOAD:
        return
    try:
        import minecraft_launcher_lib._helper as helper
        import minecraft_launcher_lib.install as install_mod
    except Exception:
        return

    original = helper.download_file

    def wrapped(*args, **kwargs):
        url = args[0] if args else kwargs.get("url")
        path = args[1] if len(args) > 1 else kwargs.get("path")
        cb = kwargs.get("callback")
        if cb is None and len(args) > 2:
            cb = args[2]
        cb = cb or {}
        try:
            cb.get("onFileStart", lambda p, u: None)(path, url)
        except Exception:
            pass
        try:
            result = original(*args, **kwargs)
        except Exception as exc:
            try:
                cb.get("onFileError", lambda p, e: None)(path, exc)
            except Exception:
                pass
            raise
        else:
            try:
                cb.get("onFileComplete", lambda p, r: None)(path, result)
            except Exception:
                pass
            return result

    wrapped._mc_event_wrapped = True
    helper.download_file = wrapped
    install_mod.download_file = wrapped

    # mod_loader 子模块可能在导入时直接绑定 download_file；尽量补齐。
    for mod in list(sys.modules.values()):
        mod_name = getattr(mod, "__name__", "")
        if mod_name.startswith("minecraft_launcher_lib.mod_loader") and hasattr(mod, "download_file"):
            if not getattr(mod.download_file, "_mc_event_wrapped", False):
                mod.download_file = wrapped
    _PATCHED_DOWNLOAD = True


def install_vanilla(version: str, game_dir: str, callback: dict | None = None) -> None:
    from minecraft_launcher_lib import install as mcl_install

    _patch_download_file_events()
    os.makedirs(game_dir, exist_ok=True)
    cb = dict(callback or {})
    mcl_install.install_minecraft_version(version, game_dir, callback=cb)


def install_loader(
    loader_id: str,
    mc_version: str,
    game_dir: str,
    loader_version: str | None = None,
    java: str | None = None,
    callback: dict | None = None,
) -> str:
    """安装 Forge/NeoForge/Fabric/Quilt，返回 mclib 生成的可启动版本 id。"""
    from minecraft_launcher_lib.mod_loader import get_mod_loader

    _patch_download_file_events()
    loader = get_mod_loader(loader_id)
    # 导入后再补一次 mod_loader 子模块中的直接绑定。
    _patch_download_file_events()
    return loader.install(
        mc_version,
        game_dir,
        loader_version=loader_version,
        callback=dict(callback or {}),
        java=java,
    )


def list_loader_versions(loader_id: str, mc_version: str, stable_only: bool = True) -> list[str]:
    from minecraft_launcher_lib.mod_loader import get_mod_loader

    return get_mod_loader(loader_id).get_loader_versions(mc_version, stable_only)


def loader_installed_version(loader_id: str, mc_version: str, loader_version: str) -> str:
    from minecraft_launcher_lib.mod_loader import get_mod_loader

    return get_mod_loader(loader_id).get_installed_version(mc_version, loader_version)


def mrpack_info(path: str) -> dict:
    from minecraft_launcher_lib import mrpack

    return mrpack.get_mrpack_information(path)


def mrpack_launch_version(path: str) -> str:
    from minecraft_launcher_lib import mrpack

    return mrpack.get_mrpack_launch_version(path)


def install_mrpack(
    path: str,
    game_dir: str,
    callback: dict | None = None,
    optional_files: list[str] | None = None,
    install_root: str | None = None,
) -> None:
    """导入 .mrpack：下载模组文件、解压 overrides、安装 MC 与加载器依赖。

    r7.8 版本隔离（mclib 8.0 的 install_mrpack 本身支持两个目录，已核实签名
    ``install_mrpack(path, minecraft_directory, modpack_directory=None, ...)``）：
    - minecraft_directory = ``install_root``：MC 版本 / 加载器 / libraries / assets 写进
      公共游戏本体目录，保证游戏真的能启动；
    - modpack_directory = ``game_dir``：mods、config、resourcepacks、saves 等整合包覆盖文件
      写进**该实例自己的运行目录**，不与其他实例共享。
    未传 install_root 时退化为旧行为（两个目录都等于 game_dir）。
    """
    from minecraft_launcher_lib import mrpack

    root = os.path.abspath(install_root) if install_root else game_dir
    os.makedirs(game_dir, exist_ok=True)
    os.makedirs(root, exist_ok=True)
    options = {"optionalFiles": optional_files or [], "skipDependenciesInstall": False}
    mrpack.install_mrpack(
        path,
        root,
        modpack_directory=game_dir,
        callback=callback,
        mrpack_install_options=options,
    )


def friendly_error(exc: Exception) -> str:
    """把常见异常翻译成零基础用户能看懂的中文提示。"""
    name = type(exc).__name__
    if name == "VersionNotFound":
        return f"找不到对应版本（{exc}）。请先刷新版本列表，或检查版本号是否正确。"
    if name == "UnsupportedVersion":
        return f"该加载器不支持此 MC 版本（{exc}）。请换一个版本或加载器。"
    if name == "InvalidChecksum":
        return "文件校验失败：下载不完整或文件被改动。请重试或更换网络/下载源。"
    if name == "FileOutsideMinecraftDirectory":
        return "整合包内有文件试图写到游戏目录之外，已被安全拦截。请更换实例目录。"
    if name == "AzureAppNotPermitted":
        return "微软登录应用未获授权（V4 才会用到）。"
    if name == "AccountNotOwnMinecraft":
        return "该微软账号没有拥有 Minecraft 正版游戏。"
    return f"{name}: {exc}"


def format_traceback(exc: Exception) -> str:
    return "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
