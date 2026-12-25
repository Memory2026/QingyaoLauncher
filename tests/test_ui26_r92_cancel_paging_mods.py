"""r9.2 回归：取消后进度条要停、资源区要能翻页、已装模组能管理、版本能删。

这些点都是用户实机点名过的，所以单独立一个测试文件钉住。
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from launcher import config as cfg_mod  # noqa: E402
from launcher.ui_qt import mod_manager_dialog as mm  # noqa: E402

CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append((name, bool(ok), detail))


def test_cancel_freezes_bar():
    app = QApplication.instance() or QApplication([])
    from launcher.ui_qt.download_center import DownloadCenter
    from launcher.ui_qt.workers import TaskRunner

    center = DownloadCenter(TaskRunner(app))
    task_id = center.start_install("26.4.1", "", "")
    task = center.tasks[task_id]
    center._update_progress(task_id, 40, 100, "下载中")
    row = task["row"]
    # r9.3：抽屉里不再画第二条进度条（页内「当前安装」才是主进度条），
    # 这里断言「阶段行跟得上 + 取消后回调被丢弃」。
    check("阶段行跟着进度更新", "40%" in row["status"].text(), row["status"].text())
    check("抽屉里没有第二条进度条", row.get("bar") is None, str(row.get("bar")))
    center.cancel_task(task_id)
    frozen = row["status"].text()
    center._update_progress(task_id, 80, 100, "还在传")
    check("取消后进度回调被丢掉", row["status"].text() == frozen, row["status"].text())
    check("取消后状态是已取消", task["status"] == "cancelled", task["status"])
    app.processEvents()


def test_versions_finished_determinate():
    app = QApplication.instance() or QApplication([])
    from launcher.ui_qt.versions_page import VersionsPage
    from launcher.ui_qt.workers import TaskRunner

    page = VersionsPage(cfg_mod.DEFAULT_CONFIG, TaskRunner(app))
    page.progress_bar.setRange(0, 0)  # 模拟下载中的不确定态
    page.on_install_finished("26.4.1", False, "已取消（已下载的文件保留）")
    check("取消后回到确定范围", (page.progress_bar.minimum(), page.progress_bar.maximum()) == (0, 100),
          f"range=({page.progress_bar.minimum()},{page.progress_bar.maximum()})")
    check("取消后进度归零", page.progress_bar.value() == 0, page.progress_bar.value())
    check("取消文案还在", "已取消" in page.progress_text.text(), page.progress_text.text())


def test_resources_paging():
    app = QApplication.instance() or QApplication([])
    from launcher.ui_qt.resources_page import PAGE_SIZE, ResourcesPage
    from launcher.ui_qt.workers import TaskRunner

    page = ResourcesPage(cfg_mod.DEFAULT_CONFIG, TaskRunner(app))
    page._total = 81289
    page._page = 0
    page._hits = [{"id": "x", "name": "x"}] * PAGE_SIZE
    page._update_page_label()
    check("有上一页/下一页按钮", hasattr(page, "prev_btn") and hasattr(page, "load_more_btn"))
    check("第一页上一页禁用", not page.prev_btn.isEnabled())
    check("第一页下一页可点", page.load_more_btn.isEnabled())
    check("页码文字正确", page.page_label.text() == "第 1 页 / 共 4065 页", page.page_label.text())
    page._page = 1
    page._update_page_label()
    check("第二页上一页可点", page.prev_btn.isEnabled())
    page._total = PAGE_SIZE * 2
    page._page = 1
    page._update_page_label()
    check("末页下一页禁用", not page.load_more_btn.isEnabled())
    check("有已装模组入口", hasattr(page, "mods_btn") and page.mods_btn.text() == "管理已装模组")
    check("有本地导入入口", hasattr(page, "import_btn") and "导入" in page.import_btn.text())
    check("下一页文案正确", page.load_more_btn.text() == "下一页", page.load_more_btn.text())


def test_mod_manager():
    app = QApplication.instance() or QApplication([])
    tmp = tempfile.mkdtemp(prefix="qy_mods_")
    mods = os.path.join(tmp, "mods")
    os.makedirs(mods)
    for name in ("a.jar", "b.jar", "c.jar.disabled", "readme.txt"):
        with open(os.path.join(mods, name), "wb") as fh:
            fh.write(b"x" * 10)
    items = mm.scan_mods(mods)
    names = sorted(i["name"] for i in items)
    check("只列 jar 且含禁用项", names == ["a.jar", "b.jar", "c.jar"], names)
    disabled = [i for i in items if not i["enabled"]]
    check("禁用项被识别", len(disabled) == 1 and disabled[0]["name"] == "c.jar", disabled)

    cfg = {"instances": {"default": {"game_dir": tmp}}, "active_instance_id": "default"}
    dlg = mm.ModManagerDialog(cfg, tmp)
    check("列表行数对", dlg.tree.topLevelItemCount() == 3, dlg.tree.topLevelItemCount())
    dlg.tree.setCurrentItem(dlg.tree.topLevelItem(0))
    dlg.toggle_selected()
    check("禁用后改名成功", os.path.isfile(os.path.join(mods, "a.jar.disabled")))
    dlg.tree.setCurrentItem(dlg.tree.topLevelItem(0))
    dlg.toggle_selected()
    check("再点一下恢复启用", os.path.isfile(os.path.join(mods, "a.jar")))
    dlg.refresh()
    check("状态行有统计", "共 3 个模组" in dlg.status_label.text(), dlg.status_label.text())


def test_version_settings_has_delete():
    app = QApplication.instance() or QApplication([])
    from launcher.ui_qt.version_settings_dialog import VersionSettingsDialog

    dlg = VersionSettingsDialog(cfg_mod.DEFAULT_CONFIG,
                                {"title": "26.4.1", "version_id": "26.4.1", "path": "/tmp/g",
                                 "loader": ""})
    check("版本设置里有删除按钮", hasattr(dlg, "delete_button") and "删除" in dlg.delete_button.text())
    check("删除标记默认关闭", getattr(dlg, "deleted", None) is False)


def main():
    test_cancel_freezes_bar()
    test_versions_finished_determinate()
    test_resources_paging()
    test_mod_manager()
    test_version_settings_has_delete()
    bad = [c for c in CHECKS if not c[1]]
    for name, ok, detail in CHECKS:
        print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    print(f"\n{len(CHECKS) - len(bad)}/{len(CHECKS)} passed")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
