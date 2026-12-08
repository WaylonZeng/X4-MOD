# AI Comms — Installation (English)

AI Comms lets you talk to any NPC ship or station in English or Chinese, and what you say affects the game:
missions, deals, licences, ceasefires, hired escorts, orders and plans for your own captains/managers, and an
automatic governor who runs your empire.

There are two modes:

| | Offline (default, free) | Online (optional) |
|---|---|---|
| What you need | This mod + SirNukes *Mod Support APIs* | Additionally Python, X4 Python Pipe Server, and an API key |
| Cost | Free | Your LLM provider charges per usage |
| NPC speech | Built-in scripts, keyword matching, template lines | An LLM writes the replies |
| Network | **None** | Your chat text and game-state summaries are sent to the provider |
| Feature coverage | Orders, plans, missions, diplomacy, most governor features | Everything; offline cannot plan new stations or deploy satellites |

**You do NOT need Python, an API key, or any network connection for the default offline mode.**

## Offline installation (4 steps)

1. Install **SirNukes Mod Support APIs**:
   - Steam Workshop item **2042901274**, or
   - download `sn_mod_support_apis` from <https://github.com/bvbohnen/x4-projects/releases> and put it in `X4 Foundations\extensions\`.
2. Copy the `ai_comms` folder from this zip into `X4 Foundations\extensions\`.
   The final path must be `X4 Foundations\extensions\ai_comms\content.xml` (do not add an extra folder level).
3. In game: **Settings → Extensions → Protected UI Mode → OFF**, then **restart the game**.
4. Load a save, right-click any other ship or station, choose **AI Comms**. The comms panel opens.
   You can also right-click your own ships/stations to give orders.

Tip: the default mode is **Auto**. It uses online mode when the pipe server is available and falls back to offline otherwise;
you do not have to change anything.

## Online installation (optional, advanced)

1. Install **Python 3.10+** from <https://www.python.org/> and tick "Add Python to PATH".
2. Install dependencies:
   ```
   python -m pip install pywin32 pynput
   ```
   `pynput` is only for the Ctrl+Shift+C panel hotkey; you can skip it and use `/ai` instead.
3. Get **X4 Python Pipe Server** from <https://github.com/bvbohnen/x4-projects> (Code → Download ZIP).
   Use the source `Main.py`, not the prebuilt exe (the exe may lack the `ssl` module).
4. Run it once:
   ```
   python -X utf8 X4_Python_Pipe_Server\Main.py
   ```
   It creates `permissions.json` next to `Main.py`. Add `"ai_comms": true`, save, close the window.
5. Create the config:
   - Copy `config.example.json` from this zip to `Documents\X4_AI_Comms\config.json`.
   - Set `api_key` to your key. The default provider is DeepSeek (<https://platform.deepseek.com/>).
   - Optional: change `base_url` / `model` for another provider.
6. Start the pipe server before playing, then start the game:
   ```
   python -X utf8 X4_Python_Pipe_Server\Main.py
   ```
   Keep the window open.
7. In the game chat, type `/aiping`. `pong` means the bridge works.
   `/aimode` switches Auto / Offline / Online.

## API key and privacy

- The key is stored **only** in `Documents\X4_AI_Comms\config.json` on your PC. It is a plain-text file; protect it like any credential.
- The mod does not upload the key, and this zip does not contain `config.json`.
- The key is sent only to the `base_url` you configure, over HTTPS, as `Authorization: Bearer <key>`.
  A custom proxy/gateway sees the key; use only endpoints you trust. Use HTTPS outside localhost.
- Online mode sends your chat text and game-state summaries to the provider. Offline mode sends nothing.
- Do not share or screenshot the `X4_AI_Comms` folder, put it in cloud sync, or paste the key into Nexus comments,
  Discord, or the game chat.
- Use a dedicated key with a spending limit; revoke/rotate it if leaked.
- Advanced: the environment variable `DEEPSEEK_API_KEY` overrides the key; `X4_AI_COMMS_HOME` changes the config directory.

## Supported LLM APIs

Only **OpenAI-compatible `/chat/completions`** endpoints are supported (Bearer key). Change `base_url`, `model`, and `api_key` in `config.json`.

| Provider | base_url | Notes |
|---|---|---|
| DeepSeek (default, tested) | `https://api.deepseek.com` | Easiest |
| OpenAI | `https://api.openai.com/v1` | Client adapts to `max_completion_tokens` |
| OpenRouter | `https://openrouter.ai/api/v1` | One key for many models |
| Tongyi / Zhipu / Kimi / SiliconFlow | their OpenAI-compatible URL | See provider docs |
| Local Ollama | `http://localhost:11434/v1` | Dummy key required, not empty |
| Local LM Studio | `http://localhost:1234/v1` | Dummy key required, not empty |

**Native Anthropic (Claude) and Gemini APIs are not OpenAI-compatible** and are not supported directly; use a gateway such as
OpenRouter or LiteLLM. Only DeepSeek has been tested by the author. Small local models often fail the mod's JSON/action format;
use a larger model.

The client adapts automatically to some provider differences (`max_tokens` vs `max_completion_tokens`,
unsupported `response_format` / `temperature`, DeepSeek's `thinking` parameter). If a provider rejects a parameter,
the pipe-server window shows the HTTP error.

## Commands

| Command | Action |
|---|---|
| `/ai` | Open/close the comms panel |
| `/cmd` | Command center (also Ctrl+Shift+X) |
| `/sitrep` | Situation report (no LLM, works offline) |
| `/aimode` | Switch Auto → Offline → Online |
| `/aigov` | Enable/disable the governor |
| `/gov` | Call the governor |
| `/aigovnow` | Run a governor patrol now |
| `/aigovauto` | Toggle governor auto-execution |
| `/aicalls` | Toggle incoming calls from your subordinates |
| `/aiops` | Toggle periodic operations reports |
| `/aiface` | Toggle comm portraits |
| `/bye` | Hang up |

## Troubleshooting

- **No "AI Comms" in the right-click menu:** check Mod Support APIs, the `ai_comms` folder path, Protected UI Mode OFF, and that you restarted the game.
- **No panel / offline mode does nothing:** almost always Protected UI Mode or a missing restart.
- **`/aiping` says not connected:** the pipe-server window is not running, or `permissions.json` lacks `"ai_comms": true`.
- **Online says "AI request failed":** check the key and provider balance. In Auto mode the reply falls back to offline.
- **Report a bug:** add `-debug all -logfile debuglog.txt` to the game launch options and send the lines containing
  `AI_Comms` from `Documents\Egosoft\X4\<id>\debuglog.txt`.

## Uninstall

Delete `extensions\ai_comms`. Saves still load without the mod (`save="false"`).

## Credits

SirNukes (bvbohnen) for Mod Support APIs and X4 Python Pipe Server.
Gameplay idea inspired by the AI Influence mod for Mount & Blade II: Bannerlord.
