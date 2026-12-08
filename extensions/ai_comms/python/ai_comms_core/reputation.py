"""势力内的“事迹簿”与名声（M10）。

玩家做过的有分量的事，按势力记成一条条事迹（deed），同势力的其他 NPC 会“听说”：
- 同一星区的 NPC 立刻知道；
- 其他星区要等 SPREAD_DELAY 秒游戏时间（消息需要时间传开）；
- 事迹的来源 NPC 自己不需要“听说”（他自己的记忆里已经有）。

存储：memory/<存档>/_rep_<势力>.json  →  {"deeds": [...]}
deed = {"t": 游戏时间, "text": 一句话, "s": 评价 -3..3, "src": 来源 NPC 名, "src_id": 来源 NPC id, "sector": 星区}
"""

MAX_DEEDS = 40
SPREAD_DELAY = 600.0      # 秒（游戏时间）
RUMORS_IN_PROMPT = 6
MAX_TEXT = 80

# 名声称号：按事迹评价之和（从高到低匹配）
FAME_LEVELS = [
    (10, "英雄"),
    (4, "受尊敬"),
    (-3, "无名之辈"),
    (-9, "声名狼藉"),
    (None, "头号公敌"),
]


def _rid(faction: str) -> str:
    return "_rep_" + str(faction or "unknown")


def _clamp_s(v) -> int:
    try:
        v = int(round(float(v)))
    except (TypeError, ValueError):
        return 0
    return max(-3, min(3, v))


def load(memory, save_id: str, faction: str) -> list:
    return memory.load(save_id, _rid(faction)).get("deeds", [])


def add_deed(memory, save_id: str, faction: str, text: str, sentiment, src: str, src_id: str,
             sector: str, t) -> None:
    text = str(text or "").strip()[:MAX_TEXT]
    if not faction or not text:
        return
    data = memory.load(save_id, _rid(faction))
    deeds = data.get("deeds", [])
    # 同一来源短时间内的重复事迹（比如连续开火）只记一次
    for d in deeds[-5:]:
        if d.get("text") == text and d.get("src_id") == src_id:
            return
    try:
        t = float(t or 0)
    except (TypeError, ValueError):
        t = 0.0
    deeds.append({"t": t, "text": text, "s": _clamp_s(sentiment), "src": src or "某人",
                  "src_id": src_id or "", "sector": sector or ""})
    data["deeds"] = deeds[-MAX_DEEDS:]
    memory.save(save_id, _rid(faction), data)


def rumors_for(deeds: list, npc_id: str, sector: str, now) -> list:
    """这个 NPC 已经听说了的事迹（不含他自己是来源的）。"""
    try:
        now = float(now or 0)
    except (TypeError, ValueError):
        now = 0.0
    out = []
    for d in deeds:
        if d.get("src_id") and d.get("src_id") == npc_id:
            continue
        same_sector = sector and d.get("sector") == sector
        if same_sector or now - float(d.get("t", 0) or 0) >= SPREAD_DELAY:
            out.append(d)
    return out[-RUMORS_IN_PROMPT:]


def score(deeds: list) -> int:
    return sum(_clamp_s(d.get("s")) for d in deeds)


def fame_label(deeds: list) -> str:
    if not deeds:
        return ""
    sc = score(deeds)
    for threshold, label in FAME_LEVELS:
        if threshold is None or sc >= threshold:
            return label
    return ""


# 游戏事件 → 记到哪个势力、怎么描述、评价多少
def deed_from_event(ev: dict, npc: dict):
    """返回 (text, sentiment) 或 None。事迹记在来电 NPC 的势力下。"""
    if not isinstance(ev, dict):
        return None
    kind = ev.get("kind")
    name = npc.get("name") or "我们的人"
    sector = npc.get("sector") or ""
    victim = ev.get("victim") or "一艘飞船"
    vfac = ev.get("victim_faction") or ""
    where = f"在{sector}" if sector else ""
    if kind == "player_attacked_you":
        return (f"{where}无故向{name}开火", -2)
    if kind == "player_killed_ally":
        return (f"{where}击毁了我们的「{victim}」", -3)
    if kind == "player_killed_enemy":
        return (f"{where}击毁了敌方的「{victim}」" + (f"（{vfac}）" if vfac else ""), 2)
    if kind == "player_paid":
        return (f"按要求向{name}支付了 {ev.get('amount')} 信用点" + (f"（{ev.get('reason')}）" if ev.get("reason") else ""), 1)
    if kind == "mission_completed":
        return (f"出色地完成了{name}委托的任务「{ev.get('title') or '委托'}」", 2)
    if kind == "mission_failed":
        return (f"接了{name}的委托「{ev.get('title') or '委托'}」却没有完成", -1)
    if kind == "player_entered_hostile_space":
        return (f"擅自闯入我们控制的星区{ev.get('sector') or sector}", -1)
    return None
