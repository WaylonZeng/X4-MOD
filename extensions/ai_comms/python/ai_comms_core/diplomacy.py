"""外交谈判（M23）：NPC 向玩家开出的交易——改善关系、停火、许可证、雇佣护航。

模型只决定“提不提、开多少价”；这里按规则校验、定底价，给游戏端一个 offer_deal 动作。
玩家在面板上点“支付”后由 md/ai_comms_actions.xml 的 Apply_Deal 生效（钱转给对方势力）。

规则（尽量贴近原版）：
  - relation 改善关系：只在中立区间内（界面 -9 ~ +8）花钱拉近，每次 1~2 点，最多拉到 +9；
    钱买不来真正的友谊（+10 以上要靠任务、战功、庆典）。同一势力每小时一次。
  - ceasefire 停火：对方势力敌视玩家（界面 ≤ -10）时，付一笔赔款把关系提到约 -9（脱离敌对）。
  - license 许可证：游戏里该势力能卖的许可证，价格就是游戏标价；玩家要满足游戏的关系/前置条件，已有的不卖。
  - hire 雇佣护航：（仅战斗飞船）跟随护送玩家 10~30 分钟，按船的大小每分钟收费。
  - relation / ceasefire / license 只有空间站或大型军舰（L/XL 战舰）有权谈。
"""
from . import relations

DEALS = ("relation", "ceasefire", "license", "hire")
NO_PEACE = {"xenon", "khaak", "kha'ak"}

RELATION_BASE = 100000           # 界面关系 0 时每点的底价
RELATION_MAX_UI = 9              # 花钱最多拉到这里
CEASEFIRE_BASE = 300000
CEASEFIRE_PER_POINT = 50000
CEASEFIRE_TARGET_UI = -9
# 只卖原版里向势力代表花钱买的许可证（其他的靠关系等级、庆典或外交系统获得，不能用钱买；
# 2026-11-01 曾把“特使销售合同”当成 1 Cr 卖了）
SELLABLE_LICENCES = {"police", "tradesubscription"}
MIN_LICENCE_PRICE = 1000
HIRE_PER_MIN = {"S": 1500, "M": 4000, "L": 12000, "XL": 25000}
HIRE_MIN, HIRE_MAX = 10, 30
PRICE_SPREAD = 3                 # 模型可以在底价的 1~3 倍之间开价


def _num(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _list(v):
    if isinstance(v, dict):
        v = list(v.values())
    return [x for x in (v or []) if isinstance(x, dict)]


def _yes(v):
    return v is True or v == "true" or (isinstance(v, (int, float)) and not isinstance(v, bool) and v == 1)


def _world(req):
    w = req.get("world")
    return w if isinstance(w, dict) else {}


def _npc_world(req):
    n = _world(req).get("npc")
    return n if isinstance(n, dict) else {}


def licences(req) -> list:
    d = _world(req).get("diplo")
    d = d if isinstance(d, dict) else {}
    cur = _num((req.get("player") or {}).get("relation"), 0.0) or 0.0
    out = []
    for x in _list(d.get("licences")):
        if str(x.get("type") or "") in SELLABLE_LICENCES and (_num(x.get("price"), 0) or 0) >= MIN_LICENCE_PRICE:
            x = dict(x)
            # 游戏端取不到 canholdlicence 时，按“关系 ≥ 最低关系”估计（前置许可证就没法判断了）
            if x.get("canhold") in (None, "null", ""):
                mr = _num(x.get("minrel"))
                x["canhold"] = mr is None or cur >= mr
            out.append(x)
    return out


def locked(req) -> bool:
    d = _world(req).get("diplo")
    return isinstance(d, dict) and _yes(d.get("locked"))


def rel_ui(req) -> float:
    return relations.ui_from_internal(_num((req.get("player") or {}).get("relation"), 0.0) or 0.0)


def has_authority(req) -> bool:
    """空间站，或 L/XL 级战舰，才有资格代表势力谈关系、停火、许可证。"""
    npc = req.get("npc") or {}
    if npc.get("role") == "station":
        return True
    w = _npc_world(req)
    return w.get("size") in ("L", "XL") and w.get("purpose") == "fight"


def relation_floor(cur_ui: float, points: int) -> int:
    return int(sum(RELATION_BASE * 2 ** ((cur_ui + i) / 10.0) for i in range(points)))


def ceasefire_floor(cur_ui: float) -> int:
    return int(CEASEFIRE_BASE + CEASEFIRE_PER_POINT * max(0.0, -cur_ui - 10))


def hire_floor(size: str, minutes: int) -> int:
    return int(HIRE_PER_MIN.get(size or "M", HIRE_PER_MIN["M"]) * minutes)


def _price(asked, floor, cap):
    p = _num(asked, 0) or 0
    p = max(floor, min(int(p), floor * PRICE_SPREAD))
    return int(min(p, max(cap, floor)))


def describe(req) -> list:
    """写进 NPC 提示词：这位 NPC 能谈哪些交易、底价多少。"""
    faction = str((req.get("npc") or {}).get("faction") or "").lower()
    if faction in NO_PEACE or faction in ("player", ""):
        return []
    cur = rel_ui(req)
    auth = has_authority(req)
    lines = ["外交交易（用 offer_deal 提出，玩家点“支付”才生效；价格只能高于等于底价，最多 3 倍）："]
    if locked(req):
        lines.append("  · 你们势力和玩家的关系被局势锁定了（剧情/战争），关系和停火都谈不了。")
    elif auth:
        if cur <= -10:
            lines.append(f"  · ceasefire 停火：你们和玩家处于敌对状态，他付赔款（底价 {ceasefire_floor(cur):,} Cr）就把关系提到刚好不敌对。")
        elif cur < RELATION_MAX_UI:
            room = int(min(2, RELATION_MAX_UI - cur))
            lines.append(f"  · relation 改善关系：花钱换好感，每次 1~{max(room, 1)} 点（1 点底价 {relation_floor(cur, 1):,} Cr），"
                         f"最多到 +{RELATION_MAX_UI}；再往上要靠实际行动，钱买不来。")
        else:
            lines.append("  · 关系已经很好了，不能再用钱买好感。")
    if auth:
        sellable = [x for x in licences(req) if not _yes(x.get("has"))]
        if sellable:
            txt = []
            for x in sellable[:8]:
                t = f"{x.get('name') or x['type']}[{x['type']}] {(_num(x.get('price'), 0) or 0):,.0f} Cr"
                if not _yes(x.get("canhold")):
                    mr = _num(x.get("minrel"))
                    t += "（玩家条件不够" + (f"，要关系 {relations.ui_from_internal(mr):+.0f}" if mr is not None else "") + "）"
                txt.append(t)
            lines.append("  · license 许可证（游戏标价，不能讲价）：" + "；".join(txt))
        owned = [x.get("name") or x["type"] for x in licences(req) if _yes(x.get("has"))]
        if owned:
            lines.append("  · 玩家已经有的许可证：" + "、".join(owned))
    else:
        lines.append("  · 你只是普通船长，关系、停火、许可证这种事要玩家去找空间站或大型军舰谈。")
    w = _npc_world(req)
    if (req.get("npc") or {}).get("role") != "station" and w.get("purpose") == "fight" and cur > -10:
        lines.append(f"  · hire 雇佣护航：你可以受雇跟随保护玩家 {HIRE_MIN}~{HIRE_MAX} 分钟，"
                     f"每分钟底价 {HIRE_PER_MIN.get(w.get('size') or 'M', HIRE_PER_MIN['M']):,} Cr。")
    return lines if len(lines) > 1 else []


def validate_deal(a: dict, req: dict, npc_ledger: list, faction_ledger: list, limits: dict, now: float, window: float):
    """返回 (动作或 None, 说明或 None)。限额账目在玩家真正付款后才记（engine 收到 player_paid 时调 ledger_entry）。"""
    deal = str(a.get("deal") or "").strip().lower()
    if deal in ("license", "licence", "许可证"):
        deal = "license"
    if deal not in DEALS:
        return None, f"未知交易 {deal}"
    faction = str((req.get("npc") or {}).get("faction") or "").lower()
    if faction in NO_PEACE:
        return None, "这个势力不谈判"
    cur = rel_ui(req)
    cap = int(_num(limits.get("deal_max"), 20000000) or 20000000)
    w = _npc_world(req)
    is_station = (req.get("npc") or {}).get("role") == "station"
    if deal in ("relation", "ceasefire", "license") and not has_authority(req):
        return None, f"普通船长无权谈 {deal}"

    if deal == "relation":
        if locked(req):
            return None, "关系被锁定"
        if cur <= -10:
            return None, "敌对时要先停火"
        if cur >= RELATION_MAX_UI:
            return None, "关系已经够好，钱买不来更多"
        if any(e.get("kind") == "deal_relation" and now - e.get("t", 0) < window for e in faction_ledger):
            return None, "这个势力一小时内已经卖过一次好感"
        try:
            pts = int(float(a.get("points") or 1))
        except (TypeError, ValueError):
            pts = 1
        pts = max(1, min(pts, 2, int(RELATION_MAX_UI - cur) or 1))
        floor = relation_floor(cur, pts)
        price = _price(a.get("price"), floor, cap)
        internal = relations.internal_delta_for_ui_change(_num((req.get("player") or {}).get("relation"), 0.0) or 0.0, pts)
        return ({"type": "offer_deal", "deal": "relation", "price": price, "delta_ui": pts, "value": internal,
                 "title": f"改善关系 +{pts}"}, None)

    if deal == "ceasefire":
        if locked(req):
            return None, "关系被锁定"
        if cur > -10:
            return None, "你们并不敌对，用不着停火"
        floor = ceasefire_floor(cur)
        price = _price(a.get("price"), floor, cap)
        return ({"type": "offer_deal", "deal": "ceasefire", "price": price,
                 "target": relations.internal_from_ui(CEASEFIRE_TARGET_UI), "title": "停火协议"}, None)

    if deal == "license":
        want = str(a.get("license") or a.get("licence") or "").strip().strip("[]")
        lics = licences(req)
        lic = next((x for x in lics if x["type"] == want), None) or \
            next((x for x in lics if want and (want == x.get("name") or want in str(x.get("name") or ""))), None)
        if not lic:
            return None, f"没有许可证 {want}"
        if _yes(lic.get("has")):
            return None, f"玩家已经有 {lic.get('name')}"
        if not _yes(lic.get("canhold")):
            return None, f"玩家还不够格买 {lic.get('name')}（关系或前置许可证不够）"
        price = int(_num(lic.get("price"), 0) or 0)
        if price <= 0:
            return None, f"{lic.get('name')} 没有标价"
        return ({"type": "offer_deal", "deal": "license", "price": price, "license": lic["type"],
                 "license_name": lic.get("name") or lic["type"], "title": f"购买「{lic.get('name') or lic['type']}」"},
                None)

    # hire
    if is_station or w.get("purpose") != "fight":
        return None, "只有战斗飞船能受雇护航"
    if cur <= -10:
        return None, "敌对势力的船不会受雇"
    if any(e.get("kind") == "deal_hire" and now - e.get("t", 0) < window for e in npc_ledger):
        return None, "这艘船一小时内已经受雇过"
    try:
        minutes = int(float(a.get("minutes") or 15))
    except (TypeError, ValueError):
        minutes = 15
    minutes = max(HIRE_MIN, min(minutes, HIRE_MAX))
    floor = hire_floor(w.get("size"), minutes)
    price = _price(a.get("price"), floor, cap)
    return ({"type": "offer_deal", "deal": "hire", "price": price, "seconds": minutes * 60,
             "title": f"雇佣护航 {minutes} 分钟"}, None)


def ledger_entry(deal: dict, now: float):
    """玩家付款后要记的账：返回 ("npc" | "faction", 账目) 或 None。"""
    kind = (deal or {}).get("deal")
    if kind == "relation":
        return "faction", {"t": now, "kind": "deal_relation", "value": 1}
    if kind == "hire":
        return "npc", {"t": now, "kind": "deal_hire", "value": 1}
    return None
