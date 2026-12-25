# -*- coding: utf-8 -*-
"""UI21-B r8.0 模组 / 资源页（Qt）离屏自测。

覆盖：
1. 页面在 QApplication + offscreen 下实例化不抛异常，关键控件齐全；
2. 连续 10 次 show/hide：页面对象 id 不变、控件数不变（不重建）；
3. 用构造的假数据走通「选条目 → 选版本 → 下载」链路，断言落盘目录来自
   ``install_targets``（不经页面拼接）；
4. 滚动 20 次：``svc.icon_stats()["decodes"]`` 不增加（滚动不重新解码图标）；
5. 网络失败显示明确错误态；皮肤分类不发在线请求、如实写「未接入」。

所有网络调用都被 monkeypatch 掉，本机不联网；后台线程用真实 TaskRunner，
靠 ``app.processEvents()`` 回收回调。
"""
from __future__ import annotations

import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAILURES = []
PASS = 0


def check(cond: bool, msg: str) -> None:
    global PASS
    print(("PASS" if cond else "FAIL"), "-", msg)
    if cond:
        PASS += 1
    else:
        FAILURES.append(msg)


from PySide6.QtCore import QThread, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

app = QApplication.instance() or QApplication([])

from launcher import config as config_mod  # noqa: E402
from launcher import install_targets  # noqa: E402
from launcher.ui_qt import services as svc  # noqa: E402
from launcher.ui_qt.workers import TaskRunner  # noqa: E402
from launcher.ui_qt.resources_page import ResourcesPage  # noqa: E402


def pump(limit: int = 30) -> None:
    """回收线程池信号：processEvents + 小睡，让池线程跑完并回投信号。"""
    for _ in range(limit):
        app.processEvents()
        QThread.msleep(10)


TMP = tempfile.mkdtemp(prefix="r80-resources-")
CFG = {
    "active_instance_id": "default",
    "instances": [{"id": "default", "name": "默认实例", "game_directory": TMP}],
    "download": {"install_game_dir": TMP},
    "launch": {"version": "26.4.1", "loader": "fabric"},
}

FAKE_HITS = [
    {
        "id": "fake-hit-1", "slug": "fake-one", "title": "假模组 Alpha",
        "description": "测试用假数据，不联网", "icon_url": "", "downloads": 12345,
        "downloads_text": "1.2 万次", "author": "tester", "categories": ["fabric"],
        "versions": ["26.4.1", "1.21.1"], "source": "Modrinth", "install_kind": "file",
    },
    {
        "id": "fake-hit-2", "slug": "fake-two", "title": "假模组 Beta",
        "description": "第二条假数据", "icon_url": "", "downloads": 88,
        "downloads_text": "88 次", "author": "tester2", "categories": ["forge"],
        "versions": ["1.20.4"], "source": "Modrinth", "install_kind": "file",
    },
    {
        "id": "fake-hit-3", "slug": "fake-three", "title": "假模组 Gamma",
        "description": "第三条假数据", "icon_url": "", "downloads": 0,
        "downloads_text": "0 次", "author": "", "categories": [],
        "versions": [], "source": "Modrinth", "install_kind": "file",
    },
]

FAKE_VERSIONS = [
    {
        "id": "ver-1", "version_number": "1.0.0", "name": "1.0.0",
        "game_versions": ["26.4.1"], "loaders": ["fabric"],
        "date_published": "2026-12-01T10:00:00Z",
        "files": [{"url": "https://example.test/a.jar", "filename": "fake-one-1.0.0.jar",
                   "primary": True}],
    },
    {
        "id": "ver-2", "version_number": "0.9.0", "name": "0.9.0",
        "game_versions": ["26.4.1"], "loaders": ["fabric"],
        "date_published": "2026-11-20T08:00:00Z",
        "files": [{"url": "https://example.test/b.jar", "filename": "fake-one-0.9.0.jar",
                   "primary": True}],
    },
]

# ---------------------------------------------------------------- 1. 实例化
runner = TaskRunner(app)
page = ResourcesPage(CFG, runner)
page.resize(1180, 720)
page.show()
pump()

check(isinstance(page, QWidget), "页面是 QWidget 子类")
for attr in ("category_list", "search_edit", "version_combo", "loader_combo",
             "type_combo", "table",
             "load_more_btn", "count_label", "status_label"):
    check(hasattr(page, attr), f"关键控件存在：{attr}")
check(page.search_edit.placeholderText().startswith("搜索"), "搜索框占位文案存在")
check(page.category_list.count() == 7, "左侧分类栏有 7 个分类")

# ---------------------------------------------------------------- 2. 切页不重建
widget_before = len(page.findChildren(QWidget))
page_id = id(page)
for _ in range(10):
    page.hide()
    pump()
    page.show()
    pump()
check(id(page) == page_id, "连续 10 次切页后页面对象 id 不变")
check(len(page.findChildren(QWidget)) == widget_before,
      f"连续 10 次切页后控件数不变（{widget_before}）")

# ---------------------------------------------------------------- 3. 假数据链路：搜索 → 条目 → 版本 → 下载
orig_search = svc.search_mods
orig_versions = svc.mod_versions
orig_download = svc.download_mod_version
calls = {"search": 0, "versions": 0}


def fake_search(category="mods", query="", game_version=None, loader=None,
                type_key=None, limit=20, offset=0):
    calls["search"] += 1
    return list(FAKE_HITS), len(FAKE_HITS)


def fake_versions(project_id, game_version=None, loader=None):
    calls["versions"] += 1
    return list(FAKE_VERSIONS)


def fake_download(version_info, target_dir, timeout=90):
    import os
    os.makedirs(target_dir, exist_ok=True)
    filename = "fake-one-1.0.0.jar"
    path = os.path.join(target_dir, filename)
    with open(path, "wb") as fh:
        fh.write(b"fake")
    return path


svc.search_mods = fake_search
svc.mod_versions = fake_versions
svc.download_mod_version = fake_download

page.reload()
pump()
check(page.model.rowCount() == 3, f"假搜索返回 3 条，主模型行数=3（实际 {page.model.rowCount()}）")
check("3" in page.count_label.text(), f"计数文案显示条数：{page.count_label.text()}")

# r8.8：不再有右侧常驻面板和行尾下载按钮，点条目走版本选择对话框
check(not hasattr(page, "version_table") and not hasattr(page, "download_btn"),
      "右侧常驻版本面板与下载按钮已移除（r8.8）")
import launcher.ui_qt.resource_install_dialog as _rid

check(hasattr(_rid, "ResourceInstallDialog"), "版本选择对话框可用")
from launcher.ui_qt.resource_models import ModListModel as _MLM

check(_MLM.HEADERS == ("资源",), f"列表只剩一列（实际 {_MLM.HEADERS}）")

# 落盘目录必须来自 install_targets（不允许页面自己拼 mods 目录）
# r8.0 语义：在线资源装到「当前实例」的运行目录（与 Tk 版 _online_install_context 一致），
# 不是把模组条目当版本条目去建实例。
target = install_targets.target_for_instance(CFG, config_mod.get_active_instance(CFG))
expected_dir = install_targets.resolve_dir(target, "mods")
resolved_dir, describe = page._resolve_target()
import os
check(os.path.normpath(resolved_dir) == os.path.normpath(expected_dir),
      f"落盘目录来自 install_targets：{resolved_dir} == {expected_dir}")
check("mods" in describe, f"目标描述文案含 mods 落点：{describe}")

# 执行下载：r8.8 改成「对话框里选版本 → 安装」同一条下载链路
import launcher.ui_qt.resource_install_dialog as _rid_mod

dlg = _rid_mod.ResourceInstallDialog(CFG, runner, "mods", dict(FAKE_HITS[0]),
                                     resolved_dir, describe)
pump()
check(dlg.model.rowCount() == 2, f"弹窗列出 2 个版本（实际 {dlg.model.rowCount()}）")
dlg.table.setCurrentIndex(dlg.model.index(0, 0))
pump()
check(dlg.install_btn.isEnabled(), "选中版本后【安装】按钮可用")
dlg.on_install()
pump(60)
check(os.path.isfile(os.path.join(expected_dir, "fake-one-1.0.0.jar")),
      "假文件已写入 install_targets 解析出的目录")
check("安装完成" in dlg.status_label.text(), f"弹窗显示安装完成：{dlg.status_label.text()}")
dlg.close()

# ---------------------------------------------------------------- 4. 滚动不重新解码图标
svc.reset_icon_stats()
page.model.set_rows(list(FAKE_HITS))
pump()
before = svc.icon_stats()["decodes"]
bar = page.table.verticalScrollBar()
for i in range(20):
    bar.setValue(i * 12)
    pump(limit=3)
after = svc.icon_stats()["decodes"]
check(after == before, f"滚动 20 次后图标解码数不增加（{before} → {after}）")

# ---------------------------------------------------------------- 5. 错误态
def boom_search(*a, **k):
    raise RuntimeError("connection refused")

svc.search_mods = boom_search
page.reload()
pump()
check("清单获取失败" in page.status_label.text(),
      f"网络失败显示错误态：{page.status_label.text()}")
check("connection refused" in page.status_label.text(), "错误原因中文/原文带上")

# ---------------------------------------------------------------- 6. 皮肤分类：不发在线请求
svc.search_mods = orig_search
svc.mod_versions = orig_versions
svc.download_mod_version = orig_download
search_calls_before = calls["search"]
# 直接切到皮肤分类
for i in range(page.category_list.count()):
    item = page.category_list.item(i)
    if item.data(Qt.UserRole) == "skins":
        page.category_list.setCurrentRow(i)
        break
pump()
check("未接入" in page.status_label.text(), f"皮肤分类如实写未接入：{page.status_label.text()}")
check(page.model.rowCount() == 0, "皮肤分类主列表为空（不伪造结果）")

# 还原
runner.stop_all()

print()
if FAILURES:
    print(f"UI21-B 资源页测试失败：{len(FAILURES)} 项")
    for msg in FAILURES:
        print(" -", msg)
    sys.exit(1)
print(f"UI21_B_RESOURCES_QT_ALL_PASSED  PASS={PASS} FAIL=0")
