import json

from ai_comms_core import reputation
from ai_comms_core.config import DEFAULTS
from ai_comms_core.engine import Engine
from ai_comms_core.llm import MockLLM
from ai_comms_core.memory import MemoryStore


def req(npc_id, name, sector, t, text="你好", typ="chat", event=None):
    r = {"type": typ, "id": 1, "text": text, "save_id": "Alex", "game_time": t,
         "npc": {"id": npc_id, "name": name, "role": "ship_captain", "faction": "teladi",
                 "faction_name": "特拉迪公司", "ship": "Vulture", "sector": sector},
         "player": {"name": "Alex", "relation": 0.0, "credits": 1000}}
    if event is not None:
        r["event"] = event
    return r


def run(eng, r):
    out = json.loads(eng.handle_raw(json.dumps(r, ensure_ascii=False)))
    eng.run_deferred()
    return out


def system_prompt(llm, i=-1):
    return llm.calls[i]["messages"][0]["content"]


def test_rumor_spreads_same_sector_immediately_other_sector_later(tmp_path):
    llm = MockLLM([
        {"reply": "你竟敢侮辱我！", "actions": [], "rumor": {"text": "扬言要炸掉利润中心的船坞", "sentiment": -2}},
        {"reply": "哼。", "actions": []},
        {"reply": "嗯？", "actions": []},
        {"reply": "我听说过你。", "actions": []},
    ])
    eng = Engine(dict(DEFAULTS), llm, MemoryStore(tmp_path), log=lambda *_: None)

    out = run(eng, req("teladi:A", "甲船长", "利润中心", 100, "你们这群贪婪的蜥蜴"))
    assert out["fame"] == "无名之辈"

    # 同星区的乙立刻听说
    run(eng, req("teladi:B", "乙船长", "利润中心", 110))
    assert "据甲船长说" in system_prompt(llm) and "炸掉利润中心" in system_prompt(llm)

    # 别的星区的丙，消息还没传到
    run(eng, req("teladi:C", "丙船长", "远方星区", 120))
    assert "炸掉利润中心" not in system_prompt(llm)

    # 10 分钟后传到了
    run(eng, req("teladi:C", "丙船长", "远方星区", 100 + reputation.SPREAD_DELAY + 1))
    assert "炸掉利润中心" in system_prompt(llm)

    # 甲自己不会“听说”自己经历的事
    assert all(d["src_id"] == "teladi:A" for d in reputation.load(eng.memory, "Alex", "teladi"))


def test_event_creates_deed_and_fame(tmp_path):
    llm = MockLLM([{"reply": "谢谢你！", "actions": []}] * 6)
    eng = Engine(dict(DEFAULTS), llm, MemoryStore(tmp_path), log=lambda *_: None)
    for i in range(5):
        run(eng, req(f"teladi:{i}", f"船长{i}", "利润中心", 1000 + i, typ="event",
                     event={"kind": "player_killed_enemy", "victim": f"海盗{i}", "victim_faction": "鳞甲协定"}))
    deeds = reputation.load(eng.memory, "Alex", "teladi")
    assert len(deeds) == 5 and deeds[0]["s"] == 2 and "海盗0" in deeds[0]["text"]
    assert reputation.fame_label(deeds) == "英雄"
    out = run(eng, req("teladi:X", "新船长", "利润中心", 2000))
    assert out["fame"] == "英雄"
    assert "名声是：英雄" in system_prompt(llm)


def test_bad_rumor_values_are_clamped_or_ignored(tmp_path):
    llm = MockLLM([
        {"reply": "a", "actions": [], "rumor": {"text": "x" * 500, "sentiment": 99}},
        {"reply": "b", "actions": [], "rumor": "not a dict"},
        {"reply": "c", "actions": [], "rumor": {"text": "", "sentiment": 1}},
    ])
    eng = Engine(dict(DEFAULTS), llm, MemoryStore(tmp_path), log=lambda *_: None)
    for i in range(3):
        run(eng, req("teladi:A", "甲", "S", i))
    deeds = reputation.load(eng.memory, "Alex", "teladi")
    assert len(deeds) == 1 and deeds[0]["s"] == 3 and len(deeds[0]["text"]) == reputation.MAX_TEXT


def test_repeated_same_deed_from_same_source_recorded_once(tmp_path):
    store = MemoryStore(tmp_path)
    for t in range(3):
        reputation.add_deed(store, "Alex", "teladi", "无故向甲开火", -2, "甲", "teladi:A", "S", t)
    assert len(reputation.load(store, "Alex", "teladi")) == 1


def test_fame_levels():
    mk = lambda s: [{"s": s}]
    assert reputation.fame_label([]) == ""
    assert reputation.fame_label(mk(3) * 4) == "英雄"
    assert reputation.fame_label(mk(-3) * 4) == "头号公敌"
    assert reputation.fame_label(mk(-1) * 5) == "声名狼藉"
