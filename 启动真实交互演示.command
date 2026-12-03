#!/bin/zsh
cd -- "$(dirname "$0")"
if ! command -v python3 >/dev/null || ! command -v npx >/dev/null; then
  echo "需要 Python 3 和 Node.js（包含 npx）。安装后重新打开。"
  read -r '?按回车退出'
  exit 1
fi
python3 server.py --ask-key --open-browser
