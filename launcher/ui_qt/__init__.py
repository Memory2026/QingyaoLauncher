"""UI19：Qt（PySide6）界面层。

只替换 view 层：``launcher`` 下的核心模块（versions/installer/ms_auth/external_auth/
modrinth/disk_utils/localfiles/instances/game_language/config/diagnostics/official_assets/
loader_icons）原样复用。旧 Tk 界面 ``launcher/gui.py`` 保留，可用 ``main.py --ui tk`` 回退。
"""

from .app import preflight, run  # noqa: F401

__all__ = ["preflight", "run"]
