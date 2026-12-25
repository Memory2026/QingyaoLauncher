"""Qingyao launcher 包。

模块划分：
- config.py       配置读写、账户数据结构、实例目录、离线 UUID
- java_detect.py  Java 探测与版本匹配、Mojang 自带 runtime 封装
- versions.py     版本清单（官方/BMCLAPI）、已装版本、删除/修复
- instances.py    实例（独立游戏目录）增删切换
- installer.py    mclib 安装封装（原版/整合包）
- modrinth.py     Modrinth 模组/资源包/数据包搜索与下载（公开 API）
- localfiles.py   本地模组/资源包/光影/数据包目录管理
- external_auth.py V3 预留：Yggdrasil 外置登录函数骨架（未联调）
- launcher.py     启动参数组装、命令后处理、进程管理
- gui.py          tkinter 中文界面
"""

__version__ = "1.0.0-mvp"
