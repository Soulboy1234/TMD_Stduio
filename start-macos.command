#!/bin/zsh
# 一键启动 ThermoDensity Studio（macOS）。双击运行；停止请双击 stop-macos.command。
cd "$(dirname "$0")" || exit 1
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"

if [[ ! -x .venv/bin/python ]] || ! .venv/bin/python -c \
  'import sys, duckdb, numpy, thermodensity; raise SystemExit(sys.version_info[:2] != (3, 11))' \
  >/dev/null 2>&1; then
  if ! command -v uv >/dev/null 2>&1; then
    print -r -- "本地虚拟环境缺失或已随项目移动失效，且 PATH 中找不到 uv。"
    print -r -- "请安装 uv 后在当前目录执行：uv sync --locked --python 3.11"
    print -r -- ""
    read -r "?按回车关闭…"
    exit 1
  fi
  print -r -- "正在为当前目录重建本地环境…"
  if ! uv sync --locked --python 3.11; then
    print -r -- "环境重建失败。"
    read -r "?按回车关闭…"
    exit 1
  fi
fi

.venv/bin/python -m thermodensity --start "$@"
code=$?

if [[ $code -ne 0 ]]; then
  print -r -- ""
  read -r "?启动失败，按回车关闭…"
fi

exit $code
