"""开发测试通道：Python 那一半（读命令文件 → 推进步骤 → 写结果）和 Lua 那一半（ai_comms.lua 的 Dev 段）。"""
import json

import pytest
from lupa import luajit21 as lupa_mod

from conftest import LUA_FILE
from ai_comms_core import devchan


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0
    def __call__(self):
        return self.t


@pytest.fixture
def chan(tmp_path):
    clock = Clock()
    log = tmp_path / "debuglog.txt"
    log.write_text("old line\n", encoding="utf-8")
    c = devchan.DevChannel(tmp_path, clock=clock, debuglog=lambda: log)
    sent = []
    c.on_connect(sent.append)
    return c, clock, sent, tmp_path, log


def put(folder, **cmd):
    (folder / "cmd.json").write_text(json.dumps(cmd, ensure_ascii=False), encoding="utf-8")


def result(folder):
    return json.loads((folder / "result.json").read_text(encoding="utf-8"))


def run(c, clock, seconds, step=0.25):
    for _ in range(int(seconds / step)):
        clock.t += step
        assert c.tick() is None


def test_connect_pings_and_writes_status(chan):
    c, clock, sent, d, _ = chan
    assert sent == ["0|ping|"]
    st = json.loads((d / "status.json").read_text(encoding="utf-8"))
    assert st["game"] == "connected" and st["lua_alive"] is False and st["running"] is None
    clock.t += 1
    c.on_message("hello|zh")
    c.tick()
    st = json.loads((d / "status.json").read_text(encoding="utf-8"))
    assert st["lua_alive"] is True and st["hello"]["lang"] == "zh"


def test_selftest_preset_end_to_end(chan):
    c, clock, sent, d, log = chan
    put(d, id="t1", cmd="aitest")
    clock.t += 1
    c.tick()
    assert sent[-1].endswith("|chat|/bye")
    tag = sent[-1].split("|")[0]
    assert result(d)["state"] == "running"
    c.on_message("ack|" + tag)
    run(c, clock, 3)
    assert sent[-1].endswith("|chat|/aitest")
    c.on_message("ack|" + sent[-1].split("|")[0])
    c.on_message("chat|[自检] 开始，共 3 项")
    c.on_message("chat|[自检] PASS env：管道正常")
    c.on_message("chat|[自检] FAIL chat「汇报情况」：没有回复")
    c.on_message("chat|[自检] SKIP cargo：没有两艘停在一起的船")
    with open(log, "a", encoding="utf-8") as f:
        f.write("[General] 1.0 AI_Comms TEST PASS env: ok\n"
                "[=ERROR=] 2.0 Error in MD cue md.AI_Comms_Fleet.X: Property lookup failed: $y\n"
                "* Expression: $x.$y\n"
                "[General] 3.0 something unrelated\n"
                "[=ERROR=] 4.0 vanilla problem\n")
    run(c, clock, 2)
    assert result(d)["state"] == "running"
    c.on_message("chat|[自检] 完成：通过 1，失败 1，跳过 1，信息 0。失败的：chat「汇报情况」")
    run(c, clock, 1)
    r = result(d)
    assert r["state"] == "done" and r["id"] == "t1"
    assert r["selftest"]["pass"] == 1 and r["selftest"]["fail"] == 1 and r["selftest"]["skip"] == 1
    assert r["selftest"]["failed"] == [{"name": "chat「汇报情况」", "msg": "没有回复"}]
    assert r["selftest"]["summary"].startswith("[自检] 完成")
    assert [s["state"] for s in r["steps"]] == ["done"] * 4
    assert r["debuglog"]["lines"] == 4 and r["debuglog"]["error_lines"] == 2
    ex = (d / "log_excerpt.txt").read_text(encoding="utf-8")
    assert "* Expression: $x.$y" in ex and "unrelated" not in ex and "old line" not in ex
    assert "[自检] PASS env" in (d / "chat.log").read_text(encoding="utf-8")
    # 同一个编号不会再跑；管道服务重启后也不会
    n = len(sent)
    put(d, id="t1", cmd="aitest", again=1)
    run(c, clock, 2)
    assert len(sent) == n
    c2 = devchan.DevChannel(d, clock=clock, debuglog=lambda: log)
    c2.on_connect(sent.append)
    clock.t += 1
    c2.tick()
    assert [m for m in sent[n:] if "|chat|" in m] == []


def test_selftest_refused_ends_early(chan):
    c, clock, sent, d, _ = chan
    put(d, id="t2", cmd="/aitest full")
    clock.t += 1
    c.tick()
    c.on_message("ack|" + sent[-1].split("|")[0])
    run(c, clock, 3)
    assert sent[-1].endswith("|chat|/aitest full")
    c.on_message("ack|" + sent[-1].split("|")[0])
    c.on_message("chat|[自检] 请先挂断当前通讯（/bye），再输入 /aitest")
    run(c, clock, 1)
    r = result(d)
    assert r["state"] == "done" and "selftest" not in r and "请先挂断" in r["steps"][-1]["matched"]


def test_no_ack_times_out_and_until_fail(chan):
    c, clock, sent, d, log = chan
    put(d, id="a", chat="/aigovnow")
    clock.t += 1
    c.tick()
    run(c, clock, devchan.ACK_TIMEOUT + 2)
    r = result(d)
    assert r["state"] == "timeout" and "没有回应" in r["error"]
    assert "没有新内容" in r["debuglog"]["note"]
    put(d, id="b", steps=[{"until": "好了", "fail": ["出错"], "timeout": 50}])
    run(c, clock, 1)
    c.on_message("chat|别的话")
    run(c, clock, 1)
    c.on_message("chat|这里出错了")
    run(c, clock, 1)
    r = result(d)
    assert r["id"] == "b" and r["state"] == "failed" and "出错" in r["error"] and len(r["chat"]) == 2


def test_bad_command_abort_and_queue(chan):
    c, clock, sent, d, _ = chan
    put(d, id="x", cmd="formatdisk")
    run(c, clock, 1)
    assert result(d)["state"] == "failed" and "不认识" in result(d)["error"]
    put(d, id="long", steps=[{"wait": 1000}])
    run(c, clock, 2)
    assert result(d)["state"] == "running"
    put(d, id="next", steps=[{"wait": 1}])          # 正忙：等当前的结束
    run(c, clock, 2)
    assert result(d)["id"] == "long"
    put(d, id="stop", cmd="abort")
    run(c, clock, 1)
    assert result(d)["state"] == "aborted"
    put(d, id="next", steps=[{"wait": 1}])
    run(c, clock, 3)
    assert result(d)["id"] == "next" and result(d)["state"] == "done"


def test_interrupted_run_is_not_repeated(tmp_path):
    clock = Clock()
    (tmp_path / "result.json").write_text(json.dumps({"id": "full1", "state": "running"}), encoding="utf-8")
    put(tmp_path, id="full1", cmd="aitest full")
    c = devchan.DevChannel(tmp_path, clock=clock, debuglog=lambda: None)
    sent = []
    c.on_connect(sent.append)
    clock.t += 1
    c.tick()
    assert sent == ["0|ping|"] and result(tmp_path)["state"] == "interrupted"


def test_keepalive_and_reloadui(chan):
    c, clock, sent, d, _ = chan
    c.on_message("pong|0")
    for _ in range(4 * 40):                      # 40 秒：有 ping，游戏有回应就不重建
        clock.t += 0.25
        assert c.tick() is None
        if sent[-1] == "0|ping|" and c.last_msg < c.last_ping:
            c.on_message("pong|0")
    assert sent.count("0|ping|") >= 3
    clock.t += devchan.PONG_TIMEOUT + 1          # 游戏那头没动静了 → 要求重建管道
    assert c.tick() == "reset"
    c.on_disconnect()
    c.on_connect(sent.append)
    c.on_message("pong|0")
    # /reloadui：发命令 → 等 → 主动重建管道 → 等游戏重新连上
    put(d, id="r", cmd="reloadui")
    clock.t += 1
    c.tick()
    c.on_message("ack|" + sent[-1].split("|")[0])
    acts = []
    for _ in range(20):
        clock.t += 0.25
        acts.append(c.tick())
    assert acts.count("reset") == 1
    c.on_disconnect()
    assert json.loads((d / "status.json").read_text(encoding="utf-8"))["game"] == "waiting"
    c.on_connect(sent.append)
    run(c, clock, 2)
    assert result(d)["state"] == "running"       # 还没收到新 Lua 的任何消息
    c.on_message("hello|zh")
    run(c, clock, 10)
    assert result(d)["state"] == "done"


def test_serve_loop_with_fake_pipe(tmp_path):
    put(tmp_path, id="p", cmd="ping")
    events = []

    class FakePipe:
        def __init__(self):
            self.inbox = [["hello|zh"], [], ["pong|x"], ["garbage_collected"]]
        def connect(self):
            events.append("connect")
        def read_available(self):
            return self.inbox.pop(0) if self.inbox else []
        def write(self, msg):
            events.append(msg)
        def close(self):
            events.append("close")

    t = [1_800_000_000.0]
    real = devchan.time.time
    devchan.time.time = lambda: t[0]
    try:
        devchan.serve(tmp_path, log=lambda m: None, pipe_factory=FakePipe,
                      sleep=lambda s: t.__setitem__(0, t[0] + 1), rounds=1)
    finally:
        devchan.time.time = real
    assert events[0] == "connect" and events[-1] == "close"
    assert any(e.endswith("|ping|") and not e.startswith("0|") for e in events)
    assert result(tmp_path)["state"] == "done"


def test_find_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("X4_AI_COMMS_DEV_DIR", str(tmp_path / "nope"))
    assert devchan.find_dir() is None and devchan.start() is None
    monkeypatch.delenv("X4_AI_COMMS_DEV_DIR")
    assert devchan.find_dir() is None            # 没装管道服务包（普通环境）也不报错


# ---------------------------------------------------------------------------
# Lua 那一半
# ---------------------------------------------------------------------------
LUA_STUBS = r"""
events, writes, reads, registered, frame_cbs, debug_cmds = {}, {}, {}, {}, {}, {}
now = 100
function AddUITriggeredEvent(screen, control, value)
  table.insert(events, {screen = screen, control = control, value = value})
end
function GetNPCBlackboard(id, key) return nil end
function SetNPCBlackboard(id, key, v) end
function DebugError(msg) end
function GetCurRealTime() return now end
function RegisterEvent(name, fn) registered[name] = fn end
function ConvertStringTo64Bit(s) return 1 end
function ExecuteDebugCommand(name, param) table.insert(debug_cmds, name .. "|" .. param) end
local Pipes = { winpipe_loaded = true }
function Pipes.Schedule_Write(pipe, cb, msg) table.insert(writes, {pipe = pipe, cb = cb, msg = msg}) end
function Pipes.Schedule_Read(pipe, cb, cont) table.insert(reads, {pipe = pipe, cb = cb}) end
local Time = {}
function Time.Register_NewFrame_Callback(fn) table.insert(frame_cbs, fn) end
package.loaded["extensions.sn_mod_support_apis.ui.named_pipes.Pipes"] = Pipes
package.loaded["extensions.sn_mod_support_apis.ui.time.Interface"] = Time
"""


@pytest.fixture
def lua():
    rt = lupa_mod.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(LUA_STUBS)
    mod = rt.execute(LUA_FILE.read_text(encoding="utf-8"))
    mod.L.DevInit()
    return rt, mod


def test_lua_dev_connect_retry_and_commands(lua):
    rt, mod = lua
    g = rt.globals()
    frame = g.frame_cbs[1]
    assert frame is not None and len(g.writes) == 0
    frame()                                   # 加载后 3 秒才第一次试
    assert len(g.writes) == 0
    g.now = 104
    frame(); frame()
    assert len(g.writes) == 1 and g.writes[1].pipe == "x4_ai_comms_dev" and g.writes[1].msg == "hello|zh"
    g.writes[1].cb("ERROR")                   # 没人开这条管道（普通玩家）：安静地过一会儿再试
    frame()
    assert len(g.writes) == 1 and len(g.reads) == 0
    g.now = 110
    frame()
    assert len(g.writes) == 2
    g.writes[2].cb("SUCCESS")
    assert mod.Dev.up and len(g.reads) == 1 and g.registered["Chat_Window_API.Print"] is not None
    # Mod 打印到聊天窗口的字转给 Python
    g.registered["Chat_Window_API.Print"](None, "[自检] PASS env：好")
    assert g.writes[3].msg == "chat|[自检] PASS env：好"
    # ping
    g.reads[1].cb("0|ping|")
    assert len(g.reads) == 2 and g.writes[4].msg == "pong|0"
    # 聊天命令：先回执，0.3 秒后才执行
    g.reads[2].cb("c1.1|chat|/aitest full")
    g.reads[3].cb("c1.2|chat|汇报 情况")
    assert g.writes[5].msg == "ack|c1.1" and g.writes[6].msg == "ack|c1.2"
    frame()
    assert len(g.debug_cmds) == 0
    g.now = 111
    frame()
    assert list(g.debug_cmds.values()) == ["aitest|full"]
    ev = g.events[len(g.events)]
    assert ev.screen == "Chat_Window_API" and ev.control == "text_entered"
    assert ev.value.text == "汇报 情况" and list(ev.value.terms.values()) == ["汇报", "情况"]
    g.reads[4].cb("c2.1|chat|/refreshmd")
    g.now = 112
    frame()
    assert g.debug_cmds[2] == "refreshmd|"
    # 管道断了：读回调收到 ERROR → 不在回调里重排，等下一帧重连
    n = len(g.writes)
    g.reads[5].cb("ERROR")
    assert not mod.Dev.up and len(g.writes) == n
    g.registered["Chat_Window_API.Print"](None, "断线时不发")
    assert len(g.writes) == n
    g.now = 118
    frame()
    assert g.writes[n + 1].msg == "hello|zh"


def test_lua_init_survives_without_pipe_api():
    rt = lupa_mod.LuaRuntime(unpack_returned_tuples=True)
    rt.execute("function DebugError() end")
    mod = rt.execute(LUA_FILE.read_text(encoding="utf-8"))
    mod.L.DevInit()                           # 没有管道接口：什么都不做，也不报错
    assert not mod.Dev.up and mod.Dev.P is None
