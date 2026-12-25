"""打包脚本（UI19.2）：先过 .bat 编码守卫，再生成 zip。

为什么不用 `zip` 命令行：命令行工具可能按本地编码或平台默认换行改写条目，
也可能不给中文文件名打 UTF-8 标记（Windows 自带解压会显示乱码）。
这里用 ``zipfile`` **按字节原样写入**，绝不 decode/encode 条目内容，
并显式给非 ASCII 文件名置 UTF-8 标志位（bit 11）。

用法：
    python -m tools.build_zip 输出.zip
    python -m tools.build_zip 输出.zip --root . --label "mc-offline-launcher"
"""
from __future__ import annotations

import os
import sys
import zipfile

from . import bat_guard

#: 只在工程根目录跳过的运行期目录（tests/logs 里的测试汇总要保留）
ROOT_SKIP_DIRS = {"cache", "logs"}
SKIP_DIRS = {"__pycache__", ".git", ".venv", ".venv-build", ".idea"}
SKIP_SUFFIX = (".pyc", ".pyo")
#: 只在工程根跳过的运行期文件：用户配置（可能含 client_id/token）绝不能进包
ROOT_SKIP_FILES = {"config.json", "config.local.json"}


def collect(root: str) -> list[tuple[str, str]]:
    """返回 [(绝对路径, zip 内相对路径)]，跳过缓存/日志/编译产物。"""
    items: list[tuple[str, str]] = []
    for base, dirs, files in os.walk(root):
        at_root = os.path.abspath(base) == root
        dirs[:] = sorted(
            d for d in dirs
            if d not in SKIP_DIRS and not (at_root and d in ROOT_SKIP_DIRS)
        )
        for name in sorted(files):
            if name.endswith(SKIP_SUFFIX):
                continue
            if at_root and name in ROOT_SKIP_FILES:
                continue
            abs_path = os.path.join(base, name)
            rel = os.path.relpath(abs_path, os.path.dirname(root.rstrip(os.sep)))
            items.append((abs_path, rel.replace(os.sep, "/")))
    return items


def build(root: str, out_path: str) -> dict[str, object]:
    files, issues = bat_guard.check_tree(root)
    if issues:
        raise SystemExit("打包中止：.bat 编码校验未通过\n" + "\n".join(issues))

    items = collect(root)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for abs_path, rel in items:
            zf.write(abs_path, arcname=rel)

    # 回读校验：确认 .bat 在 zip 里与磁盘字节完全一致，且中文名带 UTF-8 标志。
    patched: list[str] = []
    with zipfile.ZipFile(out_path) as zf:
        for info in zf.infolist():
            if info.filename.lower().endswith(".bat"):
                disk = os.path.join(root, *info.filename.split("/")[1:])
                with open(disk, "rb") as handle:
                    if zf.read(info) != handle.read():
                        patched.append(info.filename)
            if any(ord(ch) > 127 for ch in info.filename) and not (info.flag_bits & 0x800):
                patched.append(f"{info.filename}（缺 UTF-8 文件名标志）")
    if patched:
        raise SystemExit("打包中止：zip 内条目被改写或文件名标志缺失\n" + "\n".join(patched))

    return {"entries": len(items), "bat_files": len(files), "path": out_path}


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    out_path = argv[1]
    root = "."
    for index, item in enumerate(argv):
        if item == "--root" and index + 1 < len(argv):
            root = argv[index + 1]
    root = os.path.abspath(root)
    if os.path.exists(out_path):
        os.remove(out_path)
    info = build(root, out_path)
    size = os.path.getsize(out_path)
    print(f"已生成 {info['path']}：{info['entries']} 条目，{size} 字节，"
          f"其中 .bat {info['bat_files']} 个（已校验 GBK+CRLF）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
