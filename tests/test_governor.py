import json

from ai_comms_core import governor
from ai_comms_core.config import DEFAULTS
from ai_comms_core.engine import Engine
from ai_comms_core.llm import MockLLM
from ai_comms_core.memory import MemoryStore


def own(gov_is=True, on=True):
    return {
        "self": "HQ-001",
        "gov": {"is": gov_is, "on": on, "reserve": 1000000, "every": 10},
        "sectors": ["Argon Prime", "Black Hole Sun"],
        "fleet": [
            {"id": "TRD-001", "name": "Mercury", "size": "M", "purpose": "trade", "sector": "Argon Prime", "order": ""},
            {"id": "TRD-002", "name": "Courier", "size": "M", "purpose": "trade", "sector": "Argon Prime", "order": "", "cmd": "PLR-009"},
            {"id": "WAR-001", "name": "Nemesis", "size": "M", "purpose": "fight", "sector": "Argon Prime", "hull": 30},
            {"id": "WAR-002", "name": "Elite", "size": "S", "purpose": "fight", "sector": "Black Hole Sun"},
        ],
        "stations": [
            {"id": "HQ-001", "name": "总部", "sector": "Argon Prime", "products": [], "manager": "安娜"},
            {"id": "ECF-001", "name": "能量电池厂", "sector": "Argon Prime", "products": ["能量电池"], "prodmods": 2,
             "manager": "", "money": 0, "opmoney": 500000, "traders": 0, "miners": 0},
        ],
        "yards": [{"name": "Wharf", "sector": "Argon Prime", "ships": [{"id": "ship_arg_m_trans_container_01_a", "name": "Mercury", "price": 900000}]}],
        "fleets": [{"id": 1, "name": "护卫队", "role": "escort", "leader": "player", "members": ["WAR-002"]}],
        "factions": [{"id": "xenon", "name": "Xenon", "enemy": True, "sectors": []},
                     {"id": "argon", "name": "Argon", "enemy": False, "sectors": ["Argon Prime"]}],
    }


def gov_req(kind="governor_tick", gt=1000.0, ev=None, gov_is=True):
    e = {"kind": kind, "reserve": 1000000}
    e.update(ev or {})
    return {"type": "event", "id": 11, "save_id": "Alex", "game_time": gt,
            "npc": {"id": "player:HQ-001", "name": "安娜", "role": "own_station", "faction": "player", "ship": "总部",
                    "sector": "Argon Prime"},
            "player": {"name": "Alex", "relation": 0.0, "credits": 50_000_000},
            "world": {"own": own(gov_is)}, "event": e}


def old_cfg(**kw):
    """2026-11-03 之前的行为：每次巡视都问模型、总督开思考。老测试用它，省 token 的新行为另有测试。"""
    cfg = dict(DEFAULTS, governor_idle_every=1, thinking=dict(DEFAULTS["thinking"], governor=True))
    cfg.update(kw)
    return cfg


def make_engine(tmp_path, responses, cfg=None):
    llm = MockLLM(responses)
    return Engine(cfg or old_cfg(), llm, MemoryStore(tmp_path), log=lambda *_: None), llm


def call(eng, req):
    return json.loads(eng.handle_raw(json.dumps(req, ensure_ascii=False)))


def test_tick_prompt_and_auto_plan(tmp_path):
    eng, llm = make_engine(tmp_path, [{
        "reply": "给能量电池厂派了经理和一艘货船，Nemesis 去修理。", "report": True,
        "actions": [{"type": "staff_station", "station": "ECF-001"},
                    {"type": "assign", "ships": ["TRD-001"], "task": "station_trade", "station": "ECF-001"},
                    {"type": "assign", "ships": ["WAR-001"], "task": "repair"}]}])
    ev = {"issues": [{"kind": "no_manager", "id": "ECF-001", "name": "能量电池厂", "sector": "Argon Prime"},
                     {"kind": "ship_damaged", "id": "WAR-001", "name": "Nemesis", "hull": 30, "repair": 120000}],
          "results": ["（已下令：1 艘船 去修理）"]}
    r = call(eng, gov_req(ev=ev))
    assert r["gov"] is True and r["report"] is True and r["id"] == 11
    plan = [a for a in r["actions"] if a["type"] == "plan"][0]
    kinds = [(i["kind"], i.get("task")) for i in plan["items"]]
    assert ("staff", None) in kinds and ("assign", "station_trade") in kinds and ("assign", "repair") in kinds
    sysp = llm.calls[0]["messages"][0]["content"]
    user = llm.calls[0]["messages"][1]["content"]
    assert "总督" in sysp and "安全底线 1,000,000" in sysp and "可支配约 49,000,000" in sysp
    assert "没有经理" in user and "Nemesis 船体 30%" in user and "已下令" in user
    # 工作记录单独存，不进总部经理的聊天记忆
    mem = MemoryStore(tmp_path).load("Alex", governor.GOV_NPC_ID)
    assert mem["log"] and "能量电池厂" in mem["log"][-1]["text"]
    assert MemoryStore(tmp_path).load("Alex", "player:HQ-001")["turns"] == []


def test_dedup_same_ship_within_window(tmp_path):
    act = {"reply": "派 Nemesis 去修理。", "actions": [{"type": "assign", "ships": ["WAR-001"], "task": "repair"}]}
    eng, _ = make_engine(tmp_path, [act, act, act])
    r1 = call(eng, gov_req(gt=1000))
    assert any(a["type"] == "plan" for a in r1["actions"])
    r2 = call(eng, gov_req(gt=1300))
    assert not any(a["type"] == "plan" for a in r2["actions"]) and r2["report"] is False
    r3 = call(eng, gov_req(gt=1000 + governor.DEDUP_SECONDS + 10))
    assert any(a["type"] == "plan" for a in r3["actions"])


def test_forbidden_actions_dropped(tmp_path):
    eng, _ = make_engine(tmp_path, [{"reply": "开战！", "actions": [
        {"type": "capture", "boarders": ["WAR-001"]},
        {"type": "campaign", "goal": "war", "faction": "argon", "ships": ["WAR-001"]},
        {"type": "campaign", "goal": "clear", "faction": "argon", "sectors": ["Argon Prime"], "ships": ["WAR-001"]},
        {"type": "disband_fleet", "fleet": 1},
        {"type": "assign", "ships": ["WAR-002"], "task": "patrol", "sector": "Argon Prime"},   # 舰队里的船
        {"type": "assign", "ships": ["TRD-002"], "task": "trade", "sector": "Argon Prime"},    # 隶属别人
        {"type": "order", "order": "follow"}]}])
    r = call(eng, gov_req())
    assert not any(a["type"] == "plan" for a in r["actions"])
    assert r["report"] is False


def test_campaign_clear_enemy_allowed(tmp_path):
    eng, _ = make_engine(tmp_path, [{"reply": "清剿异种。", "actions": [
        {"type": "campaign", "goal": "clear", "sectors": ["Black Hole Sun"], "ships": ["WAR-001"], "targets": "all"}]}])
    r = call(eng, gov_req())
    item = [a for a in r["actions"] if a["type"] == "plan"][0]["items"][0]
    assert item["kind"] == "campaign" and item["goal"] == "clear" and item["targets"] == "ships"


def test_buy_capped_and_project_rules(tmp_path):
    eng, _ = make_engine(tmp_path, [{"reply": "买船。", "actions": [
        {"type": "buy", "yard": 1, "ship": "ship_arg_m_trans_container_01_a", "count": 10}]}])
    r = call(eng, gov_req())
    item = [a for a in r["actions"] if a["type"] == "plan"][0]["items"][0]
    assert item["count"] == governor.MAX_BUY_SHIPS
    # 有站在施工就不开新工程
    req = gov_req()
    req["world"]["own"]["stations"][1]["building"] = True
    eng2, _ = make_engine(tmp_path / "b", [{"reply": "扩建。", "actions": [
        {"type": "expand_station", "station": "ECF-001", "product": "module_gen_prod_energycells_01", "modules": 1}]}])
    r2 = call(eng2, req)
    assert not any(a["type"] == "plan" for a in r2["actions"])


def test_market_flow(tmp_path):
    market = {"wares": [{"id": "energycells", "name": "能量电池", "sells": [{"id": "SEL-001", "station": "卖家", "price": 12, "amount": 5000}],
                         "buys": []}], "ships": [], "sectors": 5}
    eng, llm = make_engine(tmp_path, [
        {"reply": "查一下货源。", "report": False, "actions": [{"type": "market_query", "wares": ["能量电池"]}]},
        {"reply": "派 Mercury 去买电池运回厂里。", "actions": [
            {"type": "market_query", "wares": ["水"]},
            {"type": "trade_run", "ship": "TRD-001", "ware": "energycells", "buy_at": "SEL-001", "sell_at": "ECF-001", "amount": 3000}]}])
    r1 = call(eng, gov_req())
    assert r1["actions"] == [{"type": "market_query", "wares": ["energycells"]}]
    r2 = call(eng, gov_req(kind="governor_market", gt=1100, ev=market))
    assert not any(a["type"] == "market_query" for a in r2["actions"])   # 防循环
    item = [a for a in r2["actions"] if a["type"] == "plan"][0]["items"][0]
    assert item["kind"] == "trade_run" and item["sell_at"] == "ECF-001" and item.get("own") is True
    assert "能量电池" in llm.calls[1]["messages"][1]["content"]


def test_alert_text():
    t = governor.event_text({"kind": "governor_alert", "threats": [
        {"sector": "Argon Prime", "victim": "Mercury", "vid": "TRD-001", "attacker": "Xenon K", "faction": "Xenon", "n": 3,
         "minutes": 2, "guards": 0}]})
    assert "紧急" in t and "Xenon K" in t and "3 次" in t and "附近我方战舰 0 艘" in t


def chat_req(text, gov_is=True):
    """gov_is=True：和总督本人通话（role=governor）；False：和总部经理通话。"""
    r = gov_req(gov_is=gov_is)
    r.update({"type": "chat", "text": text})
    r.pop("event")
    if gov_is:
        r["npc"] = dict(r["npc"], id="player:governor", name="维克托", role="governor")
    return r


def test_hq_chat_policy_and_set(tmp_path):
    eng, llm = make_engine(tmp_path, [
        {"reply": "明白，以后不建新站，底线改成五百万。", "actions": [
            {"type": "gov_policy", "op": "add", "text": "不要再建新站"},
            {"type": "gov_set", "reserve": 5000000}]},
        {"reply": "好的。", "actions": []}])
    r = call(eng, chat_req("以后别建新站了，底线留五百万"))
    assert {"type": "gov_set", "reserve": 5000000} in r["actions"]
    assert any("不要再建新站" in n for n in r.get("notes", []))
    sysp = llm.calls[0]["messages"][0]["content"]
    assert "维克托" in sysp and "任命的总督" in sysp and "不是总部的经理" in sysp and "你的自动管理已开启" in sysp
    mem = MemoryStore(tmp_path).load("Alex", governor.GOV_NPC_ID)
    assert mem["state"]["policy"] == ["不要再建新站"]
    # 规矩出现在总督巡视的提示词里
    eng2, llm2 = make_engine(tmp_path, [{"reply": "一切正常。", "report": False, "actions": []}])
    r2 = call(eng2, gov_req(gt=2000))
    assert r2["report"] is False and r2["actions"] == []
    assert "不要再建新站" in llm2.calls[0]["messages"][0]["content"]


def test_non_gov_station_has_no_gov_actions(tmp_path):
    eng, llm = make_engine(tmp_path, [{"reply": "好。", "actions": [{"type": "gov_set", "on": False}]}])
    r = call(eng, chat_req("关掉总督", gov_is=False))
    assert not any(a["type"] == "gov_set" for a in r["actions"])
    assert "总督" not in llm.calls[0]["messages"][0]["content"].split("指挥官的空间站")[0]


def test_policy_remove_and_set_validation():
    mem = {}
    assert governor.apply_policy(mem, {"op": "add", "text": "A规矩"})
    assert governor.apply_policy(mem, {"op": "add", "text": "B规矩"})
    assert governor.apply_policy(mem, {"op": "add", "text": "B规矩"}) is None
    assert "A规矩" in governor.apply_policy(mem, {"op": "remove", "index": 1})
    assert governor.policies(mem) == ["B规矩"]
    assert governor.validate_set({"on": "true", "every": 100}) == {"type": "gov_set", "on": True, "every": 60}
    assert governor.validate_set({}) is None


def test_ask_plan_split(tmp_path):
    eng, _ = make_engine(tmp_path, [{"reply": "派货船补给，另外想买两艘货船，请您批准。", "report": True, "actions": [
        {"type": "assign", "ships": ["TRD-001"], "task": "station_trade", "station": "ECF-001"},
        {"type": "buy", "yard": 1, "ship": "ship_arg_m_trans_container_01_a", "count": 2, "ask": True}]}])
    r = call(eng, gov_req())
    plans = [a for a in r["actions"] if a["type"] == "plan"]
    auto = [p for p in plans if not p.get("ask")]
    ask = [p for p in plans if p.get("ask")]
    assert auto[0]["items"][0]["task"] == "station_trade"
    assert ask[0]["items"][0]["kind"] == "buy" and ask[0]["items"][0]["count"] == 2
    mem = MemoryStore(tmp_path).load("Alex", governor.GOV_NPC_ID)
    assert "报批" in mem["log"][-1]["text"]


class _EmptyThenOk:
    """第一次（思考模式）空内容，第二次（关掉思考）正常。"""
    def __init__(self):
        self.calls = []

    def chat(self, messages, json_mode=True, **kw):
        from ai_comms_core.llm import LLMEmpty
        self.calls.append(kw)
        if len(self.calls) == 1:
            raise LLMEmpty("模型返回空内容（finish_reason=length）")
        return json.dumps({"reply": "巡视完毕。", "report": False, "actions": []}, ensure_ascii=False)


def test_governor_retries_without_thinking(tmp_path):
    llm = _EmptyThenOk()
    eng = Engine(old_cfg(), llm, MemoryStore(tmp_path), log=lambda *_: None)
    r = call(eng, gov_req())
    assert r["type"] == "reply" and r["gov"] is True
    assert llm.calls[0]["max_tokens"] >= 6000 and "thinking" not in llm.calls[0]
    assert llm.calls[1]["thinking"] is False


def test_governor_chat_memory_separate_and_scout(tmp_path):
    eng, llm = make_engine(tmp_path, [{"reply": "收到，派 Elite 去找 Terran 的地盘。", "actions": [
        {"type": "assign", "ships": ["TRD-001"], "task": "scout", "faction": "terran", "jumps": 99}]}])
    req = chat_req("找到 Terran 保护国的位置")
    req["world"]["own"]["factions"].append({"id": "terran", "name": "Terran Protectorate", "enemy": False, "sectors": []})
    r = call(eng, req)
    item = [a for a in r["actions"] if a["type"] == "plan"][0]["items"][0]
    assert item["task"] == "scout" and item["faction"] == "terran" and item["jumps"] == 40
    assert "scout" in llm.calls[0]["messages"][0]["content"]
    # 总督的聊天记忆和总部经理分开
    assert MemoryStore(tmp_path).load("Alex", "player:governor")["turns"]
    assert MemoryStore(tmp_path).load("Alex", "player:HQ-001")["turns"] == []


def test_scout_event_texts():
    from ai_comms_core import prompts
    t = prompts.describe_event({"kind": "scout_found", "ship": "Elite", "id": "WAR-002", "hops": 6,
                                "faction": "Terran Protectorate", "sectors": ["Sol"]})
    assert "Terran Protectorate" in t and "Sol" in t and "6" in t
    t2 = prompts.describe_event({"kind": "scout_done", "ship": "Elite", "id": "WAR-002", "hops": 20,
                                 "faction": "Terran Protectorate", "reason": "limit"})
    assert "跑满" in t2 and "还没找到" in t2


def test_policy_fix_retry_and_fallback(tmp_path):
    # 第一次没给 gov_policy，补一次就给了
    eng, llm = make_engine(tmp_path, [
        {"reply": "长官，规矩记下了——一千万以下我自己拍板。", "actions": []},
        {"reply": "长官，规矩记下了——一千万以下我自己拍板。", "actions": [
            {"type": "gov_policy", "op": "add", "text": "一千万以下的开销总督自己决定，超过先报批"}]}])
    r = call(eng, chat_req("你办就行，1千万以下的开销你自己决定就行"))
    assert len(llm.calls) == 2
    assert MemoryStore(tmp_path).load("Alex", governor.GOV_NPC_ID)["state"]["policy"] == ["一千万以下的开销总督自己决定，超过先报批"]
    assert any("一千万" in n for n in r.get("notes", []))
    # 两次都不给：把原话记成规矩
    eng2, _ = make_engine(tmp_path / "b", [{"reply": "规矩记下了。", "actions": []}, {"reply": "规矩记下了。", "actions": []}])
    call(eng2, chat_req("以后别再买矿船了"))
    assert MemoryStore(tmp_path / "b").load("Alex", governor.GOV_NPC_ID)["state"]["policy"] == ["以后别再买矿船了"]
    # 普通聊天不触发
    eng3, llm3 = make_engine(tmp_path / "c", [{"reply": "长官好。", "actions": []}])
    call(eng3, chat_req("最近怎么样"))
    assert len(llm3.calls) == 1


def test_non_hostile_attacker_hint():
    base = {"sector": "异端的终结", "victim": "灰鲭鲨", "vid": "EST-725", "attacker": "牛头怪", "faction": "SCA", "n": 35, "minutes": 20}
    t = governor.event_text({"kind": "governor_alert", "threats": [dict(base, hostile=0)]})
    assert "不算敌对势力" in t and "campaign" in t
    t = governor.event_text({"kind": "governor_alert", "threats": [dict(base, hostile=1)]})
    assert "不算敌对势力" not in t


def test_manual_ship_not_reassigned():
    from test_subordinate import fleet_req
    r = fleet_req()
    fl = r["world"]["own"]["fleet"]
    fl[0]["manual"] = True
    sid = fl[0]["id"]
    st = {}
    acts, notes = governor.validate([{"type": "assign", "task": "patrol", "ships": [sid], "sector": fl[0].get("sector") or "x"}], r, st)
    assert not any(a.get("type") == "plan" for a in acts)
    assert any("亲自下过命令" in n for n in notes)


def test_campaign_same_sector_becomes_add():
    from test_subordinate import fleet_req
    r = fleet_req()
    fl = r["world"]["own"]["fleet"]
    war = [f for f in fl if f.get("purpose") == "fight"] or fl
    sid = war[0]["id"]
    war[0]["purpose"] = "fight"
    war[0]["cmd"] = ""
    r["world"]["own"]["campaigns"] = [{"id": 2, "sector": "异端的终结", "fleet": []}]
    st = {"done": {f"ship:{sid}": 1e12}}   # 刚派过巡逻也不挡清剿
    acts, notes = governor.validate([{"type": "campaign", "goal": "clear", "sectors": ["异端的终结"], "ships": [sid]}], r, st)
    plans = [a for a in acts if a.get("type") == "plan"]
    assert plans and plans[0]["items"][0]["kind"] == "campaign_add", (acts, notes)
    assert plans[0]["items"][0]["campaign"] == 2


def test_stale_campaign_add_becomes_new_campaign():
    from test_subordinate import fleet_req
    r = fleet_req()
    fl = r["world"]["own"]["fleet"]
    fl[0]["purpose"] = "fight"
    fl[0]["cmd"] = ""
    sid = fl[0]["id"]
    sec = r["world"]["own"]["sectors"][0] if r["world"]["own"].get("sectors") else "异端的终结"
    r["world"]["own"]["sectors"] = list({sec, *(r["world"]["own"].get("sectors") or [])})
    r["world"]["own"]["campaigns"] = []
    r["event"] = {"kind": "governor_alert", "threats": [{"sector": sec, "n": 5}]}
    acts, notes = governor.validate([{"type": "campaign_add", "campaign": 2, "ships": [sid]}], r, {})
    kinds = [it["kind"] for a in acts if a.get("type") == "plan" for it in a["items"]]
    assert kinds == ["campaign"], (acts, notes)
    p = subordinate_prompt = __import__("ai_comms_core.subordinate", fromlist=["x"]).describe_assets(r)
    assert any("没有正在进行的作战计划" in x for x in p)


def test_projects_allowed_while_other_station_builds(tmp_path):
    act = {"type": "expand_station", "station": "ECF-001", "product": "module_gen_prod_energycells_01", "modules": 1}
    req = gov_req()                                  # 可支配 4900 万 → 同时 2 项
    req["world"]["own"]["stations"][0]["building"] = True   # 总部在施工
    req["world"]["own"]["stationmods"] = [{"id": "module_gen_prod_energycells_01", "name": "能量电池"}]
    eng, _ = make_engine(tmp_path, [{"reply": "扩建。", "actions": [act]}])
    r = call(eng, req)
    assert any(a["type"] == "plan" for a in r["actions"])
    # 钱少（可支配不到 2000 万）→ 只能 1 项，总部在建就不开
    req2 = gov_req()
    req2["player"]["credits"] = 5_000_000
    req2["world"]["own"]["stations"][0]["building"] = True
    req2["world"]["own"]["stationmods"] = req["world"]["own"]["stationmods"]
    eng2, _ = make_engine(tmp_path / "b", [{"reply": "扩建。", "actions": [act]}])
    r2 = call(eng2, req2)
    assert not any(a["type"] == "plan" for a in r2["actions"])


def test_no_funding_for_station_without_resource_needs():
    from ai_comms_core import subordinate
    req = gov_req()
    st = req["world"]["own"]["stations"][1]
    st.update({"manager": "老王", "money": 0, "opmoney": 0})
    acts, notes = governor.validate([{"type": "staff_station", "station": "ECF-001"}], req, {})
    assert not any(a.get("type") == "plan" for a in acts) and any("不用拨款" in n for n in notes)
    assert any("不需要运营资金" in x for x in subordinate.describe_assets(req))


def test_repair_action_mapped_to_assign():
    req = gov_req()
    acts, notes = governor.validate([{"type": "repair", "ships": ["WAR-001"]}], req, {})
    items = [it for a in acts if a.get("type") == "plan" for it in a["items"]]
    assert items and items[0]["kind"] == "assign" and items[0]["task"] == "repair", (acts, notes)


def test_policy_no_go_sector_blocks_and_stops_campaign():
    req = gov_req()
    req["world"]["own"]["sectors"] = ["Argon Prime", "Sanctuary of Darkness｜黑暗庇护所"]
    req["world"]["own"]["campaigns"] = [{"id": 6, "sector": "Sanctuary of Darkness｜黑暗庇护所", "fleet": []}]
    mem = {"state": {"policy": ["不要再往黑暗庇护所派船"]}}
    assert governor.avoid_sectors(req, mem) == ["Sanctuary of Darkness｜黑暗庇护所"]
    acts, notes = governor.validate([{"type": "assign", "task": "patrol", "ships": ["WAR-002"],
                                      "sector": "Sanctuary of Darkness｜黑暗庇护所"}], req, mem)
    items = [it for a in acts if a.get("type") == "plan" for it in a["items"]]
    assert [it["kind"] for it in items] == ["campaign_stop"], (acts, notes)
    assert any("禁区" in n for n in notes)
    assert "禁区" in governor.build_prompt(req, mem)


# ---------------- 2026-11-03 省 token ----------------

def test_idle_ticks_skip_llm(tmp_path):
    eng, llm = make_engine(tmp_path, [{"reply": "一切正常，顺手扩建了电池厂。", "report": True, "actions": []}],
                           cfg=dict(DEFAULTS))
    r1 = call(eng, gov_req(gt=1000.0))
    r2 = call(eng, gov_req(gt=1600.0))
    assert len(llm.calls) == 0
    assert r1["reply"] == governor.IDLE_REPLY and r1["report"] is False and r1["actions"] == []
    assert r2["report"] is False
    call(eng, gov_req(gt=2200.0))          # 第 3 次空巡视：真正问模型（让总督考虑扩张）
    assert len(llm.calls) == 1
    call(eng, gov_req(gt=2800.0))          # 计数清零，又开始跳过
    assert len(llm.calls) == 1


def test_tick_with_issues_never_skipped(tmp_path):
    eng, llm = make_engine(tmp_path, [{"reply": "派人修了。", "actions": []}], cfg=dict(DEFAULTS))
    call(eng, gov_req(ev={"issues": [{"kind": "ship_damaged", "id": "WAR-001", "name": "Nemesis", "hull": 30}]}))
    call(eng, gov_req(kind="governor_alert", ev={"threats": []}))
    assert len(llm.calls) == 2


def test_governor_thinking_off_by_default(tmp_path):
    eng, llm = make_engine(tmp_path, [{"reply": "派人修了。", "actions": []}], cfg=dict(DEFAULTS))
    call(eng, gov_req(ev={"results": ["（已下令：1 艘船 去修理）"]}))
    assert llm.calls[0]["thinking"] is False and llm.calls[0]["max_tokens"] <= 8000


# ---------------------------------------------------------------- 2026-11-06 自动执行开关
def test_auto_off_only_advises(tmp_path):
    # 模型没听话、还是给了动作：动作一律不发给游戏，变成汇报里的建议；也不记进“刚做过”
    act = {"reply": "能量电池厂缺经理。", "report": False,
           "actions": [{"type": "staff_station", "station": "ECF-001"},
                       {"type": "assign", "ships": ["WAR-001"], "task": "repair"}]}
    eng, llm = make_engine(tmp_path, [act, act])
    ev = {"auto": False, "issues": [{"kind": "no_manager", "id": "ECF-001", "name": "能量电池厂", "sector": "Argon Prime"}]}
    r = call(eng, gov_req(ev=ev))
    assert r["actions"] == [] and r["report"] is True and r.get("advise") is True
    assert "建议" in r["reply"] and "ECF-001" in r["reply"]
    user = llm.calls[0]["messages"][1]["content"]
    assert "关掉了你的自动执行权" in user and "actions 留空" in user
    mem = MemoryStore(tmp_path).load("Alex", governor.GOV_NPC_ID)
    assert not (mem.get("state") or {}).get("done"), "建议不能记成刚做过"
    assert "只提建议" in mem["log"][-1]["text"]
    # 重新打开自动执行：马上就能执行，不被去重挡掉
    r2 = call(eng, gov_req(gt=1100, ev=dict(ev, auto=True)))
    assert any(a["type"] == "plan" for a in r2["actions"])


def test_auto_flag_missing_means_auto():
    assert governor.auto_off({"kind": "governor_tick"}) is False
    assert governor.auto_off({"auto": 0}) is True and governor.auto_off({"auto": 1}) is False
    assert "自动执行权" not in governor.event_text({"kind": "governor_tick"})
    assert "自动执行权" in governor.event_text({"kind": "governor_market", "auto": False, "wares": []})


def test_gov_set_auto_and_chat_mentions_state(tmp_path):
    assert governor.validate_set({"auto": False}) == {"type": "gov_set", "auto": False}
    assert governor.validate_set({"auto": "开"}) == {"type": "gov_set", "auto": True}
    eng, llm = make_engine(tmp_path, [{"reply": "行，你自己来，我只提建议。", "actions": [{"type": "gov_set", "auto": False}]}])
    req = chat_req("先别自动执行了，我自己来管")
    req["world"]["own"]["gov"]["auto"] = False
    r = call(eng, req)
    assert {"type": "gov_set", "auto": False} in r["actions"]
    sysp = llm.calls[0]["messages"][0]["content"]
    assert "关了你的自动执行" in sysp and "auto=false" in sysp


# ---- 2026-11-10 用户：总督说给站转了运营资金，其实没转（账上钱不够）----

def _low_funds_req(credits):
    req = gov_req(ev={"issues": [{"kind": "low_funds", "id": "ECF-001", "name": "能量电池厂", "money": 0, "need": 500000}]})
    req["player"]["credits"] = credits
    req["world"]["own"]["stations"][1]["manager"] = "李雷"
    return req


def test_staff_blocked_and_reply_corrected_when_no_free_money(tmp_path):
    eng, llm = make_engine(tmp_path, [{
        "reply": "已向能量电池厂转了 50 万运营资金。", "report": True,
        "actions": [{"type": "staff_station", "station": "ECF-001"}]}])
    out = call(eng, _low_funds_req(credits=300_000))     # 余额低于 100 万底线：一分钱都转不出去
    assert out["actions"] == []
    assert "更正" in out["reply"] and "没有拨" in out["reply"]
    assert out["report"] is True


def test_reply_claims_transfer_without_action_gets_corrected(tmp_path):
    eng, llm = make_engine(tmp_path, [{"reply": "我给能量电池厂拨了 50 万运营资金，放心。", "report": True, "actions": []}])
    out = call(eng, _low_funds_req(credits=50_000_000))
    assert "更正" in out["reply"]


def test_real_staff_action_not_corrected(tmp_path):
    eng, llm = make_engine(tmp_path, [{
        "reply": "安排给能量电池厂拨运营资金。", "report": True,
        "actions": [{"type": "staff_station", "station": "ECF-001"}]}])
    out = call(eng, _low_funds_req(credits=50_000_000))
    assert out["actions"] and out["actions"][0]["items"][0]["kind"] == "staff"
    assert "更正" not in out["reply"]


def test_build_correction_when_expand_was_blocked():
    reply = "食用肉站只有两块模块，我规划扩充其他模块。"
    notes = ["食用肉站 还在施工，先别扩建它"]
    raw = [{"type": "expand_station", "station": "MEAT", "product": "food"}]
    assert "没有扩建" in governor.build_correction(raw, [], notes, reply)
    assert governor.build_correction(raw, [{"type": "plan", "items": [{"kind": "expand"}]}], notes, reply) == ""


def test_funding_correction_ignores_honest_wording():
    for reply in ("能量电池厂缺运营资金，但账上没钱，没拨。", "巡视完毕，一切正常。", "建议给能量电池厂拨点运营资金。",
                  "给电池厂调了 2 艘货船。"):
        assert governor.funding_correction([], [], [], reply) == "", reply


def test_rules_demand_truthful_report():
    assert "不许谎报" in governor.GOV_RULES and "可支配资金是 0" in governor.GOV_RULES


# ---- 2026-11-10 用户：电池厂堆了一千多万的货卖不出去，总督又在同星区建电池厂 ----

def _glut_req(stock, gt=1000.0):
    req = gov_req(gt=gt)
    req["player"]["credits"] = 300_000_000
    o = req["world"]["own"]
    o["stationmods"] = [{"id": "module_gen_prod_energycells_01", "name": "能量电池生产"},
                        {"id": "module_gen_prod_hullparts_01", "name": "船体部件生产"}]
    o["stations"][1].update(manager="李雷", money=900000, pids=["energycells"],
                            wares=[{"id": "energycells", "name": "能量电池", "kind": "product", "stock": stock, "target": 100000}])
    return req


BUILD_EC = {"type": "build_station", "product": "module_gen_prod_energycells_01", "modules": 2, "sector": "Argon Prime"}
EXPAND_EC = {"type": "expand_station", "station": "ECF-001", "product": "module_gen_prod_energycells_01", "modules": 1}


def test_no_new_plant_or_expand_for_unsold_product():
    for act in (BUILD_EC, EXPAND_EC):
        acts, notes = governor.validate([dict(act)], _glut_req(96000), {})
        assert acts == [] and any("卖不出去" in n for n in notes), (act, notes)
    # 别的产品照常能建；电池卖得动时也能建
    other = dict(BUILD_EC, product="module_gen_prod_hullparts_01")
    acts, _ = governor.validate([other], _glut_req(96000), {})
    assert acts and acts[0]["items"][0]["kind"] == "station"
    acts, _ = governor.validate([dict(EXPAND_EC)], _glut_req(10000), {})
    assert acts and acts[0]["items"][0]["kind"] == "expand"


def test_products_full_issue_also_blocks():
    req = _glut_req(10000)
    req["world"]["own"]["stations"][1].pop("wares")
    req["event"]["issues"] = [{"kind": "products_full", "id": "ECF-001", "name": "能量电池厂",
                               "wares": [{"id": "energycells", "name": "能量电池", "count": 99, "target": 100}]}]
    acts, notes = governor.validate([dict(BUILD_EC)], req, {})
    assert acts == [] and any("卖不出去" in n for n in notes)


def test_no_second_plant_before_first_produces():
    mem = {}
    hull = dict(BUILD_EC, product="module_gen_prod_hullparts_01")
    acts, _ = governor.validate([dict(hull)], _glut_req(10000), mem)
    assert acts
    acts, notes = governor.validate([dict(hull, sector="Black Hole Sun")], _glut_req(10000, gt=1000.0 + 3 * 3600), mem)
    assert acts == [] and any("还没投产" in n for n in notes)


def test_prompt_lists_unsold_products():
    p = governor.build_prompt(_glut_req(96000), {})
    assert "滞销的产品" in p and "energycells" in p
    assert "滞销的产品" not in governor.build_prompt(_glut_req(10000), {})
    assert "先看销路" in governor.GOV_RULES
