"""开发测试通道（2026-11-12）：让 Claude 不用玩家动手，就能在游戏里发聊天命令、跑自检、拿到结果。

只在开发者电脑上启用：管道服务旁边有 `X4-MOD\\_deps\\dev_io\\` 文件夹（或设了环境变量
X4_AI_COMMS_DEV_DIR）才会开；普通玩家没有这个文件夹，这个文件什么都不做，发布包里也不带它。

怎么用（Claude 通过设备桥读写 dev_io 里的文件）：
  写  cmd.json      {"id": "任意新编号", "cmd": "aitest"}            预设：ping / refreshmd / reloadui / aitest / aitest full
                    {"id": "...", "chat": "/aigovnow"}                 发一条聊天命令，然后收 10 秒输出
                    {"id": "...", "steps": [{"chat": "/gov"}, {"wait": 3}, {"chat": "汇报情况"},
                                            {"until": "维克托", "timeout": 120}]}
                    {"id": "...", "cmd": "abort"}                      中止正在跑的命令
  读  status.json   管道服务活着没有、游戏连上没有、正在跑哪条命令（15 秒心跳）
      result.json   最近一条命令的结果：每一步的状态、期间聊天窗口里 Mod 打印的每一行、自检 PASS/FAIL 汇总
      chat.log      游戏里 Mod 打印到聊天窗口的所有文字（带时间）
      log_excerpt.txt  命令执行期间 debuglog.txt 里和本 Mod 有关的行、报错行（游戏要带 -logfile debuglog.txt 启动才有）

步骤种类：
  {"chat": "文字"}                       等于在聊天窗口输入（/ 开头是命令，否则是对当前通话对象说的话），等游戏回执
  {"wait": 秒}
  {"until": "文字" 或 ["文字", ...], "timeout": 秒, "fail": ["文字", ...]}   等聊天窗口出现含这些文字的一行
                                         （从上一条 chat 发出之后算起）
  {"ping": true}                         确认游戏那头的 Lua 还在
  {"reset": true}                        断开重建管道（/reloadui 之后用）
  {"reconnect": 秒}                      等游戏重新连上

协议（和 ui/ai_comms.lua 的 Dev 段对应）：
  Python → 游戏： "<编号>|chat|<文字>"、"<编号>|ping|"
  游戏 → Python： "hello|<语言>"、"ack|<编号>"、"pong|<编号>"、"chat|<文字>"、"err|<编号>|<原因>"

同一个编号的命令只跑一次（管道服务重启也不会重跑：result.json 里记着）。
"""
import json
import os
import re
import time
from pathlib import Path

PIPE_NAME = "x4_ai_comms_dev"
DIR_NAME = "dev_io"

SELFTEST_END = ["[自检] 完成", "已经在跑了", "请先挂断"]
PRESETS = {
    "ping": [{"ping": True}],
    "refreshmd": [{"chat": "/refreshmd"}, {"wait": 5}],
    "reloadui": [{"chat": "/reloadui"}, {"wait": 2}, {"reset": True}, {"reconnect": 180}, {"wait": 8}],
    "aitest": [{"chat": "/bye"}, {"wait": 2}, {"chat": "/aitest"},
               {"until": SELFTEST_END, "timeout": 900}],
    "aitest full": [{"chat": "/bye"}, {"wait": 2}, {"chat": "/aitest full"},
                    {"until": SELFTEST_END, "timeout": 900}],
    "aitest stop": [{"chat": "/aitest stop"}, {"wait": 3}],
}

ACK_TIMEOUT = 20          # 游戏暂停/读盘时回执会晚
PING_EVERY = 15
PONG_TIMEOUT = 60         # 这么久没有任何消息 → 认为游戏那头的 Lua 换了一个（读档、/reloadui），重建管道
HEARTBEAT = 15
MAX_CHAT = 500
LOG_TAIL = 4 * 1024 * 1024
LOG_MAX_LINES = 800
CHATLOG_MAX = 400 * 1024

_TEST_RE = re.compile(r"^\[自检\] (PASS|FAIL|SKIP|INFO) (.+?)：(.*)$", re.S)
_LOG_OURS = re.compile(r"ai_comms", re.I)
_LOG_ERR = re.compile(r"=ERROR=|^\[?Error", re.I)


def find_dir():
    """dev_io 文件夹；没有就返回 None（= 不启用）。"""
    env = os.environ.get("X4_AI_COMMS_DEV_DIR")
    if env:
        p = Path(env)
        return p if p.is_dir() else None
    try:
        import X4_Python_Pipe_Server as pkg
        p = Path(pkg.__file__).resolve().parent.parent / DIR_NAME
        return p if p.is_dir() else None
    except Exception:
        return None


def find_debuglog():
    env = os.environ.get("X4_AI_COMMS_DEBUGLOG")
    if env:
        return Path(env)
    best = None
    try:
        for p in (Path.home() / "Documents" / "Egosoft" / "X4").glob("*/debuglog.txt"):
            if best is None or p.stat().st_mtime > best.stat().st_mtime:
                best = p
    except Exception:
        pass
    return best


def _stamp(t=None):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


def _write_json(path: Path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def expand(cmd: dict):
    """cmd.json 的内容 → 步骤列表；看不懂返回 (None, 原因)。"""
    if isinstance(cmd.get("steps"), list):
        steps = cmd["steps"]
    elif isinstance(cmd.get("chat"), str):
        steps = [{"chat": cmd["chat"]}, {"wait": float(cmd.get("wait", 10))}]
    else:
        name = str(cmd.get("cmd", "")).strip().lstrip("/").lower()
        if name not in PRESETS:
            return None, f"不认识的命令：{cmd.get('cmd')!r}（可用：{', '.join(sorted(PRESETS))}，或 chat / steps）"
        steps = PRESETS[name]
    out = []
    for s in steps:
        if not isinstance(s, dict) or not any(k in s for k in ("chat", "wait", "until", "ping", "reset", "reconnect")):
            return None, f"看不懂的步骤：{s!r}"
        out.append(dict(s))
    return out, None


def log_excerpt(path, start: int):
    """debuglog 从 start 字节起和本 Mod 有关的行、报错行。返回 (行列表, 说明, 报错行数)。"""
    if not path:
        return [], "找不到 debuglog.txt", 0
    try:
        size = path.stat().st_size
    except OSError:
        return [], f"读不到 {path}", 0
    if size < start:
        start = 0                       # 游戏重启，日志从头写了
    if size == start:
        return [], "这段时间 debuglog.txt 没有新内容（游戏没带 -debug all -logfile debuglog.txt 启动？）", 0
    begin = max(start, size - LOG_TAIL)
    with open(path, "rb") as f:
        f.seek(begin)
        text = f.read().decode("utf-8", errors="replace")
    lines, errors, keep = [], 0, False
    for ln in text.splitlines():
        if _LOG_OURS.search(ln):
            keep = True
            if _LOG_ERR.search(ln):
                errors += 1
        elif _LOG_ERR.search(ln):
            keep = True
            errors += 1
        elif not (keep and ln.startswith(("* ", "  ", "\t"))):   # 报错的后续说明行跟着上一行走
            keep = False
        if keep:
            lines.append(ln[:1500])
    note = ""
    if begin > start:
        note = f"日志太长，只看了最后 {LOG_TAIL // 1024 // 1024} MB"
    if len(lines) > LOG_MAX_LINES:
        note = (note + "；" if note else "") + f"共 {len(lines)} 行，只留最后 {LOG_MAX_LINES} 行"
        lines = lines[-LOG_MAX_LINES:]
    return lines, note, errors


class DevChannel:
    """不碰管道的那一半：读命令文件、推进步骤、记结果。管道读写由外面传进来（方便测试）。

    用法：on_connect(send) → 每收到一条消息 on_message(msg) → 定时 tick()；tick 返回 "reset" 时
    外面要断开重建管道，然后 on_disconnect() / on_connect(send)。
    """

    def __init__(self, folder, clock=time.time, debuglog=find_debuglog, log=None):
        self.dir = Path(folder)
        self.clock = clock
        self.debuglog = debuglog
        self.log = log or (lambda m: None)
        self.started = clock()
        self.send = None
        self.connected_at = None
        self.last_msg = 0.0
        self.last_ping = 0.0
        self.hello = None
        self.cur = None                 # 正在跑的命令
        self.done_ids = set()
        self.last_result = None
        self._cmd_sig = None
        self._status_sig = None
        self._status_at = 0.0
        self._n = 0
        self._load_done()

    # ---------- 文件 ----------
    def _load_done(self):
        try:
            r = json.loads((self.dir / "result.json").read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(r, dict) or "id" not in r:
            return
        self.done_ids.add(str(r["id"]))
        if r.get("state") == "running":         # 上次跑到一半管道服务被关了：不重跑，记成中断
            r["state"] = "interrupted"
            r["error"] = "管道服务在这条命令执行途中被关掉了；没有重跑"
            r["finished"] = _stamp(self.clock())
            _write_json(self.dir / "result.json", r)
        self.last_result = {"id": str(r["id"]), "state": r.get("state")}

    def _read_cmd(self):
        p = self.dir / "cmd.json"
        try:
            st = p.stat()
        except OSError:
            return None
        sig = (st.st_mtime_ns, st.st_size)
        if sig == self._cmd_sig:
            return None
        try:
            cmd = json.loads(p.read_text(encoding="utf-8-sig"))
        except Exception:
            return None                 # 可能正写到一半，下一轮再读
        self._cmd_sig = sig
        if not isinstance(cmd, dict) or "id" not in cmd:
            return None
        cmd["id"] = str(cmd["id"])
        return cmd

    def _write_status(self, force=False):
        now = self.clock()
        st = {
            "game": "connected" if self.connected_at else "waiting",
            "lua_alive": bool(self.connected_at and self.last_msg >= self.connected_at),
            "hello": self.hello,
            "running": self.cur["id"] if self.cur else None,
            "step": (f"{self.cur['i'] + 1}/{len(self.cur['steps'])}" if self.cur else None),
            "last": self.last_result,
        }
        sig = json.dumps(st, sort_keys=True, ensure_ascii=False)
        if not force and sig == self._status_sig and now - self._status_at < HEARTBEAT:
            return
        self._status_sig, self._status_at = sig, now
        st["server_started"] = _stamp(self.started)
        st["connected_since"] = _stamp(self.connected_at) if self.connected_at else None
        st["heartbeat"] = _stamp(now)
        try:
            _write_json(self.dir / "status.json", st)
        except OSError as ex:
            self.log(f"写 status.json 失败：{ex}")

    def _chatlog(self, text):
        p = self.dir / "chat.log"
        try:
            if p.exists() and p.stat().st_size > CHATLOG_MAX:
                data = p.read_bytes()[-CHATLOG_MAX // 2:]
                p.write_bytes(data[data.find(b"\n") + 1:])
            with open(p, "a", encoding="utf-8") as f:
                f.write(f"{_stamp(self.clock())} {text}\n")
        except OSError:
            pass

    # ---------- 管道那头的事件 ----------
    def on_connect(self, send):
        self.send = send
        self.connected_at = self.clock()
        self.last_msg = 0.0
        self.last_ping = self.connected_at
        self._send("0|ping|")
        self._write_status(force=True)

    def on_disconnect(self):
        self.send = None
        self.connected_at = None
        self._write_status(force=True)

    def _send(self, msg):
        if self.send:
            self.send(msg)
            return True
        return False

    def on_message(self, msg):
        self.last_msg = self.clock()
        kind, _, rest = msg.partition("|")
        if kind == "chat":
            self._chatlog(rest)
            if self.cur:
                self.cur["chat"].append(rest)
                if len(self.cur["chat"]) > MAX_CHAT:
                    del self.cur["chat"][0]
                    self.cur["chat_dropped"] = self.cur.get("chat_dropped", 0) + 1
                self.cur["new_chat"].append(rest)
        elif kind == "hello":
            self.hello = {"lang": rest, "at": _stamp(self.last_msg)}
            self._chatlog("—— 游戏已连接 ——")
        elif kind == "ack":
            if self.cur and self.cur.get("wait_ack") == rest:
                self.cur["wait_ack"] = None
        elif kind == "err":
            if self.cur:
                self.cur["errors"].append(rest)

    # ---------- 命令 ----------
    def _start(self, cmd):
        now = self.clock()
        steps, why = expand(cmd)
        log = None
        try:
            log = self.debuglog() if callable(self.debuglog) else self.debuglog
        except Exception:
            pass
        self.cur = {
            "id": cmd["id"], "raw": cmd, "steps": steps or [], "i": 0, "t0": now, "step_t0": None,
            "chat": [], "new_chat": [], "errors": [], "wait_ack": None, "report": [],
            "log": log, "log_start": (log.stat().st_size if log and log.exists() else 0),
        }
        self.done_ids.add(cmd["id"])
        self.log(f"[dev] 开始命令 {cmd['id']}: {json.dumps(cmd, ensure_ascii=False)[:200]}")
        if steps is None:
            return self._finish("failed", why)
        self._save("running")

    def _result(self, state, error=None):
        c = self.cur
        tests = {"PASS": [], "FAIL": [], "SKIP": [], "INFO": []}
        summary = None
        for ln in c["chat"]:
            m = _TEST_RE.match(ln)
            if m:
                tests[m.group(1)].append({"name": m.group(2), "msg": m.group(3)})
            elif ln.startswith("[自检] 完成"):
                summary = ln
        r = {
            "id": c["id"], "cmd": c["raw"], "state": state, "error": error,
            "started": _stamp(c["t0"]), "seconds": round(self.clock() - c["t0"], 1),
            "steps": c["report"], "game_errors": c["errors"],
            "chat": c["chat"], "chat_dropped": c.get("chat_dropped", 0),
        }
        if any(tests.values()) or summary:
            r["selftest"] = {
                "pass": len(tests["PASS"]), "fail": len(tests["FAIL"]),
                "skip": len(tests["SKIP"]), "info": len(tests["INFO"]),
                "failed": tests["FAIL"], "skipped": tests["SKIP"], "summary": summary,
            }
        return r

    def _save(self, state, error=None, extra=None):
        r = self._result(state, error)
        if extra:
            r.update(extra)
        try:
            _write_json(self.dir / "result.json", r)
        except OSError as ex:
            self.log(f"写 result.json 失败：{ex}")

    def _finish(self, state, error=None):
        c = self.cur
        extra = {"finished": _stamp(self.clock())}
        try:
            lines, note, errors = log_excerpt(c["log"], c["log_start"])
            (self.dir / "log_excerpt.txt").write_text(
                f"# 命令 {c['id']}  {_stamp(c['t0'])} 起  {c['log']}\n# {note}\n" + "\n".join(lines) + "\n",
                encoding="utf-8")
            extra["debuglog"] = {"path": str(c["log"]) if c["log"] else None, "lines": len(lines),
                                 "error_lines": errors, "note": note, "file": "log_excerpt.txt"}
        except Exception as ex:
            extra["debuglog"] = {"note": f"摘日志失败：{ex}"}
        self._save(state, error, extra)
        self.log(f"[dev] 命令 {c['id']} 结束：{state}{'（' + error + '）' if error else ''}")
        self.last_result = {"id": c["id"], "state": state}
        self.cur = None
        self._write_status(force=True)

    def _step(self, now):
        """推进当前步骤。返回 "reset" 表示要重建管道。"""
        c = self.cur
        while c is self.cur and c["i"] < len(c["steps"]):
            s = c["steps"][c["i"]]
            first = c["step_t0"] is None
            if first:
                c["step_t0"] = now
                if "chat" in s:
                    c["new_chat"] = []          # until 看的是“上一条聊天命令发出之后”打印的字
                c["report"].append({"step": s, "state": "running"})
                self._save("running")
            rep = c["report"][-1]
            age = now - c["step_t0"]
            done = fail = None
            action = None

            if "chat" in s or "ping" in s:
                if first:
                    self._n += 1
                    tag = f"{c['id']}.{self._n}"
                    if "chat" in s:
                        ok = self._send(f"{tag}|chat|{s['chat']}")
                        c["wait_ack"] = tag
                    else:
                        ok = self._send(f"{tag}|ping|")
                        c["ping_at"] = now
                    if not ok:
                        fail = "游戏没连上管道"
                elif "chat" in s and c["wait_ack"] is None:
                    done = True
                elif "ping" in s and self.last_msg > c["ping_at"]:
                    done = True
                elif age > float(s.get("timeout", ACK_TIMEOUT)):
                    fail = "游戏没有回应（暂停了？在读盘？Lua 没加载新版？）"
            elif "wait" in s:
                done = age >= float(s["wait"])
            elif "until" in s:
                want = s["until"] if isinstance(s["until"], list) else [s["until"]]
                bad = s.get("fail") or []
                for ln in c["new_chat"]:
                    if any(w in ln for w in bad):
                        fail = f"出现了：{ln[:200]}"
                        break
                    if any(w in ln for w in want):
                        rep["matched"] = ln[:300]
                        done = True
                        break
                c["new_chat"] = []
                if not done and not fail and age > float(s.get("timeout", 120)):
                    fail = f"等了 {int(age)} 秒没等到"
            elif "reset" in s:
                done, action = True, "reset"
            elif "reconnect" in s:
                if self.connected_at and self.last_msg >= max(self.connected_at, c["step_t0"]):
                    done = True
                elif age > float(s["reconnect"]):
                    fail = "游戏没有重新连上"

            if fail:
                rep["state"] = "failed"
                rep["detail"] = fail
                self._finish("timeout" if "等了" in fail or "没有回应" in fail or "没有重新" in fail else "failed", fail)
                return None
            if not done:
                return None
            rep["state"] = "done"
            rep["seconds"] = round(age, 1)
            c["i"] += 1
            c["step_t0"] = None
            if action:
                self._save("running")
                return action
        if c is self.cur:
            self._finish("done")
        return None

    def tick(self):
        now = self.clock()
        action = None
        cmd = self._read_cmd()
        if cmd and cmd["id"] not in self.done_ids:
            if str(cmd.get("cmd", "")).strip().lower() == "abort":
                self.done_ids.add(cmd["id"])
                if self.cur:
                    self._finish("aborted", f"被 {cmd['id']} 中止")
            elif self.cur is None:
                self._start(cmd)
            else:
                self._cmd_sig = None    # 正忙：这条先放着，当前命令结束后再读
        if self.cur:
            action = self._step(now)
        # 保活：游戏读档 / reloadui 之后旧的管道句柄可能还占着，新的 Lua 连不进来；太久没动静就重建
        if self.connected_at and action is None:
            if now - self.last_ping >= PING_EVERY:
                self.last_ping = now
                self._send("0|ping|")
            if now - max(self.last_msg, self.connected_at) > PONG_TIMEOUT:
                self.log("[dev] 游戏那头很久没有回应，重建管道")
                action = "reset"
        self._write_status()
        return action


# ---------------------------------------------------------------------------
# 管道那一半（只在 Windows 的管道服务里跑）
# ---------------------------------------------------------------------------
class _WinPipe:
    def __init__(self, name):
        from X4_Python_Pipe_Server import Pipe_Server
        self.p = Pipe_Server(name)

    def connect(self):
        self.p.Connect()

    def read_available(self):
        import win32file
        import win32pipe
        import winerror
        out = []
        while True:
            _, avail, _ = win32pipe.PeekNamedPipe(self.p.pipe_file, 0)
            if not avail:
                return out
            chunks = []
            while True:
                err, data = win32file.ReadFile(self.p.pipe_file, self.p.buffer_size)
                chunks.append(bytes(data))
                if err != winerror.ERROR_MORE_DATA:
                    break
            out.append(b"".join(chunks).decode("utf-8", errors="replace"))

    def write(self, msg):
        import win32file
        win32file.WriteFile(self.p.pipe_file, msg.encode("utf-8"))

    def close(self):
        # 不用 Pipe.Close()：它会先 FlushFileBuffers，对面不读就一直卡着
        import win32file
        import win32pipe
        for fn in (win32pipe.DisconnectNamedPipe, win32file.CloseHandle):
            try:
                fn(self.p.pipe_file)
            except Exception:
                pass


def serve(folder, log=print, pipe_factory=None, sleep=time.sleep, rounds=None):
    """线程入口：一直跑。rounds 只给测试用（连接几次后退出）。"""
    chan = DevChannel(folder, log=log)
    make = pipe_factory or (lambda: _WinPipe(PIPE_NAME))
    log(f"[dev] 开发测试通道已启用，文件夹 {folder}")
    while rounds is None or rounds > 0:
        if rounds is not None:
            rounds -= 1
        pipe = None
        try:
            pipe = make()
            chan._write_status(force=True)
            pipe.connect()                      # 阻塞到游戏连上
            log("[dev] 游戏已连上测试通道")
            chan.on_connect(pipe.write)
            while True:
                for msg in pipe.read_available():
                    if msg == "garbage_collected":
                        raise ConnectionResetError("游戏端重载了界面")
                    chan.on_message(msg)
                if chan.tick() == "reset":
                    break
                sleep(0.25)
        except StopIteration:
            return
        except Exception as ex:                 # 管道断了（游戏退出、读档…）：重建
            log(f"[dev] 测试通道断开：{type(ex).__name__} {ex}")
            sleep(1 if pipe is not None else 10)   # 管道都建不起来（另一个管道服务还开着？）就慢点重试
        finally:
            chan.on_disconnect()
            if pipe is not None:
                try:
                    pipe.close()
                except Exception:
                    pass


_thread = None


def start(log=print):
    """由 ai_comms_server.main() 调用；没有 dev_io 文件夹就什么都不做。重复调用只起一个线程。"""
    global _thread
    if _thread is not None and _thread.is_alive():
        return _thread
    folder = find_dir()
    if folder is None:
        return None
    import threading
    _thread = threading.Thread(target=serve, args=(folder, log), name="ai_comms_dev", daemon=True)
    _thread.start()
    return _thread
