"""离线模式第三批：普通 NPC 的委托、外交出价、威胁/勒索（ui/ai_comms_offline.lua 的 npc_reply）。
规则要和在线版 actions.validate / diplomacy.validate_deal 一致：拿 Python 端的校验再跑一遍离线给出的动作。"""
import json

from lupa import luajit21 as lupa_mod

from conftest import LUA_FILE
from test_offline import OFFLINE_FILE, lua, npc_req  # noqa: F401  （lua 是 pytest fixture）
from ai_comms_core import actions as py_actions, config as py_config, relations


def st_req(text="", typ="chat", relation=0.002, needs=None, enemies=0, faction="teladi", t=1000, licences=None, event=None):
    r = npc_req(text, typ=typ, relation=relation, faction=faction, event=event,
                world={"needs": needs if needs is not None else [{"id": "energycells", "ware": "能量电池", "avg": 16}],
                       "enemies_nearby": enemies, "products": ["硅晶圆"]})
    r["npc"].update(role="station", id="teladi:STA-9", name="特拉迪贸易站")
    r["game_time"] = t
    r["world"]["diplo"] = {"licences": licences or [], "locked": False}
    return r


def ship_req(text="", size="M", purpose="fight", relation=0.0, faction="argon", t=1000, hostile=False, cargo=None,
             typ="chat", credits=1_000_000, event=None):
    r = npc_req(text, typ=typ, relation=relation, faction=faction, event=event,
                world={"size": size, "purpose": purpose, "hostile_to_player": hostile, "cargo": cargo or []})
    r["npc"].update(role="ship_captain", id=f"{faction}:SHP-1")
    r["game_time"] = t
    r["player"]["credits"] = credits
    r["world"]["player"] = {"in_ship": True}
    return r


def py_check(acts, req):
    """离线给的动作再过一遍 Python 校验：不应该被拦，数值不应该被改。"""
    limits = py_config.DEFAULTS["limits"]
    out, _, _, notes = py_actions.validate(acts, req, [], [], limits)
    return out, notes


def test_station_missions(lua):
    rt, _, h = lua
    st = rt.table()
    req = st_req("有什么活儿给我干吗")
    r = h(req, st)
    m = r["actions"][0]
    assert m["type"] == "offer_mission" and m["kind"] == "deliver" and m["ware"] == "energycells"
    assert m["reward"] >= m["amount"] * 16 * 0.2 and 10 <= m["minutes"] <= 120 and m["amount"] <= 5000
    out, notes = py_check(r["actions"], req)
    assert out and out[0]["reward"] == m["reward"] and not notes
    # 一小时只派一单
    r = h(st_req("还有任务吗", t=1500), st)
    assert r["actions"] == []
    # 不缺货、附近有敌人 → 清剿委托
    r = h(st_req("有活吗", needs=[], enemies=3), rt.table())
    assert r["actions"][0]["kind"] == "kill" and r["actions"][0]["reward"] > 0
    # 面板话题按钮
    assert "有什么活儿给我干吗" in r["suggest"]


def test_relation_offer_and_haggle(lua):
    rt, _, h = lua
    st = rt.table()
    req = st_req("想改善一下我们的关系")          # 界面约 +3
    r = h(req, st)
    d = r["actions"][0]
    assert d["type"] == "offer_deal" and d["deal"] == "relation" and d["delta_ui"] == 2
    floor = sum(100000 * 2 ** ((relations.ui_from_internal(0.002) + i) / 10.0) for i in range(2))
    assert floor <= d["price"] <= floor * 3
    assert abs(d["value"] - relations.internal_delta_for_ui_change(0.002, 2)) < 1e-9
    # 砍一次价：降到接近底价；再砍不降了
    r = h(st_req("太贵了，便宜点", t=1100), st)
    p2 = r["actions"][0]["price"]
    assert floor <= p2 < d["price"]
    r = h(st_req("再便宜点", t=1150), st)
    assert r["actions"] == []
    # 付钱后同一势力一小时内不再卖好感
    h(st_req(typ="event", event={"kind": "player_paid", "amount": p2}, t=1200), st)
    r = h(st_req("再改善下关系", t=1300), st)
    assert r["actions"] == [] and ("一小时" in r["reply"] or "刚谈过" in r["reply"])


def test_ceasefire_and_licence(lua):
    rt, _, h = lua
    # 敌对（界面 -15）：空间站开停火价
    r = h(st_req("我们谈谈停火吧", relation=-0.03), rt.table())
    d = r["actions"][0]
    assert d["deal"] == "ceasefire" and d["price"] >= 300000 + 50000 * 5 * 0.99
    # 许可证：列出 → 点名买（游戏标价，不讲价）
    lics = [{"type": "police", "name": "特拉迪警察许可证", "price": 120000, "has": False, "canhold": True},
            {"type": "tradesubscription", "name": "特拉迪贸易订阅", "price": 800000, "has": False, "canhold": False}]
    st = rt.table()
    r = h(st_req("你们有什么许可证", licences=lics), st)
    assert "警察许可证" in r["reply"] and "不够格" in r["reply"] and r["actions"] == []
    r = h(st_req("我要买警察许可证", licences=lics, t=1100), st)
    assert r["actions"][0] == {"type": "offer_deal", "deal": "license", "price": 120000, "license": "police",
                               "license_name": "特拉迪警察许可证", "title": "购买「特拉迪警察许可证」"}
    assert h(st_req("便宜点", licences=lics, t=1200), st)["actions"] == []
    # 普通小船没资格谈外交
    r = h(ship_req("想改善一下我们的关系", size="S"), rt.table())
    assert r["actions"] == [] and "空间站" in r["reply"]


def test_hire_and_threats(lua):
    rt, _, h = lua
    st = rt.table()
    r = h(ship_req("雇你护航半小时"), st)
    d = r["actions"][0]
    assert d["deal"] == "hire" and d["seconds"] == 1800 and d["price"] >= 4000 * 30
    # 威胁弱小货船：交出三成货，好感 -1
    req = ship_req("把货交出来，不然打爆你", purpose="trade", cargo=[{"id": "water", "ware": "水", "amount": 100}])
    r = h(req, rt.table())
    kinds = [a["type"] for a in r["actions"]]
    assert kinds == ["give_ware", "change_relation"] and r["actions"][0]["amount"] == 30
    out, notes = py_check(r["actions"][:1], req)
    assert out and out[0]["amount"] == 30
    # 威胁战舰两次 → 开火
    st2 = rt.table()
    assert h(ship_req("交出货物，不然开火了"), st2)["actions"] == []
    assert h(ship_req("交出来！", t=1050), st2)["actions"] == [{"type": "attack_player"}]


def test_pirate_toll_and_spare(lua):
    rt, _, h = lua
    st = rt.table()
    r = h(ship_req(typ="greet", faction="scaleplate", hostile=True, relation=-0.05, credits=2_000_000), st)
    assert r["actions"] == [{"type": "demand_payment", "amount": 40000, "reason": "过路费"}]
    # 付了过路费 → 停火放行
    r = h(ship_req(typ="event", faction="scaleplate", hostile=True, event={"kind": "player_paid", "amount": 40000}), st)
    assert r["actions"] == [{"type": "cease_fire"}]
    # 求饶：小战舰要买命钱
    r = h(ship_req("别打了，放我一马", faction="argon", hostile=True, relation=-0.05), rt.table())
    assert r["actions"][0]["type"] == "demand_payment"
    # Xenon 不谈
    assert h(ship_req("停火", faction="xenon"), rt.table())["actions"] == []


def test_relation_events_and_praise(lua):
    rt, _, h = lua
    st = rt.table()
    r = h(st_req(typ="event", event={"kind": "player_killed_enemy", "victim": "X"}), st)
    assert r["actions"][0]["type"] == "change_relation" and r["actions"][0]["delta_ui"] == 1
    r = h(st_req("谢谢你们，辛苦了", t=1100), st)
    assert r["actions"][0]["delta_ui"] == 0.5
    assert h(st_req("谢谢", t=1200), st)["actions"] == []        # 同一个 NPC 一小时夸一次就够了
    r = h(st_req("你们这群废物", t=1300), st)
    assert r["actions"][0]["delta_ui"] == -1


def test_npc_memory_survives_reload():
    """报价、限额存进存档（玩家黑板），重新加载 UI 后还在。"""
    from test_offline import STUBS
    rt = lupa_mod.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(STUBS)
    rt.execute(OFFLINE_FILE.read_text(encoding="utf-8"))
    mod = rt.execute(LUA_FILE.read_text(encoding="utf-8"))
    mod.L.player_id = 1
    g = rt.globals()

    def send(req):
        g.blackboard["$ai_comms_mode"] = "offline"
        g.blackboard["$ai_comms_request"] = mod.decode(json.dumps(req, ensure_ascii=False))
        rt.execute("""
          local function dollar(t)
            if type(t) ~= 'table' then return t end
            local o = {}
            for k, v in pairs(t) do if type(k) == 'string' then o['$' .. k] = dollar(v) else o[k] = dollar(v) end end
            return o
          end
          blackboard['$ai_comms_request'] = dollar(blackboard['$ai_comms_request'])
          events = {}
        """)
        mod.L.Encode()
        return json.loads(mod.encode(g.events[1].value))

    assert send(st_req("有活吗"))["actions"][0]["type"] == "offer_mission"
    mod.L.offline_state = rt.table()
    mod.L.offline_loaded = False
    assert send(st_req("还有活吗", t=1200))["actions"] in ([], {})


def test_station_missions_in_english(lua):
    rt, _, h = lua
    r = h(st_req("What jobs do you have?"), rt.table())
    assert r["actions"][0]["type"] == "offer_mission"
    assert r["reply"].startswith("Mission offer:")
    assert r["suggest"] == ["Any jobs for me?", "Any news?", "Improve relations", "What do you sell?"]

    licences = [{"type": "police", "name": "Teladi Police Licence", "price": 120000, "has": False, "canhold": True}]
    r = h(st_req("Can I buy a police license?", licences=licences), rt.table())
    assert r["actions"][0]["deal"] == "license"
    assert r["reply"].startswith("Offer: License: Teladi Police Licence")
