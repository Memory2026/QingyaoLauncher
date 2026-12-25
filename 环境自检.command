#!/bin/bash
# 双击：只做环境自检，不安装任何依赖
cd "$(dirname "$0")" || exit 1
/bin/bash ./run.sh --check "$@"
echo
echo "按回车关闭窗口…"
read -r _
