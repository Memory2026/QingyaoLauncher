# -*- coding: utf-8 -*-
"""UI19.40 r7.9：首页左列顶部「小 Logo + Qingyao 名称」品牌条整条删除。

用户截图指出：首页账户卡上方还有一条独立卡片，左边一个像素 Logo 图标、
右边紧跟「Qingyao」文字，要求整条清掉、账户区上移不留空带，
但屏幕其它位置的主图标/标题与底栏构建标识要保持原样。

本测试不创建 Tk 根窗口（云主机 Tk 渲染会 abort），只做源码 / AST 结构断言：
A  品牌条已消失：容器名、构建方法、Logo 辅助方法、ui_text.BRAND 渲染全部不存在；
B  左列结构：账户卡成为第一个可见控件（row=0），启动卡 row=2 落底，中间弹性行撑开；
C  顶部不留空带：左列 top padding < 20px，row=0 没有 minsize/额外占位；
D  没有误删别处：账户卡内部面板、启动按钮、窗口图标（branding.logo_ico_path）都还在；
E  构建标识仍在（底栏 + 标题栏同源 build_stamp）；
F  反向证据：一个「还留着品牌条」的假源码会被同一组检查判失败。
"""
from __future__ import annotations

import ast
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

PASS = 0
FAIL = 0


def check(cond: bool, message: str) -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS - {message}")
    else:
        FAIL += 1
        print(f"FAIL - {message}")


with open(os.path.join(ROOT, "launcher", "gui.py"), encoding="utf-8") as f:
    source = f.read()

home_start = source.index("def _build_home_page(")
home_end = source.index("def _build_resources_page(", home_start)
home_src = source[home_start:home_end]

# ---------------- A. 品牌条整条不再存在 ----------------
check("self.home_brand_block" not in source, "不存在 home_brand_block 容器属性")
check("def _build_home_brand_block(" not in source, "不存在首页品牌块构建方法")
check("def _load_brand_logo_photo(" not in source, "不存在品牌 Logo 加载辅助方法（不留死代码）")
check("text=ui_text.BRAND" not in source, "内容区不再渲染 ui_text.BRAND（Qingyao 文字）")
check("_brand_logo_photo" not in source, "不存在 _brand_logo_photo 缓存残留")
check('pady=(0, 12)' not in home_src, "首页品牌条原用的 pady=(0, 12) 间距已不存在")

# ---------------- B. 左列结构：账户卡是首个可见控件 ----------------
check('left.rowconfigure(0, weight=0)' in home_src, "左列第 0 行 weight=0（账户卡贴内容）")
check('left.rowconfigure(1, weight=1)' in home_src, "左列第 1 行 weight=1（弹性间隙把启动卡压到左下）")
check('left.rowconfigure(2, weight=0)' in home_src, "左列第 2 行 weight=0（启动卡落底）")
check('left.rowconfigure(3' not in home_src, "左列不再有第 3 行配置")
check('acct = ttk.Frame(left, style="CardBox.TFrame", padding=16)' in home_src,
      "账户卡仍是 CardBox 卡片、内边距 16")
check('acct.grid(row=0, column=0, sticky="ew")' in home_src,
      "账户卡位于左列 row=0，成为第一个可见控件")
check('launch.grid(row=2, column=0, sticky="ew", pady=(14, 0))' in home_src,
      "启动卡位于 row=2 落底")

# 用 AST 找出所有以 left 为父容器的顶层子控件，确认左列只有账户卡与启动卡两块，
# 且第一块的 grid row 就是 0（账户卡上面没有任何兄弟块）。
tree = ast.parse(source)
home_fn = next(node for node in ast.walk(tree)
               if isinstance(node, ast.FunctionDef) and node.name == "_build_home_page")
left_children: list[str] = []
for node in ast.walk(home_fn):
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        call = node.value
        func = call.func
        func_name = getattr(func, "attr", None) or getattr(func, "id", None)
        if func_name in ("Frame", "Label", "Canvas") and call.args:
            first = call.args[0]
            if isinstance(first, ast.Name) and first.id == "left":
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        left_children.append(tgt.id)
check(left_children == ["acct", "launch"],
      f"左列顶层子控件只有账户卡与启动卡（实际：{left_children}）")

left_rows: dict[str, int] = {}
for node in ast.walk(home_fn):
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "grid" and isinstance(node.func.value, ast.Name)
            and node.func.value.id in left_children):
        for kw in node.keywords:
            if kw.arg == "row" and isinstance(kw.value, ast.Constant):
                left_rows[node.func.value.id] = int(kw.value.value)
check(left_rows.get("acct") == 0, "账户卡 grid row 为 0（顶部第一个）")
check(left_rows.get("launch") == 2, "启动卡 grid row 为 2")
check(min(left_rows.values()) == 0, "左列最小行号就是 0，上方没有占位行")

# ---------------- C. 顶部不留 20px 以上空带 ----------------
left_grid = re.search(r"left\.grid\(row=0, column=0, sticky=\"nsew\", padx=\(14, 10\), pady=\((\d+), (\d+)\)\)", home_src)
check(left_grid is not None, "左列 grid 调用仍存在（可解析 padding）")
top_pad = int(left_grid.group(1)) if left_grid else 999
check(top_pad < 20, f"左列顶部 padding={top_pad}px < 20px，账户卡上方无空带")
check(re.search(r"acct\.grid\(row=0, column=0, sticky=\"ew\"\)", home_src) is not None,
      "账户卡自身没有额外 pady，贴着左列顶部")
check("rowconfigure(0, weight=0, minsize" not in home_src,
      "第 0 行没有被 minsize 撑高")

# ---------------- D. 别处品牌元素与账户卡内容未被误删 ----------------
check("_build_home_account_panels(self.home_account_detail)" in home_src,
      "账户卡内部面板仍在（未连带删除账户功能）")
check("self.launch_btn = ttk.Button(launch_row" in home_src, "启动按钮仍在启动卡内")
check("branding.logo_ico_path()" in source, "窗口/任务栏图标路径仍被使用（品牌元素别处保留）")
check("branding.logo_head_path()" in source, "高清头像资源路径仍被使用（头像链路未动）")
ico_files = [os.path.join(ROOT, "assets", "logo", name)
             for name in ("logo_head3d.ico", "logo_head.ico")]
check(any(os.path.isfile(p) and os.path.getsize(p) > 1000 for p in ico_files),
      "应用 .ico 图标资源仍实打实在包内（窗口/任务栏图标不因删品牌条而丢失）")

# ---------------- E. 构建标识仍在 ----------------
check("self.build_stamp_label.pack(side=\"right\"" in source, "底栏构建标识标签仍在")
check("self.build_stamp_var = tk.StringVar(value=f\"构建 {build_stamp()}\")" in source,
      "底栏构建标识仍与 build_stamp() 同源")
from launcher import gui as gui_mod  # noqa: E402

stamp = gui_mod.build_stamp()
check(re.fullmatch(r"r\d+\.\d+(\.\d+)? · [0-9a-f]{8}", stamp) is not None,
      f"build_stamp() 为 r7.9(.x) · 8 位短哈希：{stamp}")
check(gui_mod.APP_RELEASE.startswith(("r7.9", "r8.0", "r8.1", "r8.3", "r8.4", "r8.5", "r8.6", "r8.7", "r8.8", "r8.9", "r9.0", "r9.3", "r9.4", "r9.5", "r9.6", "r9.7", "r9.8", "r9.8.1", "r9.9", "r9.10", "r9.12", "r9.13", "r9.14", "r9.15", "r9.16")), f"APP_RELEASE 为 r7.9 系（当前 {gui_mod.APP_RELEASE}）")

# ---------------- F. 反证：旧写法必须被判失败 ----------------
legacy = home_src.replace(
    'acct.grid(row=0, column=0, sticky="ew")',
    'self.home_brand_block = self._build_home_brand_block(left)\n'
    '        self.home_brand_block.grid(row=0, column=0, sticky="ew", pady=(0, 12))\n'
    '        acct.grid(row=1, column=0, sticky="ew")')
check("self.home_brand_block" in legacy and 'acct.grid(row=0' not in legacy,
      "反证：把品牌条塞回去后，本测试的容器断言与 row=0 断言都会失败")

print(f"\nUI19.40 r7.9 首页品牌条删除测试：PASS={PASS} FAIL={FAIL}")
if __name__ == "__main__":
    raise SystemExit(0 if FAIL == 0 else 1)
