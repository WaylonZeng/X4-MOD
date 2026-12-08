"""2026-11-03 省 token：按请求类型开关思考模式、用量记账、配置项。"""
import json

from ai_comms_core.config import DEFAULTS, load_config
from ai_comms_core.engine import Engine
from ai_comms_core.llm import DeepSeekClient, MockLLM, usage_numbers
from ai_comms_core.memory import MemoryStore
from test_engine import make_req
from test_subordinate import sub_req


def call(eng, req):
    return json.loads(eng.handle_raw(json.dumps(req, ensure_ascii=False)))


def make(tmp_path, cfg=None, **kw):
    llm = MockLLM([])
    return Engine(cfg or dict(DEFAULTS), llm, MemoryStore(tmp_path), log=lambda *_: None, **kw), llm


def test_npc_chat_and_events_no_thinking(tmp_path):
    eng, llm = make(tmp_path)
    call(eng, make_req("你好"))
    call(eng, make_req(typ="greet"))
    assert all(c.get("thinking") is False for c in llm.calls)
    assert all(c["max_tokens"] <= 8000 for c in llm.calls)


def test_subordinate_chat_keeps_thinking(tmp_path):
    eng, llm = make(tmp_path)
    call(eng, sub_req("派两艘货船去贸易"))
    assert "thinking" not in llm.calls[0]          # 玩家亲自下命令：照旧开思考


def test_thinking_switches_from_config(tmp_path):
    cfg = dict(DEFAULTS, thinking=dict(DEFAULTS["thinking"], chat_npc=True, chat_subordinate=False))
    eng, llm = make(tmp_path, cfg)
    call(eng, make_req("你好"))
    call(eng, sub_req("报告情况"))
    assert "thinking" not in llm.calls[0]
    assert llm.calls[1]["thinking"] is False


def test_config_thinking_merge(tmp_path):
    f = tmp_path / "config.json"
    f.write_text(json.dumps({"thinking": {"governor": True}, "governor_idle_every": 0}), encoding="utf-8")
    cfg = load_config(f)
    assert cfg["thinking"]["governor"] is True and cfg["thinking"]["chat_subordinate"] is True
    assert cfg["thinking"]["chat_npc"] is False
    assert cfg["governor_idle_every"] == 1
    f.write_text(json.dumps({"thinking": True}), encoding="utf-8")
    assert all(load_config(f)["thinking"].values())
    assert DEFAULTS["thinking"]["governor"] is False     # 合并时没有改坏默认值


def test_usage_numbers():
    u = {"prompt_tokens": 3000, "completion_tokens": 900, "prompt_cache_hit_tokens": 2048,
         "completion_tokens_details": {"reasoning_tokens": 700}}
    assert usage_numbers(u) == {"in": 3000, "hit": 2048, "out": 900, "think": 700}
    assert usage_numbers(None) == {}


class _UsageLLM(MockLLM):
    def chat(self, messages, json_mode=True, **kw):
        self.last_usage = {"prompt_tokens": 100, "completion_tokens": 20, "prompt_cache_hit_tokens": 64}
        return super().chat(messages, json_mode=json_mode, **kw)


def test_usage_logged_to_csv(tmp_path):
    logs = []
    path = tmp_path / "token_usage.csv"
    eng = Engine(dict(DEFAULTS), _UsageLLM([]), MemoryStore(tmp_path), log=logs.append, usage_path=path)
    call(eng, make_req("你好"))
    call(eng, make_req("再见"))
    lines = path.read_text(encoding="utf-8-sig").strip().splitlines()
    assert len(lines) == 3 and lines[1].split(",")[1:] == ["NPC对话", "关", "100", "64", "20", "0"]
    assert eng.usage_total == {"calls": 2, "in": 200, "hit": 128, "out": 40, "think": 0}
    assert any("[token]" in x for x in logs)


def test_client_reads_usage(monkeypatch):
    import io
    import urllib.request
    body = {"choices": [{"message": {"content": "{\"reply\": \"hi\"}"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5}}

    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=None: R(json.dumps(body).encode()))
    c = DeepSeekClient({"api_key": "k"})
    c.chat([{"role": "user", "content": "x"}])
    assert c.last_usage["prompt_tokens"] == 10


def _prefix_same(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def test_prompts_static_rules_first():
    """状况变了（钱、位置、船），提示词开头的人设+规则一字不差，才能命中 DeepSeek 的缓存。"""
    from ai_comms_core import governor, prompts, subordinate
    from test_governor import gov_req
    from test_subordinate import fleet_req

    a, b = fleet_req(), fleet_req()
    b["player"]["credits"] = 123
    b["world"]["npc"]["hull"] = 5
    pa, pb = subordinate.build_system_prompt(a, {}), subordinate.build_system_prompt(b, {})
    rules_end = pa.index("【当前情况】")
    assert _prefix_same(pa, pb) >= rules_end and rules_end > 3000
    assert pa.index("只输出") < pa.index("[AAA-001]")

    g1, g2 = gov_req(), gov_req()
    g2["player"]["credits"] = 1
    q1, q2 = governor.build_prompt(g1, {}), governor.build_prompt(g2, {})
    assert _prefix_same(q1, q2) >= q1.index("【当前情况】") > 2000

    n1, n2 = make_req(relation=0.01), make_req(relation=-0.5)
    r1, r2 = prompts.build_system_prompt(n1, {}), prompts.build_system_prompt(n2, {})
    assert _prefix_same(r1, r2) >= r1.index("【当前情况】") > 1000


def test_last_prompt_dump(tmp_path):
    eng = Engine(dict(DEFAULTS), _UsageLLM([]), MemoryStore(tmp_path), log=lambda *_: None,
                 usage_path=tmp_path / "token_usage.csv")
    call(eng, make_req("你好"))
    t = (tmp_path / "last_prompt.txt").read_text(encoding="utf-8")
    assert "NPC对话" in t and "----- system" in t and "你好" in t


def test_greet_and_events_skip_asset_list(tmp_path):
    """打招呼、遇袭来电不能下计划：不附船只清单（每次省 6~7 万 token）；玩家说话和行情结果照常附上。"""
    from test_subordinate import fleet_req
    eng, llm = make(tmp_path)
    g = fleet_req(); g["type"] = "greet"
    call(eng, g)
    e = fleet_req(); e["type"] = "event"; e["event"] = {"kind": "own_ship_attacked", "attacker": "海盗"}
    call(eng, e)
    call(eng, fleet_req())
    sys0, sys1, sys2 = (c["messages"][0]["content"] for c in llm.calls)
    assert "[AAA-001]" not in sys0 and "[AAA-001]" not in sys1 and "约 4 艘船" in sys0
    assert "[AAA-001]" in sys2 and "船坞 1" in sys2
