"""English localization for Python-generated notes/errors (online mode)."""
import json

from ai_comms_core import localize


def test_notes_are_english_and_specific():
    cases = [
        ("“energycells”不在可买清单里（只能买还没有的模块蓝图）", "purchasable list"),
        ("不能攻击自己人", "friendly"),
        ("找不到星区 Argon Prime", "Sector not found"),
        ("空间站不能执行 follow", "station"),
        ("好感调整已达本时段上限", "relation-change limit"),
        ("交易：关系被锁定", "Relations are locked"),
        ("X 的运营资金没有拨（还差约 1,000 Cr，账上没有可支配资金）", "not transferred"),
        ("一次巡视最多订 6 艘船", "At most 6 ships"),
        ("这份计划没有对应动作", "adjusted"),  # generic fallback
    ]
    for zh, needle in cases:
        out = localize.note_en(zh)
        assert not localize.has_cjk(out), (zh, out)
        assert needle.lower() in out.lower(), (zh, out)


def test_errors_are_english():
    cases = [
        ("AI 请求失败: timeout", "AI request failed"),
        ("对方没有回应（模型连续两次返回空内容），请再说一次。", "did not respond"),
        ("总督没有给出决定（模型返回空内容）", "did not reach a decision"),
        ("回复过长", "too long"),
        ("空消息", "Please enter a message"),
    ]
    for zh, needle in cases:
        out = localize.error_en(zh)
        assert not localize.has_cjk(out), (zh, out)
        assert needle.lower() in out.lower(), (zh, out)


def test_localize_response_maps_notes_message_and_speaker():
    resp = {
        "type": "reply", "speaker": "总督", "reply": "（巡视完毕）",
        "notes": ["不能攻击自己人", "未知动作 foo"],
        "message": "AI 请求失败: timeout",
    }
    out = localize.localize_response(resp)
    assert out["speaker"] == "Governor"
    assert out["reply"] == "Patrol complete."
    assert all(not localize.has_cjk(n) for n in out["notes"])
    assert "AI request failed" in out["message"]


def test_ascii_en_removes_typographic_glyphs():
    out = localize.ascii_en("I’m “here” — okay… • 100％")
    assert out == "I'm \"here\" - okay... - 100%"


def test_ascii_en_replaces_chinese_names_with_placeholder():
    out = localize.ascii_en("NXF-950 水星 先锋 on trade")
    assert "水" not in out and "星" not in out
    assert "[name]" in out


def test_clean_dsml_removes_malformed_tool_calls():
    raw = (
        "Viktor: Here's the whole roster, boss.\n"
        "<?DSML?> calls>\n"
        '<?DSML?> invoke name="buy" string="false">true</<?DSML?> parameter>\n'
        "</<?DSML?> invoke>\n"
        "</<?DSML?> calls>\n"
    )
    out = localize.clean_dsml(raw)
    assert "DSML" not in out and "invoke" not in out
    assert out == "Viktor: Here's the whole roster, boss."


def test_recover_does_not_return_raw_dsml():
    from ai_comms_core.engine import _recover

    raw = (
        "Viktor: Here's the whole roster, boss.\n"
        "<?DSML?> calls>\n"
        '<?DSML?> invoke name="buy" string="false">true</<?DSML?> parameter>\n'
        "</<?DSML?> invoke>\n"
        "</<?DSML?> calls>\n"
    )
    parsed = _recover(raw)
    assert parsed is not None
    assert "DSML" not in parsed["reply"]
    assert "Viktor: Here's the whole roster" in parsed["reply"]



def test_json_round_trip_is_ascii_safe():
    out = localize.localize_response({"type": "error", "message": "回复过长"})
    assert json.loads(json.dumps(out, ensure_ascii=False))["message"].startswith("The reply")


def test_engine_fit_localizes_english_response(tmp_path):
    from ai_comms_core.config import DEFAULTS
    from ai_comms_core.engine import Engine
    from ai_comms_core.llm import MockLLM
    from ai_comms_core.memory import MemoryStore

    eng = Engine(dict(DEFAULTS), MockLLM([]), MemoryStore(tmp_path), log=lambda *_: None)
    eng.lang = "en"
    out = json.loads(eng._fit({
        "type": "reply", "speaker": "总督", "reply": "（巡视完毕）",
        "notes": ["不能攻击自己人", "空间站不能执行 follow"],
    }))
    assert out["speaker"] == "Governor"
    assert out["reply"] == "Patrol complete."
    assert all(not localize.has_cjk(n) for n in out["notes"])


def test_governor_english_summary_and_corrections():
    from ai_comms_core import governor

    acts = [{"type": "plan", "items": [
        {"kind": "assign", "task": "trade", "ships": ["TRD-001"], "sector": "Argon Prime"},
    ]}]
    summary = governor.summarize_actions(acts, "en")
    assert "trade" in summary.lower() and not localize.has_cjk(summary)

    corr = governor.build_correction(
        [{"type": "build_station"}], [], ["这座站还在施工，先别扩建它"], "", "en")
    assert "Correction" in corr and not localize.has_cjk(corr)

    corr = governor.funding_correction(
        [{"type": "staff_station"}], [],
        ["X 的运营资金没有拨（还差约 1,000 Cr，账上没有可支配资金）"], "", "en")
    assert "Correction" in corr and not localize.has_cjk(corr)

