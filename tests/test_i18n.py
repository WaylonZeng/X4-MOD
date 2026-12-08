"""多语言（2026-11-11）：MD / Lua 里玩家能看到的文字放在 t/0001-l044.xml（英文）和 t/0001-l086.xml（简体中文）。

新加文字的做法：在三个 t 文件里各加一条同编号的 <t>（l088 和 l086 内容一样），脚本里写 {98201,编号}；
带参数照旧 {98201,编号}.[a, b]，英文和中文的 %s 个数、顺序必须一致。
英文里不要用半角圆括号和花括号：游戏的文本文件把 (…) 当注释删掉、把 {…} 当引用。
"""
import re
from pathlib import Path
from xml.etree import ElementTree as ET

MOD = Path(__file__).resolve().parents[1] / "extensions" / "ai_comms"
PAGE = "98201"
CJK = re.compile(r"[一-鿿]")
REF = re.compile(r"\{%s,\s*(\d+)\}" % PAGE)


def table(lang):
    root = ET.parse(MOD / "t" / f"0001-l{lang:03d}.xml").getroot()
    assert root.tag == "language" and root.get("id") == str(lang)
    ts = root.find(f"page[@id='{PAGE}']").findall("t")
    ids = [int(e.get("id")) for e in ts]
    assert len(ids) == len(set(ids)), "编号重复"
    return {int(e.get("id")): (e.text or "") for e in ts}


EN, ZH, TW = table(44), table(86), table(88)


def test_language_tag():
    assert EN[1] == "en" and ZH[1] == "zh" and TW[1] == "zh"


def test_tables_have_the_same_ids_and_placeholders():
    assert set(EN) == set(ZH) == set(TW)
    assert ZH == TW
    bad = [i for i in EN if len(re.findall("%s", EN[i])) != len(re.findall("%s", ZH[i]))]
    assert not bad, f"英文和中文的 %s 个数不一样：{bad}"
    for i in EN:
        # 空格开头/结尾的片段是拼句子用的，两种语言里都不能是空的
        assert EN[i].strip() and ZH[i].strip(), i


def test_english_is_english_and_safe_for_t_files():
    bad = [i for i, s in EN.items() if CJK.search(s) or re.search(r"[(){}]", s)]
    assert not bad, f"英文里有中文或半角括号：{bad}"
    assert not [i for i, s in ZH.items() if re.search(r"[(){}]", s)]


def test_every_reference_exists():
    used = set()
    for f in sorted((MOD / "md").glob("*.xml")):
        used |= {int(n) for n in REF.findall(f.read_text(encoding="utf-8"))}
    lua = (MOD / "ui" / "ai_comms.lua").read_text(encoding="utf-8")
    used |= {int(n) for n in re.findall(r"\bT\((\d+),", lua)}
    assert used and not (used - set(EN)), f"脚本引用了 t 文件里没有的编号：{sorted(used - set(EN))}"


def test_no_chinese_literals_left_in_md():
    """玩家能看到的中文必须走 t 文件（调试日志 debug_text 和开发用的自检脚本除外）。"""
    left = []
    for f in sorted((MOD / "md").glob("*.xml")):
        if f.name == "ai_comms_selftest.xml":
            continue
        for e in ET.parse(f).getroot().iter():
            if e.tag == "debug_text":
                continue
            for k, v in e.attrib.items():
                for lit in re.findall(r"'((?:[^'\\]|\\.)*)'", v):
                    if CJK.search(lit):
                        left.append(f"{f.name} {e.tag}@{k}: {lit}")
    assert not left, "\n".join(left)


def test_no_non_ascii_literals_left_in_md():
    """英文界面字体缺很多字形：MD 里给玩家看的字面量也要全 ASCII。

    例外：debug_text 只进日志，开发自检脚本 ai_comms_selftest.xml 只给测试用。
    """
    left = []
    for f in sorted((MOD / "md").glob("*.xml")):
        if f.name == "ai_comms_selftest.xml":
            continue
        for e in ET.parse(f).getroot().iter():
            if e.tag == "debug_text":
                continue
            for k, v in e.attrib.items():
                for lit in re.findall(r"'((?:[^'\\]|\\.)*)'", v):
                    if any(ord(ch) > 127 for ch in lit):
                        left.append(f"{f.name} {e.tag}@{k}: {lit}")
    assert not left, "\n".join(left)


def test_lua_fallback_text_matches_chinese_table():
    lua = (MOD / "ui" / "ai_comms.lua").read_text(encoding="utf-8")
    for n, zh in re.findall(r'\bT\((\d+), "([^"]*)"\)', lua):
        assert ZH[int(n)] == zh, n


def test_fragment_spacing_matches():
    """拼句子用的片段：中文以空格结尾的，英文也要以空格结尾（否则会粘在后面的名字上）。"""
    bad = [i for i in ZH if ZH[i].endswith(" ") and not EN[i].endswith(" ")]
    assert not bad, bad


def test_english_is_plain_ascii():
    """2026-11-11 用户：英文界面的按钮乱码。英文字体里没有 ● ▲ ▼ 这类符号，英文文本只用 ASCII。"""
    bad = [i for i, s in EN.items() if re.search(r"[^\x20-\x7e]", s.replace("\\n", ""))]
    assert not bad, bad
