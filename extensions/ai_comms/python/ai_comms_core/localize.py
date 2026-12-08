"""English player-facing text for things Python generates itself.

The LLM is told to answer in English, but validation notes and error
messages are produced by Python, not by the model.  This module maps the
common Chinese strings to English so an English player never sees Chinese
in the panel or chat window.  Unknown notes fall back to a generic English
sentence; unknown errors are passed through unchanged.

Keep this table in sync with subordinate.py / actions.py / governor.py /
diplomacy.py when new notes are added.
"""
import re

CJK = re.compile(r"[\u4e00-\u9fff]")
CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")


def clean_dsml(text: str) -> str:
    """Remove raw DSML tool-call tags/fragments from a reply.

    Some DeepSeek responses use a malformed variant such as
    ``<?DSML?> invoke name="buy" string="false">true</<?DSML?> parameter>``
    which must never reach the panel.
    """
    s = str(text or "")
    # Drop whole lines that are part of the tool-call syntax.
    kept = []
    for line in s.splitlines():
        low = line.lower()
        if "dsml" in low or low.strip().startswith("</") or low.strip().startswith("<?dsml"):
            continue
        kept.append(line)
    s = "\n".join(kept)
    # Remove any remaining XML-like tags and collapse blank lines.
    s = re.sub(r"<[^>]*>", "", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


# English UI font has no glyphs for many typographic characters.  The model and
# our own English strings may use curly quotes/dashes, so normalize them to
# plain ASCII before anything reaches the X4 message ticker.
_ASCII_MAP = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "-", "\u2026": "...", "\u2022": "-",
    "\u00b7": "-", "\u00d7": "x", "\uff05": "%", "\u2192": "->",
    "\u300c": '"', "\u300d": '"', "\uff08": "(", "\uff09": ")",
    "\uff1a": ": ", "\u3001": ", ", "\uff1b": "; ", "\u3000": " ",
    "\uff0c": ", ", "\u3002": ".", "\uff01": "!", "\uff1f": "?",
    "\u3010": "[", "\u3011": "]", "\u3014": "[", "\u3015": "]",
    "\uff5e": "~", "\uff5b": "{", "\uff5d": "}", "\uff0f": "/",
})


def ascii_en(text) -> str:
    """Normalize English UI text to ASCII so the ticker font can render it."""
    s = str(text or "")
    # A Chinese ship/ware name copied from the game data would render as ?????.
    # Keep a readable placeholder instead; the English directive asks the model
    # to use the idcode or an English description.
    s = CJK_RUN.sub("[name]", s)
    return s.translate(_ASCII_MAP)


def has_cjk(text) -> bool:
    return bool(CJK.search(str(text or "")))


_TASK_EN = {
    "trade": "trade", "mine": "mining", "repair": "repair", "refit": "refit",
    "resupply": "resupply", "scout": "scout", "patrol": "patrol",
    "escort": "escort", "follow": "follow", "attack": "attack",
    "dock": "dock", "hold": "hold", "goto": "travel",
    "station_trade": "station trade", "station_mine": "station mining",
    "capture": "capture", "sell_ship": "sell ship", "transfer_crew": "crew transfer",
    "trade_route": "long-term trade route", "meeting": "meeting",
    "meeting_end": "end meeting", "market_query": "market query",
    "buy_blueprint": "buy blueprint", "build_station": "build station",
    "expand_station": "expand station", "staff_station": "assign manager",
    "fund_station": "fund station", "form_fleet": "form fleet",
    "campaign": "campaign", "campaign_add": "reinforce campaign",
    "campaign_stop": "stop campaign", "end_conversation": "end conversation",
}


def _task(value) -> str:
    raw = str(value or "")
    return _TASK_EN.get(raw, raw)


def task_en(value) -> str:
    return _task(value)


def error_en(message: str) -> str:
    """Translate engine error messages shown in chat/panel."""
    s = str(message or "")
    m = re.match(r"^无法解析请求:\s*(.*)$", s)
    if m:
        return "Could not parse the request: " + m.group(1)
    m = re.match(r"^内部错误:\s*(.*)$", s)
    if m:
        return "Internal error: " + m.group(1)
    m = re.match(r"^未知请求类型:\s*(.*)$", s)
    if m:
        return "Unknown request type: " + m.group(1)
    m = re.match(r"^AI 请求失败:\s*(.*)$", s)
    if m:
        return "AI request failed: " + m.group(1)
    if s == "回复过长":
        return "The reply was too long; please try a shorter message."
    if s == "空消息":
        return "Please enter a message."
    if s.startswith("对方没有回应"):
        return ("The other side did not respond (the model returned empty content twice); "
                "please try again.")
    if s.startswith("总督没有给出决定"):
        return "The governor did not reach a decision; please try again."
    if s == "模型返回空内容":
        return "The model returned an empty reply; please try again."
    return s


def _deal_en(note: str) -> str:
    """Notes from diplomacy.validate_deal, usually prefixed with 交易：."""
    m = re.match(r"^未知交易\s+(.+)$", note)
    if m:
        return "Unknown deal: " + m.group(1) + "."
    if note == "这个势力不谈判":
        return "This faction does not negotiate."
    m = re.match(r"^普通船长无权谈\s+(.+)$", note)
    if m:
        return "An ordinary captain cannot negotiate " + m.group(1) + "."
    if note == "关系被锁定":
        return "Relations are locked by the story or war."
    if note == "敌对时要先停火":
        return "Make peace first while you are hostile."
    if note == "关系已经够好，钱买不来更多":
        return "Relations are already good enough; money cannot buy more."
    if note == "这个势力一小时内已经卖过一次好感":
        return "This faction already sold relation once in the last hour."
    if note == "你们并不敌对，用不着停火":
        return "You are not hostile; no ceasefire is needed."
    m = re.match(r"^没有许可证\s+(.+)$", note)
    if m:
        return "No licence " + m.group(1) + " is available."
    m = re.match(r"^玩家已经有\s+(.+)$", note)
    if m:
        return "The player already has " + m.group(1) + "."
    m = re.match(r"^玩家还不够格买\s+(.+?)（", note)
    if m:
        return "The player is not eligible to buy " + m.group(1) + "."
    m = re.match(r"^(.+?)\s+没有标价$", note)
    if m:
        return m.group(1) + " has no listed price."
    if note == "只有战斗飞船能受雇护航":
        return "Only combat ships can be hired as escorts."
    if note == "敌对势力的船不会受雇":
        return "Hostile ships will not take the job."
    if note == "这艘船一小时内已经受雇过":
        return "This ship was already hired in the last hour."
    return ""


def note_en(note: str) -> str:
    """Translate one validation note; unknown notes get a generic English line."""
    s = str(note or "")
    if not has_cjk(s):
        return s

    if s.startswith("交易："):
        inner = _deal_en(s[3:])
        if inner:
            return inner
        return "Trade: the offer was adjusted. Review the plan."

    m = re.match(r"^“(.*)”不在可买清单里", s)
    if m:
        return m.group(1) + " is not in the purchasable list (only module blueprints you do not own yet)."
    m = re.match(r"^“(.*)”需要许可证（(.*)），先办许可证再买", s)
    if m:
        return m.group(1) + " requires a licence (" + m.group(2) + "); obtain it before buying."
    if s == "一次最多买 5 张蓝图，多的先不买":
        return "At most 5 blueprints per request; the extras were skipped."
    if s == "只有总督能召集/结束会议":
        return "Only the governor can call or end a meeting."
    if s == "打招呼/来电时不开会":
        return "No meetings during greetings or incoming calls."
    if s == "现在不在会议里，不用散会":
        return "You are not in a meeting; there is nothing to end."
    m = re.match(r"^打招呼/来电时不提交计划：(.+)$", s)
    if m:
        return "No plan is submitted during greetings or incoming calls: " + _task(m.group(1)) + "."
    if s == "一份计划只能夺一艘船":
        return "Only one capture per plan."
    if s == "一份计划只能卖一艘船":
        return "Only one ship sale per plan."
    if s == "一份计划只能调一次船员":
        return "Only one crew transfer per plan."
    if s == "一份计划只能设一条长期路线":
        return "Only one long-term route per plan."
    m = re.match(r"^部下不能执行\s+(.+)$", s)
    if m:
        return "A subordinate cannot perform " + _task(m.group(1)) + "."
    if s == "一次只执行一条命令":
        return "Only one order per request."
    if s == "空间站不能执行飞行命令":
        return "Stations cannot perform flight orders."
    m = re.match(r"^未知命令\s+(.+)$", s)
    if m:
        return "Unknown order: " + m.group(1) + "."
    if s == "goto 没有给星区":
        return "No sector was given for the travel order."
    m = re.match(r"^找不到星区\s+(.+)$", s)
    if m:
        return "Sector not found: " + m.group(1) + "."
    if s == "没有选中目标，不能攻击":
        return "No target is selected; cannot attack."
    if s == "不能攻击自己人":
        return "Cannot attack friendly ships."

    m = re.match(r"^未知动作\s+(.+)$", s)
    if m:
        return "Unknown action: " + m.group(1) + "."
    if s == "好感调整已达本时段上限":
        return "The relation-change limit for this period has been reached."
    if s == "给钱已达本时段上限":
        return "The payment limit for this period has been reached."
    m = re.match(r"^空间站不能执行\s+(.+)$", s)
    if m:
        return "A station cannot perform " + _task(m.group(1)) + "."
    if s == "只有空间站能委托送货":
        return "Only stations can offer delivery missions."
    m = re.match(r"^空间站不需要\s+(.+)$", s)
    if m:
        return "The station does not need " + m.group(1) + "."
    m = re.match(r"^委托报酬\s+(.+?)\s+低于货值的下限，抬到\s+(.+)$", s)
    if m:
        return "The mission reward " + m.group(1) + " was below the cargo-value floor; raised to " + m.group(2) + "."
    m = re.match(r"^未知任务类型\s+(.+)$", s)
    if m:
        return "Unknown mission type: " + m.group(1) + "."
    m = re.match(r"^货舱里没有\s+(.+)$", s)
    if m:
        return m.group(1) + " is not in the cargo hold."
    if s == "转让货物已达本时段上限":
        return "The cargo-transfer limit for this period has been reached."
    if s == "同时要求开火和停火，已忽略":
        return "Conflicting fire and cease-fire requests were ignored."

    m = re.match(r"^总督不做\s+(.+)$", s)
    if m:
        return "The governor does not perform " + _task(m.group(1)) + "."
    m = re.match(r"^作战计划\s+#(\d+)\s+已经结束$", s)
    if m:
        return "Campaign #" + m.group(1) + " has already ended."
    if s == "总督只清剿敌人，不主动开战":
        return "The governor only clears hostile forces and does not start wars."
    m = re.match(r"^同时在建的工程已达上限（(\d+)\s*项", s)
    if m:
        return ("The concurrent construction limit has been reached (" + m.group(1)
                + " projects, based on available funds); wait for completion.")
    if s == "这座站还在施工，先别扩建它":
        return "That station is still under construction; do not expand it yet."
    if s == "刚开过工，下一轮巡视再开新工程":
        return "Construction started recently; wait for the next review."
    m = re.match(r"^(.+?)\s+有经理、账户够用，不用拨款$", s)
    if m:
        return m.group(1) + " has a manager and sufficient funds; no transfer is needed."
    m = re.match(r"^(.+?)\s+的运营资金没有拨（还差约\s+(.+?)\s+Cr", s)
    if m:
        return ("Operating funds for " + m.group(1) + " were not transferred (short about "
                + m.group(2) + " Cr; no available funds).")
    m = re.match(r"^(.+?)\s+刚由指挥官亲自下过命令，总督 15 分钟内不调$", s)
    if m:
        return m.group(1) + " was recently ordered by the commander; the governor will not reassign it for 15 minutes."
    m = re.match(r"^(.+?)\s+归别人指挥，总督不调$", s)
    if m:
        return m.group(1) + " is under another commander; the governor will not reassign it."
    if s == "作战计划去掉了禁区星区":
        return "Sectors designated as no-go were removed from the campaign."
    m = re.match(r"^(.+?)\s+是指挥官定的禁区，不派船去$", s)
    if m:
        return m.group(1) + " is a commander-designated no-go sector; no ships will be sent there."
    m = re.match(r"^作战计划\s+#(\d+)\s+在禁区\s+(.+?)，停掉$", s)
    if m:
        return "Campaign #" + m.group(1) + " is in the no-go sector " + m.group(2) + " and was stopped."
    if s == "一次巡视最多订 6 艘船":
        return "At most 6 ships can be ordered per review."
    m = re.match(r"^(.+?)\s+的货还卖不出去，再(?:建|扩建)\s+(.+?)\s+没有意义", s)
    if m:
        return m.group(1) + " goods are not selling; building or expanding " + m.group(2) + " would not help. Find buyers first."
    m = re.match(r"^(.+?)\s+的新厂刚开工、还没投产，不再建第二座$", s)
    if m:
        return m.group(1) + " new factory just started and is not producing yet; no second one."
    if s == "这些船刚安排过，先等结果":
        return "Those ships were just assigned; wait for the results."
    m = re.match(r"^(.+?)\s+刚做过，先等结果$", s)
    if m:
        return _task(m.group(1)) + " was just done; wait for the results."

    return "Some requested actions were adjusted; review the plan before execution."


def reply_en(reply: str) -> str:
    """Translate Python-generated fallback/correction sentences (not model text)."""
    s = str(reply or "")
    exact = {
        "（巡视完毕）": "Patrol complete.",
        "（巡视完毕，一切正常）": "Patrol complete; all normal.",
        "（无汇报）": "No report.",
        "收到，计划已经放到面板上了，请您过目。": "Understood. The plan is in the panel for your review.",
        "收到，照办。": "Understood. Executing.",
    }
    if s in exact:
        return exact[s]
    return s


def localize_response(resp: dict) -> dict:
    """Apply English localization to a response just before JSON encoding."""
    if not isinstance(resp, dict):
        return resp
    out = dict(resp)
    if isinstance(out.get("message"), str):
        out["message"] = ascii_en(error_en(out["message"]))
    if isinstance(out.get("notes"), list):
        out["notes"] = [ascii_en(note_en(n)) for n in out["notes"]]
    if isinstance(out.get("reply"), str):
        out["reply"] = ascii_en(reply_en(out["reply"]))
    if out.get("speaker") in ("总督", "维克托"):
        out["speaker"] = "Governor" if out["speaker"] == "总督" else "Victor"
    elif isinstance(out.get("speaker"), str):
        out["speaker"] = ascii_en(out["speaker"])
    return out


def clean_response(resp: dict) -> dict:
    """Strip raw DSML from any response, regardless of language."""
    if not isinstance(resp, dict):
        return resp
    out = dict(resp)
    for key in ("reply", "message"):
        if isinstance(out.get(key), str):
            out[key] = clean_dsml(out[key])
    if isinstance(out.get("notes"), list):
        out["notes"] = [clean_dsml(n) for n in out["notes"]]
    return out
