"""打包发布用的压缩包：dist/AI_Comms_v<版本>.zip

压缩包里：
  ai_comms/              ← 玩家复制到 X4安装目录\\extensions\\ 下（不含 __pycache__）
  安装说明.md             ← 仓库根目录的 INSTALL.md
  config.example.json    ← 在线模式的配置模板（不含任何 Key）

用法：python tools/make_release.py
"""
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MOD = ROOT / "extensions" / "ai_comms"
SKIP_DIRS = {"__pycache__", ".pytest_cache"}
SKIP_FILES = {"config.json"}          # 万一有人把带 Key 的配置放进了 Mod 文件夹
# 开发/测试脚本：/aitest、/aimoney、/aiprep 只给开发者用，不随发布包分发
SKIP_FILES |= {"ai_comms_selftest.xml"}
# 已撤回的输入法切换功能：游戏端不再调用，不随发布包分发
SKIP_FILES |= {"ai_comms_ime_server.py", "ime.py"}
# 开发测试通道（让 Claude 在开发者电脑上远程发聊天命令、跑自检）：不随发布包分发
SKIP_FILES |= {"devchan.py"}
DEV_BLOCK = re.compile(r"\n[ \t]*-- DEV-BEGIN\n.*?\n[ \t]*-- DEV-END\n", re.S)


DEV_BLOCK_XML = re.compile(r"\n[ \t]*<!-- DEV-BEGIN -->.*?<!-- DEV-END -->[ \t]*\n", re.S)


def strip_dev(text: str) -> str:
    """去掉 DEV-BEGIN ~ DEV-END 之间只给开发用的内容（Lua 的测试通道、MD 的 /aimoney）。"""
    return DEV_BLOCK_XML.sub("\n", DEV_BLOCK.sub("\n", text))


def version() -> str:
    m = re.search(r'version="(\d+)"', (MOD / "content.xml").read_text(encoding="utf-8"))
    return m.group(1) if m else "dev"


def mod_files():
    for p in sorted(MOD.rglob("*")):
        if (p.is_dir() or any(part in SKIP_DIRS for part in p.parts) or p.name in SKIP_FILES
                or p.suffix in (".pyc", ".bak")):
            continue
        yield p


def build(out_dir: Path = ROOT / "dist") -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"AI_Comms_v{version()}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in mod_files():
            name = "ai_comms/" + p.relative_to(MOD).as_posix()
            if p.suffix in (".lua", ".xml") and "DEV-BEGIN" in p.read_text(encoding="utf-8"):
                z.writestr(name, strip_dev(p.read_text(encoding="utf-8")))
            else:
                z.write(p, name)
        z.write(ROOT / "INSTALL.md", "安装说明.md")
        z.write(ROOT / "INSTALL_EN.md", "INSTALL_EN.md")
        z.write(ROOT / "config.example.json", "config.example.json")
    return out


if __name__ == "__main__":
    path = build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist")
    print(f"已生成 {path}")
