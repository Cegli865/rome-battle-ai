/* attila_hook (Windows): bridge between Total War: Attila land battles and the external AI process
 * (rome_ai.server).
 *
 * - Loaded as dinput8.dll: empire.retail.dll, which holds all of Attila's game code, imports DINPUT8.dll.
 * - Attila runs battle scripts in Lua 5.1 inside empire.retail.dll, but custom and campaign battles have no script,
 *   so the engine builds no script environment for them. While the server is connected, the hook makes every battle
 *   build one and runs attila_battle.lua in it. That script does the battle work through the engine's own Lua API.
 * - Lua runs only on the game thread; the network thread touches nothing but the two line queues.
 * Env:
 *   ROME_AI_PORT  server port (default 7777)
 */
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* ------------------------------------------------------------------ */
/* the analysed build                                                  */

/* PE link stamp of empire.retail.dll. The DLL uses ASLR, so every address below is an RVA. */
#define EXPECTED_STAMP 0x69ce1786u

/* An environment creates its Lua state lazily, on the first get_state. */
#define RVA_GET_STATE 0x1626350u      /* thiscall void *env_get_state(env): a wrapper whose first field is lua_State* */
#define RVA_BATTLE_ENV_CTOR 0x1b6fa0u /* thiscall battle_env(self, battle, state, script path, 1) */
#define RVA_HAS_SCRIPT 0x0ef750u      /* thiscall uintptr_t first_field(obj): returns *obj; used on the script path */

/* The two places that create a battle's script environment:
 *     if (!battle[+0x64340] && first_field(battle + 0x64128))
 *         env = new battle_env(battle, get_state(battle[+0x64408]), battle + 0x64128, 1);
 * battle + 0x64128 holds the battle's script path, empty for custom and campaign battles. Each site below is a call
 * instruction (E8 rel32) whose target the hook redirects. */
static const uint32_t HAS_SCRIPT_SITES[] = {0x2d217fu, 0x30aed8u};
static const uint32_t BATTLE_ENV_CTOR_SITES[] = {0x2d21adu, 0x30af0cu};

/* Lua 5.1 API (all cdecl). Attila builds Lua with lua_Number = float: numbers are exact only up to 2^24, so addresses go to Lua as strings. */
#define RVA_LOADBUFFER 0x12c7e20u   /* luaL_loadbuffer(L, buf, len, name) */
#define RVA_PCALL 0x12c6b00u        /* lua_pcall(L, nargs, nresults, errfunc) */
#define RVA_TOLSTRING 0x12c7380u    /* lua_tolstring(L, idx, &len) */
#define RVA_TOUSERDATA 0x12c74b0u   /* lua_touserdata(L, idx) */
#define RVA_PUSHNUMBER 0x12c6d00u   /* lua_pushnumber(L, float n) */
#define RVA_PUSHBOOLEAN 0x12c6b80u  /* lua_pushboolean(L, b) */
#define RVA_PUSHLSTRING 0x12c6ca0u  /* lua_pushlstring(L, s, len) */
#define RVA_PUSHCCLOSURE 0x12c6ba0u /* lua_pushcclosure(L, fn, nupvalues) */
#define RVA_SETFIELD 0x12c70d0u     /* lua_setfield(L, idx, k) */
#define LUA_GLOBALSINDEX (-10002)

/* Engine objects behind Lua userdata (units, armies, alliances): the userdata's first dword points to a method
 * wrapper, and the wrapper's +4 points to the engine object. The Lua methods is_routing (RVA 0x1ad220) and
 * is_shattered (0x1ad270) read the morale state field. */
#define OFF_UNIT_MORALE_STATE 0x1f28u /* u32 1..7: impetuous, eager, confident, steady, shaken, broken (routing, can
                                       * rally), shattered (runs off the map, never recovers) */
#define OFF_UNIT_MORALE 0x1f34u       /* s32 current morale value: about 45 for a fresh unit, 70 at best, below 0
                                       * when it routs. +0x1f30 follows it a few seconds later, as the unit card. */
#define OFF_ARMY_GENERAL_UNIT 0x244u /* engine unit of the army's general (its commander's own unit) */
#define OFF_ALLIANCE_DEFENDS 0x65u /* u8: 1 on the defending alliance, 0 on the attacking one; +0x69 is 1 on the
                                    * player's alliance */
#define OFF_ALLIANCE_STRENGTH 0x40u /* f32: the alliance's remaining strength; exactly 0 for the loser once the battle
                                     * is decided (the VictoryCountdown phase) */

/* Fatigue is kept per soldier, not on the unit. The unit holds its soldier count and an array of soldier pointers;
 * the function at RVA 0x3e95a0 steps each soldier's label against the _kv_fatigue thresholds. */
#define OFF_UNIT_SOLDIER_COUNT 0x144u /* s32: equals the unit's men */
#define OFF_UNIT_SOLDIERS 0x148u      /* pointer to the array of soldier pointers */
#define OFF_SOLDIER_FATIGUE 0x3f8u    /* s32 0 (fresh) .. FATIGUE_MAX */
#define OFF_SOLDIER_FATIGUE_LABEL 0x3fcu /* s32 0 fresh, 1 active, 2 winded, 3 tired, 4 very tired, 5 exhausted */
#define FATIGUE_MAX 10000
#define SOLDIERS_MAX 2000

#define OFF_UNIT_ABILITY_ACTIVE 0x2044u /* u32: 1 while one of the unit's special abilities is active (a formation too) */
#define OFF_UNIT_SPECIAL_FORMATION 0x2058u /* u32: the formation in use, 0 for none: diamond 2, hoplite phalanx 6,
                                            * shield screen 7, wedge 10 */

/* The units a unit is in melee contact with: its enemies, and in a crowded fight units of its own side pressed against
 * it. Units that are only near the enemy, or hit by artillery, have none. */
#define OFF_UNIT_MELEE_COUNT 0x1d70u   /* s32: number of entries, 0 when the unit is not in melee */
#define OFF_UNIT_MELEE_ENTRIES 0x1d74u /* pointer to the entries, 16 bytes each: +0 the engine unit, +4 a contact
                                        * timer that holds at 49 while the units touch and runs out about 5 s after */
#define MELEE_ENTRY_SIZE 16u
#define MELEE_MAX 64
#define MELEE_RETURNED 16 /* Lua guarantees a C function only 20 free stack slots */

/* The copy of the unit's current order. The player's orders and the script's orders fill it alike, the moment the
 * order is given, so it shows a charge or a march before it ends. A double-click turns a walk into a run about a
 * second after the order: the run flags are read with every state. */
#define OFF_UNIT_ORDER_VTABLE 0x194cu    /* the order's vtable */
#define RVA_ATTACK_ORDER_VTABLE 0x1b0e6b4u
#define RVA_MOVE_ORDER_VTABLE 0x1b0e6c8u
#define OFF_UNIT_ORDER_GOAL 0x1964u      /* attack: the target's engine unit; move: the destination's x, y, z (f32) */
#define OFF_UNIT_ORDER_ATTACK 0x1970u    /* attack, u8 each: +0 is 1 for a ranged attack, +1 is 1 at a run */
#define OFF_UNIT_ORDER_MOVE_RUN 0x1998u  /* move, u8: 1 at a run */

/* The battle object: *( *(global) + 0x324 ), the object the Lua battle methods use. */
#define RVA_BATTLE_GLOBAL 0x1f49e0cu
#define OFF_BATTLE_OBJECT 0x324u
#define OFF_BATTLE_TYPE 0x6417cu /* u32: 0 land, 6 siege of a walled settlement, 9 minor settlement, 11 naval */

/* A read can catch the morale value in the middle of an update (numbers like 136315160): such reads are dropped. */
#define MORALE_MIN (-100)
#define MORALE_MAX 200

#define COUNT(a) (sizeof(a) / sizeof((a)[0]))

static uintptr_t g_base;
static char g_dir[MAX_PATH]; /* folder of this DLL: the log and attila_battle.lua */
static CRITICAL_SECTION g_log_lock;

/* ------------------------------------------------------------------ */
/* logging                                                             */

static void logf_(const char *fmt, ...) {
    char path[MAX_PATH + 32];
    snprintf(path, sizeof path, "%s\\rome_ai_hook.log", g_dir);
    EnterCriticalSection(&g_log_lock);
    FILE *f = fopen(path, "a");
    if (f) {
        SYSTEMTIME t;
        GetLocalTime(&t);
        fprintf(f, "[%02u:%02u:%02u.%03u] ", t.wHour, t.wMinute, t.wSecond, t.wMilliseconds);
        va_list ap;
        va_start(ap, fmt);
        vfprintf(f, fmt, ap);
        va_end(ap);
        fputc('\n', f);
        fclose(f);
    }
    LeaveCriticalSection(&g_log_lock);
}

/* Never crash the game on a bad pointer: every engine read is checked first. */
static bool readable(const void *p, size_t len) {
    const uint8_t *a = p, *end = a + len;
    if ((uintptr_t)a < 0x10000) return false;
    while (a < end) {
        MEMORY_BASIC_INFORMATION mbi;
        if (!VirtualQuery(a, &mbi, sizeof mbi) || mbi.State != MEM_COMMIT) return false;
        if (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD)) return false;
        a = (const uint8_t *)mbi.BaseAddress + mbi.RegionSize;
    }
    return true;
}

/* ------------------------------------------------------------------ */
/* message queues between the game thread and the network thread       */

typedef struct msg { struct msg *next; char *line; } msg;
typedef struct { msg *head, *tail; CRITICAL_SECTION mu; } queue;

static queue g_in, g_out;

static void q_push(queue *q, char *line) {
    msg *m = malloc(sizeof *m);
    m->next = NULL;
    m->line = line;
    EnterCriticalSection(&q->mu);
    if (q->tail) q->tail->next = m; else q->head = m;
    q->tail = m;
    LeaveCriticalSection(&q->mu);
}

static char *q_pop(queue *q) {
    EnterCriticalSection(&q->mu);
    msg *m = q->head;
    if (m) {
        q->head = m->next;
        if (!q->head) q->tail = NULL;
    }
    LeaveCriticalSection(&q->mu);
    if (!m) return NULL;
    char *l = m->line;
    free(m);
    return l;
}

static volatile bool g_connected;

/* ------------------------------------------------------------------ */
/* game functions                                                      */

static void *at(uint32_t rva) { return (void *)(g_base + rva); }

typedef void *(__thiscall *get_state_fn)(void *env);
typedef void *(__thiscall *battle_env_ctor_fn)(void *self, void *battle, void *state, void *path, int one);
typedef uintptr_t(__thiscall *has_script_fn)(void *path);
typedef int(__cdecl *loadbuffer_fn)(void *L, const char *buf, size_t len, const char *name);
typedef int(__cdecl *pcall_fn)(void *L, int nargs, int nresults, int errfunc);
typedef const char *(__cdecl *tolstring_fn)(void *L, int idx, size_t *len);
typedef void *(__cdecl *touserdata_fn)(void *L, int idx);
typedef void(__cdecl *pushnumber_fn)(void *L, float n);
typedef void(__cdecl *pushboolean_fn)(void *L, int b);
typedef void(__cdecl *pushlstring_fn)(void *L, const char *s, size_t len);
typedef void(__cdecl *pushcclosure_fn)(void *L, int(__cdecl *fn)(void *), int n);
typedef void(__cdecl *setfield_fn)(void *L, int idx, const char *k);

#define lua_pushnumber(L, n) ((pushnumber_fn)at(RVA_PUSHNUMBER))((L), (n))
#define lua_pushlstring(L, s, n) ((pushlstring_fn)at(RVA_PUSHLSTRING))((L), (s), (n))

/* ------------------------------------------------------------------ */
/* functions for attila_battle.lua                                     */

/* The engine object behind the Lua userdata at stack index 1, or NULL. */
static const uint8_t *engine_object(void *L) {
    const uint8_t *ud = ((touserdata_fn)at(RVA_TOUSERDATA))(L, 1);
    if (!readable(ud, 4)) return NULL;
    const uint8_t *wrapper = *(const uint8_t *const *)ud;
    if (!readable(wrapper + 4, 4)) return NULL;
    return *(const uint8_t *const *)(wrapper + 4);
}

/* rome_ai_send(line): one protocol line, without its newline. */
static int __cdecl l_send(void *L) {
    size_t n = 0;
    const char *s = ((tolstring_fn)at(RVA_TOLSTRING))(L, 1, &n);
    if (s && g_connected) {
        char *line = malloc(n + 2);
        memcpy(line, s, n);
        line[n] = '\n';
        line[n + 1] = 0;
        q_push(&g_out, line);
    }
    return 0;
}

static int __cdecl l_recv(void *L) {
    char *line = q_pop(&g_in);
    if (!line) return 0;
    lua_pushlstring(L, line, strlen(line));
    free(line);
    return 1;
}

/* rome_ai_morale(unit): morale value, morale state (1..7) and the engine unit's address as a hex string, or nothing
 * when the unit cannot be read. The address identifies a unit for the whole battle: the index in its army's list
 * does not, and a reinforcement gets a new address when it arrives. */
static int __cdecl l_morale(void *L) {
    const uint8_t *unit = engine_object(L);
    if (!unit || !readable(unit + OFF_UNIT_MORALE_STATE, OFF_UNIT_MORALE + 4 - OFF_UNIT_MORALE_STATE)) return 0;
    uint32_t state = *(const uint32_t *)(unit + OFF_UNIT_MORALE_STATE);
    int32_t value = *(const int32_t *)(unit + OFF_UNIT_MORALE);
    if (state < 1 || state > 7 || value < MORALE_MIN || value > MORALE_MAX) return 0;
    char addr[16];
    int n = snprintf(addr, sizeof addr, "%08lx", (unsigned long)(uintptr_t)unit);
    lua_pushnumber(L, (float)value);
    lua_pushnumber(L, (float)state);
    lua_pushlstring(L, addr, (size_t)n);
    return 3;
}

/* rome_ai_defends(alliance): whether the alliance defends in this battle, or nothing when it cannot be read. The
 * battle Lua has no getter for it. Engine alliances are reached like units: userdata -> wrapper, wrapper +4. */
static int __cdecl l_defends(void *L) {
    const uint8_t *alliance = engine_object(L);
    if (!alliance || !readable(alliance + OFF_ALLIANCE_DEFENDS, 1)) return 0;
    uint8_t v = alliance[OFF_ALLIANCE_DEFENDS];
    if (v > 1) return 0;
    ((pushboolean_fn)at(RVA_PUSHBOOLEAN))(L, v);
    return 1;
}

/* rome_ai_general(army): the engine address of the army's general's unit, as rome_ai_morale gives it, or nothing. */
static int __cdecl l_general(void *L) {
    const uint8_t *army = engine_object(L);
    if (!army || !readable(army + OFF_ARMY_GENERAL_UNIT, 4)) return 0;
    uintptr_t unit = *(const uint32_t *)(army + OFF_ARMY_GENERAL_UNIT);
    if (!unit) return 0;
    char addr[16];
    int n = snprintf(addr, sizeof addr, "%08lx", (unsigned long)unit);
    lua_pushlstring(L, addr, (size_t)n);
    return 1;
}

/* rome_ai_battle_type(): the battle's type value (see OFF_BATTLE_TYPE), or nothing. */
static int __cdecl l_battle_type(void *L) {
    const uint8_t *g = at(RVA_BATTLE_GLOBAL);
    const uint8_t *holder = readable(g, 4) ? *(const uint8_t *const *)g : NULL;
    if (!holder || !readable(holder + OFF_BATTLE_OBJECT, 4)) return 0;
    const uint8_t *battle = *(const uint8_t *const *)(holder + OFF_BATTLE_OBJECT);
    if (!battle || !readable(battle + OFF_BATTLE_TYPE, 4)) return 0;
    lua_pushnumber(L, (float)*(const uint32_t *)(battle + OFF_BATTLE_TYPE));
    return 1;
}

/* rome_ai_fatigue(unit): the soldiers' average fatigue (0 .. FATIGUE_MAX) and their most common fatigue label (0 .. 5),
 * or nothing when the unit cannot be read. */
static int __cdecl l_fatigue(void *L) {
    const uint8_t *unit = engine_object(L);
    if (!unit || !readable(unit + OFF_UNIT_SOLDIER_COUNT, 8)) return 0;
    int32_t n = *(const int32_t *)(unit + OFF_UNIT_SOLDIER_COUNT);
    const uint8_t *const *soldiers = *(const uint8_t *const *const *)(unit + OFF_UNIT_SOLDIERS);
    if (n <= 0 || n > SOLDIERS_MAX || !readable(soldiers, (size_t)n * sizeof *soldiers)) return 0;
    long long sum = 0;
    int read = 0, labels[6] = {0};
    for (int i = 0; i < n; i++) {
        const uint8_t *soldier = soldiers[i];
        if (!readable(soldier + OFF_SOLDIER_FATIGUE, 8)) continue;
        int32_t fatigue = *(const int32_t *)(soldier + OFF_SOLDIER_FATIGUE);
        int32_t label = *(const int32_t *)(soldier + OFF_SOLDIER_FATIGUE_LABEL);
        if (fatigue < 0 || fatigue > FATIGUE_MAX || label < 0 || label > 5) continue;
        sum += fatigue;
        labels[label]++;
        read++;
    }
    if (!read) return 0;
    int common = 0;
    for (int i = 1; i < 6; i++)
        if (labels[i] > labels[common]) common = i;
    lua_pushnumber(L, (float)(sum / read));
    lua_pushnumber(L, (float)common);
    return 2;
}

/* rome_ai_ability(unit): whether a special ability is active (1 or 0) and the formation in use, or nothing. */
static int __cdecl l_ability(void *L) {
    const uint8_t *unit = engine_object(L);
    if (!unit || !readable(unit + OFF_UNIT_ABILITY_ACTIVE, OFF_UNIT_SPECIAL_FORMATION + 4 - OFF_UNIT_ABILITY_ACTIVE))
        return 0;
    lua_pushnumber(L, (float)*(const uint32_t *)(unit + OFF_UNIT_ABILITY_ACTIVE));
    lua_pushnumber(L, (float)*(const uint32_t *)(unit + OFF_UNIT_SPECIAL_FORMATION));
    return 2;
}

/* rome_ai_melee(unit): the engine addresses of the units in melee contact with the unit, as rome_ai_morale gives
 * them, or nothing when the unit is not in melee. The list is not ordered by distance. */
static int __cdecl l_melee(void *L) {
    const uint8_t *unit = engine_object(L);
    if (!unit || !readable(unit + OFF_UNIT_MELEE_COUNT, OFF_UNIT_MELEE_ENTRIES + 4 - OFF_UNIT_MELEE_COUNT)) return 0;
    int32_t n = *(const int32_t *)(unit + OFF_UNIT_MELEE_COUNT);
    const uint8_t *entries = *(const uint8_t *const *)(unit + OFF_UNIT_MELEE_ENTRIES);
    if (n <= 0 || n > MELEE_MAX || !entries || !readable(entries, (size_t)n * MELEE_ENTRY_SIZE)) return 0;
    int pushed = 0;
    for (int32_t i = 0; i < n && pushed < MELEE_RETURNED; i++) {
        uintptr_t foe = *(const uint32_t *)(entries + i * MELEE_ENTRY_SIZE);
        if (!foe) continue;
        char addr[16];
        int k = snprintf(addr, sizeof addr, "%08lx", (unsigned long)foe);
        lua_pushlstring(L, addr, (size_t)k);
        pushed++;
    }
    return pushed;
}

/* rome_ai_attack(unit): the engine address of the enemy unit that the unit's current order attacks, as rome_ai_morale
 * gives it, whether the attack is ranged and whether it is at a run; nothing when the current order is not an attack. */
static int __cdecl l_attack(void *L) {
    const uint8_t *unit = engine_object(L);
    if (!unit || !readable(unit + OFF_UNIT_ORDER_VTABLE, OFF_UNIT_ORDER_ATTACK + 2 - OFF_UNIT_ORDER_VTABLE)) return 0;
    if (*(const uint32_t *)(unit + OFF_UNIT_ORDER_VTABLE) != g_base + RVA_ATTACK_ORDER_VTABLE) return 0;
    uintptr_t foe = *(const uint32_t *)(unit + OFF_UNIT_ORDER_GOAL);
    if (!foe) return 0;
    char addr[16];
    int k = snprintf(addr, sizeof addr, "%08lx", (unsigned long)foe);
    lua_pushlstring(L, addr, (size_t)k);
    ((pushboolean_fn)at(RVA_PUSHBOOLEAN))(L, unit[OFF_UNIT_ORDER_ATTACK] != 0);
    ((pushboolean_fn)at(RVA_PUSHBOOLEAN))(L, unit[OFF_UNIT_ORDER_ATTACK + 1] != 0);
    return 3;
}

/* rome_ai_move(unit): the x and z of the destination of the unit's current order, and whether the move is at a run;
 * nothing when the current order is not a move. */
static int __cdecl l_move(void *L) {
    const uint8_t *unit = engine_object(L);
    if (!unit || !readable(unit + OFF_UNIT_ORDER_VTABLE, OFF_UNIT_ORDER_MOVE_RUN + 1 - OFF_UNIT_ORDER_VTABLE)) return 0;
    if (*(const uint32_t *)(unit + OFF_UNIT_ORDER_VTABLE) != g_base + RVA_MOVE_ORDER_VTABLE) return 0;
    const float *dest = (const float *)(unit + OFF_UNIT_ORDER_GOAL);
    lua_pushnumber(L, dest[0]);
    lua_pushnumber(L, dest[2]);
    ((pushboolean_fn)at(RVA_PUSHBOOLEAN))(L, unit[OFF_UNIT_ORDER_MOVE_RUN] != 0);
    return 3;
}

/* rome_ai_strength(alliance): the alliance's remaining strength (see OFF_ALLIANCE_STRENGTH), or nothing. */
static int __cdecl l_strength(void *L) {
    const uint8_t *alliance = engine_object(L);
    if (!alliance || !readable(alliance + OFF_ALLIANCE_STRENGTH, 4)) return 0;
    lua_pushnumber(L, *(const float *)(alliance + OFF_ALLIANCE_STRENGTH));
    return 1;
}

/* rome_ai_connected(): whether the server is connected. The script hands the army back to the game AI when it is
 * not: silence alone means nothing, because the server sends orders only when they change. */
static int __cdecl l_connected(void *L) {
    ((pushboolean_fn)at(RVA_PUSHBOOLEAN))(L, g_connected);
    return 1;
}

static void set_global_fn(void *L, const char *name, int(__cdecl *fn)(void *)) {
    ((pushcclosure_fn)at(RVA_PUSHCCLOSURE))(L, fn, 0);
    ((setfield_fn)at(RVA_SETFIELD))(L, LUA_GLOBALSINDEX, name);
}

/* The battle script runs inside a small Lua wrapper that catches its errors and reports them to the server. So a
 * broken or missing script never reaches the engine, and the state's stack stays balanced without lua_settop, whose
 * address is not known. */
static void run_battle_script(void *L) {
    char *stale;
    while ((stale = q_pop(&g_in))) free(stale); /* lines meant for an earlier battle */
    set_global_fn(L, "rome_ai_send", l_send);
    set_global_fn(L, "rome_ai_recv", l_recv);
    set_global_fn(L, "rome_ai_morale", l_morale);
    set_global_fn(L, "rome_ai_connected", l_connected);
    set_global_fn(L, "rome_ai_defends", l_defends);
    set_global_fn(L, "rome_ai_general", l_general);
    set_global_fn(L, "rome_ai_battle_type", l_battle_type);
    set_global_fn(L, "rome_ai_fatigue", l_fatigue);
    set_global_fn(L, "rome_ai_strength", l_strength);
    set_global_fn(L, "rome_ai_ability", l_ability);
    set_global_fn(L, "rome_ai_melee", l_melee);
    set_global_fn(L, "rome_ai_attack", l_attack);
    set_global_fn(L, "rome_ai_move", l_move);
    char chunk[MAX_PATH + 256];
    int n = snprintf(chunk, sizeof chunk,
                     "local ok, err = pcall(dofile, [==[%s\\attila_battle.lua]==])\n"
                     "if not ok then\n"
                     "  local msg = (tostring(err):gsub('[%%c\"\\\\]', ' '))\n"
                     "  rome_ai_send('{\"type\":\"log\",\"msg\":\"' .. msg .. '\"}')\n"
                     "end",
                     g_dir);
    int s = ((loadbuffer_fn)at(RVA_LOADBUFFER))(L, chunk, (size_t)n, "=rome_ai");
    if (s == 0) s = ((pcall_fn)at(RVA_PCALL))(L, 0, 0, 0);
    logf_("battle script started in L=%p, status %d", L, s);
}

/* ------------------------------------------------------------------ */
/* patched calls                                                       */

/* A battle without a script path gets no script environment. While the server is connected, report a path so the
 * engine builds one. The engine later loads an empty chunk into it for the missing script, which does nothing. */
static uintptr_t __thiscall w_has_script(void *path) {
    uintptr_t r = ((has_script_fn)at(RVA_HAS_SCRIPT))(path);
    return r || !g_connected ? r : 1;
}

/* Right after the environment is built: create its Lua state now, so the battle classes are registered, and run our
 * script before the battle's own scripts load. A historical battle's scripts then see our wrappers in place. */
static void *__thiscall w_battle_env_ctor(void *self, void *battle, void *state, void *path, int one) {
    void *r = ((battle_env_ctor_fn)at(RVA_BATTLE_ENV_CTOR))(self, battle, state, path, one);
    if (g_connected) {
        void *wrapper = ((get_state_fn)at(RVA_GET_STATE))(self);
        void *L = wrapper ? *(void **)wrapper : NULL;
        if (L) run_battle_script(L);
        else logf_("battle environment %p has no Lua state", self);
    }
    return r;
}

/* ------------------------------------------------------------------ */
/* network thread                                                      */

/* The hello carries no exe: the server would look for Rome's data files next to it. */
static const char HELLO[] = "{\"type\":\"hello\",\"version\":1,\"game\":\"attila\"}\n";

static DWORD WINAPI net_thread(LPVOID arg) {
    (void)arg;
    int port = getenv("ROME_AI_PORT") ? atoi(getenv("ROME_AI_PORT")) : 7777;
    WSADATA wsa;
    WSAStartup(MAKEWORD(2, 2), &wsa);
    for (;;) {
        SOCKET fd = socket(AF_INET, SOCK_STREAM, 0);
        struct sockaddr_in sa = {.sin_family = AF_INET, .sin_port = htons((u_short)port)};
        sa.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        if (fd == INVALID_SOCKET || connect(fd, (struct sockaddr *)&sa, sizeof sa) != 0) {
            if (fd != INVALID_SOCKET) closesocket(fd);
            Sleep(2000);
            continue;
        }
        BOOL one = TRUE;
        setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, (const char *)&one, sizeof one);
        u_long nb = 1;
        ioctlsocket(fd, FIONBIO, &nb);
        logf_("connected to AI server on port %d", port);
        send(fd, HELLO, (int)sizeof HELLO - 1, 0);
        g_connected = true;

        char rbuf[1 << 16];
        size_t rlen = 0;
        bool alive = true;
        while (alive) {
            char *out;
            while ((out = q_pop(&g_out))) {
                size_t n = strlen(out), off = 0;
                while (off < n) {
                    int w = send(fd, out + off, (int)(n - off), 0);
                    if (w > 0) off += (size_t)w;
                    else if (w < 0 && WSAGetLastError() == WSAEWOULDBLOCK) Sleep(1);
                    else { alive = false; break; }
                }
                free(out);
            }
            int r = recv(fd, rbuf + rlen, (int)(sizeof rbuf - 1 - rlen), 0);
            if (r == 0) alive = false;
            else if (r > 0) {
                rlen += (size_t)r;
                rbuf[rlen] = 0;
                char *start = rbuf, *nl;
                while ((nl = strchr(start, '\n'))) {
                    *nl = 0;
                    if (nl > start) q_push(&g_in, strdup(start));
                    start = nl + 1;
                }
                rlen -= (size_t)(start - rbuf);
                memmove(rbuf, start, rlen);
                if (rlen >= sizeof rbuf - 1) rlen = 0; /* a line longer than the buffer: dropped */
            } else if (WSAGetLastError() != WSAEWOULDBLOCK) alive = false;
            else Sleep(5);
        }
        g_connected = false;
        closesocket(fd);
        logf_("disconnected from AI server");
        Sleep(1000);
    }
    return 0;
}

/* ------------------------------------------------------------------ */
/* install                                                             */

static bool call_site_ok(uint32_t site, uint32_t target) {
    const uint8_t *p = at(site);
    int32_t rel;
    memcpy(&rel, p + 1, 4);
    return p[0] == 0xE8 && (uintptr_t)p + 5 + rel == g_base + target;
}

static bool build_matches(void) {
    const IMAGE_DOS_HEADER *dos = (const IMAGE_DOS_HEADER *)g_base;
    const IMAGE_NT_HEADERS32 *nt = (const IMAGE_NT_HEADERS32 *)(g_base + dos->e_lfanew);
    if (nt->FileHeader.TimeDateStamp != EXPECTED_STAMP) {
        logf_("unknown build of empire.retail.dll: link stamp %#lx, expected %#x - hook disabled",
              (unsigned long)nt->FileHeader.TimeDateStamp, EXPECTED_STAMP);
        return false;
    }
    for (size_t i = 0; i < COUNT(HAS_SCRIPT_SITES); i++) {
        if (!call_site_ok(HAS_SCRIPT_SITES[i], RVA_HAS_SCRIPT) || !call_site_ok(BATTLE_ENV_CTOR_SITES[i], RVA_BATTLE_ENV_CTOR)) {
            logf_("patch site bytes differ from the analysed build - hook disabled");
            return false;
        }
    }
    return true;
}

static void redirect_call(uint32_t site, void *fn) {
    DWORD old;
    uint8_t *p = at(site + 1);
    int32_t rel = (int32_t)((uintptr_t)fn - (g_base + site + 5));
    VirtualProtect(p, 4, PAGE_EXECUTE_READWRITE, &old);
    memcpy(p, &rel, 4);
    VirtualProtect(p, 4, old, &old);
    FlushInstructionCache(GetCurrentProcess(), p, 4);
}

static void install(void) {
    for (size_t i = 0; i < COUNT(HAS_SCRIPT_SITES); i++) {
        redirect_call(HAS_SCRIPT_SITES[i], (void *)w_has_script);
        redirect_call(BATTLE_ENV_CTOR_SITES[i], (void *)w_battle_env_ctor);
    }
    logf_("patched");
}

/* ------------------------------------------------------------------ */
/* dinput8.dll proxy                                                   */

static HMODULE g_real_dinput8;

static FARPROC real_dinput8(const char *name) {
    if (!g_real_dinput8) {
        char path[MAX_PATH];
        GetSystemDirectoryA(path, sizeof path);
        strncat(path, "\\dinput8.dll", sizeof path - strlen(path) - 1);
        g_real_dinput8 = LoadLibraryA(path);
    }
    return g_real_dinput8 ? GetProcAddress(g_real_dinput8, name) : NULL;
}

typedef HRESULT(WINAPI *dinput8_create_fn)(HINSTANCE, DWORD, REFIID, LPVOID *, LPVOID);
__declspec(dllexport) HRESULT WINAPI DirectInput8Create(HINSTANCE inst, DWORD ver, REFIID riid, LPVOID *out, LPVOID outer) {
    dinput8_create_fn f = (dinput8_create_fn)real_dinput8("DirectInput8Create");
    return f ? f(inst, ver, riid, out, outer) : E_FAIL;
}
typedef HRESULT(WINAPI *hr_void_fn)(void);
__declspec(dllexport) HRESULT WINAPI DllCanUnloadNow(void) {
    hr_void_fn f = (hr_void_fn)real_dinput8("DllCanUnloadNow");
    return f ? f() : S_FALSE;
}
typedef HRESULT(WINAPI *get_class_fn)(REFCLSID, REFIID, LPVOID *);
__declspec(dllexport) HRESULT WINAPI DllGetClassObject(REFCLSID c, REFIID r, LPVOID *o) {
    get_class_fn f = (get_class_fn)real_dinput8("DllGetClassObject");
    return f ? f(c, r, o) : E_FAIL;
}
__declspec(dllexport) HRESULT WINAPI DllRegisterServer(void) {
    hr_void_fn f = (hr_void_fn)real_dinput8("DllRegisterServer");
    return f ? f() : E_FAIL;
}
__declspec(dllexport) HRESULT WINAPI DllUnregisterServer(void) {
    hr_void_fn f = (hr_void_fn)real_dinput8("DllUnregisterServer");
    return f ? f() : E_FAIL;
}

/* Patching happens inside DllMain: empire.retail.dll is mapped and relocated while its imports load, and patching
 * later from a thread would race the engine's own startup. CreateThread is safe here because nothing waits for it. */
BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID reserved) {
    (void)reserved;
    if (reason != DLL_PROCESS_ATTACH) return TRUE;
    DisableThreadLibraryCalls(inst);
    InitializeCriticalSection(&g_log_lock);
    InitializeCriticalSection(&g_in.mu);
    InitializeCriticalSection(&g_out.mu);
    GetModuleFileNameA(inst, g_dir, sizeof g_dir);
    char *slash = strrchr(g_dir, '\\');
    if (slash) *slash = 0;
    g_base = (uintptr_t)GetModuleHandleA("empire.retail.dll");
    if (!g_base) return TRUE; /* loaded by another program, such as the launcher */
    logf_("attila_hook loaded (pid %lu), empire.retail.dll at %#lx", GetCurrentProcessId(), (unsigned long)g_base);
    if (!build_matches()) return TRUE;
    install();
    CloseHandle(CreateThread(NULL, 0, net_thread, NULL, 0, NULL));
    return TRUE;
}
