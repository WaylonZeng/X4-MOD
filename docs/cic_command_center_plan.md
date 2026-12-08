# M26 战术主显示（指挥中心沉浸层）规划

> **状态：已放弃（2026-11-14）。** 用户确认主屏效果不理想，战术主显示和后续计划（导播、总部显示包装、副屏头像）全部取消，不要续做。试制脚本和 `/cictest` 已删除。指挥中枢 M25 保留。下文是试制记录，只供查阅。  
> **关联：** M25 指挥中枢（`Scan_Command` / `Open_Command` / `Render_Command`）——**逻辑不重复造一套**，M26 只加「主显示 + 导播 + 场景包装」。  
> **维护：** 开工/验收/回滚后同步更新 `docs/ROADMAP.md` 与本文件状态行。

---

## 1. 目标（一句话）

在**功能与船上/他处完全一致**的前提下，让玩家在总部停靠时获得 **「面前一块战术主屏 + 可选副屏头像 + 自动导播切换观测源」** 的沉浸体验；观测尽量 **画在屏里**，避免裸全屏；用 **简报镜头与 UI 边框** 弱化原版 controlroom 狭小简陋感。

---

## 2. 用户已定原则（必须遵守）

| 原则 | 含义 |
|------|------|
| 功能一致 | 打字指挥、快捷按钮、计划执行、广播、`/sitrep`、与维克托/舰长通话——**总部不独占任何能力**；热键与面板的命令集相同。 |
| 总部只加强沉浸 | 差异仅在：**默认布局、观测联动、头像落在哪块屏、导播是否更积极**（可设置里关）。 |
| 原版规则 | 不刷资源、不跳过计划确认；动钱动船仍走现有面板与校验。 |
| 通知规矩 | 与现 Mod 相同：左下角 `show_notification`；仅报批/计划确认弹面板。 |
| 不做 | NPC 之间无线电闲聊；新建 3D 指挥站美术包（另仓库/另 Mod）；**不**把指挥功能锁在总部。 |
| 多语言 | 玩家可见文案走 `t/98201`（及必要新编号）；MD 属性不写中文贵字面量（`tools/i18n.py`）。 |

---

## 3. 体验规格（产品）

### 3.1 进入方式

- 停靠 **玩家总部** `player.headquarters`（无总部时：与总督一致，**第一座有经理的自己的站**，行为降级为「战术显示 Lite」，无 HQ 简报镜头）。
- 触发（并存，不互斥）：
  - 控制室 / 舰桥互动：「开启战术主显示」（新增 interact，或挂在总部已有右键菜单）。
  - 已打开的指挥中枢（M25）在总部停靠时自动提示可进入 **显示模式**（按钮，非强制）。
  - `Ctrl+Shift+X` / `/cmd`：与现在相同；在总部且开启显示模式时切 **宽屏 + 主屏区** 布局。
- **场景首选（用户 2026-11-14 确认）**：玩家总部 **私人办公室**（`macro.room_gen_playeroffice_01_macro`，全景主屏 + 侧桌全息球），**不用**狭小 controlroom 当主舞台。维克托仍可留在 controlroom；战术主显示与 `/cmd` 宽屏在「办公室」开。
- 进入检测：`find_room` on `player.headquarters` + `room_gen_playeroffice_01_macro`；玩家在房间内或 `hascontext` 办公室时视为「坐镇指挥部」。
- 默认 **简报/战术镜头** 对准办公室主屏区域（`briefing` + `rendertarget`，试制 T2 在此房间解 rendertarget 名），减少 «草台班子» 感。

### 3.2 主屏（战术直播）

- **内容：** 远程观测我方空间站、舰队作战现场（引擎 `start_observation` / 玩家外部目标视角；具体以试制为准）。
- **呈现优先级：**
  1. `rendertarget` + 观测 **贴在房间监视器上**（与 `play_cutscene targetmonitor` 同思路）；
  2. 失败则 **非全屏窗口**（Simple Menu 中央 16:9 + 厚边框 + 扫描线/「LIVE」角标），环境压暗；
  3. 仍失败则 **地图聚焦目标**（最弱沉浸，功能可用），并提示「远程链路降级」。
- **导播（自动切源，非电影多机位）：** 每 8–15 秒或事件驱动切换 **观测对象**：
  - 默认：进行中的作战计划 **领队**；
  - `event_player_owned_attacked`：切 **遇袭星区** 内最近我方参战舰；
  - 作战计划内某舰 `hull < 50%`：切该舰；
  - 玩家 **锁定** 某书签（站/舰/舰队领队）时暂停自动导播；
  - 无热闹目标 30 秒：切 **星区锚点**（`objective.observe` 式 offset，参考原版 HQ 任务）。
- **切换仪式感：** 0.3–0.5s UI「信号切换」+ 一行 `切换至 <船名/站名>`（不花 LLM）。

### 3.3 副屏（通讯）

- 与舰长/维克托通话时：`Show_Face` 优先 **`targetmonitor` / 独立 rendertarget**，落在 **副屏**，不与主作战画面互抢（若引擎互斥：通话时 **暂停导播切换**，主屏定格最后一帧或头像独占小窗）。
- 打字、建议按钮、计划面板：主屏 **下方或右侧** 保留现通讯/指挥输入（复用 `AI_Comms_UI`）。

### 3.4 与 M25 的关系

| M25 已有 | M26 叠加 |
|----------|----------|
| `Scan_Command` 数据 | 导播从同一扫描结果选 `$observe` 候选表 |
| `Render_Command` 列表 | 每行增加「设为主显示」按钮（echo + 序号） |
| `Broadcast` / `Sitrep` | 不变；显示模式下按钮位置适配宽布局 |
| `Cmd_Alert` | 警报触发导播 **强制切源** 一次 |

---

## 4. 技术架构

### 4.1 模块划分（建议新 MD library，少肥 `ai_comms_ui.xml`）

| 单元 | 职责 | 建议位置 |
|------|------|----------|
| `CIC_Mode` | 是否在显示模式、是否 HQ 停靠、玩家锁定书签 | `md/ai_comms_cic.xml`（新文件）或 `ai_comms_ui.xml` 末尾 library |
| `CIC_Feed` | 当前/下一观测目标、导播状态机、冷却 | 同上 |
| `CIC_Observe` | `start_observation` / `stop_observation` 封装，试制 rendertarget | 同上 |
| `CIC_Render` | 宽屏指挥布局（或 M25 `command` 视图子模式 `$View='cic'`） | `ai_comms_ui.xml` 扩展 |
| `CIC_Director_Tick` | 10–15s 与 `Cmd_Tick` 对齐或子 cue | `ai_comms_cic.xml` |

**Lua：** 仅当 MD 无法取 rendertarget 名时，再扩 `ai_comms.lua`（优先纯 MD）。

**Python：** 不新增 LLM；可选 `lang` 无关。

### 4.2 引擎能力（待试制验证 P0）

须在 **`docs/cic_command_center_plan.md` 试制记录** 一节填写结果：

| # | 问题 | 通过标准 |
|---|------|----------|
| T1 | 玩家在内室时 `start_observation` 是否可用 | 能看到目标在动 |
| T2 | 观测能否绑定 `rendertarget` / `targetmonitor` | 主画面在监视器纹理上，非占满显示器 |
| T3 | `play_cutscene Show_Face` 与观测同时 | 副屏头像 + 主屏作战同时存在 |
| T4 | 关闭显示模式后 `stop_observation` 干净 | 不卡镜头、不残留 cutscene |
| T5 | 总部缺失 / 仅停靠不进门 | Lite 模式不崩溃 |

试制 cue 建议：`md/ai_comms_cic.xml` 内 `<!-- DEV -->` 段 + 聊天 `/cictest`（发布前删或仅开发包保留，同 `selftest` 惯例）。

### 4.3 参考原版

- `start_observation`：`object` 观察者（玩家实体或站）、`target`、`range`（08.dat 有示例 `<start_observation object="this.ship" target="$target" range="$observerange"/>`）。
- 简报：`add_holomap` + `play_cutscene rendertarget="$RenderTarget"`（任务 briefing）。
- 头像：现有 `Comm_Face` / `Show_Face`（`targetmonitor="true"`）。

---

## 5. 分期交付

### Phase 0 · 技术试制（1–2 天）

- [ ] 新建 `ai_comms_cic.xml`（仅 `CIC_Test` + `/cictest`）。
- [ ] 填写试制记录 T1–T5，选定 **主屏实现路径**（A rendertarget / B 窗口化 / C 降级地图）。
- [ ] 不合并玩家可见功能。

### Phase 1 · 导播 + 书签（M26a）

- [ ] `CIC_Feed` 状态机；从 `Scan_Command` 填候选（舰队领队、警报星区舰、Bookmark）。
- [ ] 指挥列表「设为主显示」「锁定导播」按钮；`Globals.$CIC_Lock`。
- [ ] 事件：`Cmd_Alert` 触发一次强制切源（signal 或共享表）。
- [ ] **船上 / 非总部：** 仅书签 + 手动观测，无简报镜头。
- [ ] `test_md_static.py`：新 cue 有 `checkinterval`、无非法属性。
- [ ] 游戏验收：清剿中自动跟领队；遇袭切源；锁定后不跳。

### Phase 2 · 总部显示包装（M26b）

- [ ] 总部停靠 + 互动进入显示模式；`$View='cic'` 宽布局（建议宽 900–960）。
- [ ] UI 边框文案/i18n；压暗/非全屏窗口（路径 B 时）。
- [ ] 简报镜头：`play_cutscene` key 待试制选定（可复用现有 HQ 相关 key，**禁止猜 key**，以 `extract_game_ref` / 游戏内试为准）。
- [ ] 游戏验收：主观「在看屏」；退出恢复行走/飞行正常。

### Phase 3 · 副屏通话（M26c）

- [ ] 显示模式下 `Show_Face` 走副屏 rendertarget；与 `$FaceCut` 停止逻辑统一。
- [ ] 通话中导播暂停策略。
- [ ] 游戏验收：作战时下令 + 头像同时可用。

### Phase 4 · 打磨（M26d，可选）

- [ ] 设置：「仅总部启用战术主显示」「导播灵敏/标准/关」。
- [ ] 指挥部日志：切源记录写入 logbook（category upkeep，与 sitrep 并列）。
- [ ] 轻音效（可选，默认关）。

---

## 6. 验收标准（整体验收）

1. **功能一致：** 在总部显示模式下完成的操作（广播、计划、通话、总督），与船上完成的结果一致。  
2. **主屏：** 至少一种路径满足「非裸全屏」；自动导播在清剿 + 遇袭场景可演示。  
3. **沉浸：** 默认不依赖在狭小 controlroom 第一人称逛；简报或窗口化主屏占视觉中心 ≥ 60%。  
4. **稳定：** 开关显示模式 10 次无镜头卡死；挂断通话后头像停止。  
5. **测试：** `python -m pytest -q tests` 全过；`validate_md.py` 0 错误；新增静态测试覆盖 `CIC_*` cue。  
6. **文档：** `README.md` 里程碑行、`ROADMAP.md` P1 表项、`CLAUDE.md` 简短一节（生效说明：新 MD → 重启游戏；新 t 文字 → 重启游戏）。

---

## 7. 风险与回滚

| 风险 | 缓解 |
|------|------|
| rendertarget 不可用 | Phase 0 锁定路径 B；不阻塞导播 |
| cutscene 与观测互斥 | 副屏优先；主屏定格 |
| `ai_comms_ui.xml` 过大 | 导播与观测放 `ai_comms_cic.xml`，ui 只 include |
| 性能（大舰队） | 导播 tick 15s；观测单路 |
| 英文界面 | 新字条中英同步；`test_i18n.py` |

**回滚：** 删除或还原 `ai_comms_cic.xml`、`ai_comms_ui.xml` 中 `$View=='cic'` 相关块、`t/` 新增编号；`_deps/rollback/<日期>/` 快照。

---

## 8. 试制记录（Phase 0 填）

| 项 | 日期 | 结果 | 备注 |
|----|------|------|------|
| T1 | 2026-11-14 | 通过（改路径） | `start_observation` 和 `objective.observe` 都不动镜头。同星区在轨船走 Lua `SetSofttarget` + `SetPlayerCameraTargetView`（地图 F3）：北风号 ok=1，画面切到该船外部视角；`/cictest stop` 用 `SetPlayerCameraCockpitView` 回到办公室。这是全屏镜头，不是屏中屏。 |
| T2 | 2026-11-14 | 部分通过 | 私人办公室模型里没有 rendertarget，墙屏是 `fx_p2_hudframework` 贴图，实时画面贴不上去。`/cictest screen` 用 `play_cutscene` `OrbitParameterized` + `targetmonitor=true`：人留在办公室，右下角目标监视器播出北风号环绕镜头（字幕「北风号」），90 秒后自己停，`/cictest stop` 也会停。这是原版通话头像那块小屏，不是墙上的大屏。 |
| T3 | | | |
| T4 | | | |
| T5 | | | |
| 选定路径 | 2026-11-14 | 倾向原版右键「实时观测」 | 用户实测：右键 10 星区外的空间站可以实时看。那是 `SetPlayerCameraCinematicView`（菜单 `livestream`），代码里不比星区。`/cictest` 现在走的是另一条：地图 F3 `SetPlayerCameraTargetView`，原版菜单跨星区会灰掉。 |

---

## 8.1 目标监视器方案已放弃（2026-11-14 下午）

用户确认：办公室里不能新加一块播战场的三维屏幕。原计划把目标监视器放大、挪到正前方，试做后效果不理想：

- 目标监视器是**世界空间 UI**（锚在房间 `con_uianchor` 下），不是屏幕空间 HUD；玩家转头/走动它会跟着动，第一人称鼠标又被锁定，点不到它。
- 用 `assets/ui/ui_screen_positions*.xml` 的 `con_em` 锚点可以把它放大/居中，但这是**全局静态**改动，且随视角晃动；交互/热键关闭也不自然。

2026-11-14 下午已**全部移除**：`ui_screen_positions*.xml`、`Screen_Start` / `Screen_Close` / 关闭热键、`L.Monitor`、扩展里的 `ui/core/lua/monitors.lua`。**保留**全屏 `/cictest`（地图 F3，Lua `L.View`）和 `/cictest stop`。

原版右键「实时观测」是另一条镜头：`menu.buttonLiveStream` → `SetPlayerCameraCinematicView(对象)`。菜单不检查跳跃数。能看的条件是：在普通空间、没被收进内部舱、对象可用，并且 `CanSetPlayerCameraCinematicView()`；对象还没处于 live view 时，还要是友方（敌对的军用站/战舰会被灰掉）。`/cictest` 还没改去调这个函数。

已在游戏里看过：

- `/cictest`：同星区在轨船（北风号）切到全屏外部视角，等于地图 F3。`/cictest stop` 回到办公室。
- （已删）`/cictest screen`：人留在办公室、目标监视器播环绕镜头；屏幕会随视角晃动、无法用鼠标点，效果不理想。

代码在桌面副本和游戏 `extensions\ai_comms`，**还没提交、没推 GitHub**（用户说先不推）。改过的文件：`md/ai_comms_cic.xml`（新）、`md/ai_comms.xml`（命令）、`ui/ai_comms.lua`（`L.View`）、`tests/test_i18n.py`、`tests/test_md_static.py`。

生效：只改 MD 用 `/refreshmd`；改了 Lua 要 `/reloadui`（开发通道可以发）。删掉的资产 diff 要**完全重启**才恢复原版右下角位置。

## 9. 开工前检查清单

- [ ] 读 `CLAUDE.md`、本文件、`docs/ROADMAP.md` M26 行  
- [ ] `git pull`；游戏 `extensions/ai_comms` 与仓库一致  
- [ ] `tools/.xsd_cache` 就绪；`pytest` 绿  
- [ ] 游戏启动带 `-debug all -logfile debuglog.txt`  
- [ ] Phase 0 试制在游戏内进行，**再写 Phase 1 代码**

---

## 10. 变更记录

| 日期 | 说明 |
|------|------|
| 2026-11-13 | 初稿：用户确认目标（导播切源、屏中屏、总部沉浸、功能全局一致） |
| 2026-11-14 | 场景定调：总部 **私人办公室** 作 3D 壳；Phase 0 改 `objective.observe`（`start_observation` 不驱动玩家镜头） |
| 2026-11-14 | T1 通过：镜头改走 `SetPlayerCameraTargetView`。全屏外部视角，屏中屏仍待 T2 |
| 2026-11-14 | T2：墙屏无 rendertarget。实时画面接到目标监视器（`/cictest screen`），玩家留在办公室 |
| 2026-11-14 | 收工：用户确认不加三维屏幕。明天放大、挪正目标监视器 |
| 2026-11-14 | 下午：目标监视器方案放弃并移除（世界空间 UI / 随视角晃动 / 鼠标点不到）；保留全屏 `/cictest` |
| 2026-11-14 | 用户实测右键 10 星区外的站可以实时观测。那是 `SetPlayerCameraCinematicView`，不是 `/cictest` 用的 F3 |
| 2026-11-14 | `/cictest` 改调实时观测。有选中目标用目标，否则最远的自己的站。结束仍回自己的视角 |
| 2026-11-14 | 用户放弃主屏和后续计划。删除 `ai_comms_cic.xml`、`/cictest`、Lua 镜头调用 |
