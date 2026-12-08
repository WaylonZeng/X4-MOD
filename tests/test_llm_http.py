"""用本地假服务器验证 DeepSeekClient 的请求格式和错误处理（不需要真实 Key）。"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from ai_comms_core.llm import DeepSeekClient, LLMError


class Handler(BaseHTTPRequestHandler):
    status = 200
    seen = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
        Handler.seen.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        if Handler.status == 200:
            out = {"choices": [{"message": {"role": "assistant",
                                            "content": '{"reply": "收到", "actions": []}'}}]}
        else:
            out = {"error": {"message": "Authentication Fails"}}
        data = json.dumps(out, ensure_ascii=False).encode("utf-8")
        self.send_response(Handler.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    srv = HTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    Handler.seen.clear()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_request_format(server):
    Handler.status = 200
    c = DeepSeekClient({"api_key": "sk-test", "base_url": server, "model": "deepseek-flash"})
    out = c.chat([{"role": "user", "content": "你好"}])
    assert json.loads(out)["reply"] == "收到"
    s = Handler.seen[0]
    assert s["path"] == "/chat/completions"
    assert s["auth"] == "Bearer sk-test"
    assert s["body"]["model"] == "deepseek-flash"
    assert s["body"]["response_format"] == {"type": "json_object"}
    assert s["body"]["messages"][0]["content"] == "你好"


def test_http_error(server):
    Handler.status = 401
    c = DeepSeekClient({"api_key": "bad", "base_url": server})
    with pytest.raises(LLMError, match="401"):
        c.chat([{"role": "user", "content": "x"}])


def test_missing_key():
    with pytest.raises(LLMError, match="API Key"):
        DeepSeekClient({"api_key": ""}).chat([])


# ---- 其他大模型（2026-11-11）：各家对个别参数要求不同，服务端用 400 指出来时改掉重试 ----
class Picky(Handler):
    """模拟 OpenAI 新模型：不认 max_tokens、thinking、非默认 temperature。"""

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
        Handler.seen.append({"path": self.path, "body": body})
        err = None
        if "max_tokens" in body:
            err = "Unsupported parameter: 'max_tokens' is not supported with this model. Use 'max_completion_tokens' instead."
        elif "thinking" in body:
            err = "Unrecognized request argument supplied: thinking"
        elif "temperature" in body:
            err = "Unsupported value: 'temperature' does not support 0.7 with this model."
        out = {"error": {"message": err}} if err else {"choices": [{"message": {"content": '{"reply": "ok"}'}}]}
        data = json.dumps(out).encode("utf-8")
        self.send_response(400 if err else 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture
def picky():
    srv = HTTPServer(("127.0.0.1", 0), Picky)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Handler.seen.clear()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_thinking_param_only_sent_to_deepseek(server):
    Handler.status = 200
    c = DeepSeekClient({"api_key": "k", "base_url": server, "model": "gpt-x"})
    c.chat([{"role": "user", "content": "hi"}], thinking=False)
    assert "thinking" not in Handler.seen[-1]["body"]
    c = DeepSeekClient({"api_key": "k", "base_url": server, "model": "m", "thinking_param": True})
    c.chat([{"role": "user", "content": "hi"}], thinking=False)
    assert Handler.seen[-1]["body"]["thinking"] == {"type": "disabled"}
    assert DeepSeekClient({"api_key": "k"}).send_thinking is True          # 默认 DeepSeek：照旧


def test_adapts_to_other_providers_and_remembers(picky):
    c = DeepSeekClient({"api_key": "k", "base_url": picky, "model": "gpt-x", "temperature": 0.7,
                        "thinking_param": True})
    assert json.loads(c.chat([{"role": "user", "content": "hi"}], thinking=False, max_tokens=6000))["reply"] == "ok"
    last = Handler.seen[-1]["body"]
    assert last["max_completion_tokens"] == 6000 and "max_tokens" not in last
    assert "thinking" not in last and "temperature" not in last
    n = len(Handler.seen)
    c.chat([{"role": "user", "content": "again"}], thinking=False)
    assert len(Handler.seen) == n + 1                                      # 第二次不用再试错
