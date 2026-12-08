"""
X4 AI Comms 的管道服务入口。

由 SirNukes 的 X4_Python_Pipe_Server 加载（游戏里的 MD 脚本会通过
Pipe_Server_Host.Register_Module 注册这个文件），入口是 main(args)。

协议：游戏每发来一条 JSON 请求，这里回一条 JSON 响应。详见 docs/protocol.md。
"""
import sys
from pathlib import Path

# 让同目录下的 ai_comms_core 包可以被导入
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from ai_comms_core import __version__  # noqa: E402
from ai_comms_core.config import home_dir, load_config  # noqa: E402
from ai_comms_core.engine import Engine  # noqa: E402
from ai_comms_core.llm import DeepSeekClient  # noqa: E402
from ai_comms_core.memory import MemoryStore  # noqa: E402

PIPE_NAME = "x4_ai_comms"
# 2026-11-02：总督的世界数据（几十艘船、几座站、行情…）超过了管道默认的 64 KB，
# 读到一半的 UTF-8 字符时报 UnicodeDecodeError、整个服务崩掉。缓冲区放大到 4 MB，并且分段读完整条消息。
PIPE_BUFFER = 4 * 1024 * 1024


def log(msg):
    print(f"[ai_comms] {msg}", flush=True)


def build_engine():
    cfg = load_config()
    home = home_dir()
    log(f"v{__version__} 配置目录: {home}  模型: {cfg['model']}  "
        f"API Key: {'已配置' if cfg.get('api_key') else '未配置！'}")
    th = cfg.get("thinking") or {}
    log("思考模式：" + "，".join(f"{k}={'开' if v else '关'}" for k, v in th.items())
        + f"；总督空巡视每 {cfg.get('governor_idle_every')} 次问一次模型；用量记在 {home / 'token_usage.csv'}")
    base = str(cfg.get("base_url") or "")
    if base.lower().startswith("http://") and not any(
            h in base.lower() for h in ("localhost", "127.0.0.1", "[::1]")):
        log("警告：base_url 是 HTTP，API Key 会以明文发送到该地址；请改用 HTTPS。")
    return Engine(cfg, DeepSeekClient(cfg), MemoryStore(home / "memory"), log=log,
                  usage_path=home / "token_usage.csv")


def read_message(pipe):
    """读一整条消息：消息模式的管道里，比缓冲区大的消息 ReadFile 会返回 ERROR_MORE_DATA，要接着读。"""
    if not hasattr(pipe, "pipe_file"):      # 测试用的假管道
        return pipe.Read()
    import win32file
    import winerror
    chunks = []
    while True:
        err, data = win32file.ReadFile(pipe.pipe_file, pipe.buffer_size)
        chunks.append(bytes(data))
        if err != winerror.ERROR_MORE_DATA:
            break
    message = b"".join(chunks).decode("utf-8", errors="replace")
    if message == "garbage_collected":
        from X4_Python_Pipe_Server.Classes.Misc import Client_Garbage_Collected
        raise Client_Garbage_Collected()
    return message


def main(args=None):
    # 只在被管道服务加载时才需要这个包
    from X4_Python_Pipe_Server import Pipe_Server

    engine = build_engine()
    # 开发测试通道：只有开发者电脑上有 X4-MOD\\_deps\\dev_io 文件夹时才启动；发布包里没有 devchan.py
    try:
        from ai_comms_core import devchan
        devchan.start(log)
    except ImportError:
        pass
    except Exception as ex:
        log(f"开发测试通道没启动：{ex}")
    pipe = Pipe_Server(PIPE_NAME, buffer_size=PIPE_BUFFER)
    log(f"等待游戏连接管道 {PIPE_NAME} ...")
    pipe.Connect()
    log("游戏已连接")

    while True:
        message = read_message(pipe)
        # Named_Pipes API 的连接检查会发 ping 之类的探测消息，非 JSON 的直接忽略
        if not message or not message.lstrip().startswith("{"):
            continue
        log(f"收到: {message[:200]}")
        response = engine.handle_raw(message)
        log(f"回复: {response[:200]}")
        pipe.Write(response)
        # 记忆摘要等耗时工作放在回复发出之后
        engine.run_deferred()
