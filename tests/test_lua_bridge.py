"""在 LuaJIT（与 X4 相同的 Lua 实现）里运行真实的 ui/ai_comms.lua，
模拟游戏的 UI 函数，验证 MD 表 → JSON → Python → JSON → Lua 表 整条链路。"""
import json

import pytest
from lupa import luajit21 as lupa_mod

from conftest import LUA_FILE
from ai_comms_core.config import DEFAULTS
from ai_comms_core.engine import Engine
from ai_comms_core.llm import MockLLM
from ai_comms_core.memory import MemoryStore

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
def lua():
    rt = lupa_mod.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(STUBS)
    src = LUA_FILE.read_text(encoding="utf-8")
    mod = rt.execute(src)
    assert mod is not None, "ai_comms.lua 应该返回模块表"
    return rt, mod


def to_py(rt, v):
    """Lua 表转 Python（数组/对象）。"""
    if lupa_mod.lua_type(v) != "table":
        return v
    keys = list(v.keys())
    if keys and all(isinstance(k, int) for k in keys):
        return [to_py(rt, v[i]) for i in range(1, len(keys) + 1)]
    return {k: to_py(rt, v[k]) for k in keys}


def test_json_roundtrip_unicode_and_escapes(lua):
    rt, mod = lua
    s = '{"reply": "你好，\\"船长\\"\\n第二行 \\u00e9 \\ud83d\\ude80", "n": -1.5e2, "ok": true, "z": null, "a": [1, 2, {"b": []}]}'
    v = to_py(rt, mod.decode(s))
    assert v["reply"] == '你好，"船长"\n第二行 é 🚀'
    assert v["n"] == -150 and v["ok"] is True and "z" not in v
    assert v["a"][0] == 1 and v["a"][2]["b"] in ([], {})

    enc = mod.encode(mod.decode(s))
    back = json.loads(enc)
    assert back["reply"] == '你好，"船长"\n第二行 é 🚀'


def test_decode_errors(lua):
    rt, mod = lua
    for bad in ['{"a":', '{"a" 1}', '[1,2', '"abc', '{} x']:
        with pytest.raises(Exception):
            mod.decode(bad)


def make_md_request(rt, text):
    # 模拟 MD 写到黑板上的表：键带 $ 前缀
    rt.globals().req_text = text
    return rt.execute(r"""
      return {
        ["$type"] = "chat", ["$id"] = 5, ["$text"] = req_text,
        ["$save_id"] = "Alex", ["$game_time"] = 12345.5,
        ["$npc"] = { ["$id"] = "argon:XYZ-001", ["$name"] = "米勒船长", ["$role"] = "ship_captain",
                     ["$faction"] = "argon", ["$faction_name"] = "阿尔贡联邦",
                     ["$ship"] = "Nova \"Vanguard\"", ["$sector"] = "Argon Prime" },
        ["$player"] = { ["$name"] = "Alex", ["$relation"] = 0.0123, ["$credits"] = 250000 },
      }
    """)


def test_full_chain(lua, tmp_path):
    rt, mod = lua
    g = rt.globals()

    # 1. MD → 黑板 → Lua Encode
    g.blackboard["$ai_comms_request"] = make_md_request(rt, '你好，帮我个忙？\n"拜托"')
    mod.L.Encode()
    ev = g.events[1]
    assert ev.screen == "AI_Comms" and ev.control == "encoded"
    assert g.blackboard["$ai_comms_request"] is None  # 已清空
    req = json.loads(ev.value)
    assert req["text"] == '你好，帮我个忙？\n"拜托"'
    assert req["npc"]["ship"] == 'Nova "Vanguard"'
    assert req["player"]["credits"] == 250000 and req["game_time"] == 12345.5

    # 2. Python 引擎处理
    llm = MockLLM([{"reply": "行吧，给你点路费。", "actions": [
        {"type": "give_credits", "amount": 3000}, {"type": "change_relation", "delta": 0.5}]}])
    eng = Engine(dict(DEFAULTS), llm, MemoryStore(tmp_path), log=lambda *_: None)
    out = eng.handle_raw(ev.value)

    # 3. 管道回复 → Lua Decode → MD
    mod.L.Decode("AIComms.Decode", out)
    ev2 = g.events[2]
    assert ev2.control == "response"
    resp = to_py(rt, ev2.value)
    assert resp["type"] == "reply" and resp["speaker"] == "米勒船长"
    assert resp["reply"] == "行吧，给你点路费。"
    assert resp["actions"][0] == {"type": "give_credits", "amount": 3000}
    assert resp["actions"][1]["type"] == "change_relation"
    assert resp["actions"][1]["value"] > 0


def test_command_text_skipped(lua):
    rt, mod = lua
    g = rt.globals()
    g.blackboard["$ai_comms_request"] = make_md_request(rt, "/refreshmd")
    mod.L.Encode()
    assert g.events[1].control == "skipped"


def test_ping_request_encodes(lua):
    rt, mod = lua
    g = rt.globals()
    g.blackboard["$ai_comms_request"] = rt.execute('return {["$type"]="ping", ["$id"]=1}')
    mod.L.Encode()
    # 没有 ReadText（测试环境）时语言按中文算
    assert json.loads(g.events[1].value) == {"type": "ping", "id": 1, "lang": "zh"}


def test_request_carries_game_language(lua):
    """多语言：语言标记来自 t 文件的 1 号文字（英文文件写 en），随请求带给 Python / 离线大脑。"""
    rt, mod = lua
    g = rt.globals()
    rt.execute('ReadText = function(page, id) if page == 98201 and id == 1 then return "en" end return "ReadText" .. page .. "-" .. id end')
    try:
        g.blackboard["$ai_comms_request"] = rt.execute('return {["$type"]="ping", ["$id"]=2}')
        mod.L.Encode()
        assert json.loads(g.events[1].value)["lang"] == "en"
        # 读不到的编号退回中文原文，不把 ReadText98201-7 这种占位符显示给玩家
        assert mod.T(7, "没有合适的船员") == "没有合适的船员"
    finally:
        rt.execute("ReadText = nil")


def test_decode_garbage_gives_error_table(lua):
    rt, mod = lua
    g = rt.globals()
    mod.L.Decode("AIComms.Decode", "not json at all")
    resp = to_py(rt, g.events[1].value)
    assert resp["type"] == "error"


def test_world_table_encodes(lua):
    """战场信息：嵌套表、表的列表、布尔、空列表都能正确编码。"""
    rt, mod = lua
    g = rt.globals()
    req = make_md_request(rt, "你好")
    req["$world"] = rt.execute(r"""
      return {
        ["$npc"] = { ["$size"] = "M", ["$hull"] = 35.5, ["$hostile_to_player"] = false,
                     ["$cargo"] = { { ["$ware"] = "能量电池", ["$amount"] = 1200, ["$illegal"] = false } },
                     ["$products"] = {}, ["$faction_enemies"] = { "异种" } },
        ["$player"] = { ["$in_ship"] = true, ["$distance_m"] = 2300.25 },
      }
    """)
    g.blackboard["$ai_comms_request"] = req
    mod.L.Encode()
    out = json.loads(g.events[1].value)
    w = out["world"]
    assert w["npc"]["cargo"] == [{"ware": "能量电池", "amount": 1200, "illegal": False}]
    assert w["npc"]["faction_enemies"] == ["异种"]
    assert w["npc"]["hostile_to_player"] is False and w["player"]["in_ship"] is True
    assert w["npc"]["products"] in ([], {})


# ---------------------------------------------------------------- 2026-11-06 空间站生产明细
RATES_STUB = r"""
rates_calls = {}
fakeC = {
  GetContainerWareProduction = function(id, ware, ignorestate)
    table.insert(rates_calls, ware)
    if ware == "energycells" then return ignorestate and 6000.4 or 3000.2 end
    return 0
  end,
  GetContainerWareConsumption = function(id, ware, ignorestate)
    if ware == "energycells" then return 500 end
    if ware == "ore" then return 1200 end
    return 0
  end,
  GetWorkForceInfo = function(id, race) return { current = 120, optimal = 300, capacity = 250 } end,
}
"""


def _station_req(rt, with_obj=True):
    return rt.execute(r"""
      local st = {
        ["$id"] = "ABC-123", ["$name"] = "电池厂",
        ["$wares"] = {
          { ["$id"] = "energycells", ["$name"] = "能量电池", ["$kind"] = "product", ["$stock"] = 900, ["$target"] = 1000 },
          { ["$id"] = "ore", ["$name"] = "矿石", ["$kind"] = "resource", ["$stock"] = 100, ["$target"] = 5000 },
        },
      }
      if %s then st["$obj"] = 12345 end
      return { ["$type"] = "chat", ["$id"] = 7, ["$text"] = "站怎么样",
               ["$world"] = { ["$own"] = { ["$stations"] = { st } } } }
    """ % ("true" if with_obj else "false"))


def test_add_rates_fills_production_and_strips_object(lua):
    rt, mod = lua
    rt.execute(RATES_STUB)
    mod.L.rates_C = rt.eval("fakeC")
    req = _station_req(rt)
    mod.L.AddRates(req)
    st = to_py(rt, req)["$world"]["$own"]["$stations"][0]
    assert "$obj" not in st, "游戏对象必须在编码前删掉"
    assert st["$rates"] is True
    assert st["$wf"] == 120 and st["$wfopt"] == 300 and st["$wfcap"] == 250
    ec, ore = st["$wares"]
    assert ec["$prod"] == 3000 and ec["$prodfull"] == 6000 and ec["$cons"] == 500
    assert ore["$prod"] == 0 and ore["$cons"] == 1200


def test_add_rates_without_object_or_with_broken_C(lua):
    rt, mod = lua
    # 旧版 MD 没有 $obj：什么都不补，也不出错
    req = _station_req(rt, with_obj=False)
    mod.L.AddRates(req)
    st = to_py(rt, req)["$world"]["$own"]["$stations"][0]
    assert "$rates" not in st and "$prod" not in st["$wares"][0]
    # C 接口全部报错：照样删掉 $obj，请求还能发
    mod.L.rates_C = rt.execute("return setmetatable({}, {__index = function() error('no symbol') end})")
    req = _station_req(rt)
    mod.L.AddRates(req)
    st = to_py(rt, req)["$world"]["$own"]["$stations"][0]
    assert "$obj" not in st and "$rates" not in st


def test_encode_runs_add_rates_before_json(lua):
    rt, mod = lua
    rt.execute(RATES_STUB)
    mod.L.rates_C = rt.eval("fakeC")
    mod.L.player_id = 1
    rt.globals().blackboard["$ai_comms_request"] = _station_req(rt)
    mod.L.Encode()
    ev = [e for e in to_py(rt, rt.globals().events) if e["control"] == "encoded"]
    assert ev, "应该编码成功"
    data = json.loads(ev[-1]["value"])
    st = data["world"]["own"]["stations"][0]
    assert "obj" not in st
    assert st["wares"][0]["prod"] == 3000
