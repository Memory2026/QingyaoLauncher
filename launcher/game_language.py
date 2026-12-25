"""Minecraft 游戏内语言静态配置。

minecraft-launcher-lib 8.0 的 ``get_minecraft_command`` 没有 ``lang`` 启动参数；
Minecraft 客户端的游戏内语言主要保存在游戏目录 ``options.txt`` 的 ``lang`` 字段。
因此本模块只做静态配置，不模拟点击、不注入外部脚本。

边界：
- 本模块修改的是 Minecraft 游戏内语言，不是启动器自身界面语言。
- 写入 ``options.txt`` 不代表中文语言资源一定已下载完整；语言文件缺失时会在结果中明确标注。
- 不同版本/整合包可能使用不同资源布局，``language_file_available`` 只做最佳努力检测，
  不能替代游戏内实际显示验证。
"""
from __future__ import annotations

import json
import os
import re
import shutil

LANGUAGE_CODE = "zh_cn"
OPTIONS_FILENAME = "options.txt"
BACKUP_FILENAME = "options.txt.launcher-bak"


def options_path(game_dir: str) -> str:
    return os.path.join(game_dir, OPTIONS_FILENAME)


def _replace_lang_line(text: str, language: str) -> tuple[str, bool]:
    """替换或追加 ``lang:<code>``；保留其余行、注释和换行风格。"""
    pattern = re.compile(r"^lang\s*:.*$", re.MULTILINE)
    replacement = f"lang:{language}"
    if pattern.search(text):
        new_text, count = pattern.subn(replacement, text, count=1)
        return new_text, count > 0 and new_text != text
    if text and not text.endswith(("\n", "\r")):
        text += "\n"
    return text + replacement + "\n", True


def set_options_language(game_dir: str, language: str = LANGUAGE_CODE, backup: bool = True) -> dict:
    """把游戏目录 options.txt 的 lang 设为指定语言。

    返回：
    ``{"path", "changed", "created", "backup_path", "previous_language"}``。
    原文件存在且发生修改时，仅在备份文件不存在时创建一次 ``options.txt.launcher-bak``，
    避免每次启动都覆盖最初的原始备份。
    """
    path = options_path(game_dir)
    os.makedirs(game_dir, exist_ok=True)
    existed = os.path.isfile(path)
    previous_language = ""
    original = ""

    if existed:
        with open(path, "r", encoding="utf-8", errors="replace", newline="") as f:
            original = f.read()
        match = re.search(r"^lang\s*:\s*([^\r\n]+)", original, re.MULTILINE)
        if match:
            previous_language = match.group(1).strip()

    new_text, changed = _replace_lang_line(original, language)
    backup_path = ""
    if changed and existed and backup:
        backup_path = os.path.join(game_dir, BACKUP_FILENAME)
        if not os.path.isfile(backup_path):
            shutil.copy2(path, backup_path)

    if changed:
        tmp_path = path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8", newline="") as f:
            f.write(new_text)
        os.replace(tmp_path, path)

    return {
        "path": path,
        "changed": changed,
        "created": not existed,
        "backup_path": backup_path,
        "previous_language": previous_language,
        "language": language,
    }


def language_file_available(game_dir: str, version: str = "") -> bool | None:
    """最佳努力检测中文语言资源是否存在。

    返回 True/False；无法判断（例如版本 JSON/资源索引缺失）时返回 None。
    现代 MC 资源通常以 hash 对象存放在 ``assets/objects``，旧版本可能直接放在
    ``assets/i18n`` 或 ``assets/minecraft/lang``。
    """
    if not game_dir:
        return None

    direct_candidates = [
        os.path.join(game_dir, "assets", "i18n", "zh_cn.json"),
        os.path.join(game_dir, "assets", "minecraft", "lang", "zh_cn.json"),
        os.path.join(game_dir, "assets", "minecraft", "lang", "zh_cn.lang"),
    ]
    if any(os.path.isfile(p) and os.path.getsize(p) > 0 for p in direct_candidates):
        return True

    if version:
        version_json = os.path.join(game_dir, "versions", version, f"{version}.json")
        try:
            with open(version_json, "r", encoding="utf-8") as f:
                version_data = json.load(f)
            asset_index_id = str(version_data.get("assets") or "")
            if asset_index_id:
                index_path = os.path.join(game_dir, "assets", "indexes", f"{asset_index_id}.json")
                with open(index_path, "r", encoding="utf-8") as f:
                    index_data = json.load(f)
                obj = (index_data.get("objects") or {}).get("minecraft/lang/zh_cn.json")
                if isinstance(obj, dict):
                    digest = str(obj.get("hash") or "")
                    if digest:
                        object_path = os.path.join(game_dir, "assets", "objects", digest[:2], digest)
                        if os.path.isfile(object_path) and os.path.getsize(object_path) > 0:
                            return True
        except (OSError, json.JSONDecodeError, KeyError):
            return None

    return None


def prepare_game_language(game_dir: str, version: str = "", enabled: bool = True,
                          language: str = LANGUAGE_CODE) -> dict:
    """启动前准备游戏内语言；关闭开关时不触碰 options.txt。

    即使写入失败也不抛异常，而是返回 ``error`` 字段，由 GUI 记录明确提示，
    避免语言配置问题阻断用户启动游戏。
    """
    if not enabled:
        return {
            "enabled": False,
            "changed": False,
            "language_available": None,
            "message": "已关闭“启动前自动使用简体中文”，未修改 options.txt。",
        }

    try:
        result = set_options_language(game_dir, language=language)
        available = language_file_available(game_dir, version)
        result["enabled"] = True
        result["language_available"] = available

        if result.get("created"):
            message = f"已创建 options.txt 并写入 lang={language}。"
        elif result.get("changed"):
            old = result.get("previous_language") or "未设置"
            message = f"已将 options.txt 的游戏语言从 {old} 改为 {language}。"
        else:
            message = f"options.txt 已配置为 {language}，无需修改。"

        if available is False:
            message += " 未检测到中文语言文件，可能是版本/资源未下载完整；若游戏内仍为英文，请先完成版本与资源下载，或在游戏内语言设置中选择简体中文。"
        elif available is None:
            message += " 未能确认中文语言文件是否完整，首次进入游戏后请以游戏内实际显示为准。"
        else:
            message += " 已检测到中文语言文件。"

        result["message"] = message
        return result
    except Exception as exc:  # noqa: BLE001 - GUI 需要中文错误并继续启动决策
        return {
            "enabled": True,
            "changed": False,
            "language_available": None,
            "error": f"{type(exc).__name__}: {exc}",
            "message": f"自动设置游戏语言失败：{type(exc).__name__}: {exc}。可手动在游戏内设置简体中文。",
        }
