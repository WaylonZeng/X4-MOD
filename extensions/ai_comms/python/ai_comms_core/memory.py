"""NPC 记忆：按 存档/NPC 分文件存 JSON。"""
import json
import re
from pathlib import Path

_SAFE = re.compile(r"[^0-9A-Za-z_\-一-鿿]+")


def _safe_name(s: str) -> str:
    s = _SAFE.sub("_", str(s or "unknown")).strip("_")
    return (s or "unknown")[:80]


class MemoryStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    def _path(self, save_id: str, npc_id: str) -> Path:
        return self.root / _safe_name(save_id) / (_safe_name(npc_id) + ".json")

    def load(self, save_id: str, npc_id: str) -> dict:
        p = self._path(save_id, npc_id)
        if p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                data.setdefault("summary", "")
                data.setdefault("turns", [])
                data.setdefault("ledger", [])
                data.setdefault("events", [])
                return data
            except (OSError, ValueError):
                pass  # 文件损坏就当成新 NPC
        return {"summary": "", "turns": [], "ledger": [], "events": []}

    def save(self, save_id: str, npc_id: str, data: dict) -> None:
        p = self._path(save_id, npc_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        tmp.replace(p)

    def load_faction_ledger(self, save_id: str, faction: str) -> list:
        return self.load(save_id, "_faction_" + str(faction)).get("ledger", [])

    def save_faction_ledger(self, save_id: str, faction: str, ledger: list) -> None:
        data = self.load(save_id, "_faction_" + str(faction))
        data["ledger"] = ledger
        self.save(save_id, "_faction_" + str(faction), data)
