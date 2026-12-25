"""r9.3 拖进启动器就自动装：类型识别 + 落到对应目录。

Qt 界面里没有 tkinterdnd2 那套，这里只做「给我一个路径，我告诉你是谁、
该放哪、要不要走整合包安装」的纯逻辑，界面只管确认与反馈。

识别规则（只看压缩包里的目录特征，不联网、不猜）：
- ``.jar``                                   → 模组
- ``.mrpack`` / 含 ``modrinth.index.json``    → 整合包（Modrinth 格式）
- 含 ``manifest.json`` + ``mods/``            → 整合包（CurseForge 格式，交给 mclib）
- 含 ``shaders/``                            → 光影包
- 根或一级目录里有 ``level.dat``             → 存档
- 含 ``data/`` + ``pack.mcmeta``             → 数据包
- 含 ``pack.mcmeta`` / ``assets/``           → 资源包
- 其它                                       → 认不出（不装，直接说认不出）
"""
from __future__ import annotations

import os
import shutil
import zipfile

KIND_LABEL = {
    "mods": "模组",
    "resourcepack": "资源包",
    "shader": "光影包",
    "world": "存档",
    "datapack": "数据包",
    "modpack": "整合包",
    "unknown": "认不出",
}

#: 类型 → 游戏目录下的子目录（整合包不走这条）
KIND_DIR = {
    "mods": "mods",
    "resourcepack": "resourcepacks",
    "shader": "shaderpacks",
    "world": "saves",
    "datapack": "datapacks",
}


def _names(path: str) -> list[str]:
    try:
        with zipfile.ZipFile(path) as zf:
            return zf.namelist()
    except Exception:  # noqa: BLE001 - 坏包/非 zip 一律当认不出
        return []


def classify(path: str) -> dict:
    """返回 {kind, label, detail}；认不出时 kind == 'unknown'。"""
    name = os.path.basename(str(path or ""))
    lower = name.lower()
    if lower.endswith(".jar"):
        return {"kind": "mods", "label": KIND_LABEL["mods"], "detail": "jar 文件"}
    if lower.endswith(".mrpack"):
        return {"kind": "modpack", "label": KIND_LABEL["modpack"], "detail": "mrpack"}
    names = _names(path)
    if not names:
        return {"kind": "unknown", "label": KIND_LABEL["unknown"], "detail": "不是可读的压缩包"}
    low = [n.lower() for n in names]
    if any(n.endswith("modrinth.index.json") for n in low):
        return {"kind": "modpack", "label": KIND_LABEL["modpack"], "detail": "Modrinth 整合包"}
    if any(n == "manifest.json" for n in low) and any(n.startswith("mods/") for n in low):
        return {"kind": "modpack", "label": KIND_LABEL["modpack"], "detail": "CurseForge 整合包"}
    if any(n.startswith("shaders/") for n in low):
        return {"kind": "shader", "label": KIND_LABEL["shader"], "detail": "含 shaders/"}
    if any(n.endswith("level.dat") and n.count("/") <= 1 for n in low):
        return {"kind": "world", "label": KIND_LABEL["world"], "detail": "含 level.dat"}
    if any(n == "pack.mcmeta" for n in low) and any(n.startswith("data/") for n in low):
        return {"kind": "datapack", "label": KIND_LABEL["datapack"], "detail": "含 data/ + pack.mcmeta"}
    if any(n.endswith("pack.mcmeta") for n in low) or any(n.startswith("assets/") for n in low):
        return {"kind": "resourcepack", "label": KIND_LABEL["resourcepack"], "detail": "含 pack.mcmeta / assets/"}
    return {"kind": "unknown", "label": KIND_LABEL["unknown"], "detail": "目录结构不认识"}


def target_dir(game_dir: str, kind: str, name: str = "") -> str:
    """算出落盘目录；数据包需要具体存档，这里只给 saves 根。"""
    sub = KIND_DIR.get(kind, "")
    if not game_dir or not sub:
        return ""
    return os.path.join(game_dir, sub)


def world_dirs(game_dir: str) -> list[str]:
    root = os.path.join(game_dir, "saves")
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return []
    return [n for n in names if os.path.isfile(os.path.join(root, n, "level.dat"))]


def _unique(path: str) -> str:
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    index = 2
    while True:
        candidate = f"{stem} ({index}){ext}"
        if not os.path.exists(candidate):
            return candidate
        index += 1


def install_file(game_dir: str, src: str, kind: str, world: str = "") -> str:
    """把文件落到对应目录，返回落地路径；失败抛异常。"""
    if kind == "world":
        return _install_world(game_dir, src)
    if kind == "datapack":
        if not world:
            raise ValueError("数据包要指定装进哪个存档")
        dest_dir = os.path.join(game_dir, "saves", world, "datapacks")
        os.makedirs(dest_dir, exist_ok=True)
        dest = _unique(os.path.join(dest_dir, os.path.basename(src)))
        shutil.copy2(src, dest)
        return dest
    dest_dir = target_dir(game_dir, kind)
    if not dest_dir:
        raise ValueError(f"这个类型没有对应目录：{kind}")
    os.makedirs(dest_dir, exist_ok=True)
    dest = _unique(os.path.join(dest_dir, os.path.basename(src)))
    shutil.copy2(src, dest)
    return dest


def _install_world(game_dir: str, src: str) -> str:
    """存档：zip 里若只有一个世界目录，就解到 saves/<那个名字>。"""
    saves = os.path.join(game_dir, "saves")
    os.makedirs(saves, exist_ok=True)
    with zipfile.ZipFile(src) as zf:
        names = zf.namelist()
        roots = {n.split("/")[0] for n in names if "/" in n}
        single = next(iter(roots)) if len(roots) == 1 else ""
        if single and any(n.endswith(f"{single}/level.dat") for n in names):
            target = _unique(os.path.join(saves, single))
            os.makedirs(target, exist_ok=True)
            for item in names:
                if not item.startswith(single + "/"):
                    continue
                rel = item[len(single) + 1:]
                if not rel:
                    continue
                out = os.path.join(target, rel)
                if item.endswith("/"):
                    os.makedirs(out, exist_ok=True)
                else:
                    os.makedirs(os.path.dirname(out), exist_ok=True)
                    with zf.open(item) as fh, open(out, "wb") as wh:
                        shutil.copyfileobj(fh, wh)
            return target
        # 没有统一顶层目录：按文件名建一个
        base = os.path.splitext(os.path.basename(src))[0]
        target = _unique(os.path.join(saves, base))
        zf.extractall(target)
        return target
