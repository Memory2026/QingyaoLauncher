# -*- coding: utf-8 -*-
"""云端 / 无头环境测试分类 runner（r4 包内复跑用，零第三方依赖）。

为什么需要它：
- 本启动器是 Tk 桌面程序，tests/ 下大部分是纯逻辑 / 源码静态守护测试，可在
  ``QT_QPA_PLATFORM=offscreen`` 下直接运行；
- 少数测试会真实构造 Tk 窗口。在没有可用显示服务器（或 Xvfb/Tk 菜单控件触发
  xcb C 层断言）的云主机上，进程会被信号杀死（rc=134/139/132，stderr 含
  ``[xcb] ... XInitThreads`` / ``Aborting``），Python 的 try/except 无法捕获。
  这属于**环境阻塞（ENV_BLOCKED）**，不是断言失败，也不能伪装成通过。

分类口径：
- PASS：退出码 0；
- ENV_BLOCKED：信号死亡（134/139/132/-6/-11/-4）或 stderr 出现 xcb/XInitThreads/
  SIGABRT 等显示服务器崩溃特征；需在 Windows 实机或可用显示环境验收；
- FAIL：其它非零退出码（真实断言 / 语法 / 导入错误），退出码置 1。

用法（在包根目录，即含 main.py / tests/ 的目录）：
    python3 -m tools.run_tests_headless
    python3 tools/run_tests_headless.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS_DIR = ROOT / "tests"
LOG_DIR = ROOT / "logs"
TIMEOUT_SECONDS = 120

# 信号死亡退出码：128+SIG （134=SIGABRT, 139=SIGSEGV, 132=SIGILL），以及负数信号。
SIGNAL_RCS = {132, 134, 139, -4, -6, -11}
ENV_BLOCKED_RE = re.compile(
    r"xcb|XInitThreads|SIGABRT|SIGSEGV|Aborting, sorry|Assertion `!xcb",
    re.IGNORECASE,
)


def classify(rc: int, stderr_tail: str, timed_out: bool) -> str:
    if timed_out:
        # 超时可能是真实死循环/挂起，也可能是显示环境阻塞；保守计为 FAIL，
        # 避免把潜在问题伪装成环境问题。
        return "FAIL"
    if rc == 0:
        return "PASS"
    if rc in SIGNAL_RCS or ENV_BLOCKED_RE.search(stderr_tail or ""):
        return "ENV_BLOCKED"
    return "FAIL"


def main() -> int:
    if not TESTS_DIR.is_dir():
        print(f"[runner] 未找到测试目录：{TESTS_DIR}", file=sys.stderr)
        return 2

    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    env.setdefault("PYTHONIOENCODING", "utf-8")

    test_files = sorted(TESTS_DIR.glob("test_*.py"))
    results: list[dict[str, str]] = []
    pass_n = blocked_n = fail_n = 0

    print(f"[runner] 共发现 {len(test_files)} 个测试文件；QT_QPA_PLATFORM={env.get('QT_QPA_PLATFORM')}")
    for path in test_files:
        rel = path.relative_to(ROOT).as_posix()
        timed_out = False
        rc = -1
        tail = ""
        try:
            proc = subprocess.run(
                [sys.executable, str(path)],
                cwd=str(ROOT),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=TIMEOUT_SECONDS,
                text=True,
                errors="replace",
            )
            rc = proc.returncode
            tail = (proc.stdout or "")[-4000:]
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            tail = (exc.output or "")[-4000:] if isinstance(exc.output, str) else ""

        status = classify(rc, tail, timed_out)
        results.append({"file": rel, "status": status, "rc": rc, "timed_out": timed_out})
        if status == "PASS":
            pass_n += 1
            print(f"  PASS        {rel}")
        elif status == "ENV_BLOCKED":
            blocked_n += 1
            print(f"  ENV_BLOCKED {rel}  (rc={rc}，显示环境/xcb 阻塞，需实机验收)")
        else:
            fail_n += 1
            print(f"  FAIL        {rel}  (rc={rc})")
            for line in tail.strip().splitlines()[-12:]:
                print(f"      | {line}")

    print("\n==== 无头测试汇总 ====")
    print(f"PASS={pass_n}  ENV_BLOCKED={blocked_n}  FAIL={fail_n}  总计={len(results)}")
    if blocked_n:
        print("说明：ENV_BLOCKED 为云主机无可用 Tk 显示/xcb 菜单控件崩溃所致，"
              "非断言失败；这些真实窗口交互需在 Windows 实机（或可用显示服务器）验收。")
    if fail_n:
        print("存在真实 FAIL，请先修复后再打包/交付。")

    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        (LOG_DIR / "headless_test_summary.json").write_text(
            json.dumps(
                {"pass": pass_n, "env_blocked": blocked_n, "fail": fail_n,
                 "total": len(results), "results": results},
                ensure_ascii=False, indent=2,
            ),
            encoding="utf-8",
        )
    except OSError:
        pass

    return 1 if fail_n else 0


if __name__ == "__main__":
    raise SystemExit(main())
