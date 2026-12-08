"""M13 通讯面板改进：上次通话记录（Python）、输入焦点 / 面板状态（Lua）。"""
import json

import pytest
from lupa import luajit21 as lupa_mod

from conftest import LUA_FILE
from ai_comms_core.config import DEFAULTS
from ai_comms_core.engine import Engine, MAX_RESPONSE_BYTES
from ai_comms_core.llm import MockLLM
from ai_comms_core.memory import MemoryStore
from test_engine import make_req, call


def eng_with(tmp_path, responses):
    return Engine(dict(DEFAULTS), MockLLM(responses), MemoryStore(tmp_path), log=lambda *_: None)


def test_greet_carries_last_call_history(tmp_path):
    eng = eng_with(tmp_path, [{"reply": "你好。"}, {"reply": "好的，成交。"}, {"reply": "又是你啊。"}])
    first = call(eng, make_req(typ="greet", text=""))
    assert "history" not in first            # 第一次见面没有旧记录
    mid = call(eng, make_req("我要买能量电池"))
    assert "history" not in mid              # 通话中途的回复不带
    again = call(eng, make_req(typ="greet", text=""))
    assert again["history"] == [
        {"who": "npc", "text": "你好。"},
        {"who": "player", "text": "我要买能量电池"},
        {"who": "npc", "text": "好的，成交。"},
    ]
    assert again["reply"] == "又是你啊。"


def test_history_is_truncated_and_limited(tmp_path):
    eng = eng_with(tmp_path, [{"reply": "长" * 300}] * 6 + [{"reply": "嗯。"}])
    for i in range(6):
        call(eng, make_req(f"第{i}句"))
    r = call(eng, make_req(typ="greet", text=""))
    assert len(r["history"]) == 4
    assert all(len(h["text"]) <= 82 for h in r["history"])


def test_history_dropped_before_reply_when_too_big(tmp_path):
    eng = eng_with(tmp_path, [{"reply": "长" * 80}] * 4 + [{"reply": "长" * 400}])
    for i in range(4):
        call(eng, make_req("长" * 190))
    raw = eng.handle_raw(json.dumps(make_req(typ="greet", text=""), ensure_ascii=False))
    assert len(raw.encode("utf-8")) <= MAX_RESPONSE_BYTES
    r = json.loads(raw)
    assert r["type"] == "reply" and r["reply"].startswith("长" * 300)


STUBS = r"""
events = {}
function AddUITriggeredEvent(screen, control, value)
  table.insert(events, {screen = screen, control = control, value = value})
end
function DebugError(msg) last_error = msg end
activated = nil
function ActivateEditBox(id) activated = id end
fake_menu = { is_open = true, user_settings = { id = "ai_comms_panel_7" } }
fake_tables = { menu_data = { user_rows = {
  [1] = { [1] = { type = "text", id = 11 } },
  [5] = { [1] = { type = "editbox", id = 42 } },
} } }
require = function(name)
  if name == "extensions.sn_mod_support_apis.ui.simple_menu.Standalone_Menu" then return fake_menu end
  if name == "extensions.sn_mod_support_apis.ui.simple_menu.Tables" then return fake_tables end
  error("no module " .. name)
end
"""


@pytest.fixture
def lua():
    rt = lupa_mod.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(STUBS)
    mod = rt.execute(LUA_FILE.read_text(encoding="utf-8"))
    return rt, mod


def last_event(rt):
    ev = rt.eval("events[#events]")
    return ev.control, ev.value


def test_focus_input_activates_our_editbox(lua):
    rt, mod = lua
    mod.L.FocusInput()
    assert rt.eval("activated") == 42
    assert last_event(rt) == ("focus_result", 1)


def test_focus_input_not_our_menu_or_not_ready(lua):
    rt, mod = lua
    rt.execute('fake_menu.user_settings.id = "someone_else"')
    mod.L.FocusInput()
    assert rt.eval("activated") is None and last_event(rt) == ("focus_result", 0)
    rt.execute('fake_menu.user_settings.id = "ai_comms_panel_8"; fake_tables.menu_data.user_rows[5][1].id = nil')
    mod.L.FocusInput()
    assert rt.eval("activated") is None and last_event(rt) == ("focus_result", 0)


def test_panel_state(lua):
    rt, mod = lua
    mod.L.PanelState()
    assert last_event(rt) == ("panel_state", 1)
    rt.execute("fake_menu.is_open = false")
    mod.L.PanelState()
    assert last_event(rt) == ("panel_state", 0)


QUOTE_STUBS = r"""
events = {}
function AddUITriggeredEvent(screen, control, value) table.insert(events, {control = control, value = value}) end
function DebugError(msg) last_error = msg end
bb = {}
function GetNPCBlackboard(id, key) return bb[key] end
function SetNPCBlackboard(id, key, v) bb[key] = v end
function ConvertStringTo64Bit(s) return tonumber(s) end
prices = { ship_w = 100000, eng_w = 5000, gun_w = 3000, tur_w = 20000, missile_w = 100, thr_w = 1000 }
function GetMacroData(m, key) return (m:gsub("_macro$", "_w")) end
function GetWareData(w, key) return prices[w] end   -- 均价 = 站价，ratio = 1
fake_ffi = {
  cdef = function() end,
  string = function(x) return x end,
  C = {
    GetBuildWarePrice = function(container, w) return prices[w] or 0 end,
    GenerateShipLoadout2 = "gen", GenerateShipLoadoutCounts2 = "counts",
  },
}
require = function(name)
  if name == "ffi" then return fake_ffi end
  error("no module " .. name)
end
Helper = {
  upgradetypes = {
    { supertype = "macro", type = "engine", category = "engines" },
    { supertype = "group", type = "enginegroup", category = "engines", pseudogroup = true },
    { supertype = "virtualmacro", type = "thruster", category = "thrusters" },
    { supertype = "macro", type = "weapon", category = "weapons" },
    { supertype = "group", type = "turretgroup", category = "turretgroups", pseudogroup = false },
    { supertype = "ammo", type = "missile" },
    { supertype = "ammo", type = "deployable" },
    { supertype = "ammo", type = "drone" },
  },
  getLoadoutHelper2 = function(gen, counts, typ, container, shipid, macro, level)
    -- 用 0 开始的数组模拟 FFI 结构
    local function arr(t) local a = {} for i, v in ipairs(t) do a[i - 1] = v end return a end
    return {
      numengines = 2, engines = arr({ { macro = "eng_macro" }, { macro = "eng_macro" } }),
      numweapons = 2, weapons = arr({ { macro = "gun_macro" }, { macro = "gun_macro" } }),
      numturretgroups = 1, turretgroups = arr({ { macro = "tur_macro", count = 3 } }),
      numammo = 1, ammo = arr({ { macro = "missile_macro", amount = 10 } }),
      numunits = 0, units = arr({}),
      thruster = { macro = "thr_macro" },
    }
  end,
}
"""


def test_quote_matches_ui_algorithm():
    rt = lupa_mod.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(QUOTE_STUBS)
    mod = rt.execute(LUA_FILE.read_text(encoding="utf-8"))
    total, hull, items, ratio = mod.L.quote_one(7, 0, "ship_macro", 0.5)
    # 船体 100000 + 引擎 2×5000 + 武器 2×3000 + 炮塔组 3×20000 + 导弹 10×100（只算一次）+ 推进器 1000
    assert hull == 100000 and total == 100000 + 10000 + 6000 + 60000 + 1000 + 1000
    assert items == 7 and ratio == 1
    # 改装：不算船体
    total2, hull2, _, _ = mod.L.quote_one(7, 42, "ship_macro", 1.0)
    assert hull2 == 0 and total2 == total - 100000
    # 通过黑板走一遍完整流程
    rt.execute('bb["$ai_comms_quote"] = { { ["$idx"] = 2, ["$container"] = "7", ["$macro"] = "ship_macro", ["$level"] = 0.1 },'
               ' { ["$idx"] = 3, ["$container"] = "7", ["$macro"] = "ship_macro" } }')
    rt.execute("Helper.getLoadoutHelper2_ok = Helper.getLoadoutHelper2")
    mod.L.Quote()
    ev = rt.eval("events[#events]")
    assert ev.control == "quote"
    assert ev.value[1].idx == 2 and ev.value[1].ok == 1 and ev.value[1].total == total
    assert rt.eval('bb["$ai_comms_quote"]') is None


def test_quote_survives_errors():
    rt = lupa_mod.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(QUOTE_STUBS)
    rt.execute("Helper.getLoadoutHelper2 = function() error('menu not loaded') end")
    mod = rt.execute(LUA_FILE.read_text(encoding="utf-8"))
    rt.execute('bb["$ai_comms_quote"] = { { ["$idx"] = 1, ["$container"] = "7", ["$macro"] = "ship_macro" } }')
    mod.L.Quote()
    ev = rt.eval("events[#events]")
    assert ev.control == "quote" and ev.value[1].ok == 0 and "menu not loaded" in rt.eval("last_error")


def test_quote_bad_entry_reports_keys_and_zero_price_is_failure():
    rt = lupa_mod.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(QUOTE_STUBS)
    mod = rt.execute(LUA_FILE.read_text(encoding="utf-8"))
    rt.execute('bb["$ai_comms_quote"] = { { ["$idx"] = 1, ["$container"] = "7" } }')
    mod.L.Quote()
    assert rt.eval("events[#events]").value[1].ok == 0 and "keys:" in rt.eval("last_error")
    # 不带 $ 的键也认
    rt.execute('bb["$ai_comms_quote"] = { { idx = 4, container = "7", macro = "ship_macro" } }')
    mod.L.Quote()
    v = rt.eval("events[#events]").value[1]
    assert v.ok == 1 and v.idx == 4
    # 价格为 0（站不卖、宏不对）算失败
    rt.execute('bb["$ai_comms_quote"] = { { ["$idx"] = 1, ["$container"] = "7", ["$macro"] = "unknown_macro" } }')
    mod.L.Quote()
    assert rt.eval("events[#events]").value[1].ok == 0 and "zero price" in rt.eval("last_error")


def test_quote_single_ware():
    rt = lupa_mod.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(QUOTE_STUBS)
    rt.execute('prices.satellite_mk1 = 5000')
    mod = rt.execute(LUA_FILE.read_text(encoding="utf-8"))
    rt.execute('bb["$ai_comms_quote"] = { { ["$idx"] = 5, ["$container"] = "7", ["$ware"] = "satellite_mk1", ["$amount"] = 3 },'
               ' { ["$idx"] = 6, ["$container"] = "7", ["$ware"] = "nothing", ["$amount"] = 1 } }')
    mod.L.Quote()
    v = rt.eval("events[#events]").value
    assert v[1].idx == 5 and v[1].ok == 1 and v[1].total == 15000 and v[1].ratio == 1
    assert v[2].ok == 0


def test_quote_station_parts():
    rt = lupa_mod.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(QUOTE_STUBS)
    rt.execute("""
      fake_ffi.C.GetBuilderHiringFee = function() return 250000 end
      fake_ffi.C.GetBuildPlotPrice = function(sector, pos, x, y, z, fac)
        plot_args = { sector = sector, px = pos.x, x = x, fac = fac }
        return 1200000
      end
      fake_ffi.new = function(typ, init) return init end
    """)
    mod = rt.execute(LUA_FILE.read_text(encoding="utf-8"))
    rt.execute('bb["$ai_comms_quote"] = { { ["$idx"] = 1, ["$part"] = "plot", ["$sector"] = "99", ["$px"] = 1500, ["$size"] = 5000 },'
               ' { ["$idx"] = 1, ["$part"] = "hire" } }')
    mod.L.Quote()
    v = rt.eval("events[#events]").value
    assert v[1].part == "plot" and v[1].ok == 1 and v[1].total == 1200000
    assert rt.eval("plot_args.sector") == 99 and rt.eval("plot_args.px") == 1500 and rt.eval("plot_args.x") == 5000
    assert rt.eval("plot_args.fac") == "player"
    assert v[2].part == "hire" and v[2].total == 250000
