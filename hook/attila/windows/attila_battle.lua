-- attila_battle.lua: the battle side of the Attila hook (attila_hook_win.c).
--
-- The hook runs this file in each battle's script environment right after it is built: before a historical
-- battle's own scripts load, and before the battle's phases start.
--
-- From the hook:
--   rome_ai_send(line)    queue one protocol line (JSON, no newline) for the server
--   rome_ai_recv()        the next line from the server, or nil
--   rome_ai_morale(unit)  morale value, morale state (1..7) and the engine unit's address (a hex string), or nil
--
-- Things about this Lua that are easy to get wrong:
-- - Numbers are 32-bit floats (Attila builds Lua with lua_Number = float): integers are exact only up to 2^24.
-- - Engine objects are userdata. tostring() of an alliance or army differs between calls; compare them with ==.
-- - Battle scripts keep their globals in their own environment, not in _G.
-- - Timers and phase handlers are called by global function name. Timers run in battle time: they stop while the
--   game is paused and run faster at a higher battle speed.
-- - The engine keeps only one phase handler.

local TICK_MS = 500
local MORALE_FULL = 70 -- engine morale value sent as 1.0: a fresh unit is about 45, the best seen about 70

-- ----------------------------------------------------------------------------------------------------------------
-- protocol helpers

local function json_string(s)
    s = string.gsub(tostring(s), '[%c"\\]', function(c)
        if c == '"' or c == "\\" then return "\\" .. c end
        return string.format("\\u%04x", string.byte(c))
    end)
    return '"' .. s .. '"'
end

-- fields: list of { key, value }; nil values are left out, so optional protocol fields keep their defaults
local function json_object(fields)
    local parts = {}
    for _, kv in ipairs(fields) do
        local k, v = kv[1], kv[2]
        local t = type(v)
        if t == "number" and v == math.floor(v) then
            parts[#parts + 1] = string.format('"%s":%d', k, v)
        elseif t == "number" then
            parts[#parts + 1] = string.format('"%s":%.2f', k, v)
        elseif t == "boolean" then
            parts[#parts + 1] = string.format('"%s":%s', k, tostring(v))
        elseif t == "string" then
            parts[#parts + 1] = string.format('"%s":%s', k, json_string(v))
        elseif t == "table" then
            parts[#parts + 1] = string.format('"%s":%s', k, v.raw)
        end
    end
    return "{" .. table.concat(parts, ",") .. "}"
end

local function raw(json) return { raw = json } end

local function send_log(msg)
    rome_ai_send(json_object({ { "type", "log" }, { "msg", msg } }))
end

-- Engine calls fail with a Lua error on a bad argument or a unit that is gone; none may stop the battle script.
local function try(obj, method, ...)
    if obj == nil then return nil end
    local ok, fn = pcall(function() return obj[method] end)
    if not ok or type(fn) ~= "function" then return nil end
    local ok2, a, b, c = pcall(fn, obj, ...)
    if ok2 then return a, b, c end
    return nil
end

-- ----------------------------------------------------------------------------------------------------------------
-- phase handler

-- A historical battle's own script registers its phase handler after this script, which would replace ours. Its
-- registration is taken over here, and its handler is called from ours. The handler is a global of the battle
-- script's own environment, so it is looked up in the environments of the registering code. getfenv raises an
-- error on a tail call level, and the battle manager reaches this method through one, so each level is tried with
-- pcall. A wrapper that raises inside a battle script breaks the script's set-up without any message on screen.
local script_phase_handlers = {}

local function method_table(m)
    if type(m.__index) == "table" then return m.__index end
    return m
end

-- Every engine class's metatable is in the Lua registry, with its methods in an __index table.
local function find_metatable(has_method)
    for _, v in pairs(debug.getregistry()) do
        if type(v) == "table" then
            local ok, found = pcall(function() return method_table(v)[has_method] ~= nil end)
            if ok and found then return v end
        end
    end
end

local function take_over_phase_registration()
    local battle_mt = find_metatable("register_battle_phase_handler")
    if not battle_mt then
        send_log("battle metatable not found: a historical battle's phase handler would replace ours")
        return
    end
    local t = method_table(battle_mt)
    local register = t.register_battle_phase_handler
    t.register_battle_phase_handler = function(self, name, ...)
        if name == "rome_ai_phase" then return register(self, name, ...) end
        pcall(function()
            local envs = {}
            for level = 3, 12 do
                local ok, env = pcall(getfenv, level)
                if ok and type(env) == "table" then envs[#envs + 1] = env end
            end
            envs[#envs + 1] = _G
            script_phase_handlers[#script_phase_handlers + 1] = { name = name, envs = envs }
        end)
    end
end

local function call_script_phase_handlers(event)
    for _, h in ipairs(script_phase_handlers) do
        local fn
        for _, env in ipairs(h.envs) do
            fn = env[h.name]
            if type(fn) == "function" then break end
        end
        if type(fn) == "function" then
            local ok, err = pcall(fn, event)
            if not ok then send_log("battle script phase handler " .. h.name .. " failed: " .. tostring(err)) end
        else
            send_log("battle script phase handler " .. h.name .. " not found")
        end
    end
end

-- ----------------------------------------------------------------------------------------------------------------
-- units

local battle = nil
local player_alliance = nil -- 1-based game alliance of the player (battle:local_alliance())
local tick_count = 0

-- Unit ids as in the Rome hook: (side + 1) * 10000 + army * 100 + n, with side 0 for the player and 1 for the AI.
-- A unit keeps its id for the whole battle, keyed by its engine address: the position in its army's list is not
-- stable. A reinforcement gets a new engine object when it arrives, and so a new id.
local ids = {}       -- engine address -> id
local next_n = {}    -- "side.army" -> last n given

local function unit_id(side, army, unit, index)
    local _, _, addr = rome_ai_morale(unit)
    local key = addr or (side .. "." .. army .. "." .. index)
    if not ids[key] then
        local k = side .. "." .. army
        next_n[k] = (next_n[k] or 0) + 1
        ids[key] = (side + 1) * 10000 + army * 100 + next_n[k]
    end
    return ids[key]
end

-- The game's unit classes (unit:unit_class()), as protocol category and class.
local CLASSES = {
    inf_mel = { "infantry", "other" },
    inf_spr = { "infantry", "spearmen" },
    inf_pik = { "infantry", "spearmen" },
    inf_mis = { "missile", "missile" },
    cav_mel = { "cavalry", "light" },
    cav_shk = { "cavalry", "heavy" },
    cav_mis = { "cavalry", "missile" },
    art_fld = { "siege", "other" },
    art_fix = { "siege", "other" },
    art_siege = { "siege", "other" },
}
local unknown_classes = {}

local function classify(unit)
    local c = try(unit, "unit_class")
    local entry = CLASSES[c]
    if not entry then
        if c and not unknown_classes[c] then
            unknown_classes[c] = true
            send_log("unknown unit class " .. tostring(c) .. " (" .. tostring(try(unit, "type")) .. ")")
        end
        return "other", "other", c
    end
    return entry[1], entry[2], c
end

local MORALE_STATES = { "impetuous", "eager", "confident", "steady", "shaken", "broken", "shattered" }

local function action(unit)
    if try(unit, "is_routing") then return "routing" end
    if try(unit, "is_moving_fast") then return "running" end
    if try(unit, "is_moving") then return "moving" end
    return "idle"
end

local function unit_json(side, army, index, unit)
    local category, cls, game_class = classify(unit)
    local value, state = rome_ai_morale(unit)
    local morale
    if value then
        morale = math.max(0, math.min(1, value / MORALE_FULL))
    else
        morale = try(unit, "is_routing") and 0 or 1
    end
    local pos = try(unit, "position")
    local range = try(unit, "missile_range")
    return json_object({
        { "id", unit_id(side, army, unit, index) },
        { "alliance", side },
        { "name", try(unit, "type") or "unknown" },
        { "category", category },
        { "class", cls },
        { "game_class", game_class },
        { "x", try(pos, "get_x") or 0 },
        { "y", try(pos, "get_z") or 0 },
        { "heading", try(unit, "bearing") or 0 }, -- degrees, 0 = +z, clockwise: the protocol's convention
        { "soldiers", try(unit, "number_of_men_alive") or 0 },
        { "max_soldiers", try(unit, "initial_number_of_men") or 0 },
        { "morale", morale },
        { "morale_state", state and MORALE_STATES[state] },
        { "fatigue", 0 },
        { "range_m", range and range > 0 and range or nil },
        { "action", action(unit) },
    })
end

-- Calls fn(side, army index, unit index, unit) for every unit on the field. side: 0 player, 1 AI.
local function each_unit(fn)
    local alliances = try(battle, "alliances")
    for a = 1, (try(alliances, "count") or 0) do
        local side = (a == player_alliance) and 0 or 1
        local armies = try(try(alliances, "item", a), "armies")
        for r = 1, (try(armies, "count") or 0) do
            local units = try(try(armies, "item", r), "units")
            for u = 1, (try(units, "count") or 0) do
                local unit = try(units, "item", u)
                if unit then fn(side, r, u, unit) end
            end
        end
    end
end

-- ----------------------------------------------------------------------------------------------------------------
-- messages

local function send_state()
    local units = {}
    each_unit(function(side, r, u, unit)
        local ok, line = pcall(unit_json, side, r, u, unit)
        if ok then units[#units + 1] = line else send_log("unit " .. side .. "." .. r .. "." .. u .. ": " .. tostring(line)) end
    end)
    rome_ai_send(json_object({
        { "type", "state" },
        { "t", tick_count * TICK_MS / 1000 },
        { "stage", 5 }, -- the battle runs: the server plans only outside Rome's deployment stages 1 to 4
        { "units", raw("[" .. table.concat(units, ",") .. "]") },
    }))
end

-- Orders are logged, not yet carried out. The first message of each type is logged in full, then counts every 10 s.
local received = {}

local function read_server()
    while true do
        local line = rome_ai_recv()
        if not line then break end
        local kind = string.match(line, '"type"%s*:%s*"([%w_]+)"') or "?"
        if not received[kind] then send_log("received " .. string.sub(line, 1, 300)) end
        received[kind] = (received[kind] or 0) + 1
    end
    if tick_count % 20 == 0 then
        local parts = {}
        for kind, n in pairs(received) do parts[#parts + 1] = kind .. " " .. n end
        if #parts > 0 then send_log("received so far: " .. table.concat(parts, ", ")) end
    end
end

function rome_ai_tick()
    tick_count = tick_count + 1
    local ok, err = pcall(function()
        read_server()
        send_state()
    end)
    if not ok then send_log("tick failed: " .. tostring(err)) end
end

local function on_phase(name)
    if name == "Startup" then
        player_alliance = try(battle, "local_alliance")
    elseif name == "Deployed" then
        rome_ai_send(json_object({ { "type", "battle_start" }, { "ai_alliance", 1 } }))
        battle:register_repeating_timer("rome_ai_tick", TICK_MS)
    elseif name == "Complete" then
        rome_ai_send(json_object({ { "type", "battle_end" } }))
    end
end

function rome_ai_phase(event)
    local ok, name = pcall(function() return event:get_name() end)
    send_log("phase " .. tostring(name))
    if ok then
        local ok2, err = pcall(on_phase, name)
        if not ok2 then send_log("phase " .. tostring(name) .. " failed: " .. tostring(err)) end
    end
    call_script_phase_handlers(event)
end

take_over_phase_registration()
local ok, err = pcall(function()
    battle = empire_battle:new()
    battle:register_battle_phase_handler("rome_ai_phase")
end)
send_log("battle script loaded" .. (ok and "" or ("; phase handler failed: " .. tostring(err))))
