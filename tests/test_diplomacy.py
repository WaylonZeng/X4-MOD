"""M23 外交谈判：offer_deal 的校验、底价和付款后记账。"""
import json

from ai_comms_core import actions, diplomacy, prompts, relations
from ai_comms_core.config import DEFAULTS
from test_engine import make_req, call, engine_factory  # noqa: F401

LIM = DEFAULTS["limits"]


def dreq(role="station", relation=0.001, size="station", purpose=None, lics=None, locked=False, faction="argon"):
    r = make_req(relation=relation, faction=faction)
    r["npc"]["role"] = role
    r["world"] = {"npc": {"size": size, "purpose": purpose},
                  "diplo": {"locked": locked, "licences": lics if lics is not None else [
                      {"type": "police", "name": "警察许可证", "price": 150000, "minrel": 0.01, "canhold": True, "has": False},
                      {"type": "tradesubscription", "name": "贸易认购证", "price": 10000000, "minrel": 0.1, "canhold": False, "has": False},
                      {"type": "envoy_access", "name": "特使销售合同", "price": 1, "canhold": True, "has": False},
                      {"type": "militaryship", "name": "军用舰船许可证", "price": 2000000, "canhold": True, "has": False}]}}
    return r


def v(acts, req):
    out, _, _, notes = actions.validate(acts, req, [], [], LIM)
    return out, notes


def test_relation_deal_floor_and_cap():
    r = dreq(relation=0.001)   # 界面 0
    out, _ = v([{"type": "offer_deal", "deal": "relation", "points": 2, "price": 10}], r)
    d = out[0]
    assert d["deal"] == "relation" and d["delta_ui"] == 2 and d["price"] == diplomacy.relation_floor(0.0, 2)
    assert d["value"] > 0
    out, _ = v([{"type": "offer_deal", "deal": "relation", "price": 10 ** 9}], r)
    assert out[0]["price"] == diplomacy.relation_floor(0.0, 1) * 3
    # 关系已经 +9 以上：钱买不来
    out, notes = v([{"type": "offer_deal", "deal": "relation"}], dreq(relation=relations.internal_from_ui(9.5)))
    assert out == [] and notes
    # 敌对时只能停火
    out, notes = v([{"type": "offer_deal", "deal": "relation"}], dreq(relation=-0.05))
    assert out == [] and any("停火" in n for n in notes)


def test_ceasefire():
    out, _ = v([{"type": "offer_deal", "deal": "ceasefire", "price": 1}], dreq(relation=-0.05))
    assert out[0]["deal"] == "ceasefire" and out[0]["price"] >= 300000
    assert relations.ui_from_internal(out[0]["target"]) > -10
    assert v([{"type": "offer_deal", "deal": "ceasefire"}], dreq(relation=0.001))[0] == []
    assert v([{"type": "offer_deal", "deal": "ceasefire"}], dreq(relation=-0.05, locked=True))[0] == []


def test_license_rules():
    out, _ = v([{"type": "offer_deal", "deal": "license", "license": "警察许可证", "price": 1}], dreq())
    assert out[0]["license"] == "police" and out[0]["price"] == 150000    # 游戏标价，不能讲价
    assert v([{"type": "offer_deal", "deal": "license", "license": "tradesubscription"}], dreq())[0] == []  # 条件不够
    assert v([{"type": "offer_deal", "deal": "license", "license": "envoy_access"}], dreq())[0] == []       # 不是花钱买的
    assert v([{"type": "offer_deal", "deal": "license", "license": "militaryship"}], dreq())[0] == []       # 靠关系等级获得
    has = dreq(lics=[{"type": "police", "name": "警察许可证", "price": 150000, "canhold": True, "has": True}])
    assert v([{"type": "offer_deal", "deal": "license", "license": "police"}], has)[0] == []                # 已经有了


def test_authority_and_hire():
    cap = dreq(role="ship_captain", size="M", purpose="trade")
    assert v([{"type": "offer_deal", "deal": "license", "license": "police"}], cap)[0] == []
    assert v([{"type": "offer_deal", "deal": "hire"}], cap)[0] == []        # 货船不当保镖
    war = dreq(role="ship_captain", size="L", purpose="fight")
    assert v([{"type": "offer_deal", "deal": "license", "license": "police"}], war)[0]
    out, _ = v([{"type": "offer_deal", "deal": "hire", "minutes": 99, "price": 1}], dreq(role="ship_captain", size="M", purpose="fight"))
    assert out[0]["seconds"] == 30 * 60 and out[0]["price"] == 4000 * 30
    assert v([{"type": "offer_deal", "deal": "hire"}], dreq(role="ship_captain", size="M", purpose="fight", faction="xenon"))[0] == []


def test_deal_replaces_demand():
    out, _ = v([{"type": "demand_payment", "amount": 5000, "reason": "x"},
                {"type": "offer_deal", "deal": "license", "license": "police"}], dreq())
    assert [x["type"] for x in out] == ["offer_deal"]


def test_prompt_lists_deals():
    p = prompts.build_system_prompt(dreq(), {})
    assert "外交交易" in p and "警察许可证[police] 150,000 Cr" in p and "玩家条件不够" in p
    assert "特使销售合同" not in p and "军用舰船许可证" not in p
    p = prompts.build_system_prompt(dreq(relation=-0.05), {})
    assert "ceasefire" in p
    p = prompts.build_system_prompt(dreq(role="ship_captain", size="S", purpose="trade"), {})
    assert "普通船长" in p


def test_ledger_only_after_payment(engine_factory):
    offer = json.dumps({"reply": "一百二十万，关系加两点", "actions": [{"type": "offer_deal", "deal": "relation", "points": 1}]})
    ok = json.dumps({"reply": "成交", "actions": []})
    eng, _ = engine_factory([offer, offer, ok, offer])
    r = dreq()
    assert call(eng, r)["actions"][0]["type"] == "offer_deal"
    assert call(eng, r)["actions"][0]["type"] == "offer_deal"     # 没付钱：还能再报
    paid = dict(dreq(), type="event", event={"kind": "player_paid", "amount": 100000, "reason": "改善关系 +1"})
    call(eng, paid)
    out = call(eng, r)                                            # 付过了：本小时不再卖好感
    assert not any(a["type"] == "offer_deal" for a in out["actions"])


def test_deal_rejection_note_reaches_panel(engine_factory):
    bad = json.dumps({"reply": "一块钱卖你", "actions": [{"type": "offer_deal", "deal": "license", "license": "envoy_access"}]})
    eng, _ = engine_factory([bad])
    out = call(eng, dreq())
    assert out["actions"] == [] and any(n.startswith("交易：") for n in out.get("notes", []))
