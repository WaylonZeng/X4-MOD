"""多语言小工具（2026-11-11）。玩家能看到的文字在 extensions/ai_comms/t/0001-l044.xml（英文）、
0001-l086.xml（简体中文）、0001-l088.xml（繁体玩家，内容同简体），页号 98201；脚本里写 {98201,编号}。

    python tools/i18n.py show md/ai_comms_fleet.xml      把编号换回中文打印出来（读代码用，可加 en 看英文）
    python tools/i18n.py find 运营资金                    按中文或英文找编号
    python tools/i18n.py add "中文原文" "English text"    三个文件各加一条，打印新编号

英文里不要用半角 ( ) { }：游戏把 (…) 当注释删掉、把 {…} 当引用；用 [ ] 代替。%s 的个数和顺序两种语言必须一致。
"""
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape, unescape

MOD = Path(__file__).resolve().parents[1] / "extensions" / "ai_comms"
PAGE = 98201
LANGS = {"en": 44, "zh": 86, "tw": 88}
ROW = re.compile(r'<t id="(\d+)">(.*?)</t>', re.S)


def path(lang):
    return MOD / "t" / f"0001-l{LANGS[lang]:03d}.xml"


def table(lang):
    return {int(i): unescape(s) for i, s in ROW.findall(path(lang).read_text(encoding="utf-8"))}


def show(file, lang="zh"):
    tb = table(lang)
    text = (MOD / file).read_text(encoding="utf-8")
    return re.sub(r"\{%d,\s*(\d+)\}" % PAGE, lambda m: "'" + tb.get(int(m.group(1)), m.group(0)) + "'", text)


def add(zh, en):
    if zh.count("%s") != en.count("%s"):
        raise SystemExit("中文和英文的 %s 个数不一样")
    if re.search(r"[(){}]", en + zh):
        raise SystemExit("不要用半角 ( ) { }，用 [ ] 或全角括号")
    new = max(table("zh")) + 1
    for lang, s in (("en", en), ("zh", zh), ("tw", zh)):
        p = path(lang)
        t = p.read_text(encoding="utf-8")
        row = f'    <t id="{new}">{escape(s)}</t>\n  </page>'
        p.write_text(t.replace("  </page>", row, 1), encoding="utf-8", newline="")
    return new


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) >= 2 and a[0] == "show":
        sys.stdout.reconfigure(encoding="utf-8")
        print(show(a[1], a[2] if len(a) > 2 else "zh"))
    elif len(a) == 2 and a[0] == "find":
        sys.stdout.reconfigure(encoding="utf-8")
        zh, en = table("zh"), table("en")
        for i in sorted(zh):
            if a[1] in zh[i] or a[1].lower() in en[i].lower():
                print(f"{{{PAGE},{i}}}  {zh[i]}  |  {en[i]}")
    elif len(a) == 3 and a[0] == "add":
        print(f"{{{PAGE},{add(a[1], a[2])}}}")
    else:
        print(__doc__)
