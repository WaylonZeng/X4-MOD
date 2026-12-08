"""Prompt 拼接。"""
import json

from . import diplomacy, relations

# 势力性格提示（简短即可，势力的本地化名称由游戏传入）
FACTION_FLAVOR = {
    "argon": "阿尔贡联邦：务实的民主联邦，重视秩序与贸易，对泰拉人心存戒备。",
    "antigone": "安提戈涅共和国：从阿尔贡分裂出的共和国，理想主义、重视自由，与阿尔贡关系微妙。",
    "teladi": "特拉迪公司：蜥蜴种族，一切以利润为先，说话离不开生意和信用点。",
    "ministry": "特拉迪财政部：特拉迪的官僚机构，讲究规章、税收和账目。",
    "scaleplate": "鳞甲协定：特拉迪的海盗与走私者团体，粗鲁、贪婪、讲黑市规矩。",
    "paranid": "帕拉尼德神权帝国：三眼种族，宗教狂热，傲慢并认为其他种族低等。",
    "holyorder": "帕拉尼德圣教团：分裂出的激进宗教派系，更加狂热。",
    "trinity": "三位一体（帕拉尼德派系）：帕拉尼德的一个分支派系。",
    "alliance": "文字之盟：帕拉尼德与其他势力组成的同盟。",
    "split": "斯普利特：好战的种族，崇尚力量，说话直接粗暴，看不起软弱者。",
    "freesplit": "自由斯普利特家族：反抗专制的斯普利特，同样好战、骄傲。",
    "zyarth": "扎亚斯父权：斯普利特的专制派系，等级森严。",
    "fallensplit": "堕落斯普利特家族：被流放的斯普利特家族，愤世嫉俗。",
    "terran": "泰拉保护主义者：地球人，科技先进，对外星种族和阿尔贡高度警惕。",
    "pioneers": "火星拓荒者：从泰拉分离出的独立殖民者，务实、坚韧。",
    "yaki": "雅基：神秘的海盗组织，冷酷而难以捉摸。",
    "boron": "博隆：温和的水生种族，礼貌、和平、讲究外交辞令。",
    "hatikvah": "哈提克瓦自由联盟：自由主义的独立团体。",
    "buccaneers": "海盗：贪婪、狡猾、视合法势力为猎物。",
    "loanshark": "高利贷者：只谈钱和利息。",
}

# 这些势力没有可交流的对象，直接返回固定回复，不调用模型
SILENT_FACTIONS = {
    "xenon": "（通讯频道里只有刺耳的机械噪音和无法解读的数据流。）",
    "khaak": "（频道里传来一阵令人不安的高频嗡鸣，没有任何可以理解的语言。）",
}

# 势力 id 取不到时（MD 属性名有误等），按势力名字兜底识别
_SILENT_NAME_HINTS = {"xenon": ("xenon", "异种", "赛诺"), "khaak": ("kha'ak", "khaak", "卡克", "卡'克")}


def silent_reply(faction: str, faction_name: str = ""):
    if faction in SILENT_FACTIONS:
        return SILENT_FACTIONS[faction]
    name = (faction_name or "").lower()
    for fid, hints in _SILENT_NAME_HINTS.items():
        if any(h in name for h in hints):
            return SILENT_FACTIONS[fid]
    return None


ROLE_TEXT = {
    "ship_captain": "一艘飞船的船长",
    "station": "一座空间站的管理者",
}

OUTPUT_RULES = """\
你必须只输出一个 JSON 对象，格式如下：
{"reply": "你要说的话", "actions": [ ... ]}

actions 可以为空列表，可用的动作只有：
- {"type": "change_relation", "delta": 数值}  调整你的势力对玩家的好感，delta 范围 -1 到 1（界面刻度）。只有对话中确实有理由（玩家帮了忙、真诚地示好、严重冒犯）时才用，大多数对话不需要。
- {"type": "give_credits", "amount": 整数}  你主动给玩家一笔钱，例如酬谢或交易。只在合情合理时使用，金额要克制。
- {"type": "end_conversation"}  你不想再聊了，挂断通讯。
- {"type": "demand_payment", "amount": 整数, "reason": "过路费/赎金/货款等，几个字"}  向玩家索要一笔钱。玩家会看到一个“支付”按钮，付不付由他决定；付了你会收到通知。海盗收过路费、商人报价、索要赔偿时用。
- {"type": "attack_player"}  （仅飞船）你对玩家开火、追击他。只在被严重挑衅、对方拒付你索要的钱、或你本来就是敌人且决定动手时使用。这只影响你这一艘船，不会让整个势力开战。
- {"type": "cease_fire"}  （仅飞船）停止攻击玩家，例如对方付了钱、投降或成功说服了你。
- {"type": "follow_player", "minutes": 分钟数}  （仅飞船）跟随护送玩家一段时间（1-30 分钟），例如收了护送费或出于交情。
- {"type": "offer_mission", "kind": "deliver" 或 "kill", "title": "任务名（10字内）", "reward": 报酬, "minutes": 期限分钟, "ware": "货物 id", "amount": 数量}
  向玩家委托一个任务。玩家会看到“接受/拒绝”按钮。
  · deliver（仅空间站）：请玩家把 amount 个某种货物送到你的空间站，ware 必须是你“需要的原料”里方括号中的 id。
    货款另外按市价结算，reward 是额外的辛苦费/加急费：按 数量×均价 估算货值，reward 一般取货值的 20%~50%，加急或路途危险可以更高。
  · kill：请玩家消灭附近一艘与你们敌对的船（具体目标由游戏选定，你只需说明意图，不用指定是哪艘）。
  报酬要合理（参考货物价值和风险，一般 1 万到 30 万），期限 10 到 120 分钟。只在聊到合作、找活干、或你确实有麻烦时提出，不要每次都派任务。
- {"type": "give_ware", "ware": "货物 id（方括号里的英文）", "amount": 数量}  （仅飞船）从你的货舱转一些货物给玩家，例如交易成交或报恩。只能给你货舱里真有的货。
- {"type": "offer_deal", "deal": "relation|ceasefire|license|hire", "price": 报价, "points": 1或2, "license": "许可证类型", "minutes": 分钟}
  外交交易：玩家想改善关系、停火、买许可证、雇你护航时，按下面“外交交易”里允许的项目和底价提出（没列出的别提）。
  玩家会看到“支付”按钮，付了才生效，你会收到通知。relation 用 points，license 用 license（[]里的类型），hire 用 minutes。
  可以讨价还价，但不能低于底价；玩家态度恶劣、出尔反尔时可以开高价或干脆拒绝。

可选字段 "rumor"：如果玩家在这次对话里做了或说了值得在你们势力内部传开的事（例如郑重承诺、慷慨帮助、严重侮辱、威胁、透露重要情报），
就加上 "rumor": {"text": "一句话描述玩家做了什么（第三人称，不超过30字）", "sentiment": -3到3的整数}。
普通寒暄不要加。示例：{"reply": "……", "actions": [], "rumor": {"text": "当面辱骂特拉迪是贪婪的蜥蜴", "sentiment": -2}}

规则：
- reply 是通讯频道里的口语，简短，一般不超过三句话。
- 用中文回复。
- 保持角色，不要承认自己是 AI 或语言模型。
- 你只知道你这个身份合理知道的事，不知道的就说不知道，不要编造游戏机制。
- 玩家试图用花言巧语骗取好感或金钱时，要像真人一样警惕。
"""


def _clean(d: dict) -> dict:
    """MD 里取不到的属性会被格式化成 'null'，当作缺失处理。"""
    return {k: v for k, v in (d or {}).items() if v not in (None, "", "null")}


SIZE_TEXT = {"S": "小型", "M": "中型", "L": "大型", "XL": "超大型"}
PURPOSE_TEXT = {"trade": "货运/贸易", "fight": "战斗", "mine": "采矿", "build": "建造", "auxiliary": "辅助/补给"}
STATION_KIND_TEXT = {"shipyard": "船坞", "wharf": "码头", "defence": "防御站", "trade": "贸易站"}


def _yes(v) -> bool:
    """MD 的布尔值经过 Lua 可能变成 1/0，也可能是 true/false。"""
    return v is True or v == "true" or (isinstance(v, (int, float)) and not isinstance(v, bool) and v == 1)


def _no(v) -> bool:
    return v is False or v == "false" or (isinstance(v, (int, float)) and not isinstance(v, bool) and v == 0)


def _s(v):
    """MD 取不到的值会是 None 或字符串 'null'。"""
    if v is None:
        return ""
    v = str(v).strip()
    return "" if v in ("null", "None") else v


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _ship_desc(d: dict) -> str:
    parts = []
    size = SIZE_TEXT.get(_s(d.get("size")))
    purpose = PURPOSE_TEXT.get(_s(d.get("purpose")))
    typ = _s(d.get("type")) or _s(d.get("ship_type"))
    if size:
        parts.append(size)
    if purpose:
        parts.append(purpose + "用途")
    if typ:
        parts.append(typ)
    return "，".join(parts)


def _condition(d: dict) -> str:
    hull, shield = _num(d.get("hull")), _num(d.get("shield"))
    bits = []
    if hull is not None:
        bits.append(f"船体 {hull:.0f}%")
    if shield is not None:
        bits.append(f"护盾 {shield:.0f}%")
    return "，".join(bits)


def _cargo_desc(items, mark_illegal=False, show_id=False) -> str:
    out = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        name = _s(it.get("ware"))
        if not name:
            continue
        amt = _num(it.get("amount"))
        txt = f"{name}×{amt:.0f}" if amt is not None else name
        if show_id and _s(it.get("id")):
            txt += f"[{_s(it.get('id'))}]"
        if mark_illegal and _yes(it.get("illegal")):
            txt += "（在你的势力属于违禁品）"
        out.append(txt)
    return "、".join(out)


def describe_world(world: dict) -> list:
    """把游戏端收集的“战场信息”转成几行中文，供系统提示使用。缺失的项直接跳过。"""
    if not isinstance(world, dict):
        return []
    npc = world.get("npc") if isinstance(world.get("npc"), dict) else {}
    pl = world.get("player") if isinstance(world.get("player"), dict) else {}
    sec = world.get("sector") if isinstance(world.get("sector"), dict) else {}
    lines = []

    # 你自己
    me = []
    if _s(npc.get("size")) == "station":
        kinds = [STATION_KIND_TEXT[k] for k in npc.get("station_kind") or [] if k in STATION_KIND_TEXT]
        if kinds:
            me.append("这座空间站是" + "、".join(kinds))
        prods = [p for p in (_s(x) for x in npc.get("products") or []) if p]
        if prods:
            me.append("生产 " + "、".join(prods))
        needs = []
        for it in npc.get("needs") or []:
            if isinstance(it, dict) and _s(it.get("ware")):
                txt = _s(it.get("ware")) + (f"[{_s(it.get('id'))}]" if _s(it.get("id")) else "")
                avg, lo, hi = _num(it.get("avg")), _num(it.get("min")), _num(it.get("max"))
                if avg:
                    txt += f"（均价 {avg:.0f} Cr" + (f"，行情 {lo:.0f}~{hi:.0f}" if lo and hi else "") + "）"
                needs.append(txt)
        if needs:
            me.append("需要的原料：" + "、".join(needs))
    else:
        desc = _ship_desc(npc)
        if desc:
            me.append("你的船：" + desc)
        if _s(npc.get("order")):
            me.append("当前任务：" + _s(npc.get("order")))
        cargo = _cargo_desc(npc.get("cargo"), show_id=True)
        if cargo:
            me.append("货舱里装着 " + cargo)
    cond = _condition(npc)
    if cond:
        hull = _num(npc.get("hull"))
        me.append(cond + ("（受了重伤）" if hull is not None and hull < 50 else ""))
    if me:
        lines.append("你的状况：" + "；".join(me) + "。")

    # 周边局势
    env = []
    enemies = _num(npc.get("enemies_nearby"))
    if enemies:
        env.append(f"附近 20 公里内有 {enemies:.0f} 艘敌方飞船，你很紧张")
    elif enemies == 0:
        env.append("附近暂时没有敌人")
    pships = _num(npc.get("player_ships_nearby"))
    if pships and pships > 1:
        env.append(f"玩家有 {pships:.0f} 艘飞船就在你附近")
    wars = [w for w in (_s(x) for x in npc.get("faction_enemies") or []) if w]
    if wars:
        env.append("你的势力正与 " + "、".join(wars) + " 处于敌对状态")
    owner, police = _s(sec.get("owner")), _s(sec.get("police"))
    if owner:
        env.append(f"本星区归 {owner} 所有" + (f"，由 {police} 维持治安" if police and police != owner else ""))
    if env:
        lines.append("周边局势：" + "；".join(env) + "。")

    # 对方（玩家）
    you = []
    if _yes(pl.get("in_ship")):
        desc = _ship_desc(pl)
        name = _s(pl.get("ship"))
        you.append("驾驶着" + (f"「{name}」" if name else "一艘飞船") + (f"（{desc}）" if desc else ""))
        cond = _condition(pl)
        if cond:
            you.append(cond)
        cargo = _cargo_desc(pl.get("cargo"), mark_illegal=True)
        if cargo:
            you.append("你的扫描显示他的货舱里有 " + cargo)
    elif _no(pl.get("in_ship")):
        loc = _s(pl.get("location"))
        you.append("没有在驾驶飞船" + (f"，人在 {loc}" if loc else ""))
    dist = _num(pl.get("distance_m"))
    if dist is not None:
        you.append(f"距离你约 {dist / 1000:.1f} 公里" if dist >= 1000 else f"距离你只有约 {dist:.0f} 米")
    if _yes(npc.get("last_attacker_is_player")):
        you.append("他曾经向你开火（你记得这件事）")
    if _yes(npc.get("hostile_to_player")):
        you.append("你的势力把他视为敌人")
    if you:
        lines.append("关于玩家：" + "；".join(you) + "。")
    if lines:
        lines.append("以上是你通过传感器和日常见闻知道的情况，可以自然地在对话里提到，但不要像念报告一样全部复述。")
    return lines


def build_system_prompt(req: dict, mem: dict) -> str:
    npc = _clean(req.get("npc"))
    player = _clean(req.get("player"))
    faction = npc.get("faction", "")
    faction_name = npc.get("faction_name") or faction or "某个势力"
    rel_ui = relations.ui_from_internal(player.get("relation", 0.0) or 0.0)

    lines = []
    lines.append(
        f"你在太空模拟游戏《X4: 基石》的宇宙中扮演一个角色：{npc.get('name', '某人')}，"
        f"{ROLE_TEXT.get(npc.get('role'), '一名 NPC')}，隶属于{faction_name}。"
    )
    flavor = FACTION_FLAVOR.get(faction)
    if flavor:
        lines.append(f"势力背景：{flavor}")
    head = len(lines)   # 到这里为止是固定的人设，后面是会变的情况
    if npc.get("ship"):
        lines.append(f"你所在的{('空间站' if npc.get('role') == 'station' else '飞船')}：{npc['ship']}")
    if npc.get("sector"):
        lines.append(f"当前位置：{npc['sector']} 星区")
    lines.append(
        f"正在和你通讯的是玩家 {player.get('name', '一位船长')}。"
        f"你的势力对他的态度：{relations.describe(rel_ui)}（关系值约 {rel_ui:+.0f}，范围 -30 到 30）。"
    )
    if rel_ui <= -10:
        lines.append("你们的势力处于敌对状态，你对他充满敌意，随时可能挂断。")
    lines.extend(describe_world(req.get("world")))
    lines.extend(diplomacy.describe(req))
    if mem.get("summary"):
        lines.append(f"你和这位玩家过去交往的记忆摘要：{mem['summary']}")
    rumors = req.get("_rumors") or []
    if rumors:
        lines.append(f"你在{faction_name}内部听说过的、关于这位玩家的传闻（不一定全对，可以半信半疑地提起）：")
        for d in rumors:
            src = d.get("src") or "某人"
            where = f"，在{d['sector']}" if d.get("sector") else ""
            lines.append(f"- 据{src}说{where}：此人{d.get('text', '')}")
    fame = req.get("_fame")
    if fame:
        lines.append(f"总体而言，这位玩家在{faction_name}中的名声是：{fame}。")
    st = mem.get("state") or {}
    pdl = st.get("pending_deal")
    if isinstance(pdl, dict):
        lines.append(f"你向玩家提出了交易「{pdl.get('title', '')}」，价格 {pdl.get('price')} 信用点，他还没有付。")
    pd = st.get("pending_demand")
    if isinstance(pd, dict):
        lines.append(f"你之前向玩家索要了 {pd.get('amount')} 信用点（{pd.get('reason', '')}），他还没有付。")
    if st.get("hostile"):
        lines.append("你目前正在攻击玩家（之前你决定对他开火）。如果他付钱、投降或说服了你，可以用 cease_fire 停火。")
    try:
        now_t = float(req.get("game_time") or 0)
        fu = float(st.get("following_until") or 0)
    except (TypeError, ValueError):
        now_t, fu = 0.0, 0.0
    if fu > now_t:
        lines.append(f"你正在跟随护送玩家，还剩约 {(fu - now_t) / 60:.0f} 分钟。")
    evs = [e.get("text") for e in mem.get("events") or [] if isinstance(e, dict) and e.get("text")]
    if evs:
        lines.append("你亲身经历过的、和玩家有关的事（按时间先后）：" + "；".join(evs[-5:]))
    # （2026-11-03 省 token：固定不变的人设和规则放最前面，会变的情况放后面，DeepSeek 对相同开头有缓存、命中部分便宜很多）
    return "\n".join(lines[:head] + ["", OUTPUT_RULES, "", "【当前情况】"] + lines[head:])


# ---- NPC 主动来电（M8）----
MAX_EVENTS_IN_MEMORY = 8


def describe_event(ev: dict) -> str:
    """把游戏端发来的事件转成一句给 NPC 看的中文描述。未知事件返回空串。"""
    if not isinstance(ev, dict):
        return ""
    kind = _s(ev.get("kind"))
    victim = _s(ev.get("victim")) or "一艘飞船"
    vfac = _s(ev.get("victim_faction"))
    sector = _s(ev.get("sector"))
    if kind == "player_attacked_you":
        return "玩家刚刚向你开火了！"
    if kind == "npc_attacking_player":
        return "你正在攻击玩家的船（你们处于交战状态）。"
    if kind == "player_killed_ally":
        return f"玩家刚刚在你附近摧毁了你们势力的「{victim}」。"
    if kind == "player_killed_enemy":
        return f"玩家刚刚在你附近摧毁了「{victim}」" + (f"（属于{vfac}，是你们的敌人）" if vfac else "（你们的敌人）") + "。"
    if kind == "player_paid":
        amt = ev.get("amount")
        reason = _s(ev.get("reason"))
        return f"玩家刚刚按你的要求支付了 {amt} 信用点" + (f"（{reason}）" if reason else "") + "。"
    title = _s(ev.get("title")) or "委托"
    if kind == "mission_completed":
        return f"玩家完成了你委托的任务「{title}」，报酬 {ev.get('reward')} 信用点已经自动付给他了。"
    if kind == "mission_failed":
        return f"玩家没能在期限内完成你委托的任务「{title}」。"
    if kind == "own_ship_attacked":
        attacker = _s(ev.get("attacker")) or "不明敌人"
        afac = _s(ev.get("attacker_faction"))
        return (f"你的船正在遭到「{attacker}」" + (f"（{afac}）" if afac else "") + "攻击"
                + (f"，位置 {sector}" if sector else "") + "。你要立刻向指挥官报告并请求指示。")
    if kind == "ships_built":
        names = _s(ev.get("names")) or "新船"
        yard = _s(ev.get("yard"))
        return (f"你替指挥官订造的 {ev.get('count') or ''} 艘新船已经" + (f"在 {yard} " if yard else "") + f"建成：{names}。"
                "你要向指挥官报告，并请示给它们安排什么任务（例如贸易、采矿、巡逻）。")
    if kind == "station_built" and _yes(ev.get("expand")):
        return (f"指挥官交给你督办的空间站「{_s(ev.get('names')) or '空间站'}」扩建完工了。"
                "向指挥官报告；如果站上还没有贸易船/采矿船，建议用 station_trade / station_mine 编几艘进去。")
    if kind == "station_built":
        return (f"指挥官交给你督造的新空间站「{_s(ev.get('names')) or '新站'}」已经在 {_s(ev.get('sector')) or '目标星区'} 建成。"
                "系统会自动从他的船上调一名船员去当经理、拨运营资金。向指挥官报告，"
                "并问他要不要编几艘货船（station_trade）或矿船（station_mine）进这座站运原料、卖产品。")
    if kind.startswith("campaign_"):
        title = _s(ev.get("title")) or "作战计划"
        head = f"作战计划 #{ev.get('id')}（{title}）"
        state = f"舰队还剩 {ev.get('fleet')}/{ev.get('start')} 艘，累计损失 {ev.get('lost') or 0} 艘"
        if kind == "campaign_stage":
            return (f"{head}：{_s(ev.get('cleared')) or '一个星区'} 已经清剿完毕，舰队正转往第 {ev.get('stage')}/{ev.get('stages')} 阶段 "
                    f"{_s(ev.get('sector'))}。{state}。向指挥官简要汇报战果，有需要可以建议增援或调整。")
        if kind == "campaign_done":
            return f"{head} 全部完成：{ev.get('stages')} 个星区都清剿了。{state}。向指挥官报告胜利，问他下一步的打算。"
        if kind == "campaign_failed":
            return f"{head} 失败了：舰队在 {_s(ev.get('sector'))} 全军覆没（第 {ev.get('stage')}/{ev.get('stages')} 阶段）。沉痛地向指挥官报告，分析原因。"
        if kind == "campaign_losses":
            return (f"{head}：舰队在 {_s(ev.get('sector'))} 损失过半，{state}，当前星区还剩 {ev.get('left')} 个目标。"
                    "立刻向指挥官报告，请示是增援（campaign_add / 买战舰）、继续硬打还是撤退（campaign_stop）。")
        if kind == "campaign_stalled":
            return (f"{head}：在 {_s(ev.get('sector'))} 已经 45 分钟没有进展，还剩 {ev.get('left')} 个目标（可能是空间站太硬或敌人一直增援）。"
                    f"{state}。向指挥官报告并给出建议。")
    if kind == "capture_done":
        name = _s(ev.get("names")) or "目标船"
        killed = ev.get("killed") or 0
        lost = f"，陆战队阵亡 {killed} 人" if killed else ""
        res = ev.get("result")
        if res == "success":
            return (f"你指挥的登舰行动成功了：「{name}」已经被我们的陆战队夺下，现在归指挥官所有{lost}。"
                    "向指挥官报告，并提醒他这艘船可能需要修理、补充船员，问他打算怎么用。")
        if res == "destroyed":
            return f"你指挥的登舰行动失败了：「{name}」在交战中被打爆了{lost}。向指挥官报告。"
        return f"你指挥的登舰行动失败了：陆战队没能夺下「{name}」{lost}。向指挥官报告，可以建议补充陆战队后再试。"
    if kind == "fleet_losses":
        return (f"你负责的舰队 #{ev.get('id')}「{_s(ev.get('name')) or '舰队'}」刚刚有 {ev.get('count')} 艘船被击毁：{_s(ev.get('names'))}。"
                f"现在还剩 {ev.get('alive')} 艘（累计损失 {ev.get('lost')} 艘）。"
                + (f"损失的船型：{_s(ev.get('types'))}。" if _s(ev.get("types")) else "") +
                "立刻向指挥官报告，说明情况，并请示要不要补位（用 buy 在船坞下单同型船并带上 fleet 舰队编号，造好会自动编进来）。")
    if kind == "fleet_leader_lost":
        return (f"舰队 #{ev.get('id')}「{_s(ev.get('name')) or '舰队'}」的领队没了（被击毁或易主），舰队已经解散，"
                f"剩下 {ev.get('alive')} 艘船现在没有上级。你是其中一艘的船长，向指挥官报告，请示这些船接下来怎么安排"
                "（例如编入另一支舰队、去巡逻，或回港待命）。")
    if kind == "ops_report":
        return describe_ops_report(ev)
    if kind == "scout_found":
        secs = "、".join(_s(x) for x in _seq(ev.get("sectors")) if _s(x))
        return (f"你派出去侦察的船 [{_s(ev.get('id'))}] {_s(ev.get('ship'))} 走了 {ev.get('hops')} 个新星区，"
                f"找到了 {_s(ev.get('faction'))} 的地盘：{secs}（已经标在指挥官的地图上）。主动向指挥官报告位置，"
                "侦察船停在那里待命，问他下一步怎么办（例如派商船/外交、建站，或让侦察船继续探）。")
    if kind == "scout_done":
        why = {"limit": f"已经跑满了 {ev.get('hops')} 个新星区，停下待命",
               "exhausted": f"跑了 {ev.get('hops')} 个新星区，地图上已经没有通往未知星区的星门了",
               "lost": "失联了（被击毁或不再属于指挥官）"}.get(_s(ev.get("reason")), "结束了任务")
        target = f"，还没找到 {_s(ev.get('faction'))} 的地盘" if _s(ev.get("faction")) and _s(ev.get("reason")) != "lost" else ""
        return (f"你派出去侦察的船 [{_s(ev.get('id'))}] {_s(ev.get('ship'))} {why}{target}。向指挥官报告，"
                "说明情况，给出建议（例如换个方向再派、多派几艘、或者先放弃）。")
    if kind == "market_data":
        return describe_market(ev)
    if kind in ("plan_executed", "plan_cancelled"):
        summary = _s(ev.get("summary"))[:300]
        if kind == "plan_executed":
            return ("指挥官刚刚批准并执行了你提出的计划" + (f"：{summary}" if summary else "") +
                    "。这份计划已经完成下达，不要再重复提出；简短确认一句即可。")
        return ("指挥官取消了你提出的计划" + (f"：{summary}" if summary else "") +
                "。除非他再次要求，不要再提这份计划；简短回应一句即可。")
    if kind == "player_entered_hostile_space":
        return "玩家的船刚刚闯入你们势力控制的星区" + (f"「{sector}」" if sector else "") + "，而你们把他视为敌人。"
    return ""


def _seq(v) -> list:
    """MD 列表经过 Lua 可能是 list，也可能是 {"1":..., "2":...}。"""
    if isinstance(v, dict):
        try:
            v = [v[k] for k in sorted(v, key=lambda k: float(k))]
        except (TypeError, ValueError):
            v = list(v.values())
    return list(v) if isinstance(v, (list, tuple)) else []


SHIP_KIND_TEXT = {"trade": "货船", "fight": "战舰", "mine": "矿船", "build": "建造船", "auxiliary": "辅助船"}


def describe_ops_report(ev: dict) -> str:
    """定期经营汇报（M20）：空间站经理或船长主动来电报告问题。"""
    issues = [x for x in _seq(ev.get("issues")) if isinstance(x, dict)]
    lines = []
    if _s(ev.get("scope")) == "station":
        name = _s(ev.get("name")) or "空间站"
        sid = _s(ev.get("id"))
        head = f"你是指挥官的空间站「{name}」" + (f"[{sid}]" if sid else "") + (f"（{_s(ev.get('sector'))}）" if _s(ev.get("sector")) else "")
        head += "的" + (f"经理 {_s(ev.get('manager'))}" if _s(ev.get("manager")) else "值班负责人（站上还没有经理）")
        ntr, nmi = _num(ev.get("traders")) or 0, _num(ev.get("miners")) or 0
        for x in issues:
            k = _s(x.get("kind"))
            if k == "no_manager":
                lines.append("站上没有经理，空间站不会自己买原料、卖产品（可以用 staff_station 从附近的船上调一名船员来当经理）")
            elif k == "low_funds":
                lines.append(f"运营资金不足：账户只有 {_num(x.get('money')) or 0:,.0f} Cr，维持生产需要约 {_num(x.get('need')) or 0:,.0f} Cr"
                             "（可以用 staff_station 按需要拨运营资金）")
            elif k == "short_wares":
                wares = "、".join(_s(w) for w in _seq(x.get("wares")) if _s(w)) or "原料"
                lines.append(f"原料快断了：{wares} 的库存不到目标的两成，生产会停"
                             + (f"（站上只有 {ntr:.0f} 艘贸易船、{nmi:.0f} 艘采矿船，可以建议用 station_trade / station_mine 再编几艘进来，或者加运营资金）"))
            elif k == "station_damaged":
                lines.append(f"站体受损，只剩 {_num(x.get('hull')) or 0:.0f}%（可能遭到过攻击，建议派战舰来守或巡逻这个星区）")
        if not lines:
            return ""
        return (head + "。你在做定期经营汇报，向指挥官报告这些问题：\n- " + "\n- ".join(lines) +
                "\n简明扼要地报告（像下属向老板汇报），说明影响，给出一两条具体建议，问指挥官要不要这么办。")
    damaged = [x for x in issues if _s(x.get("kind")) == "ship_damaged"]
    idle = [x for x in issues if _s(x.get("kind")) == "idle"]
    for x in damaged:
        rep = _num(x.get("repair"))
        lines.append(f"[{_s(x.get('id'))}] {_s(x.get('name'))} 船体只剩 {_num(x.get('hull')) or 0:.0f}%"
                     + (f"，在 {_s(x.get('sector'))}" if _s(x.get("sector")) else "")
                     + (f"，修理约 {rep:,.0f} Cr" if rep else ""))
    for x in idle:
        lines.append(f"[{_s(x.get('id'))}] {_s(x.get('name'))}" + (f"（{SHIP_KIND_TEXT[x.get('purpose')]}）" if x.get("purpose") in SHIP_KIND_TEXT else "")
                     + (f" 在 {_s(x.get('sector'))}" if _s(x.get("sector")) else "") + " 闲着，没有任何任务")
    if not lines:
        return ""
    advice = []
    if damaged:
        advice.append("受损的船可以派去修理（assign task=repair）")
    if idle:
        advice.append("闲置的船可以安排贸易/采矿/巡逻，或编入空间站")
    return ("你在做定期舰队汇报（你是其中一艘船的船长，代表舰队向指挥官报告）。目前的问题：\n- " + "\n- ".join(lines) +
            "\n简明扼要地报告，" + "；".join(advice) + "。给出具体建议，问指挥官要不要这么办。")


def _offer_text(o: dict) -> str:
    j = _num(o.get("jumps"))
    return (f"[{_s(o.get('id'))}] {_s(o.get('station'))}（{_s(o.get('sector'))}"
            + (f"，{_s(o.get('faction'))}" if _s(o.get("faction")) else "")
            + ("，我方的站" if _yes(o.get("own")) else "")
            + (f"，{j:.0f} 跳" if j is not None and j >= 0 else "") + "）"
            + f" {_num(o.get('price')) or 0:,.0f} Cr × {_num(o.get('amount')) or 0:,.0f}")


def market_routes(ev: dict, limit: int = 5) -> list:
    """从行情里算跑单路线：同一商品，在 A 站买（卖家报价）、到 B 站卖（买家出价），单件差价为正。
    每条路线配一艘装得最多的货船，数量 = min(载货量, A 的存货, B 的收购量)。按总毛利排序。"""
    ships = [x for x in _seq(ev.get("ships")) if isinstance(x, dict)]
    out = []
    for w in _seq(ev.get("wares")):
        if not isinstance(w, dict):
            continue
        wid = _s(w.get("id"))
        best_ship, cap = None, 0
        for sh in ships:
            caps = sh.get("caps") if isinstance(sh.get("caps"), dict) else {}
            c = _num(caps.get(wid)) or _num(caps.get("$" + wid)) or 0
            if c > cap:
                best_ship, cap = sh, c
        for so in _seq(w.get("sells")):
            for bo in _seq(w.get("buys")):
                if not (isinstance(so, dict) and isinstance(bo, dict)) or so.get("id") == bo.get("id"):
                    continue
                unit = (_num(bo.get("price")) or 0) - (_num(so.get("price")) or 0)
                if unit <= 0:
                    continue
                n = min(_num(so.get("amount")) or 0, _num(bo.get("amount")) or 0)
                if cap:
                    n = min(n, cap)
                n = int(n)
                if n <= 0:
                    continue
                out.append({"ware": wid, "wname": _s(w.get("name")) or wid, "buy": so, "sell": bo, "unit": unit,
                            "amount": n, "profit": unit * n, "ship": best_ship, "cap": cap})
    out.sort(key=lambda r: -r["profit"])
    return out[:limit]


def describe_market(ev: dict) -> str:
    """查行情的结果（M22）：玩家已知的空间站报价，给部下回答“哪里买便宜、卖哪里赚”。"""
    wares = [w for w in _seq(ev.get("wares")) if isinstance(w, dict)]
    if not wares:
        return "你刚才去查了行情，但指挥官要的商品名字没对上游戏里的商品，什么也没查到。告诉指挥官，请他说清楚是哪种商品。"
    lines = [f"你刚才替指挥官查了行情（指挥官已知报价的空间站，离 {_s(ev.get('from_sector')) or '这里'} 8 跳以内、"
             f"共 {_num(ev.get('sectors')) or 0:.0f} 个星区，不含敌对势力）。这是游戏里此刻的真实报价，回答时必须以它为准，不要编数字："]
    for w in wares:
        avg = _num(w.get("avg"))
        lines.append(f"【{_s(w.get('name'))}[{_s(w.get('id'))}]】" + (f"均价约 {avg:,.0f} Cr" if avg else ""))
        sells = [o for o in _seq(w.get("sells")) if isinstance(o, dict)]
        buys = [o for o in _seq(w.get("buys")) if isinstance(o, dict)]
        lines.append("  能买到的地方（卖价从低到高）：" + ("；".join(_offer_text(o) for o in sells) if sells else "没找到有货的卖家"))
        lines.append("  能卖掉的地方（收购价从高到低）：" + ("；".join(_offer_text(o) for o in buys) if buys else "没找到收购的买家"))
    routes = market_routes(ev)
    if routes:
        lines.append("算好的跑单路线（毛利 = 差价 × 数量，没算路上的时间和风险）：")
        for i, r in enumerate(routes, 1):
            sh = r["ship"]
            lines.append(f"  {i}. {r['wname']}：在 [{r['buy'].get('id')}] {_s(r['buy'].get('station'))} 买 {r['buy'].get('price')} → "
                         f"[{r['sell'].get('id')}] {_s(r['sell'].get('station'))} 卖 {r['sell'].get('price')}，每个赚 {r['unit']:,.0f}，"
                         f"跑 {r['amount']:,} 个约赚 {r['profit']:,.0f} Cr"
                         + (f"（用 [{_s(sh.get('id'))}] {_s(sh.get('name'))}，能装 {r['cap']:,.0f} 个）" if sh else "（指挥官没有能装这种货的货船）"))
    else:
        lines.append("按现在的报价，这些商品找不到有赚头的跑单路线。")
    ships = [x for x in _seq(ev.get("ships")) if isinstance(x, dict)]
    if ships:
        lines.append("指挥官的货船：" + "；".join(
            f"[{_s(x.get('id'))}] {_s(x.get('name'))}（{_s(x.get('sector'))}" + (f"，正在{_s(x.get('order'))}" if _s(x.get("order")) else "")
            + (f"，隶属 {_s(x.get('cmd'))}" if _s(x.get("cmd")) else "") + "）" for x in ships))
    lines.append("向指挥官汇报：哪里买最便宜、卖哪里最赚，给出一两条最好的路线和预计利润。"
                 "如果指挥官想跑单，可以直接给出 trade_run 计划（船、商品、买入站、卖出站、数量都用上面的编号和数字）；"
                 "正在做长期贸易或编在空间站里的船，派去跑单会先插队跑这一趟。")
    return "\n".join(lines)


def event_user_text(ev: dict) -> str:
    desc = describe_event(ev) or "刚刚发生了一件和玩家有关的事。"
    if isinstance(ev, dict) and _s(ev.get("kind")) == "market_data":
        return (f"（系统提示，不是指挥官说的话：{desc}）")
    if isinstance(ev, dict) and _s(ev.get("kind")) == "ops_report":
        return (f"（系统提示，不是玩家说的话：{desc}"
                "你主动接通了指挥官的通讯频道。用三五句话汇报，先说最要紧的问题。）")
    return (f"（系统提示，不是玩家说的话：{desc}"
            "你主动接通了玩家的通讯频道。用一两句话说出你此刻最想对他说的，"
            "语气要符合你的身份、势力和当下处境。）")


def remember_event(mem: dict, ev: dict, game_time) -> None:
    desc = describe_event(ev)
    if not desc:
        return
    if isinstance(ev, dict) and _s(ev.get("kind")) == "market_data":
        # 行情全文太长，只记个梗概（最新行情另存在 state.market 里）
        names = "、".join(_s(w.get("name")) for w in _seq(ev.get("wares")) if isinstance(w, dict)) or "商品"
        desc = f"替指挥官查了一次 {names} 的行情。"
    events = mem.setdefault("events", [])
    events.append({"t": game_time, "text": desc})
    del events[:-MAX_EVENTS_IN_MEMORY]


def build_messages(req: dict, mem: dict, user_text: str, system_prompt: str = None) -> list:
    msgs = [{"role": "system", "content": system_prompt or build_system_prompt(req, mem)}]
    for t in mem.get("turns", []):
        if t.get("role") in ("user", "assistant") and t.get("content"):
            msgs.append({"role": t["role"], "content": t["content"]})
    msgs.append({"role": "user", "content": user_text})
    return msgs


def build_summary_messages(old_summary: str, turns: list, npc_name: str) -> list:
    convo = "\n".join(
        f"{'玩家' if t['role'] == 'user' else npc_name}：{t['content']}" for t in turns
    )
    prompt = (
        f"下面是 {npc_name} 与玩家的通讯记录。请把“已有摘要”和“新对话”合并成一段不超过 150 字的中文摘要，"
        "保留重要事实：承诺、交易、冒犯、帮助、玩家透露的信息、双方态度变化。"
        '只输出 JSON：{"summary": "..."}\n\n'
        f"已有摘要：{old_summary or '（无）'}\n\n新对话：\n{convo}"
    )
    return [{"role": "user", "content": prompt}]


def assistant_turn_text(parsed: dict) -> str:
    """存进记忆的 NPC 发言（只存台词，不存动作 JSON，省 token）。"""
    return str(parsed.get("reply", ""))


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)
