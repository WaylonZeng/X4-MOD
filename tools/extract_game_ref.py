"""从游戏 .cat/.dat 包里提取开发参考文件（不用开游戏），给 Claude 查属性名/指令参数用。

用法：python tools/extract_game_ref.py "X4 安装目录"
输出：_deps/game_ref/（已被 .gitignore 排除）
  aiscripts/order.*.xml          所有可下达的飞船指令（id 和参数名）
  libraries/scriptproperties.xml MD 表达式属性表
  md/*.xml                       游戏自己用到 create_order 的 MD 脚本（当写法范例）
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate_md import read_catalog, extract  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "_deps" / "game_ref"


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    index = read_catalog(Path(argv[0]))
    if not index:
        print("没找到 .cat 包，请确认路径是 X4 安装目录。")
        return 1
    n = 0
    for v in sorted(index):
        want = ((v.startswith("aiscripts/order.") and v.endswith(".xml")) or v == "libraries/scriptproperties.xml"
                or v in ("libraries/wares.xml", "libraries/defaults.xml", "libraries/parameters.xml")
                or (v.endswith(".xml") and ("buildprocessor" in v or "buildmodule" in v or "build_" in v)
                    and v.startswith("assets/")))
        data = None
        if not want and v.startswith("md/") and v.endswith(".xml"):
            data = extract(index, v)
            want = b"create_order" in data
        if not want:
            continue
        data = data if data is not None else extract(index, v)
        p = OUT / v
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        n += 1
    print(f"完成：提取了 {n} 个文件到 {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
