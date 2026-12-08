"""和玩家自己的部下（玩家势力的船长 / 空间站经理）对话（M14）。

部下不谈好感、不收钱、不派任务，而是汇报情况、接受命令。
命令只是“建议”：这里校验后交给游戏端执行——
  order：部下自己的船立刻执行（md/ai_comms_actions.xml 的 Do_Order）
  assign/buy（M15 参谋）：合成一份 plan，面板上玩家点“执行”后由 md/ai_comms_fleet.xml 执行
"""
import difflib

from .prompts import _clean, _s, _yes, _no, _num, _ship_desc, _condition, _cargo_desc, _seq, market_routes

ROLES = {"subordinate", "own_station", "governor"}

# 命令 → 说明（提示词里列给模型看）
ORDERS = {
    "follow": "跟随/护送指挥官的座舰",
    "attack": "攻击指挥官当前选中的目标",
    "dock": "就近停靠到我方或友方空间站待命",
    "hold": "停止手头任务，原地待命",
    "goto": "前往指定星区（需要 \"sector\": \"星区名\"）",
    "resume": "取消所有临时命令，回去做原来的默认工作",
}


def is_subordinate(req: dict) -> bool:
    return (req.get("npc") or {}).get("role") in ROLES


def _own(req: dict) -> dict:
    w = req.get("world") if isinstance(req.get("world"), dict) else {}
    o = w.get("own")
    return o if isinstance(o, dict) else {}


def _sectors(req: dict) -> list:
    secs = _own(req).get("sectors") or []
    if isinstance(secs, dict):
        secs = list(secs.values())
    return [str(x) for x in secs if str(x or "").strip() and str(x) != "null"]


def match_sector(name: str, sectors: list):
    """把玩家/模型说的星区名对到游戏里的正式名字；对不上返回 None。"""
    name = (name or "").strip()
    if not name or not sectors:
        return None
    if name in sectors:
        return name
    low = {s.lower(): s for s in sectors}
    if name.lower() in low:
        return low[name.lower()]
    # 包含关系（“阿尔贡主星” ⊂ “阿尔贡主星 I”），取最短的那个
    hits = [s for s in sectors if name.lower() in s.lower() or s.lower() in name.lower()]
    if hits:
        return min(hits, key=len)
    best = difflib.get_close_matches(name, sectors, n=1, cutoff=0.6)
    return best[0] if best else None


def _list(v) -> list:
    if isinstance(v, dict):
        v = list(v.values())
    return [x for x in (v or []) if isinstance(x, dict)]


def _fleet(req: dict) -> list:
    """玩家的船（不含正在开的那艘）：[{id, name, size, purpose, sector, order, orderid, hull, cmd, cmdn, assign}]"""
    return [_clean(x) for x in _list(_own(req).get("fleet")) if _clean(x).get("id")]


# 2026-11-08 资产查询：这些是「站着不动」的导航类任务，算空闲（任务 id 见游戏 aiscripts/order.*.xml）
IDLE_ORDER_IDS = {"", "Wait", "MoveWait", "DockAndWait"}


def _is_idle(f: dict) -> bool:
    """船是不是闲着：没有任务，或任务只是原地等待/停靠等待，且没有上级。"""
    if _s(f.get("cmd")) or _s(f.get("cmdn")):
        return False
    return _s(f.get("orderid")) in IDLE_ORDER_IDS


def _yards(req: dict) -> list:
    """附近能买船的船坞：[{name, sector, ships: [{id, name, price}]}]，下标从 1 开始对应游戏端快照"""
    out = []
    for y in _list(_own(req).get("yards")):
        ships = [_clean(x) for x in _list(y.get("ships")) if _clean(x).get("id")]
        out.append({"name": _s(y.get("name")), "sector": _s(y.get("sector")), "ships": ships})
    return out


def _stations(req: dict) -> list:
    """玩家的空间站：[{id, name, sector, products, prodmods, manager, money, opmoney, traders, miners, building}]"""
    return [_clean(x) for x in _list(_own(req).get("stations")) if _clean(x).get("id")]


def _pick_station(raw, req: dict):
    """模型给的空间站编号/名字 → 站编号；空间站经理说“我们站”时默认就是自己。"""
    sts = {x["id"]: x for x in _stations(req)}
    v = str(raw or "").strip().strip("[]")
    if v in sts:
        return v
    for x in sts.values():
        if v and (v == x.get("name") or v in str(x.get("name") or "")):
            return x["id"]
    me = str(_own(req).get("self") or "")
    if (req.get("npc") or {}).get("role") == "own_station" and me in sts and (not v or v in ("self", "我们", "本站", "这里")):
        return me
    if not v and len(sts) == 1:
        return next(iter(sts))
    return None


def _pick_ship(raw, req: dict):
    """模型给的船编号/名字 → 船编号（只在玩家自己名下找）。"""
    fleet = {f["id"]: f for f in _fleet(req)}
    v = str(raw or "").strip().strip("[]")
    if v in fleet:
        return v
    for fid, f in fleet.items():
        if v and v == _s(f.get("name")):
            return fid
    for fid, f in fleet.items():
        if v and v in _s(f.get("name")):
            return fid
    return None


def _factions(req: dict) -> list:
    """势力：[{id, name, enemy, sectors: [玩家知道的、该势力拥有的星区]}]"""
    out = []
    for x in _list(_own(req).get("factions")):
        x = _clean(x)
        if x.get("id") and x.get("id") != "player":
            secs = x.get("sectors") or []
            if isinstance(secs, dict):
                secs = list(secs.values())
            x["sectors"] = [str(v) for v in secs if str(v or "").strip() and str(v) != "null"]
            out.append(x)
    return out


def _campaigns(req: dict) -> list:
    return [_clean(x) for x in _list(_own(req).get("campaigns")) if _clean(x).get("id") is not None]


def _fleets(req: dict) -> list:
    """舰队编组（M21）：[{id, name, role, leader('player' 或编号), leadername, station, members:[编号], start, lost, recent:[{ware,name}]}]"""
    out = []
    for x in _list(_own(req).get("fleets")):
        x = _clean(x)
        if x.get("id") is None:
            continue
        for k in ("members", "recent"):
            v = x.get(k) or []
            x[k] = list(v.values()) if isinstance(v, dict) else list(v)
        out.append(x)
    return out


# 矿产分两类：固体矿船采矿石/硅/冰/尼维迪/废料，气体（液体）矿船采氢/氦/甲烷
SOLID_RES = {"ore", "silicon", "ice", "nividium", "rawscrap"}
LIQUID_RES = {"hydrogen", "helium", "methane"}
RES_CN = {"ore": "矿石", "silicon": "硅", "ice": "冰", "nividium": "尼维迪", "rawscrap": "废料",
          "hydrogen": "氢", "helium": "氦", "methane": "甲烷"}
MTYPE_CN = {"solid": "固体矿船（采矿石/硅/冰）", "liquid": "气体矿船（采氢/氦/甲烷）", "both": "固体气体都能采"}


def _mining(req: dict) -> dict:
    """附近星区的矿产：{星区名: set(ware id)}"""
    out = {}
    for x in _list(_own(req).get("mining")):
        sec = _s(x.get("sector"))
        if sec:
            out[sec] = {str(w) for w in _seq(x.get("wares")) if str(w or "").strip()}
    return out


def _can_mine(mtype: str, wares: set) -> bool:
    if mtype == "solid":
        return bool(wares & SOLID_RES)
    if mtype == "liquid":
        return bool(wares & LIQUID_RES)
    return bool(wares & (SOLID_RES | LIQUID_RES))


def _station_mods(req: dict) -> list:
    """指挥官有蓝图的生产模块：[{id: 模块 ware id, name}]"""
    return [_clean(x) for x in _list(_own(req).get("stationmods")) if _clean(x).get("id")]


def _product_of(module_id: str) -> str:
    """module_gen_prod_energycells_01 → energycells"""
    parts = module_id.split("_prod_", 1)
    if len(parts) != 2:
        return ""
    tail = parts[1]
    return tail[:-3] if tail[-3:-2] == "_" and tail[-2:].isdigit() else tail


def _target(req: dict) -> dict:
    t = _own(req).get("target")
    return _clean(t) if isinstance(t, dict) else {}


PURPOSE_CN = {"trade": "货船", "fight": "战舰", "mine": "矿船", "build": "建造船", "auxiliary": "辅助船"}

# 调度任务 → (说明, 需要星区, 适合的船用途；None = 都行)
TASKS = {
    "trade": ("在某星区一带自动贸易（长期）", True, {"trade"}),
    "mine": ("在某星区一带自动采矿并卖矿（长期）", True, {"mine"}),
    "patrol": ("巡逻某星区，清剿那里的敌人（长期）", True, {"fight"}),
    "goto": ("飞往某星区待命", True, None),
    "follow": ("跟随护送指挥官的座舰", False, None),
    "dock": ("就近停靠空间站待命", False, None),
    "hold": ("原地待命", False, None),
    "resume": ("取消临时命令，恢复原来的工作", False, None),
    "refit": ("去最近的装备码头/船坞，按 grade 档次重新配齐武器装备（花钱；用于装备不全或想升级的船）", False, None),
    "resupply": ("去最近的装备码头购买卫星/资源探测器/导航信标/雷/激光塔装上船（花钱；what=买什么，count=每艘买几个）", False, None),
    "repair": ("去最近有船舶交易商的船坞/装备码头修理船体和损坏的部件（到站后游戏按修理价从指挥官账户扣钱）", False, None),
    "station_trade": ("编入指挥官的某座空间站，做它的贸易船（给站买原料、卖产品；需要 station）", False, {"trade"}),
    "station_mine": ("编入指挥官的某座空间站，做它的采矿船（采矿卖给这座站；需要 station）", False, {"mine"}),
    "scout": ("侦察：穿过星门一个接一个地进入没去过的星区，把地图探开；给了 faction（势力 id）就是去找这个势力的地盘，"
              "找到就停下来电报告（jumps=最多跑几个新星区，默认 20）。找“不知道在哪”的势力、探索未知区域都用它。"
              "goto/patrol 只能去已知星区，找不到新地方", False, None),
    "deploy": ("飞到某星区，把船上携带的卫星/资源探测器/导航信标/雷/激光塔放下去（what=放什么，count=最多放几个）。"
               "位置三选一：sector=星区中心；where=\"player\" 指挥官当前位置；"
               "where=\"gates\" + sectors=[星区, ...] 在这些星区的每个星门各放一个（按顺序跑，最多 10 个星区）", False, None),
}

# 能在装备码头买到的部署物（游戏 libraries/wares.xml 里的 ware id）
BUYABLE_DEPLOYABLES = [
    (("高级卫星", "advanced satellite", "satellite_mk2"), "satellite_mk2", "高级卫星"),
    (("卫星", "satellite"), "satellite_mk1", "卫星"),
    (("资源探测", "探测器", "probe"), "resourceprobe_01", "资源探测器"),
    (("信标", "导航", "beacon"), "waypointmarker_01", "导航信标"),
    (("激光塔", "lasertower", "laser tower"), "ship_gen_xs_lasertower_01_a", "激光塔"),
    (("太空雷", "水雷", "地雷", "mine"), "weapon_gen_mine_01", "雷"),
]

# 部署物：模型可能说中文或英文类别，对到游戏宏 id 里的关键字
DEPLOY_KINDS = [
    (("卫星", "satellite"), "satellite"),
    (("资源探测", "探测器", "probe", "resourceprobe"), "resourceprobe"),
    (("信标", "导航", "beacon", "navbeacon"), "navbeacon"),
    (("激光塔", "lasertower", "laser tower"), "lasertower"),
    (("太空雷", "水雷", "地雷", "mine"), "mine"),
]
MAX_PLAN_SHIPS = 30
# 舰队身份 → 游戏的分配身份（AssignCommander 的 assignment）
ROLE_CN = {"escort": "护航/防御", "attack": "攻击", "intercept": "拦截"}
ROLE_ALIASES = {"escort": "escort", "defend": "escort", "defence": "escort", "defense": "escort", "protect": "escort",
                "护航": "escort", "防御": "escort", "护卫": "escort", "attack": "attack", "攻击": "attack",
                "intercept": "intercept", "interception": "intercept", "拦截": "intercept"}
PLAYER_WORDS = {"player", "me", "commander", "指挥官", "我", "长官", "座舰", "旗舰"}
# 装备档次：模型可能写英文或中文
GRADES = {"low": "low", "medium": "medium", "high": "high", "低配": "low", "标配": "medium", "高配": "high",
          "basic": "low", "standard": "medium", "advanced": "high"}
MAX_BUY_COUNT = 10


def _fmt_n(v: float) -> str:
    return f"{v:,.0f}"


def station_production(x: dict) -> list:
    """一座站的生产明细（2026-11-06）：模块状态、工人、每种货的库存和每小时收支。
    数据：MD Collect_Own 的 wares/pnow/pwait/pfull/wf*，Lua L.AddStationRates 补的 prod/prodfull/cons。
    没有这些字段（旧版 MD/Lua）就返回 []，不影响原来的描述。"""
    out = []
    bits = []
    pnow, pwait, pfull = _num(x.get("pnow")), _num(x.get("pwait")), _num(x.get("pfull"))
    if pnow is not None or pwait or pfull:
        s = f"生产模块在运转 {pnow or 0:.0f} 个"
        if pwait:
            s += f"，缺原料停工 {pwait:.0f} 个"
        if pfull:
            s += f"，仓库满停工 {pfull:.0f} 个"
        bits.append(s)
    wf, opt, cap = _num(x.get("wf")), _num(x.get("wfopt")), _num(x.get("wfcap"))
    if opt:
        s = f"工人 {wf or 0:,.0f}/最佳 {opt:,.0f}"
        if cap is not None:
            s += f"（宿舍容量 {cap:,.0f}）"
        if (wf or 0) < opt * 0.5:
            s += "，人手严重不足、产量打折"
        bits.append(s)
    if bits:
        out.append("    " + "；".join(bits))
    rates = _yes(x.get("rates"))
    wl = []
    for w in _list(x.get("wares")):
        if not isinstance(w, dict) or not w.get("name"):
            continue
        name = str(w["name"])
        stock, target = _num(w.get("stock")) or 0, _num(w.get("target"))
        s = name + ("（产品）" if w.get("kind") == "product" else "（原料）")
        s += f" 库存 {_fmt_n(stock)}"
        if target:
            s += f"/目标 {_fmt_n(target)}（{stock * 100 / target:.0f}％）"
        if rates:
            prod, cons, full = _num(w.get("prod")) or 0, _num(w.get("cons")) or 0, _num(w.get("prodfull")) or 0
            if prod or cons:
                s += f"，每小时产 {_fmt_n(prod)}、耗 {_fmt_n(cons)}，净 {prod - cons:+,.0f}"
            if full > prod * 1.2 and full > 0:
                s += f"（模块全开能产 {_fmt_n(full)}）"
            net = prod - cons
            if w.get("kind") != "product" and net < 0 and stock < -net * 2:
                s += "，不到两小时就会用光"
        if target and w.get("kind") == "product" and stock >= target * 0.95:
            s += "，快堆满了（要卖）"
        if target and w.get("kind") != "product" and stock < target * 0.2:
            s += "，严重缺货"
        wl.append(s)
    if wl:
        out.append("    货物：" + "；".join(wl))
    return out


def _blueprints(req: dict) -> dict:
    """Lua L.AddBlueprints 在聊天提到“蓝图”时补的数据（只读）：
    {count, mods, total, has:[{id,name}], missing:[{id,name,price,fac,licensed,lic}]}"""
    bp = _own(req).get("blueprints")
    return bp if isinstance(bp, dict) else {}


def _blueprint_section(bp: dict) -> str:
    """蓝图查询用的提示词段落（2026-11-08 P0-2a）。价格/势力/许可证都来自游戏实时数据。"""
    count = _num(bp.get("count")) or 0
    mods = _num(bp.get("mods")) or 0
    total = _num(bp.get("total")) or 0
    has = [h for h in _list(bp.get("has")) if h.get("name") or h.get("id")]
    missing = [m for m in _list(bp.get("missing")) if m.get("id")]
    out = [f"【蓝图】指挥官共有 {count:.0f} 个蓝图；游戏里可买的模块蓝图共 {total:.0f} 种，其中已有 {mods:.0f} 种、"
           f"缺 {max(total - mods, 0):.0f} 种。"]
    if has:
        out.append("已拥有的模块蓝图：" + "、".join(f"{h.get('name') or h.get('id')}" for h in has[:30]) + "。")
    if missing:
        bits = []
        for m in missing[:40]:
            b = f"{m.get('name') or m.get('id')}"
            p = _num(m.get("price"))
            if p is not None:
                b += f" {p:,.0f}Cr"
            if m.get("fac"):
                b += f"（{m.get('fac')}）"
            if not _yes(m.get("licensed")) and m.get("lic"):
                b += f" 需许可证：{m.get('lic')}"
            bits.append(b)
        out.append("可买但还没有的模块蓝图（名字 价格 势力）：" + "；".join(bits) + "。")
    out.append("价格来自游戏蓝图交易的实时数据（模块蓝图按游戏定价，不会打折）；舰船/装备/武器蓝图这次没接入，"
               "问到就直说没接入、别编价格。要买模块蓝图就用 buy_blueprint 动作，wares 填清单里的 id 或名字（最多 5 张，"
               "只能是“可买但还没有”里的；需要许可证的不能买）。计划面板会列出总价，指挥官点执行才生效。")
    return "\n".join(out)


def describe_assets(req: dict) -> list:
    lines = []
    player = _clean(req.get("player"))
    money = _num(player.get("credits"))
    if money is not None:
        lines.append(f"指挥官账户余额：{money:,.0f} Cr。")
    fleet = _fleet(req)
    if fleet:
        more = int(_num(_own(req).get("fleetmore")) or 0)
        if more > 0:
            # 2026-11-11：船太多时游戏端只发 80 艘（战舰、新造的船优先，其余按远近）。要说清楚清单不全，
            # 否则模型把清单当成全部家当（用户有 3 艘战舰，总督说只有 1 艘）。
            lines.append(f"指挥官名下的飞船（共 {len(fleet) + more} 艘；船太多，下面只列出 {len(fleet)} 艘："
                         f"所有战舰和新造的船都在里面，其余按离你的远近；另有 {more} 艘较远的民用船没列出，"
                         "它们存在但这次调度不了。[]里是编号，调度时用编号）：")
        else:
            lines.append(f"指挥官名下的飞船（共 {len(fleet)} 艘，[]里是编号，调度时用编号）：")
        warships = [f["id"] for f in fleet if f.get("purpose") == "fight"]
        if warships:
            lines.append(f"  其中战舰 {len(warships)} 艘：" + "、".join(f"[{i}]" for i in warships)
                         + "（指挥官问有几艘战舰时以这一行为准）")
        for f in fleet:
            bits = [f"[{f['id']}] {f.get('name', '')}"]
            kind = (f.get("size") or "") + PURPOSE_CN.get(f.get("purpose"), "")
            if kind:
                bits.append(kind)
            if f.get("sector"):
                bits.append("在 " + f["sector"])
            if _is_idle(f):
                bits.append("空闲")
            elif f.get("order"):
                bits.append("任务：" + f["order"])
            hull = _num(f.get("hull"))
            if hull is not None and hull < 90:
                rep = _num(f.get("repair"))
                bits.append(f"船体 {hull:.0f}%" + (f"（修理约 {rep:,.0f} Cr）" if rep else ""))
            if f.get("cmdn"):
                bits.append(f"隶属 {f['cmdn']}" + (f"（{f['assign']}）" if f.get("assign") else ""))
            elif f.get("cmd"):
                bits.append(f"隶属 [{f['cmd']}]")
            if _yes(f.get("new")):
                bits.append("刚造好")
            if _yes(f.get("manual")):
                bits.append("指挥官刚亲自下过命令，15 分钟内别调它")
            mt = _s(f.get("mtype"))
            if mt in MTYPE_CN:
                bits.append(MTYPE_CN[mt])
                sk = _num(f.get("pskill"))
                if sk is not None and sk < 60:
                    bits.append("新手船长（只会在指定星区附近采，派去的星区必须有它能采的矿）")
                here = _mining(req).get(_s(f.get("sector")))
                if here is not None and not _can_mine(mt, here):
                    bits.append("⚠所在星区没有它能采的矿")
            dep = _deploy_list(f)
            if dep:
                bits.append("携带 " + "、".join(f"{d.get('name') or d['id']}[{d['id']}]×{_num(d.get('n')) or 0:.0f}" for d in dep))
            mar = _num(f.get("marines"))
            if mar:
                bits.append(f"陆战队 {mar:.0f} 人（登舰战力 {_num(f.get('bstr')) or 0:.0f}）")
            cap = _num(f.get("depcap"))
            if cap:
                bits.append(f"部署物舱位 {cap:.0f}（空 {_num(f.get('depfree')) or 0:.0f}）")
            lines.append("  " + "，".join(bits))
    sts = _stations(req)
    if sts:
        lines.append(f"指挥官的空间站（共 {len(sts)} 座，[]里是编号）：")
        for x in sts:
            bits = [f"[{x['id']}] {x.get('name', '')}"]
            if x.get("sector"):
                bits.append("在 " + x["sector"])
            prods = [str(p) for p in (x.get("products") or []) if str(p or "").strip()]
            if prods:
                bits.append("生产 " + "、".join(prods))
            n = _num(x.get("prodmods"))
            if n is not None:
                bits.append(f"生产模块 {n:.0f} 个")
            mg = _num(x.get("modgrade"))
            mgraw = _num(x.get("rawmodgrade"))
            if mgraw is not None and mgraw < 0:
                bits.append("模块配装 游戏默认（没单独设过）")
            elif mg is not None:
                bits.append("模块配装 " + ("低配" if mg <= 0.2 else ("高配" if mg >= 0.8 else "标配")) + f"（{mg:.1f}）")
            trades = [str(t) for t in (x.get("trades") or []) if str(t or "").strip()]
            if trades:
                bits.append("贸易商品（额外买入/卖出）：" + "、".join(trades))
            if x.get("manager"):
                sk = _num(x.get("mgrskill"))
                bits.append(f"经理 {x['manager']}" + (f"（管理能力 {sk:.0f}/100）" if sk is not None else ""))
            else:
                bits.append("没有经理（不会自己做买卖）")
            money, need = _num(x.get("money")), _num(x.get("opmoney"))
            if money is not None:
                if need:
                    bits.append(f"账户 {money:,.0f} Cr（维持生产需要 {need:,.0f}" + ("，够用）" if money >= need else "，不够）"))
                else:
                    # 2026-11-02：电池厂只用阳光不买原料，生产需要 0；卖货的钱由经理自动转给指挥官，所以站账户见底是正常的
                    bits.append(f"账户 {money:,.0f} Cr（这座站生产不用买原料，不需要运营资金；"
                                + ("卖货收入经理会自动转进指挥官账户，账户低是正常的）" if x.get("manager") else "有了经理就会自己卖货）"))
            bits.append(f"贸易船 {_num(x.get('traders')) or 0:.0f} 艘、采矿船 {_num(x.get('miners')) or 0:.0f} 艘")
            if _yes(x.get("building")):
                bits.append("正在施工")
            lines.append("  " + "，".join(bits))
            lines.extend(station_production(x))
    facs = _factions(req)
    if facs:
        lines.append("各势力（[]里是势力 id，作战计划用）及其星区（指挥官知道的）：")
        for f in facs:
            txt = f"  [{f['id']}] {f.get('name', '')}" + ("（敌对）" if _yes(f.get("enemy")) else "")
            if f["sectors"]:
                txt += "：" + "、".join(f["sectors"])
            lines.append(txt)
    camps = _campaigns(req)
    if not camps and isinstance(_own(req).get("campaigns"), list):
        lines.append("目前没有正在进行的作战计划（以前的都已经结束或停止了，要清剿就开新的 campaign）。")
    if camps:
        lines.append("正在进行的作战计划：")
        for c in camps:
            left = _num(c.get("left"))
            fleet = c.get("fleet") or []
            if isinstance(fleet, dict):
                fleet = list(fleet.values())
            lines.append(f"  #{c['id']} {c.get('title', '')}：第 {c.get('stage')}/{c.get('stages')} 阶段，正在打 {c.get('sector', '')}"
                         + (f"，还剩 {left:.0f} 个目标" if left is not None and left >= 0 else "")
                         + f"；舰队 {len(fleet)}/{c.get('start')} 艘（损失 {c.get('lost') or 0}），已进行 {c.get('minutes') or 0} 分钟；"
                         + "船：" + "、".join(f"[{x}]" for x in fleet[:10]))
    tasks = _list(_own(req).get("tasks"))
    if tasks:
        lines.append("进行中的委托（这些也都是原版任务列表里的任务，玩家能跟踪/放弃）：")
        for x in tasks[:6]:
            x = _clean(x)
            kind = {"deliver": "送货", "kill": "清剿"}.get(_s(x.get("kind")), _s(x.get("kind")))
            lines.append(f"  #{_s(x.get('tid'))} 「{_s(x.get('title'))}」（{kind}，报酬 {(_num(x.get('reward')) or 0):,.0f} Cr，"
                         f"期限 {_num(x.get('minutes')) or 0:.0f} 分钟，委托人 {_s(x.get('giver'))}"
                         + (f"，货 {_s(x.get('warename'))} × {_num(x.get('amount')) or 0:.0f}" if _s(x.get("warename")) else "")
                         + "）")
    offer = _own(req).get("offer")
    if isinstance(offer, dict) and _s(offer.get("title")):
        lines.append(f"当前待确认的委托：「{_s(offer.get('title'))}」"
                     f"（报酬 {_num(offer.get('reward')) or 0:.0f} Cr，"
                     f"期限 {_num(offer.get('minutes')) or 0:.0f} 分钟，委托人 {_s(offer.get('giver'))}）；"
                     "接受/拒绝在通讯面板上点按钮，你自己不能替指挥官接受。")
    routes = _list(_own(req).get("routes"))
    if routes:
        lines.append("长期贸易路线（正在循环，[]里是船编号）：")
        for x in routes[:8]:
            x = _clean(x)
            lines.append(f"  [{_s(x.get('ship'))}] {_s(x.get('name'))}：{_s(x.get('buy'))} 买 "
                         f"{_s(x.get('warename') or x.get('ware'))} × {_num(x.get('amount')) or 0:.0f} → "
                         f"{_s(x.get('sell'))} 卖" + ("（运回自己的站）" if _yes(x.get("own")) else ""))
    m = _market(req)
    if m:
        age = _num(m.get("age_min"))
        names = "、".join(f"{_s(w.get('name'))}[{_s(w.get('id'))}]" for w in _seq(m.get("wares")) if isinstance(w, dict))
        txt = f"你最近一次查的行情（{age:.0f} 分钟前，{names}）" if age is not None else f"你最近一次查的行情（{names}）"
        routes = market_routes(m, 3)
        if routes:
            txt += "，当时最好的跑单路线：" + "；".join(
                f"{r['wname']} [{r['buy'].get('id')}]{_s(r['buy'].get('station'))} {r['buy'].get('price')} → "
                f"[{r['sell'].get('id')}]{_s(r['sell'].get('station'))} {r['sell'].get('price')}，{r['amount']} 个约赚 {r['profit']:,.0f}"
                + (f"（[{_s(r['ship'].get('id'))}] 能装 {r['cap']:,.0f}）" if r["ship"] else "") for r in routes)
        lines.append(txt + "。价格会变，超过 15 分钟的行情最好重新查。")
    fls = _fleets(req)
    if fls:
        lines.append("指挥官的舰队编组（# 后是舰队编号）：")
        for f in fls:
            lead = "指挥官的座舰" if f.get("leader") == "player" else f"[{f.get('leader')}]"
            txt = (f"  #{f['id']}「{f.get('name', '')}」：领队 {lead} {f.get('leadername', '')}，身份 {ROLE_CN.get(f.get('role'), '护航/防御')}，"
                   f"成员 {len(f['members'])} 艘" + ("：" + "、".join(f"[{m}]" for m in f["members"][:12]) if f["members"] else "")
                   + (f"；累计损失 {_num(f.get('lost')):.0f} 艘" if _num(f.get("lost")) else ""))
            rec = [r for r in f["recent"] if isinstance(r, dict) and r.get("ware")]
            if rec:
                txt += "；损失的船型（补位用 buy 的 ship 填 [] 里的 id）：" + "、".join(f"{r.get('name') or r['ware']}[{r['ware']}]" for r in rec[-6:])
            lines.append(txt)
    mining = _mining(req)
    if mining:
        lines.append("附近星区的矿产（派矿船 mine 时，固体矿船只能去有矿石/硅/冰的星区，气体矿船只能去有氢/氦/甲烷的星区）：" +
                     "；".join(f"{sec}：" + "、".join(RES_CN.get(w, w) for w in sorted(ws)) for sec, ws in list(mining.items())[:30]))
    mods = _station_mods(req)
    if mods:
        lines.append("指挥官有蓝图、可以建造的生产模块（build_station 的 product 用 [] 里的 id）：" +
                     "、".join(f"{m.get('name') or m['id']}[{m['id']}]" for m in mods))
    elif _own(req).get("stationmods") is not None:
        lines.append("指挥官目前没有任何生产模块的蓝图，建不了工厂。")
    building = [str(x) for x in (_own(req).get("building") or []) if str(x or "").strip() and str(x) != "null"]
    if building:
        lines.append("还在船坞里建造、尚未完工的订单：" + "、".join(building) + "。")
    yards = _yards(req)
    if yards:
        lines.append("附近可以下单造船的船坞（价格是船体均价，不含武器装备，实际总价会更高）：")
        for i, y in enumerate(yards, 1):
            ships = "、".join(f"{x.get('name', '')}[{x['id']}]" + (f" {_num(x.get('price')):,.0f}" if _num(x.get('price')) else "")
                             for x in y["ships"])
            lines.append(f"  船坞 {i}：{y['name']}（{y['sector']}）：{ships or '暂无可售船只'}")
    caps = _capturables(req)
    if caps:
        lines.append("指挥官附近可以夺取的大船（capture 的 target 填 [] 里的编号，不用指挥官选中）：")
        for x in caps:
            bits = [f"[{x['id']}] {x.get('name', '')}", str(x.get("size") or "")]
            if x.get("faction"):
                bits.append(x["faction"] + ("（敌对）" if _yes(x.get("hostile")) else ""))
            hull = _num(x.get("hull"))
            if hull is not None:
                bits.append(f"船体 {hull:.0f}%")
            res = _num(x.get("resist"))
            if res is not None:
                bits.append(f"登舰抵抗力 {res:.0f}")
            km = _num(x.get("km"))
            if km is not None:
                bits.append(f"离指挥官 {km:.0f} km")
            lines.append("  " + "，".join(b for b in bits if b))
    return lines


OUTPUT_RULES = """\
你必须只输出一个 JSON 对象，格式如下：
{"reply": "你要说的话", "actions": [ ... ]}

actions 可以为空列表，可用的动作只有：
- {"type": "order", "order": "命令名", ...}  你自己这艘船立刻执行指挥官的命令（每次最多一条）。命令名只能是：
%s
- {"type": "assign", "ships": ["编号", ...], "task": "任务名", "sector": "星区名", "grade": "low|medium|high", "what": "放什么", "count": 数量, "where": "center|player|gates", "sectors": ["星区名", ...]}
  调度指挥官名下的其他船（可以包括你自己；grade 只有 refit 用；what/count/where 只有 deploy 用）。任务名只能是：
%s
- {"type": "buy", "yard": 船坞序号, "ship": "船的 id（[]里的英文）", "count": 数量, "grade": "low|medium|high", "fleet": 舰队编号(可省略)}  在某个船坞下单造船（真扣钱、要等建造）；带 fleet 时造好自动编入那支舰队。
  grade 是武器装备配置档次，和游戏配船界面一样：low 低配（便宜）、medium 标配、high 高配（贵）。指挥官没说就用 medium。
- {"type": "build_station", "product": "生产模块 id（[]里的）", "modules": 生产模块数量(1-10), "sector": "星区名", "where": "center|player", "design": "template|custom", "builder": "建造船编号（可省略）"}
  建一座新的工厂空间站（真花钱、要等建造）。design 默认 template：照 NPC 阵营（阿尔贡/特拉迪/帕拉尼德）自己建厂用的标准设计，
  停靠区、仓库、居住区、防御都配好，生产模块数以模板为准（会挑最接近 modules 的）；指挥官缺某个模块的蓝图、或这种产品没有标准设计时，
  自动改用 custom（只有停靠区 + 仓库 + modules 个生产模块，最多 5 个）。指挥官明确要“小一点/简单的/只要几个模块”时才用 custom。
  需要一艘建造船——指挥官有就用他的（清单里的建造船），没有就自动雇一艘 NPC 建造船（要付雇佣费）。地块费、雇佣费、建材预算会在面板上列出来。
- {"type": "expand_station", "station": "空间站编号", "product": "生产模块 id", "modules": 数量(1-5), "storage": 加几个仓库(0-3), "builder": "建造船编号（可省略）"}  扩建指挥官现有的空间站：加生产模块/仓库（真花钱、要等建造；需要建造船，没有就雇 NPC 的）。正在施工的站要等完工。
- {"type": "buy_blueprint", "wares": ["模块蓝图 id 或名字", ...]}
  买模块蓝图（一次最多 5 张；真扣钱，按游戏蓝图交易里的定价付给卖它的势力）。只能从【蓝图】段的“可买但还没有”清单里挑；
  需要许可证的不能买（先让指挥官去买许可证）；已经在工单/计划里买过的不要重复。价格由面板列出，指挥官点“执行”才生效。
- {"type": "rename", "target": "船/空间站编号或名字", "name": "新名字"}
  给指挥官自己的船或空间站改名（最多 40 个字，直接生效、不花钱）。名字用指挥官给的原话，不要自己加前缀。
- {"type": "fund", "station": "空间站编号", "part": "build|ops", "amount": 金额(Cr)}
  给空间站账户转钱：part=build 转到建造账户（买建材），part=ops 转到运营账户（经理买原料、发工资）。
  真从指挥官账户扣钱；计划面板会列出金额，指挥官点执行才生效。指挥官说“给某某站打 500 万”就按这格式给。
- {"type": "commander", "ship": "船编号", "commander": "上级：船编号/空间站编号/player（省略或空 = 调出）"}
  把这艘船编到某个上级名下（用游戏默认分配），或调出（不再隶属任何上级）。不花钱，直接执行。
- {"type": "transfer_cargo", "from": "转出货的船编号", "to": "接收货的船编号", "ware": "货名或 id", "amount": 数量(省略=全部)}
  船对船转移货物。**两艘船必须停靠在同一空间站/母舰**（原版规则，没停靠在一起要如实告诉指挥官）。
  数量会按“转出船上有多少、接收船剩多少空间”自动封顶；不花钱。
- {"type": "cancel_build", "station": "空间站编号"}
  取消玩家空间站正在进行的建造/扩建任务（同游戏里的取消施工；已投进去的建材不会退）。
  只对正在施工的站有效；没在施工就说明情况，不要硬来。
- {"type": "transfer_crew", "from": "调出船员的船编号", "to": "接收船员的船编号", "count": 人数(1-20，省略=1)}
  把船员从一艘船调到另一艘船（优先服务人员，其次陆战队）；调动要时间，到齐后名单里能看到。
- {"type": "sell_ship", "ship": "要卖的船编号"}
  卖掉一艘船（按游戏船坞的估值，钱由船坞付进你账户）。原版要求：船停在**有船舶交易商的船坞/码头**（wharf/shipyard，能造船的站）、不是你正在驾驶的船、
  没有正在进行的改装/补给单；不满足就如实说明。
  计划面板会列出船坞报价，指挥官点执行才生效。
- {"type": "staff_station", "station": "空间站编号"}  让空间站投入运营：没有经理就从指挥官附近的船上调一名最会管理的船员去当经理（不花钱），
  并按生产需要从指挥官账户拨运营资金到站账户（经理用它买原料）。新建或扩建完工时会自动做一次。
  站要赚钱还需要贸易船/采矿船：用 assign 的 station_trade / station_mine 把船编入这座站。
  注意（原版规则）：编入空间站的货船只在经理管理能力决定的范围内买卖——能力低的经理（几十分以下）基本只在本星区附近活动，
  附近没人卖这座站缺的原料、或没人收它的产品时，货船就会停着不动。这时要如实告诉指挥官原因，并用 market_query 查远处的货源，
  再用 trade_run 派一艘货船去买、sell_at 填这座站自己的编号，把货直接运回站里（自己的站收货不看价格）。
  空间站清单下面的“货物”行是游戏里实时读出来的真实数据（库存/目标库存、每小时产量和消耗、净值），说站的情况一律以它为准，
  别编数字：原料“净”为负、“不到两小时就会用光”或“严重缺货”→ 补这种原料（station_trade/station_mine 加船，或 trade_run 运回来）；
  产品“快堆满了”→ 加贸易船卖货，否则模块会“仓库满停工”；“缺原料停工”的模块数就是缺货造成的停产；
  “人手严重不足”→ 产量打折，要扩建居住模块（expand_station）。指挥官问“站怎么样/缺什么/赚不赚”时直接引用这些数字回答。
- {"type": "campaign", "goal": "clear|war", "faction": "势力 id（可省略 = 所有敌对势力）", "sectors": ["星区名", ...], "targets": "ships|all", "ships": ["战舰编号", ...]}
  长期作战计划：舰队按 sectors 的顺序逐个星区清剿，清空一个再去下一个（最多 8 个星区）。goal=clear 清剿某几个星区；
  goal=war 打垮某势力——sectors 可以省略，自动按顺序打这个势力的星区（离得近的、薄弱的放前面更好）。
  targets=ships 只打舰船（默认用于 clear），targets=all 连空间站一起打（默认用于 war，空间站很硬，需要大舰队）。
  ships 只用战舰（清单里的“战舰”）；兵力不够时要直说，建议先 buy 买战舰、refit 升级装备，或缩小目标。
  打非敌对势力会让关系恶化，要提醒指挥官。执行后舰队自动作战，每清完一个星区、损失过半、久攻不下时你会来电汇报。
- {"type": "campaign_stop", "campaign": 计划编号}  停止一个作战计划，舰队恢复原来的工作。
- {"type": "campaign_add", "campaign": 计划编号, "ships": ["编号", ...]}  给作战计划增援。
- {"type": "capture", "target": "目标编号（可省略）", "boarders": ["带陆战队的船编号", ...], "escorts": ["掩护战舰编号", ...]}
  登舰夺取一艘大船（用游戏的登舰系统：掩护战舰打掉炮塔和引擎，登舰船发射登舰艇送陆战队上去）。
  目标二选一：target 填【当前情况】“指挥官附近可以夺取的大船”里的编号（指挥官说船名/编号/“那艘航母”时用它，不需要他选中）；
  省略 target 就打指挥官选中（或最近选中过）的目标。
  只有“可以登舰夺取”的 L/XL 级船能夺；boarders 只能用清单里有“陆战队”的船；陆战队登舰战力总和越高于目标抵抗力越稳。
  目标不明确时把附近可夺取的大船列给指挥官让他挑；目标不能夺、没有带陆战队的船时不要给出 capture，而是告诉指挥官缺什么。面板会显示风险评估。
- {"type": "form_fleet", "leader": "领队编号 | 空间站编号 | player", "ships": ["编号", ...], "role": "escort|attack|intercept", "name": "舰队名", "fleet": 舰队编号(可省略)}
  编组舰队 / 长期护航（同游戏右键“分配给”）：ships 编入领队麾下，由游戏一直跟随领队、按身份行动——
  escort 护航/防御（保护领队，默认；护送货船、守卫空间站都用它）、attack 攻击（跟着领队打它的目标）、intercept 拦截（专打来袭的小船）。
  leader 可以是指挥官的船、空间站，或 "player"（长期护卫指挥官的座舰）。领队已有舰队时就是给它加人。成员只用战舰；作战计划里的船不能编。
  舰队有船被击毁，领队会来电报告损失和船型；补位就用 buy 下单同型船并带上 "fleet": 舰队编号，造好自动编入。
- {"type": "disband_fleet", "fleet": 舰队编号, "ships": ["编号", ...](可省略)}  解散舰队；给了 ships 就只把这几艘调出。调出的船没有任务，要另行安排。
- {"type": "market_query", "wares": ["商品名或 id", ...]}  查行情（情报）：指挥官问某种商品哪里买便宜、卖哪里赚钱、什么生意好做时用（最多 4 种商品）。
  它不是计划，马上执行：reply 里只说“我查一下”之类，不要编价格；查完系统会把真实报价发给你，你再详细汇报。没说商品就省略 wares（查几种常见商品）。
- {"type": "trade_run", "ship": "货船编号", "ware": "商品 id", "buy_at": "买入站编号", "sell_at": "卖出站编号", "amount": 数量}
  跑一趟单：货船去 buy_at 买货、运到 sell_at 卖掉（游戏自带的单次买/卖指令，到站按实时价格成交；买价比行情高 5％ 以上或卖价跌破买价就不做）。
  站编号、价格只能用最近一次行情里的；没有行情就先 market_query。
- {"type": "trade_route", "ship": "货船编号", "ware": "货名", "buy_at": "买入站编号", "sell_at": "卖出站编号", "amount": 数量}
  设一条**长期贸易路线**：和 trade_run 一样的参数，但这趟跑完后会自动循环（买→卖→再去买…），直到指挥官说停。
  一次只能设一条；先查过行情才能用（和 trade_run 一样）。路线在后台跑，出事/船没了我会有记录。
- {"type": "route_stop", "ship": "货船编号（可省略 = 停全部）"}
  停止长期贸易路线：船会取消当前指令并停下来。
- {"type": "station_tradeware", "station": "空间站编号", "ware": "货名或 id", "buy": true/false, "sell": true/false, "lock_price": true/false(可省略)}
  站务配置：把某种货加入这座站的贸易商品，并设定“允许买/允许卖/是否锁均价”（同游戏站务界面的商品规则）。
  不填 buy/sell 默认都允许；改价格目前没有接口（说明原因，不要瞎报能改）。
- {"type": "station_tradeware_remove", "station": "空间站编号", "ware": "货名或 id"}
  把某种货从站的贸易商品里移出。
- {"type": "station_trading", "station": "空间站编号", "enabled": true/false}
  整个空间站对外交易开/关（关掉后别的势力/你的船都不会来买卖；不影响站自己的船）。
- {"type": "station_module_grade", "station": "空间站编号", "grade": "low|medium|high"}
  设置这座站以后建模块时的配装档次（低配 0.1 / 标配 0.5 / 高配 1.0，和游戏站务界面一致；对已经建好的模块不追溯）。
- {"type": "station_trade_rule", "station": "空间站编号", "ware": "货名（可省略=整座站）", "buy": "own|free", "sell": "own|free"}
  站务买卖限制：own = 只和**同势力**（你自己）交易，free = 对所有人开放；可以只改买或只改卖（没写的那边保持原样），
  也可以只对一种商品生效。但**原版不能拉黑某个具体势力**；整站设“只限同势力”会让 NPC 不再来供应原料/买东西（工厂可能断料），
  而且会覆盖站原来的贸易规则（供应/建造等设置可能被重置）。这几句要如实告诉指挥官。
- {"type": "station_discount", "station": "空间站编号", "faction": "势力 id 或名字", "amount": 1~100, "minutes": 持续分钟(省略=60，最多 7 天)}
  给某个势力在**你的一座站**上加价格折扣（只作用于这一座站，默认 60 分钟后自动失效）。
  说明：这个折扣是**对方在你这站买/卖时占便宜**（你赚得少一点），不是好感度加成；amount 是“价格波动区间的百分比”，
  不是“打几折”，别跟指挥官说成 9 折。
- {"type": "station_discount_remove", "station": "空间站编号", "faction": "势力 id 或名字"}
  取消这座站给这个势力的折扣（会把这个势力在这座站上的所有折扣都清掉，不只 AI 加的）。
- {"type": "expand_modules", "station": "空间站编号", "modules": ["模块蓝图 id 或名字", ...]}
  给现有空间站扩建指定模块（最多 5 个；比如防御模块、停靠区、仓库、居住区、生产模块）。**必须是你已拥有蓝图的模块**，
  用【蓝图】清单里的 id 或名字；走真实建造流程（要花钱、要建造船、要等施工）。正在施工的站要等完工。
- 任务：你能看到指挥官**进行中的委托**（AI 通讯给的，已在原版任务列表里跟踪）和**当前待确认的委托**；如实汇报，
  不要编造任务、不要承诺能接原版 NPC 的任务（原版任务你得自己去任务列表接）。
- {"type": "end_conversation"}  通话结束（指挥官说完了、让你去忙）。

assign、buy、build_station、expand_station、buy_blueprint、transfer_cargo、cancel_build、staff_station、campaign 系列、form_fleet、disband_fleet、trade_run 和 capture 不会马上执行：它们会合成一份“计划”显示在指挥官的面板上（带“执行计划/取消”按钮和船坞的准确报价），他点“执行”才生效。
重要：面板上的计划只来自你这次回复里的 assign/buy 动作。只在 reply 里描述计划、却不给出动作，指挥官就看不到按钮。
所以只要指挥官想买船、调船、建站（哪怕只是问“要多少钱”），就直接在 actions 里给出对应的 assign/buy/build_station，
reply 里简单说明并请他看面板确认；价格以面板上的船坞报价为准，你说个大概即可。
所以指挥官给出模糊的大目标时（例如“组织几艘货船去某星区做贸易”“派舰队清理某星区”“买几艘采矿船”），
你要像参谋一样，从【当前情况】的船只清单里挑合适的船、选合适的船坞和船型，给出 assign/buy 动作，并在 reply 里简要说明计划，
请他确认。没有合适的船就建议买；钱不够要提醒。

规则：
- 只有指挥官明确下达了命令时才加 order/assign/buy 动作；闲聊、提问、汇报时 actions 留空。
- 反过来：只要你答应了调动任何船（派去干活、编舰队、护航、跟随、跑单、修理、查行情），就必须在同一次回复的 actions 里给出对应动作。
  只在 reply 里说“收到、这就去”而不给动作，游戏里什么也不会发生——这是最常见的错误。
- 指挥官说“执行”“就这么办”时，如果面板上还没有你的计划（你上一条没给动作），就把完整的动作重新给出来。
- 已经执行或取消过的计划不要再提交；接通打招呼时不要提交任何计划。
- 编号、船坞序号、船的 id 只能用【当前情况】清单里出现过的，不要编造。
- 指挥官问「某艘船在哪」「哪几艘闲着」「哪些船受损」「我有多少船」时，只能用【当前情况】飞船清单里的编号/星区/任务/船体回答：
  清单里写着"空闲"的就是闲着；没有的就说没有，别编。这类纯查询不要提交计划或动作（除非他还接着说"去办"）。
  回答位置时用星区名，加上编号和当前任务；回答受损时带上船体百分比。
- deploy 只能用船上“携带”的东西。没有船带着时，可以先用 resupply 让有“部署物舱位”的船去装备码头买（真花钱，价格以面板报价为准），
  买到之后再安排 deploy（一份计划里不能先买后放，等补给完成再下第二份计划）。
- 命令含糊时（例如没说去哪个星区、没有选中目标却让你攻击），先简短问清楚，不要乱执行。
- 命令明显会让船送死（例如船体严重受损还要去打大船），可以提出顾虑，但指挥官坚持就服从。
- reply 是通讯频道里的口语，简短，一般不超过三句话；接到命令要明确复述（“收到，前往 XX”）。
- 用中文回复，保持角色，不要承认自己是 AI 或语言模型。
- 你只知道这个身份合理知道的事，不知道的就说不知道，不要编造游戏机制。
"""


CAPABILITIES = (
    "【AI 通讯能干的事】\n"
    "· 查：某船在哪、哪几艘闲着、哪些船受损、我有多少船；有哪些蓝图、缺哪些蓝图、蓝图多少钱（在线/离线都行）\n"
    "· 买：模块蓝图（按游戏价、真扣钱、要许可证）；造船/买船、建站、扩建、改装、买部署物\n"
    "· 日常：改名、给站建造/运营账户拨款、编入调出下属、船对船转移货物、调船员、卖船、取消在建的站\n"
    "· 经营：查行情并跑单、设长期贸易路线（自动循环）、停路线；派船贸易/采矿/巡逻/护航/侦察/夺船\n"
    "· 作战/总督：清剿星区、打垮势力、编舰队、定规矩、经营报告\n"
    "· 面板：Ctrl+Shift+C 开关通讯面板、右键船/站 → AI 通讯、/aimode 切换自动/在线/离线\n"
    "· 经营报告：/report 立刻生成；每天自动一份（账户/船/站/站务/路线/作战）\n"
    "· 站务配置：加/移额外贸易商品（买/卖/锁均价）、开关全站对外交易、买卖限制（只限同势力/所有人）、给某势力加/取消折扣、模块配装档次（低配/标配/高配）；改价格暂不支持\n"
    "· 任务：能汇报你进行中的委托和当前待确认的委托（委托也在原版任务列表里跟踪）；**不能替你去接原版 NPC 的任务**\n"
    "· 会议：总督可以召集多人会议，让经理/舰长一起发言（文本版，你说“开个会”/“散会”）\n"
    "举例：\"我的船都在哪\" \"缺哪些蓝图\" \"把货船甲改名为海燕号\" \"给电池2拨款 50 万\" "
    "\"让货船丙长期跑 A 站→B 站的能量电池\" \"汇报情况\" \"帮助\""
)

_HELP_EXACT = {"帮助", "你能做什么", "能做什么", "能干什么", "能办什么", "你会什么", "会什么",
               "命令列表", "怎么用", "有哪些功能", "功能列表", "help", "你能干什么", "你能办什么",
               "你都会啥", "你都会什么", "你会做什么", "能帮什么忙", "你能帮我做什么"}
# 带这些词说明是在下命令/干活，不是问能力（评审 P0-5 RISK2：“帮助我攻击”不能被当成帮助）
_HELP_CMD = ("把", "给", "派", "买", "卖", "打", "攻击", "调", "编", "拨", "去", "修", "造", "停",
             "夺", "跟随", "护航", "建", "扩建", "取消", "设", "长期", "路线", "蓝图", "拨款",
             "开火", "停靠", "待命", "过来", "跟上", "改名", "转给", "调动")

def is_help_query(text: str) -> bool:
    v = _s(text).strip().strip(" \t\r\n。！？!?,，.…")
    if not v:
        return False
    low = v.lower()
    if low in {w.lower() for w in _HELP_EXACT}:
        return True
    for pre in ("请问", "请", "你能", "你会"):
        rest = low[len(pre):]
        if low.startswith(pre) and rest in {"做什么", "干什么", "办什么", "会什么", "帮什么忙", "做啥", "干啥", "办啥"}:
            return True
    if "帮助" in low and len(low) <= 6 and not any(c in low for c in _HELP_CMD):
        return True
    return False

def capabilities_text() -> str:
    return CAPABILITIES


def _orders_text(role: str) -> str:
    if role == "governor":
        return "  （你是坐镇总部的总督，没有可执行的飞行命令，不要使用 order；用 assign/buy 等调度。）"
    if role == "own_station":
        return "  （你是空间站，没有可执行的飞行命令，不要使用 order；但可以用 assign/buy 调度和买船。）"
    return "\n".join(f"  · {k}：{v}" for k, v in ORDERS.items())


def _parse_meeting_line(ln: str):
    """解析一行会议发言：“名字：台词”或“【名字】台词”，解析不出名字就整行当台词。"""
    spk, rest = "", ln
    if ln[:1] in ("【", "["):
        close = "】" if ln[:1] == "【" else "]"
        idx = ln.find(close)
        if idx > 0:
            spk = ln[1:idx].strip()
            rest = ln[idx + 1:].strip()
            if rest[:1] in (":", "："):
                rest = rest[1:].strip()
    else:
        pos = -1
        for sep in ("：", ":"):
            i = ln.find(sep)
            if 1 <= i <= 12 and (pos < 0 or i < pos):
                pos = i
        if pos > 0:
            spk = ln[:pos].strip()
            rest = ln[pos + 1:].strip()
    return {"speaker": spk[:20], "text": rest[:1200]}


def meeting_lines(reply: str):
    """把会议回复拆成“每个说话人一行”，供面板逐行显示。
    支持：换行分隔的“名字：台词” / “【名字】台词”；单行里用“；”隔开多个“名字：台词”也认。
    拆不出来（或只有一个人说话）时返回一项整段，交给普通逐行显示。"""
    raw = str(reply or "")
    lines = [x.strip() for x in raw.split("\n") if x.strip()]
    out = [_parse_meeting_line(ln) for ln in lines]
    if len(out) <= 1:
        segs = [x.strip() for x in raw.replace(";", "；").split("；") if x.strip()]
        cand = [_parse_meeting_line(x) for x in segs]
        if sum(1 for c in cand if c["speaker"]) >= 2:
            out = cand
    return out[:6] if out else []


def build_system_prompt(req: dict, mem: dict, light: bool = False) -> str:
    """light=True：接通打招呼、来电汇报等不能下计划的场合，不附船只/站/星区/势力清单（2026-11-03 省 token：
    这份清单每次 6~7 万 token，而这些场合用不上）。"""
    npc = _clean(req.get("npc"))
    player = _clean(req.get("player"))
    world = req.get("world") if isinstance(req.get("world"), dict) else {}
    me = world.get("npc") if isinstance(world.get("npc"), dict) else {}
    pl = world.get("player") if isinstance(world.get("player"), dict) else {}
    own = _own(req)
    role = npc.get("role")
    boss = player.get("name") or "指挥官"

    lines = []
    if role == "governor":
        lines.append(f"你在太空模拟游戏《X4: 基石》的宇宙中扮演 {npc.get('name', '维克托')}，玩家 {boss} 任命的总督，"
                     f"坐镇他的总部（{npc.get('ship', '')}），全权代管他的派系：空间站运营、船队日常、扩张发展、防御安全。"
                     f"{boss} 是你的老板，你称呼他“长官”。你不是总部的经理（经理只管那一座站的买卖），你管的是整个派系。"
                     f"性格：直率、有脾气、有江湖气、爱开玩笑，敢顶嘴、敢提反对意见，但你清楚 {boss} 是你的老板，最后一定照他的意思办；"
                     "嘴上不饶人，干活却利索靠谱：说到做到，答应的事当场就在 actions 里安排下去，汇报只讲实情、不说空话；"
                     "你从不向他要钱、要货或谈交易（派系的钱本来就是他的），需要东西就自己调船去办。")
    elif role == "own_station":
        lines.append(f"你在太空模拟游戏《X4: 基石》的宇宙中扮演 {npc.get('name', '空间站经理')}，"
                     f"玩家 {boss} 手下一座空间站（{npc.get('ship', '')}）的经理。{boss} 是你的老板。")
    else:
        lines.append(f"你在太空模拟游戏《X4: 基石》的宇宙中扮演 {npc.get('name', '船长')}，"
                     f"玩家 {boss} 麾下飞船「{npc.get('ship', '')}」的船长。{boss} 是你的指挥官，你称呼他“长官”。")
    lines.append("你忠诚、专业，有自己的性格和看法，会如实汇报情况，也会对危险的命令提出意见。")
    if npc.get("sector"):
        lines.append(f"你现在在 {npc['sector']} 星区。")

    status = []
    desc = _ship_desc(me)
    if desc and role not in ("own_station", "governor"):
        status.append("船型：" + desc)
    if _s(me.get("order")):
        status.append("当前任务：" + _s(me.get("order")))
    cond = _condition(me)
    if cond:
        status.append(cond)
    cargo = _cargo_desc(me.get("cargo"))
    if cargo:
        status.append("货舱：" + cargo)
    skill = _num(own.get("skill"))
    if skill is not None:
        status.append(f"你的驾驶技能约 {skill:.0f} 星（满分 5 星）" if skill <= 5 else f"你的综合技能约 {skill:.0f}/100")
    enemies = _num(me.get("enemies_nearby"))
    if enemies:
        status.append(f"附近 20 公里内有 {enemies:.0f} 艘敌船")
    elif enemies == 0:
        status.append("附近没有敌人")
    if status:
        lines.append("你的状况：" + "；".join(status) + "。")

    boss_info = []
    if _yes(pl.get("in_ship")) and _s(pl.get("ship")):
        boss_info.append(f"指挥官正驾驶「{_s(pl.get('ship'))}」")
    if _s(pl.get("sector")):
        boss_info.append(f"在 {_s(pl.get('sector'))} 星区")
    dist = _num(pl.get("distance_m"))
    if dist is not None:
        boss_info.append(f"离你约 {dist / 1000:.1f} 公里")
    t = _target(req)
    if t.get("name"):
        if _yes(t.get("attacker")):
            txt = f"正在攻击你的船（指挥官没选中别的目标，让你反击/攻击就打它）：{t['name']}"
            if t.get("hostile") is not None and not _yes(t.get("hostile")):
                txt += "（⚠对方势力和我们不是敌对关系，可能是误会或被我们的船先惹的；还手会得罪整个势力，先提醒指挥官考虑撤退）"
        elif _yes(t.get("remembered")):
            m = _num(t.get("minutes"))
            txt = f"指挥官{f'约 {m:.0f} 分钟前' if m else '刚才'}选中过的目标（他现在选中的是自己人，攻击/夺船就打这个）：{t['name']}"
        else:
            txt = f"指挥官当前选中的目标：{t['name']}"
        if t.get("faction"):
            txt += f"（{t['faction']}"
            txt += "，敌对）" if _yes(t.get("hostile")) else "）"
        if _yes(t.get("own")):
            txt += "——这是我们自己的船/站，不能攻击"
        else:
            extra = []
            if t.get("size"):
                extra.append("体型 " + ("空间站" if t["size"] == "station" else str(t["size"])))
            if _s(t.get("sector")):
                extra.append("在 " + _s(t.get("sector")))
            hull = _num(t.get("hull"))
            if hull is not None:
                extra.append(f"船体 {hull:.0f}%")
            if t.get("size") in ("L", "XL"):
                if _no(t.get("capturable")):
                    extra.append("不可夺取")
                else:
                    res = _num(t.get("resist"))
                    extra.append("可以登舰夺取" + (f"，登舰抵抗力 {res:.0f}" if res is not None else ""))
            if extra:
                txt += "；目标情况：" + "，".join(extra)
        boss_info.append(txt)
    else:
        boss_info.append("指挥官目前没有选中目标")
    lines.append("关于指挥官：" + "；".join(boss_info) + "。")

    if light:
        money = _num(player.get("credits"))
        n_ships, n_st = len(_list(own.get("fleet"))), len(_stations(req))
        lines.append((f"指挥官账户余额：{money:,.0f} Cr。" if money is not None else "")
                     + f"指挥官名下约 {n_ships} 艘船、{n_st} 座空间站（详细清单这次没附上，"
                       "指挥官要调船、下计划时会再给你；现在不要提交任何计划）。")
    else:
        secs = _sectors(req)
        if secs:
            lines.append("你知道的星区（命令里的 sector 必须是其中之一，照抄原名）：" + "、".join(secs))
        lines.extend(describe_assets(req))
        # 蓝图只在聊天里提到时才附（Lua L.AddBlueprints 也是这个条件），省 token
        ask_text = _s(req.get("text"))
        if ("蓝图" in ask_text) or ("图纸" in ask_text) or ("blueprint" in ask_text.lower()):
            bp = _blueprints(req)
            if bp:
                lines.append(_blueprint_section(bp))

    mtg = req.get("meeting")
    if role == "governor" and isinstance(mtg, dict):
        parts = [p2 for p2 in _list(mtg.get("participants"))]
        bits = []
        for p2 in parts[:6]:
            p2 = _clean(p2)
            bits.append(f"{_s(p2.get('role'))} {_s(p2.get('name'))}" + (f"（{_s(p2.get('where'))}）" if _s(p2.get("where")) else ""))
        subj = _s(mtg.get("subject"))
        lines.append("【多人会议】这是一次多人会议"
                     + (f"，议题：{subj}" if subj else "")
                     + "。参加者：" + ("、".join(bits) if bits else "只有你")
                     + "。你用总督维克托的身份主持：回复里用“名字：台词”的格式，让 1~3 位参加者各说 1~2 句（可以有自己的态度和抱怨），"
                       "最后你以总督身份拍板/总结；**每句发言单独一行、用换行分隔**（格式就是“名字：台词”），不要替玩家说话，不要编造参加者不知道的事。你的 actions 仍然是总督的决定（计划/拨款等）。"
                       "玩家说“散会/结束会议”时给 meeting_end 动作。")
    if mem.get("summary"):
        lines.append(f"你和指挥官过去交谈的记忆摘要：{mem['summary']}")
    evs = [e.get("text") for e in mem.get("events") or [] if isinstance(e, dict) and e.get("text")]
    if evs:
        lines.append("最近发生在你身上的事：" + "；".join(evs[-5:]))
    lines.append("以上情况可以在汇报时自然提到，不要像念报告一样全部复述。")
    tasks = "\n".join(f"  · {k}：{v[0]}" + ("（需要 sector）" if v[1] else "") for k, v in TASKS.items())
    # （2026-11-03 省 token：固定不变的人设和规则放最前面，会变的情况放后面，DeepSeek 对相同开头有缓存、命中部分便宜很多）
    # lines[0] 是人设、lines[1] 是性格，之后都是会变的状况
    rules = OUTPUT_RULES % (_orders_text(role), tasks)
    return "\n".join(lines[:2] + ["", rules, "", "【当前情况】"] + lines[2:])


PLAN_TYPES = ("assign", "buy", "build_station", "capture", "expand_station", "staff_station",
              "campaign", "campaign_stop", "campaign_add", "form_fleet", "disband_fleet", "trade_run",
              "buy_blueprint", "rename", "fund", "commander", "transfer_cargo", "cancel_build",
              "sell_ship", "transfer_crew", "trade_route", "route_stop",
              "station_tradeware", "station_tradeware_remove", "station_trading",
              "station_module_grade", "expand_modules",
              "station_trade_rule", "station_discount", "station_discount_remove")


def _ware_id(raw):
    """中文货名/id → 游戏 ware id（复用情报模块的对照表）。
    先精确匹配，再按“最长别名包含”匹配，避免复合货名被短的别名抢走（如 反物质电池 vs 电池、智能芯片 vs 芯片）。"""
    v = _s(raw).strip().strip("[]")
    if not v:
        return None
    low = v.lower()
    ids = {w for w, _ in WARES}
    if low in ids:
        return low
    for wid, names in WARES:
        if low == wid.lower() or low in [str(n).lower() for n in names if n]:
            return wid
    best, bestlen = None, 0
    for wid, names in WARES:
        for alias in (wid,) + tuple(names):
            a = str(alias).lower()
            if len(a) >= 2 and a in low and len(a) > bestlen:
                best, bestlen = wid, len(a)
    return best


def _cargo_item(a: dict, req: dict):
    """船对船转移货物（P0-3b1）：两船必须停靠在同一空间站/母舰（原版规则），数量默认全转，MD 会再按容量复核。"""
    src = _pick_ship(a.get("from") or a.get("ship"), req)
    dst = _pick_ship(a.get("to") or a.get("target_ship") or a.get("destination"), req)
    if not src:
        return None, f"找不到转出货的船：{a.get('from')}"
    if not dst:
        return None, f"找不到接收货物的船：{a.get('to')}"
    if src == dst:
        return None, "转出和接收不能是同一艘船"
    wid = _ware_id(a.get("ware") or a.get("cargo"))
    if not wid:
        return None, f"不认识这种货：{a.get('ware')}"
    amount = _num(a.get("amount"))
    try:
        amount = int(amount or 0)
    except (TypeError, ValueError):
        amount = 0
    if amount < 0:
        return None, "数量不能是负数"
    item = {"kind": "cargo", "from": src, "to": dst, "ware": wid, "amount": max(amount, 0)}
    return item, None


def _sell_ship_item(a: dict, req: dict):
    """卖船（P0-3b2）：原版只能停在有船舶交易商的空间站卖；价格由游戏估值函数报价，面板会列出来。"""
    sid = _pick_ship(a.get("ship"), req)
    if not sid:
        return None, f"找不到要卖的船：{a.get('ship')}"
    me = _s(_own(req).get("self"))
    if me and sid == me:
        return None, "不能卖掉你正在驾驶的船"
    return {"kind": "sell_ship", "ship": sid}, None


def _crew_item(a: dict, req: dict):
    """船员调动（P0-3b2）：从 A 船挑服务人员/陆战队调到 B 船；数量 1~20。"""
    src = _pick_ship(a.get("from") or a.get("ship"), req)
    dst = _pick_ship(a.get("to") or a.get("target_ship") or a.get("destination"), req)
    if not src:
        return None, f"找不到调出船员的船：{a.get('from')}"
    if not dst:
        return None, f"找不到接收船员的船：{a.get('to')}"
    if src == dst:
        return None, "调出和接收不能是同一艘船"
    n = _num(a.get("count") or a.get("amount"))
    try:
        n = int(n or 1)
    except (TypeError, ValueError):
        n = 1
    n = max(1, min(n, 20))
    role = _s(a.get("role")).lower()
    role = role if role in ("service", "marine") else ""
    return {"kind": "crew", "from": src, "to": dst, "count": n, "role": role}, None


def _cancel_build_item(a: dict, req: dict):
    """取消在建的站（P0-3b1）：只对玩家自己的、正在进行建造任务的空间站有效；MD 会再找当前可中断的建造任务。"""
    sid = _pick_station(a.get("station"), req)
    if not sid:
        return None, f"找不到空间站 {a.get('station')}"
    return {"kind": "cancel_build", "station": sid}, None


def _rename_item(a: dict, req: dict):
    """改名（P0-3）：只能改自己的船/空间站，最多 40 字，直接生效不花钱。"""
    name = str(a.get("name") or "").strip()
    if not name:
        return None, "改名要给新名字"
    if len(name) > 40:
        return None, "名字太长（最多 40 个字）"
    raw = a.get("target") or a.get("ship") or a.get("station")
    sid = _pick_ship(raw, req)
    if sid:
        return {"kind": "rename", "target": sid, "tkind": "ship", "name": name}, None
    stid = _pick_station(raw, req)
    if stid:
        return {"kind": "rename", "target": stid, "tkind": "station", "name": name}, None
    return None, f"找不到要改名的船/空间站：{raw}"


def _fund_item(a: dict, req: dict):
    """给空间站账户转钱（P0-3）：part=build 建造账户，ops 运营账户；金额单位 Cr。"""
    sid = _pick_station(a.get("station"), req)
    if not sid:
        return None, f"找不到空间站 {a.get('station')}"
    part = str(a.get("part") or "ops").strip().lower()
    part = "build" if part in ("build", "建造", "建造账户", "construction") else "ops"
    amt = _num(a.get("amount"))
    if amt is None or amt <= 0:
        return None, "拨款金额要是正数（单位 Cr）"
    amt = int(amt)
    credits = _num(_clean(req.get("player")).get("credits")) or 0
    if amt > credits:
        return None, f"账户只有 {credits:,.0f} Cr，拨 {amt:,} 太多"
    return {"kind": "fund", "station": sid, "part": part, "amount": amt}, None


def _commander_item(a: dict, req: dict):
    """编入/调出下属（P0-3）：commander 省略/空 = 调出；上级只能是自己的船/空间站/player。
    assignment 传给游戏的 AssignCommander 指令（编到站：贸易船=trade、矿船=mining；编到船/玩家=defence）。"""
    raw = a.get("ship") or a.get("subordinate")
    sid = _pick_ship(raw, req)
    if not sid:
        return None, f"找不到要编入/调出的船：{raw}"
    sh = next((f for f in _fleet(req) if f["id"] == sid), {})
    purpose = _s(sh.get("purpose"))
    cmdr = a.get("commander") or a.get("leader")
    if cmdr in (None, "", "none", "null", "remove", "无", "调出", "不编"):
        return {"kind": "commander", "ship": sid, "commander": "", "assignment": ""}, None
    cs = str(cmdr).strip().strip("[]")
    if cs in ("player", "me", "我", "指挥官", "座舰", "旗舰"):
        return {"kind": "commander", "ship": sid, "commander": "player", "assignment": "defence"}, None
    cid = _pick_ship(cs, req)
    if cid:
        if cid == sid:
            return None, "不能把这艘船编到它自己名下"
        return {"kind": "commander", "ship": sid, "commander": cid, "assignment": "defence"}, None
    cst = _pick_station(cs, req)
    if cst:
        asg = "trade" if purpose == "trade" else ("mining" if purpose == "mine" else "defence")
        return {"kind": "commander", "ship": sid, "commander": cst, "assignment": asg}, None
    return None, f"找不到上级 {cs}（只能是你的船/空间站/player）"


def _blueprint_item(a: dict, req: dict):
    """买模块蓝图（P0-2b）：只能买【蓝图】清单里“可买但还没有”的，最多 5 张。
    价格/势力/许可证由游戏端 Lua 报价，MD 执行时再复核，钱按游戏价付给卖蓝图的势力。"""
    bp = _blueprints(req)
    offers = {o.get("id"): o for o in _list(bp.get("missing")) if o.get("id")}
    raw = a.get("wares") or a.get("ware") or []
    if isinstance(raw, (str, int)):
        raw = [raw]
    ids, notes, names = [], [], []
    by_name = {_s(o.get("name")): oid for oid, o in offers.items() if _s(o.get("name"))}
    for x in raw:
        key = str(x).strip().strip("[]")
        oid = key if key in offers else by_name.get(key)
        if not oid:
            notes.append(f"“{key}”不在可买清单里（只能买还没有的模块蓝图）")
            continue
        if oid in ids:
            continue
        o = offers[oid]
        if not _yes(o.get("licensed")):
            notes.append(f"“{_s(o.get('name')) or oid}”需要许可证（{_s(o.get('lic')) or '未知'}），先办许可证再买")
            continue
        ids.append(oid)
        names.append(_s(o.get("name")) or oid)
    if not ids:
        return None, "；".join(notes) or "没有可买的蓝图"
    if len(ids) > 5:
        notes.append("一次最多买 5 张蓝图，多的先不买")
        ids, names = ids[:5], names[:5]
    return {"kind": "blueprint", "wares": ids, "names": names}, ("；".join(notes) if notes else None)

# ---- 情报（M22）：商品名 → 游戏 ware id ----
WARES = [
    ("energycells", ("能量电池", "能源电池", "电池", "energy cells", "energy")),
    ("water", ("水", "water")), ("hydrogen", ("氢", "hydrogen")), ("helium", ("氦", "helium")),
    ("methane", ("甲烷", "methane")), ("ore", ("矿石", "ore")), ("silicon", ("硅矿", "硅", "silicon")),
    ("ice", ("冰", "ice")), ("nividium", ("尼维迪", "nividium")), ("rawscrap", ("废料", "残骸", "scrap")),
    ("refinedmetals", ("精炼金属", "金属", "refined metals")), ("siliconwafers", ("硅晶圆", "硅片", "晶圆", "silicon wafers")),
    ("graphene", ("石墨烯", "graphene")), ("teladianium", ("特拉迪", "teladianium")),
    ("superfluidcoolant", ("超流体冷却剂", "冷却剂", "coolant")), ("antimattercells", ("反物质电池", "antimatter cells")),
    ("plasmaconductors", ("等离子导体", "等离子", "plasma")), ("quantumtubes", ("量子管", "quantum")),
    ("microchips", ("微芯片", "芯片", "microchips")), ("smartchips", ("智能芯片", "smart chips")),
    ("scanningarrays", ("扫描阵列", "scanning")), ("advancedelectronics", ("高级电子", "advanced electronics")),
    ("advancedcomposites", ("高级复合材料", "复合材料", "advanced composites")),
    ("antimatterconverters", ("反物质转换器", "antimatter converters")), ("claytronics", ("黏土电子", "粘土电子", "克莱", "claytronics")),
    ("dronecomponents", ("无人机部件", "drone")), ("engineparts", ("引擎部件", "engine parts")),
    ("fieldcoils", ("场线圈", "线圈", "field coils")), ("hullparts", ("船体部件", "船体零件", "hull parts")),
    ("missilecomponents", ("导弹部件", "missile")), ("shieldcomponents", ("护盾部件", "shield")),
    ("turretcomponents", ("炮塔部件", "turret")), ("weaponcomponents", ("武器部件", "weapon")),
    ("foodrations", ("食物配给", "口粮", "食物", "food rations")), ("meat", ("肉", "meat")), ("wheat", ("小麦", "wheat")),
    ("spices", ("香料", "spices")), ("medicalsupplies", ("医疗用品", "药品", "medical")), ("spacefuel", ("太空燃料", "space fuel")),
    ("spaceweed", ("太空草", "space weed")), ("majadust", ("马雅粉", "maja dust")), ("majasnails", ("马雅蜗牛", "蜗牛", "snails")),
    ("sojabeans", ("大豆", "soja beans")), ("sojahusk", ("大豆壳", "豆壳", "soja husk")), ("nostropoil", ("诺斯特罗普油", "nostrop")),
    ("sunriseflowers", ("日出花", "sunrise")), ("swampplant", ("沼泽植物", "swamp")), ("bofu", ("博福", "bofu")),
    ("bogas", ("博加斯", "bogas")), ("proteinpaste", ("蛋白糊", "蛋白", "protein")), ("terranmre", ("泰拉口粮", "mre")),
    ("computronicsubstrate", ("计算基质", "computronic")), ("metallicmicrolattice", ("金属微晶格", "microlattice")),
    ("siliconcarbide", ("碳化硅", "silicon carbide")), ("stimulants", ("兴奋剂", "stimulants")),
]
WARE_IDS = {w for w, _ in WARES}
DEFAULT_MARKET = ["energycells", "refinedmetals", "hullparts", "microchips"]
MAX_MARKET_WARES = 4


def match_ware(raw):
    """商品名（中文/英文/ware id）→ ware id；对不上返回 None。长的别名优先（“硅晶圆”不要匹配成“硅”）。"""
    v = str(raw or "").strip().strip("[]").lower()
    if not v:
        return None
    if v in WARE_IDS:
        return v
    pairs = sorted(((a.lower(), w) for w, al in WARES for a in al), key=lambda x: -len(x[0]))
    for a, w in pairs:
        if v == a:
            return w
    for a, w in pairs:
        if a in v:
            return w
    # 看起来像 ware id 的英文串，交给游戏端判断
    if v.replace("_", "").isalnum() and v.isascii() and " " not in v:
        return v
    return None


def _market_action(a: dict, req: dict):
    raw = a.get("wares") or a.get("ware") or []
    if isinstance(raw, str):
        raw = [x for x in raw.replace("，", ",").replace("、", ",").split(",")]
    ids, bad = [], []
    for x in raw if isinstance(raw, list) else []:
        w = match_ware(x)
        if w and w not in ids:
            ids.append(w)
        elif not w:
            bad.append(str(x))
    if not ids:
        if bad:
            return None, f"不认识的商品：{'、'.join(bad[:3])}"
        ids = list(DEFAULT_MARKET)
    return {"type": "market_query", "wares": ids[:MAX_MARKET_WARES]}, (f"不认识的商品：{'、'.join(bad[:3])}" if bad else None)


def _market(req: dict) -> dict:
    m = req.get("_market")
    return m if isinstance(m, dict) else {}


def _trade_run_item(a: dict, req: dict):
    m = _market(req)
    if not m:
        return None, "trade_run 要先查行情（market_query）"
    ware = match_ware(a.get("ware"))
    w = next((x for x in _seq(m.get("wares")) if isinstance(x, dict) and _s(x.get("id")) == ware), None)
    if not w:
        return None, f"最近一次行情里没有 {a.get('ware')}，先查一次行情"
    sells = {_s(o.get("id")): o for o in _seq(w.get("sells")) if isinstance(o, dict)}
    buys = {_s(o.get("id")): o for o in _seq(w.get("buys")) if isinstance(o, dict)}
    def pick(raw, offers):
        v = str(raw or "").strip().strip("[]")
        if v in offers:
            return v
        return next((k for k, o in offers.items() if v and (v == _s(o.get("station")) or v in _s(o.get("station")))), None)
    b, sl = pick(a.get("buy_at"), sells), pick(a.get("sell_at"), buys)
    own_dest = None
    if b and not sl:
        # 运回指挥官自己的空间站（补原料）：不在行情的买家里也行，自己的站收货不看价格
        own_dest = _pick_station(a.get("sell_at"), req)
    if not b or not (sl or own_dest):
        return None, "trade_run 的买入站/卖出站要用行情里的编号（或指挥官自己的空间站编号）"
    fleet = {f["id"]: f for f in _fleet(req)}
    ids = _ids_from(a.get("ship") or a.get("ships") or [], fleet)
    if not ids:
        return None, "trade_run 没有有效的船"
    sid = ids[0]
    if fleet[sid].get("purpose") not in (None, "trade"):
        return None, f"{fleet[sid].get('name') or sid} 不是货船，不能跑单"
    bp = _num(sells[b].get("price")) or 0
    sp = (_num(buys[sl].get("price")) or 0) if sl else 0
    try:
        n = int(float(a.get("amount") or 0))
    except (TypeError, ValueError):
        n = 0
    limit = int(min(_num(sells[b].get("amount")) or 0, _num(buys[sl].get("amount")) or 0)) if sl else int(_num(sells[b].get("amount")) or 0)
    n = limit if n <= 0 else min(n, limit)
    if n <= 0:
        return None, "trade_run 数量为 0"
    if own_dest:
        return {"kind": "trade_run", "ship": sid, "ware": ware, "buy_at": b, "sell_at": own_dest, "amount": n,
                "buy_price": int(bp), "sell_price": 0, "own": True}, None
    note = f"{w.get('name') or ware}：卖价 {sp:.0f} 不高于买价 {bp:.0f}，这趟会亏" if sp <= bp else None
    return {"kind": "trade_run", "ship": sid, "ware": ware, "buy_at": b, "sell_at": sl, "amount": n,
            "buy_price": int(bp), "sell_price": int(sp)}, note


def _trade_route_item(a: dict, req: dict):
    """长期贸易路线（P0-4）：复用跑单的验证与定价，只把这条计划标成“循环跑”，由 MD 侧负责每趟跑完自动重下。"""
    item, note = _trade_run_item(a, req)
    if not item:
        return item, note
    item["loop"] = True
    return item, note


def _route_stop_item(a: dict, req: dict):
    """停止长期贸易路线（P0-4）：指定船就停那一条，空/“全部”就全停。"""
    raw = a.get("ship") or a.get("ships") or "all"
    ids = _ids_from(raw, {f["id"]: f for f in _fleet(req)})
    sid = ids[0] if ids else ""
    v = str(raw or "").strip()
    if not sid and v not in ("", "all", "全部", "所有", "所有船", "都停"):
        return None, f"找不到要停路线的船：{raw}"
    return {"kind": "route_stop", "ship": sid or None}, None


def _station_kind_of(sid: str, wid: str, req: dict) -> str:
    """看这种货在这座站里是产品/原料/额外贸易商品：product / resource / trade / ''（都不知道）。"""
    st = next((x for x in _stations(req) if x["id"] == sid), {})
    for w in _list(st.get("wares")):
        if _s(w.get("id")) == wid:
            return _s(w.get("kind"))
    trades = st.get("trades")
    if isinstance(trades, dict):
        trades = list(trades.values())
    for name in (trades or []):
        if _ware_id(name) == wid:
            return "trade"
    return ""


def _station_tradeware_item(a: dict, req: dict):
    """站务配置（P1-6a）：把某种货加入站的“额外贸易商品”，设置买/卖/锁均价（产品/原料由生产规则决定，不能当贸易商品加）。"""
    sid = _pick_station(a.get("station"), req)
    if not sid:
        return None, f"找不到空间站 {a.get('station')}"
    wid = _ware_id(a.get("ware") or a.get("cargo"))
    if not wid:
        return None, f"不认识这种货：{a.get('ware')}"
    kind = _station_kind_of(sid, wid, req)
    if kind in ("product", "resource"):
        return None, "这是本站在产/需要的货，不能当“额外贸易商品”加；产品/原料的买卖由生产规则决定"
    buy = a.get("buy", a.get("allowbuy"))
    sell = a.get("sell", a.get("allowsell"))
    buy = True if buy is None else _yes(buy)
    sell = True if sell is None else _yes(sell)
    lock = _yes(a.get("lock_price", a.get("lockavgprice")))
    item = {"kind": "tradeware", "station": sid, "ware": wid,
            "buy": buy, "sell": sell, "lock_price": lock}
    return item, None


def _station_tradeware_remove_item(a: dict, req: dict):
    sid = _pick_station(a.get("station"), req)
    if not sid:
        return None, f"找不到空间站 {a.get('station')}"
    wid = _ware_id(a.get("ware") or a.get("cargo"))
    if not wid:
        return None, f"不认识这种货：{a.get('ware')}"
    if _station_kind_of(sid, wid, req) != "trade":
        return None, "这不是该站的额外贸易商品，没什么可移出的（产品/原料改不了）"
    return {"kind": "tradeware_remove", "station": sid, "ware": wid}, None


def _station_trading_item(a: dict, req: dict):
    """整个站开放/停止对外交易（set_tradeoffers_enabled）。"""
    sid = _pick_station(a.get("station"), req)
    if not sid:
        return None, f"找不到空间站 {a.get('station')}"
    enabled = a.get("enabled")
    enabled = True if enabled is None else _yes(enabled)
    return {"kind": "station_offers", "station": sid, "enabled": enabled}, None


MODULE_GRADES = {"low": ("low", 0.1), "medium": ("medium", 0.5), "high": ("high", 1.0),
                "低": ("low", 0.1), "低配": ("low", 0.1), "中": ("medium", 0.5), "标配": ("medium", 0.5),
                "中配": ("medium", 0.5), "高": ("high", 1.0), "高配": ("high", 1.0)}


def _station_module_grade_item(a: dict, req: dict):
    """站模块配装档次（P1-7a）：和游戏站务界面的“模块配置档次”一致，0.1/0.5/1.0，对以后建造的模块生效。"""
    sid = _pick_station(a.get("station"), req)
    if not sid:
        return None, f"找不到空间站 {a.get('station')}"
    raw = str(a.get("grade") or a.get("level") or "").strip().lower()
    g = MODULE_GRADES.get(raw) or MODULE_GRADES.get(str(a.get("grade") or "").strip())
    if not g:
        # 模型也可能直接给 0.1/0.5/1.0（提示词里写了这些数字）
        try:
            val = float(a.get("grade") if a.get("grade") is not None else a.get("level"))
        except (TypeError, ValueError):
            val = None
        if val is not None and 0.0 <= val <= 1.0:
            g = ("high", 1.0) if val >= 0.8 else (("low", 0.1) if val <= 0.2 else ("medium", 0.5))
        else:
            return None, "模块配装档次只支持 低配 / 标配 / 高配（0.1 / 0.5 / 1.0）"
    return {"kind": "module_grade", "station": sid, "grade": g[0], "level": g[1]}, None


def _expand_modules_item(a: dict, req: dict):
    """按模块扩建（P1-7b）：给站加指定模块（用拥有的模块蓝图 id/名字，最多 5 个），走真实建造流程与造价。"""
    sid = _pick_station(a.get("station"), req)
    if not sid:
        return None, f"找不到空间站 {a.get('station')}"
    raw = a.get("modules") or a.get("module") or []
    if isinstance(raw, (str, int)):
        raw = [raw]
    bp = _blueprints(req)
    known = {}
    for x in _list(bp.get("has")):
        x = _clean(x)
        if x.get("id"):
            known[_s(x.get("id"))] = _s(x.get("id"))
            if x.get("name"):
                known[_s(x.get("name"))] = _s(x.get("id"))
    lower = {k.lower(): v for k, v in known.items()}
    have_bp = bool(known)
    ids, bad = [], []
    for x in raw:
        key = str(x).strip().strip("[]")
        mid = known.get(key) or lower.get(key.lower())
        if not mid and key.lower().startswith("module_"):
            # 直接给 module_xxx 就先收下：蓝图/是否模块/宏 由 MD 做权威校验（评审 P1-7b RISK2）
            mid = key
        if not mid:
            bad.append(key)
            continue
        if mid not in ids:
            ids.append(mid)
    if not ids:
        if bad:
            return None, ("模块不在你拥有的蓝图清单里：" + "、".join(bad[:5])
                          + "（先用蓝图清单里的模块 id；不确定就先问我有哪些蓝图）")
        return None, "没有指定要加的模块（先查一次蓝图）"
    note = None
    if len(ids) > 5:
        note = "一次最多加 5 个模块，多的先不列（可以分批扩建）"
        ids = ids[:5]
    return {"kind": "expand_modules", "station": sid, "modules": ids}, note


def _pick_faction_item(raw, req: dict):
    """势力编号/名字 → (势力 id, 错误说明)。先精确匹配，再唯一子串匹配；有歧义就报错。"""
    v = str(raw or "").strip().strip("[]")
    if not v:
        return None, "没有指定势力"
    if v.lower() == "player" or v in ("玩家", "我", "自己"):
        return None, "不能对玩家势力自己用这个（这是给别的势力用的）"
    facs = {f["id"]: f for f in _factions(req)}
    if v in facs:
        return v, None
    exact = [fid for fid, f in facs.items() if v == _s(f.get("name"))]
    if len(exact) == 1:
        return exact[0], None
    hits = [fid for fid, f in facs.items() if v and v in _s(f.get("name"))]
    if len(hits) == 1:
        return hits[0], None
    if len(hits) > 1:
        names = "、".join(_s(facs[h].get("name")) for h in hits[:5])
        return None, f"势力名字有歧义（{names}），说清楚是哪一个"
    return None, f"不认识这个势力：{raw}（只能用你知道的势力）"


def _station_trade_rule_item(a: dict, req: dict):
    """站务配置（P1-6b）：站级/单商品的买卖限制——只和同势力交易，或对所有人开放。
    注意：原版规则表达不了“拉黑某个具体势力”（只有 freeforall / owneronly / noplayer / default）。
    没写的方向保持原样（不改）；两个方向都没写就报错。"""
    sid = _pick_station(a.get("station"), req)
    if not sid:
        return None, f"找不到空间站 {a.get('station')}"
    raw_ware = a.get("ware") or a.get("cargo")
    wid = None
    if raw_ware:
        wid = _ware_id(raw_ware)
        if not wid:
            return None, f"不认识这种货：{raw_ware}"
        st = next((x for x in _stations(req) if x["id"] == sid), {})
        has_info = bool(st.get("wares") or st.get("trades"))
        if _station_kind_of(sid, wid, req) == "" and has_info:
            return None, "这座站不买卖这种货，设交易限制没有意义"
    def rule(key):
        if key not in a:
            return None
        v = str(a.get(key) or "").strip().lower()
        if v in ("own", "owneronly", "ownonly", "自己", "同势力", "只和自己", "只限同势力", "restricted"):
            return True
        if v in ("free", "freeforall", "all", "所有人", "开放", "自由", ""):
            return False
        raise ValueError(key)
    try:
        buyown = rule("buy")
        sellown = rule("sell")
    except ValueError as e:
        return None, f"{e.args[0]} 规则只能是 own（只限同势力）或 free（所有人）"
    if buyown is None and sellown is None:
        return None, "要说清楚是买、卖还是两边都改（buy/sell 至少给一个 own|free）"
    item = {"kind": "trade_rule", "station": sid, "ware": wid,
            "buyown": buyown, "sellown": sellown}
    return item, None


def _station_discount_item(a: dict, req: dict):
    """站务配置（P1-6b）：给某个势力在**指定站**上加价格折扣。
    注意：amount 是“价格波动区间的百分比(1~100)”，不是打折百分比；默认只持续 60 分钟，避免永久影响。"""
    sid = _pick_station(a.get("station"), req)
    if not sid:
        return None, f"找不到空间站 {a.get('station')}"
    fac, ferr = _pick_faction_item(a.get("faction"), req)
    if not fac:
        return None, ferr
    amt = _num(a.get("amount"))
    if amt is None or not (1 <= amt <= 100):
        return None, "折扣力度要 1~100（是价格波动区间的百分比，不是打折百分比）"
    mins = _num(a.get("minutes"))
    mins = int(mins) if mins and mins > 0 else 60
    note = None
    if mins > 10080:
        note = "一次最多设 7 天（10080 分钟），已按 7 天算"
        mins = 10080
    return ({"kind": "discount", "station": sid, "faction": fac, "amount": int(amt), "minutes": mins},
            note)


def _station_discount_remove_item(a: dict, req: dict):
    sid = _pick_station(a.get("station"), req)
    if not sid:
        return None, f"找不到空间站 {a.get('station')}"
    fac, ferr = _pick_faction_item(a.get("faction"), req)
    if not fac:
        return None, ferr
    return {"kind": "discount_remove", "station": sid, "faction": fac}, None


def validate(raw_actions, req: dict, allow_plan: bool = True):
    """返回 (动作列表, 说明列表)。allow_plan=False（打招呼/来电/回执）时不接受新计划。"""
    out, notes = [], []
    role = (req.get("npc") or {}).get("role")
    if not isinstance(raw_actions, list):
        raw_actions = []
    have_order = False
    plan = []
    for a in raw_actions:
        if not isinstance(a, dict):
            continue
        t = a.get("type")
        if t == "end_conversation":
            if not any(x["type"] == "end_conversation" for x in out):
                out.append({"type": "end_conversation"})
            continue
        if t in ("meeting", "meeting_end"):
            if role != "governor":
                notes.append("只有总督能召集/结束会议")
                continue
            if not allow_plan:
                notes.append("打招呼/来电时不开会")
                continue
            if t == "meeting":
                subj = _s(a.get("subject"))[:80]
                if not any(x["type"] == "meeting" for x in out):
                    out.append({"type": "meeting", "subject": subj})
            else:
                if not isinstance(req.get("meeting"), dict):
                    notes.append("现在不在会议里，不用散会")
                    continue
                if not any(x["type"] == "meeting_end" for x in out):
                    out.append({"type": "meeting_end"})
            continue
        if t in PLAN_TYPES:
            if not allow_plan:
                notes.append(f"打招呼/来电时不提交计划：{t}")
                continue
            if t == "capture" and any(x.get("kind") == "capture" for x in plan):
                notes.append("一份计划只能夺一艘船")
                continue
            if t == "sell_ship" and any(x.get("kind") == "sell_ship" for x in plan):
                notes.append("一份计划只能卖一艘船")
                continue
            if t == "transfer_crew" and any(x.get("kind") == "crew" for x in plan):
                notes.append("一份计划只能调一次船员")
                continue
            if t == "trade_route" and any(x.get("kind") == "trade_run" and x.get("loop") for x in plan):
                notes.append("一份计划只能设一条长期路线")
                continue
            item, note = _plan_item(a, req)
            if note:
                notes.append(note)
            if item:
                plan.append(item)
            continue
        if t == "market_query":
            if not allow_plan:
                notes.append("打招呼/来电时不查行情")
                continue
            if any(x["type"] == "market_query" for x in out):
                continue
            act, note = _market_action(a, req)
            if note:
                notes.append(note)
            if act:
                out.append(act)
            continue
        if t == "buy_blueprint":
            if not allow_plan:
                notes.append("打招呼/来电时不买蓝图")
                continue
            item, note = _blueprint_item(a, req)
            if note:
                notes.append(note)
            if item:
                plan.append(item)
            continue
        if t != "order":
            notes.append(f"部下不能执行 {t}")
            continue
        if have_order:
            notes.append("一次只执行一条命令")
            continue
        if role != "subordinate":
            notes.append("空间站不能执行飞行命令")
            continue
        o = str(a.get("order") or "").strip().lower()
        if o not in ORDERS:
            notes.append(f"未知命令 {o}")
            continue
        act = {"type": "order", "order": o}
        if o == "goto":
            sector = str(a.get("sector") or "").strip()[:40]
            if not sector:
                notes.append("goto 没有给星区")
                continue
            secs = _sectors(req)
            if secs:
                m = match_sector(sector, secs)
                if not m:
                    notes.append(f"找不到星区 {sector}")
                    out.append({"type": "order_failed", "reason": f"找不到星区「{sector}」"})
                    have_order = True
                    continue
                sector = m
            act["sector"] = sector
        elif o == "attack":
            tg = _target(req)
            if not tg.get("name"):
                notes.append("没有选中目标，不能攻击")
                continue
            if _yes(tg.get("own")):
                notes.append("不能攻击自己人")
                continue
        out.append(act)
        have_order = True
    if plan:
        out.append({"type": "plan", "items": plan[:8]})
    out.sort(key=lambda x: x["type"] == "end_conversation")
    return out, notes


def _deploy_list(f: dict) -> list:
    """船上携带的部署物。游戏端的列表里同一种东西会重复出现（每条的数量都是总数），这里每种只留一条
    （2026-11-11：一艘船“Mine×13”重复十几遍，几十艘船白白多出上万字提示词）。"""
    out, seen = [], set()
    for x in _list(f.get("deploy")):
        x = _clean(x)
        if x.get("id") and x["id"] not in seen:
            seen.add(x["id"])
            out.append(x)
    return out


def _pick_deployable(what: str, carried: list):
    """从船上携带的部署物里挑出要放的那种。what 可以是宏 id、名字或类别（卫星/探测器/信标/雷/激光塔）。"""
    what = (what or "").strip()
    if not carried:
        return None
    for d in carried:
        if what and (what == d["id"] or what == d.get("name")):
            return d
    low = what.lower()
    key = next((k for words, k in DEPLOY_KINDS if any(w in low for w in words)), None)
    if not key and what in ("雷", "雷区"):
        key = "mine"
    if key:
        hits = [d for d in carried if key in d["id"].lower()]
        if key == "mine":   # “雷”别误配到其它带 mine 的名字
            hits = [d for d in hits if "lasertower" not in d["id"].lower()]
        if hits:
            # 说了“高级”就挑编号大的，否则挑带得最多的
            if "高级" in what or "advanced" in low:
                return max(hits, key=lambda d: d["id"])
            return max(hits, key=lambda d: _num(d.get("n")) or 0)
    if not what and len(carried) == 1:
        return carried[0]
    return None


def _resupply_item(a: dict, ids: list, fleet: dict, note):
    what = str(a.get("what") or "").strip()
    low = what.lower()
    ware = next(((wid, cn) for words, wid, cn in BUYABLE_DEPLOYABLES
                 if what == wid or any(w in low for w in words)), None)
    if not ware and what in ("雷", "雷区"):   # 单独一个“雷”才算太空雷（“鱼雷”是导弹）
        ware = ("weapon_gen_mine_01", "雷")
    if not ware:
        return None, f"不知道要买什么部署物：{what}"
    try:
        want = int(float(a.get("count") or 0))
    except (TypeError, ValueError):
        want = 0
    ships, counts, full = [], [], []
    for fid in ids:
        free = _num(fleet[fid].get("depfree"))
        cap = _num(fleet[fid].get("depcap"))
        if cap is not None and cap <= 0 or free is not None and free <= 0:
            full.append(fleet[fid].get("name") or fid)
            continue
        n = want if want > 0 else int(free or 1)
        if free is not None:
            n = min(n, int(free))
        ships.append(fid)
        counts.append(max(1, n))
    if full:
        note = (note + "；" if note else "") + f"装不下部署物：{'、'.join(full)}"
    if not ships:
        return None, note
    return {"kind": "assign", "task": "resupply", "ships": ships, "ware": ware[0], "ware_name": ware[1],
            "counts": counts}, note


def _deploy_item(a: dict, req: dict, ids: list, fleet: dict, note):
    w = str(a.get("where") or "").strip().lower()
    where = ("player" if w in ("player", "here", "指挥官", "这里")
             else "gates" if w in ("gates", "gate", "星门", "门口") else "center")
    sector, sectors = None, []
    if where == "gates":
        # 星门：每个星门放一个；可以一次跑好几个星区（最多 10 个，按给出的顺序）
        raw = a.get("sectors") or a.get("sector") or []
        if isinstance(raw, str):
            raw = [x for x in raw.replace("，", ",").replace("、", ",").split(",")]
        for x in raw:
            m = match_sector(str(x), _sectors(req))
            if m and m not in sectors:
                sectors.append(m)
        sectors = sectors[:10]
        if not sectors:
            return None, f"deploy 找不到星区 {raw}"
    elif where == "center":
        sector = match_sector(str(a.get("sector") or ""), _sectors(req))
        if not sector:
            return None, f"deploy 找不到星区 {a.get('sector')}"
    try:
        want = int(float(a.get("count") or 0))
    except (TypeError, ValueError):
        want = 0
    ships, macros, counts, missing = [], [], [], []
    for fid in ids:
        d = _pick_deployable(str(a.get("what") or ""), _deploy_list(fleet[fid]))
        if not d:
            missing.append(fleet[fid].get("name") or fid)
            continue
        have = int(_num(d.get("n")) or 0)
        n = min(want, have) if want > 0 else have
        if n <= 0:
            missing.append(fleet[fid].get("name") or fid)
            continue
        ships.append(fid)
        macros.append(d["id"])
        counts.append(n)
    if missing:
        note = (note + "；" if note else "") + f"没带 {a.get('what') or '部署物'}：{'、'.join(missing)}"
    if not ships:
        return None, note
    item = {"kind": "assign", "task": "deploy", "ships": ships, "macros": macros, "counts": counts, "where": where}
    if sector:
        item["sector"] = sector
    if sectors:
        item["sectors"] = sectors
    return item, note


def _find_module(want: str, mods: list):
    want = (want or "").strip().strip("[]")
    low = want.lower()
    return (next((m for m in mods if want == m["id"] or want == m.get("name")), None)
            or next((m for m in mods if low and low == _product_of(m["id"]).lower()), None)
            or next((m for m in mods if low and (low in m["id"].lower() or (m.get("name") and want in m["name"]))), None))


MAX_CAMPAIGN_SECTORS = 8


def _pick_faction(raw, req: dict):
    v = str(raw or "").strip().strip("[]")
    if not v or v.lower() in ("all", "enemies", "enemy", "所有敌人", "敌人", "null", "none"):
        return None, None
    facs = _factions(req)
    for f in facs:
        if v.lower() == f["id"].lower() or v == f.get("name"):
            return f, None
    for f in facs:
        if f.get("name") and (v in f["name"] or f["name"] in v):
            return f, None
    return None, f"不认识势力 {v}"


def _campaign_item(a: dict, req: dict):
    goal = "war" if str(a.get("goal") or "").strip().lower() in ("war", "destroy", "打垮", "战争") else "clear"
    fac, err = _pick_faction(a.get("faction"), req)
    if err:
        return None, err
    raw = a.get("sectors") or a.get("sector") or []
    if isinstance(raw, str):
        raw = [x for x in raw.replace("，", ",").replace("、", ",").split(",")]
    secs = []
    for x in raw:
        m = match_sector(str(x), _sectors(req))
        if m and m not in secs:
            secs.append(m)
    if not secs and fac:
        secs = list(fac["sectors"])
    secs = secs[:MAX_CAMPAIGN_SECTORS]
    if not secs:
        return None, "作战计划没有可打的星区" + ("（这个势力没有你知道的星区）" if fac else "")
    fleet = {f["id"]: f for f in _fleet(req)}
    busy = set()
    for c in _campaigns(req):
        fl = c.get("fleet") or []
        busy.update(fl.values() if isinstance(fl, dict) else fl)
    ships, dropped = [], []
    for fid in _ids_from(a.get("ships") or [], fleet):
        p = fleet[fid].get("purpose")
        if p and p != "fight":
            dropped.append(fleet[fid].get("name") or fid)
        elif fid in busy:
            dropped.append((fleet[fid].get("name") or fid) + "（已在别的作战计划里）")
        else:
            ships.append(fid)
    note = f"不能参战：{'、'.join(dropped)}" if dropped else None
    if not ships:
        return None, note or "作战计划没有可派的战舰"
    targets = str(a.get("targets") or "").strip().lower()
    targets = targets if targets in ("ships", "all") else ("all" if goal == "war" else "ships")
    item = {"kind": "campaign", "goal": goal, "sectors": secs, "targets": targets, "ships": ships[:MAX_PLAN_SHIPS]}
    if fac:
        item["faction"] = fac["id"]
    return item, note


def _campaign_change(a: dict, req: dict):
    kind = a.get("type")
    camps = {str(c["id"]): c for c in _campaigns(req)}
    cid = str(a.get("campaign") or "").strip().lstrip("#")
    if cid not in camps:
        if len(camps) == 1 and not cid:
            cid = next(iter(camps))
        else:
            return None, f"找不到正在进行的作战计划 #{cid}"
    item = {"kind": kind, "campaign": int(float(cid))}
    if kind == "campaign_add":
        fleet = {f["id"]: f for f in _fleet(req)}
        ships = [fid for fid in _ids_from(a.get("ships") or [], fleet) if fleet[fid].get("purpose") in (None, "fight")]
        if not ships:
            return None, "增援没有可派的战舰"
        item["ships"] = ships
    return item, None


def _pick_fleet(raw, req: dict):
    fls = _fleets(req)
    v = str(raw or "").strip().lstrip("#").strip()
    for f in fls:
        n = _num(f["id"])
        if v and (v == str(f["id"]) or (n is not None and v == str(int(n))) or v == f.get("name")):
            return f
    if not v and len(fls) == 1:
        return fls[0]
    return None


def _fleet_item(a: dict, req: dict):
    fleet = {f["id"]: f for f in _fleet(req)}
    sts = {x["id"]: x for x in _stations(req)}
    existing = _pick_fleet(a.get("fleet"), req) if a.get("fleet") not in (None, "") else None
    raw = str(a.get("leader") or "").strip().strip("[]")
    if existing and not raw:
        raw = existing.get("leader")
    pl = (req.get("world") or {}).get("player") if isinstance(req.get("world"), dict) else {}
    me = str(_own(req).get("self") or "")
    if raw.lower() in ("self", "本舰", "我舰", "我的船") and me in fleet:
        raw = me
    if raw.lower() in PLAYER_WORDS or raw in PLAYER_WORDS:
        if not _yes((pl or {}).get("in_ship")):
            return None, "指挥官现在不在船上，没法给他的座舰编护卫"
        leader, lname, is_station = "player", "指挥官的座舰", False
    elif raw in fleet or raw in {f.get("name") for f in fleet.values()}:
        leader = raw if raw in fleet else next(k for k, f in fleet.items() if f.get("name") == raw)
        lname, is_station = fleet[leader].get("name") or leader, False
    else:
        sid = _pick_station(raw, req) if raw else None
        if not sid:
            return None, f"form_fleet 找不到领队 {raw or '（没给）'}"
        leader, lname, is_station = sid, sts[sid].get("name") or sid, True
    role = ROLE_ALIASES.get(str(a.get("role") or "").strip().lower(), "escort")
    if is_station:
        role = "escort"
    busy = set()
    for c in _campaigns(req):
        fl = c.get("fleet") or []
        busy.update(fl.values() if isinstance(fl, dict) else fl)
    ships, dropped = [], []
    for fid in _ids_from(a.get("ships") or [], fleet):
        p = fleet[fid].get("purpose")
        if fid == leader:
            continue
        if p and p != "fight":
            dropped.append(fleet[fid].get("name") or fid)
        elif fid in busy:
            dropped.append((fleet[fid].get("name") or fid) + "（在作战计划里）")
        else:
            ships.append(fid)
    note = f"不能编入舰队：{'、'.join(dropped)}" if dropped else None
    if not ships:
        return None, note or "form_fleet 没有可编入的战舰"
    if not existing:
        existing = next((f for f in _fleets(req) if f.get("leader") == leader), None)
    name = str(a.get("name") or "").strip()[:20] or (existing.get("name") if existing else f"{lname}护卫队")
    item = {"kind": "fleet", "leader": leader, "ships": ships[:MAX_PLAN_SHIPS], "role": role, "name": name}
    if existing:
        item["fleet"] = int(float(existing["id"]))
    return item, note


def _disband_item(a: dict, req: dict):
    f = _pick_fleet(a.get("fleet"), req)
    if not f:
        return None, f"找不到舰队 {a.get('fleet')}"
    item = {"kind": "fleet_disband", "fleet": int(float(f["id"]))}
    raw = a.get("ships")
    if raw:
        fleet = {x["id"]: x for x in _fleet(req)}
        ids = [i for i in _ids_from(raw, fleet) if i in f["members"]]
        if not ids:
            return None, "要调出的船不在这支舰队里"
        item["ships"] = ids
    return item, None


def _expand_item(a: dict, req: dict):
    sid = _pick_station(a.get("station"), req)
    if not sid:
        return None, f"expand_station 找不到空间站 {a.get('station')}"
    st = next(x for x in _stations(req) if x["id"] == sid)
    if _yes(st.get("building")):
        return None, f"{st.get('name') or sid} 还在施工，等完工再扩建"
    mod = _find_module(str(a.get("product") or ""), _station_mods(req))
    if not mod:
        return None, f"没有 {a.get('product')} 的生产模块蓝图"
    try:
        n = int(float(a.get("modules") or 1))
    except (TypeError, ValueError):
        n = 1
    try:
        ns = int(float(a.get("storage") or 0))
    except (TypeError, ValueError):
        ns = 0
    item = {"kind": "expand", "station": sid, "module": mod["id"], "name": mod.get("name") or mod["id"],
            "count": max(1, min(n, 5)), "storage": max(0, min(ns, 3))}
    builder = str(a.get("builder") or "").strip().strip("[]")
    fleet = {f["id"]: f for f in _fleet(req)}
    if builder in fleet and fleet[builder].get("purpose") == "build":
        item["builder"] = builder
    return item, None


def _station_item(a: dict, req: dict):
    mods = _station_mods(req)
    want = str(a.get("product") or "").strip().strip("[]")
    low = want.lower()
    mod = (next((m for m in mods if want == m["id"] or want == m.get("name")), None)
           or next((m for m in mods if low and low == _product_of(m["id"]).lower()), None)
           or next((m for m in mods if low and (low in m["id"].lower() or (m.get("name") and want in m["name"]))), None))
    if not mod:
        return None, f"没有 {want} 的生产模块蓝图"
    sector = None
    where = "player" if str(a.get("where") or "").strip().lower() in ("player", "here", "这里") else "center"
    if where == "center":
        sector = match_sector(str(a.get("sector") or ""), _sectors(req))
        if not sector:
            return None, f"build_station 找不到星区 {a.get('sector')}"
    try:
        n = int(float(a.get("modules") or 1))
    except (TypeError, ValueError):
        n = 1
    design = "custom" if str(a.get("design") or "").strip().lower() in ("custom", "simple", "自定义", "简单") else "template"
    item = {"kind": "station", "module": mod["id"], "name": mod.get("name") or mod["id"],
            "count": max(1, min(n, 10)), "where": where, "design": design}
    if sector:
        item["sector"] = sector
    builder = str(a.get("builder") or "").strip().strip("[]")
    fleet = {f["id"]: f for f in _fleet(req)}
    if builder in fleet and fleet[builder].get("purpose") == "build":
        item["builder"] = builder
    return item, None


MAX_CAPTURE_SHIPS = 10


def _ids_from(raw, fleet: dict) -> list:
    if isinstance(raw, (str, int)):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    by_name = {f.get("name"): f["id"] for f in fleet.values()}
    out = []
    for x in raw:
        x = str(x).strip().strip("[]")
        fid = x if x in fleet else by_name.get(x)
        if fid and fid not in out:
            out.append(fid)
    return out


def _capturables(req: dict) -> list:
    """指挥官附近可以夺取的大船（2026-11-04）：[{id, name, faction, size, hull, resist, hostile, km}]"""
    return [_clean(x) for x in _list(_own(req).get("capturables")) if _clean(x).get("id")]


def _pick_capturable(raw, req: dict):
    v = str(raw or "").strip().strip("[]")
    if not v:
        return None
    caps = _capturables(req)
    for x in caps:
        if v == x["id"] or v == x.get("name"):
            return x
    for x in caps:
        if x.get("name") and (v in x["name"] or x["name"] in v):
            return x
    return None


def _capture_item(a: dict, req: dict):
    """登舰夺取：target 给了附近可夺取大船的编号就打它，否则打玩家选中的目标。返回 (计划条目或 None, 说明或 None)。"""
    picked = None
    if a.get("target") not in (None, ""):
        picked = _pick_capturable(a.get("target"), req)
        if not picked:
            return None, f"附近可夺取的大船里没有 {a.get('target')}"
        tg = dict(picked, capturable=True, own=False)
    else:
        tg = _target(req)
    if not tg.get("name"):
        return None, "夺船需要指挥官选中目标船，或者点名附近可夺取的大船"
    if _yes(tg.get("own")):
        return None, "目标已经是我们自己的船"
    if tg.get("size") and tg.get("size") not in ("L", "XL"):
        return None, f"{tg['name']} 不是 L/XL 级船，不能用陆战队登舰夺取"
    if _no(tg.get("capturable")):
        return None, f"{tg['name']} 不可夺取"
    fleet = {f["id"]: f for f in _fleet(req)}
    boarders, nomar = [], []
    for fid in _ids_from(a.get("boarders") or a.get("ships") or [], fleet):
        if (_num(fleet[fid].get("marines")) or 0) > 0:
            boarders.append(fid)
        else:
            nomar.append(fleet[fid].get("name") or fid)
    escorts = [fid for fid in _ids_from(a.get("escorts") or [], fleet) if fid not in boarders]
    note = f"没有陆战队，不能当登舰船：{'、'.join(nomar)}" if nomar else None
    if not boarders:
        return None, note or "capture 没有带陆战队的船"
    item = {"kind": "capture", "target": tg["name"], "boarders": boarders[:MAX_CAPTURE_SHIPS],
            "escorts": escorts[:MAX_CAPTURE_SHIPS]}
    if picked:
        item["target_id"] = picked["id"]
    return item, note


def _plan_item(a: dict, req: dict):
    """校验一条 assign / buy / build_station，返回 (计划条目或 None, 说明或 None)。"""
    t = a.get("type")
    if t == "buy_blueprint":
        return _blueprint_item(a, req)
    if t == "rename":
        return _rename_item(a, req)
    if t == "fund":
        return _fund_item(a, req)
    if t == "commander":
        return _commander_item(a, req)
    if t == "transfer_cargo":
        return _cargo_item(a, req)
    if t == "cancel_build":
        return _cancel_build_item(a, req)
    if t == "sell_ship":
        return _sell_ship_item(a, req)
    if t == "transfer_crew":
        return _crew_item(a, req)
    if t == "trade_route":
        return _trade_route_item(a, req)
    if t == "route_stop":
        return _route_stop_item(a, req)
    if t == "station_tradeware":
        return _station_tradeware_item(a, req)
    if t == "station_tradeware_remove":
        return _station_tradeware_remove_item(a, req)
    if t == "station_trading":
        return _station_trading_item(a, req)
    if t == "station_module_grade":
        return _station_module_grade_item(a, req)
    if t == "expand_modules":
        return _expand_modules_item(a, req)
    if t == "station_trade_rule":
        return _station_trade_rule_item(a, req)
    if t == "station_discount":
        return _station_discount_item(a, req)
    if t == "station_discount_remove":
        return _station_discount_remove_item(a, req)
    if t == "build_station":
        return _station_item(a, req)
    if t == "capture":
        return _capture_item(a, req)
    if t == "expand_station":
        return _expand_item(a, req)
    if t == "campaign":
        return _campaign_item(a, req)
    if t in ("campaign_stop", "campaign_add"):
        return _campaign_change(a, req)
    if t == "trade_run":
        return _trade_run_item(a, req)
    if t == "form_fleet":
        return _fleet_item(a, req)
    if t == "disband_fleet":
        return _disband_item(a, req)
    if t == "staff_station":
        sid = _pick_station(a.get("station"), req)
        if not sid:
            return None, f"找不到空间站 {a.get('station')}"
        return {"kind": "staff", "station": sid}, None
    if t == "assign":
        task = str(a.get("task") or "").strip().lower()
        if task not in TASKS:
            return None, f"未知任务 {task}"
        _, need_sector, purposes = TASKS[task]
        fleet = {f["id"]: f for f in _fleet(req)}
        by_name = {f.get("name"): f["id"] for f in fleet.values()}
        ids, dropped = [], []
        raw = a.get("ships") or []
        if isinstance(raw, (str, int)):
            raw = [raw]
        for x in raw:
            x = str(x).strip().strip("[]")
            fid = x if x in fleet else by_name.get(x)
            if not fid or fid in ids:
                continue
            p = fleet[fid].get("purpose")
            if purposes and p and p not in purposes:
                dropped.append(fleet[fid].get("name") or fid)
                continue
            ids.append(fid)
        ids = ids[:MAX_PLAN_SHIPS]
        note = f"{task} 不适合：{'、'.join(dropped)}" if dropped else None
        if not ids:
            return None, note or "assign 没有有效的船"
        item = {"kind": "assign", "task": task, "ships": ids}
        if task == "refit":
            item["grade"] = GRADES.get(str(a.get("grade") or "").strip().lower(), "medium")
        if task == "deploy":
            return _deploy_item(a, req, ids, fleet, note)
        if task == "resupply":
            return _resupply_item(a, ids, fleet, note)
        if task == "scout":
            fac, err = _pick_faction(a.get("faction"), req)
            if fac:
                item["faction"] = fac["id"]
            try:
                item["jumps"] = max(3, min(int(float(a.get("jumps") or 20)), 40))
            except (TypeError, ValueError):
                item["jumps"] = 20
            return item, (note or err)
        if task in ("station_trade", "station_mine"):
            sid = _pick_station(a.get("station"), req)
            if not sid:
                return None, f"{task} 找不到空间站 {a.get('station')}"
            item["station"] = sid
            return item, note
        if need_sector:
            m = match_sector(str(a.get("sector") or ""), _sectors(req))
            if not m:
                return None, f"assign 找不到星区 {a.get('sector')}"
            item["sector"] = m
        if task == "mine":
            # 2026-11-02：固体矿船被派到只有气体的星区，原版采矿程序报错空转
            res = _mining(req).get(item["sector"])
            if res is not None:
                bad = [i for i in ids if _s(fleet[i].get("mtype")) and not _can_mine(_s(fleet[i].get("mtype")), res)]
                if bad:
                    ids = [i for i in ids if i not in bad]
                    note = (f"{item['sector']} 没有 {'、'.join(fleet[i].get('name') or i for i in bad)} 能采的矿"
                            f"（那里只有{'、'.join(RES_CN.get(w, w) for w in sorted(res)) or '没有矿'}）")
                    if not ids:
                        return None, note
                    item["ships"] = ids
        return item, note
    # buy
    yards = _yards(req)
    try:
        yi = int(float(a.get("yard")))
    except (TypeError, ValueError):
        yi = 0
    if not 1 <= yi <= len(yards):
        # 模型没给船坞时，按船的 id 找第一个有卖的
        yi = next((i for i, y in enumerate(yards, 1)
                   if any(x["id"] == a.get("ship") or x.get("name") == a.get("ship") for x in y["ships"])), 0)
    if not yi:
        return None, f"没有能造 {a.get('ship')} 的船坞"
    ships = yards[yi - 1]["ships"]
    sid = str(a.get("ship") or "").strip().strip("[]")
    ship = next((x for x in ships if x["id"] == sid), None) or next((x for x in ships if x.get("name") == sid), None)
    if not ship:
        return None, f"船坞 {yi} 不卖 {sid}"
    try:
        n = int(float(a.get("count") or 1))
    except (TypeError, ValueError):
        n = 1
    n = max(1, min(n, MAX_BUY_COUNT))
    grade = GRADES.get(str(a.get("grade") or "").strip().lower(), "medium")
    item = {"kind": "buy", "yard": yi, "ship": ship["id"], "name": ship.get("name") or ship["id"], "count": n,
            "grade": grade}
    if a.get("fleet") not in (None, "", 0, "0"):
        f = _pick_fleet(a.get("fleet"), req)
        if not f:
            return item, f"找不到舰队 {a.get('fleet')}，新船不会自动编入"
        item["fleet"] = int(float(f["id"]))
    return item, None


# ---- 模型说了“请点执行”却没给出计划动作时，补救一次 ----
import re as _re

_PLAN_TALK = _re.compile(r"点.{0,6}执行|执行计划|执行按钮|点.{0,4}确认|确认后.{0,6}(下单|执行|生效)|面板上.{0,8}(计划|按钮)"
                         r"|(计划|方案|单子).{0,8}(面板|递|挂|列|放)|面板.{0,10}(确认|执行|过目)|请您?.{0,3}(确认|过目)|确认执行")
# 答应了调动别的船（提到编号/舰队 + 表示马上照办），却没给动作
_COMMIT = _re.compile(r"收到|这就|马上|立刻|照办|遵命|我让|我派|我带")
_SHIP_ID = _re.compile(r"\b[A-Z]{3}-\d{3}\b")

FIX_PLAN_TEXT = ("（系统提示，不是指挥官说的话：你在回复里答应了调动船只/让指挥官确认计划，但 actions 是空的，"
                 "所以游戏里什么都不会发生，面板上也不会出现计划和按钮。请重新输出完整的 JSON：reply 可以保持原意，"
                 "actions 里必须给出对应的动作（assign / buy / form_fleet / campaign / trade_run / market_query / order 等）。"
                 "如果其实还不该行动，就把 reply 改成不承诺行动的说法。）")


# 2026-11-11：指挥官这句话像是在下命令（用户：以前用 JSON 模式就是因为部下有时只说话、不给计划按钮）。
# 对话第一次请求不用 JSON 模式之后，用这个从“指挥官说了什么”这一头兜底：像命令、不像提问，
# 部下却一个动作都没给、也没反问 → 补一次。
_ORDER_ZH = _re.compile(
    r"派|调[^查整]|调$|买|购|订造|造[^成]|建|卖|攻击|进攻|清剿|打垮|消灭|干掉|巡逻|守|护航|护送|跟随|跟着|修理|去修|改装|编入|编队|编成|"
    r"解散|停止|停下|撤|召回|前往|去.{1,12}(星区|那|这|站)|部署|放.{0,6}(卫星|信标|探测器|雷)|侦察|探索|采矿|去采|贸易|跑单|"
    r"拨|转.{0,8}(Cr|钱|资金|货)|夺|抢|登舰|执行|就这么办|照办|照做|待命|停靠|扩建|改名|安排")
_ORDER_EN = _re.compile(
    r"\b(send|dispatch|buy|purchase|order|build|expand|sell|attack|destroy|kill|clear|patrol|defend|guard|protect|escort|follow|"
    r"repair|refit|assign|disband|stop|halt|retreat|recall|bring|move|go to|fly to|head to|deploy|scout|explore|mine|trade|"
    r"transfer|capture|board|execute|do it|proceed|go ahead|hold position|dock|rename|set up|form)\b", _re.I)
_QUESTION = _re.compile(
    r"[?？]|吗|么$|多少|几艘|几个|哪|什么|怎么|为什么|为啥|是不是|有没有|能不能|要不要|如何|"
    r"\b(how|what|why|which|where|who|whose|when|is there|are there|do we|do i|can you tell|should)\b", _re.I)
# “别…/以后不要…”是立规矩或叫停，不是要部下出计划（总督的规矩另有 needs_policy_fix 兜底）
_NOT_ORDER = _re.compile(r"别|不要|不用|不准|不许|禁止|以后|今后|\b(don't|do not|never|from now on|no more)\b", _re.I)
ORDER_FIX_TEXT = ("（系统提示，不是指挥官说的话：指挥官刚才那句话像是在下命令，但你的 actions 是空的，"
                  "所以游戏里什么都不会发生，面板上也不会出现计划和按钮。如果那确实是命令，请重新输出完整的 JSON，"
                  "actions 里给出对应的动作（assign / buy / form_fleet / campaign / trade_run / market_query / order 等），reply 保持原意；"
                  "如果那不是命令，或者你需要先问清楚，就原样重复你刚才的 JSON，actions 留空。）")


def looks_like_order(text: str) -> bool:
    """指挥官这句话是不是在下命令：有命令动词，而且不是在提问。"""
    text = str(text or "").strip()
    if len(text) < 2 or _QUESTION.search(text) or _NOT_ORDER.search(text):
        return False
    return bool(_ORDER_ZH.search(text) or _ORDER_EN.search(text))


def has_plan_actions(parsed) -> bool:
    acts = parsed.get("actions") if isinstance(parsed, dict) and isinstance(parsed.get("actions"), list) else []
    return any(isinstance(a, dict) and (a.get("type") in PLAN_TYPES or a.get("type") in ("order", "market_query", "gov_policy", "gov_set"))
               for a in acts)


def needs_order_fix(parsed: dict, user_text: str) -> bool:
    """指挥官下了命令，部下既没给动作、也没反问（反问说明他在问清楚，不算漏）。"""
    if not isinstance(parsed, dict) or has_plan_actions(parsed) or not looks_like_order(user_text):
        return False
    return not _re.search(r"[?？]", str(parsed.get("reply") or ""))


def needs_plan_fix(parsed: dict, req: dict = None) -> bool:
    """回复里在谈“点执行/确认计划”，或答应调动别的船，但没有任何动作。"""
    if not isinstance(parsed, dict):
        return False
    acts = parsed.get("actions") if isinstance(parsed.get("actions"), list) else []
    if any(isinstance(a, dict) and (a.get("type") in PLAN_TYPES or a.get("type") in ("order", "market_query", "gov_policy", "gov_set"))
           for a in acts):
        return False
    reply = str(parsed.get("reply") or "")
    if _PLAN_TALK.search(reply):
        return True
    if req is not None and _COMMIT.search(reply):
        me = str(_own(req).get("self") or "")
        ids = {i for i in _SHIP_ID.findall(reply) if i != me}
        fleet = {f["id"] for f in _fleet(req)}
        if ids & fleet or _re.search(r"舰队|编队|带队|全队|一队|几艘|艘船", reply):
            return True
    return False
