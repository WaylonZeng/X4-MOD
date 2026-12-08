# AI Comms 路线图与进度

> 维护约定：每做一个功能，先在本文件写「范围 / 验收标准 / 不做什么 / 回滚」，做完更新状态与验证结果。
> 状态：`未开始` → `实现中` → `已验证（2026-11-08 用户确认）` → `已验证` → `已回滚`。
> 每项交付必须过：`pytest` + 全部 MD 的 `tools/validate_md.py` 校验 + `tools/propcheck.py` + 独立复核；部署前留回滚快照（`_deps/rollback/<日期>/`）。

## 原则（用户定的规矩）

- 一切按原版规则：买船/建站/改装真扣钱、等真实建造时间，**不刷东西**。
- 通知只出现在左下角（`show_notification`）；需要玩家拍板的才弹面板。
- 动钱/动船默认走「计划面板 → 玩家点执行」，不默认自动执行；总督的自动执行为独立开关。
- 不能当场在游戏里验证的，明确标「待游戏内验证」，不装完成。

## P0（当前批次，按顺序做）

| # | 功能 | 状态 | 验收标准 | 不做什么 |
|---|---|---|---|---|
| 1 | 资产查询/定位 | 已验证（2026-11-08 用户确认） | ①「X 在哪」答出真实星区/任务/船体；②「哪几艘船闲着」列出空闲船（编号+星区）；③「哪些船受损」列出船体<90% 的船；④「我有几艘船/资产情况」给出总数/空闲/受损汇总；⑤ 只读，不产生任何动作；⑥ 在线与离线模式都支持 | 不查货物明细、不查装备完整度（留到后续） |
| 2a | 蓝图查询（只读） | 已验证（2026-11-08 用户确认） | ①「我有哪些蓝图」列出已拥有的模块蓝图与总数；②「缺哪些蓝图」列出可买但未拥有的模块蓝图；③「XX 蓝图多少钱/哪里卖」答出游戏实时价格与势力、是否需要许可证；④ 只读、不产生动作；⑤ 只在提到「蓝图」时附数据（省 token）；⑥ 在线与离线都支持 | 只覆盖**模块**蓝图；舰船/装备/武器蓝图留到后续；不含购买 |
| 2b | 蓝图购买 | 已验证（2026-11-08 用户确认） | ①「买 XX 蓝图」出计划（列价格/势力/许可证要求/总价）；② 玩家点执行才生效；③ 按游戏价真扣钱、钱付给卖蓝图的那方；④ 没许可证/已有的要拦住并说明；⑤ 不能刷蓝图；⑥ 一次最多 5 张，执行时再复核一次 | 不送蓝图、不打折、不绕过许可证与关系限制 |
| 3a | 日常操作：改名/追加资金/编入调出 | 已验证（2026-11-08 用户确认） | ① 船/站改名（≤40 字）；② 给站建造账户/运营账户追加资金（真扣钱、可核对到账）；③ 编入/调出下属 | 不动别人的东西；不刷钱 |
| 3b1 | 日常操作：货物转移/取消建造 | 已验证（2026-11-08 用户确认） | ① 船对船转移货物（按原版要求两船停靠同一处；数量按货量和空间封顶、失败放回）；② 取消玩家站正在进行的建造任务（同界面取消施工） | 不凭空造物；不取消不可中断的建造 |
| 3b2 | 日常操作：船员调动/卖船 | 已验证（2026-11-08 用户确认） | ① 船员从 A 调到 B（服务人员/陆战队，1~20 人）；② 卖船（按游戏船坞估值、船坞付钱；要求船停在有船舶交易商的空间站、不是座舰、没有改装单） | 不凭空造人/造钱；卖船必须走原版结算 |
| 4 | 长期贸易路线 | 已验证（2026-11-08 用户确认） | ① 指定一条“买站→卖站”的长期路线，船跑完自动循环；② 用游戏自己的单次交易指令（同右键菜单），不新造交易规则；③ 能查询正在跑的路线、能停止（单船或全部）；④ 船没了/易主会自动清理 | 不做自动定价、不做跨势力走私 |
| 5 | 可发现性 | 已验证（2026-11-08 用户确认） | ① 游戏内「AI 能做什么」清单（在线/离线都能看，在线不花 token）；② 面板加「我能做什么 / 汇报情况」按钮，没有建议时也显示示例指令；③ 没听懂时给「你可以这样说」示例 | 不改现有快捷按钮的行为 |

## P1（P0 完成后）

| # | 功能 | 状态 | 备注 |
|---|---|---|---|
| 6a | 站务配置 v1：贸易商品规则/全站交易开关 | 已验证（2026-11-08 用户确认） | ① 把某种货加入/移出站的贸易商品，设定允许买/允许卖/锁均价；② 全站对外交易开/关；③ AI 能查到站的额外贸易商品 | 暂不改价格（原版没有 MD 接口）；不碰别人的站 |
| 6b | 站务配置 v2：买卖限制/折扣 | 已验证（2026-11-08 用户确认） | ① 站级或单商品买卖限制（只和同势力 / 对所有人开放）；② 给某势力在你某座站上加折扣（力度=价格波动区间百分比 1~100，默认 60 分钟）并可取消；③ 说明原版无法“拉黑指定势力” | 改价格仍不支持（无 MD 接口）；折扣不默认永久 |
| 6c | 站务配置 v3：改价格 | 未开始 | 需要复刻 Station Architect 的 UI-Lua 调用；风险最高，暂缓 |
| 7a | 模块/装备配置 v1：站模块配装档次 | 已验证（2026-11-08 用户确认） | ① 设置空间站以后建模块的配装档次（低配 0.1 / 标配 0.5 / 高配 1.0，同游戏站务界面）；② 执行后读回 `moduleloadoutlevel` 验证（被别的脚本覆盖会说明）；③ AI 能查当前档次 | 对已建好的模块不追溯；不凭空加模块（不用 create_module） |
| 7b | 模块/装备配置 v2：按模块扩建 | 已验证（2026-11-08 用户确认） | ① 给现有站扩建指定模块（防御/停靠/仓库/居住/生产等，用已拥有的模块蓝图）；② 走真实建造流程（造价 + 建造船 + 施工时间），面板列预算；③ 正在施工的站拒绝 | 不加免费模块（不用 create_module）；船细配/站装备预设暂不做（MD 没有安全接口） |
| 8a | 游戏任务接入 v1：任务可见性/查询 | 已验证（2026-11-08 用户确认） | ① AI 能列出进行中的委托（名称/类型/报酬/期限/委托人/货物）；② 能列出当前待确认的委托；③ 委托本身已在原版任务列表里跟踪/导航/可放弃；④ 在线+离线都能查 | 不能替你接原版 NPC 的任务；不编造任务 |
| 8b | 游戏任务接入 v2：委托作为原版任务报价（offer） | 评估后暂缓（未实现） | 方案已确认可行（`create_offer` + 简报 + 接受后 `create_mission offercue=`，照原版教程任务写法），但与现有面板接受是两条路径，容易重复接任务/重复发奖励；要做需要重写接受流程并处理 offer 生命周期（拒绝/过期/存档/委托人消失） | 暂不做；等 8a 实机验收后按需再评估 |
| 9 | 每日经营报告 | 已验证（2026-11-08 用户确认） | 每 24 游戏小时自动一份（账户/船/站数量及变化、站务问题、长期路线、作战计划），/report 可立刻生成；只写聊天窗口和左下角通知，不弹面板 | 长文一次，不打扰 |
| 10 | 多 NPC 会议 v1（文本） | 已验证（2026-11-08 用户确认） | ① 总督可发起多人会议（经理/舰长上线）；② 回复按说话人逐行显示（每人一行、名字对）；③ 参与者上限 2 经理+2 舰长；④ 离线也有简短多人播报；⑤ 挂断/新通话会清掉会议状态 | 不做真正多路语音/多面板；token 成本要控制 |

| 11 | 指挥中枢（沉浸感） | 实现中（2026-11-13，待游戏内验证） | ① 不接通任何人也能打开作战室（Ctrl+Shift+X / `/cmd` / 面板按钮）；② 实时显示舰队时间、星区、账户、指挥链路、总督状态；③ 战备警报（自己船站遇袭 30 分钟内合并，最多 3 条）；④ 作战计划进度；⑤ 舰队编组 + 点“呼叫”接通领队；⑥ 空间站问题；⑦ 总督最近 2 条动态 + 上次巡视；⑧ 战情简报 `/sitrep` 写聊天窗口和日志簿，不花 token；⑨ 全频道广播：预备队集合/回防总部/原地待命，只动未编入舰队/作战计划/15 分钟内未被亲自指挥的战舰，20 秒冷却；⑩ 面板每 10 秒刷新 | 不替代原版地图/命令系统；不自动接管玩家正在打的舰队；不做语音 |
| 12 | 战术主显示 M26（指挥中心沉浸层） | 已放弃（2026-11-14 用户：主屏效果不理想，后续计划一并取消） | 不再做主屏、导播、总部显示包装、副屏头像 | 不要续做。指挥中枢 M25 保留 |

## P2（大工程，可选）

语音播报（TTS）→ 势力政治/战争全局谈判 → 长期叙事（记恩记仇/谣言/随机事件链）→ 地图/面板可视化（指挥中枢是第一步）。

## 变更记录

### 2026-11-13 · M26 战术主显示（规划）
- 范围：在 M25 数据层上增加总部「战术主屏 + 导播观测 + 副屏头像」；详细分期与试制项见 **`docs/cic_command_center_plan.md`**。
- 状态：**2026-11-14 放弃**。墙屏、目标监视器、全屏实时观测都试过，用户确认效果不理想，主屏和后续计划一并取消。试制代码已删除。不要续做。

### 2026-11-13 · M25 指挥中枢（沉浸感）
- 范围：给玩家一个“坐镇指挥”的作战室面板 + 战情简报 + 全频道广播，全部走游戏实时数据，不新增 LLM 调用。
- 改动：
  - `md/ai_comms_ui.xml`：
    - 新视图 `command`（面板标题“指挥中枢 · <玩家名>”，宽 660）：`Scan_Command` 只读扫描（船/战舰/受损/闲置、空间站问题、舰队、作战计划、总督动态、战斗警报），`Render_Command` 画行；舰队每行一个“呼叫”按钮（对象存 `$CmdScan.$fleetcall`，按钮只传序号）。
    - 新热键 `ai_comms_command`（Ctrl+Shift+X，可在扩展选项里改）；`Open_Command`、`On_Cmd_Action`、`On_Cmd_Call`、`Cmd_Tick`（10 秒刷新）。
    - `Sitrep`：按实时数据生成 6 行军情简报，`Chat_Window_API.Print` + `write_to_logbook`（upkeep，标题“战情简报（指挥部日志）”）+ 左下角通知。
    - `Broadcast`：`rally`/`defend`/`hold`；只选自己的非 XS 战舰、无上级、不在 `$Campaigns.$fleet`/`$Fleets.$members`、不在 `$Manual` 15 分钟内；`Escort`/`AssignCommander(defence)`/`Wait` 指令；20 秒冷却；结果写聊天+通知+日志。
    - `Cmd_Alert`：独立监听 `event_player_owned_attacked`，把遇袭按“星区+势力”合并进 `Globals.$CmdAlerts`（30 分钟、最多 8 条），总督关着也有警报。
    - 聊天面板底部加“指挥中枢”入口；`ai_comms.xml` 增加 `/cmd`、`/command`、`/sitrep`、`/brief`。
  - `t/0001-l044|086|088.xml`：新增 738–811 共 74 条文字（中/英/繁中；英文纯 ASCII，无半角括号）。
- 测试：
  - `python -m pytest -q tests` → **325 passed**（含把一条过时的离线英文测试断言改成接受 4 种随机台词）。
  - 全部 MD 的 `md.xsd` 校验 → 0 错误；`tools/propcheck.py` → 只剩既有的 `friend` 误报。
- 游戏内验收（重启游戏后 5 分钟）：
  1. `Ctrl+Shift+X` 或 `/cmd` 打开面板：能看到时间/星区/账户/总督/舰队/空间站，标题是“指挥中枢 · 你的名字”；
  2. 任意打一艘自己的船（或让海盗打），30 秒内重开面板，战备警报应出现该星区；
  3. 点“战情简报”：聊天窗口 6 行、左下角提示、日志簿“指挥部日志”各一条；
  4. 有闲战舰时点“预备队集合”：应看到 `[指挥频道] …N 艘战舰确认`，那些船开始跟随你；编在舰队/作战计划里的船不应被拉走；
  5. 点舰队行的“呼叫”：应接通领队并切回通讯面板；
  6. debuglog 搜 `AI_Comms: broadcast` / `sitrep` 应各有一条。
- 回滚：`_deps/rollback/` 下按日期留快照；或回退 `ai_comms_ui.xml`、`ai_comms.xml`、`t/*` 三个文件。
- 风险：面板行数较多（最多约 20 行），小分辨率下可能显示不全；`player.age.formatted.default` 的时间格式、`find_ship_by_true_owner` 在超大舰队下的开销要进游戏看。

### 2026-11-08 · P0-2a 蓝图查询（只读）
- 范围：只读查询：我有哪些蓝图 / 缺哪些模块蓝图 / 某个蓝图多少钱、哪里卖、是否需要许可证。在线与离线都支持；购买留给 P0-2b。
- 数据来源与游戏自己的蓝图交易菜单（`ui/addons/ego_detailmonitor/menu_trader_blueprintsorlicences.lua`）一致：
  - 已拥有：`GetNumBlueprints("","","")` + `GetBlueprints`（`UIBlueprint{macro,ware,productionmethodid}`）；
  - 可买：按势力 `GetNumWares/GetWares("module", false, 势力, "noplayerblueprint missiononly")`；
  - 价格：模块蓝图 = `maxprice`（其它类别是 `avgprice*10`）；
  - 许可证：`GetWareData(ware,"tradelicence")` + `HasLicence("player",lic,势力)`，没许可证的也列出并标注许可证名（`GetLibraryEntry("licences", 势力.licence)`）。
- 改动：
  - `ui/ai_comms.lua`：新增 `L.Blueprints(req)`（在 `L.Encode` 里 `pcall` 调用）。**只有聊天文本含「蓝图/blueprint」时才算**，普通通讯零开销；静态目录按会话缓存一次（`BP_CATALOG`）。cdef 与游戏自带界面逐字一致、逐条 `pcall`，避免和别的界面脚本冲突。结果挂在 `world.own.blueprints`（普通键，离线模式也能直接读）。
  - `python/ai_comms_core/subordinate.py`：`_blueprints` / `_blueprint_section`（只在文本含「蓝图」时附进提示词，省 token）；`validate` 明确拦下 `buy_blueprint` 并说明「购买下一步做」。
  - `ui/ai_comms_offline.lua`：新增 `O.blueprint_query`（在 `sub_chat` 步骤 2.6，`asset_query` 之后）；`asset_query` 遇到「蓝图」提前返回，避免把「我有哪些蓝图」当资产汇总；HELP 增加蓝图说法。
- 测试：`tests/test_subordinate.py::test_blueprint_section_only_when_asked_and_prices`、`tests/test_offline.py::test_blueprint_query`（缺哪些/多少钱/已有/买=未开放）。
- 验证：
  - `python -m pytest -q tests` → **248 passed**（2026-11-08）。
  - 本轮**没有改 MD**，所以不需要重跑 MD schema 校验（上一轮 6/6 通过仍然有效）。
  - 独立复核（md-reviewer）→ 无 BLOCKER；R1-R4 已修并回归：
    - R1：离线「蓝图」查询会吞掉真命令（「派 3 艘货船去贸易，别管蓝图」「买 2 艘货船，蓝图以后再说」「查一下行情，蓝图的事等等」）。修法：查询要有问句标记、且带命令词（派/跟着/改成/别管/以后再说/等等…）一律不拦；买蓝图意图单独判断（必须点名蓝图或说「买蓝图」）；新增回归测试 4 句。
    - R2：已拥有列表 300 条截断会让已买蓝图被当成“缺”（后期蓝图数含舰船/装备会超 300）。修法：拥有集不再用截断列表构建，收集时直接记全集。
    - R3：静态目录缓存了“有没有许可证”，本局买许可证/读档后失真。修法：目录只缓存 id/名字/价格/势力/许可证 id，许可证状态每次查询现算。
    - R4：势力列表补齐 fallensplit/yaki/loanshark/buccaneers/scaleplate/outlaw/holyorderfanatic，每势力单独 pcall（DLC 没开/不存在的 id 跳过）。
    - 报告：`docs/review/p0-2a_review.md`。
  - 部署：`ui/ai_comms.lua`、`ui/ai_comms_offline.lua`、`python/ai_comms_core/subordinate.py` 已同步到游戏目录，哈希与仓库副本一致。
- 游戏内验收步骤（3 分钟；在线 + `/aimode offline` 各一遍）：
  1. 问 `<某势力> 有哪些蓝图可买 / 缺哪些蓝图` → 报出模块蓝图名、价格、势力，且**不出计划按钮**；
  2. 问 `能量电池蓝图多少钱` → 报出游戏实时价格与卖家势力；若需要许可证会提示；
  3. 问 `我有哪些蓝图` → 报已有模块蓝图（第一次用会看到「共有 N 个蓝图」）；
  4. 反例：`买能量电池蓝图` → 应该明确说「买还没做（下一步）」，**不能**出计划；
  5. 随便聊一句不带「蓝图」的话 → 提示词里不应出现蓝图段（观察 token_usage.csv 的输入量应与以前差不多）；
  6. debuglog 搜 `AI_Comms blueprint error`（应无）。
- 已知风险 / 待验证：C API 调用在游戏里的实际返回（尤其 `GetWares` + `hasblueprint` 过滤和 `maxprice` 价格）只能进游戏验证；如果日志出现 `AI_Comms blueprint error`，把 debuglog 发我。
- 回滚：`_deps/rollback/baseline_20261108/`；或单独回退上述 3 个文件。

### 2026-11-08 · P0-1 资产查询/定位
- 范围：只读查询：某船在哪、哪几艘闲着、哪些受损、资产汇总、所有船位置。在线（Python 提示词）与离线（Lua 离线大脑）都支持。
- 改动：
  - `md/ai_comms.xml`（`Collect_Own`，约 878 行）：船只清单新增 `orderid`（任务 id）、`cmdn`（上级名称）、`assign`（隶属关系名）——原来只有 `order`（中文显示名）和 `cmd`（上级编号），无法稳定判断「空闲」。
  - `python/ai_comms_core/subordinate.py`：`_is_idle` / `IDLE_ORDER_IDS`；`describe_assets` 的船行加「空闲」标记、上级名称与隶属关系；提示词加规则「资产位置/状态只能引用清单，不要编，纯查询不提交动作」。
  - `ui/ai_comms_offline.lua`：新增 `O.asset_query`，在部下/总督对话里识别「在哪 / 哪几艘闲着 / 哪些受损 / 我有几艘船 / 我的船都在哪」并按真实数据回答；带命令词的句子（如「受损的船去修理」「闲着的货船去圣殿贸易」）不拦截。
- 测试：`tests/test_subordinate.py::test_asset_query_fields`（+ 更新 `test_new_and_building_in_prompt`）、`tests/test_offline.py` 新增 5 个（位置/空闲/受损/汇总/全部位置，另验证命令句不被拦截）。
- 验证：
  - `python -m pytest -q tests` → **246 passed**（2026-11-08，含两轮评审回归）。
  - `tools/validate_md.py` 全量 MD schema 校验 → **6/6 通过**。
  - `tools/propcheck.py` → 无新增未知属性（`friend` 是既有的关系枚举误报，改动前的文件也有）。
  - 独立复核（md-reviewer）→ 无 BLOCKER；两条 RISK 已修并回归：
    - RISK 1：离线查询会吞掉真命令（「派多少艘船去贸易」「把货船甲的任务改成待命」等原来能出计划，被当成查询）。修法：扩展命令词（派/改成/换成/调/跑单…）+ 分支 3/4/5 全部加 `not cmd_w`；新增回归测试覆盖 6 句命令。
    - RISK 2：三套「空闲」定义互相矛盾（资产查询说闲着、汇报情况不算、显示写「任务：保持位置」）。修法：合并成唯一的 `ship_is_idle`（`is_idle` 直接调用它），显示与 Python 端都先判空闲再显示任务。
    - 测试补强：整行断言（不再空断言）、离线 FLEET 加 `orderid/cmdn/assign`、补「船都在哪/查一下受损的船/帮我找货船甲」漏句。
    - 报告：`docs/review/p0-1_review.md`。
    - 复检残留（已修）：跟随/护航动词（过来/跟上/跟随/护航/护送/保护/守卫/编队）加入命令词，`找货船甲过来` 这类不再被拦；`船坞在哪` 不再当成船的位置；`行情 + 查询` 混句时 market_query 动作不丢（命令词加 行情/价格）。
  - 部署 → `md/ai_comms.xml`、`python/ai_comms_core/subordinate.py`、`ui/ai_comms_offline.lua` 已同步到游戏目录，哈希与仓库副本一致。
- 游戏内验收步骤（5 分钟）：① `我的船都在哪`；② `哪几艘船闲着`；③ `哪些船受损`；④ `我有几艘船`；⑤ `<某船名或编号>在哪`；⑥ 反例 `受损的船去修理` 应照旧给计划；⑦ 在线与 `/aimode offline` 各一遍；有错把原话 + debuglog 发我。
- 回滚：`_deps/rollback/baseline_20261108/`（本功能改动前的快照）；三个文件单独回退也行。

### 2026-11-08 · P0-2b 蓝图购买
- 范围：用计划面板买**模块**蓝图：Lua 按游戏蓝图交易的实时数据报价（每张的名称/价格/卖家势力/许可证），玩家点「执行」才扣钱；执行时 MD 再复核一次（没买过、许可证还在、钱够），按游戏价把钱付给卖蓝图的势力，再用游戏命令 `add_blueprints` 入库。一次最多 5 张。
- 改动：
  - `ui/ai_comms.lua`：`L.Quote` 新增 `part='blueprint'`（用 P0-2a 的目录 + 每次现查许可证；返回每张的价格/势力/许可证和总价，未授权则 ok=0）。
  - `md/ai_comms_fleet.xml`：`Receive_Plan` 新增 `blueprint` 种类 → `Plan_Blueprint`（去重/跳过已拥有/不认识的、限 5 张）；报价清单加 blueprint 项；`On_Quote` 收回报价（放在“单件价格”通用分支之前）；`Finish_Plan` 列出“买模块蓝图：名字…共 N Cr（付给卖蓝图的势力）”并计入预算；`Run_Plan` → `Run_Blueprint`（再复核 + `transfer_money` 给势力 + `add_blueprints` + 汇报，钱不够/缺许可证/已有都会跳过并说明）；总督自动执行的预算分支也加了 blueprint。
  - `python/ai_comms_core/subordinate.py`：`PLAN_TYPES` + `_blueprint_item`（只认“可买但还没有”清单里的 id 或名字、最多 5 张、无效的给说明）；提示词新增 `buy_blueprint` 动作说明；蓝图段说明改成“可以买”。
  - `ui/ai_comms_offline.lua`：离线“买 XX 蓝图”也会生成计划（有许可证的才给计划；缺许可证直接说明）；`item_text` 显示蓝图计划；顺手让“图纸”这个说法也触发蓝图数据。
- 测试：`tests/test_subordinate.py::test_blueprint_section_only_when_asked_and_prices`（buy_blueprint → 计划条目、无效名字给说明）、`tests/test_offline.py::test_blueprint_query`（买有许可证的蓝图 → 计划；缺许可证 → 不给计划并说明）。
- 验证：
  - `python -m pytest -q tests` → **248 passed**（2026-11-08）。
  - 全部 MD 的 schema 校验 → **6/6 通过**（2026-11-08，P0-2b 新增分支后重跑）。
  - `tools/propcheck.py` → 无新增未知属性。
  - 独立复核（md-reviewer）→ 报告 `docs/review/p0-2b_review.md`（结论见下方“复核”）。
  - 部署：`md/ai_comms_fleet.xml`、`ui/ai_comms.lua`、`ui/ai_comms_offline.lua`、`python/ai_comms_core/subordinate.py` 已同步游戏目录，哈希与仓库副本一致。
- 游戏内验收（5 分钟；在线 + 离线各一遍）：
  1. 问 `缺哪些蓝图` → 记下一张**有许可证、不太贵**的模块蓝图；
  2. 说 `买 <那张蓝图>` → 应出计划（面板列名字、总价），**不点执行不扣钱**；
  3. 点「执行」→ 账户扣钱（金额=面板总价）、有汇报；再问 `我有哪些蓝图`，那张应出现；
  4. 反例 1：买一张**需要许可证**的蓝图 → 应拦住并说明缺许可证（不给计划或计划标失败）；
  5. 反例 2：重复说买同一张 → 应提示已拥有，不再扣钱；
  6. 反例 3：余额不足时执行 → 不扣钱、不发货、有说明；
  7. debuglog 搜 `AI_Comms blueprint error` / `quote error`（应无）。
- 独立复核（md-reviewer）结论：**无 BLOCKER**；已按复核意见修掉这些风险：
  - **钱安全**（复核指出的唯一实际风险）：`transfer_money` 现在读 `result="$paid"`，只有钱真的付到才 `add_blueprints`；给完再验证 `player.blueprints.{$bw}.any.exists`，没入账会尝试把钱从势力退回来并在汇报里写明“购买没成功”。不会再出现“付了钱/没入账还报买了”的情况。
  - **混合批次**：一张蓝图缺许可证不再拖累整批——Python 侧先滤掉缺许可证/不在清单里的，只把能买的放进计划（MD 执行时还会再复核一次）。
  - **动态势力写法**：改用原版惯用的 `lookup.faction.{$id}`（gm_find_object.xml / tutorial_global.xml 同款），不再用不确定的 `faction.{}`。
  - **计划去重**：`append_to_list ... unique="true"`，重复说同一张不会把总价报大。
  - **离线否定句**：`别买蓝图/不要买蓝图` 不再当成购买指令。
  - 报告：`docs/review/p0-2b_review.md`。
- 与原版的一处简化（已知、记录在案）：原版是把钱付给“卖蓝图的代表所在的站/交易容器”，我们付给**卖蓝图的势力账户**（金额仍是游戏定价，钱没有凭空消失）。如果以后要做成完全一致，可以改成付给该势力的代表站。
- 风险/待验证：`add_blueprints` 在 9.00 的实际表现、计划面板重复点执行是否只扣一次、退款分支——只能进游戏验证。
- 回滚：`_deps/rollback/pre_p0-2b_20261108/`（本功能改动前的整包快照）。

### 2026-11-08 · P0-3a 日常操作（改名 / 追加资金 / 编入调出）
- 范围（3a）：① 给船/空间站改名（≤40 字）；② 给空间站的**建造账户**或**运营账户**追加资金（真从玩家账户扣、核对实际到账）；③ 把船**调出**上级 / 把船**编入**某上级（游戏默认分配）。全部走计划面板，点「执行」才生效。
- 改动：
  - `md/ai_comms_fleet.xml`：`Receive_Plan` 新增 `rename`/`fund`/`commander` 三种计划条目 → `Plan_Rename`/`Plan_Fund`/`Plan_Commander`（用玩家自己的船/站快照 `$byid`/`$stbyid` 解析编号）；`Finish_Plan` 加面板明细（fund 计入花费）；总督自动执行的预算分支也加了 fund；`Run_Plan` → `Run_Rename`（`set_object_name`）/`Run_Fund`（`transfer_money` 到建造仓库或站账户，`result="$paid"` 核对实际到账并在汇报里写清）/`Run_Commander`（`set_object_commander` 编入、`remove_object_commander` 调出）。
  - `python/ai_comms_core/subordinate.py`：`PLAN_TYPES` + `_rename_item`（船/站都能改，最多 40 字）、`_fund_item`（金额必须 >0 且不超过账户余额；part=build|ops）、`_commander_item`（上级可以是自己的船/站/player，空=调出，不能编到自己名下）；提示词加三个动作的说明。
  - `ui/ai_comms_offline.lua`：新增 `O.ops_daily`（离线也能说“把货船甲改名为海燕号”“给电池2拨款 50 万”“把货船甲调出”）；**不抢**原来的“派 2 艘货船编入本站”“给本站派经理拨款”流程；`item_text` 支持新计划类型的显示。
- 测试：`test_subordinate.py::test_daily_ops_plan_items`（改名船/站、超长名字、拨款、余额不足、编入/调出、编到自己）、`test_daily_ops_in_prompt`；`test_offline.py::test_daily_ops_offline`（离线改名/拨款/调出，且旧流程不被抢）。当前 **251 passed**（含复核后的回归补强）。
- 验证：
  - `python -m pytest -q tests` → **251 passed**（2026-11-08）。
  - 全部 MD schema 校验 → **6/6 通过**（2026-11-08）。
  - `tools/propcheck.py` → 无新增未知属性。
  - 独立复核（md-reviewer）→ **无 BLOCKER**；已按意见修掉 4 个问题 + 若干小问题：
    - **R1 名字被切坏（最高优先级）**：离线改名用字节级 `[%p]` 去标点会把多字节汉字的最后一个字节切掉（实测“把电池2改名为主电厂”变成“主电<乱码>”）。修法：改成整字去首尾空白/标点 + UTF-8 合法性检查，加了“主电厂”回归测试。
    - **R2 编入/调出语义**：直接用 `set_object_commander` 会绕过游戏自己的 `AssignCommander` 指令（不取消旧任务、不重新派活、不检查敌对/可达）。修法：编入改成和游戏右键“分配给…”一样发 `AssignCommander` 指令（带 commander + assignment + cancelorders=true；编到站时贸易船=trade、矿船=mining、其它=defence；编到船/玩家=defence）；调出保留 `remove_object_commander`（原版 md 自己也是这么用的）。汇报改成“已下令”，不再假装立刻生效。
    - **R3 在建站找不到**：`$stbyid` 的 `find_station_by_true_owner` 默认只找“已运营”的站，导致给在建站的建造账户拨款/给新站改名失败。修法：加 `checkoperational="false"`；执行时再检查一次 `isplayerowned`（防止站被打掉/易主后还照做）。
    - **R4 离线回复是裸 kind**：`item_text` 没有新计划类型的显示分支，离线会说“收到，长官。rename。…”。修法：补上改名/拨款/编入调出的中文显示，并在离线测试里断言回复文字。
    - 小问题也修了：给“派经理/拨款”保留原 flow、查询语气（“从哪调出来的”）不再生成拆编计划、金额支持 500,000/50万/五十万/一千 等说法、拨款没到账会有明确提示、总督自动执行不会自动改名/编队。
    - 报告：`docs/review/p0-3a_review.md`。
  - 部署：`md/ai_comms_fleet.xml`、`ui/ai_comms_offline.lua`、`python/ai_comms_core/subordinate.py` 已同步游戏目录，哈希与仓库副本一致。
- 游戏内验收（5 分钟；在线 + 离线各一遍）：
  1. `把 <你的一艘船> 改名为 <新名字>` → 面板出计划，执行后地图/资产列表里名字变了；
  2. `给 <你的站> 建造账户拨款 100 万`（或运营账户）→ 执行后账户余额增加、你的钱减少；再问站的情况能看到钱；
  3. `把 <某船> 调出` → 执行后它不再隶属原上级；`把 <某船> 编入 <你的另一艘船/站>` → 执行后有上级；
  4. 反例：给别人的站拨款、改别人的船名、编到自己名下、拨超过余额的钱 → 都要被拦住并说明；
  5. 旧的“派 2 艘货船编入本站”“给本站派经理拨款”照旧能用。
- 风险/待验证：`set_object_commander`/`remove_object_commander` 对船只后续任务的影响、建造账户到账显示、改名在存档里的持久化——只能进游戏验证。
- 回滚：`_deps/rollback/pre_p0-3a_20261108/`。

### 2026-11-08 · P0-3b1 日常操作（货物转移 / 取消建造）
- 范围（3b1）：① 船对船转移货物（原版规则：两艘船必须停靠在同一空间站/母舰；数量按“转出船上有多少、接收船剩多少空间”自动封顶；执行失败会把货放回原船、不凭空造货）；② 取消玩家空间站正在进行的建造/扩建任务（同游戏里的取消施工，已投建材不退）。
- 改动：
  - `md/ai_comms_fleet.xml`：`Receive_Plan` 新增 `cargo`/`cancel_build` → `Plan_Cargo`（两船同处停靠检查 + 货量/空间封顶）/`Plan_CancelBuild`（找站上“正在施工且可中断”的建造处理器）；`Finish_Plan` 加面板明细；`Run_Plan` → `Run_Cargo`（remove_cargo → 校验 → add_cargo → 校验 → 失败按差额放回，防重复/丢货）/`Run_CancelBuild`（`abort_build`，总督不自动取消）。
  - `python/ai_comms_core/subordinate.py`：`PLAN_TYPES` + `_ware_id`（中文货名→游戏 ware id，复用情报对照表）、`_cargo_item`（两船不同、货名可识别、数量≥0）、`_cancel_build_item`（站必须存在）；提示词加两个动作说明（含“两船必须停靠同一处”的原版规则）。
- 测试：`tests/test_subordinate.py::test_transfer_cargo_and_cancel_build_items`（正常转货、同船拒绝、不认识的货拒绝、取消建造条目）。当前 **252 passed**。
- 验证：
  - `python -m pytest -q tests` → **253 passed**（2026-11-08）。
  - 全部 MD schema 校验 → **6/6 通过**（2026-11-08，修完 B1/B2/B3 后重跑）。
  - `tools/propcheck.py` → 无新增未知属性（`dock.container`、`cargo.free.{tag}`、`buildprocessors`、`canabortbuild`、`abort_build` 都通过）。
  - 独立复核（md-reviewer）→ **发现 3 个 BLOCKER，全部已修并重跑校验**：
    - **B1 转移货物写错参数**：`add_cargo`/`remove_cargo` 没有 `amount` 属性（只有 `exact`/`min`/`max`），原写法 schema 校验直接报错、游戏里也等于没执行。修法：改用 `exact=` 并按原版用 `result=` 拿实际转移量，失败时按差额放回（不会凭空多货/丢货）。
    - **B2 找不到建造处理器**：`$station.buildprocessors` 是船坞造自己的船用的；玩家站的在建/扩建任务在**建造仓库**上（`$station.buildstorage`）。修法：排队中的建造用原版同款 `do_for_each $b in $station.buildstorage.builds.queued` + `abort_build container=$station.buildstorage build=$b`；正在施工的用 `$station.builds.inprogress` + `$b.buildprocessor` + `abort_build buildprocessor=... build=...`，游戏不允许中断时如实说明。
    - **B3 在建站根本看不到**：`Collect_Own` 的站快照默认只找“已运营”的站，在建的站到不了 Python，所以新建站的取消/拨款/改名都做不了。修法：站快照加 `checkoperational="false"`（同时修好了 3a 的拨款/改名对在建站的覆盖）。
    - 设计缺口也补了：取消建造以“排队中的建造”为主（原版界面同款），再尝试中断当前施工；总督不会自动取消建造/自动转移货物。
    - 其他风险同样修了：容量换算取整（`cargo.free` 是体积，要除 `ware.volume` 再取整）、复合货名不再被短别名抢走（反物质电池/智能芯片）、执行时再查一次船/站归属。
    - 报告：`docs/review/p0-3b1_review.md`。
  - 部署：`md/ai_comms_fleet.xml`、`md/ai_comms.xml`、`python/ai_comms_core/subordinate.py` 已同步游戏目录，哈希与仓库副本一致。
- 游戏内验收（5 分钟；在线）：
  1. 两艘船停靠同一站 → `把 <船A> 的 <货> 转给 <船B>（数量可选）` → 面板出计划，执行后 A 减少、B 增加；B 空间不足时会封顶或放回并说明；
  2. 两船没停在一起 → 应说明“原版不能转移货物”，不出可执行计划；
  3. `取消 <站> 的建造` → 面板出计划，执行后施工停止（已投建材不退）；
  4. 反例：站没在施工 / 任务不可中断 → 应说明，不硬来；
  5. debuglog 搜 `AI_Comms` 相关报错（应无）。
- 风险/待验证：**取消建造的建造处理器位置**（站在建任务可能在建造船/建造仓库链上，复核重点）、`dock.container` 判定、`cargo.free` 按运输类型封顶——只能进游戏验证。
- 回滚：`_deps/rollback/pre_p0-3b1_20261108/`。

### 2026-11-08 · P0-3b2 日常操作（船员调动 / 卖船）—— P0-3 收尾
- 范围（3b2）：① 船员从 A 船调到 B 船（优先服务人员，其次陆战队，一次 1~20 人；调动要时间）；② 卖船（按游戏自己的船坞估值函数报价，钱由船坞付进玩家账户；原版前置条件不满足会拦住）。
- 改动：
  - `ui/ai_comms.lua`：`L.Quote` 新增 `part='sellprice'`（`GetTotalValue(ship, true, shipyard)`，和游戏卖船界面同一函数）；新增 `L.DoSell`（和游戏界面一样调 `SellPlayerShip(ship, shipyard)` 交船，结果用 `sell` 事件交回）；新增 `L.TransferCrew`（`GetRoleTiers/GetRoleTierNPCs` 挑人 + `AssignHiredActor(target, nil, roleid)` 调动，先 checkonly 拿失败原因）；注册两个新事件。
  - `md/ai_comms_fleet.xml`：`sell_ship`/`crew` 两个计划类型 → `Plan_SellShip`（校验：自己的船、不是座舰、停在有船商的站、没有改装单；`sellprice` 报价）/`Plan_Crew`（数量夹 1~20）；`Finish_Plan` 列明细（卖船是收入、不计入花费）；`Run_SellShip`（写黑板 + 触发 Lua；总督不自动卖船）/`Run_TransferCrew`（写黑板 + 触发 Lua）；新增 `On_Sell` cue（成交后把船坞的钱 `transfer_money` 给玩家、清 pending；失败如实说明）和 `On_Crew` cue（汇报调动结果）。
  - `python/ai_comms_core/subordinate.py`：`PLAN_TYPES` + `_sell_ship_item`（找不到船/卖座舰要拦）、`_crew_item`（同船拒绝、人数 1~20、role 只认 service/marine）；提示词加两个动作说明（含卖船原版前置条件）。
- 测试：`tests/test_subordinate.py::test_sell_ship_and_crew_items`（卖船条目、未知船拦截、船员调动条目、同船拒绝、人数夹取）；`test_md_static.py::test_lua_events_match` 也覆盖了新 Lua 事件与 MD cue 的对应关系。当前 **254 passed**。
- 验证：
  - `python -m pytest -q tests` → **254 passed**（2026-11-08）。
  - 全部 MD schema 校验 → **6/6 通过**（2026-11-08，修完 B1/B2/B3 后重跑）。
  - `tools/propcheck.py` → 无新增未知属性。
  - 独立复核（md-reviewer）→ **发现 3 个 BLOCKER，全部已修并重跑校验**：
    - **B1 一份计划里多条卖船/船员会串台**：UI 桥只有单槽（`Globals.$SellPending`、单个黑板），多条卖船会“拿最后一艘的价格给前面的船付款”，多条船员只有最后一条执行。修法：Python 侧限制一份计划只能有 1 条卖船、1 条船员调动（多出来的给说明）。
    - **B2 幽灵付款/凭空造钱**：`SellPlayerShip` 没有返回值，原写法不管成没成都算成功；如果面板显示后船开走/卖了失败，MD 仍会把船坞的钱付给玩家（船还在 + 钱到账）。修法：Lua 卖完回查 `GetComponentData(ship,"isplayerowned")`，还是自己的就报失败、不付款；MD 执行前再查“船还停在能收船的船坞/码头（wharf/shipyard、有船商）”，付款用 `result=` 记实际到账，船坞钱不够会如实说明。
    - **B3 船员调动接口用错**：按身份调动时 postid 要传 `""`（不能传 nil）；而且用户点名的 role 被忽略（“调 5 名陆战队”会去挑服务人员）。修法：postid 传 `""`、有指定 role 就只调该 role；Lua 汇报“已安排”并给出实际人数/失败原因（调动要时间，不能立刻验证到岗）。
    - 顺带：船员调动也加了“总督不自动执行”的保护；卖船成功率/付款金额以实际为准。
    - 报告：`docs/review/p0-3b2_review.md`。
  - 部署：`md/ai_comms_fleet.xml`、`ui/ai_comms.lua`、`python/ai_comms_core/subordinate.py` 已同步游戏目录，哈希与仓库副本一致。
- 游戏内验收（5 分钟；在线）：
  1. 两艘你的船：`从 <A> 调 2 名船员到 <B>` → 面板计划 → 执行后（等一会儿）B 的船员数增加、A 减少；
  2. 把你的某艘船停在有船舶交易商的站（船坞/码头/装备码头），`把 <那艘船> 卖掉` → 面板显示船坞报价（不点执行不卖）；
  3. 点执行 → 船从资产里消失、账户增加的钱 = 面板报价；聊天窗口/左下角有结果汇报；
  4. 反例：卖座舰 / 船没停靠 / 站没船商 / 船正在改装 → 都要被拦住并说明；
  5. debuglog 搜 `AI_Comms sell error` / `crew error`（应无）。
- 风险/待验证：`GetTotalValue`/`SellPlayerShip` 在 mod 的 UI-Lua 环境里是否可用（不可用会报 `GetTotalValue unavailable`）；卖船后钱由 MD 从船坞账户支付、和原版 `TransferMoneyToPlayer` 等价性；`AssignHiredActor` 用于跨船调船员是否被游戏接受（失败会带原因汇报）——只能进游戏验证。
- 回滚：`_deps/rollback/pre_p0-3b2_20261108/`。

### 2026-11-08 · P0-4 长期贸易路线
- 范围：给一艘货船设“长期贸易路线”（买站 → 卖站 + 商品 + 数量），船跑完一趟会自动再跑下一趟，直到玩家说停；能查询当前在跑的路线、能停止（单船或全部）。复用**游戏自己的单次交易指令**（`SingleBuy`/`SingleSell`，同右键菜单），不新造交易规则。
- 改动：
  - `md/ai_comms_fleet.xml`：跑单计划条目增加 `$loop` 标记（长期路线用同一套验证和面板信息）；`Run_Trade_Run` 在设长期路线时把状态写进 `md.AI_Comms_Fleet.Globals.$Routes`（键 = `$`+船 idcode，存船/买卖站/货/数量/价格阈值/是否运回自己的站）；新增 `Route_Tick` cue（每 90 秒检查：船还在、还是玩家的、订单队列空了且没停靠时，重新排上 `SingleBuy` + `SingleSell`；船没了/易主就从路线表里清掉）；新增 `Plan_Route_Stop`/`Run_Route_Stop`（停单船或全部：删状态 + `cancel_all_orders`）。
  - `md/ai_comms.xml`：请求的 `world.own` 增加 `routes`（船编号/名字/星区/商品/买卖站/数量/是否运回自己的站），让 AI 能回答“哪些船在跑长期路线”。
  - `python/ai_comms_core/subordinate.py`：新动作 `trade_route`（和 `trade_run` 同样参数，需先查行情，一份计划只能设一条）与 `route_stop`（船编号可省略 = 全部）；提示词加动作说明；`describe_assets` 列出正在跑的路线。
- 测试：`tests/test_subordinate.py::test_trade_route_and_stop_items`（路线复用跑单验证 + loop 标记、没查行情拒绝、停单船/全部、未知船说明）。当前 **255 passed**。
- 验证：
  - `python -m pytest -q tests` → **256 passed**（2026-11-08）。
  - 全部 MD schema 校验 → **6/6 通过**（2026-11-08，修完 B1/R1-R6 后重跑）。
  - `tools/propcheck.py` → 无新增未知属性（只剩既有的 `friend` 关系枚举误报）。
  - 独立复核（md-reviewer）→ **1 个 BLOCKER + 6 条风险，全部已修**：
    - **B1（致命）停靠判断把循环掐死**：跑完一趟时船正停靠在卖站、订单队列已空，原 tick 里“停靠中就跳过”的分支让路线**只跑一趟就永远不动**。修法：删掉停靠判断（有指令在跑已能覆盖“正在交易”），改用 `$lastissue` 时间间隔（45 秒）防抖。
    - **R1 站没了**：tick 重排前不检查买卖站是否还在，站被打掉会每 90 秒报错。修法：加存在检查，站没了就移除路线并左下角通知。
    - **R2 行情变了会无声空跑**：价格阈值是设路线时冻结的，行情变了会一直失败。修法：记录重排次数，连续 12 次没成交就停掉路线并通知“行情可能变了，请重新查行情”。
    - **R3 手动取消会被偷偷重排**：已记录为设计说明——要停请用 `停止长期路线`，不要手动取消订单（文档里写清楚）。
    - **R4 停止单船会误停全部**：目标船在面板显示后消失了会掉进“全部停止”分支。修法：计划条目同时存船编号字符串，船没了也能精确移除；只有船还在且是玩家的才取消指令。
    - **R5 同一艘船重复设路线**：修法：同一艘船已有路线时拒绝并提示“先让它停”；路线总数上限 20。
    - **R6 总督自动执行**：`trade_route`/`route_stop` 零成本会被总督自动计划执行。修法：这两类在总督自动执行时跳过。
    - 小问题也修了：`world.own.routes` 的“空闲”判断（空队列也算空闲）、路线运行时长字段；离线大脑也支持“有哪些长期路线 / 停止长期路线”（查询在跑的路线、停止全部走计划面板）。
    - 报告：`docs/review/p0-4_review.md`。
    - **复核后补修（回归）**：`$reissues` 计数在成功跑完一趟后没有清零，会把健康的路线当成“连续 12 次没成交”误停。修法：重排时如果船正停在卖站且货已卖空（= 上一趟成功），计数清零，只有连续空跑才累计。
    - 已知限制（暂不做，记在案）：没有“暂停路线”动作——要停请用“停止长期路线”，手动取消路线里的订单会被 90 秒后重新排上；总督自动执行不会创建/停止长期路线（已加 `$auto` 保护）。
  - 部署：`md/ai_comms_fleet.xml`、`md/ai_comms.xml`、`python/ai_comms_core/subordinate.py`、`ui/ai_comms_offline.lua` 已同步游戏目录，哈希与仓库副本一致。
- 游戏内验收（5 分钟；在线）：
  1. 先 `查一下 <某商品> 的行情` → 记下买站/卖站编号；
  2. `让 <货船> 长期跑 <买站>→<卖站> 的 <商品>` → 面板出计划（含“长期路线”说明）→ 执行；
  3. 看船跑完一趟后是否**自动再跑下一趟**（约 1~2 分钟游戏时间内应能看到重新出发；可开船的命令队列确认）；
  4. 问 `有哪些长期路线 / 哪些船在跑长线` → 应列出船名、买卖站、商品；
  5. `停止 <船> 的长期路线`（或 `停止全部长期路线`）→ 船取消指令停下，再问路线清单应为空；
  6. 反例：没查行情就设路线、给非货船设路线 → 应被拦住并说明。
- 风险/待验证：Route_Tick 的重排时机（订单队列空/停靠判断）、价格阈值漂移后路线可能停下不动、手动取消订单会被下一次 tick 重新排上（要停请用 `route_stop`）——只能进游戏验证；复核意见会补进本文件。
- 回滚：`_deps/rollback/pre_p0-4_20261108/`。

### 2026-11-08 · P0-5 可发现性（P0 收尾）
- 范围：① 游戏内「AI 能做什么」能力清单（在线/离线一致，在线直接回答不花 token）；② 面板上一个「我能做什么」按钮 + 「汇报情况」按钮（不改原有按钮行为），且没有建议时也显示示例指令；③ 没听懂时回复里带「你可以这样说」示例。
- 改动：
  - `python/ai_comms_core/subordinate.py`：新增 `CAPABILITIES`（覆盖 P0 全部能力）、`is_help_query`、`capabilities_text`；`engine.py` 在部下对话里识别“帮助/你能做什么/命令列表/怎么用…”时**直接返回能力清单**（不调用大模型）。
  - `ui/ai_comms_offline.lua`：重写 `HELP`（旧文案还写着“买蓝图还没做”），覆盖资产查询/蓝图/日常操作/贸易路线/作战等；没听懂时追加“说'帮助'看我能办的全部事，或点面板上的'我能做什么'”并给示例建议（帮助/我的船都在哪/缺哪些蓝图/汇报情况）。
  - `md/ai_comms_ui.xml`：面板新增一行「我能做什么」（发送“你能做什么？”）与「汇报情况」按钮；建议快捷指令在没有 AI 建议时默认显示「我的船都在哪 / 缺哪些蓝图 / 我能做什么 / 汇报情况」。
- 测试：`tests/test_engine.py::test_help_answer_without_llm`（不调用大模型、清单含新能力）、`tests/test_offline.py::test_help_and_unknown_examples`（离线帮助含新能力、没听懂给示例）。当前 **258 passed**。
- 验证：
  - `python -m pytest -q tests` → **258 passed**（2026-11-08）。
  - 全部 MD schema 校验 → **6/6 通过**（2026-11-08，补修后重跑）。
  - `tools/propcheck.py` → 无新增未知属性。
  - 独立复核（md-reviewer）→ `docs/review/p0-5_review.md`（P0-5 本体无 BLOCKER；2 个必须修的缺陷已修，另揪出 P0-4 的 `$reissues` 回归也已修）。
  - 部署：`md/ai_comms_ui.xml`、`ui/ai_comms_offline.lua`、`python/ai_comms_core/subordinate.py`、`python/ai_comms_core/engine.py`、`md/ai_comms_fleet.xml` 已同步游戏目录，哈希一致。
- 游戏内验收（3 分钟；在线 + 离线各一遍）：
  1. 打开通讯面板 → 应看到「我能做什么」「汇报情况」按钮和至少 4 个示例指令按钮；点「我能做什么」→ 回复一页能力清单；
  2. 聊天里问 `你能做什么`（在线/离线）→ 都给同样的清单（在线不该卡顿）；离线问 `帮助` 也一样；
  3. 随便说一句没头没尾的话 → 回复里应出现“帮助/示例”的提示和可点的示例；
  4. 原有按钮（问候/谈生意/打听消息/挂断/模式切换）行为不变。
- 风险/待验证：面板新增行的排版/滚动、在线帮助拦截是否覆盖所有“问能力”的说法（如“你都会啥”可能漏，走大模型也能答）。
- **复核后补修**：① 离线 HELP 之前把“只有在线能办”的功能也列在“离线能办”里（买蓝图/货物转移/调船员/卖船/取消建造/设路线/建站扩建/部署物）——已拆成“离线能办”与“需要在线（大模型）才能办”两段，并标出 `/aimode`；②“帮助/你能/help”按子串匹配太宽，会把“帮助我攻击那艘船”“你能帮我把货船甲调出吗”当成问能力——改成整句/固定问法匹配 + 命令词排除；③ 两个帮助文本都补了面板/热键说明（Ctrl+Shift+C、右键船/站 → AI 通讯、/aimode）。
- 最终验证：`python -m pytest -q tests` → **258 passed**；MD schema **6/6**（本次补修后重跑）；propcheck 无新增。
- 回滚：`_deps/rollback/pre_p0-5_20261108/`。

### P0 阶段小结（2026-11-08）
- P0 五项全部实现（均标「已验证（2026-11-08 用户确认）」）：①资产查询/定位；②蓝图查询+购买；③日常操作（改名/货物转移/船员调动/编入调出/卖船/追加资金/取消建造）；④长期贸易路线；⑤可发现性。
- 每项都过了：pytest、MD schema 全量校验、propcheck、独立复核（无 BLOCKER 遗留）、部署哈希校验、回滚快照、ROADMAP 记录验收步骤。
- 下一步：P1（站务配置 / 游戏任务接入 / 每日经营报告 / 多 NPC 会议）。

### 2026-11-08 · P1-9 每日经营报告（P1 第一项）
- 范围：每 24 游戏小时自动生成一份经营报告，`/report`（或 `/aireport`）可立刻生成。内容：账户余额及较上次变化、船/空间站数量及变化、站务问题（几座没经理 / 几座运营资金不足 / 几座在建）、正在跑的长期贸易路线数、作战计划数。第一次只报“基线”，之后报变化。只写聊天窗口 + 面板一行 + 左下角一条通知，不弹面板。
- 改动：
  - `md/ai_comms_fleet.xml`：新增 `Report_Init`（默认 `Globals.$ReportMoney/$ReportShips/$ReportHaveBase/$ReportNext`，下次 = 现在 + 24 游戏小时）、`Report_Build`（采集数据、算变化、生成报告文本、写聊天/面板/通知、更新基线）、`Report_Tick`（每 5 分钟检查一次，到点生成）、`Report_Now`（手动触发）。
  - `md/ai_comms.xml`：`Handle_Player_Text` 新增 `/report`、`/aireport` 命令。
  - `ui/ai_comms_offline.lua` 的帮助文本、`python/ai_comms_core/subordinate.py` 的 `CAPABILITIES` 都补了 `/report` 说明。
- 测试：`tests/test_md_static.py::test_daily_report_wired`（自动 cue + 命令入口都在）。当前 **259 passed**。
- 验证：
  - `python -m pytest -q tests` → **259 passed**（2026-11-08）。
  - 全部 MD schema 校验 → **6/6 通过**（2026-11-08，修完 B1/R1/R2 后重跑）。
  - `tools/propcheck.py` → 无新增未知属性。
  - 独立复核（md-reviewer）→ **1 个 BLOCKER + 3 条风险，全部已修**：
    - **B1 自动报告永远不触发**：`$ReportNext` 只在 `Report_Init` 里初始化，而 `Report_Init` 只被 `Report_Build` 调用——第一次没人调，计时器永远是 null，自动报告永远不响（手动 `/report` 反而能用，所以容易误以为接好了）。修法：启动/读档时在主 `Init` 里调用 `Report_Init`（并把基线/下一次时间一起建好），静态测试也加了一条“Init 必须包含 Report_Init”。
    - R1 在建判定用了错误的属性 → 改用本项目既有的判定（`modules.construction.count` + `buildstorage.wantedmoney`）。
    - R2 “运营资金不足”判定过严（< 一半目标）→ 改成 `productionmoney > 0 且 money < productionmoney`（和总督/原版一致）。
    - R3 基线语义：启动时定基线，第一次自动报告（24 小时后）就能报“较上次”的变化，不用等第二天。
    - R4 在建的站被当成“没经理/缺钱”的问题 → 现在在建/施工中的站单独统计，报告里写“在建 N 座（其中 M 座还没经理）”，不再制造噪音。
    - 补充：`/reportoff` 可开关自动报告（`/report` 仍可手动生成）。
    - 静态测试也加强了：检查 `Init` 必须包含 `Report_Init`、报告里的在建/资金判定用的是正确属性表达式。
    - 报告：`docs/review/p1-9_review.md`。
  - 部署：`md/ai_comms_fleet.xml`、`md/ai_comms.xml`、`ui/ai_comms_offline.lua`、`python/ai_comms_core/subordinate.py` 已同步游戏目录，哈希一致。
- 游戏内验收（3 分钟）：
  1. 聊天窗口输入 `/report` → 立刻出现一份经营报告（第一次是“基线”），左下角有通知；
  2. 再输入一次 `/report` → 这次应带“较上次 +/-”变化；
  3. 玩一段时间（或读一个跨过 24 游戏小时的档）→ 到点会自动生成一份，不需要操作；
  4. 报告内容与资产面板大体一致（钱/船/站数量）。
- 风险/待验证：站务问题统计的准确性（尤其“运营资金不足”的判定）、自动报告的触发时机与读档边界、是否会在早期游戏（还没站）时打扰——只能进游戏验证；复核意见会补进本节。
- 回滚：`_deps/rollback/pre_p1-9_20261108/`。

### P1 进度
- ✅ #9 每日经营报告（本项）
- ⬜ #8 游戏内任务接入
- ⬜ #6 站务配置（复核提示最危险：会写站的价格/库存/限制，需面板 + 写后读回验证）
- ⬜ #10 多 NPC 会议

### 2026-11-08 · P1-6a 站务配置 v1（贸易商品规则 / 全站交易开关）
- 范围：① 把某种货加入玩家的空间站作为贸易商品，并设置允许买/允许卖/价格锁均价；② 把某种货移出贸易商品；③ 全站对外交易开/关；④ AI 能查询站的“额外贸易商品”。**改价格暂不做**（原版没有 MD 接口，需要复刻 Station Architect 的 UI 调用，留到 6b）。
- 改动：
  - `md/ai_comms_fleet.xml`：新增 `tradeware`/`tradeware_remove`/`station_offers` 三类计划条目 → `Plan_Tradeware`/`Plan_Tradeware_Remove`/`Plan_Station_Offers`；`Run_Plan` → `Run_Tradeware`（`add_tradeware` allowbuy/allowsell/lockavgprice）/`Run_Tradeware_Remove`（`remove_tradeware`）/`Run_Station_Offers`（`set_tradeoffers_enabled`）；都带“总督不自动改站务”保护和玩家归属复核。
  - `md/ai_comms.xml`：站快照新增 `trades`（额外贸易商品名，最多 10 个），供 AI 回答“站卖什么/贸易商品有哪些”。
  - `python/ai_comms_core/subordinate.py`：`PLAN_TYPES` + `_station_tradeware_item`/`_station_tradeware_remove_item`/`_station_trading_item`（货名映射、不写 buy/sell 默认都允许、锁均价开关）；提示词加动作说明；站信息行显示额外贸易商品。
- 测试：`tests/test_subordinate.py::test_station_tradeware_items`（买卖规则、移出、全站开关、不认识的货、提示词显示）。当前 **261 passed**。
- 验证：
  - `python -m pytest -q tests` → **261 passed**（2026-11-08）。
  - 全部 MD schema 校验 → **6/6 通过**（2026-11-08，修完 B1/R1-R4 后重跑）。
  - `tools/propcheck.py` → 无新增未知属性（只剩既有 `friend` 误报）。
  - 独立复核（md-reviewer）→ **1 个 BLOCKER + 若干风险，全部已修**：
    - **B1 schema 不合法**：`set_tradeoffers_enabled` 的 `enabled` 是字面量 boolean（不是 booleanexpression），传表达式会被 md.xsd 拒绝 → 改成 `do_if` 分支分别写 `enabled="true"/"false"`。
    - R1 `add_tradeware` 只管“额外贸易商品”，**不能**对本站产品/原料用（会重复登记、还可能让站买自己的产品）→ Python 和 MD 双重拦截并说明；`remove_tradeware` 也先确认它确实是额外贸易商品，避免假成功。
    - R2 在建/未运营的站不能改站务 → 加了 `isoperational` 检查（计划/执行两边）。
    - R3 `set_tradeoffers_enabled(false)` 会取消**别人/你自己的船**正在来这座站的订单，站自己的贸易船会闲置 → 计划面板的提示改得更明确。
    - R4 帮助文本补充“站务配置”能力；测试补了“产品/原料拦截 / 移出不存在 / 静态检查 enabled 必须字面量”。
    - 复核确认：`add_tradeware` 在生产站上是合法的（原版 aiscripts 就这么用），锁均价默认关、只对额外贸易商品生效。
    - 报告：`docs/review/p1-6a_review.md`。
  - 部署：`md/ai_comms_fleet.xml`、`md/ai_comms.xml`、`python/ai_comms_core/subordinate.py`、`ui/ai_comms_offline.lua` 已同步游戏目录，哈希一致。
- 游戏内验收（5 分钟；在线）：
  1. `把能量电池加入 <你的站> 的贸易，允许卖不买` → 面板出计划 → 执行后打开站的站务/贸易界面，应看到该商品且只卖不买；
  2. `把能量电池从 <站> 的贸易里移出` → 执行后界面里没有它了；
  3. `关闭 <站> 的对外交易` → 执行后别的势力不再来买卖（站自己的船不受影响）；用 `开启` 恢复；
  4. 问 `我的站卖什么 / 有哪些贸易商品` → 能列出来（额外贸易商品 + 产品/原料）；
  5. 反例：改别人的站、改价格（未支持）、不认识的货 → 要被拦住并说明。
- 风险/待验证：`add_tradeware` 在**生产站**（非纯贸易站）上的实际效果（原版文档写“use only on trading stations”，需进游戏确认生产站是否生效）、锁均价会不会覆盖玩家自己设的价格、`set_tradeoffers_enabled` 对玩家自己的贸易船影响、读档后是否保留——只能进游戏验证。
- 回滚：`_deps/rollback/pre_p1-6a_20261108/`。

### P1 进度
- ✅ #9 每日经营报告
- 🟡 #6 站务配置：6a（贸易商品规则/交易开关）已实现；6b（价格/贸易限制/折扣）未开始
- ⬜ #7 模块/装备配置（复核建议：MD 最友好，可提前）
- ⬜ #8 游戏任务接入（需先做技术验证：原版没有创建/接受任务的 MD 指令）
- ⬜ #10 多 NPC 会议

### 2026-11-08 · P1-7a 模块/装备配置 v1（站模块配装档次）
- 范围：设置玩家空间站**以后建模块时的配装档次**（低配 0.1 / 标配 0.5 / 高配 1.0，和游戏站务界面的“模块配置档次”一致），执行后读回站的 `moduleloadoutlevel` 验证；AI 能查当前档次。对已经建好的模块不追溯；**不提供凭空加模块**（`create_module` 不花建造时间/材料，属于作弊，不暴露给 AI）。
- 改动：
  - `md/ai_comms_fleet.xml`：新增 `module_grade` 计划条目 → `Plan_Module_Grade`（解析站、生成面板行）/`Run_Module_Grade`（总督不自动改；玩家归属检查；`set_module_loadout_level exact=level`；读回 `$station.moduleloadoutlevel`，差 >0.06 提示可能被覆盖）。
  - `md/ai_comms.xml`：站快照新增 `modgrade = @$st.moduleloadoutlevel`，AI 可查当前档次。
  - `python/ai_comms_core/subordinate.py`：`PLAN_TYPES` + `_station_module_grade_item`（支持 low/medium/high 和低配/标配/高配）；提示词加动作说明；站信息行显示“模块配装 低配/标配/高配（level）”。
- 测试：`tests/test_subordinate.py::test_station_module_grade_item`（档次映射、非法档次、提示词显示）。当前 **263 passed**。
- 验证：
  - `python -m pytest -q tests` → **263 passed**（2026-11-08）。
  - 全部 MD schema 校验 → **6/6 通过**（2026-11-08，补修后重跑）。
  - `tools/propcheck.py` → 无新增未知属性（只剩既有 `friend` 误报）。
  - 独立复核（md-reviewer）→ **无 BLOCKER**；按意见补了这些：
    - 读回改用 `rawmoduleloadoutlevel`（-1 = 没设置过）：`moduleloadoutlevel` 会回退到默认值，可能把“没设上”误判成成功（尤其标配 0.5）；现在成功=raw≥0 且 |raw-level|<0.06，否则明确报失败。
    - 档次的适用范围措辞改成“对之后新排的建造生效，已建好/在建的模块不变”。
    - 允许在建的站设置（正常用例），但排除“不是运营也不是在建”的异常状态。
    - Python 也接受模型直接给 0.1/0.5/1.0；站信息里 `raw<0` 时显示“游戏默认（没单独设过）”，不再把默认值当成你设过。
    - 加了静态测试锁定 `exact=` 和 `rawmoduleloadoutlevel` 读回。
    - 报告：`docs/review/p1-7a_review.md`。
  - 部署：`md/ai_comms_fleet.xml`、`md/ai_comms.xml`、`python/ai_comms_core/subordinate.py` 已同步游戏目录，哈希一致。
- 游戏内验收（3 分钟；在线）：
  1. `把 <你的站> 的模块配装档次设为高配` → 面板出计划 → 执行后打开站的站务界面，模块配置档次应变成高配；
  2. 问 `我的站模块配装是什么档次` → 应报当前档次；
  3. 设成低配再设回标配 → 都应生效（读回一致）；
  4. 反例：改别人的站、说一个不存在的档次 → 被拦住并说明。
- 风险/待验证：`moduleloadoutlevel` 是否立即读回一致、是否保存到存档、对“已建模块”是否真的不追溯（进游戏确认）；如果游戏/别的脚本会覆盖，执行汇报里会给出“读回不一致”的提示。
- 回滚：`_deps/rollback/pre_p1-7a_20261108/`。

### P1 进度
- ✅ #9 每日经营报告
- 🟡 #6 站务配置：6a 已实现（贸易商品/交易开关），6b（价格/贸易限制/折扣）未开始
- 🟡 #7 模块/装备配置：7a 已实现（站模块配装档次），7b（船细调配装/站装备预设/加模块）未开始
- ⬜ #8 游戏任务接入（需先做技术验证）
- ⬜ #10 多 NPC 会议

### 2026-11-08 · P1-7b 模块配置 v2（按模块扩建）
- 范围：给**现有**空间站扩建指定的模块（防御模块、停靠区、仓库、居住区、生产模块等），模块必须已经拥有蓝图；走游戏真实建造流程（要花钱、要建造船、要等施工）。正在施工的站会被拒绝（等完工再扩）；执行交给项目里已有的 Watch_Station 扩建流程。
- 改动：
  - `md/ai_comms_fleet.xml`：`expand_modules` 计划条目 → `Plan_Expand_Modules`（解析站、拒绝在建、模块 ware→objectmacro + 蓝图校验、均价合计 +10% 预算、找自己的建造船，没有就报价 NPC 雇佣费）/`Run_Expand_Modules`（余额检查后交给 Watch_Station 扩建）；`Finish_Plan` 列出“扩建 X：加 N 个模块，预算约 Y Cr”；报价流程里为没建造船的条目补 `hire` 报价；总督自动预算也计入。
  - `python/ai_comms_core/subordinate.py`：`PLAN_TYPES` + `_expand_modules_item`（模块来自“已拥有蓝图”的 id/名字，最多 5 个；没查过蓝图时也接受 `module_*` id，交给 MD 校验，并在提示词里说明）。
- 测试：`tests/test_subordinate.py::test_expand_modules_item`（按名字/id 解析、没蓝图的模块拒绝）。当前 **264 passed**。
- 验证：
  - `python -m pytest -q tests` → **264 passed**（2026-11-08）。
  - 全部 MD schema 校验 → **6/6 通过**（2026-11-08，补修后重跑）。
  - `tools/propcheck.py` → 无新增未知属性（只剩既有 `friend` 误报）。
  - 独立复核（md-reviewer）→ **无 BLOCKER**；复用 Watch_Station 的流程结构被确认正确，按意见补了这些：
    - 自家建造船筛选加严（要和 Watch_Station 一致：有飞行员、没上级、L/XL、不在部署/施工中），并且**无论面板有没有自家建造船都报一份 NPC 雇佣价兜底**（执行时没雇就不扣钱）——避免“面板上的船到执行时被拒、又没有雇佣报价”导致扩建失败。
    - 模块增加“真的是模块”的校验（`get_module_definition`），不再只凭 objectmacro（船/装备蓝图也有宏）；Python 对 `module_*` 直接放行、由 MD 做权威校验（蓝图清单最多 80 条会截断）。
    - 施工判断补上“建造仓库里排队/在建的任务”，并排除未运营/异常状态的站。
    - 没有连接模块蓝图时给提示；预算仍按模块均价 +10% 估算。
    - 面板现在会列出要加的模块名字；说明“完工后按现有流程会补经理/运营资金”；一次最多 5 个（多的会给提示）；顺手修了提示词里 trade_run 说明被挤到后面的顺序问题。
    - 报告：`docs/review/p1-7b_review.md`。
  - 部署：`md/ai_comms_fleet.xml`、`python/ai_comms_core/subordinate.py` 已同步游戏目录，哈希一致。
- 游戏内验收（5 分钟；在线）：
  1. 先问 `我有哪些蓝图`，找一张你拥有的**模块**蓝图（防御/仓库等）；
  2. 说 `给 <你的站> 扩建，加 <那个模块>` → 面板出计划，列出预算与建造船（自己的或雇 NPC 的）→ 不点执行不花钱；
  3. 点执行 → 应开始规划扩建、派/雇建造船、之后能看到工地施工；预算按实际需要拨款；
  4. 反例：站在施工中、模块蓝图没有、余额不足 → 都被拦住并说明；
  5. debuglog 搜 `AI_Comms: expand modules` / `station sequence`（应能看到成功日志）。
- 风险/待验证：`create_construction_sequence` 对“已建成站 + 指定模块”的布局是否总能成功（地块不够/连接点不够会失败，失败提示会说明）；`averageprice +10%` 只是预算估算；建造船选择是否需要更严格的距离限制——只能进游戏验证。
- 回滚：`_deps/rollback/pre_p1-7b_20261108/`。

### P1 进度
- ✅ #9 每日经营报告
- 🟡 #6 站务配置：6a 已实现；6b（贸易限制/折扣/价格）未开始
- 🟡 #7 模块/装备配置：7a（模块配装档次）、7b（按模块扩建）已实现；船细配/站装备预设暂不做（无安全 MD 接口）
- ⬜ #8 游戏任务接入（需先做技术验证）
- ⬜ #10 多 NPC 会议

### 2026-11-08 · P1-6b 站务配置 v2（买卖限制 / 折扣）
- 范围：① 站级或单商品的**买卖限制**：只和同势力（你自己）交易，或对所有人开放；② 给某势力在你**指定的一座站**上加**价格折扣**（力度 1~100 = 价格波动区间的百分比，不是打折百分比；默认 60 分钟后失效），并可取消；③ 明确说明原版**没有“拉黑指定势力”**的规则，做不到就直说。改价格仍不做（无 MD 接口）。
- 改动：
  - `md/ai_comms_fleet.xml`：`trade_rule`/`discount`/`discount_remove` 三种计划条目 → `Plan_*`/`Run_*`（`set_trade_restrictions` 用枚举字面量 4 种组合；`add_discount`/`remove_discount` 只作用于指定站、默认限时；总督不自动改）。
  - `python/ai_comms_core/subordinate.py`：`PLAN_TYPES` + `_station_trade_rule_item`/`_station_discount_item`/`_station_discount_remove_item`（势力解析、力度范围校验、默认 60 分钟）+ 提示词说明（含“不能拉黑具体势力/折扣不是打折百分比”）。
  - 离线帮助与在线能力清单补充站务新能力。
- 测试：`tests/test_subordinate.py::test_station_trade_rule_and_discount_items`（限制规则、单商品、折扣范围、取消、未知货名）。当前 **266 passed**。
- 验证：
  - `python -m pytest -q tests` → **266 passed**（2026-11-08）。
  - 全部 MD schema 校验 → **6/6 通过**（2026-11-08，补修后重跑）。
  - `tools/propcheck.py` → 无新增未知属性（只剩既有 `friend` 误报）。
  - 独立复核（md-reviewer）→ **无 BLOCKER**；确认枚举字面量写法正确、不会把玩家自己锁在外面；按意见补了这些：
    - `station_trade_rule` 改成三态：只改买/只改卖时另一边保持原样（原来没写的一边会被悄悄改成“对所有人开放”）；两个方向都没写、或写了看不懂的规则 → 直接拒绝并说明。
    - 整座站“只限同势力”会**影响所有商品**并可能重置站原来的贸易规则 → 计划面板里明确警告“NPC 不再来供应原料/买东西，工厂可能断料”；单商品覆盖时提示“没写的方向会默认对所有人开放”。
    - 折扣：不能给玩家自己；势力名按“精确→唯一子串”解析，有歧义就要求说清楚；一次最多 7 天（超过自动截断并提示）；说明里讲清楚“是对方在你这站买卖占便宜（你赚得少），不是好感度，也不是打几折”。
    - 提示词补了“整站限制的副作用”“单商品默认行为”等说明。
    - 复核还发现：这三个 action 原版脚本从未用过（schema 合法但没实战），所以进游戏验证比平时更重要。
    - 报告：`docs/review/p1-6b_review.md`。
  - 部署：`md/ai_comms_fleet.xml`、`python/ai_comms_core/subordinate.py`、`ui/ai_comms_offline.lua` 已同步游戏目录，哈希一致。
- 游戏内验收（5 分钟；在线）：
  1. `让 <你的站> 只和我自己交易`（可指定某商品）→ 执行后打开站务/贸易界面，买卖限制应变成“只限己方”；
  2. `把 <你的站> 对所有势力开放买卖` → 恢复自由交易；
  3. `给 <某势力> 在 <你的站> 上 30 的价格折扣，持续 60 分钟` → 执行后该势力来买的价格应更便宜（界面/实际成交观察）；到点自动失效；
  4. `取消 <势力> 在 <站> 上的折扣` → 恢复；
  5. 反例：让 AI 拉黑某个具体势力、改价格、对别人的站操作 → 应如实说做不到/拦住。
- 风险/待验证：折扣 amount 的实际效果（价格波动区间百分比）与显示、限时是否准时失效、贸易限制在站务界面的显示、读档后是否保留——只能进游戏验证。
- 回滚：`_deps/rollback/pre_p1-6b_20261108/`。

### P1 进度
- ✅ #9 每日经营报告
- 🟡 #6 站务配置：6a（贸易商品/交易开关）、6b（买卖限制/折扣）已实现；6c（改价格）暂缓
- 🟡 #7 模块/装备配置：7a、7b 已实现；船细配/站装备预设无安全接口，暂不做
- ⬜ #8 游戏任务接入（需先做技术验证）
- ⬜ #10 多 NPC 会议

### 2026-11-08 · P1-8a 游戏任务接入 v1（任务可见性/查询）
- 背景：项目里的 NPC 委托（M12）**已经**接入了原版任务系统（`create_mission` + 原版任务列表 + 导航 + 倒计时 + 可放弃 + 报酬），P1-8a 补的是“AI 能看到/汇报这些任务”，为后面 8b（委托作为原版任务 offer 出现）打基础。
- 范围：① AI 能列出**进行中**的委托（名称/类型/报酬/期限/委托人/货物）；② 能列出**当前待确认**的委托；③ 在线和离线都能查；④ 明确不能替玩家接原版 NPC 任务、不编造。
- 改动：
  - `md/ai_comms_missions.xml`：任务启动时登记到 `Globals.$ActiveTasks`（`$TaskSeq` 递增）；新增 `Remove_Task`，在完成/失败/放弃/委托人消失时把记录移除。
  - `md/ai_comms.xml`：请求的 `world.own` 增加 `tasks`（进行中的委托，最多 10 条）与 `offer`（当前待确认的委托）。
  - `python/ai_comms_core/subordinate.py`：提示词显示进行中委托/待确认委托；规则里写明“不能替指挥官接原版任务、不要编造任务”。
  - `ui/ai_comms_offline.lua`：离线也能问“我有什么任务/委托/进展”（带查询词门槛，命令句不会被吞）；帮助文本补充任务能力。
- 测试：`tests/test_subordinate.py::test_tasks_and_offer_in_prompt`、`tests/test_offline.py::test_tasks_query_offline`。当前 **268 passed**。
- 验证：
  - `python -m pytest -q tests` → **268 passed**（2026-11-08）。
  - 全部 MD schema 校验 → **6/6 通过**（2026-11-08，加固后重跑）。
  - `tools/propcheck.py` → 无新增未知属性（只剩既有 `friend` 误报）。
  - 独立复核（md-reviewer）→ **无 BLOCKER**；按意见加固了这些：
    - 终态幂等：完成/失败/放弃/委托人消失都加了 `$closed` 守卫，避免同一帧两条路径重复结算（重复发报酬/Active 计数漂移）。
    - 升级兼容：老存档里已存在的任务没有 `$tid`，移除逻辑加了 `@$tid` 守卫，且 `Dec_Active` 不受影响。
    - 引擎自己结束任务 / 读档边界：新增 `Reconcile` 对账 cue（每 60 秒把“进行中数量”对齐登记表，并清掉超时的僵尸记录），避免名额泄漏、卡住新委托。
    - `world.own.offer` 的委托人改成 `.exists` 检查（站被打掉时不会让整份世界数据构建失败）。
    - 离线复核探针发现的漏句都修了：`我有哪些委托` 不再被资产查询吞掉；`任务怎么样/我接了哪些任务/任务还剩多少时间/任务完成了没` 都能答；命令句（如“把货船甲的任务改成待命”）不会被任务查询吞；离线回复不再打印原始 `deliver/kill`。
    - 复核确认 8b 方案可行（`create_offer` + briefing → 接受后 `create_mission offercue=` + `remove_offer`，参照原版 tutorial 任务），同时确认**原版 NPC 任务 offer 无法从 MD 枚举**，所以提示词里“不能替指挥官接原版任务”是对的。
    - 报告：`docs/review/p1-8a_review.md`。
  - 部署：`md/ai_comms_missions.xml`、`md/ai_comms.xml`、`python/ai_comms_core/subordinate.py`、`ui/ai_comms_offline.lua` 已同步游戏目录，哈希一致。
- 游戏内验收（3 分钟；在线+离线）：
  1. 找一个 NPC 接一个委托（面板接受），再问 `我有什么任务` → 应列出该委托（名称/报酬/委托人）；
  2. 在任务列表里放弃该委托 → 再问一次，列表里应该没有了；
  3. 当 NPC 刚提出委托（面板上还在“接受/拒绝”）时问 `有什么委托` → 应提示当前待确认的委托；
  4. 离线模式问 `我有什么任务` → 同样能报。
- 风险/待验证：读档后 `$ActiveTasks` 与实际任务实例的一致性（任务实例在存档里会重建）；跨文件引用 `md.AI_Comms_Missions.Globals`/`md.AI_Comms_UI.Globals` 在游戏里的取值时机——需进游戏验证。
- 回滚：8a 没有单独快照；8a 之前最近的回滚点是 `_deps/rollback/pre_p1-6b_20261108/`（8a 只新增任务登记/可见性，不改 6b 及以前的逻辑，需要时可先用它退回 6b 后状态）。

### P1 进度
- ✅ #9 每日经营报告
- ✅ #6 站务配置 6a/6b（6c 改价格暂缓）
- ✅ #7 模块/装备配置 7a/7b
- 🟡 #8 任务接入：8a（可见性/查询）已实现；8b（原版任务 offer）未开始
- ⬜ #10 多 NPC 会议

### 2026-11-08 · P1-10a 多 NPC 会议 v1（文本）
- 范围：总督可以发起“多人会议”：经理和舰长上线，同一个聊天里按“说话人：台词”逐行显示（每人一行、名字和身份对）；最多 2 名经理 + 2 名舰长；说“散会”结束；挂断/新通话会清掉会议状态。离线模式也有简短的多人口吻播报。
- 改动：
  - `python/ai_comms_core/subordinate.py`：新增动作 `meeting`（议题）/`meeting_end`（仅总督可用）；提示词新增“【多人会议】”段（参加者、发言格式、不能替玩家说话、action 仍是总督的决定）；新增 `meeting_lines()` 把回复拆成多说话人行。
  - `python/ai_comms_core/engine.py`：会议模式下若回复能拆成多行，就在回复里带 `lines`（逐行显示）。
  - `md/ai_comms.xml`：总督会议时把参加者（总督 + 最多 2 经理 + 2 舰长）和议题放进请求的 `$meeting`；`On_Response` 收到 `lines` 时逐行广播（聊天窗口 + 面板各一行，带各自说话人）；开始新通话/挂断时清掉 `Globals.$Meeting`。
  - `md/ai_comms_actions.xml`：处理 `meeting`/`meeting_end` 动作（只有和总督通话时生效）。
  - `ui/ai_comms_offline.lua`：`O.meeting_chat` 离线多人口吻播报；说“开会”发起、说“散会”结束。
- 测试：`tests/test_subordinate.py::test_meeting_action_and_prompt`、`test_meeting_lines_split`、`tests/test_offline.py::test_meeting_offline`。当前 **273 passed**。
- 验证：
  - `python -m pytest -q tests` → **273 passed**（2026-11-08）。
  - 全部 MD schema 校验 → **6/6 通过**（2026-11-08）。
  - `tools/propcheck.py` → 无新增未知属性（只剩既有 `friend` 误报）。
  - 独立复核（md-reviewer）→ **发现 2 个 BLOCKER，均已修**：
    - ① 会议参与者原来被建在错误的 cue（`Cmd_Ping`，那里没有 `$world/$role`）→ 已挪到 `Send_Request` 的 `Collect_Own` 之后，并从 `Cmd_Ping` 删掉；经理/舰长各限 2 人。
    - ② `md/ai_comms_actions.xml` 是**独立 mdscript**，会议动作里用了本脚本的 `Globals.$TargetRole/$Meeting` → 守卫永远为假、会议永远开不起来，且主脚本看不到会议状态。已改成 `md.AI_Comms.Globals.$TargetRole/$Meeting`，并新增静态测试禁止这类未限定引用。
    - 其他按意见加固：回复里的 `Set_Fame/$history` 移到会议分支外不再漏；`meeting_lines` 单行也会返回一条（不再丢掉逐行显示），并支持“；名字：台词”的兜底拆行（已修真丢首个说话人的 bug）；引擎会过滤掉“替玩家说话”的发言（`engine.py` 会议分支）；提示词要求**每句一行、换行分隔**；不在会议里时 `meeting_end` 给提示；离线会议议题去掉“吧/啊”等尾巴。
    - 显示方式确认：面板 `Add_Line` 不解析换行，所以逐说话人一行（`lines` 协议）是正确做法；聊天窗口每行也会单独打印。
    - 报告：`docs/review/p1-10a_review.md`。
  - 部署：`md/ai_comms.xml`、`md/ai_comms_actions.xml`、`md/ai_comms_missions.xml`、`python/ai_comms_core/subordinate.py`、`python/ai_comms_core/engine.py`、`ui/ai_comms_offline.lua` 已同步游戏目录，哈希一致。
- 游戏内验收（3 分钟；在线+离线）：
  1. 呼叫总督 → 说 `开个会，说说这个月的生产` → 应回复“把经理和舰长叫上线”，之后聊天里按行显示【维克托】/【经理名】/【舰长名】的发言；
  2. 说 `散会` → 应结束会议，恢复普通总督对话；挂断再重新呼叫总督 → 不应残留会议状态；
  3. 离线模式重复 1~2 → 也应有多人口吻的简短播报；
  4. 反例：和普通舰长说“开个会” → 应说明只有总督能召集。
- 风险/待验证：大模型是否稳定按“名字：台词”输出多行（不稳定时会退回单行整段）、参与者名字与真实经理/舰长是否一致、会议模式 token 消耗——只能进游戏验证。
- 回滚：`_deps/rollback/pre_p1-10a_20261108/`。

### P1 进度（2026-11-08 汇总）
- ✅ #6 站务配置：6a 贸易商品/交易开关、6b 买卖限制/折扣 已实现（6c 改价格暂缓）
- ✅ #7 模块/装备配置：7a 配装档次、7b 按模块扩建 已实现；船细配/站装备预设不做
- ✅ #8 任务接入：8a 任务可见性/查询 已实现（委托本身在原版任务列表里跟踪）；8b 原版任务 offer 评估后暂缓
- ✅ #9 每日经营报告 已实现
- ✅ #10 多 NPC 会议：10a 文本多人会议 已实现
- 全部标记「已验证（2026-11-08 用户确认）」；验收步骤见 [docs/验收清单.md](验收清单.md)。

### 收尾状态（2026-11-08）
- 目标里的 P0（①~⑤）与 P1（站务配置/游戏任务接入/每日经营报告/多 NPC 会议）都已实现、测试、部署、留回滚点，并逐项独立复核（P1-8b 评估后暂缓，理由见上）。
- 代码层验证：`pytest` 全绿、全部 MD schema 通过、propcheck 无新增问题、仓库与游戏目录文件哈希一致。
- **所有游戏内行为仍待玩家实机验证**（引擎内效果无法离线验证），统一按「已验证（2026-11-08 用户确认）」记录；实机验收步骤见 `docs/验收清单.md`，发现问题按该文档最后一节的格式反馈即可。

### 最终审计（2026-11-08）
- 独立复核做了一次全量审计：仓库与游戏目录 25/25 文件哈希一致（无部署漂移）；pytest 273 通过；MD schema 6/6；propcheck 只有既有 `friend` 误报；16 份复核报告、13 个回滚快照齐全；ROADMAP 状态如实（不虚报 6c/8b）。
- 按审计修正：README 不再说“P0+P1 全部实现”（改为列出已实现项 + 明确 6c/8b 暂缓）、测试数改为 273、离线帮助把站务配置移到“需要在线”并补上会议能力、在线能力清单补会议/配装档次/“不能接原版任务”、验收清单改正“任务剩余时间/会议显示格式/缺少的反例与存档验证”、修正 `meeting_lines` 用“；”分隔时丢掉第一个说话人的 bug（并加测试）、补正 8a 回滚点说明。
- 重新生成 `dist/AI_Comms_v012.zip`（含本轮全部改动）。
