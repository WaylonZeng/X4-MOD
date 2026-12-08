"""从游戏包里提取星图相关文件（只读，不改游戏），给 Claude 设计新星区用（2026-11-06）。

用法：python tools/extract_maps.py "X4 安装目录"
输出：_deps/game_ref/maps_ref/（已被 .gitignore 排除）
  base/...            本体：maps/xu_ep2_universe/*、libraries/mapdefaults.xml、god.xml、region_definitions.xml、
                      regionyields.xml、highwayconfigurations.xml、t/0001-l044.xml（英文）、t/0001-l086.xml（简体中文）
  <dlc id>/...        各官方 DLC 对上面这些文件的补丁（DLC 也会改星图）
  list.txt            提取了哪些文件、各多大
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate_md import extract  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "_deps" / "game_ref" / "maps_ref"

WANT_EXACT = {
    "libraries/mapdefaults.xml", "libraries/god.xml", "libraries/region_definitions.xml",
    "libraries/regionyields.xml", "libraries/highwayconfigurations.xml",
    "t/0001-l044.xml", "t/0001-l086.xml",
}


def wanted(v: str) -> bool:
    return v in WANT_EXACT or (v.startswith("maps/xu_ep2_universe/") and v.endswith(".xml"))


def _num(p: Path):
    m = re.match(r"\D*(\d+)", p.stem)
    return int(m.group(1)) if m else 10 ** 9


def index_dir(folder: Path, pattern: str) -> dict:
    """{虚拟路径: (dat, 偏移, 大小)}，编号大的包覆盖编号小的。"""
    index = {}
    cats = [p for p in folder.glob(pattern) if not p.stem.endswith("_sig")]
    for cat in sorted(cats, key=_num):
        dat = cat.with_suffix(".dat")
        if not dat.exists():
            continue
        offset = 0
        with open(cat, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                parts = line.rstrip("\r\n").rsplit(" ", 3)
                if len(parts) != 4:
                    continue
                path, size = parts[0].replace("\\", "/").lower(), int(parts[1])
                index[path] = (dat, offset, size)
                offset += size
    return index


def dump(index: dict, prefix: str, log: list) -> int:
    n = 0
    for v in sorted(index):
        if not wanted(v):
            continue
        data = extract(index, v)
        p = OUT / prefix / v
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        log.append(f"{prefix}/{v} {len(data)}")
        n += 1
    return n


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    game = Path(argv[0])
    log = []
    n = dump(index_dir(game, "*.cat"), "base", log)
    if n == 0:
        print("没找到星图文件，请确认路径是 X4 安装目录。")
        return 1
    ext = game / "extensions"
    for d in sorted(ext.glob("ego_dlc_*")):
        n += dump(index_dir(d, "ext_*.cat"), d.name, log)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "list.txt").write_text("\n".join(log), encoding="utf-8")
    print(f"完成：提取了 {n} 个文件到 {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
