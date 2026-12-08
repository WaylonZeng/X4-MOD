import json

from ai_comms_core import actions
from ai_comms_core.config import DEFAULTS
from ai_comms_core.engine import Engine
from ai_comms_core.llm import MockLLM
from ai_comms_core.memory import MemoryStore

LIM = DEFAULTS["limits"]


def req(role="ship_captain", cargo=None, t=1000.0):
    return {"type": "chat", "id": 1, "text": "hi", "save_id": "A", "game_time": t,
            "npc": {"id": "x:1", "name": "N", "role": role, "faction": "scaleplate", "faction_name": "鳞甲"},
            "player": {"name": "A", "relation": 0.0, "credits": 1},
            "world": {"npc": {"cargo": cargo if cargo is not None else
                              [{"ware": "太空燃料", "id": "spacefuel", "amount": 300}]}}}


def v(acts, r=None, ledger=None):
    out, nl, fl, notes = actions.validate(acts, r or req(), ledger or [], [], LIM)
    return out, nl, notes


def test_demand_payment_clamped_and_reason():
    out, _, _ = v([{"type": "demand_payment", "amount": 99999999, "reason": "过路费" * 20}])
    assert out[0]["amount"] == LIM["demand_max"] and len(out[0]["reason"]) <= 20
    assert v([{"type": "demand_payment", "amount": 5}])[0] == []


def test_ship_only_actions_rejected_for_station():
    out, _, notes = v([{"type": "attack_player"}, {"type": "follow_player"}], req(role="station"))
    assert out == [] and len(notes) == 2


def test_attack_and_cease_fire_together_ignored():
    out, _, _ = v([{"type": "attack_player"}, {"type": "cease_fire"}])
    assert out == []


def test_follow_minutes_clamped():
    assert v([{"type": "follow_player", "minutes": 999}])[0][0]["seconds"] == 30 * 60
    assert v([{"type": "follow_player", "minutes": 0}])[0][0]["seconds"] == 60
    assert v([{"type": "follow_player"}])[0][0]["seconds"] == 600


def test_give_ware_only_real_cargo_and_amount_clamped():
    out, nl, _ = v([{"type": "give_ware", "ware": "spacefuel", "amount": 9999}])
    assert out == [{"type": "give_ware", "ware": "spacefuel", "ware_name": "太空燃料", "amount": 300}]
    # 用中文名也行
    assert v([{"type": "give_ware", "ware": "太空燃料", "amount": 10}])[0][0]["ware"] == "spacefuel"
    # 货舱里没有的不行
    assert v([{"type": "give_ware", "ware": "energycells", "amount": 10}])[0] == []
    # 时间窗口内同一 NPC 只给一次
    assert v([{"type": "give_ware", "ware": "spacefuel", "amount": 1}], ledger=nl)[0] == []


def test_state_tracked_in_memory_and_prompt(tmp_path):
    llm = MockLLM([
        {"reply": "交五万过路费，不然开火。", "actions": [{"type": "demand_payment", "amount": 50000, "reason": "过路费"}]},
        {"reply": "不给？那就去死吧！", "actions": [{"type": "attack_player"}]},
        {"reply": "算你识相。", "actions": [{"type": "cease_fire"}, {"type": "follow_player", "minutes": 5}]},
        {"reply": "走吧。", "actions": []},
    ])
    eng = Engine(dict(DEFAULTS), llm, MemoryStore(tmp_path), log=lambda *_: None)
    run = lambda r: json.loads(eng.handle_raw(json.dumps(r, ensure_ascii=False)))

    run(req())
    run(req())
    sp = llm.calls[1]["messages"][0]["content"]
    assert "索要了 50000 信用点（过路费），他还没有付" in sp

    paid = req(t=1100.0)
    paid.update({"type": "event", "event": {"kind": "player_paid", "amount": 50000, "reason": "过路费"}})
    run(paid)
    sp = llm.calls[2]["messages"][0]["content"]
    assert "正在攻击玩家" in sp
    assert "刚刚按你的要求支付了 50000 信用点（过路费）" in llm.calls[2]["messages"][-1]["content"]

    run(req(t=1200.0))
    sp = llm.calls[3]["messages"][0]["content"]
    assert "还没有付" not in sp and "正在攻击玩家" not in sp
    assert "正在跟随护送玩家" in sp


def station_req():
    r = req(role="station")
    r["world"]["npc"]["needs"] = [{"ware": "能量电池", "id": "energycells"}, {"ware": "小麦", "id": "wheat"}]
    return r


def test_offer_mission_deliver_validated():
    out = v([{"type": "offer_mission", "kind": "deliver", "ware": "能量电池", "amount": 99999,
              "reward": 9999999, "minutes": 1, "title": "急需能量电池"}], station_req())[0]
    m = out[0]
    assert m["kind"] == "deliver" and m["ware"] == "energycells" and m["ware_name"] == "能量电池"
    assert m["amount"] == LIM["mission_amount_max"] and m["reward"] == LIM["mission_reward_max"]
    assert m["minutes"] == LIM["mission_minutes_min"] and m["title"] == "急需能量电池"
    # 不需要的货物、飞船委托送货都不行
    assert v([{"type": "offer_mission", "kind": "deliver", "ware": "spacefuel", "amount": 5}], station_req())[0] == []
    assert v([{"type": "offer_mission", "kind": "deliver", "ware": "energycells", "amount": 5}])[0] == []


def test_offer_mission_kill_and_unknown():
    m = v([{"type": "offer_mission", "kind": "kill", "reward": 50000, "minutes": 30}])[0][0]
    assert m == {"type": "offer_mission", "kind": "kill", "reward": 50000, "minutes": 30, "title": "清除威胁"}
    assert v([{"type": "offer_mission", "kind": "dance"}])[0] == []


def test_mission_events_described_and_recorded():
    from ai_comms_core import prompts, reputation
    ev = {"kind": "mission_completed", "title": "清除威胁", "reward": 50000}
    assert "清除威胁" in prompts.describe_event(ev) and "50000" in prompts.describe_event(ev)
    assert reputation.deed_from_event(ev, {"name": "甲"})[1] == 2
    assert reputation.deed_from_event({"kind": "mission_failed", "title": "x"}, {"name": "甲"})[1] == -1


def test_deliver_reward_floor_from_goods_value():
    r = station_req()
    r["world"]["npc"]["needs"] = [{"ware": "超流体冷却剂", "id": "superfluidcoolant", "avg": 150, "min": 90, "max": 211}]
    out, _, notes = v([{"type": "offer_mission", "kind": "deliver", "ware": "superfluidcoolant",
                        "amount": 300, "reward": 5000, "minutes": 60}], r)
    assert out[0]["reward"] == int(300 * 150 * 0.2)  # 9000
    assert any("下限" in n for n in notes)
    # 报价本来就够高则不动
    assert v([{"type": "offer_mission", "kind": "deliver", "ware": "superfluidcoolant",
               "amount": 300, "reward": 50000}], r)[0][0]["reward"] == 50000


def test_needs_prices_in_prompt():
    from ai_comms_core import prompts
    r = station_req()
    r["world"]["npc"]["size"] = "station"
    r["world"]["npc"]["needs"] = [{"ware": "超流体冷却剂", "id": "superfluidcoolant", "avg": 150, "min": 90, "max": 211}]
    sp = prompts.build_system_prompt(r, {"turns": []})
    assert "超流体冷却剂[superfluidcoolant]（均价 150 Cr，行情 90~211）" in sp
