# Nexus 发布页文案（v0.17）

上传时照着填。英文部分直接复制粘贴到 Nexus 的对应栏目，中文部分是给你自己看的对照。

## 基本信息

| Nexus 栏目 | 填什么 |
|---|---|
| Mod name | AI Comms - Talk to NPCs |
| Version | 0.17 |
| Category | Gameplay |
| Language | English |
| 上传的文件 | `dist\AI_Comms_v017.zip` |
| Requirements | SirNukes Mod Support APIs（必需）；X4 Python Pipe Server（可选，只有在线模式要） |

## Summary（一句话简介，英文）

Talk to any NPC ship or station in English or Chinese, and what you say changes the game: deals, missions, ceasefires, fleet orders, and a governor who runs your empire. Works offline with built-in scripts, or online with DeepSeek / any OpenAI-compatible LLM.

中文对照：用英文或中文和任何 NPC 飞船或空间站对话，说的话会真的影响游戏：交易、委托、停火、给舰队下命令，还有一位替你打理家业的总督。离线用内置脚本就能玩，也可以接 DeepSeek 或其他 OpenAI 兼容大模型。

**You do NOT need Python, an API key, or any network connection for the default offline mode.** Offline needs only this mod and Mod Support APIs; it covers orders, plans, missions, diplomacy and most of the governor. Python + pipe server + an API key are only for the optional online LLM mode (the main missing offline features are planning new stations and deploying satellites).


## Description（详细介绍，英文）

**Languages: English and Simplified Chinese.** The panel, NPC lines, offline replies and the commands it understands work in both languages. Chinese and English can be mixed in the same conversation; replies and quick-action buttons follow the language you use.

**What it does**

Right-click any ship or station and choose "AI 通讯 / AI Comms" to open the comms panel.

- **NPCs:** haggle, take delivery and bounty missions, buy licences, negotiate ceasefires, hire escorts. Threaten, flatter or insult them and they react. Pirates may demand a toll.
- **Your own captains and managers:** give orders in plain language, such as "send 3 freighters to trade in that sector", "repair the damaged ships", "buy 5 miners", "clear that sector".
- **Governor (Victor):** patrols your assets every 10 minutes and handles managers, supply ships, repairs, defence and expansion. You can set standing rules and a spending limit, or switch him to advice-only.
- **Command center (`/cmd` or Ctrl+Shift+X):** a wide situation panel with alerts, operations, fleets, station problems and fleet-wide broadcast orders.
- Everything follows vanilla rules. Ships and stations cost real credits, take real build time, and stations need blueprints.

**Two modes**

- **Offline (default, free):** built-in Lua scripts match keywords and answer from templates. Needs only this mod and Mod Support APIs. **No network, no API key, no data sent anywhere.**
- **Online (optional):** NPCs are driven by an LLM through X4 Python Pipe Server. You need Python, the pipe server, and your own API key. **Your chat text and game-state summaries are sent to the provider you configure.** DeepSeek charges per usage; other providers have their own pricing.

**Install (offline, 4 steps)**

1. Install **SirNukes Mod Support APIs** (Steam Workshop 2042901274, or GitHub bvbohnen/x4-projects).
2. Copy the `ai_comms` folder from the zip into `X4 Foundations\extensions\`.
3. In game: **Settings > Extensions > Protected UI Mode = OFF**, then restart the game.
4. Load a save, right-click a ship/station, choose **AI Comms**. Done.

Full steps are in `INSTALL_EN.md` (English) and `安装说明.md` (Chinese) inside the zip.

**Online mode (optional)**

1. Install **Python 3.10+** and `pywin32` (`pip install pywin32 pynput`; pynput is only for the panel hotkey).
2. Get **X4 Python Pipe Server** from bvbohnen/x4-projects; run `python -X utf8 X4_Python_Pipe_Server\Main.py` once to generate `permissions.json`, add `"ai_comms": true`, save.
3. Copy `config.example.json` to `Documents\X4_AI_Comms\config.json` and set `api_key` (and optionally `base_url` / `model`).
4. Start the pipe server, then the game. Test with `/aiping` in the chat window. `/aimode` switches auto/offline/online.

**API key and privacy**

- The key is stored **only** in `Documents\X4_AI_Comms\config.json` on your PC. It is a plain-text file; protect it like any other credential.
- The mod does **not** upload the key, and the release zip does **not** contain `config.json`.
- The key is sent only to the `base_url` you configure, as an HTTPS `Authorization: Bearer` header. Custom endpoints see the key; only use endpoints you trust, and use HTTPS outside localhost.
- Online mode sends your chat text and game-state summaries to that provider. Offline mode sends nothing.
- Use a dedicated key with a spending limit; revoke/rotate it if leaked. Do not share or screenshot the `X4_AI_Comms` folder, put it in cloud sync, or paste the key into Nexus comments/Discord/game chat.

**Supported LLM APIs**

Only **OpenAI-compatible `/chat/completions`** endpoints are supported (Bearer key). Change `base_url`, `model` and `api_key` in `config.json`.

- DeepSeek: `https://api.deepseek.com` — tested default.
- OpenAI: `https://api.openai.com/v1` (the client adapts to `max_completion_tokens`).
- OpenRouter: `https://openrouter.ai/api/v1`.
- Local Ollama: `http://localhost:11434/v1`; LM Studio: `http://localhost:1234/v1` (dummy key required).
- Tongyi / Zhipu / Kimi / SiliconFlow and similar: use their OpenAI-compatible endpoint and model name.

**Native Anthropic (Claude) and Gemini APIs are not OpenAI-compatible** and are not supported directly; use a gateway such as OpenRouter or LiteLLM. Only DeepSeek has been tested by the author. Small local models often fail the mod's JSON/action format.

**Requirements**

- X4: Foundations 9.0 (the only version tested)
- SirNukes Mod Support APIs
- Protected UI Mode must be OFF, then restart the game
- Online mode only: Python 3.10+, X4 Python Pipe Server, an API key

**Uninstall**

Delete `extensions\ai_comms`. Saves still load without the mod (`content.xml` has `save="false"`).

**Known limitations**

- Early version, tested by one player on X4 9.0. Please report bugs with the lines containing `AI_Comms` from your debuglog.
- Offline mode cannot plan new stations or deploy satellites.
- Online mode depends on the provider's model following the mod's JSON/action format; small/local models may not.
- Only DeepSeek has been tested by the author.

**Credits**

SirNukes (bvbohnen) for Mod Support APIs and X4 Python Pipe Server. Gameplay idea inspired by the AI Influence mod for Mount & Blade II: Bannerlord.

If you like this mod, you can buy me a coffee.
Buy Weilong Zeng a Coffee（Ko-fi：https://ko-fi.com/weilongzeng）

已发布页上的安装说明是较短的一版（英文四步 + 在线 API，下面再附一段中文），放在这句话前面。这一节上面的长文是完整草稿，不要整段覆盖已发布的说明，否则会把 Ko-fi 链接冲掉。

## Description 中文对照

- 语言：英文和简体中文都支持，面板、NPC 台词、离线回复、能听懂的命令都是；中英文可以混用，回复和快捷按钮跟随你最近用的语言。
- 功能：和 NPC 讨价还价、接委托、买许可证、谈停火、雇护航；给自己的船长和经理下命令；总督每 10 分钟巡视、自动经营，可以立规矩、设花钱上限，或者改成只提建议；指挥中枢 `/cmd`（Ctrl+Shift+X）看态势/警报/舰队/空间站并全频道广播。一切按原版规则。
- 两种模式：离线免费，只要本 Mod 和 Mod Support APIs，不联网、不需要 Key；在线要 Python、管道服务和自己的 API Key，你打的字和游戏状态摘要会发给你配置的服务商。
- Key：只存在 `文档\X4_AI_Comms\config.json`，明文；本 Mod 不上传、发布包不含。不要分享/截图这个文件夹、不要放网盘同步、不要把 Key 发到评论/Discord/游戏聊天。建议专用 Key + 消费上限，泄露就撤销。
- 支持的接口：只支持 OpenAI 兼容的 `/chat/completions`。DeepSeek 默认且实测；OpenAI、OpenRouter、Ollama、LM Studio、通义/智谱/Kimi/硅基流动等按各自文档填 `base_url`/`model`。Claude/Gemini 原生接口不兼容，要走 OpenRouter/LiteLLM 之类的网关。
- 需求：X4 9.0（只测过这个版本）、Mod Support APIs、关闭受保护的 UI 模式并重启。
- 已知限制：早期版本，只有一个人测过；离线模式不能规划建站和部署卫星；在线模式要求模型能稳定输出本 Mod 的 JSON/动作格式，本地小模型可能不行；只有 DeepSeek 是作者实测过的。

## 上传前自己要准备的

1. 截图 3 到 5 张：英文/中文通讯面板和 NPC 对话、给部下下命令的计划面板、总督汇报、指挥中枢。Nexus 上没截图的 Mod 基本没人点。
2. 捐款：账号里已经填了 PayPal，模组页已勾选 Display donation button。说明末尾只留一句“请我喝杯咖啡”，不要再加别的赞助链接，也不要把更新和捐款绑在一起。
3. Permissions（权限）栏：决定别人能不能改你的 Mod、能不能转载。拿不准就选"需要先征得我同意"。
4. 上传前检查 zip：**不能有** `config.json`、`token_usage.csv`、`memory/`、`__pycache__`、`devchan.py`、`ai_comms_selftest.xml`（`/aitest` 开发自检）、`.bak`。`tools/make_release.py` 已经排除这些；上传前再解压看一眼。应包含 `INSTALL_EN.md`（英文安装说明）和 `安装说明.md`（中文）。
5. `content.xml` 的 version/date 要和发布页一致（现在是 016 / 2026-11-14）。
