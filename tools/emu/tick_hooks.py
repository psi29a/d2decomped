# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for 10 fight/tick functions in stock game.exe 1.14d.

Verifies 10 functions referenced by components/game/fight/tick.cpp directly
against /game/Game.exe (all executed unhooked via direct m.call):
  0x4adce0  impregnate_death_fx (spawns 0x75 + 0x221 + sound 0x99a)
  0x4bd0c0  shrine_fireballs (16 fireballs, mid 0x3e, lvl clamp(clvl/5, 1, 8))
  0x4bd220  shrine_exploding (6 potions, mid 0x2d, lvl clamp(clvl/5, 1, 8))
  0x4bd360  shrine_poison (6 potions, mid 0x30, lvl clamp(clvl/5, 1, 8))
  0x4c85b0  clt_leap_start (leap path setup and velocity)
  0x580280  restore_hands (restores saved left/right skills)
  0x58f090  monster_owner_info (reads monster AI owner type/id; zero hooks)
  0x5c6dc0  apply_passive_stats (applies 5 passive stat/calc slots + 0x44->0x45)
  0x63a510  has_restrict_state (checks restrict-form state mask)
  0x63a690  has_drop_state (checks drop-state mask)

Usage:
  uv --directory tools/emu run --offline python tick_hooks.py
  uv --directory tools/emu run --offline python tick_hooks.py --dump
  uv --directory tools/emu run --offline python tick_hooks.py --break
"""

import argparse
import struct
import sys

import emu

GAME_EXE = "/game/Game.exe"

FUNC_IMPREGNATE_DEATH_FX = 0x4ADCE0
FUNC_SHRINE_FIREBALLS = 0x4BD0C0
FUNC_SHRINE_EXPLODING = 0x4BD220
FUNC_SHRINE_POISON = 0x4BD360
FUNC_CLT_LEAP_START = 0x4C85B0
FUNC_RESTORE_HANDS = 0x580280
FUNC_MONSTER_OWNER_INFO = 0x58F090
FUNC_APPLY_PASSIVE_STATS = 0x5C6DC0
FUNC_HAS_RESTRICT_STATE = 0x63A510
FUNC_HAS_DROP_STATE = 0x63A690

ADDR_TABLES_PTR = 0x744304
ADDR_LEAP_SRC = 0x6DAE58
ADDR_PASSIVE_SRC = 0x6E30AC
SKILL_STRIDE = 0x23C
SKILL_COUNT = 16
STAT_STRIDE = 0x144
STAT_COUNT = 100

# Hooked leaf helpers (every nstack verified against RET N in Game.exe 1.14d).
HOOK_MONSTATS_ROW = 0x451F80     # ret
HOOK_CHARSTATS_ROW = 0x4833E0    # ret
HOOK_PLAY_SOUND = 0x4B9A00       # ret 0xc
HOOK_SPAWN_CREATE = 0x4CD540     # ret
HOOK_SPAWN_CLT_MSL = 0x4CDB40    # ret 0x10
HOOK_SET_HAND_SKILL = 0x5701B0   # ret 8
HOOK_GET_LEFT_SKILL = 0x620190   # ret 4
HOOK_GET_RIGHT_SKILL = 0x6201D0  # ret 4
HOOK_RECALC_SPEED = 0x623F50     # ret 0xc
HOOK_GET_STAT = 0x625480         # ret 0xc
HOOK_SET_STAT = 0x6270B0         # ret 0x10
HOOK_SET_STAT_WRAP = 0x627150    # ret 0x10
HOOK_HAS_STATE_MASK = 0x63A130   # ret
HOOK_FIND_SKILL_NODE = 0x6439B0  # ret 4
HOOK_SKILL_GET_18 = 0x6444A0     # ret 4
HOOK_SKILL_GET_1C = 0x6444D0     # ret 4
HOOK_SKILL_SET_FLAGS = 0x644660  # ret 8
HOOK_EVAL_CALC = 0x646CA0        # ret 0x10
HOOK_SKILL_STATUS = 0x647960     # ret 8
HOOK_PATH_SET_VEL = 0x648690     # ret 0x10
HOOK_PATH_X = 0x6488C0           # ret 4
HOOK_PATH_Y = 0x648900           # ret 4
HOOK_PATH_SET_TARGET = 0x648AD0  # ret 0xc
HOOK_PATH_SET_TYPE = 0x648C30    # ret 8
HOOK_PATH_SET_50 = 0x648CE0      # ret 8
HOOK_PATH_SET_MODE = 0x648CF0    # ret 8
HOOK_PATH_COMMIT = 0x649970      # ret 0xc


def read_i32(machine, addr):
    return struct.unpack("<i", machine.read(addr, 4))[0]


def write_i16(machine, addr, val):
    machine.mu.mem_write(addr, struct.pack("<h", val))


def write_u8(machine, addr, val):
    machine.mu.mem_write(addr, struct.pack("<B", val))


def reg_eax(m):
    return m.mu.reg_read(emu.UC_X86_REG_EAX)


def reg_ebx(m):
    return m.mu.reg_read(emu.UC_X86_REG_EBX)


def reg_ecx(m):
    return m.mu.reg_read(emu.UC_X86_REG_ECX)


def reg_edx(m):
    return m.mu.reg_read(emu.UC_X86_REG_EDX)


def make_machine():
    m = emu.Emu(GAME_EXE)
    tables = m.alloc(0x1000)
    skills = m.alloc(SKILL_STRIDE * SKILL_COUNT)
    stats = m.alloc(STAT_STRIDE * STAT_COUNT)
    restrict_mask = m.alloc(0x20)
    drop_mask = m.alloc(0x20)
    m.w32(ADDR_TABLES_PTR, tables)
    m.w32(tables + 0x110, restrict_mask)
    m.w32(tables + 0x144, drop_mask)
    m.w32(tables + 0xB98, skills)
    m.w32(tables + 0xBA0, SKILL_COUNT)
    m.w32(tables + 0xBCC, stats)
    m.w32(tables + 0xBD4, STAT_COUNT)
    return m, tables, skills, stats, restrict_mask, drop_mask


def test_impregnate_death_fx(results):
    m, *_ = make_machine()
    state = {"px_calls": 0, "py_calls": 0, "spawns": [], "sounds": []}

    m.hook(HOOK_PATH_X, lambda e: (state.__setitem__("px_calls", state["px_calls"] + 1), 111)[1], 1)
    m.hook(HOOK_PATH_Y, lambda e: (state.__setitem__("py_calls", state["py_calls"] + 1), 222)[1], 1)
    m.hook(
        HOOK_SPAWN_CLT_MSL,
        lambda e: (state["spawns"].append((reg_ecx(e), reg_edx(e), e.arg(0), e.arg(1), e.arg(2), e.arg(3))), 1)[1],
        4,
    )
    m.hook(
        HOOK_PLAY_SOUND,
        lambda e: (state["sounds"].append((reg_ecx(e), reg_edx(e), e.arg(0), e.arg(1), e.arg(2))), 1)[1],
        3,
    )

    unit = m.alloc(0x80)
    path = m.alloc(0x40)
    m.w32(path + 0x0C, 333)
    m.w32(path + 0x10, 444)

    cases = [
        ("dyn_type1", 1, path, 111, 222, 1),
        ("dyn_type3", 3, path, 111, 222, 1),
        ("dyn_null_path", 1, 0, 0, 0, 0),
        ("static_type2", 2, path, 333, 444, 0),
        ("static_type4", 4, path, 333, 444, 0),
        ("static_type5", 5, path, 333, 444, 0),
    ]
    for label, utype, p_ptr, wx, wy, want_pcalls in cases:
        state["px_calls"] = 0
        state["py_calls"] = 0
        state["spawns"].clear()
        state["sounds"].clear()
        m.w32(unit, utype)
        m.w32(unit + 0x2C, p_ptr)
        m.call(FUNC_IMPREGNATE_DEATH_FX, ecx=unit, require_return=True)
        want_sp = [(unit, 0x75, wx, wy, 0, 1), (unit, 0x221, wx, wy, 0, 1)]
        want_snd = [(0x99A, unit, 0, 0, 0)]
        results.append((f"impregnate_fx/{label}/spawns", state["spawns"] == want_sp, f"{state['spawns']}"))
        results.append((f"impregnate_fx/{label}/sound", state["sounds"] == want_snd, f"{state['sounds']}"))
        results.append((
            f"impregnate_fx/{label}/path_calls",
            state["px_calls"] == want_pcalls and state["py_calls"] == want_pcalls,
            f"px={state['px_calls']} py={state['py_calls']} want={want_pcalls}",
        ))


def test_shrine_missiles(results, dump):
    m, *_ = make_machine()
    state = {"clvl": 1, "stat_args": [], "created": [], "px_calls": 0, "py_calls": 0}

    m.hook(HOOK_PATH_X, lambda e: (state.__setitem__("px_calls", state["px_calls"] + 1), 100)[1], 1)
    m.hook(HOOK_PATH_Y, lambda e: (state.__setitem__("py_calls", state["py_calls"] + 1), 200)[1], 1)

    def on_get_stat(e):
        state["stat_args"].append((e.arg(0), e.arg(1), e.arg(2)))
        return state["clvl"]

    def on_spawn(e):
        ptr = reg_ecx(e)
        state["created"].append((
            e.r32(ptr + 0x00),      # flags
            e.r32(ptr + 0x04),      # owner
            e.r32(ptr + 0x08),      # shrine
            e.r32(ptr + 0x10),      # mid
            e.r32(ptr + 0x14),      # ox
            e.r32(ptr + 0x18),      # oy
            read_i32(e, ptr + 0x1C),  # dx / tx
            read_i32(e, ptr + 0x20),  # dy / ty
            e.r32(ptr + 0x24),      # extra_24
            e.r32(ptr + 0x30),      # lvl
        ))
        return 0xABC

    # Leave 0x681EF0 (memset) unhooked.
    m.hook(HOOK_GET_STAT, on_get_stat, 3)
    m.hook(HOOK_SPAWN_CREATE, on_spawn, 0)

    shrine = m.alloc(0x80)
    path = m.alloc(0x40)
    m.w32(shrine, 2)
    m.w32(shrine + 0x2C, path)
    m.w32(path + 0x0C, 100)
    m.w32(path + 0x10, 200)
    player = 0x5555

    want_fb = [
        (3, player, 0, 0x3E, 100, 200, dx, dy, 0, -1)
        for dx in (5, -10, 15, -20)
        for dy in (5, -10, 15, -20)
    ]
    want_pot_off = [(-6, 6), (-6, -6), (0, 6), (0, -6), (6, 6), (6, -6)]

    # Fireballs (004bd0c0, code 19)
    for clvl, want_lvl in [(1, 1), (5, 1), (25, 5), (99, 8)]:
        state["clvl"] = clvl
        state["stat_args"].clear()
        state["created"].clear()
        state["px_calls"] = 0
        state["py_calls"] = 0
        m.call(FUNC_SHRINE_FIREBALLS, 0, ecx=shrine, edx=player, require_return=True)
        expected = [row[:-1] + (want_lvl,) for row in want_fb]
        results.append((f"shrine_fb/clvl_{clvl}/created", state["created"] == expected, f"n={len(state['created'])}"))
        results.append((
            f"shrine_fb/clvl_{clvl}/stat_args",
            all(a == (player, 0xC, 0) for a in state["stat_args"]) and len(state["stat_args"]) == 16,
            f"{state['stat_args'][:2]}",
        ))
        results.append((
            f"shrine_fb/clvl_{clvl}/static_no_path_fn",
            state["px_calls"] == 0 and state["py_calls"] == 0,
            f"px={state['px_calls']} py={state['py_calls']}",
        ))
        dump["shrines"].append((19, clvl, 0x3E, len(state["created"]), want_lvl))

    # Dynamic shrine check on 004bd0c0
    m.w32(shrine, 1)
    state["clvl"] = 10
    state["created"].clear()
    state["px_calls"] = 0
    state["py_calls"] = 0
    m.call(FUNC_SHRINE_FIREBALLS, 0, ecx=shrine, edx=player, require_return=True)
    results.append((
        "shrine_fb/dyn_type1/path_calls",
        state["px_calls"] == 16 and state["py_calls"] == 16 and len(state["created"]) == 16,
        f"px={state['px_calls']} py={state['py_calls']} n={len(state['created'])}",
    ))
    m.w32(shrine, 2)

    # Exploding (004bd220, code 21) & Poison (004bd360, code 22)
    for name, fn, code, mid in [
        ("shrine_exp", FUNC_SHRINE_EXPLODING, 21, 0x2D),
        ("shrine_psn", FUNC_SHRINE_POISON, 22, 0x30),
    ]:
        for clvl, want_lvl in [(1, 1), (25, 5), (99, 8)]:
            state["clvl"] = clvl
            state["stat_args"].clear()
            state["created"].clear()
            m.call(fn, 0, ecx=shrine, edx=player, require_return=True)
            expected = [
                (0x520, player, shrine, mid, 100, 200, 100 + dx, 200 + dy, 1, want_lvl)
                for dx, dy in want_pot_off
            ]
            results.append((f"{name}/clvl_{clvl}/created", state["created"] == expected, f"{state['created']}"))
            results.append((
                f"{name}/clvl_{clvl}/stat_args",
                all(a == (player, 0xC, 0) for a in state["stat_args"]) and len(state["stat_args"]) == 6,
                f"{state['stat_args'][:2]}",
            ))
            dump["shrines"].append((code, clvl, mid, len(state["created"]), want_lvl))


def test_clt_leap_start(results):
    m, *_ = make_machine()
    state = {"x": 40, "y": 50, "mon_row": 0, "char_row": 0, "log": []}

    m.hook(HOOK_SKILL_GET_18, lambda e: state["x"], 1)
    m.hook(HOOK_SKILL_GET_1C, lambda e: state["y"], 1)
    m.hook(HOOK_SKILL_SET_FLAGS, lambda e: (state["log"].append(("flags", e.arg(0), e.arg(1))), 0)[1], 2)
    m.hook(HOOK_PATH_SET_50, lambda e: (state["log"].append(("p50", e.arg(0), e.arg(1))), 0)[1], 2)
    m.hook(HOOK_PATH_SET_TYPE, lambda e: (state["log"].append(("ptype", e.arg(0), e.arg(1))), 0)[1], 2)
    m.hook(HOOK_PATH_SET_TARGET, lambda e: (state["log"].append(("ptgt", e.arg(0), e.arg(1), e.arg(2))), 0)[1], 3)
    m.hook(HOOK_PATH_SET_MODE, lambda e: (state["log"].append(("pmode", e.arg(0), e.arg(1))), 0)[1], 2)
    m.hook(HOOK_MONSTATS_ROW, lambda e: (state["log"].append(("monrow", reg_ecx(e))), state["mon_row"])[1], 0)
    m.hook(HOOK_CHARSTATS_ROW, lambda e: (state["log"].append(("charrow", reg_ecx(e))), state["char_row"])[1], 0)
    m.hook(
        HOOK_PATH_SET_VEL,
        lambda e: (state["log"].append(("vel", e.arg(0), e.arg(1), e.arg(2), e.arg(3))), 0)[1],
        4,
    )
    m.hook(HOOK_PATH_COMMIT, lambda e: (state["log"].append(("commit", e.arg(0), e.arg(1), e.arg(2))), 0)[1], 3)

    unit = m.alloc(0x80)
    path = m.alloc(0x40)
    mon_row = m.alloc(0x80)
    char_row = m.alloc(0x80)
    write_i16(m, mon_row + 0x34, 7)
    write_u8(m, char_row + 0x41, 9)
    skill_node = 0x9999

    cases = [
        ("null_path", 0, 4, 0, 40, 50, mon_row, char_row, 0, None),
        ("zero_x", 0, 4, path, 0, 50, mon_row, char_row, 0, None),
        ("zero_y", 0, 4, path, 40, 0, mon_row, char_row, 0, None),
        ("player_ok", 0, 4, path, 40, 50, mon_row, char_row, 1, ("charrow", 9 << 8)),
        ("monster_null_row", 1, 12, path, 40, 50, 0, char_row, 0, None),
        ("monster_ok", 1, 12, path, 40, 50, mon_row, char_row, 1, ("monrow", 7 << 8)),
    ]
    for label, utype, cid, p_ptr, sx, sy, mrow, crow, want_ret, want_vel in cases:
        state["x"] = sx
        state["y"] = sy
        state["mon_row"] = mrow
        state["char_row"] = crow
        state["log"].clear()
        m.w32(unit, utype)
        m.w32(unit + 4, cid)
        m.w32(unit + 0x2C, p_ptr)
        ret = m.call(FUNC_CLT_LEAP_START, ecx=unit, edx=skill_node, require_return=True)
        results.append((f"clt_leap_start/{label}/ret", ret == want_ret, f"{ret} != {want_ret}"))
        if want_vel is not None:
            row_tag, vel_val = want_vel
            want_log = [
                ("flags", skill_node, 0x1101),
                ("p50", path, 0),
                ("ptype", path, 0),
                ("ptgt", path, sx, sy),
                ("pmode", path, 9),
                (row_tag, cid),
                ("vel", path, vel_val, ADDR_LEAP_SRC, 0x237),
                ("commit", path, unit, 0),
            ]
            results.append((f"clt_leap_start/{label}/log", state["log"] == want_log, f"{state['log']}"))
        elif label != "monster_null_row":
            results.append((f"clt_leap_start/{label}/empty_log", not state["log"], f"{state['log']}"))


def test_restore_hands(results):
    m, *_ = make_machine()
    state = {"cur_l": 0, "cur_r": 0, "found": {}, "status": {}, "set_calls": []}

    m.hook(HOOK_FIND_SKILL_NODE, lambda e: state["found"].get((reg_edx(e), e.arg(0)), 0), 1)
    m.hook(HOOK_GET_LEFT_SKILL, lambda e: state["cur_l"], 1)
    m.hook(HOOK_GET_RIGHT_SKILL, lambda e: state["cur_r"], 1)
    m.hook(HOOK_SKILL_STATUS, lambda e: state["status"].get(e.arg(1), 0), 2)
    m.hook(
        HOOK_SET_HAND_SKILL,
        lambda e: (state["set_calls"].append((reg_ecx(e), reg_edx(e), e.arg(0), e.arg(1))), 0)[1],
        2,
    )

    unit = 0x4444
    saved = m.alloc(0x10)
    # saved layout: +0 right_sid, +4 left_sid, +8 right_item, +0xc left_item
    cases = [
        ("both_zero", (0, 0, 0, 0), {}, 0, 0, {}, []),
        ("both_valid", (20, 10, 2, 1), {(10, 1): 0xA, (20, 2): 0xB}, 0, 0, {0xA: 0, 0xB: 0}, [(unit, 1, 10, 1), (unit, 0, 20, 2)]),
        ("already_active", (20, 10, 2, 1), {(10, 1): 0xA, (20, 2): 0xB}, 0xA, 0xB, {0xA: 0, 0xB: 0}, []),
        ("status_2_7_skip", (20, 10, 2, 1), {(10, 1): 0xA, (20, 2): 0xB}, 0, 0, {0xA: 2, 0xB: 7}, []),
        ("status_1_5_keep", (20, 10, 2, 1), {(10, 1): 0xA, (20, 2): 0xB}, 0, 0, {0xA: 1, 0xB: 5}, [(unit, 1, 10, 1), (unit, 0, 20, 2)]),
        ("missing_node", (20, 10, 2, 1), {(20, 2): 0xB}, 0, 0, {0xB: 0}, [(unit, 0, 20, 2)]),
    ]
    for label, vals, found, cur_l, cur_r, st_map, want_calls in cases:
        m.w32(saved + 0x00, vals[0])
        m.w32(saved + 0x04, vals[1])
        m.w32(saved + 0x08, vals[2])
        m.w32(saved + 0x0C, vals[3])
        state["found"] = found
        state["cur_l"] = cur_l
        state["cur_r"] = cur_r
        state["status"] = st_map
        state["set_calls"].clear()
        m.call(FUNC_RESTORE_HANDS, regs={"esi": unit, "edi": saved}, require_return=True)
        results.append((f"restore_hands/{label}", state["set_calls"] == want_calls, f"{state['set_calls']}"))


def test_monster_owner_info(results):
    m, *_ = make_machine()
    # Zero hooks — runs natively.
    unit = m.alloc(0x40)
    mdata = m.alloc(0x40)
    ai = m.alloc(0x40)
    out_type = m.alloc(4)
    out_id = m.alloc(4)

    m.w32(unit + 0x14, mdata)
    m.w32(mdata + 0x28, ai)
    m.w32(ai + 0x2C, 7)
    m.w32(ai + 0x30, 0x42)

    # null unit -> out_type = -1
    m.w32(out_type, 0x99)
    m.call(FUNC_MONSTER_OWNER_INFO, out_id, ecx=0, edx=out_type, require_return=True)
    results.append(("owner_info/null_unit", read_i32(m, out_type) == -1, f"{read_i32(m, out_type)}"))

    # non-monster -> out_type = -1
    m.w32(unit, 0)
    m.w32(out_type, 0x99)
    m.call(FUNC_MONSTER_OWNER_INFO, out_id, ecx=unit, edx=out_type, require_return=True)
    results.append(("owner_info/non_monster", read_i32(m, out_type) == -1, f"{read_i32(m, out_type)}"))

    # monster with [ai+0x28] == 0 -> out_type = -1
    m.w32(unit, 1)
    m.w32(ai + 0x28, 0)
    m.w32(out_type, 0x99)
    m.call(FUNC_MONSTER_OWNER_INFO, out_id, ecx=unit, edx=out_type, require_return=True)
    results.append(("owner_info/no_owner", read_i32(m, out_type) == -1, f"{read_i32(m, out_type)}"))

    # monster with owner -> writes type=7, id=0x42
    m.w32(ai + 0x28, 1)
    m.w32(out_type, 0x99)
    m.w32(out_id, 0x99)
    m.call(FUNC_MONSTER_OWNER_INFO, out_id, ecx=unit, edx=out_type, require_return=True)
    results.append((
        "owner_info/has_owner",
        m.r32(out_type) == 7 and m.r32(out_id) == 0x42,
        f"type={m.r32(out_type)} id={m.r32(out_id):#x}",
    ))


def test_apply_passive_stats(results):
    m, _, skills, *_ = make_machine()
    state = {"calcs": {}, "set_stat": [], "set_wrap": [], "recalc": []}

    m.hook(HOOK_EVAL_CALC, lambda e: state["calcs"].get(e.arg(1), 0), 4)
    m.hook(HOOK_SET_STAT, lambda e: (state["set_stat"].append((e.arg(0), e.arg(1), e.arg(2), e.arg(3))), 0)[1], 4)
    m.hook(HOOK_SET_STAT_WRAP, lambda e: (state["set_wrap"].append((e.arg(0), e.arg(1), e.arg(2), e.arg(3))), 0)[1], 4)
    m.hook(HOOK_RECALC_SPEED, lambda e: (state["recalc"].append((e.arg(0), e.arg(1), e.arg(2))), 0)[1], 3)

    row = skills + 5 * SKILL_STRIDE
    # 5 slots: negative skip, OOB skip, regular stat 10 (val 0 skipped), stat 12 (val 7), stat 0x44 (val 9 -> also 0x45)
    slots = [(-1, 0x101), (STAT_COUNT, 0x102), (10, 0x103), (12, 0x104), (0x44, 0x105)]
    for idx, (stat_id, calc_id) in enumerate(slots):
        write_i16(m, row + 0x98 + 2 * idx, stat_id)
        m.w32(row + 0xA4 + 4 * idx, calc_id)

    state["calcs"] = {0x101: 5, 0x102: 5, 0x103: 0, 0x104: 7, 0x105: 9}
    unit = 0x7000
    stat_list = 0x8000

    for label, u_ptr, sl_ptr, r_ptr, sid, want_apply in [
        ("null_unit", 0, stat_list, row, 5, False),
        ("null_sl", unit, 0, row, 5, False),
        ("oob_sid", unit, stat_list, 0, -1, False),
        ("direct_row", unit, stat_list, row, 5, True),
        ("lookup_sid", unit, stat_list, 0, 5, True),
    ]:
        state["set_stat"].clear()
        state["set_wrap"].clear()
        state["recalc"].clear()
        m.call(FUNC_APPLY_PASSIVE_STATS, r_ptr, sid & 0xFFFFFFFF, 3, ecx=u_ptr, edx=sl_ptr, require_return=True)
        if want_apply:
            results.append((
                f"passive_stats/{label}/set_stat",
                state["set_stat"] == [(stat_list, 12, 7, 0), (stat_list, 0x44, 9, 0)],
                f"{state['set_stat']}",
            ))
            results.append((
                f"passive_stats/{label}/set_wrap",
                state["set_wrap"] == [(stat_list, 0x45, 9, 0)],
                f"{state['set_wrap']}",
            ))
            results.append((
                f"passive_stats/{label}/recalc",
                state["recalc"] == [(unit, ADDR_PASSIVE_SRC, 0x12C)],
                f"{state['recalc']}",
            ))
        else:
            results.append((
                f"passive_stats/{label}/no_calls",
                not state["set_stat"] and not state["set_wrap"] and not state["recalc"],
                f"{state}",
            ))


def test_state_masks(results, dump):
    m, _, _, _, restrict_mask, drop_mask = make_machine()
    state = {"ret": 0, "calls": []}
    m.hook(HOOK_HAS_STATE_MASK, lambda e: (state["calls"].append((reg_eax(e), reg_ebx(e))), state["ret"])[1], 0)
    unit = 0x6060
    for want_ret in (0, 1):
        state["ret"] = want_ret
        state["calls"].clear()
        ret = m.call(FUNC_HAS_RESTRICT_STATE, ecx=unit, require_return=True)
        results.append((f"restrict_state/ret_{want_ret}", ret == want_ret and state["calls"] == [(unit, restrict_mask)], f"ret={ret} calls={state['calls']}"))
        dump["restrict"].append((want_ret, ret))

        state["calls"].clear()
        ret = m.call(FUNC_HAS_DROP_STATE, unit, require_return=True)
        results.append((f"drop_state/ret_{want_ret}", ret == want_ret and state["calls"] == [(unit, drop_mask)], f"ret={ret} calls={state['calls']}"))


def emit_dump(dump):
    print("// Generated by tools/emu/tick_hooks.py --dump")
    print("// Do not edit by hand; regenerate from stock Game.exe 1.14d.")
    print()
    print("struct ShrineCase { int code; int clvl; int missile_id; int spawns; int lvl; };")
    print("static constexpr ShrineCase kShrineCases[] = {")
    for code, clvl, mid, spawns, lvl in dump["shrines"]:
        print(f"    {{ {code}, {clvl}, {mid}, {spawns}, {lvl} }},")
    print("};")
    print()
    print("struct RestrictCase { int shifted; int want_restrict; };")
    print("static constexpr RestrictCase kRestrictCases[] = {")
    for shifted, want_restrict in dump["restrict"]:
        print(f"    {{ {shifted}, {want_restrict} }},")
    print("};")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dump", action="store_true", help="emit C++ case table")
    parser.add_argument("--break", dest="force_break", action="store_true", help="flip one check to verify failure")
    args = parser.parse_args()

    results = []
    dump = {"shrines": [], "restrict": []}
    test_impregnate_death_fx(results)
    test_shrine_missiles(results, dump)
    test_clt_leap_start(results)
    test_restore_hands(results)
    test_monster_owner_info(results)
    test_apply_passive_stats(results)
    test_state_masks(results, dump)

    if args.force_break:
        name, _, _ = results[0]
        results[0] = (name, False, "forced break")

    failed = [(name, msg) for name, ok, msg in results if not ok]
    if args.dump:
        if failed:
            for name, msg in failed:
                print(f"FAIL: {name}: {msg}", file=sys.stderr)
            return 1
        emit_dump(dump)
        return 0

    for name, msg in failed:
        print(f"FAIL: {name}: {msg}")
    print(f"tick_hooks: {len(results)} checks, {len(failed)} differ")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
