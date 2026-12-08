"""
脱离游戏测试 AI 对话（里程碑 M2）。

用法（在仓库根目录）：
    python tools/chat_cli.py                 # 用 config.json 里的 DeepSeek Key
    python tools/chat_cli.py --mock          # 不联网，用假回复测流程
    python tools/chat_cli.py --faction teladi --name "Ol Nosrep" --relation 0.1

输入 /bye 退出，/raw 切换是否显示原始 JSON。
它和游戏走的是完全相同的 Engine 代码，只是把“游戏”换成了命令行。
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "extensions" / "ai_comms" / "python"))

from ai_comms_core.config import home_dir, load_config  # noqa: E402
from ai_comms_core.engine import Engine  # noqa: E402
from ai_comms_core.llm import DeepSeekClient, MockLLM  # noqa: E402
from ai_comms_core.memory import MemoryStore  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true", help="不调用 DeepSeek，用假回复")
    ap.add_argument("--faction", default="argon")
    ap.add_argument("--faction-name", default="阿尔贡联邦")
    ap.add_argument("--name", default="米勒船长")
    ap.add_argument("--role", default="ship_captain", choices=["ship_captain", "station"])
    ap.add_argument("--relation", type=float, default=0.01, help="内部关系值 -1..1（0.01 约等于界面 +10）")
    ap.add_argument("--sector", default="阿尔贡首星")
    ap.add_argument("--save", default="cli_test")
    args = ap.parse_args()

    cfg = load_config()
    llm = MockLLM() if args.mock else DeepSeekClient(cfg)
    mem_root = home_dir() / "memory"
    engine = Engine(cfg, llm, MemoryStore(mem_root), log=lambda m: print(f"  [log] {m}"))
    print(f"记忆目录: {mem_root}   模型: {'MOCK' if args.mock else cfg['model']}")

    game_time = 0.0
    show_raw = False
    req_id = 1

    def send(typ, text=""):
        nonlocal req_id
        req = {
            "type": typ, "id": req_id, "text": text, "save_id": args.save, "game_time": game_time,
            "npc": {"id": f"{args.faction}:CLI-001", "name": args.name, "role": args.role,
                    "faction": args.faction, "faction_name": args.faction_name,
                    "ship": "测试飞船", "sector": args.sector},
            "player": {"name": "测试玩家", "relation": args.relation, "credits": 100000},
        }
        req_id += 1
        t0 = time.time()
        out = engine.handle_raw(json.dumps(req, ensure_ascii=False))
        engine.run_deferred()
        resp = json.loads(out)
        if show_raw:
            print("  [raw]", out)
        if resp.get("type") == "reply":
            print(f"{resp['speaker']}：{resp['reply']}   ({time.time() - t0:.1f}s)")
            for a in resp.get("actions", []):
                print(f"  [动作] {a}")
        else:
            print(f"  [{resp.get('type')}] {resp.get('message', resp)}")

    send("greet")
    while True:
        try:
            text = input("你：").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text == "/bye":
            break
        if text == "/raw":
            show_raw = not show_raw
            continue
        game_time += 60
        send("chat", text)


if __name__ == "__main__":
    main()
