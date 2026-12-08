#!/bin/zsh
# 一键停止 ThermoDensity Studio（macOS）。双击运行。
cd "$(dirname "$0")" || exit 1
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"

if [[ ! -x .venv/bin/python ]] || ! .venv/bin/python -c \
  'import sys, thermodensity; raise SystemExit(sys.version_info[:2] != (3, 11))' \
  >/dev/null 2>&1; then
  print -r -- "当前目录没有可用的 Python 3.11 环境。"
  print -r -- "请先执行：uv sync --locked --python 3.11"
  print -r -- ""
  read -r "?按回车关闭…"
  exit 1
fi

.venv/bin/python -m thermodensity --stop "$@"
code=$?

if [[ $code -ne 0 ]]; then
  print -r -- ""
  read -r "?停止失败，按回车关闭…"
fi

exit $code
