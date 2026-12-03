-- attila_battle.lua: the battle side of the Attila hook (attila_hook_win.c).
--
-- The hook runs this file in each battle's script environment right after it is built: before a historical
-- battle's own scripts load, and before the battle's phases start.
--
-- From the hook:
--   rome_ai_send(line)    queue one protocol line (JSON, no newline) for the server
--   rome_ai_recv()        the next line from the server, or nil
--   rome_ai_morale(unit)  morale value, morale state (1..7) and the engine unit's address (a hex string), or nil
--   rome_ai_defends(alliance)  whether the alliance defends in this battle, or nil
--   rome_ai_general(army)  the engine address of the army's general's unit, or nil
--   rome_ai_battle_type()  0 land, 6 siege, 9 minor settlement, 11 naval, or nil
--   rome_ai_melee(unit)   the engine addresses of the units in melee contact with the unit, or nothing
--   rome_ai_attack(unit)  the engine address of the unit its current order attacks, whether the attack is ranged
--                         and whether it is at a run, or nil
--   rome_ai_move(unit)    the x and z its current order moves it to and whether it is at a run, or nil
--   rome_ai_connected()   whether the server is connected
--
-- Things about this Lua that are easy to get wrong:
-- - Numbers are 32-bit floats (Attila builds Lua with lua_Number = float): integers are exact only up to 2^24.
-- - Engine objects are userdata. tostring() of an alliance or army differs between calls; compare them with ==.
-- - Battle scripts keep their globals in their own environment, not in _G.
-- - Timers and phase handlers are called by global function name. Timers run in battle time: they stop while the
--   game is paused and run faster at a higher battle speed.
-- - The engine keeps only one phase handler.

local TICK_MS = 500
local MORALE_FULL = 70 -- engine morale value sent as 1.0: a fresh unit is about 45, about 70 at best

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

-- Decodes the server's JSON lines: objects, arrays, strings, numbers, true, false, null (as nil).
-- It scans bytes and uses no Lua patterns: string.find with a pattern does not work in Attila's Lua.
local function json_decode(text)
    local pos = 1
    local byte, sub = string.byte, string.sub
    local SPACE = { [32] = true, [9] = true, [10] = true, [13] = true }
    local NUMBER = {}
    local digits = "0123456789+-.eE"
    for i = 1, #digits do NUMBER[byte(digits, i)] = true end
    local ESCAPES = { n = "\n", t = "\t", r = "\r", b = "\b", f = "\f" }
    local value

    local function ws()
        while SPACE[byte(text, pos)] do pos = pos + 1 end
    end
    local function expect(c)
        ws()
        if sub(text, pos, pos) ~= c then error("expected " .. c .. " at " .. pos) end
        pos = pos + 1
    end
    local function str()
        expect('"')
        local out = {}
        while true do
            local c = sub(text, pos, pos)
            if c == "" then error("unterminated string") end
            pos = pos + 1
            if c == '"' then return table.concat(out) end
            if c == "\\" then
                local e = sub(text, pos, pos)
                if e == "u" then
                    local code = tonumber(sub(text, pos + 1, pos + 4), 16) or 63
                    out[#out + 1] = code < 128 and string.char(code) or "?"
                    pos = pos + 5
                else
                    out[#out + 1] = ESCAPES[e] or e
                    pos = pos + 1
                end
            else
                out[#out + 1] = c
            end
        end
    end
    local function word(w, v)
        if sub(text, pos, pos + #w - 1) ~= w then error("bad JSON at " .. pos) end
        pos = pos + #w
        return v
    end
    function value()
        ws()
        local c = sub(text, pos, pos)
        if c == "{" then
            pos = pos + 1
            local t = {}
            ws()
            if sub(text, pos, pos) == "}" then pos = pos + 1; return t end
            repeat
                local k = str()
                expect(":")
                t[k] = value()
                ws()
                c = sub(text, pos, pos)
                pos = pos + 1
            until c ~= ","
            if c ~= "}" then error("expected } at " .. (pos - 1)) end
            return t
        elseif c == "[" then
            pos = pos + 1
            local t = {}
            ws()
            if sub(text, pos, pos) == "]" then pos = pos + 1; return t end
            repeat
                t[#t + 1] = value()
                ws()
                c = sub(text, pos, pos)
                pos = pos + 1
            until c ~= ","
            if c ~= "]" then error("expected ] at " .. (pos - 1)) end
            return t
        elseif c == '"' then
            return str()
        elseif c == "t" then
            return word("true", true)
        elseif c == "f" then
            return word("false", false)
        elseif c == "n" then
            return word("null", nil)
        end
        local start = pos
        while NUMBER[byte(text, pos)] do pos = pos + 1 end
        local n = tonumber(sub(text, start, pos - 1))
        if not n then error("bad JSON at " .. start) end
        return n
    end
    return value()
end

local function send_log(msg)
    rome_ai_send(json_object({ { "type", "log" }, { "msg", msg } }))
end

-- Engine calls fail with a Lua error on a bad argument or a unit that is gone; none may stop the battle script.
-- Returns exactly one value: engine methods check their argument count, and try(...) as the last argument of a
-- call would otherwise pass every extra return value as a nil argument.
local function try(obj, method, ...)
    if obj == nil then return nil end
    local ok, fn = pcall(function() return obj[method] end)
    if not ok or type(fn) ~= "function" then return nil end
    local ok2, result = pcall(fn, obj, ...)
    if ok2 then return result end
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
-- rome_ai_fatigue: the soldiers' average fatigue up to FATIGUE_MAX, and their most common label 0 .. 5
local FATIGUE_MAX = 10000
local FATIGUE_STATES = { "fresh", "active", "winded", "tired", "very tired", "exhausted" }

-- The ability keys the server knows, from its "abilities" message. can_perform_special_ability is true for each
-- ability of the unit's type, also while it is active or recharging, so each unit is asked once.
local ability_keys
local unit_abilities = {} -- unit id -> its ability keys as a JSON array, false for none

local function abilities(id, unit)
    if not ability_keys then return nil end
    if unit_abilities[id] == nil then
        local keys = {}
        for _, key in ipairs(ability_keys) do
            if try(unit, "can_perform_special_ability", key) == true then keys[#keys + 1] = json_string(key) end
        end
        unit_abilities[id] = #keys > 0 and raw("[" .. table.concat(keys, ",") .. "]")
    end
    return unit_abilities[id]
end

local function action(unit, foe)
    if try(unit, "is_routing") then return "routing" end
    if foe then return "melee" end
    if try(unit, "is_moving_fast") then return "running" end
    if try(unit, "is_moving") then return "moving" end
    return "idle"
end

local seen_at = {} -- engine address -> { x, z, side } in the last state

-- Of the enemy units in melee contact, the nearest: the engine lists them in no useful order, so the first can be a
-- unit 35 m away while the unit fights another at 5 m. The list also holds the unit's own side's units pressed
-- against it in a crowded fight; a unit not yet seen counts as an enemy.
local function nearest(x, z, side, ...)
    local best, best_d
    for i = 1, select("#", ...) do
        local addr = select(i, ...)
        local p = seen_at[addr]
        if not (p and p[3] == side) then
            local d = p and (p[1] - x) ^ 2 + (p[2] - z) ^ 2 or 1e18 -- not math.huge: it is nil in the game's Lua
            if not best or d < best_d then best, best_d = addr, d end
        end
    end
    return best
end

local function unit_json(side, army, index, unit, general_addr)
    local category, cls, game_class = classify(unit)
    local id = unit_id(side, army, unit, index)
    local value, state, addr = rome_ai_morale(unit)
    if general_addr and addr == general_addr then category = "general" end
    local morale
    if value then
        morale = math.max(0, math.min(1, value / MORALE_FULL))
    else
        morale = try(unit, "is_routing") and 0 or 1
    end
    local pos = try(unit, "position")
    local x, z = try(pos, "get_x") or 0, try(pos, "get_z") or 0
    if addr then seen_at[addr] = { x, z, side } end
    local range = try(unit, "missile_range")
    local fatigue, label = rome_ai_fatigue(unit)
    local ammo_start = try(unit, "starting_ammo")
    local ammo = ammo_start and ammo_start > 0 and math.max(0, math.min(1, (try(unit, "ammo_left") or 0) / ammo_start)) or nil
    local keys = abilities(id, unit)
    local active, formation
    if keys then active, formation = rome_ai_ability(unit) end
    local foe = nearest(x, z, side, rome_ai_melee(unit))
    local act = action(unit, foe)
    local aim, ranged, attack_run, dest_x, dest_z, move_run
    -- a routing unit keeps its last order in the engine, but no longer follows it
    if act ~= "routing" then
        aim, ranged, attack_run = rome_ai_attack(unit)
        dest_x, dest_z, move_run = rome_ai_move(unit)
    end
    local target = foe or aim
    return json_object({
        { "id", id },
        { "alliance", side },
        { "name", try(unit, "type") or "unknown" },
        { "category", category },
        { "class", cls },
        { "game_class", game_class },
        { "x", x },
        { "y", z },
        { "elevation", try(pos, "get_y") }, -- the engine's vertical axis
        { "heading", try(unit, "bearing") or 0 }, -- degrees, 0 = +z, clockwise: the protocol's convention
        { "soldiers", try(unit, "number_of_men_alive") or 0 },
        { "max_soldiers", try(unit, "initial_number_of_men") or 0 },
        { "morale", morale },
        { "morale_state", state and MORALE_STATES[state] },
        { "fatigue", fatigue and fatigue / FATIGUE_MAX or 0 },
        { "fatigue_state", label and FATIGUE_STATES[label + 1] },
        { "ammo", ammo },
        { "range_m", range and range > 0 and range or nil },
        { "width_m", try(unit, "ordered_width") }, -- the unit's current front width
        { "under_fire", try(unit, "is_under_missile_attack") == true or nil },
        { "abilities", keys or nil },
        { "ability_active", active and active ~= 0 },
        { "special_formation", formation },
        { "action", act },
        { "target", target and ids[target] }, -- none in the first state, before the enemy has an id
        { "order_melee", aim and not ranged or nil },
        { "dest", dest_x and raw(string.format("[%.1f,%.1f]", dest_x, dest_z)) },
        { "order_run", attack_run or move_run or nil },
    }), id, category
end

-- Calls fn(side, army index, unit index, unit, army) for every unit on the field. side: 0 player, 1 AI.
local function each_unit(fn)
    local alliances = try(battle, "alliances")
    for a = 1, (try(alliances, "count") or 0) do
        local side = (a == player_alliance) and 0 or 1
        local armies = try(try(alliances, "item", a), "armies")
        for r = 1, (try(armies, "count") or 0) do
            local army = try(armies, "item", r)
            local units = try(army, "units")
            for u = 1, (try(units, "count") or 0) do
                local unit = try(units, "item", u)
                if unit then fn(side, r, u, unit, army) end
            end
        end
    end
end

-- ----------------------------------------------------------------------------------------------------------------
-- historical battles

-- A historical battle's own script commands the AI army: it puts the units into its own unit controllers when it
-- loads, and creates AI planners (alliance:create_ai_unit_planner()) that order them again every few seconds. Both
-- would override the general and keep the units out of our controllers.
-- So the methods of every unit controller and AI planner are wrapped here, before the battle's scripts load, and
-- every controller and planner a script creates is tagged with the army or alliance that owns it. Once the battle
-- starts, the script's controllers of the AI side are emptied, and from then on the script's calls for the AI side
-- are dropped. Calls for the player's side pass, so cutscenes, objectives and victory conditions keep working.

-- Every call for the AI side is dropped, those that only place units included: the script's controllers are empty
-- by then, and an intro cutscene that teleports an empty controller never ends (the screen stays black).

-- Controller or planner -> { owner = army or alliance, ai = true once known to belong to the AI side }.
-- Owners are compared with ==: tostring of an engine object differs between calls.
local script_objects = setmetatable({}, { __mode = "k" })
local creating_ours = false -- set while this script creates its own controllers, which are never gated
local takeover = false
local ai_owners = {}
local dropped = 0

local function is_ai_owner(owner)
    for _, o in ipairs(ai_owners) do
        local ok, same = pcall(function() return o == owner end)
        if ok and same then return true end
    end
    return false
end

local function tag(obj, owner)
    if not creating_ours then script_objects[obj] = { owner = owner, ai = takeover and is_ai_owner(owner) } end
end

local function gate(mt)
    local t = method_table(mt)
    for name, fn in pairs(t) do
        if type(fn) == "function" and string.sub(name, 1, 2) ~= "__" then
            t[name] = function(self, ...)
                local s = script_objects[self]
                if takeover and s and s.ai then
                    dropped = dropped + 1
                    return nil
                end
                return fn(self, ...)
            end
        end
    end
end

local function wrap_creator(mt, method, on_create)
    local t = method_table(mt)
    local create = t[method]
    t[method] = function(self, ...)
        local obj = create(self, ...)
        if obj ~= nil then on_create(obj, self) end
        return obj
    end
end

local function install_script_gates()
    local uc_mt = find_metatable("goto_location_angle_width")
    local army_mt = find_metatable("create_unit_controller")
    local alliance_mt = find_metatable("create_ai_unit_planner")
    if not (uc_mt and army_mt and alliance_mt) then
        send_log("engine metatables not found: a historical battle's script keeps the AI army")
        return
    end
    gate(uc_mt)
    wrap_creator(army_mt, "create_unit_controller", tag)
    -- The planner's metatable is only known from a planner, so it is gated when the first one is made.
    local planner_gated = false
    wrap_creator(alliance_mt, "create_ai_unit_planner", function(planner, alliance)
        if not planner_gated then
            planner_gated = true
            gate(getmetatable(planner))
        end
        tag(planner, alliance)
    end)
end

local function has_script_objects()
    return next(script_objects) ~= nil
end

-- At Deployed: from here on the AI side is ours. Returns how many script controllers were emptied.
local function start_takeover()
    ai_owners = {}
    local alliances = try(battle, "alliances")
    for a = 1, (try(alliances, "count") or 0) do
        if a ~= player_alliance then
            local alliance = try(alliances, "item", a)
            ai_owners[#ai_owners + 1] = alliance
            local armies = try(alliance, "armies")
            for r = 1, (try(armies, "count") or 0) do ai_owners[#ai_owners + 1] = try(armies, "item", r) end
        end
    end
    takeover = true
    local emptied = 0
    for obj, s in pairs(script_objects) do
        s.ai = is_ai_owner(s.owner)
        if s.ai and getmetatable(obj) and method_table(getmetatable(obj)).clear_all then
            -- the gated methods would drop these two calls for the AI side
            takeover = false
            pcall(function() obj:release_control() end)
            pcall(function() obj:clear_all() end)
            takeover = true
            emptied = emptied + 1
        end
    end
    return emptied
end

-- ----------------------------------------------------------------------------------------------------------------
-- control of the AI army

-- Each AI unit gets its own unit controller. They must exist before deployment ends: the game AI then puts its
-- units into its own groups, and add_units refuses a unit that is in another group. Grouping alone leaves the unit
-- with the game AI; take_control takes it. Whoever gives a unit the last order commands it.
-- Keyed by engine address. A reinforcement is a new engine object when it arrives, and add_units accepts it then.
local controllers = {} -- address -> unit controller
local taken = {}       -- address -> true while we command the unit
local commanded = 1    -- the side the server commands: the AI's army, or the player's (0) when its control message says so
local units_by_id = {} -- protocol id -> { unit, army, addr, category, side }, refreshed every tick

local function address(unit)
    local _, _, addr = rome_ai_morale(unit)
    return addr
end

local function controller(army, unit, addr)
    if controllers[addr] then return controllers[addr] end
    creating_ours = true
    local uc = try(army, "create_unit_controller")
    creating_ours = false
    if not uc then return nil end
    local ok, err = pcall(function() uc:add_units(unit) end)
    if not ok then
        send_log("cannot group unit " .. addr .. ": " .. tostring(err))
        return nil
    end
    controllers[addr] = uc
    return uc
end

local function group_ai_units()
    -- A battle script groups its units when it loads; grouping them first would make its own add_units fail.
    if has_script_objects() and not takeover then return end
    local n = 0
    each_unit(function(side, r, u, unit, army)
        local addr = address(unit)
        if side == 1 and addr and controller(army, unit, addr) then n = n + 1 end
    end)
    send_log("grouped " .. n .. " AI units")
end

local function take(addr)
    if taken[addr] then return true end
    local uc = controllers[addr]
    if uc and pcall(function() uc:take_control() end) then
        taken[addr] = true
        return true
    end
    return false
end

local function release(addr)
    local uc = controllers[addr]
    if uc and taken[addr] then pcall(function() uc:release_control() end) end
    taken[addr] = nil
end

local function release_all(why)
    local n = 0
    for addr in pairs(taken) do
        release(addr)
        n = n + 1
    end
    if n > 0 then send_log("released " .. n .. " units to the game AI: " .. why) end
end

-- ----------------------------------------------------------------------------------------------------------------
-- orders

-- metres per man across the front, as the server's DEFAULT_FILE_SPACING: turns a width in men into metres
local FILE_SPACING = { infantry = 1.2, missile = 1.6, cavalry = 2.4, general = 2.4, siege = 6.0, other = 1.2 }

local function vector(x, y)
    local v = battle_vector:new()
    v:set(x, 0, y)
    return v
end

local function ai_alliance()
    local alliances = try(battle, "alliances")
    return try(alliances, "item", player_alliance == 1 and 2 or 1)
end

local function commanded_alliance()
    if commanded == 0 then return try(try(battle, "alliances"), "item", player_alliance) end
    return ai_alliance()
end

local ORDERS = {}

function ORDERS.move(uc, o, e)
    local dest = vector(o.x, o.y)
    if o.facing or o.width then
        local facing = o.facing or try(e.unit, "bearing") or 0
        local width = o.width and o.width * (FILE_SPACING[e.category] or 1.2) or try(e.unit, "ordered_width") or 30
        uc:goto_location_angle_width(dest, facing, width, o.run == true)
    else
        uc:goto_location(dest, o.run == true)
    end
end

-- attack_unit against a unit the AI cannot see does nothing: the unit just stands. Such targets get a move to
-- where the target is, and the server's next order attacks once it is seen. A unit that would shoot keeps its
-- place instead: the move runs it into the enemy, not into range.
function ORDERS.attack(uc, o, e)
    local target = units_by_id[o.target]
    if not target then error("unknown target " .. tostring(o.target)) end
    if target.unit:is_visible_to_alliance(commanded_alliance()) then
        -- second argument: false makes a missile unit shoot; true is what Attila's own scripts pass
        uc:attack_unit(target.unit, o.melee == true, o.run ~= false)
    elseif o.melee == true or (try(e.unit, "ammo_left") or 0) <= 0 then
        local pos = target.unit:position()
        uc:goto_location(vector(pos:get_x(), pos:get_z()), o.run ~= false)
    end
end

function ORDERS.halt(uc) uc:halt() end
function ORDERS.fire_at_will(uc, o) uc:fire_at_will(o.on == true) end
-- each call switches the ability on, or off when it is active
function ORDERS.special_ability(uc, o) uc:perform_special_ability(o.ability) end

local skipped = {}
local failures = {} -- "cmd: error" -> count; each failure is logged once, then counted

local function order_failed(o, err)
    local key = o.cmd .. ": " .. tostring(err)
    failures[key] = (failures[key] or 0) + 1
    if failures[key] == 1 then send_log("order " .. o.cmd .. " for #" .. tostring(o.unit) .. " failed: " .. tostring(err)) end
end

local function run_order(o)
    local fn = ORDERS[o.cmd]
    if not fn then
        if not skipped[o.cmd] then
            skipped[o.cmd] = true
            send_log("order " .. tostring(o.cmd) .. " is not supported in Attila: skipped")
        end
        return
    end
    local e = units_by_id[o.unit]
    if not e or e.side ~= commanded then return end
    if not controller(e.army, e.unit, e.addr) or not take(e.addr) then return end
    local ok, err = pcall(fn, controllers[e.addr], o, e)
    if not ok then order_failed(o, err) end
end

local function run_control(m)
    if m.unit then
        local e = units_by_id[m.unit]
        if e and e.side == commanded then
            if m.take then take(e.addr) else release(e.addr) end
        end
    elseif m.take then
        local side = m.side or 1
        if side ~= commanded then
            release_all("the server commands the other army")
            commanded = side
            -- the AI army is the game AI's again: a historical battle's script may command it once more
            if side == 0 then takeover = false end
        end
        local n = 0
        for _, e in pairs(units_by_id) do
            if e.side == commanded and controller(e.army, e.unit, e.addr) and take(e.addr) then n = n + 1 end
        end
        send_log("took " .. n .. (commanded == 0 and " units of the player's army" or " AI units"))
    else
        release_all("the server handed the army back")
    end
end

-- ----------------------------------------------------------------------------------------------------------------
-- messages

local function send_state()
    local units, unreadable = {}, {}
    local generals = {} -- "side.army" -> the general's unit address while the general lives
    units_by_id = {}
    each_unit(function(side, r, u, unit, army)
        local key = side .. "." .. r
        if generals[key] == nil then
            generals[key] = try(army, "is_commander_alive") and rome_ai_general(army) or false
        end
        local ok, line, id, category = pcall(unit_json, side, r, u, unit, generals[key] or nil)
        if ok then
            units[#units + 1] = line
            units_by_id[id] = { unit = unit, army = army, addr = address(unit), category = category, side = side }
        else
            send_log("unit " .. side .. "." .. r .. "." .. u .. ": " .. tostring(line))
            local got, uid = pcall(unit_id, side, r, unit, u)
            if got then unreadable[#unreadable + 1] = uid end
        end
    end)
    rome_ai_send(json_object({
        { "type", "state" },
        { "t", tick_count * TICK_MS / 1000 },
        { "stage", 5 }, -- the battle runs: the server plans only outside Rome's deployment stages 1 to 4
        { "units", raw("[" .. table.concat(units, ",") .. "]") },
        -- a destroyed unit also leaves the list: only these ids tell the server that a unit is still there
        { "unreadable", #unreadable > 0 and raw("[" .. table.concat(unreadable, ",") .. "]") or nil },
    }))
end

local function read_server()
    while true do
        local line = rome_ai_recv()
        if not line then break end
        local ok, m = pcall(json_decode, line)
        if not ok or type(m) ~= "table" then
            send_log("bad line from the server (" .. tostring(m) .. "): " .. string.sub(line, 1, 200))
        elseif m.type == "orders" then
            for _, o in ipairs(m.orders or {}) do run_order(o) end
        elseif m.type == "control" then
            run_control(m)
        elseif m.type == "abilities" then
            ability_keys, unit_abilities = m.keys or {}, {}
        end
    end
end

-- battle_start goes out again after a reconnect: a restarted server knows nothing of this battle.
local announced = false

local function announce()
    local defends = rome_ai_defends(try(try(battle, "alliances"), "item", player_alliance))
    local player_is_attacker = nil
    if defends ~= nil then player_is_attacker = not defends end
    rome_ai_send(json_object({ { "type", "battle_start" }, { "ai_alliance", 1 }, { "player_is_attacker", player_is_attacker } }))
    announced = true
end

function rome_ai_tick()
    tick_count = tick_count + 1
    local ok, err = pcall(function()
        if not rome_ai_connected() then
            announced = false
            release_all("the server is gone")
            return
        end
        if not announced then announce() end
        send_state() -- first: orders name units by the ids it assigns
        read_server()
    end)
    if not ok then send_log("tick failed: " .. tostring(err)) end
end

-- Only land battles are commanded. Sieges, settlement and naval battles stay with the game AI, which knows how to
-- use walls, siege equipment and ships.
local LAND_BATTLE = 0
local active = true

-- Once the battle is decided, the loser's strength is exactly 0. A battle ended from the menu has no winner.
local winner

local function decided_winner(phase)
    local alliances = try(battle, "alliances")
    local player = rome_ai_strength(try(alliances, "item", player_alliance))
    local ai = rome_ai_strength(ai_alliance())
    send_log(string.format("%s: strength player %s, AI %s", phase, tostring(player), tostring(ai)))
    if player == 0 and ai and ai > 0 then return 1 end
    if ai == 0 and player and player > 0 then return 0 end
    return nil
end

local function on_phase(name)
    if not active then return end
    if name == "Startup" then
        player_alliance = try(battle, "local_alliance")
        local battle_type = rome_ai_battle_type()
        if battle_type ~= nil and battle_type ~= LAND_BATTLE then
            active = false
            send_log("battle type " .. battle_type .. " is not a land battle: left to the game AI")
            return
        end
        group_ai_units()
    elseif name == "Deployed" then
        if has_script_objects() then
            send_log("historical battle: emptied " .. start_takeover() .. " script controllers of the AI side")
            group_ai_units()
        end
        announce()
        battle:register_repeating_timer("rome_ai_tick", TICK_MS)
    elseif name == "VictoryCountdown" then
        winner = decided_winner(name)
    elseif name == "Complete" then
        if winner == nil then winner = decided_winner(name) end
        release_all("the battle is over")
        if dropped > 0 then send_log("dropped " .. dropped .. " calls of the battle script for the AI side") end
        rome_ai_send(json_object({ { "type", "battle_end" }, { "winner_alliance", winner } }))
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

do -- a decoder that does not work in this Lua is reported at load, before any order is lost
    local ok, m = pcall(json_decode, '{"type":"control","take":true,"n":[1,-2.5]}')
    if not ok or type(m) ~= "table" or m.type ~= "control" or m.take ~= true or m.n[2] ~= -2.5 then
        send_log("JSON decoder self-test failed: " .. tostring(m))
    end
end

-- Battle scripts report their errors with print: "SCRIPT ERROR:" on one line, the message on the next. Both go to
-- the server, so a broken historical battle shows why.
do
    local real_print = print
    local after_error = false
    print = function(...)
        local line = tostring((...))
        if after_error or line == "SCRIPT ERROR:" then pcall(send_log, "battle script: " .. line) end
        after_error = line == "SCRIPT ERROR:"
        return real_print(...)
    end
end

install_script_gates()
take_over_phase_registration()
local ok, err = pcall(function()
    battle = empire_battle:new()
    battle:register_battle_phase_handler("rome_ai_phase")
end)
send_log("battle script loaded" .. (ok and "" or ("; phase handler failed: " .. tostring(err))))
