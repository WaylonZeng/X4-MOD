"""请求处理：输入一条游戏发来的 JSON 字符串，输出一条要发回游戏的 JSON 字符串。

协议见 docs/protocol.md。
"""
import copy
import json
import re
import time
import traceback

from . import __version__, actions, diplomacy, governor, localize, prompts, reputation, subordinate
from .llm import LLMEmpty, usage_numbers
from .memory import MemoryStore

GREET_TEXT = "（玩家刚刚接通了你的通讯频道。用一两句话打招呼或质问对方来意。）"
MAX_REPLY_CHARS = 400
GOV_MAX_TOKENS = 32000   # 2026-11-02 用户：便宜，放开
# 游戏 Lua 端的管道读缓冲大小未知（在 DLL 里），超出会读失败。保守限制整条回复的字节数。
MAX_RESPONSE_BYTES = 3500
# 新接通时附带的“上次通话”条数与每条字数（面板显示用，不影响提示词）
HISTORY_TURNS = 4
HISTORY_CHARS = 80


def _extract_json(text: str):
    """模型偶尔会在 JSON 外面包 ```json 代码块，这里尽量抠出来。"""
    text = (text or "").strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except ValueError:
            pass
    return None


_DSML_INVOKE = re.compile(r'invoke\s+name="([\w-]+)"[^>]*>(.*?)(?=invoke\s+name=|$)', re.S)
_DSML_PARAM = re.compile(r'parameter\s+name="([\w-]+)"(?:\s+string="(true|false)")?\s*>(.*?)<[^<>]*?/[^<>]*?parameter\s*>', re.S)
_REPLY_FIELD = re.compile(r'"reply"\s*:\s*"((?:[^"\\]|\\.)*)"', re.S)
DSML_DEFAULT_REPLY = "收到，计划已经放到面板上了，请您过目。"
ACTIONS_ONLY_REPLY = "收到，照办。"
_ACTION_LIST = re.compile(r'\[\s*\{.*?"type".*\}\s*\]', re.S)


def _recover(raw: str):
    """模型没按 JSON 输出时尽量救回来：
    1) DeepSeek 偶尔把动作写成它自己的函数调用格式（<｜DSML｜invoke name="campaign"> <｜DSML｜parameter ...>），转成 actions；
    2) JSON 被 max_tokens 截断时，至少把 reply 抠出来（动作丢了，后面的 needs_plan_fix 会让模型补）。
    救不回来返回 None。"""
    text = raw or ""
    if "invoke" in text and ("DSML" in text or "\uff5c" in text):
        acts = []
        for name, body in _DSML_INVOKE.findall(text):
            a = {"type": name}
            for k, is_str, v in _DSML_PARAM.findall(body):
                v = v.strip()
                if is_str == "false":
                    try:
                        v = json.loads(v)
                    except ValueError:
                        continue
                a[k] = v
            acts.append(a)
        if acts:
            head = localize.clean_dsml(text.split("<", 1)[0])
            return {"reply": head or DSML_DEFAULT_REPLY, "actions": acts}
        # DSML-ish output but no usable action (e.g. the malformed
        # `invoke name="buy" string="false">true</...parameter>` variant):
        # never show the raw tags, keep the prose before them if any.
        clean = localize.clean_dsml(text)
        return {"reply": clean or DSML_DEFAULT_REPLY, "actions": []}
    # 3) 只输出了动作数组（例如 `[{"type": "campaign_stop", "campaign": 1}] </actions>`），没有 reply
    m = _ACTION_LIST.search(text)
    if m:
        try:
            acts = json.loads(m.group(0))
        except ValueError:
            acts = None
        if isinstance(acts, list) and acts and all(isinstance(x, dict) and x.get("type") for x in acts):
            head = re.sub(r"<[^>]*>", "", text[:m.start()]).strip()
            return {"reply": head or ACTIONS_ONLY_REPLY, "actions": acts}
    m = _REPLY_FIELD.search(text)
    if m:
        try:
            reply = json.loads('"' + m.group(1) + '"')
        except ValueError:
            reply = m.group(1)
        return {"reply": reply, "actions": []}
    return None


EN_DIRECTIVE = (
    "\n\n【语言 / LANGUAGE】玩家玩的是英文版游戏，可能用英文打字。"
    "The player plays the English version of the game. Although these instructions are written in Chinese, "
    "write \"reply\" and every other text the player will read (notes, summaries, rules you record, "
    "names you invent for fleets or stations) in natural English. "
    "Keep the JSON structure, keys, \"type\" values and all ids exactly as specified above. "
    "Names of ships, stations, sectors, factions and wares must be copied exactly as they appear in the data; "
    "if a name contains Chinese characters, do not put those characters in the English reply — use its idcode "
    "or a short English description (for example, \"the M freighter NXF-950\") instead. "
    "Never output tool-call markup such as DSML; return one JSON object only."
)


class Engine:
    def __init__(self, cfg: dict, llm, memory: MemoryStore, log=print, usage_path=None):
        self.cfg = cfg
        self.llm = llm
        self.memory = memory
        self.log = log
        # token 用量记账（2026-11-03）：每次请求一行写进 usage_path（CSV），管道服务窗口里也打印
        self.usage_path = usage_path
        self.usage_total = {"calls": 0, "in": 0, "hit": 0, "out": 0, "think": 0}
        # 回复发出之后再做的事（例如记忆摘要），避免拖慢回复、甚至让游戏端超时
        self._deferred = []

    def run_deferred(self) -> None:
        jobs, self._deferred = self._deferred, []
        for job in jobs:
            try:
                job()
            except Exception:
                self.log(traceback.format_exc())

    # ---- 调用模型（统一记账） ----
    def _think(self, kind: str) -> bool:
        th = self.cfg.get("thinking")
        if isinstance(th, dict):
            return bool(th.get(kind, True))
        return True if th is None else bool(th)

    def _fast_tokens(self) -> int:
        try:
            return int(self.cfg.get("fast_max_tokens") or 6000)
        except (TypeError, ValueError):
            return 6000

    def _ask(self, label: str, messages, **kw) -> str:
        messages = self._localize(messages)
        self._dump_prompt(label, messages)
        try:
            return self.llm.chat(messages, **kw)
        finally:
            self._record_usage(label, kw)

    def _dump_prompt(self, label: str, messages) -> None:
        """把最近一次发给模型的完整提示词存成 last_prompt.txt（覆盖），排查“为什么这么多 token”用。不含 API Key。"""
        if not self.usage_path:
            return
        try:
            from pathlib import Path
            parts = [f"=== {label}  {time.strftime('%Y-%m-%d %H:%M:%S')} ==="]
            for m in messages or []:
                c = str(m.get("content") or "")
                parts.append(f"\n----- {m.get('role')}（{len(c)} 字）-----\n{c}")
            Path(self.usage_path).with_name("last_prompt.txt").write_text("\n".join(parts), encoding="utf-8")
        except Exception as e:
            self.log(f"[token] 写 last_prompt.txt 失败: {e}")

    def _record_usage(self, label: str, kw: dict) -> None:
        u = usage_numbers(getattr(self.llm, "last_usage", None))
        if not u:
            return
        t = self.usage_total
        t["calls"] += 1
        for k in ("in", "hit", "out", "think"):
            t[k] += u[k]
        think = "关" if kw.get("thinking") is False else "开"
        self.log(f"[token] {label}（思考{think}）：输入 {u['in']}（缓存命中 {u['hit']}），输出 {u['out']}（其中思考 {u['think']}）"
                 f" | 本次启动累计 {t['calls']} 次：输入 {t['in']}（命中 {t['hit']}），输出 {t['out']}（思考 {t['think']}）")
        if self.usage_path:
            try:
                from pathlib import Path
                path = Path(self.usage_path)
                new = not path.exists()
                with open(path, "a", encoding="utf-8-sig" if new else "utf-8") as f:
                    if new:
                        f.write("时间,用途,思考,输入,缓存命中,输出,其中思考\n")
                    f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')},{label},{think},{u['in']},{u['hit']},{u['out']},{u['think']}\n")
            except Exception as e:  # 记账失败不影响对话
                self.log(f"[token] 写用量文件失败: {e}")

    # ---- 对外入口 ----
    def handle_raw(self, raw: str) -> str:
        try:
            req = json.loads(raw)
            if not isinstance(req, dict):
                raise ValueError("请求不是 JSON 对象")
        except ValueError as e:
            return self._out({"type": "error", "message": f"无法解析请求: {e}"})
        try:
            resp = self.handle(req)
        except Exception as e:  # 兜底，绝不让桥接程序崩掉
            self.log(traceback.format_exc())
            resp = {"type": "error", "message": f"内部错误: {e}"}
        resp.setdefault("id", req.get("id"))
        return self._fit(resp)

    def _fit(self, resp: dict) -> str:
        """保证整条回复不超过 MAX_RESPONSE_BYTES；超了就截短台词。"""
        resp = localize.clean_response(resp)
        if getattr(self, "lang", "zh") == "en":
            resp = localize.localize_response(resp)
        out = self._out(resp)
        # 先丢掉可有可无的“上次通话”和提示，再考虑截短台词
        for k in ("history", "notes"):
            if len(out.encode("utf-8")) > MAX_RESPONSE_BYTES and resp.get(k):
                resp.pop(k)
                out = self._out(resp)
        while len(out.encode("utf-8")) > MAX_RESPONSE_BYTES and resp.get("reply"):
            resp["reply"] = resp["reply"][: max(0, len(resp["reply"]) * 3 // 4 - 1)] + "……"
            out = self._out(resp)
        if len(out.encode("utf-8")) > MAX_RESPONSE_BYTES:
            out = self._out({"type": "error", "id": resp.get("id"), "message": "回复过长"})
        return out

    def _localize(self, messages):
        """英文版游戏（请求里 lang=en，来自 t 文件的语言标记）：提示词还是中文，在系统提示词最后加一段，
        要求所有给玩家看的文字用英文。加在最后，不影响前面固定内容命中缓存。"""
        if getattr(self, "lang", "zh") != "en" or not messages:
            return messages
        out = [dict(m) for m in messages]
        for m in out:
            if m.get("role") == "system":
                m["content"] = (m.get("content") or "") + EN_DIRECTIVE
                return out
        out.insert(0, {"role": "system", "content": EN_DIRECTIVE.strip()})
        return out

    def handle(self, req: dict) -> dict:
        self.lang = "en" if req.get("lang") == "en" else "zh"
        t = req.get("type")
        if t == "ping":
            return {"type": "pong", "version": __version__}
        if t in ("chat", "greet"):
            return self._chat(req, greet=(t == "greet"))
        if t == "event":
            if governor.is_gov_event(req.get("event")):
                return self._governor(req)
            return self._chat(req, greet=False, event=req.get("event") or {})
        return {"type": "error", "message": f"未知请求类型: {t}"}

    @staticmethod
    def _out(obj) -> str:
        return json.dumps(obj, ensure_ascii=False)

    # ---- 对话 ----
    def _chat(self, req: dict, greet: bool, event=None) -> dict:
        npc = req.get("npc") or {}
        speaker = npc.get("name") or "未知"
        faction = npc.get("faction", "")

        silent = prompts.silent_reply(faction, npc.get("faction_name", ""))
        if silent:
            return {"type": "reply", "speaker": speaker, "reply": silent, "actions": []}

        save_id = str(req.get("save_id") or "default")
        npc_id = str(npc.get("id") or speaker)
        mem = self.memory.load(save_id, npc_id)
        # 新接通（打招呼 / NPC 来电）时，把上次通话的最后几句发给面板
        history = self._history(mem) if (greet or event is not None) else []

        if event is not None:
            user_text = prompts.event_user_text(event)
        else:
            user_text = GREET_TEXT if greet else str(req.get("text", "")).strip()
        if not user_text:
            return {"type": "error", "message": "空消息"}

        # 玩家自己的部下：汇报、接受命令；不走好感/名声那一套
        is_sub = subordinate.is_subordinate(req)
        if is_sub:
            faction = ""
            # 可发现性（P0-5）：问“你能做什么/帮助”直接给固定的能力清单，不花 token、在线离线一致
            if event is None and subordinate.is_help_query(req.get("text")):
                return {"type": "reply", "speaker": speaker, "reply": subordinate.capabilities_text(), "actions": []}

        # 势力内的传闻与名声（只用来写提示词，不改动原始请求里的字段）
        sector = str(npc.get("sector") or "")
        deeds = reputation.load(self.memory, save_id, faction) if faction else []
        req = dict(req)
        if is_sub:
            # 情报（M22）：最近一次行情存在部下的记忆里，跑单计划和后续问答都用它
            st0 = mem.setdefault("state", {})
            if event is not None and event.get("kind") == "market_data":
                st0["market"] = dict(event, t=req.get("game_time"))
            mk = st0.get("market")
            if isinstance(mk, dict):
                try:
                    mk = dict(mk, age_min=max(0.0, (float(req.get("game_time") or 0) - float(mk.get("t") or 0)) / 60))
                except (TypeError, ValueError):
                    mk = dict(mk)
                req["_market"] = mk
        req["_rumors"] = reputation.rumors_for(deeds, npc_id, sector, req.get("game_time"))
        req["_fame"] = reputation.fame_label(deeds)

        # 和总督本人通话（M24，role=governor）：额外知道自己的工作记录和长期指示，可以改规矩、开关自动管理
        is_gov = is_sub and governor.is_governor(req)
        gov_mem = self.memory.load(save_id, governor.GOV_NPC_ID) if is_gov else None
        sysprompt = None
        if is_sub:
            # 打招呼、来电汇报（行情结果除外）不能下计划，用不上整份资产清单
            light = greet or (event is not None and event.get("kind") != "market_data")
            sysprompt = subordinate.build_system_prompt(req, mem, light=light)
            if is_gov:
                sysprompt += "\n\n" + governor.chat_section(req, gov_mem)
        messages = prompts.build_messages(req, mem, user_text, sysprompt)
        parsed = None
        # 第一次用 JSON 模式、给足 token；如果返回空内容（多半是思考把 token 用光），第二次关掉思考模式、
        # 也不用 JSON 模式再试（提示词本身要求输出 JSON，_extract_json 也能从普通文本里抠出来）。
        # 2026-11-03 省 token：只有玩家亲自和部下/总督商量时才开思考（见 config 的 thinking）
        if greet or event is not None:
            think_kind, label = "event", ("打招呼" if greet else f"事件:{event.get('kind', '')}")
        elif is_sub:
            think_kind, label = "chat_subordinate", ("总督对话" if is_gov else "部下对话")
        else:
            think_kind, label = "chat_npc", "NPC对话"
        fast = self._fast_tokens()
        # 2026-11-11：对话请求第一次**不用** JSON 模式。token_usage.csv 显示带着通话记录的请求用 JSON 模式时
        # DeepSeek 十次有七八次返回空内容（管道窗口：“模型返回空内容（finish_reason=stop，思考过程 120 字）”），
        # 然后不用 JSON 模式重试才成功——等于每句话把几万字的提示词发两遍。提示词本身要求输出 JSON，
        # _extract_json / _recover 也能从普通文本里抠出来，所以顺序倒过来：先不用 JSON 模式，空了再用它重试。
        if self._think(think_kind):
            chat_tries = ({"json_mode": False, "timeout": 60},
                          {"json_mode": True, "thinking": False, "max_tokens": fast, "timeout": 40})
        else:
            chat_tries = ({"json_mode": False, "thinking": False, "max_tokens": fast, "timeout": 40},
                          {"json_mode": True, "thinking": False, "max_tokens": fast, "timeout": 40})
        for attempt, kw in enumerate(chat_tries, 1):
            try:
                raw = self._ask(label if attempt == 1 else label + "(重试)", messages, **kw)
            except LLMEmpty as e:
                self.log(f"[llm] 第 {attempt} 次请求：{e}")
                continue
            except Exception as e:
                return {"type": "error", "message": f"AI 请求失败: {e}"}
            parsed = _extract_json(raw)
            if not isinstance(parsed, dict) or "reply" not in parsed and "actions" not in parsed:
                parsed = _recover(raw)
                if parsed is not None:
                    self.log(f"[llm] 没按 JSON 输出，已救回：{str(parsed)[:200]}")
            if not isinstance(parsed, dict):
                # 没按格式输出时，把原文当台词，不执行任何动作
                parsed = {"reply": (raw or "").strip(), "actions": []}
            if str(parsed.get("reply") or "").strip():
                break
            self.log(f"[llm] 第 {attempt} 次请求：台词为空，原文: {(raw or '')[:200]}")
            parsed = None
        if parsed is None:
            # 不写记忆：空回复留在记忆里会污染之后的上下文
            return {"type": "error", "message": "对方没有回应（模型连续两次返回空内容），请再说一次。"}
        # 部下说了“请点执行”却忘了给出计划动作：带着提示让模型补一次
        if is_sub and not greet and (event is None or event.get("kind") == "market_data") and subordinate.needs_plan_fix(parsed, req):
            self.log(f"[plan] {speaker} 提到执行计划但没给动作，重试一次")
            retry = messages + [{"role": "assistant", "content": json.dumps(parsed, ensure_ascii=False)},
                                {"role": "user", "content": subordinate.FIX_PLAN_TEXT}]
            try:
                fixed = _extract_json(self._ask("补计划", retry, json_mode=True, thinking=False, max_tokens=fast, timeout=30))
            except Exception as e:  # 补救失败就用原来的回复
                fixed = None
                self.log(f"[plan] 重试失败: {e}")
            if isinstance(fixed, dict) and str(fixed.get("reply") or "").strip():
                parsed = fixed
        # 指挥官下了命令，部下却只说话、一个动作都没给（2026-11-11，见 subordinate.needs_order_fix）：补一次。
        # 只有补出了动作才换成新的回复；补不出来（确实不是命令）就保留原来的。
        elif (is_sub and not greet and event is None and subordinate.needs_order_fix(parsed, user_text)
              and not (is_gov and governor.needs_policy_fix(parsed, user_text))):
            self.log(f"[plan] 指挥官像是下了命令，{speaker} 没给动作，补一次")
            retry = messages + [{"role": "assistant", "content": json.dumps(parsed, ensure_ascii=False)},
                                {"role": "user", "content": subordinate.ORDER_FIX_TEXT}]
            try:
                fixed = _extract_json(self._ask("补命令", retry, json_mode=True, thinking=False, max_tokens=fast, timeout=30))
            except Exception as e:
                fixed = None
                self.log(f"[plan] 补命令失败: {e}")
            if isinstance(fixed, dict) and str(fixed.get("reply") or "").strip() and subordinate.has_plan_actions(fixed):
                parsed = fixed
        # 总督嘴上答应“规矩记下了”却没给 gov_policy（2026-11-02 实测：一千万以下自己决定的规矩没存上）：补一次，
        # 还不给就把指挥官的原话记成规矩
        if is_gov and not greet and event is None and governor.needs_policy_fix(parsed, user_text):
            self.log(f"[gov] {speaker} 答应记规矩但没给 gov_policy，重试一次")
            retry = messages + [{"role": "assistant", "content": json.dumps(parsed, ensure_ascii=False)},
                                {"role": "user", "content": governor.FIX_POLICY_TEXT}]
            try:
                fixed = _extract_json(self._ask("补规矩", retry, json_mode=True, thinking=False, max_tokens=fast, timeout=30))
            except Exception as e:
                fixed = None
                self.log(f"[gov] 重试失败: {e}")
            if isinstance(fixed, dict) and str(fixed.get("reply") or "").strip() and not governor.needs_policy_fix(fixed, user_text):
                parsed = fixed
            else:
                acts0 = parsed.get("actions") if isinstance(parsed.get("actions"), list) else []
                parsed = dict(parsed, actions=acts0 + [{"type": "gov_policy", "op": "add", "text": user_text[:100]}])
        reply = str(parsed.get("reply", "")).strip()[:MAX_REPLY_CHARS]

        gov_acts, gov_notes = [], []
        if is_sub:
            raw_acts = parsed.get("actions", [])
            if is_gov:
                raw_acts, gacts = governor.split_chat_actions(raw_acts)
                for g in gacts:
                    if g.get("type") == "gov_policy" and not greet:
                        msg = governor.apply_policy(gov_mem, g)
                        if msg:
                            gov_notes.append(msg)
                            governor.add_log(gov_mem, req.get("game_time"), "（指挥官指示）" + msg)
                    elif g.get("type") == "gov_set" and not greet:
                        v = governor.validate_set(g)
                        if v:
                            gov_acts.append(v)
                if gov_notes:
                    self.memory.save(save_id, governor.GOV_NPC_ID, gov_mem)
            fac_ledger = []
            npc_ledger = mem.get("ledger", [])
            acts, notes = subordinate.validate(raw_acts, req,
                                               allow_plan=(not greet and (event is None or event.get("kind") == "market_data")))
            if event is not None:
                # 行情结果的回复里不能再查一次，否则会无限循环
                acts = [x for x in acts if x.get("type") != "market_query"]
        else:
            fac_ledger = self.memory.load_faction_ledger(save_id, faction)
            acts, npc_ledger, fac_ledger, notes = actions.validate(
                parsed.get("actions", []), req, mem.get("ledger", []), fac_ledger, self.cfg["limits"])
        acts = gov_acts + acts
        for n in notes:
            self.log(f"[actions] {speaker}: {n}")

        # 记住动作造成的持续状态（未付的索款、敌对、护送），写进以后的提示词
        st = mem.setdefault("state", {})
        if event is not None and event.get("kind") == "player_paid":
            st.pop("pending_demand", None)
            # 外交交易付款后才记限额（拒付的报价不占次数）
            paid_deal = st.pop("pending_deal", None)
            le = diplomacy.ledger_entry(paid_deal, float(req.get("game_time") or 0)) if isinstance(paid_deal, dict) else None
            if le and le[0] == "faction" and not is_sub:
                fac_ledger.append(le[1])
            elif le and le[0] == "npc":
                npc_ledger.append(le[1])
        for a in acts:
            if a["type"] == "demand_payment":
                st["pending_demand"] = {"amount": a["amount"], "reason": a["reason"]}
            elif a["type"] == "offer_deal":
                st["pending_deal"] = {k: a[k] for k in ("deal", "price", "title") if k in a}
            elif a["type"] == "attack_player":
                st["hostile"] = True
            elif a["type"] == "cease_fire":
                st.pop("hostile", None)
            elif a["type"] == "follow_player":
                try:
                    st["following_until"] = float(req.get("game_time") or 0) + a["seconds"]
                except (TypeError, ValueError):
                    pass

        # 写记忆（打招呼/事件的系统提示不存，只存 NPC 说的话；事件另记一笔）
        if event is not None:
            prompts.remember_event(mem, event, req.get("game_time"))
        elif not greet:
            mem["turns"].append({"role": "user", "content": user_text})
        mem["turns"].append({"role": "assistant", "content": reply})
        mem["ledger"] = npc_ledger
        self.memory.save(save_id, npc_id, mem)
        if len(mem["turns"]) > int(self.cfg.get("memory_max_messages", 20)):
            def compress():
                m = self.memory.load(save_id, npc_id)
                self._maybe_compress(m, speaker)
                self.memory.save(save_id, npc_id, m)
            self._deferred.append(compress)
        if faction:
            self.memory.save_faction_ledger(save_id, faction, fac_ledger)

        # 记事迹：游戏事件 + 模型认为值得传开的对话内容
        if faction:
            gt = req.get("game_time")
            if event is not None:
                d = reputation.deed_from_event(event, npc)
                if d:
                    reputation.add_deed(self.memory, save_id, faction, d[0], d[1], speaker, npc_id, sector, gt)
            rumor = parsed.get("rumor")
            if isinstance(rumor, dict) and str(rumor.get("text") or "").strip():
                reputation.add_deed(self.memory, save_id, faction, rumor.get("text"), rumor.get("sentiment"),
                                    speaker, npc_id, sector, gt)
                self.log(f"[rumor] {speaker}: {rumor.get('text')} ({rumor.get('sentiment')})")
            deeds = reputation.load(self.memory, save_id, faction)

        out = {"type": "reply", "speaker": speaker, "reply": reply, "actions": acts}
        # P1-10a 多人会议：把“名字：台词”拆成多行，面板按说话人逐行显示
        if is_sub and isinstance(req.get("meeting"), dict):
            ml = subordinate.meeting_lines(reply)
            pname = str((req.get("player") or {}).get("name") or "")
            ml = [x for x in ml if x.get("speaker") not in ("玩家", "指挥官", pname)]
            if ml:
                out["lines"] = ml
        # 部下的计划/命令被拦下时，把原因带回游戏显示在面板上（不然只有管道服务窗口里看得到）
        if is_sub and (notes or gov_notes):
            out["notes"] = [str(n)[:60] for n in (gov_notes + notes)[:3]]
        elif notes:
            # 普通 NPC：只把交易被拦下的原因带回面板（例如许可证条件不够），其他限额提示不打扰玩家
            deal_notes = [str(n)[:60] for n in notes if str(n).startswith("交易：")]
            if deal_notes:
                out["notes"] = deal_notes[:3]
        fame = reputation.fame_label(deeds)
        if fame:
            out["fame"] = fame
        if history:
            out["history"] = history
        return out

    # ---- 总督（M24）：游戏端定期发来巡视结果，模型决定、游戏端自动执行 ----
    def _governor(self, req: dict) -> dict:
        ev = req.get("event") or {}
        kind = str(ev.get("kind") or "")
        npc = req.get("npc") or {}
        speaker = npc.get("name") or "总督"
        save_id = str(req.get("save_id") or "default")
        mem = self.memory.load(save_id, governor.GOV_NPC_ID)
        st = mem.setdefault("state", {})
        gt = req.get("game_time")
        # 2026-11-03 省 token：巡视什么问题都没有时，每 governor_idle_every 次才真正问一次模型（那一次总督会考虑扩张）
        if governor.is_idle_tick(ev):
            try:
                every = max(1, int(self.cfg.get("governor_idle_every") or 1))
            except (TypeError, ValueError):
                every = 1
            n = int(st.get("idle_ticks") or 0) + 1
            if n < every:
                st["idle_ticks"] = n
                self.memory.save(save_id, governor.GOV_NPC_ID, mem)
                self.log(f"[gov] 巡视没有发现问题，跳过这次模型调用（{n}/{every}）")
                return {"type": "reply", "gov": True, "speaker": speaker, "reply": governor.IDLE_REPLY,
                        "actions": [], "report": False}
        st["idle_ticks"] = 0
        req = dict(req)
        if kind == "governor_market":
            st["market"] = dict(ev, t=gt)
        mk = st.get("market")
        if isinstance(mk, dict):
            try:
                mk = dict(mk, age_min=max(0.0, (float(gt or 0) - float(mk.get("t") or 0)) / 60))
            except (TypeError, ValueError):
                mk = dict(mk)
            req["_market"] = mk
        messages = [{"role": "system", "content": governor.build_prompt(req, mem)},
                    {"role": "user", "content": governor.event_text(ev)}]
        parsed = None
        # 总督的提示词长、要通盘考虑：思考模式会把 max_tokens 用光、正文为空（2026-11-02 日志：连续两次空内容）。
        # 第一次给足 token；还是空就关掉思考模式再来一次。两次加起来要在游戏端 90 秒的等待之内。
        fast = self._fast_tokens()
        if self._think("governor"):
            tries = ({"max_tokens": max(GOV_MAX_TOKENS, int(self.cfg.get("max_tokens") or 0)), "timeout": 70},
                     {"max_tokens": fast, "timeout": 50, "thinking": False})
        else:
            tries = ({"max_tokens": fast, "timeout": 50, "thinking": False},
                     {"max_tokens": fast, "timeout": 50, "thinking": False})
        last_err = None
        for attempt, kw in enumerate(tries, 1):
            try:
                raw = self._ask(f"总督:{kind}" + ("" if attempt == 1 else "(重试)"), messages, json_mode=True, **kw)
            except LLMEmpty as e:
                last_err = e
                self.log(f"[gov] 第 {attempt} 次请求：{e}")
                continue
            except Exception as e:
                last_err = e
                self.log(f"[gov] 第 {attempt} 次请求失败：{e}")
                continue
            parsed = _extract_json(raw)
            if not isinstance(parsed, dict) or ("reply" not in parsed and "actions" not in parsed):
                parsed = _recover(raw)
            if isinstance(parsed, dict):
                break
        if not isinstance(parsed, dict):
            return {"type": "error", "gov": True, "message": f"总督没有给出决定（{str(last_err or '模型返回空内容')[:120]}）"}
        # 自动执行关着时只是借校验整理建议，不能把它们记成“刚做过”（否则重新打开后 20 分钟内被去重挡掉）
        vmem = copy.deepcopy(mem) if governor.auto_off(ev) else mem
        acts, notes = governor.validate(parsed.get("actions", []), req, vmem, allow_market=(kind != "governor_market"))
        for n in notes:
            self.log(f"[gov] {n}")
        reply = str(parsed.get("reply") or "").strip()[:MAX_REPLY_CHARS]
        did = governor.summarize_actions(acts, self.lang)
        # 2026-11-10 用户：总督说转了运营资金其实没转 → 汇报里提到拨款、实际没有拨款动作时，接一句更正
        fix = ""
        if not governor.auto_off(ev):
            fix = governor.funding_correction(parsed.get("actions"), acts, notes, reply, self.lang)
            fix = (fix + " " if fix else "") + governor.build_correction(parsed.get("actions"), acts, notes, reply, self.lang)
            fix = fix.strip()
        if fix:
            reply = (reply + " " if reply else "") + fix
            parsed["report"] = True
            self.log(f"[gov] 汇报和实际不符，已更正：{fix}")
        if governor.auto_off(ev):
            # 2026-11-06 自动执行关着：动作一律不发给游戏；模型要是还是给了动作，就把它们当建议写进汇报
            hint = "建议" if self.lang != "en" else "Suggested"
            if did and hint not in reply:
                reply = (reply + " " if reply else "") + (f"（建议：{did}）" if self.lang != "en" else f" (Suggested: {did})")
            report = bool(did) or prompts._yes(parsed.get("report"))
            acts = []
            if report:
                prefix = "（只提建议，没有执行）" if self.lang != "en" else " (advice only, nothing executed) "
                governor.add_log(mem, gt, prefix + (reply or ""))
            self.memory.save(save_id, governor.GOV_NPC_ID, mem)
            out = {"type": "reply", "gov": True, "speaker": speaker,
                   "reply": reply or ("（巡视完毕）" if self.lang != "en" else "Patrol complete."),
                   "actions": [], "report": report, "advise": True}
            if notes:
                out["notes"] = [str(n)[:60] for n in notes[:3]]
            return out
        report = bool(acts) or prompts._yes(parsed.get("report"))
        if acts or report:
            no_report = "（无汇报）" if self.lang != "en" else "No report."
            suffix = ((f"〔{did}〕" if self.lang != "en" else f" [{did}]") if did else "")
            governor.add_log(mem, gt, (reply or no_report) + suffix)
        self.memory.save(save_id, governor.GOV_NPC_ID, mem)
        out = {"type": "reply", "gov": True, "speaker": speaker,
               "reply": reply or ("（巡视完毕）" if self.lang != "en" else "Patrol complete."),
               "actions": acts, "report": report}
        if notes:
            out["notes"] = [str(n)[:60] for n in notes[:3]]
        return out

    @staticmethod
    def _history(mem: dict) -> list:
        out = []
        for t in (mem.get("turns") or [])[-HISTORY_TURNS:]:
            if not isinstance(t, dict):
                continue
            text = str(t.get("content") or "").strip()
            if not text or text.startswith("（"):  # 系统提示（打招呼/事件说明）不显示
                continue
            if len(text) > HISTORY_CHARS:
                text = text[:HISTORY_CHARS] + "……"
            out.append({"who": "player" if t.get("role") == "user" else "npc", "text": text})
        return out

    def _maybe_compress(self, mem: dict, speaker: str) -> None:
        limit = int(self.cfg.get("memory_max_messages", 20))
        turns = mem["turns"]
        if len(turns) <= limit:
            return
        # 压缩最早的一半，保留后一半原文
        cut = len(turns) - limit // 2
        old, keep = turns[:cut], turns[cut:]
        summary = mem.get("summary", "")
        try:
            raw = self._ask("记忆摘要", prompts.build_summary_messages(summary, old, speaker), json_mode=True,
                            thinking=False, max_tokens=1500)
            parsed = _extract_json(raw)
            if isinstance(parsed, dict) and parsed.get("summary"):
                summary = str(parsed["summary"])[:600]
        except Exception as e:
            self.log(f"[memory] 摘要失败，直接丢弃旧对话: {e}")
        mem["summary"] = summary
        mem["turns"] = keep
