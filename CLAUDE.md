# X4 AI Comms — 开发交接说明（给 Claude 看）

X4: Foundations 9.0 的 Mod：右键 NPC → AI 通讯，用 DeepSeek 驱动对话，对话能影响游戏。
用户说中文，回复用中文。用户不写代码，由 Claude 开发、部署、读日志排错；用户在游戏里测试。

## 新会话先看这里
- 用户只读简体中文；不写代码，在游戏里测试并反馈。Claude 负责开发、部署、读日志。开发顺序由 Claude 定，但用户点名的功能优先。
- 用户原则：一切按游戏原版规则——买船/建站/改装真扣钱、等真实建造时间，不刷东西；建站套 NPC 设计必须有蓝图（缺了让用户去买，2026-11-01 明确要求）。
- 用户说过这只是在测试、不是真玩（原来有 `/aimoney` 加钱，2026-11-11 发布前已删除）；2026-10-31 多扣的钱用户表示不用补。
- 开工前：读本文件 → `git log --oneline | head` 看最近做了什么 → README 进度表。修 bug 先 stage debuglog.txt 看日志。
- **M26 已放弃（2026-11-14）**：战术主屏和后续计划（导播、总部显示包装、副屏头像）用户确认效果不理想，不要续做。试制脚本 `ai_comms_cic.xml` 和 `/cictest` 已删除。指挥中枢 M25（Ctrl+Shift+X）保留。记录在 `docs/cic_command_center_plan.md` 开头。

## 进度（截至 2026-11-02 凌晨，M24 总督维克托 + 侦察 + 矿船校验；提交 48bf3c8 是用户认可的稳定版，出问题可以回到这里）
README.md 的表格是权威进度。分支 `claude/m20-m23`（已推送；main 还停在 7b450e7，需要时再合并）。
- ✅ 游戏内已验证：M1 管道、M2 对话引擎、M3 右键通讯、M6 记忆、M7 战场感知、M9 通讯面板、送货委托交付、M14 部下命令（跟随、被打来电）、M15 买船/调度采矿/造好来电、M17 建站（自动拼装方式）、通话头像（用户说“完美”）、M19 作战计划启动/停止、M22 查行情→跑单运回自己的站、**M24 总督自动巡视并执行**（2026-11-02：每 10 分钟巡视成功、自动编船/派巡逻/派采矿、性格用户满意）
- 下面这些 11-02 的改动 ✅ 验证通过（2026-11-08 用户确认）：
  1. 维克托的头像：cue actor 改成“变量非空就算有”，应能改名“维克托”、放进总部控制室、通话露他的脸（之前露的是经理苏苏·费的脸）。日志找 `governor actor created` / `governor actor ... placed`、`comm face 维克托`
  2. 规矩没存的自动补救（governor.needs_policy_fix）；用户的“一千万以下自己决定，超过要报批”已手动补进 governor.json
  3. 侦察任务 scout：维克托派了水虎鱼、灰鲭鲨去找 Terran 保护国，看有没有 scout_found / scout_done 来电（日志 `scout ... hop` / `scout ... end`）
  4. 矿船类型/星区矿产校验：DAC-207（固体矿船、新手船长）被派在只有气体的大暗礁空转，等维克托重新派它
  5. 报批流程（ask）：超过一千万的事维克托应接通玩家、面板确认
- 更早写完的也 ✅ 验证通过（2026-11-08 用户确认）：M23 外交谈判；M21 舰队编组；M20 经营汇报（总督在任时关闭）；M18 夺船；M17+ 空间站运营/扩建/NPC 设计建站；M19 长期作战计划；M16 部署等
- 候选新功能（用户还没拍板）：**买蓝图**（用户让维克托买固体仓储蓝图，他办不了；可按原版价格扣钱、买后立刻可用）。用户明确**不要**“NPC 之间无线电闲聊”，别再推荐
- 用户喜欢的维克托性格：有脾气、嘴上不饶人、直率、爱开玩笑、敢顶嘴提反对意见，但干活利索靠谱、最终听老板的、从不向老板要钱（写在 subordinate.build_system_prompt 的 governor 分支，别改没了）
- 生效方法：只改 MD → `/refreshmd`；改了 Lua → `/reloadui` 再 `/refreshmd`；**改了 Python → 一定提醒用户重启管道服务窗口**（2026-11-02 用户忘了重启，维克托被当成普通 NPC）；新增 MD 文件 → 重启游戏

## 指挥中枢（2026-11-13，用户：沉浸感不够，要“真正坐镇指挥”的感觉）
- 全部在 `md/ai_comms_ui.xml`（没新增 MD 文件）；`t/0001-l044|086|088.xml` 加了 **738–811** 文字条。**新增了 t 文件文字 → 必须完全重启游戏**（/refreshmd 不会重载文字页）。
- 打开：Ctrl+Shift+X（Hotkey_API 的 `ai_comms_command`，扩展选项里可改）、聊天 `/cmd` / `/command`、通讯面板底部“指挥中枢”按钮。`Open_Command` 设 `Globals.$View='command'`、`$CmdOpen=true`。
- 视图：`Render` 在 command 视图先 include `Scan_Command`（只读，每次重画扫一遍），`Render_Command` 画。宽 660，`$offsetY=60`。`Cmd_Tick` 每 10 秒重画（只在 `$CmdOpen and $View=='command'` 时）。`On_Panel_Closed` 真关闭时清 `$CmdOpen`。
- `Scan_Command` 输出 `Globals.$CmdScan`：时间（`player.age.formatted.default`）、星区、账户、指挥链路（离线/在线/自动）、总督状态（按 null 当“自动”的既有写法）、船总数/战舰/受损(<50%)/闲置（无 order、无 commander）、舰队、作战计划、空间站问题（缺经理/资金不足/缺货/站体<70%，最多 3 条）、总督最近 2 条 `$Results` + `$SentAt`。舰队行存 `$text` + `$call`（`$fleetcall` 里可呼叫对象的序号；游戏对象不经过 Lua）。
- 战备警报：**不依赖总督**。`Cmd_Alert` 自己监听 `event_player_owned_attacked`，按“星区+势力”合并进 `Globals.$CmdAlerts`（30 分钟内有效，最多 8 条）。`Scan_Command` 取 30 分钟内前 3 条，`$alertsecs` 给战情简报的建议用。
- 战情简报：`Sitrep`（面板按钮、`/sitrep`、`/brief`）。6 行中文（标题/威胁/作战/舰队/资产/建议），`Chat_Window_API.Print` + `write_to_logbook category="upkeep"`（标题 796）+ `show_notification`。不用 LLM，在线离线都一样。
- 全频道广播：`Broadcast`（面板按钮 `rally`/`defend`/`hold`）。预备队筛选：自己的、非 XS、`primarypurpose==purpose.fight`、无 commander、**没有当前任务**（`not order.exists`，巡逻/护卫不会被清掉）、不在 `$Campaigns.$fleet`、不在 `$Fleets.$members`、不在 `$Manual` 15 分钟内；然后用 `Escort`（target=player.occupiedship）/ `AssignCommander`（commander=总部或第一座站，assignment.defence）/ `Wait`。20 秒冷却（`Globals.$LastBroadcast`）。**不要**把筛选放宽到贸易船、有任务的战舰或舰队成员。
- 通讯面板底部：新增“指挥中枢”按钮（`On_View` echo='command'）。
- 新增聊天命令已在 `ai_comms.xml` 的 `Handle_Player_Text` 里，放在通配分支之前。
- 测试：`test_md_static.py` 全过；`test_i18n.py` 对英文有 ASCII/无半角括号要求（新英文不要用 · × — ％ 和 (){}）；`tools/validate_md.py` 的 xsd 0 错；`propcheck.py` 只剩既有 `friend` 误报。`python -m pytest -q tests` = 325 passed。顺手把一条过时的离线英文测试改成接受 4 种随机台词（原来断言复述玩家的话）。
- 待游戏内验证：Ctrl+Shift+X 面板、标题里的玩家名、时间格式、舰队呼叫、广播是否会真把预备队拉走、警报是否出现、小分辨率下行数是否溢出。debuglog 搜 `AI_Comms: broadcast` / `sitrep`。
- 回滚：只动了 `md/ai_comms_ui.xml`、`md/ai_comms.xml`、`t/*` 三个文件（+ tests）。旧文件在 `_deps/rollback/` 有按日期快照。

## 英文文案补齐（2026-11-14）
- 在线：新增 `python/ai_comms_core/localize.py`。`engine` 在 `lang=en` 时把 **Python 自己生成的** notes、错误信息、总督更正句、动作摘要翻成英文；未知 note 用通用英文兜底。LLM 回复本来就由 `EN_DIRECTIVE` 要求英文。
- 离线：`english_note` 补了常见校验提示；`localize_english` 不再把所有 error 都写成 "Please enter a message."；`english_response` 补了“巡视完毕”。
- `content.xml` 描述改为 "Simplified Chinese and English"（不要往 content.xml 放中文）；2026-11-16 发版构建为 **017**（含下面 MD 标点/DSML 修复）。
- 测试：`tests/test_localize.py`（notes/errors/engine 集成/governor 摘要与更正）+ `test_offline.py` 英文 notes；`pytest` = **340 passed**。
- 左下角讯息栏英文乱码（2026-11-14）：MD 共用字面量的全角标点（`（）：、；—·×％「」`）改成 ASCII；Python/离线英文输出统一 `ascii_en` 归一化弯引号/长破折号/项目符号/省略号；新增 `test_no_non_ascii_literals_left_in_md`、`test_offline_english_text_is_ascii`、`test_ascii_en_removes_typographic_glyphs`。注意：MD 里拼出来的中文行也会用 ASCII 标点（`t` 文件里的中文标点不变）。
- 英文回复里的中文船名/类型名会显示成 `?????`：`ascii_en` 现在把 CJK 连续段替换成 `[name]`；`EN_DIRECTIVE` 要求模型对非英文名字用 idcode 或英文描述。
- 模型输出原始 DSML 工具调用（`<?DSML?> invoke ...`）：`_DSML_INVOKE` 允许 name 后带属性；`_recover` 解析不出有效动作时用 `clean_dsml` 去掉整段工具调用、保留前面的正文；`_fit` 对所有回复再清一遍，原始标签不会再上屏。
- 生效：改了 Python → **重启管道服务窗口**；改了 `ai_comms_offline.lua` → `/reloadui`；`content.xml` → 重启游戏。

## 省 token（2026-11-03，用户：账单顶不住，要在不太影响智能的前提下省）
- 思考模式按请求类型开关：config `thinking` = {chat_subordinate: 开, chat_npc: 关, event: 关, governor: 关}；关思考时输出上限 `fast_max_tokens`（6000）。engine._think / _ask。
- 总督空巡视（无 issues/threats/results）每 `governor_idle_every`（3）次才调一次模型，其余本地回“（巡视完毕，一切正常）”report=false（state.idle_ticks）。
- 提示词顺序：人设 → 固定规则 → “【当前情况】”会变的数据（subordinate/prompts/governor 的 build_*），为了命中 DeepSeek 前缀缓存。**以后加内容：固定文字加在规则里，会变的数据加在【当前情况】后面，别插到前面。**
- 用量：每次请求记一行到 `文档\X4_AI_Comms\token_usage.csv`（用途、思考开关、输入、缓存命中、输出、思考），管道窗口打印 `[token]`。用户反馈哪里贵，先 stage 这个文件看。
- 用户如果觉得维克托变笨：先把 config 的 thinking.governor 改 true；再不行 governor_idle_every 改 1。

## 离线模式（2026-11-04，用户要求：保留 DeepSeek，另加不依赖大模型的纯脚本模式，让别人不装 Python、不填 Key 也能玩）
- 2026-11-05：桌面副本里 11-02 之后没推的改动（M24 修复、省 token）和离线模式都已推到 GitHub 的 claude/m20-m23 分支；08:45 已把这个分支完整部署到游戏目录和桌面副本（.bat 没动）。以后 GitHub 是准，桌面副本跟着它
- 用户定的范围：第一批只做**部下命令和参谋计划**（已做）；闲聊按钮+打字都支持；台词每种情况 3~5 句。后续批次：总督规则大脑（已做）→ NPC 闲聊话题/委托/外交按规则出价（已做）→ 发布整理（已做，INSTALL.md + tools/make_release.py）
- 结构：ui/ai_comms_offline.lua（O.handle(req, state)，纯 Lua 5.1，ui.xml 里排在 ai_comms.lua 前面加载，并放进全局 AIComms_Offline）。ai_comms.lua 的 L.Encode：L.UseOffline → L.RunOffline 直接 raise("response", 表)，不写管道；L.Decode 收到 error（auto 模式、id 对得上、不是 ping）→ 用 L.last_req 改走离线并在 notes 第一条说明；L.Fallback（MD 发现管道 ERROR/CANCELLED 时 raise_lua_event 'AIComms.Fallback'）
- 模式：player.entity.$ai_comms_mode = auto（默认）/offline/online（`/aimode` 循环切换，或 `/aimode auto|offline|online`）；player.entity.$ai_comms_pipedown（On_Pipe_Read 收到 ERROR/CANCELLED 且不是 online → 设 true、Globals.$PipeRetryAt = +60s、提示一次）；Pipe_Retry（30 秒检查）到点清标记，下一句再试管道；pong 成功也清。ping 在 auto 下永远走管道（用来测试），offline 模式回 pong $offline
- 离线回复额外字段：offline=true、suggest=[文字...]（On_Response → AI_Comms_UI.Set_Suggest → 面板“快捷命令”按钮，每行 2 个，最多 4 个，$echo=文字走 On_Quick；在线回复不带就清掉）。面板底部提示在离线时显示“离线模式”
- 离线大脑的部下逻辑（sub_chat）按顺序匹配：再见/帮助/确认取消（整句）→ 跑单/查行情 → 停止/增援计划、解散舰队 → 夺船 → 买船（买部署物/建站离线不支持，直接说）→ 经理拨款 → 修理/改装 → 侦察 → 清剿/打垮 → 编入空间站 → 护航/近卫队 → 贸易/采矿/巡逻 → 单船命令（多船时变 assign）→ 汇报 → 没听懂（总督通话先过 O.gov_chat：规矩、工作记录）。挑船：点名（编号或船名）> 受损 > 闲着 > 所有 > N 艘（中文数字、“几艘”=3），排除作战计划/舰队成员/指挥官 15 分钟内亲自指挥过的；采矿按 mtype 和 world.own.mining 分星区；买船从船型 id（ship_arg_m_trans_…）看用途/大小，买得起的里挑最贵的
- 总督离线规则大脑（2026-11-05 第二版，O.governor，用户要求“一定要足够智能”）：仿原版 factionlogic_economy 的“缺货分”逐级升级，但更激进。state.__gov = {done 去重, short["站:商品"]={n,need}, full[站], threat[星区], mq 待查行情, policy, log}，**存进存档**（ai_comms.lua L.Load/SaveOfflineMem → 玩家黑板 $ai_comms_offline_mem，JSON 字符串）。每轮巡视：缺货分 +1（消失 -1）、威胁分 ×0.6 衰减 + 本轮次数。按优先级出候选（staff 100 → repair 90 → 禁区作战计划 campaign_stop 85 → 防御 80 → 跑单 75 → 编船补站 70/65/55 → 扩建缺货原料 60 → 买船 58/78 → 闲船派活 40 → 发展扩建 30 → 建新厂 25），最多 14 项。缺货：1 分编 1 艘闲货船（原矿编对口矿船），2 分起再编并 market_query（15 分钟一次）→ governor_market 回来派闲货船或编在该站下的货船 trade_run（own=true，最便宜卖家，数量=min(存货,载货,缺口)）→ 3 分没闲船就买货船/矿船 → 4 分有蓝图就 expand 这座站加该原料的生产模块。产品堆满：编 2 艘货船，再满就买。站有生产、有经理但货船 <2：配货船。防御：已有清剿 → campaign_add；威胁分 ≥6 且该星区有我方站、站没舰队 → form_fleet 守备队（leader=站）；敌对 → patrol；不敌对 → campaign clear；没兵可派 → 买 M/L 战舰。发展（可支配 ≥3000 万、工程名额同在线版：<2000 万 1 项…，两次开工隔 10 分钟）：扩建有经理、有货船、不缺货、不堆满、产品有蓝图、生产模块最少的站（≥2 亿一次 2 个）；≥6000 万再建新厂（优先能量电池→我方缺的货→精炼金属/石墨烯/硅晶圆…，没在产的，NPC 设计 template，建在总督府星区）。规模：货船 < 站数×2、有站的星区战舰 <2 → 买。买船预算 = 可支配 × 30%，每轮 ≤6 艘、同类 30 分钟一次。闲船只调没任务/没上级/不在舰队作战计划/没被指挥官亲自指挥/不在禁区的（防御时也会调有任务但没上级的战舰）。规矩（O.gov_chat，只认“以后/规矩/禁区/不要往…/避开…”这类立规矩的说法）：禁区（不派船、遇袭不管、停掉在那里的作战计划）、不惹某势力（遇袭不还手）、不建站、不买船、“N 以下自己决定/超过 N 报批”（估价超过的项合成 plan ask=true，走原来的 Gov.Ask_Later）、底线（gov_set reserve）；“有哪些规矩”“最近做了什么”“清空规矩”。估价：买船=船价×数量、扩建 800 万/个、建厂 2000 万、拨款=缺口。Collect_Own 的 stations 新增 $pids（产品 ware id）。✅ 验证通过（2026-11-08 用户确认）
- 普通 NPC 离线第三批（2026-11-05，npc_reply）：话题按钮（有活儿吗/最近消息/改善关系/雇你护航/你们卖什么；敌对时停火/求饶）。规则照在线版：委托——空间站缺货 → deliver（缺的货里均价最高的，数量≈30 万 Cr 货值、50~5000，报酬=货值 25%≥20% 下限，60 分钟），附近有敌人的站/战舰 → kill（2 万+1.5 万×敌船数，45 分钟），每个 NPC 每小时一单；外交只有空间站或 L/XL 战舰：relation（界面 <9、不锁定、该势力每小时一次，底价同 diplomacy.relation_floor，开价 ×1.3 友好/×1.6 其他）、ceasefire（界面 ≤-10，底价 30 万+5 万×(−界面−10)，开价 ×1.5）、license（police/tradesubscription，游戏标价不讲价，canhold=false 说不够格）；战斗飞船 hire（5~30 分钟，每分钟 S1500/M4000/L12000/XL25000 × 加价，每船每小时一次）。砍价：“便宜点/太贵”一次降到底价×1.0（友好）/1.1。威胁：弱小非战斗船交 30% 货（give_ware，每小时一次）并 -1 好感；战舰被威胁第二次 attack_player。海盗（buccaneers/scaleplate/yaki/loanshark/fallensplit）敌对时接通就要过路费（余额 2%，5000~50 万），玩家 player_paid → cease_fire；小战舰求饶要买命钱（3%）。帮他们打掉敌人/完成委托 +1 好感，夸一次 +0.5（每 NPC 每小时一次），骂 -1；加好感每势力每小时最多 +3。状态 state.__npc[id]（ledger/offer/pending/threats/seen）、state.__fac[势力]（ledger）也存进存档黑板（只留最近 40 个 NPC）。测试 tests/test_offline_npc.py 会拿 Python 的 actions.validate 复核离线给出的动作。✅ 验证通过（2026-11-08 用户确认）
- 2026-11-04 用户：夺船要先选中目标，可是选船时联系不了维克托、和维克托通话时又选不了船（而且地图里点选不等于 HUD 目标，Target_Watch 记不到）。已改：Collect_Own 给 world.own.capturables（玩家所在星区 60km 内、非自己的、iscapturable 的 L/XL 船，最多 8 艘，按距离；对象快照 md.AI_Comms.Globals.$CapList），capture 动作可带 target=编号 → 计划条目 $target_id → Plan_Capture 先在 $CapList 里按 idcode 找，找不到再用 $CapTarget（选中/最近选中）。Python subordinate._capture_item / 提示词“指挥官附近可以夺取的大船”；离线：说“夺船”列出附近大船 + 按钮“夺下 编号”，也认编号、船名、“那艘航母”。✅ 验证通过（2026-11-08 用户确认）
- 发布整理（2026-11-05，第四批）：INSTALL.md = 给别人看的安装说明（离线 4 步必做：装 Mod Support APIs → 复制 ai_comms → 关受保护的 UI 模式并重启 → 右键 AI 通讯；在线可选：Python + Pipe Server 源码 + pywin32 + permissions.json + Documents\X4_AI_Comms\config.json；命令表、总督规矩、常见问题、英文简介）。tools/make_release.py → dist/AI_Comms_v<content.xml 版本>.zip（ai_comms/ + 安装说明.md + config.example.json，不含 __pycache__/config.json），tests/test_release.py 检查。发版前改 content.xml 的 version/date（现在 012）。dist/ 已 gitignore
- 测试：tests/test_offline.py（LuaJIT 里跑真的离线大脑和 ai_comms.lua 的分流）
- 生效：新增了 Lua 文件、改了 ui.xml → **要完全重启游戏**

## 空间站生产明细（2026-11-06，借鉴 Station Architect：数据从游戏实时读，别编数字）
- 起因：用户装了 Station Architect（创意工坊 3827769999），问它怎么做到的；讨论后让 Claude 把“让 AI 看到真实生产数据”做进本 Mod。另两条思路（先预览再执行、执行前校验）本 Mod 早已有（计划面板 + subordinate.validate），没重复做。
- 2026-11-06 发现 GitHub main 停在 11-02，11-03~11-05 的成果只在桌面副本/游戏目录（以及 claude/m20-m23 分支）→ 已把桌面副本同步进 main（d93b45e），删了已撤回的输入法残留（5aaf70b）。**以后 main 是准**；开工先比对游戏目录 extensions\ai_comms 和 main 是否一致。
- MD（ai_comms.xml Collect_Own 的空间站表）新增：$obj（站对象，只给 Lua 用）、$wares=[table[$id,$name,$kind=product|resource,$stock=cargo.{w}.count,$target=cargo.{w}.target]]（产品≤6 + 纯原料，共≤14）、$pnow/$pwait/$pfull（生产模块在产/缺原料/仓库满，productions 的 isproducing/iswaitingforresources/iswaitingforstorage）、$wf/$wfopt/$wfcap（workforce.amount/optimal/capacity，近似值）。
- Lua（ai_comms.lua L.AddRates / L.AddStationRates，在 L.Encode 里编码前、分流离线前调用）：用游戏 UI 同款 C 接口补每种货的 $prod（GetContainerWareProduction 站,货,false 现在每小时产量）、$prodfull（同上 true，模块全开）、$cons（GetContainerWareConsumption false + Helper.getWorkforceConsumption 工人消耗，同 helper.lua 第 11893 行），工人用 GetWorkForceInfo(站,"") 覆盖，成功的站带 $rates=true。**一律删掉 $obj**（游戏对象不进 JSON）；任何一步出错 pcall 跳过。测试注入 L.rates_C 替身。
- Python：subordinate.station_production(x) 在 describe_assets 每座站下面加两行（模块/工人；货物库存/目标/每小时产耗/净值，标“不到两小时就会用光”“严重缺货”“快堆满了”“人手严重不足”）；部下和总督（governor 复用 describe_assets）提示词规则里各加一段“货物行是实时数据，以它为准”。旧版游戏端没这些字段 → 什么都不多说。
- 离线大脑（2026-11-06 第二步，用户要求“接进离线模式”）：ai_comms_offline.lua 新增 station_ware_problems(站)（原料：净值<0 且两小时内用光，或库存<目标 20%；产品：库存≥目标 90%，或一小时内堆满；没有 rates 的旧数据只按库存比例）和 ware_problem_text。
  · “汇报情况”（status_report）：最多 3 座有问题的站、每座 3 种货（按多久用光排序）+ 缺原料/仓库满停工的模块数；都正常且有实时数据 → “各站原料和库存都正常”。
  · 总督 O.governor：在算缺货分之前，把实时数据发现的问题并进 issues（同一座站合并到已有的 short_wares/products_full 条目，没有就新建），所以 Gov Scan 还没报的“快用光”也会处理；一小时内用光的原料 urgent=true，缺货分一次 +2（直接到“编船 + 查行情”那一档）。
  · 测试 tests/test_offline.py 末尾 4 个。✅ 验证通过（2026-11-08 用户确认）：/aimode offline 后问部下“汇报情况”，或 /aigovnow 看维克托有没有提前补货。生效要完全重启游戏（改了 Lua）。
- ✅ 2026-11-06 11:43 用户在游戏里测过“没什么问题”；debuglog（11:34 起）没有 `AI_Comms rates error`。复查方法：右键自己的空间站经理或找部下问“XX 站缺什么/产量多少”；debuglog 搜 `AI_Comms rates error`（有就说明 C 接口签名不对）。生效：改了 Lua → 完全重启游戏最稳（或 /reloadui + /refreshmd），改了 Python → 重启管道服务窗口。

## 2026-11-08 晚：云端验收审查（另一个会话）
- 审了当天 P0/P1 + 建造船看护的 MD/Lua/Python，修了 8 处（都在 md/ai_comms_fleet.xml、ai_comms.xml、ai_comms_actions.xml），tests/test_md_static.py 的 test_review_20261108_pitfalls 防回归：
  1. 卖船/调船员/卖船报价传给 Lua 的是 `'%s'.[$x.idcode]`（显示编号）→ ConvertStringTo64Bit 转不出组件 id，必定失败。**传给 Lua 的游戏对象直接放对象本身**（同 L.Quote 的 $container）。
  2. `lookup.faction.{'argon'}` 只认序号 → 买蓝图、折扣永远“找不到势力”。新 library Faction_By_Id（$fid → $fac：Find_Faction 再退回 `@faction.{'%s'.[$fid]}`）。
  3. 交易限制用 `$it.$buyown == null` 判断“没给”——MD 里 null == false，“对所有人开放”被当成没说。改成计划时算 $buyset/$sellset（typeof）。
  4. 会议用 `Globals.$Meeting?`——设成 null 后 ? 仍为真，散会/挂断后会议状态一直带给 Python。改成 `@Globals.$Meeting`。
  5. /reportoff 写的是 AI_Comms 的 Globals，Report_Tick 读 AI_Comms_Fleet 的 → 关不掉。改写 md.AI_Comms_Fleet.Globals.$ReportOn；Report_Tick 没基线时先 Report_Init。
  6. 雇建造船 `$near.{$c.cluster}`：find_cluster_in_range 距离表里本星系是 0 → 同星系的 NPC 建造船被漏掉。改成 `?`。
  7. CV_Watchdog 计数表键用裸 idcode（要以 $ 开头）；部署指令排在队列后面时不算卡死（查 $cv.orders）。
  8. 验收清单里“没有 /refreshmd”的说法不对（那是游戏自带调试命令）。
- 都✅ 验证通过（2026-11-08 用户确认）；验收清单 3.5 节列了优先复测项。

## 游戏内自检 /aitest（2026-11-08 晚，用户：不想在游戏里一个个手动测）
- md/ai_comms_selftest.xml（mdscript AI_Comms_Test，**新 MD 文件 → 完全重启游戏**）。聊天窗口 `/aitest`（可恢复的测试）、`/aitest full`（另外真买一张最便宜的模块蓝图、来回调一名船员）、`/aitest stop`。要先挂断通讯。
- 做法：Start 存好原模式、强制 offline（对话测试不花 DeepSeek 钱）、Pick_Fixtures 选测试船（闲着没上级）/测试站（运营中、优先非总部）/停在船坞的船；Tick 每秒推进 Globals.$Tests.{$Idx} 的第 $Phase 步。功能测试 = Send_Plan（把计划条目交给 AI_Comms_Fleet.Receive_Plan，格式同 Python/离线）→ 等 5 秒 → Exec_Plan（AI_Comms_UI.On_Plan_Exec，等于点“执行”）→ 从游戏读回核对 → 恢复。执行结果文字由 Fleet.Say_Line 在 AI_Comms_Test.Globals.$Run 时追加到 $Out（Out_Has 按整句比对）。同一项 90 次没结束判 FAIL（脚本报错卡住时）。
- 项目：env、data（include md.AI_Comms.Collect_Own）、chat×6（船：我能做什么/汇报情况/我的船都在哪/缺哪些蓝图；站：汇报情况；总督：有哪些规矩）、rename、tradeware、offers、grade、traderule（含“只给一个方向”识别）、discount、fund（1000 Cr 转回）、commander、cargo（1 单位来回）、sellquote（只报价）、blueprint（Lua L.TestBP → 报价；full 真买）、meeting、report、reportoff、watchdog、missions、routes；full 加 crew。
- 结果：debuglog 搜 `AI_Comms TEST`（每项一行 PASS/FAIL/SKIP/INFO + 读回的数值），最后 `AI_Comms TEST DONE`；聊天窗口同步，左下角汇总。用户跑完后 Claude stage debuglog 看。
- 顺手修：Plan_Commander 丢了 Python 给的 assignment（编到站的货船/矿船被当成 defence）。
- ✅ 2026-11-08 22:2x 第一次实测（/aitest + /aitest full）：19~20 项 PASS（对话 6 项、改名、贸易商品、对外交易、配装档次、交易限制、折扣、拨款、卖船报价、蓝图报价、会议、报告、/reportoff、看护都在游戏里验证通过）。跳过：cargo/crew（没有两艘停在一起的船）。发现并已修：
  · **transfer_money 的 result 会是负数**（站→玩家实测 -1000）：买蓝图因此判成“没付钱”→ 不给蓝图也不退款，用户白扣 68898 Cr。现在买蓝图/拨款/卖船一律按 player.money 前后差算；退款不够时 reward_player 补足。
  · **MD 里空字符串也算“有值”**：调出上级（commander=""）报“找不到上级：”；停止全部路线（$shipid=''）会当成停单船。Plan_Commander 用 $cmdid、Run_Route_Stop 判断 != ''。
  · 自检的 traderule 原来不恢复“只限同势力”：用户的「新纪元 防御平台 I」第一次跑之前是只限同势力，被改成了对所有人开放（已告诉用户）；现在测完按原样恢复。

## 开发测试通道（2026-11-12，用户：想让 AI 自己迭代开发、自己在游戏里测试检查）⏳ 待第一次实测
- 目的：Claude 不用用户动手，就能在游戏里发聊天命令（/refreshmd、/aitest、/gov、对 NPC 说话…）并拿到结果。用户只要把游戏开着（读好档、**不要暂停**）、管道服务窗口开着。
- 用法：用 device_commit_files 往 `X4-MOD\_deps\dev_io\cmd.json` 写命令（**每次换一个新 id**，同一个 id 只跑一次），然后 stage 同一文件夹里的结果：
  - `cmd.json`：`{"id":"n1","cmd":"aitest"}`（预设：ping / refreshmd / reloadui / aitest / aitest full / aitest stop / abort）；`{"id":"n2","chat":"/aigovnow","wait":30}`（发一条聊天命令再收 30 秒输出）；`{"id":"n3","steps":[{"chat":"/gov"},{"wait":3},{"chat":"汇报情况"},{"until":"维克托","timeout":120}]}`。步骤种类和说明在 python/ai_comms_core/devchan.py 开头。
  - `status.json`：管道服务活着没有（15 秒心跳）、游戏连上没有（game=connected 且 lua_alive=true 才能发命令）、正在跑哪条。**先看它**：heartbeat 很旧 = 管道服务没开；game=waiting = 游戏没开/没读档/Lua 还是旧版。
  - `result.json`：最近一条命令的状态（running/done/failed/timeout/aborted/interrupted）、每一步、期间 Mod 打印到聊天窗口的每一行（chat）、自检汇总（selftest：pass/fail/skip + 失败项）、debuglog 摘要情况。
  - `chat.log`：Mod 打印到聊天窗口的所有文字（带时间，NPC 的回话、[总督]、[自检] 都在里面）；`log_excerpt.txt`：命令期间 debuglog 里含 ai_comms 的行和报错行。
- 结构：Lua 一半在 ui/ai_comms.lua 的 `-- DEV-BEGIN` ~ `-- DEV-END`（直接用 SirNukes 的 Lua 管道接口和每帧回调，**不经过 MD**，所以 MD 改坏了也还能发 /refreshmd）；Python 一半是 ai_comms_core/devchan.py，由 ai_comms_server.main() 起一个线程，单独的管道 `x4_ai_comms_dev`（和正常对话的管道互不影响）。聊天命令 = Lua 调全局 `ExecuteDebugCommand(名字, 参数)`（和玩家在聊天窗口输入走同一条路）；不带 / 的文字 = 发 Chat_Window_API 的 text_entered 事件。输出靠 Lua 监听 `Chat_Window_API.Print` 转发。
- 只在开发者电脑上生效：Python 端要有 `_deps\dev_io` 文件夹才开管道；发布包（tools/make_release.py）不带 devchan.py、并把 Lua 的 DEV 段删掉（tests/test_release.py 检查）。
- 断线：游戏读档 / reloadui 后 Lua 会自己重连（刚加载 2 分钟内每 5 秒试一次，之后 30 秒）；Python 60 秒收不到游戏的任何消息就重建管道。游戏暂停时 MD 不走（自检不动）。
- 坑：SirNukes 管道接口的回调里不能再排新的读写（Close_Pipe 正在清队列，会死循环），Time.Set_Alarm 的回调里重设同名闹钟会被它自己删掉 → 重连和延迟执行都放在每帧回调 L.DevFrame 里。
- 测试：tests/test_devchan.py（Python 步骤机 + LuaJIT 里跑 Lua 那一半）。Windows 管道那几行（devchan._WinPipe：PeekNamedPipe 轮询）没法在云端测，**第一次实测如果 status.json 一直没出现，让用户看管道服务窗口里 `[dev]` 开头的行**。
- 生效：改了 Lua + Python → 用户要**完全重启游戏并重启管道服务窗口**一次；之后只改 MD 的迭代 Claude 可以自己 refreshmd + 自检。改 Python 仍然要用户重启管道服务（Claude 在用户电脑上运行不了程序）；改 Lua 可以试预设 reloadui（没实测过）。
- 2026-11-12 发现：debuglog.txt 最后修改还是 11-10，说明这两天游戏启动时又没带 `-debug all -logfile debuglog.txt`（已请用户在 Steam 启动选项里加回去）。没有它就看不到 MD 报错，只能靠 chat.log。
- 2026-11-12 还发现：桌面副本/游戏目录的 ui/ai_comms_offline.lua 是 11-12 改过的（另一个会话在做离线英文，旁边有 .bak），和 GitHub main 不一样，且 tests/test_offline.py::test_offline_english_orders_and_responses 在它上面不过（"Follow me" 的回复）。这次没碰它。
- `/aimoney`（2026-11-12 用户：新开了一个测试存档，没钱很多事做不了，要求暂时加回来）：加 1 亿 Cr。这次放在 md/ai_comms_selftest.xml 的 `<!-- DEV-BEGIN -->` ~ `<!-- DEV-END -->`（cue Dev_Money，自己听 Text_Entered），发布包会去掉（test_release.py 检查）。**通话中别用**（会被当成对 NPC 说的话一起发出去），先 /bye。新 cue → 要重启游戏才有。
- 下一步（用户已看过方案）：② 在线模式用假 LLM 回复做确定性测试；③ 专用测试存档（有两艘停在一起的船，补上 cargo/crew）；④ 试用电脑操控自动启动游戏、读档。

## 总督自动执行开关（2026-11-06，用户：有时候玩家想自己动手管理）
- 和 /aigov（整个停职）不同：关掉自动执行 = 维克托照常巡视，只把建议显示在左下角（[总督建议]，show_notification + 聊天窗口 + 日志簿），计划/报批/查行情一律不做；玩家跟维克托通话时他提的计划照旧走面板“执行”确认。
- 开关入口：通讯面板底部（总督在任时）“总督自动执行：开/关”按钮（ai_comms_ui.xml On_Gov_Auto）；聊天 `/aigovauto`；跟维克托说“我自己来管/别自动执行/只提建议”→ gov_set auto=false，“恢复自动/接着管”→ auto=true（在线 Python 和离线 gov_chat 都认）。
- MD：Gov.Globals.$Auto（Init 懒初始化 true）；Gov.Set_Auto（param null=切换、true/false=设定）；Gov.Set 认 $p.$auto；Send 给事件 $ev.$auto；On_Reply 在 not $Auto 时只显示 report、不执行；Collect_Own 的 $govinfo 加 $auto；UI.Refresh（正在通话才重画面板）。
- Python：governor.auto_off(ev)（旧游戏端没字段 = 自动）；event_text 开头加 ADVISE_TEXT（actions 留空、用“建议”口吻）；engine._governor 在 auto_off 时用 mem 的副本做校验（建议不记进 done，重新打开后不被 20 分钟去重挡掉），模型硬给的动作改写成“（建议：…）”，回复带 advise=true、actions=[]；chat_section 说明当前开关状态；validate_set 支持 auto。
- 离线：O.governor 的 advise（ev.auto 有值且为假）：去重记到临时副本；候选说明去掉“了”当建议，最多 5 条（"自动执行关着，我没动手。建议你：…"），actions 为空、advise=true。
- 测试：test_governor.py 末尾 3 个、test_offline.py 末尾 2 个、test_md_static.py 的 test_gov_auto_toggle_handles_null。
- 2026-11-06 12:17 用户实测：按钮只能关不能开。日志 `governor auto=null`：**MD 里 null == false 成立**，第一版 Set_Auto 写了 `$p == true or $p == false` → 按钮的 null 参数被当成“设为关”、把 $Auto 设成 null。已改：先 `(typeof $p) == datatype.null` 判断切换，结果存成真正的 true/false；Init 把 null 当“没设”恢复成 true；面板和 $govinfo 也把 null 当“开”。**以后 MD 里判断布尔参数都要先排除 null。** 修复✅ 验证通过（2026-11-08 用户确认）。
- 2026-11-07 用户：“通讯面板的总督自动执行按钮开关不见了”。查 debuglog：这次游戏里总督根本没在任（没有任何 governor 日志），而按钮只在 Gov.$On 时才画 → 看起来像丢了。已改：总督没在任时那一行显示“总督：未就任（点击开启）”按钮（On_Gov_On → Gov.Set table[$on=true]，没有空间站时 Set 会在聊天窗口说明），开了之后才换成自动执行开关。✅ 验证通过（2026-11-08 用户确认）
- 2026-11-07 用户追问：新档接管总部后总督也没出现。原设计要手动 /aigov（老存档早开过）。已改：ai_comms_gov.xml 新 cue Auto_Appoint（60 秒检查）——Globals.$Touched 为假且总督没在任时，Gov_Find 找到总部/第一座自己的站就 signal Set($on=true) 自动就任 + show_notification；Set 每次被调用都把 $Touched 设 true（玩家关掉后不再自动开）；Init 懒初始化 $Touched = 已在任 或 $Station 曾有值（老存档关掉的总督不会自己冒出来）。日志 `governor auto-appointed`。✅ 验证通过（2026-11-08 用户确认）
- 同时加了面板“AI 模式”一行：自动/在线/离线三个按钮（当前高亮、不能点），On_Mode → Panel_Say('/aimode xxx')（和聊天命令同一套处理），/aimode 现在也弹左下角通知。✅ 验证通过（2026-11-08 用户确认）。

## 新星区（2026-11-06 用户提出）——**已分到单独的仓库 zengweilong0511/X4-sectro-mod**
- 用户要求和 AI 通讯分开做。规划、交接说明都在那个仓库（docs/plan.md、CLAUDE.md）；这里的 docs/new_sector_plan.md 是旧副本，不再更新。

## 代码地图（部下/参谋相关）
- python/ai_comms_core/subordinate.py：部下 prompt（describe_assets：船、站、势力、作战计划、蓝图、船坞）、动作校验 validate → 合成 `{"type":"plan","items":[...]}`；notes = 被拦下的原因
- python/ai_comms_core/prompts.py：describe_event（主动来电/回执的事件文本）、_yes/_no
- md/ai_comms.xml：右键菜单、Send_Request、Collect_Own（world.own 的全部数据）、Report_Call / Proactive_Call（玩家自己的船来电要在白名单里加 evkind）
- md/ai_comms_fleet.xml：Receive_Plan（编号→对象、报价）→ On_Quote/Quote_Timeout → Finish_Plan（面板文字）→ Run_Plan（执行）；各 kind 的 Plan_*/Run_*/Watch_* 都在这里
- md/ai_comms_ui.xml：面板、Set_Plan（执行/取消按钮）；ui/ai_comms.lua：JSON、报价 L.Quote、派经理 L.AssignManager、输入焦点
- 新增一种计划的套路：subordinate.py 加动作说明+校验（_plan_item 分派、validate 的类型列表、needs_plan_fix 列表）→ fleet.xml 的 Receive_Plan / Run_Plan 分派 + Plan_X / Run_X → 要来电就在 prompts.describe_event 加文本、Proactive_Call 白名单加 kind → tests/test_subordinate.py 加测试

## 本地开发环境（Windows 示例）
- 克隆本仓库到任意目录；游戏 Mod 源码在 `extensions/ai_comms/`。
- 游戏安装根目录：设置环境变量 `X4_GAME`（未设置时 `deploy_to_game.bat` 等脚本使用常见 Steam 默认路径，可自行改 bat 或设 `X4_GAME`）。
- 部署：运行 `deploy_to_game.bat` 复制到 `%X4_GAME%\extensions\ai_comms`；依赖 SirNukes **Mod Support APIs**（创意工坊或 [x4-projects](https://github.com/bvbohnen/x4-projects) 源码）。
- 在线模式管道：`git clone` X4 Python Pipe Server 到 `_deps/X4_Python_Pipe_Server`（已在 `.gitignore`），在 `permissions.json` 里授权 `ai_comms` 管道名；双击 `start_pipe_server.bat`（`python -X utf8`）。
- 配置/记忆：`%USERPROFILE%\Documents\X4_AI_Comms\`（`config.json` 含 API Key — **勿提交**；模板见仓库根目录 `config.example.json`）。
- 调试日志：`%USERPROFILE%\Documents\Egosoft\X4\<你的 Steam 用户 ID>\debuglog.txt`（Steam 启动选项加 `-debug all -logfile debuglog.txt`）。
- 热键依赖 pynput（`start_pipe_server.bat` 会尝试安装）；SirNukes Hotkey API 需在 Pipe Server 的 `permissions.json` 里授权对应模块。

## 每次改动的流程
1. 在云端仓库改代码 → `python -m pytest -q tests`（应全部通过）
2. MD 改动用游戏自带 schema 校验（编译要 ~3 分钟，正常）：
   `tools/.xsd_cache/` 需要先从用户电脑 stage `X4-MOD\tools\.xsd_cache\{md,common}.xsd`，
   然后 `validate_md.validate(Path('tools/.xsd_cache/md.xsd'), files)`
3. commit + push 到 `zengweilong0511/X4-MOD`（commit 带 Co-Authored-By 尾注）
4. `deploy_to_game.bat` 或手动复制到 `%X4_GAME%\extensions\ai_comms`
5. 告诉用户如何生效：
   - 只改 MD → 游戏聊天窗口 `/refreshmd`
   - 改了 Python → 重启管道服务窗口
   - 新增 MD 文件 → 完全重启游戏
6. 出问题：stage debuglog.txt，grep `AI_Comms` / `ai_comms` / `=ERROR=`
7. 游戏开着时可以不等用户：用“开发测试通道”自己发 /refreshmd、/aitest 并读结果（见上面“开发测试通道”一节）

## 踩过的坑（别再踩）
- 游戏参考文件：双击 `extract_game_ref.bat` → `X4-MOD\_deps\game_ref\`（order.*.xml、scriptproperties.xml、用到 create_order 的游戏 MD），可直接 stage，不用整个 08.dat
- 9.0 的 MD 属性名要查官方 `libraries/scriptproperties.xml`（在游戏 08.cat/08.dat 里；可 stage 08.dat 解出 md/aiscripts/libraries 参考）
- 只有 check_value 的 cue 必须有 checkinterval（tests/test_md_static.py 会查）
- 表的字符串键必须以 `$` 开头、不能有空格：`table[{'abc'} = 1]` 会报 Invalid table key（2026-11-01 日志：地块尺寸表因此整个失效，已改成列表 Globals.$PlotList）
- `do_for_each in="@x"` 遇到 null 会报 “Evaluated value 'null' is not a list”：可选列表写成 `in="if @x then x else []"`；warelist（products / resources.pure）要用 `.list`，先判断 `.count gt 0`
- `faction.kaori` 在 9.0 不存在（Property lookup failed），已从 Faction_List 去掉
- MD 的字符串没有 contains/find 之类的属性（scriptproperties 里 string 只有格式化），要区分就多传一个变量
- 复盘工具：`python3 propcheck.py md/*.xml` 式的检查——把 MD 表达式里 `.属性名` 和 libraries/scriptproperties.xml 的属性词逐个比对（2026-11-01 用它查出 `$obj.manager` 不存在，应为 assignedcontrolentity.{controlpost.manager}）
- 舰队成员刚编入的 2 分钟内不按“被调走”处理（AssignCommander 可能还在排队），成员表带 $t
- 2026-11-01 晚第一轮实测（M16~M23）的结论：
  · “不弹执行按钮”主因：config.json 的 max_tokens=500，计划 JSON 被截断；DeepSeek 还会把动作写成它自己的函数调用格式 `<｜DSML｜invoke name=...>`。现在 config.load_config 强制 max_tokens ≥ 1500，engine._recover 把 DSML 转成 actions、从截断 JSON 里抠 reply；subordinate.needs_plan_fix 也会抓“答应调船/说已放面板却没动作”并让模型补一次（含 market_data 事件回复）
  · NPC 军舰（航母、战斗机中队、巡逻舰）编在舰队/势力任务里，单发 Escort 会被盖掉 → ai_comms_actions.xml 的 Follow_Watch：先 remove_object_commander，每 10 秒不在护送就重下，结束后 AssignCommander 还给原上级
  · 许可证只卖 police / tradesubscription 且标价 ≥ 1000（diplomacy.SELLABLE_LICENCES）：曾把“特使销售合同”当 1 Cr 卖了
  · 编入空间站的货船不动 = 原版规则（经理管理能力低 → 只在附近活动）；世界数据给了 mgrskill，提示词教经理用 market_query + trade_run（sell_at=自己的站，$own=true，卖出价门槛 1Cr）去远处进货
  · 右键自己的船时选中的就是自己 → Target_Watch 每 2 秒记住最近选中的外部船/站（Globals.$LastTgt，15 分钟内有效），Collect_Own 和 attack 命令都会用它
  · 船超过 50 艘时新船被截掉 → Collect_Own 船单：$Recent 优先，其余按距离，上限 80
  · 普通 NPC 的交易被 Python 拦下时，原因作为 notes（“交易：…”）显示在面板上（MD 显示为“（提示：…）”）
  · 2026-11-02：查行情的结果有时要等玩家再说一句才出来 → Report_Call 在“正和他通话但 Busy”时把事件排进 Globals.$EvQueue，Ev_Queue_Tick 空下来就发；market_query 时面板提示“正在查询行情”；On_Response / Report_Call 都写了 debuglog（reply id / event sent / queued），下次可按时间对
- 跨脚本 include 的 library（例如总督 include md.AI_Comms.Collect_Own）里面的 include_actions 和 `Globals.$x` 都是按**调用方脚本**找的：里面必须写全名 md.AI_Comms.Size_Of / md.AI_Comms.Globals.$YardSnap（2026-11-02 日志：Property lookup failed: Size_Of/Purpose_Of；YardSnap 曾写进总督脚本的 Globals）。要在别的脚本里做事就 signal 那个脚本的 cue（例如 Gov.Ensure_Actor）。tests/test_md_static.py 会查
- DeepSeek 思考模式会把 max_tokens 用光、正文为空（总督提示词长，2026-11-02 连续两次空内容）：engine._governor 第一次 max_tokens=6000、超时 45 秒，再空就带 thinking={"type":"disabled"} 重试；游戏端管道等待改成 90 秒
- 总督报批：动作带 "ask": true → Python 合成单独的 plan(ask) → Gov.Ask_Later（等 6 秒，让自动那份先报完价，避免 Fleet.$Pending 互相覆盖）接通玩家、走正常面板确认；玩家正忙就记进执行结果，下次再提
- 旧存档里 `Globals` 不会重跑 → 新全局变量一律懒初始化；正在运行的 cue 实例里也可能缺新变量（用 `$x?` 判断）
- SirNukes 右键菜单 API 曾被 uidata.xml 里的 `disable_interact_api` 关掉（已修）
- Simple Menu 面板频繁重建会让回调槽位错乱 → 渲染已做 0.4s 防抖；编辑框必须给 height
- `add_faction_relation` 必须带 `reason`
- 空间站距离要用 `bboxdistanceto`（中心距离可能好几公里）
- DeepSeek JSON 模式偶尔返回空内容 → 引擎已自动重试
- 面板输入焦点靠 Lua 调 `ActivateEditBox(cell.id)`，cell 从 SirNukes 的 `Tables.menu_data.user_rows` 里找（ai_comms.lua 的 FocusInput）；面板重建会销毁旧输入框并触发 onEditBoxDeactivated，所以 0.6 秒内的“未确认失焦”不算玩家按 Esc
- 面板按钮的 `$echo` 不要放游戏对象（参数会经过 Lua），放序号再到 MD 里的快照列表取
- `generate_loadout` 的 result 是“配置列表”，传给 add_build_to_construct_ship 要取 `.{1}`（否则报 Invalid loadout，造出来可能没装备）
- money × 小数会报 “Loss of data while converting floating point number to a money value”：先 `/1Cr` 变成数字算完再 `)i * 1Cr`，或用整数除法
- 造船配置档次 = 游戏配船界面的预设（08.cat 里 ui/addons/ego_detailmonitor/menu_ship_configuration.lua 第 3930 行）：低配 0.1 / 标配 0.5 / 高配 1.0 → generate_loadout level；生成不出装备就不下单
- 游戏 UI 的 Lua 都在 08.cat/08.dat（08.dat 才 52MB，可以直接 stage 后用 validate_md.read_catalog/extract 解）
- 改装（task=refit）：add_build_to_modify_ship（object=装备码头/码头/船坞，buildobject=船，loadout=generate_loadout 的 .{1}，immediate=true）；游戏会自动给船下 Equip 指令（libraries/parameters.xml 的 orders equip）；预付 Lua 报价的新装备全价，完工后按 船.value 的增加量只退不补（见下条）
- 付款方式与游戏 UI 一致：TransferPlayerMoneyTo(价格, 站) + 订单登记 price（menu_ship_configuration.lua 的 buttonConfirm）
- MD 里 generate_loadout 得到的 loadout 读不了 `.wares`（Property lookup failed），别用它估价。价格改由 Lua 报价：ai_comms.lua 的 L.Quote 用 Helper.getLoadoutHelper2(C.GenerateShipLoadout2, …, "UILoadout2", 站, 船或0, macro, 档次) + C.GetBuildWarePrice 逐件计价（同 menu_ship_configuration.lua），MD 的 Receive_Plan → $ai_comms_quote → On_Quote → Finish_Plan；Lua 3 秒不回就用估价（Quote_Timeout）
- 报不出价的造船/改装项一律不下单（不再用估价，也不再按 船.value 事后补扣——2026-10-31 这样多扣过用户每艘 79 万）；付的就是报价。改装预付新装备全价，完工按增值只退不补
- Lua 报价条目字段：$idx/$container/$ship/$macro/$level（第一次用 $key 时在游戏里读不到，原因未明；Lua 端两种写法都认，坏条目会把键名写进 debuglog）
- 计划执行/取消后发 event plan_executed / plan_cancelled 给提出计划的部下（只在正和他通话时），写进记忆；打招呼和事件回复里 subordinate.validate(allow_plan=False) 丢弃新计划
- 部下说“请点执行”却没给 assign/buy：engine 会带 FIX_PLAN_TEXT 让模型补一次（subordinate.needs_plan_fix）
- 买部署物（task=resupply）：add_build_to_modify_ship object=装备码头 buildobject=船 ammo=table[{宏}=补给后总数]——表里必须带上船上现有的 missile/countermeasure/deployable（.table），否则会被卸掉（同 interrupt.restock.xml）；站要 canbuildequipment.{ware}；Lua 报价 $ware/$amount → GetBuildWarePrice × 数量。可买的 ware：satellite_mk1/mk2、resourceprobe_01、waypointmarker_01（导航信标）、weapon_gen_mine_01~03、ship_gen_xs/s_lasertower_01_a
- 建站（plan kind=station，ai_comms_fleet.xml 的 Plan_Station / Run_Station / Watch_Station）：照游戏教程 scenario_advanced.xml + factionsubgoal_buildstation.xml 的做法——create_station（station_gen_factory_base_01_macro，safepos includeplotbox）→ set_build_plot paid → create_construction_sequence（停靠区+仓库+生产模块×N，connectors=有蓝图的 conn_base）→ event_object_construction_sequence_created → add_build_to_expand_station(object=站.buildstorage) → 建造船 DeployToStation（自己的，或雇 NPC：付 GetBuilderHiringFee 给那艘船，同 menu_map.lua selectCV）→ 3 秒后按 buildstorage.wantedmoney 拨款 → event_build_finished 汇报。模块都要 player.blueprints.{ware}.any.exists。（这是 design=custom 的自动拼装；默认 design=template 套 NPC 设计，见“空间站运营”条目）地块费 Lua：GetBuildPlotPrice(sector, UIPosRot, x,y,z, "player")，默认 4km 见方（同地图界面），付给星区所有者
- 部署 where=gates：每个星门前方 3km（create_position object=gate z=±3km max=1.5km，同 order.deployobjectsatgates.xml）各放一个，按顺序 create_order DeployObjectAtPosition（不 immediate，排队）。别用游戏的 DeployObjectsAtGates：它会在第一个门把同类全放光、无限循环、还自动去补货
- 部下回复带 notes（Python 校验拦下的原因，最多 3 条），MD 显示为“（参谋提示：…）”并写 debuglog——排查“计划没出现”先看这个
- Python 端的日志（[actions]/[plan]）只在管道服务窗口里，Claude 看不到；部下的对话记忆在 Documents\X4_AI_Comms\memory\<存档>\player_<编号>.json（已获准读取，不读 config.json）
- 新船建成：On_Build_Finished 攒到 Globals.$Fresh，8 秒后合并汇报，并让下单的部下 Report_Call 主动来电（event kind = ships_built）
- 夺船（plan kind=capture，ai_comms_fleet.xml 的 Plan_Capture / Run_Capture / Watch_Capture）：目标 = Collect_Own 记下的玩家选中目标 md.AI_Comms.Globals.$CapTarget；create_boarding_operation(faction.player, approach=30, insertion=80，同地图界面默认) → add_boarding_attacker（登舰船 behavior=targetengines + <marines amounts=每档 船.people.marines.{档}.count skills=entityrole.marine.tiers/>；掩护船 targetturrets 不带 marines）→ start_boarding_operation，其余由游戏 md/boarding.xml 处理（Board 指令、登舰艇、转让船只）。结果：event_object_signalled 目标 'boarded' / event_boarding_operation_removed 3 秒后看 isplayerowned。风险 = (200 - min(登舰战力×100/抵抗力, 200))/2，档位 20/30/50/80。MD 字符串里别写 %%，用全角 ％
- 空间站运营（2026-11-01）：Collect_Own 的 world.own.stations（id/产品/生产模块 productions.count/经理 assignedcontrolentity.{controlpost.manager}/money/productionmoney/编入的贸易船矿船）+ world.own.self。
  · 经理（Staff_Station → Lua L.AssignManager）：游戏里玩家站不会自动有经理（只有 upkeep 任务提醒）；照 menu_map.lua buttonCrewTransferConfirm：GetRoleTiers/GetRoleTierNPCs 取 service/marine 船员，按 GetPersonCombinedSkill(...,"manager") 挑最高，AssignHiredActor({personcontrollable=船, personseed=人}, 站, "manager", nil, false)，先 checkonly 返回 "" 才算可以。结果 ui 事件 'manager' → On_Manager。
  · 运营资金 = 站.productionmoney - 站.money，transfer_money 到站。WS_Done（新建/扩建完工）自动做一次；plan kind=staff 手动做。
  · 扩建（kind=expand）：Watch_Station 带 $expand=true → create_construction_sequence base=站.plannedconstruction.sequence（同 factionlogic_economy.xml），失败只报告不拆站。
  · 编入空间站（assign task=station_trade/station_mine，带 station 编号）：create_order AssignCommander（commander=站，assignment=assignment.trade/mining），同右键“分配给”。
  · 建站默认套 NPC 标准设计（design=template，Pick_Template）：get_god_production_construction_plan faction=阿尔贡/特拉迪/帕拉尼德 product=产品 multiple rawname → 有 stages 取 .finalsequence；每个模块都要 player.blueprints，否则记下缺得最少的并退回自动拼装（custom）——用户 2026-11-01 明确要求保持蓝图检查（原版玩法：缺蓝图去空间站买），不要放宽。地块尺寸表 Globals.$PlotSizes（键=设计 id 和名字，按 constructionplans.xml 坐标离线算：每轴 2×(最大|坐标|+800m) 向上取整到 km，最少 4km），Lua 地块报价支持 $sx/$sy/$sz。模块武器：generate_loadout sequence level=0.5 faction=player + apply_loadout（同 factionsubgoal_buildstation.xml）。Watch_Station 的 WS_Template 一秒后 signal WS_Sequence（WS_Sequence 用 check_any：序列生成事件 或 被信号）
  · MD 布尔值传到 Python 可能是 1/0：Python 端一律用 prompts._yes/_no，别写 `is True`
- 作战计划（M19，plan kind=campaign / campaign_stop / campaign_add，ai_comms_fleet.xml 的 Plan_Campaign / Run_Campaign / Watch_Campaign）：状态表存在 Globals.$Campaigns（表是引用，Watch_Campaign 实例改的就是它）；Collect_Own 给 world.own.factions（Faction_List 里存在的势力 + 玩家知道的它拥有的星区 + enemy）和 world.own.campaigns。WC_Tick 每 20 秒：清点舰队 → Campaign_Targets（find_ship/find_station + match owner 或 match_relation_to enemy；战舰→其他船→空间站）→ 没在打有效目标的船 create_order Attack（primarytarget, pursuetargets, allowothertargets, checkrelation=false 才会打非敌对势力）→ 星区清空进下一阶段。汇报 Report_Call kind=campaign_stage/done/failed/losses/stalled（Proactive_Call 已放行）
- 定期经营汇报（M20，ai_comms_fleet.xml 末尾 Ops_Tick / Ops_Check / Ops_Now / Ops_Toggle）：Ops_Tick 每 60 秒看一次 Globals.$OpsNext（首次读档后等 5 分钟，之后每 $OpsEvery=600s）；玩家在通话/等回复/关了来电 → 1 分钟后重试。空间站（有生产模块的）：no_manager / low_funds（money×3 < productionmoney）/ short_wares（resources.pure 里 cargo.count×5 < cargo.target）/ station_damaged（hull<70）；舰队：ship_damaged（hull<50，带 repairprice）/ idle（没 order 也没 commander）。一次只打一个电话：先第一座有新问题的站（站自己来电），否则受损最重的船（没有就第一艘闲船）。去重 Globals.$OpsSeen{'$'+idcode+'_'+类型} 30 分钟。Report_Call kind=ops_report（Proactive_Call 已放行），info = table[$scope='station'|'fleet', $name/$id/$sector/$manager/$traders/$miners, $issues=[table[$kind,...]]]，Python prompts.describe_ops_report 出文本；event 回复不带计划，玩家回话后部下再出 staff/station_trade/repair 计划
- 部下任务 repair（assign task=repair）：Do_Assign 找最近的非敌对、shiptrader.exists、canequipships、canequipclass.{船级别} 的站，create_order Repair（destination, hullpercent=100, repairall=true），费用由游戏 build.shiptrader 扣（同地图界面）；计划面板只显示 repairprice 估价，不预扣
- 舰队编组（M21，ai_comms_fleet.xml 的 Plan_Fleet / Run_Fleet / Plan_Fleet_Disband / Run_Fleet_Disband / Fleet_Join / Fleet_Tick）：成员 create_order AssignCommander（commander=领队，assignment=assignment.defence/attack/interception，同右键“分配给”），领队 = 玩家的船 / 空间站（只能 defence）/ player.occupiedship（Python 的 leader='player'）。状态 Globals.$Fleets（table[$id,$name,$leader,$role,$members=[table[$ship,$name,$ware,$wname]],$start,$lost,$recent,$pending,$reportat,$status]），同一领队一支舰队（再编就是加人）。Fleet_Tick 30 秒：成员没了/易主 → 记损失，20 秒后合并 Report_Call fleet_losses（来电人 = 领队，领队是玩家座舰时 = 第一个成员）；成员 commander 不再是领队 → 默默移出；领队没了 → fleet_leader_lost、status=leaderlost。补位：buy 条目带 $fleet（编号）→ Globals.$Builds 记录 $fleet → On_Build_Finished 调 Fleet_Join。解散：remove_object_commander + cancel_all_orders（之后没任务，M20 会当闲船汇报）。Collect_Own 给 world.own.fleets（leader 是 'player' 或 idcode）
- 情报（M22）：部下动作 market_query（不是计划，马上执行；Python subordinate.WARES 把中文商品名对到 ware id，最多 4 种，没给就查 DEFAULT_MARKET）→ ai_comms_actions.xml 转给 AI_Comms_Fleet.Market_Query：玩家已知、8 跳内（$ref.gatedistance.{星区}）的星区逐个 find_sell_offer / find_buy_offer（space=星区，wares=[w]，match_seller/match_buyer tradesknownto=faction.player），去掉敌对势力，每种取最便宜 5 卖家 / 最高 5 买家，附玩家货船每种商品的 cargo.{w}.max；站存进 Globals.$MarketSnap{'$'+idcode} → Report_Call kind=market_data（Proactive_Call 已放行）。Python：prompts.describe_market + market_routes（差价×min(载货量,存货,收购量)）；engine 把行情存 mem.state.market（req._market，带 age_min），market_data 事件的回复**允许**出计划但丢掉 market_query（防循环）。trade_run 计划：Plan_Trade_Run / Run_Trade_Run → create_order SingleBuy（locations=[买入站], maxamount, pricethreshold=买价×105％）+ SingleSell（locations=[卖出站], maxamount=0, pricethreshold=max(买价+1, 卖价×90％)），都不 immediate（排队，跑完回原来的默认任务）
- 外交谈判（M23）：NPC 动作 offer_deal（python/ai_comms_core/diplomacy.py：validate_deal 定底价/条件，describe 写进 NPC 提示词；actions.validate 调用；有交易时丢掉同轮 demand_payment）。MD：Collect_World 给 world.diplo（$licences = 对方势力 .licences 里 issellable 的：type/name/price/minrel/canhold=faction.player.canholdlicence.{$lic}/has=在 faction.player.heldlicences 里同 type 同 faction；$locked = isrelationlocked）。ai_comms_actions.xml：offer_deal → Set_Demand（带 $deal）→ 玩家点支付 → Pay 转账给对方势力后 signal Apply_Deal：relation=add_faction_relation（封顶 0.05）、ceasefire=set_faction_relation 到 $target（≈界面 -9）+ 该船 cease_fire、license=按 type 在 $fac.licences 里找 → add_licence faction=player licence=$lic（找不到退款）、hire=follow_player $seconds（MD 封顶 1800s）。限额账目（deal_relation 势力/小时、deal_hire 单船/小时）在 engine 收到 player_paid 时才记（state.pending_deal），拒付不占次数。权限：relation/ceasefire/license 只有空间站或 L/XL 战舰；hire 只有战斗飞船
- 通话头像（2026-11-02，用户选的方案 1）：游戏没有接口把 NPC 人脸画进 Simple Menu 面板。只 `<speak>` 不会弹头像（实测有声音没脸），要像 md/notifications.xml 那样 `play_cutscene key=(人物.facecutscene 或 'ShowPilot') targetmonitor=true` + `<param name="npcref" object=人物/>`。ai_comms.xml：Face_Actor（船=pilot，站=tradenpc 或经理）→ Comm_Face（接通/来电：原版招呼配音 2006/2001/2003/2005 + Show_Face 10 秒）；On_Response 每句回复 Show_Face 12 秒（不放语音）；Show_Face 先 stop_cutscene 上一段（Globals.$FaceCut），Hang_Up 也停。`/aiface` 开关。方案 2（借原版通话界面全程显示）没做
- 总督（M24，2026-11-02，用户要求：全自动、四类事都管、不设预算上限但留底线、总督=总部经理）：
  · md/ai_comms_gov.xml：Gov_Find（player.headquarters，没有就第一座有经理的站）、Set（/aigov 切换；gov_set 动作带 $on/$reserve/$every）、Tick（$Every 默认 600s，开启后 60 秒第一次）→ Push 队列 → Pump（3 秒；不 Busy、没有 Fleet.$Pending、玩家没在通话或 45 秒没说话 Globals.$LastReq 才发）→ Send（Scan 问题清单 + Threat_List + $Results，Collect_Own 以总督府为 $obj，event kind=governor_tick/alert/market，请求 id 记 $SentId，$InFlight）
  · AI_Comms.On_Response 按 id 认出总督回复 → Gov.On_Reply：report 才在聊天窗口/日志簿（upkeep）写“[总督]”；plan → Receive_Plan($auto=true) → Finish_Plan 不弹面板，按报价逐项检查 player.money - $Reserve（默认 100 万），够的 Run_Plan($auto) 执行；Run_Plan 里 $gov_run → Say_Line 写“[总督]”并记进 Gov.$Results（下次巡视告诉总督），不发 plan_executed；market_query → Market_Query($gov，以总督府为中心) → Gov.Market_Back → governor_market 事件
  · 总督请求在路上时玩家说话/接通：Send_Request 存 AI_Comms.Globals.$Deferred，总督回复/超时后 Flush_Deferred 补发
  · Alert：event_player_owned_attacked 记 Globals.$Threats（星区+势力合并，15 分钟），同一星区 300 秒一次 governor_alert
  · Report_Call：总督府来电的 ships_built/station_built/plan_* 改记进 Gov.Note（新资产 30 秒后提前巡视派活）；总督在任时 M20 经营汇报不打电话（Ops_Check 返回 'gov'）
  · Python governor.py：工作记忆单独存 npc_id="governor"（state.policy 长期指示、state.done 动作签名去重 20 分钟/大工程 1 小时、state.market、log）；validate：只许 assign/buy/build/expand/staff/campaign(clear 敌人)/form_fleet/trade_run/market_query，舰队/作战计划/隶属别人的船不调（修理除外），有站在施工不开新工程，一次最多订 6 艘船；engine._governor 处理事件，_chat 里总督府经理多一段 chat_section，动作 gov_policy（Python 自己改记忆）/ gov_set（交给 MD）
- 总督独立成人物（2026-11-02 用户定：名字“维克托”）：不再是总部经理。Gov.Globals.$Name；Gov_Actor = create_cue_actor(cue=Gov.Actor_Holder（永远不触发的 cue；第一次挂在已完成的 Globals 上没建出来）, select argon tag.crew, owner player) + set_object_name + add_actor_to_room 总督府.controlroom（同 npc_agent.xml），头像用他。接通：右键总督府“呼叫总督”（Add_Interact_Actions 用 Gov_Find 判断）或 `/gov` → AI_Comms.Start_Gov_Call：Target=总督府、Globals.$TargetRole='governor'；Send_Request 在 TargetRole=governor 时 role='governor'、npc id 'player:governor'、名字=维克托；Face_Actor 取 Gov.$Actor。Start_Call/Hang_Up/end_conversation/Proactive_Call 都会重置 TargetRole（Proactive_Call 在 $asgov 时设为 governor）。总督的巡视事件也用 role=governor。Python：subordinate.ROLES 含 governor，build_system_prompt 有总督开场；engine 里 is_gov = governor.is_governor(req)（role 判断），总部经理不再有总督动作。计划带 $gov：Receive_Plan（Execute 里按 TargetRole 填）→ Pending → Set_Plan/Run_Plan → Do_Assign。Report_Call：$info.$gov=true 的事件以总督身份来电（忙就排 EvQueue，最多 15 分钟）
- 2026-11-02 实测：用户没重启管道服务 → 旧 Python 不认识 role=governor，维克托被当成普通 NPC（向玩家要货、不认老板）。改了 Python 一定提醒重启管道服务窗口；当时的错乱对话已从 player_governor.json 清掉。维克托性格（用户喜欢）：直率、江湖气、敢顶嘴但最终服从、从不向老板要钱
- 2026-11-02 第二次实测：总督工作正常（巡视、自动编船、性格对路）。cue actor 没放进房间前 `.exists` 是 false → 名字没改、没进控制室、头像用了经理的：现在只判断变量非空，Face_Actor 判断 `.container.exists`。总督嘴上答应“规矩记下了”却没给 gov_policy → governor.needs_policy_fix 重试一次，还不给就把指挥官原话记成规矩（丢掉的“一千万以下自己决定”已手动补进 governor.json）。vanilla order.mining.routine 对 DAC-207 反复报 $ware null：原因是固体矿船被派到只有气体的星区（用户确认）。已修：Collect_Own 给 world.own.mining（6 跳内已知星区的 sector.resources.list，warelist 要 .list）、船单给 mtype（cargo.capacity.solid/liquid）和 pskill；subordinate 校验 mine 任务的星区必须有该矿船能采的矿，提示词标出“⚠所在星区没有它能采的矿”
- 侦察（assign task=scout，faction 可选，jumps 3~40 默认 20）：原版 Explore（order.move.recon.explore.xml）只在一个星区里转。Watch_Scout 每 10 秒：目标势力有已知星区（sector.owner）→ scout_found；船没任务时在已知星区 find_gate active，挑 exit.sector 未知、离船 gatedistance 最近的 → create_order Explore destination=[那个星区, 原点] radius 30km timeout 120s（useknownpath=false 能走没走过的路）；跳数到上限 limit、没有未知星门 exhausted、船没了 lost → scout_done。Scout_Report → Report_Call（Proactive_Call 已放行 scout_found/scout_done）
- 输入法自动切换（2026-11-02 试过两版都失败，**用户要求删掉，别再做**）：Lua 的 ffi 调 imm32 被游戏拦（Access to FFI function 'LoadLibraryA' is restricted）；改成单独管道 + Python 切 IME 也没成功。代码已全部撤回（桌面副本里还残留 python/ai_comms_core/ime.py、python/ai_comms_ime_server.py、tests/test_ime.py 三个没人引用的文件，2026-11-05 没有提交到仓库）
- 2026-11-02 日志：总督把 DAC-207（鼠海豚 矿物）改派去贫瘠海岸，但新船 ship.warebasket 是空的 → 原版 MiningRoutine 默认参数 warebasket.random 报 No wares、船原地不动。已修：Do_Assign 的 mine 明确传 warebasket（目标星区 resources.list 里 `$ship.cargo.{w}.max gt 0` 的矿；Basic 传单个 .random，Advanced 传列表；一种都没有就不下令），日志 `mine ... wares ...`。总督人物旧存档里还叫“洛敏 格拉泽”（创建时改名没生效）→ Gov_Actor 每次检查 knownname 不对就 set_object_name，日志 `governor actor renamed`。另有一条原版 NPC_State_Machines 断言（cue actor 没有 type/role），无害未处理
- 2026-11-02：船已造好，部下却一直说“还在排队建造”——Globals.$Builds 只在 event_player_build_finished 里删，事件漏了记录就永远留着。Collect_Own 现在每次核对 `$e.$build.exists and not iscancelled`，不成立就清掉（日志 `stale build record dropped`）。✅ 验证通过（2026-11-08 用户确认）
- 2026-11-02 第三次实测（日志）：SCA 抢劫者在总部星区骚扰半小时没人还手——patrol/清剿只打敌对势力，SCA 不一定算敌对；船长被打来电后让他反击，回“没有选中目标”。已修：ai_comms.xml 的 Track_Attacker（event_player_owned_attacked）记 Globals.$AttackedBy.{受害者}=table[$obj,$t] 和 Globals.$Attackers（10 分钟，最多 20）；Collect_Own 和受害者通话、没选中外部目标时，目标默认是 5 分钟内打它的船（tginfo.$attacker，Python 提示“正在攻击你的船”）；Campaign_Targets 把该星区最近的攻击者排最前（Attack 是 checkrelation=false）；总督遇袭记录带 hostile，不敌对时提示用 campaign clear 而不是 patrol。另：总督看到的指挥官余额小了 100 倍（credits = player.money / 1Cr 没加 `)i`，用户实有 600 多万，总督说 6.4 万），已改 `(player.money / 1Cr)i`。**都验证通过（2026-11-08 用户确认）**
- 2026-11-02：水虎鱼 UUD-449 被打来电 3 次，玩家每次让它撤退（dock），它又回去打——它在总督的清剿里，WC_Tick 每 20 秒给不在 Attack 的船重下攻击，盖掉玩家命令；而且 dock 停的是同星区（交火区）的太阳能厂。已修：Do_Order 成功后把船移出所有 $Campaigns 的 $fleet，记 md.AI_Comms_Fleet.Globals.$Manual.{船}=时间；Collect_Own 船单给 $manual（15 分钟），governor.validate 不调、提示词标“指挥官刚亲自下过命令”；dock 时本星区 10 分钟内有攻击者 → 停到别的星区里 gatedistance 最近的自己的站。✅ 验证通过（2026-11-08 用户确认）
- 2026-11-02 07:15 日志：/aimoney 后余额 3 亿（金额修复生效，总督看到 670 万）；水虎鱼撤退修复生效（移出清剿、停到别的星区的电池2）。总督加 3 亿后没花钱、只顾防御，且想把巡逻舰编进清剿被去重挡掉（“campaign 刚做过”，签名和巡逻共用 ship:X）。已改：campaign/campaign_add 用单独签名 camp:X 并逐船过滤；同星区已有清剿时 campaign 自动改成 campaign_add（GOV_PLAN_TYPES 加 campaign_add，提示词也加了）；职责 3 加“钱多时防御和发展同时进行”。清剿最后一艘船被玩家调走 → 计划 stopped（不误报全军覆没）。✅ 验证通过（2026-11-08 用户确认）
- 2026-11-02 07:29 日志：总督开始干活（3 艘货船编入站、买 1 艘集装箱船、派气体矿船、补资金）。但清剿 #2 因最后一艘船被玩家调走已 stopped，总督还记得它、反复 campaign_add #2 → “找不到作战计划”，没人打海盗。已改：提示词在没有计划时写明“目前没有正在进行的作战计划”；governor._check 里 campaign_add 指向不存在的计划 → 改成在遇袭次数最多的星区开新 campaign clear。✅ 验证通过（2026-11-08 用户确认）
- 2026-11-02 08:53 用户要求：发展要比 NPC 激进，不要“有站没完工就不开新工程”。参考了原版 factionlogic_economy.xml（每 15~20 分钟汇总各站缺货报告，按星区+邻区累计“缺货分”逐级升级：征用货船 3000 → 造货船 6000 → 优先货船 10000/17000；能生产且供给 < 需求 60％ 算生产问题：加生产模块 14400 → 建新厂 57600（且该星区供给 < 需求 90％、原料不缺）；供给 > 需求 120％ 拆厂；不同星区/商品的动作可并行）。已改 governor：同时在建上限按可支配资金（<2000 万 1 项、<1 亿 2、<5 亿 3、更多 4），在建的站本身不能扩建，两次开工至少隔一轮巡视（可支配 ≥1 亿一轮可开 2 项），去重改成按具体工程（project:build:产品:星区 / project:expand:站，1 小时）；职责 3 改成 NPC 式触发（反复缺原料→建原料厂/扩建，卖空→扩建，市场紧俏→建厂，钱多每轮至少一项发展）；提示词显示“工程名额”。
- 电池2 账户老是见底：能量电池只用阳光，productionmoney=0，站不需要运营资金，卖货收入经理自动转给玩家——账户低是正常的。总督却反复 staff_station“补拨”（实际 need≤0 一分没转）。已改：站描述在 opmoney=0 时说明“不需要运营资金、账户低正常”；有经理且 opmoney ≤ money 的 staff_station 直接拦下。✅ 验证通过（2026-11-08 用户确认）
- 2026-11-02 09:20 用户反映“总是返回空内容”，要求放开 token（DeepSeek 便宜随便用）。原因：普通对话（含和维克托聊天）用 config 的 max_tokens=1500，提示词长 + 思考模式把 token 用光。已改：config 默认/最低 max_tokens 12000、timeout 默认 45 上限 60；对话第一次 JSON 模式 60 秒，空了第二次 thinking 关闭 max_tokens 8000；补救重试也关思考；总督 GOV_MAX_TOKENS 32000/70 秒，第二次 8000/50 秒关思考；llm.chat 遇 HTTP 400 提到 max_tokens 自动降到 8192 再试；游戏端管道等待 90→150 秒，总督 InFlight 超时 120→160 秒。✅ 验证通过（2026-11-08 用户确认）
- 2026-11-02 10:00 管道服务崩溃：UnicodeDecodeError at position 65535——游戏发来的请求（总督世界数据）超过管道默认 64 KB 缓冲，消息被截断在 UTF-8 字符中间。已改 ai_comms_server.py：Pipe_Server(buffer_size=4MB)，read_message 循环 ReadFile 直到不再 ERROR_MORE_DATA，decode errors=replace（不再用 pipe.Read）。
- 2026-11-02 10:06~10:37 日志：管道 4MB 修复生效、没再崩；总督很活跃（买 10 艘 Boron 长尾鲨炮艇、一批矿船派去三圣殿 III/警惕凝视、2 艘矿船编入总部补 N 矿、能量电池跑单、开清剿 #5/#6/#7）。**新问题：清剿舰队打了 Boron**——WC_Tick 的 Attack 带 allowothertargets=true + checkrelation=false，会顺手打路过的中立船站（日志 TempRelationDropped：BOR 战斗机中队 0.0199 → -1），Boron 报复，Track_Attacker 又把 Boron 记成攻击者。用户已给总督定规矩“不对 BOR 作战、遇到一律避让”。已改：allowothertargets=false；Campaign_Targets 只纳入 `trueowner.relationto.{faction.player} lt 0` 的攻击者（SCA≈-0.003 算，Boron 0.02 不算）；船长通话时攻击者势力不敌对 → 提示词警告“还手会得罪整个势力，先提醒指挥官”。另：总督写独立的 repair 动作 → 自动转成 assign task=repair。✅ 验证通过（2026-11-08 用户确认）
- 2026-11-02 10:45 用户：说了不要往黑暗庇护所派船，维克托不听。日志：他自己的新命令其实照做了，但清剿 #6 正在打黑暗庇护所，WC_Tick 一直把舰队往那儿送，他还说“交给 #6”。已改：governor.avoid_sectors 从长期指示里认“不要/别/禁止…派/去/进…”+ 星区名（中英文都认）→ 提示词列“禁区”；_check 里拦下 sector 在禁区的计划项（修理除外）、campaign 去掉禁区星区；正在禁区打的作战计划自动加 campaign_stop（20 分钟去重）。✅ 验证通过（2026-11-08 用户确认）
- 2026-11-02 11:18 用户：买船、新船建成不要弹窗，只在原版左下角信息栏显示。已改 ai_comms_fleet.xml：新 library Say_Quiet（只 Chat_Window_API.Print，不 Add_Line 到面板）；buy 下单结果用 Say_Quiet；Announce_Later 去掉 show_notification 和部下 ships_built 来电，改 Say_Quiet，总督在任时 signal Gov.Note（照样提前巡视给新船派活）。
- 2026-11-02 11:24 用户定的通知规矩：**通知一律只显示在左下角（Chat_Window_API.Print），需要他拍板的才弹窗**。已改：所有 show_notification 删掉（fleet/missions/ai_comms/gov 全部，原处已有聊天栏输出；新委托补了一行）；扩建/建站/夺船/作战进度/补给/改装/舰队损失/侦察结果的 Say_Line → Say_Quiet（不进面板）；Report_Call 对纯汇报类 kind（ships_built/station_built/capture_done/fleet_losses/fleet_leader_lost/campaign_*/scout_found/scout_done）不再打电话（正和他通话时照常发事件）；Mission_Result 不再让委托人打电话。保留弹窗的：总督报批（Ask_Later）、计划确认面板、船被打来电（own_ship_attacked 问怎么办）、行情结果 market_data、经营汇报 ops_report、玩家主动接通。以后新加的通知按这个规矩来。
- 2026-11-02 11:48 更正：**原版左下角的信息栏 = show_notification 的消息条**；Chat_Window_API.Print 写的是聊天窗口，平时收着看不见（上一版把 show_notification 全删了，用户说左下角什么都没有）。用户嫌的“弹窗”是通讯面板弹出和打电话。现在：Say_Quiet = show_notification + 聊天窗口；总督的执行结果（Say_Line 的 $gov_run 分支）和巡视汇报（On_Reply report=true）也加 show_notification；任务/接通/来电/总督请示的 show_notification 已恢复。不打电话、不弹面板的规矩不变。
- 测试命令：聊天窗口 `/aimode`（切换 自动/离线/在线）、`/aiping`、`/aicalls`（开关主动来电）、`/ai`（开关面板）、`/aiops`（开关经营汇报）、`/aiopsnow`（立刻巡查）、`/aiface`（开关接通露脸）、`/aigov`（开关总督）、`/aigovnow`（总督立刻巡视）、`/aigovauto`（开关总督自动执行）、`/gov`（随时接通总督）

## 建造船雇佣修复 + 卡死自愈（2026-11-08，DSH 会话）
- 起因（用户在游戏里报）：总部扩建的工程船不来建设、建造菜单又不能取消/换船。查存档（`Documents\Egosoft\X4\<SteamID>\save\quicksave.xml.gz`，9.00）确认是原版 bug：建造模块还挂着 `constructionvessel` 连接（所以 UI 认为已指派、不给换船；"解雇建造船"又要求船上有一条 DeployToStation 指令），但建造船身上的 `DeployToStation` 临时指令丢了，只剩默认 FindBuildTasks。全存档 45 个有建造船的建造模块只有总部这一对缺指令。玩家（尤罗·朱古达）的总部在 Heretic's End（cluster_31，玩家所有），被卡住的是 boron 的 XL 建造船 TAB-731（job `boron_construction_vessel_xl_playeronly`，在 boron 区 9 跳外）。
- 直接修存档（已交付给用户，放在 save 目录，没覆盖原档）：
  - `save_003.xml.gz`：给该建造船补一条 `<order order="DeployToStation" state="started" temp="1">`（param station=总部），并把默认 FindBuildTasks 的 `state`/`syncpoint` 去掉（与正常"挂起"状态一致）。
  - `save_004.xml.gz`：删掉两边 `constructionvessel` 连接元素，让建造菜单重新出现"指派建造船"。
  - 注意：X4 存档每次保存会**重排所有对象 id**，不能跨存档用 id 定位对象，要按 code/macro/关系找。
- 本次改的 mod（`extensions/ai_comms/md/ai_comms_fleet.xml`）：
  1. `WS_Sequence` 雇建造船重写：计划点名的船先校验（在、是建造船、没被别的工地占用、没部署中）；再找**玩家自己的**建造船（`find_ship_by_true_owner ... sortbygatedistanceto`，不花钱）；最后雇 NPC 时只接受 `match_relation_to object="$Station" relation="dock"`、`find_cluster_in_range maxdistance=8`、排除了 `constructionmodule`/`isdeployedconstructionvessel`/`order.id == 'DeployToStation'` 的船。**计划里没有雇佣报价（hirefee=0）时绝不白雇 NPC 船**。旧代码漏了"已被别的工地占用"和距离判断，是这次挑中 9 跳外 DLC 建造船的根因。
  2. 新增顶层 cue `CV_Watchdog`（checkinterval 90s，2 分钟最多跑一遍；stations 用 find_station_by_true_owner checkoperational=false 找，**建造模块挂在建造仓储下面**：station.buildstorage.buildmodule，不是 station.buildmodules）：遍历玩家所有空间站的建造模块，发现"constructionvessel 在、没部署、`order.id != 'DeployToStation'`"就补一条 DeployToStation；同一轮补两次仍卡回原样 → `cancel_all_orders` + `disengage_construction_vessel` 解除指派并通知玩家手动派船；建造已不需要建造船却还挂着指派 → 直接解除。首次运行会打一行 `AI_Comms: CV watchdog active`（确认 /refreshmd 后新 cue 已加载），卡死处理时打 `AI_Comms: CV watchdog : ...`。
  - 测试：`python -m pytest -q tests` 238 passed；`tools/propcheck.py` 无未知属性；`tools/validate_md.py` 通过（需要 pip install lxml pytest lupa）。✅ 验证通过（2026-11-08 用户确认）（用户测试后反馈）。
  - 生效：改的是 MD → 游戏聊天窗口 `/refreshmd`（新加的 cue 如果没生效，重启游戏）。游戏目录和桌面副本已同步。
  - 复核（2026-11-08 独立评审）发现并已修：建造模块要经 `station.buildstorage.buildmodule` 访问（station 上没有 buildmodules）；`find_station_by_true_owner` 要加 `checkoperational="false"`（默认跳过施工中的新站）；雇船前先接手该工地**已有**的建造船（避免浪费雇佣费、避免重复下单）；自己/点名的建造船跳过 `commander` 非空的（不抢下属）；次数计数改成按建造船 idcode 的表。
## 总督谎报拨款（2026-11-10，用户：“总督说向其他空间站转了运营资金，实际上并没有，可能是因为我账上没有这么多钱”）✅ 验证通过（2026-11-11 用户确认）
- 原因：总督的汇报（reply）是在执行之前写的；Finish_Plan 自动执行时按“余额 - 底线”逐项检查，钱不够的项整项暂缓，而且只记进 Gov.$Results（下次巡视告诉总督），玩家看不到 → 玩家只看到“转了”。另外余额低于底线时 `$ic le $budget` 连不花钱的项（调船）也拦下了。
- 游戏端（ai_comms_fleet.xml）：自动执行时 staff 一定执行（派经理不花钱），拨款封顶 `$it.$cap` = min(缺口, 余额 - 底线)；Run_Plan 把它交给 Staff_Station（`$stcapped`/`$stcap`，玩家点“执行”的不封顶）；Staff_Station 按账户实际变化报数（`$mbefore - player.money`），没拨出去就说“运营资金没有拨……一分钱都没转”，只拨了一部分说“还差 N Cr 没拨”。不花钱的项（`$ic le 0Cr`）不受预算限制。因为钱不够没做的项合成一条“[总督]（账上钱不够，下面这些没有做：…）”显示在左下角 + 聊天窗口，日志 `governor deferred (no money)`。
- Python：GOV_RULES 加“汇报必须属实”（reply 说做了的事必须在 actions 里；拨款不报金额；可支配为 0 不安排花钱的事）；governor._check 在可支配 ≤ 0 且站有经理时拦下 staff_station（note“运营资金没有拨”）；governor.funding_correction → engine._governor：汇报提到拨款但这次没有 staff/fund 动作（没写或被拦）就在 reply 后面接“（更正：…）”并 report=true。**改了 Python，要重启管道服务。**
- 离线 O.governor：low_funds 且可支配为 0 → 不出 staff，进 stuck（“…可账上没有可支配的钱，没拨”）；缺口大于可支配 → “安排拨运营资金（…能拨多少拨多少）”；口气从“补了”改成“安排补”（到账多少看游戏的执行结果）。
- 测试：test_governor.py 末尾 5 个、test_offline.py 末尾 3 个、test_md_static.py 的 test_governor_funding_is_capped_and_reported_truthfully。md.xsd 校验 7 个文件全过。
- 还没做、可以考虑的：① Python 的去重（state.done）在游戏端因为没钱没执行时也记成“刚做过”，20 分钟/1 小时内不会再提（现在至少会告诉玩家没做）；② WS_Fund（建站拨建材款）按 min(需要, 余额) 拨，不看安全底线。

## 滞销还建同产品的厂（2026-11-10，用户：“同一个星区的电池工厂堆了 1 千多万的货卖不出去，它又在同星区建一个电池厂，这毫无意义”）✅ 验证通过（2026-11-11 用户确认）
- 原因：在线版总督建厂/扩建只看钱和工程名额，不看销路；“同一项工程一小时内不重复”过了之后，新厂还在施工（没有产品）时又会再建一座。
- Python governor.py：glut_products(req) = 滞销产品表（站货物明细里产品库存 ≥ 目标 80％、有模块仓库满停工 pfull、巡视问题里的 products_full）；_check 里 kind=station/expand 的产品在表里 → 拦下（note“…的货还卖不出去，再建/扩建…没有意义”）；新厂开工记 done["newplant:产品"]（保留 6 小时），该产品还没投产（不在任何站的 pids 里）之前不再建第二座；GOV_RULES 职责 3 加“建厂、扩建之前先看销路”；【当前情况】里加一行“滞销的产品”。顺手修：建站去重签名原来读 item.product（没有这个字段，实际只按星区去重），改成从 module 算产品。**改了 Python，要重启管道服务。**
- 离线 O.governor：同样的 glut 表；发展扩建跳过滞销产品，建新厂 can_build(p) = 有蓝图 + 没在产 + 不滞销 + 6 小时内没建过同产品（done 里 newplant: 保留 GOV_NEWPLANT）。
- 测试：test_governor.py 末尾 4 个、test_offline.py 末尾 2 个。这次没改 MD。
- 已经建起来的那座多余的电池厂不会自动拆（总督没有拆站动作），要用户自己决定留不留。

## 发布准备（2026-11-11，用户：想把 AI 通讯发到 Nexus 试水，发布前检查整理）
- 检查结果：294 个测试全过；7 个 MD 文件过 md.xsd；Mod 文件夹和发布包里没有 Key、没有个人路径。
- 改动（只在桌面副本，**还没推 GitHub、没部署到游戏目录**）：content.xml 版本 012 → 013、日期 2026-11-11、description 开头注明是中文 Mod；tools/make_release.py 不再打包已撤回的输入法文件（python/ai_comms_ime_server.py、ai_comms_core/ime.py，游戏端没有任何引用；源码和 tests/test_ime.py 还留着）；tests/test_release.py 加了对应检查和“每个 MD 都在包里”；重新生成 dist/AI_Comms_v013.zip（旧的 v012.zip 是 11-08 的，缺 selftest 和 11-10 的两处修复）；新增 docs/Nexus发布页.md（英文文案 + 中文对照）。
- 2026-11-11 晚用户答复：11-10 的两处修复已在游戏里验证通过；`/aimoney` 删除（ai_comms.xml 去掉了 Give_Test_Money 和 Handle_Player_Text 里的分支，原来的第二个分支 /aicalls 变成 do_if；md.xsd 校验通过）；**要加英文**。
- 用户定了：英文全做（界面 + 在线 + 离线），分三轮，每轮做完用户进游戏用英文界面试一次。还问了能不能用别的大模型 → 一起做了。

## 多语言 / 英文化（2026-11-11 起，分三轮）
- 机制：游戏自带的本地化。`extensions/ai_comms/t/0001-l044.xml`（英文）、`0001-l086.xml`（简体）、`0001-l088.xml`（繁体玩家，内容同简体），页号 **98201**。MD 里写 `{98201,编号}`，带参数 `{98201,编号}.[a, b]`（原版 notifications.xml 就这么用）；Lua 用 `T(编号, "中文原文")`（ReadText，读不到退回中文）。游戏按玩家语言自动选，没有对应语言时用英文。
- 语言标记：1 号文字，英文文件写 `en`、中文文件写 `zh`。ai_comms.lua 的 L.Lang() 读它，L.Encode 把 `$lang` 放进每条请求（Python 和离线大脑收到的是 `lang`）。
- 编号：1 = 语言标记；2~99 = ai_comms.lua；101 起 = MD 脚本。**第二、三轮离线大脑的文字另开页号（建议 98202），别挤进 98201。**
- **改 MD 时别再往属性里写中文字面量**（tests/test_i18n.py 会拦）：用 `python tools/i18n.py add "中文" "English"` 加一条拿编号；读代码用 `python tools/i18n.py show md/ai_comms_fleet.xml`（把编号换回中文）；`find 关键字` 找编号。debug_text 和 ai_comms_selftest.xml（开发用，只有中文）不受限制。
- 英文写法的坑：不用半角 `( ) { }`（游戏的文本文件把 (…) 当注释删掉、`{…}` 当引用），统一用 `[ ]`；`%s` 是按顺序填的，英文和中文的个数、顺序必须一致（所以有些英文句子语序有点别扭）；拼句子的片段靠开头/结尾的空格隔开（`'总督 ' + 名字` → `Governor `），没在游戏里确认过文本文件会不会吃掉首尾空格，**英文界面第一次测试时要看名字前后有没有粘在一起**。
- 第一轮（2026-11-11，已写完，⏳ 待游戏内验证）：6 个 MD 文件 637 条文字全部换成编号（换回中文后和改之前逐字相同，测试里有核对）；ai_comms.lua 9 条；Python engine._localize：lang=en 时在系统提示词最后加一段 EN_DIRECTIVE，要求给玩家看的文字用英文（提示词本身还是中文）。content.xml 版本 014。
  - 第一轮之后英文玩家的状况：界面、通知、计划面板是英文；在线模式 NPC 用英文回话；**离线模式还是中文**（离线大脑没动）；Python 直接生成给玩家看的备注（校验拦下的原因、“（巡视完毕，一切正常）”这类兜底句）还是中文。
  - 用户怎么测：① 中文照常玩，所有文字应该和以前一模一样（重点）；② 游戏语言切成英文重启，右键 → AI Comms，看面板、/aimode、/aigov 的提示是不是英文、有没有显示成 ReadText98201-xxx。
  - 生效：新增了 t 文件夹、改了 Lua → **完全重启游戏**；改了 Python → 重启管道服务。
- 第二轮（没做）：离线大脑 ai_comms_offline.lua 的台词模板（约 650 条长句）出英文版；Python 里直接给玩家看的备注/兜底句按 lang 出英文。
- 第三轮（没做）：离线大脑听懂英文命令（约 930 条中文关键词要配英文关键词；数量词、星区名/船名匹配、语序不同的句式要另写规则）；面板快捷按钮发出去的英文句子（{98201} 里的 “Status report” “Where are my ships” 等）要能被离线大脑认出来；INSTALL.md 英文部分扩写、Nexus 文案更新、去掉 content.xml 里的 “English in progress”。
- 其他大模型（2026-11-11）：llm.py 的 DeepSeekClient 现在对任何兼容 OpenAI /chat/completions 的服务通用——`thinking` 参数默认只发给 base_url 含 deepseek 的服务（config `thinking_param`: true/false 可强制）；服务端 400 指出 max_tokens / max_completion_tokens / thinking / response_format / temperature 不行时自动改掉重试并记住。只用本地假服务器测过（tests/test_llm_http.py），**没有拿真实的 OpenAI / Claude / Ollama 试过**。INSTALL.md 加了“用别的大模型”一节。
- 还没解决的：/aitest 还在发布包里（留作报 bug 用，只有中文）；仓库没有 LICENSE；这些改动只在桌面副本，没推 GitHub、没部署到游戏目录；dist/AI_Comms_v013.zip 是多语言改造之前的纯中文版（已删 /aimoney），源码现在是 014。

## 2026-11-11 晚：第一轮英文实测反馈 + 战舰数错
- 日志情况：**今天的游戏没有写 debuglog.txt**（文件最后修改是 11-10 21:56，今天的存档时间已经超过它）——大概是今天启动游戏时没带 `-debug all -logfile debuglog.txt`。这次是靠 `文档\X4_AI_Comms\last_prompt.txt`（最近一次发给模型的完整提示词）、`token_usage.csv`、`memory\<玩家名>\*.json`（对话记录）查的，这三样不依赖 debuglog，以后排查在线模式的问题先 stage 它们。日志和 X4_AI_Comms 两个文件夹的访问权限 2026-11-11 已获批。游戏语言切成英文后玩家名变成 Juro Topeka，记忆目录也换了一个（memory\Juro_Topeka），同一个存档。
- 英文在线模式实测可用：请求里带了 lang=en，提示词末尾有 LANGUAGE 段，经理用英文回话（玩家打中文时模型跟着回中文，算合理）。
- **战舰数错（用户：有 3 艘战舰，维克托说只有 1 艘）**：Collect_Own 的飞船清单上限 80 艘，按“新造的 → 离通话对象远近”排；用户有 80 多艘船（大半是矿船），远处的战舰被截掉，模型看不到编号就说没有。已改：① ai_comms.xml 排序改成 新造的 → **所有战舰（primarypurpose == fight）** → 其余按远近，并把没列出的数量放进 `world.own.fleetmore`；② subordinate.describe_assets 表头说明“共 N 艘，只列出 80 艘，另有 M 艘较远的民用船没列出”，并加一行“其中战舰 K 艘：[编号]…（问有几艘战舰以这一行为准）”；③ _deploy_list 去重（游戏端的部署物列表同一种东西重复十几遍，“Mine×13”一艘船说十几次，几十艘船多出上万字提示词）。⏳ 待游戏内验证。离线大脑没动（它读的是同一份清单，战舰同样排到了前面）。
- **英文界面按钮乱码**：没有截图和日志，按最可能的原因处理了——英文字体里没有 ● ▲ ▼ · 这些符号。英文文本现在只用 ASCII（当前模式按钮写成 [Auto]，翻页 ^ Earlier / v Latest，列表符号 - ，分隔符 |），test_i18n.py 有检查。另一个来源改不了也不用改：用户是拿中文存档切到英文看的，存档里存着的中文（通讯录里的联系人名字、总督名“维克托”、玩家自己起的站名“电子粘土”“微芯片”）在英文字体下就是乱码，真正的英文玩家不会遇到。⏳ 待用户再看一次；还乱码就要截图。
- 顺带发现、**还没处理**：token_usage.csv 里几乎每次“打招呼 / 部下对话 / 总督对话”后面都跟一条“(重试)”（11-09 之前就这样，不是这次改出来的）。engine._chat 第一次请求（JSON 模式）拿到的台词是空的才会重试，等于每句话把 4 万字的提示词发两遍。要看管道服务窗口里 `[llm] 第 1 次请求：台词为空，原文: …` 那一行才知道模型第一次回了什么。
- 上面“(重试)”的原因（用户贴了管道窗口的一行：`[llm] 第 1 次请求：模型返回空内容（finish_reason=stop，思考过程 120 字，max_tokens=12000）`）：不是 token 用光，是**对话请求用 JSON 模式时 DeepSeek 经常直接返回空正文**（打招呼这种不开思考的也一样；总督巡视那种“系统提示词 + 一条用户消息”的请求不受影响，所以猜和带着通话记录有关）。已改 engine._chat：第一次不用 JSON 模式（思考开关不变），空了再用 JSON 模式、关思考重试；_governor 没动。⏳ 待验证：看 token_usage.csv 里“(重试)”是不是基本没了，以及部下给计划时面板还出不出“执行”按钮（不用 JSON 模式时模型偶尔会只说话不给动作，原有的“补计划”会兜底）。
- 用户补充：当初用 JSON 模式就是因为部下**有时只说话、不给计划按钮**，要求修复或平衡。做法（2026-11-11）：第一次请求仍然不用 JSON 模式（省掉那次空请求），兜底加了一层——原来的 needs_plan_fix 只看**部下的回复**（提到“点执行”、答应调船却没动作）；新加 subordinate.needs_order_fix 看**指挥官说的话**：looks_like_order（有命令动词 _ORDER_ZH/_ORDER_EN，不是提问 _QUESTION，不是“别…/以后不要…”_NOT_ORDER），而部下没给任何动作、回复里也没有反问 → 用 JSON 模式、关思考补一次（token_usage.csv 里记作“补命令”），**补出了动作才采用**，否则保留原回复。总督立规矩的情况仍走 needs_policy_fix。代价：命令被漏掉时多一次请求，平时没有。⏳ 待验证：用量记录里“(重试)”应该基本消失，“补命令/补计划”偶尔出现；如果“补命令”出现得很频繁（说明不用 JSON 模式时模型经常漏动作），再考虑按“这句像命令就直接用 JSON 模式”分流。

## 2026-11-12 晚：开发通道实测 + 加速 mod
- 开发通道✅实测通过（ping、聊天命令、/aimoney、/aitest 全可用）。发命令的坑：**cmd.json 每次要用新文件名**暂存再提交（同名文件设备端会拿到旧内容）；steps 里只有 chat/wait/until/ping/reset/reconnect，没有 cmd；/aitest 的变体要在 ai_comms.xml 的分发条件里登记（现有 /aitest、full、stop、buyships）。
- 自检：Out_Has 现在用 $want2 同时认英文输出；新增 `/aitest buyships`（开发用，走正常买船流程订 2 艘小货船）。
- 加速 mod：游戏目录 extensions\ai_comms_devboost（仓库外，只给开发用）：libraries/wares.xml 的 diff 把所有 ship/module/equipment 的 production time 改成 1，实测买船不到 2 分钟造好。DLC 的船/模块没覆盖。生成脚本思路：读 _deps/game_ref/libraries/wares.xml，逐个 ware 写 replace。tools/extract_game_ref.py 现在也提取 wares.xml、defaults.xml、parameters.xml、buildmodule 宏。
- 完整自检（/aitest full，英文界面）：19 通过 0 失败；跳过 commander/cargo/sellquote/crew（需要闲着没上级的船、两艘停在一起的船、停在船坞的船）。英文界面下对话类测试只验证“有回复”，离线大脑还听不懂中文测试句（第三轮英文未做），所以回复是“没听懂”也算 PASS。
- 2026-11-12 21:5x 补测进度：commander、cargo、sellquote 已在游戏里 PASS（/aitest full 22 过 0 失败）；只剩 crew（小货船没船员舱位）。已买 2 艘 M 级货船 Mercury Vanguard，/aiprep 已把 S/M 船都派去同一个船厂（ARG Argon Wharf），用户说明天再测：等船停好直接 /aitest full。
- 新开发命令（selftest.xml 的 DEV 段）：`/aiprep`（整理测试船：清指令/上级，都去同一个船厂，前两艘装 20 能量电池；会暂停总督自动执行，下一次 /aitest 跑完恢复）、`/aitest buyships`（优先买 M 级货船）。自检期间也暂停总督自动执行（否则维克托会把闲船派走，导致 commander/cargo 被跳过）。
- 2026-11-13 晚审查（另一个会话）：桌面副本的 M25 + 11-12 离线英文 ai_comms_offline.lua 已合进 GitHub main。修了：① 指挥链路读的是不存在的 md.AI_Comms.Globals.$Offline（应为 UI 自己的 Globals.$Offline，且 /aimode offline 也算离线）；② 战情简报的“建议”一律说“补货”，改成照实写问题（文字 791 两个参数）；③ 空间站计数 find_station_by_true_owner 加 checkoperational="false"（扩建中的站会被漏掉）；④ 广播没预备队时的提示写明哪些船不算（文字 774；实测只有座舰一艘战舰时误报“都在作战计划或舰队里”）；⑤ 旧 bug：改名回执读的是改名后的 knownname（“把 阿格斯号 改名为「阿格斯号」”），先存旧名。
- M25（2026-11-14 打磨）：预备队只算没有当前任务的战舰，和面板「有 N 艘战舰待命」一致。空间站问题座数全算，面板仍只列 3 条。
