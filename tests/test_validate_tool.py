"""用伪造的 .cat/.dat 包测试 validate_md.py 的提取和校验逻辑。"""
import importlib.util
import sys
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "validate_md.py"
spec = importlib.util.spec_from_file_location("validate_md", TOOL)
vm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vm)

MD_XSD = b'''<?xml version="1.0"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:include schemaLocation="common.xsd"/>
  <xs:element name="mdscript" type="RootType"/>
</xs:schema>'''
COMMON_XSD = b'''<?xml version="1.0"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:complexType name="RootType">
    <xs:sequence><xs:element name="ok" minOccurs="0"/></xs:sequence>
    <xs:attribute name="name"/>
  </xs:complexType>
</xs:schema>'''


def write_pack(d: Path, num: str, files: dict):
    cat_lines, blob = [], b""
    for path, data in files.items():
        cat_lines.append(f"{path} {len(data)} 1700000000 0123456789abcdef0123456789abcdef")
        blob += data
    (d / f"{num}.cat").write_text("\n".join(cat_lines) + "\n", encoding="utf-8")
    (d / f"{num}.dat").write_bytes(blob)


def test_extract_with_override_and_include(tmp_path):
    game = tmp_path / "game"
    game.mkdir()
    write_pack(game, "01", {"libraries/md.xsd": b"old", "libraries/some file.xml": b"x"})
    write_pack(game, "08", {"libraries/md.xsd": MD_XSD, "libraries/common.xsd": COMMON_XSD})
    write_pack(game, "08_sig", {"libraries/md.xsd": b"signature, ignored"})
    idx = vm.read_catalog(game)
    assert vm.extract(idx, "libraries/some file.xml") == b"x"   # 路径带空格
    out = tmp_path / "cache"
    xsd = vm.extract_schemas(game, out)
    assert xsd.read_bytes() == MD_XSD                            # 编号大的包覆盖
    assert (out / "common.xsd").read_bytes() == COMMON_XSD       # 跟随 include


def test_validate_reports_errors(tmp_path, capsys):
    pytest.importorskip("lxml")
    (tmp_path / "md.xsd").write_bytes(MD_XSD)
    (tmp_path / "common.xsd").write_bytes(COMMON_XSD)
    good = tmp_path / "good.xml"
    good.write_text('<mdscript name="a"><ok/></mdscript>', encoding="utf-8")
    bad = tmp_path / "bad.xml"
    bad.write_text('<mdscript name="a"><nope/></mdscript>', encoding="utf-8")
    assert vm.validate(tmp_path / "md.xsd", [good]) == 0
    assert vm.validate(tmp_path / "md.xsd", [bad]) >= 1
    assert "bad.xml:1" in capsys.readouterr().out
