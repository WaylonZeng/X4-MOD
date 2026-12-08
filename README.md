# AI Comms — LLM dialogue for *X4: Foundations*

**English** · [中文](#中文)

Right-click any NPC ship or station → **AI Comms** — talk in natural language (English or Chinese). Replies can change the game: relations, payments, missions, fleet orders, diplomacy, and an optional **governor** who runs your stations and fleets by vanilla rules (real credits, build times, blueprints).

Inspired by the *Mount & Blade II* AI Influence mod.

| | |
|---|---|
| **Game** | X4: Foundations **9.0** |
| **Version** | **0.17** (2026-11-16) |
| **Languages** | UI & NPC lines: English + Simplified Chinese (game `t` files; Traditional Chinese shares SC text) |
| **License** | [MIT](LICENSE) |

## Download

| Channel | Link | Notes |
|---|---|---|
| **Nexus Mods** | [AI Comms (mod 2599)](https://www.nexusmods.com/x4foundations/mods/2599) | Zip includes Mod + `INSTALL_EN.md` + Python pipe sources for **online** mode |
| **Steam Workshop** | [Workshop item](https://steamcommunity.com/sharedfiles/filedetails/?id=3839588567) | Subscribe + Mod Support APIs; **offline** works out of the box. Online needs Nexus zip or this repo for Python |

**Required:** [SirNukes Mod Support APIs](https://www.nexusmods.com/x4foundations/mods/503) (Steam WS `2042901274`).

## Quick start

1. Install Mod Support APIs → copy or subscribe to **AI Comms** → disable **Protected UI Mode** → restart X4.
2. Right-click a ship/station → **AI Comms**.

**No Python, no API key?** Use **offline mode** (default / `/aimode offline`): scripted brain, same plan panel and governor rules. See **[INSTALL.md](INSTALL.md)** (中文) or **[INSTALL_EN.md](INSTALL_EN.md)** (English).

**Online mode (optional):** X4 Python Pipe Server + `Documents\X4_AI_Comms\config.json` from [`config.example.json`](config.example.json) (DeepSeek or any OpenAI-compatible API). Details in the install guides.

```
X4 (MD ⇄ Lua) ⇄ pipe x4_ai_comms ⇄ Python ⇄ LLM API
                └─ offline: ui/ai_comms_offline.lua (no Python)
```

## Features (high level)

- **NPCs:** chat, missions, haggle, licences, ceasefire, hire escort; pirates and threats behave by rules.
- **Your ships & stations:** status, natural-language orders, planning (assign, trade, mine, repair, buy ships, campaigns, fleets, market queries, stations, capture, …).
- **Governor Victor:** periodic patrol + auto execution (or advice-only); policies, reserves, approval for big spends.
- **Command center:** `Ctrl+Shift+X` or `/cmd` — alerts, ops, fleets, station issues, sitrep, reserve broadcast.
- **Comms panel** stays closed unless you start a call or must approve a plan, payment, or deal (v0.17+).

Full milestone list (development log) is in the [中文](#功能进度) section below.

## Build a release zip

```bash
pip install pytest lupa lxml
python -m pytest -q tests
python tools/make_release.py   # → dist/AI_Comms_vNNN.zip
```

Do not commit `config.json`, `permissions.json`, or keys — see **[SECURITY.md](SECURITY.md)**.

## Repository layout

| Path | Purpose |
|---|---|
| [`extensions/ai_comms/`](extensions/ai_comms/) | Mod sources (copy into `extensions/ai_comms`) |
| [`INSTALL.md`](INSTALL.md) / [`INSTALL_EN.md`](INSTALL_EN.md) | Player install |
| [`docs/protocol.md`](docs/protocol.md) | Game ↔ Python messages |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Feature roadmap & reviews |
| [`CLAUDE.md`](CLAUDE.md) / [`AGENTS.md`](AGENTS.md) | Maintainer handoff (Chinese) |

**Local deploy (Windows):** set `X4_GAME` to your X4 install root, then run [`deploy_to_game.bat`](deploy_to_game.bat).

## Contributing

Issues and PRs welcome. Run `python -m pytest -q tests` before submitting. MD changes: `python tools/validate_md.py "%X4_GAME%"` when you have the game installed.

---

## 中文

《X4: 基石》右键 NPC → **AI 通讯**：用自然语言对话（中英均可），对话结果能影响游戏（关系、交易、任务、舰队与空间站调度、外交、总督自动经营等）。**离线模式**无需 Python 和 API Key；**在线模式**可选 DeepSeek 或其他 OpenAI 兼容接口。

- **安装：** [INSTALL.md](INSTALL.md)
- **下载：** [Nexus](https://www.nexusmods.com/x4foundations/mods/2599) · [Steam 创意工坊](https://steamcommunity.com/sharedfiles/filedetails/?id=3839588567)
- **发版：** `python tools/make_release.py` → `dist/`
- **密钥与隐私：** [SECURITY.md](SECURITY.md)

### 功能进度

> 权威进度表（M1–M25、离线大脑、省 token 等）。Nexus/Steam 当前版本 **0.17**。

| 里程碑 | 内容 | 状态 |
|---|---|---|
| M1 | `/aiping` 管道连通 | ✅ |
| M2–M7 | 对话引擎、记忆、战场感知 | ✅ |
| M8–M13 | 来电与通讯面板（v0.17 起：非必要不弹面板/不主动拨号，左下角通知为主） | ✅ |
| M14–M23 | 部下命令、参谋计划、建站运营、夺船、作战计划、经营汇报、舰队、行情、外交 | ✅ |
| M24 / M24+ | 总督维克托、侦察 | ✅ |
| M25 | 指挥中枢 `Ctrl+Shift+X` | ✅ |
| 离线模式 | Lua 规则大脑 + 英文命令适配 | ✅ |
| 省 token | 按场景开关思考模式、总督空巡视降频 | ✅ |

细化路线图：[docs/ROADMAP.md](docs/ROADMAP.md) · 验收：[docs/验收清单.md](docs/验收清单.md)

### 开发者

```bash
pip install pytest lupa lxml
python -m pytest -q tests
```

- 交接说明：[CLAUDE.md](CLAUDE.md)（Claude）/ [AGENTS.md](AGENTS.md)（Codex）
- 协议：[docs/protocol.md](docs/protocol.md)
- 环境变量 `X4_GAME` 指向游戏根目录后运行 `deploy_to_game.bat`；仅改 MD → 游戏内 `/refreshmd`；改 Python → 重启管道服务；新 MD / 改 `t/` 文字 → 完全重启游戏

---

## Security & limits

Python and the game validate model output against whitelists and per-hour credit/relation caps (defaults in [`config.example.json`](config.example.json)). Player memory lives under `Documents\X4_AI_Comms\memory\` — never commit that folder.