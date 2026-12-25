#!/bin/bash
# 双击本文件即可启动 Qingyao（macOS 会用它打开「终端」）
cd "$(dirname "$0")" || exit 1
exec /bin/bash ./run.sh "$@"
