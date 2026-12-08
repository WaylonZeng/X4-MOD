import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY_DIR = ROOT / "extensions" / "ai_comms" / "python"
LUA_FILE = ROOT / "extensions" / "ai_comms" / "ui" / "ai_comms.lua"
sys.path.insert(0, str(PY_DIR))

import os
# 本地假服务器测试不要走代理
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
