# -*- coding: utf-8 -*-
"""按账户隔离的皮肤文件缓存（每账户自己的皮肤、互不串号、支持换肤更新）。

需求（r7.8 用户澄清）：
- 每个账户显示**他自己在皮肤站上传/设置的那张皮肤**，不是统一默认图；
- 多账户并存：各账户各一份皮肤文件与头像缓存，切换账户不能复用上一个账户的头像；
- 换皮肤能更新：缓存带有效期（TTL），过期后重新拉取；用户也可手动「刷新皮肤」；
- 拿不到皮肤时：先用该账户上次缓存的真实皮肤，没有缓存才回退官方 9 角色默认头像。

目录结构::

    cache/skins/<uuid>/<url哈希>_<皮肤内容哈希>_face_<尺寸>_nearest_<hd|sd>_<hat|nohat>.png
    cache/skins/<uuid>/<url哈希>_<皮肤内容哈希>_skin.png     # 原始贴图（含 ETag 元信息）

本模块不 import Tk，headless 可测。
"""
from __future__ import annotations

import hashlib
import json
import os
import time

from . import pixel_avatar

#: 默认缓存有效期（小时）：换皮肤后最多一天内自动更新。
DEFAULT_TTL_HOURS = 12.0

#: 缓存目录相对项目根的位置。
CACHE_PARTS = ("cache", "skins")


def _safe_uuid(uuid: str) -> str:
    """UUID 作为目录名：只保留字母数字与连字符，空值用 ``anonymous``。"""
    raw = str(uuid or "").strip().lower()
    cleaned = "".join(ch for ch in raw if ch.isalnum() or ch in "-_")
    return cleaned or "anonymous"


def account_dir(project_root: str, uuid: str) -> str:
    """账户专属皮肤目录：``<root>/cache/skins/<uuid>``（按账户隔离）。"""
    return os.path.join(project_root, *CACHE_PARTS, _safe_uuid(uuid))


def url_digest(url: str) -> str:
    return hashlib.sha1(str(url or "").encode("utf-8", "ignore")).hexdigest()[:24]


def skin_path(project_root: str, uuid: str, url: str, digest: str = "") -> str:
    """原始皮肤贴图缓存路径（同一 URL 换内容会得到不同文件名，避免读到旧皮肤）。"""
    name = f"{url_digest(url)}_{digest or 'raw'}_skin.png"
    return os.path.join(account_dir(project_root, uuid), name)


def face_path(project_root: str, uuid: str, url: str, size: int,
              digest: str = "", resample: str = pixel_avatar.AVATAR_RESAMPLE,
              hd: bool = False, overlay: bool = True) -> str:
    """头像缓存路径：key 含 (账户 uuid, 皮肤内容哈希, 尺寸, resample, 帽子层)。"""
    name = pixel_avatar.cache_filename(url, size, resample=resample, hd=hd,
                                       overlay=overlay, digest=digest)
    return os.path.join(account_dir(project_root, uuid), name)


def meta_path(project_root: str, uuid: str, url: str) -> str:
    return os.path.join(account_dir(project_root, uuid), f"{url_digest(url)}_meta.json")


def ensure_dir(path: str) -> None:
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:  # noqa: BLE001
        pass


def write_meta(project_root: str, uuid: str, url: str, etag: str = "",
               last_modified: str = "", digest: str = "") -> None:
    """记录 ETag / Last-Modified / 内容哈希，供下次校验是否换过皮肤。"""
    path = meta_path(project_root, uuid, url)
    ensure_dir(os.path.dirname(path))
    payload = {"url": url, "etag": etag, "last_modified": last_modified,
               "digest": digest, "fetched_at": time.time()}
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except Exception:  # noqa: BLE001
        pass


def read_meta(project_root: str, uuid: str, url: str) -> dict:
    try:
        with open(meta_path(project_root, uuid, url), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def age_seconds(path: str, now: float | None = None) -> float | None:
    """缓存文件年龄（秒）；文件不存在返回 ``None``。"""
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return None
    return max(0.0, (now if now is not None else time.time()) - mtime)


def is_fresh(path: str, ttl_hours: float = DEFAULT_TTL_HOURS,
             now: float | None = None) -> bool:
    """缓存是否仍在有效期内（文件存在且未过期）。"""
    age = age_seconds(path, now)
    if age is None:
        return False
    return age < max(0.0, float(ttl_hours)) * 3600.0


def usable(path: str) -> bool:
    """文件是否存在且非空（离线回退时用：不看有效期，只看能不能读）。"""
    try:
        return os.path.isfile(path) and os.path.getsize(path) > 0
    except OSError:
        return False


def purge_account(project_root: str, uuid: str) -> int:
    """清掉某账户的全部皮肤缓存（「刷新皮肤」按钮用），返回删除的文件数。"""
    directory = account_dir(project_root, uuid)
    removed = 0
    try:
        for name in os.listdir(directory):
            path = os.path.join(directory, name)
            if os.path.isfile(path):
                try:
                    os.remove(path)
                    removed += 1
                except OSError:
                    pass
    except OSError:
        return 0
    return removed


def head_photo_image(skin_image, size: int = pixel_avatar.HOME_AVATAR_PX):
    """按官方规格把整张皮肤裁成头像（委托 pixel_avatar：动态 k 换算 + NEAREST）。"""
    return pixel_avatar.compose_head(skin_image, size)
