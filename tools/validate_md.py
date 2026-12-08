"""
用游戏自带的 md.xsd 校验本 Mod 的 MD 脚本（不用开游戏）。

用法：
    pip install lxml
    python tools/validate_md.py "%X4_GAME%"

工作方式：从游戏目录的 .cat/.dat 包里提取 libraries/md.xsd 及其引用的其他 xsd，
缓存到 tools/.xsd_cache/，然后逐个校验 extensions/ai_comms/md/*.xml。
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MD_DIR = ROOT / "extensions" / "ai_comms" / "md"
CACHE = Path(__file__).resolve().parent / ".xsd_cache"


def _cat_sort_key(p: Path):
    m = re.match(r"(\d+)", p.stem)
    return (int(m.group(1)) if m else 10 ** 9, p.name)


def read_catalog(game_dir: Path) -> dict:
    """返回 {虚拟路径: (dat 文件, 偏移, 大小)}。编号大的包覆盖编号小的。"""
    index = {}
    cats = [p for p in Path(game_dir).glob("*.cat") if not p.stem.endswith("_sig")]
    for cat in sorted(cats, key=_cat_sort_key):
        dat = cat.with_suffix(".dat")
        if not dat.exists():
            continue
        offset = 0
        with open(cat, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.rstrip("\r\n")
                if not line:
                    continue
                # 每行：路径 大小 时间戳 md5；路径里可能有空格，所以从右边切
                parts = line.rsplit(" ", 3)
                if len(parts) != 4:
                    continue
                path, size = parts[0], int(parts[1])
                index[path.replace("\\", "/").lower()] = (dat, offset, size)
                offset += size
    return index


def extract(index: dict, vpath: str) -> bytes:
    dat, off, size = index[vpath.lower()]
    with open(dat, "rb") as f:
        f.seek(off)
        return f.read(size)


def extract_schemas(game_dir: Path, out_dir: Path) -> Path:
    index = read_catalog(game_dir)
    if "libraries/md.xsd" not in index:
        raise SystemExit(f"在 {game_dir} 的 .cat 包里找不到 libraries/md.xsd，请确认路径是 X4 安装目录。")
    out_dir.mkdir(parents=True, exist_ok=True)
    todo, done = ["libraries/md.xsd"], set()
    while todo:
        v = todo.pop()
        if v in done:
            continue
        done.add(v)
        data = extract(index, v)
        (out_dir / Path(v).name).write_bytes(data)
        # 跟踪 xs:include / xs:import 引用的其他 xsd
        for loc in re.findall(rb'schemaLocation="([^"]+)"', data):
            ref = "libraries/" + Path(loc.decode()).name
            if ref.lower() in index:
                todo.append(ref)
    return out_dir / "md.xsd"


def validate(xsd_path: Path, files) -> int:
    try:
        from lxml import etree
    except ImportError:
        raise SystemExit("需要 lxml：pip install lxml")
    print("正在编译游戏的 schema（common.xsd 很大，通常需要 2~5 分钟，期间没有输出是正常的）...", flush=True)
    try:
        schema = etree.XMLSchema(etree.parse(str(xsd_path)))
    except etree.XMLSchemaParseError as e:
        raise SystemExit(f"lxml 无法解析游戏的 md.xsd：{e}\n这种情况请改用 VS Code 的 XML 插件打开脚本查看报错。")
    errors = 0
    for f in files:
        doc = etree.parse(str(f))
        if schema.validate(doc):
            print(f"[通过] {f.name}")
            continue
        for err in schema.error_log:
            errors += 1
            print(f"[错误] {f.name}:{err.line}  {err.message}")
    return errors


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    if not argv:
        print(__doc__)
        return 2
    print("正在从游戏包里提取 md.xsd ...", flush=True)
    xsd = extract_schemas(Path(argv[0]), CACHE)
    files = sorted(MD_DIR.glob("*.xml"))
    n = validate(xsd, files)
    print("全部通过。" if n == 0 else f"共 {n} 个错误。把这段输出发给 Claude。")
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main())
