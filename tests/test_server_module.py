"""确认管道服务入口文件能被导入、能建出 Engine（不需要 Windows 和管道）。"""
import importlib.util

from conftest import PY_DIR


def test_server_module_imports(tmp_path, monkeypatch):
    monkeypatch.setenv("X4_AI_COMMS_HOME", str(tmp_path))
    spec = importlib.util.spec_from_file_location("ai_comms_server", PY_DIR / "ai_comms_server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.PIPE_NAME == "x4_ai_comms"
    eng = mod.build_engine()
    assert '"pong"' in eng.handle_raw('{"type": "ping", "id": 1}')


def test_server_main_loop(tmp_path, monkeypatch):
    """用假管道跑真正的 main()：忽略非 JSON 探测消息、逐条回复、回复后再做摘要等工作。"""
    import json
    import sys
    import types

    class StopLoop(Exception):
        pass

    incoming = ["ping-probe", '{"type": "ping", "id": 1}', "", '{"type": "nope", "id": 2}']
    written = []

    class FakePipe:
        def __init__(self, name, buffer_size=None):
            assert name == "x4_ai_comms"
            assert buffer_size and buffer_size >= 1024 * 1024   # 大消息（总督的世界数据）要装得下
        def Connect(self):
            pass
        def Read(self):
            if not incoming:
                raise StopLoop()
            return incoming.pop(0)
        def Write(self, msg):
            written.append(json.loads(msg))

    fake = types.ModuleType("X4_Python_Pipe_Server")
    fake.Pipe_Server = FakePipe
    monkeypatch.setitem(sys.modules, "X4_Python_Pipe_Server", fake)
    monkeypatch.setenv("X4_AI_COMMS_HOME", str(tmp_path))

    spec = importlib.util.spec_from_file_location("ai_comms_server_loop", PY_DIR / "ai_comms_server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    try:
        mod.main({"test": False})
    except StopLoop:
        pass
    assert [w["type"] for w in written] == ["pong", "error"]
    assert [w["id"] for w in written] == [1, 2]
