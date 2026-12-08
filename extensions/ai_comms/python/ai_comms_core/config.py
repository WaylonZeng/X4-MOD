"""配置加载。

配置和记忆都放在用户目录下（默认 文档/X4_AI_Comms），不放在 Mod 文件夹里，
避免把 API Key 连同 Mod 一起分享出去。
可用环境变量 X4_AI_COMMS_HOME 改位置，DEEPSEEK_API_KEY 覆盖 Key。
"""
import json
import os
from pathlib import Path

MIN_MAX_TOKENS = 12000   # 2026-11-02 用户：DeepSeek 便宜，放开；思考模式会先用掉一大截 token，给少了正文就是空的

DEFAULTS = {
    "api_key": "",
    "base_url": "https://api.deepseek.com",
    "model": "deepseek-flash",
    "temperature": 1.0,
    "max_tokens": 12000,
    "timeout": 45,
    # 2026-11-03 省 token：哪些请求开思考模式。思考按输出计费、往往比正文长好几倍，是账单的大头。
    # 只在玩家亲自和部下/总督商量事情时开；普通 NPC 闲聊、来电汇报、总督自动巡视都关掉。
    # 觉得哪类变笨了，把对应的改成 true 即可（写在 文档/X4_AI_Comms/config.json 里）。
    "thinking": {
        "chat_subordinate": True,   # 玩家和自己的部下/总督通话（下命令、定计划）
        "chat_npc": False,          # 和普通 NPC 通话
        "event": False,             # 接通打招呼、NPC 来电、事件回执
        "governor": False,          # 总督自动巡视 / 遇袭处理 / 行情决策
    },
    # 不开思考时的输出上限（台词 + 几十艘船的计划也用不完）
    "fast_max_tokens": 6000,
    # 总督巡视时什么问题都没有：每隔几次才真正问一次模型（其余直接回“一切正常”，不花钱）。1 = 每次都问
    "governor_idle_every": 3,
    # 每个 NPC 保留多少条原文消息（玩家+NPC 各算一条），超出后压缩成摘要
    "memory_max_messages": 20,
    # 动作限额（按游戏时间窗口计算）
    "limits": {
        "window_seconds": 3600,
        "relation_ui_per_action": 1.0,
        "relation_ui_per_window": 3.0,
        "credits_per_action": 20000,
        "credits_per_window": 50000,
        # 索要钱款（过路费/赎金/报价）的单次上限
        "demand_max": 1000000,
        # 跟随护送的最长时间（分钟）
        "follow_max_minutes": 30,
        # 同一个 NPC 在时间窗口内最多转给玩家几次货物
        "give_ware_per_window": 1,
        # 委托任务：报酬上限、期限范围（分钟）、送货数量上限
        "mission_reward_max": 500000,
        "mission_minutes_min": 10,
        "mission_minutes_max": 120,
        "mission_amount_max": 5000,
        # 送货委托的报酬下限 = 货物均价总值 × 这个比例（货款另付，报酬是额外佣金）
        "mission_commission_min": 0.2,
    },
}


def home_dir() -> Path:
    env = os.environ.get("X4_AI_COMMS_HOME")
    if env:
        return Path(env)
    return Path.home() / "Documents" / "X4_AI_Comms"


def _merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: Path = None) -> dict:
    path = Path(path) if path else home_dir() / "config.json"
    cfg = dict(DEFAULTS)
    if path.exists():
        with open(path, "r", encoding="utf-8-sig") as f:
            cfg = _merge(DEFAULTS, json.load(f))
    # 游戏端读管道的超时是 150 秒（2026-11-02 从 90 秒放宽），几次重试加起来要比它短，否则回复会错位
    try:
        cfg["timeout"] = max(5, min(60, float(cfg.get("timeout", 45))))
    except (TypeError, ValueError):
        cfg["timeout"] = 45
    # 计划（几十艘船的编号）+ 台词很容易超过 500 token，被截断后 JSON 不完整、面板就不出按钮（2026-11-01）
    try:
        cfg["max_tokens"] = max(MIN_MAX_TOKENS, int(cfg.get("max_tokens") or 0))
    except (TypeError, ValueError):
        cfg["max_tokens"] = MIN_MAX_TOKENS
    th = dict(DEFAULTS["thinking"])
    if isinstance(cfg.get("thinking"), dict):
        th.update({k: bool(v) for k, v in cfg["thinking"].items()})
    elif isinstance(cfg.get("thinking"), bool):   # "thinking": true/false 一键全开/全关
        th = {k: cfg["thinking"] for k in th}
    cfg["thinking"] = th
    try:
        cfg["fast_max_tokens"] = max(2000, min(8000, int(cfg.get("fast_max_tokens") or 6000)))
    except (TypeError, ValueError):
        cfg["fast_max_tokens"] = 6000
    try:
        cfg["governor_idle_every"] = max(1, int(cfg.get("governor_idle_every") or 1))
    except (TypeError, ValueError):
        cfg["governor_idle_every"] = 3
    env_key = os.environ.get("DEEPSEEK_API_KEY")
    if env_key:
        cfg["api_key"] = env_key
    return cfg
