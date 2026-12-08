"""发布压缩包：只含 Mod 文件 + 安装说明 + 配置模板，不能带 Key、缓存。"""
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import make_release  # noqa: E402


def test_release_zip(tmp_path):
    out = make_release.build(tmp_path)
    names = zipfile.ZipFile(out).namelist()
    assert "ai_comms/content.xml" in names and "ai_comms/ui/ai_comms_offline.lua" in names
    assert "ai_comms/python/ai_comms_server.py" in names
    assert "安装说明.md" in names and "INSTALL_EN.md" in names and "config.example.json" in names
    assert not [n for n in names if "__pycache__" in n or n.endswith(".pyc") or n.endswith("/config.json")]
    assert all(n.startswith("ai_comms/") or "/" not in n for n in names)
    # 已撤回的输入法功能不进发布包；游戏端也不能再引用它
    assert not [n for n in names if n.endswith("ime.py") or n.endswith("ime_server.py")]
    # 每个 MD 脚本都要在包里（开发自检脚本 ai_comms_selftest.xml 除外）
    for f in (ROOT / "extensions" / "ai_comms" / "md").glob("*.xml"):
        if f.name == "ai_comms_selftest.xml":
            continue
        assert "ai_comms/md/" + f.name in names
    # 配置模板里没有真的 Key
    cfg = json.loads(zipfile.ZipFile(out).read("config.example.json").decode("utf-8"))
    assert not cfg["api_key"].startswith("sk-")


def test_release_has_no_dev_channel(tmp_path):
    """开发测试通道（远程发聊天命令）只给开发者用：发布包里不带 Python 那一半，Lua 里那一段也去掉，去掉后还能正常加载。"""
    from lupa import luajit21 as lupa_mod
    out = make_release.build(tmp_path)
    z = zipfile.ZipFile(out)
    names = z.namelist()
    assert not [n for n in names if n.endswith("devchan.py") or n.endswith(".bak")]
    for n in names:
        if n.endswith((".lua", ".py", ".xml")):
            assert "x4_ai_comms_dev" not in z.read(n).decode("utf-8"), n
    lua = z.read("ai_comms/ui/ai_comms.lua").decode("utf-8")
    assert "DEV-BEGIN" not in lua and "DevInit" in lua      # Init 里那句 if L.DevInit 留着，没有函数就不调
    rt = lupa_mod.LuaRuntime(unpack_returned_tuples=True)
    mod = rt.execute(lua)
    assert mod.L.Init is not None and mod.L.DevInit is None and mod.Dev is None
    # 源码里确实有这一段（否则上面等于没测）；现在还有 TestBP 的两小段 DEV 标记
    src = (ROOT / "extensions" / "ai_comms" / "ui" / "ai_comms.lua").read_text(encoding="utf-8")
    assert src.count("-- DEV-BEGIN") >= 1 and src.count("-- DEV-END") >= 1
    assert "x4_ai_comms_dev" in src


def test_release_has_no_test_money(tmp_path):
    """/aimoney（测试用加钱）只留在开发版里：发布包的任何文件都不能有，去掉后 MD 还是合法的 XML。"""
    import xml.etree.ElementTree as ET
    z = zipfile.ZipFile(make_release.build(tmp_path))
    for n in z.namelist():
        if n.endswith((".lua", ".py", ".xml")):
            text = z.read(n).decode("utf-8")
            assert "aimoney" not in text and "DEV-BEGIN" not in text, n
            if n.endswith(".xml"):
                ET.fromstring(z.read(n))
    src = (ROOT / "extensions" / "ai_comms" / "md" / "ai_comms_selftest.xml").read_text(encoding="utf-8")
    assert "/aimoney" in src and 'name="Dev_Money"' in src
    assert "ai_comms/md/ai_comms_selftest.xml" not in z.namelist()
