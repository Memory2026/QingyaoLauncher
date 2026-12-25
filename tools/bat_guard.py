"""Windows 批处理文件编码守卫（UI19.2）。

中文 Windows 上最稳的组合是 **GBK(cp936) + CRLF + 无 BOM + 不用 chcp 65001**。
历史上这几个 .bat 是 UTF-8 + LF：cmd 的批处理解析器按行读文件偏移，
一旦内容含中文、又在中途 `chcp 65001` 换代码页，解析器会串位，
把中文片段当命令执行 —— 表现就是“'echo' 不是内部或外部命令 / 系统找不到指定的路径”。

本模块提供：
* ``check_file`` / ``check_tree``：断言 CRLF、cp936 可解码、无 BOM、无 chcp 65001；
* ``convert_tree``：把已有的 UTF-8/LF 脚本转成 GBK/CRLF（打包前一次性修）；
* 命令行：``python -m tools.bat_guard check|convert [目录]``。
"""
from __future__ import annotations

import os
import sys

ENCODING = "cp936"
BANNED = ("chcp 65001", "chcp 65001>nul", "chcp 65001 >nul")
#: 允许出现在 echo 里的字符：cp936 覆盖范围已经够用，这里再挡掉 emoji 等明显风险。
EMOJI_HINTS = ("\u2705", "\u270c", "\U0001f300", "\U0001f600")


def iter_bat_files(root: str) -> list[str]:
    found: list[str] = []
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", "cache", ".git", ".venv", ".venv-build")]
        for name in files:
            if name.lower().endswith(".bat"):
                found.append(os.path.join(base, name))
    return sorted(found)


def check_bytes(data: bytes, name: str = "<bytes>") -> list[str]:
    """返回问题列表；空列表表示通过。"""
    issues: list[str] = []
    if data.startswith(b"\xef\xbb\xbf"):
        issues.append(f"{name}: 带 UTF-8 BOM（首行 @echo off 会被当成非法命令）")
    if b"\x00" in data:
        issues.append(f"{name}: 含 NUL 字节（疑似 UTF-16）")
    crlf = data.count(b"\r\n")
    lf = data.count(b"\n")
    bare_lf = lf - crlf
    if bare_lf:
        issues.append(f"{name}: 有 {bare_lf} 个裸 LF 换行（cmd 解析会算错偏移），必须全部 CRLF")
    try:
        text = data.decode(ENCODING)
    except UnicodeDecodeError as exc:
        issues.append(f"{name}: 不是合法 {ENCODING}：{exc}")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode(ENCODING, "replace")
    if not data.isascii():
        # GBK 中文几乎不可能同时是合法 UTF-8；能当 UTF-8 解码就说明文件其实是 UTF-8，
        # 这种文件在中文 Windows 上会被 cmd 当 GBK 读成乱码（本项目踩过的坑）。
        try:
            data.decode("utf-8")
            issues.append(f"{name}: 含非 ASCII 且可按 UTF-8 解码 → 实际是 UTF-8 编码，必须另存为 ANSI/GBK")
        except UnicodeDecodeError:
            pass

    for banned in BANNED:
        if banned in text.lower():
            issues.append(f"{name}: 含 `{banned}`（GBK 脚本里换代码页会二次串码，改用 chcp 936 或删掉）")
    for hint in EMOJI_HINTS:
        if hint in text:
            issues.append(f"{name}: 含 emoji（cmd 里必乱码）")
    for quote in ("\u201c", "\u201d", "\u2018", "\u2019"):
        if quote in text:
            issues.append(f"{name}: 含全角引号 {quote!r}（统一用半角 \" 或 '）")
    if not text.startswith("@"):
        issues.append(f"{name}: 首行不是 @echo off（可能被 BOM/空行污染）")
    return issues


def check_file(path: str) -> list[str]:
    with open(path, "rb") as handle:
        return check_bytes(handle.read(), os.path.basename(path))


def check_tree(root: str) -> tuple[list[str], list[str]]:
    """返回 (检查过的文件, 问题列表)。"""
    files = iter_bat_files(root)
    issues: list[str] = []
    for path in files:
        issues.extend(check_file(path))
    return files, issues


def convert_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for banned in ("chcp 65001 >nul", "chcp 65001>nul", "chcp 65001 > nul"):
        text = text.replace(banned, "chcp 936 >nul")
    text = text.replace("chcp 65001", "chcp 936")
    text = "\r\n".join(text.split("\n"))
    if not text.endswith("\r\n"):
        text += "\r\n"
    return text


def convert_file(path: str) -> bool:
    """把单个脚本转成 GBK + CRLF + 无 BOM；返回是否有改动。"""
    with open(path, "rb") as handle:
        raw = handle.read()
    try:
        text = raw.decode(ENCODING)
        current_ok = True
    except UnicodeDecodeError:
        text = raw.decode("utf-8-sig")
        current_ok = False
    new_text = convert_text(text)
    data = new_text.encode(ENCODING)
    if data == raw and current_ok:
        return False
    with open(path, "wb") as handle:
        handle.write(data)
    return True


def convert_tree(root: str) -> list[str]:
    changed = []
    for path in iter_bat_files(root):
        if convert_file(path):
            changed.append(path)
    return changed


def main(argv: list[str]) -> int:
    action = argv[1] if len(argv) > 1 else "check"
    root = argv[2] if len(argv) > 2 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if action == "convert":
        for path in convert_tree(root):
            print("converted:", path)
        action = "check"
    files, issues = check_tree(root)
    print(f"检查 .bat 文件 {len(files)} 个：")
    for path in files:
        with open(path, "rb") as handle:
            data = handle.read()
        crlf = data.count(b"\r\n")
        has_bom = data.startswith(b"\xef\xbb\xbf")
        rel = os.path.relpath(path, root)
        print(f"  {rel:28s} {len(data):6d} 字节  CRLF={crlf:4d}  BOM={has_bom}")
    if issues:
        print("\n".join("FAIL " + row for row in issues))
        return 1
    print("OK 全部为 cp936 + CRLF + 无 BOM + 无 chcp 65001")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
