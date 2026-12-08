# 新星区规划（2026-11-06，明天开工）

用户要求：在 Argon 之都（Argon Prime）和 希望之歌的选择 I（Hatikvah's Choice I）之间加一个星区，
原来连接两地的超级高速公路改成穿过它；用来做玩家总部，**不放任何空间站**，**要有矿**。

## 已查清的游戏数据（_deps/game_ref/maps_ref/，双击 extract_maps.bat 生成）
- Argon 之都 = Cluster_14 / Cluster_14_Sector001，星图坐标 (x=-90,000,000, z=34,640,000)
- 希望之歌的选择 I = Cluster_29 / Cluster_29_Sector001，坐标 (-60,000,000, 69,280,000)
- 六边形网格：相邻格中心距 17.32M，邻居偏移 (±15M, ±8.66M) 和 (0, ±17.32M)；两地相隔 3 格
- 两地之间的空格（本体 + 4 个 DLC 都没占用）：
  - **A = (-75,000,000, 43,300,000)**：紧挨 Argon 之都右上方
  - **B = (-75,000,000, 60,620,000)**：紧挨 希望之歌的选择 I 左下方
  - 两格到原高速公路连线的距离一样（各偏 8.66M）。只放一格时，高速公路是 Argon 之都 → 新星区 → 希望之歌，长短不同
  - 附近已占用：Cluster_30 (-90M, 69.28M)、Cluster_07 (-105M, 43.3M)、Cluster_502 (-45M, 43.3M)
- 这条“高速公路”在文件里是一对**加速器门**：
  - galaxy.xml：`<connection name="ClusterGate014To029" ref="destination" path="../Cluster_14_connection/Cluster_14_Sector001_connection/Zone003_Cluster_14_Sector001_connection/connection_ClusterGate014To029">` → 目的地 `Cluster_29 … Zone003_Cluster_29_Sector001 … connection_ClusterGate029To014`
  - zones.xml：两端的 Zone003 里各有一个 `props_gates_anc_gate_macro`（ref="gates"）

## 做法（新模组，独立于 ai_comms，例如 extensions/hq_sector）
1. maps/xu_ep2_universe/galaxy.xml 用 diff：
   - add 新星域 `Cluster_9xx_connection`（坐标取 A 或 B）
   - replace `ClusterGate014To029` 的目的地 → 新星区的门 1
   - add 新连接：新星区的门 2 → `connection_ClusterGate029To014`
2. 新文件：新星域/星区/区域 macro（仿 clusters.xml/sectors.xml/zones.xml 里现成的单星区星域），
   两个区域各放一个 `props_gates_anc_gate_macro`（门的朝向对准两端）
3. libraries/mapdefaults.xml diff：名字/描述（t 文件新页面）、owner（**无主**——在无主星区建站不付地块费；用户说做总部）、
   sunlight（建议偏高，方便建能量电池厂）、economy/security
4. 矿：仿 region_definitions.xml + 星区 macro 里的 region 连接，放 2~3 片资源区（矿石/硅/冰为主，可选氢/氦气云），
   产量参考 regionyields.xml（high / veryhigh）
5. 不加 god.xml 条目 → 星区里没有任何 NPC 空间站
6. 文字：t/0001-l044.xml（英文）+ t/0001-l086.xml（简体中文）

## 风险 / 要验证
- **改星图对旧存档可能不生效**（门的连接在开局时生成）。先用旧存档试：新星区出不出现、高速公路改没改；不行就要开新档
- NPC 交通会穿过新星区（原来走这条路的货船都会经过）
- 原版的“总部”来自剧情，能否换到新星区要查规则；不影响维克托（总督府找不到 player.headquarters 时用第一座有经理的站）
- 门的位置/朝向写在区域里，Claude 看不到画面，可能要用户进游戏看一眼再微调

## 等用户拍板的选项
- 放 A 格还是 B 格（默认 A：离 Argon 之都近，阿尔贡巡逻多、安全）
- 名字（默认中文“新纪元”、英文 New Dawn——用户可以自己起）
- 矿的种类和多少（默认：矿石、硅、冰 各一大片，再加一片氢气云）
- 日照（默认 1.5 倍，适合能量电池）
