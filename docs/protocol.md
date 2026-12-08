# 消息协议

游戏和 Python 之间通过命名管道 `x4_ai_comms` 通信。每条消息是一个 UTF-8 JSON 对象。游戏发送一条请求，Python 回复一条响应。

## 游戏 → Python

### ping
```json
{"type": "ping", "id": 1}
```

### greet（接通时的开场白）/ chat（玩家说话）/ event（NPC 主动来电）
```json
{
  "type": "chat",
  "id": 12,
  "text": "玩家说的话（greet 时为空）",
  "save_id": "玩家名",
  "game_time": 123456.7,
  "npc": {
    "id": "argon:ABC-123",
    "name": "NPC 名字",
    "role": "ship_captain",
    "faction": "argon",
    "faction_name": "阿尔贡联邦",
    "ship": "飞船或空间站名",
    "sector": "星区名"
  },
  "player": {
    "name": "玩家名",
    "relation": 0.0123,
    "credits": 250000
  }
}
```
- `role` 取值为 `ship_captain` 或 `station`。
- `type = event` 时带 `event` 字段：`{"kind": ..., "victim": ..., "victim_faction": ..., "sector": ...}`，`kind` 为 `player_paid` / `player_attacked_you` / `npc_attacking_player` / `player_killed_ally` / `player_killed_enemy` / `player_entered_hostile_space`。
- 可选的 `world` 字段是“战场信息”（M7），所有子项都可能缺失或为 null：
  - `world.npc`：`type` `size`(S/M/L/XL/station) `purpose`(trade/fight/mine/build/auxiliary) `hull` `shield` `order` `cargo`[{ware,amount,illegal}] `products`[] `station_kind`[] `faction_enemies`[] `hostile_to_player` `last_attacker_is_player` `enemies_nearby` `player_ships_nearby`
  - `world.player`：`in_ship` `ship` `ship_type` `size` `purpose` `hull` `shield` `cargo`[{ware,amount,illegal}] `location` `sector` `distance_m`
  - `world.sector`：`owner` `police`
  - `cargo[].illegal` 指对 NPC 所属势力而言是否违禁（已考虑玩家的许可证）。
- `relation` 是游戏内部的关系值，范围 -1 到 1，Python 端会换算成界面上显示的 -30 到 30。
- `game_time` 是游戏时间（秒），用来计算动作限额的时间窗口。

## Python → 游戏

### pong
```json
{"type": "pong", "version": "0.1.0", "id": 1}
```

### reply
```json
{
  "type": "reply",
  "id": 12,
  "speaker": "NPC 名字",
  "reply": "台词",
  "actions": [
    {"type": "change_relation", "delta_ui": 0.5, "value": 0.0012},
    {"type": "give_credits", "amount": 3000},
    {"type": "end_conversation"}
  ]
}
```
- `change_relation.value` 是已经换算好的内部关系值增量，MD 直接把它传给 `add_faction_relation`。`delta_ui` 只用于显示。
- 挂断动作总是排在最后。
- M11 新增动作：`{"type":"demand_payment","amount":N,"reason":"..."}`、`{"type":"attack_player"}`、`{"type":"cease_fire"}`、`{"type":"follow_player","seconds":N}`、`{"type":"give_ware","ware":"ware id","ware_name":"...","amount":N}`。
- M12：`{"type":"offer_mission","kind":"deliver"|"kill","title":"...","reward":N,"minutes":N,"ware":"id","ware_name":"...","amount":N}`；任务结束时游戏发 `type = event`，`event.kind = mission_completed / mission_failed`，带 `title`、`reward`。`world.npc.needs` 是空间站需要的原料 [{ware,id}]。
- 玩家点“支付”后，游戏发 `type = event`，`event = {"kind":"player_paid","amount":N,"reason":"..."}`。
- M14 部下：`npc.role` 为 `subordinate`（玩家自己的船）或 `own_station`（玩家自己的空间站），`world.own = {skill, target:{name,faction,hostile,own}, sectors:[玩家知道的星区名]}`。
  部下回复只会有 `{"type":"order","order":"follow"|"attack"|"dock"|"hold"|"goto"|"resume","sector":"正式星区名(仅 goto)"}`、`{"type":"order_failed","reason":"..."}`、`end_conversation`。
  M15：`world.own.fleet = [{id(idcode),name,size,purpose,sector,order,hull,cmd}]`（最多 50 艘），`world.own.yards = [{name,sector,ships:[{id(ware id),name,price(船体均价)}]}]`（最多 3 个船坞，序号从 1 开始，对应 MD 的 `Globals.$YardSnap`）。
  部下还可能回复 `{"type":"plan","items":[{"kind":"assign","task":"trade|mine|patrol|goto|follow|dock|hold|resume","ships":[idcode],"sector":"正式星区名"}, {"kind":"buy","yard":1,"ship":"ware id","name":"...","count":N}]}`，玩家在面板确认后执行。
  新事件 `event.kind = own_ship_attacked`，带 `attacker`、`attacker_faction`、`sector`。
- 可选的 `history`（M13）：只在 `greet` 和 `event` 的回复里出现，是这个 NPC 上次通话的最后几句 `[{"who":"npc"|"player","text":"..."}]`（最多 4 条、每条 80 字），面板显示在最前面；回复太长时最先被丢掉。
- 可选的 `fame`：玩家在该 NPC 势力中的名声称号（英雄 / 受尊敬 / 无名之辈 / 声名狼藉 / 头号公敌），面板会显示。

### error
```json
{"type": "error", "id": 12, "message": "原因"}
```

## 游戏内部（MD ⇄ Lua）

MD 无法处理 JSON，所以由 Lua 负责编解码：

1. MD 把请求表写到 `player.entity.$ai_comms_request`，然后触发 `raise_lua_event 'AIComms.Encode'`。
2. Lua 编码成 JSON，通过 `AddUITriggeredEvent('AI_Comms', 'encoded', json)` 交回 MD。以 `/` 开头的文字是聊天命令，Lua 会回复 `skipped`，不发给 AI。
3. MD 写入管道，并读取回复（超时 60 秒）。
4. MD 把回复字符串交给 `raise_lua_event 'AIComms.Decode'`，Lua 解码后通过 `AddUITriggeredEvent('AI_Comms', 'response', 表)` 交回 MD 执行。
