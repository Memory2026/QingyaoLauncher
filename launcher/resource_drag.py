"""资源页拖拽导入的纯逻辑层。

GUI 只负责 Tk 事件、弹窗和刷新；本模块负责：
- 解析 tkinterdnd2 拖入数据；
- 区分本地模组、整合包、URL 和不支持类型；
- 把模组文件/文件夹转换为 resource_import 可复制的条目；
- 调用现有复制链路安装到指定实例的 mods 目录。

不联网、不下载第三方模组，也不内置任何资源文件。
"""
from __future__ import annotations

import os
import re
import shutil
import tempfile
import zipfile
from typing import Callable, Iterable

from . import localfiles, resource_import

URL_RE = re.compile(r"^https?://", re.IGNORECASE)
MOD_EXTENSIONS = (".jar", ".zip")
MODPACK_EXTENSIONS = (".mrpack", ".zip")


def _split_tcl_list_fallback(raw: str) -> list[str]:
    """在 Tk.splitlist 不可用时解析 Tcl 风格列表，保留带空格/中文的花括号路径。"""
    tokens: list[str] = []
    current: list[str] = []
    brace_depth = 0
    quote = ""
    escaped = False
    for ch in raw:
        if escaped:
            current.append(ch)
            escaped = False
        elif ch == "\\":
            escaped = True
            current.append(ch)
        elif quote:
            if ch == quote:
                quote = ""
            else:
                current.append(ch)
        elif ch in ('"', "'"):
            quote = ch
        elif ch == "{":
            brace_depth += 1
            if brace_depth == 1:
                continue
            current.append(ch)
        elif ch == "}":
            if brace_depth > 0:
                brace_depth -= 1
                if brace_depth == 0:
                    tokens.append("".join(current))
                    current = []
                    continue
            current.append(ch)
        elif ch.isspace() and brace_depth == 0 and not quote:
            if current:
                tokens.append("".join(current))
                current = []
        else:
            current.append(ch)
    if current:
        tokens.append("".join(current))
    return [token.strip() for token in tokens if token.strip()]


def parse_drop_data(raw: str, splitlist: Callable[[str], list[str]] | None = None) -> list[str]:
    """解析 Tk 拖放事件 data；优先使用 Tk.splitlist，失败时按 Tcl 列表规则兜底。"""
    if not raw:
        return []
    if splitlist is not None:
        try:
            paths = [p.strip().strip("{}") for p in splitlist(raw) if p]
            if paths:
                return paths
        except Exception:
            pass
    return _split_tcl_list_fallback(raw)


def is_url(path: str) -> bool:
    return bool(path) and bool(URL_RE.match(path.strip()))


def _zip_has_marker(path: str, marker_names: set[str], top_markers: set[str] | None = None) -> bool:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
    except (zipfile.BadZipFile, OSError):
        return False
    lower_names = [n.replace("\\", "/").lower() for n in names]
    if any(n.split("/")[-1] in marker_names for n in lower_names):
        return True
    if top_markers:
        tops = {n.split("/", 1)[0] for n in lower_names if n}
        return bool(tops & {m.lower() for m in top_markers})
    return False


def is_modpack_archive(path: str) -> bool:
    """判断 zip/mrpack 是否更像整合包，而不是普通模组压缩包。"""
    low = path.lower()
    if low.endswith(".mrpack"):
        return True
    if not low.endswith(".zip"):
        return False
    # 只按整合包清单判定；zip 内出现 mods/ 目录不能单独视为整合包，
    # 因为“含模组的 zip”也可能把 jar 放在 mods/ 子目录中，应走模组解压提取。
    return _zip_has_marker(
        path,
        {"modrinth.index.json", "manifest.json", "instance-manifest.json"},
    )


def classify_path(path: str) -> str:
    """返回 url / missing / mod / modpack / mod_folder / modpack_folder / unsupported。"""
    if not path:
        return "empty"
    if is_url(path):
        return "url"
    if not os.path.exists(path):
        return "missing"
    low = path.lower()
    if os.path.isdir(path):
        if os.path.isfile(os.path.join(path, "modrinth.index.json")):
            return "modpack_folder"
        if os.path.isfile(os.path.join(path, "manifest.json")):
            return "modpack_folder"
        if os.path.isdir(os.path.join(path, "mods")):
            return "mod_folder"
        if any(f.lower().endswith(".jar") for f in os.listdir(path) if os.path.isfile(os.path.join(path, f))):
            return "mod_folder"
        if any(os.path.isdir(os.path.join(path, m)) for m in ("resourcepacks", "shaderpacks", "config", "saves", "datapacks")):
            return "modpack_folder"
        return "unsupported"
    if low.endswith(".jar"):
        return "mod"
    if low.endswith(".mrpack"):
        return "modpack"
    if low.endswith(".zip"):
        return "modpack" if is_modpack_archive(path) else "mod_zip_candidate"
    return "unsupported"


def mod_items_from_paths(paths: Iterable[str]) -> tuple[list[dict], list[str], list[str]]:
    """把拖入路径转换为 mods 导入条目。

    返回 (items, routed_modpack_paths, unsupported_paths)。
    - 文件夹复用 resource_import.scan_source，可识别实例根目录或直接包含 jar/zip 的目录；
    - .jar 直接作为模组文件；
    - .zip 先由 GUI 决定是否按模组压缩包复制，这里只生成候选条目。
    """
    items: list[dict] = []
    routed: list[str] = []
    unsupported: list[str] = []
    for raw_path in paths:
        if is_url(raw_path):
            unsupported.append(raw_path)
            continue
        path = os.path.abspath(raw_path)
        kind = classify_path(path)
        if kind in ("mod", "mod_zip_candidate"):
            items.append(resource_import._make_item("mods", path, os.path.basename(path), "file"))
        elif kind == "mod_folder":
            items.extend(resource_import.scan_source(path, "mods"))
        elif kind in ("modpack", "modpack_folder"):
            routed.append(path)
        elif kind in ("url", "missing", "unsupported", "empty"):
            unsupported.append(path)
        else:
            unsupported.append(path)
    # 去重，避免同一文件被文件夹扫描和显式文件重复加入。
    seen: set[str] = set()
    unique_items: list[dict] = []
    for item in items:
        src = os.path.abspath(item.get("path", ""))
        if src and src not in seen:
            seen.add(src)
            unique_items.append(item)
    return unique_items, routed, unsupported


def _looks_like_mod_jar_zip(zip_path: str) -> bool:
    """识别被误命名为 .zip 的模组 jar（含 Fabric/Forge/NeoForge 等清单标记）。"""
    markers = {
        "fabric.mod.json",
        "meta-inf/mods.toml",
        "meta-inf/neoforge.mods.toml",
        "mcmod.info",
    }
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = {n.replace("\\", "/").lower() for n in zf.namelist()}
    except (zipfile.BadZipFile, OSError):
        return False
    return any(any(name.endswith(marker) for marker in markers) for name in names)


def _install_mod_zip(zip_path: str, mods_dir: str, conflict: str, report: dict) -> None:
    """解压模组 zip：优先取出内部 .jar；若 zip 本身是模组 jar，则改名为 .jar 复制。"""
    temp_dir = tempfile.mkdtemp(prefix=".mc_mod_zip_", dir=mods_dir)
    try:
        localfiles._safe_extract_zip(zip_path, temp_dir)
        jars: list[str] = []
        for root, _dirs, files in os.walk(temp_dir):
            for filename in files:
                if filename.lower().endswith(".jar"):
                    jars.append(os.path.join(root, filename))

        if jars:
            for jar_path in jars:
                name = os.path.basename(jar_path)
                dest = resource_import._unique_destination(mods_dir, name, conflict)
                if dest is None:
                    report["skipped"].append({
                        "name": name, "category": "mods", "target_dir": mods_dir,
                    })
                    continue
                shutil.copy2(jar_path, dest)
                report["imported"].append({
                    "name": name, "category": "mods", "target": dest, "action": "copied",
                })
            return

        if _looks_like_mod_jar_zip(zip_path):
            name = os.path.splitext(os.path.basename(zip_path))[0] + ".jar"
            dest = resource_import._unique_destination(mods_dir, name, conflict)
            if dest is None:
                report["skipped"].append({
                    "name": name, "category": "mods", "target_dir": mods_dir,
                })
                return
            shutil.copy2(zip_path, dest)
            report["imported"].append({
                "name": name, "category": "mods", "target": dest, "action": "copied",
            })
            return

        raise ValueError("压缩包内未找到 .jar 模组文件；如果它是整合包，请拖到“整合包”区域")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def install_mod_items(items: list[dict], game_dir: str, conflict: str = "rename") -> dict:
    """复制模组条目到指定实例的 mods 目录；失败项由报告收集，不中断整批。

    UI18.1：.zip 不再原样塞进 mods，而是安全解压并提取内部 .jar；
    若 zip 本身是误命名的模组 jar，则复制为 .jar。
    """
    if not game_dir:
        raise ValueError("目标实例游戏目录为空")
    if not items:
        raise ValueError("没有可安装的模组文件")

    mods_dir = os.path.abspath(os.path.join(game_dir, "mods"))
    os.makedirs(mods_dir, exist_ok=True)
    report: dict = {
        "target_game_dir": os.path.abspath(game_dir),
        "mode": "copy",
        "conflict": conflict,
        "imported": [],
        "skipped": [],
        "failed": [],
        "target_dirs": {"mods": mods_dir},
    }
    normal_items: list[dict] = []
    for item in items:
        src = os.path.abspath(item.get("path", ""))
        if src.lower().endswith(".zip"):
            try:
                _install_mod_zip(src, mods_dir, conflict, report)
            except Exception as exc:  # noqa: BLE001 - 批量导入需要收集单项错误
                report["failed"].append({
                    "name": item.get("name") or os.path.basename(src),
                    "category": "mods",
                    "error": f"{type(exc).__name__}: {exc}",
                })
        else:
            normal_items.append(item)

    if normal_items:
        sub_report = resource_import.import_items(
            normal_items, game_dir, mode="copy", conflict=conflict
        )
        for key in ("imported", "skipped", "failed"):
            report[key].extend(sub_report.get(key, []))
        report["target_dirs"].update(sub_report.get("target_dirs", {}))
    return report


def report_summary(report: dict) -> str:
    imported = report.get("imported", [])
    skipped = report.get("skipped", [])
    failed = report.get("failed", [])
    target = report.get("target_game_dir", "")
    lines = [
        f"目标实例目录：{target}",
        f"成功 {len(imported)} 个；跳过 {len(skipped)} 个；失败 {len(failed)} 个。",
    ]
    for item in imported[:20]:
        lines.append(f"[成功] {item.get('name', '')} -> {item.get('target', '')}")
    for item in skipped[:20]:
        lines.append(f"[跳过] {item.get('name', '')}")
    for item in failed[:20]:
        lines.append(f"[失败] {item.get('name', '')}：{item.get('error', '')}")
    if len(imported) > 20 or len(failed) > 20:
        lines.append("其余条目详见启动器日志。")
    return "\n".join(lines)
