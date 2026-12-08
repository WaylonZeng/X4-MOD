import json

import pytest

from ai_comms_core import relations
from ai_comms_core.config import DEFAULTS
from ai_comms_core.engine import Engine
from ai_comms_core.llm import LLMEmpty, LLMError, MockLLM
from ai_comms_core.memory import MemoryStore


def make_req(text="你好", typ="chat", relation=0.01, game_time=1000.0, faction="argon"):
    return {
        "type": typ, "id": 7, "text": text, "save_id": "Alex", "game_time": game_time,
        "npc": {"id": f"{faction}:ABC-123", "name": "米勒船长", "role": "ship_captain",
                "faction": faction, "faction_name": "阿尔贡联邦", "ship": "Argon Nova",
                "sector": "Argon Prime"},
        "player": {"name": "Alex", "relation": relation, "credits": 150000},
    }


@pytest.fixture
def engine_factory(tmp_path):
    def make(responses):
        llm = MockLLM(responses)
        eng = Engine(dict(DEFAULTS), llm, MemoryStore(tmp_path), log=lambda *_: None)
        return eng, llm
    return make


def call(eng, req, deferred=True):
    out = json.loads(eng.handle_raw(json.dumps(req, ensure_ascii=False)))
    if deferred:
        eng.run_deferred()
    return out


def test_ping(engine_factory):
    eng, llm = engine_factory([])
    r = call(eng, {"type": "ping", "id": 3})
    assert r["type"] == "pong" and r["id"] == 3
    assert llm.calls == []


def test_bad_json(engine_factory):
    eng, _ = engine_factory([])
    r = json.loads(eng.handle_raw("not json"))
    assert r["type"] == "error"


def test_chat_basic_and_memory(engine_factory):
    eng, llm = engine_factory([{"reply": "你好，船长。", "actions": []},
                               {"reply": "还记得你。", "actions": []}])
    r = call(eng, make_req("你好"))
    assert r == {"type": "reply", "speaker": "米勒船长", "reply": "你好，船长。", "actions": [], "id": 7}
    sys_prompt = llm.calls[0]["messages"][0]["content"]
    assert "米勒船长" in sys_prompt and "阿尔贡" in sys_prompt and "Argon Prime" in sys_prompt
    assert llm.calls[0]["json_mode"] is False      # 2026-11-11：对话第一次不用 JSON 模式（DeepSeek 常返回空内容）

    call(eng, make_req("还记得我吗"))
    msgs = llm.calls[1]["messages"]
    # system + 上一轮 user/assistant + 本轮 user
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "user"]
    assert msgs[2]["content"] == "你好，船长。"


def test_greet_not_stored_as_user(engine_factory, tmp_path):
    eng, llm = engine_factory([{"reply": "谁在呼叫？", "actions": []}])
    r = call(eng, make_req("", typ="greet"))
    assert r["reply"] == "谁在呼叫？"
    mem = MemoryStore(tmp_path).load("Alex", "argon:ABC-123")
    assert [t["role"] for t in mem["turns"]] == ["assistant"]


def test_help_answer_without_llm(engine_factory):
    """2026-11-08 P0-5：问“你能做什么/帮助”直接给能力清单，不调用大模型（省 token、在线离线一致）。"""
    eng, llm = engine_factory([])
    req = make_req("你能做什么")
    req["npc"]["role"] = "subordinate"
    out = call(eng, req)
    assert out["actions"] == []
    assert llm.calls == [], "帮助回答不应该调用大模型"
    for word in ("蓝图", "长期", "改名", "汇报情况", "帮助"):
        assert word in out["reply"]
    req2 = make_req("帮助")
    req2["npc"]["role"] = "subordinate"
    out = call(eng, req2)
    assert "蓝图" in out["reply"]


def test_silent_faction_no_llm(engine_factory):
    eng, llm = engine_factory([])
    r = call(eng, make_req("hello", faction="xenon"))
    assert r["type"] == "reply" and "噪音" in r["reply"] and llm.calls == []


def test_llm_error_returns_error(engine_factory):
    eng, _ = engine_factory([LLMError("HTTP 401")])
    r = call(eng, make_req())
    assert r["type"] == "error" and "401" in r["message"]


def test_non_json_output_becomes_reply_without_actions(engine_factory):
    eng, _ = engine_factory(["我才不跟你说 JSON。"])
    r = call(eng, make_req())
    assert r["reply"] == "我才不跟你说 JSON。" and r["actions"] == []


def test_codeblock_json_extracted(engine_factory):
    eng, _ = engine_factory(['```json\n{"reply": "好", "actions": [{"type": "end_conversation"}]}\n```'])
    r = call(eng, make_req())
    assert r["reply"] == "好" and r["actions"] == [{"type": "end_conversation"}]


def test_actions_whitelist_and_clamp(engine_factory):
    eng, _ = engine_factory([{"reply": "给你", "actions": [
        {"type": "end_conversation"},
        {"type": "self_destruct"},
        {"type": "give_credits", "amount": 999999},
        {"type": "change_relation", "delta": 5},
    ]}])
    r = call(eng, make_req())
    types = [a["type"] for a in r["actions"]]
    assert types == ["give_credits", "change_relation", "end_conversation"]  # 挂断最后
    gc = r["actions"][0]
    assert gc["amount"] == DEFAULTS["limits"]["credits_per_action"]
    cr = r["actions"][1]
    assert cr["delta_ui"] == 1.0
    assert cr["value"] == pytest.approx(relations.internal_delta_for_ui_change(0.01, 1.0))


def test_relation_window_cap(engine_factory):
    resp = {"reply": "谢谢", "actions": [{"type": "change_relation", "delta": 1}]}
    eng, _ = engine_factory([resp] * 5)
    got = [call(eng, make_req(game_time=1000 + i))["actions"] for i in range(5)]
    total = sum(a[0]["delta_ui"] for a in got if a)
    assert total == pytest.approx(DEFAULTS["limits"]["relation_ui_per_window"])
    # 时间窗口过了之后恢复
    eng.llm.responses = [resp]
    later = call(eng, make_req(game_time=1000 + 4000))
    assert later["actions"][0]["delta_ui"] == 1.0


def test_negative_relation_not_window_capped(engine_factory):
    resp = {"reply": "滚", "actions": [{"type": "change_relation", "delta": -1}]}
    eng, _ = engine_factory([resp] * 5)
    for i in range(5):
        r = call(eng, make_req(game_time=1000 + i))
        assert r["actions"][0]["delta_ui"] == -1.0


def test_memory_compression(engine_factory, tmp_path):
    n = DEFAULTS["memory_max_messages"]
    responses = []
    for i in range(n // 2 + 1):
        responses.append({"reply": f"回复{i}", "actions": []})
    # 第 n//2+1 轮后超过上限，触发一次摘要
    responses.append({"summary": "玩家多次友好问候。"})
    eng, llm = engine_factory(responses)
    for i in range(n // 2 + 1):
        call(eng, make_req(f"消息{i}"))
    mem = MemoryStore(tmp_path).load("Alex", "argon:ABC-123")
    assert mem["summary"] == "玩家多次友好问候。"
    assert len(mem["turns"]) == n // 2
    assert mem["turns"][-1]["content"] == f"回复{n // 2}"


def test_relation_math():
    assert relations.ui_from_internal(1.0) == pytest.approx(30)
    assert relations.ui_from_internal(0.01) == pytest.approx(10)
    assert relations.ui_from_internal(-0.1) == pytest.approx(-20)
    for u in (-25, -3, 0, 7, 29):
        assert relations.ui_from_internal(relations.internal_from_ui(u)) == pytest.approx(u)
    assert relations.internal_delta_for_ui_change(0.01, 1) > 0


def test_compression_happens_after_reply(engine_factory):
    """摘要不能挡在回复前面：回复时只调用一次模型，摘要在 run_deferred 里做。"""
    n = DEFAULTS["memory_max_messages"]
    eng, llm = engine_factory([{"reply": f"r{i}", "actions": []} for i in range(n // 2)])
    for i in range(n // 2):
        call(eng, make_req(f"m{i}"))
    llm.responses = [{"reply": "最后一句", "actions": []}, {"summary": "摘要"}]
    before = len(llm.calls)
    r = call(eng, make_req("触发"), deferred=False)
    assert r["reply"] == "最后一句"
    assert len(llm.calls) == before + 1          # 回复路径上只有一次模型调用
    eng.run_deferred()
    assert len(llm.calls) == before + 2          # 摘要在之后


def test_response_byte_cap(engine_factory):
    from ai_comms_core.engine import MAX_RESPONSE_BYTES
    eng, _ = engine_factory([{"reply": "长" * 5000, "actions": []}])
    raw = eng.handle_raw(json.dumps(make_req(), ensure_ascii=False))
    assert len(raw.encode("utf-8")) <= MAX_RESPONSE_BYTES
    assert json.loads(raw)["type"] == "reply"


def test_silent_by_faction_name_fallback(engine_factory):
    eng, llm = engine_factory([])
    req = make_req(faction="null")
    req["npc"]["faction_name"] = "Xenon"
    r = call(eng, req)
    assert "噪音" in r["reply"] and llm.calls == []


def test_timeout_clamped(tmp_path):
    from ai_comms_core.config import load_config
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"timeout": 120, "api_key": "k"}), encoding="utf-8")
    cfg = load_config(p)
    assert cfg["timeout"] == 60 and cfg["api_key"] == "k"
    assert cfg["limits"]["credits_per_action"] == DEFAULTS["limits"]["credits_per_action"]


def test_missing_fields_from_md_do_not_crash(engine_factory):
    """MD 里加了 @ 的属性取不到时会变成 'null' 字符串或缺失，引擎要能照常工作。"""
    eng, _ = engine_factory([{"reply": "嗯？", "actions": [{"type": "change_relation", "delta": 0.5}]}])
    req = make_req()
    req["npc"].update({"id": "null:null", "faction": "null", "faction_name": "null", "sector": "null"})
    req["player"].pop("relation")
    r = call(eng, req)
    assert r["type"] == "reply" and r["actions"][0]["type"] == "change_relation"


def test_prompt_hides_null_values():
    from ai_comms_core import prompts
    req = make_req()
    req["npc"].update({"sector": "null", "faction_name": "null", "ship": "null"})
    sp = prompts.build_system_prompt(req, {"summary": ""})
    assert "null" not in sp


def test_empty_reply_retried_with_json_mode(engine_factory, tmp_path):
    eng, llm = engine_factory([LLMEmpty("空"), {"reply": "第二次才说话", "actions": []}])
    r = call(eng, make_req())
    assert r["type"] == "reply" and r["reply"] == "第二次才说话"
    assert [c["json_mode"] for c in llm.calls] == [False, True]


def test_empty_reply_twice_is_error_and_not_stored(engine_factory):
    eng, llm = engine_factory([LLMEmpty("空"), "   "])
    r = call(eng, make_req())
    assert r["type"] == "error"
    mem = eng.memory.load("Alex", "argon:ABC-123")
    assert mem["turns"] == []


def test_json_with_empty_reply_counts_as_empty(engine_factory):
    eng, llm = engine_factory(['{"reply": "", "actions": []}', {"reply": "好吧", "actions": []}])
    r = call(eng, make_req())
    assert r["reply"] == "好吧"


def test_world_context_in_prompt():
    from ai_comms_core import prompts
    req = make_req()
    req["world"] = {
        "npc": {"type": "货船", "size": "M", "purpose": "trade", "hull": 35.0, "shield": 0.0,
                "order": "自动贸易", "cargo": [{"ware": "能量电池", "amount": 1200, "illegal": False}],
                "products": [], "station_kind": [], "faction_enemies": ["异种", "帕拉尼德神权帝国"],
                "hostile_to_player": False, "last_attacker_is_player": True,
                "enemies_nearby": 3, "player_ships_nearby": 1},
        "player": {"in_ship": True, "ship": "复仇者", "ship_type": "战斗机", "size": "S", "purpose": "fight",
                   "hull": 100.0, "shield": 80.0,
                   "cargo": [{"ware": "太空燃料", "amount": 20, "illegal": True}],
                   "location": "null", "sector": "阿尔贡首星", "distance_m": 2300.0},
        "sector": {"owner": "阿尔贡联邦", "police": "阿尔贡联邦"},
    }
    sp = prompts.build_system_prompt(req, {"turns": []})
    for frag in ["中型", "货运/贸易", "船体 35%", "受了重伤", "能量电池×1200", "3 艘敌方飞船",
                 "帕拉尼德神权帝国", "「复仇者」", "太空燃料×20（在你的势力属于违禁品）",
                 "2.3 公里", "曾经向你开火"]:
        assert frag in sp, frag
    assert "由 阿尔贡联邦 维持治安" not in sp  # 归属与治安相同时不重复


def test_world_context_missing_or_garbage_is_ignored():
    from ai_comms_core import prompts
    req = make_req()
    req["world"] = {"npc": {"hull": "null", "cargo": None, "size": None}, "player": "x"}
    sp = prompts.build_system_prompt(req, {"turns": []})
    assert "你的状况" not in sp and "关于玩家" not in sp
    req["world"] = None
    prompts.build_system_prompt(req, {"turns": []})


def test_event_call_and_memory(engine_factory):
    eng, llm = engine_factory([{"reply": "你疯了吗？！为什么向我开火？", "actions": [
        {"type": "change_relation", "delta": -0.5}]}, {"reply": "你还有脸跟我说话？", "actions": []}])
    req = make_req(typ="event")
    req["text"] = ""
    req["event"] = {"kind": "player_attacked_you"}
    r = call(eng, req)
    assert r["type"] == "reply" and "开火" in r["reply"]
    assert r["actions"][0]["type"] == "change_relation"
    # 事件提示发给了模型，但没有当成玩家的话存进记忆
    assert "向你开火" in llm.calls[0]["messages"][-1]["content"]
    mem = eng.memory.load("Alex", "argon:ABC-123")
    assert [t["role"] for t in mem["turns"]] == ["assistant"]
    assert mem["events"][0]["text"] == "玩家刚刚向你开火了！"
    # 之后的普通对话里，NPC 记得这件事
    call(eng, make_req("对不起，手滑了"))
    assert "向你开火" in llm.calls[1]["messages"][0]["content"]


def test_event_descriptions():
    from ai_comms_core import prompts
    assert "猎鹰" in prompts.describe_event({"kind": "player_killed_ally", "victim": "猎鹰"})
    assert "异种" in prompts.describe_event({"kind": "player_killed_enemy", "victim": "K", "victim_faction": "异种"})
    assert "黑洞" in prompts.describe_event({"kind": "player_entered_hostile_space", "sector": "黑洞"})
    assert prompts.describe_event({"kind": "???"}) == ""
    mem = {}
    for i in range(20):
        prompts.remember_event(mem, {"kind": "player_attacked_you"}, i)
    assert len(mem["events"]) == prompts.MAX_EVENTS_IN_MEMORY and mem["events"][-1]["t"] == 19


def test_english_game_adds_language_directive(tmp_path):
    """多语言（2026-11-11）：请求带 lang=en（英文版游戏）时系统提示词最后要求用英文回话；中文版不变。"""
    from ai_comms_core.config import DEFAULTS
    from ai_comms_core.engine import Engine, EN_DIRECTIVE
    from ai_comms_core.llm import MockLLM
    from ai_comms_core.memory import MemoryStore
    llm = MockLLM()
    eng = Engine(dict(DEFAULTS), llm, MemoryStore(tmp_path))
    req = {"type": "chat", "id": 1, "text": "hello",
           "npc": {"id": "ABC-123", "name": "Test", "role": "ship", "faction": "argon", "faction_name": "Argon"},
           "player": {"name": "P"}, "world": {}}
    eng.handle(dict(req, lang="en"))
    sys_en = [m for m in llm.calls[-1]["messages"] if m["role"] == "system"][0]["content"]
    assert sys_en.endswith(EN_DIRECTIVE) and "English" in sys_en
    eng.handle(dict(req, id=2))
    sys_zh = [m for m in llm.calls[-1]["messages"] if m["role"] == "system"][0]["content"]
    assert "LANGUAGE" not in sys_zh
