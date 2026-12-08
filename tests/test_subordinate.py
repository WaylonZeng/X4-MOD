"""M14 和自己的部下对话、下命令。"""
from ai_comms_core import subordinate
from ai_comms_core.config import DEFAULTS
from ai_comms_core.engine import Engine
from ai_comms_core.llm import MockLLM
from ai_comms_core.memory import MemoryStore
from test_engine import make_req, call


def sub_req(text="报告情况", role="subordinate", target=None, typ="chat"):
    r = make_req(text, typ=typ, faction="player")
    r["npc"].update({"role": role, "faction_name": "你的公司", "name": "李船长", "ship": "Nova 01"})
    r["world"] = {
        "npc": {"type": "Nova", "size": "M", "purpose": "fight", "hull": 35, "shield": 80,
                "order": "巡逻", "enemies_nearby": 2},
        "player": {"in_ship": True, "ship": "旗舰", "sector": "Argon Prime", "distance_m": 4200},
        "own": {"skill": 62, "target": target or {}},
    }
    return r


def test_prompt_is_subordinate_style():
    p = subordinate.build_system_prompt(sub_req(target={"name": "海盗 Pegasus", "faction": "海盗", "hostile": True}), {})
    assert "指挥官" in p and "长官" in p
    assert "海盗 Pegasus" in p and "敌对" in p
    assert "当前任务：巡逻" in p and "附近 20 公里内有 2 艘敌船" in p
    assert "change_relation" not in p and "give_credits" not in p


def test_validate_orders():
    acts, _ = subordinate.validate([{"type": "order", "order": "FOLLOW"}], sub_req())
    assert acts == [{"type": "order", "order": "follow"}]
    # 一次只执行一条命令；非部下动作被拒
    acts, notes = subordinate.validate([{"type": "give_credits", "amount": 5},
                                        {"type": "order", "order": "dock"},
                                        {"type": "order", "order": "hold"},
                                        {"type": "end_conversation"}], sub_req())
    assert acts == [{"type": "order", "order": "dock"}, {"type": "end_conversation"}]
    assert any("give_credits" in n for n in notes)
    # goto 必须有星区
    assert subordinate.validate([{"type": "order", "order": "goto"}], sub_req())[0] == []
    acts, _ = subordinate.validate([{"type": "order", "order": "goto", "sector": "  大地主之所 "}], sub_req())
    assert acts == [{"type": "order", "order": "goto", "sector": "大地主之所"}]
    # 攻击需要选中目标，且不能打自己人
    assert subordinate.validate([{"type": "order", "order": "attack"}], sub_req())[0] == []
    assert subordinate.validate([{"type": "order", "order": "attack"}],
                                sub_req(target={"name": "我的货船", "own": True}))[0] == []
    acts, _ = subordinate.validate([{"type": "order", "order": "attack"}],
                                   sub_req(target={"name": "海盗", "hostile": True}))
    assert acts == [{"type": "order", "order": "attack"}]
    # 空间站经理不执行飞行命令
    assert subordinate.validate([{"type": "order", "order": "follow"}], sub_req(role="own_station"))[0] == []
    assert subordinate.validate([{"type": "order", "order": "self_destruct"}], sub_req())[0] == []


def test_engine_subordinate_flow(tmp_path):
    llm = MockLLM([{"reply": "收到，长官，马上跟上。", "actions": [{"type": "order", "order": "follow"},
                                                         {"type": "change_relation", "delta": 1}],
                    "rumor": {"text": "x", "sentiment": 2}}])
    eng = Engine(dict(DEFAULTS), llm, MemoryStore(tmp_path), log=lambda *_: None)
    r = call(eng, sub_req("跟上我"))
    assert r["type"] == "reply" and r["actions"] == [{"type": "order", "order": "follow"}]
    assert "fame" not in r
    assert not list(tmp_path.rglob("_faction_*"))   # 不记势力账本/传闻
    assert "指挥官" in llm.calls[0]["messages"][0]["content"]


def test_own_ship_attacked_event_text():
    from ai_comms_core import prompts
    t = prompts.describe_event({"kind": "own_ship_attacked", "attacker": "Xenon K", "attacker_faction": "异种",
                                "sector": "Hatikvah's Choice"})
    assert "Xenon K" in t and "指挥官" in t


def test_goto_sector_matching():
    r = sub_req()
    r["world"]["own"]["sectors"] = ["阿尔贡主星", "大地主之所 I", "Hatikvah's Choice I"]
    ok = lambda name: subordinate.validate([{"type": "order", "order": "goto", "sector": name}], r)[0]
    assert ok("阿尔贡主星") == [{"type": "order", "order": "goto", "sector": "阿尔贡主星"}]
    assert ok("大地主之所")[0]["sector"] == "大地主之所 I"
    assert ok("hatikvah's choice i")[0]["sector"] == "Hatikvah's Choice I"
    assert ok("火星") == [{"type": "order_failed", "reason": "找不到星区「火星」"}]
    assert "阿尔贡主星" in subordinate.build_system_prompt(r, {})


def fleet_req(role="subordinate"):
    r = sub_req(role=role)
    r["player"]["credits"] = 5_000_000
    r["world"]["own"].update({
        "sectors": ["阿尔贡主星", "大地主之所 I"],
        "fleet": [
            {"id": "AAA-001", "name": "货船一号", "size": "M", "purpose": "trade", "sector": "阿尔贡主星"},
            {"id": "AAA-002", "name": "货船二号", "size": "M", "purpose": "trade", "sector": "阿尔贡主星"},
            {"id": "BBB-001", "name": "猎鹰", "size": "S", "purpose": "fight", "sector": "大地主之所 I",
             "hull": 40, "cmd": "CCC-001"},
            {"id": "null"},
        ],
        "yards": [{"name": "阿尔贡码头", "sector": "阿尔贡主星",
                   "ships": [{"id": "ship_arg_m_trans_container_01_a", "name": "Mercury", "price": 600000},
                             {"id": "ship_arg_s_fighter_01_a", "name": "Elite", "price": 120000}]}],
    })
    return r


def test_assets_in_prompt():
    p = subordinate.build_system_prompt(fleet_req(), {})
    assert "[AAA-001] 货船一号" in p and "M货船" in p and "船体 40%" in p and "隶属 [CCC-001]" in p
    assert "船坞 1：阿尔贡码头" in p and "Mercury[ship_arg_m_trans_container_01_a]" in p
    assert "5,000,000 Cr" in p


def test_plan_assign_and_buy():
    r = fleet_req()
    acts, notes = subordinate.validate([
        {"type": "assign", "ships": ["AAA-001", "[AAA-002]", "猎鹰", "ZZZ-999"], "task": "trade", "sector": "大地主之所"},
        {"type": "assign", "ships": ["BBB-001"], "task": "patrol", "sector": "阿尔贡主星"},
        {"type": "buy", "ship": "Mercury", "count": 50},
        {"type": "buy", "yard": 1, "ship": "ship_not_sold"},
    ], r)
    assert acts == [{"type": "plan", "items": [
        {"kind": "assign", "task": "trade", "ships": ["AAA-001", "AAA-002"], "sector": "大地主之所 I"},
        {"kind": "assign", "task": "patrol", "ships": ["BBB-001"], "sector": "阿尔贡主星"},
        {"kind": "buy", "yard": 1, "ship": "ship_arg_m_trans_container_01_a", "name": "Mercury", "count": 10,
         "grade": "medium"},
    ]}]
    assert any("猎鹰" in n for n in notes)       # 战舰不适合贸易
    assert any("不卖" in n for n in notes)


def test_plan_needs_sector_and_valid_ships():
    r = fleet_req()
    assert subordinate.validate([{"type": "assign", "ships": ["AAA-001"], "task": "trade"}], r)[0] == []
    assert subordinate.validate([{"type": "assign", "ships": ["XXX"], "task": "hold"}], r)[0] == []
    acts, _ = subordinate.validate([{"type": "assign", "ships": "AAA-001", "task": "follow"}], r)
    assert acts[0]["items"] == [{"kind": "assign", "task": "follow", "ships": ["AAA-001"]}]


def test_station_manager_can_plan_but_not_fly():
    r = fleet_req(role="own_station")
    acts, _ = subordinate.validate([{"type": "order", "order": "hold"},
                                    {"type": "buy", "yard": 1, "ship": "ship_arg_s_fighter_01_a", "count": 2, "grade": "高配"}], r)
    assert acts == [{"type": "plan", "items": [{"kind": "buy", "yard": 1, "ship": "ship_arg_s_fighter_01_a",
                                                "name": "Elite", "count": 2, "grade": "high"}]}]


def test_new_and_building_in_prompt():
    r = fleet_req()
    r["world"]["own"]["fleet"][0]["new"] = True
    r["world"]["own"]["building"] = ["Mercury（阿尔贡码头）"]
    p = subordinate.build_system_prompt(r, {})
    assert "货船一号，M货船，在 阿尔贡主星，空闲，刚造好" in p
    assert "尚未完工的订单：Mercury（阿尔贡码头）" in p


def test_blueprint_section_only_when_asked_and_prices():
    """2026-11-08 P0-2a 蓝图查询：只有聊天里提到“蓝图”才附清单/价格；买蓝图动作这一版要拦下。"""
    bp = {"count": 42, "mods": 3, "total": 50,
          "has": [{"id": "module_gen_prod_energycells_01", "name": "能量电池生产模块"}],
          "missing": [
              {"id": "module_gen_prod_hullparts_01", "name": "船体部件生产模块", "price": 12345678,
               "fac": "argon", "licensed": True},
              {"id": "module_gen_prod_claytronics_01", "name": "黏土电子生产模块", "price": 22334455,
               "fac": "paranid", "licensed": False, "lic": "station_gen_intermediate 许可证"},
          ]}
    r = fleet_req()
    r["text"] = "我缺哪些蓝图"
    r["world"]["own"]["blueprints"] = bp
    p = subordinate.build_system_prompt(r, {})
    assert "指挥官共有" in p and "船体部件生产模块" in p and "12,345,678" in p
    assert "黏土电子生产模块" in p and "需许可证" in p
    # 不提蓝图就不附数据段（提示词规则里会提到“【蓝图】段”，所以用数据段独有的文字判断）
    r2 = fleet_req()
    r2["text"] = "汇报情况"
    r2["world"]["own"]["blueprints"] = bp
    assert "指挥官共有" not in subordinate.build_system_prompt(r2, {})
    # 买蓝图（P0-2b）：只能从“可买但还没有”里挑；不认识的会被拦下并说明
    acts, notes = subordinate.validate(
        [{"type": "buy_blueprint", "wares": ["module_gen_prod_hullparts_01", "不存在的蓝图"]}], r2)
    assert acts and acts[0]["type"] == "plan"
    item = acts[0]["items"][0]
    assert item["kind"] == "blueprint" and item["wares"] == ["module_gen_prod_hullparts_01"]
    assert any("不在可买清单" in n for n in notes)
    # 需要许可证的蓝图要在 Python 侧就滤掉，不能拖累同一批里能买的
    acts, notes = subordinate.validate([{"type": "buy_blueprint", "wares": ["module_gen_prod_claytronics_01"]}], r2)
    assert acts == [] and any("许可证" in n for n in notes)


def test_asset_query_fields():
    """2026-11-08 P0-1 资产查询：空闲标记 + 上级名称/隶属关系（原来只有上级编号，判断不了空闲）。"""
    r = fleet_req()
    r["world"]["own"]["fleet"][0].update({"order": "保持位置", "orderid": "MoveWait"})
    r["world"]["own"]["fleet"][1].update({"order": "", "cmd": "AAA-009", "cmdn": "电池2", "assign": "贸易"})
    p = subordinate.build_system_prompt(r, {})
    # AAA-001：只是原地等待 → 显示空闲（不是“任务：保持位置”），评审说旧断言是空的，这里断言整行
    assert "[AAA-001] 货船一号，M货船，在 阿尔贡主星，空闲" in p
    assert "任务：保持位置" not in p
    # AAA-002：编在电池2 名下做贸易 → 不算空闲，显示上级名称和隶属关系
    assert "[AAA-002] 货船二号，M货船，在 阿尔贡主星，隶属 电池2（贸易）" in p
    assert subordinate._is_idle({"orderid": "Wait"}) is True
    assert subordinate._is_idle({"orderid": "MoveWait"}) is True
    assert subordinate._is_idle({"orderid": "TradeRoutine", "cmd": "AAA-009"}) is False
    assert subordinate._is_idle({"order": "", "cmd": ""}) is True
    assert subordinate._is_idle({"orderid": "MoveWait", "cmdn": "电池2"}) is False


def test_ships_built_event():
    from ai_comms_core import prompts
    t = prompts.describe_event({"kind": "ships_built", "names": "矿工 1、矿工 2", "count": 2, "yard": "Teladi船坞"})
    assert "矿工 1、矿工 2" in t and "Teladi船坞" in t and "请示" in t


def test_buy_grade_defaults_to_medium():
    r = fleet_req()
    for g, want in [(None, "medium"), ("LOW", "low"), ("标配", "medium"), ("ultra", "medium")]:
        a = {"type": "buy", "yard": 1, "ship": "Elite"}
        if g:
            a["grade"] = g
        assert subordinate.validate([a], r)[0][0]["items"][0]["grade"] == want


def test_refit_task():
    r = fleet_req()
    acts, _ = subordinate.validate([{"type": "assign", "ships": ["AAA-001", "BBB-001"], "task": "refit", "grade": "高配"}], r)
    assert acts == [{"type": "plan", "items": [
        {"kind": "assign", "task": "refit", "ships": ["AAA-001", "BBB-001"], "grade": "high"}]}]
    acts, _ = subordinate.validate([{"type": "assign", "ships": ["AAA-001"], "task": "refit"}], r)
    assert acts[0]["items"][0]["grade"] == "medium"
    assert "refit" in subordinate.build_system_prompt(r, {})


def test_plan_retry_when_reply_says_click_execute(tmp_path):
    llm = MockLLM([
        {"reply": "长官，4 艘矿船总价约 200 万，您点执行我就下单。", "actions": []},
        {"reply": "长官，计划已列在面板上，请确认。",
         "actions": [{"type": "buy", "yard": 1, "ship": "Mercury", "count": 4}]},
    ])
    eng = Engine(dict(DEFAULTS), llm, MemoryStore(tmp_path), log=lambda *_: None)
    r = call(eng, fleet_req() | {"text": "买4艘货船"})
    assert len(llm.calls) == 2
    assert r["actions"][0]["type"] == "plan" and r["actions"][0]["items"][0]["count"] == 4
    assert "面板" in r["reply"]


def test_no_retry_for_plain_chat(tmp_path):
    llm = MockLLM([{"reply": "长官，船都在正常干活。", "actions": []}])
    eng = Engine(dict(DEFAULTS), llm, MemoryStore(tmp_path), log=lambda *_: None)
    call(eng, fleet_req())
    assert len(llm.calls) == 1
    assert subordinate.needs_plan_fix({"reply": "确认后我马上下单", "actions": []})
    assert not subordinate.needs_plan_fix({"reply": "收到，执行。", "actions": [{"type": "order", "order": "hold"}]})


def test_greet_and_receipts_never_resubmit_plan(tmp_path):
    plan_reply = {"reply": "长官，上次的采矿计划请点执行。",
                  "actions": [{"type": "assign", "ships": ["AAA-001"], "task": "hold"}]}
    llm = MockLLM([plan_reply, plan_reply])
    eng = Engine(dict(DEFAULTS), llm, MemoryStore(tmp_path), log=lambda *_: None)
    r = call(eng, fleet_req() | {"type": "greet", "text": ""})
    assert r["actions"] == [] and len(llm.calls) == 1      # 打招呼：不出计划、不重试
    ev = fleet_req() | {"type": "event", "text": "", "event": {"kind": "plan_executed", "summary": "· 2 艘船 自动采矿"}}
    r = call(eng, ev)
    assert r["actions"] == []
    from ai_comms_core import prompts
    assert "不要再重复提出" in prompts.describe_event(ev["event"])
    assert "不要再提" in prompts.describe_event({"kind": "plan_cancelled"})


def test_deploy_task():
    r = fleet_req()
    r["world"]["own"]["fleet"][0]["deploy"] = [
        {"id": "eq_arg_satellite_01_macro", "name": "卫星", "n": 3},
        {"id": "eq_arg_satellite_02_macro", "name": "高级卫星", "n": 1},
        {"id": "eq_arg_resourceprobe_01_macro", "name": "资源探测器", "n": 5},
    ]
    assert "携带 卫星[eq_arg_satellite_01_macro]×3" in subordinate.build_system_prompt(r, {})
    # 类别 + 星区
    acts, _ = subordinate.validate([{"type": "assign", "ships": ["AAA-001"], "task": "deploy",
                                     "what": "卫星", "count": 2, "sector": "大地主之所"}], r)
    assert acts[0]["items"] == [{"kind": "assign", "task": "deploy", "ships": ["AAA-001"],
                                 "macros": ["eq_arg_satellite_01_macro"], "counts": [2], "where": "center",
                                 "sector": "大地主之所 I"}]
    # 高级卫星、放在指挥官位置、数量不超过携带量
    acts, _ = subordinate.validate([{"type": "assign", "ships": ["AAA-001"], "task": "deploy",
                                     "what": "高级卫星", "count": 9, "where": "player"}], r)
    it = acts[0]["items"][0]
    assert it["macros"] == ["eq_arg_satellite_02_macro"] and it["counts"] == [1] and "sector" not in it
    # 探测器不写数量 = 全放
    acts, _ = subordinate.validate([{"type": "assign", "ships": ["AAA-001"], "task": "deploy",
                                     "what": "探测器", "sector": "阿尔贡主星"}], r)
    assert acts[0]["items"][0]["counts"] == [5]
    # 没带的船被剔除并说明
    acts, notes = subordinate.validate([{"type": "assign", "ships": ["AAA-001", "AAA-002"], "task": "deploy",
                                         "what": "导航信标", "sector": "阿尔贡主星"}], r)
    assert acts == [] and any("没带" in n for n in notes)


def test_resupply_task():
    r = fleet_req()
    r["world"]["own"]["fleet"][0].update({"depcap": 10, "depfree": 4})
    r["world"]["own"]["fleet"][1].update({"depcap": 0, "depfree": 0})
    assert "部署物舱位 10（空 4）" in subordinate.build_system_prompt(r, {})
    acts, notes = subordinate.validate([{"type": "assign", "ships": ["AAA-001", "AAA-002"], "task": "resupply",
                                         "what": "高级卫星", "count": 9}], r)
    assert acts[0]["items"] == [{"kind": "assign", "task": "resupply", "ships": ["AAA-001"],
                                 "ware": "satellite_mk2", "ware_name": "高级卫星", "counts": [4]}]
    assert any("装不下" in n for n in notes)
    acts, _ = subordinate.validate([{"type": "assign", "ships": ["AAA-001"], "task": "resupply", "what": "卫星"}], r)
    assert acts[0]["items"][0]["ware"] == "satellite_mk1" and acts[0]["items"][0]["counts"] == [4]
    assert subordinate.validate([{"type": "assign", "ships": ["AAA-001"], "task": "resupply", "what": "鱼雷"}], r)[0] == []


def test_build_station():
    r = fleet_req()
    r["world"]["own"]["stationmods"] = [
        {"id": "module_gen_prod_energycells_01", "name": "能量电池生产"},
        {"id": "module_tel_prod_teladianium_01", "name": "特拉迪合金生产"},
    ]
    r["world"]["own"]["fleet"].append({"id": "CV-001", "name": "建造者号", "size": "XL", "purpose": "build"})
    p = subordinate.build_system_prompt(r, {})
    assert "能量电池生产[module_gen_prod_energycells_01]" in p
    acts, _ = subordinate.validate([{"type": "build_station", "product": "energycells", "modules": 3,
                                     "sector": "大地主之所", "builder": "CV-001"}], r)
    assert acts == [{"type": "plan", "items": [{"kind": "station", "module": "module_gen_prod_energycells_01",
                                                "name": "能量电池生产", "count": 3, "where": "center", "design": "template",
                                                "sector": "大地主之所 I", "builder": "CV-001"}]}]
    # 按中文名、放在指挥官位置、数量封顶、不是建造船的 builder 被忽略
    acts, _ = subordinate.validate([{"type": "build_station", "product": "特拉迪合金生产", "modules": 9,
                                     "where": "player", "builder": "AAA-001"}], r)
    it = acts[0]["items"][0]
    assert it["module"] == "module_tel_prod_teladianium_01" and it["count"] == 9 and "builder" not in it
    acts, _ = subordinate.validate([{"type": "build_station", "product": "特拉迪合金生产", "modules": 2,
                                     "where": "player", "design": "custom"}], r)
    assert acts[0]["items"][0]["design"] == "custom"
    # 没蓝图
    acts, notes = subordinate.validate([{"type": "build_station", "product": "微芯片", "sector": "阿尔贡主星"}], r)
    assert acts == [] and any("蓝图" in n for n in notes)
    assert subordinate._product_of("module_gen_prod_energycells_01") == "energycells"
    assert subordinate._product_of("module_gen_prod_scrap_recycler") == "scrap_recycler"


def test_deploy_at_gates_and_notes(tmp_path):
    r = fleet_req()
    r["world"]["own"]["sectors"].append("警惕凝视")
    r["world"]["own"]["fleet"][0]["deploy"] = [{"id": "eq_arg_satellite_01_macro", "name": "卫星", "n": 6}]
    acts, _ = subordinate.validate([{"type": "assign", "ships": ["AAA-001"], "task": "deploy", "what": "卫星",
                                     "where": "gates", "sectors": ["警惕凝视", "阿尔贡主星", "火星", "阿尔贡主星"]}], r)
    it = acts[0]["items"][0]
    assert it["where"] == "gates" and it["sectors"] == ["警惕凝视", "阿尔贡主星"] and it["counts"] == [6]
    acts, _ = subordinate.validate([{"type": "assign", "ships": ["AAA-001"], "task": "deploy", "what": "卫星",
                                     "where": "星门", "sector": "警惕凝视、大地主之所"}], r)
    assert acts[0]["items"][0]["sectors"] == ["警惕凝视", "大地主之所 I"]
    # 被拦下的原因带回游戏
    llm = MockLLM([{"reply": "收到，去放卫星。", "actions": [
        {"type": "assign", "ships": ["AAA-002"], "task": "deploy", "what": "卫星", "where": "gates", "sectors": ["警惕凝视"]}]}])
    eng = Engine(dict(DEFAULTS), llm, MemoryStore(tmp_path), log=lambda *_: None)
    out = call(eng, r | {"text": "去星门放卫星"})
    assert out["actions"] == [] and any("没带" in n for n in out["notes"])


def capture_req(target=None):
    r = fleet_req()
    r["world"]["own"]["fleet"] = [
        {"id": "AAA-1", "name": "运兵船", "size": "M", "purpose": "auxiliary", "marines": 40, "bstr": 900},
        {"id": "BBB-2", "name": "驱逐舰", "size": "L", "purpose": "fight", "marines": 0, "bstr": 0},
        {"id": "CCC-3", "name": "货船", "size": "M", "purpose": "trade"},
    ]
    r["world"]["own"]["target"] = target if target is not None else {
        "name": "海盗 Odysseus", "faction": "海盗", "hostile": True, "own": False,
        "size": "L", "hull": 100, "capturable": True, "resist": 700, "sector": "Argon Prime"}
    return r


def test_capture_plan():
    r = capture_req()
    p = subordinate.build_system_prompt(r, {})
    assert "陆战队 40 人" in p and "可以登舰夺取" in p and "登舰抵抗力 700" in p and '"capture"' in p
    acts, notes = subordinate.validate(
        [{"type": "capture", "boarders": ["AAA-1", "BBB-2"], "escorts": ["驱逐舰", "AAA-1"]},
         {"type": "capture", "boarders": ["AAA-1"]}], r)
    plan = next(a for a in acts if a["type"] == "plan")
    assert plan["items"] == [{"kind": "capture", "target": "海盗 Odysseus", "boarders": ["AAA-1"], "escorts": ["BBB-2"]}]
    assert any("驱逐舰" in n for n in notes) and any("只能夺一艘" in n for n in notes)


def test_capture_refused():
    # 没选目标 / S/M 船 / 不可夺取 / 没陆战队 / 打招呼时
    assert subordinate.validate([{"type": "capture", "boarders": ["AAA-1"]}], capture_req(target={}))[0] == []
    small = capture_req(target={"name": "小船", "size": "S", "own": False})
    acts, notes = subordinate.validate([{"type": "capture", "boarders": ["AAA-1"]}], small)
    assert acts == [] and any("L/XL" in n for n in notes)
    no = capture_req(target={"name": "Xenon K", "size": "XL", "capturable": False, "own": False})
    assert subordinate.validate([{"type": "capture", "boarders": ["AAA-1"]}], no)[0] == []
    acts, notes = subordinate.validate([{"type": "capture", "boarders": ["CCC-3"]}], capture_req())
    assert acts == [] and any("陆战队" in n for n in notes)
    assert subordinate.validate([{"type": "capture", "boarders": ["AAA-1"]}], capture_req(), allow_plan=False)[0] == []


def test_capture_by_target_id_without_selection():
    # 2026-11-04：和维克托通话时选不了船 → 部下从“附近可夺取的大船”里按编号点名
    r = capture_req(target={})
    r["world"]["own"]["capturables"] = [
        {"id": "PIR-777", "name": "海盗 航母", "faction": "海盗", "size": "XL", "hull": 90, "resist": 500, "hostile": True, "km": 12}]
    p = subordinate.build_system_prompt(r, {})
    assert "[PIR-777] 海盗 航母" in p and "离指挥官 12 km" in p
    acts, _ = subordinate.validate([{"type": "capture", "target": "PIR-777", "boarders": ["AAA-1"]}], r)
    plan = next(a for a in acts if a["type"] == "plan")
    assert plan["items"][0]["target_id"] == "PIR-777" and plan["items"][0]["target"] == "海盗 航母"
    acts, notes = subordinate.validate([{"type": "capture", "target": "XXX-000", "boarders": ["AAA-1"]}], r)
    assert acts == [] and any("XXX-000" in n for n in notes)


def test_capture_done_event():
    from ai_comms_core import prompts
    t = prompts.describe_event({"kind": "capture_done", "result": "success", "names": "海盗 Odysseus", "killed": 3})
    assert "夺下" in t and "阵亡 3 人" in t
    assert "打爆" in prompts.describe_event({"kind": "capture_done", "result": "destroyed", "names": "X"})
    assert "没能夺下" in prompts.describe_event({"kind": "capture_done", "result": "failed", "names": "X"})


def station_req(role="subordinate"):
    r = fleet_req(role)
    r["world"]["own"]["stationmods"] = [{"id": "module_gen_prod_energycells_01", "name": "能量电池生产"}]
    r["world"]["own"]["self"] = "STA-1" if role == "own_station" else "NOV-1"
    r["world"]["own"]["stations"] = [
        {"id": "STA-1", "name": "我的电池厂", "sector": "阿尔贡主星", "products": ["能量电池"], "prodmods": 2,
         "manager": "", "money": 0, "opmoney": 250000, "traders": 0, "miners": 0, "building": False},
        {"id": "STA-2", "name": "新工地", "sector": "大地主之所 I", "products": [], "prodmods": 0,
         "manager": "王经理", "money": 10, "opmoney": 0, "traders": 1, "miners": 0, "building": True},
    ]
    return r


def test_station_list_in_prompt():
    p = subordinate.build_system_prompt(station_req(), {})
    assert "[STA-1] 我的电池厂" in p and "没有经理" in p and "维持生产需要 250,000" in p
    assert "经理 王经理" in p and "正在施工" in p and '"expand_station"' in p and "station_trade" in p


def test_expand_staff_and_station_assign():
    r = station_req()
    acts, notes = subordinate.validate([
        {"type": "expand_station", "station": "我的电池厂", "product": "energycells", "modules": 9, "storage": 1},
        {"type": "expand_station", "station": "STA-2", "product": "energycells"},
        {"type": "staff_station", "station": "STA-1"},
        {"type": "assign", "ships": ["AAA-001", "BBB-001"], "task": "station_trade", "station": "STA-1"},
    ], r)
    items = next(a for a in acts if a["type"] == "plan")["items"]
    assert items[0] == {"kind": "expand", "station": "STA-1", "module": "module_gen_prod_energycells_01",
                        "name": "能量电池生产", "count": 5, "storage": 1}
    assert items[1] == {"kind": "staff", "station": "STA-1"}
    assert items[2] == {"kind": "assign", "task": "station_trade", "ships": ["AAA-001"], "station": "STA-1"}
    assert any("施工" in n for n in notes) and any("猎鹰" in n for n in notes)
    # 找不到站
    acts, notes = subordinate.validate([{"type": "staff_station", "station": "不存在"}], r)
    assert acts == [] and notes


def test_station_manager_defaults_to_self():
    r = station_req(role="own_station")
    acts, _ = subordinate.validate([{"type": "staff_station"}], r)
    assert acts[0]["items"] == [{"kind": "staff", "station": "STA-1"}]


def test_md_booleans_as_numbers():
    # MD 的 true/false 经过 Lua 可能是 1/0
    r = capture_req(target={"name": "我的船", "own": 1, "size": "L"})
    assert subordinate.validate([{"type": "capture", "boarders": ["AAA-1"]}], r)[0] == []
    r = capture_req(target={"name": "K", "own": 0, "size": "XL", "capturable": 0})
    acts, notes = subordinate.validate([{"type": "capture", "boarders": ["AAA-1"]}], r)
    assert acts == [] and any("不可夺取" in n for n in notes)
    r = station_req()
    r["world"]["own"]["stations"][1]["building"] = 1
    assert subordinate.validate([{"type": "expand_station", "station": "STA-2", "product": "energycells"}], r)[0] == []


def campaign_req():
    r = fleet_req()
    r["world"]["own"]["fleet"] += [
        {"id": "WAR-1", "name": "歼灭者", "size": "L", "purpose": "fight"},
        {"id": "WAR-2", "name": "护卫舰", "size": "M", "purpose": "fight"},
    ]
    r["world"]["own"]["factions"] = [
        {"id": "xenon", "name": "Xenon", "enemy": 1, "sectors": ["阿尔贡主星", "大地主之所 I"]},
        {"id": "teladi", "name": "特拉迪公司", "enemy": 0, "sectors": []},
    ]
    r["world"]["own"]["campaigns"] = [
        {"id": 3, "title": "清剿 敌对势力", "stage": 1, "stages": 2, "sector": "阿尔贡主星", "left": 4,
         "fleet": ["BBB-001"], "start": 2, "lost": 1, "minutes": 12}]
    return r


def test_campaign_prompt_and_plan():
    r = campaign_req()
    p = subordinate.build_system_prompt(r, {})
    assert "[xenon] Xenon（敌对）：阿尔贡主星、大地主之所 I" in p and "#3 清剿 敌对势力" in p and '"campaign"' in p
    acts, notes = subordinate.validate([{"type": "campaign", "goal": "war", "faction": "Xenon",
                                         "ships": ["WAR-1", "歼灭者", "AAA-001", "BBB-001", "WAR-2"]}], r)
    it = next(a for a in acts if a["type"] == "plan")["items"][0]
    assert it == {"kind": "campaign", "goal": "war", "sectors": ["阿尔贡主星", "大地主之所 I"], "targets": "all",
                  "ships": ["WAR-1", "WAR-2"], "faction": "xenon"}
    assert any("货船一号" in n and "已在别的作战计划里" in n for n in notes)
    # clear 不给势力 = 所有敌人；默认只打舰船
    acts, _ = subordinate.validate([{"type": "campaign", "goal": "clear", "sectors": ["大地主之所"], "ships": ["WAR-2"]}], r)
    it = acts[0]["items"][0]
    assert it["targets"] == "ships" and "faction" not in it and it["sectors"] == ["大地主之所 I"]
    # 势力没有已知星区、不认识的势力
    assert subordinate.validate([{"type": "campaign", "goal": "war", "faction": "teladi", "ships": ["WAR-1"]}], r)[0] == []
    assert subordinate.validate([{"type": "campaign", "faction": "火星人", "sectors": ["阿尔贡主星"], "ships": ["WAR-1"]}], r)[0] == []


def test_campaign_stop_add_and_events():
    r = campaign_req()
    acts, _ = subordinate.validate([{"type": "campaign_stop", "campaign": "#3"},
                                    {"type": "campaign_add", "campaign": 3, "ships": ["WAR-1", "AAA-001"]}], r)
    items = acts[0]["items"]
    assert items == [{"kind": "campaign_stop", "campaign": 3}, {"kind": "campaign_add", "campaign": 3, "ships": ["WAR-1"]}]
    assert subordinate.validate([{"type": "campaign_stop", "campaign": 9}], r)[0] == []
    from ai_comms_core import prompts
    ev = {"id": 3, "title": "打垮 Xenon", "stage": 2, "stages": 3, "sector": "B", "cleared": "A",
          "fleet": 4, "start": 6, "lost": 2, "left": 5}
    assert "A 已经清剿完毕" in prompts.describe_event(dict(ev, kind="campaign_stage"))
    assert "损失过半" in prompts.describe_event(dict(ev, kind="campaign_losses"))
    assert "全部完成" in prompts.describe_event(dict(ev, kind="campaign_done"))
    assert "全军覆没" in prompts.describe_event(dict(ev, kind="campaign_failed"))
    assert "45 分钟" in prompts.describe_event(dict(ev, kind="campaign_stalled"))


# ---------------- M20 定期经营汇报 ----------------
from ai_comms_core import prompts


def test_repair_task_and_price_in_assets():
    r = fleet_req()
    r["world"]["own"]["fleet"][0].update({"hull": 70, "repair": 85000})
    p = subordinate.build_system_prompt(r, {})
    assert "repair" in p and "修理约 85,000 Cr" in p
    acts, _ = subordinate.validate([{"type": "assign", "ships": ["AAA-001"], "task": "repair"}], r)
    assert acts[0]["items"] == [{"kind": "assign", "task": "repair", "ships": ["AAA-001"]}]


def test_ops_report_station_text():
    ev = {"kind": "ops_report", "scope": "station", "name": "能量站", "id": "ST-1", "sector": "阿尔贡主星",
          "manager": "王经理", "traders": 0, "miners": 0,
          "issues": {"1": {"kind": "low_funds", "money": 1000, "need": 600000},
                     "2": {"kind": "short_wares", "wares": {"1": "能量电池", "2": "水"}},
                     "3": {"kind": "station_damaged", "hull": 55}}}
    t = prompts.describe_event(ev)
    assert "王经理" in t and "600,000" in t and "能量电池、水" in t and "55%" in t and "station_trade" in t
    assert "没有经理" in prompts.describe_event({"kind": "ops_report", "scope": "station", "issues": [{"kind": "no_manager"}]})
    assert prompts.describe_event({"kind": "ops_report", "scope": "station", "issues": []}) == ""
    assert "三五句话" in prompts.event_user_text(ev)


def test_ops_report_fleet_text():
    ev = {"kind": "ops_report", "scope": "fleet", "issues": [
        {"kind": "ship_damaged", "id": "AAA-001", "name": "货船一号", "hull": 30, "repair": 120000, "sector": "A"},
        {"kind": "idle", "id": "BBB-002", "name": "矿工", "purpose": "mine", "sector": "B"}]}
    t = prompts.describe_event(ev)
    assert "[AAA-001] 货船一号 船体只剩 30%" in t and "120,000" in t and "repair" in t
    assert "[BBB-002] 矿工（矿船） 在 B 闲着" in t and "编入空间站" in t
    assert prompts.describe_event({"kind": "ops_report", "scope": "fleet"}) == ""


def test_ops_report_event_replies_carry_no_plan():
    # 汇报来电（event）里模型就算给了计划也要丢掉，等指挥官回话再出计划
    acts, _ = subordinate.validate([{"type": "assign", "ships": ["AAA-001"], "task": "repair"}], fleet_req(), allow_plan=False)
    assert acts == []


# ---------------- M21 舰队编组与长期护航 ----------------
def test_daily_ops_plan_items():
    """2026-11-08 P0-3：改名 / 追加班费 / 编入调出 的校验。"""
    r = fleet_req()
    r["player"]["credits"] = 5_000_000
    r["world"]["own"]["stations"] = [
        {"id": "STA-100", "name": "我的工厂", "sector": "阿尔贡主星", "money": 0, "buildmoney": 0}]
    acts, _ = subordinate.validate([{"type": "rename", "target": "货船一号", "name": "海燕号"}], r)
    assert acts[0]["items"][0] == {"kind": "rename", "target": "AAA-001", "tkind": "ship", "name": "海燕号"}
    acts, _ = subordinate.validate([{"type": "rename", "target": "我的工厂", "name": "一号基地"}], r)
    assert acts[0]["items"][0]["tkind"] == "station" and acts[0]["items"][0]["target"] == "STA-100"
    acts, notes = subordinate.validate([{"type": "rename", "target": "货船一号", "name": "名" * 50}], r)
    assert acts == [] and any("名字太长" in n for n in notes)
    acts, _ = subordinate.validate([{"type": "fund", "station": "我的工厂", "part": "build", "amount": 500000}], r)
    assert acts[0]["items"][0] == {"kind": "fund", "station": "STA-100", "part": "build", "amount": 500000}
    acts, notes = subordinate.validate([{"type": "fund", "station": "我的工厂", "amount": 9_000_000}], r)
    assert acts == [] and any("太多" in n for n in notes)
    acts, _ = subordinate.validate([{"type": "commander", "ship": "货船一号", "commander": "猎鹰"}], r)
    assert acts[0]["items"][0] == {"kind": "commander", "ship": "AAA-001", "commander": "BBB-001", "assignment": "defence"}
    acts, _ = subordinate.validate([{"type": "commander", "ship": "货船一号", "commander": "我的工厂"}], r)
    assert acts[0]["items"][0] == {"kind": "commander", "ship": "AAA-001", "commander": "STA-100", "assignment": "trade"}
    acts, _ = subordinate.validate([{"type": "commander", "ship": "货船一号", "commander": "player"}], r)
    assert acts[0]["items"][0]["assignment"] == "defence"
    acts, _ = subordinate.validate([{"type": "commander", "ship": "货船一号"}], r)
    assert acts[0]["items"][0]["commander"] == "" and acts[0]["items"][0]["assignment"] == ""
    acts, notes = subordinate.validate([{"type": "commander", "ship": "货船一号", "commander": "AAA-001"}], r)
    assert acts == [] and any("自己" in n for n in notes)


def test_sell_ship_and_crew_items():
    """2026-11-08 P0-3b2：卖船 / 船员调动的校验。"""
    r = fleet_req()
    acts, _ = subordinate.validate([{"type": "sell_ship", "ship": "货船一号"}], r)
    assert acts[0]["items"][0] == {"kind": "sell_ship", "ship": "AAA-001"}
    acts, notes = subordinate.validate([{"type": "sell_ship", "ship": "不存在的船"}], r)
    assert acts == [] and any("找不到要卖的船" in n for n in notes)
    acts, _ = subordinate.validate([{"type": "transfer_crew", "from": "货船一号", "to": "货船二号", "count": 3}], r)
    assert acts[0]["items"][0] == {"kind": "crew", "from": "AAA-001", "to": "AAA-002", "count": 3, "role": ""}
    acts, notes = subordinate.validate([{"type": "transfer_crew", "from": "货船一号", "to": "货船一号"}], r)
    assert acts == [] and any("同一艘" in n for n in notes)
    # 数量夹到 1~20
    acts, _ = subordinate.validate([{"type": "transfer_crew", "from": "货船一号", "to": "货船二号", "count": 99}], r)
    assert acts[0]["items"][0]["count"] == 20


def test_meeting_lines_semicolon_split():
    """2026-11-08 复核抓到的 bug：单行用“；”分隔多个“名字：台词”时不能丢掉第一个说话人。"""
    ml = subordinate.meeting_lines("维克托：都到齐了；张经理：电池2 缺硅矿")
    assert [x["speaker"] for x in ml] == ["维克托", "张经理"]
    assert ml[0]["text"] == "都到齐了"


def test_meeting_lines_split():
    """2026-11-08 P1-10a：会议回复按“名字：台词 / 【名字】台词”拆成多行。"""
    ml = subordinate.meeting_lines("【维克托】都到齐了。\n【张经理】电池2 缺硅矿。\n维克托：散会。")
    assert len(ml) == 3
    assert ml[0] == {"speaker": "维克托", "text": "都到齐了。"}
    assert ml[1]["speaker"] == "张经理"
    assert ml[2]["speaker"] == "维克托" and ml[2]["text"] == "散会。"
    assert subordinate.meeting_lines("就一句话") == [{"speaker": "", "text": "就一句话"}]


def test_meeting_action_and_prompt():
    """2026-11-08 P1-10a：只有总督能开会；会议提示词带参与者与发言格式。"""
    rg = fleet_req(role="governor")
    acts, _ = subordinate.validate([{"type": "meeting", "subject": "这个月生产"}], rg)
    assert acts == [{"type": "meeting", "subject": "这个月生产"}]
    acts, notes = subordinate.validate([{"type": "meeting"}], fleet_req(role="subordinate"))
    assert acts == [] and any("只有总督" in n for n in notes)
    acts, notes = subordinate.validate([{"type": "meeting_end"}], rg)
    assert acts == [] and any("不在会议" in n for n in notes)
    rg2 = fleet_req(role="governor")
    rg2["meeting"] = {"subject": "这个月生产", "participants": []}
    acts, _ = subordinate.validate([{"type": "meeting_end"}], rg2)
    assert acts == [{"type": "meeting_end"}]
    rg["meeting"] = {"subject": "这个月生产",
                     "participants": [{"name": "维克托", "role": "总督", "where": "总部"},
                                      {"name": "张经理", "role": "经理", "where": "电池2"}]}
    p = subordinate.build_system_prompt(rg, {})
    assert "【多人会议】" in p and "张经理" in p and "meeting_end" in p


def test_tasks_and_offer_in_prompt():
    """2026-11-08 P1-8a：任务可见性——进行中的委托 + 待确认委托（数据来自 AI 通讯任务系统/原版任务列表）。"""
    r = fleet_req()
    r["world"]["own"]["tasks"] = [
        {"tid": 1, "title": "送能量电池", "kind": "deliver", "reward": 12000, "minutes": 30,
         "giver": "电池2", "warename": "能量电池", "amount": 500},
    ]
    r["world"]["own"]["offer"] = {"title": "护送货船", "kind": "kill", "reward": 8000, "minutes": 20,
                                  "giver": "张经理", "warename": "", "amount": 0}
    p = subordinate.build_system_prompt(r, {})
    assert "进行中的委托" in p and "送能量电池" in p and "12,000" in p
    assert "当前待确认的委托" in p and "护送货船" in p and "不能替指挥官接受" in p


def test_station_trade_rule_and_discount_items():
    """2026-11-08 P1-6b：站交易限制 / 折扣（不含“拉黑某势力”）的校验。"""
    r = fleet_req()
    r["world"]["own"]["stations"] = [{"id": "STA-100", "name": "我的工厂", "sector": "阿尔贡主星",
                                      "wares": [{"id": "energycells", "name": "能量电池", "kind": "product"}],
                                      "trades": []}]
    r["world"]["own"]["factions"] = [{"id": "argon", "name": "阿尔贡联邦"}, {"id": "teladi", "name": "特拉迪"}]
    acts, _ = subordinate.validate(
        [{"type": "station_trade_rule", "station": "我的工厂", "buy": "own", "sell": "free"}], r)
    assert acts[0]["items"][0] == {"kind": "trade_rule", "station": "STA-100", "ware": None,
                                   "buyown": True, "sellown": False}
    acts, _ = subordinate.validate(
        [{"type": "station_trade_rule", "station": "我的工厂", "ware": "能量电池", "sell": "own"}], r)
    assert acts[0]["items"][0]["ware"] == "energycells" and acts[0]["items"][0]["sellown"] is True
    acts, _ = subordinate.validate(
        [{"type": "station_discount", "station": "我的工厂", "faction": "阿尔贡联邦", "amount": 30}], r)
    assert acts[0]["items"][0] == {"kind": "discount", "station": "STA-100", "faction": "argon",
                                   "amount": 30, "minutes": 60}
    acts, notes = subordinate.validate(
        [{"type": "station_discount", "station": "我的工厂", "faction": "阿尔贡联邦", "amount": 300}], r)
    assert acts == [] and any("1~100" in n for n in notes)
    acts, _ = subordinate.validate(
        [{"type": "station_discount_remove", "station": "我的工厂", "faction": "特拉迪"}], r)
    assert acts[0]["items"][0] == {"kind": "discount_remove", "station": "STA-100", "faction": "teladi"}
    acts, notes = subordinate.validate(
        [{"type": "station_trade_rule", "station": "我的工厂", "ware": "不存在的货"}], r)
    assert acts == [] and any("不认识这种货" in n for n in notes)
    # 站里不买卖的货 → 拒绝（避免静默 no-op）；只改买/只改卖 → 另一边保持原样
    acts, notes = subordinate.validate(
        [{"type": "station_trade_rule", "station": "我的工厂", "ware": "黏土电子"}], r)
    assert acts == [] and any("不买卖这种货" in n for n in notes)
    acts, _ = subordinate.validate(
        [{"type": "station_trade_rule", "station": "我的工厂", "buy": "own"}], r)
    assert acts[0]["items"][0]["buyown"] is True and acts[0]["items"][0]["sellown"] is None
    acts, notes = subordinate.validate([{"type": "station_trade_rule", "station": "我的工厂"}], r)
    assert acts == [] and any("至少给一个" in n for n in notes)
    acts, notes = subordinate.validate(
        [{"type": "station_trade_rule", "station": "我的工厂", "buy": "瞎写"}], r)
    assert acts == [] and any("只能" in n for n in notes)
    # 折扣：不能给玩家自己、势力名歧义、超过 7 天截断
    acts, notes = subordinate.validate(
        [{"type": "station_discount", "station": "我的工厂", "faction": "player", "amount": 20}], r)
    assert acts == [] and any("玩家" in n for n in notes)
    acts, notes = subordinate.validate(
        [{"type": "station_discount", "station": "我的工厂", "faction": "不存在势力", "amount": 20}], r)
    assert acts == [] and any("不认识" in n for n in notes)
    acts, notes = subordinate.validate(
        [{"type": "station_discount", "station": "我的工厂", "faction": "阿尔贡联邦", "amount": 20,
          "minutes": 99999}], r)
    assert acts[0]["items"][0]["minutes"] == 10080 and any("7 天" in n for n in notes)


def test_expand_modules_item():
    """2026-11-08 P1-7b：按模块扩建——只认识已拥有蓝图里的模块 id/名字。"""
    r = fleet_req()
    r["world"]["own"]["stations"] = [{"id": "STA-100", "name": "我的工厂", "sector": "阿尔贡主星"}]
    r["world"]["own"]["blueprints"] = {"count": 3, "mods": 2, "total": 40,
                                       "has": [{"id": "module_arg_defence_01", "name": "防御模块"},
                                               {"id": "module_arg_storage_01", "name": "仓库模块"}],
                                       "missing": []}
    acts, notes = subordinate.validate(
        [{"type": "expand_modules", "station": "我的工厂", "modules": ["防御模块", "module_arg_storage_01"]}], r)
    assert acts[0]["items"][0] == {"kind": "expand_modules", "station": "STA-100",
                                   "modules": ["module_arg_defence_01", "module_arg_storage_01"]}
    acts, notes = subordinate.validate(
        [{"type": "expand_modules", "station": "我的工厂", "modules": ["没买的模块"]}], r)
    assert acts == [] and any("蓝图" in n for n in notes)


def test_station_module_grade_item():
    """2026-11-08 P1-7a：站的模块配装档次（低/中/高 → 0.1/0.5/1.0）。"""
    r = fleet_req()
    r["world"]["own"]["stations"] = [{"id": "STA-100", "name": "我的工厂", "sector": "阿尔贡主星",
                                      "modgrade": 0.5, "trades": []}]
    acts, _ = subordinate.validate([{"type": "station_module_grade", "station": "我的工厂", "grade": "高配"}], r)
    assert acts[0]["items"][0] == {"kind": "module_grade", "station": "STA-100", "grade": "high", "level": 1.0}
    acts, _ = subordinate.validate([{"type": "station_module_grade", "station": "我的工厂", "grade": "low"}], r)
    assert acts[0]["items"][0]["level"] == 0.1
    acts, notes = subordinate.validate([{"type": "station_module_grade", "station": "我的工厂", "grade": "顶配"}], r)
    assert acts == [] and any("低配" in n for n in notes)
    # 模型直接给 0.1/0.5/1.0 也要接受
    acts, _ = subordinate.validate([{"type": "station_module_grade", "station": "我的工厂", "grade": 1.0}], r)
    assert acts[0]["items"][0]["level"] == 1.0
    acts, _ = subordinate.validate([{"type": "station_module_grade", "station": "我的工厂", "grade": 0.1}], r)
    assert acts[0]["items"][0]["grade"] == "low"
    p = subordinate.build_system_prompt(r, {})
    assert "模块配装 标配（0.5）" in p
    r["world"]["own"]["stations"][0]["rawmodgrade"] = -1
    assert "模块配装 游戏默认（没单独设过）" in subordinate.build_system_prompt(r, {})


def test_station_tradeware_items():
    """2026-11-08 P1-6a：站务配置——贸易商品买卖规则 / 移出 / 全站交易开关。"""
    r = fleet_req()
    r["world"]["own"]["stations"] = [{"id": "STA-100", "name": "我的工厂", "sector": "阿尔贡主星",
                                      "trades": ["能量电池"]}]
    acts, _ = subordinate.validate(
        [{"type": "station_tradeware", "station": "我的工厂", "ware": "能量电池", "buy": False, "sell": True}], r)
    assert acts[0]["items"][0] == {"kind": "tradeware", "station": "STA-100", "ware": "energycells",
                                   "buy": False, "sell": True, "lock_price": False}
    acts, _ = subordinate.validate(
        [{"type": "station_tradeware", "station": "我的工厂", "ware": "能量电池", "lock_price": True}], r)
    assert acts[0]["items"][0]["buy"] is True and acts[0]["items"][0]["sell"] is True
    acts, _ = subordinate.validate(
        [{"type": "station_tradeware_remove", "station": "我的工厂", "ware": "能量电池"}], r)
    assert acts[0]["items"][0] == {"kind": "tradeware_remove", "station": "STA-100", "ware": "energycells"}
    acts, _ = subordinate.validate([{"type": "station_trading", "station": "我的工厂", "enabled": False}], r)
    assert acts[0]["items"][0] == {"kind": "station_offers", "station": "STA-100", "enabled": False}
    acts, notes = subordinate.validate([{"type": "station_tradeware", "station": "我的工厂", "ware": "不存在的货"}], r)
    assert acts == [] and any("不认识这种货" in n for n in notes)
    # 产品/原料不能当额外贸易商品；不是额外贸易商品的也移不出
    r2 = fleet_req()
    r2["world"]["own"]["stations"] = [{"id": "STA-100", "name": "我的工厂", "sector": "阿尔贡主星",
                                       "wares": [{"id": "energycells", "name": "能量电池", "kind": "product"}]}]
    acts, notes = subordinate.validate(
        [{"type": "station_tradeware", "station": "我的工厂", "ware": "能量电池"}], r2)
    assert acts == [] and any("在产品" in n or "生产规则" in n for n in notes)
    acts, notes = subordinate.validate(
        [{"type": "station_tradeware_remove", "station": "我的工厂", "ware": "能量电池"}], r2)
    assert acts == [] and any("额外贸易商品" in n for n in notes)
    p = subordinate.build_system_prompt(r, {})
    assert "贸易商品（额外买入/卖出）：能量电池" in p


def test_trade_route_and_stop_items():
    """2026-11-08 P0-4：长期贸易路线（复用跑单验证 + loop 标记）与停止路线。"""
    r = fleet_req()
    r["_market"] = market_event()
    acts, notes = subordinate.validate(
        [{"type": "trade_route", "ship": "货船一号", "ware": "能量电池", "buy_at": "SEL-1", "sell_at": "BUY-1"}], r)
    item = acts[0]["items"][0]
    assert item["kind"] == "trade_run" and item.get("loop") is True
    assert item["ship"] == "AAA-001" and item["buy_at"] == "SEL-1" and item["sell_at"] == "BUY-1"
    assert not notes
    # 没查行情不能设路线
    r2 = fleet_req()
    assert subordinate.validate([{"type": "trade_route", "ship": "AAA-001", "ware": "energycells"}], r2)[0] == []
    # 停止：指定船 / 全部
    acts, _ = subordinate.validate([{"type": "route_stop", "ship": "货船一号"}], r)
    assert acts[0]["items"][0] == {"kind": "route_stop", "ship": "AAA-001"}
    acts, _ = subordinate.validate([{"type": "route_stop"}], r)
    assert acts[0]["items"][0] == {"kind": "route_stop", "ship": None}
    acts, notes = subordinate.validate([{"type": "route_stop", "ship": "不存在的船"}], r)
    assert acts == [] and any("找不到要停路线" in n for n in notes)


def test_ware_id_compound_names():
    """评审 R4：复合货名不能被短别名抢走。"""
    from ai_comms_core import subordinate as S
    assert S._ware_id("反物质电池") == "antimattercells"
    assert S._ware_id("电池") == "energycells"
    assert S._ware_id("智能芯片") == "smartchips"
    assert S._ware_id("微芯片") == "microchips"
    assert S._ware_id("energycells") == "energycells"
    assert S._ware_id("不存在的货") is None


def test_transfer_cargo_and_cancel_build_items():
    """2026-11-08 P0-3b1：船对船转移货物 / 取消在建的站。"""
    r = fleet_req()
    r["world"]["own"]["stations"] = [{"id": "STA-100", "name": "我的工厂", "sector": "阿尔贡主星", "building": True}]
    acts, _ = subordinate.validate(
        [{"type": "transfer_cargo", "from": "货船一号", "to": "货船二号", "ware": "能量电池", "amount": 300}], r)
    assert acts[0]["items"][0] == {"kind": "cargo", "from": "AAA-001", "to": "AAA-002",
                                   "ware": "energycells", "amount": 300}
    acts, notes = subordinate.validate(
        [{"type": "transfer_cargo", "from": "货船一号", "to": "货船一号", "ware": "energycells"}], r)
    assert acts == [] and any("同一艘" in n for n in notes)
    acts, notes = subordinate.validate(
        [{"type": "transfer_cargo", "from": "货船一号", "to": "货船二号", "ware": "不存在的货"}], r)
    assert acts == [] and any("不认识这种货" in n for n in notes)
    acts, _ = subordinate.validate([{"type": "cancel_build", "station": "我的工厂"}], r)
    assert acts[0]["items"][0] == {"kind": "cancel_build", "station": "STA-100"}


def test_daily_ops_in_prompt():
    p = subordinate.build_system_prompt(fleet_req(), {})
    assert '"rename"' in p and '"fund"' in p and '"commander"' in p


def fleet_req2():
    r = fleet_req()
    r["world"]["own"]["fleet"] += [
        {"id": "BBB-002", "name": "猎鹰二号", "size": "M", "purpose": "fight"},
        {"id": "BBB-003", "name": "猎鹰三号", "size": "M", "purpose": "fight"},
    ]
    r["world"]["own"]["stations"] = [{"id": "ST-1", "name": "能量站", "sector": "阿尔贡主星"}]
    return r


def test_form_fleet_escort_trader():
    r = fleet_req2()
    acts, notes = subordinate.validate([{"type": "form_fleet", "leader": "AAA-001", "ships": ["BBB-002", "BBB-003", "AAA-002"],
                                         "role": "护航"}], r)
    assert acts[0]["items"] == [{"kind": "fleet", "leader": "AAA-001", "ships": ["BBB-002", "BBB-003"], "role": "escort",
                                 "name": "货船一号护卫队"}]
    assert any("货船二号" in n for n in notes)


def test_form_fleet_player_and_station():
    r = fleet_req2()
    r["world"]["player"]["in_ship"] = True
    acts, _ = subordinate.validate([{"type": "form_fleet", "leader": "player", "ships": ["BBB-002"], "role": "attack", "name": "近卫"}], r)
    assert acts[0]["items"][0] == {"kind": "fleet", "leader": "player", "ships": ["BBB-002"], "role": "attack", "name": "近卫"}
    acts, _ = subordinate.validate([{"type": "form_fleet", "leader": "能量站", "ships": ["BBB-003"], "role": "attack"}], r)
    assert acts[0]["items"][0]["leader"] == "ST-1" and acts[0]["items"][0]["role"] == "escort"   # 空间站只能防御
    r["world"]["player"]["in_ship"] = False
    assert subordinate.validate([{"type": "form_fleet", "leader": "player", "ships": ["BBB-002"]}], r)[0] == []


def test_fleet_in_prompt_and_merge_and_refill():
    r = fleet_req2()
    r["world"]["own"]["fleets"] = [{"id": 2, "name": "护卫队", "role": "escort", "leader": "AAA-001", "leadername": "货船一号",
                                    "members": {"1": "BBB-002"}, "start": 3, "lost": 2,
                                    "recent": [{"ware": "ship_arg_s_fighter_01_a", "name": "Elite"}]}]
    p = subordinate.build_system_prompt(r, {})
    assert "#2「护卫队」" in p and "[BBB-002]" in p and "累计损失 2 艘" in p and "Elite[ship_arg_s_fighter_01_a]" in p
    assert "form_fleet" in p
    # 同一个领队：并进已有舰队
    acts, _ = subordinate.validate([{"type": "form_fleet", "leader": "AAA-001", "ships": ["BBB-003"]}], r)
    assert acts[0]["items"][0]["fleet"] == 2 and acts[0]["items"][0]["name"] == "护卫队"
    # 补位：buy 带舰队编号
    acts, notes = subordinate.validate([{"type": "buy", "ship": "Elite", "count": 2, "fleet": "#2"}], r)
    assert acts[0]["items"][0]["fleet"] == 2 and not notes
    acts, notes = subordinate.validate([{"type": "buy", "ship": "Elite", "fleet": 9}], r)
    assert "fleet" not in acts[0]["items"][0] and notes
    # 解散 / 调出
    acts, _ = subordinate.validate([{"type": "disband_fleet", "fleet": 2}], r)
    assert acts[0]["items"] == [{"kind": "fleet_disband", "fleet": 2}]
    acts, _ = subordinate.validate([{"type": "disband_fleet", "fleet": "护卫队", "ships": ["BBB-002"]}], r)
    assert acts[0]["items"] == [{"kind": "fleet_disband", "fleet": 2, "ships": ["BBB-002"]}]
    assert subordinate.validate([{"type": "disband_fleet", "fleet": 2, "ships": ["BBB-003"]}], r)[0] == []


def test_fleet_event_texts():
    t = prompts.describe_event({"kind": "fleet_losses", "id": 2, "name": "护卫队", "count": 1, "names": "猎鹰二号",
                                "alive": 1, "lost": 2, "types": "Elite[ship_arg_s_fighter_01_a]"})
    assert "猎鹰二号" in t and "补位" in t and "fleet" in t and "Elite" in t
    assert "领队没了" in prompts.describe_event({"kind": "fleet_leader_lost", "id": 2, "name": "护卫队", "alive": 1})
    assert subordinate.needs_plan_fix({"reply": "请点执行", "actions": [{"type": "form_fleet"}]}) is False


# ---------------- M22 情报与交易建议 ----------------
def market_event():
    return {"kind": "market_data", "from_sector": "阿尔贡主星", "sectors": 12,
            "wares": [{"id": "energycells", "name": "能量电池", "avg": 16,
                       "sells": {"1": {"station": "太阳能电站", "id": "SEL-1", "sector": "A", "faction": "阿尔贡", "price": 12, "amount": 8000, "jumps": 1},
                                 "2": {"station": "贵电站", "id": "SEL-2", "sector": "B", "price": 15, "amount": 500, "jumps": 2}},
                       "buys": [{"station": "船厂", "id": "BUY-1", "sector": "C", "price": 20, "amount": 6000, "jumps": 3},
                                {"station": "便宜买家", "id": "BUY-2", "sector": "D", "price": 11, "amount": 9000, "jumps": 1}]}],
            "ships": [{"id": "AAA-001", "name": "货船一号", "sector": "A", "caps": {"energycells": 5000}},
                      {"id": "AAA-002", "name": "货船二号", "sector": "A", "caps": {"$energycells": 3000}}]}


def test_match_ware():
    assert subordinate.match_ware("能量电池") == "energycells"
    assert subordinate.match_ware("硅晶圆") == "siliconwafers" and subordinate.match_ware("硅") == "silicon"
    assert subordinate.match_ware("Hull Parts") == "hullparts" and subordinate.match_ware("[claytronics]") == "claytronics"
    assert subordinate.match_ware("香蕉皮") is None


def test_market_query_action():
    r = fleet_req()
    acts, _ = subordinate.validate([{"type": "market_query", "wares": ["能量电池", "船体部件"]}], r)
    assert acts == [{"type": "market_query", "wares": ["energycells", "hullparts"]}]
    acts, _ = subordinate.validate([{"type": "market_query"}], r)
    assert acts[0]["wares"] == subordinate.DEFAULT_MARKET
    assert subordinate.validate([{"type": "market_query", "wares": ["能量电池"]}], r, allow_plan=False)[0] == []
    assert subordinate.needs_plan_fix({"reply": "请点执行", "actions": [{"type": "market_query"}]}) is False


def test_market_text_and_routes():
    ev = market_event()
    routes = prompts.market_routes(ev)
    assert routes[0]["buy"]["id"] == "SEL-1" and routes[0]["sell"]["id"] == "BUY-1"
    assert routes[0]["amount"] == 5000 and routes[0]["profit"] == 40000 and routes[0]["ship"]["id"] == "AAA-001"
    assert all(r["unit"] > 0 for r in routes)
    t = prompts.describe_event(ev)
    assert "太阳能电站" in t and "12 Cr × 8,000" in t and "约赚 40,000 Cr" in t and "trade_run" in t
    assert "没对上" in prompts.describe_event({"kind": "market_data", "wares": []})
    mem = {}
    prompts.remember_event(mem, ev, 100)
    assert len(mem["events"][0]["text"]) < 40


def test_trade_run_plan():
    r = fleet_req()
    assert subordinate.validate([{"type": "trade_run", "ship": "AAA-001", "ware": "energycells", "buy_at": "SEL-1", "sell_at": "BUY-1"}], r)[0] == []
    r["_market"] = market_event()
    acts, notes = subordinate.validate([{"type": "trade_run", "ship": "货船一号", "ware": "能量电池", "buy_at": "SEL-1",
                                         "sell_at": "船厂", "amount": 99999}], r)
    assert acts[0]["items"] == [{"kind": "trade_run", "ship": "AAA-001", "ware": "energycells", "buy_at": "SEL-1",
                                 "sell_at": "BUY-1", "amount": 6000, "buy_price": 12, "sell_price": 20}]
    assert not notes
    acts, notes = subordinate.validate([{"type": "trade_run", "ship": "AAA-001", "ware": "energycells", "buy_at": "SEL-2", "sell_at": "BUY-2"}], r)
    assert acts and any("亏" in n for n in notes)
    assert subordinate.validate([{"type": "trade_run", "ship": "BBB-001", "ware": "energycells", "buy_at": "SEL-1", "sell_at": "BUY-1"}], r)[0] == []
    p = subordinate.build_system_prompt(dict(r, _market=dict(market_event(), age_min=3)), {})
    assert "3 分钟前" in p and "约赚 40,000" in p


def test_engine_market_event_flow(tmp_path):
    from ai_comms_core.engine import Engine
    from ai_comms_core.llm import MockLLM
    from ai_comms_core.memory import MemoryStore
    import json as _j
    r = fleet_req()
    r["type"] = "event"
    r["event"] = market_event()
    llm = MockLLM([_j.dumps({"reply": "太阳能电站最便宜", "actions": [
        {"type": "market_query", "wares": ["水"]},
        {"type": "trade_run", "ship": "AAA-001", "ware": "energycells", "buy_at": "SEL-1", "sell_at": "BUY-1", "amount": 5000}]})])
    eng = Engine(DEFAULTS, llm, MemoryStore(tmp_path))
    out = _j.loads(eng.handle_raw(_j.dumps(r)))
    types = [a["type"] for a in out["actions"]]
    assert "market_query" not in types and "plan" in types
    mem = MemoryStore(tmp_path).load(str(r.get("save_id") or "default"), str(r["npc"].get("id")))
    assert mem["state"]["market"]["wares"]


def test_trade_run_to_own_station():
    r = fleet_req()
    r["world"]["own"]["stations"] = [{"id": "MY-1", "name": "总部", "sector": "A"}]
    r["_market"] = market_event()
    acts, notes = subordinate.validate([{"type": "trade_run", "ship": "AAA-001", "ware": "energycells", "buy_at": "SEL-1",
                                         "sell_at": "总部", "amount": 3000}], r)
    assert acts[0]["items"][0] == {"kind": "trade_run", "ship": "AAA-001", "ware": "energycells", "buy_at": "SEL-1",
                                   "sell_at": "MY-1", "amount": 3000, "buy_price": 12, "sell_price": 0, "own": True}


def test_dsml_and_truncated_recovery():
    from ai_comms_core.engine import _recover
    dsml = ('<｜｜DSML｜｜ calls>\n<｜｜DSML｜｜ invoke name="campaign">\n'
            '<｜｜DSML｜｜ parameter name="goal" string="true">clear</｜｜DSML｜｜ parameter>\n'
            '<｜｜DSML｜｜ parameter name="ships" string="false">["BBB-001"]</｜｜DSML｜｜ parameter>\n</｜｜DSML｜｜ invoke>')
    rec = _recover(dsml)
    assert rec["actions"] == [{"type": "campaign", "goal": "clear", "ships": ["BBB-001"]}] and rec["reply"]
    assert _recover('{"reply": "收到", "actions": [{"type": "as')["reply"] == "收到"


def test_needs_plan_fix_on_promises():
    r = fleet_req()
    assert subordinate.needs_plan_fix({"reply": "计划已递到您面板上，请确认执行", "actions": []}, r)
    assert subordinate.needs_plan_fix({"reply": "收到，我让 AAA-002 马上出发", "actions": []}, r)
    assert subordinate.needs_plan_fix({"reply": "收到，长官，我带队向您靠拢，十艘灰鲭鲨一队跟着我走", "actions": []}, r)
    assert subordinate.needs_plan_fix({"reply": "收到，我带舰队过去", "actions": []}, r)
    assert not subordinate.needs_plan_fix({"reply": "带东西的是 AAA-002", "actions": []}, r)


def test_remembered_target_in_prompt():
    p = subordinate.build_system_prompt(sub_req(target={"name": "海盗 Odysseus", "remembered": 1, "minutes": 3, "size": "L"}), {})
    assert "约 3 分钟前选中过的目标" in p and "海盗 Odysseus" in p


def test_config_max_tokens_floor(tmp_path):
    import json as _j
    from ai_comms_core.config import load_config
    f = tmp_path / "c.json"
    f.write_text(_j.dumps({"max_tokens": 500}), encoding="utf-8")
    assert load_config(f)["max_tokens"] >= 1500


def test_recover_bare_action_list():
    from ai_comms_core.engine import _recover
    rec = _recover('[{"type": "campaign_stop", "campaign": 1}] </actions>')
    assert rec["actions"] == [{"type": "campaign_stop", "campaign": 1}] and rec["reply"]
    rec = _recover('好的长官 <actions>[{"type": "order", "order": "hold"}]</actions>')
    assert rec["reply"] == "好的长官" and rec["actions"][0]["order"] == "hold"


def test_mine_sector_must_match_miner_type():
    from ai_comms_core import subordinate
    req = {"npc": {"role": "subordinate"}, "world": {"own": {
        "sectors": ["Great Reef", "Argon Prime"],
        "mining": [{"sector": "Great Reef", "wares": ["hydrogen", "helium"]}, {"sector": "Argon Prime", "wares": ["ore", "silicon"]}],
        "fleet": [{"id": "DAC-207", "name": "鼠海豚", "purpose": "mine", "mtype": "solid", "pskill": 20, "sector": "Great Reef"},
                  {"id": "GAS-001", "name": "气矿", "purpose": "mine", "mtype": "liquid", "sector": "Great Reef"}]}}}
    acts, notes = subordinate.validate([{"type": "assign", "ships": ["DAC-207", "GAS-001"], "task": "mine", "sector": "Great Reef"}], req)
    assert acts[0]["items"][0]["ships"] == ["GAS-001"] and "鼠海豚" in notes[0] and "氢" in notes[0]
    acts, _ = subordinate.validate([{"type": "assign", "ships": ["DAC-207"], "task": "mine", "sector": "Argon Prime"}], req)
    assert acts[0]["items"][0]["ships"] == ["DAC-207"]
    text = "\n".join(subordinate.describe_assets(req))
    assert "固体矿船" in text and "⚠所在星区没有它能采的矿" in text and "Great Reef：氦、氢" in text and "新手船长" in text


def test_attacker_is_default_target():
    t = {"name": "SCA 抢劫者 牛头怪", "faction": "SCA", "hostile": False, "attacker": True}
    p = subordinate.build_system_prompt(sub_req(target=t), {})
    assert "正在攻击你的船" in p and "牛头怪" in p
    acts, notes = subordinate.validate([{"type": "order", "order": "attack"}], sub_req(target=t))
    assert acts == [{"type": "order", "order": "attack"}] and not notes


# ---------------------------------------------------------------- 2026-11-06 空间站生产明细
def test_station_production_text():
    x = {"id": "ABC-123", "name": "电池厂", "pnow": 2, "pwait": 1, "pfull": 0,
         "wf": 100, "wfopt": 300, "wfcap": 250, "rates": True,
         "wares": [
             {"id": "energycells", "name": "能量电池", "kind": "product", "stock": 980, "target": 1000,
              "prod": 3000, "prodfull": 6000, "cons": 500},
             {"id": "ore", "name": "矿石", "kind": "resource", "stock": 500, "target": 5000,
              "prod": 0, "prodfull": 0, "cons": 1200},
         ]}
    txt = "\n".join(subordinate.station_production(x))
    assert "缺原料停工 1 个" in txt
    assert "工人 100/最佳 300" in txt and "人手严重不足" in txt
    assert "能量电池（产品） 库存 980/目标 1,000（98％）" in txt
    assert "每小时产 3,000、耗 500，净 +2,500" in txt and "模块全开能产 6,000" in txt
    assert "快堆满了" in txt
    assert "矿石（原料）" in txt and "净 -1,200" in txt and "不到两小时就会用光" in txt and "严重缺货" in txt


def test_station_production_old_data_is_silent():
    # 旧版游戏端没有这些字段：不多说一个字
    assert subordinate.station_production({"id": "A", "name": "站"}) == []


def test_describe_assets_includes_station_wares():
    req = {"world": {"own": {"stations": [{"id": "ABC-123", "name": "电池厂", "rates": True,
            "wares": [{"id": "ore", "name": "矿石", "kind": "resource", "stock": 10, "target": 100,
                       "prod": 0, "cons": 50}]}]}}}
    txt = "\n".join(subordinate.describe_assets(req))
    assert "[ABC-123] 电池厂" in txt and "货物：矿石（原料）" in txt


def test_fleet_list_says_when_ships_are_left_out_and_counts_warships():
    """2026-11-11 用户：有 3 艘战舰，总督说只有 1 艘——船超过 80 艘时远处的战舰被清单截掉了。
    游戏端现在把战舰排在前面并报出没列出的数量；提示词里要说清单不全，并单独列出战舰。"""
    from ai_comms_core import subordinate as S
    fleet = [{"id": "AAA-111", "name": "Cerberus", "size": "M", "purpose": "fight", "sector": "X", "order": "Patrol", "orderid": "Patrol",
              "deploy": [{"id": "mine_01", "name": "Mine", "n": 13}] * 5},
             {"id": "BBB-222", "name": "Cerberus", "size": "M", "purpose": "fight", "sector": "Y", "order": "", "orderid": ""},
             {"id": "CCC-333", "name": "Drill", "size": "M", "purpose": "mine", "sector": "X", "order": "", "orderid": ""}]
    req = {"npc": {"role": "governor"}, "player": {"credits": 1000}, "world": {"own": {"fleet": fleet, "fleetmore": 23}}}
    text = "\n".join(S.describe_assets(req))
    assert "共 26 艘" in text and "另有 23 艘" in text
    assert "其中战舰 2 艘：[AAA-111]、[BBB-222]" in text
    assert text.count("Mine[mine_01]×13") == 1          # 重复的部署物只说一次
    req["world"]["own"].pop("fleetmore")
    assert "共 3 艘，" in "\n".join(S.describe_assets(req))


def test_order_without_actions_gets_one_fix(tmp_path):
    """2026-11-11 用户：以前用 JSON 模式是因为部下有时只说话、不给计划按钮。指挥官的话像命令、
    部下没给动作也没反问 → 补一次（用 JSON 模式），补出动作才采用。"""
    llm = MockLLM([
        {"reply": "长官，明白，这事交给我。", "actions": []},
        {"reply": "长官，计划已列在面板上，请确认。",
         "actions": [{"type": "buy", "yard": 1, "ship": "Mercury", "count": 4}]},
    ])
    eng = Engine(dict(DEFAULTS), llm, MemoryStore(tmp_path), log=lambda *_: None)
    r = call(eng, fleet_req() | {"text": "买4艘货船"})
    assert len(llm.calls) == 2 and llm.calls[1]["json_mode"] is True and llm.calls[1]["thinking"] is False
    assert r["actions"][0]["type"] == "plan"


def test_order_fix_keeps_original_when_no_actions_come_back(tmp_path):
    llm = MockLLM([{"reply": "长官，现在一艘闲着的战舰都没有。", "actions": []},
                   {"reply": "（重复）", "actions": []}])
    eng = Engine(dict(DEFAULTS), llm, MemoryStore(tmp_path), log=lambda *_: None)
    r = call(eng, fleet_req() | {"text": "派战舰去巡逻"})
    assert len(llm.calls) == 2 and "一艘闲着的战舰都没有" in r["reply"]


def test_order_detection_is_not_triggered_by_questions_or_chat(tmp_path):
    S = subordinate
    for t in ("买4艘货船", "把战舰调回来守总部", "派 3 艘货船去 Argon Prime 贸易", "执行", "send 3 freighters to Argon Prime",
              "Buy two miners", "attack that ship"):
        assert S.looks_like_order(t), t
    for t in ("我有几艘战舰", "最近怎么样", "买船要多少钱？", "你叫什么名字", "hello", "how many warships do I have",
              "what is your name", "要不要买船", "以后别再买矿船了", "don't send any ships there"):
        assert not S.looks_like_order(t), t
    # 部下反问（在问清楚）不算漏
    assert not S.needs_order_fix({"reply": "长官，派去哪个星区？", "actions": []}, "派战舰去巡逻")
    assert not S.needs_order_fix({"reply": "收到", "actions": [{"type": "order", "order": "hold"}]}, "原地待命")
    # 闲聊、提问：只请求一次
    llm = MockLLM([{"reply": "长官，三艘。", "actions": []}])
    eng = Engine(dict(DEFAULTS), llm, MemoryStore(tmp_path), log=lambda *_: None)
    call(eng, fleet_req() | {"text": "我有几艘战舰"})
    assert len(llm.calls) == 1
