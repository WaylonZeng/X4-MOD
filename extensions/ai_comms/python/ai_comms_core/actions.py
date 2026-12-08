"""动作校验与限额。模型的输出只是“建议”，这里决定真正执行什么。

ledger（账本）记录在记忆文件里：[{"t": 游戏时间, "kind": "...", "value": 数值}]
"""
from . import diplomacy, relations

ALLOWED = {"change_relation", "give_credits", "end_conversation",
           "demand_payment", "attack_player", "cease_fire", "follow_player", "give_ware",
           "offer_mission", "offer_deal"}

# 只有飞船能执行的动作（空间站开不了船，也没法跟随）
SHIP_ONLY = {"attack_player", "cease_fire", "follow_player", "give_ware"}


def _lim(limits, key, default):
    """从字典里取数值；取不到、是 None 或 'null' 时用默认值。"""
    try:
        v = limits.get(key, default)
        return float(default if v in (None, "", "null") else v)
    except (TypeError, ValueError, AttributeError):
        return float(default)


def _station_needs(req):
    """空间站需要的原料：{ware_id: 名字}"""
    out = {}
    needs = (((req.get("world") or {}).get("npc") or {}).get("needs")) or []
    if isinstance(needs, dict):
        needs = list(needs.values())
    for it in needs:
        if isinstance(it, dict) and it.get("id"):
            out[str(it["id"])] = str(it.get("ware") or it["id"])
    return out


def _station_need_price(req, wid):
    needs = (((req.get("world") or {}).get("npc") or {}).get("needs")) or []
    if isinstance(needs, dict):
        needs = list(needs.values())
    for it in needs:
        if isinstance(it, dict) and str(it.get("id")) == wid:
            try:
                return float(it.get("avg") or 0)
            except (TypeError, ValueError):
                return 0.0
    return 0.0


def _npc_cargo(req):
    """游戏端报告的对方货舱：{ware_id: (名字, 数量)}"""
    out = {}
    cargo = (((req.get("world") or {}).get("npc") or {}).get("cargo")) or []
    if isinstance(cargo, dict):
        cargo = list(cargo.values())
    for it in cargo:
        if isinstance(it, dict) and it.get("id"):
            try:
                out[str(it["id"])] = (str(it.get("ware") or it["id"]), int(float(it.get("amount") or 0)))
            except (TypeError, ValueError):
                pass
    return out


def _window_sum(ledger, kind, now, window):
    return sum(abs(e["value"]) for e in ledger if e.get("kind") == kind and now - e.get("t", 0) < window)


def _prune(ledger, now, window):
    return [e for e in ledger if now - e.get("t", 0) < window]


def validate(raw_actions, req, npc_ledger, faction_ledger, limits):
    """返回 (要发给游戏的动作列表, 新 npc_ledger, 新 faction_ledger, 被拒绝的说明列表)。"""
    now = _lim(req, "game_time", 0)
    window = float(limits["window_seconds"])
    npc_ledger = _prune(list(npc_ledger), now, window)
    faction_ledger = _prune(list(faction_ledger), now, window)
    current_r = _lim(req.get("player") or {}, "relation", 0.0)

    out, notes = [], []
    seen = set()
    if not isinstance(raw_actions, list):
        raw_actions = []

    for a in raw_actions:
        if not isinstance(a, dict):
            continue
        t = a.get("type")
        if t not in ALLOWED:
            notes.append(f"未知动作 {t}")
            continue
        if t in seen:  # 每种动作每轮最多一次
            continue
        seen.add(t)

        if t == "change_relation":
            try:
                d = float(a.get("delta", 0))
            except (TypeError, ValueError):
                continue
            cap = limits["relation_ui_per_action"]
            d = max(-cap, min(cap, d))
            used = _window_sum(faction_ledger, "relation", now, window)
            room = max(0.0, limits["relation_ui_per_window"] - used)
            # 只限制“加好感”的总量；降低好感不设窗口上限（单次上限仍然有效）
            if d > 0:
                d = min(d, room)
            if abs(d) < 0.05:
                if room <= 0:
                    notes.append("好感调整已达本时段上限")
                continue
            internal = relations.internal_delta_for_ui_change(current_r, d)
            out.append({"type": "change_relation", "delta_ui": round(d, 2), "value": internal})
            if d > 0:
                faction_ledger.append({"t": now, "kind": "relation", "value": d})

        elif t == "give_credits":
            try:
                amt = int(float(a.get("amount", 0)))
            except (TypeError, ValueError):
                continue
            amt = max(0, min(amt, int(limits["credits_per_action"])))
            used = _window_sum(npc_ledger, "credits", now, window)
            amt = min(amt, max(0, int(limits["credits_per_window"] - used)))
            if amt <= 0:
                notes.append("给钱已达本时段上限")
                continue
            out.append({"type": "give_credits", "amount": amt})
            npc_ledger.append({"t": now, "kind": "credits", "value": amt})

        elif t == "end_conversation":
            out.append({"type": "end_conversation"})

        elif t in SHIP_ONLY and (req.get("npc") or {}).get("role") == "station":
            notes.append(f"空间站不能执行 {t}")

        elif t == "demand_payment":
            try:
                amt = int(float(a.get("amount", 0)))
            except (TypeError, ValueError):
                continue
            amt = min(amt, int(_lim(limits, "demand_max", 1000000)))
            if amt < 100:
                continue
            reason = str(a.get("reason") or "").strip()[:20] or "费用"
            out.append({"type": "demand_payment", "amount": amt, "reason": reason})

        elif t == "attack_player":
            out.append({"type": "attack_player"})

        elif t == "cease_fire":
            out.append({"type": "cease_fire"})

        elif t == "follow_player":
            try:
                minutes = float(a.get("minutes", 10))
            except (TypeError, ValueError):
                minutes = 10.0
            minutes = max(1.0, min(minutes, _lim(limits, "follow_max_minutes", 30)))
            out.append({"type": "follow_player", "seconds": int(minutes * 60)})

        elif t == "offer_mission":
            kind = a.get("kind")
            role = (req.get("npc") or {}).get("role")
            try:
                reward = int(float(a.get("reward", 0)))
                minutes = float(a.get("minutes", 60))
            except (TypeError, ValueError):
                continue
            reward = max(1000, min(reward, int(_lim(limits, "mission_reward_max", 500000))))
            minutes = int(max(_lim(limits, "mission_minutes_min", 10), min(minutes, _lim(limits, "mission_minutes_max", 120))))
            title = str(a.get("title") or "").strip()[:20]
            m = {"type": "offer_mission", "reward": reward, "minutes": minutes}
            if kind == "deliver":
                if role != "station":
                    notes.append("只有空间站能委托送货")
                    continue
                needs = _station_needs(req)
                wid = str(a.get("ware") or "")
                if wid not in needs:
                    wid = next((k for k, name in needs.items() if name == wid), "")
                if not wid:
                    notes.append(f"空间站不需要 {a.get('ware')}")
                    continue
                try:
                    amt = int(float(a.get("amount", 0)))
                except (TypeError, ValueError):
                    continue
                amt = max(1, min(amt, int(_lim(limits, "mission_amount_max", 5000))))
                # 货款另算（卖给空间站走正常交易，或自动交付时按均价付），报酬是额外佣金：
                # 至少为货物均价总值的 mission_commission_min（默认 20%）
                floor = int(amt * _station_need_price(req, wid) * _lim(limits, "mission_commission_min", 0.2))
                if reward < floor:
                    notes.append(f"委托报酬 {reward} 低于货值的下限，抬到 {floor}")
                    reward = min(floor, int(_lim(limits, "mission_reward_max", 500000)))
                    m["reward"] = reward
                m.update({"kind": "deliver", "ware": wid, "ware_name": needs[wid], "amount": amt,
                          "title": title or f"运送{needs[wid]}"})
            elif kind == "kill":
                m.update({"kind": "kill", "title": title or "清除威胁"})
            else:
                notes.append(f"未知任务类型 {kind}")
                continue
            out.append(m)

        elif t == "offer_deal":
            act, note = diplomacy.validate_deal(a, req, npc_ledger, faction_ledger, limits, now, window)
            if note:
                notes.append("交易：" + note)
            if act:
                out.append(act)

        elif t == "give_ware":
            cargo = _npc_cargo(req)
            wid = str(a.get("ware") or a.get("ware_id") or "")
            if wid not in cargo:
                # 模型可能给的是中文名
                wid = next((k for k, (name, _) in cargo.items() if name == wid), "")
            if not wid:
                notes.append(f"货舱里没有 {a.get('ware')}")
                continue
            try:
                amt = int(float(a.get("amount", 0)))
            except (TypeError, ValueError):
                continue
            amt = max(0, min(amt, cargo[wid][1]))
            used = sum(1 for e in npc_ledger if e.get("kind") == "give_ware" and now - e.get("t", 0) < window)
            if used >= int(_lim(limits, "give_ware_per_window", 1)):
                notes.append("转让货物已达本时段上限")
                continue
            if amt <= 0:
                continue
            out.append({"type": "give_ware", "ware": wid, "ware_name": cargo[wid][0], "amount": amt})
            npc_ledger.append({"t": now, "kind": "give_ware", "value": 1})

    # 交易和索要钱款共用面板上的“支付”按钮：有交易时不再另外索款
    if any(x["type"] == "offer_deal" for x in out):
        out = [x for x in out if x["type"] != "demand_payment"]

    # 同一轮里既开火又停火，说明模型自相矛盾，两个都不执行
    types = {x["type"] for x in out}
    if "attack_player" in types and "cease_fire" in types:
        out = [x for x in out if x["type"] not in ("attack_player", "cease_fire")]
        notes.append("同时要求开火和停火，已忽略")

    # 挂断放在最后执行
    out.sort(key=lambda x: x["type"] == "end_conversation")
    return out, npc_ledger, faction_ledger, notes
