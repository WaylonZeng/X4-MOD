--[[
X4 AI Comms - Lua 端。

MD 不能处理 JSON，所以这里负责两件事：
  1. AIComms.Encode：从玩家黑板变量 $ai_comms_request 读出 MD 表，编码成 JSON 字符串，
     通过 AddUITriggeredEvent("AI_Comms", "encoded", json) 交回给 MD 去写管道。
  2. AIComms.Decode：MD 把管道读到的 JSON 字符串传进来，这里解码成 Lua 表，
     通过 AddUITriggeredEvent("AI_Comms", "response", tbl) 交回给 MD 执行。

JSON 部分是纯 Lua 5.1 代码，不依赖游戏，可以在游戏外单独测试。
]]

local M = {}

------------------------------------------------------------------------
-- JSON 编码
------------------------------------------------------------------------
local escapes = {
    ['"'] = '\\"', ['\\'] = '\\\\', ['\b'] = '\\b', ['\f'] = '\\f',
    ['\n'] = '\\n', ['\r'] = '\\r', ['\t'] = '\\t',
}

local function encode_string(s)
    s = s:gsub('[%c"\\]', function(c)
        return escapes[c] or string.format("\\u%04x", c:byte())
    end)
    return '"' .. s .. '"'
end

local function is_array(t)
    local n = 0
    for k in pairs(t) do
        if type(k) ~= "number" or k < 1 or math.floor(k) ~= k then
            return false
        end
        n = n + 1
    end
    for i = 1, n do
        if t[i] == nil then return false end
    end
    return n > 0
end

local function encode_value(v, depth)
    depth = depth or 0
    if depth > 20 then error("json: nesting too deep") end
    local tv = type(v)
    if v == nil then
        return "null"
    elseif tv == "boolean" then
        return v and "true" or "false"
    elseif tv == "number" then
        if v ~= v or v == math.huge or v == -math.huge then return "null" end
        if math.floor(v) == v and math.abs(v) < 1e15 then
            return string.format("%d", v)
        end
        return string.format("%.10g", v)
    elseif tv == "string" then
        return encode_string(v)
    elseif tv == "table" then
        local parts = {}
        if is_array(v) then
            for i = 1, #v do
                parts[#parts + 1] = encode_value(v[i], depth + 1)
            end
            return "[" .. table.concat(parts, ",") .. "]"
        end
        -- 对象：去掉 MD 表的 "$" 前缀；按键名排序，保证输出稳定
        local keys = {}
        for k in pairs(v) do keys[#keys + 1] = k end
        table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
        for _, k in ipairs(keys) do
            local key = tostring(k)
            if key:sub(1, 1) == "$" then key = key:sub(2) end
            parts[#parts + 1] = encode_string(key) .. ":" .. encode_value(v[k], depth + 1)
        end
        return "{" .. table.concat(parts, ",") .. "}"
    else
        -- userdata（如游戏对象 ID）等，转成字符串
        return encode_string(tostring(v))
    end
end

function M.encode(v)
    return encode_value(v, 0)
end

------------------------------------------------------------------------
-- JSON 解码
------------------------------------------------------------------------
local function utf8_char(cp)
    if cp < 0x80 then
        return string.char(cp)
    elseif cp < 0x800 then
        return string.char(0xC0 + math.floor(cp / 0x40), 0x80 + cp % 0x40)
    elseif cp < 0x10000 then
        return string.char(0xE0 + math.floor(cp / 0x1000),
            0x80 + math.floor(cp / 0x40) % 0x40, 0x80 + cp % 0x40)
    else
        return string.char(0xF0 + math.floor(cp / 0x40000),
            0x80 + math.floor(cp / 0x1000) % 0x40,
            0x80 + math.floor(cp / 0x40) % 0x40, 0x80 + cp % 0x40)
    end
end

local decode_value

local function skip_ws(s, i)
    local _, e = s:find("^[ \t\r\n]*", i)
    return e + 1
end

local function decode_string(s, i)
    -- s:sub(i,i) == '"'
    local buf = {}
    local j = i + 1
    while true do
        local c = s:sub(j, j)
        if c == "" then error("json: unterminated string") end
        if c == '"' then
            return table.concat(buf), j + 1
        elseif c == "\\" then
            local n = s:sub(j + 1, j + 1)
            local map = { b = "\b", f = "\f", n = "\n", r = "\r", t = "\t", ['"'] = '"', ["\\"] = "\\", ["/"] = "/" }
            if map[n] then
                buf[#buf + 1] = map[n]
                j = j + 2
            elseif n == "u" then
                local cp = tonumber(s:sub(j + 2, j + 5), 16)
                if not cp then error("json: bad \\u escape") end
                j = j + 6
                if cp >= 0xD800 and cp <= 0xDBFF and s:sub(j, j + 1) == "\\u" then
                    local lo = tonumber(s:sub(j + 2, j + 5), 16)
                    if lo and lo >= 0xDC00 and lo <= 0xDFFF then
                        cp = 0x10000 + (cp - 0xD800) * 0x400 + (lo - 0xDC00)
                        j = j + 6
                    end
                end
                buf[#buf + 1] = utf8_char(cp)
            else
                error("json: bad escape")
            end
        else
            -- 普通字符（含 UTF-8 多字节）整段拷贝
            local e = s:find('["\\]', j)
            if not e then error("json: unterminated string") end
            buf[#buf + 1] = s:sub(j, e - 1)
            j = e
        end
    end
end

decode_value = function(s, i, depth)
    if depth > 20 then error("json: nesting too deep") end
    i = skip_ws(s, i)
    local c = s:sub(i, i)
    if c == "{" then
        local obj = {}
        i = skip_ws(s, i + 1)
        if s:sub(i, i) == "}" then return obj, i + 1 end
        while true do
            if s:sub(i, i) ~= '"' then error("json: expected key") end
            local k
            k, i = decode_string(s, i)
            i = skip_ws(s, i)
            if s:sub(i, i) ~= ":" then error("json: expected ':'") end
            local v
            v, i = decode_value(s, i + 1, depth + 1)
            obj[k] = v
            i = skip_ws(s, i)
            local d = s:sub(i, i)
            if d == "}" then return obj, i + 1 end
            if d ~= "," then error("json: expected ',' or '}'") end
            i = skip_ws(s, i + 1)
        end
    elseif c == "[" then
        local arr = {}
        i = skip_ws(s, i + 1)
        if s:sub(i, i) == "]" then return arr, i + 1 end
        while true do
            local v
            v, i = decode_value(s, i, depth + 1)
            arr[#arr + 1] = v
            i = skip_ws(s, i)
            local d = s:sub(i, i)
            if d == "]" then return arr, i + 1 end
            if d ~= "," then error("json: expected ',' or ']'") end
            i = i + 1
        end
    elseif c == '"' then
        return decode_string(s, i)
    elseif s:sub(i, i + 3) == "true" then
        return true, i + 4
    elseif s:sub(i, i + 4) == "false" then
        return false, i + 5
    elseif s:sub(i, i + 3) == "null" then
        return nil, i + 4
    else
        local num = s:match("^-?%d+%.?%d*[eE]?[-+]?%d*", i)
        if not num or num == "" then error("json: unexpected character at " .. i) end
        return tonumber(num), i + #num
    end
end

function M.decode(s)
    local v, i = decode_value(s, 1, 0)
    i = skip_ws(s, i)
    if i <= #s then error("json: trailing garbage") end
    return v
end

------------------------------------------------------------------------
-- 游戏事件桥
------------------------------------------------------------------------
local L = { player_id = nil, last_req = nil, offline_state = {} }

local function raise(control, value)
    AddUITriggeredEvent("AI_Comms", control, value)
end

------------------------------------------------------------------------
-- 多语言（2026-11-11）：文字放在 t/0001-l044.xml（英文）和 t/0001-l086.xml（简体中文），页号 98201。
-- 游戏按玩家的语言自动选文件，没有对应语言时用英文。T(编号, 中文原文)：读不到时退回中文原文
-- （测试环境没有 ReadText；玩家删了 t 文件夹也不至于没字）。
-- 编号 1 是语言标记：英文文件里写 en，中文文件里写 zh，随每条请求带给 Python 和离线大脑（req.lang）。
------------------------------------------------------------------------
local TEXT_PAGE = 98201
local function T(id, zh)
    local rt = rawget(_G, "ReadText")
    if type(rt) == "function" then
        local ok, s = pcall(rt, TEXT_PAGE, id)
        if ok and type(s) == "string" and s ~= "" and not s:find("^ReadText") then return s end
    end
    return zh
end
M.T = T

function L.Lang()
    local v = T(1, "zh")
    if v ~= "en" then v = "zh" end
    return v
end

------------------------------------------------------------------------
-- 离线模式（ui/ai_comms_offline.lua）：不走管道，直接在这里生成回复
--   $ai_comms_mode     = 'auto'（默认）/ 'online' / 'offline'   由 MD 的 /aimode 设置
--   $ai_comms_pipedown = true                                   MD 发现管道不通时设置（auto 下改走离线）
------------------------------------------------------------------------
-- ui.xml 先加载 ai_comms_offline.lua（它把自己放进全局 AIComms_Offline），这里再用 require 兜底
local Offline
local function get_offline()
    if Offline then return Offline end
    local g = rawget(_G, "AIComms_Offline")
    if type(g) == "table" then
        Offline = g
        return Offline
    end
    local ok, mod = pcall(require, "extensions.ai_comms.ui.ai_comms_offline")
    if ok and type(mod) == "table" then
        Offline = mod
    elseif type(DebugError) == "function" then
        DebugError("AI_Comms: offline module not loaded: " .. tostring(mod))
    end
    return Offline
end
M.set_offline = function(mod) Offline = mod end

local function bb(key)
    if not L.player_id then return nil end
    local ok, v = pcall(GetNPCBlackboard, L.player_id, key)
    if ok then return v end
    return nil
end

local function truthy(v) return v == true or v == 1 or v == "1" or v == "true" end

function L.Mode()
    local m = bb("$ai_comms_mode")
    if m ~= "online" and m ~= "offline" then m = "auto" end
    return m
end

-- 这条请求要不要走离线：offline 模式一律离线；auto 模式管道不通时离线；ping 在 auto 下照样去试管道
function L.UseOffline(req)
    if not get_offline() then return false end
    local mode = L.Mode()
    if mode == "offline" then return true end
    if mode == "online" then return false end
    if req and req["$type"] == "ping" then return false end
    return truthy(bb("$ai_comms_pipedown"))
end

-- MD 表（键带 $）→ 普通 Lua 表（键不带 $），和发给 Python 的 JSON 一样
local function plain(req)
    return M.decode(M.encode(req))
end

-- 离线总督的规矩、工作记录、缺货分数存进存档（玩家黑板 $ai_comms_offline_mem，JSON 字符串）
function L.LoadOfflineMem()
    if L.offline_loaded then return end
    L.offline_loaded = true
    local raw = bb("$ai_comms_offline_mem")
    if type(raw) == "string" and raw ~= "" then
        local ok, mem = pcall(M.decode, raw)
        if ok and type(mem) == "table" then
            if type(mem.gov) == "table" then L.offline_state.__gov = mem.gov end
            if type(mem.npc) == "table" then L.offline_state.__npc = mem.npc end
            if type(mem.fac) == "table" then L.offline_state.__fac = mem.fac end
        end
    end
end

function L.SaveOfflineMem()
    if not L.player_id then return end
    local st = L.offline_state
    -- 普通 NPC 只留最近聊过的 40 个（委托/交易限额、报价、砍价记录）
    if type(st.__npc) == "table" then
        local ids = {}
        for id, v in pairs(st.__npc) do ids[#ids + 1] = { id = id, t = type(v) == "table" and tonumber(v.seen) or 0 } end
        if #ids > 40 then
            table.sort(ids, function(a, b) return (a.t or 0) > (b.t or 0) end)
            for i = 41, #ids do st.__npc[ids[i].id] = nil end
        end
    end
    if not st.__gov and not st.__npc and not st.__fac then return end
    local ok, raw = pcall(M.encode, { gov = st.__gov, npc = st.__npc, fac = st.__fac })
    if ok and type(raw) == "string" then
        pcall(SetNPCBlackboard, L.player_id, "$ai_comms_offline_mem", raw)
    end
end

function L.RunOffline(req, why)
    L.LoadOfflineMem()
    local ok, result = pcall(function() return Offline.handle(plain(req), L.offline_state) end)
    L.SaveOfflineMem()
    if not ok or type(result) ~= "table" then
        DebugError("AI_Comms offline error: " .. tostring(result))
        result = { type = "error", message = T(2, "离线模式出错：") .. tostring(result), id = req["$id"] }
    end
    if why and result.type == "reply" and not result.gov then
        result.notes = result.notes or {}
        table.insert(result.notes, 1, why)
    end
    raise("response", result)
end

------------------------------------------------------------------------
-- 空间站生产明细（2026-11-06，学 Station Architect：数据从游戏实时读）
-- MD 的 Collect_Own 给每座站带了 $obj（站对象）和 $wares（库存/目标库存）；
-- 每小时产量、消耗和工人数 MD 读不到，这里用游戏 UI 同款 C 接口补上（同 menu_station_overview.lua / helper.lua）：
--   $prod     = GetContainerWareProduction(站, 货, false)              现在每小时实际产量
--   $prodfull = GetContainerWareProduction(站, 货, true)               模块全开时的每小时产量
--   $cons     = GetContainerWareConsumption(站, 货, false) + 工人消耗  现在每小时消耗
-- 工人：GetWorkForceInfo(站, "") 的 current/optimal/capacity（覆盖 MD 的近似值）。
-- 读完一律删掉 $obj（游戏对象不进 JSON）；任何一步出错只跳过这一项，不影响请求。
------------------------------------------------------------------------
local function field(t, name)
    if type(t) ~= "table" then return nil end
    local v = t["$" .. name]
    if v == nil then v = t[name] end
    return v
end

local rates_cdef_done = false
local function rates_cdef()
    if rates_cdef_done then return end
    rates_cdef_done = true
    local ffi = require("ffi")
    pcall(ffi.cdef, "typedef uint64_t UniverseID;")
    pcall(ffi.cdef, [[
        typedef struct {
            uint32_t current;
            uint32_t capacity;
            uint32_t optimal;
            uint32_t available;
            uint32_t maxavailable;
            double timeuntilnextupdate;
        } WorkForceInfo;
    ]])
    pcall(ffi.cdef, "double GetContainerWareProduction(UniverseID containerid, const char* wareid, bool ignorestate);")
    pcall(ffi.cdef, "double GetContainerWareConsumption(UniverseID containerid, const char* wareid, bool ignorestate);")
    pcall(ffi.cdef, "WorkForceInfo GetWorkForceInfo(UniverseID containerid, const char* raceid);")
end

local function round(x)
    x = tonumber(x) or 0
    if x ~= x then return 0 end
    return math.floor(x + 0.5)
end

-- 一座站：补每种货的产量/消耗、工人数。返回 true = 补上了
function L.AddStationRates(st)
    local obj = field(st, "obj")
    st["$obj"] = nil
    st["obj"] = nil
    if obj == nil then return false end
    local C = L.rates_C  -- 测试时注入替身；游戏里用 ffi.C
    if not C then
        rates_cdef()
        C = require("ffi").C
    end
    local id = obj
    if type(ConvertStringTo64Bit) == "function" then
        local ok, v = pcall(ConvertStringTo64Bit, tostring(obj))
        if ok and v then id = v end
    end
    local any = false
    for _, w in ipairs(field(st, "wares") or {}) do
        local ware = field(w, "id")
        if type(ware) == "string" and ware ~= "" then
            pcall(function()
                local prod = tonumber(C.GetContainerWareProduction(id, ware, false)) or 0
                local full = tonumber(C.GetContainerWareProduction(id, ware, true)) or 0
                local cons = tonumber(C.GetContainerWareConsumption(id, ware, false)) or 0
                if Helper and type(Helper.getWorkforceConsumption) == "function" then
                    local ok, extra = pcall(Helper.getWorkforceConsumption, id, ware)
                    if ok then cons = cons + (tonumber(extra) or 0) end
                end
                w["$prod"] = round(prod)
                w["$prodfull"] = round(full)
                w["$cons"] = round(cons)
                any = true
            end)
        end
    end
    pcall(function()
        local info = C.GetWorkForceInfo(id, "")
        st["$wf"] = tonumber(info.current) or 0
        st["$wfopt"] = tonumber(info.optimal) or 0
        st["$wfcap"] = tonumber(info.capacity) or 0
    end)
    if any then st["$rates"] = true end
    return any
end

-- 请求里所有空间站（world.own.stations）。离线和在线都先过这一步
function L.AddRates(req)
    local own = field(field(req, "world"), "own")
    local sts = field(own, "stations")
    if type(sts) ~= "table" then return end
    for _, st in ipairs(sts) do
        local ok, err = pcall(L.AddStationRates, st)
        if not ok then
            if type(st) == "table" then st["$obj"] = nil; st["obj"] = nil end
            if type(DebugError) == "function" then DebugError("AI_Comms rates error: " .. tostring(err)) end
        end
    end
end

------------------------------------------------------------------------
-- 蓝图（2026-11-08 P0-2a，只查询）：只在聊天里提到“蓝图”时才算，普通通讯不付这个代价。
-- 数据来源与游戏自己的蓝图交易菜单一致（ui/.../menu_trader_blueprintsorlicences.lua）：
--   已拥有：GetNumBlueprints / GetBlueprints（UIBlueprint{macro, ware, productionmethodid}）
--   可购买：GetNumWares/GetWares(tag="module", 势力, "noplayerblueprint missiononly") + GetWareData
--   价格：模块蓝图 = maxprice；其它类别 = avgprice*10
--   许可证：GetWareData(ware,"tradelicence") + HasLicence；没有许可证的也列出来，标“需许可证”
------------------------------------------------------------------------
local bp_cdef_done = false
local function bp_cdef()
    if bp_cdef_done then return end
    bp_cdef_done = true
    local ffi = require("ffi")
    -- 和游戏自带界面（menu_trader_blueprintsorlicences.lua / menu_encyclopedia.lua 等）逐字一致，
    -- 避免签名不同把别的界面的 cdef 弄崩；逐条 pcall：别的脚本可能已经声明过，重复声明会报错、忽略即可。
    pcall(ffi.cdef, "typedef struct { const char* macro; const char* ware; const char* productionmethodid; } UIBlueprint;")
    pcall(ffi.cdef, "uint32_t GetBlueprints(UIBlueprint* result, uint32_t resultlen, const char* set, const char* category, const char* macroname);")
    pcall(ffi.cdef, "uint32_t GetNumBlueprints(const char* set, const char* category, const char* macroname);")
    pcall(ffi.cdef, "uint32_t GetNumWares(const char* tags, bool research, const char* licenceownerid, const char* exclusiontags);")
    pcall(ffi.cdef, "uint32_t GetWares(const char** result, uint32_t resultlen, const char* tags, bool research, const char* licenceownerid, const char* exclusiontags);")
end

-- 9.00 里能卖蓝图的是“有代表的真实势力”；不认识的 id 会被 pcall 跳过（DLC/剧本差异也安全）
local BP_FACTIONS = { "argon", "antigone", "teladi", "paranid", "split", "freesplit", "boron",
                      "terran", "pioneers", "holyorder", "ministry", "hatikvah", "alliance", "court",
                      "trinity", "scavenger", "fallensplit", "yaki", "loanshark", "buccaneers",
                      "scaleplate", "outlaw", "holyorderfanatic" }

-- 静态目录：所有“有蓝图、玩家能买”的模块蓝图（同一蓝图取最便宜的卖家；没许可证要求的优先）。
-- 只缓存静态信息（id/名字/价格/势力/许可证 id）；“你有没有这张许可证”每次查询现算（评审 R3：买许可证后不失效）。
local BP_CATALOG = nil

local function bp_waredata(ware, ...)
    if type(GetWareData) ~= "function" then return nil end
    local ok, a, b, c = pcall(GetWareData, ware, ...)
    if ok then return a, b, c end
    return nil
end

-- 某势力某张许可证玩家有没有；返回 (有无, 显示名)
local function bp_licence_status(fac, lic)
    lic = tostring(lic or "")
    if lic == "" then return true, "" end
    if type(HasLicence) ~= "function" then return true, lic end
    local ok, has = pcall(HasLicence, "player", lic, fac)
    if ok and has then return true, lic end
    local lname = lic
    local ok2, entry = pcall(GetLibraryEntry, "licences", tostring(fac) .. "." .. lic)
    if ok2 and type(entry) == "table" and entry.name then lname = tostring(entry.name) end
    return false, lname
end

local function bp_build_catalog()
    local ffi = require("ffi")
    local C = ffi.C
    local by = {}
    for _, fac in ipairs(BP_FACTIONS) do
        -- 每势力单独 pcall：不存在的势力 id / DLC 没开都不能把整个目录弄没了
        pcall(function()
            local cnt = tonumber(C.GetNumWares("module", false, fac, "noplayerblueprint missiononly")) or 0
            if cnt > 0 then
                local arr = ffi.new("const char*[?]", cnt)
                local got = tonumber(C.GetWares(arr, cnt, "module", false, fac, "noplayerblueprint missiononly")) or 0
                for i = 0, got - 1 do
                    local w = ffi.string(arr[i])
                    if w and w ~= "" then
                        local hasbp = bp_waredata(w, "hasblueprint")
                        if hasbp then
                            local avg, maxp = bp_waredata(w, "avgprice", "maxprice")
                            local price = tonumber(maxp) or ((tonumber(avg) or 0) * 10)
                            local lic = bp_waredata(w, "tradelicence")
                            local name = bp_waredata(w, "name") or w
                            local cur = by[w]
                            -- 优先没有许可证要求的；其次便宜；再按势力名稳定排序
                            local better = (not cur) or ((lic == nil or tostring(lic) == "") and cur.lic ~= "")
                                or ((lic == nil or tostring(lic) == "") == (cur.lic == "")) and (price < cur.price)
                            if better then
                                by[w] = { id = w, name = tostring(name), price = round(price), fac = fac,
                                          lic = tostring(lic or "") }
                            end
                        end
                    end
                end
            end
        end)
    end
    local out = {}
    for _, o in pairs(by) do out[#out + 1] = o end
    table.sort(out, function(a, b)
        if a.name ~= b.name then return a.name < b.name end
        return a.id < b.id
    end)
    return out
end

function L.AddBlueprints(req)
    local text = field(req, "text")
    if type(text) ~= "string" then return end
    if not (text:find("蓝图", 1, true) or text:find("图纸", 1, true) or text:lower():find("blueprint", 1, true)) then return end
    -- 只是顺口提到蓝图的否定/搁置句（"别管蓝图""蓝图以后再说"）不算蓝图请求，不附数据（评审 R5：省 token）
    if text:find("别管", 1, true) or text:find("以后再说", 1, true)
        or text:find("先不管", 1, true) or text:find("算了", 1, true) then
        return
    end
    local own = field(field(req, "world"), "own")
    if type(own) ~= "table" then return end
    local ok, err = pcall(function()
        bp_cdef()
        local ffi = require("ffi")
        local C = ffi.C
        -- 已拥有（全部类别：模块/舰船/装备）
        local n = tonumber(C.GetNumBlueprints("", "", "")) or 0
        local owned = {}
        local owset = {}
        local ownedn = 0
        if n > 0 then
            local buf = ffi.new("UIBlueprint[?]", n)
            local got = tonumber(C.GetBlueprints(buf, n, "", "", "")) or 0
            for i = 0, got - 1 do
                local w = ffi.string(buf[i].ware)
                if w and w ~= "" then
                    ownedn = ownedn + 1
                    owset[w] = true          -- 全集都记下（评审 R2：不能因为列表截断把已买的当成没买）
                    if #owned < 300 then owned[#owned + 1] = w end
                end
            end
        end
        if not BP_CATALOG then BP_CATALOG = bp_build_catalog() end
        local has, missing, modown = {}, {}, 0
        for _, o in ipairs(BP_CATALOG) do
            -- 许可证状态每次现算（评审 R3：本局买了许可证/读档后要立刻正确）
            local licensed, lic_name = bp_licence_status(o.fac, o.lic)
            if owset[o.id] then
                modown = modown + 1
                if #has < 80 then has[#has + 1] = { id = o.id, name = o.name } end
            elseif #missing < 120 then
                local e = { id = o.id, name = o.name, price = o.price, fac = o.fac }
                if not licensed then
                    e.licensed = false
                    e.lic = lic_name
                end
                missing[#missing + 1] = e
            end
        end
        -- 用普通键（不是 "$" 前缀）：离线模式直接读 MD 表，M.encode 也会去掉 "$"，普通键两边都通
        own["blueprints"] = {
            count = ownedn,        -- 拥有的蓝图总数（含舰船/装备）
            mods = modown,         -- 其中“可买目录”里的模块蓝图数量
            total = #BP_CATALOG,   -- 可买的模块蓝图总数
            has = has,
            missing = missing,     -- 名字排序；带价格/势力/许可证
        }
    end)
    if not ok and type(DebugError) == "function" then
        DebugError("AI_Comms blueprint error: " .. tostring(err))
    end
end

-- DEV-BEGIN
-- 游戏内自检（/aitest，md/ai_comms_selftest.xml）：报出“没有、买得起、有许可证”的模块蓝图，最便宜的在前
function L.TestBP()
    local r = { ok = 0, list = {}, total = 0, owned = 0 }
    local ok, err = pcall(function()
        bp_cdef()
        local ffi = require("ffi")
        local C = ffi.C
        local owset, n = {}, tonumber(C.GetNumBlueprints("", "", "")) or 0
        if n > 0 then
            local buf = ffi.new("UIBlueprint[?]", n)
            local got = tonumber(C.GetBlueprints(buf, n, "", "", "")) or 0
            for i = 0, got - 1 do owset[ffi.string(buf[i].ware)] = true end
            r.owned = got
        end
        if not BP_CATALOG then BP_CATALOG = bp_build_catalog() end
        r.total = #BP_CATALOG
        local cand = {}
        for _, o in ipairs(BP_CATALOG) do
            if not owset[o.id] and (bp_licence_status(o.fac, o.lic)) and (o.price or 0) > 0 then
                cand[#cand + 1] = o
            end
        end
        table.sort(cand, function(a, b) return a.price < b.price end)
        for i = 1, math.min(3, #cand) do
            r.list[#r.list + 1] = { id = cand[i].id, price = cand[i].price, fac = cand[i].fac, name = cand[i].name }
        end
        r.ok = 1
    end)
    if not ok then
        r.reason = tostring(err)
        if type(DebugError) == "function" then DebugError("AI_Comms testbp error: " .. tostring(err)) end
    end
    raise("testbp", r)
end
-- DEV-END

-- MD 把请求表写到玩家黑板上，然后发 AIComms.Encode
function L.Encode()
    local req = GetNPCBlackboard(L.player_id, "$ai_comms_request")
    if not req then return end
    SetNPCBlackboard(L.player_id, "$ai_comms_request", nil)

    -- 以 "/" 开头的是聊天窗口命令，不发给 AI
    local text = req["$text"]
    if type(text) == "string" and text:sub(1, 1) == "/" then
        raise("skipped", "command")
        return
    end

    -- 空间站生产明细（产量/消耗/工人）；同时去掉游戏对象，必须在编码之前
    pcall(L.AddRates, req)
    -- 蓝图（只在聊天提到“蓝图”时才算；只读，查询用）
    pcall(L.AddBlueprints, req)

    -- 玩家的语言（en / zh），在线和离线都要知道用哪种语言回话
    req["$lang"] = L.Lang()

    L.last_req = req
    if L.UseOffline(req) then
        L.RunOffline(req)
        return
    end

    local ok, result = pcall(M.encode, req)
    if ok then
        raise("encoded", result)
    else
        DebugError("AI_Comms encode error: " .. tostring(result))
        raise("response", { type = "error", message = T(3, "Lua 编码失败: ") .. tostring(result) })
    end
end

-- MD 把管道读到的字符串作为参数传进来
function L.Decode(_, message)
    local ok, result = pcall(M.decode, tostring(message))
    if not ok or type(result) ~= "table" then
        DebugError("AI_Comms decode error: " .. tostring(result) .. " msg: " .. tostring(message))
        result = { type = "error", message = T(4, "无法解析桥接程序的回复") }
    end
    -- auto 模式：桥接程序回了错误（没填 Key、断网、模型出错），这一句改用离线模式回答
    local last = L.last_req
    if result.type == "error" and get_offline() and L.Mode() == "auto" and last
        and (result.id == nil or result.id == last["$id"]) and last["$type"] ~= "ping" then
        L.RunOffline(last, (T(5, "在线回复失败（%s），这句由离线模式回答"):gsub("%%s", function() return tostring(result.message or "") end)))
        return
    end
    raise("response", result)
end

-- MD 发现管道不通（ERROR/CANCELLED）时调用：把刚才那条请求交给离线模式
function L.Fallback()
    local last = L.last_req
    if not last or not get_offline() then
        raise("response", { type = "error", message = T(6, "无法连接桥接程序（离线模式没加载）"), id = last and last["$id"] or nil })
        return
    end
    L.RunOffline(last)
end

------------------------------------------------------------------------
-- 通讯面板辅助（面板本身由 SirNukes Simple Menu API 绘制，见 md/ai_comms_ui.xml）
------------------------------------------------------------------------
local PANEL_PREFIX = "ai_comms_panel_"

-- 返回 SirNukes 的独立菜单对象和菜单数据；任何一步拿不到都返回 nil
local function simple_menu()
    local ok_m, menu = pcall(require, "extensions.sn_mod_support_apis.ui.simple_menu.Standalone_Menu")
    local ok_t, tables = pcall(require, "extensions.sn_mod_support_apis.ui.simple_menu.Tables")
    if not ok_m or type(menu) ~= "table" then return nil end
    return menu, (ok_t and type(tables) == "table") and tables.menu_data or nil
end

-- 当前打开的是不是我们的面板
local function panel_is_open()
    local menu = simple_menu()
    if not menu or not menu.is_open then return false end
    local id = menu.user_settings and menu.user_settings.id
    return type(id) == "string" and id:sub(1, #PANEL_PREFIX) == PANEL_PREFIX
end
L.panel_is_open = panel_is_open

-- 找到面板上的输入框（只有一个），返回它的控件 id
local function find_editbox_id()
    local _, data = simple_menu()
    if not data or type(data.user_rows) ~= "table" then return nil end
    for _, row in pairs(data.user_rows) do
        if type(row) == "table" then
            for col = 1, 12 do
                local ok, cell = pcall(function() return row[col] end)
                if ok and type(cell) == "table" and cell.type == "editbox" and cell.id then
                    return cell.id
                end
            end
        end
    end
    return nil
end
L.find_editbox_id = find_editbox_id

local function activate_editbox(id)
    if type(ActivateEditBox) == "function" then
        return pcall(ActivateEditBox, id)
    end
    local ffi = require("ffi")
    pcall(ffi.cdef, "void ActivateEditBox(const int editboxid);")
    return pcall(function() ffi.C.ActivateEditBox(id) end)
end

-- MD 在面板重建后发 AIComms.FocusInput：让输入框重新获得焦点（发完一句还能接着打字）
function L.FocusInput()
    if not panel_is_open() then
        raise("focus_result", 0)
        return
    end
    local id = find_editbox_id()
    if not id then
        raise("focus_result", 0)   -- 面板可能还没显示完，MD 稍后会再试一次
        return
    end
    local ok, err = activate_editbox(id)
    if not ok then
        DebugError("AI_Comms: ActivateEditBox failed: " .. tostring(err))
    end
    raise("focus_result", ok and 1 or -1)
end

------------------------------------------------------------------------
-- 报价（M15）：和游戏配船界面（menu_ship_configuration.lua）一样的算法——
-- 用 GenerateShipLoadout2 按档次（低配 0.1 / 标配 0.5 / 高配 1.0）生成配置，
-- 再用 GetBuildWarePrice 按这个站的价格逐件计价（船体 + 每个引擎/护盾/武器/炮塔/推进器/弹药/无人机）。
------------------------------------------------------------------------
local function quote_one(container, shipid, macro, level)
    local ffi = require("ffi")
    local C = ffi.C
    pcall(ffi.cdef, "int64_t GetBuildWarePrice(UniverseID containerid, const char* warename);")
    local loadout = Helper.getLoadoutHelper2(C.GenerateShipLoadout2, C.GenerateShipLoadoutCounts2, "UILoadout2",
        container, shipid, macro, level)
    local ratio = nil   -- 站价 / 均价，用来确认单位（信用点还是分）
    local function price_of(m)
        if not m or m == "" then return 0 end
        local w = GetMacroData(m, "ware")
        if not w or w == "" then return 0 end
        local p = tonumber(C.GetBuildWarePrice(container, w)) or 0
        if not ratio and p > 0 then
            local avg = tonumber(GetWareData(w, "avgprice")) or 0
            if avg > 0 then ratio = p / avg end
        end
        return p
    end
    local hull = (shipid == 0) and price_of(macro) or 0
    local total, items = hull, 0
    for _, ut in ipairs(Helper.upgradetypes) do
        local cat = ut.category
        if ut.supertype == "macro" then
            for i = 0, (tonumber(loadout["num" .. cat]) or 0) - 1 do
                total = total + price_of(ffi.string(loadout[cat][i].macro))
                items = items + 1
            end
        elseif ut.supertype == "group" and not ut.pseudogroup then
            for i = 0, (tonumber(loadout["num" .. cat]) or 0) - 1 do
                local n = tonumber(loadout[cat][i].count) or 1
                total = total + price_of(ffi.string(loadout[cat][i].macro)) * n
                items = items + n
            end
        elseif ut.supertype == "ammo" and ut.type == "missile" then
            -- 导弹/部署物/干扰弹共用 ammo 列表，只算一次
            for i = 0, (tonumber(loadout.numammo) or 0) - 1 do
                total = total + price_of(ffi.string(loadout.ammo[i].macro)) * (tonumber(loadout.ammo[i].amount) or 0)
            end
        elseif ut.supertype == "ammo" and ut.type == "drone" then
            for i = 0, (tonumber(loadout.numunits) or 0) - 1 do
                total = total + price_of(ffi.string(loadout.units[i].macro)) * (tonumber(loadout.units[i].amount) or 0)
            end
        elseif ut.supertype == "virtualmacro" and ut.type == "thruster" then
            total = total + price_of(ffi.string(loadout.thruster.macro))
        end
    end
    return total, hull, items, ratio or 1
end
L.quote_one = quote_one

-- MD 把要报价的条目写到 $ai_comms_quote（列表：$idx, $container, $ship(改装时), $macro, $level；
-- 或者买单件装备/部署物：$idx, $container, $ware, $amount；或者建站：$idx, $part = 'plot'|'hire', $sector, $px/$py/$pz, $size），
-- 结果用 "quote" 事件交回：{ {idx, total, hull, items, ratio, ok}, ... }（单位：信用点）；报不出价 ok = 0
function L.Quote()
    local req = GetNPCBlackboard(L.player_id, "$ai_comms_quote")
    SetNPCBlackboard(L.player_id, "$ai_comms_quote", nil)
    -- MD 表的键在 Lua 里通常带 "$"，保险起见两种都试
    local function field(e, name)
        local v = e["$" .. name]
        if v == nil then v = e[name] end
        return v
    end
    local out = {}
    for _, e in ipairs(type(req) == "table" and req or {}) do
        local r = { idx = field(e, "idx"), ok = 0 }
        local ok, err = pcall(function()
            -- 建站：雇 NPC 建造船的费用 / 地块费（和地图界面同样的函数；地块费可以是 0）
            local part = field(e, "part")
            if part == "hire" or part == "plot" then
                local ffi = require("ffi")
                pcall(ffi.cdef, "int64_t GetBuilderHiringFee(void);")
                pcall(ffi.cdef, "int64_t GetBuildPlotPrice(UniverseID sectorid, UIPosRot location, float x, float y, float z, const char* factionid);")
                r.part = part
                if part == "hire" then
                    r.total = tonumber(ffi.C.GetBuilderHiringFee()) or 0
                else
                    local sector = ConvertStringTo64Bit(tostring(field(e, "sector")))
                    local pos = ffi.new("UIPosRot", { x = tonumber(field(e, "px")) or 0, y = tonumber(field(e, "py")) or 0,
                                                      z = tonumber(field(e, "pz")) or 0 })
                    local size = tonumber(field(e, "size")) or 4000
                    local sx = tonumber(field(e, "sx")) or size
                    local sy = tonumber(field(e, "sy")) or size
                    local sz = tonumber(field(e, "sz")) or size
                    r.total = tonumber(ffi.C.GetBuildPlotPrice(sector, pos, sx, sy, sz, "player")) or 0
                end
                r.hull, r.items, r.ratio, r.ok = 0, 0, 1, 1
                return
            end
            -- 卖船（P0-3b2）：和游戏船坞卖船界面同一个估值函数 GetTotalValue(ship, true, shipyard)
            if part == "sellprice" then
                local shipid = ConvertStringTo64Bit(tostring(field(e, "ship")))
                local yardid = ConvertStringTo64Bit(tostring(field(e, "yard")))
                if type(GetTotalValue) ~= "function" then error("GetTotalValue unavailable") end
                local price = tonumber(GetTotalValue(shipid, true, yardid)) or 0
                if price <= 0 then error("zero sell price") end
                r.part = "sellprice"
                r.total = price
                r.hull, r.items, r.ratio = 0, 1, 1
                r.ok = 1
                return
            end
            -- 买蓝图（P0-2b）：按目录里的游戏定价报价；许可证现查。返回每张蓝图的详情给 MD 用
            if part == "blueprint" then
                if not BP_CATALOG then BP_CATALOG = bp_build_catalog() end
                local byid = {}
                for _, o in ipairs(BP_CATALOG) do byid[o.id] = o end
                local wares = field(e, "wares")
                local list, total, allok = {}, 0, true
                for _, wid in ipairs(type(wares) == "table" and wares or {}) do
                    local id = tostring(wid)
                    local o = byid[id]
                    if not o then
                        allok = false
                        list[#list + 1] = { id = id, ok = 0 }
                    else
                        local licensed, lic_name = bp_licence_status(o.fac, o.lic)
                        if not licensed then allok = false end
                        list[#list + 1] = { id = id, name = o.name, price = o.price, fac = o.fac,
                                            licensed = licensed and 1 or 0, lic = lic_name }
                        if licensed then total = total + o.price end
                    end
                end
                r.part = "blueprint"
                r.total = total
                r.bps = list
                r.hull, r.items, r.ratio = 0, #list, 1
                r.ok = (allok and #list > 0) and 1 or 0
                return
            end
            local macro = field(e, "macro")
            local cont = field(e, "container")
            local ware = field(e, "ware")
            if type(ware) == "string" and ware ~= "" and cont ~= nil then
                -- 单件装备/部署物：站价 × 数量（和配船界面里补给弹药的算法一样）
                local ffi = require("ffi")
                pcall(ffi.cdef, "int64_t GetBuildWarePrice(UniverseID containerid, const char* warename);")
                local container = ConvertStringTo64Bit(tostring(cont))
                local unit = tonumber(ffi.C.GetBuildWarePrice(container, ware)) or 0
                local amount = tonumber(field(e, "amount")) or 1
                if unit <= 0 then
                    error(string.format("zero price for ware %s at %s", ware, tostring(container)))
                end
                local avg = tonumber(GetWareData(ware, "avgprice")) or 0
                r.total, r.hull, r.items, r.ratio, r.ok = unit * amount, 0, amount, (avg > 0) and unit / avg or 1, 1
                return
            end
            if type(macro) ~= "string" or macro == "" or cont == nil then
                local keys = {}
                for k in pairs(e) do keys[#keys + 1] = tostring(k) end
                error("bad quote entry, keys: " .. table.concat(keys, ","))
            end
            local container = ConvertStringTo64Bit(tostring(cont))
            local ship = field(e, "ship")
            local shipid = ship and ConvertStringTo64Bit(tostring(ship)) or 0
            local total, hull, items, ratio = quote_one(container, shipid, macro, tonumber(field(e, "level")) or 0.5)
            if (shipid == 0 and hull <= 0) or total <= 0 then
                error(string.format("zero price for %s at %s (hull %s, total %s, items %s)",
                    macro, tostring(container), tostring(hull), tostring(total), tostring(items)))
            end
            r.total, r.hull, r.items, r.ratio, r.ok = total, hull, items, ratio, 1
        end)
        if not ok then
            DebugError("AI_Comms quote error: " .. tostring(err))
        end
        table.insert(out, r)
    end
    raise("quote", out)
end

------------------------------------------------------------------------
-- 给空间站派经理（M17 续）：和游戏的船员调动界面一样（menu_map.lua buttonCrewTransferConfirm）——
-- 从玩家船上的船员（服务人员/陆战队）里挑管理技能最高的人，AssignHiredActor(人, 站, "manager")，
-- 这个人会自己坐飞船过去上任。MD 写 $ai_comms_mgr = table[$station, $ships = [候选船...]]，
-- 结果用 "manager" 事件交回：{ ok, name, ship, station, skill(0-100), reason }
------------------------------------------------------------------------
function L.AssignManager()
    local req = GetNPCBlackboard(L.player_id, "$ai_comms_mgr")
    SetNPCBlackboard(L.player_id, "$ai_comms_mgr", nil)
    local function field(e, name)
        local v = e["$" .. name]
        if v == nil then v = e[name] end
        return v
    end
    local r = { ok = 0, reason = T(7, "没有合适的船员") }
    local ok, err = pcall(function()
        local ffi = require("ffi")
        local C = ffi.C
        pcall(ffi.cdef, "typedef uint64_t NPCSeed;")
        pcall(ffi.cdef, "typedef struct { UniverseID entity; UniverseID personcontrollable; NPCSeed personseed; } GenericActor;")
        pcall(ffi.cdef, "typedef struct { const char* name; int32_t skilllevel; uint32_t amount; } RoleTierData;")
        pcall(ffi.cdef, "const char* AssignHiredActor(GenericActor actor, UniverseID targetcontrollableid, const char* postid, const char* roleid, bool checkonly);")
        pcall(ffi.cdef, "uint32_t GetRoleTiers(RoleTierData* result, uint32_t resultlen, UniverseID controllableid, const char* role);")
        pcall(ffi.cdef, "uint32_t GetRoleTierNPCs(NPCSeed* result, uint32_t resultlen, UniverseID controllableid, const char* role, int32_t skilllevel);")
        pcall(ffi.cdef, "int32_t GetPersonCombinedSkill(UniverseID controllableid, NPCSeed person, const char* role, const char* postid);")
        pcall(ffi.cdef, "const char* GetPersonName(NPCSeed person, UniverseID controllableid);")
        if type(req) ~= "table" then error("no request") end
        local station = ConvertStringTo64Bit(tostring(field(req, "station")))
        r.station = tostring(GetComponentData(station, "name") or "")
        local best, bestship, bestskill = nil, nil, -1
        for _, sh in ipairs(field(req, "ships") or {}) do
            local ship = ConvertStringTo64Bit(tostring(sh))
            for _, role in ipairs({ "service", "marine" }) do
                local tiers = ffi.new("RoleTierData[?]", 16)
                local ntiers = tonumber(C.GetRoleTiers(tiers, 16, ship, role)) or 0
                do
                    for t = 0, ntiers - 1 do
                        local n = tonumber(tiers[t].amount) or 0
                        if n > 0 then
                            local seeds = ffi.new("NPCSeed[?]", n)
                            n = C.GetRoleTierNPCs(seeds, n, ship, role, tiers[t].skilllevel)
                            for k = 0, n - 1 do
                                local sk = tonumber(C.GetPersonCombinedSkill(ship, seeds[k], nil, "manager")) or 0
                                if sk > bestskill then
                                    best, bestship, bestskill = seeds[k], ship, sk
                                end
                            end
                        end
                    end
                end
            end
        end
        if not best then error(T(8, "候选船上都没有服务人员或陆战队")) end
        local actor = ffi.new("GenericActor", { entity = 0, personcontrollable = bestship, personseed = best })
        local why = ffi.string(C.AssignHiredActor(actor, station, "manager", nil, true))
        if why ~= "" then
            r.reason = why
            return
        end
        r.name = ffi.string(C.GetPersonName(best, bestship))
        r.ship = tostring(GetComponentData(bestship, "name") or "")
        r.skill = bestskill
        C.AssignHiredActor(actor, station, "manager", nil, false)
        r.ok = 1
    end)
    if not ok then
        r.reason = tostring(err)
        DebugError("AI_Comms manager error: " .. tostring(err))
    end
    raise("manager", r)
end

------------------------------------------------------------------------
-- 卖船（P0-3b2）：和游戏船坞界面同一个流程 —— C.SellPlayerShip(ship, shipyard) 转交所有权；
-- 钱由 MD 在拿到结果后用 transfer_money 从船坞账户付给玩家（和原版“卖船款由船坞支付”一致）。
-- MD 写 $ai_comms_sell = table[$ship, $yard]，结果用 "sell" 事件交回：{ ok, price, ship, yard, reason }
------------------------------------------------------------------------
function L.DoSell()
    local req = GetNPCBlackboard(L.player_id, "$ai_comms_sell")
    SetNPCBlackboard(L.player_id, "$ai_comms_sell", nil)
    local function field(e, name)
        local v = e["$" .. name]
        if v == nil then v = e[name] end
        return v
    end
    local r = { ok = 0, reason = T(9, "没有要卖的船") }
    local ok, err = pcall(function()
        local ffi = require("ffi")
        local C = ffi.C
        pcall(ffi.cdef, "typedef uint64_t UniverseID;")
        pcall(ffi.cdef, "void SellPlayerShip(UniverseID shipid, UniverseID shipyardid);")
        if type(req) ~= "table" then error("no request") end
        local ship = ConvertStringTo64Bit(tostring(field(req, "ship")))
        local yard = ConvertStringTo64Bit(tostring(field(req, "yard")))
        if ship == 0 or yard == 0 then error("bad ids") end
        local price = 0
        if type(GetTotalValue) == "function" then
            price = tonumber(GetTotalValue(ship, true, yard)) or 0
        end
        C.SellPlayerShip(ship, yard)
        -- 评审 B2：SellPlayerShip 没有返回值，卖没卖成要回查归属，否则会出现“钱付了、船还在”
        local stillowned = GetComponentData(ship, "isplayerowned")
        if stillowned then
            error("ship is still player-owned after sale")
        end
        r.ok = 1
        r.price = price
        r.ship = tostring(field(req, "ship"))
        r.yard = tostring(field(req, "yard"))
    end)
    if not ok then
        r.reason = tostring(err)
        DebugError("AI_Comms sell error: " .. tostring(err))
    end
    raise("sell", r)
end

------------------------------------------------------------------------
-- 船员调动（P0-3b2）：从 A 船挑服务人员/陆战队，用游戏自己的 AssignHiredActor 调到 B 船
-- （和派经理同一个接口；先 checkonly 拿失败原因，成功再执行）。
-- MD 写 $ai_comms_crew = table[$from, $to, $count, $role]，结果用 "crew" 事件交回：{ ok, count, from, to, reason }
------------------------------------------------------------------------
function L.TransferCrew()
    local req = GetNPCBlackboard(L.player_id, "$ai_comms_crew")
    SetNPCBlackboard(L.player_id, "$ai_comms_crew", nil)
    local function field(e, name)
        local v = e["$" .. name]
        if v == nil then v = e[name] end
        return v
    end
    local r = { ok = 0, count = 0, reason = T(7, "没有合适的船员") }
    local ok, err = pcall(function()
        local ffi = require("ffi")
        local C = ffi.C
        pcall(ffi.cdef, "typedef uint64_t NPCSeed;")
        pcall(ffi.cdef, "typedef struct { UniverseID entity; UniverseID personcontrollable; NPCSeed personseed; } GenericActor;")
        pcall(ffi.cdef, "typedef struct { const char* name; int32_t skilllevel; uint32_t amount; } RoleTierData;")
        pcall(ffi.cdef, "const char* AssignHiredActor(GenericActor actor, UniverseID targetcontrollableid, const char* postid, const char* roleid, bool checkonly);")
        pcall(ffi.cdef, "uint32_t GetRoleTiers(RoleTierData* result, uint32_t resultlen, UniverseID controllableid, const char* role);")
        pcall(ffi.cdef, "uint32_t GetRoleTierNPCs(NPCSeed* result, uint32_t resultlen, UniverseID controllableid, const char* role, int32_t skilllevel);")
        if type(req) ~= "table" then error("no request") end
        local from = ConvertStringTo64Bit(tostring(field(req, "from")))
        local to = ConvertStringTo64Bit(tostring(field(req, "to")))
        local want = tonumber(field(req, "count")) or 1
        if want < 1 then want = 1 end
        -- 评审 B3：用户指定了 role 就只调这种；没指定就服务人员优先、其次陆战队
        local wanted = tostring(field(req, "role") or "")
        local roles = { "service", "marine" }
        if wanted == "service" or wanted == "marine" then roles = { wanted } end
        local donen, lastreason = 0, ""
        for _, role in ipairs(roles) do
            if donen >= want then break end
            local tiers = ffi.new("RoleTierData[?]", 16)
            local ntiers = tonumber(C.GetRoleTiers(tiers, 16, from, role)) or 0
            for t = 0, ntiers - 1 do
                if donen >= want then break end
                local n = tonumber(tiers[t].amount) or 0
                if n > 0 then
                    local seeds = ffi.new("NPCSeed[?]", n)
                    n = tonumber(C.GetRoleTierNPCs(seeds, n, from, role, tiers[t].skilllevel)) or 0
                    for k = 0, n - 1 do
                        if donen >= want then break end
                        local actor = ffi.new("GenericActor", { entity = 0, personcontrollable = from, personseed = seeds[k] })
                        -- 评审 B3：按身份调动时 postid 传 ""（原版 role 分配也是 ""），不能传 nil
                        local why = ffi.string(C.AssignHiredActor(actor, to, "", role, true))
                        if why ~= "" then
                            lastreason = why
                        else
                            C.AssignHiredActor(actor, to, "", role, false)
                            donen = donen + 1
                        end
                    end
                end
            end
        end
        r.ok = donen > 0 and 1 or 0
        r.count = donen
        r.ship = tostring(field(req, "from"))
        r.to = tostring(field(req, "to"))
        if donen == 0 then r.reason = lastreason ~= "" and lastreason or T(10, "没有可调动的船员") end
    end)
    if not ok then
        r.reason = tostring(err)
        DebugError("AI_Comms crew error: " .. tostring(err))
    end
    raise("crew", r)
end

-- 热键 / 命令要开关面板时先问一下：面板现在开着吗
function L.PanelState()
    raise("panel_state", panel_is_open() and 1 or 0)
end

-- DEV-BEGIN
------------------------------------------------------------------------
-- 开发测试通道（2026-11-12）：让 Claude 不用玩家动手就能在游戏里发聊天命令、看结果。
-- 发布包里会去掉 DEV-BEGIN 到 DEV-END 之间的内容（tools/make_release.py）。
--   管道 x4_ai_comms_dev，由管道服务里的 ai_comms_core/devchan.py 提供；
--   只有开发者电脑上有 X4-MOD\_deps\dev_io 文件夹时 Python 才会开这条管道，普通玩家连不上、什么都不发生。
--   Python → 游戏： "<编号>|chat|<文字>"  等于在聊天窗口输入这行字（/refreshmd、/aitest、/gov、对 NPC 说的话…）
--                    "<编号>|ping|"         → 回 "pong|<编号>"
--   游戏 → Python： "hello|<语言>"、"ack|<编号>"、"chat|<Mod 打印到聊天窗口的每一行>"、"err|<编号>|<原因>"
-- 注意：管道接口在回调里再排新的读写会和它自己的清理打架，所以断线重连、延迟执行都放在每帧回调 DevFrame 里。
------------------------------------------------------------------------
local Dev = { pipe = "x4_ai_comms_dev", up = false, connecting = false, next_try = 0, since = 0, queue = {}, hooked = false }
M.Dev = Dev

local function dev_now()
    local f = rawget(_G, "GetCurRealTime")
    if type(f) == "function" then
        local ok, t = pcall(f)
        if ok and type(t) == "number" then return t end
    end
    return 0
end

function L.DevLost()
    local now = dev_now()
    Dev.up = false
    Dev.connecting = false
    -- 刚加载 / 刚断开的两分钟内 5 秒试一次（/reloadui、读档之后尽快连回去），之后 30 秒一次
    Dev.next_try = now + ((now - Dev.since < 120) and 5 or 30)
end

function L.DevWritten(res)
    if res ~= "SUCCESS" then L.DevLost() end
end

local function dev_send(msg)
    if Dev.up and Dev.P then
        Dev.P.Schedule_Write(Dev.pipe, L.DevWritten, msg)
    end
end

function L.DevOnPrint(_, text)
    if Dev.up then dev_send("chat|" .. tostring(text)) end
end

-- 等于玩家在聊天窗口输入 text
function L.DevChat(text)
    if text:sub(1, 1) == "/" then
        local name, param = text:match("^/(%S+)%s*(.-)%s*$")
        ExecuteDebugCommand(name, param or "")
    else
        local terms = {}
        for w in text:gmatch("%S+") do terms[#terms + 1] = w end
        AddUITriggeredEvent("Chat_Window_API", "text_entered", { terms = terms, text = text })
    end
end

function L.DevHandle(msg)
    local id, kind, text = tostring(msg):match("^([^|]*)|([^|]*)|(.*)$")
    if not id then return end
    if kind == "ping" then
        dev_send("pong|" .. id)
    elseif kind == "chat" then
        -- 先回执再执行：/reloadui 会把整个 Lua 环境重建，回执晚了就发不出去
        dev_send("ack|" .. id)
        Dev.queue[#Dev.queue + 1] = { at = dev_now() + 0.3, id = id, text = text }
    else
        dev_send("err|" .. id .. "|unknown kind " .. tostring(kind))
    end
end

function L.DevRead(msg)
    if msg == nil or msg == "ERROR" then
        L.DevLost()
        return
    end
    Dev.P.Schedule_Read(Dev.pipe, L.DevRead, false)
    local ok, err = pcall(L.DevHandle, msg)
    if not ok then dev_send("err||" .. tostring(err)) end
end

function L.DevHello(res)
    if res ~= "SUCCESS" then
        L.DevLost()
        return
    end
    Dev.up = true
    Dev.connecting = false
    Dev.since = dev_now()
    if not Dev.hooked then
        Dev.hooked = true
        RegisterEvent("Chat_Window_API.Print", L.DevOnPrint)
    end
    Dev.P.Schedule_Read(Dev.pipe, L.DevRead, false)
end

function L.DevFrame()
    local now = dev_now()
    if not Dev.up and not Dev.connecting and now >= Dev.next_try then
        Dev.connecting = true
        Dev.P.Schedule_Write(Dev.pipe, L.DevHello, "hello|" .. tostring(L.Lang()))
    end
    while Dev.queue[1] and now >= Dev.queue[1].at do
        local q = table.remove(Dev.queue, 1)
        local ok, err = pcall(L.DevChat, q.text)
        if not ok then dev_send("err|" .. tostring(q.id) .. "|" .. tostring(err)) end
    end
end

function L.DevInit()
    local okp, P = pcall(require, "extensions.sn_mod_support_apis.ui.named_pipes.Pipes")
    local okt, Tm = pcall(require, "extensions.sn_mod_support_apis.ui.time.Interface")
    if not (okp and okt and type(P) == "table" and type(Tm) == "table"
            and P.Schedule_Write and P.Schedule_Read and Tm.Register_NewFrame_Callback) then
        return
    end
    if P.winpipe_loaded == false then return end
    Dev.P, Dev.T = P, Tm
    Dev.since = dev_now()
    Dev.next_try = Dev.since + 3
    Tm.Register_NewFrame_Callback(L.DevFrame)
end
-- DEV-END

function L.Init()
    local ffi = require("ffi")
    local C = ffi.C
    -- 其他 Mod 可能已经声明过，重复声明会报错，所以用 pcall
    pcall(ffi.cdef, "typedef uint64_t UniverseID;")
    pcall(ffi.cdef, "UniverseID GetPlayerID(void);")
    L.player_id = ConvertStringTo64Bit(tostring(C.GetPlayerID()))

    RegisterEvent("AIComms.Encode", L.Encode)
    RegisterEvent("AIComms.Decode", L.Decode)
    RegisterEvent("AIComms.FocusInput", L.FocusInput)
    RegisterEvent("AIComms.PanelState", L.PanelState)
    RegisterEvent("AIComms.Quote", L.Quote)
    RegisterEvent("AIComms.AssignManager", L.AssignManager)
    RegisterEvent("AIComms.Sell", L.DoSell)
    RegisterEvent("AIComms.TransferCrew", L.TransferCrew)
    -- DEV-BEGIN
    RegisterEvent("AIComms.TestBP", L.TestBP)
    -- DEV-END
    RegisterEvent("AIComms.Fallback", L.Fallback)
    raise("lua_ready", 1)
    -- 开发测试通道（发布包里没有 L.DevInit）
    if L.DevInit then pcall(L.DevInit) end
end

M.L = L

-- 在游戏里运行时注册初始化；在外部测试时只返回模块
if Register_OnLoad_Init then
    Register_OnLoad_Init(L.Init, "extensions.ai_comms.ui.ai_comms")
end

return M
