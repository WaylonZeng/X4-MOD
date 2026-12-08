"""把 MD 表达式里用到的 .属性名 和游戏官方 libraries/scriptproperties.xml 逐个比对，列出找不到的。
用法：python tools/propcheck.py [scriptproperties.xml] extensions/ai_comms/md/*.xml
（scriptproperties.xml 默认取 _deps/game_ref，双击 extract_game_ref.bat 生成）"""
import re, sys, xml.etree.ElementTree as ET
sp = ET.parse((sys.argv.pop(1) if len(sys.argv) > 1 and sys.argv[1].endswith('scriptproperties.xml') else '_deps/game_ref/libraries/scriptproperties.xml')).getroot()
tokens = set()
for p in sp.iter('property'):
    for t in p.get('name').split('.'):
        if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', t):
            tokens.add(t)
kw_prefix = set()
for k in sp.iter('keyword'):
    kw_prefix.add(k.get('name'))
src = {}
for f in sys.argv[1:]:
    src[f] = open(f, encoding='utf-8').read()
unknown = {}
keyword_re = re.compile(r'\b(' + '|'.join(sorted(kw_prefix, key=len, reverse=True)) + r')\.([A-Za-z_][A-Za-z0-9_]*)')
for f, s in src.items():
    for ln, line in enumerate(s.splitlines(), 1):
        for attr in re.findall(r'(?:value|exact|in|object|param|text|name|max|min|cue|commander|faction|space|seller|buyer|destination|macro|ware|licence|amount|target|position)="([^"]*)"', line):
            a = keyword_re.sub(' ', attr)  # drop keyword lookups like faction.argon
            a = re.sub(r"'[^']*'", "''", a)  # strip strings
            a = re.sub(r'\bmd\.\w+(\.\w+)*', ' ', a)
            a = re.sub(r'\bisclass\.\w+', 'isclass', a)  # isclass.<类名> 是简写，不是属性
            for m in re.finditer(r'(?<=[\w\}\)\]])\.([A-Za-z_][A-Za-z0-9_]*)', a):
                t = m.group(1)
                if t not in tokens:
                    unknown.setdefault(t, []).append(f'{f.split("/")[-1]}:{ln}')
for t, locs in sorted(unknown.items()):
    print(t, len(locs), locs[:4])
