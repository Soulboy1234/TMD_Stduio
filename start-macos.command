#!/bin/zsh
# 一键启动 ThermoDensity Studio（macOS）。双击运行；停止请双击 stop-macos.command。
cd "$(dirname "$0")" || exit 1

if [[ ! -x .venv/bin/python ]]; then
  print -r -- "未找到虚拟环境 .venv。请先在仓库根目录执行："
  print -r -- "  uv sync --locked --python 3.11"
  print -r -- ""
  read -r "?按回车关闭…"
  exit 1
fi

.venv/bin/python -m thermodensity --start "$@"
code=$?

if [[ $code -ne 0 ]]; then
  print -r -- ""
  read -r "?启动失败，按回车关闭…"
fi

exit $code
