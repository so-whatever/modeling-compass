#!/bin/sh
# 启动国赛论文知识库工作台（默认 http://127.0.0.1:8765，可通过 PORT=8800 覆盖）
set -e
cd "$(dirname "$0")"

if [ -x ".venv_m2/bin/python" ]; then
  PY=".venv_m2/bin/python"
elif [ -x ".venv/bin/python" ]; then
  PY=".venv/bin/python"
else
  PY="python3"
fi

export PYTHONPATH="src${PYTHONPATH:+:$PYTHONPATH}"
exec "$PY" src/server.py --port "${PORT:-8765}"
