"""离线模式（ui/ai_comms_offline.lua）：在 LuaJIT 里跑真实的离线大脑，
请求/回复都走 JSON（同游戏里 MD 表 → Lua 表），检查生成的命令和计划格式和 Python 端一致。"""
import copy
import json

import pytest
from lupa import luajit21 as lupa_mod

from conftest import LUA_FILE

OFFLINE_FILE = LUA_FILE.parent / "ai_comms_offline.lua"


@pytest.fixture(scope="module")
def lua():
    rt = lupa_mod.LuaRuntime(unpack_returned_tuples=True)
    json_mod = rt.execute(LUA_FILE.read_text(encoding="utf-8"))
    off = rt.execute(OFFLINE_FILE.read_text(encoding="utf-8"))
    rt.execute("math.randomseed(1)")
    state = rt.table()

    def handle(req, st=None):
        lreq = json_mod.decode(json.dumps(req, ensure_ascii=False))
        out = off.handle(lreq, st if st is not None else state)
        r = json.loads(json_mod.encode(out))
        if r.get("actions") == {}:
            r["actions"] = []      # 空 Lua 表编码成 {}（游戏里同样是空表，MD 不会执行任何动作）
        return r

    return rt, off, handle


FLEET = [
    {"id": "TRD-001", "name": "货船甲", "size": "M", "purpose": "trade", "sector": "阿尔贡主星", "order": "", "cmd": "", "hull": 100},
    {"id": "TRD-002", "name": "货船乙", "size": "M", "purpose": "trade", "sector": "阿尔贡主星", "order": "", "cmd": "", "hull": 100},
    {"id": "TRD-003", "name": "货船丙", "size": "L", "purpose": "trade", "sector": "三圣殿 III", "order": "贸易", "cmd": "STA-001",
     "cmdn": "电池2", "assign": "贸易", "hull": 100},
    {"id": "MIN-001", "name": "固矿一号", "size": "M", "purpose": "mine", "mtype": "solid", "sector": "阿尔贡主星",
     "order": "", "cmd": "", "hull": 100},
    {"id": "MIN-002", "name": "气矿一号", "size": "M", "purpose": "mine", "mtype": "liquid", "sector": "阿尔贡主星", "order": "", "cmd": "", "hull": 100},
    {"id": "FGT-001", "name": "水虎鱼", "size": "M", "purpose": "fight", "sector": "阿尔贡主星", "order": "", "cmd": "", "hull": 40,
     "marines": 0},
    {"id": "FGT-002", "name": "灰鲭鲨", "size": "M", "purpose": "fight", "sector": "阿尔贡主星", "order": "", "cmd": "", "hull": 100},
    {"id": "FGT-003", "name": "长尾鲨", "size": "L", "purpose": "fight", "sector": "阿尔贡主星", "order": "巡逻", "cmd": "", "hull": 100,
     "marines": 40},
    {"id": "FGT-004", "name": "乌贼", "size": "S", "purpose": "fight", "sector": "阿尔贡主星", "order": "", "cmd": "", "hull": 100,
     "manual": True},
]


def sub_req(text="汇报情况", role="subordinate", typ="chat", self_id="FGT-002", event=None, target=None, credits=50_000_000):
    r = {
        "type": typ, "id": 7, "text": text, "save_id": "p", "game_time": 1000,
        "npc": {"id": f"player:{self_id}", "name": "李船长", "role": role, "faction": "player", "faction_name": "我的公司",
                "ship": "灰鲭鲨", "sector": "阿尔贡主星"},
        "player": {"name": "我", "relation": 0, "credits": credits},
        "world": {
            "npc": {"hull": 100, "order": ""},
            "player": {"in_ship": True},
            "own": {
                "self": self_id,
                "target": target or {},
                "sectors": ["阿尔贡主星", "三圣殿 III", "大暗礁", "黑暗庇护所", "贫瘠海岸 II"],
                "fleet": copy.deepcopy(FLEET),
                "stations": [{"id": "STA-001", "name": "电池2", "sector": "阿尔贡主星", "products": ["能量电池"],
                              "manager": "", "money": 0, "opmoney": 0}],
                "yards": [{"name": "阿尔贡船坞", "sector": "阿尔贡主星", "ships": [
                    {"id": "ship_arg_m_trans_container_01_a", "name": "水星 先锋", "price": 800_000},
                    {"id": "ship_arg_m_trans_container_02_a", "name": "水星", "price": 600_000},
                    {"id": "ship_arg_m_miner_solid_01_a", "name": "鼠海豚 矿物", "price": 700_000},
                    {"id": "ship_arg_m_miner_liquid_01_a", "name": "鼠海豚 气体", "price": 650_000},
                    {"id": "ship_arg_l_destroyer_01_a", "name": "巨像", "price": 9_000_000},
                    {"id": "ship_arg_m_corvette_01_a", "name": "复仇女神", "price": 2_000_000},
                ]}],
                "factions": [{"id": "xenon", "name": "Xenon", "enemy": True, "sectors": ["黑暗庇护所"]},
                             {"id": "boron", "name": "博隆王国", "enemy": False, "sectors": ["大暗礁"]}],
                "mining": [{"sector": "大暗礁", "wares": ["hydrogen", "helium"], "jumps": 1},
                           {"sector": "贫瘠海岸 II", "wares": ["ore", "silicon"], "jumps": 2}],
                "campaigns": [],
                "fleets": [],
            },
        },
    }
    if event is not None:
        r["event"] = event
    return r


def plan_items(r):
    plans = [a for a in r["actions"] if a["type"] == "plan"]
    assert plans, r
    return plans[0]["items"]


def test_ping_and_silent(lua):
    _, _, h = lua
    assert h({"type": "ping", "id": 3}) == {"type": "pong", "version": "离线 3", "offline": True, "id": 3}
    r = h({"type": "greet", "id": 4, "npc": {"faction": "xenon", "name": "X"}})
    assert "机械噪音" in r["reply"]


def test_single_orders(lua):
    _, _, h = lua
    assert h(sub_req("跟着我"))["actions"] == [{"type": "order", "order": "follow"}]
    assert h(sub_req("撤退停靠"))["actions"] == [{"type": "order", "order": "dock"}]
    r = h(sub_req("去三圣殿"))
    assert r["actions"] == [{"type": "order", "order": "goto", "sector": "三圣殿 III"}]
    assert "三圣殿 III" in r["reply"]
    # 没选中目标不能攻击；选中了才下令
    assert h(sub_req("攻击"))["actions"] == []
    r = h(sub_req("反击", target={"name": "海盗", "hostile": True}))
    assert r["actions"] == [{"type": "order", "order": "attack"}]
    # 空间站不能飞
    assert h(sub_req("跟着我", role="own_station", self_id="STA-001"))["actions"] == []


def test_trade_assign_picks_idle_traders(lua):
    _, _, h = lua
    r = h(sub_req("派2艘货船去三圣殿贸易"))
    assert plan_items(r) == [{"kind": "assign", "task": "trade", "ships": ["TRD-001", "TRD-002"], "sector": "三圣殿 III"}]
    assert "执行" in r["reply"]
    # 闲着的全派
    r = h(sub_req("闲着的货船去三圣殿贸易", role="governor"))
    assert plan_items(r)[0]["ships"] == ["TRD-001", "TRD-002"]
    # 点名的船
    r = h(sub_req("货船乙去大暗礁做贸易"))
    assert plan_items(r)[0]["ships"] == ["TRD-002"]


def test_mine_checks_resources(lua):
    _, _, h = lua
    r = h(sub_req("派所有矿船去采矿"))
    items = plan_items(r)
    by = {i["sector"]: i["ships"] for i in items}
    assert by == {"大暗礁": ["MIN-002"], "贫瘠海岸 II": ["MIN-001"]}
    r = h(sub_req("固矿一号去大暗礁采矿"))
    assert not [a for a in r["actions"] if a["type"] == "plan"]
    assert "没有" in r["reply"]


def test_repair_damaged(lua):
    _, _, h = lua
    r = h(sub_req("受损的船去修理"))
    assert plan_items(r) == [{"kind": "assign", "task": "repair", "ships": ["FGT-001"]}]


def test_buy(lua):
    _, _, h = lua
    r = h(sub_req("买3艘货船"))
    assert plan_items(r) == [{"kind": "buy", "yard": 1, "ship": "ship_arg_m_trans_container_01_a", "name": "水星 先锋",
                              "count": 3, "grade": "medium"}]
    r = h(sub_req("买两艘气体矿船，高配"))
    it = plan_items(r)[0]
    assert it["ship"] == "ship_arg_m_miner_liquid_01_a" and it["count"] == 2 and it["grade"] == "high"
    r = h(sub_req("造一艘驱逐舰"))
    assert plan_items(r)[0]["ship"] == "ship_arg_l_destroyer_01_a"
    r = h(sub_req("买个巨像"))
    assert plan_items(r)[0]["ship"] == "ship_arg_l_destroyer_01_a"
    # 钱不够时挑最便宜的并提示
    r = h(sub_req("买2艘货船", credits=100))
    assert plan_items(r)[0]["ship"] == "ship_arg_m_trans_container_02_a" and r.get("notes")


def test_daily_ops_offline(lua):
    """2026-11-08 P0-3 离线：改名 / 追加资金 / 调出下属；没给金额的“派经理拨款”走原流程。"""
    _, _, h = lua
    r = h(sub_req("把货船甲改名为海燕号"))
    assert plan_items(r) == [{"kind": "rename", "target": "TRD-001", "tkind": "ship", "name": "海燕号"}]
    assert "改名为「海燕号」" in r["reply"]      # 评审 R4：回复不能是裸 kind
    # 评审 R1：多字节名字结尾不能被切坏（厂 的最后一个字节是 0x82）
    r = h(sub_req("把电池2改名为主电厂"))
    assert plan_items(r) == [{"kind": "rename", "target": "STA-001", "tkind": "station", "name": "主电厂"}]
    assert "主电厂" in r["reply"]
    r = sub_req("给电池2拨款 50万", role="own_station", self_id="STA-001")
    r["player"]["credits"] = 5_000_000
    r = h(r)
    items = plan_items(r)
    assert items[0]["kind"] == "fund" and items[0]["station"] == "STA-001" and items[0]["amount"] == 500000
    assert "建造账户" not in r["reply"] and "运营账户" in r["reply"]
    r = sub_req("给电池2拨款 500,000 Cr", role="own_station", self_id="STA-001")
    r["player"]["credits"] = 5_000_000
    r = h(r)
    assert plan_items(r)[0]["amount"] == 500000
    r = h(sub_req("把货船甲调出"))
    items = plan_items(r)
    assert items[0]["kind"] == "commander" and items[0]["ship"] == "TRD-001" and items[0]["commander"] == ""
    assert "从上级调出" in r["reply"]
    # 查询语气（“从哪调出来的”）不能变成拆编命令
    r = h(sub_req("货船甲从哪调出来的"))
    assert not any(it.get("kind") == "commander" for a in r["actions"] for it in (a.get("items") or []))
    r = h(sub_req("给本站派经理拨款", role="own_station", self_id="STA-001"))
    assert plan_items(r) == [{"kind": "staff", "station": "STA-001"}]


def test_meeting_offline(lua):
    """2026-11-08 P1-10a 离线：总督叫开会 / 会议中的多人播报 / 散会。"""
    _, _, h = lua
    r = h(sub_req("开个会吧", role="governor"))
    assert r["actions"] and r["actions"][0]["type"] == "meeting"
    assert "维克托" in r["reply"]
    r = sub_req("各站情况怎么样", role="governor")
    r["meeting"] = {"subject": "", "participants": []}
    r = h(r)
    assert "【维克托】" in r["reply"]
    r = sub_req("散会", role="governor")
    r["meeting"] = {"subject": "", "participants": []}
    r = h(r)
    assert r["actions"] and r["actions"][0]["type"] == "meeting_end"


def test_tasks_query_offline(lua):
    """2026-11-08 P1-8a 离线：查询进行中的委托 / 待确认委托。"""
    _, _, h = lua
    r = sub_req("我有什么任务")
    r["world"]["own"]["tasks"] = [{"tid": 1, "title": "送能量电池", "kind": "deliver", "reward": 12000,
                                   "giver": "电池2"}]
    r["world"]["own"]["offer"] = {"title": "护送货船", "reward": 8000}
    r = h(r)
    assert "送能量电池" in r["reply"] and "护送货船" in r["reply"] and r["actions"] == []
    r = sub_req("我有什么任务")
    assert "没有进行中的委托" in h(r)["reply"]
    # 复核指出的漏句：资产查询不能吞任务、口语问法要能答、命令句不能被吞
    r = sub_req("我有哪些委托")
    r["world"]["own"]["tasks"] = [{"tid": 1, "title": "送能量电池", "kind": "deliver", "reward": 12000, "giver": "电池2"}]
    assert "送能量电池" in h(r)["reply"]
    r = sub_req("任务怎么样")
    r["world"]["own"]["tasks"] = [{"tid": 1, "title": "送能量电池", "kind": "kill", "reward": 12000, "giver": "电池2"}]
    assert "清剿" in h(r)["reply"]
    r = sub_req("我接了哪些任务")
    r["world"]["own"]["tasks"] = [{"tid": 1, "title": "送能量电池", "kind": "deliver", "reward": 12000, "giver": "电池2"}]
    assert "送能量电池" in h(r)["reply"]
    r = sub_req("任务还剩多少时间")
    r["world"]["own"]["tasks"] = [{"tid": 1, "title": "送能量电池", "kind": "deliver", "reward": 12000, "giver": "电池2"}]
    assert "送能量电池" in h(r)["reply"]
    # 命令句不能被任务查询吞掉
    r = h(sub_req("把货船甲的任务改成待命"))
    assert "没有进行中的委托" not in r["reply"]


def test_trade_route_offline(lua):
    """2026-11-08 P0-4 离线：查询在跑的长期路线 / 停止全部路线（计划面板确认）。"""
    _, _, h = lua
    r = sub_req("我有哪些长期路线")
    r["world"]["own"]["routes"] = [{"ship": "TRD-001", "name": "货船甲", "buy": "电池2", "sell": "太阳能电站",
                                    "ware": "energycells", "warename": "能量电池", "amount": 5000}]
    r = h(r)
    assert "货船甲" in r["reply"] and "能量电池" in r["reply"] and r["actions"] == []
    r = sub_req("停止长期路线")
    r["world"]["own"]["routes"] = [{"ship": "TRD-001", "name": "货船甲"}]
    r = h(r)
    assert plan_items(r)[0]["kind"] == "route_stop"


def test_staff_and_station_trade(lua):
    _, _, h = lua
    r = h(sub_req("给电池2派经理"))
    assert plan_items(r) == [{"kind": "staff", "station": "STA-001"}]
    r = h(sub_req("派 2 艘货船编入本站", role="own_station", self_id="STA-001"))
    assert plan_items(r) == [{"kind": "assign", "task": "station_trade", "ships": ["TRD-001", "TRD-002"], "station": "STA-001"}]


def test_campaign(lua):
    _, _, h = lua
    r = h(sub_req("清剿黑暗庇护所"))
    it = plan_items(r)[0]
    assert it["kind"] == "campaign" and it["goal"] == "clear" and it["sectors"] == ["黑暗庇护所"]
    assert it["targets"] == "ships"
    assert "FGT-004" not in it["ships"]          # 指挥官刚亲自指挥过的不调
    assert set(it["ships"]) == {"FGT-001", "FGT-002", "FGT-003"}
    r = h(sub_req("打垮Xenon"))
    it = plan_items(r)[0]
    assert it["goal"] == "war" and it["faction"] == "xenon" and it["sectors"] == ["黑暗庇护所"] and it["targets"] == "all"
    # 打非敌对势力要提醒
    r = h(sub_req("清剿博隆"))
    assert any("不是敌对" in n for n in r["notes"])


def test_campaign_stop_and_add(lua):
    _, _, h = lua
    req = sub_req("停止计划 #2")
    req["world"]["own"]["campaigns"] = [{"id": 2, "title": "清剿", "sector": "黑暗庇护所", "fleet": ["FGT-003"]}]
    assert plan_items(h(req)) == [{"kind": "campaign_stop", "campaign": 2}]
    req["text"] = "增援计划 #2，派2艘"
    it = plan_items(h(req))[0]
    assert it["kind"] == "campaign_add" and it["campaign"] == 2 and "FGT-003" not in it["ships"] and len(it["ships"]) == 2


def test_escort_fleets(lua):
    _, _, h = lua
    r = h(sub_req("编一支近卫队跟着我"))
    it = plan_items(r)[0]
    assert it["kind"] == "fleet" and it["leader"] == "player" and it["role"] == "escort" and len(it["ships"]) == 3
    r = h(sub_req("派2艘战舰护送货船甲"))
    it = plan_items(r)[0]
    assert it["leader"] == "TRD-001" and len(it["ships"]) == 2 and "TRD-001" not in it["ships"]
    req = sub_req("解散舰队 #1")
    req["world"]["own"]["fleets"] = [{"id": 1, "name": "近卫", "leader": "player", "members": ["FGT-002"]}]
    assert plan_items(h(req)) == [{"kind": "fleet_disband", "fleet": 1}]
    # “护送我”只是让这艘船跟随
    assert h(sub_req("护送我"))["actions"] == [{"type": "order", "order": "follow"}]


def test_market_flow(lua):
    rt, _, h = lua
    st = rt.table()
    r = h(sub_req("查一下能量电池和精炼金属的行情"), st)
    assert r["actions"] == [{"type": "market_query", "wares": ["energycells", "refinedmetals"]}]
    ev = {"kind": "market_data", "wares": [
        {"id": "energycells", "name": "能量电池",
         "sells": [{"id": "S1", "station": "太阳能厂", "price": 10, "amount": 5000}],
         "buys": [{"id": "B1", "station": "精炼厂", "price": 18, "amount": 3000}]}],
        "ships": [{"id": "TRD-001", "name": "货船甲", "caps": {"energycells": 2000}}]}
    r = h(sub_req(typ="event", event=ev), st)
    assert "16,000" in r["reply"] and r["suggest"][0] == "就跑第 1 条"
    r = h(sub_req("就跑第1条"), st)
    assert plan_items(r) == [{"kind": "trade_run", "ship": "TRD-001", "ware": "energycells", "warename": "能量电池",
                              "buy_at": "S1", "sell_at": "B1", "amount": 2000, "buy_price": 10, "sell_price": 18}]
    # 确认词：有计划时提示点执行
    assert "执行" in h(sub_req("好的"), st)["reply"]


def test_capture(lua):
    _, _, h = lua
    tg = {"name": "海盗航母", "size": "XL", "capturable": True, "own": False}
    it = plan_items(h(sub_req("把它抢下来", target=tg)))[0]
    assert it["kind"] == "capture" and it["boarders"] == ["FGT-003"] and "FGT-003" not in it["escorts"]
    assert h(sub_req("夺下", target={"name": "小船", "size": "S"}))["actions"] == []
    # 不用选中：先列出附近能夺的大船，再按编号点名
    req = sub_req("夺船", role="governor")
    req["world"]["own"]["capturables"] = [{"id": "PIR-777", "name": "海盗 航母", "faction": "海盗", "size": "XL", "km": 12},
                                          {"id": "PIR-778", "name": "海盗 驱逐舰", "faction": "海盗", "size": "L", "km": 20}]
    r = h(req)
    assert r["actions"] == [] and "PIR-777" in r["reply"] and r["suggest"][0] == "夺下 PIR-777"
    req["text"] = "夺下 PIR-778"
    it = plan_items(h(req))[0]
    assert it["target_id"] == "PIR-778" and it["target"] == "海盗 驱逐舰" and it["boarders"] == ["FGT-003"]
    req["text"] = "把那艘航母抢下来"
    assert plan_items(h(req))[0]["target_id"] == "PIR-777"


def test_scout_and_refit(lua):
    _, _, h = lua
    it = plan_items(h(sub_req("派一艘船去找博隆")))[0]
    assert it["task"] == "scout" and it["faction"] == "boron" and len(it["ships"]) == 1
    it = plan_items(h(sub_req("灰鲭鲨改装高配")))[0]
    assert it == {"kind": "assign", "task": "refit", "ships": ["FGT-002"], "grade": "high"}


def test_events_and_greet(lua):
    _, _, h = lua
    r = h(sub_req(typ="greet", text=""))
    assert r["reply"] and r["suggest"] and r["actions"] == []
    r = h(sub_req(typ="event", text="", event={"kind": "own_ship_attacked", "attacker": "Xenon K", "sector": "阿尔贡主星"}))
    assert "Xenon K" in r["reply"] and "反击" in r["suggest"]
    r = h(sub_req(typ="event", text="", event={"kind": "ops_report", "scope": "station", "name": "电池2",
                                                "issues": [{"kind": "no_manager"}]}))
    assert "没有经理" in r["reply"] and r["suggest"][0] == "给电池2派经理拨款"
    # 总督查行情的回执：离线不会出现，安静跳过（巡视见下面的 test_governor_*）
    r = h(sub_req(role="governor", typ="event", event={"kind": "governor_market"}))
    assert r["gov"] is True and r["report"] is False and r["actions"] == []


def test_help_split_online_only_and_unknown_examples(lua):
    """2026-11-08 P0-5：离线帮助要分清“离线能办/需要在线”，没听懂时给示例；命令句不能被帮助吞掉。"""
    _, _, h = lua
    r = h(sub_req("帮助"))
    assert "离线模式能办" in r["reply"] and "在线" in r["reply"]
    assert "买模块蓝图" in r["reply"] and "卖船" in r["reply"]   # 标在“需要在线”那行
    assert "Ctrl+Shift+C" in r["reply"]
    r = h(sub_req("今天天气不错啊哈哈哈"))
    assert any("我的船都在哪" in x for x in (r.get("suggest") or []))
    # “帮助我攻击那艘船”是命令，不能回帮助清单
    r = h(sub_req("帮助我攻击那艘船"))
    assert "离线模式能办" not in r["reply"]


def test_unknown_help_bye(lua):
    _, _, h = lua
    r = h(sub_req("天气不错"))
    assert r["actions"] == [] and "帮助" in r["suggest"]
    assert "汇报情况" in h(sub_req("帮助"))["reply"]
    assert h(sub_req("没事了"))["actions"] == [{"type": "end_conversation"}]
    r = h(sub_req("汇报情况"))
    assert "闲着" in r["reply"] and "受损" in r["reply"] and "没有经理" in r["reply"]


def test_asset_query_location(lua):
    """2026-11-08 P0-1 资产查询：点名问某艘船在哪/怎么样，按真实数据回答，不产生动作。"""
    _, _, h = lua
    r = h(sub_req("货船甲在哪"))
    assert "TRD-001" in r["reply"] and "货船甲" in r["reply"] and "阿尔贡主星" in r["reply"]
    assert r["actions"] == []
    r = h(sub_req("水虎鱼怎么样了"))
    assert "FGT-001" in r["reply"] and "40%" in r["reply"] and r["actions"] == []


def test_asset_query_idle(lua):
    _, _, h = lua
    r = h(sub_req("哪几艘船闲着"))
    assert "TRD-001" in r["reply"] and "MIN-001" in r["reply"]
    # 编在站里的（TRD-003）和巡逻中的（FGT-003）不算空闲
    assert "TRD-003" not in r["reply"] and "FGT-003" not in r["reply"]
    assert r["actions"] == []


def test_asset_query_damaged(lua):
    _, _, h = lua
    r = h(sub_req("哪些船受损"))
    assert "FGT-001" in r["reply"] and "40%" in r["reply"] and "TRD-001" not in r["reply"]
    assert r["actions"] == []
    # 带命令的句子照旧走命令流程，不能被查询拦住
    r2 = h(sub_req("受损的船去修理"))
    assert r2["actions"] != []


def test_asset_query_summary_and_all_positions(lua):
    _, _, h = lua
    r = h(sub_req("我有几艘船"))
    assert "9 艘" in r["reply"] and "闲着" in r["reply"] and "受损" in r["reply"]
    r = h(sub_req("我的船都在哪"))
    assert "TRD-001" in r["reply"] and "阿尔贡主星" in r["reply"] and r["actions"] == []
    # 评审补的漏句：「船都在哪」「查一下受损的船」「帮我找货船甲」
    assert "TRD-001" in h(sub_req("船都在哪"))["reply"]
    assert "FGT-001" in h(sub_req("查一下受损的船"))["reply"]
    assert "货船甲" in h(sub_req("帮我找货船甲"))["reply"]


def test_asset_query_wait_order_is_idle_and_commander_shown(lua):
    """评审 RISK 2：保持位置（MoveWait）要算空闲，显示也不能写“任务：保持位置”；上级显示名称+隶属关系。"""
    _, _, h = lua
    r = sub_req("哪几艘船闲着")
    r["world"]["own"]["fleet"][3].update({"order": "保持位置", "orderid": "MoveWait"})
    out = h(r)
    assert "MIN-001" in out["reply"]  # orderid=MoveWait
    r = sub_req("哪几艘船闲着")
    r["world"]["own"]["fleet"][3].update({"order": "保持位置", "orderid": "MoveWait"})
    r["world"]["own"]["fleet"][3]["cmd"] = "STA-001"  # 有上级 → 不算空闲
    assert "MIN-001" not in h(r)["reply"]
    r = h(sub_req("货船丙在哪"))
    assert "TRD-003" in r["reply"] and "隶属 电池2（贸易）" in r["reply"]


def test_asset_query_does_not_swallow_commands(lua):
    """评审 RISK 1：带命令词的句子不能被资产查询拦成“只读回答”。"""
    _, _, h = lua
    cmd_sentences = [
        "你自己决定派多少艘船去贸易",
        "派多少艘船去贸易",
        "把我受损的船派去哪条路线贸易",
        "把货船甲的任务改成待命",
        "货船甲的任务改成贸易",
        "闲着的货船去圣殿贸易",
        # 复检补的跟随/护航类
        "找货船甲过来",
        "看看货船甲给我跟上",
        "找货船甲护航",
    ]
    for text in cmd_sentences:
        r = h(sub_req(text))
        assert "闲着的船（" not in r["reply"], text
        assert "受损的船（" not in r["reply"], text
        assert "你名下这些船" not in r["reply"], text
        assert "船的位置：" not in r["reply"], text
    # 这些句子原来都会出计划，不能被拦成“什么都不做”
    for text in cmd_sentences:
        assert h(sub_req(text))["actions"] != [], text


def test_asset_query_not_buildings_and_compound_queries(lua):
    """复检补：船坞/工厂不能被当成“船在哪”；行情+查询混在一句时行情动作不能丢。"""
    _, _, h = lua
    r = h(sub_req("船坞在哪"))
    assert "船的位置：" not in r["reply"]
    r = h(sub_req("最近的船坞在哪"))
    assert "船的位置：" not in r["reply"]
    r = h(sub_req("查一下能量电池的行情，哪几艘船闲着"))
    assert any(a.get("type") == "market_query" for a in r["actions"])





BLUEPRINT_FIXTURE = {
    "count": 42, "mods": 1, "total": 50,
    "has": [{"id": "module_gen_prod_energycells_01", "name": "能量电池生产模块"}],
    "missing": [
        {"id": "module_gen_prod_hullparts_01", "name": "船体部件生产模块", "price": 12345678, "fac": "argon",
         "licensed": True},
        {"id": "module_gen_prod_claytronics_01", "name": "黏土电子生产模块", "price": 22334455, "fac": "paranid",
         "licensed": False, "lic": "station_gen_intermediate 许可证"},
    ],
}


def test_blueprint_query(lua):
    """2026-11-08 P0-2a 蓝图查询（离线）：查缺哪些/多少钱/已有；买蓝图这一版明确说没学会。"""
    _, _, h = lua

    def req(text):
        r = sub_req(text)
        r["world"]["own"]["blueprints"] = copy.deepcopy(BLUEPRINT_FIXTURE)
        return r

    r = h(req("缺哪些蓝图"))
    assert "船体部件生产模块" in r["reply"] and "12,345,678" not in r["reply"] and "12345678" in r["reply"]
    assert r["actions"] == []
    r = h(req("黏土电子蓝图多少钱"))
    assert "22334455" in r["reply"] and "许可证" in r["reply"] and "paranid" in r["reply"]
    r = h(req("能量电池蓝图多少钱"))
    assert "能量电池生产模块" in r["reply"] and "已经有" in r["reply"]
    r = h(req("我有哪些蓝图"))
    assert "能量电池生产模块" in r["reply"] and r["actions"] == []
    r = h(req("买船体部件蓝图"))
    assert r["actions"] and r["actions"][0]["type"] == "plan"
    item = r["actions"][0]["items"][0]
    assert item["kind"] == "blueprint" and item["wares"] == ["module_gen_prod_hullparts_01"]
    assert "计划" in r["reply"]
    # 需要许可证的蓝图不能直接买
    r = h(req("买黏土电子蓝图"))
    assert r["actions"] == [] and "许可证" in r["reply"]
    # 否定句（"别买蓝图"）不能被当成购买指令
    r = h(req("别买蓝图"))
    assert not any(it.get("kind") == "blueprint" for a in r["actions"] for it in (a.get("items") or []))
    # 评审 R1：提到“蓝图”但其实是别的命令/否定句，不能当查询拦下来
    for text in ("派 3 艘货船去贸易，别管蓝图",
                 "买 2 艘货船，蓝图以后再说",
                 "跟着我，蓝图以后再说"):
        r = h(req(text))
        assert r["actions"] != [], text
        assert "买蓝图的功能" not in r["reply"], text
        assert "还缺 " not in r["reply"], text
    r = h(req("查一下能量电池的行情，蓝图的事等等"))
    assert any(a.get("type") == "market_query" for a in r["actions"])


def npc_req(text="", typ="chat", relation=0.0, world=None, faction="argon", event=None):
    r = {"type": typ, "id": 9, "text": text, "npc": {"id": "argon:X", "name": "约翰", "role": "ship_captain",
                                                       "faction": faction, "ship": "灯塔"},
         "player": {"relation": relation, "credits": 1}, "world": {"npc": world or {}}}
    if event:
        r["event"] = event
    return r


def test_npc(lua):
    _, _, h = lua
    assert h(npc_req(typ="greet"))["reply"]
    r = h(npc_req("我想跟你做笔生意", world={"cargo": [{"ware": "能量电池", "amount": 100}]}))
    assert "能量电池" in r["reply"]
    r = h(npc_req("最近这一带有什么值得注意的消息吗？", world={"enemies_nearby": 4}))
    assert "4" in r["reply"]
    assert h(npc_req("再见"))["actions"] == [{"type": "end_conversation"}]
    r = h(npc_req(typ="event", event={"kind": "player_attacked_you"}))
    assert r["reply"] and r["actions"] == []


# ---------------- ai_comms.lua 的分流：离线 / 管道断了改走离线 / 在线出错改走离线 ----------------
STUBS = r"""
events = {}
blackboard = {}
function AddUITriggeredEvent(screen, control, value)
  table.insert(events, {screen = screen, control = control, value = value})
end
function GetNPCBlackboard(id, key) return blackboard[key] end
function SetNPCBlackboard(id, key, v) blackboard[key] = v end
function DebugError(msg) last_error = msg end
"""


@pytest.fixture
def bridge():
    rt = lupa_mod.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(STUBS)
    rt.execute(OFFLINE_FILE.read_text(encoding="utf-8"))        # 同 ui.xml：先加载离线模块（放进全局）
    mod = rt.execute(LUA_FILE.read_text(encoding="utf-8"))
    mod.L.player_id = 1
    g = rt.globals()

    def send(req, mode=None, pipedown=None):
        g.blackboard["$ai_comms_mode"] = mode
        g.blackboard["$ai_comms_pipedown"] = pipedown
        g.blackboard["$ai_comms_request"] = mod.decode(json.dumps(req, ensure_ascii=False))
        # 模拟 MD 表：键带 $
        rt.execute("""
          local function dollar(t)
            if type(t) ~= 'table' then return t end
            local o = {}
            for k, v in pairs(t) do
              if type(k) == 'string' then o['$' .. k] = dollar(v) else o[k] = dollar(v) end
            end
            return o
          end
          blackboard['$ai_comms_request'] = dollar(blackboard['$ai_comms_request'])
          events = {}
        """)
        mod.L.Encode()
        return [(e.control, e.value) for e in g.events.values()]

    return rt, mod, g, send


def test_bridge_modes(bridge):
    rt, mod, g, send = bridge
    req = sub_req("跟着我")
    # 默认 auto、管道正常 → 交给管道
    ev = send(req)
    assert ev[0][0] == "encoded"
    # 离线模式 → 直接回复
    ev = send(req, mode="offline")
    assert ev[0][0] == "response"
    r = json.loads(mod.encode(ev[0][1]))
    assert r["actions"] == [{"type": "order", "order": "follow"}] and r["id"] == 7 and r["offline"] is True
    # auto + 管道断了 → 离线；但 ping 照样试管道
    assert send(req, pipedown=True)[0][0] == "response"
    assert send({"type": "ping", "id": 1}, pipedown=True)[0][0] == "encoded"
    # online → 一律管道
    assert send(req, mode="online", pipedown=True)[0][0] == "encoded"


def test_bridge_fallbacks(bridge):
    rt, mod, g, send = bridge
    send(sub_req("跟着我"))                      # auto，发往管道
    g.events = rt.table()
    mod.L.Fallback()                             # MD：管道 ERROR
    r = json.loads(mod.encode(g.events[1].value))
    assert r["actions"] == [{"type": "order", "order": "follow"}]
    # 在线回了错误 → 这句改用离线回答，并在提示里说明
    g.events = rt.table()
    mod.L.Decode(None, json.dumps({"type": "error", "message": "AI 请求失败: 401", "id": 7}))
    r = json.loads(mod.encode(g.events[1].value))
    assert r["type"] == "reply" and "401" in r["notes"][0]
    # online 模式下不改走离线
    send(sub_req("跟着我"), mode="online")
    g.events = rt.table()
    mod.L.Decode(None, json.dumps({"type": "error", "message": "x", "id": 7}))
    assert json.loads(mod.encode(g.events[1].value))["type"] == "error"


# ---------------- 总督维克托：离线规则大脑 ----------------
def gov_req(issues=None, threats=None, kind="governor_tick", credits=50_000_000, t=1000, extra=None):
    ev = {"kind": kind, "issues": issues or [], "threats": threats or [], "results": [], "reserve": 1_000_000}
    ev.update(extra or {})
    r = sub_req(role="governor", typ="event", event=ev, credits=credits)
    r["game_time"] = t
    r["npc"]["name"] = "维克托"
    return r


def all_items(r, ask=False):
    return [i for a in r["actions"] if a["type"] == "plan" and bool(a.get("ask")) == ask for i in a["items"]]


SHORT = [{"kind": "short_wares", "id": "STA-001", "name": "电池2",
          "wares": [{"id": "ore", "name": "矿石", "count": 10, "target": 1000},
                    {"id": "microchips", "name": "微芯片", "count": 5, "target": 500}]}]


def test_governor_first_tick(lua):
    rt, _, h = lua
    st = rt.table()
    r = h(gov_req([{"kind": "no_manager", "id": "STA-001", "name": "电池2"}] + SHORT), st)
    assert r["gov"] is True and r["report"] is True and r["id"] == 7
    items = all_items(r)
    assert {"kind": "staff", "station": "STA-001"} in items
    assert {"kind": "assign", "task": "station_mine", "ships": ["MIN-001"], "station": "STA-001"} in items   # 固体矿船才挖矿石
    assert {"kind": "assign", "task": "station_trade", "ships": ["TRD-001"], "station": "STA-001"} in items   # 第一次缺货：先补 1 艘
    assert not [a for a in r["actions"] if a["type"] == "market_query"]
    # 排序：派经理（最急）在最前面
    assert items[0]["kind"] == "staff"


def test_governor_escalates_shortage(lua):
    rt, _, h = lua
    st = rt.table()
    h(gov_req(SHORT, t=1000), st)
    # 第二次还缺：查行情（货船也再补一艘）
    r = h(gov_req(SHORT, t=2300), st)
    mq = [a for a in r["actions"] if a["type"] == "market_query"]
    assert mq and set(mq[0]["wares"]) == {"ore", "microchips"}
    # 行情回来：派闲货船从最便宜的卖家买、运回缺货的站（own=true）
    ev = {"wares": [{"id": "microchips", "name": "微芯片",
                     "sells": [{"id": "S9", "station": "芯片厂", "price": 900, "amount": 300},
                               {"id": "S8", "station": "贵芯片厂", "price": 1200, "amount": 900}], "buys": []}],
          "ships": [{"id": "TRD-002", "name": "货船乙", "caps": {"microchips": 400}}]}
    req = gov_req(kind="governor_market", t=2400, extra=ev)
    r = h(req, st)
    run = next(i for i in all_items(r) if i["kind"] == "trade_run")
    assert run["buy_at"] == "S9" and run["sell_at"] == "STA-001" and run["own"] is True and run["amount"] == 300
    # 一直缺、又没闲船：买货船；缺到第 4 次、有蓝图 → 给这座站扩建微芯片生产
    req = gov_req(SHORT, t=6000)
    req["world"]["own"]["stationmods"] = [{"id": "module_gen_prod_microchips_01", "name": "微芯片生产"}]
    for f in req["world"]["own"]["fleet"]:
        f["order"] = "忙"
    seen = []
    for k in range(3):
        req["game_time"] = 6000 + k * 1300
        r = h(req, st)
        seen.append({i["kind"] for i in all_items(r)})
    assert "buy" in seen[0]                  # 第 3 次：买货船、矿船补运力
    assert "expand" in seen[1]               # 第 4 次：扩建微芯片生产


def test_governor_threats_and_garrison(lua):
    rt, _, h = lua
    st = rt.table()
    thr = [{"sector": "阿尔贡主星", "faction": "Xenon", "n": 5, "hostile": True, "guards": 0}]
    r = h(gov_req(threats=thr, kind="governor_alert"), st)
    items = all_items(r)
    assert any(i["kind"] == "assign" and i["task"] == "patrol" and i["sector"] == "阿尔贡主星" for i in items)
    assert "阿尔贡主星" in r["reply"]
    # 同一星区反复挨打、那里有我方站 → 编守站舰队
    # 10 分钟内同一星区再报警：刚派过兵，没有能调的就买战舰
    r = h(gov_req(threats=thr, kind="governor_alert", t=1700), st)
    assert any(i["kind"] == "buy" for i in all_items(r))
    r = h(gov_req(threats=thr, kind="governor_alert", t=2400), st)
    fleet = [i for i in all_items(r) if i["kind"] == "fleet"]
    assert fleet and fleet[0]["leader"] == "STA-001" and fleet[0]["role"] == "escort"
    # 不敌对的势力 → 清剿
    r = h(gov_req(threats=[{"sector": "三圣殿 III", "faction": "SCA", "n": 2, "hostile": False}], kind="governor_alert"), rt.table())
    assert any(i["kind"] == "campaign" and i["sectors"] == ["三圣殿 III"] for i in all_items(r))


def test_governor_idle_and_damage(lua):
    rt, _, h = lua
    r = h(gov_req([{"kind": "ship_damaged", "id": "FGT-001", "name": "水虎鱼", "hull": 40}]), rt.table())
    items = all_items(r)
    assert {"kind": "assign", "task": "repair", "ships": ["FGT-001"]} in items
    mine = {i["sector"]: i["ships"] for i in items if i.get("task") == "mine"}
    assert mine == {"大暗礁": ["MIN-002"], "贫瘠海岸 II": ["MIN-001"]}
    # 站上没有货船（有经理、有生产）→ 先配货船；战舰去有站的星区巡逻（乌贼被指挥官亲自指挥过，不调）
    req = gov_req()
    req["world"]["own"]["stations"][0].update(manager="张经理", prodmods=2, traders=0)
    items = all_items(h(req, rt.table()))
    assert any(i.get("task") == "station_trade" and i["station"] == "STA-001" for i in items)
    patrol = [i for i in items if i.get("task") == "patrol"]
    assert patrol and "FGT-004" not in patrol[0]["ships"]


def test_governor_development(lua):
    rt, _, h = lua
    req = gov_req(credits=300_000_000)
    stn = req["world"]["own"]["stations"][0]
    stn.update(manager="张经理", prodmods=2, traders=2, pids=["energycells"])
    req["world"]["own"]["stationmods"] = [{"id": "module_gen_prod_energycells_01", "name": "能量电池生产"},
                                          {"id": "module_gen_prod_refinedmetals_01", "name": "精炼金属生产"}]
    items = all_items(h(req, rt.table()))
    exp = next(i for i in items if i["kind"] == "expand")
    assert exp["station"] == "STA-001" and exp["module"] == "module_gen_prod_energycells_01" and exp["count"] == 2
    new = next(i for i in items if i["kind"] == "station")
    assert new["module"] == "module_gen_prod_refinedmetals_01" and new["design"] == "template" and new["sector"] == "阿尔贡主星"
    # 钱少就不开工
    req2 = gov_req(credits=10_000_000)
    req2["world"]["own"]["stations"][0].update(manager="张经理", prodmods=2, traders=2, pids=["energycells"])
    req2["world"]["own"]["stationmods"] = req["world"]["own"]["stationmods"]
    assert not [i for i in all_items(h(req2, rt.table())) if i["kind"] in ("expand", "station")]


def test_governor_buys_when_short(lua):
    rt, _, h = lua
    req = gov_req([{"kind": "no_traders", "id": "STA-001", "name": "电池2"}],
                  [{"sector": "阿尔贡主星", "faction": "Xenon", "n": 5, "hostile": True, "guards": 0}], kind="governor_alert")
    for f in req["world"]["own"]["fleet"]:
        f["order"], f["cmd"] = "忙", "XXX-999"      # 都编在别人手下，没有能调的
    r = h(req, rt.table())
    buys = [i for i in all_items(r) if i["kind"] == "buy"]
    # 预算 = (5000 万 - 底线 100 万) × 30% ≈ 1470 万：驱逐舰买不起几艘 → 护卫舰
    assert buys and buys[0]["ship"] == "ship_arg_m_corvette_01_a" and sum(b["count"] for b in buys) <= 6
    # 钱不够就不买，只汇报
    r = h(dict(req, player={"credits": 1_500_000}), rt.table())
    assert r["actions"] == [] and r["report"] is True and "战舰" in r["reply"]


def test_governor_policies(lua):
    rt, _, h = lua
    st = rt.table()
    chat = lambda text: h(sub_req(text, role="governor"), st)
    # 普通命令里的“不要”不算立规矩
    r = chat("派货船甲去大暗礁贸易，不要用矿船")
    assert plan_items(r)[0]["sector"] == "大暗礁" and "禁区" not in r["reply"]
    assert "禁区" in chat("以后不要往黑暗庇护所派船")["reply"]
    assert "不碰" in chat("不要攻击博隆的人")["reply"]
    assert "1000 万" in chat("一千万以下你自己决定，超过要报批")["reply"]
    r = chat("底线留五百万")
    assert r["actions"] == [{"type": "gov_set", "reserve": 5_000_000}]
    r = chat("你有哪些规矩")
    assert "黑暗庇护所" in r["reply"] and "博隆王国" in r["reply"] and "报批" in r["reply"]
    # 巡视：禁区的遇袭不派兵、在禁区打的作战计划停掉；不惹的势力不还手
    req = gov_req(threats=[{"sector": "黑暗庇护所", "faction": "Xenon", "n": 3, "hostile": True},
                           {"sector": "大暗礁", "faction": "博隆王国", "n": 3, "hostile": False}], kind="governor_alert")
    req["world"]["own"]["campaigns"] = [{"id": 3, "sector": "黑暗庇护所", "fleet": ["FGT-003"]}]
    r = h(req, st)
    items = all_items(r)
    assert {"kind": "campaign_stop", "campaign": 3} in items
    assert not [i for i in items if i.get("sector") in ("黑暗庇护所", "大暗礁") or i["kind"] == "campaign"]
    assert "禁区" in r["reply"] and "不还手" in r["reply"]
    # 超过一千万的事 → 报批计划（ask），不自动执行
    req = gov_req(credits=300_000_000, t=5000)
    req["world"]["own"]["stationmods"] = [{"id": "module_gen_prod_refinedmetals_01", "name": "精炼金属生产"}]
    r = h(req, st)
    asked = all_items(r, ask=True)
    assert any(i["kind"] == "station" for i in asked) and not any(i["kind"] == "station" for i in all_items(r))
    # 工作记录
    assert "最近的活儿" in chat("你最近做了什么")["reply"]
    assert "作废" in chat("清空规矩")["reply"]


def test_governor_quiet_when_nothing(lua):
    rt, _, h = lua
    req = gov_req()
    for f in req["world"]["own"]["fleet"]:
        f["order"] = "忙"
    r = h(req, rt.table())
    assert r["actions"] == [] and r["report"] is False


def test_bridge_saves_governor_memory(bridge):
    rt, mod, g, send = bridge
    send(sub_req("不要往黑暗庇护所派船", role="governor"), mode="offline")
    raw = g.blackboard["$ai_comms_offline_mem"]
    assert "黑暗庇护所" in raw
    # 重新加载 UI（新的 Lua 会话）：规矩还在
    mod.L.offline_state = rt.table()
    mod.L.offline_loaded = False
    ev = send(sub_req("你有哪些规矩", role="governor"), mode="offline")
    assert "黑暗庇护所" in json.loads(mod.encode(ev[0][1]))["reply"]


# ---------------------------------------------------------------- 2026-11-06 空间站生产明细（实时产量/消耗）
RATED_STATION = {"id": "STA-001", "name": "电池2", "sector": "阿尔贡主星", "products": ["能量电池"],
                 "manager": "苏苏", "money": 0, "opmoney": 0, "rates": True, "pwait": 1, "pfull": 0,
                 "wares": [
                     {"id": "energycells", "name": "能量电池", "kind": "product", "stock": 950, "target": 1000,
                      "prod": 3000, "prodfull": 3000, "cons": 0},
                     # 库存还有目标的 40%（Gov Scan 不会报），但每小时净耗 1200 → 半小时就用光
                     {"id": "ore", "name": "矿石", "kind": "resource", "stock": 600, "target": 1500,
                      "prod": 0, "prodfull": 0, "cons": 1200},
                     {"id": "silicon", "name": "硅", "kind": "resource", "stock": 5000, "target": 5000,
                      "prod": 0, "prodfull": 0, "cons": 100},
                 ]}


def test_status_report_uses_live_rates(lua):
    _, _, h = lua
    req = sub_req("汇报情况")
    req["world"]["own"]["stations"] = [copy.deepcopy(RATED_STATION)]
    r = h(req)
    assert "电池2：" in r["reply"]
    assert "矿石 不到 1 小时就用光（每小时净耗 1,200）" in r["reply"]
    assert "能量电池 快堆满了" in r["reply"]
    assert "1 个模块缺原料停工" in r["reply"]
    assert "硅" not in r["reply"]              # 没问题的货不提


def test_status_report_all_fine(lua):
    _, _, h = lua
    st = copy.deepcopy(RATED_STATION)
    st["pwait"] = 0
    st["wares"] = [st["wares"][2]]             # 只剩没问题的硅
    req = sub_req("汇报情况")
    req["world"]["own"]["stations"] = [st]
    assert "各站原料和库存都正常" in h(req)["reply"]


def test_governor_acts_on_rates_before_scan_notices(lua):
    rt, _, h = lua
    st = rt.table()
    req = gov_req([], t=1000)                  # Gov Scan 没报任何问题
    req["world"]["own"]["stations"] = [copy.deepcopy(RATED_STATION)]
    r = h(req, st)
    items = all_items(r)
    # 矿石一小时内用光：直接升到第 2 档 → 编矿船 + 查行情
    assert any(i["kind"] == "assign" and i["task"] == "station_mine" and i.get("station") == "STA-001" for i in items), items
    mq = [a for a in r["actions"] if a["type"] == "market_query"]
    assert mq and "ore" in mq[0]["wares"]
    # 产品快堆满 → 也当成 products_full 处理（编货船去卖）
    assert any(i["kind"] == "assign" and i["task"] == "station_trade" and i.get("station") == "STA-001" for i in items), items


def test_governor_without_rates_unchanged(lua):
    rt, _, h = lua
    st = rt.table()
    stn = copy.deepcopy(RATED_STATION)
    stn.pop("rates")
    for w in stn["wares"]:
        for k in ("prod", "prodfull", "cons"):
            w.pop(k)
    req = gov_req([], t=1000)
    req["world"]["own"]["stations"] = [stn]
    r = h(req, st)
    # 旧版游戏端：矿石 600/1500 不算缺（> 20%），只有产品 95% 算堆满
    assert not [a for a in r["actions"] if a["type"] == "market_query"]
    assert not any(i.get("task") == "station_mine" for i in all_items(r))


# ---------------------------------------------------------------- 2026-11-06 总督自动执行开关
def test_offline_governor_advise_mode(lua):
    rt, _, h = lua
    st = rt.table()
    issues = [{"kind": "no_manager", "id": "STA-001", "name": "电池2"}] + SHORT
    req = gov_req(issues, t=1000, extra={"auto": False})
    r = h(req, st)
    assert r["actions"] == [] and r["report"] is True and r.get("advise") is True
    assert r["reply"].startswith("自动执行关着，我没动手。建议你：")
    assert "给电池2派经理" in r["reply"] and "派了" not in r["reply"]
    # 重新打开：同样的问题马上照常处理（建议没有记成“刚做过”）
    r2 = h(gov_req(issues, t=1100), st)
    assert {"kind": "staff", "station": "STA-001"} in all_items(r2)


def test_offline_gov_chat_auto_switch(lua):
    _, _, h = lua
    off = h(sub_req("先别自动执行了，我自己来管", role="governor"))
    assert {"type": "gov_set", "auto": False} in off["actions"]
    on = h(sub_req("恢复自动", role="governor"))
    assert {"type": "gov_set", "auto": True} in on["actions"]


# ---- 2026-11-10 用户：总督说给站转了运营资金，其实没转（账上钱不够）----

LOWF = [{"kind": "low_funds", "id": "STA-001", "name": "电池2", "money": 0, "need": 800000}]


def test_governor_no_money_does_not_claim_funding(lua):
    rt, _, h = lua
    r = h(gov_req(LOWF, credits=200_000), rt.table())          # 余额低于底线
    assert {"kind": "staff", "station": "STA-001"} not in all_items(r)
    assert "补了运营资金" not in r["reply"] and "没拨" in r["reply"]


def test_governor_partial_money_says_so(lua):
    rt, _, h = lua
    r = h(gov_req(LOWF, credits=1_300_000), rt.table())        # 可支配 30 万 < 缺口 80 万
    assert {"kind": "staff", "station": "STA-001"} in all_items(r)
    assert "能拨多少拨多少" in r["reply"] and "补了运营资金" not in r["reply"]


def test_governor_enough_money_funds(lua):
    rt, _, h = lua
    r = h(gov_req(LOWF), rt.table())
    assert {"kind": "staff", "station": "STA-001"} in all_items(r)
    assert "安排补运营资金" in r["reply"]


# ---- 2026-11-10 用户：电池厂堆了一千多万的货卖不出去，总督又在同星区建电池厂 ----

def _dev_req(stock):
    req = gov_req(credits=300_000_000)
    req["world"]["own"]["stations"][0].update(
        manager="张经理", prodmods=2, traders=2, pids=["energycells"],
        wares=[{"id": "energycells", "name": "能量电池", "kind": "product", "stock": stock, "target": 100000}])
    req["world"]["own"]["stationmods"] = [{"id": "module_gen_prod_energycells_01", "name": "能量电池生产"}]
    return req


def test_governor_no_expand_when_product_piles_up(lua):
    rt, _, h = lua
    assert not [i for i in all_items(h(_dev_req(95000), rt.table())) if i["kind"] in ("expand", "station")]
    assert [i for i in all_items(h(_dev_req(20000), rt.table())) if i["kind"] == "expand"]    # 卖得动才扩建


def test_governor_no_second_plant_before_first_produces(lua):
    rt, _, h = lua
    st = rt.table()
    req = gov_req(credits=300_000_000)
    req["world"]["own"]["stations"][0].update(manager="张经理", prodmods=2, traders=2, pids=["hullparts"])
    req["world"]["own"]["stationmods"] = [{"id": "module_gen_prod_energycells_01", "name": "能量电池生产"}]
    assert [i for i in all_items(h(req, st)) if i["kind"] == "station"]
    req["game_time"] = 1000 + 2 * 3600        # 两小时后新厂还在建（还没有产品）：不再建第二座电池厂
    assert not [i for i in all_items(h(req, st)) if i["kind"] == "station"]

def test_offline_english_orders_and_responses(lua):
    _, _, h = lua
    r = h(sub_req("Follow me"))
    assert r["actions"] == [{"type": "order", "order": "follow"}]
    # 2026-11-13：离线英文的确认语后来改成了几种更自然的回答（原来是把玩家的话原样复述），
    # 台词是随机挑的，这里接受全部四种。
    assert r["reply"] in (
        "On my way. I'll stay close.",
        "Copy that-I'll keep pace with your ship.",
        "Understood. I'll follow and watch your flank.",
        "Right behind you, commander.",
    )
    assert r["suggest"] == ["Report status", "Follow me", "Repair damaged ships", "Help"]

    req = sub_req("Send 2 traders to Argon Prime to trade")
    req["world"]["own"]["sectors"].append("Argon Prime")
    r = h(req)
    assert plan_items(r) == [{
        "kind": "assign", "task": "trade", "ships": ["TRD-001", "TRD-002"], "sector": "Argon Prime",
    }]
    assert r["reply"].startswith("Plan ready for review:")
    assert "Confirm it in the panel" in r["reply"]

    r = h(sub_req("Status report"))
    assert r["reply"].startswith("Fleet status:")
    assert "ships" in r["reply"] and "stations" in r["reply"]


def test_offline_english_language_persists_for_events(lua):
    rt, _, h = lua
    st = rt.table()
    h(sub_req("Help"), st)
    r = h(sub_req("", typ="event", event={"kind": "ships_built", "names": "New ship"}), st)
    assert r["reply"] == "New ships completed: New ship. Would you like me to assign them?"
    assert all(not any("\u4e00" <= ch <= "\u9fff" for ch in item) for item in r["suggest"])


def test_offline_english_governor_rules(lua):
    rt, _, h = lua
    st = rt.table()
    req = sub_req("Never send ships to Argon Prime", role="governor")
    req["world"]["own"]["sectors"].append("Argon Prime")
    r = h(req, st)
    assert "standing rule" in r["reply"]
    r = h(sub_req("What are my rules", role="governor"), st)
    assert "Avoid sectors: Argon Prime" in r["reply"]


def test_offline_english_notes_have_no_chinese(lua):
    """英文离线：校验提示（notes）也必须是英文，不能漏中文。"""
    _, _, h = lua
    req = sub_req("Send 10 traders to Argon Prime to trade")
    # 给英文场景一套英文地名，避免测试因为动态的游戏名（中文）误报
    req["npc"]["sector"] = "Argon Prime"
    req["world"]["own"]["sectors"] = ["Argon Prime", "Trinity Sanctum III", "Great Reef", "Dark Shelter", "Barren Shores II"]
    r = h(req)
    assert r.get("notes"), r
    for note in r["notes"]:
        assert not any("\u4e00" <= ch <= "\u9fff" for ch in note), (note, r)


def test_offline_english_text_is_ascii(lua):
    """英文界面字体缺字形：回复/建议里不能有弯引号、长破折号等。"""
    _, _, h = lua
    r = h(sub_req("Follow me"))
    assert all(ord(ch) < 128 for ch in r["reply"]), r["reply"]
    assert all(ord(ch) < 128 for ch in " ".join(r["suggest"])), r["suggest"]


