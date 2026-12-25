"""r8.0 Qt 视图层服务：把后端能力收敛成「给界面用」的纯函数，界面不直接碰后端细节。

三条约束：
* **不 import Qt 以外的新依赖**：这里只用 ``PySide6.QtGui.QPixmap`` 做格式转换；
  真正的业务（模组搜索、版本清单、安装、头像规则）全部复用既有 ``launcher.*`` 模块，
  不另起一套逻辑，也不复制 Tk 的实现。
* **头像规则沿用 r7.8 定稿**：``avatar_policy.decide`` 决定分支（真实皮肤 / 在线兜底 /
  离线兜底），``pixel_avatar.compose_head`` 做 ``k = w//64`` 动态换算 + 帽子层 alpha +
  NEAREST 整数倍；本模块只负责「取图 → QPixmap」，并按账户缓存。
* **可计数**：图标解码次数、缓存命中次数都记在 ``_ICON_STATS`` 里，滚动流畅度证据
  （滚动 20 次图标解码为 0）直接读这里的数字，不靠肉眼。
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap

from .. import avatar_policy
from .. import branding
from .. import config as cfg_mod
from .. import install_targets
from .. import loader_icons
from .. import modrinth
from .. import official_skins
from .. import pixel_avatar
from .. import resource_browser
from .. import skin_cache
from .. import versions as ver_mod

#: 图标解码/命中计数（滚动证据用）
_ICON_STATS = {"decodes": 0, "hits": 0, "misses": 0}
#: (url, size) -> QPixmap 常驻缓存
_ICON_CACHE: dict[tuple[str, int], QPixmap] = {}
#: (character, body, size) -> QPixmap 官方头像缓存
_HEAD_CACHE: dict[tuple[str, str, int], QPixmap] = {}
#: 皮肤原始图 / 头像渲染的一次性内存缓存：(uuid, url, size) -> QPixmap
_SKIN_HEAD_CACHE: dict[tuple[str, str, int], QPixmap] = {}


# ---------------------------------------------------------------- 计数
def icon_stats() -> dict:
    return dict(_ICON_STATS)


def reset_icon_stats() -> None:
    _ICON_STATS.update({"decodes": 0, "hits": 0, "misses": 0})


def cache_sizes() -> dict:
    return {"icons": len(_ICON_CACHE), "heads": len(_HEAD_CACHE), "skin_heads": len(_SKIN_HEAD_CACHE)}


# ---------------------------------------------------------------- 账户 / 实例 / 版本
def active_account(cfg: dict) -> dict:
    """当前账户：优先 ``auth.accounts`` 里的活动账户；老配置没有账户列表时，
    从 ``auth.offline_username`` / 正版 / 外置 token 合成一份同名同 uuid 的账户字典，
    这样头像种子（离线按账户名）与 Tk 界面完全一致。"""
    try:
        acc = cfg_mod.get_active_account(cfg) or {}
    except Exception:  # noqa: BLE001
        acc = {}
    if acc:
        return acc
    auth = cfg.get("auth") or {}
    mode = str(auth.get("mode") or "offline")
    if mode == "microsoft":
        ms = auth.get("microsoft") or {}
        if ms.get("access_token"):
            return {"mode": "microsoft", "auth_type": "microsoft",
                    "name": str(ms.get("username") or ""),
                    "uuid": str(ms.get("uuid") or "")}
    elif mode == "external":
        ext = auth.get("external") or {}
        if ext.get("access_token"):
            return {"mode": "external", "auth_type": "yggdrasil",
                    "name": str(ext.get("username") or ""),
                    "uuid": str(ext.get("uuid") or "")}
    name = str(auth.get("offline_username") or "").strip()
    if name:
        return {"mode": "offline", "auth_type": "offline", "name": name,
                "uuid": str(auth.get("offline_uuid") or "")}
    return {}


def active_instance(cfg: dict) -> dict:
    try:
        return cfg_mod.get_active_instance(cfg) or {}
    except Exception:  # noqa: BLE001
        return {}


def game_dir(cfg: dict) -> str:
    inst = active_instance(cfg)
    value = str(inst.get("game_dir") or "").strip()
    if value:
        return value
    try:
        return str((cfg.get("download") or {}).get("install_game_dir") or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def launch_version(cfg: dict) -> str:
    return str(((cfg.get("launch") or {}).get("version")) or "")


def launch_loader(cfg: dict) -> str:
    return str(((cfg.get("launch") or {}).get("loader")) or "")


def auth_mode(cfg: dict) -> str:
    acc = active_account(cfg)
    auth = cfg.get("auth") or {}
    return str(acc.get("mode") or auth.get("mode") or "offline")


# ---------------------------------------------------------------- 头像
def pil_to_pixmap(image) -> QPixmap:
    """PIL.Image → QPixmap（RGBA，保持像素硬边）。"""
    if image is None:
        return QPixmap()
    try:
        from PIL import ImageQt

        return QPixmap.fromImage(ImageQt.ImageQt(image.convert("RGBA")))
    except Exception:  # noqa: BLE001 - 没装 Pillow 的 ImageQt 时走手工拷贝
        try:
            from PySide6.QtGui import QImage

            rgba = image.convert("RGBA")
            data = rgba.tobytes("raw", "RGBA")
            qimage = QImage(data, rgba.width, rgba.height, QImage.Format_RGBA8888)
            return QPixmap.fromImage(qimage.copy())
        except Exception:  # noqa: BLE001
            return QPixmap()


def official_head_pixmap(character: str, body: str = "", size: int = 72) -> QPixmap:
    """官方 9 角色头部（包内预生成 256px PNG），按 NEAREST 缩到目标尺寸并常驻缓存。"""
    key = (str(character or "steve"), str(body or ""), int(size))
    cached = _HEAD_CACHE.get(key)
    if cached is not None and not cached.isNull():
        _ICON_STATS["hits"] += 1
        return cached
    path = ""
    try:
        path = official_skins.head_path(key[0], key[1])
    except Exception:  # noqa: BLE001
        path = ""
    pixmap = QPixmap(path) if path and os.path.isfile(path) else QPixmap()
    _ICON_STATS["decodes"] += 1
    if pixmap.isNull():
        # 资源缺失时现场用整张皮肤合成一次（不伪造品牌图、也不画近似脸）
        try:
            from PIL import Image

            body_path = official_skins.texture_path(key[0], key[1])
            if body_path and os.path.isfile(body_path):
                face = pixel_avatar.compose_head(Image.open(body_path).convert("RGBA"), size)
                pixmap = pil_to_pixmap(face)
        except Exception:  # noqa: BLE001
            pixmap = QPixmap()
    if not pixmap.isNull() and (pixmap.width() != size or pixmap.height() != size):
        pixmap = pixmap.scaled(size, size, Qt.KeepAspectRatio, Qt.FastTransformation)
    _HEAD_CACHE[key] = pixmap
    return pixmap


def avatar_decision(cfg: dict) -> dict:
    acc = active_account(cfg)
    auth = cfg.get("auth") or {}
    return avatar_policy.decide(acc, auth, auth_mode(cfg))


def has_identity(cfg: dict) -> bool:
    """是否有“已注册/已登录”的账户身份（离线名 / 正版 token / 外置 token 任一）。"""
    acc = active_account(cfg)
    auth = cfg.get("auth") or {}
    mode = auth_mode(cfg)
    if mode == "offline":
        return bool(str(auth.get("offline_username") or acc.get("name") or "").strip())
    if mode == "microsoft":
        return bool((auth.get("microsoft") or {}).get("access_token"))
    if mode == "external":
        return bool((auth.get("external") or {}).get("access_token"))
    return bool(str(acc.get("name") or "").strip())


def cached_skin_head(cfg: dict, size: int = 72) -> QPixmap:
    """只读本地缓存：本账户已渲染过头像就直接返回，**不发网络请求**。"""
    decision = avatar_decision(cfg)
    url = str(decision.get("skin_url") or "")
    if decision.get("branch") != avatar_policy.BRANCH_TEXTURE or not url:
        return QPixmap()
    acc = active_account(cfg)
    uuid = str(acc.get("uuid") or acc.get("profile_uuid") or "")
    key = (uuid, url, int(size))
    cached = _SKIN_HEAD_CACHE.get(key)
    if cached is not None and not cached.isNull():
        _ICON_STATS["hits"] += 1
        return cached
    root = branding.project_root()
    meta = skin_cache.read_meta(root, uuid, url) or {}
    digest = str(meta.get("digest") or "")
    for overlay in (True, False):
        for hd in (False, True):
            path = skin_cache.face_path(root, uuid, url, int(size), digest=digest,
                                       hd=hd, overlay=overlay)
            if skin_cache.usable(path):
                pixmap = QPixmap(path)
                _ICON_STATS["decodes"] += 1
                if not pixmap.isNull():
                    _SKIN_HEAD_CACHE[key] = pixmap
                    return pixmap
    return QPixmap()


def fetch_skin_head(cfg: dict, size: int = 72, timeout: int = 12) -> tuple[QPixmap, str]:
    """后台线程用：下载该账户皮肤 → 裁头部 → 写缓存 → 返回 QPixmap。

    返回 ``(pixmap, 说明)``；失败时 pixmap 为空、说明写原因（界面据此回退官方头像）。
    注意：本函数会发网络请求，**只能在后台线程调用**。
    """
    decision = avatar_decision(cfg)
    url = str(decision.get("skin_url") or "")
    if decision.get("branch") != avatar_policy.BRANCH_TEXTURE or not url:
        return QPixmap(), "该账户没有服务端皮肤纹理"
    acc = active_account(cfg)
    uuid = str(acc.get("uuid") or acc.get("profile_uuid") or "")
    size = pixel_avatar.snap_size(size)
    key = (uuid, url, int(size))
    cached = _SKIN_HEAD_CACHE.get(key)
    if cached is not None and not cached.isNull():
        return cached, "命中内存缓存"
    try:
        from PIL import Image
    except Exception:  # noqa: BLE001
        return QPixmap(), "未安装 Pillow，无法合成皮肤头像"
    import io as _io

    import requests

    root = branding.project_root()
    meta = skin_cache.read_meta(root, uuid, url) or {}
    digest = str(meta.get("digest") or "")
    raw_path = skin_cache.skin_path(root, uuid, url, digest)
    image = None
    if skin_cache.usable(raw_path):
        try:
            image = Image.open(raw_path).convert("RGBA")
        except Exception:  # noqa: BLE001
            image = None
    if image is None:
        try:
            resp = requests.get(url, timeout=timeout, headers={"User-Agent": "Qingyao/8.0"})
            resp.raise_for_status()
            payload = resp.content
            image = Image.open(_io.BytesIO(payload)).convert("RGBA")
            skin_cache.ensure_dir(os.path.dirname(raw_path))
            with open(raw_path, "wb") as fh:
                fh.write(payload)
        except Exception as exc:  # noqa: BLE001
            return QPixmap(), f"皮肤下载失败：{type(exc).__name__}"
    try:
        head, info = pixel_avatar.compose_head(image, size, with_meta=True)
    except Exception as exc:  # noqa: BLE001
        return QPixmap(), f"皮肤格式无法识别：{type(exc).__name__}"
    out = skin_cache.face_path(root, uuid, url, size, digest=digest,
                               hd=bool(info["format"].get("hd")),
                               overlay=bool(info.get("overlay")))
    try:
        skin_cache.ensure_dir(os.path.dirname(out))
        head.save(out)
    except Exception:  # noqa: BLE001 - 缓存写不进去不影响这次显示
        pass
    pixmap = pil_to_pixmap(head)
    if not pixmap.isNull():
        _SKIN_HEAD_CACHE[key] = pixmap
    return pixmap, "真实皮肤头像"


def head_pixmap(cfg: dict, size: int = 72) -> tuple[QPixmap, dict]:
    """同步取一张头像（只读缓存 + 官方兜底，不联网）。

    返回 ``(pixmap, info)``；``info['state']`` 取值：``empty``（无账户身份）/
    ``texture_cached``（命中已缓存皮肤头像）/ ``texture_pending``（有皮肤但本地没缓存）/
    ``official``（官方 9 角色兜底）。
    """
    if not has_identity(cfg):
        return QPixmap(), {"state": "empty", "text": ""}
    decision = avatar_decision(cfg)
    if decision.get("branch") == avatar_policy.BRANCH_TEXTURE:
        pixmap = cached_skin_head(cfg, size)
        if not pixmap.isNull():
            return pixmap, {"state": "texture_cached", "decision": decision,
                            "text": decision.get("reason", "")}
        return QPixmap(), {"state": "texture_pending", "decision": decision,
                           "text": decision.get("reason", "")}
    character = str(decision.get("character") or "steve")
    body = str(decision.get("body") or "")
    return official_head_pixmap(character, body, size), {
        "state": "official", "decision": decision,
        "character": character, "body": body,
        "text": decision.get("reason", ""),
    }


# ---------------------------------------------------------------- 图标（资源列表）
def icon_pixmap(url: str, size: int = 32) -> QPixmap:
    """模组/资源图标：本地缓存文件 → QPixmap，常驻内存；**不联网**。

    每次真正解码 ``QPixmap`` 都会 +1 ``decodes``；命中内存缓存只 +1 ``hits``。
    滚动流畅度证据就是「滚动 20 次后 decodes 不增加」。
    """
    url = str(url or "").strip()
    if not url:
        _ICON_STATS["misses"] += 1
        return QPixmap()
    key = (url, int(size))
    cached = _ICON_CACHE.get(key)
    if cached is not None and not cached.isNull():
        _ICON_STATS["hits"] += 1
        return cached
    path = ""
    try:
        path = resource_browser.icon_cache_path(url)
    except Exception:  # noqa: BLE001
        path = ""
    pixmap = QPixmap(path) if path and os.path.isfile(path) else QPixmap()
    _ICON_STATS["decodes"] += 1
    if pixmap.isNull():
        _ICON_STATS["misses"] += 1
        return QPixmap()
    if pixmap.width() > size or pixmap.height() > size:
        pixmap = pixmap.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    _ICON_CACHE[key] = pixmap
    return pixmap


# ---------------------------------------------------------------- 模组 / 资源
def search_mods(category: str = "mods", query: str = "", game_version: str | None = None,
                loader: str | None = None, type_key: str | None = None,
                limit: int = 20, offset: int = 0) -> tuple[list[dict], int]:
    """在线资源搜索（复用 ``resource_browser.search_resources``，含地图/数据包路由）。"""
    return resource_browser.search_resources(
        category, query=query, game_version=game_version, loader=loader,
        type_key=type_key, limit=limit, offset=offset)


def mod_versions(project_id: str, game_version: str | None = None,
                 loader: str | None = None) -> list[dict]:
    """某项目的文件版本列表（复用 ``modrinth.list_versions``）。"""
    return modrinth.list_versions(project_id, game_version=game_version, loader=loader)


def download_mod_version(version_info: dict, target_dir: str, timeout: int = 90) -> str:
    """下载选中的版本文件到目标目录，返回落盘路径（同名冲突由调用方先处理）。"""
    return modrinth.download_version_file(version_info, target_dir, timeout=timeout)


def install_target_for(cfg: dict, item: dict) -> dict:
    """按 r7.8 的隔离模型解析安装目标（不新建另一套目录规则）。"""
    entry = dict(item or {})
    try:
        return install_targets.target_for_version(cfg, entry) or {}
    except Exception:  # noqa: BLE001
        return {}


def online_install_target(cfg: dict, game_version: str = "", loader: str = "") -> dict:
    """在线资源（模组/资源包…）的安装目标：**当前实例** + 页面筛选的 MC 版本/加载器。

    与 Tk 版 ``_online_install_context`` 同一语义：在线资源装到当前实例的运行目录，
    绝不因为「点了一个模组」就新建一个实例。
    """
    try:
        inst = cfg_mod.get_active_instance(cfg) or {}
        target = install_targets.target_for_instance(cfg, inst)
    except Exception:  # noqa: BLE001
        return {}
    if game_version:
        target = {**target, "game_version": str(game_version)}
    if loader:
        target = {**target, "loader": str(loader)}
    return target


def resolve_online_dir(cfg: dict, kind: str = "mods", *, game_version: str = "",
                       loader: str = "", save_name: str = "") -> str:
    target = online_install_target(cfg, game_version, loader)
    try:
        return install_targets.resolve_dir(target, kind, save_name=save_name) or ""
    except Exception:  # noqa: BLE001
        return ""


def describe_online_target(cfg: dict, kind: str = "mods", *, game_version: str = "",
                           loader: str = "", save_name: str = "") -> str:
    target = online_install_target(cfg, game_version, loader)
    try:
        return install_targets.describe_target(target, kind, save_name=save_name) or ""
    except Exception:  # noqa: BLE001
        return ""


def resolve_kind_dir(cfg: dict, item: dict, kind: str = "mods") -> str:
    """解析某分类的落盘目录（mods / resourcepacks / shaderpacks / saves …）。"""
    target = install_target_for(cfg, item)
    if not target:
        return ""
    try:
        return install_targets.resolve_dir(target, kind) or ""
    except Exception:  # noqa: BLE001
        return ""


def describe_target(cfg: dict, item: dict, kind: str = "mods") -> str:
    target = install_target_for(cfg, item)
    try:
        return install_targets.describe_target(target, kind) or ""
    except Exception:  # noqa: BLE001
        return ""


def loader_label(loader_id: str) -> str:
    key = loader_icons.normalize_loader_id(loader_id)
    if key == "vanilla":
        return "原版（Vanilla）"
    try:
        return loader_icons.icon_spec(key)["label"]
    except Exception:  # noqa: BLE001
        return key


def installed_versions(cfg: dict) -> list[str]:
    try:
        return list(ver_mod.installed_version_ids(game_dir(cfg)) or [])
    except Exception:  # noqa: BLE001
        return []
