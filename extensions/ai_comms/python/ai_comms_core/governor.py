"""玩家派系总督（M24）：总部经理代管日常经营，全自动。

游戏端（md/ai_comms_gov.xml）每 10 分钟巡视一次，把问题清单作为事件发来：
  governor_tick   定期巡视（空间站、船队的问题 + 最近遇袭记录 + 上次执行结果）
  governor_alert  自己的船/站遭到攻击（立刻处理防御）
  governor_market 总督自己查的行情回来了（原料短缺时用来派货船去远处进货）
这里写提示词、校验动作；计划由游戏端自动执行（不弹面板），花费受“底线”保护（游戏端按报价逐项检查）。

总督的工作记忆单独存（npc_id = "governor"），不混进玩家和总部经理的聊天记录：
  state.policy  指挥官定下的长期指示（在和总部经理的通话里用 gov_policy 增删）
  state.done    最近执行过的动作签名（防止每次巡视重复下同样的命令）
  state.market  最近一次行情
  log           工作记录（时间 + 汇报），提示词里给最近几条
"""
import re

from . import localize, subordinate
from .prompts import _clean, _s, _num, _yes, _no, _seq, describe_market

GOV_EVENTS = ("governor_tick", "governor_alert", "governor_market")
GOV_NPC_ID = "governor"
MAX_LOG = 30
MAX_POLICY = 12
MAX_ITEMS = 8
MAX_BUY_SHIPS = 6                   # 一次巡视最多下单几艘船
DEDUP_SECONDS = 1200                # 同一艘船 / 同一座站的同类动作，20 分钟内不重复
BIG_PROJECT_SECONDS = 3600          # 同一项工程（同一座站扩建 / 同产品同星区建厂）一小时内不重复
PROJECT_GAP_SECONDS = 600           # 两次开工之间至少隔一次巡视（可支配超过 1 亿时一轮可开两项）


def project_slots(req: dict) -> tuple:
    """同时在建的工程上限（比 NPC 激进：NPC 只看缺货，我们按钱多钱少放开）。返回 (上限, 在建数, 可支配)。"""
    player = _clean(req.get("player"))
    g = gov_info(req)
    free = max(0.0, (_num(player.get("credits")) or 0) - (_num(g.get("reserve")) or 0))
    limit = 1 if free < 20_000_000 else (2 if free < 100_000_000 else (3 if free < 500_000_000 else 4))
    nbuild = sum(1 for x in subordinate._stations(req) if _yes(x.get("building")))
    return limit, nbuild, free
GOV_PLAN_TYPES = ("assign", "buy", "build_station", "expand_station", "staff_station", "campaign", "campaign_add",
                  "form_fleet", "trade_run")


GLUT_RATIO = 0.8                    # 产品库存到目标的八成就算“卖不动”
NEW_PLANT_SECONDS = 6 * 3600        # 新厂开工后这么久之内、还没投产之前，不再建同一种产品的厂


def glut_products(req: dict) -> dict:
    """我方哪些产品卖不出去在堆货：{产品 ware id: "站名（库存 95％）"}。
    2026-11-10 用户：同星区的电池厂堆了一千多万的货卖不出去，总督又在同星区建了一座电池厂，毫无意义。
    依据：站的货物明细（产品库存 ≥ 目标 80％）、巡视问题清单里的“产品堆满”、有生产模块因为仓库满停工。"""
    out = {}
    for x in subordinate._stations(req):
        name = _s(x.get("name")) or _s(x.get("id"))
        for w in _seq(x.get("wares")):
            if not isinstance(w, dict) or _s(w.get("kind")) != "product" or not _s(w.get("id")):
                continue
            stock, target = _num(w.get("stock")) or 0, _num(w.get("target")) or 0
            if target > 0 and stock >= target * GLUT_RATIO:
                out.setdefault(_s(w.get("id")), f"{name}（库存已到目标的 {stock * 100 / target:.0f}％）")
        if (_num(x.get("pfull")) or 0) > 0:
            for pid in _seq(x.get("pids")):
                if _s(pid):
                    out.setdefault(_s(pid), f"{name}（仓库满停工）")
    for x in _seq((req.get("event") or {}).get("issues")):
        if isinstance(x, dict) and _s(x.get("kind")) == "products_full":
            for w in _seq(x.get("wares")):
                wid = _s(w.get("id")) if isinstance(w, dict) else ""
                if wid:
                    out.setdefault(wid, f"{_s(x.get('name')) or _s(x.get('id'))}（产品堆满）")
    return out


def produced_products(req: dict) -> set:
    return {_s(p) for x in subordinate._stations(req) for p in _seq(x.get("pids")) if _s(p)}


def is_gov_event(ev) -> bool:
    return isinstance(ev, dict) and _s(ev.get("kind")) in GOV_EVENTS


def gov_info(req: dict) -> dict:
    g = subordinate._own(req).get("gov")
    return _clean(g) if isinstance(g, dict) else {}


def is_governor(req: dict) -> bool:
    """指挥官在和总督本人通话（总部里单独的人物，不是总部经理；游戏端 role=governor）。"""
    return (req.get("npc") or {}).get("role") == "governor"


def _ago(t, now) -> str:
    try:
        m = max(0.0, (float(now) - float(t)) / 60)
    except (TypeError, ValueError):
        return ""
    if m < 1:
        return "刚才"
    if m < 90:
        return f"{m:.0f} 分钟前"
    return f"{m / 60:.1f} 小时前"


def policies(mem: dict) -> list:
    p = (mem.get("state") or {}).get("policy") or []
    return [str(x) for x in p if str(x or "").strip()]


_AVOID_RE = None


def avoid_sectors(req: dict, mem: dict) -> list:
    """从长期指示里认出“不要往 X 派船”这类禁区（2026-11-02：用户说别再往黑暗庇护所派船，总督嘴上答应，
    但正在进行的清剿还一直把船往那儿送）。返回游戏里的正式星区名。"""
    import re
    global _AVOID_RE
    if _AVOID_RE is None:
        _AVOID_RE = re.compile(r"(不要|不准|不许|禁止|别|不能|不再).{0,10}(派|去|进|调|送|开|往)")
    out = []
    pols = [p for p in policies(mem) if _AVOID_RE.search(p)]
    if not pols:
        return out
    for s in subordinate._sectors(req):
        parts = [x.strip() for x in s.replace("|", "｜").split("｜") if x.strip()]
        for p in pols:
            if any(len(x) >= 2 and x.lower() in p.lower() for x in parts):
                out.append(s)
                break
    return out


def log_lines(mem: dict, now, n: int = 8) -> list:
    out = []
    for e in (mem.get("log") or [])[-n:]:
        if isinstance(e, dict) and str(e.get("text") or "").strip():
            out.append(f"  · {_ago(e.get('t'), now)}：{e['text']}")
    return out


def add_log(mem: dict, now, text: str) -> None:
    text = str(text or "").strip()
    if not text:
        return
    log = mem.setdefault("log", [])
    log.append({"t": now, "text": text[:240]})
    del log[:-MAX_LOG]


# ---------------- 事件文本 ----------------

ISSUE_TEXT = {
    "no_manager": "没有经理（不会自己买原料、卖产品）→ staff_station",
    "no_traders": "没有编入任何贸易船（原料进不来、产品卖不出去）",
    "station_damaged": "站体受损",
}


def _wares_text(v) -> str:
    out = []
    for w in _seq(v):
        if isinstance(w, dict):
            c, t = _num(w.get("count")), _num(w.get("target"))
            out.append(f"{_s(w.get('name'))}[{_s(w.get('id'))}]" + (f" {c:,.0f}/{t:,.0f}" if c is not None and t else ""))
        elif _s(w):
            out.append(_s(w))
    return "、".join(out)


def describe_issues(ev: dict) -> list:
    st_lines, ship_dmg, ship_idle = [], [], []
    for x in _seq(ev.get("issues")):
        if not isinstance(x, dict):
            continue
        k = _s(x.get("kind"))
        who = f"[{_s(x.get('id'))}] {_s(x.get('name'))}" + (f"（{_s(x.get('sector'))}）" if _s(x.get("sector")) else "")
        if k == "low_funds":
            st_lines.append(f"{who}：运营资金不足，账户 {_num(x.get('money')) or 0:,.0f} Cr，生产需要约 {_num(x.get('need')) or 0:,.0f} Cr → staff_station 拨款")
        elif k == "short_wares":
            st_lines.append(f"{who}：原料快断了（库存/目标）：{_wares_text(x.get('wares'))}")
        elif k == "products_full":
            st_lines.append(f"{who}：产品堆满了卖不出去（库存/目标）：{_wares_text(x.get('wares'))}")
        elif k == "station_damaged":
            st_lines.append(f"{who}：站体受损，只剩 {_num(x.get('hull')) or 0:.0f}%")
        elif k in ISSUE_TEXT:
            st_lines.append(f"{who}：{ISSUE_TEXT[k]}")
        elif k == "ship_damaged":
            rep = _num(x.get("repair"))
            ship_dmg.append(f"{who} 船体 {_num(x.get('hull')) or 0:.0f}%" + (f"（修理约 {rep:,.0f} Cr）" if rep else ""))
        elif k == "idle":
            kind = (_s(x.get("size")) or "") + subordinate.PURPOSE_CN.get(_s(x.get("purpose")), "船")
            ship_idle.append(f"{who} {kind}")
    lines = []
    if st_lines:
        lines.append("空间站的问题：\n" + "\n".join("  - " + s for s in st_lines))
    if ship_dmg:
        lines.append("船体低于一半的船（repair 去修；已经在去修的不在这里）：" + "；".join(ship_dmg))
    if ship_idle:
        lines.append("闲着没任务的船：" + "；".join(ship_idle))
    return lines


def describe_threats(ev: dict) -> list:
    out = []
    for x in _seq(ev.get("threats")):
        if not isinstance(x, dict):
            continue
        n = _num(x.get("n")) or 1
        out.append(f"  - {_s(x.get('minutes'))} 分钟前起，{_s(x.get('sector'))} 的 [{_s(x.get('vid'))}] {_s(x.get('victim'))}"
                   f" 遭到 {_s(x.get('faction'))} 的 {_s(x.get('attacker'))} 攻击（共 {n:.0f} 次）"
                   + (f"；附近我方战舰 {_num(x.get('guards')):.0f} 艘" if _num(x.get("guards")) is not None else "")
                   + ("" if x.get("hostile") is None or _yes(x.get("hostile"))
                      else "；⚠对方不算敌对势力，patrol 和舰队护卫不会主动还手，要用 campaign（goal=clear，sectors=这个星区）清剿，系统会把攻击者列为首要目标"))
    return ["最近的遇袭记录：\n" + "\n".join(out)] if out else []


def is_idle_tick(ev: dict) -> bool:
    """定期巡视且没有任何问题、遇袭、执行结果（2026-11-03 省 token：这种巡视隔几次才问一次模型）。"""
    if _s(ev.get("kind")) != "governor_tick":
        return False
    return not any(_seq(ev.get(k)) for k in ("issues", "threats", "results"))


IDLE_REPLY = "（巡视完毕，一切正常）"


def auto_off(ev) -> bool:
    """2026-11-06：指挥官在通讯面板关了“总督自动执行”（想自己动手管理）。游戏端事件带 auto=false。
    旧版游戏端没有这个字段 → 照旧自动执行。"""
    return isinstance(ev, dict) and "auto" in ev and _no(ev.get("auto"))


ADVISE_TEXT = ("（系统提示：指挥官现在关掉了你的自动执行权，想自己动手管理。这次照常巡视、看清楚情况，"
               "但你下的任何动作都不会执行：actions 留空，在 reply 里用“建议”的口吻列出你会做的事"
               "（最多 5 条，说清楚哪座站/哪艘船/为什么，例如“建议给能量电池厂编 2 艘货船，矿石一小时内就用光”），"
               "别说“已经办了”。有值得提的建议就 report=true，一切正常就 report=false。）")


def event_text(ev: dict) -> str:
    kind = _s(ev.get("kind"))
    if kind == "governor_market":
        return (ADVISE_TEXT + "\n" if auto_off(ev) else "") + ("（系统提示：你刚才为了解决原料短缺/找生意查了行情，结果如下。"
                "现在决定要不要派货船去买（trade_run，sell_at 填我方缺货的站编号就是运回自己的站），"
                "不需要就 actions 留空。这次不能再 market_query。）\n" + describe_market(ev))
    parts = [ADVISE_TEXT] if auto_off(ev) else []
    if kind == "governor_alert":
        parts.append("（系统提示：紧急！你管辖的资产正在遭到攻击。立刻安排防御（派附近的战舰去那个星区 patrol，"
                     "或把战舰编成舰队守卫遇袭的站：form_fleet leader=站编号 role=escort；没有战舰而敌人持续来犯就 buy 战舰）。"
                     "受损严重的船先撤去 repair。只处理这次遇袭，其他日常事务等定期巡视。）")
    else:
        parts.append("（系统提示：定期巡视时间到了。根据下面的问题清单和资产情况，自己决定今天要处理的事务并直接下令。"
                     "没有需要处理的就 actions 留空、report=false。）")
    parts.extend(describe_issues(ev))
    parts.extend(describe_threats(ev))
    res = [_s(x) for x in _seq(ev.get("results")) if _s(x)]
    if res:
        parts.append("上次下令后游戏里的执行结果：\n" + "\n".join("  " + r for r in res[-12:]))
    if len(parts) == 1 and kind == "governor_tick":
        parts.append("巡视结果：没有发现明显问题。可以考虑扩张发展（见职责第 3 条），否则就不用动。")
    return "\n".join(parts)


# ---------------- 提示词 ----------------

GOV_RULES = """\
你的职责（指挥官很懒，全部交给你，你自己拍板、直接执行，不用请示）：
1. 空间站运营：没经理、运营资金不足 → staff_station；原料短缺 → 把闲着的货船编入这座站（assign task=station_trade），
   缺矿石/硅/冰/氢/氦/甲烷等原矿就编矿船（station_mine）；附近没货源（经理管理能力低只在附近买卖）→ 先 market_query 查货源，
   查完会再通知你，再用 trade_run 派货船去远处买、运回这座站；产品堆满卖不出去 → 多编几艘贸易船。
   空间站清单下的“货物”行是游戏实时数据（库存、每小时产量/消耗、净值），判断缺什么、多什么以它为准：
   原料净值为负或“不到两小时就会用光”优先补；“缺原料停工”/“仓库满停工”的模块说明运力不够；“人手严重不足”就扩建居住模块。
2. 船队日常：船体低于一半 → repair；闲船要安排活干：货船优先补给缺货的站，否则 trade（自动贸易，选我方站附近的星区），
   矿船 station_mine 或 mine（固体矿船只能去有矿石/硅/冰的星区，气体矿船只能去有氢/氦/甲烷的星区，看“附近星区的矿产”；
   新手船长只在指定星区附近采），战舰去有我方空间站的星区 patrol。标着“⚠所在星区没有它能采的矿”的矿船是在空转，要重新派。
3. 扩张发展（指挥官要求：比 NPC 势力更激进，钱放着就是浪费）。参考 NPC 势力的做法，但门槛更低、动作更快：
   - 我方站原料短缺（问题清单里的“原料快断了”）：先补运力（编货船/矿船、trade_run 运回来）；同一种原料反复短缺，
     就自己建这种原料的工厂（build_station，建在缺货站附近），或在缺货站旁边扩建原料生产（expand_station）。
   - 我方站产品卖得好、经常卖空：扩建它（expand_station 加生产模块），同时给它补贸易船。
   - 市场上某种商品收购多、卖家少、差价大（market_query 的结果）：有蓝图就建这种产品的工厂。
   - 有站在施工不等于不能开新工程：同时在建的上限按可支配资金放开（见下面“工程名额”），名额没满、上一轮没开过工就可以继续开。
   - 可支配资金很多时，每次巡视都应该至少安排一项发展（买船、扩建或建厂），就算有零星骚扰也要防御和发展同时进行。
   - 花钱要算账：工程造价不能超过可支配资金，别把钱一次花光。
   - 建厂、扩建之前先看销路：我方已有的站里，这种产品“快堆满了”“产品堆满了卖不出去”“仓库满停工”，就说明产得出、卖不掉，
     不准再建同一种产品的厂，也不准给它加生产模块（系统会拦下）——先解决销路：多编贸易船、market_query 找收购价高的买家再
     trade_run 运过去；要发展就建别的产品（我方缺的原料、市场上紧俏的货）。同一种产品的新厂还没投产之前，也不要再建第二座。
4. 防御安全：我方资产遇袭 → 派战舰去那个星区 patrol，或编舰队守站（form_fleet leader=站编号 role=escort）；
   某处反复遇袭、我方战舰不够就 buy 战舰；敌人盘踞在我方星区可以用 campaign（goal=clear，targets=ships）清剿。

规则：
- 你的动作会立即自动执行，没有人确认，所以要稳妥：只做有把握、有必要的事。
- 不要重复：看“工作记录”和“执行结果”，已经派去修的船、已经下单的船、在建的工程、刚编入站的船不要再下一遍。
- 不准做：夺船、对非敌对势力开战（campaign 只能 goal=clear 打敌人）、解散或改动指挥官的舰队、调动作战计划里的船、
  调动隶属别人（“隶属 [...]”）的船（修理除外）、动指挥官的座舰。
- 指挥官的长期指示优先于上面的职责，必须遵守。
- 每次最多 8 项动作。编号、船坞序号、船的 id、星区名只能用清单里有的。
- 指挥官的长期指示要求某类事“报批/请示/先问我”时，那条动作加上 "ask": true：系统会接通指挥官、把它放在面板上请他点“执行”，
  而不是自动执行（同一件事被他取消后，过一阵再提一次就好，不要每次巡视都问）。其余照常自动执行。
- reply 是写给指挥官的工作日志：一两句话说做了什么、为什么（例如“给能量电池厂调了 2 艘货船、派 ABC-123 去修理”）。
  什么都没做就简单说一句情况，并把 report 设为 false（不打扰指挥官）；做了事或发现大问题时 report=true。
- 汇报必须属实，不许谎报：reply 里说做了的每件事，都必须在这次的 actions 里有对应的动作；没写进 actions 的事不准说“做了”。
  钱的事尤其要老实：staff_station 拨多少运营资金由系统按“可支配资金”实际转，钱不够时只会转一部分甚至一分不转，
  所以 reply 里只说“安排给某站拨运营资金”，不要报具体金额，更不要说“已经转了多少”；实际到账多少看下一轮的“执行结果”。
  可支配资金是 0（余额不到安全底线）时不要安排任何花钱的事（拨款、买船、扩建、建站），直接告诉指挥官账上没钱、哪座站缺多少。

只输出一个 JSON：{"reply": "工作汇报", "report": true/false, "actions": [ ... ]}
可用动作（任何一条都可以加 "ask": true 表示要报批）：
- {"type": "assign", "ships": ["编号", ...], "task": "任务名", "sector": "星区名", "station": "空间站编号", "grade": "low|medium|high"}
  任务名：
%s
- {"type": "staff_station", "station": "空间站编号"}  派经理（从附近的船上调船员，不花钱）+ 按生产需要拨运营资金。
- {"type": "buy", "yard": 船坞序号, "ship": "船的 id", "count": 数量, "grade": "low|medium|high", "fleet": 舰队编号(可省略)}  下单造船（真扣钱）。
- {"type": "build_station", "product": "生产模块 id", "modules": 数量, "sector": "星区名", "design": "template"}  建新工厂（贵，要建造船，没有会自动雇）。
- {"type": "expand_station", "station": "空间站编号", "product": "生产模块 id", "modules": 1-5, "storage": 0-3}  扩建。
- {"type": "form_fleet", "leader": "领队编号或空间站编号", "ships": ["战舰编号", ...], "role": "escort|attack|intercept", "name": "舰队名"}  编舰队/守站。
- {"type": "campaign", "goal": "clear", "sectors": ["星区名"], "targets": "ships", "ships": ["战舰编号", ...]}  清剿星区里的敌人。
- {"type": "campaign_add", "campaign": 计划编号, "ships": ["战舰编号", ...]}  给正在进行的清剿增援（同一星区已有清剿时用这个，不要再开新的）。
- {"type": "market_query", "wares": ["商品 id", ...]}  查行情（最多 4 种），结果稍后发给你。
- {"type": "trade_run", "ship": "货船编号", "ware": "商品 id", "buy_at": "买入站编号", "sell_at": "卖出站编号或我方站编号", "amount": 数量}  跑一趟单（要先有行情）。
"""


def build_prompt(req: dict, mem: dict) -> str:
    npc = _clean(req.get("npc"))
    player = _clean(req.get("player"))
    g = gov_info(req)
    boss = player.get("name") or "指挥官"
    now = req.get("game_time")
    lines = [f"你在太空模拟游戏《X4: 基石》里扮演 {npc.get('name') or '维克托'}，玩家 {boss} 任命的总督，坐镇总部（{npc.get('ship', '')}），"
             f"全权代管他的派系的日常经营：空间站运营、船队日常、扩张发展、防御安全。"]
    money = _num(player.get("credits"))
    reserve = _num(g.get("reserve")) or 0
    if money is not None:
        lines.append(f"资金：指挥官账户 {money:,.0f} Cr，安全底线 {reserve:,.0f} Cr（花费超过“余额 - 底线”的项目会被系统自动拒绝），"
                     f"可支配约 {max(0.0, money - reserve):,.0f} Cr。")
    avoid = avoid_sectors(req, mem)
    if avoid:
        lines.append("禁区（指挥官不许往这些星区派船，系统会拦下，那里的作战计划也会被停掉）：" + "、".join(avoid))
    plimit, nbuild, _free = project_slots(req)
    lines.append(f"工程名额：同时最多在建 {plimit} 项（可支配资金越多名额越多），现在在建 {nbuild} 项"
                 + ("，还可以开新工程。" if nbuild < plimit else "，名额已满，等完工再开。"))
    pol = policies(mem)
    if pol:
        lines.append("指挥官的长期指示（必须遵守）：\n" + "\n".join(f"  {i}. {p}" for i, p in enumerate(pol, 1)))
    secs = subordinate._sectors(req)
    if secs:
        lines.append("你知道的星区（sector 必须照抄其中之一）：" + "、".join(secs))
    lines.extend(subordinate.describe_assets(req))
    glut = glut_products(req)
    if glut:
        lines.append("滞销的产品（卖不出去在堆货，不要再建这些产品的厂、不要给它们扩建生产模块，先解决销路）："
                     + "；".join(f"{pid}：{why}" for pid, why in list(glut.items())[:8]))
    lg = log_lines(mem, now)
    if lg:
        lines.append("你最近的工作记录：\n" + "\n".join(lg))
    tasks = "\n".join(f"  · {k}：{v[0]}" + ("（需要 sector）" if v[1] else "")
                      for k, v in subordinate.TASKS.items() if k not in ("follow", "deploy", "resupply", "resume"))
    # （2026-11-03 省 token：固定不变的人设和规则放最前面，会变的情况放后面，DeepSeek 对相同开头有缓存、命中部分便宜很多）
    return "\n".join(lines[:1] + ["", GOV_RULES % tasks, "", "【当前情况】"] + lines[1:])


# ---------------- 和总部经理通话时的总督部分 ----------------

CHAT_SECTION = """\
你的自动管理{state}（开启时每 {every} 分钟自动巡视一次、自己处理日常事务；安全底线 {reserve:,.0f} Cr）。{auto}
指挥官可以问你最近做了什么、经营状况如何，也可以给你定长期规矩、开关自动管理。
他让你找某个势力、探索未知区域时，用 assign 的 scout 任务派一艘船（最好是快的小船）出去侦察，找到会自动来电。相关动作（和其他动作一起放在 actions 里）：
- {{"type": "gov_policy", "op": "add|remove|clear", "text": "规矩（add 时写清楚）", "index": 编号(remove 用)}}
  记下/删除指挥官的长期指示（例如“不要再建新站”“优先扩建能量电池厂”“每座站至少 3 艘货船”）。指挥官说“以后……”“记住……”时用 add。
- {{"type": "gov_set", "on": true/false, "reserve": 底线金额(可省略), "every": 巡视间隔分钟(5-60，可省略), "auto": true/false(可省略)}}
  开启/关闭自动管理、修改安全底线或巡视间隔（指挥官明确要求时才用）。
  auto=false：保留总督、照常巡视，但只提建议不自己动手（指挥官说“我自己来管”“先别自动执行/别自己动手”时用）；auto=true 恢复自动执行。
  on=false 是让你整个停职，两者别搞混。"""


def chat_section(req: dict, gov_mem: dict) -> str:
    g = gov_info(req)
    now = req.get("game_time")
    on = _yes(g.get("on"))
    every = _num(g.get("every")) or 10
    auto = "" if not on else ("" if not _no(g.get("auto")) else
                              "现在指挥官关了你的自动执行：巡视时你只提建议、不自己动手（指挥官要你办的事照常给出动作，他在面板上点执行才算数）。")
    lines = [CHAT_SECTION.format(state="已开启" if on else "目前关闭（指挥官说开才开）", every=f"{every:.0f}",
                                 reserve=_num(g.get("reserve")) or 0, auto=auto)]
    pol = policies(gov_mem)
    lines.append("指挥官现有的长期指示：" + ("\n" + "\n".join(f"  {i}. {p}" for i, p in enumerate(pol, 1)) if pol else "（还没有）"))
    lg = log_lines(gov_mem, now, 10)
    if lg:
        lines.append("你作为总督最近的工作记录（指挥官问起就照这个说，不要编）：\n" + "\n".join(lg))
    return "\n".join(lines)


import re as _re

_POLICY_ASK = _re.compile(r"以后|今后|往后|记住|规矩|自己决定|自己拍板|自己做主|不用(问|报|请示)|不必|一律|每次|永远|别再|不要再|以下|以上|优先")
_POLICY_SAID = _re.compile(r"记下|记住|规矩|照此|就这么定|明白了.{0,6}以后")
FIX_POLICY_TEXT = ("（系统提示，不是指挥官说的话：你答应记住指挥官定的长期规矩，但 actions 里没有 gov_policy，"
                   "所以规矩并没有被记下来，下次巡视你就忘了。请重新输出完整的 JSON：reply 保持原意，"
                   "actions 里加上 {\"type\": \"gov_policy\", \"op\": \"add\", \"text\": \"用一句话写清这条规矩\"}，"
                   "如果新规矩和已有的冲突，先 remove 旧的再 add 新的。原来要给的其他动作也照样给出。）")


def needs_policy_fix(parsed: dict, user_text: str) -> bool:
    """指挥官在定规矩、总督嘴上也答应了，但没给 gov_policy。"""
    if not isinstance(parsed, dict):
        return False
    acts = parsed.get("actions") if isinstance(parsed.get("actions"), list) else []
    if any(isinstance(a, dict) and a.get("type") == "gov_policy" for a in acts):
        return False
    return bool(_POLICY_ASK.search(user_text or "")) and bool(_POLICY_SAID.search(str(parsed.get("reply") or "")))


def split_chat_actions(raw_actions):
    """把 gov_policy / gov_set 从部下动作里分出来。返回 (其余动作, 总督动作)。"""
    rest, gov = [], []
    for a in raw_actions if isinstance(raw_actions, list) else []:
        if isinstance(a, dict) and a.get("type") in ("gov_policy", "gov_set"):
            gov.append(a)
        else:
            rest.append(a)
    return rest, gov


def apply_policy(gov_mem: dict, a: dict):
    """返回说明文字（给日志/面板），无效时返回 None。"""
    st = gov_mem.setdefault("state", {})
    pol = policies(gov_mem)
    op = str(a.get("op") or "add").strip().lower()
    if op == "clear":
        st["policy"] = []
        return "已清空总督的长期指示"
    if op == "remove":
        try:
            i = int(float(a.get("index")))
        except (TypeError, ValueError):
            i = 0
        if not 1 <= i <= len(pol):
            text = str(a.get("text") or "").strip()
            i = next((k for k, p in enumerate(pol, 1) if text and (text in p or p in text)), 0)
        if not i:
            return None
        gone = pol.pop(i - 1)
        st["policy"] = pol
        return f"已删除指示：{gone}"
    text = str(a.get("text") or "").strip()[:100]
    if not text or text in pol:
        return None
    pol.append(text)
    st["policy"] = pol[-MAX_POLICY:]
    return f"已记下指示：{text}"


def validate_set(a: dict):
    out = {"type": "gov_set"}
    if "on" in a and a.get("on") is not None:
        out["on"] = bool(_yes(a.get("on")) or a.get("on") in ("on", "开", "开启"))
    r = _num(a.get("reserve"))
    if r is not None and r >= 0:
        out["reserve"] = int(min(r, 10_000_000_000))
    e = _num(a.get("every"))
    if e is not None:
        out["every"] = int(max(5, min(e, 60)))
    if "auto" in a and a.get("auto") is not None:
        out["auto"] = bool(_yes(a.get("auto")) or a.get("auto") in ("on", "开", "开启"))
    return out if len(out) > 1 else None


# ---------------- 校验总督自己的动作 ----------------

def _busy_ships(req: dict) -> set:
    """作战计划和舰队里的船：总督不能调（修理除外）。"""
    busy = set()
    for c in subordinate._campaigns(req):
        fl = c.get("fleet") or []
        busy.update(str(x) for x in (fl.values() if isinstance(fl, dict) else fl))
    for f in subordinate._fleets(req):
        busy.update(str(x) for x in f.get("members") or [])
    return busy


def _sig_list(item: dict) -> list:
    k = item.get("kind")
    if k == "assign":
        return [f"ship:{s}" for s in item.get("ships") or []]
    if k == "trade_run":
        return [f"ship:{item.get('ship')}"]
    if k == "staff":
        return [f"staff:{item.get('station')}"]
    if k == "buy":
        return [f"buy:{item.get('yard')}:{item.get('ship')}"]
    if k == "station":
        return [f"project:build:{item.get('product') or subordinate._product_of(str(item.get('module') or ''))}:{item.get('sector')}"]
    if k == "expand":
        return [f"project:expand:{item.get('station')}"]
    if k == "fleet":
        return [f"ship:{s}" for s in item.get("ships") or []]
    if k in ("campaign", "campaign_add"):
        # 单独的签名：刚派去巡逻的船（巡逻不打非敌对的海盗）也能马上编进清剿
        return [f"camp:{s}" for s in item.get("ships") or []]
    return []


def _recent(done: dict, key: str, now: float, window: float) -> bool:
    try:
        return now - float(done.get(key, -1e12)) < window
    except (TypeError, ValueError):
        return False


def validate(raw_actions, req: dict, mem: dict, allow_market: bool = True):
    """返回 (动作列表, 说明列表)。会把执行过的签名记进 mem.state.done。
    动作带 "ask": true 的（指挥官要求报批的事）单独合成一份 {"type":"plan","ask":true}，游戏端打电话请他在面板上确认。"""
    raw = [a for a in (raw_actions if isinstance(raw_actions, list) else []) if isinstance(a, dict)]
    auto = [a for a in raw if not _yes(a.get("ask"))]
    ask = [a for a in raw if _yes(a.get("ask")) and a.get("type") != "market_query"]
    acts, notes = _check(auto, req, mem, allow_market)
    if ask:
        a2, n2 = _check(ask, req, mem, False)
        notes.extend(n2)
        for x in a2:
            if x.get("type") == "plan":
                acts.append(dict(x, ask=True))
    return acts, notes


def _check(raw_actions, req: dict, mem: dict, allow_market: bool = True):
    notes = []
    try:
        now = float(req.get("game_time") or 0)
    except (TypeError, ValueError):
        now = 0.0
    fleet = {f["id"]: f for f in subordinate._fleet(req)}
    busy = _busy_ships(req)
    facs = {f["id"].lower(): f for f in subordinate._factions(req)}
    plimit, nbuild, free = project_slots(req)
    building_ids = {str(x.get("id")) for x in subordinate._stations(req) if _yes(x.get("building"))}
    started = 0
    st = mem.setdefault("state", {})
    done = st.get("done") if isinstance(st.get("done"), dict) else {}
    done = {k: v for k, v in done.items() if _num(v) is not None
            and now - float(v) < (NEW_PLANT_SECONDS if str(k).startswith("newplant:") else BIG_PROJECT_SECONDS * 2)}
    glut = glut_products(req)
    produced = produced_products(req)

    clean = []
    for a in raw_actions if isinstance(raw_actions, list) else []:
        if not isinstance(a, dict):
            continue
        t = a.get("type")
        if t == "market_query":
            if allow_market:
                clean.append(a)
            continue
        if t == "repair":
            # 模型常写成独立的 repair 动作（日志：总督不做 repair）→ 按 assign task=repair 处理
            ships = a.get("ships") or ([a.get("ship")] if a.get("ship") else [])
            a = {"type": "assign", "task": "repair", "ships": ships}
            t = "assign"
        if t not in GOV_PLAN_TYPES:
            notes.append(f"总督不做 {t}")
            continue
        if t == "campaign_add":
            running = {str(c.get("id")) for c in subordinate._campaigns(req)}
            if str(a.get("campaign") or "").strip().lstrip("#") not in running:
                # 2026-11-02：总督记得 #2 还在打（其实已停），增援它被拒，结果谁都没去打海盗 → 改成在遇袭星区开新清剿
                thr = [x for x in _seq((req.get("event") or {}).get("threats")) if isinstance(x, dict) and _s(x.get("sector"))]
                if not thr:
                    notes.append(f"作战计划 #{a.get('campaign')} 已经结束")
                    continue
                thr.sort(key=lambda x: _num(x.get("n")) or 0, reverse=True)
                a = {"type": "campaign", "goal": "clear", "sectors": [_s(thr[0].get("sector"))], "ships": a.get("ships") or []}
                t = "campaign"
        if t == "campaign":
            goal = str(a.get("goal") or "clear").strip().lower()
            fac = str(a.get("faction") or "").strip().lower()
            if goal != "clear" or (fac and fac not in ("all", "enemies", "enemy") and not _yes((facs.get(fac) or {}).get("enemy"))):
                notes.append("总督只清剿敌人，不主动开战")
                continue
            a = dict(a, goal="clear", targets="ships")
            # 同一星区已经有清剿在打：改成增援（2026-11-02：总督反复新开清剿都被去重挡掉，清剿里只剩一艘船）
            want = {str(x).strip() for x in (a.get("sectors") or [])} if isinstance(a.get("sectors"), list) else {str(a.get("sectors") or "").strip()}
            for c in subordinate._campaigns(req):
                if _s(c.get("sector")) and _s(c.get("sector")) in want:
                    a = {"type": "campaign_add", "campaign": c.get("id"), "ships": a.get("ships") or []}
                    t = "campaign_add"
                    break
        if t in ("build_station", "expand_station"):
            # 2026-11-02 用户：别因为有一座站没完工就停止发展，要比 NPC 激进 → 按可支配资金放开同时在建的数量
            if nbuild + started >= plimit:
                notes.append(f"同时在建的工程已达上限（{plimit} 项，按可支配资金定），等完工再开")
                continue
            if t == "expand_station" and str(a.get("station") or "").strip() in building_ids:
                notes.append("这座站还在施工，先别扩建它")
                continue
            if started >= (2 if free >= 100_000_000 else 1) or (started == 0 and _recent(done, "project", now, PROJECT_GAP_SECONDS)):
                notes.append("刚开过工，下一轮巡视再开新工程")
                continue
            started += 1
        if t == "staff_station":
            sid = str(a.get("station") or "").strip().lstrip("[").rstrip("]")
            st_ = next((x for x in subordinate._stations(req) if str(x.get("id")) == sid), None)
            if st_ and st_.get("manager") and (_num(st_.get("opmoney")) or 0) <= (_num(st_.get("money")) or 0):
                notes.append(f"{st_.get('name') or sid} 有经理、账户够用，不用拨款")
                continue
            # 2026-11-10 用户：总督说转了运营资金其实没转（账上钱不够）。没有可支配资金时拨款根本转不出去，直接拦下并如实说
            if st_ and st_.get("manager") and free <= 0:
                gap = (_num(st_.get("opmoney")) or 0) - (_num(st_.get("money")) or 0)
                notes.append(f"{st_.get('name') or sid} 的运营资金没有拨（还差约 {gap:,.0f} Cr，账上没有可支配资金）")
                continue
        if t in ("assign", "form_fleet", "campaign", "campaign_add"):
            task = str(a.get("task") or "").strip().lower()
            raw = a.get("ships") or []
            if isinstance(raw, (str, int)):
                raw = [raw]
            keep = []
            for x in raw:
                sid = str(x).strip().strip("[]")
                f = fleet.get(sid)
                if f is None:
                    keep.append(sid)  # 交给 subordinate 判断（可能写的是船名）
                    continue
                if _yes(f.get("manual")):
                    notes.append(f"{f.get('name') or sid} 刚由指挥官亲自下过命令，总督 15 分钟内不调")
                    continue
                if task != "repair" and (sid in busy or (_s(f.get("cmd")) and task not in ("station_trade", "station_mine"))):
                    notes.append(f"{f.get('name') or sid} 归别人指挥，总督不调")
                    continue
                keep.append(sid)
            if not keep:
                continue
            a = dict(a, ships=keep)
        clean.append(a)

    acts, n2 = subordinate.validate(clean, req, allow_plan=True)
    notes.extend(n2)
    # 禁区：拦下往那里派船的动作，并停掉正在那里打的作战计划
    avoid = set(avoid_sectors(req, mem))
    if avoid:
        for act in acts:
            if act.get("type") != "plan":
                continue
            items = []
            for it in act.get("items") or []:
                if it.get("kind") == "campaign" and isinstance(it.get("sectors"), list):
                    left = [s for s in it["sectors"] if s not in avoid]
                    if len(left) < len(it["sectors"]):
                        notes.append("作战计划去掉了禁区星区")
                    if not left:
                        continue
                    it = dict(it, sectors=left)
                elif _s(it.get("sector")) in avoid and it.get("task") != "repair":
                    notes.append(f"{it.get('sector')} 是指挥官定的禁区，不派船去")
                    continue
                items.append(it)
            act["items"] = items
        acts = [a for a in acts if a.get("type") != "plan" or a.get("items")]
        stops = []
        for c in subordinate._campaigns(req):
            if _s(c.get("sector")) in avoid and not _recent(done, f"stop:{c.get('id')}", now, DEDUP_SECONDS):
                try:
                    stops.append({"kind": "campaign_stop", "campaign": int(float(c.get("id")))})
                    done[f"stop:{c.get('id')}"] = now
                    notes.append(f"作战计划 #{c.get('id')} 在禁区 {c.get('sector')}，停掉")
                except (TypeError, ValueError):
                    pass
        if stops:
            plan = next((a for a in acts if a.get("type") == "plan"), None)
            if plan is None:
                acts.append({"type": "plan", "items": stops})
            else:
                plan["items"] = stops + list(plan.get("items") or [])
    out = []
    for act in acts:
        if act.get("type") != "plan":
            if act.get("type") == "market_query":
                out.append(act)
            continue
        items, bought = [], 0
        for it in act.get("items") or []:
            if it.get("kind") == "buy":
                room = MAX_BUY_SHIPS - bought
                if room <= 0:
                    notes.append("一次巡视最多订 6 艘船")
                    continue
                it = dict(it, count=min(int(it.get("count") or 1), room))
            if it.get("kind") in ("station", "expand"):
                prod = subordinate._product_of(str(it.get("module") or ""))
                what = it.get("name") or prod
                if prod and prod in glut:
                    notes.append(f"{glut[prod]} 的货还卖不出去，再{'建' if it.get('kind') == 'station' else '扩建'} {what} 没有意义，"
                                 f"先解决销路（编贸易船、找买家跑单）")
                    continue
                if it.get("kind") == "station" and prod and prod not in produced \
                        and _recent(done, f"newplant:{prod}", now, NEW_PLANT_SECONDS):
                    notes.append(f"{what} 的新厂刚开工、还没投产，不再建第二座")
                    continue
            sigs = _sig_list(it)
            window = BIG_PROJECT_SECONDS if it.get("kind") in ("station", "expand") else DEDUP_SECONDS
            if it.get("kind") == "assign" and it.get("task") in ("repair",):
                sigs = [s + ":repair" for s in sigs]
            if it.get("kind") in ("assign", "campaign", "campaign_add"):
                fresh = [s for s, sh in zip(sigs, it.get("ships") or []) if not _recent(done, s, now, window)]
                ships = [sh for s, sh in zip(sigs, it.get("ships") or []) if not _recent(done, s, now, window)]
                if not ships:
                    notes.append("这些船刚安排过，先等结果")
                    continue
                it = dict(it, ships=ships)
                sigs = fresh
            elif any(_recent(done, s, now, window) for s in sigs):
                notes.append(f"{it.get('kind')} 刚做过，先等结果")
                continue
            if it.get("kind") == "buy":
                bought += int(it.get("count") or 1)
            if it.get("kind") in ("station", "expand"):
                done["project"] = now
            if it.get("kind") == "station" and subordinate._product_of(str(it.get("module") or "")):
                done["newplant:" + subordinate._product_of(str(it.get("module") or ""))] = now
            for s in sigs:
                done[s] = now
            items.append(it)
        if items:
            out.append({"type": "plan", "items": items[:MAX_ITEMS]})
    st["done"] = done
    return out, notes


_FUND_CLAIM = re.compile(r"(已经?|刚|给|向|往|为)[^，。；！？,.;!?]{0,24}(拨|转|打|补|汇|划)[^，。；！？,.;!?]{0,12}(资金|款|钱|Cr|cr|万|亿)"
                         r"|(拨|转|打|补|汇|划)(了|过去|完)[^，。；！？,.;!?]{0,12}(资金|款|钱|Cr|cr|万|亿)")
_FUND_NEG = re.compile(r"(没|未|不|无法|暂|别|等|缺|差|建议|打算|准备|需要|要不要|申请)")


_BUILD_CLAIM = re.compile(r"(扩建|扩充|新建|建了|建一座|加了|补上).{0,12}(模块|工厂|空间站|站)"
                          r"|规划.{0,12}(扩建|扩充|模块)")
_BUILD_NEG = re.compile(r"(没|未|不|无法|暂不|别|等完工|建议|要不要|申请|缺蓝图|做不了)")


def build_correction(raw_actions, acts: list, notes: list, reply: str, lang: str = "zh") -> str:
    """模型说这次要建站或扩建，但动作被拦住了 → 接一句更正。真有建站/扩建动作时不改（成不成就看游戏的执行结果）。"""
    kept = any(it.get("kind") in ("station", "expand", "expand_modules")
               for a in acts or [] for it in (a.get("items") or []))
    if kept:
        return ""
    asked = any(isinstance(a, dict) and a.get("type") in ("build_station", "expand_station")
                for a in (raw_actions or []) if isinstance(raw_actions, list))
    why = next((str(n) for n in notes or []
                if any(k in str(n) for k in ("扩建", "建站", "施工", "蓝图", "工程", "开工", "连接"))), "")
    en = lang == "en"
    if asked:
        if en:
            reason = localize.note_en(why) if why else "the system did not execute it"
            return " (Correction: no station construction or expansion was ordered this time — " + reason + ")"
        return f"（更正：这次没有建站，也没有扩建——{why or '系统没有执行这项'}）"
    for sent in re.split(r"[，。；！？,.;!?\n]", reply or ""):
        if _BUILD_CLAIM.search(sent) and not _BUILD_NEG.search(sent):
            if en:
                return " (Correction: no station construction or expansion actually happened this time; the current station status stands.)"
            return "（更正：这次实际上没有建站，也没有扩建，以空间站现状为准）"
    return ""


def funding_correction(raw_actions, acts: list, notes: list, reply: str, lang: str = "zh") -> str:
    """模型的 reply 说“给某站转了运营资金”，但这次并没有真的下拨款动作（没写进 actions，或被校验拦下）→ 返回一句更正，
    接在汇报后面给指挥官看（2026-11-10 用户：总督谎报转了运营资金）。没有问题返回空串。"""
    kept = any(it.get("kind") in ("staff", "fund") for a in acts or [] for it in (a.get("items") or []))
    if kept:
        return ""  # 真有拨款动作：到账多少由游戏执行结果如实显示
    asked = any(isinstance(a, dict) and a.get("type") in ("staff_station", "fund_station") for a in (raw_actions or [])
                if isinstance(raw_actions, list))
    why = next((str(n) for n in notes or [] if "拨" in str(n) or "资金" in str(n)), "")
    en = lang == "en"
    if asked:
        if en:
            reason = localize.note_en(why) if why else "the system did not execute it"
            return " (Correction: no funds were transferred this time — " + reason + ")"
        return f"（更正：这次没有拨款——{why or '系统没有执行这项'}）"
    for sent in re.split(r"[，。；！？,.;!?\n]", reply or ""):
        if _FUND_CLAIM.search(sent) and not _FUND_NEG.search(sent):
            if en:
                return " (Correction: no operating funds were actually transferred; the station account is authoritative.)"
            return "（更正：这次实际上没有转任何运营资金，以空间站账户为准）"
    return ""


def summarize_actions(acts: list, lang: str = "zh") -> str:
    """工作记录里的一句动作摘要（模型的 reply 偶尔不说清楚做了什么）。"""
    en = lang == "en"
    bits = []
    for a in acts:
        if a.get("ask"):
            sub = summarize_actions([dict(a, ask=False)], lang)
            if sub:
                bits.append(("Approval requested: " if en else "报批（等指挥官确认）：") + sub)
            continue
        if a.get("type") == "market_query":
            sep = ", " if en else "、"
            bits.append(("Market check " if en else "查行情 ") + sep.join(a.get("wares") or []))
        for it in a.get("items") or []:
            k = it.get("kind")
            if k == "assign":
                task = localize.task_en(it.get("task")) if en else it.get("task")
                bits.append((task + ": " if en else f"{it.get('task')}：") + (", " if en else "、").join(it.get("ships") or [])
                            + (f" -> {it.get('station') or it.get('sector')}" if en and (it.get("station") or it.get("sector"))
                               else (f" → {it.get('station') or it.get('sector')}" if it.get("station") or it.get("sector") else "")))
            elif k == "buy":
                bits.append(("Order " if en else "订造 ") + str(it.get("name")) + " x" + str(it.get("count")))
            elif k == "staff":
                bits.append(("Manager/funds " if en else "经理/拨款 ") + str(it.get("station")))
            elif k == "trade_run":
                bits.append(("Run " if en else "跑单 ") + f"{it.get('ship')} {it.get('ware')} x{it.get('amount')}")
            elif k == "station":
                bits.append("Build station" if en else "建站")
            elif k == "expand":
                bits.append(("Expand " if en else "扩建 ") + str(it.get("station")))
            elif k == "fleet":
                bits.append(("Form fleet " if en else "编舰队 ") + (", " if en else "、").join(it.get("ships") or []))
            elif k == "campaign":
                bits.append(("Clear " if en else "清剿 ") + (", " if en else "、").join(it.get("sectors") or []))
    return ("; " if en else "；").join(bits)
