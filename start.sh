#!/bin/sh
# 本机启动知识库界面：http://127.0.0.1:8765
cd "$(dirname "$0")"
exec .venv_m2/bin/python src/server.py --port "${PORT:-8765}"
