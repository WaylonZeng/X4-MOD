# AI 通讯（AI Comms）安装说明

X4: Foundations 的 Mod：右键任意 NPC 的飞船或空间站，就能用中文或英文和对方说话，说的话会真的影响游戏。

- 和 NPC 讨价还价、接委托、买许可证、谈停火、雇保镖；威胁他、夸他、骂他，他都有反应。
- 给自己的船长和空间站经理下命令：“派 3 艘货船去某星区贸易”“受损的船去修理”“买 5 艘矿船”“清剿某星区”。
- 总督“维克托”替你打理家业：派经理、补运力、修船、防守、扩建、建新厂，有脾气但靠谱。
- 一切按原版规则：买船、建站真扣钱，要等真实建造时间，建站要有蓝图。

有两种玩法：

| | 离线模式（默认就能用） | 在线模式（可选） |
|---|---|---|
| 需要装什么 | 只要本 Mod 和 SirNukes 的 Mod Support APIs | 另外要装 Python、管道服务，还要有 DeepSeek 账号 |
| 花钱吗 | 不花钱 | DeepSeek 按用量收费（很便宜） |
| NPC 怎么说话 | 内置脚本：按关键词理解你的话，用模板台词回答，面板上有话题按钮 | 大模型：想说什么说什么，NPC 会随机应变 |
| 能做的事 | 命令、计划、委托、外交、总督自动经营大部分都能做 | 全部功能，还能建站、部署卫星、给总督定更复杂的规矩 |

**不想折腾的话，只做“离线模式安装”那 4 步就能玩。默认的离线模式不需要 Python、不需要 API Key、不联网。**

---

## 离线模式安装（必做）

### 1. 安装依赖：Mod Support APIs

二选一：
- Steam 创意工坊订阅 **“Mod Support APIs”**（作者 SirNukes，ID 2042901274）；
- 或者从 <https://github.com/bvbohnen/x4-projects/releases> 下载 `sn_mod_support_apis`，解压到 `X4安装目录\extensions\` 下。

### 2. 安装本 Mod

把压缩包里的 `ai_comms` 文件夹整个复制到 `X4安装目录\extensions\` 下，最后的路径应该是：

```
X4 Foundations\extensions\ai_comms\content.xml
```

文件夹名必须是 `ai_comms`，不要多套一层。

### 3. 关闭“受保护的 UI 模式”

进游戏后：**设置 → 扩展 → 受保护的 UI 模式（Protected UI Mode）→ 关闭**，然后**重启游戏**。
不关的话，本 Mod 的通讯面板和离线脚本都加载不了（所有带 Lua 界面的 Mod 都要关）。

### 4. 进游戏试一下

1. 读取存档（老存档、新存档都可以）。
2. 打开聊天窗口，输入 `/aimode offline`，切到离线模式。
   默认是“自动”模式：连得上管道服务就用 DeepSeek，连不上就自动用离线模式，所以这一步其实可以不做。
3. 右键任意一艘别人的飞船或空间站，选 **“AI 通讯”**，通讯面板会弹出来。
   面板上有话题按钮，也可以直接打字。
4. 右键**自己的**船或空间站，同样选“AI 通讯”，就能给他下命令。说“帮助”，他会列出能听懂的命令。离线模式也支持英文，回复和快捷建议会跟随本次通讯中最近使用的语言；中英文可以混用。

---

## 常用命令（在聊天窗口输入）

| 命令 | 作用 |
|---|---|
| `/ai` | 打开或关闭通讯面板 |
| `/cmd` | 打开指挥中枢（作战室面板；也可以按 Ctrl+Shift+X，或点通讯面板底部的“指挥中枢”） |
| `/sitrep` | 战情简报：按实时数据生成一份军情简报，写进聊天窗口和日志簿（不用大模型，离线也能用） |
| `/aimode` | 切换模式：自动 → 离线 → 在线（也可以直接输入 `/aimode offline` 等） |
| `/aigov` | 开启或关闭总督（以总部为总督府，每 10 分钟巡视一次，自动经营）。你第一次有了总部或自己的空间站时，总督会自动就任；关掉后不会再自己开 |
| `/gov` | 随时接通总督维克托 |
| `/aigovnow` | 让总督马上巡视一次 |
| `/aigovauto` | 开关总督自动执行（关掉后总督照常巡视，只在左下角提建议、不自己动手；通讯面板底部也有这个按钮） |
| `/aicalls` | 开启或关闭部下的主动来电 |
| `/aiops` | 开启或关闭定期经营汇报（总督在任时不需要） |
| `/aiface` | 通话时是否显示对方头像 |
| `/bye` | 挂断 |

**给总督立规矩**（离线也能记住，跟着存档走）：
- “以后不要往某星区派船”
- “不要攻击博隆的人”
- “以后不要建站”“以后不要买船”
- “一千万以下你自己决定，超过要报批”
- “底线留五百万”
- 问他“有哪些规矩”“最近做了什么”；说“清空规矩”就全部作废。

---

## 在线模式安装（可选、进阶：让 NPC 用大模型说话）

> 不会装 Python、或者不想折腾 API Key 的话，**直接用离线模式**就行：命令、计划、委托、外交、总督自动经营大部分都能做；只有“规划新建空间站”和“部署卫星”等少数功能需要在线模式。

1. **安装 Python 3.10 或更高版本**（<https://www.python.org/>），安装时勾选 “Add Python to PATH”。
2. **获取 X4 Python Pipe Server**（SirNukes 写的管道服务）：
   从 <https://github.com/bvbohnen/x4-projects> 下载源码（Code → Download ZIP），解压后找到 `X4_Python_Pipe_Server` 文件夹。
   官方打包的 exe 可能缺少联网用的 ssl 模块，建议用源码运行。
3. **安装依赖**：在命令行运行
   ```
   python -m pip install pywin32 pynput
   ```
   pynput 只用于面板热键 Ctrl+Shift+C，不装也行，用 `/ai` 打开面板。
4. **授权本 Mod**：先运行一次 `python -X utf8 X4_Python_Pipe_Server\Main.py`，它会生成 `permissions.json`，路径会显示在窗口里。
   打开这个文件，加上一行 `"ai_comms": true`，保存后关掉窗口。
5. **填 API Key**：到你的模型服务商注册并创建 API Key（默认是 DeepSeek，<https://platform.deepseek.com/>）。
   在 `文档` 下新建文件夹 `X4_AI_Comms`，把压缩包里的 `config.example.json` 复制进去，改名为 `config.json`，把 `api_key` 换成你的 Key。
   完整路径一般是 `C:\Users\你的用户名\Documents\X4_AI_Comms\config.json`。

   **Key 的安全说明（请一定看）**：
   - `config.json` 是**明文文件**，只保存在你自己的 Windows 用户目录下；本 Mod 不会把它上传，也不会把它打进发布包。但同一台电脑上能读你用户目录的程序/人也能读到它。
   - 不要把 `X4_AI_Comms` 文件夹发给别人、不要截图 `config.json`、不要放进 OneDrive/网盘同步目录；不要把 Key 发到 Nexus 评论、Discord 或聊天窗口。
   - 在线模式会把你说的话和游戏状态摘要发给你配置的模型服务商；离线模式不联网、不需要 Key。
   - 建议专门为这个 Mod 建一个 Key，并在服务商后台设置消费上限；怀疑泄露就立刻在后台撤销/轮换。
   - 高级用法：环境变量 `DEEPSEEK_API_KEY` 可以覆盖 Key，`X4_AI_COMMS_HOME` 可以改配置目录。
6. **每次玩之前**先运行管道服务：`python -X utf8 X4_Python_Pipe_Server\Main.py`。窗口要一直开着，再进游戏。
7. 进游戏后在聊天窗口输入 `/aiping`，显示 `pong！桥接程序连接正常` 就成功了。
   默认的“自动”模式会优先用在线；管道服务关了或者 Key 出错，会自动改用离线回答，游戏不会卡住。

### 用别的大模型（可选）

本 Mod 只认 **OpenAI 兼容的 `/chat/completions` 接口**（请求头是 `Authorization: Bearer <key>`）。
默认是 DeepSeek；其他兼容服务只要改 `config.json` 里的 `base_url`、`model`、`api_key` 三项。

| 服务 | `base_url` | `model` | 说明 |
|---|---|---|---|
| DeepSeek（默认，作者实测） | `https://api.deepseek.com` | `deepseek-flash` 或服务商当前模型名 | 默认，最省事 |
| OpenAI | `https://api.openai.com/v1` | 例如 `gpt-4o-mini`（以账号可用模型为准） | 代码会自动改用 `max_completion_tokens` |
| OpenRouter | `https://openrouter.ai/api/v1` | 例如 `deepseek/deepseek-chat` | 一个 Key 可切多家模型 |
| 通义 / 智谱 / Kimi / 硅基流动等 | 各家文档里的 OpenAI 兼容地址 | 各家当前模型名 | 需要该服务提供 OpenAI 兼容端点 |
| 本地 Ollama | `http://localhost:11434/v1` | 你 `ollama pull` 的模型名 | Key 随便填几个字，不能留空 |
| 本地 LM Studio | `http://localhost:1234/v1` | 你加载的模型名 | Key 随便填几个字，不能留空 |

**注意：**
- **Claude（Anthropic）和 Gemini 的原生 API 不是 OpenAI 兼容接口**，不能直接把 `https://api.anthropic.com/v1` 填进来；要用它们，请走 OpenRouter、LiteLLM 之类的 OpenAI 兼容网关/代理。
- 只有 **DeepSeek** 是作者实测过的；其他服务如果报错，把管道服务窗口里的报错发给我。
- 模型必须能稳定输出本 Mod 要求的 JSON/动作格式；本地小模型经常答非所问或漏动作，换大一点的模型。
- `base_url` 除了本机地址（`localhost` / `127.0.0.1`）外请用 **HTTPS**；用 HTTP 会把 Key 明文发出去。
- 改完 `config.json` 要**重启管道服务窗口**才生效。

---

## 常见问题

- **右键菜单里没有“AI 通讯”**：检查 Mod Support APIs 有没有装好、`ai_comms` 文件夹位置对不对、受保护的 UI 模式有没有关、关了之后有没有重启游戏。
- **面板不出来 / 离线模式没反应**：多半是受保护的 UI 模式没关，或者关了没重启。
- **`/aiping` 说没连上**：管道服务窗口没开，或者 `permissions.json` 里没加 `"ai_comms": true`。
- **在线模式说“AI 请求失败”**：检查 `config.json` 里的 Key 和余额。自动模式下，这一句会改用离线回答。
- **卸载**：删掉 `extensions\ai_comms` 文件夹即可。本 Mod 不写进存档的必需内容（content.xml 里 `save="false"`），卸载后存档照样能读。
- **出问题想反馈**：启动参数加上 `-debug all -logfile debuglog.txt`，把 `文档\Egosoft\X4\<数字>\debuglog.txt` 里含 `AI_Comms` 的行发给作者。

---

## English (short)

AI Comms lets you talk to any NPC ship or station in plain English or Chinese, and the conversation affects the game:
missions, deals, licences, ceasefires and hired escorts with NPCs; orders and plans for your own captains and managers;
and an automatic governor that runs your empire.

- **Offline mode (default, free):** needs only this mod and SirNukes' *Mod Support APIs* (Steam Workshop 2042901274),
  with **Protected UI Mode turned off** (Settings → Extensions, then restart). NPCs are driven by built-in scripts. English commands such as "Follow me", "Status report", and "Send 2 traders to Argon Prime to trade" are supported; replies and quick-action buttons follow the language you use. No network, no API key.
- **Online mode (optional):** additionally run *X4 Python Pipe Server* (pywin32), allow `"ai_comms": true` in its
  `permissions.json`, and create `Documents\X4_AI_Comms\config.json` from `config.example.json` with your API key.
- **Other LLMs:** only OpenAI-compatible `/chat/completions` endpoints are supported. Change `base_url`, `model` and `api_key`
  (DeepSeek `https://api.deepseek.com` is the tested default; OpenAI `https://api.openai.com/v1`; OpenRouter `https://openrouter.ai/api/v1`;
  local Ollama `http://localhost:11434/v1` or LM Studio `http://localhost:1234/v1`; 通义/智谱/Kimi/SiliconFlow use their own OpenAI-compatible URLs).
  Native Anthropic/Claude and Gemini APIs are **not** OpenAI-compatible and need a gateway such as OpenRouter or LiteLLM.
  Only DeepSeek has been tested by the author; small local models often fail the mod's JSON/action format.
- **API key safety:** `config.json` is a plain-text file in your own Windows profile. The mod does not upload it and the release zip does not contain it.
  Do not share or screenshot that folder, do not put it in cloud sync, and never paste the key into Nexus comments, Discord or the game chat.
  Use a dedicated key with a spending limit and revoke it if leaked. Online mode sends your chat text and game-state summaries to the
  provider you configure; offline mode sends nothing.
- Install: copy the `ai_comms` folder to `X4 Foundations\extensions\`. Chat commands: `/ai`, `/aimode`, `/aigov`, `/gov`, `/cmd` (command center), `/sitrep` (situation report).
