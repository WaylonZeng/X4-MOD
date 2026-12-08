--[[
X4 AI Comms - 离线模式（纯脚本，不用大模型、不用 Python 管道）。

入口 O.handle(req, state)：req 是和发给 Python 一样的请求（键名已去掉 "$"），
返回和 Python 一样格式的回复表（reply / actions / notes），另外带：
  offline = true      MD 据此在面板上标“离线”
  suggest = {文字...}  面板上的快捷按钮（点了就当玩家说了这句话）
state 是 Lua 会话内的状态表（例如部下最近一次查的行情），重载 UI 后清空。

只用 Lua 5.1 标准库，可以在游戏外单独测试（tests/test_offline.py）。
]]

local O = { VERSION = "离线 3" }

------------------------------------------------------------------------
-- 小工具
------------------------------------------------------------------------
local function s(v)
    if v == nil then return "" end
    local t = tostring(v)
    if t == "null" or t == "nil" then return "" end
    return t
end

local function num(v)
    if type(v) == "number" then return v end
    if type(v) == "string" then return tonumber(v) end
    return nil
end

local function yes(v)
    return v == true or v == 1 or v == "1" or v == "true"
end

-- MD 列表经过 Lua 是数组；空列表可能是空表或 nil
local function seq(v)
    if type(v) ~= "table" then return {} end
    local out = {}
    if #v > 0 then
        for i = 1, #v do out[#out + 1] = v[i] end
        return out
    end
    local keys = {}
    for k in pairs(v) do
        if tonumber(k) then keys[#keys + 1] = tonumber(k) end
    end
    table.sort(keys)
    for _, k in ipairs(keys) do out[#out + 1] = v[k] or v[tostring(k)] end
    return out
end

local function tbl(v)
    return type(v) == "table" and v or {}
end

local function has(text, word)
    return word ~= "" and text:find(word, 1, true) ~= nil
end

local function any(text, words)
    for _, w in ipairs(words) do
        if has(text, w) then return w end
    end
    return nil
end

local function first_pos(text, words)
    local best
    for _, w in ipairs(words) do
        local p = text:find(w, 1, true)
        if p and (not best or p < best) then best = p end
    end
    return best
end

O.rand = math.random
local function pick(list)
    if #list == 0 then return "" end
    return list[O.rand(1, #list)]
end

local function fill(tpl, vars)
    return (tpl:gsub("{(%w+)}", function(k)
        local v = vars[k]
        if v == nil then return "" end
        return tostring(v)
    end))
end

local function money(n)
    n = math.floor((num(n) or 0) + 0.5)
    local neg = n < 0
    local t = tostring(math.abs(n))
    local out = t:reverse():gsub("(%d%d%d)", "%1,"):reverse()
    if out:sub(1, 1) == "," then out = out:sub(2) end
    return (neg and "-" or "") .. out
end

local function join(list, sep)
    return table.concat(list, sep or "、")
end

local function utf8len(str)
    local _, n = str:gsub("[^\128-\191]", "")
    return n
end

------------------------------------------------------------------------
-- 数字："3 艘" "三艘" "几艘"
------------------------------------------------------------------------
local CN_DIGIT = { ["零"] = 0, ["一"] = 1, ["二"] = 2, ["两"] = 2, ["俩"] = 2, ["三"] = 3, ["四"] = 4,
                   ["五"] = 5, ["六"] = 6, ["七"] = 7, ["八"] = 8, ["九"] = 9 }

local function cn_number(str)
    -- 只处理 1~99：十、十二、二十、二十五
    local total, cur = 0, nil
    local i = 1
    local found = false
    while i <= #str do
        local ch = str:sub(i, i + 2)
        if ch == "十" then
            total = total + (cur or 1) * 10
            cur = nil
            found = true
        elseif CN_DIGIT[ch] ~= nil then
            cur = CN_DIGIT[ch]
            found = true
        else
            break
        end
        i = i + 3
    end
    if not found then return nil end
    return total + (cur or 0)
end

local UNITS = { "艘", "个", "条", "台", "颗", "架", "只", "座" }

function O.count(text)
    for _, u in ipairs(UNITS) do
        local p = text:find(u, 1, true)
        while p do
            local before = text:sub(1, p - 1)
            local d = before:match("(%d+)%s*$")
            if d then return tonumber(d) end
            if before:sub(-3) == "几" then return 3 end
            -- 往前收集中文数字
            local j = #before
            local chunk = ""
            while j >= 3 do
                local ch = before:sub(j - 2, j)
                if ch == "十" or CN_DIGIT[ch] ~= nil then
                    chunk = ch .. chunk
                    j = j - 3
                else
                    break
                end
            end
            if chunk ~= "" then
                local n = cn_number(chunk)
                if n and n > 0 then return n end
            end
            p = text:find(u, p + 1, true)
        end
    end
    return nil
end

-- “#3”“3号”“第 3 条”“计划 3”
local function plan_number(text)
    local n = text:match("#%s*(%d+)") or text:match("＃%s*(%d+)") or text:match("(%d+)%s*号")
        or text:match("第%s*(%d+)") or text:match("计划%s*(%d+)") or text:match("舰队%s*(%d+)")
    if n then return tonumber(n) end
    local cn = text:match("第([一二三四五六七八九十]+)")
    if cn then return cn_number(cn) end
    return nil
end
O.plan_number = plan_number

------------------------------------------------------------------------
-- 请求里的数据
------------------------------------------------------------------------
local function own(req) return tbl(tbl(req.world).own) end

local function fleet_list(req)
    local out = {}
    for _, f in ipairs(seq(own(req).fleet)) do
        if type(f) == "table" and s(f.id) ~= "" then out[#out + 1] = f end
    end
    return out
end

local function station_list(req)
    local out = {}
    for _, x in ipairs(seq(own(req).stations)) do
        if type(x) == "table" and s(x.id) ~= "" then out[#out + 1] = x end
    end
    return out
end

-- 2026-11-06 空间站生产明细（ai_comms.lua L.AddStationRates 补的实时产量/消耗）：
-- 返回这座站有问题的货：{ id, name, kind, stock, target, net(每小时), hours(多久用光，没有则 nil), urgent, full }
-- 原料：净值为负且两小时内用光，或库存不到目标的 20%；产品：库存到目标的 90%，或一小时内会堆满。
-- 站没有 rates（旧版游戏端）→ 只按库存比例判断。
local function station_ware_problems(x)
    local out = {}
    if type(x) ~= "table" then return out end
    local rates = yes(x.rates)
    for _, w in ipairs(seq(x.wares)) do
        if type(w) == "table" and s(w.id) ~= "" then
            local stock, target = num(w.stock) or 0, num(w.target) or 0
            local net = rates and ((num(w.prod) or 0) - (num(w.cons) or 0)) or nil
            local e = { id = s(w.id), name = s(w.name), kind = s(w.kind), stock = stock, target = target, net = net }
            if e.kind == "product" then
                if target > 0 and (stock >= target * 0.9 or (net and net > 0 and stock + net >= target and stock >= target * 0.7)) then
                    e.full = true
                    out[#out + 1] = e
                end
            else
                if net and net < 0 then e.hours = stock / -net end
                if (e.hours and e.hours < 2) or (target > 0 and stock * 5 < target) then
                    e.urgent = e.hours ~= nil and e.hours < 1
                    out[#out + 1] = e
                end
            end
        end
    end
    return out
end

local function ware_problem_text(e)
    if e.full then
        return e.name .. " 快堆满了（" .. money(e.stock) .. "/" .. money(e.target) .. "）"
    end
    local t = e.name
    if e.hours then
        t = t .. (e.hours < 1 and " 不到 1 小时就用光" or (" 约 " .. math.floor(e.hours * 10 + 0.5) / 10 .. " 小时后用光"))
            .. "（每小时净耗 " .. money(-e.net) .. "）"
    else
        t = t .. " 严重缺货（" .. money(e.stock) .. "/" .. money(e.target) .. "）"
    end
    return t
end

local function sector_list(req)
    local out = {}
    for _, x in ipairs(seq(own(req).sectors)) do
        if s(x) ~= "" then out[#out + 1] = s(x) end
    end
    return out
end

local function campaigns(req)
    local out = {}
    for _, c in ipairs(seq(own(req).campaigns)) do
        if type(c) == "table" and c.id ~= nil then out[#out + 1] = c end
    end
    return out
end

local function fleets(req)
    local out = {}
    for _, f in ipairs(seq(own(req).fleets)) do
        if type(f) == "table" and f.id ~= nil then out[#out + 1] = f end
    end
    return out
end

local function busy_set(req)
    local b = {}
    for _, c in ipairs(campaigns(req)) do
        for _, id in ipairs(seq(c.fleet)) do b[s(id)] = "campaign" end
    end
    for _, f in ipairs(fleets(req)) do
        for _, id in ipairs(seq(f.members)) do b[s(id)] = "fleet" end
    end
    return b
end

------------------------------------------------------------------------
-- 从玩家的话里找星区 / 船 / 站 / 势力 / 商品
------------------------------------------------------------------------
local ROMAN = { " I", " II", " III", " IV", " V", " VI", " VII", " VIII", " IX", " X" }

local function sector_variants(name)
    local v = { name }
    local base = name
    for i = #ROMAN, 1, -1 do
        local r = ROMAN[i]
        if #base > #r and base:sub(-#r) == r then
            base = base:sub(1, -#r - 1)
            break
        end
    end
    base = base:gsub("%s+%d+$", "")
    if base ~= name and utf8len(base) >= 2 then v[#v + 1] = base end
    return v
end

-- 返回文中提到的星区（按出现顺序，不重复）。同一处匹配取最长的名字。
function O.find_sectors(text, sectors)
    local low = text:lower()
    local hits = {}
    for _, name in ipairs(sectors) do
        for vi, v in ipairs(sector_variants(name)) do
            local lv = v:lower()
            local p = low:find(lv, 1, true)
            if p then
                hits[#hits + 1] = { name = name, pos = p, len = #lv, exact = (vi == 1) }
            end
        end
    end
    -- 位置相同时取更长的；被更长匹配盖住的去掉
    table.sort(hits, function(a, b)
        if a.pos ~= b.pos then return a.pos < b.pos end
        if a.len ~= b.len then return a.len > b.len end
        if a.exact ~= b.exact then return a.exact end
        return #a.name < #b.name
    end)
    local out, seen, last_end = {}, {}, 0
    for _, h in ipairs(hits) do
        if h.pos > last_end and not seen[h.name] then
            out[#out + 1] = h.name
            seen[h.name] = true
            last_end = h.pos + h.len - 1
        end
    end
    return out
end

-- 文中提到的自己的船（编号或船名），按出现顺序
local function find_ships(text, fleet)
    local hits, seen = {}, {}
    for id in text:gmatch("%u%u%u%-%d%d%d") do
        for _, f in ipairs(fleet) do
            if s(f.id) == id and not seen[id] then
                hits[#hits + 1] = { f = f, pos = text:find(id, 1, true) }
                seen[id] = true
            end
        end
    end
    for _, f in ipairs(fleet) do
        local name = s(f.name)
        if not seen[s(f.id)] and utf8len(name) >= 2 then
            local p = text:find(name, 1, true)
            if p then
                hits[#hits + 1] = { f = f, pos = p }
                seen[s(f.id)] = true
            end
        end
    end
    table.sort(hits, function(a, b) return a.pos < b.pos end)
    local out = {}
    for _, h in ipairs(hits) do out[#out + 1] = h.f end
    return out
end

local function find_station(text, req)
    local sts = station_list(req)
    for id in text:gmatch("%u%u%u%-%d%d%d") do
        for _, x in ipairs(sts) do
            if s(x.id) == id then return x end
        end
    end
    local best, blen
    for _, x in ipairs(sts) do
        local name = s(x.name)
        if utf8len(name) >= 2 and has(text, name) and (not blen or #name > blen) then
            best, blen = x, #name
        end
    end
    if best then return best end
    -- 产品名：“电池厂”“能量电池站”
    for _, x in ipairs(sts) do
        for _, p in ipairs(seq(x.products)) do
            if utf8len(s(p)) >= 2 and has(text, s(p)) then return x end
        end
    end
    local role = s(tbl(req.npc).role)
    local me = s(own(req).self)
    if role == "own_station" and any(text, { "本站", "我们站", "这座站", "这里", "我们这", "咱们站", "站里" }) then
        for _, x in ipairs(sts) do
            if s(x.id) == me then return x end
        end
    end
    if any(text, { "站" }) and #sts == 1 then return sts[1] end
    return nil
end

local FACTION_ALIASES = {
    argon = { "阿尔贡", "argon" }, antigone = { "安提戈涅", "antigone" }, teladi = { "特拉迪", "teladi" },
    ministry = { "财政部", "ministry" }, scaleplate = { "鳞甲", "scaleplate", "sca" },
    paranid = { "帕拉尼德", "paranid" }, holyorder = { "圣教团", "holy order" }, trinity = { "三位一体", "trinity" },
    alliance = { "文字之盟", "alliance" }, split = { "斯普利特", "split" }, freesplit = { "自由斯普利特", "free families" },
    zyarth = { "扎亚斯", "zyarth" }, fallensplit = { "堕落斯普利特", "fallen families" },
    terran = { "泰拉", "terran" }, pioneers = { "拓荒者", "pioneers" }, yaki = { "雅基", "yaki" },
    boron = { "博隆", "boron" }, hatikvah = { "哈提克瓦", "hatikvah" }, buccaneers = { "海盗", "buccaneers" },
    xenon = { "异种", "xenon", "赛诺" }, khaak = { "卡克", "kha'ak", "khaak" }, loanshark = { "高利贷", "vigor" },
    riptide = { "激流", "riptide" }, court = { "库尔", "curb" },
}

local function find_faction(text, req)
    local low = text:lower()
    local best, blen
    for _, f in ipairs(seq(own(req).factions)) do
        if type(f) == "table" and s(f.id) ~= "" and s(f.id) ~= "player" then
            local names = { s(f.name) }
            for _, a in ipairs(FACTION_ALIASES[s(f.id)] or {}) do names[#names + 1] = a end
            for _, n in ipairs(names) do
                local ln = n:lower()
                if utf8len(ln) >= 2 and low:find(ln, 1, true) and (not blen or #ln > blen) then
                    best, blen = f, #ln
                end
            end
        end
    end
    return best
end

local WARES = {
    { "energycells", { "能量电池", "能源电池", "电池", "energy cells" } },
    { "water", { "水", "water" } }, { "hydrogen", { "氢", "hydrogen" } }, { "helium", { "氦", "helium" } },
    { "methane", { "甲烷", "methane" } }, { "ore", { "矿石", "ore" } }, { "silicon", { "硅矿", "silicon" } },
    { "ice", { "冰", "ice" } }, { "nividium", { "尼维迪", "nividium" } }, { "rawscrap", { "废料", "残骸", "scrap" } },
    { "refinedmetals", { "精炼金属", "金属", "refined metals" } },
    { "siliconwafers", { "硅晶圆", "硅片", "晶圆", "silicon wafers" } },
    { "graphene", { "石墨烯", "graphene" } }, { "teladianium", { "特拉迪金属", "teladianium" } },
    { "superfluidcoolant", { "超流体冷却剂", "冷却剂", "coolant" } },
    { "antimattercells", { "反物质电池", "antimatter cells" } },
    { "plasmaconductors", { "等离子导体", "等离子", "plasma" } }, { "quantumtubes", { "量子管", "quantum" } },
    { "microchips", { "微芯片", "microchips" } }, { "smartchips", { "智能芯片", "smart chips" } },
    { "scanningarrays", { "扫描阵列", "scanning" } }, { "advancedelectronics", { "高级电子", "advanced electronics" } },
    { "advancedcomposites", { "高级复合材料", "复合材料", "advanced composites" } },
    { "antimatterconverters", { "反物质转换器", "antimatter converters" } },
    { "claytronics", { "黏土电子", "粘土电子", "claytronics" } }, { "dronecomponents", { "无人机部件", "drone" } },
    { "engineparts", { "引擎部件", "engine parts" } }, { "fieldcoils", { "场线圈", "线圈", "field coils" } },
    { "hullparts", { "船体部件", "船体零件", "hull parts" } }, { "missilecomponents", { "导弹部件", "missile" } },
    { "shieldcomponents", { "护盾部件", "shield" } }, { "turretcomponents", { "炮塔部件", "turret" } },
    { "weaponcomponents", { "武器部件", "weapon" } },
    { "foodrations", { "食物配给", "口粮", "食物", "food rations" } }, { "meat", { "肉", "meat" } },
    { "wheat", { "小麦", "wheat" } }, { "spices", { "香料", "spices" } },
    { "medicalsupplies", { "医疗用品", "药品", "medical" } }, { "spacefuel", { "太空燃料", "space fuel" } },
    { "spaceweed", { "太空草", "space weed" } }, { "majadust", { "马雅粉", "maja dust" } },
    { "majasnails", { "马雅蜗牛", "蜗牛", "snails" } }, { "sojabeans", { "大豆", "soja beans" } },
    { "sojahusk", { "大豆壳", "豆壳", "soja husk" } }, { "nostropoil", { "诺斯特罗普油", "nostrop" } },
    { "sunriseflowers", { "日出花", "sunrise" } }, { "swampplant", { "沼泽植物", "swamp" } },
    { "bofu", { "博福", "bofu" } }, { "bogas", { "博加斯", "bogas" } },
    { "proteinpaste", { "蛋白糊", "蛋白", "protein" } }, { "terranmre", { "泰拉口粮", "mre" } },
    { "computronicsubstrate", { "计算基质", "computronic" } },
    { "metallicmicrolattice", { "金属微晶格", "microlattice" } },
    { "siliconcarbide", { "碳化硅", "silicon carbide" } }, { "stimulants", { "兴奋剂", "stimulants" } },
}
O.DEFAULT_MARKET = { "energycells", "refinedmetals", "hullparts", "microchips" }

-- 文中提到的商品 id（长别名优先，匹配过的地方不再匹配短别名：“硅晶圆”不会再算“硅”）
function O.find_wares(text)
    local low = text:lower()
    local pairs_ = {}
    for _, w in ipairs(WARES) do
        for _, a in ipairs(w[2]) do pairs_[#pairs_ + 1] = { a = a:lower(), id = w[1] } end
    end
    table.sort(pairs_, function(x, y) return #x.a > #y.a end)
    local used = {}
    local found = {}
    for _, p in ipairs(pairs_) do
        local start = 1
        while true do
            local i, j = low:find(p.a, start, true)
            if not i then break end
            local free = true
            for k = i, j do
                if used[k] then free = false break end
            end
            if free then
                for k = i, j do used[k] = true end
                found[#found + 1] = { id = p.id, pos = i }
            end
            start = j + 1
        end
    end
    table.sort(found, function(x, y) return x.pos < y.pos end)
    local out, seen = {}, {}
    for _, f in ipairs(found) do
        if not seen[f.id] then
            out[#out + 1] = f.id
            seen[f.id] = true
        end
    end
    return out
end

------------------------------------------------------------------------
-- 船的用途
------------------------------------------------------------------------
local PURPOSE_CN = { trade = "货船", fight = "战舰", mine = "矿船", build = "建造船", auxiliary = "辅助船" }

local PURPOSE_WORDS = {
    { "trade", { "货船", "运输船", "商船", "贸易船", "集装箱船", "货运" } },
    { "mine", { "矿船", "采矿船", "挖矿船" } },
    { "build", { "建造船", "工程船" } },
    { "fight", { "战舰", "军舰", "战斗机", "护卫舰", "驱逐舰", "炮艇", "航母", "战列舰", "巡洋舰", "舰队", "打手", "战船" } },
}

local function purpose_from(text)
    for _, p in ipairs(PURPOSE_WORDS) do
        if any(text, p[2]) then return p[1] end
    end
    return nil
end

local function ship_label(f)
    return "[" .. s(f.id) .. "] " .. s(f.name)
end

local function labels(list, max)
    local out = {}
    for i, f in ipairs(list) do
        if max and i > max then
            out[#out + 1] = "等 " .. #list .. " 艘"
            break
        end
        out[#out + 1] = ship_label(f)
    end
    return join(out)
end

-- 2026-11-08 P0-1：统一的「空闲」判断（任务 id 见游戏 aiscripts/order.*.xml）。
-- 汇报情况、挑船、资产查询都用这一个，避免两套定义对不上（评审 RISK 2）。
local IDLE_ORDERS = { Wait = true, MoveWait = true, DockAndWait = true }

local function ship_is_idle(f)
    if s(f.cmd) ~= "" or s(f.cmdn) ~= "" then return false end
    local oid = s(f.orderid)
    if oid == "" then return s(f.order) == "" end
    return IDLE_ORDERS[oid] == true
end

local function is_idle(f)
    return ship_is_idle(f)
end

-- 挑 n 艘符合用途的空闲船：闲着的优先，其次是没有上级、不在舰队/作战计划里、没被指挥官亲自指挥的
local function candidates(req, purpose, exclude)
    local busy = busy_set(req)
    local a, b = {}, {}
    exclude = exclude or {}
    for _, f in ipairs(fleet_list(req)) do
        local id = s(f.id)
        if not exclude[id] and not busy[id] and not yes(f.manual)
            and (not purpose or s(f.purpose) == purpose) then
            if is_idle(f) then
                a[#a + 1] = f
            elseif s(f.cmd) == "" then
                b[#b + 1] = f
            end
        end
    end
    for _, f in ipairs(b) do a[#a + 1] = f end
    return a
end

local function self_ship(req)
    local me = s(own(req).self)
    for _, f in ipairs(fleet_list(req)) do
        if s(f.id) == me then return f end
    end
    return nil
end

--[[
找这条命令要调动的船。返回 (船列表, 说明)。
  文中点名的船 → 只用这些（用途不对的剔掉）
  “所有/全部” → 全部符合用途的空闲船
  “N 艘” → 挑 N 艘
  “受损的” → 船体 < 60% 的
  都没有 → n_default 艘（0 = 不自动挑）
]]
local function pick_ships(text, req, purpose, n_default, exclude)
    local fleet = fleet_list(req)
    local named = find_ships(text, fleet)
    local notes = {}
    if #named > 0 then
        local ok, bad = {}, {}
        for _, f in ipairs(named) do
            if not (exclude and exclude[s(f.id)]) then
                if purpose and s(f.purpose) ~= "" and s(f.purpose) ~= purpose then
                    bad[#bad + 1] = s(f.name)
                else
                    ok[#ok + 1] = f
                end
            end
        end
        if #bad > 0 then
            notes[#notes + 1] = join(bad) .. " 不是" .. (PURPOSE_CN[purpose] or "合适的船") .. "，没算进去"
        end
        return ok, notes
    end
    if any(text, { "受损", "坏了", "破了", "伤了", "残血", "掉血" }) then
        local out = {}
        for _, f in ipairs(fleet) do
            local h = num(f.hull)
            if h and h < 60 and (not purpose or s(f.purpose) == purpose) then out[#out + 1] = f end
        end
        return out, notes
    end
    local pool = candidates(req, purpose, exclude)
    if any(text, { "闲着", "闲置", "空闲", "闲船", "没事干", "没活干", "没任务" }) then
        local out = {}
        for _, f in ipairs(pool) do
            if is_idle(f) and #out < (O.count(text) or 30) then out[#out + 1] = f end
        end
        return out, notes
    end
    if any(text, { "所有", "全部", "全体", "统统", "都" }) then
        local out = {}
        for i, f in ipairs(pool) do
            if i <= 30 then out[#out + 1] = f end
        end
        return out, notes
    end
    local n = O.count(text) or n_default or 0
    if n <= 0 then return {}, notes end
    local out = {}
    for i = 1, math.min(n, #pool, 30) do out[#out + 1] = pool[i] end
    if #out < n and #out > 0 then
        notes[#notes + 1] = "能调的" .. (PURPOSE_CN[purpose] or "船") .. "只有 " .. #out .. " 艘"
    end
    return out, notes
end

local function ids_of(list)
    local out = {}
    for _, f in ipairs(list) do out[#out + 1] = s(f.id) end
    return out
end

------------------------------------------------------------------------
-- 台词（每种情况 3~5 句，按身份分：captain 船长 / station 站经理 / governor 总督维克托）
------------------------------------------------------------------------
local LINES = {
    greet = {
        captain = { "长官，{name}在线。{status}有什么吩咐？", "这里是{ship}，{name}听候命令。{status}",
                    "指挥官好！{status}请指示。", "{name}报到。{status}您说，我照办。" },
        station = { "这里是{ship}，我是{name}。{status}需要我办什么？", "老板好，{ship}一切照常。{status}",
                    "{ship}值班室，{name}在。{status}有事您吩咐。" },
        governor = { "哟，老板想起我来了？{status}说吧，又有什么活儿。", "维克托在。{status}长话短说，我这儿忙着呢。",
                     "老板。{status}要是来问为什么钱少了——那是我拿去干正事了。", "总部这边一切还算体面。{status}你要干嘛？" },
    },
    plan = {
        captain = { "收到，长官。方案是这样：{plan}。计划已经放在面板上，点“执行”就办。",
                    "明白！{plan}。请在面板上过目，确认我就下令。", "是，长官——{plan}。您点执行，我马上安排。",
                    "这活儿我接了：{plan}。面板上点执行即可。" },
        station = { "好的，{plan}。计划放在面板上了，您确认就执行。", "明白，我这边拟了个单子：{plan}。点“执行”生效。",
                    "可以办：{plan}。请在面板上确认。" },
        governor = { "行，{plan}。单子挂面板上了，点执行，别让我干等。", "{plan}。老板点个头我就办。",
                     "又给我派活儿？行吧——{plan}，面板上点执行。", "早该这么干了：{plan}。确认一下，剩下的交给我。" },
    },
    plan_paid = {
        captain = { "价格以面板上的船坞报价为准。", "钱的事看面板报价，长官。", "具体花多少，面板上有准数。" },
        station = { "具体费用以面板报价为准。", "钱数面板上列着呢。" },
        governor = { "钱数看面板，别光看着心疼。", "报价面板上有，贵是贵了点，值。", "花多少面板上写着，我可没虚报。" },
    },
    order = {
        follow = { "收到，跟上您。", "明白，这就跟过去护着您。", "是，长官，紧跟您的座舰。", "收到，咬住您的尾巴走。" },
        attack = { "收到，攻击{target}！", "明白，开火！目标{target}。", "是！这就去收拾{target}。", "目标{target}，交战！" },
        dock = { "收到，找最近的港口停靠。", "明白，先靠港待命。", "是，撤出来找地方停靠。" },
        hold = { "收到，原地待命。", "明白，停下等您命令。", "是，熄火待命。" },
        ["goto"] = { "收到，前往{sector}。", "明白，航向{sector}。", "是，长官，这就去{sector}。", "{sector}，收到，出发。" },
        resume = { "收到，回去干原来的活儿。", "明白，恢复原任务。", "是，回到老岗位上。" },
    },
    no_target = { "长官，您得先选中一个目标，我才知道打谁。", "打谁？先在雷达上选中目标吧。", "目标呢，长官？我这儿没看到您选中的。" },
    smalltalk = {
        captain = { "还行，长官。引擎正常，船员也都在岗位上。", "一切照常，船长。只要别再让我追着敌人绕三圈就更好了。",
                    "状态不错。航线、武器和船员都没问题。" },
        station = { "站上一切正常，老板。仓库和生产我都盯着呢。", "还不错，最近的货流比上周顺多了。", "我挺好，忙归忙，站上的事都安排着。" },
        governor = { "我好得很，就是文件和麻烦都比咖啡多。", "还活蹦乱跳的，老板。放心，账本也没被我烧掉。", "状态不错；要是你少临时改主意，我还能更不错。" },
    },
    joke = {
        captain = { "听说有艘货船说自己很闲，结果经理马上给它排了三条贸易路线。它现在不说话了。",
                    "为什么飞行员不怕迷路？因为他总能把问题报告给指挥官。长官，这笑话我练了半天。",
                    "我问导航电脑什么时候能休息，它说：等我找到一个没有星门的路线。" },
        station = { "仓库对生产线说：别再要原料了，我这儿已经堆到门口了。生产线回它：那你倒是把货卖出去啊。",
                    "经理最爱听的故事是什么？库存刚好、订单不断、账上还有钱。可惜这是科幻故事。",
                    "空间站为什么从不迟到？因为它根本走不了。" },
        governor = { "我给自己定了条规矩：不跟老板争论。后来发现这条规矩执行起来最难。",
                     "总督最怕什么？不是敌舰，是老板说“顺便再办一件小事”。",
                     "我问账本今天过得怎么样，它说：别问，问就是又要拨款。" },
    },
    praise = {
        captain = { "谢谢长官。任务办成了，船员们也都挺高兴。", "收到夸奖，长官。我会继续把活儿办稳。", "您满意就好，我这就回岗位。" },
        station = { "谢谢老板，站上的人听见这话干劲都足了。", "应该的，生产和库存我会继续盯紧。", "您过奖了，能把站经营好就行。" },
        governor = { "这话我记下了。虽然我更喜欢奖金——开玩笑的，老板。", "终于有人注意到我干了什么。行，继续办正事。", "夸我可以，别因此给我塞更多表格。" },
    },
    own_target = { "长官，那是咱们自己人，我不能开火。", "那是我们的船/站，打不得。" },
    not_ship = {
        captain = { "要调哪几艘船？说船名、编号或“3 艘货船”。" },
        station = { "我是空间站，飞不了。要调船的话您说派哪几艘。", "站是不会动的，老板。要我派船去办可以。" },
        governor = { "我坐镇总部，自己飞不了。要调船就说派哪几艘。", "老板，我又不开船。说派谁去。" },
    },
    no_sector = { "去哪个星区？您说个名字，我好设航线。", "目的地呢？报个星区名。", "长官，没听出是哪个星区。" },
    no_ships = { "现在没有合适的{kind}可以派。要不要先买几艘？", "手头没有空闲的{kind}。可以说“买 3 艘{kind}”。",
                 "我翻了一遍，没有能调的{kind}。" },
    confirm = { "计划已经在面板上了，点“执行计划”就生效。", "您在面板上点执行就行，我等着。", "面板上那份计划，点执行即可。" },
    no_plan_confirm = { "现在没有待执行的计划。您说要办什么？", "执行什么？先给我个命令。" },
    cancel = { "好，那就算了。", "收到，取消。", "行，不办了。" },
    bye = {
        captain = { "收到，长官，随时呼叫。", "明白，我去忙了。", "是，通讯结束。" },
        station = { "好的，有事再联系。", "明白，我回去盯着站里。", "通讯结束，老板慢走。" },
        governor = { "走吧走吧，我这儿还一堆事。", "总算放我回去干活了。", "行，有事再喊我——别没事瞎喊。" },
    },
    unknown = {
        captain = { "长官，这句我没听明白。可以说“汇报情况”“派 3 艘货船去某星区贸易”“受损的船去修理”。",
                    "抱歉，没理解您的命令。您可以试试面板上的按钮，或说“帮助”看我能做什么。",
                    "这个……我听不太懂。说具体点？比如“跟着我”“去某星区”“买 2 艘矿船”。" },
        station = { "这个我没太明白。您可以说“汇报情况”“给本站派经理拨款”“派 2 艘货船给本站做贸易”。",
                    "抱歉，没听懂。说“帮助”看看我能办什么。" },
        governor = { "老板，说人话。“汇报情况”“买 5 艘矿船”“清剿某星区”这种我听得懂。",
                     "你这话我接不住。说“帮助”，我把能干的活儿列给你。", "啥？说具体点，派谁、去哪、干什么。" },
    },
    cant = { "这个离线模式下我还办不了（{what}），可以切到在线模式（/aimode）或用原版菜单。",
             "抱歉，{what}在离线模式里还没法安排，请用原版菜单或在线模式。" },
}

local function flavor(req)
    local role = s(tbl(req.npc).role)
    if role == "governor" then return "governor" end
    if role == "own_station" then return "station" end
    return "captain"
end

local function line(key, req, vars)
    local set = LINES[key]
    if set[1] == nil and type(set) == "table" then
        set = set[flavor(req)] or set.captain
    end
    return fill(pick(set), vars or {})
end
O.LINES = LINES

------------------------------------------------------------------------
-- 计划条目的中文说明
------------------------------------------------------------------------
local TASK_CN = {
    trade = "去 {sector} 一带自动贸易", mine = "去 {sector} 一带采矿", patrol = "巡逻 {sector}",
    ["goto"] = "飞往 {sector}", follow = "跟随护送您", dock = "就近停靠", hold = "原地待命",
    resume = "恢复原来的工作", refit = "去装备码头改装（{grade}）", repair = "去最近的船坞修理",
    station_trade = "编入 {station} 做贸易", station_mine = "编入 {station} 采矿", scout = "出去侦察{faction}",
}
local GRADE_CN = { low = "低配", medium = "标配", high = "高配" }

local function name_of(id, list)
    for _, x in ipairs(list) do
        if s(x.id) == s(id) then return s(x.name) end
    end
    return s(id)
end

local function item_text(it, req)
    local fl = fleet_list(req)
    local function ships(ids)
        local out = {}
        for i, id in ipairs(ids or {}) do
            if i > 6 then
                out[#out + 1] = "等 " .. #ids .. " 艘"
                break
            end
            out[#out + 1] = name_of(id, fl)
        end
        return join(out)
    end
    if it.kind == "assign" then
        return "派 " .. ships(it.ships) .. " " .. fill(TASK_CN[it.task] or it.task, {
            sector = it.sector, grade = GRADE_CN[it.grade or "medium"],
            station = name_of(it.station, station_list(req)),
            faction = it.faction and ("（找 " .. s(it.factionname or it.faction) .. " 的地盘）") or "",
        })
    elseif it.kind == "buy" then
        return "在船坞 " .. it.yard .. " 下单 " .. it.count .. " 艘 " .. s(it.name) .. "（" .. (GRADE_CN[it.grade] or "标配") .. "）"
    elseif it.kind == "staff" then
        return "给 " .. name_of(it.station, station_list(req)) .. " 派经理、拨运营资金"
    elseif it.kind == "campaign" then
        return (it.goal == "war" and "打垮 " .. s(it.factionname or it.faction) .. "：" or "清剿 ")
            .. join(it.sectors) .. "（出动 " .. #it.ships .. " 艘战舰" .. (it.targets == "all" and "，连空间站一起打" or "") .. "）"
    elseif it.kind == "campaign_stop" then
        return "停止作战计划 #" .. it.campaign
    elseif it.kind == "campaign_add" then
        return "给作战计划 #" .. it.campaign .. " 增援 " .. ships(it.ships)
    elseif it.kind == "fleet" then
        local lead = it.leader == "player" and "您的座舰" or name_of(it.leader, fl)
        if lead == s(it.leader) then lead = name_of(it.leader, station_list(req)) end
        local role = ({ escort = "护航", attack = "攻击", intercept = "拦截" })[it.role] or "护航"
        return "把 " .. ships(it.ships) .. " 编进「" .. s(it.name) .. "」，给 " .. lead .. " " .. role
    elseif it.kind == "fleet_disband" then
        return "解散舰队 #" .. it.fleet
    elseif it.kind == "trade_run" then
        return "派 " .. name_of(it.ship, fl) .. " 跑一趟 " .. s(it.warename or it.ware) .. "（" .. money(it.amount) .. " 个）"
    elseif it.kind == "blueprint" then
        return "买模块蓝图：" .. join(it.names or it.wares, "、")
    elseif it.kind == "rename" then
        local nm = name_of(it.target, fl)
        if nm == s(it.target) then nm = name_of(it.target, station_list(req)) end
        return "把 " .. nm .. " 改名为「" .. s(it.name) .. "」"
    elseif it.kind == "fund" then
        return "给 " .. name_of(it.station, station_list(req)) .. " 的"
            .. (s(it.part) == "build" and "建造" or "运营") .. "账户转 " .. money(it.amount) .. " Cr"
    elseif it.kind == "route_stop" then
        return "停止长期贸易路线（全部）"
    elseif it.kind == "commander" then
        local who = s(it.commander)
        if who == "" then
            return "把 " .. name_of(it.ship, fl) .. " 从上级调出"
        elseif who == "player" then
            return "把 " .. name_of(it.ship, fl) .. " 编到你名下"
        end
        local nm = name_of(who, fl)
        if nm == who then nm = name_of(who, station_list(req)) end
        return "把 " .. name_of(it.ship, fl) .. " 编入 " .. nm .. " 名下"
    elseif it.kind == "capture" then
        return "用 " .. ships(it.boarders) .. " 登舰夺取 " .. s(it.target)
            .. (#(it.escorts or {}) > 0 and ("，" .. ships(it.escorts) .. " 掩护") or "")
    end
    return s(it.kind)
end
O.item_text = item_text

------------------------------------------------------------------------
-- 造船：从船坞的船型 id 看用途和大小
-- ship_arg_m_trans_container_01_a → size=m class=trans
------------------------------------------------------------------------
local CLASS_PURPOSE = {
    trans = "trade", miner = "mine", builder = "build", fighter = "fight", heavyfighter = "fight", scout = "fight",
    bomber = "fight", interceptor = "fight", corvette = "fight", frigate = "fight", gunboat = "fight",
    destroyer = "fight", battleship = "fight", carrier = "fight", resupplier = "auxiliary", tug = "auxiliary",
}

function O.ship_class(id)
    local parts = {}
    for p in s(id):gmatch("[^_]+") do parts[#parts + 1] = p end
    if parts[1] ~= "ship" or #parts < 4 then return nil end
    local size, class = parts[3]:upper(), parts[4]
    local sub = parts[5]
    local p = CLASS_PURPOSE[class]
    if not p then
        for k, v in pairs(CLASS_PURPOSE) do
            if class:find(k, 1, true) then p = v break end
        end
    end
    return { size = size, class = class, purpose = p, sub = sub }
end

local CLASS_WORDS = {
    { { "重型战斗机", "重战" }, "heavyfighter" }, { { "战斗机" }, "fighter" }, { { "侦察机", "侦察船" }, "scout" },
    { { "轰炸机" }, "bomber" }, { { "护卫舰" }, "corvette" }, { { "炮艇" }, "gunboat" }, { { "驱逐舰" }, "destroyer" },
    { { "战列舰", "战舰巨舰" }, "battleship" }, { { "航母", "航空母舰" }, "carrier" }, { { "补给舰" }, "resupplier" },
}
local SIZE_WORDS = { { { "超大", "超大型", "XL" }, "XL" }, { { "大型", "大船", "L级", "L型" }, "L" },
                     { { "中型", "M级", "M型" }, "M" }, { { "小型", "S级", "S型" }, "S" } }

local function buy_item(text, req)
    local yards = seq(own(req).yards)
    if #yards == 0 then return nil, "附近没有能给您造船的船坞（要先发现有船坞的空间站，并且关系不能敌对）" end
    local purpose = purpose_from(text)
    local want_class
    for _, cw in ipairs(CLASS_WORDS) do
        if any(text, cw[1]) then want_class = cw[2] break end
    end
    local want_size
    for _, sw in ipairs(SIZE_WORDS) do
        if any(text, sw[1]) then want_size = sw[2] break end
    end
    local mtype
    if has(text, "气体") or has(text, "液体") then mtype = "liquid" elseif has(text, "固体") then mtype = "solid" end
    -- 船名直接点名
    local named = {}
    for yi, y in ipairs(yards) do
        for _, sh in ipairs(seq(tbl(y).ships)) do
            local nm = s(sh.name)
            local head = nm:match("^(%S+)") or nm
            if utf8len(nm) >= 2 and (has(text, nm) or (utf8len(head) >= 2 and has(text, head))) then
                named[#named + 1] = { yi = yi, sh = sh }
            end
        end
    end
    local pool = {}
    if #named > 0 then
        pool = named
    else
        if not purpose and not want_class then return nil, "要买什么船？说清楚货船、矿船还是战舰，或者直接说船名" end
        for yi, y in ipairs(yards) do
            for _, sh in ipairs(seq(tbl(y).ships)) do
                local c = O.ship_class(sh.id)
                if c then
                    local ok = true
                    if want_class and c.class ~= want_class then ok = false end
                    if ok and purpose and not want_class and c.purpose ~= purpose then ok = false end
                    if ok and want_size and c.size ~= want_size then ok = false end
                    if ok and mtype and c.purpose == "mine" and c.sub and c.sub ~= mtype then ok = false end
                    if ok then pool[#pool + 1] = { yi = yi, sh = sh, c = c } end
                end
            end
        end
        -- 没指定大小：货船/矿船默认 M，战舰默认 M（护卫舰）
        if not want_size and not want_class then
            local m = {}
            for _, x in ipairs(pool) do
                if x.c.size == "M" then m[#m + 1] = x end
            end
            if #m > 0 then pool = m end
        end
    end
    if #pool == 0 then
        return nil, "附近的船坞没有卖" .. (want_class and "这种" or (PURPOSE_CN[purpose] or "这种")) .. "船"
    end
    local n = O.count(text) or 1
    n = math.max(1, math.min(n, 10))
    local credits = num(tbl(req.player).credits) or 0
    -- 买得起的里面挑最贵的（一般更能干），都买不起就挑最便宜的
    table.sort(pool, function(a, b)
        local pa, pb = num(a.sh.price) or 0, num(b.sh.price) or 0
        if pa ~= pb then return pa > pb end
        return a.yi < b.yi   -- 同价优先近的船坞
    end)
    local choice
    for _, x in ipairs(pool) do
        if (num(x.sh.price) or 0) * n <= credits then choice = x break end
    end
    local note
    if not choice then
        choice = pool[#pool]
        note = "账上的钱可能不够（" .. money(credits) .. " Cr）"
    end
    local grade = "medium"
    if any(text, { "低配", "便宜", "省钱", "最低" }) then grade = "low"
    elseif any(text, { "高配", "顶配", "最好", "满配" }) then grade = "high" end
    local item = { kind = "buy", yard = choice.yi, ship = s(choice.sh.id), name = s(choice.sh.name), count = n, grade = grade }
    local fno = text:match("舰队%s*#?%s*(%d+)")
    if fno then
        for _, f in ipairs(fleets(req)) do
            if tostring(math.floor(num(f.id) or -1)) == fno then item.fleet = tonumber(fno) end
        end
    end
    return item, note
end

------------------------------------------------------------------------
-- 行情路线（同 prompts.market_routes）
------------------------------------------------------------------------
function O.market_routes(ev, limit)
    local ships = {}
    for _, x in ipairs(seq(tbl(ev).ships)) do
        if type(x) == "table" then ships[#ships + 1] = x end
    end
    local out = {}
    for _, w in ipairs(seq(tbl(ev).wares)) do
        if type(w) == "table" then
            local wid = s(w.id)
            local best, cap = nil, 0
            for _, sh in ipairs(ships) do
                local caps = tbl(sh.caps)
                local c = num(caps[wid]) or num(caps["$" .. wid]) or 0
                if c > cap then best, cap = sh, c end
            end
            for _, so in ipairs(seq(w.sells)) do
                for _, bo in ipairs(seq(w.buys)) do
                    if type(so) == "table" and type(bo) == "table" and s(so.id) ~= s(bo.id) then
                        local unit = (num(bo.price) or 0) - (num(so.price) or 0)
                        if unit > 0 then
                            local n = math.min(num(so.amount) or 0, num(bo.amount) or 0)
                            if cap > 0 then n = math.min(n, cap) end
                            n = math.floor(n)
                            if n > 0 then
                                out[#out + 1] = { ware = wid, wname = s(w.name) ~= "" and s(w.name) or wid, buy = so, sell = bo,
                                                  unit = unit, amount = n, profit = unit * n, ship = best, cap = cap }
                            end
                        end
                    end
                end
            end
        end
    end
    table.sort(out, function(a, b) return a.profit > b.profit end)
    local r = {}
    for i = 1, math.min(#out, limit or 5) do r[i] = out[i] end
    return r
end

------------------------------------------------------------------------
-- 部下：汇报
------------------------------------------------------------------------
local function self_status(req)
    local w = tbl(tbl(req.world).npc)
    local bits = {}
    local h = num(w.hull)
    if h and h < 90 then bits[#bits + 1] = "船体 " .. math.floor(h) .. "%" end
    if s(w.order) ~= "" then bits[#bits + 1] = "正在" .. s(w.order) end
    local en = num(w.enemies_nearby)
    if en and en > 0 then bits[#bits + 1] = "附近有 " .. math.floor(en) .. " 艘敌船" end
    if #bits == 0 then return "" end
    return join(bits, "，") .. "。"
end

local function status_report(req)
    local fl = fleet_list(req)
    local counts, idle, damaged = {}, {}, {}
    for _, f in ipairs(fl) do
        local p = s(f.purpose)
        counts[p] = (counts[p] or 0) + 1
        if is_idle(f) then idle[#idle + 1] = f end
        local h = num(f.hull)
        if h and h < 60 then damaged[#damaged + 1] = f end
    end
    local out = {}
    local me = self_status(req)
    if me ~= "" and flavor(req) == "captain" then out[#out + 1] = "我这边：" .. me end
    local money_ = num(tbl(req.player).credits)
    if money_ then out[#out + 1] = "账上 " .. money(money_) .. " Cr。" end
    if #fl > 0 then
        local parts = {}
        for _, p in ipairs({ "trade", "mine", "fight", "build", "auxiliary" }) do
            if counts[p] then parts[#parts + 1] = PURPOSE_CN[p] .. " " .. counts[p] end
        end
        out[#out + 1] = "名下船只 " .. #fl .. " 艘（" .. join(parts, "、") .. "）。"
    end
    if #idle > 0 then out[#out + 1] = "闲着的：" .. labels(idle, 5) .. "。" end
    if #damaged > 0 then out[#out + 1] = "受损的：" .. labels(damaged, 5) .. "。" end
    local sts = station_list(req)
    if #sts > 0 then
        local nomgr = {}
        for _, x in ipairs(sts) do
            if s(x.manager) == "" then nomgr[#nomgr + 1] = s(x.name) end
        end
        out[#out + 1] = "空间站 " .. #sts .. " 座" .. (#nomgr > 0 and ("，没有经理的：" .. join(nomgr)) or "") .. "。"
        -- 生产明细：最多说 3 座有问题的站、每座 3 种货；都没问题且有实时数据就报个平安
        local said, anyrates = 0, false
        for _, x in ipairs(sts) do
            if yes(x.rates) then anyrates = true end
            local probs = station_ware_problems(x)
            if #probs > 0 and said < 3 then
                said = said + 1
                table.sort(probs, function(a, b) return (a.hours or 99) < (b.hours or 99) end)
                local parts = {}
                for i = 1, math.min(3, #probs) do parts[#parts + 1] = ware_problem_text(probs[i]) end
                local extra = ""
                if (num(x.pwait) or 0) > 0 then extra = "，" .. math.floor(num(x.pwait)) .. " 个模块缺原料停工" end
                if (num(x.pfull) or 0) > 0 then extra = extra .. "，" .. math.floor(num(x.pfull)) .. " 个模块仓库满停工" end
                out[#out + 1] = s(x.name) .. "：" .. join(parts, "；") .. extra .. "。"
            end
        end
        if said == 0 and anyrates then out[#out + 1] = "各站原料和库存都正常。" end
    end
    local cs = campaigns(req)
    if #cs > 0 then
        local parts = {}
        for _, c in ipairs(cs) do
            parts[#parts + 1] = "#" .. s(c.id) .. " 正在打 " .. s(c.sector)
        end
        out[#out + 1] = "作战计划：" .. join(parts, "；") .. "。"
    end
    local building = seq(own(req).building)
    if #building > 0 then out[#out + 1] = "还在建造的：" .. join(building) .. "。" end
    if #out == 0 then return "一切正常，没什么可报告的。" end
    return table.concat(out, "")
end

local HELP = "我能办的（离线模式能办的都列在这里）：\n"
    .. "· 查：我的船都在哪、哪些船闲着/受损、我有多少船；有哪些/缺哪些蓝图、蓝图多少钱；有哪些长期路线和任务。\n"
    .. "· 船长命令：跟着我、攻击正在打我的船、撤退停靠、原地待命、前往星区、恢复原来的工作；也能让受损船去修理或改装。\n"
    .. "· 调度：派几艘货船去某星区贸易、派矿船去有对应矿产的星区采矿、派战舰巡逻、侦察指定势力、护航或夺船；可以点名船、星区和数量。\n"
    .. "· 计划：买船/造船、改装、买部署物（升级/补给）；组建/解散舰队、清剿星区/打垮势力、增援或停止作战计划。\n"
    .. "· 经营：查行情→跑单；给站拨建造/运营资金、派经理、把货船/矿船编入空间站；停长期路线。\n"
    .. "· 维克托还能定规矩（不要往某星区派船 / 不打某势力 / 一千万以下自己决定…），问他“有哪些规矩”“最近做了什么”。\n"
    .. "· 会议：总督可以召集经理/舰长开多人会议（“开个会”“散会”），离线也会有多人口吻的简短播报。\n"
    .. "· 普通 NPC：问工作/消息/商品，接送货或清剿委托，谈好感/停火/许可证，雇护航；可砍价、夸奖或威胁（结果按游戏关系和规则处理）。\n"
    .. "· 下面这些要**在线（大模型）模式**才能办：买模块蓝图、船对船转移货物、调船员、卖船、取消在建的站、站务配置（贸易商品/交易开关/买卖限制/折扣/模块配装档次）、"
    .. "设长期贸易路线、建站/扩建。切模式用 /aimode。\n"
    .. "· 面板：Ctrl+Shift+C 开关通讯面板；右键船/站 → AI 通讯。\n"
    .. "· 经营报告：/report（或 /aireport）立刻生成一份；每天自动一份（账户/船/站/站务/路线/作战）。\n"
    .. "· 任务：问“我有什么任务/委托”会汇报进行中的委托和待确认的委托（这些委托也在原版任务列表里跟踪）。\n"
    .. "· 例子：“派 3 艘货船去阿尔贡主星贸易”“让受损的战舰去修理”“给电池2拨款 50 万”“停止计划 #2”“汇报情况”。可把示例里的数量、船名、站名和星区换成你自己的。"

------------------------------------------------------------------------
-- 资产查询/定位（2026-11-08 P0-1）：只读，不产生任何动作。
-- 问法：某船在哪 / 哪几艘闲着 / 哪些船受损 / 我有几艘船（资产概况）。
-- 带命令词的句子（"受损的船去修理""派 3 艘货船去贸易"）不在这里拦截。
------------------------------------------------------------------------
local function cmd_text(f)
    if s(f.cmdn) ~= "" then
        local a = s(f.assign)
        return "隶属 " .. s(f.cmdn) .. (a ~= "" and ("（" .. a .. "）") or "")
    elseif s(f.cmd) ~= "" then
        return "隶属 [" .. s(f.cmd) .. "]"
    end
    return ""
end

local function ship_desc(f)
    local bits = { ship_label(f) }
    if s(f.sector) ~= "" then bits[#bits + 1] = "在 " .. s(f.sector) end
    if ship_is_idle(f) then
        bits[#bits + 1] = "空闲"
    elseif s(f.order) ~= "" then
        bits[#bits + 1] = "任务：" .. s(f.order)
    end
    local h = num(f.hull)
    if h then bits[#bits + 1] = "船体 " .. math.floor(h + 0.5) .. "%" end
    local c = cmd_text(f)
    if c ~= "" then bits[#bits + 1] = c end
    return table.concat(bits, "，")
end

function O.asset_query(req, text)
    local fleet = fleet_list(req)
    if #fleet == 0 then return nil end
    -- 问蓝图时交给 O.blueprint_query（「我有哪些蓝图」不能被当成资产汇总）
    local tlow = text:lower()
    if tlow:find("蓝图", 1, true) or tlow:find("图纸", 1, true) or tlow:find("blueprint", 1, true) then return nil end
    -- 问长期贸易路线交给 O.ops_daily（P0-4）
    if tlow:find("路线", 1, true) or tlow:find("长线", 1, true) or tlow:find("循环跑", 1, true) then return nil end
    -- 问委托/任务交给 O.ops_daily（P1-8a）
    if tlow:find("任务", 1, true) or tlow:find("委托", 1, true) then return nil end
    local ask_where = any(text, { "在哪", "在哪儿", "哪里", "哪儿", "位置", "到哪", "去哪", "在什么地方" })
    local ask_count = any(text, { "哪几", "哪些", "几艘", "多少", "有几" })
    local ask_see = any(text, { "查", "看看", "看一下", "列出", "列一下", "找" })
    local ask_q = ask_count or ask_see or any(text, { "吗", "呢", "什么", "哪" })
    local idle_w = any(text, { "闲着", "闲置", "空闲", "没事干", "没任务", "没活干" })
    local dmg_w = any(text, { "受损", "受伤", "坏了", "被打了", "残血" })
    local mine_w = any(text, { "我的船", "我的舰", "我有", "我这", "资产", "舰队", "船队", "多少艘船" })
    -- 命令动词：出现这些说明是下令，不是查询（所有查询分支都不拦，评审 RISK 1 + 复检补的跟随/护航动词、行情）
    local cmd_w = any(text, { "派", "去修", "去干", "去贸易", "去采矿", "去巡逻", "安排",
                              "调去", "调回", "改成", "换成", "改", "换", "跑单", "跑一趟", "过去", "给我调",
                              "过来", "跟上", "跟随", "护航", "护送", "保护", "守卫", "编队", "编入",
                              "行情", "价格" })
    local named = find_ships(text, fleet)

    -- 1) 点名问位置/状态（"帮我找货船甲""看下货船甲"）
    if #named > 0 and not cmd_w and (ask_where or ask_see or any(text, { "情况", "怎么样", "状态", "任务", "船体" })) then
        local out = {}
        for i, f in ipairs(named) do
            if i > 5 then break end
            out[#out + 1] = ship_desc(f)
        end
        return { reply = "长官，" .. table.concat(out, "；") .. "。", actions = {}, notes = {} }
    end

    -- 2) 哪些船闲着
    if idle_w and ask_q and not cmd_w then
        local out = {}
        for _, f in ipairs(fleet) do
            if #out < 8 and ship_is_idle(f) then
                out[#out + 1] = ship_label(f) .. (s(f.sector) ~= "" and ("（" .. s(f.sector) .. "）") or "")
            end
        end
        if #out == 0 then
            return { reply = "长官，现在没有闲着的船，都在干活。", actions = {}, notes = {} }
        end
        return { reply = "长官，闲着的船（" .. #out .. " 艘）：" .. table.concat(out, "、") .. "。要派活直接说。", actions = {}, notes = {} }
    end

    -- 3) 哪些船受损（纯查询，不是命令）
    if dmg_w and ask_q and not cmd_w and not any(text, { "修理", "维修", "修一下" }) then
        local out = {}
        for _, f in ipairs(fleet) do
            local h = num(f.hull)
            if h and h < 90 and #out < 8 then
                out[#out + 1] = ship_label(f) .. "（船体 " .. math.floor(h + 0.5) .. "%，"
                    .. (s(f.sector) ~= "" and s(f.sector) or "未知星区") .. "）"
            end
        end
        if #out == 0 then
            return { reply = "长官，没有船体低于 90% 的船，都挺结实。", actions = {}, notes = {} }
        end
        return { reply = "长官，受损的船（" .. #out .. " 艘）：" .. table.concat(out, "、") .. "。要修就说“受损的船去修理”。", actions = {}, notes = {} }
    end

    -- 4) 资产概况
    if mine_w and not cmd_w and (ask_count or any(text, { "情况", "概览", "汇总", "怎么样" })) then
        local n, idle, dmg = #fleet, 0, 0
        for _, f in ipairs(fleet) do
            if ship_is_idle(f) then idle = idle + 1 end
            local h = num(f.hull)
            if h and h < 90 then dmg = dmg + 1 end
        end
        return {
            reply = "长官，你名下这些船（不含我正开着的）一共 " .. n .. " 艘：闲着 " .. idle .. " 艘，受损（船体低于 90%）的 " .. dmg
                .. " 艘。问“某某在哪”或“哪几艘闲着”我给你列。",
            actions = {}, notes = {},
        }
    end

    -- 5) 「我的船都在哪」「船都在哪」：按船列位置（最多 10 艘）；排除船坞/工厂这类“船”字开头的建筑
    if ask_q and ask_where and #named == 0 and not cmd_w
        and any(text, { "我的船", "我的舰", "船都", "所有船", "全部船", "船在哪", "舰在哪", "资产" })
        and not any(text, { "船坞", "造船厂", "码头", "工厂", "空间站" }) then
        local out = {}
        for _, f in ipairs(fleet) do
            if #out < 10 then
                out[#out + 1] = ship_label(f) .. (s(f.sector) ~= "" and ("（" .. s(f.sector) .. "）") or "（星区未知）")
            end
        end
        return { reply = "长官，船的位置：" .. table.concat(out, "、") .. "。", actions = {}, notes = {} }
    end

    return nil
end

------------------------------------------------------------------------
-- 蓝图查询（2026-11-08 P0-2a，只读）：数据由 ui/ai_comms.lua 的 L.AddBlueprints 在
-- 这句话提到“蓝图”时补上（游戏实时：已拥有 + 可买模块蓝图/价格/势力/许可证）。
-- 买蓝图走计划（P0-2b）：有许可证的才给计划；缺许可证直接说明，不假装。
------------------------------------------------------------------------
local function bp_find(list, text)
    local low = text:lower()
    for _, o in ipairs(seq(list)) do
        if type(o) == "table" then
            local name, id = s(o.name), s(o.id)
            local base = name:gsub("生产模块", ""):gsub("模块", "")
            if (name ~= "" and low:find(name:lower(), 1, true))
                or (#base >= 2 and low:find(base:lower(), 1, true))
                or (id ~= "" and low:find(id:lower(), 1, true)) then
                return o
            end
        end
    end
    return nil
end

function O.blueprint_query(req, text)
    local low = text:lower()
    if not (low:find("蓝图", 1, true) or low:find("图纸", 1, true) or low:find("blueprint", 1, true)) then return nil end
    local b = tbl(own(req)).blueprints
    local buywords = any(text, { "买", "购买", "订购", "下单", "搞到", "弄到" })
    -- 命令词：带这些说明是在下别的命令（"派 3 艘货船去贸易，别管蓝图"），不能当查询拦下来（评审 R1）
    local cmd_w = any(text, { "派", "跟着", "跟上", "跟随", "护航", "护送", "保护", "守卫", "编队", "编入", "别买", "不要买", "不买",
                              "去贸易", "去采矿", "去巡逻", "安排", "调去", "调回", "改成", "换成", "跑单",
                              "别管", "以后再说", "先不管", "等等", "算了" })
    local q = any(text, { "哪些", "哪几", "哪里", "多少钱", "多少", "价格", "有哪", "已有", "有了",
                          "清单", "列表", "缺", "差", "看看", "查", "介绍", "报一下", "吗", "呢" })
    if cmd_w then return nil end
    if type(b) ~= "table" then
        if q then
            return { reply = "蓝图数据没读到（可能是旧版游戏端，或界面还没刷新）。重启一次游戏再问我。", actions = {}, notes = {} }
        end
        return nil
    end
    local count, mods, total = num(b.count) or 0, num(b.mods) or 0, num(b.total) or 0
    local missing = seq(b.missing)
    local has = seq(b.has)
    local named = bp_find(missing, text)
    local ownedone = bp_find(has, text)
    -- 「买蓝图」意图：明确在说蓝图购买（"买蓝图"/"买能量电池蓝图"），不是"买 2 艘货船，蓝图以后再说"
    local buy_intent = buywords and (text:find("买蓝图", 1, true) or text:find("购买蓝图", 1, true)
        or text:find("蓝图买", 1, true) or named ~= nil or ownedone ~= nil)

    if named then
        local t = s(named.name) .. "：" .. math.floor((num(named.price) or 0) + 0.5) .. " Cr（" .. s(named.fac) .. " 卖）"
        if not yes(named.licensed) and s(named.lic) ~= "" then
            t = t .. "，得先有许可证：" .. s(named.lic)
        end
        if buywords then
            if not yes(named.licensed) and s(named.lic) ~= "" then
                return { reply = "长官，" .. t .. "。缺许可证，买不了；先把许可证办下来再说。", actions = {}, notes = {} }
            end
            -- 买蓝图计划（P0-2b）：面板上会由游戏端再按实时价/许可证复核，点执行才扣钱
            return {
                reply = "收到，长官。买 " .. s(named.name) .. " 的蓝图，约 " .. math.floor((num(named.price) or 0) + 0.5)
                    .. " Cr（" .. s(named.fac) .. " 卖）。计划放面板上了，你点执行才扣钱。",
                actions = { { type = "plan", items = { { kind = "blueprint", wares = { s(named.id) },
                                                         names = { s(named.name) } } } } },
                notes = {},
            }
        end
        return { reply = "长官，" .. t .. "。这张蓝图你还没有。", actions = {}, notes = {} }
    end
    if ownedone then
        return { reply = "长官，" .. s(ownedone.name) .. " 的蓝图你已经有" .. (buywords and "了，不用再买。" or "了。"), actions = {}, notes = {} }
    end
    if buy_intent then
        return { reply = "长官，买蓝图得点名哪一张（比如“买能量电池蓝图”），一次最多 5 张。你共有 " .. count
            .. " 个蓝图，可买的模块蓝图 " .. total .. " 种、已有 " .. mods .. " 种、缺 " .. (total - mods) .. " 种；问“缺哪些蓝图”我给你列。",
            actions = {}, notes = {}, suggest = { "缺哪些蓝图", "我有哪些蓝图" } }
    end
    if not q then return nil end
    if any(text, { "缺", "差", "没有", "还没有" }) then
        local out = {}
        for i, o in ipairs(missing) do
            if i > 8 then break end
            local t = s(o.name) .. "（" .. math.floor((num(o.price) or 0) + 0.5) .. " Cr，" .. s(o.fac) .. "）"
            if not yes(o.licensed) and s(o.lic) ~= "" then t = t .. " 需许可证" end
            out[#out + 1] = t
        end
        if #out == 0 then
            return { reply = "长官，可买的模块蓝图你全都有了（共 " .. total .. " 种）。", actions = {}, notes = {} }
        end
        return { reply = "长官，还缺 " .. (total - mods) .. " 种模块蓝图，比如：" .. join(out, "；") .. "。", actions = {}, notes = {} }
    end
    if any(text, { "有哪", "哪些", "已有", "有了", "清单", "列表" }) then
        local out = {}
        for i, o in ipairs(has) do
            if i > 10 then break end
            out[#out + 1] = s(o.name)
        end
        if #out == 0 then
            return { reply = "长官，模块蓝图你一张都还没有。可买的一共 " .. total .. " 种，问“缺哪些蓝图”我给你列。", actions = {}, notes = {} }
        end
        return { reply = "长官，你已有 " .. mods .. " 种模块蓝图（总共 " .. count .. " 个蓝图）：" .. join(out, "、") .. "。", actions = {}, notes = {} }
    end
    return { reply = "长官，你共有 " .. count .. " 个蓝图；可买的模块蓝图 " .. total .. " 种，已有 " .. mods
        .. " 种、缺 " .. (total - mods) .. " 种。可以问“缺哪些蓝图”或“能量电池蓝图多少钱”。", actions = {}, notes = {} }
end

------------------------------------------------------------------------
-- 日常操作（P0-3，2026-11-08）：改名 / 编入调出 / 追加资金。都会走计划面板，点执行才生效。
------------------------------------------------------------------------
local OPS_MARKERS = { "改名为", "改名成", "改名叫", "改名", "改叫", "叫做" }

local function ops_station(text, req)
    for _, st in ipairs(station_list(req)) do
        local nm = s(st.name)
        if nm ~= "" and text:find(nm, 1, true) then return st end
    end
    return nil
end


-- 去掉首尾的整字空白/标点（评审 R1：按字节剥 [%p] 会切坏多字节汉字）
local OPS_TAIL = { "。", "！", "？", "，", "、", ".", "!", "?", ",", " ", "\t", "\r", "\n" }
local function ops_trim_tail(sv)
    local changed = true
    while changed and sv ~= "" do
        changed = false
        for _, t in ipairs(OPS_TAIL) do
            if #sv >= #t and sv:sub(-#t) == t then
                sv = sv:sub(1, #sv - #t)
                changed = true
            end
        end
    end
    return sv
end

local OPS_HEAD = { "把", "将", "给", "帮", "请", " ", "\t" }
local function ops_trim_head(sv)
    local changed = true
    while changed and sv ~= "" do
        changed = false
        for _, t in ipairs(OPS_HEAD) do
            if #sv >= #t and sv:sub(1, #t) == t then
                sv = sv:sub(#t + 1)
                changed = true
            end
        end
    end
    return sv
end

-- 粗略检查是不是合法 UTF-8（防止把半个汉字塞进 set_object_name）
local function ops_utf8_ok(sv)
    local i, n = 1, #sv
    while i <= n do
        local b = sv:byte(i)
        local len = nil
        if b < 0x80 then len = 1
        elseif b >= 0xC2 and b <= 0xDF then len = 2
        elseif b >= 0xE0 and b <= 0xEF then len = 3
        elseif b >= 0xF0 and b <= 0xF4 then len = 4 end
        if not len or i + len - 1 > n then return false end
        for j = i + 1, i + len - 1 do
            local c = sv:byte(j)
            if c < 0x80 or c > 0xBF then return false end
        end
        i = i + len
    end
    return true
end

local OPS_CN = { ["零"] = 0, ["一"] = 1, ["二"] = 2, ["两"] = 2, ["三"] = 3, ["四"] = 4,
                  ["五"] = 5, ["六"] = 6, ["七"] = 7, ["八"] = 8, ["九"] = 9 }
-- 中文数字：五十万 / 一千二百万 / 三千（够日常说法用）
local function ops_cn_num(sv)
    local total, section, num = 0, 0, 0
    local i = 1
    while i <= #sv do
        local b = sv:byte(i)
        local len = 1
        if b >= 0xC2 and b <= 0xDF then len = 2
        elseif b >= 0xE0 and b <= 0xEF then len = 3
        elseif b >= 0xF0 and b <= 0xF4 then len = 4 end
        local ch = sv:sub(i, i + len - 1)
        i = i + len
        local d = OPS_CN[ch]
        if d then
            num = num * 10 + d
        elseif ch == "十" then
            section = section + (num == 0 and 1 or num) * 10
            num = 0
        elseif ch == "百" then
            section = section + (num == 0 and 1 or num) * 100
            num = 0
        elseif ch == "千" then
            section = section + (num == 0 and 1 or num) * 1000
            num = 0
        elseif ch == "万" then
            total = total + (section + num) * 10000
            section, num = 0, 0
        elseif ch == "亿" then
            total = (total + section + num) * 100000000
            section, num = 0, 0
        end
    end
    return total + section + num
end

local function ops_money(text)
    local n = text:match("([%d,]+%.?%d*)%s*亿")
    if n then return math.floor(tonumber((n:gsub(",", ""))) * 100000000 + 0.5) end
    n = text:match("([%d,]+%.?%d*)%s*千万")
    if n then return math.floor(tonumber((n:gsub(",", ""))) * 10000000 + 0.5) end
    n = text:match("([%d,]+%.?%d*)%s*百万")
    if n then return math.floor(tonumber((n:gsub(",", ""))) * 1000000 + 0.5) end
    n = text:match("([%d,]+%.?%d*)%s*万")
    if n then return math.floor(tonumber((n:gsub(",", ""))) * 10000 + 0.5) end
    n = text:match("([%d,]+)%s*[Cc][Rr]") or text:match("([%d,]+)%s*信用点") or text:match("([%d,]+)%s*块")
    if n then return tonumber((n:gsub(",", ""))) end
    local c = text:match("([零一二两三四五六七八九十百千万亿]+)%s*万")
    if c then return ops_cn_num(c) * 10000 end
    c = text:match("([零一二两三四五六七八九十百千万亿]+)%s*[Cc][Rr]")
    if c then return ops_cn_num(c) end
    c = text:match("([零一二两三四五六七八九十百千万亿]+)%s*信用点")
    if c then return ops_cn_num(c) end
    n = text:match("(%d%d%d%d+)")
    if n then return tonumber(n) end
    return nil
end

local function ops_plan_reply(res, item, req)
    res.actions[#res.actions + 1] = { type = "plan", items = { item } }
    res.reply = "收到，长官。" .. item_text(item, req) .. "。计划放面板上了，你点执行才生效。"
    res.notes = res.notes or {}
    return res
end

function O.ops_daily(req, text)
    local low = text:lower()
    -- 0) 委托任务（P1-8a）：查询进行中的委托 / 当前待确认的委托
    local task_cmd = any(text, { "派", "去", "放弃", "改成", "换成", "调", "编", "安排", "取消",
                                 "让", "给", "过来", "跟上", "跟随", "护航", "护送", "保护", "守卫", "打", "攻击" })
    if any(text, { "任务", "委托", "委托进展", "任务进展" })
        and any(text, { "哪些", "什么", "有没有", "进展", "情况", "查", "看看", "我的", "清单", "列表", "怎么回事",
                        "怎么样", "如何", "进度", "完成", "剩", "时间", "多久" })
        and not task_cmd then
        local tasks = seq(tbl(own(req)).tasks)
        local offer = tbl(own(req)).offer
        local bits = {}
        for i, x in ipairs(tasks) do
            if i > 6 then break end
            local kc = ({ deliver = "送货", kill = "清剿" })[s(x.kind)] or s(x.kind)
            bits[#bits + 1] = "「" .. s(x.title) .. "」（" .. kc .. "，报酬 " .. (num(x.reward) or 0) .. " Cr，委托人 " .. s(x.giver) .. "）"
        end
        local out = ""
        if #bits > 0 then out = "进行中的委托：" .. join(bits, "；") .. "。" end
        if type(offer) == "table" and s(offer.title) ~= "" then
            out = out .. "当前有个待确认的委托：「" .. s(offer.title) .. "」（报酬 " .. (num(offer.reward) or 0) .. " Cr），在面板上点接受/拒绝。"
        end
        if out == "" then out = "长官，现在没有进行中的委托，也没有待确认的委托。" end
        return { reply = out, actions = {}, notes = {} }
    end

    -- 0) 长期贸易路线（P0-4）：查询 / 停止（数据在 world.own.routes，由 ai_comms.xml 收集）
    if any(text, { "路线", "长线", "循环跑", "长期贸易" }) then
        local routes = seq(tbl(own(req)).routes)
        if any(text, { "停止", "停掉", "取消", "别跑", "不跑", "停一下" }) then
            local res = { actions = {}, notes = {} }
            return ops_plan_reply(res, { kind = "route_stop", ship = nil, shipid = "" }, req)
        end
        if any(text, { "哪些", "有哪些", "查询", "看看", "我的", "在跑", "清单", "情况", "几条" }) then
            if #routes == 0 then
                return { reply = "长官，现在没有船在跑长期贸易路线。", actions = {}, notes = {} }
            end
            local out = {}
            for i, r in ipairs(routes) do
                if i > 8 then break end
                out[#out + 1] = s(r.name) .. "：" .. s(r.buy) .. " 买 " .. s(r.warename or r.ware)
                    .. " × " .. (num(r.amount) or 0) .. " → " .. s(r.sell) .. " 卖"
            end
            return { reply = "长官，正在跑长期路线的船：" .. join(out, "；") .. "。要停就说“停止长期路线”。", actions = {}, notes = {} }
        end
    end
    -- 1) 改名
    local idx, mlen = nil, nil
    for _, mk in ipairs(OPS_MARKERS) do
        local i = text:find(mk, 1, true)
        if i and (not idx or i < idx) then
            idx, mlen = i, #mk
        end
    end
    if idx then
        local newname = ops_trim_tail(ops_trim_head(text:sub(idx + mlen)))
        local prefix = ops_trim_head(text:sub(1, idx - 1))
        local fl = fleet_list(req)
        local ships = find_ships(prefix ~= "" and prefix or text, fl)
        local st = ops_station(prefix ~= "" and prefix or text, req)
        local item, who = nil, nil
        if #ships > 0 then
            item = { kind = "rename", target = s(ships[1].id), tkind = "ship", name = newname }
            who = s(ships[1].name)
        elseif st then
            item = { kind = "rename", target = s(st.id), tkind = "station", name = newname }
            who = s(st.name)
        end
        if not item then
            return { reply = "长官，要改哪艘船/哪个站？说名字或编号，我照做。", actions = {}, notes = {} }
        end
        if newname == "" then
            return { reply = "长官，改成什么名字？", actions = {}, notes = {} }
        end
        if not ops_utf8_ok(newname) then
            return { reply = "长官，这个新名字我没听清，再说一遍？", actions = {}, notes = {} }
        end
        if #newname > 40 then
            return { reply = "长官，名字太长（最多 40 个字）。", actions = {}, notes = {} }
        end
        local res = { actions = {}, notes = {} }
        return ops_plan_reply(res, item, req)
    end

    -- 2) 追加资金（建造账户 / 运营账户）；没给金额就交给原来的“派经理/拨款”流程处理
    if any(text, { "拨款", "打钱", "转钱", "追加资金", "追加运营", "追加建造", "给资金", "打款" }) then
        -- “派经理/招经理”是原来 staff 流程的事，别抢（评审 NIT）
        if any(text, { "派经理", "招经理", "上任", "入职", "经理" }) then return nil end
        local amt = ops_money(text)
        if amt and amt > 0 then
            local st = ops_station(text, req)
            if not st and s(tbl(req.npc).role) == "own_station" then
                local me = s(tbl(own(req)).self)
                for _, x in ipairs(station_list(req)) do
                    if s(x.id) == me then st = x end
                end
            end
            if not st then
                return { reply = "长官，给哪个站拨款？说站名或编号。", actions = {}, notes = {} }
            end
            local credits = num(tbl(req.player).credits) or 0
            if amt > credits then
                return { reply = "长官，账户只有 " .. money(credits) .. " Cr，拨不了这么多。", actions = {}, notes = {} }
            end
            local part = "ops"
            if any(text, { "建造", "建材", "盖", "施工" }) then part = "build" end
            local res = { actions = {}, notes = {} }
            return ops_plan_reply(res, { kind = "fund", station = s(st.id), part = part, amount = amt }, req)
        end
        return nil
    end

    -- 3) 调出下属（“编入某站/某舰队/编到我名下”交给原来的流程处理；这里只处理调出）
    local remove = any(text, { "调出", "移出", "脱离", "不再隶属", "解除编队", "去掉上级" })
    local imper = text:find("把", 1, true) or text:find("给我", 1, true) or text:find("帮我", 1, true)
        or text:find("将", 1, true) or text:find("命令", 1, true) or text:find("让", 1, true)
    if remove and imper then
        local fl = fleet_list(req)
        local ships = find_ships(text, fl)
        if #ships == 0 then
            return { reply = "长官，要把哪艘船调出？说船名或编号。", actions = {}, notes = {} }
        end
        local res = { actions = {}, notes = {} }
        return ops_plan_reply(res, { kind = "commander", ship = s(ships[1].id), commander = "" }, req)
    end
    return nil
end


------------------------------------------------------------------------
-- 部下：把一句话变成命令 / 计划
------------------------------------------------------------------------
local W = {
    bye = { "再见", "挂了", "没事了", "就这样", "下去吧", "去忙吧", "忙你的", "bye", "回头聊", "先这样", "通讯结束", "先到这儿" },
    help = { "帮助", "你能做什么", "能干什么", "怎么用", "命令列表", "help", "能办什么", "有哪些命令", "指令列表", "怎么下令" },
    status = { "汇报", "报告", "情况", "状态", "怎么样了", "怎么样", "近况", "多少钱", "余额", "有多少", "账上", "说说情况", "报个数", "目前如何" },
    market = { "行情", "价格", "哪里买", "哪里卖", "哪儿买", "哪儿卖", "便宜", "赚钱", "什么生意", "生意好做", "差价", "报价", "查价", "最近什么好卖", "哪里有货" },
    run = { "跑第", "跑单", "就跑", "跑这条", "跑一趟", "跑那条", "跑路线", "执行路线", "就按这条跑" },
    stop = { "停止", "取消", "结束", "撤兵", "收兵", "撤回", "叫停", "终止" },
    reinforce = { "增援", "支援计划", "加派" },
    disband = { "解散" },
    capture = { "夺下", "夺取", "夺船", "抢下", "抢过来", "抢了", "登舰", "俘获", "缴获" },
    buy = { "买", "造", "订购", "下单", "订造", "采购" },
    staff = { "经理", "拨款", "运营资金", "资金", "投入运营", "派个人" },
    repair = { "修理", "去修", "维修", "修一下", "修船", "送修", "修复" },
    refit = { "改装", "升级装备", "换装备", "配装", "重新配装", "装备升级", "换装", "配齐装备" },
    scout = { "侦察", "探索", "探路", "探图", "开图", "找到", "去找", "调查一下", "搜寻" },
    campaign = { "清剿", "扫荡", "剿灭", "肃清", "打垮", "消灭", "清理", "灭了", "进攻", "开战", "剿", "歼灭", "扫清" },
    escort = { "护送", "护航", "保护", "护卫", "近卫", "保镖", "编队", "编组", "编一支", "守卫", "守着", "看着", "守护", "护住" },
    to_station = { "编入", "分配给", "划给", "交给", "归" },
    trade = { "贸易", "做生意", "跑贸易", "买卖", "倒货" },
    mine = { "采矿", "挖矿", "采集", "开采" },
    patrol = { "巡逻", "巡航", "守住" },
    follow = { "跟着我", "跟上", "跟随", "过来", "护送我", "陪我", "跟我走", "跟紧" },
    attack = { "攻击", "开火", "打它", "干掉", "反击", "揍", "打他", "还手", "击毁" },
    dock = { "停靠", "靠港", "回港", "撤退", "撤", "躲", "回站" },
    hold = { "待命", "停下", "别动", "原地", "停船", "停一下" },
    ["goto"] = { "去", "前往", "飞往", "开到", "飞到" },
    resume = { "恢复", "继续原来", "回去干活", "继续工作", "原来的工作", "老本行", "接着干" },
    confirm = { "执行", "确认", "就这么办", "照办", "好的", "好", "可以", "行", "同意", "批准", "没问题", "执行吧",
                "确认执行", "执行计划", "办吧", "就这样办", "ok", "OK" },
    cancel_plan = { "算了", "不用了", "不要了", "取消吧", "取消", "先不管", "不办了" },
}

local function plan_reply(items, notes, req, paid)
    local parts = {}
    for _, it in ipairs(items) do parts[#parts + 1] = item_text(it, req) end
    local r = line("plan", req, { plan = join(parts, "；") })
    if paid then r = r .. line("plan_paid", req) end
    return r
end

local function sub_suggest(req)
    local role = s(tbl(req.npc).role)
    if role == "subordinate" then
        return { "汇报情况", "跟着我", "受损的船去修理", "帮助" }
    elseif role == "governor" then
        return { "汇报情况", "闲着的货船去贸易", "受损的船去修理", "帮助" }
    end
    return { "汇报情况", "给本站派经理拨款", "派 2 艘货船编入本站", "帮助" }
end

-- 返回 { reply, actions, notes, suggest }
------------------------------------------------------------------------
-- 多 NPC 会议（P1-10a，离线版）：总督把经理/舰长叫上线，用“【名字】台词”的形式轮流说话。
-- 在线模式由大模型扮演多方；离线这里只做简短的多人口吻播报。
------------------------------------------------------------------------
function O.meeting_chat(req, text)
    if any(text, { "散会", "结束会议", "会议结束", "就这样吧", "解散" }) then
        return { actions = { { type = "meeting_end" } },
                 reply = "【维克托】行，散会。刚才分下去的活都给我办利索。", notes = {} }
    end
    local lines = { "【维克托】人都到齐了，先说要紧的。" }
    local n = 0
    for _, st in ipairs(station_list(req)) do
        if n >= 2 then break end
        local probs = station_ware_problems(st)
        if #probs > 0 then
            n = n + 1
            local mgr = s(st.manager)
            lines[#lines + 1] = "【" .. (mgr ~= "" and mgr or "经理") .. "】" .. s(st.name) .. " 这边"
                .. ware_problem_text(probs[1]) .. "，我盯着。"
        end
    end
    if #lines == 1 then
        lines[#lines + 1] = "【经理】各站最近都还正常，没什么要叫苦的。"
    end
    lines[#lines + 1] = "【维克托】剩下的按刚才分工办，散了。"
    return { reply = table.concat(lines, " "), actions = {}, notes = {} }
end

local function sub_chat(req, text, state)
    local role = s(tbl(req.npc).role)
    local sid = s(tbl(req.npc).id)
    local st = state[sid] or {}
    state[sid] = st
    local low = text:lower()
    local res = { actions = {}, notes = {} }
    local function plan(items, paid)
        res.actions[#res.actions + 1] = { type = "plan", items = items }
        res.reply = plan_reply(items, res.notes, req, paid)
        st.last_plan = true
        return res
    end
    local function addnotes(ns)
        for _, n in ipairs(ns or {}) do res.notes[#res.notes + 1] = n end
    end
    local sectors = O.find_sectors(text, sector_list(req))

    -- 0. 总督：长期规矩、工作记录（离线也记得住，存在存档里）
    if role == "governor" then
        -- 多 NPC 会议（P1-10a）：已在会议里就走会议回复；说“开会”则发起会议
        if type(req.meeting) == "table" then
            return O.meeting_chat(req, text)
        end
        if any(text, { "开会", "开个会", "会议", "把经理叫来", "叫经理", "叫舰长", "召集" })
            and not any(text, { "散会", "结束会议" }) then
            local subj = text:gsub("^.*(开个?会|会议)[:：，,%s]*", "")
            subj = subj:gsub("[吧啊呀。！!？?%s]+$", "")
            return { actions = { { type = "meeting", subject = subj } },
                     reply = "【维克托】行，我把经理和舰长都叫上线，咱们开个短会。", notes = {} }
        end
        local g = O.gov_chat(req, text, state)
        if g then
            g.notes = g.notes or {}
            return g
        end
    end

    -- 1. 再见 / 帮助
    if any(low, W.bye) and utf8len(text) <= 12 then
        res.reply = line("bye", req)
        res.actions = { { type = "end_conversation" } }
        return res
    end
    if any(low, W.help) and not any(text, { "把", "给", "派", "买", "卖", "打", "攻击", "调", "编", "拨", "去", "修",
                                            "造", "停", "夺", "跟随", "护航", "建", "扩建", "取消", "设", "长期", "路线",
                                            "蓝图", "拨款", "开火", "停靠", "待命", "过来", "跟上", "改名", "转给", "调动" }) then
        res.reply = HELP
        res.suggest = { "汇报情况", "派 3 艘货船去贸易", "买 2 艘矿船", "受损的船去修理" }
        return res
    end
    if utf8len(text) <= 16 then
        if any(text, { "你好", "嗨", "早上好", "晚上好", "在吗", "hello", "hi" }) then
            res.reply = line("smalltalk", req)
            return res
        elseif any(text, { "最近怎么样", "你还好吗", "过得怎么样", "辛苦吗" }) then
            res.reply = line("smalltalk", req)
            return res
        elseif any(text, { "讲个笑话", "说个笑话", "逗我笑", "说点有趣的", "讲个段子" }) then
            res.reply = line("joke", req)
            return res
        elseif any(text, { "谢谢", "多谢", "辛苦了", "干得好", "做得漂亮", "你真靠谱" }) then
            res.reply = line("praise", req)
            return res
        end
    end
    -- 2. 确认 / 取消（整句就是这几个字）
    local bare = text:gsub("[%s%p]", ""):gsub("。", ""):gsub("，", ""):gsub("！", "")
    for _, w in ipairs(W.confirm) do
        if bare == w then
            res.reply = st.last_plan and pick(LINES.confirm) or pick(LINES.no_plan_confirm)
            return res
        end
    end
    for _, w in ipairs(W.cancel_plan) do
        if bare == w then
            res.reply = pick(LINES.cancel)
            return res
        end
    end

    -- 2.5 资产查询/定位（只读，不改任何东西；2026-11-08 P0-1）
    local aq = O.asset_query(req, text)
    if aq then return aq end

    -- 2.6 蓝图查询（只读，不改任何东西；2026-11-08 P0-2a）
    local bq = O.blueprint_query(req, text)
    if bq then return bq end

    -- 2.7 日常操作：改名 / 编入调出 / 追加资金（P0-3；都会出计划面板）
    local od = O.ops_daily(req, text)
    if od then return od end

    -- 3. 行情 / 跑单
    if any(text, W.run) then
        local m = st.market
        if not m then
            res.reply = "我手上还没有行情。先说“查一下能量电池的行情”。"
            res.suggest = { "查一下能量电池的行情", "查一下行情" }
            return res
        end
        local routes = O.market_routes(m, 5)
        local n = plan_number(text) or 1
        local r = routes[n]
        if not r then
            res.reply = "上次的行情里没有第 " .. n .. " 条能赚钱的路线。要不重新查一次？"
            return res
        end
        local ship = r.ship
        local named = find_ships(text, fleet_list(req))
        if #named > 0 then ship = named[1] end
        if not ship then
            res.reply = "没有能装这种货的货船。先买艘货船吧。"
            return res
        end
        local amount = r.amount
        if r.cap and r.cap > 0 then amount = math.min(amount, r.cap) end
        return plan({ { kind = "trade_run", ship = s(ship.id), ware = r.ware, warename = r.wname,
                        buy_at = s(r.buy.id), sell_at = s(r.sell.id), amount = amount,
                        buy_price = math.floor(num(r.buy.price) or 0), sell_price = math.floor(num(r.sell.price) or 0) } })
    end
    local function names_yard_ship()
        for _, y in ipairs(seq(own(req).yards)) do
            for _, sh in ipairs(seq(tbl(y).ships)) do
                local nm = s(sh.name)
                local head = nm:match("^(%S+)") or nm
                if utf8len(head) >= 2 and has(text, head) then return true end
            end
        end
        for _, cw in ipairs(CLASS_WORDS) do
            if any(text, cw[1]) then return true end
        end
        return false
    end
    local buy_intent = any(text, W.buy) and (purpose_from(text) ~= nil or has(text, "船") or O.count(text) ~= nil
        or names_yard_ship())
    if not buy_intent and (any(text, W.market) or (has(text, "查") and #O.find_wares(text) > 0)) then
        local wares = O.find_wares(text)
        if #wares == 0 then wares = O.DEFAULT_MARKET end
        local ws = {}
        for i = 1, math.min(#wares, 4) do ws[i] = wares[i] end
        res.actions = { { type = "market_query", wares = ws } }
        res.reply = pick({ "我查一下，稍等。", "好，我去翻翻各站的报价。", "等着，我问问附近的空间站。" })
        return res
    end

    -- 4. 作战计划：停止 / 增援
    if any(text, W.stop) and (has(text, "作战") or has(text, "清剿") or any(text, { "撤兵", "收兵", "#" })
        or (has(text, "计划") and plan_number(text))) then
        local cs = campaigns(req)
        local n = plan_number(text)
        local target
        for _, c in ipairs(cs) do
            if n and math.floor(num(c.id) or -1) == n then target = c end
        end
        if not target and not n and #cs == 1 then target = cs[1] end
        if not target then
            res.reply = #cs == 0 and "现在没有正在进行的作战计划。" or "停哪一个？说“停止计划 #编号”。"
            return res
        end
        return plan({ { kind = "campaign_stop", campaign = math.floor(num(target.id)) } })
    end
    if any(text, W.reinforce) and (has(text, "计划") or has(text, "#")) then
        local cs = campaigns(req)
        local n = plan_number(text)
        local target
        for _, c in ipairs(cs) do
            if n and math.floor(num(c.id) or -1) == n then target = c end
        end
        if not target and #cs == 1 then target = cs[1] end
        if not target then
            res.reply = "给哪个计划增援？说“增援计划 #编号”。"
            return res
        end
        local ships, ns = pick_ships(text, req, "fight", 3)
        addnotes(ns)
        if #ships == 0 then
            res.reply = fill(pick(LINES.no_ships), { kind = "战舰" })
            return res
        end
        return plan({ { kind = "campaign_add", campaign = math.floor(num(target.id)), ships = ids_of(ships) } })
    end
    if any(text, W.disband) then
        local fs = fleets(req)
        local n = plan_number(text)
        local target
        for _, f in ipairs(fs) do
            if (n and math.floor(num(f.id) or -1) == n) or (s(f.name) ~= "" and has(text, s(f.name))) then target = f end
        end
        if not target and #fs == 1 then target = fs[1] end
        if not target then
            res.reply = #fs == 0 and "现在没有舰队编组。" or "解散哪一支？说“解散舰队 #编号”。"
            return res
        end
        return plan({ { kind = "fleet_disband", fleet = math.floor(num(target.id)) } })
    end

    -- 5. 夺船：点名附近可夺取的大船（编号/船名，不用选中），否则用选中（或最近选中过）的目标
    if any(text, W.capture) then
        local caps = {}
        for _, x in ipairs(seq(own(req).capturables)) do
            if type(x) == "table" and s(x.id) ~= "" then caps[#caps + 1] = x end
        end
        local picked
        for id in text:gmatch("%u%u%u%-%d%d%d") do
            for _, x in ipairs(caps) do
                if s(x.id) == id then picked = x end
            end
        end
        if not picked then
            for _, x in ipairs(caps) do
                local nm = s(x.name)
                if utf8len(nm) >= 2 and has(text, nm) then picked = x break end
            end
        end
        if not picked then
            -- “那艘航母 / 驱逐舰”之类：按船名里的字找唯一一艘
            local hits = {}
            for _, x in ipairs(caps) do
                for _, w in ipairs({ "航母", "驱逐舰", "战列舰", "补给舰", "货船", "矿船", "建造船" }) do
                    if has(text, w) and has(s(x.name), w) then hits[#hits + 1] = x break end
                end
            end
            if #hits == 1 then picked = hits[1] end
        end
        local tg = picked or tbl(own(req).target)
        local function list_caps(head)
            local parts, sug = {}, {}
            for i, x in ipairs(caps) do
                if i <= 6 then
                    parts[#parts + 1] = "[" .. s(x.id) .. "] " .. s(x.name) .. "（" .. s(x.faction) .. "，" .. s(x.size)
                        .. (num(x.km) and ("，" .. math.floor(num(x.km)) .. " km") or "") .. "）"
                end
                if i <= 4 then sug[#sug + 1] = "夺下 " .. s(x.id) end
            end
            res.reply = head .. "附近能夺的大船：" .. join(parts, "；") .. "。说“夺下 编号”就行。"
            res.suggest = sug
            return res
        end
        if not picked and (s(tg.name) == "" or yes(tg.own)) then
            if #caps > 0 then return list_caps("要夺哪艘？") end
            res.reply = "附近没有能夺取的大船。飞到目标附近再叫我，或者先选中目标。"
            return res
        end
        if yes(tg.own) then
            res.reply = "那已经是咱们的船了。"
            return res
        end
        if s(tg.size) ~= "" and s(tg.size) ~= "L" and s(tg.size) ~= "XL" then
            if #caps > 0 then return list_caps(s(tg.name) .. " 不是大船，陆战队登不了舰。") end
            res.reply = s(tg.name) .. " 不是大船，陆战队登不了舰。直接打掉更省事。"
            return res
        end
        if not picked and tg.capturable ~= nil and not yes(tg.capturable) then
            if #caps > 0 then return list_caps(s(tg.name) .. " 夺不了。") end
            res.reply = s(tg.name) .. " 夺不了。"
            return res
        end
        local boarders, escorts = {}, {}
        for _, f in ipairs(fleet_list(req)) do
            if (num(f.marines) or 0) > 0 and #boarders < 10 then boarders[#boarders + 1] = s(f.id) end
        end
        if #boarders == 0 then
            res.reply = "我们没有带陆战队的船，夺不了。先给大船配些陆战队员。"
            return res
        end
        local used = {}
        for _, id in ipairs(boarders) do used[id] = true end
        for _, f in ipairs(candidates(req, "fight", used)) do
            if #escorts < 6 and (s(f.size) == "M" or s(f.size) == "L" or s(f.size) == "XL") then escorts[#escorts + 1] = s(f.id) end
        end
        local item = { kind = "capture", target = s(tg.name), boarders = boarders, escorts = escorts }
        if picked then item.target_id = s(picked.id) end
        return plan({ item })
    end

    -- 6. 买船（“买卫星”之类的部署物离线还不支持）
    if buy_intent then
        if any(text, { "卫星", "探测器", "信标", "雷", "激光塔" }) then
            res.reply = fill(pick(LINES.cant), { what = "买部署物" })
            return res
        end
        if any(text, { "空间站", "工厂", "建站" }) or (has(text, "造") and has(text, "站")) then
            res.reply = fill(pick(LINES.cant), { what = "建空间站" })
            return res
        end
        local item, note = buy_item(text, req)
        if note then res.notes[#res.notes + 1] = note end
        if not item then
            res.reply = note or "要买什么船？"
            res.notes = {}
            return res
        end
        return plan({ item }, true)
    end
    if any(text, { "建站", "建一座", "建个", "扩建", "部署卫星", "放卫星", "放信标" }) then
        res.reply = fill(pick(LINES.cant), { what = "建站、扩建和部署" })
        return res
    end

    -- 7. 空间站经理 / 资金
    if any(text, W.staff) then
        local stn = find_station(text, req)
        if not stn then
            local sts = station_list(req)
            local nomgr = {}
            for _, x in ipairs(sts) do
                if s(x.manager) == "" or (num(x.money) or 0) < (num(x.opmoney) or 0) then nomgr[#nomgr + 1] = x end
            end
            if #nomgr == 0 then
                res.reply = #sts == 0 and "您还没有空间站。" or "哪座站？说站名或编号。"
                return res
            end
            local items = {}
            for i = 1, math.min(#nomgr, 4) do items[#items + 1] = { kind = "staff", station = s(nomgr[i].id) } end
            return plan(items, true)
        end
        return plan({ { kind = "staff", station = s(stn.id) } }, true)
    end

    -- 8. 修理 / 改装
    if any(text, W.repair) then
        local ships, ns = pick_ships(text, req, nil, 0)
        addnotes(ns)
        if #ships == 0 then
            if any(text, { "我", "自己", "你" }) and self_ship(req) then
                ships = { self_ship(req) }
            else
                for _, f in ipairs(fleet_list(req)) do
                    local h = num(f.hull)
                    if h and h < 60 then ships[#ships + 1] = f end
                end
            end
        end
        if #ships == 0 and role == "subordinate" and self_ship(req) then ships = { self_ship(req) } end
        if #ships == 0 then
            res.reply = "没有需要修的船。"
            return res
        end
        return plan({ { kind = "assign", task = "repair", ships = ids_of(ships) } }, true)
    end
    if any(text, W.refit) then
        local ships, ns = pick_ships(text, req, nil, 0)
        addnotes(ns)
        if #ships == 0 and role == "subordinate" and self_ship(req) then ships = { self_ship(req) } end
        if #ships == 0 then
            res.reply = "改装哪艘？说船名或编号。"
            return res
        end
        local grade = "medium"
        if any(text, { "低配", "便宜" }) then grade = "low" elseif any(text, { "高配", "顶配", "最好", "满配" }) then grade = "high" end
        return plan({ { kind = "assign", task = "refit", ships = ids_of(ships), grade = grade } }, true)
    end

    -- 9. 侦察
    if any(text, W.scout) then
        local fac = find_faction(text, req)
        local ships, ns = pick_ships(text, req, nil, 0)
        addnotes(ns)
        if #ships == 0 then
            -- 小船优先
            -- 小船、战舰优先（货船、矿船、建造船留着干正事）
            local pool = candidates(req, nil)
            local function rank(f)
                local order = { S = 1, M = 2, L = 3, XL = 4 }
                local p = s(f.purpose)
                return (order[s(f.size)] or 5) + ((p == "fight" or p == "") and 0 or 10)
            end
            table.sort(pool, function(a, b)
                local ra, rb = rank(a), rank(b)
                if ra ~= rb then return ra < rb end
                return s(a.id) < s(b.id)
            end)
            local n = O.count(text) or 1
            for i = 1, math.min(n, #pool) do ships[#ships + 1] = pool[i] end
        end
        if #ships == 0 then
            res.reply = fill(pick(LINES.no_ships), { kind = "侦察船" })
            return res
        end
        local item = { kind = "assign", task = "scout", ships = ids_of(ships), jumps = 20 }
        if fac then
            item.faction = s(fac.id)
            item.factionname = s(fac.name)
        end
        return plan({ item })
    end

    -- 10. 作战计划
    if any(text, W.campaign) then
        local fac = find_faction(text, req)
        local goal = (fac and #sectors == 0) and "war" or "clear"
        local secs = {}
        for i = 1, math.min(#sectors, 8) do secs[i] = sectors[i] end
        if #secs == 0 and fac then
            for i, x in ipairs(seq(fac.sectors)) do
                if i <= 8 then secs[#secs + 1] = s(x) end
            end
        end
        if #secs == 0 then
            res.reply = fac and ("我们不知道 " .. s(fac.name) .. " 有哪些星区。先派侦察船去找找？")
                or "清剿哪里？说星区名，或者说要打哪个势力。"
            return res
        end
        local ships, ns = pick_ships(text, req, "fight", 8)
        addnotes(ns)
        if #ships == 0 then
            res.reply = fill(pick(LINES.no_ships), { kind = "战舰" })
            return res
        end
        local targets = (goal == "war" or any(text, { "空间站", "连站", "全部目标" })) and "all" or "ships"
        local item = { kind = "campaign", goal = goal, sectors = secs, targets = targets, ships = ids_of(ships) }
        if fac then
            item.faction = s(fac.id)
            item.factionname = s(fac.name)
            if not yes(fac.enemy) then
                res.notes[#res.notes + 1] = s(fac.name) .. " 现在不是敌对势力，开打会让关系恶化"
            end
        end
        if #ships < 3 then res.notes[#res.notes + 1] = "只有 " .. #ships .. " 艘战舰，兵力单薄" end
        return plan({ item })
    end

    -- 11. 编入空间站（贸易/采矿）
    local stn = (any(text, W.to_station) or has(text, "给")) and find_station(text, req) or nil
    if stn and (any(text, W.trade) or any(text, W.mine) or purpose_from(text)) then
        local p = (any(text, W.mine) or purpose_from(text) == "mine") and "mine" or "trade"
        local ships, ns = pick_ships(text, req, p, 2)
        addnotes(ns)
        if #ships == 0 then
            res.reply = fill(pick(LINES.no_ships), { kind = PURPOSE_CN[p] })
            return res
        end
        return plan({ { kind = "assign", task = p == "mine" and "station_mine" or "station_trade", ships = ids_of(ships),
                        station = s(stn.id) } })
    end

    -- 12. 护航 / 编舰队（“护送我”= 跟随，交给后面的单船命令）
    local follow_me = any(text, W.follow)
    local strong_escort = any(text, { "近卫", "编", "舰队", "护卫队", "保镖", "艘", "护航" })
    if any(text, W.escort) and (strong_escort or not follow_me or #find_ships(text, fleet_list(req)) > 0) then
        local fl = fleet_list(req)
        local named = find_ships(text, fl)
        local leader, lname
        local excl = {}
        local stn2 = find_station(text, req)
        if any(text, { "我", "座舰", "旗舰", "近卫" }) and not (stn2 and has(text, "站")) and
            not (#named > 0 and s(named[1].purpose) ~= "fight") then
            if not yes(tbl(tbl(req.world).player).in_ship) then
                res.reply = "您现在不在船上，没法给您编护卫。"
                return res
            end
            leader = "player"
            lname = "您的座舰"
        elseif #named > 0 then
            local lead = named[1]
            for _, f in ipairs(named) do
                if s(f.purpose) ~= "fight" then lead = f break end
            end
            leader, lname = s(lead.id), s(lead.name)
            excl[leader] = true
        elseif stn2 then
            leader, lname = s(stn2.id), s(stn2.name)
        else
            res.reply = "护送谁？说船名、编号或站名，或者说“编一支近卫队跟着我”。"
            return res
        end
        local members = {}
        for _, f in ipairs(named) do
            if s(f.id) ~= leader and s(f.purpose) == "fight" then members[#members + 1] = f end
        end
        if #members == 0 then
            -- 把领队从句子里去掉，免得又被当成“点名的船”
            local stripped = text
            if leader ~= "player" then
                stripped = stripped:gsub(leader:gsub("%-", "%%-"), "")
                local _, e = stripped:find(lname, 1, true)
                if e then stripped = stripped:sub(1, e - #lname) .. stripped:sub(e + 1) end
            end
            local ships, ns = pick_ships(stripped, req, "fight", 3, excl)
            addnotes(ns)
            members = ships
        end
        if #members == 0 then
            res.reply = fill(pick(LINES.no_ships), { kind = "战舰" })
            return res
        end
        local role_ = "escort"
        if has(text, "拦截") then role_ = "intercept" elseif has(text, "攻击") or has(text, "进攻") then role_ = "attack" end
        local existing
        for _, f in ipairs(fleets(req)) do
            if s(f.leader) == leader then existing = f end
        end
        local item = { kind = "fleet", leader = leader, ships = ids_of(members), role = role_,
                       name = existing and s(existing.name) or (lname .. "护卫队") }
        if existing then item.fleet = math.floor(num(existing.id)) end
        return plan({ item })
    end

    -- 13. 派船去干活：贸易 / 采矿 / 巡逻
    local task
    if any(text, W.trade) then task = "trade" elseif any(text, W.mine) then task = "mine" elseif any(text, W.patrol) then task = "patrol" end
    if task then
        local p = ({ trade = "trade", mine = "mine", patrol = "fight" })[task]
        local ships, ns = pick_ships(text, req, p, 0)
        addnotes(ns)
        if #ships == 0 then
            local me = self_ship(req)
            if role == "subordinate" and me and s(me.purpose) == p then
                ships = { me }
            else
                ships = pick_ships("1艘", req, p, 1)
            end
        end
        if #ships == 0 then
            res.reply = fill(pick(LINES.no_ships), { kind = PURPOSE_CN[p] })
            res.suggest = { "买 2 艘" .. PURPOSE_CN[p], "汇报情况" }
            return res
        end
        local sector = sectors[1]
        if task == "mine" then
            -- 按矿船类型挑星区：给了星区就核对，没给就找最近有它能采的矿的星区
            local mining = {}
            for _, m in ipairs(seq(own(req).mining)) do
                if type(m) == "table" then mining[#mining + 1] = m end
            end
            table.sort(mining, function(a, b) return (num(a.jumps) or 99) < (num(b.jumps) or 99) end)
            local SOLID = { ore = 1, silicon = 1, ice = 1, nividium = 1, rawscrap = 1 }
            local LIQUID = { hydrogen = 1, helium = 1, methane = 1 }
            local function can(mt, wares)
                for _, w in ipairs(seq(wares)) do
                    w = s(w)
                    if (mt == "solid" or mt == "both" or mt == "") and SOLID[w] then return true end
                    if (mt == "liquid" or mt == "both" or mt == "") and LIQUID[w] then return true end
                end
                return false
            end
            local groups, order_ = {}, {}
            local bad = {}
            for _, f in ipairs(ships) do
                local mt = s(f.mtype)
                local target
                if sector then
                    local known = false
                    for _, m in ipairs(mining) do
                        if s(m.sector) == sector then
                            known = true
                            if can(mt, m.wares) then target = sector end
                        end
                    end
                    if not known then target = sector end
                else
                    for _, m in ipairs(mining) do
                        if can(mt, m.wares) then target = s(m.sector) break end
                    end
                end
                if target then
                    if not groups[target] then
                        groups[target] = {}
                        order_[#order_ + 1] = target
                    end
                    table.insert(groups[target], s(f.id))
                else
                    bad[#bad + 1] = s(f.name)
                end
            end
            if #bad > 0 then
                res.notes[#res.notes + 1] = (sector and (sector .. " 没有 ") or "附近找不到 ") .. join(bad) .. " 能采的矿"
            end
            if #order_ == 0 then
                res.reply = sector and (sector .. " 没有这些矿船能采的矿，换个星区吧。") or "附近星区找不到能采的矿。"
                return res
            end
            local items = {}
            for _, sec in ipairs(order_) do items[#items + 1] = { kind = "assign", task = "mine", ships = groups[sec], sector = sec } end
            return plan(items)
        end
        if not sector then
            sector = s(tbl(req.npc).sector)
            if sector == "" then
                res.reply = pick(LINES.no_sector)
                return res
            end
            res.notes[#res.notes + 1] = "没说星区，就在 " .. sector .. " 一带"
        end
        return plan({ { kind = "assign", task = task, ships = ids_of(ships), sector = sector } })
    end

    -- 14. 别的船：去某星区 / 跟随 / 停靠 / 待命 / 恢复
    local named = find_ships(text, fleet_list(req))
    local me = s(own(req).self)
    local others = {}
    for _, f in ipairs(named) do
        if s(f.id) ~= me then others[#others + 1] = f end
    end
    local single
    if any(text, W.resume) then single = "resume"
    elseif follow_me then single = "follow"
    elseif any(text, W.dock) then single = "dock"
    elseif any(text, W.hold) then single = "hold"
    elseif any(text, W.attack) then single = "attack"
    elseif #sectors > 0 and any(text, W["goto"]) then single = "goto"
    end
    local count = O.count(text)
    local plural = #others > 0 or count or any(text, { "所有", "全部", "全体", "统统", "闲着", "们" }) or purpose_from(text)
    if single and (plural or role ~= "subordinate") and single ~= "attack" then
        local ships = others
        if #ships == 0 then
            ships = pick_ships(text, req, purpose_from(text), 0)
        end
        if #ships == 0 then
            if role ~= "subordinate" then
                res.reply = single == "goto" and "派哪几艘船去？说船名、编号或“3 艘货船”。" or line("not_ship", req)
            else
                res.reply = "派哪几艘？说船名或编号。"
            end
            return res
        end
        local item = { kind = "assign", task = single, ships = ids_of(ships) }
        if single == "goto" then item.sector = sectors[1] end
        return plan({ item })
    end
    if single then
        if role ~= "subordinate" then
            res.reply = line("not_ship", req)
            return res
        end
        local act = { type = "order", order = single }
        if single == "goto" then act.sector = sectors[1] end
        if single == "attack" then
            local tg = tbl(own(req).target)
            if s(tg.name) == "" then
                res.reply = pick(LINES.no_target)
                return res
            end
            if yes(tg.own) then
                res.reply = pick(LINES.own_target)
                return res
            end
            if not yes(tg.hostile) and yes(tg.attacker) then
                res.notes[#res.notes + 1] = s(tg.faction) .. " 不是敌对势力，还手可能得罪他们"
            end
        end
        res.actions = { act }
        res.reply = fill(pick(LINES.order[single]), { sector = act.sector or "", target = s(tbl(own(req).target).name) })
        return res
    end
    if any(text, W["goto"]) and #sectors == 0 and role == "subordinate" and has(text, "去") and utf8len(text) <= 12 then
        res.reply = pick(LINES.no_sector)
        return res
    end

    -- 16. 汇报
    if any(text, W.status) or any(text, { "你好", "在吗", "喂" }) then
        res.reply = status_report(req)
        local g = state.__gov
        if role == "governor" and type(g) == "table" and type(g.log) == "table" and #g.log > 0 then
            res.reply = res.reply .. "我最近一次办的事：" .. s(g.log[#g.log].text) .. "。"
        end
        return res
    end
    res.reply = line("unknown", req) .. "（说“帮助”看我能办的全部事，或点面板上的“我能做什么”。）"
    res.suggest = { "帮助", "我的船都在哪", "缺哪些蓝图", "汇报情况" }
    return res
end
O.sub_chat = sub_chat

------------------------------------------------------------------------
-- 部下：来电 / 回执
------------------------------------------------------------------------
local function sub_event(req, ev, state)
    local kind = s(ev.kind)
    local sid = s(tbl(req.npc).id)
    local st = state[sid] or {}
    state[sid] = st
    local res = { actions = {}, notes = {} }
    if kind == "own_ship_attacked" then
        local who = s(ev.attacker) ~= "" and s(ev.attacker) or "不明敌人"
        local fac = s(ev.attacker_faction)
        res.reply = fill(pick({
            "长官！我们在{sector}遭到{who}{fac}攻击！请指示：反击、撤退还是跟着您？",
            "紧急情况！{who}{fac}正在打我们，位置{sector}。怎么办？",
            "指挥官，{who}{fac}向我们开火了！{sector}。要还手吗？",
            "被{who}{fac}咬住了，长官！在{sector}，等您命令！" }),
            { who = who, fac = fac ~= "" and ("（" .. fac .. "）") or "", sector = s(ev.sector) ~= "" and s(ev.sector) or "这里" })
        res.suggest = { "反击", "撤退停靠", "跟着我" }
        return res
    end
    if kind == "market_data" then
        st.market = ev
        local routes = O.market_routes(ev, 3)
        if #seq(ev.wares) == 0 then
            res.reply = "行情查了，但没对上您要的商品。说清楚是哪种货？"
            return res
        end
        if #routes == 0 then
            local parts = {}
            for _, w in ipairs(seq(ev.wares)) do
                local so = seq(tbl(w).sells)[1]
                local bo = seq(tbl(w).buys)[1]
                parts[#parts + 1] = s(w.name) .. (so and ("最便宜 " .. money(so.price) .. "（" .. s(so.station) .. "）") or "没人卖")
                    .. (bo and ("，最高收 " .. money(bo.price) .. "（" .. s(bo.station) .. "）") or "，没人收")
            end
            res.reply = "查完了：" .. join(parts, "；") .. "。按现在的价，跑单赚不到钱。"
            return res
        end
        local parts = {}
        for i, r in ipairs(routes) do
            parts[#parts + 1] = i .. ". " .. r.wname .. "：" .. s(r.buy.station) .. " 买 " .. money(r.buy.price) .. " → "
                .. s(r.sell.station) .. " 卖 " .. money(r.sell.price) .. "，" .. money(r.amount) .. " 个约赚 " .. money(r.profit) .. " Cr"
                .. (r.ship and ("（" .. s(r.ship.name) .. "）") or "")
        end
        res.reply = "查到了。最好的路线：" .. join(parts, "；") .. "。要跑哪条，说“就跑第 1 条”。"
        res.suggest = {}
        for i = 1, #routes do res.suggest[i] = "就跑第 " .. i .. " 条" end
        return res
    end
    if kind == "plan_executed" then
        st.last_plan = false
        res.reply = pick({ "收到，已经下令了。", "好，都安排下去了。", "明白，照计划执行中。" })
        return res
    end
    if kind == "plan_cancelled" then
        st.last_plan = false
        res.reply = pick({ "好，那份计划作废。", "收到，不办了。", "行，计划取消。" })
        return res
    end
    if kind == "ships_built" then
        res.reply = "新船造好了：" .. s(ev.names) .. "。给它们安排点活儿？比如“派新船去某星区贸易”。"
        res.suggest = { "汇报情况", "闲着的货船去贸易" }
        return res
    end
    if kind == "station_built" then
        res.reply = (yes(ev.expand) and "扩建完工了：" or "新站建好了：") .. s(ev.names) .. "。要不要编几艘货船或矿船进去？"
        res.suggest = { "派 2 艘货船编入" .. s(ev.names), "汇报情况" }
        return res
    end
    if kind == "ops_report" then
        local issues = {}
        local sug = {}
        for _, x in ipairs(seq(ev.issues)) do
            local k = s(tbl(x).kind)
            if k == "no_manager" then issues[#issues + 1] = "没有经理"; sug[#sug + 1] = "给" .. s(ev.name) .. "派经理拨款"
            elseif k == "low_funds" then issues[#issues + 1] = "运营资金不足（" .. money(x.money) .. " / " .. money(x.need) .. "）"; sug[#sug + 1] = "给" .. s(ev.name) .. "派经理拨款"
            elseif k == "short_wares" then
                local ws = {}
                for _, w in ipairs(seq(x.wares)) do ws[#ws + 1] = s(w) end
                issues[#issues + 1] = join(ws) .. " 快断了"
                sug[#sug + 1] = "派 2 艘货船编入" .. s(ev.name)
            elseif k == "station_damaged" then issues[#issues + 1] = "站体只剩 " .. math.floor(num(x.hull) or 0) .. "%"
            elseif k == "ship_damaged" then issues[#issues + 1] = s(x.name) .. " 船体 " .. math.floor(num(x.hull) or 0) .. "%"; sug[#sug + 1] = "受损的船去修理"
            elseif k == "idle" then issues[#issues + 1] = s(x.name) .. " 闲着"; sug[#sug + 1] = "闲着的货船去贸易"
            end
        end
        local head = s(ev.scope) == "station" and ("老板，" .. s(ev.name) .. " 这边有情况：") or "长官，舰队例行汇报："
        res.reply = head .. join(issues, "；") .. "。要处理吗？"
        local seen, out = {}, {}
        for _, x in ipairs(sug) do
            if not seen[x] and #out < 3 then out[#out + 1] = x; seen[x] = true end
        end
        out[#out + 1] = "先不管"
        res.suggest = out
        return res
    end
    if kind:sub(1, 9) == "campaign_" then
        local head = "作战计划 #" .. s(ev.id)
        local t = {
            campaign_stage = head .. "：" .. s(ev.cleared) .. " 清干净了，转往 " .. s(ev.sector) .. "。舰队还剩 " .. s(ev.fleet) .. " 艘。",
            campaign_done = head .. " 全部完成！舰队还剩 " .. s(ev.fleet) .. " 艘。",
            campaign_failed = head .. " 失败，舰队在 " .. s(ev.sector) .. " 全军覆没……",
            campaign_losses = head .. " 损失过半！还剩 " .. s(ev.fleet) .. " 艘，要增援还是撤？",
            campaign_stalled = head .. " 在 " .. s(ev.sector) .. " 45 分钟没进展，还剩 " .. s(ev.left) .. " 个目标。",
        }
        res.reply = t[kind] or (head .. " 有新情况。")
        if kind == "campaign_losses" or kind == "campaign_stalled" then
            res.suggest = { "增援计划 #" .. s(ev.id), "停止计划 #" .. s(ev.id) }
        end
        return res
    end
    if kind == "capture_done" then
        local r = s(ev.result)
        res.reply = r == "success" and ("拿下了！" .. s(ev.names) .. " 现在是咱们的船。") or
            (r == "destroyed" and (s(ev.names) .. " 在交火中炸了，没夺成。") or ("登舰失败，没能拿下 " .. s(ev.names) .. "。"))
        return res
    end
    if kind == "fleet_losses" then
        res.reply = "舰队 #" .. s(ev.id) .. " 损失了 " .. s(ev.count) .. " 艘：" .. s(ev.names) .. "。还剩 " .. s(ev.alive) .. " 艘。要补位吗？"
        return res
    end
    if kind == "fleet_leader_lost" then
        res.reply = "舰队 #" .. s(ev.id) .. " 的领队没了，剩下 " .. s(ev.alive) .. " 艘没人带。怎么安排？"
        return res
    end
    if kind == "scout_found" then
        local secs = {}
        for _, x in ipairs(seq(ev.sectors)) do secs[#secs + 1] = s(x) end
        res.reply = "侦察船 " .. s(ev.ship) .. " 找到 " .. s(ev.faction) .. " 的地盘了：" .. join(secs) .. "。在那儿待命。"
        return res
    end
    if kind == "scout_done" then
        local why = ({ limit = "跑满了 " .. s(ev.hops) .. " 个新星区", exhausted = "已经没有通往未知星区的星门了", lost = "失联了" })[s(ev.reason)] or "任务结束了"
        res.reply = "侦察船 " .. s(ev.ship) .. " " .. why .. "。"
        return res
    end
    res.reply = "长官，有新情况，请查看。"
    return res
end

------------------------------------------------------------------------
-- 普通 NPC（离线：按势力、关系和战况套模板）
------------------------------------------------------------------------
local function rel_ui(r)
    r = num(r) or 0
    local a = math.abs(r)
    if a < 0.001 then return 0 end
    local u = 10 * math.log10(1000 * a)
    return r < 0 and -u or u
end

local FACTION_GREET = {
    teladi = { "利润是我们共同的语言。说吧，有什么生意？", "又一位客户！特拉迪公司随时为您的信用点服务。", "时间就是金钱，朋友，长话短说。" },
    ministry = { "财政部通讯频道。请说明来意，并准备好相关文件。", "这里是财政部。您的税款都按时交了吧？" },
    paranid = { "三位一体在上。低等种族，你有何事？", "帕拉尼德不与无名之辈闲谈。说重点。", "你打扰了我的冥想。说吧。" },
    holyorder = { "神圣的秩序不容亵渎。报上你的来意。", "异端？还是信徒？说话。" },
    split = { "说！斯普利特不浪费时间在废话上。", "又一个弱者来烦我？", "有屁快放。" },
    freesplit = { "自由家族向你问好——别让我后悔。", "说吧，别磨蹭。" },
    zyarth = { "扎亚斯的荣耀不容玷污。你要什么？", "跪下说话——开玩笑的。快说。" },
    boron = { "您好，旅行者，愿水流平静。有什么可以帮您？", "博隆向您致以问候。请讲。", "很高兴收到您的通讯。" },
    argon = { "这里是阿尔贡联邦船只，请讲。", "你好，有什么事？", "收到你的呼叫了，请说。" },
    antigone = { "安提戈涅共和国向你问好。", "自由的航道欢迎你。有事吗？" },
    terran = { "这里是泰拉保护主义者。表明身份和来意。", "说明你的目的，外来者。" },
    pioneers = { "拓荒者在此。有什么事？", "你好，旅行者，火星那边的人可不太爱聊天。" },
    buccaneers = { "嘿嘿，看看谁送上门来了。", "想活命就别耍花样。说吧。" },
    scaleplate = { "鳞甲的地盘，懂规矩吧？", "要买点“特殊”货物？" },
    yaki = { "……雅基不和陌生人说话。", "你找错人了。" },
    hatikvah = { "哈提克瓦自由联盟，你好。", "自由的朋友，有什么事？" },
    loanshark = { "要借钱？利息好商量……才怪。", "欠的钱什么时候还？" },
}
local GENERIC_GREET = {
    friendly = { "老朋友！有什么能帮你的？", "很高兴收到你的消息，请讲。", "你好啊，最近一切顺利吗？" },
    neutral = { "收到通讯，请讲。", "什么事？", "这里是{ship}，你有什么事？", "请说明来意。" },
    hostile = { "你还敢呼叫我们？", "离我们远点，否则后果自负。", "我们没什么好谈的。", "敌人的通讯，有意思。说吧，遗言？" },
}

local NPC_LINES = {
    smalltalk = {
        friendly = { "还不错，托你的福。最近航道上还算太平。", "挺好，生意兴隆。你呢？", "老样子，忙。有空一起喝一杯。",
                     "今天心情不错，刚做成一笔好买卖。", "能收到老朋友的通讯，今天就不算白过。" },
        neutral = { "还行吧，没什么特别的。", "凑合。你找我就为了问这个？", "一切照常。",
                    "忙着赶路，没出什么岔子。", "还活着，船也没坏，算是好日子。" },
        hostile = { "跟你没关系。", "少套近乎。", "我们不是朋友。", "别假装关心我，有话直说。", "我没兴趣跟你闲聊。" },
    },
    trade_has = { "我船上有 {cargo}，价钱好商量——去空间站交易界面看看吧。", "我们这儿出 {cargo}，想要就去站上下单。",
                  "{cargo}，货真价实。具体价格看交易界面。" },
    trade_none = { "我手上没什么货可卖。", "现在没货，下次吧。", "生意？我这儿暂时没什么好谈的。" },
    trade_hostile = { "跟敌人做生意？做梦。", "先把关系搞好再来谈钱。" },
    news_enemy = { "小心点，附近有 {n} 艘敌船在晃。", "这一带不太平，雷达上有 {n} 艘敌人。", "听说附近有敌人活动，{n} 艘左右。" },
    news_war = { "我们正和 {enemies} 打仗，你可别站错队。", "{enemies} 那帮家伙最近很嚣张。", "听说 {enemies} 又在边境挑事了。" },
    news_none = { "最近挺平静的，没什么新鲜事。", "没什么消息。航道还算安全。", "一切如常，没听说什么。" },
    threat = {
        strong = { "就凭你？", "你在威胁我？真可笑。", "来啊，看看谁先完蛋。" },
        weak = { "别、别开火！我们只是路过！", "冷静点，我们没有恶意。", "好吧好吧，我这就走。" },
    },
    thanks = { "不客气。", "应该的。", "小事一桩。", "谢就不必了，记得下次别给我添麻烦。", "你记着这份人情就行。" },
    joke = {
        friendly = { "有艘货船说它今天很闲，经理马上给它排了三条贸易路线。它现在不说话了。",
                     "空间站为什么从不迟到？因为它根本走不了。", "我听说有个飞行员迷路了——后来他把那片星区报告成了新发现。" },
        neutral = { "为什么空间站从不迟到？因为它根本走不了。", "有个货船说自己很闲，经理给它排了三条路线，问题就解决了。",
                    "飞行员最不怕迷路，因为总能把问题报告给指挥官。" },
        hostile = { "我本来想讲个笑话，后来想起你已经来了。", "有艘船问我去哪儿，我说离你远点——大家都笑了。",
                    "想听笑话？看看你还敢跟我聊天，这还不够好笑吗？" },
    },
    unknown = {
        friendly = { "哈哈，你说的这些我不太懂，不过听着挺有意思。", "嗯……下次细说？", "有意思。还有别的事吗？" },
        neutral = { "我不太明白你的意思。", "嗯？说清楚点。", "这和我有什么关系？", "抱歉，我还有工作要忙。" },
        hostile = { "废话少说。", "我没兴趣听。", "滚开。" },
    },
    bye = { "再见，一路顺风。", "通讯结束。", "下次再聊。", "慢走。" },
}

local function rel_band(u)
    if u <= -10 then return "hostile" end
    if u >= 10 then return "friendly" end
    return "neutral"
end

local SILENT = {
    xenon = "（通讯频道里只有刺耳的机械噪音和无法解读的数据流。）",
    khaak = "（频道里传来一阵令人不安的高频嗡鸣，没有任何可以理解的语言。）",
}

------------------------------------------------------------------------
-- 普通 NPC（离线第三批，2026-11-05）：话题、委托、外交按规则出价
-- 规则和在线版一致（actions.validate / diplomacy.validate_deal 的底价、限额、权限）：
--   · 关系：界面 ±30 的对数刻度；夸他/谢他小幅加好感（每势力每小时最多 +3），骂他 -1
--   · 委托：空间站缺货 → 送货（报酬 ≥ 货值 20%，货款另付）；空间站/战舰附近有敌人 → 清剿；每个 NPC 每小时一单
--   · 外交（只有空间站或 L/XL 战舰有资格）：改善关系 / 停火赔款 / 许可证（游戏标价）；战斗飞船可受雇护航
--     开价 = 底价 × 1.3~1.6（看关系），玩家嫌贵可砍一次到接近底价
--   · 威胁：弱小的非战斗船怕了会交一点货（每小时一次）；战舰被威胁两次就开火
--   · 海盗截住你：要过路费，付了就放行（停火）
------------------------------------------------------------------------
local REL_THRESHOLD = 0.001
local function ui_from_internal(r)
    r = num(r) or 0
    local a = math.abs(r)
    if a < REL_THRESHOLD then return 0 end
    local u = 10 * math.log10(1000 * a)
    return r < 0 and -u or u
end
local function internal_from_ui(u)
    if math.abs(u) < 1e-9 then return 0 end
    local v = REL_THRESHOLD * 10 ^ (math.abs(u) / 10)
    return u < 0 and -v or v
end
local function internal_delta(cur_r, d_ui)
    local cu = ui_from_internal(cur_r)
    local nu = math.max(-30, math.min(30, cu + d_ui))
    return internal_from_ui(nu) - internal_from_ui(cu)
end
O.ui_from_internal = ui_from_internal

local NO_PEACE = { xenon = true, khaak = true }
local PIRATES = { buccaneers = true, scaleplate = true, yaki = true, loanshark = true, fallensplit = true }
local HIRE_PER_MIN = { S = 1500, M = 4000, L = 12000, XL = 25000 }
local WINDOW = 3600

local NPC_TALK = {
    mission_deliver = {
        "正好，我们站上{ware}快见底了。帮我们运 {amount} 个来，货款照付，另外给你 {reward} Cr 辛苦费，{minutes} 分钟内送到。",
        "你来得巧。我们急缺{ware}——送 {amount} 个过来，除了货款再加 {reward} Cr 酬金。限时 {minutes} 分钟。",
        "有个活儿：{amount} 个{ware}，{minutes} 分钟内送到我们站，额外报酬 {reward} Cr。接不接？" },
    mission_kill = {
        "附近有敌人在晃，烦死了。把他们清掉，给你 {reward} Cr，{minutes} 分钟内。",
        "我们这片不太平。帮忙打掉附近的敌船，赏金 {reward} Cr。",
        "敢不敢接个硬活？清剿附近的敌人，{reward} Cr，限时 {minutes} 分钟。" },
    mission_none = { "现在没什么活儿要找人干。", "暂时没有委托，过阵子再来问问。", "手头没活，下次吧。" },
    mission_busy = { "刚给过你一单了，先把那个办完吧。", "一个钟头只派一单，别贪心。" },
    rel_offer = {
        "我们关系还能更好嘛。{price} Cr 的“诚意”，我在上头替你美言几句（好感 +{pts}）。",
        "想跟我们套近乎？出 {price} Cr，好感 +{pts}，童叟无欺。",
        "花 {price} Cr 买个面子，好感 +{pts}。划算吧？" },
    rel_max = { "我们关系已经很好了，钱买不来更多，靠行动说话吧。", "再往上就得看你实际为我们做了什么了。" },
    rel_cooldown = { "这事一小时只谈一次，过会儿再说。", "刚谈过，别急。" },
    cease_offer = {
        "停火？可以，先赔 {price} Cr，我们就当没这回事。", "想让我们罢手，拿 {price} Cr 来，关系拉回到不敌对。",
        "{price} Cr 赔款，签了停火协议，咱们两清。" },
    licence_list = { "我们能卖给你的许可证：{list}。想要哪个直接说。", "许可证明码标价：{list}。" },
    licence_none = { "我们没有能卖给你的许可证。", "许可证的事，你现在还够不上。" },
    licence_offer = { "{name}，标价 {price} Cr，不讲价。付钱就办。", "{name}：{price} Cr。点支付，马上生效。" },
    hire_offer = {
        "要保镖？{minutes} 分钟 {price} Cr，我跟着你，谁敢动你我打谁。", "护航 {minutes} 分钟，{price} Cr，先付后干。",
        "{price} Cr，陪你 {minutes} 分钟。成交？" },
    hire_cooldown = { "我刚干完一单护航，歇会儿。", "这一小时已经接过活了。" },
    no_authority = { "关系、停火、许可证这种事我做不了主，你去找我们的空间站或者大型军舰谈。",
                     "我只是个开船的，外交的事去找空间站。" },
    locked = { "上头有令，跟你们的关系现在谁也动不了。", "局势摆在那儿，这事没得谈。" },
    haggle_ok = { "行行行，给你个实在价：{price} Cr，不能再少了。", "看在你嘴甜的份上，{price} Cr，最低了。",
                  "{price} Cr，这是底价，再砍我就亏了。" },
    haggle_no = { "已经是最低价了。", "不能再少了，爱买不买。", "这价没得商量。" },
    no_offer = { "我还没开价呢，你想要什么？", "砍什么价？你还没说要什么。" },
    paid = { "钱收到了，交易愉快。", "爽快！办好了。", "收到款项，说到做到。" },
    paid_cease = { "钱收到了。行，这次放你一马。", "算你识相，停火。", "收钱办事，不打了。" },
    toll = { "此路是我开！留下 {price} Cr 过路费，不然别想走。", "想平安过去？{price} Cr。", "交 {price} Cr，我们就当没看见你。" },
    praise = { "哈，你嘴还挺甜。", "过奖了。", "谢了，你也不赖。" },
    insult = { "你说什么？！嘴放干净点。", "我记住你了。", "找打是吧？" },
    give_scared = { "别、别开火！这些{ware}给你，放我走！", "好好好，{amount} 个{ware}拿去，别为难我。" },
    attack = { "你自找的！", "敬酒不吃吃罚酒，开火！", "我警告过你了。" },
    follow_hire = { "收到，我跟着你。" },
}

local function npc_state(state, npc)
    state.__npc = type(state.__npc) == "table" and state.__npc or {}
    state.__fac = type(state.__fac) == "table" and state.__fac or {}
    local id = s(npc.id) ~= "" and s(npc.id) or (s(npc.faction) .. ":" .. s(npc.name))
    local ns = state.__npc[id]
    if type(ns) ~= "table" then
        ns = {}
        state.__npc[id] = ns
    end
    ns.ledger = type(ns.ledger) == "table" and ns.ledger or {}
    local fid = s(npc.faction)
    local fs = state.__fac[fid]
    if type(fs) ~= "table" then
        fs = {}
        state.__fac[fid] = fs
    end
    fs.ledger = type(fs.ledger) == "table" and fs.ledger or {}
    return ns, fs
end
O.npc_state = npc_state

local function ledger_sum(ledger, kind, now)
    local n = 0
    for _, e in ipairs(ledger) do
        if e.kind == kind and now - (num(e.t) or 0) < WINDOW then n = n + math.abs(num(e.value) or 1) end
    end
    return n
end
local function ledger_add(ledger, kind, now, value)
    local keep = {}
    for _, e in ipairs(ledger) do
        if now - (num(e.t) or 0) < WINDOW then keep[#keep + 1] = e end
    end
    keep[#keep + 1] = { t = now, kind = kind, value = value or 1 }
    for i = #ledger, 1, -1 do ledger[i] = nil end
    for i, e in ipairs(keep) do ledger[i] = e end
end

local function round_price(p)
    if p >= 1000000 then return math.floor(p / 10000 + 0.5) * 10000 end
    if p >= 10000 then return math.floor(p / 1000 + 0.5) * 1000 end
    return math.floor(p / 100 + 0.5) * 100
end

local function npc_reply(req, greet, ev, state)
    local npc = tbl(req.npc)
    local w = tbl(tbl(req.world).npc)
    local now = num(req.game_time) or 0
    local cur_r = num(tbl(req.player).relation) or 0
    local u = ui_from_internal(cur_r)
    local band = rel_band(u)
    if yes(w.hostile_to_player) then band = "hostile" end
    local fac = s(npc.faction)
    local role = s(npc.role)
    local is_station = role == "station"
    local fight = s(w.purpose) == "fight"
    local big = s(w.size) == "L" or s(w.size) == "XL"
    local authority = is_station or (big and fight)
    local diplo = tbl(tbl(req.world).diplo)
    local ns, fs = npc_state(state, npc)
    ns.seen = now
    local res = { actions = {}, notes = {} }
    local vars = { ship = s(npc.ship), name = s(npc.name) }

    -- 话题按钮
    local function suggest()
        local sg = {}
        if band == "hostile" then
            sg = { authority and "我们谈谈停火吧" or "别打了，放我一马", "附近有什么消息", "再见" }
        else
            sg[#sg + 1] = "有什么活儿给我干吗"
            sg[#sg + 1] = "最近有什么消息"
            if authority then sg[#sg + 1] = "想改善一下我们的关系" end
            if fight and not is_station and not NO_PEACE[fac] then sg[#sg + 1] = "雇你护航" end
            if #sg < 4 then sg[#sg + 1] = "你们卖什么" end
        end
        local out = {}
        for i = 1, math.min(4, #sg) do out[i] = sg[i] end
        return out
    end
    res.suggest = suggest()

    local function offer(deal)
        ns.offer = deal
        ns.offer.t = now
        res.actions[#res.actions + 1] = deal.action
    end

    -- 外交报价（规则同 diplomacy.validate_deal）
    local function relation_floor(pts)
        local sum = 0
        for i = 0, pts - 1 do sum = sum + 100000 * 2 ^ ((u + i) / 10) end
        return math.floor(sum)
    end
    local markup = band == "friendly" and 1.3 or 1.6
    local function deal_relation()
        if not authority then return pick(NPC_TALK.no_authority) end
        if yes(diplo.locked) then return pick(NPC_TALK.locked) end
        if u <= -10 then return nil end           -- 交给停火
        if u >= 9 then return pick(NPC_TALK.rel_max) end
        if ledger_sum(fs.ledger, "deal_relation", now) > 0 then return pick(NPC_TALK.rel_cooldown) end
        local pts = math.max(1, math.min(2, math.floor(9 - u)))
        local floor = relation_floor(pts)
        local price = round_price(floor * markup)
        offer({ kind = "relation", floor = floor, action = { type = "offer_deal", deal = "relation", price = price, delta_ui = pts,
                value = internal_delta(cur_r, pts), title = "改善关系 +" .. pts } })
        return fill(pick(NPC_TALK.rel_offer), { price = money(price), pts = pts })
    end
    local function deal_ceasefire()
        if not authority then return pick(NPC_TALK.no_authority) end
        if yes(diplo.locked) then return pick(NPC_TALK.locked) end
        local floor = math.floor(300000 + 50000 * math.max(0, -u - 10))
        local price = round_price(floor * 1.5)
        offer({ kind = "ceasefire", floor = floor, action = { type = "offer_deal", deal = "ceasefire", price = price,
                target = internal_from_ui(-9), title = "停火协议" } })
        return fill(pick(NPC_TALK.cease_offer), { price = money(price) })
    end
    local function licences()
        local out = {}
        for _, x in ipairs(seq(diplo.licences)) do
            if type(x) == "table" and (s(x.type) == "police" or s(x.type) == "tradesubscription") and (num(x.price) or 0) >= 1000
                and not yes(x.has) then
                out[#out + 1] = x
            end
        end
        return out
    end
    local function deal_licence(text)
        if not authority then return pick(NPC_TALK.no_authority) end
        local lics = licences()
        if #lics == 0 then return pick(NPC_TALK.licence_none) end
        local pickd
        for _, x in ipairs(lics) do
            local nm = s(x.name)
            if (utf8len(nm) >= 2 and has(text, nm)) or (s(x.type) == "police" and any(text, { "警察", "警用", "执法" }))
                or (s(x.type) == "tradesubscription" and any(text, { "贸易", "交易", "订阅", "行情" })) then
                pickd = x
                break
            end
        end
        if not pickd then
            local parts = {}
            for _, x in ipairs(lics) do
                parts[#parts + 1] = s(x.name) .. " " .. money(x.price) .. " Cr" .. (x.canhold ~= nil and not yes(x.canhold) and "（你还不够格）" or "")
            end
            return fill(pick(NPC_TALK.licence_list), { list = join(parts, "；") })
        end
        if pickd.canhold ~= nil and not yes(pickd.canhold) then
            return s(pickd.name) .. "你现在还买不了——关系不够或者缺前置许可证。"
        end
        local price = math.floor(num(pickd.price) or 0)
        offer({ kind = "license", floor = price, fixed = true, action = { type = "offer_deal", deal = "license", price = price,
                license = s(pickd.type), license_name = s(pickd.name), title = "购买「" .. s(pickd.name) .. "」" } })
        return fill(pick(NPC_TALK.licence_offer), { name = s(pickd.name), price = money(price) })
    end
    local function deal_hire(text)
        if is_station or not fight then return "我又不是战舰，护不了航。" end
        if u <= -10 or band == "hostile" then return "给敌人当保镖？做梦。" end
        if ledger_sum(ns.ledger, "deal_hire", now) > 0 then return pick(NPC_TALK.hire_cooldown) end
        local minutes = 15
        local n = text:match("(%d+)%s*分钟")
        if n then minutes = tonumber(n)
        elseif has(text, "半小时") or has(text, "半个小时") then minutes = 30
        elseif has(text, "一小时") or has(text, "一个小时") then minutes = 30 end
        minutes = math.max(5, math.min(30, minutes))
        local floor = (HIRE_PER_MIN[s(w.size)] or HIRE_PER_MIN.M) * minutes
        local price = round_price(floor * markup)
        offer({ kind = "hire", floor = floor, action = { type = "offer_deal", deal = "hire", price = price, seconds = minutes * 60,
                title = "雇佣护航 " .. minutes .. " 分钟" } })
        return fill(pick(NPC_TALK.hire_offer), { minutes = minutes, price = money(price) })
    end
    local function haggle()
        local o = ns.offer
        if not o or now - (num(o.t) or 0) > 600 then return pick(NPC_TALK.no_offer) end
        if o.fixed or o.haggled then return pick(NPC_TALK.haggle_no) end
        o.haggled = true
        local price = round_price(o.floor * (band == "friendly" and 1.0 or 1.1))
        price = math.max(price, o.floor)
        local act = {}
        for k, v in pairs(o.action) do act[k] = v end
        act.price = price
        o.action = act
        res.actions[#res.actions + 1] = act
        return fill(pick(NPC_TALK.haggle_ok), { price = money(price) })
    end
    -- 委托（规则同 actions.validate offer_mission）
    local function mission()
        if band == "hostile" then return "给敌人派活？你想多了。" end
        if ledger_sum(ns.ledger, "mission", now) > 0 then return pick(NPC_TALK.mission_busy) end
        if is_station then
            local best
            for _, it in ipairs(seq(w.needs)) do
                if type(it) == "table" and s(it.id) ~= "" and (not best or (num(it.avg) or 0) > (num(best.avg) or 0)) then best = it end
            end
            if best then
                local avg = num(best.avg) or 0
                local amount = avg > 0 and math.floor(math.max(50, math.min(5000, 300000 / avg))) or 500
                amount = math.floor(amount / 10 + 0.5) * 10
                local reward = round_price(math.max(1000, math.min(500000, amount * avg * 0.25)))
                local minutes = 60
                res.actions[#res.actions + 1] = { type = "offer_mission", kind = "deliver", ware = s(best.id), ware_name = s(best.ware),
                    amount = amount, reward = reward, minutes = minutes, title = "运送" .. s(best.ware) }
                ledger_add(ns.ledger, "mission", now)
                return fill(pick(NPC_TALK.mission_deliver), { ware = s(best.ware), amount = money(amount), reward = money(reward), minutes = minutes })
            end
        end
        if (is_station or fight) and (num(w.enemies_nearby) or 0) > 0 then
            local n = num(w.enemies_nearby) or 1
            local reward = round_price(math.min(500000, 20000 + 15000 * n))
            local minutes = 45
            res.actions[#res.actions + 1] = { type = "offer_mission", kind = "kill", reward = reward, minutes = minutes, title = "清除威胁" }
            ledger_add(ns.ledger, "mission", now)
            return fill(pick(NPC_TALK.mission_kill), { reward = money(reward), minutes = minutes })
        end
        return pick(NPC_TALK.mission_none)
    end

    ---------------------------------------------------------------- 接通
    if greet then
        -- 海盗截住你：要过路费
        if PIRATES[fac] and band == "hostile" and fight and yes(tbl(tbl(req.world).player).in_ship) then
            local price = round_price(math.max(5000, math.min(500000, (num(tbl(req.player).credits) or 0) * 0.02)))
            ns.pending = "toll"
            res.actions[#res.actions + 1] = { type = "demand_payment", amount = price, reason = "过路费" }
            res.reply = fill(pick(NPC_TALK.toll), { price = money(price) })
            return res
        end
        local set = (band ~= "hostile" and FACTION_GREET[fac]) or GENERIC_GREET[band]
        res.reply = fill(pick(set), vars)
        return res
    end

    ---------------------------------------------------------------- 事件
    if ev then
        local k = s(ev.kind)
        if k == "player_paid" then
            local o = ns.offer
            if ns.pending == "toll" or ns.pending == "spare" then
                ns.pending = nil
                if fight and not is_station then res.actions[#res.actions + 1] = { type = "cease_fire" } end
                res.reply = pick(NPC_TALK.paid_cease)
            else
                if o and o.kind == "relation" then ledger_add(fs.ledger, "deal_relation", now) end
                if o and o.kind == "hire" then ledger_add(ns.ledger, "deal_hire", now) end
                res.reply = (o and o.kind == "ceasefire") and pick(NPC_TALK.paid_cease) or pick(NPC_TALK.paid)
            end
            ns.offer = nil
            return res
        end
        local t = {
            player_attacked_you = { "你疯了吗？！停火！", "竟敢向我们开火！你会付出代价的！", "警告！立刻停止攻击！" },
            npc_attacking_player = { "投降吧，你跑不掉的！", "你的末日到了！", "交出货物，饶你不死！" },
            player_killed_ally = { "你杀了我们的人！我们记住你了！", "凶手！这笔账我们会算的！", "我亲眼看见了，你别想抵赖！" },
            player_killed_enemy = { "干得漂亮！那些混蛋早该完蛋了。", "谢了，帮了大忙。", "好枪法！我们欠你一个人情。" },
            mission_completed = { "任务完成了，报酬已经打给你。谢谢！", "干得好，钱已到账。", "可靠！以后有活儿还找你。" },
            mission_failed = { "你没按时完成，太让人失望了。", "委托失败了……下次别接你办不到的活儿。" },
            player_entered_hostile_space = { "你闯进了我们的领地！立刻离开！", "敌对船只，你已经被锁定了。", "这里不欢迎你，滚出去！" },
        }
        res.reply = pick(t[k] or { "……" })
        -- 替他们打掉敌人：好感 +1（每势力每小时最多 +3）
        if (k == "player_killed_enemy" or k == "mission_completed") and ledger_sum(fs.ledger, "relation", now) < 3 then
            res.actions[#res.actions + 1] = { type = "change_relation", delta_ui = 1, value = internal_delta(cur_r, 1) }
            ledger_add(fs.ledger, "relation", now, 1)
        end
        return res
    end

    ---------------------------------------------------------------- 聊天
    local text = s(req.text)
    local low = text:lower()
    if any(low, { "再见", "拜拜", "回头见", "下次聊", "bye", "就这样", "告辞" }) then
        res.reply = pick(NPC_LINES.bye)
        res.actions = { { type = "end_conversation" } }
        res.suggest = nil
        return res
    end
    -- 砍价
    if any(text, { "便宜", "太贵", "打折", "少点", "讲价", "砍价", "优惠", "贵了" }) then
        res.reply = haggle()
        return res
    end
    -- 停火 / 求饶
    if any(text, { "停火", "别打了", "放我一马", "求和", "和解", "休战", "饶了我", "投降" }) then
        if NO_PEACE[fac] then
            res.reply = "……"
            return res
        end
        if u <= -10 or band == "hostile" then
            if authority then
                res.reply = deal_ceasefire()
            elseif fight then
                local price = round_price(math.max(5000, math.min(300000, (num(tbl(req.player).credits) or 0) * 0.03)))
                ns.pending = "spare"
                res.actions[#res.actions + 1] = { type = "demand_payment", amount = price, reason = "买命钱" }
                res.reply = "想活命？" .. money(price) .. " Cr，我就当没看见你。"
            else
                res.reply = pick(NPC_TALK.no_authority)
            end
        else
            res.reply = "我们又没在打仗，停什么火？"
        end
        return res
    end
    -- 外交
    if any(text, { "许可证", "执照", "牌照" }) then
        res.reply = deal_licence(text)
        return res
    end
    if any(text, { "关系", "好感", "交个朋友", "搞好关系", "改善", "友谊" }) then
        res.reply = deal_relation() or deal_ceasefire()
        return res
    end
    if any(text, { "雇你", "雇佣", "护航", "保镖", "护送我", "跟着我" }) then
        res.reply = deal_hire(text)
        return res
    end
    -- 委托
    if any(text, { "活儿", "委托", "任务", "差事", "工作", "帮忙", "有活" }) then
        res.reply = mission()
        return res
    end
    -- 威胁
    if any(text, { "交出", "不然", "去死", "开火了", "打爆你", "宰了你", "抢劫", "留下货物", "把货", "要命" }) then
        local strong = is_station or big or fight or band == "hostile"
        if strong then
            ns.threats = (num(ns.threats) or 0) + 1
            if fight and not is_station and ns.threats >= 2 then
                ns.threats = 0
                res.actions[#res.actions + 1] = { type = "attack_player" }
                res.reply = pick(NPC_TALK.attack)
            else
                res.reply = pick(NPC_LINES.threat.strong) .. (fight and not is_station and "再说一遍试试？" or "")
            end
            return res
        end
        -- 弱小的非战斗船：交出一点货（每小时一次）
        local cargo
        for _, c in ipairs(seq(w.cargo)) do
            if type(c) == "table" and s(c.id) ~= "" and (num(c.amount) or 0) > 0 then cargo = c break end
        end
        if cargo and ledger_sum(ns.ledger, "give_ware", now) == 0 then
            local amount = math.max(1, math.floor((num(cargo.amount) or 1) * 0.3))
            ledger_add(ns.ledger, "give_ware", now)
            res.actions[#res.actions + 1] = { type = "give_ware", ware = s(cargo.id), ware_name = s(cargo.ware), amount = amount }
            if ledger_sum(fs.ledger, "relation_down", now) < 3 then
                res.actions[#res.actions + 1] = { type = "change_relation", delta_ui = -1, value = internal_delta(cur_r, -1) }
                ledger_add(fs.ledger, "relation_down", now, 1)
            end
            res.reply = fill(pick(NPC_TALK.give_scared), { ware = s(cargo.ware), amount = money(amount) })
        else
            res.reply = pick(NPC_LINES.threat.weak)
        end
        return res
    end
    -- 生意 / 卖什么
    if any(text, { "生意", "买", "卖", "交易", "货", "价格", "多少钱", "需要什么", "缺什么" }) then
        if band == "hostile" then
            res.reply = pick(NPC_LINES.trade_hostile)
            return res
        end
        local parts = {}
        local goods = {}
        for _, c in ipairs(seq(w.cargo)) do
            if type(c) == "table" and s(c.ware) ~= "" and #goods < 3 then goods[#goods + 1] = s(c.ware) end
        end
        for _, p in ipairs(seq(w.products)) do
            if #goods < 3 and s(p) ~= "" then goods[#goods + 1] = s(p) end
        end
        if #goods > 0 then parts[#parts + 1] = fill(pick(NPC_LINES.trade_has), { cargo = join(goods) }) end
        local needs = {}
        for _, it in ipairs(seq(w.needs)) do
            if type(it) == "table" and #needs < 3 then
                needs[#needs + 1] = s(it.ware) .. (num(it.avg) and ("（约 " .. money(it.avg) .. " Cr）") or "")
            end
        end
        if #needs > 0 then parts[#parts + 1] = "我们收" .. join(needs) .. "，有货就拉来。" end
        res.reply = #parts > 0 and table.concat(parts, "") or pick(NPC_LINES.trade_none)
        return res
    end
    -- 消息
    if any(text, { "消息", "新闻", "传闻", "附近", "打听", "情报", "注意", "八卦" }) then
        local en = num(w.enemies_nearby) or 0
        local enemies = {}
        for _, e in ipairs(seq(w.faction_enemies)) do
            if s(e) ~= "" and #enemies < 3 then enemies[#enemies + 1] = s(e) end
        end
        local bits = {}
        if en > 0 then bits[#bits + 1] = fill(pick(NPC_LINES.news_enemy), { n = math.floor(en) }) end
        if #enemies > 0 then bits[#bits + 1] = fill(pick(NPC_LINES.news_war), { enemies = join(enemies) }) end
        local needs = {}
        for _, it in ipairs(seq(w.needs)) do
            if type(it) == "table" and #needs < 2 then needs[#needs + 1] = s(it.ware) end
        end
        if #needs > 0 then bits[#bits + 1] = "对了，我们站缺" .. join(needs) .. "，你要是有门路可以赚一笔。" end
        res.reply = #bits > 0 and table.concat(bits, "") or pick(NPC_LINES.news_none)
        return res
    end
    -- 夸 / 骂
    if any(text, { "谢谢", "多谢", "感谢", "厉害", "佩服", "辛苦", "好人", "朋友" }) then
        res.reply = pick(NPC_TALK.praise)
        if band ~= "hostile" and ledger_sum(fs.ledger, "relation", now) < 3 and ledger_sum(ns.ledger, "praise", now) == 0 then
            ledger_add(ns.ledger, "praise", now)
            ledger_add(fs.ledger, "relation", now, 0.5)
            res.actions[#res.actions + 1] = { type = "change_relation", delta_ui = 0.5, value = internal_delta(cur_r, 0.5) }
        end
        return res
    end
    if any(text, { "笨蛋", "蠢", "垃圾", "滚", "废物", "白痴", "混蛋", "傻" }) then
        res.reply = pick(NPC_TALK.insult)
        if ledger_sum(fs.ledger, "relation_down", now) < 3 then
            ledger_add(fs.ledger, "relation_down", now, 1)
            res.actions[#res.actions + 1] = { type = "change_relation", delta_ui = -1, value = internal_delta(cur_r, -1) }
        end
        return res
    end
    if any(text, { "你好", "最近", "怎么样", "嗨", "hello", "hi", "在吗" }) then
        res.reply = pick(NPC_LINES.smalltalk[band])
        return res
    end
    if utf8len(text) <= 16 and any(text, { "讲个笑话", "说个笑话", "逗我笑", "说点有趣的", "讲个段子" }) then
        res.reply = pick(NPC_LINES.joke[band])
        return res
    end
    res.reply = pick(NPC_LINES.unknown[band])
    return res
end


------------------------------------------------------------------------
-- 总督维克托（离线规则大脑，2026-11-05 第二版）
--
-- 参考原版 NPC 势力的经济逻辑（factionlogic_economy.xml：按“缺货分”逐级升级处理），但更激进：
--   每次巡视给每个问题打分（反复出现分数累积，消失就衰减），按分数逐级升级：
--   · 站缺原料：1 分 编闲置货船/矿船进站 → 2 分 查行情、派货船从远处买回来（trade_run）
--               → 3 分 造新货船/矿船补运力 → 4 分 有蓝图就给这座站扩建这种原料的生产
--   · 产品堆满：编货船 → 再满就买货船
--   · 遇袭：派兵巡逻/清剿（已有清剿就增援）→ 同一星区反复遇袭且有我方站 → 编守站舰队 → 没兵就买战舰
--   · 日常：派经理拨款、修船、闲船按需分配（货船补给运力最少的站、矿船按矿种去最近矿区、战舰守最危险的星区）
--   · 发展（钱多时每轮至少一项）：扩建卖得好的站 → 没有能扩的就建新厂（优先能量电池、其次我方站缺的原料）
--     → 船队跟着规模长：每座站至少 2 艘货船，每个有站的星区至少 2 艘战舰
--   · 长期规矩（和维克托通话时说的）：禁区、不惹某势力、不准建站/买船、超过多少钱要报批、底线
--   · 工作记录、规矩、各种分数存在存档里（ai_comms.lua 把 state.__gov 存到玩家黑板 $ai_comms_offline_mem）
------------------------------------------------------------------------
local GOV_DEDUP = 1200          -- 同一艘船 / 同一件事 20 分钟内不重复
local GOV_PROJECT = 3600        -- 同一项工程 1 小时内不重复
local GOV_NEWPLANT = 6 * 3600   -- 新厂开工后、还没投产之前，这么久之内不再建同一种产品的厂
local GOV_GAP = 600             -- 两次开工至少隔 10 分钟（可支配 ≥1 亿时一轮可开 2 项）
local RAW_SOLID = { ore = true, silicon = true, ice = true, nividium = true, rawscrap = true }
local RAW_LIQUID = { hydrogen = true, helium = true, methane = true }

local WARE_CN = {}
for _, w in ipairs(WARES) do WARE_CN[w[1]] = w[2][1] end
WARE_CN.ore, WARE_CN.silicon, WARE_CN.ice = "矿石", "硅", "冰"

local function ware_cn(id) return WARE_CN[id] or id end

local function product_of(module_id)
    local tail = s(module_id):match("_prod_(.+)$")
    if not tail then return "" end
    return (tail:gsub("_%d%d$", ""))
end
O.product_of = product_of

local GOV_LINES = {
    did = { "巡视完了。{did}。", "老板，今天的活儿：{did}。", "{did}。都安排好了，不用谢。", "转了一圈，顺手办了：{did}。",
            "又是忙碌的一天：{did}。" },
    alert = { "有人在{sector}找茬，{did}。", "{sector}遇袭！{did}，看谁硬。", "收到警报：{sector}。{did}。",
              "{sector}有人不长眼。{did}。" },
    nothing = { "巡视完毕，一切正常。", "转了一圈，没什么要管的。", "太平无事，我继续喝茶了。" },
    stuck = { "巡视完了。{stuck}——我手上没东西可调，钱也不够花。", "老板，{stuck}。我变不出船来。" },
    ask = { "另外有几件大事要你拍板：{ask}。", "超过你定的数的事我不敢自己做主：{ask}。" },
}

local function gov_state(state)
    local st = state.__gov
    if type(st) ~= "table" then
        st = {}
        state.__gov = st
    end
    for _, k in ipairs({ "done", "short", "full", "threat", "policy", "mq", "log" }) do
        if type(st[k]) ~= "table" then st[k] = {} end
    end
    local p = st.policy
    for _, k in ipairs({ "avoid_sectors", "avoid_factions", "notes" }) do
        if type(p[k]) ~= "table" then p[k] = {} end
    end
    return st
end
O.gov_state = gov_state

local function in_list(list, v)
    for _, x in ipairs(list or {}) do
        if x == v then return true end
    end
    return false
end

local english_item

local function gov_log(st, now, text, text_en)
    table.insert(st.log, { t = now, text = text, text_en = text_en })
    while #st.log > 12 do table.remove(st.log, 1) end
end

local function miner_can(f, wares)
    local mt = s(f.mtype)
    for _, w in ipairs(wares) do
        if (mt == "solid" or mt == "both" or mt == "") and RAW_SOLID[w] then return true end
        if (mt == "liquid" or mt == "both" or mt == "") and RAW_LIQUID[w] then return true end
    end
    return false
end

function O.governor(req, ev, state)
    local st = gov_state(state)
    local pol = st.policy
    local now = num(req.game_time) or 0
    for k, v in pairs(st.done) do
        local keep = (type(k) == "string" and k:sub(1, 9) == "newplant:") and GOV_NEWPLANT or GOV_PROJECT * 2
        if type(v) ~= "number" or now - v > keep then st.done[k] = nil end
    end
    -- 2026-11-06 自动执行关着（ev.auto=false）：照常算，但只把要做的事当建议说出来、不发动作；
    -- 去重记到临时表里，免得重新打开自动执行后这些事被当成“刚做过”而跳过
    local advise = s(ev.auto) ~= "" and not yes(ev.auto)
    local done = st.done
    if advise then
        done = {}
        for k, v in pairs(st.done) do done[k] = v end
    end
    local function recent(key, window) local t = done[key]; return t and now - t < (window or GOV_DEDUP) end
    local function mark(key) done[key] = now end

    local kind = s(ev.kind)
    local cands = {}            -- { pri, item, text, cost, sig }
    local did, did_en, stuck = {}, {}, {}
    local used = {}
    local busy = busy_set(req)
    local fl = fleet_list(req)
    local byid = {}
    for _, f in ipairs(fl) do byid[s(f.id)] = f end
    local sts = station_list(req)
    local stbyid = {}
    for _, x in ipairs(sts) do stbyid[s(x.id)] = x end
    local credits = num(tbl(req.player).credits) or 0
    local reserve = num(ev.reserve) or num(tbl(own(req).gov).reserve) or 1000000
    local free = math.max(0, credits - reserve)
    local avoid_sec = {}
    for _, x in ipairs(pol.avoid_sectors) do avoid_sec[x] = true end

    local function add(pri, item, text, cost)
        cands[#cands + 1] = { pri = pri, item = item, text = text, cost = cost or 0 }
    end

    -- 能调的闲船：没任务、没上级、不在舰队/作战计划、指挥官 15 分钟内没亲自指挥、这轮没派过
    local function free_ships(purpose, filter, allow_busy_order)
        local a, b = {}, {}
        for _, f in ipairs(fl) do
            local id = s(f.id)
            if not used[id] and not busy[id] and not yes(f.manual) and s(f.cmd) == ""
                and (not purpose or s(f.purpose) == purpose) and (not filter or filter(f))
                and not recent("ship:" .. id) and not avoid_sec[s(f.sector)] then
                if is_idle(f) then a[#a + 1] = f elseif allow_busy_order then b[#b + 1] = f end
            end
        end
        for _, f in ipairs(b) do a[#a + 1] = f end
        return a
    end
    local function take(list, n)
        local out = {}
        for i = 1, math.min(n, #list) do
            local id = s(list[i].id)
            out[#out + 1] = id
            used[id] = true
            mark("ship:" .. id)
        end
        return out
    end
    local function names(ids)
        local out = {}
        for i, id in ipairs(ids) do
            if i > 3 then out[#out + 1] = "等 " .. #ids .. " 艘" break end
            out[#out + 1] = byid[id] and s(byid[id].name) or id
        end
        return join(out)
    end

    -- 有蓝图的生产模块：产品 id → 模块
    local mods = {}
    for _, m in ipairs(seq(own(req).stationmods)) do
        if type(m) == "table" and s(m.id) ~= "" then
            local p = product_of(m.id)
            if p ~= "" and (not mods[p] or s(m.id):find("_gen_", 1, true)) then mods[p] = m end
        end
    end
    -- 我方站产什么（产品 id；老版本 MD 只给中文名，就按名字反查）
    local name2id = {}
    for _, w in ipairs(WARES) do
        for _, a in ipairs(w[2]) do name2id[a] = w[1] end
    end
    local function station_products(x)
        local out = {}
        for _, p in ipairs(seq(x.pids)) do out[#out + 1] = s(p) end
        if #out == 0 then
            for _, p in ipairs(seq(x.products)) do
                local id = name2id[s(p)]
                if id then out[#out + 1] = id end
            end
        end
        return out
    end
    local produced = {}
    for _, x in ipairs(sts) do
        for _, p in ipairs(station_products(x)) do produced[p] = true end
    end
    -- 2026-11-10 用户：同星区的电池厂堆了一千多万的货卖不出去，总督又建了一座电池厂，毫无意义。
    -- 滞销的产品（库存 ≥ 目标 80%、仓库满停工）：不建同产品的新厂、不给它扩建
    local glut = {}
    for _, x in ipairs(sts) do
        for _, w in ipairs(seq(x.wares)) do
            if type(w) == "table" and s(w.kind) == "product" and s(w.id) ~= "" then
                local stock, target = num(w.stock) or 0, num(w.target) or 0
                if target > 0 and stock >= target * 0.8 then glut[s(w.id)] = s(x.name) end
            end
        end
        if (num(x.pfull) or 0) > 0 then
            for _, p in ipairs(station_products(x)) do glut[p] = glut[p] or s(x.name) end
        end
    end
    for _, x in ipairs(seq(ev.issues)) do
        if type(x) == "table" and s(x.kind) == "products_full" then
            for _, w in ipairs(seq(x.wares)) do
                local wid = type(w) == "table" and s(w.id) or ""
                if wid ~= "" then glut[wid] = glut[wid] or s(x.name) end
            end
            local sx = stbyid[s(x.id)]
            if sx then
                for _, p in ipairs(station_products(sx)) do glut[p] = glut[p] or s(x.name) end
            end
        end
    end
    local building = 0
    for _, x in ipairs(sts) do
        if yes(x.building) then building = building + 1 end
    end
    local plimit = free < 20000000 and 1 or (free < 100000000 and 2 or (free < 500000000 and 3 or 4))
    local projects = 0
    local function can_project()
        if pol.no_build then return false end
        if building + projects >= plimit then return false end
        if projects >= (free >= 100000000 and 2 or 1) then return false end
        if projects == 0 and recent("project", GOV_GAP) then return false end
        return true
    end

    ---------------------------------------------------------------- 问题清单 + 打分
    local issues = {}
    for _, x in ipairs(seq(ev.issues)) do
        if type(x) == "table" then issues[#issues + 1] = x end
    end
    -- 2026-11-06 用实时产量/消耗补问题清单：Gov Scan 只在库存不到目标 20% 时报缺货，
    -- 这里再加上“两小时内会用光”的原料和“一小时内会堆满”的产品，提前处理
    do
        local byst = {}
        for _, x in ipairs(issues) do
            local k = s(x.kind)
            if k == "short_wares" or k == "products_full" then byst[k .. ":" .. s(x.id)] = x end
        end
        for _, x in ipairs(sts) do
            for _, e in ipairs(station_ware_problems(x)) do
                local k = e.full and "products_full" or "short_wares"
                local key = k .. ":" .. s(x.id)
                local iss = byst[key]
                if not iss then
                    iss = { kind = k, id = s(x.id), name = s(x.name), sector = s(x.sector), wares = {} }
                    issues[#issues + 1] = iss
                    byst[key] = iss
                end
                local ws, found = seq(iss.wares), nil
                for _, w in ipairs(ws) do
                    if (type(w) == "table" and s(w.id) or s(w)) == e.id then found = w end
                end
                if not found then
                    found = { id = e.id, name = e.name, count = e.stock, target = e.target }
                    ws[#ws + 1] = found
                end
                if type(found) == "table" then
                    found.urgent = e.urgent
                    found.hours = e.hours
                end
                iss.wares = ws
            end
        end
    end
    local seen_short, seen_full = {}, {}
    if kind == "governor_tick" then
        for _, x in ipairs(issues) do
            local k, sid = s(x.kind), s(x.id)
            if k == "short_wares" then
                for _, w in ipairs(seq(x.wares)) do
                    local wid = type(w) == "table" and s(w.id) or s(w)
                    if wid ~= "" then
                        local key = sid .. ":" .. wid
                        seen_short[key] = true
                        local e = type(st.short[key]) == "table" and st.short[key] or { n = 0 }
                        -- 一小时内就会用光的原料升级快一档（直接跳过“只编一艘船”那一步）
                        local step = (type(w) == "table" and w.urgent) and 2 or 1
                        e.n = math.min((e.n or 0) + step, 10)
                        e.station, e.ware, e.name = sid, wid, s(x.name)
                        if type(w) == "table" then
                            e.need = math.max(0, (num(w.target) or 0) - (num(w.count) or 0))
                        end
                        st.short[key] = e
                    end
                end
            elseif k == "products_full" then
                seen_full[sid] = true
                st.full[sid] = math.min((num(st.full[sid]) or 0) + 1, 10)
            end
        end
        for key, e in pairs(st.short) do
            if not seen_short[key] then
                e.n = (e.n or 1) - 1
                if e.n <= 0 then st.short[key] = nil end
            end
        end
        for sid, n in pairs(st.full) do
            if not seen_full[sid] then
                st.full[sid] = n - 1
                if st.full[sid] <= 0 then st.full[sid] = nil end
            end
        end
        for sec, n in pairs(st.threat) do
            st.threat[sec] = (num(n) or 0) * 0.6
            if st.threat[sec] < 0.5 then st.threat[sec] = nil end
        end
    end
    local threats = {}
    for _, x in ipairs(seq(ev.threats)) do
        if type(x) == "table" and s(x.sector) ~= "" then
            threats[#threats + 1] = x
            local sec = s(x.sector)
            st.threat[sec] = math.min((num(st.threat[sec]) or 0) + math.min(num(x.n) or 1, 5), 20)
        end
    end
    table.sort(threats, function(a, b) return (num(a.n) or 0) > (num(b.n) or 0) end)

    ---------------------------------------------------------------- 1. 经理和运营资金
    for _, x in ipairs(issues) do
        local k, sid = s(x.kind), s(x.id)
        if (k == "no_manager" or k == "low_funds") and not recent("staff:" .. sid) then
            mark("staff:" .. sid)
            local need = math.max(0, (num(x.need) or 0) - (num(x.money) or 0))
            -- 2026-11-10 用户：总督说转了运营资金其实没转（账上钱不够）。拨款封顶在可支配资金（游戏端同样封顶），
            -- 一分钱都拨不出时不说“补了”，直接说没钱；实际到账多少由游戏的执行结果如实显示
            if k == "low_funds" and need > 0 and free <= 0 then
                stuck[#stuck + 1] = s(x.name) .. " 的运营资金还差约 " .. money(need) .. " Cr，可账上没有可支配的钱，没拨"
            else
                local text
                if k == "no_manager" then
                    text = "派了经理"
                elseif need > free then
                    text = "安排拨运营资金（还差约 " .. money(need) .. " Cr，账上可支配只有 " .. money(free) .. " Cr，能拨多少拨多少）"
                else
                    text = "安排补运营资金" .. (need > 0 and ("约 " .. money(need) .. " Cr") or "")
                end
                add(100, { kind = "staff", station = sid }, "给" .. s(x.name) .. text, math.min(need, free))
            end
        end
    end

    ---------------------------------------------------------------- 2. 修船
    local rep = {}
    for _, x in ipairs(issues) do
        local id = s(x.id)
        local f = byid[id]
        if s(x.kind) == "ship_damaged" and f and not yes(f.manual) and not used[id] and not recent("repair:" .. id) and #rep < 8 then
            rep[#rep + 1] = id
            used[id] = true
            mark("repair:" .. id)
        end
    end
    if #rep > 0 then add(90, { kind = "assign", task = "repair", ships = rep }, "让 " .. names(rep) .. " 去修理") end

    ---------------------------------------------------------------- 3. 防御
    local need_guns = 0
    local alert_sector
    local station_in = {}
    for _, x in ipairs(sts) do
        if s(x.sector) ~= "" then station_in[s(x.sector)] = station_in[s(x.sector)] or x end
    end
    local guarded = {}
    for _, f in ipairs(fleets(req)) do guarded[s(f.leader)] = true end
    for i, x in ipairs(threats) do
        if i > 3 then break end
        local sec = s(x.sector)
        local fac = s(x.faction)
        alert_sector = alert_sector or sec
        if avoid_sec[sec] then
            stuck[#stuck + 1] = sec .. "有人捣乱，但那是你定的禁区，我不派人"
        elseif fac ~= "" and in_list(pol.avoid_factions, fac) then
            stuck[#stuck + 1] = fac .. "在" .. sec .. "动手了，按你的规矩我不还手"
        elseif not recent("defend:" .. sec, 600) then
            local hostile = x.hostile == nil or yes(x.hostile)
            local score = num(st.threat[sec]) or 0
            local home = station_in[sec]
            local camp
            for _, c in ipairs(campaigns(req)) do
                if s(c.sector) == sec then camp = c end
            end
            local n = (score >= 6) and 4 or 3
            local ids = take(free_ships("fight", nil, true), n)
            if #ids > 0 then
                mark("defend:" .. sec)
                if camp then
                    add(80, { kind = "campaign_add", campaign = math.floor(num(camp.id) or 0), ships = ids },
                        "给 " .. sec .. " 的清剿 #" .. s(camp.id) .. " 增援 " .. names(ids))
                elseif home and score >= 6 and not guarded[s(home.id)] and hostile then
                    add(80, { kind = "fleet", leader = s(home.id), ships = ids, role = "escort", name = s(home.name) .. "守备队" },
                        "那边老挨打，编了支守备队（" .. names(ids) .. "）常驻守 " .. s(home.name))
                elseif hostile then
                    add(80, { kind = "assign", task = "patrol", ships = ids, sector = sec },
                        "派 " .. names(ids) .. " 去 " .. sec .. " 巡逻")
                else
                    add(80, { kind = "campaign", goal = "clear", sectors = { sec }, targets = "ships", ships = ids },
                        "开清剿把 " .. sec .. " 的 " .. (fac ~= "" and fac or "捣乱的") .. " 赶走（" .. names(ids) .. "）")
                end
            elseif (num(x.n) or 0) >= 3 or (num(x.guards) or 0) == 0 or score >= 4 then
                need_guns = need_guns + 1
                stuck[#stuck + 1] = sec .. "挨打没战舰可派"
            end
        end
    end
    -- 禁区里还在打的作战计划：停掉
    for _, c in ipairs(campaigns(req)) do
        if avoid_sec[s(c.sector)] and not recent("stop:" .. s(c.id)) then
            mark("stop:" .. s(c.id))
            add(85, { kind = "campaign_stop", campaign = math.floor(num(c.id) or 0) }, "停掉在禁区 " .. s(c.sector) .. " 的作战计划 #" .. s(c.id))
        end
    end

    ---------------------------------------------------------------- 4. 站缺货 / 产品堆满（逐级升级）
    local want_traders, want_miners = 0, {}
    local mq = {}            -- 要查行情的商品
    local short_list = {}
    for _, e in pairs(st.short) do short_list[#short_list + 1] = e end
    table.sort(short_list, function(a, b) return (a.n or 0) > (b.n or 0) end)
    for _, e in ipairs(short_list) do
        local x = stbyid[e.station]
        if x and (kind == "governor_tick") then
            local raw = RAW_SOLID[e.ware] or RAW_LIQUID[e.ware]
            local wname = ware_cn(e.ware)
            local n = e.n or 1
            -- 第 1 级：编闲船进站
            if not recent("feed:" .. e.station .. ":" .. e.ware) then
                local ids
                if raw then
                    if (num(x.miners) or 0) < 6 then
                        ids = take(free_ships("mine", function(f) return miner_can(f, { e.ware }) end), 2)
                    end
                elseif (num(x.traders) or 0) < 6 then
                    ids = take(free_ships("trade"), n >= 2 and 2 or 1)
                end
                if ids and #ids > 0 then
                    mark("feed:" .. e.station .. ":" .. e.ware)
                    mark("feed:" .. e.station)
                    add(70, { kind = "assign", task = raw and "station_mine" or "station_trade", ships = ids, station = e.station },
                        "把 " .. names(ids) .. " 编进" .. e.name .. (raw and ("挖" .. wname) or ("补" .. wname)))
                elseif n >= 3 then
                    if raw then want_miners[#want_miners + 1] = e.ware else want_traders = want_traders + 1 end
                    stuck[#stuck + 1] = e.name .. "缺" .. wname
                end
            end
            -- 第 2 级：查行情，从远处买回来（原矿也可以买）
            if n >= 2 and not recent("mq:" .. e.ware, 900) and #mq < 4 then
                mq[#mq + 1] = e.ware
                mark("mq:" .. e.ware)
                st.mq[e.ware] = { station = e.station, need = e.need or 0, name = e.name, t = now }
            end
            -- 第 4 级：扩建这种原料的生产（有蓝图、不是原矿）
            if n >= 4 and not raw and mods[e.ware] and not recent("project:expand:" .. e.station, GOV_PROJECT)
                and not yes(x.building) and can_project() then
                projects = projects + 1
                mark("project")
                mark("project:expand:" .. e.station)
                add(60, { kind = "expand", station = e.station, module = s(mods[e.ware].id), name = s(mods[e.ware].name),
                          count = 1, storage = 0 },
                    e.name .. "老缺" .. wname .. "，安排给它扩建一个" .. s(mods[e.ware].name) .. "自己产", 8000000)
            end
        end
    end
    for sid, n in pairs(st.full) do
        local x = stbyid[sid]
        if x and kind == "governor_tick" and not recent("sell:" .. sid) then
            local ids = (num(x.traders) or 0) < 8 and take(free_ships("trade"), 2) or {}
            if #ids > 0 then
                mark("sell:" .. sid)
                add(65, { kind = "assign", task = "station_trade", ships = ids, station = sid },
                    s(x.name) .. "货堆满了，编 " .. names(ids) .. " 去卖")
            elseif n >= 2 then
                want_traders = want_traders + 1
                stuck[#stuck + 1] = s(x.name) .. "货卖不出去"
            end
        end
    end
    -- 没缺货但站上一艘货船都没有：分一艘（有生产模块、有经理的站）
    if kind == "governor_tick" then
        local starving = {}
        for _, x in ipairs(sts) do
            if (num(x.prodmods) or 0) > 0 and s(x.manager) ~= "" and (num(x.traders) or 0) < 2 and not yes(x.building) then
                starving[#starving + 1] = x
            end
        end
        table.sort(starving, function(a, b) return (num(a.traders) or 0) < (num(b.traders) or 0) end)
        for _, x in ipairs(starving) do
            if not recent("feed:" .. s(x.id)) then
                local ids = take(free_ships("trade"), 2 - (num(x.traders) or 0))
                if #ids > 0 then
                    mark("feed:" .. s(x.id))
                    add(55, { kind = "assign", task = "station_trade", ships = ids, station = s(x.id) },
                        "给 " .. s(x.name) .. " 配上货船 " .. names(ids))
                else
                    want_traders = want_traders + 1
                end
            end
        end
    end

    ---------------------------------------------------------------- 5. 查回来的行情：派货船跑单运回缺货的站
    local runs = 0
    if kind == "governor_market" then
        st.market = { t = now }
        local routes = {}
        for _, w in ipairs(seq(ev.wares)) do
            if type(w) == "table" then
                local wid = s(w.id)
                local want = st.mq[wid]
                if want and stbyid[want.station] then
                    local best
                    for _, so in ipairs(seq(w.sells)) do
                        if type(so) == "table" and s(so.id) ~= want.station and (num(so.amount) or 0) > 0
                            and (not best or (num(so.price) or 0) < (num(best.price) or 0)) then
                            best = so
                        end
                    end
                    if best then routes[#routes + 1] = { w = w, wid = wid, so = best, want = want } end
                end
            end
        end
        local caps = {}
        for _, x in ipairs(seq(ev.ships)) do
            if type(x) == "table" then caps[s(x.id)] = tbl(x.caps) end
        end
        for _, r in ipairs(routes) do
            -- 能跑这趟的货船：闲着的，或者本来就编在缺货站下面的（同游戏里经理派自己的货船去远处进货）
            local pool = {}
            for _, f in ipairs(fl) do
                local id = s(f.id)
                local c = caps[id]
                if s(f.purpose) == "trade" and not used[id] and not busy[id] and not yes(f.manual)
                    and c and ((num(c[r.wid]) or num(c["$" .. r.wid]) or 0) > 0)
                    and ((s(f.cmd) == "" and is_idle(f)) or s(f.cmd) == r.want.station) then
                    pool[#pool + 1] = f
                end
            end
            local ids = take(pool, 1)
            if #ids > 0 then
                local c = caps[ids[1]] or {}
                local cap = num(c[r.wid]) or num(c["$" .. r.wid]) or 0
                local amount = math.floor(math.min(num(r.so.amount) or 0, cap > 0 and cap or 1e9,
                                                   (r.want.need or 0) > 0 and r.want.need or 1e9))
                if amount > 0 then
                    runs = runs + 1
                    local price = math.floor(num(r.so.price) or 0)
                    add(75, { kind = "trade_run", ship = ids[1], ware = r.wid, warename = ware_cn(r.wid), buy_at = s(r.so.id),
                              sell_at = r.want.station, amount = amount, buy_price = price, sell_price = 0, own = true },
                        "派 " .. names(ids) .. " 去 " .. s(r.so.station) .. " 买 " .. money(amount) .. " 个" .. ware_cn(r.wid)
                            .. " 运回" .. r.want.name, price * amount)
                    st.mq[r.wid] = nil
                end
            else
                stuck[#stuck + 1] = "查到了" .. ware_cn(r.wid) .. "的货源，可没有空货船去拉"
                want_traders = want_traders + 1
            end
        end
        if #routes == 0 then
            for wid, want in pairs(st.mq) do
                if now - (num(want.t) or 0) < 1800 then stuck[#stuck + 1] = "附近买不到" .. ware_cn(wid) end
            end
        end
    end

    ---------------------------------------------------------------- 6. 剩下的闲船安排活（只在定期巡视时）
    local sector_guns = {}
    for _, f in ipairs(fl) do
        if s(f.purpose) == "fight" then sector_guns[s(f.sector)] = (sector_guns[s(f.sector)] or 0) + 1 end
    end
    if kind == "governor_tick" then
        -- 货船：去最缺运力的站附近自动贸易
        local trade_ids = take(free_ships("trade"), 6)
        if #trade_ids > 0 then
            local target
            for _, x in ipairs(sts) do
                if not avoid_sec[s(x.sector)] and (not target or (num(x.traders) or 0) < (num(target.traders) or 0)) then target = x end
            end
            local sec = target and s(target.sector) or s(byid[trade_ids[1]].sector)
            if sec ~= "" and not avoid_sec[sec] then
                add(40, { kind = "assign", task = "trade", ships = trade_ids, sector = sec }, "闲着的 " .. names(trade_ids) .. " 去 " .. sec .. " 一带做贸易")
            end
        end
        -- 矿船：先补缺原矿的站，再按矿种去最近的矿区
        local mining = {}
        for _, m in ipairs(seq(own(req).mining)) do
            if type(m) == "table" and not avoid_sec[s(m.sector)] then mining[#mining + 1] = m end
        end
        table.sort(mining, function(a, b) return (num(a.jumps) or 99) < (num(b.jumps) or 99) end)
        local groups, order_ = {}, {}
        for _, f in ipairs(free_ships("mine")) do
            for _, m in ipairs(mining) do
                local ws = {}
                for _, w in ipairs(seq(m.wares)) do ws[#ws + 1] = s(w) end
                if miner_can(f, ws) then
                    local sec = s(m.sector)
                    if not groups[sec] then groups[sec] = {}; order_[#order_ + 1] = sec end
                    if #groups[sec] < 6 then
                        table.insert(groups[sec], s(f.id))
                        used[s(f.id)] = true
                        mark("ship:" .. s(f.id))
                    end
                    break
                end
            end
        end
        for _, sec in ipairs(order_) do
            add(40, { kind = "assign", task = "mine", ships = groups[sec], sector = sec }, "矿船 " .. names(groups[sec]) .. " 去 " .. sec .. " 采矿")
        end
        -- 战舰：守最危险的有站星区（威胁分高的优先，其次战舰最少的）
        local guns = free_ships("fight")
        if #guns > 0 then
            local best, bscore
            for sec in pairs(station_in) do
                if not avoid_sec[sec] then
                    local sc = (num(st.threat[sec]) or 0) * 10 - (sector_guns[sec] or 0)
                    if not bscore or sc > bscore then best, bscore = sec, sc end
                end
            end
            best = best or alert_sector
            if best then
                local ids = take(guns, 4)
                add(40, { kind = "assign", task = "patrol", ships = ids, sector = best }, "战舰 " .. names(ids) .. " 去 " .. best .. " 巡逻")
            end
        end
    end

    ---------------------------------------------------------------- 7. 发展：扩建 / 建新厂
    if kind == "governor_tick" and free >= 30000000 and can_project() then
        -- 扩建：有经理、货卖得动（没堆满）、不缺货、不在施工、产品有蓝图的站，生产模块少的优先
        local best
        for _, x in ipairs(sts) do
            local sid = s(x.id)
            local prods = station_products(x)
            local mod
            for _, p in ipairs(prods) do
                if mods[p] and not glut[p] then mod = mods[p] break end
            end
            local short_here = false      -- 原料都不够还扩建，只会更缺
            for _, e in pairs(st.short) do
                if e.station == sid then short_here = true end
            end
            if mod and s(x.manager) ~= "" and not yes(x.building) and not st.full[sid] and not short_here
                and (num(x.traders) or 0) >= 1 and not recent("project:expand:" .. sid, GOV_PROJECT)
                and not avoid_sec[s(x.sector)] then
                if not best or (num(x.prodmods) or 0) < (num(best.x.prodmods) or 0) then best = { x = x, mod = mod } end
            end
        end
        if best then
            projects = projects + 1
            mark("project")
            mark("project:expand:" .. s(best.x.id))
            local cnt = free >= 200000000 and 2 or 1
            add(30, { kind = "expand", station = s(best.x.id), module = s(best.mod.id), name = s(best.mod.name), count = cnt, storage = cnt },
                "钱放着也是放着，安排给 " .. s(best.x.name) .. " 扩建 " .. cnt .. " 个" .. s(best.mod.name), 8000000 * cnt)
        end
        -- 建新厂：先能量电池（什么都要用），再我方站缺的货，再随便一种有蓝图还没产的
        if can_project() and free >= 60000000 then
            local want
            local function can_build(p)
                return mods[p] and not produced[p] and not glut[p] and not recent("newplant:" .. p, GOV_NEWPLANT)
            end
            if can_build("energycells") then want = "energycells" end
            if not want then
                for _, e in ipairs(short_list) do
                    if can_build(e.ware) then want = e.ware break end
                end
            end
            if not want then
                for _, p in ipairs({ "refinedmetals", "graphene", "siliconwafers", "superfluidcoolant", "hullparts",
                                     "foodrations", "medicalsupplies", "microchips", "engineparts" }) do
                    if can_build(p) then want = p break end
                end
            end
            local sec = s(tbl(req.npc).sector)
            if (sec == "" or avoid_sec[sec]) and sts[1] then sec = s(sts[1].sector) end
            if want and sec ~= "" and not avoid_sec[sec] and not recent("project:build:" .. want, GOV_PROJECT) then
                projects = projects + 1
                mark("project")
                mark("project:build:" .. want)
                mark("newplant:" .. want)
                local cnt = free >= 200000000 and 4 or 2
                add(25, { kind = "station", module = s(mods[want].id), name = s(mods[want].name), count = cnt, where = "center",
                          design = "template", sector = sec },
                    "在 " .. sec .. " 新建一座" .. ware_cn(want) .. "厂（" .. cnt .. " 个生产模块）", 20000000)
            end
        elseif not can_project() and not pol.no_build and free >= 60000000 and building > 0 then
            -- 名额满了：不用说
        end
    end

    ---------------------------------------------------------------- 8. 买船补缺口
    local yards = seq(own(req).yards)
    local budget = free * 0.3
    local bought = 0
    local function buy(class_ok, n, why, key, pri)
        if pol.no_buy or #yards == 0 or bought >= 6 or recent("buy:" .. key, 1800) then return false end
        local best
        for yi, y in ipairs(yards) do
            for _, sh in ipairs(seq(tbl(y).ships)) do
                local c = O.ship_class(sh.id)
                local price = num(sh.price) or 0
                if c and class_ok(c) and price > 0 and price * n <= budget and (not best or price > best.price) then
                    best = { yi = yi, sh = sh, price = price }
                end
            end
        end
        if not best then return false end
        n = math.min(n, 6 - bought)
        budget = budget - best.price * n
        bought = bought + n
        mark("buy:" .. key)
        add(pri or 50, { kind = "buy", yard = best.yi, ship = s(best.sh.id), name = s(best.sh.name), count = n, grade = "medium" },
            "订了 " .. n .. " 艘" .. s(best.sh.name) .. "（" .. why .. "）", best.price * n)
        return true
    end
    if need_guns > 0 then
        buy(function(c) return c.purpose == "fight" and (c.size == "M" or c.size == "L") end, math.min(2 + need_guns, 4), "补防御", "fight", 78)
    end
    if want_traders > 0 then
        buy(function(c) return c.purpose == "trade" and c.size == "M" end, math.min(2 * want_traders, 4), "给站补运力", "trade", 58)
    end
    if #want_miners > 0 then
        local liquid = false
        for _, w in ipairs(want_miners) do
            if RAW_LIQUID[w] then liquid = true end
        end
        buy(function(c) return c.purpose == "mine" and c.size == "M" and (c.sub == nil or c.sub == (liquid and "liquid" or "solid")) end,
            2, "给站补" .. (liquid and "气体" or "矿石"), "mine", 58)
    end
    -- 规模跟着长：每座站 2 艘货船，每个有站的星区 2 艘战舰（钱多才买）
    if kind == "governor_tick" and free >= 20000000 then
        local ntrade = 0
        for _, f in ipairs(fl) do
            if s(f.purpose) == "trade" then ntrade = ntrade + 1 end
        end
        if ntrade < #sts * 2 then
            buy(function(c) return c.purpose == "trade" and c.size == "M" end, math.min(#sts * 2 - ntrade, 3), "船队跟上站的规模", "trade", 35)
        end
        local thin
        for sec in pairs(station_in) do
            if (sector_guns[sec] or 0) < 2 and not avoid_sec[sec] then thin = sec end
        end
        if thin then
            buy(function(c) return c.purpose == "fight" and c.size == "M" end, 2, thin .. "的防务太薄", "fight", 35)
        end
    end

    ---------------------------------------------------------------- 汇总：排序、禁区过滤、报批
    table.sort(cands, function(a, b) return a.pri > b.pri end)
    local auto, ask, askt, ask_en = {}, {}, {}, {}
    for _, c in ipairs(cands) do
        local it = c.item
        local blocked = (it.sector and avoid_sec[it.sector] and it.task ~= "repair")
        if not blocked and it.kind == "campaign" then
            local left = {}
            for _, sec in ipairs(it.sectors or {}) do
                if not avoid_sec[sec] then left[#left + 1] = sec end
            end
            it.sectors = left
            blocked = #left == 0
        end
        if not blocked then
            local over = pol.ask_over and (c.cost or 0) > pol.ask_over
            if over and #ask < 4 then
                ask[#ask + 1] = it
                askt[#askt + 1] = c.text
                ask_en[#ask_en + 1] = english_item(it, req)
            elseif not over and #auto < 14 then
                auto[#auto + 1] = it
                did[#did + 1] = c.text
                did_en[#did_en + 1] = english_item(it, req)
            end
        end
    end

    local res = { type = "reply", gov = true, speaker = s(tbl(req.npc).name) ~= "" and s(tbl(req.npc).name) or "维克托",
                  id = req.id, offline = true, actions = {} }
    if advise then
        -- 候选的说明都是“办完了”的口气（“给电池2派了经理”），去掉“了”当建议说
        local sug = {}
        for _, t in ipairs(did) do sug[#sug + 1] = (t:gsub("了", "")) end
        for _, t in ipairs(askt) do sug[#sug + 1] = (t:gsub("了", "")) end
        if #mq > 0 and kind == "governor_tick" then
            local wn = {}
            for _, w in ipairs(mq) do wn[#wn + 1] = ware_cn(w) end
            sug[#sug + 1] = "查一下" .. join(wn) .. "哪里有卖"
        end
        local top = {}
        for i = 1, math.min(5, #sug) do top[i] = sug[i] end
        local seen2, st3 = {}, {}
        for _, x in ipairs(stuck) do
            if not seen2[x] and #st3 < 3 then st3[#st3 + 1] = x; seen2[x] = true end
        end
        res.advise = true
        if #top > 0 then
            res.reply = "自动执行关着，我没动手。建议你：" .. join(top, "；") .. "。"
                .. (#sug > 5 and ("（还有 " .. (#sug - 5) .. " 件小事）") or "")
                .. (#st3 > 0 and ("另外：" .. join(st3, "、") .. "。") or "")
            res.report = true
            gov_log(st, now, "（只提建议，没有执行）" .. join(top, "；"),
                "Recommendations only; no actions executed: " .. table.concat(did_en, " ") .. " " .. table.concat(ask_en, " "))
        elseif #st3 > 0 then
            res.reply = "自动执行关着。" .. join(st3, "、") .. "。"
            res.report = true
        else
            res.reply = pick(GOV_LINES.nothing)
            res.report = false
        end
        return res
    end
    if #auto > 0 then res.actions[#res.actions + 1] = { type = "plan", items = auto } end
    if #ask > 0 then res.actions[#res.actions + 1] = { type = "plan", items = ask, ask = true } end
    if #mq > 0 and kind == "governor_tick" and not pol.no_buy then
        res.actions[#res.actions + 1] = { type = "market_query", wares = mq }
        local wn = {}
        for _, w in ipairs(mq) do wn[#wn + 1] = ware_cn(w) end
        did[#did + 1] = "去打听" .. join(wn) .. "哪里有卖"
        did_en[#did_en + 1] = "Check nearby market prices for " .. table.concat(mq, ", ") .. "."
    end
    local seen, st2 = {}, {}
    for _, x in ipairs(stuck) do
        if not seen[x] and #st2 < 4 then st2[#st2 + 1] = x; seen[x] = true end
    end
    if #did > 0 then
        local tpl = (kind == "governor_alert" and alert_sector) and GOV_LINES.alert or GOV_LINES.did
        res.reply = fill(pick(tpl), { did = join(did, "；"), sector = alert_sector or "" })
        if #askt > 0 then res.reply = res.reply .. fill(pick(GOV_LINES.ask), { ask = join(askt, "；") }) end
        if #st2 > 0 then res.reply = res.reply .. "另外：" .. join(st2, "、") .. "。" end
        res.report = true
        gov_log(st, now, join(did, "；"), table.concat(did_en, " "))
    elseif #askt > 0 then
        res.reply = fill(pick(GOV_LINES.ask), { ask = join(askt, "；") })
        res.report = true
    elseif #st2 > 0 then
        res.reply = fill(pick(GOV_LINES.stuck), { stuck = join(st2, "、") })
        res.report = not recent("stuck", 1800)
        mark("stuck")
    else
        res.reply = pick(GOV_LINES.nothing)
        res.report = false
    end
    return res
end

------------------------------------------------------------------------
-- 和维克托通话时（离线）：长期规矩、工作记录
------------------------------------------------------------------------
local function parse_money(text)
    local n, unit = text:match("(%d+%.?%d*)%s*(亿)")
    if n then return tonumber(n) * 100000000 end
    n = text:match("(%d+%.?%d*)%s*千万")
    if n then return tonumber(n) * 10000000 end
    n = text:match("(%d+%.?%d*)%s*百万")
    if n then return tonumber(n) * 1000000 end
    n = text:match("(%d+%.?%d*)%s*万")
    if n then return tonumber(n) * 10000 end
    local cn, u = text:match("([一二两三四五六七八九十]+)%s*(亿)")
    if cn then return (cn_number(cn) or 0) * 100000000 end
    cn = text:match("([一二两三四五六七八九十]+)%s*千万")
    if cn then return (cn_number(cn) or 0) * 10000000 end
    cn = text:match("([一二两三四五六七八九十]+)%s*百万")
    if cn then return (cn_number(cn) or 0) * 1000000 end
    cn = text:match("([一二两三四五六七八九十]+)%s*万")
    if cn then return (cn_number(cn) or 0) * 10000 end
    n = text:match("(%d%d%d%d%d+)")
    if n then return tonumber(n) end
    return nil
end
O.parse_money = parse_money

local function money_cn(n)
    if n >= 100000000 then return (math.floor(n / 1000000 + 0.5) / 100) .. " 亿" end
    if n >= 10000 then return math.floor(n / 10000 + 0.5) .. " 万" end
    return money(n)
end

function O.gov_chat(req, text, state)
    local st = gov_state(state)
    local pol = st.policy
    local res = { actions = {}, notes = {} }
    local NEG = { "不要", "别", "禁止", "不准", "不许", "不能", "避开", "远离", "绕开" }
    local POS = { "可以", "允许", "解除", "取消", "恢复" }
    -- 只有像“立规矩”的话才算（“派货船去大暗礁，不要用矿船”不能把大暗礁当禁区）
    local lasting = any(text, { "以后", "今后", "往后", "规矩", "禁区", "一律", "永远", "从现在起", "再也", "一直" })
        or any(text, { "不要往", "别往", "不要去", "别去", "不许去", "禁止去", "不准去", "避开", "远离", "绕开",
                       "不要打", "别打", "不要惹", "别惹", "不要攻击", "别攻击", "不要碰", "别碰", "解禁", "可以去" })
    local neg = lasting and any(text, NEG)
    local pos = lasting and any(text, POS)

    -- 查看 / 清空规矩、工作记录
    if any(text, { "什么规矩", "哪些规矩", "规矩有", "规矩是", "定了什么" }) or text == "规矩" then
        local lines = {}
        if #pol.avoid_sectors > 0 then lines[#lines + 1] = "禁区：" .. join(pol.avoid_sectors) end
        if #pol.avoid_factions > 0 then lines[#lines + 1] = "不招惹：" .. join(pol.avoid_factions) end
        if pol.no_build then lines[#lines + 1] = "不建站、不扩建" end
        if pol.no_buy then lines[#lines + 1] = "不买船" end
        if pol.ask_over then lines[#lines + 1] = "超过 " .. money_cn(pol.ask_over) .. " 的事先报批" end
        res.reply = #lines == 0 and "你还没给我定过规矩，我就照常办事。" or ("你定的规矩：" .. join(lines, "；") .. "。")
        return res
    end
    if any(text, { "清空规矩", "忘掉规矩", "规矩作废", "取消所有规矩", "规矩都不要了" }) then
        st.policy = { avoid_sectors = {}, avoid_factions = {}, notes = {} }
        res.reply = "行，规矩全作废，我自由发挥了。"
        return res
    end
    if any(text, { "最近做了什么", "最近干了什么", "做了哪些", "干了啥", "工作记录", "你都做了", "最近怎么样" }) then
        if #st.log == 0 then
            res.reply = "最近没干什么大事——要么一切正常，要么你没开总督（/aigov）。"
        else
            local parts = {}
            for i = math.max(1, #st.log - 4), #st.log do
                local e = st.log[i]
                local m = math.floor(((num(req.game_time) or 0) - (num(e.t) or 0)) / 60)
                parts[#parts + 1] = (m > 0 and (m .. " 分钟前：") or "刚才：") .. s(e.text)
            end
            res.reply = "最近的活儿：" .. join(parts, "；") .. "。"
        end
        return res
    end

    -- 自动执行开关（2026-11-06，交给 MD 的 gov_set auto）：先认“关”，再认“开”
    if any(text, { "我自己来管", "我自己管", "我自己来", "自己动手", "别自动", "不要自动", "关掉自动", "关闭自动", "停止自动",
                   "只提建议", "只给建议", "先别动手", "别自己动手", "不要自己动手" }) then
        res.actions = { { type = "gov_set", auto = false } }
        res.reply = "行，你自己来。我照常巡视，看到问题就在左下角给你提个醒，不动手。想让我接着管就说“恢复自动”。"
        return res
    end
    if any(text, { "恢复自动", "打开自动", "开启自动", "继续自动", "接着管", "你来管", "交还给你" }) then
        res.actions = { { type = "gov_set", auto = true } }
        res.reply = "得嘞，活儿我接着干，有事我自己拍板。"
        return res
    end

    -- 底线（交给 MD 的 gov_set）
    if any(text, { "底线", "保底", "至少留", "最少留", "留够" }) then
        local n = parse_money(text)
        if n then
            res.actions = { { type = "gov_set", reserve = math.floor(n) } }
            res.reply = "行，账上至少给你留 " .. money_cn(n) .. "，多出来的我才动。"
            return res
        end
    end
    -- 报批门槛
    if any(text, { "报批", "请示", "问我", "先问", "批准", "拍板", "自己决定", "自己做主" }) then
        local n = parse_money(text)
        if n and (any(text, { "超过", "以上", "大于", "多于" }) or any(text, { "以下", "之内", "自己决定", "自己做主" })) then
            pol.ask_over = n
            res.reply = "记下了：" .. money_cn(n) .. " 以下我自己拍板，超过的先打电话问你。"
            return res
        end
        if pos and any(text, { "不用", "不必", "别" }) then
            pol.ask_over = nil
            res.reply = "好嘞，以后全我做主，不烦你。"
            return res
        end
    end
    -- 建站 / 买船
    if any(text, { "建站", "建新站", "扩建", "建厂", "新工厂" }) and (neg or pos) then
        pol.no_build = neg and not any(text, POS) or nil
        res.reply = pol.no_build and "知道了，不建站、不扩建，守着现在这点家底。" or "好，该建就建，该扩就扩。"
        return res
    end
    if has(text, "买船") and (neg or pos) then
        pol.no_buy = neg and not any(text, POS) or nil
        res.reply = pol.no_buy and "行，不买船了，有多少船办多少事。" or "好，缺船我就买。"
        return res
    end
    -- 禁区
    local secs = O.find_sectors(text, sector_list(req))
    if #secs > 0 and (neg or pos) and any(text, { "去", "派", "进", "靠近", "接近", "碰", "打", "禁区", "管" }) then
        for _, sec in ipairs(secs) do
            if neg and not any(text, POS) then
                if not in_list(pol.avoid_sectors, sec) then table.insert(pol.avoid_sectors, sec) end
            else
                for i = #pol.avoid_sectors, 1, -1 do
                    if pol.avoid_sectors[i] == sec then table.remove(pol.avoid_sectors, i) end
                end
            end
        end
        res.reply = (neg and not any(text, POS)) and ("记下了，" .. join(secs) .. " 是禁区，我一艘船都不往那儿派，在那边打的仗也撤回来。")
            or (join(secs) .. " 解禁了。")
        return res
    end
    -- 不惹某势力
    local fac = find_faction(text, req)
    if fac and (neg or pos) and any(text, { "打", "惹", "攻击", "开战", "交火", "作战", "还手", "动", "避让", "避开" }) then
        local name = s(fac.name)
        if neg and not any(text, POS) then
            if not in_list(pol.avoid_factions, name) then table.insert(pol.avoid_factions, name) end
            res.reply = "明白，" .. name .. " 的人我们不碰，他们来了我也不还手。"
        else
            for i = #pol.avoid_factions, 1, -1 do
                if pol.avoid_factions[i] == name then table.remove(pol.avoid_factions, i) end
            end
            res.reply = "好，" .. name .. " 不再特殊对待。"
        end
        return res
    end
    return nil
end

------------------------------------------------------------------------
-- 入口
------------------------------------------------------------------------
local SUB_ROLES = { subordinate = true, own_station = true, governor = true }

------------------------------------------------------------------------
-- English support: normalize common English commands to the existing rules,
-- then render the response in the language used by the current conversation.
------------------------------------------------------------------------
local function offline_language(req, state, text)
    local requested = s(req.language or req.locale or req.lang):lower()
    local key = s(tbl(req.npc).id)
    state.__language = state.__language or {}
    if requested:match("^en") or requested:find("english", 1, true) then
        state.__language[key] = "en"
        return "en"
    end
    if requested:match("^zh") or requested:find("chinese", 1, true) then
        state.__language[key] = "zh"
        return "zh"
    end
    if text ~= "" then
        if not text:find("[\224-\239]") and text:find("%a") then
            state.__language[key] = "en"
            return "en"
        end
        if text:find("[\224-\239]") then
            state.__language[key] = "zh"
            return "zh"
        end
    end
    return state.__language[key] or "zh"
end

local function english_command(text)
    local low = text:lower():gsub("^%s+", ""):gsub("%s+$", "")
    local EN_NUMBERS = {
        one = "1", two = "2", three = "3", four = "4", five = "5", six = "6",
        seven = "7", eight = "8", nine = "9", ten = "10", eleven = "11", twelve = "12",
    }
    local function count_value(value)
        return value and (value:match("^%d+$") or EN_NUMBERS[value])
    end
    local exact = {
        ["help"] = "帮助", ["what can you do"] = "帮助", ["commands"] = "帮助",
        ["show commands"] = "帮助", ["show me the commands"] = "帮助", ["list your orders"] = "帮助",
        ["report"] = "汇报情况", ["status"] = "汇报情况", ["status report"] = "汇报情况",
        ["report status"] = "汇报情况", ["how are things"] = "汇报情况", ["give me a report"] = "汇报情况",
        ["follow me"] = "跟着我", ["come with me"] = "跟着我", ["stay close"] = "跟着我",
        ["attack"] = "攻击", ["counterattack"] = "反击", ["return fire"] = "反击", ["engage the attacker"] = "反击",
        ["retreat"] = "撤退停靠", ["fall back"] = "撤退停靠", ["pull back"] = "撤退停靠", ["dock"] = "停靠",
        ["hold position"] = "待命", ["wait here"] = "待命", ["stand by"] = "待命", ["stay put"] = "待命",
        ["resume work"] = "恢复工作", ["resume your assignment"] = "恢复工作", ["get back to work"] = "恢复工作",
        ["goodbye"] = "再见", ["bye"] = "bye", ["end call"] = "再见", ["cancel"] = "取消", ["never mind"] = "算了",
        ["confirm"] = "确认", ["execute"] = "执行", ["approve the plan"] = "执行",
        ["what are my rules"] = "有哪些规矩", ["show my rules"] = "有哪些规矩", ["list my rules"] = "有哪些规矩",
        ["what did you do"] = "最近做了什么", ["recent work"] = "最近做了什么",
        ["what blueprints am i missing"] = "缺哪些蓝图", ["missing blueprints"] = "缺哪些蓝图",
        ["show my blueprints"] = "我有哪些蓝图", ["what blueprints do i own"] = "我有哪些蓝图",
        ["where are my ships"] = "我的船都在哪", ["where are all my ships"] = "我的船都在哪",
        ["which ships are idle"] = "哪些船闲着", ["what ships are idle"] = "哪些船闲着",
        ["which ships are damaged"] = "哪些船受损", ["what ships are damaged"] = "哪些船受损",
        ["what jobs do you have"] = "有什么活儿给我干吗", ["any jobs for me"] = "有什么活儿给我干吗",
        ["any news"] = "最近有什么消息", ["recent news"] = "最近有什么消息",
        ["what do you sell"] = "你们卖什么", ["what goods do you sell"] = "你们卖什么",
        ["improve relations"] = "想改善一下我们的关系", ["let's make peace"] = "我们谈谈停火吧",
        ["hire you"] = "雇你护航", ["stop automatic management"] = "我自己来管",
        ["let me manage things"] = "我自己来管", ["turn off auto execution"] = "我自己来管",
        ["resume automatic management"] = "恢复自动", ["turn automatic execution back on"] = "恢复自动",
        ["what is the market price"] = "查一下行情",
        ["check the market"] = "查一下行情", ["market prices"] = "查一下行情",
        ["stop all routes"] = "停止长期路线", ["disband fleet"] = "解散舰队",
        ["what are you selling"] = "你们卖什么", ["what do you have for sale"] = "你们卖什么",
        ["call a meeting"] = "开个会", ["hold a meeting"] = "开个会", ["dismiss the meeting"] = "散会",
        ["end the meeting"] = "散会", ["forget all rules"] = "清空规矩",
    }
    if exact[low] then return exact[low] end

    local old_name, new_name = text:match("^[Rr]ename%s+(.+)%s+[Tt]o%s+(.+)$")
    if old_name and new_name then return "把" .. old_name .. "改名为" .. new_name end

    local amount = low:match("^transfer%s+([%d,]+)%s+to%s+(.+)$")
    if amount then
        local station = low:match("^transfer%s+[%d,]+%s+to%s+(.+)$")
        return "给" .. station .. "拨款 " .. amount .. " Cr"
    end

    local raw_number, purpose = low:match("^buy%s+(%w+)%s+(.+)$")
    if not raw_number then raw_number, purpose = low:match("^build%s+(%w+)%s+(.+)$") end
    if not raw_number then raw_number, purpose = low:match("^order%s+(%w+)%s+(.+)$") end
    local number = count_value(raw_number)
    if number then
        local ship_word = purpose:find("trader", 1, true) and "货船"
            or purpose:find("merchant", 1, true) and "货船"
            or purpose:find("freighter", 1, true) and "货船"
            or purpose:find("miner", 1, true) and "矿船"
            or purpose:find("warship", 1, true) and "战舰"
            or purpose:find("fighter", 1, true) and "战舰"
            or purpose:find("ship", 1, true) and "船"
        if ship_word then return "买 " .. number .. " 艘" .. ship_word end
    end
    local buy_type = low:match("^buy%s+(.+)$") or low:match("^order%s+(.+)$")
    if buy_type then
        local ship_word = buy_type:find("trader", 1, true) and "货船"
            or buy_type:find("freighter", 1, true) and "货船"
            or buy_type:find("merchant", 1, true) and "货船"
            or buy_type:find("miner", 1, true) and "矿船"
            or buy_type:find("warship", 1, true) and "战舰"
            or buy_type:find("fighter", 1, true) and "战舰"
            or buy_type:find("ship", 1, true) and "船"
        if ship_word then return "买 " .. ship_word end
    end

    local raw_count = low:match("^send%s+(%w+)%s+traders?%s+to%s+(.+)$")
        or low:match("^send%s+(%w+)%s+freighters?%s+to%s+(.+)$")
    local count = count_value(raw_count)
    local destination
    if count then
        destination = low:match("^send%s+%w+%s+traders?%s+to%s+(.+)$")
            or low:match("^send%s+%w+%s+freighters?%s+to%s+(.+)$")
        destination = destination:gsub("%s+to trade$", ""):gsub("%s+for trade$", "")
            :gsub("%s+and trade$", ""):gsub("%s+trading$", "")
        return "派 " .. count .. " 艘货船去 " .. destination .. " 贸易"
    end
    raw_count = low:match("^send%s+(%w+)%s+miners?%s+to%s+(.+)$")
    count = count_value(raw_count)
    if count then
        destination = low:match("^send%s+%w+%s+miners?%s+to%s+(.+)$")
        destination = destination:gsub("%s+to mine$", ""):gsub("%s+mining$", ""):gsub("%s+to mine in$", "")
        return "派 " .. count .. " 艘矿船去 " .. destination .. " 采矿"
    end
    raw_count = low:match("^send%s+(%w+)%s+warships?%s+to%s+patrol%s+(.+)$")
        or low:match("^dispatch%s+(%w+)%s+warships?%s+to%s+patrol%s+(.+)$")
    count = count_value(raw_count)
    if count then
        destination = low:match("^send%s+%w+%s+warships?%s+to%s+patrol%s+(.+)$")
            or low:match("^dispatch%s+%w+%s+warships?%s+to%s+patrol%s+(.+)$")
        return "派 " .. count .. " 艘战舰去 " .. destination .. " 巡逻"
    end
    raw_count = low:match("^send%s+(%w+)%s+warships?%s+to%s+escort%s+(.+)$")
        or low:match("^send%s+(%w+)%s+warships?%s+to%s+protect%s+(.+)$")
    count = count_value(raw_count)
    if count then
        destination = low:match("^send%s+%w+%s+warships?%s+to%s+escort%s+(.+)$")
            or low:match("^send%s+%w+%s+warships?%s+to%s+protect%s+(.+)$")
        return "派 " .. count .. " 艘战舰护送 " .. destination
    end

    local target = low:match("^go%s+to%s+(.+)$") or low:match("^travel%s+to%s+(.+)$")
        or low:match("^fly%s+to%s+(.+)$") or low:match("^head%s+to%s+(.+)$")
    if target then return "去 " .. target end
    target = low:match("^send%s+idle%s+traders?%s+to%s+(.+)%s+to%s+trade$")
    if target then return "闲着的货船去 " .. target .. " 贸易" end
    target = low:match("^send%s+damaged%s+ships?%s+for%s+repairs?$")
    if target then return "受损的船去修理" end
    if low:match("^repair%s+damaged%s+ships?$") then return "受损的船去修理" end
    local station_target = low:match("^assign%s+a%s+manager%s+to%s+(.+)$")
    if station_target then return "给" .. station_target .. "派经理拨款" end
    if low:match("^assign%s+a%s+manager$") then return "给本站派经理拨款" end
    raw_count = low:match("^assign%s+(%w+)%s+freighters?%s+to%s+(.+)$")
        or low:match("^assign%s+(%w+)%s+traders?%s+to%s+(.+)$")
    count = count_value(raw_count)
    if count then
        destination = low:match("^assign%s+%w+%s+freighters?%s+to%s+(.+)$")
            or low:match("^assign%s+%w+%s+traders?%s+to%s+(.+)$")
        return "派 " .. count .. " 艘货船编入 " .. destination
    end
    raw_count = low:match("^assign%s+(%w+)%s+miners?%s+to%s+(.+)$")
    count = count_value(raw_count)
    if count then
        destination = low:match("^assign%s+%w+%s+miners?%s+to%s+(.+)$")
        return "派 " .. count .. " 艘矿船编入 " .. destination
    end
    local damaged = low:match("^repair%s+(.+)$") or low:match("^fix%s+(.+)$")
    if damaged and damaged ~= "damaged ships" and damaged ~= "damaged ship" then
        return "让 " .. damaged .. " 去修理"
    end
    local refit = low:match("^refit%s+(.+)$") or low:match("^upgrade%s+(.+)$")
    if refit then return "让 " .. refit .. " 去改装" end
    target = low:match("^clear%s+(.+)$") or low:match("^secure%s+(.+)$")
    if target then return "清剿 " .. target end
    local faction = low:match("^defeat%s+(.+)$") or low:match("^crush%s+(.+)$")
    if faction then return "打垮 " .. faction end
    target = low:match("^scout%s+for%s+(.+)$") or low:match("^find%s+the%s+(.+)%s+faction$")
    if target then return "派侦察船去找 " .. target end
    local assignment = low:match("^assign%s+(.+)%s+to%s+(.+)$")
    if assignment then
        local ship = low:match("^assign%s+(.+)%s+to%s+")
        destination = low:match("^assign%s+.+%s+to%s+(.+)$")
        return ship .. "编入" .. destination
    end

    local plan = low:match("^run%s+route%s+#?(%d+)$") or low:match("^run%s+option%s+#?(%d+)$")
    if plan then return "就跑第 " .. plan .. " 条" end
    plan = low:match("^stop%s+plan%s+#?(%d+)$")
    if plan then return "停止计划 #" .. plan end
    plan = low:match("^reinforce%s+plan%s+#?(%d+)$")
    if plan then return "增援计划 #" .. plan end
    plan = low:match("^disband%s+fleet%s+#?(%d+)$")
    if plan then return "解散舰队 #" .. plan end
    plan = low:match("^stop%s+campaign%s+#?(%d+)$")
    if plan then return "停止计划 #" .. plan end
    plan = low:match("^reinforce%s+campaign%s+#?(%d+)$") or low:match("^reinforce%s+#?(%d+)$")
    if plan then return "增援计划 #" .. plan end

    local ware = low:match("^check%s+prices?%s+for%s+(.+)$")
        or low:match("^check%s+market%s+prices?%s+for%s+(.+)$")
        or low:match("^check%s+(.-)%s+prices?$")
        or low:match("^find%s+the%s+best%s+price%s+for%s+(.+)$")
        or low:match("^where%s+can%s+i%s+buy%s+(.+)$")
        or low:match("^market%s+price%s+for%s+(.+)$")
        or low:match("^where%s+can%s+i%s+sell%s+(.+)$")
    if ware then return "查一下 " .. ware .. " 的行情" end
    if low:find("market", 1, true) or low:find("price", 1, true) or low:find("trade route", 1, true) then
        return "查一下行情"
    end
    if low:find("news", 1, true) or low:find("rumor", 1, true) then return "最近有什么消息" end
    if low:find("sell", 1, true) or low:find("for sale", 1, true) then return "你们卖什么" end
    if low:find("expensive", 1, true) or low:find("too much", 1, true) or low:find("cheaper", 1, true) then return "太贵了，便宜点" end
    if low:find("thank", 1, true) or low:find("great job", 1, true) then return "谢谢" end
    if low:find("hand over", 1, true) or low:find("give me your cargo", 1, true)
        or low:find("or else", 1, true) then return "交出货物" end
    if low:find("license", 1, true) or low:find("licence", 1, true) then
        if low:find("police", 1, true) then return "警察许可证" end
        if low:find("trade", 1, true) then return "贸易许可证" end
        return "你们有什么许可证"
    end
    if low:find("blueprint", 1, true) and (low:find("buy", 1, true) or low:find("purchase", 1, true)) then
        return text
    end
    if low:find("scout", 1, true) or low:find("explore", 1, true) then return "派侦察船去找" end
    if low:find("capture", 1, true) or low:find("board", 1, true) then
        local id = low:match("#?(%d+)")
        local target_name = low:match("^capture%s+(.+)$") or low:match("^board%s+(.+)$")
        return id and ("夺下 " .. id) or (target_name and ("夺船 " .. target_name) or "夺船")
    end
    target = low:match("^mine%s+in%s+(.+)$") or low:match("^mine%s+(.+)$")
    if target then return "派矿船去 " .. target .. " 采矿" end
    target = low:match("^patrol%s+in%s+(.+)$") or low:match("^patrol%s+(.+)$")
    if target then return "派战舰去 " .. target .. " 巡逻" end
    target = low:match("^trade%s+in%s+(.+)$")
    if target then return "派货船去 " .. target .. " 贸易" end
    if low:find("mine", 1, true) then return "派矿船去采矿" end
    if low:find("patrol", 1, true) then return "派战舰去巡逻" end
    if low:find("attack", 1, true) or low:find("kill", 1, true) then return "攻击" end
    if low:find("trade", 1, true) and low:find("ship", 1, true) then return "派货船去贸易" end
    if low:find("repair", 1, true) then return "受损的船去修理" end
    if low:find("mission", 1, true) or low:find("job", 1, true) then return "有什么活儿给我干吗" end
    if low:find("peace", 1, true) then return "我们谈谈停火吧" end
    if low:find("relation", 1, true) then return "想改善一下我们的关系" end
    if low:find("license", 1, true) or low:find("licence", 1, true) then return "你们有什么许可证" end
    if low:find("hire", 1, true) and low:find("escort", 1, true) then return "雇你护航" end
    if low:find("keep at least", 1, true) then
        amount = low:match("keep at least%s+([%d,]+)")
        if amount then return "底线 " .. amount .. " Cr" end
    end
    if low:find("ask me", 1, true) and (low:find("over", 1, true) or low:find("above", 1, true)) then
        amount = low:match("([%d,]+)")
        if amount then return "超过 " .. amount .. " Cr 报批" end
    end
    if low:find("decide", 1, true) and low:find("under", 1, true) then
        amount = low:match("([%d,]+)")
        if amount then return amount .. " Cr 以下自己决定" end
    end
    if (low:find("never", 1, true) or low:find("don't", 1, true) or low:find("do not", 1, true))
        and low:find("build", 1, true) then return "以后不要建站" end
    if (low:find("never", 1, true) or low:find("don't", 1, true) or low:find("do not", 1, true))
        and low:find("buy", 1, true) and low:find("ship", 1, true) then return "以后不要买船" end
    if low:find("never send ships to", 1, true) or low:find("don't send ships to", 1, true)
        or low:find("do not send ships to", 1, true) then
        target = low:match("ships to%s+(.+)$")
        if target then return "以后不要往 " .. target .. " 派船" end
    end
    return text
end

local EN_ORDER = {
    follow = "Follow me", attack = "Attack", dock = "Retreat and dock", hold = "Hold position",
    ["goto"] = "Travel to the requested sector", resume = "Resume your previous assignment",
}

english_item = function(it, req)
    local names = {}
    for _, id in ipairs(seq(it.ships or it.boarders)) do names[#names + 1] = name_of(id, fleet_list(req)) end
    local ships = #names > 0 and table.concat(names, ", ") or "the selected ships"
    local sector = s(it.sector)
    local tasks = {
        trade = "trade in " .. sector, mine = "mine in " .. sector, patrol = "patrol " .. sector,
        ["goto"] = "travel to " .. sector, follow = "follow you", dock = "dock nearby",
        hold = "hold position", resume = "resume their previous assignment",
        repair = "go for repairs", refit = "refit at a shipyard",
        station_trade = "trade for " .. name_of(it.station, station_list(req)),
        station_mine = "mine for " .. name_of(it.station, station_list(req)),
        scout = "scout the area",
    }
    if it.kind == "assign" then return ships .. " will " .. (tasks[it.task] or s(it.task)) .. "." end
    if it.kind == "buy" then
        local yards = seq(own(req).yards)
        local yard = yards[num(it.yard) or 0]
        local grade = ({ low = "low-cost", medium = "standard", high = "high-end" })[s(it.grade)] or "standard"
        return "Order " .. s(it.count) .. " " .. s(it.name) .. " (" .. grade .. " loadout) at "
            .. (yard and s(yard.name) or "the selected shipyard") .. "."
    end
    if it.kind == "staff" then return "Assign a manager to " .. name_of(it.station, station_list(req)) .. " and provide operating funds if needed." end
    if it.kind == "campaign" then
        local goal = s(it.goal) == "war" and ("Defeat " .. s(it.factionname or it.faction) .. " in ") or "Clear "
        return goal .. table.concat(seq(it.sectors), ", ") .. " with " .. #seq(it.ships) .. " warships"
            .. (it.targets == "all" and ", including stations" or "") .. "."
    end
    if it.kind == "campaign_stop" then return "Stop campaign #" .. s(it.campaign) .. "." end
    if it.kind == "campaign_add" then return "Reinforce campaign #" .. s(it.campaign) .. " with " .. ships .. "." end
    if it.kind == "fleet" then
        local leader = it.leader == "player" and "your ship" or name_of(it.leader, fleet_list(req))
        if leader == s(it.leader) then leader = name_of(it.leader, station_list(req)) end
        local role = ({ escort = "escort", attack = "attack", intercept = "intercept" })[s(it.role)] or "escort"
        return "Form " .. role .. " fleet " .. s(it.name) .. " with " .. ships .. " under " .. leader .. "."
    end
    if it.kind == "fleet_disband" then return "Disband fleet #" .. s(it.fleet) .. "." end
    if it.kind == "trade_run" then
        return name_of(it.ship, fleet_list(req)) .. " will buy " .. s(it.warename or it.ware) .. " at "
            .. s(it.buy_at) .. " and sell it at " .. s(it.sell_at) .. " (" .. money(it.amount) .. " units)."
    end
    if it.kind == "blueprint" then return "Purchase module blueprints: " .. table.concat(seq(it.names or it.wares), ", ") .. "." end
    if it.kind == "rename" then
        local target = name_of(it.target, fleet_list(req))
        if target == s(it.target) then target = name_of(it.target, station_list(req)) end
        return "Rename " .. target .. " to “" .. s(it.name) .. "”."
    end
    if it.kind == "fund" then
        local account = s(it.part) == "build" and "construction" or "operating"
        return "Transfer " .. money(it.amount) .. " Cr to the " .. account .. " account of "
            .. name_of(it.station, station_list(req)) .. "."
    end
    if it.kind == "route_stop" then
        return s(it.shipid) == "" and "Stop all long-term trade routes." or "Stop the long-term trade route for the selected ship."
    end
    if it.kind == "commander" then
        local who = s(it.commander)
        if who == "" then return "Remove " .. name_of(it.ship, fleet_list(req)) .. " from its current commander." end
        if who == "player" then return "Assign " .. name_of(it.ship, fleet_list(req)) .. " directly to you." end
        local commander = name_of(who, fleet_list(req))
        if commander == who then commander = name_of(who, station_list(req)) end
        return "Assign " .. name_of(it.ship, fleet_list(req)) .. " to " .. commander .. "."
    end
    if it.kind == "capture" then
        local escorts = {}
        for _, id in ipairs(seq(it.escorts)) do escorts[#escorts + 1] = name_of(id, fleet_list(req)) end
        return "Board and capture " .. s(it.target) .. " with " .. ships
            .. (#escorts > 0 and ("; escort cover: " .. table.concat(escorts, ", ")) or "") .. "."
    end
    if it.kind == "expand" then
        return "Expand " .. name_of(it.station, station_list(req)) .. " with " .. s(it.count or 1)
            .. " production module(s): " .. s(it.name or it.module) .. "."
    end
    if it.kind == "station" then
        return "Build a station in " .. s(it.sector) .. " with " .. s(it.count or 1)
            .. " production module(s): " .. s(it.name or it.module) .. "."
    end
    return s(it.kind)
end

local function english_suggestions(req, result)
    local role = s(tbl(req.npc).role)
    local event = tbl(req.event)
    local kind = s(event.kind)
    if kind == "own_ship_attacked" then return { "Counterattack", "Retreat and dock", "Follow me" } end
    if kind == "market_data" then
        local out = {}
        for i = 1, math.min(3, #O.market_routes(event, 3)) do out[#out + 1] = "Run route " .. i end
        return out
    end
    if kind == "ships_built" then return { "Report status", "Trade with idle freighters" } end
    if kind == "station_built" then return { "Assign 2 freighters", "Report status" } end
    if kind == "campaign_losses" or kind == "campaign_stalled" then
        return { "Reinforce campaign #" .. s(event.id), "Stop campaign #" .. s(event.id) }
    end
    if kind == "ops_report" then
        local out, seen = {}, {}
        for _, issue in ipairs(seq(event.issues)) do
            local suggestion
            if issue.kind == "no_manager" or issue.kind == "low_funds" then
                suggestion = "Assign a manager to " .. s(event.name)
            elseif issue.kind == "short_wares" then
                suggestion = "Assign 2 freighters to " .. s(event.name)
            elseif issue.kind == "ship_damaged" or issue.kind == "station_damaged" then
                suggestion = "Repair damaged assets"
            elseif issue.kind == "idle" then
                suggestion = "Assign idle ships to work"
            end
            if suggestion and not seen[suggestion] and #out < 3 then
                out[#out + 1], seen[suggestion] = suggestion, true
            end
        end
        out[#out + 1] = "Ignore for now"
        return out
    end
    if kind ~= "" then return {} end
    local clean = {}
    for _, suggestion in ipairs(seq(tbl(result).suggest)) do
        if not s(suggestion):find("[\224-\239][\128-\191][\128-\191]") then
            clean[#clean + 1] = s(suggestion)
        end
    end
    if #clean > 0 then return clean end
    if role == "governor" then return { "Report status", "Trade with idle freighters", "Repair damaged ships", "Help" } end
    if role == "own_station" then return { "Report status", "Assign a manager", "Assign 2 freighters", "Help" } end
    if role == "station" then return { "Any jobs for me?", "Any news?", "Improve relations", "What do you sell?" } end
    if role == "ship_captain" then return { "Any jobs for me?", "Any news?", "Hire you for escort", "What do you sell?" } end
    return { "Report status", "Follow me", "Repair damaged ships", "Help" }
end

local function english_status(req)
    local ships, idle, damaged = fleet_list(req), 0, 0
    for _, f in ipairs(ships) do
        if ship_is_idle(f) then idle = idle + 1 end
        if (num(f.hull) or 100) < 90 then damaged = damaged + 1 end
    end
    local stations = station_list(req)
    local text = "Fleet status: " .. #ships .. " ships, " .. idle .. " idle, " .. damaged .. " damaged; "
        .. #stations .. " stations."
    if #stations > 0 then
        local descriptions = {}
        for i = 1, math.min(5, #stations) do
            local station = stations[i]
            local desc = s(station.name)
            if s(station.manager) == "" then desc = desc .. " (no manager)" end
            local problems = station_ware_problems(station)
            if #problems > 0 then
                local issue = problems[1]
                if issue.full then
                    desc = desc .. ": " .. s(issue.name) .. " stock is nearly full"
                elseif issue.hours then
                    desc = desc .. ": " .. s(issue.name) .. " will run out in about "
                        .. math.floor(issue.hours * 10 + 0.5) / 10 .. " hours"
                else
                    desc = desc .. ": " .. s(issue.name) .. " is critically low"
                end
            end
            if (num(station.pwait) or 0) > 0 then desc = desc .. "; " .. math.floor(num(station.pwait)) .. " module(s) idle for lack of resources" end
            if (num(station.pfull) or 0) > 0 then desc = desc .. "; " .. math.floor(num(station.pfull)) .. " module(s) idle because storage is full" end
            descriptions[#descriptions + 1] = desc
        end
        text = text .. " Stations: " .. table.concat(descriptions, "; ") .. "."
    end
    local current = {}
    for _, campaign in ipairs(campaigns(req)) do
        current[#current + 1] = "#" .. s(campaign.id) .. " in " .. s(campaign.sector)
    end
    if #current > 0 then text = text .. " Active campaigns: " .. table.concat(current, ", ") .. "." end
    local building = seq(own(req).building)
    if #building > 0 then text = text .. " Under construction: " .. table.concat(building, ", ") .. "." end
    return text
end

local EN_HELP = "Offline mode commands:\n"
    .. "• Queries: ask where your ships are, which are idle or damaged, how many you own, what blueprints you have or lack, blueprint prices, active routes, and current missions.\n"
    .. "• Captain orders: follow me, attack the ship attacking you, retreat and dock, hold position, travel to a sector, resume work, or send damaged ships for repairs/refit.\n"
    .. "• Dispatch: send freighters to trade, miners to a sector with matching resources, warships to patrol, or ships to scout a faction, escort, or capture a target. Include a ship name, sector, or number when useful.\n"
    .. "• Plans: buy ships and deployables, refit, form/disband fleets, clear sectors, defeat a faction, reinforce/stop a campaign, assign managers, fund stations, and assign ships to stations.\n"
    .. "• Market: check prices, compare profitable routes, then run a numbered route. Victor can remember standing rules, report recent work, and call briefings with managers/captains.\n"
    .. "• NPCs: ask for work, news, or goods; request delivery/escort missions; negotiate relations, ceasefires, or eligible licenses; haggle, praise, or threaten. Hostiles may demand payment or react to threats.\n"
    .. "Plans must be confirmed in the panel before execution. Station construction/expansion, cargo transfers, crew transfers, ship sales, advanced station configuration, and long-term route setup require online mode.\n"
    .. "Examples: “Send 3 freighters to Argon Prime to trade”, “Repair my damaged warships”, “Stop campaign #2”, “Transfer 500,000 to Battery Two”, “Run route 1”. Replace the example names and numbers with your own.\n"
    .. "Use /aimode to change modes. Press Ctrl+Shift+C to toggle the comms panel, or right-click a ship/station and choose AI Comms."

local function english_note(note)
    note = s(note)
    local names = note:match("^(.-) 不是.-，没算进去$")
    if names then
        local purpose = note:match("不是(.-)，没算进去$") or "eligible ships"
        local words = { ["货船"] = "traders", ["矿船"] = "miners", ["战舰"] = "warships",
            ["建造船"] = "construction ships", ["合适的船"] = "suitable ships" }
        return names .. " are not " .. (words[purpose] or "eligible ships") .. " and were excluded."
    end
    local count = note:match("只有%s*(%d+)%s*艘战舰")
    if count then return "Only " .. count .. " warship(s) are available; that may not be enough." end
    count = note:match("只有%s*(%d+)%s*艘")
    if count then return "Only " .. count .. " suitable ship(s) are available." end
    local credits = note:match("账上的钱可能不够（([%d,]+) Cr）")
    if credits then return "Available credits may be insufficient (balance: " .. credits .. " Cr)." end
    local faction = note:match("^(.-) 不是敌对势力")
    if faction then return faction .. " is not hostile; attacking may damage relations." end
    local sector, wares = note:match("^(.-) 没有 (.-) 能采的矿$")
    if not wares then wares = note:match("^附近找不到 (.-) 能采的矿$") end
    if wares then return (sector and (sector .. " has no suitable deposits of ") or "No suitable deposits of ") .. wares .. "." end
    sector = note:match("没说星区，就在 (.-) 一带")
    if sector then return "No sector was specified; using the area around " .. sector .. "." end
    if note:find("需要许可证", 1, true) then return "A licence is required for that purchase." end
    if note:find("一次最多", 1, true) then return "Too many items in one request; the extras were skipped." end
    if note:find("货舱里没有", 1, true) then return "That ware is not in the cargo hold." end
    if note:find("一份计划只能", 1, true) then return "Only one such item is allowed per plan." end
    if note:find("空间站不能", 1, true) then return "A station cannot do that." end
    if note:find("没有选中目标", 1, true) then return "No target is selected." end
    if note:find("不能攻击自己人", 1, true) then return "Cannot attack friendly ships." end
    if note:find("交易：", 1, true) then return "Trade: the offer was adjusted. Review the plan." end
    if note:find("还在施工", 1, true) then return "That station is still under construction." end
    if note:find("禁区", 1, true) then return "That sector is a commander-designated no-go area." end
    if note:find("这些船刚安排过", 1, true) then return "Those ships were just assigned; wait for the results." end
    if note:find("刚做过", 1, true) then return "That was just done; wait for the results." end
    if note:find("刚开工", 1, true) then return "That project just started; wait for it to finish." end
    return "Some requested ships or destinations could not be used; review the plan before execution."
end

local EN_DIALOGUE = {
    smalltalk = {
        friendly = { "Doing well, thanks. The lanes have been fairly calm lately. How about you?",
                     "Business is good, and it's even better hearing from an old friend.",
                     "Same old routine: busy, but nothing I can't handle. We should share a drink sometime.",
                     "Can't complain today. I just closed a profitable deal." },
        neutral = { "Doing all right. Nothing out of the ordinary.",
                    "Busy with work, but everything's running as expected.",
                    "Still in one piece, and the ship is too. I'll call that a good day.",
                    "Not much to report. What did you need?" },
        hostile = { "That's none of your concern.", "Save the small talk. We aren't friends.",
                    "I don't feel like chatting with you. Get to the point.",
                    "Don't pretend you care about me." },
    },
    jokes = {
        captain = { "A freighter said it was idle. The station manager gave it three trade routes, and it hasn't spoken since.",
                    "Why don't pilots get lost? They can always file a report with their commander. I've been saving that one.",
                    "I asked the nav computer when it gets a break. It said, “When you give me a route without a gate.”" },
        station = { "The warehouse told production to stop asking for supplies. Production said, “Sell the goods first, then.”",
                    "A station manager's favorite story? Full orders, steady stock, and enough money in the account. Pure science fiction.",
                    "Why are stations never late? They don't have anywhere to go." },
        governor = { "I made a rule not to argue with the boss. Turns out that's the hardest rule to follow.",
                     "What's a governor's worst enemy? Not a Xenon fleet—the words “one little favor.”",
                     "I asked the ledger how it was doing. It said, “Don't ask. The boss wants another transfer.”" },
    },
    praise = {
        captain = { "Thanks, commander. The crew will be glad to hear that. I'll keep the ship ready.",
                    "Appreciate it. The job's done, and we'll stay sharp.",
                    "Glad you're pleased. I'll get back to my post." },
        station = { "Thank you. The crew will appreciate hearing that. I'll keep watching production.",
                    "That's kind of you. I'll keep the station running smoothly.",
                    "Much appreciated. The ledgers and stock levels are still under control." },
        governor = { "I'll take the compliment. A bonus would be nice too—kidding, boss.",
                     "Finally, someone noticed. All right, back to work.",
                     "Flattery accepted. Now, let's get back to the real problems." },
    },
}

local function english_response(req, result, original, state)
    local actions = seq(result.actions)
    local role = s(tbl(req.npc).role)
    local event = tbl(req.event)
    local kind = s(event.kind)
    if s(result.reply) == "（巡视完毕）" then return "Patrol complete." end
    if s(result.reply) == "（巡视完毕，一切正常）" then return "Patrol complete; all normal." end
    if type(req.meeting) == "table" then
        local lines = { "Victor: Everyone’s here. Let’s get to the important issues." }
        local count = 0
        for _, station in ipairs(station_list(req)) do
            if count >= 2 then break end
            local problems = station_ware_problems(station)
            if #problems > 0 then
                count = count + 1
                local issue = problems[1]
                local status = issue.full and (s(issue.name) .. " stock is nearly full")
                    or (issue.hours and (s(issue.name) .. " will run out in about "
                        .. math.floor(issue.hours * 10 + 0.5) / 10 .. " hours")
                        or (s(issue.name) .. " is critically low"))
                lines[#lines + 1] = (s(station.manager) ~= "" and s(station.manager) or "Manager")
                    .. ": " .. s(station.name) .. " needs attention: " .. status .. ". I’m keeping an eye on it."
            end
        end
        if count == 0 then lines[#lines + 1] = "Manager: All stations are operating normally." end
        lines[#lines + 1] = "Victor: Handle the assignments we discussed. Meeting adjourned."
        return table.concat(lines, " ")
    end
    if kind == "own_ship_attacked" then
        result.suggest = { "Counterattack", "Retreat and dock", "Follow me" }
        return "We’re under attack in " .. (s(event.sector) ~= "" and s(event.sector) or "an unknown sector")
            .. " by " .. (s(event.attacker) ~= "" and s(event.attacker) or "an unknown attacker")
            .. ". What are your orders?"
    elseif kind == "market_data" then
        local routes = O.market_routes(event, 3)
        if #routes == 0 then return "Market check complete, but I found no profitable trade routes." end
        local parts = {}
        for i, route in ipairs(routes) do
            parts[#parts + 1] = i .. ". Buy " .. s(route.wname) .. " at " .. s(route.buy.station)
                .. " for " .. money(route.buy.price) .. " Cr; sell at " .. s(route.sell.station)
                .. " for " .. money(route.sell.price) .. " Cr (estimated profit " .. money(route.profit) .. " Cr)."
        end
        result.suggest = {}
        for i = 1, #routes do result.suggest[i] = "Run route " .. i end
        return "Best routes: " .. table.concat(parts, " ")
    elseif kind == "ships_built" then
        result.suggest = { "Report status", "Trade with idle freighters" }
        return "New ships completed: " .. s(event.names) .. ". Would you like me to assign them?"
    elseif kind == "station_built" then
        result.suggest = { "Assign 2 freighters", "Report status" }
        return (yes(event.expand) and "Station expansion complete: " or "New station completed: ") .. s(event.names) .. "."
    elseif kind == "ops_report" then
        local issues = {}
        for _, issue in ipairs(seq(event.issues)) do
            local label = ({
                no_manager = "no manager", low_funds = "low operating funds",
                short_wares = "low on supplies", station_damaged = "station damaged",
                ship_damaged = "ship damaged", idle = "idle ship",
            })[s(issue.kind)] or s(issue.kind)
            if issue.kind == "low_funds" then
                label = label .. " (" .. money(issue.money) .. " / " .. money(issue.need) .. " Cr)"
            elseif issue.kind == "short_wares" then
                local wares = {}
                for _, ware in ipairs(seq(issue.wares)) do wares[#wares + 1] = s(ware) end
                if #wares > 0 then label = label .. ": " .. table.concat(wares, ", ") end
            elseif issue.kind == "ship_damaged" or issue.kind == "station_damaged" then
                label = label .. " (" .. math.floor(num(issue.hull) or 0) .. "% hull)"
            end
            issues[#issues + 1] = label .. (s(issue.name) ~= "" and (": " .. s(issue.name)) or "")
        end
        return (#issues > 0 and table.concat(issues, "; ") or "No new issues reported") .. "."
    elseif kind:sub(1, 9) == "campaign_" then
        local summaries = {
            campaign_stage = "Campaign #" .. s(event.id) .. " cleared " .. s(event.cleared) .. " and is moving to " .. s(event.sector) .. ".",
            campaign_done = "Campaign #" .. s(event.id) .. " completed.",
            campaign_failed = "Campaign #" .. s(event.id) .. " failed in " .. s(event.sector) .. ".",
            campaign_losses = "Campaign #" .. s(event.id) .. " has suffered heavy losses; " .. s(event.fleet)
                .. " ships remain. Reinforce or stop the campaign?",
            campaign_stalled = "Campaign #" .. s(event.id) .. " is stalled in " .. s(event.sector) .. " with "
                .. s(event.left) .. " targets remaining. Reinforce or stop the campaign?",
        }
        if kind == "campaign_losses" or kind == "campaign_stalled" then
            result.suggest = { "Reinforce campaign #" .. s(event.id), "Stop campaign #" .. s(event.id) }
        end
        return summaries[kind] or ("Update for campaign #" .. s(event.id) .. ".")
    elseif kind == "capture_done" then
        if s(event.result) == "success" then return "Capture successful: " .. s(event.names) .. " is now ours." end
        if s(event.result) == "destroyed" then return "Capture failed: " .. s(event.names) .. " was destroyed during the operation." end
        return "Capture failed: " .. s(event.names) .. "."
    elseif kind == "fleet_losses" then
        result.suggest = { "Reinforce fleet #" .. s(event.id), "Report status" }
        return "Fleet #" .. s(event.id) .. " lost " .. s(event.count) .. " ships (" .. s(event.names)
            .. "); " .. s(event.alive) .. " remain. Would you like replacements?"
    elseif kind == "fleet_leader_lost" then
        result.suggest = { "Report status", "Reassign the fleet" }
        return "Fleet #" .. s(event.id) .. " has lost its leader; " .. s(event.alive) .. " ships remain without a commander."
    elseif kind == "scout_found" then
        return "Scout " .. s(event.ship) .. " found territory belonging to " .. s(event.faction) .. ": "
            .. table.concat((function() local x = {}; for _, v in ipairs(seq(event.sectors)) do x[#x + 1] = s(v) end; return x end)(), ", ") .. "."
    elseif kind == "scout_done" then
        local why = ({
            limit = "reached the hop limit of " .. s(event.hops) .. " new sectors",
            exhausted = "found no more gates to unknown sectors",
            lost = "was lost",
        })[s(event.reason)] or "finished its assignment"
        return "Scout " .. s(event.ship) .. " " .. why .. "."
    elseif kind == "plan_executed" then return "Understood. The orders have been issued."
    elseif kind == "plan_cancelled" then return "Understood. The plan has been cancelled."
    elseif kind == "player_paid" then return "Payment received. Our deal is in effect."
    elseif kind == "player_attacked_you" then return "You attacked us. Cease fire immediately!"
    elseif kind == "npc_attacking_player" then return "You can’t escape. Surrender!"
    elseif kind == "player_killed_ally" then return "You killed one of our people. We won’t forget this."
    elseif kind == "player_killed_enemy" then return "Well done. You’ve helped us a great deal."
    elseif kind == "mission_completed" then return "Mission complete. Your reward has been paid. Thank you."
    elseif kind == "mission_failed" then return "You failed to complete the mission on time."
    elseif kind == "player_entered_hostile_space" then return "You have entered our territory. Leave immediately!"
    elseif kind:sub(1, 9) == "governor_" then
        return #actions > 0 and "Governor review complete. Recommended actions are ready." or "Governor review complete; no action was needed."
    elseif kind ~= "" and s(req.type) == "event" then
        return "Event received; no additional details are available."
    end

    if #actions > 0 then
        local messages, plan_items, needs_approval = {}, {}, false
        for _, a in ipairs(actions) do
            if a.type == "order" then
                local order = s(a.order)
                local order_lines = {
                    follow = { "On my way. I'll stay close.", "Copy that—I'll keep pace with your ship.",
                               "Understood. I'll follow and watch your flank.", "Right behind you, commander." },
                    attack = { "Target acquired. Engaging now.", "Copy. Weapons free on the selected target.",
                               "Understood. I'll move in and attack.", "Engaging the target. Stay clear." },
                    dock = { "Understood. I'll break off and dock nearby.", "Pulling out of the fight and heading for a safe dock.",
                             "Copy. I'll find the nearest suitable station." },
                    hold = { "Holding position until you say otherwise.", "Understood. I'll stay right here.",
                             "Standing by. No movement until further orders." },
                    resume = { "Returning to my previous assignment.", "Understood. I'll get back to my regular work.",
                               "Resuming the job I was doing before." },
                }
                if order == "goto" and s(a.sector) ~= "" then
                    messages[#messages + 1] = pick({ "Heading to " .. s(a.sector) .. ".",
                        "Course set for " .. s(a.sector) .. ".", "Understood. I'll make for " .. s(a.sector) .. "." })
                else
                    local variants = order_lines[order]
                    messages[#messages + 1] = variants and pick(variants)
                        or (EN_ORDER[order] or ("Order issued: " .. order .. "."))
                end
            elseif a.type == "plan" then
                needs_approval = needs_approval or yes(a.ask)
                for _, item in ipairs(seq(a.items)) do plan_items[#plan_items + 1] = english_item(item, req) end
            elseif a.type == "market_query" then
                messages[#messages + 1] = pick({ "I'll check nearby prices and come back with the best routes.",
                    "Give me a moment to scan the market. I'll report the most profitable runs.",
                    "Checking the known stations now. I'll send you the strongest trade options." })
            elseif a.type == "end_conversation" then
                return pick({ "Copy that. I'll get back to work—call if you need me.",
                    "Understood. I'll stand down for now. You know where to find me.",
                    "All right, ending the call. I'll be here when you need me." })
            elseif a.type == "meeting" then
                messages[#messages + 1] = "I’ll call the station managers and captains for a briefing."
            elseif a.type == "meeting_end" then
                messages[#messages + 1] = "Meeting adjourned. I’ll make sure the assigned work gets done."
            elseif a.type == "gov_set" then
                if a.auto ~= nil then
                    messages[#messages + 1] = yes(a.auto) and "Automatic management is back on."
                        or "I’ll keep monitoring and make recommendations, but won’t execute them."
                elseif a.reserve ~= nil then
                    messages[#messages + 1] = "Minimum reserve updated to " .. money(a.reserve) .. " Cr."
                else
                    messages[#messages + 1] = "Governor settings updated."
                end
            elseif a.type == "offer_deal" then
                local deal = ({ relation = "Improve relations", ceasefire = "Ceasefire", license = "License",
                    hire = "Escort service" })[s(a.deal)] or s(a.deal)
                if s(a.deal) == "license" and s(a.license_name) ~= "" then deal = deal .. ": " .. s(a.license_name) end
                messages[#messages + 1] = pick({
                    "Offer: " .. deal .. " for " .. money(a.price) .. " Cr. Review it and decide whether to pay.",
                    "Offer: " .. deal .. "—" .. money(a.price) .. " Cr. The panel has the details; pay if you accept.",
                    "Offer: " .. deal .. ", priced at " .. money(a.price) .. " Cr. Take a look before you commit.",
                })
            elseif a.type == "offer_mission" then
                if s(a.kind) == "deliver" then
                    messages[#messages + 1] = pick({
                        "Mission offer: deliver " .. money(a.amount) .. " units of " .. s(a.ware_name or a.ware)
                            .. " for " .. money(a.reward) .. " Cr within " .. s(a.minutes) .. " minutes. Review it in the mission panel.",
                        "Mission offer: we're short on " .. s(a.ware_name or a.ware) .. ". Bring " .. money(a.amount)
                            .. " units within " .. s(a.minutes) .. " minutes and earn " .. money(a.reward) .. " Cr.",
                        "Mission offer: move " .. money(a.amount) .. " units of " .. s(a.ware_name or a.ware)
                            .. " to our station. The bonus is " .. money(a.reward) .. " Cr; deadline: " .. s(a.minutes) .. " minutes.",
                    })
                else
                    messages[#messages + 1] = pick({
                        "Mission offer: eliminate nearby hostiles for " .. money(a.reward) .. " Cr within "
                            .. s(a.minutes) .. " minutes. Review it in the mission panel.",
                        "Mission offer: clear the hostiles near us. The reward is " .. money(a.reward) .. " Cr; "
                            .. s(a.minutes) .. " minutes to finish.",
                        "Mission offer: we need the nearby threat dealt with. Complete it within "
                            .. s(a.minutes) .. " minutes and collect " .. money(a.reward) .. " Cr.",
                    })
                end
            elseif a.type == "demand_payment" then
                messages[#messages + 1] = pick({
                    "They're demanding " .. money(a.amount) .. " Cr. Use the panel to pay or refuse.",
                    "The price to settle this is " .. money(a.amount) .. " Cr. The choice is yours.",
                    "They want " .. money(a.amount) .. " Cr. Check the panel before deciding.",
                })
            elseif a.type == "give_ware" then
                messages[#messages + 1] = "The other captain is handing over " .. money(a.amount) .. " units of " .. s(a.ware_name or a.ware) .. "."
            elseif a.type == "change_relation" then
                local delta = num(a.delta_ui) or 0
                messages[#messages + 1] = delta > 0 and ("Our relations improved by " .. delta .. ".")
                    or (delta < 0 and ("Our relations worsened by " .. math.abs(delta) .. ".") or "Relations are unchanged.")
            elseif a.type == "cease_fire" then
                messages[#messages + 1] = "They have agreed to cease fire."
            elseif a.type == "attack_player" then
                messages[#messages + 1] = "The captain is opening fire on you."
            end
        end
        if #plan_items > 0 then
            local sentence = needs_approval and "Approval required in the panel: " or "Plan ready for review: "
            messages[#messages + 1] = sentence .. table.concat(plan_items, " ")
                .. (needs_approval
                    and pick({ " Approve it in the panel to proceed.", " Review the costs, then approve it in the panel.",
                               " I'll wait for your approval in the panel." })
                    or pick({ " Confirm it in the panel to execute.", " Review it and confirm in the panel when ready.",
                              " Confirm the plan in the panel, and I'll carry it out." }))
        end
        if #messages > 0 then return table.concat(messages, " ") end
    end

    local low = original:lower()
    if s(req.type) == "greet" then
        if role == "governor" then
            return pick({ "Victor here, boss. What needs doing?", "You rang? Make it quick; the ledger won't read itself.",
                          "Victor on the line. What's the trouble this time?", "All right, boss. Give me the short version." })
        end
        if role == "own_station" then
            return pick({ "Station manager here. Everything's standing by—what do you need?",
                          "This is the station desk. Production is being watched; what's the order?",
                          "Manager on duty. The station's ready for your instructions." })
        end
        if role == "subordinate" then
            local status = #fleet_list(req) > 0 and (" " .. english_status(req)) or ""
            return pick({ "Standing by, commander. What's the order?", "Captain reporting in. Point me at the job.",
                          "I'm here, commander. What do you need done?", "Ready when you are. Give me the word." }) .. status
        end
        local faction = s(tbl(req.npc).faction)
        local greetings = {
            argon = { "Argon Federation here. What can I do for you?", "Argon channel open. Go ahead.",
                      "Good to hear from you. What's your business?" },
            boron = { "Greetings, traveler. How may I help?", "A calm current to you. What brings you here?",
                      "Welcome aboard the channel. What can I do?" },
            teladi = { "Profit is the language we share. What business do you have?",
                       "A customer! Tell me what you're looking for.", "Let's discuss a profitable arrangement." },
            terran = { "Terran Protectorate channel. State your business.", "Terran control here. Identify your request.",
                       "Channel secure. What do you need?" },
            paranid = { "The Trinity be praised. State your purpose.", "You have reached the Paranid channel. Speak.",
                        "A glorious day for business. What is your purpose?" },
            split = { "Speak. Split have no time for nonsense.", "Split hear you. Make it quick.",
                      "You called Split. What do you want?" },
            xenon = { "Mechanical noise crackles over the channel.", "A burst of static and unreadable machine code answers.",
                      "The channel fills with a harsh, mechanical signal." },
        }
        return pick(greetings[faction] or { "Channel open. What do you need?",
                                             "I'm listening. State your business.",
                                             "Comms are up. What can I do for you?" })
    end
    if low:find("joke", 1, true) or low:find("make me laugh", 1, true) or low:find("something funny", 1, true) then
        return pick(EN_DIALOGUE.jokes[role == "governor" and "governor"
            or (role == "own_station" and "station" or "captain")])
    end
    if low:find("hello", 1, true) or low == "hi" or low:find("good morning", 1, true)
        or low:find("good evening", 1, true) or low:find("how are you", 1, true) then
        local band = rel_band(ui_from_internal(num(tbl(req.player).relation) or 0))
        if yes(tbl(tbl(req.world).npc).hostile_to_player) then band = "hostile" end
        return pick(EN_DIALOGUE.smalltalk[band])
    end
    if low:find("thank", 1, true) or low:find("good job", 1, true) or low:find("well done", 1, true)
        or low:find("great work", 1, true) then
        return pick(EN_DIALOGUE.praise[role == "governor" and "governor"
            or (role == "own_station" and "station" or "captain")])
    end
    if low:find("help", 1, true) or low:find("what can you do", 1, true) or low:find("commands", 1, true)
        or s(req.text) == "帮助" then
        return EN_HELP
    end
    if role == "station" or role == "ship_captain" then
        if low:find("job", 1, true) or low:find("mission", 1, true) or low:find("活儿", 1, true) then
            return "I don’t have a mission available for you right now."
        end
        if low:find("news", 1, true) or low:find("rumor", 1, true) or low:find("消息", 1, true) then
            local w = tbl(tbl(req.world).npc)
            local enemies = seq(w.faction_enemies)
            local needs = seq(w.needs)
            if (num(w.enemies_nearby) or 0) > 0 then return "There are " .. math.floor(num(w.enemies_nearby)) .. " hostile ships nearby." end
            if #enemies > 0 then
                local names = {}
                for i = 1, math.min(3, #enemies) do names[#names + 1] = s(enemies[i]) end
                return "Recent reports mention fighting with " .. table.concat(names, ", ") .. "."
            end
            if #needs > 0 then return "Nearby stations are short on " .. s(tbl(needs[1]).ware) .. "." end
            return "Nothing unusual has been reported in this area."
        end
        if low:find("sell", 1, true) or low:find("for sale", 1, true) or low:find("business", 1, true)
            or low:find("卖", 1, true) then
            local w, goods = tbl(tbl(req.world).npc), {}
            for _, c in ipairs(seq(w.cargo)) do if s(tbl(c).ware) ~= "" and #goods < 3 then goods[#goods + 1] = s(c.ware) end end
            for _, p in ipairs(seq(w.products)) do if s(p) ~= "" and #goods < 3 then goods[#goods + 1] = s(p) end end
            return #goods > 0 and ("We have " .. table.concat(goods, ", ") .. " for sale.") or "I don’t have anything to sell right now."
        end
        if low:find("hello", 1, true) or low == "hi" then return "Hello. How have you been?" end
        if low:find("thank", 1, true) or low:find("great", 1, true) then return "You’re welcome. Good to have you on our side." end
        if low:find("expensive", 1, true) or low:find("cheaper", 1, true) then return "I’ve already offered the lowest price I can."
        end
        if low:find("license", 1, true) or low:find("licence", 1, true) then
            local offers = {}
            for _, licence in ipairs(seq(tbl(tbl(req.world).diplo).licences)) do
                if not yes(licence.has) then offers[#offers + 1] = s(licence.name) .. " (" .. money(licence.price) .. " Cr)" end
            end
            return #offers > 0 and ("Available licenses: " .. table.concat(offers, ", ") .. ".")
                or "I have no eligible licenses to sell."
        end
        if low:find("peace", 1, true) or low:find("ceasefire", 1, true) or low:find("停火", 1, true) then
            return "I can’t offer a ceasefire or negotiate this deal right now."
        end
        if low:find("escort", 1, true) or low:find("hire", 1, true) then
            return "I can’t provide an escort service right now."
        end
        if low:find("relation", 1, true) or low:find("friend", 1, true) then
            return "I can’t offer a relations deal right now."
        end
        if low:find("hand over", 1, true) or low:find("cargo", 1, true) or low:find("交出", 1, true) then
            return "I have nothing to hand over."
        end
        if low:find("thank", 1, true) or low:find("谢谢", 1, true) then return "Thanks. I appreciate that." end
        if low:find("insult", 1, true) or low:find("stupid", 1, true) then return "Watch your language. I won’t forget that." end
    end
    if low:find("report", 1, true) or low == "status" or low:find("how are things", 1, true) then return english_status(req) end
    if low:find("idle", 1, true) then
        local names = {}
        for _, f in ipairs(fleet_list(req)) do if ship_is_idle(f) then names[#names + 1] = ship_label(f) end end
        return #names > 0 and ("Idle ships: " .. table.concat(names, ", ") .. ".") or "There are no idle ships right now."
    end
    if low:find("damaged", 1, true) then
        local names = {}
        for _, f in ipairs(fleet_list(req)) do if (num(f.hull) or 100) < 90 then names[#names + 1] = ship_label(f) .. " (" .. math.floor(num(f.hull)) .. "% hull)" end end
        return #names > 0 and ("Damaged ships: " .. table.concat(names, ", ") .. ".") or "No ships are below 90% hull."
    end
    if low:find("where", 1, true) and low:find("ship", 1, true) then
        local out = {}
        for i, f in ipairs(fleet_list(req)) do
            if i > 10 then break end
            out[#out + 1] = ship_label(f) .. " — " .. (s(f.sector) ~= "" and s(f.sector) or "unknown sector")
        end
        return #out > 0 and ("Ship locations: " .. table.concat(out, "; ") .. ".") or "No ships found."
    end
    if low:find("blueprint", 1, true) then
        local bp = tbl(own(req).blueprints)
        local missing = seq(bp.missing)
        local has = seq(bp.has)
        if low:find("missing", 1, true) then
            local names = {}
            for i = 1, math.min(8, #missing) do names[#names + 1] = s(missing[i].name) end
            return #names > 0 and ("Missing blueprints: " .. table.concat(names, ", ") .. ".") or "You have all available module blueprints."
        end
        return "Blueprints: " .. (num(bp.count) or 0) .. " owned in total; " .. #has .. " module blueprints owned and " .. #missing .. " missing."
    end
    if role == "governor" then
        if low:find("never", 1, true) or low:find("don't", 1, true) or low:find("do not", 1, true)
            or s(req.text):find("以后", 1, true) or s(req.text):find("不要", 1, true) then
            return "Understood. I’ll remember that as a standing rule."
        end
        local gov = gov_state(state)
        if low:find("rule", 1, true) or low:find("规矩", 1, true) then
            local p, lines = gov.policy, {}
            if #p.avoid_sectors > 0 then lines[#lines + 1] = "Avoid sectors: " .. table.concat(p.avoid_sectors, ", ") end
            if #p.avoid_factions > 0 then lines[#lines + 1] = "Do not engage: " .. table.concat(p.avoid_factions, ", ") end
            if p.no_build then lines[#lines + 1] = "Do not build or expand stations" end
            if p.no_buy then lines[#lines + 1] = "Do not buy ships" end
            if p.ask_over then lines[#lines + 1] = "Ask approval for actions over " .. money(p.ask_over) .. " Cr" end
            return #lines > 0 and table.concat(lines, "; ") or "No standing rules are set."
        end
        if low:find("what did you do", 1, true) or low:find("recent work", 1, true)
            or low:find("recently", 1, true) or s(req.text):find("最近做了什么", 1, true) then
            if #gov.log == 0 then
                return "I haven’t handled any major tasks recently; everything is either running normally or the governor is off."
            end
            local parts = {}
            for i = math.max(1, #gov.log - 4), #gov.log do
                local entry = gov.log[i]
                local minutes = math.floor(((num(req.game_time) or 0) - (num(entry.t) or 0)) / 60)
                local when = minutes > 0 and (minutes .. " min ago: ") or "Just now: "
                local description = s(entry.text_en)
                if description == "" then description = "Previous governor actions were recorded before English activity summaries were added." end
                parts[#parts + 1] = when .. description
            end
            return "Recent governor work: " .. table.concat(parts, "; ") .. "."
        end
        if low:find("forget", 1, true) or low:find("clear", 1, true) and low:find("rule", 1, true) then
            return "All standing rules have been cleared."
        end
    end
    local reply = s(result.reply)
    if reply:find("没有", 1, true) or reply:find("找不到", 1, true) then
        return "I couldn’t find a suitable ship, target, station, or available option for that request."
    end
    if reply:find("离线模式", 1, true) or reply:find("还办不了", 1, true) then
        return "That action isn’t supported in offline mode yet. Use the original game menu or switch to online mode."
    end
    if reply:find("没听", 1, true) or reply:find("不明白", 1, true) then
        return "I didn’t understand. Try “Help” to see what I can do in offline mode."
    end
    return "Understood. I’m ready for another command."
end

local function ascii_en(value)
    local out = tostring(value or "")
    out = out:gsub("’", "'"):gsub("‘", "'"):gsub("“", '"'):gsub("”", '"')
    out = out:gsub("—", "-"):gsub("–", "-"):gsub("…", "...")
    out = out:gsub("•", "-"):gsub("·", "-"):gsub("×", "x"):gsub("％", "%%")
    out = out:gsub("→", "->"):gsub("「", '"'):gsub("」", '"')
    out = out:gsub("（", "("):gsub("）", ")"):gsub("：", ": "):gsub("、", ", "):gsub("；", "; ")
    out = out:gsub("，", ", "):gsub("。", "."):gsub("！", "!"):gsub("？", "?")
    return out
end

local function localize_english(req, result, original, state, language)
    if language ~= "en" then return result end
    result.reply = english_response(req, result, original, state)
    if type(result.message) == "string" then
        if result.message == "空消息" then
            result.message = "Please enter a message."
        elseif result.type == "error" then
            result.message = "Offline mode could not handle that request. Try rephrasing it."
        end
        result.message = ascii_en(result.message)
    end
    if result.speaker == "未知" then result.speaker = "Unknown" end
    if result.speaker == "总督" then result.speaker = "Governor" end
    for _, action in ipairs(seq(result.actions)) do
        if type(action) == "table" then
            if action.type == "offer_deal" then
                action.title = ({
                    relation = "Improve relations", ceasefire = "Ceasefire",
                    license = "License", hire = "Escort service",
                })[s(action.deal)] or "Diplomatic offer"
                if s(action.deal) == "license" and s(action.license_name) ~= "" then
                    action.title = action.title .. ": " .. s(action.license_name)
                end
            elseif action.type == "offer_mission" then
                action.title = s(action.kind) == "deliver"
                    and ("Deliver " .. s(action.ware_name or action.ware))
                    or "Clear nearby hostiles"
            elseif action.type == "demand_payment" then
                action.reason = s(action.reason) == "过路费" and "Toll"
                    or (s(action.reason) == "买命钱" and "Ransom" or "Payment")
            end
        end
    end
    local notes = {}
    for _, note in ipairs(seq(result.notes)) do notes[#notes + 1] = english_note(note) end
    if #notes > 0 then result.notes = notes end
    result.suggest = english_suggestions(req, result)
    result.reply = ascii_en(result.reply)
    if result.speaker == "总督" then
        result.speaker = "Governor"
    elseif result.speaker == "维克托" then
        result.speaker = "Victor"
    elseif type(result.speaker) == "string" then
        result.speaker = ascii_en(result.speaker)
    end
    if type(result.notes) == "table" then
        for i = 1, #result.notes do result.notes[i] = ascii_en(result.notes[i]) end
    end
    if type(result.suggest) == "table" then
        for i = 1, #result.suggest do result.suggest[i] = ascii_en(result.suggest[i]) end
    end
    return result
end

function O.handle(req, state)
    state = state or {}
    req = tbl(req)
    local t = s(req.type)
    local id = req.id
    if t == "ping" then
        return { type = "pong", version = O.VERSION, offline = true, id = id }
    end
    local original = s(req.text)
    local language = offline_language(req, state, original)
    if language == "en" and original ~= "" then req.text = english_command(original) end
    local ev = type(req.event) == "table" and req.event or nil
    local kind = ev and s(ev.kind) or ""
    -- 总督自动巡视 / 遇袭：规则大脑（查行情的回执离线不会出现，安静跳过）
    if kind == "governor_tick" or kind == "governor_alert" or kind == "governor_market" then
        return localize_english(req, O.governor(req, ev, state), original, state, language)
    end
    if kind:sub(1, 9) == "governor_" then
        return localize_english(req, { type = "reply", gov = true, speaker = s(tbl(req.npc).name) ~= "" and s(tbl(req.npc).name) or "总督",
                 reply = "（巡视完毕）", actions = {}, report = false, offline = true, id = id }, original, state, language)
    end
    local npc = tbl(req.npc)
    local speaker = s(npc.name) ~= "" and s(npc.name) or "未知"
    local out = { type = "reply", speaker = speaker, id = id, offline = true }
    local fac = s(npc.faction)
    if SILENT[fac] then
        out.reply, out.actions = SILENT[fac], {}
        return localize_english(req, out, original, state, language)
    end
    local r
    if SUB_ROLES[s(npc.role)] then
        if t == "greet" then
            r = { actions = {}, notes = {} }
            local status = flavor(req) == "captain" and self_status(req) or ""
            r.reply = line("greet", req, { name = speaker, ship = s(npc.ship), status = status })
        elseif ev then
            r = sub_event(req, ev, state)
        else
            local text = s(req.text)
            if text == "" then
                return localize_english(req, { type = "error", message = "空消息", id = id }, original, state, language)
            end
            r = sub_chat(req, text, state)
        end
        r.suggest = r.suggest or sub_suggest(req)
    else
        r = npc_reply(req, t == "greet", ev, state)
    end
    out.reply = r.reply or "……"
    out.actions = r.actions or {}
    if r.notes and #r.notes > 0 then
        local ns = {}
        for i = 1, math.min(#r.notes, 3) do ns[i] = r.notes[i] end
        out.notes = ns
    end
    if r.suggest and #r.suggest > 0 then out.suggest = r.suggest end
    return localize_english(req, out, original, state, language)
end

-- 游戏里由 ui.xml 加载：放进全局，ai_comms.lua 用它
if type(_G) == "table" then rawset(_G, "AIComms_Offline", O) end

return O
