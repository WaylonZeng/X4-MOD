"""大模型客户端。只用标准库（urllib），不依赖 requests/openai 包。

DeepSeek 接口兼容 OpenAI 的 /chat/completions。
"""
import json


class LLMError(Exception):
    pass


class LLMEmpty(LLMError):
    """接口调用成功，但模型返回的正文是空的（DeepSeek JSON 模式偶尔如此，
    或者思考过程把 max_tokens 用光了）。调用方可以重试。"""


class DeepSeekClient:
    """名字是历史原因：任何兼容 OpenAI /chat/completions 的服务都能用（DeepSeek、OpenAI、Claude 的兼容接口、
    通义/智谱/Kimi、本地的 Ollama / LM Studio …），改 config.json 的 base_url / model / api_key 即可。

    各家对个别参数的要求不一样（2026-11-11）：
    - thinking={"type":"disabled"} 是 DeepSeek 的写法，默认只发给 DeepSeek（config 的 thinking_param 可以强制 true/false）；
    - OpenAI 较新的模型不认 max_tokens，要用 max_completion_tokens；
    - 有的服务不支持 response_format（JSON 模式）或自定义 temperature。
    服务端用 HTTP 400 指出是哪个参数时，这里去掉/改名后重试，并记住，下次不再踩。"""

    def __init__(self, cfg: dict):
        self.api_key = cfg.get("api_key", "")
        self.base_url = cfg.get("base_url", "https://api.deepseek.com").rstrip("/")
        self.model = cfg.get("model", "deepseek-flash")
        self.temperature = cfg.get("temperature", 1.0)
        self.max_tokens = cfg.get("max_tokens", 500)
        self.timeout = cfg.get("timeout", 30)
        tp = cfg.get("thinking_param", "auto")
        self.send_thinking = ("deepseek" in self.base_url.lower()) if tp in (None, "auto") else bool(tp)
        self.tokens_key = "max_tokens"
        self.dropped = set()          # 这个服务不认的可选参数：response_format / temperature
        # 最近一次请求的用量（DeepSeek 返回的 usage 原样），引擎拿去记账
        self.last_usage = None

    def _body(self, messages, json_mode, max_tokens, thinking) -> dict:
        body = {"model": self.model, "messages": messages, "stream": False,
                self.tokens_key: int(max_tokens or self.max_tokens)}
        if "temperature" not in self.dropped:
            body["temperature"] = self.temperature
        if thinking is False and self.send_thinking:
            body["thinking"] = {"type": "disabled"}
        if json_mode and "response_format" not in self.dropped:
            body["response_format"] = {"type": "json_object"}
        return body

    def _adapt(self, body: dict, detail: str):
        """服务端说哪个参数不行就改哪个。返回新的 max_tokens（或 None 表示不变）；没有可改的就返回 False。"""
        d = detail.lower()
        if "max_completion_tokens" in d and self.tokens_key == "max_tokens":
            self.tokens_key = "max_completion_tokens"
            return None
        if "thinking" in d and "thinking" in body:
            self.send_thinking = False
            return None
        if "response_format" in d and "response_format" in body:
            self.dropped.add("response_format")
            return None
        if "temperature" in d and "temperature" in body:
            self.dropped.add("temperature")
            return None
        # 模型不支持这么大的输出上限：降到 8192 再试一次（不同模型上限不同）
        if "max_tokens" in d and int(body[self.tokens_key]) > 8192:
            return 8192
        return False

    def chat(self, messages, json_mode=True, max_tokens=None, timeout=None, thinking=None) -> str:
        """max_tokens / timeout 不给就用配置里的；thinking=False 时请求关闭思考模式（DeepSeek 的 thinking 参数）。"""
        if not self.api_key:
            self.last_usage = None
            raise LLMError("没有配置 API Key（config.json 的 api_key，或环境变量 DEEPSEEK_API_KEY）")
        # 延迟导入：只在真正联网时才需要 ssl/urllib，
        # 这样即使某些打包环境缺少 ssl，ping 测试也能跑通。
        import urllib.request
        import urllib.error
        self.last_usage = None

        data = None
        for _ in range(5):
            body = self._body(messages, json_mode, max_tokens, thinking)
            req = urllib.request.Request(
                self.base_url + "/chat/completions",
                data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer " + self.api_key,
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")[:300]
                fix = self._adapt(body, detail) if e.code == 400 else False
                if fix is False:
                    raise LLMError(f"HTTP {e.code}: {detail}") from e
                if fix is not None:
                    max_tokens = fix
            except Exception as e:  # 网络错误、超时等
                raise LLMError(f"请求失败: {e}") from e
        if data is None:
            raise LLMError("请求失败: 服务端一直拒绝请求参数")
        self.last_usage = data.get("usage") if isinstance(data, dict) and isinstance(data.get("usage"), dict) else None
        try:
            choice = data["choices"][0]
            msg = choice["message"]
            content = msg.get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError) as e:
            raise LLMError(f"返回格式异常: {str(data)[:300]}") from e
        if not content.strip():
            reasoning = msg.get("reasoning_content") or ""
            raise LLMEmpty(
                f"模型返回空内容（finish_reason={choice.get('finish_reason')}，"
                f"思考过程 {len(reasoning)} 字，max_tokens={max_tokens or self.max_tokens}）")
        return content


def usage_numbers(u) -> dict:
    """把 DeepSeek 的 usage 整理成 {in, hit, out, think}（缺的字段当 0）。"""
    if not isinstance(u, dict):
        return {}
    def n(x):
        try:
            return int(x or 0)
        except (TypeError, ValueError):
            return 0
    det = u.get("completion_tokens_details") if isinstance(u.get("completion_tokens_details"), dict) else {}
    return {"in": n(u.get("prompt_tokens")), "hit": n(u.get("prompt_cache_hit_tokens")),
            "out": n(u.get("completion_tokens")), "think": n(det.get("reasoning_tokens"))}


class MockLLM:
    """测试用：按顺序返回预设内容，并记录收到的 messages。"""

    def __init__(self, responses=None):
        self.responses = list(responses or [])
        self.calls = []

    def chat(self, messages, json_mode=True, **kw) -> str:
        self.calls.append({"messages": messages, "json_mode": json_mode, **kw})
        if not self.responses:
            return json.dumps({"reply": "（测试回复）", "actions": []}, ensure_ascii=False)
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)
