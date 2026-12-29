# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for 11 pet/summon/vine skill functions in stock game.exe 1.14d.

Verifies 11 functions referenced by components/game/fight/pets.cpp directly
against /game/Game.exe (all executed unhooked via direct m.call):
  0x4ad0c0  fire_golem_death (MonUMod goboom client death FX)
  0x4f0c20  ce_clt_start (stores target coords on skill node +0x18/+0x1c)
  0x4f0cd0  ce_clt_do78 (cltdofunc 78: corpse explosion missile + prgsound)
  0x5751a0  pet_death_notify (pet list remove / merc flag + cost packet)
  0x5d1c30  vine_launch (4-way heading vine missile launcher)
  0x5d1cd0  vine_srv_do130 (srvdofunc 130: Poison Creeper Vine Attack)
  0x5d2a10  corpse_cycler_st63 (srvstfunc 63: Carrion Vine / Solar Creeper)
  0x5ded00  pet_approach (approach wrapper pushing 0xf, 0, 0, 1)
  0x5ed710  druid_wolf_dispatch (DruidWolf think: 0x1a4 Spirit Wolf vs Fenris)
  0x621ce0  unit_set_rider (attach or detach rider unit and state 0x62)
  0x63a2b0  has_progressive_state (checks progressive_* state mask)

Usage:
  uv --directory tools/emu run --offline python pets_hooks.py
  uv --directory tools/emu run --offline python pets_hooks.py --dump
  uv --directory tools/emu run --offline python pets_hooks.py --break
"""

import argparse
import struct
import sys

import emu

GAME_EXE = "/game/Game.exe"

FUNC_FIRE_GOLEM_DEATH = 0x4AD0C0
FUNC_CE_CLT_START = 0x4F0C20
FUNC_CE_CLT_DO78 = 0x4F0CD0
FUNC_PET_DEATH_NOTIFY = 0x5751A0
FUNC_VINE_LAUNCH = 0x5D1C30
FUNC_VINE_SRV_DO130 = 0x5D1CD0
FUNC_CORPSE_CYCLER_ST63 = 0x5D2A10
FUNC_PET_APPROACH = 0x5DED00
FUNC_DRUID_WOLF_DISPATCH = 0x5ED710
FUNC_UNIT_SET_RIDER = 0x621CE0
FUNC_HAS_PROGRESSIVE_STATE = 0x63A2B0

ADDR_TABLES_PTR = 0x744304
ADDR_MERC_STR_PTR = 0x6E15D8
ADDR_PET_DEATH_CB = 0x574410
ADDR_VINE_CB = 0x5C9290
SKILL_STRIDE = 0x23C
SKILL_COUNT = 20
MISSILE_COUNT = 200
PETTYPE_COUNT = 10

# Hooked leaf helpers (every nstack verified against RET N in Game.exe 1.14d).
HOOK_UNIT_X = 0x45ADF0           # ret
HOOK_UNIT_Y = 0x45AE20           # ret
HOOK_GET_TARGET = 0x4648F0       # ret
HOOK_PLAY_SOUND = 0x4B9A00       # ret 0xc
HOOK_SPAWN_CLT_MSL = 0x4CDB40    # ret 0x10
HOOK_SEND_MERC_COST = 0x53E0E0   # ret 4
HOOK_FIND_CLIENT_PTR = 0x5531C0  # ret 4
HOOK_FIND_UNIT = 0x553540        # ret 8
HOOK_NOTIFY_PET_DEAD = 0x5538D0  # ret 4
HOOK_GET_CAST_POS = 0x56D2C0     # ret 8
HOOK_START_CORPSE_SK = 0x571AA0  # ret 0x14
HOOK_GET_PET_TYPE = 0x574A20     # ret
HOOK_REMOVE_PET = 0x5750E0       # ret 8
HOOK_GET_OWNER = 0x58F0D0        # ret
HOOK_CREATE_SRV_MSL = 0x59FA30   # ret
HOOK_APPROACH_IMPL = 0x5DEB60    # ret 0x18
HOOK_SPIRIT_WOLF = 0x5ECEE0      # ret 4
HOOK_FENRIS_WOLF = 0x5ED2A0      # ret 4
HOOK_GET_SEL_SKILL = 0x620250    # ret 4
HOOK_GET_FRAME_INFO = 0x621810   # ret 0xc
HOOK_ATTACH_RIDER = 0x621C30     # ret 4
HOOK_GET_PLAYER_DATA = 0x6221A0  # ret 4
HOOK_GET_STAT_LIST = 0x6256B0    # ret 8
HOOK_FREE_STAT_LIST = 0x626CD0   # ret 4
HOOK_DETACH_STAT_LIST = 0x6277E0 # ret 8
HOOK_SET_STATE = 0x639DB0        # ret 0xc
HOOK_HAS_STATE = 0x639DF0        # ret 8
HOOK_HAS_STATE_MASK = 0x63A130   # ret
HOOK_SKILL_GET_18 = 0x6444A0     # ret 4
HOOK_SKILL_GET_1C = 0x6444D0     # ret 4
HOOK_SKILL_SET_18 = 0x644560     # ret 8
HOOK_SKILL_SET_1C = 0x6445A0     # ret 8
HOOK_EVAL_CALC = 0x646CA0        # ret 0x10
HOOK_PATH_X = 0x6488C0           # ret 4
HOOK_PATH_Y = 0x648900           # ret 4
HOOK_CLEAR_CORPSE = 0x64C040     # ret 4
HOOK_GET_MERC_COST = 0x6637B0    # ret 4


def write_i16(machine, addr, val):
    machine.mu.mem_write(addr, struct.pack("<h", val))


def write_u16(machine, addr, val):
    machine.mu.mem_write(addr, struct.pack("<H", val))


def read_i32(machine, addr):
    return struct.unpack("<i", machine.read(addr, 4))[0]


def make_machine():
    m = emu.Emu(GAME_EXE)
    tables = m.alloc(0x1000)
    skills = m.alloc(SKILL_STRIDE * SKILL_COUNT)
    mask_ptr = m.alloc(0x20)
    m.w32(ADDR_TABLES_PTR, tables)
    m.w32(tables + 0xDC, mask_ptr)
    m.w32(tables + 0xB6C, MISSILE_COUNT)
    m.w32(tables + 0xB98, skills)
    m.w32(tables + 0xBA0, SKILL_COUNT)
    m.w32(tables + 0xBF0, PETTYPE_COUNT)
    return m, tables, skills, mask_ptr


def reg_ecx(m):
    return m.mu.reg_read(emu.UC_X86_REG_ECX)


def reg_edx(m):
    return m.mu.reg_read(emu.UC_X86_REG_EDX)


def reg_eax(m):
    return m.mu.reg_read(emu.UC_X86_REG_EAX)


def reg_ebx(m):
    return m.mu.reg_read(emu.UC_X86_REG_EBX)


def reg_esi(m):
    return m.mu.reg_read(emu.UC_X86_REG_ESI)


def test_fire_golem_death(results, dump):
    m, _, _, _ = make_machine()
    state = {"frame": 4, "x": 50, "y": 60, "frame_calls": 0, "spawns": [], "sounds": []}

    def on_frame(e):
        state["frame_calls"] += 1
        e.w32(e.arg(1), state["frame"])
        e.w32(e.arg(2), 0)
        return 1

    def on_spawn(e):
        state["spawns"].append((reg_ecx(e), reg_edx(e), e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0xCAFE

    def on_sound(e):
        state["sounds"].append((reg_ecx(e), reg_edx(e), e.arg(0), e.arg(1), e.arg(2)))
        return 1

    m.hook(HOOK_GET_FRAME_INFO, on_frame, 3)
    m.hook(HOOK_UNIT_X, lambda e: state["x"], 0)
    m.hook(HOOK_UNIT_Y, lambda e: state["y"], 0)
    m.hook(HOOK_SPAWN_CLT_MSL, on_spawn, 4)
    m.hook(HOOK_PLAY_SOUND, on_sound, 3)

    unit = m.alloc(0x100)
    cases = [
        ("arg1_zero", unit, 0, 0, 4, 0, 0),
        ("non_dt_unit", unit, 1, 1, 4, 1, 0),
        ("frame_3", unit, 1, 0, 3, 1, 0),
        ("frame_4_fire", unit, 1, 0, 4, 1, 5),
        ("null_unit_frame_4", 0, 1, 0, 4, 1, 5),
    ]
    for label, u_ptr, arg1, mode_10, frame, want_fcalls, want_spawns in cases:
        state["frame"] = frame
        state["frame_calls"] = 0
        state["spawns"].clear()
        state["sounds"].clear()
        if u_ptr:
            m.w32(u_ptr + 0x10, mode_10)
        m.call(FUNC_FIRE_GOLEM_DEATH, arg1, ecx=u_ptr, require_return=True)
        ok_fc = state["frame_calls"] == want_fcalls
        ok_sp = len(state["spawns"]) == want_spawns
        results.append((f"fire_golem_death/{label}/fcalls", ok_fc, f"{state['frame_calls']} != {want_fcalls}"))
        results.append((f"fire_golem_death/{label}/spawns", ok_sp, f"{len(state['spawns'])} != {want_spawns}"))
        if want_spawns == 5:
            want_coords = [
                (u_ptr, 0x52, 50, 60, 0, 1),
                (u_ptr, 0x52, 51, 61, 0, 1),
                (u_ptr, 0x52, 51, 59, 0, 1),
                (u_ptr, 0x52, 49, 61, 0, 1),
                (u_ptr, 0x52, 49, 59, 0, 1),
            ]
            results.append((f"fire_golem_death/{label}/coords", state["spawns"] == want_coords, f"{state['spawns']}"))
            want_snd = [(0x99A, u_ptr, 0, 0, 0)]
            results.append((f"fire_golem_death/{label}/sound", state["sounds"] == want_snd, f"{state['sounds']}"))
            if label == "frame_4_fire":
                dump["golem"].append((frame, len(state["spawns"]), int(len(state["sounds"]) > 0)))
        else:
            results.append((f"fire_golem_death/{label}/no_sound", not state["sounds"], f"{state['sounds']}"))
            if label == "frame_3":
                dump["golem"].append((frame, len(state["spawns"]), int(len(state["sounds"]) > 0)))


def test_ce_clt_start(results):
    m, _, _, _ = make_machine()
    state = {"sel": 0, "target": 0, "px_calls": 0, "py_calls": 0, "set18": [], "set1c": []}

    m.hook(HOOK_GET_SEL_SKILL, lambda e: state["sel"], 1)
    m.hook(HOOK_GET_TARGET, lambda e: state["target"], 0)
    m.hook(HOOK_PATH_X, lambda e: (state.__setitem__("px_calls", state["px_calls"] + 1), 111)[1], 1)
    m.hook(HOOK_PATH_Y, lambda e: (state.__setitem__("py_calls", state["py_calls"] + 1), 222)[1], 1)
    m.hook(HOOK_SKILL_SET_18, lambda e: (state["set18"].append((e.arg(0), e.arg(1))), 0)[1], 2)
    m.hook(HOOK_SKILL_SET_1C, lambda e: (state["set1c"].append((e.arg(0), e.arg(1))), 0)[1], 2)

    unit = m.alloc(0x80)
    skill_node = m.alloc(0x40)
    target = m.alloc(0x80)
    path = m.alloc(0x40)
    m.w32(path + 0x0C, 333)
    m.w32(path + 0x10, 444)

    cases = [
        ("null_sel", 0, 0, 0, 0, 0, [], [], 0),
        ("null_target", skill_node, 0, 0, 0, 0, [], [], 0),
        ("dyn_with_path", skill_node, target, 1, path, 1, [(skill_node, 111)], [(skill_node, 222)], 1),
        ("dyn_type3", skill_node, target, 3, path, 1, [(skill_node, 111)], [(skill_node, 222)], 1),
        ("dyn_null_path", skill_node, target, 1, 0, 1, [(skill_node, 0)], [(skill_node, 0)], 0),
        ("static_type2", skill_node, target, 2, path, 1, [(skill_node, 333)], [(skill_node, 444)], 0),
        ("static_type4", skill_node, target, 4, path, 1, [(skill_node, 333)], [(skill_node, 444)], 0),
        ("static_type5", skill_node, target, 5, path, 1, [(skill_node, 333)], [(skill_node, 444)], 0),
    ]
    for label, sel, tgt, utype, p_ptr, want_ret, want_18, want_1c, want_pcalls in cases:
        state["sel"] = sel
        state["target"] = tgt
        state["px_calls"] = 0
        state["py_calls"] = 0
        state["set18"].clear()
        state["set1c"].clear()
        if tgt:
            m.w32(tgt, utype)
            m.w32(tgt + 0x2C, p_ptr)
        ret = m.call(FUNC_CE_CLT_START, 0, ecx=unit, require_return=True)
        results.append((f"ce_clt_start/{label}/ret", ret == want_ret, f"{ret} != {want_ret}"))
        results.append((f"ce_clt_start/{label}/set18", state["set18"] == want_18, f"{state['set18']}"))
        results.append((f"ce_clt_start/{label}/set1c", state["set1c"] == want_1c, f"{state['set1c']}"))
        results.append((
            f"ce_clt_start/{label}/path_calls",
            state["px_calls"] == want_pcalls and state["py_calls"] == want_pcalls,
            f"px={state['px_calls']} py={state['py_calls']} want={want_pcalls}",
        ))


def test_ce_clt_do78(results, dump):
    m, _, skills, _ = make_machine()
    state = {"sel": 0, "x": 10, "y": 20, "m1_ret": 0x1234, "spawns": [], "sounds": []}

    def on_spawn(e):
        mid = reg_edx(e)
        state["spawns"].append((reg_ecx(e), mid, e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return state["m1_ret"] if len(state["spawns"]) == 1 else 0x5678

    def on_sound(e):
        state["sounds"].append((reg_ecx(e), reg_edx(e), e.arg(0), e.arg(1), e.arg(2)))
        return 1

    m.hook(HOOK_GET_SEL_SKILL, lambda e: state["sel"], 1)
    m.hook(HOOK_SKILL_GET_18, lambda e: state["x"], 1)
    m.hook(HOOK_SKILL_GET_1C, lambda e: state["y"], 1)
    m.hook(HOOK_SPAWN_CLT_MSL, on_spawn, 4)
    m.hook(HOOK_PLAY_SOUND, on_sound, 3)

    unit = m.alloc(0x80)
    skill_node = m.alloc(0x40)

    def setup_skill(sid, m1, m2, snd):
        row = skills + sid * SKILL_STRIDE
        write_i16(m, row + 0xEA, m1)
        write_i16(m, row + 0xEC, m2)
        write_u16(m, row + 0x10E, snd)

    setup_skill(5, 10, 11, 777)
    setup_skill(6, 10, 11, 777)
    setup_skill(7, -1, 11, 777)
    setup_skill(8, 10, 11, 0)
    setup_skill(9, 10, 11, 0x8000)
    skill_inputs = {
        5: (10, 11, 777),
        6: (10, 11, 777),
        7: (-1, 11, 777),
        8: (10, 11, 0),
        9: (10, 11, -32768),
    }

    cases = [
        ("oob_neg", -1, skill_node, 10, 20, 0x1234, 0, [], []),
        ("oob_hi", SKILL_COUNT, skill_node, 10, 20, 0x1234, 0, [], []),
        ("null_sel", 5, 0, 10, 20, 0x1234, 0, [], []),
        ("zero_x", 5, skill_node, 0, 20, 0x1234, 0, [], []),
        ("zero_y", 5, skill_node, 10, 0, 0x1234, 0, [], []),
        (
            "happy_both", 5, skill_node, 10, 20, 0x1234, 1,
            [(unit, 10, 10, 20, 5, 3), (unit, 11, 10, 20, 5, 3)],
            [(777, 0x1234, 0, 0, 0)],
        ),
        (
            "m1_fails", 6, skill_node, 10, 20, 0, 0,
            [(unit, 10, 10, 20, 6, 3)],
            [],
        ),
        (
            "m1_neg_m2_only", 7, skill_node, 10, 20, 0x1234, 1,
            [(unit, 11, 10, 20, 7, 3)],
            [],
        ),
        (
            "zero_sound", 8, skill_node, 10, 20, 0x1234, 1,
            [(unit, 10, 10, 20, 8, 3), (unit, 11, 10, 20, 8, 3)],
            [],
        ),
        (
            "neg_sound", 9, skill_node, 10, 20, 0x1234, 1,
            [(unit, 10, 10, 20, 9, 3), (unit, 11, 10, 20, 9, 3)],
            [],
        ),
    ]
    for label, sid, sel, sx, sy, m1_ret, want_ret, want_sp, want_snd in cases:
        state["sel"] = sel
        state["x"] = sx
        state["y"] = sy
        state["m1_ret"] = m1_ret
        state["spawns"].clear()
        state["sounds"].clear()
        ret = m.call(FUNC_CE_CLT_DO78, 3, ecx=unit, edx=sid & 0xFFFFFFFF, require_return=True)
        results.append((f"ce_clt_do78/{label}/ret", ret == want_ret, f"{ret} != {want_ret}"))
        results.append((f"ce_clt_do78/{label}/spawns", state["spawns"] == want_sp, f"{state['spawns']}"))
        results.append((f"ce_clt_do78/{label}/sounds", state["sounds"] == want_snd, f"{state['sounds']}"))
        if label in ("happy_both", "m1_neg_m2_only", "zero_sound", "neg_sound"):
            m1_in, m2_in, snd_in = skill_inputs[sid]
            dump["ce_do78"].append((label, m1_in, m2_in, snd_in, ret, len(state["spawns"]), int(len(state["sounds"]) > 0)))


def test_pet_death_notify(results):
    m, _, _, _ = make_machine()
    state = {
        "pdata": 0,
        "ptype": 3,
        "removed": [],
        "cost_calls": [],
        "client_calls": [],
        "send_calls": [],
        "notify_calls": [],
    }

    m.hook(HOOK_GET_PLAYER_DATA, lambda e: state["pdata"], 1)
    m.hook(HOOK_GET_PET_TYPE, lambda e: state["ptype"], 0)
    m.hook(
        HOOK_REMOVE_PET,
        lambda e: (state["removed"].append((reg_ecx(e), reg_edx(e), e.arg(0), e.arg(1))), 0)[1],
        2,
    )
    m.hook(HOOK_GET_MERC_COST, lambda e: (state["cost_calls"].append(e.arg(0)), 0x1234)[1], 1)
    m.hook(
        HOOK_FIND_CLIENT_PTR,
        lambda e: (state["client_calls"].append((reg_ecx(e), reg_edx(e), e.arg(0))), 0xBEEF)[1],
        1,
    )
    m.hook(
        HOOK_SEND_MERC_COST,
        lambda e: (state["send_calls"].append((reg_ecx(e), reg_edx(e) & 0xFFFF, e.arg(0))), 0)[1],
        1,
    )

    def on_notify(e):
        ctx = e.arg(0)
        words = [e.r32(ctx + 4 * i) for i in range(7)]
        state["notify_calls"].append((reg_ecx(e), reg_edx(e), words))
        return 0

    m.hook(HOOK_NOTIFY_PET_DEAD, on_notify, 1)

    game = 0x1000
    owner = m.alloc(0x80)
    pet = m.alloc(0x80)
    m.w32(pet + 0x0C, 0x42)

    pdata = m.alloc(0x80)
    pet_table = m.alloc(0x20)
    buckets = m.alloc(12 * PETTYPE_COUNT)
    m.w32(pet_table, buckets)

    node1 = m.alloc(0x20)
    node2 = m.alloc(0x20)
    m.w32(node1 + 0x00, 0)
    m.w32(node1 + 0x04, 0x99)
    m.w32(node1 + 0x14, node2)
    m.w32(node2 + 0x00, 0)
    m.w32(node2 + 0x04, 0x42)
    write_u16(m, node2 + 0x0C, 0x0123)
    m.w32(node2 + 0x14, 0)
    m.w32(buckets + 7 * 12, node1)

    def reset(pt_ptr, ptype):
        state["pdata"] = pdata
        state["ptype"] = ptype
        state["removed"].clear()
        state["cost_calls"].clear()
        state["client_calls"].clear()
        state["send_calls"].clear()
        state["notify_calls"].clear()
        m.w32(pdata + 0x44, pt_ptr)
        m.w32(node1 + 0x00, 0)
        m.w32(node2 + 0x00, 0)

    # Case 1: null pet table -> no calls.
    reset(0, 3)
    m.call(FUNC_PET_DEATH_NOTIFY, pet, ecx=game, edx=owner, require_return=True)
    results.append((
        "pet_death_notify/null_table",
        not state["removed"] and not state["notify_calls"] and not state["send_calls"],
        f"{state}",
    ))

    # Case 2: non-merc (ptype=3, unlinked).
    reset(pet_table, 3)
    m.call(FUNC_PET_DEATH_NOTIFY, pet, ecx=game, edx=owner, require_return=True)
    results.append((
        "pet_death_notify/non_merc/remove",
        state["removed"] == [(game, owner, 0x42, 0)],
        f"{state['removed']}",
    ))
    results.append((
        "pet_death_notify/non_merc/notify",
        state["notify_calls"] == [(game, ADDR_PET_DEATH_CB, [0x42, 0, 0, 0, 0, 0, 0])],
        f"{state['notify_calls']}",
    ))
    results.append(("pet_death_notify/non_merc/no_cost", not state["send_calls"], f"{state['send_calls']}"))

    # Case 3: merc (ptype=7, 2nd node in linked list).
    reset(pet_table, 7)
    m.call(FUNC_PET_DEATH_NOTIFY, pet, ecx=game, edx=owner, require_return=True)
    results.append(("pet_death_notify/merc/no_remove", not state["removed"], f"{state['removed']}"))
    results.append(("pet_death_notify/merc/node_flag", m.r32(node2) == 1 and m.r32(node1) == 0, f"{m.r32(node1)} {m.r32(node2)}"))
    results.append(("pet_death_notify/merc/cost", state["cost_calls"] == [pet], f"{state['cost_calls']}"))
    results.append((
        "pet_death_notify/merc/client",
        state["client_calls"] == [(owner, ADDR_MERC_STR_PTR, 0x2BA)],
        f"{state['client_calls']}",
    ))
    results.append((
        "pet_death_notify/merc/send",
        state["send_calls"] == [(0xBEEF, 0x0123, 0x1234)],
        f"{state['send_calls']}",
    ))
    results.append((
        "pet_death_notify/merc/notify",
        state["notify_calls"] == [(game, ADDR_PET_DEATH_CB, [0x42, 0, 0, 0, 0, 0, 0])],
        f"{state['notify_calls']}",
    ))

    # Case 4: null pet_unit -> pet_id = 0xffffffff.
    reset(pet_table, 3)
    m.call(FUNC_PET_DEATH_NOTIFY, 0, ecx=game, edx=owner, require_return=True)
    results.append((
        "pet_death_notify/null_pet/remove",
        state["removed"] == [(game, owner, 0xFFFFFFFF, 0)],
        f"{state['removed']}",
    ))
    results.append((
        "pet_death_notify/null_pet/notify",
        state["notify_calls"] == [(game, ADDR_PET_DEATH_CB, [0xFFFFFFFF, 0, 0, 0, 0, 0, 0])],
        f"{state['notify_calls']}",
    ))

    # Case 5: ptype >= PETTYPE_COUNT -> calls remove, skips table walk & notify.
    reset(pet_table, PETTYPE_COUNT)
    m.call(FUNC_PET_DEATH_NOTIFY, pet, ecx=game, edx=owner, require_return=True)
    results.append((
        "pet_death_notify/oob_ptype/remove",
        state["removed"] == [(game, owner, 0x42, 0)],
        f"{state['removed']}",
    ))
    results.append((
        "pet_death_notify/oob_ptype/no_notify",
        not state["notify_calls"] and not state["send_calls"],
        f"{state['notify_calls']} {state['send_calls']}",
    ))


def read_vine_create(e, ptr):
    return (
        e.r32(ptr + 0x00),  # flags
        e.r32(ptr + 0x04),  # owner
        e.r32(ptr + 0x10),  # missile_id
        e.r32(ptr + 0x14),  # tx
        e.r32(ptr + 0x18),  # ty
        read_i32(e, ptr + 0x1C),  # dx
        read_i32(e, ptr + 0x20),  # dy
        e.r32(ptr + 0x2C),  # skill_id
        e.r32(ptr + 0x30),  # lvl
        e.r32(ptr + 0x54),  # cb
        e.r32(ptr + 0x58),  # idx
    )


def test_vine_launch_and_do130(results, dump):
    m, _, skills, _ = make_machine()
    state = {"pos_ret": 1, "tx": 25, "ty": 35, "created": [], "calc_args": [], "calc_ret": 0}

    def on_cast_pos(e):
        e.w32(e.arg(0), state["tx"])
        e.w32(e.arg(1), state["ty"])
        return state["pos_ret"]

    def on_create(e):
        state["created"].append((reg_ecx(e), read_vine_create(e, reg_edx(e))))
        return 0x777

    def on_eval_calc(e):
        state["calc_args"].append((e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return state["calc_ret"]

    # Leave 0x681EF0 (memset) unhooked.
    m.hook(HOOK_GET_CAST_POS, on_cast_pos, 2)
    m.hook(HOOK_CREATE_SRV_MSL, on_create, 0)
    m.hook(HOOK_EVAL_CALC, on_eval_calc, 4)

    game = 0x2000
    unit = m.alloc(0x100)

    # Direct tests of 0x5d1c30.
    state["pos_ret"] = 0
    state["created"].clear()
    ret = m.call(
        FUNC_VINE_LAUNCH, 55, 9, 4,
        regs={"eax": unit, "edi": game, "ebx": 3},
        require_return=True,
    )
    results.append(("vine_launch/pos_fail", ret == 0 and not state["created"], f"ret={ret} created={state['created']}"))

    state["pos_ret"] = 1
    state["created"].clear()
    ret = m.call(
        FUNC_VINE_LAUNCH, 55, 9, 4,
        regs={"eax": unit, "edi": game, "ebx": 0},
        require_return=True,
    )
    results.append(("vine_launch/count_0", ret == 1 and not state["created"], f"ret={ret} created={state['created']}"))

    state["pos_ret"] = 1
    state["created"].clear()
    ret = m.call(
        FUNC_VINE_LAUNCH, 55, 9, 4,
        regs={"eax": unit, "edi": game, "ebx": 6},
        require_return=True,
    )
    want_dirs = [(0, 1), (0, -1), (1, 0), (-1, 0), (0, 1), (0, -1)]
    want_created = [
        (game, (3, unit, 55, 25, 35, dx, dy, 9, 4, ADDR_VINE_CB, k))
        for k, (dx, dy) in enumerate(want_dirs)
    ]
    results.append(("vine_launch/count_6/ret", ret == 1, f"{ret}"))
    results.append(("vine_launch/count_6/created", state["created"] == want_created, f"{state['created']}"))

    # Direct tests of 0x5d1cd0 (calls 0x5d1c30 unhooked).
    def setup_skill(sid, srv_msl, calc1):
        row = skills + sid * SKILL_STRIDE
        write_i16(m, row + 0x48, srv_msl)
        m.w32(row + 0x138, calc1)

    setup_skill(10, 0, 0xABCD)
    setup_skill(11, -1, 0xABCD)
    setup_skill(12, MISSILE_COUNT, 0xABCD)
    setup_skill(13, 55, 0x1234)

    do_cases = [
        ("oob_sid", -1, 1, 0, 0, 0, 0, 0),
        ("msl_zero", 10, 1, 5, 0, 0, 0, 0),
        ("msl_neg", 11, 1, 5, 0, 0, 0, 0),
        ("msl_oob", 12, 1, 5, 0, 0, 0, 0),
        ("calc_zero", 13, 1, 0, 0, 0x40, 0, 1),
        ("calc_1", 13, 1, 1, 1, 0x40, 1, 1),
        ("calc_4", 13, 1, 4, 1, 0x40, 4, 1),
        ("calc_5", 13, 1, 5, 1, 0x40, 5, 1),
        ("calc_3_pos_fail", 13, 0, 3, 1, 0x40, 0, 1),
    ]
    for label, sid, pos_ret, calc_ret, want_ret, want_flag, want_cnt, want_eval in do_cases:
        state["pos_ret"] = pos_ret
        state["calc_ret"] = calc_ret
        state["calc_args"].clear()
        state["created"].clear()
        m.w32(unit + 0xC4, 0)
        ret = m.call(FUNC_VINE_SRV_DO130, sid & 0xFFFFFFFF, 4, ecx=game, edx=unit, require_return=True)
        got_flag = m.r32(unit + 0xC4)
        results.append((f"vine_do130/{label}/ret", ret == want_ret, f"{ret} != {want_ret}"))
        results.append((f"vine_do130/{label}/flag", got_flag == want_flag, f"{got_flag:#x} != {want_flag:#x}"))
        results.append((f"vine_do130/{label}/count", len(state["created"]) == want_cnt, f"{len(state['created'])} != {want_cnt}"))
        if want_eval:
            results.append((
                f"vine_do130/{label}/calc_args",
                state["calc_args"] == [(unit, 0x1234, sid, 4)],
                f"{state['calc_args']}",
            ))
        if label in ("calc_zero", "calc_1", "calc_4", "calc_5"):
            dump["vine"].append((calc_ret, ret, len(state["created"])))


def test_corpse_cycler_st63(results, dump):
    m, _, skills, _ = make_machine()
    state = {
        "owner": 0x4000,
        "corpse": 0x5000,
        "has_state": 0,
        "set_states": [],
        "cleared": [],
        "created": [],
        "start_sk": [],
    }

    # Leave 0x681EF0 (memset) unhooked.
    m.hook(HOOK_GET_OWNER, lambda e: state["owner"], 0)
    m.hook(HOOK_FIND_UNIT, lambda e: state["corpse"], 2)
    m.hook(HOOK_HAS_STATE, lambda e: (0 if (e.arg(0) != state["corpse"] or e.arg(1) != 0x76) else state["has_state"]), 2)
    m.hook(HOOK_SET_STATE, lambda e: (state["set_states"].append((e.arg(0), e.arg(1), e.arg(2))), 0)[1], 3)
    m.hook(HOOK_CLEAR_CORPSE, lambda e: (state["cleared"].append(e.arg(0)), 0)[1], 1)

    def on_create(e):
        ptr = reg_edx(e)
        state["created"].append((
            reg_ecx(e),
            e.r32(ptr + 0x00),  # flags
            e.r32(ptr + 0x04),  # owner
            e.r32(ptr + 0x08),  # corpse
            e.r32(ptr + 0x10),  # missile_id
            e.r32(ptr + 0x2C),  # skill_id
            e.r32(ptr + 0x30),  # lvl
        ))
        return 0x888

    def on_start_sk(e):
        state["start_sk"].append((reg_ecx(e), reg_edx(e), e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(4)))
        return 1

    m.hook(HOOK_CREATE_SRV_MSL, on_create, 0)
    m.hook(HOOK_START_CORPSE_SK, on_start_sk, 5)

    game = 0x3000
    unit = m.alloc(0x40)
    write_i16(m, skills + 14 * SKILL_STRIDE + 0x48, 77)
    write_i16(m, skills + 15 * SKILL_STRIDE + 0x48, 0)
    write_i16(m, skills + 16 * SKILL_STRIDE + 0x48, MISSILE_COUNT)

    cases = [
        ("null_unit", 0, 1, 14, 0x4000, 0x5000, 0, 0),
        ("non_monster", unit, 0, 14, 0x4000, 0x5000, 0, 0),
        ("oob_sid", unit, 1, -1, 0x4000, 0x5000, 0, 0),
        ("msl_zero", unit, 1, 15, 0x4000, 0x5000, 0, 0),
        ("msl_oob", unit, 1, 16, 0x4000, 0x5000, 0, 0),
        ("null_owner", unit, 1, 14, 0, 0x5000, 0, 0),
        ("null_corpse", unit, 1, 14, 0x4000, 0, 0, 0),
        ("already_used", unit, 1, 14, 0x4000, 0x5000, 1, 0),
        ("happy_path", unit, 1, 14, 0x4000, 0x5000, 0, 1),
    ]
    for label, u_ptr, u_type, sid, owner, corpse, has_st, want_ret in cases:
        state["owner"] = owner
        state["corpse"] = corpse
        state["has_state"] = has_st
        state["set_states"].clear()
        state["cleared"].clear()
        state["created"].clear()
        state["start_sk"].clear()
        if u_ptr:
            m.w32(u_ptr, u_type)
        ret = m.call(FUNC_CORPSE_CYCLER_ST63, sid & 0xFFFFFFFF, 6, ecx=game, edx=u_ptr, require_return=True)
        results.append((f"corpse_cycler/{label}/ret", ret == want_ret, f"{ret} != {want_ret}"))
        if want_ret == 1:
            results.append((f"corpse_cycler/{label}/state", state["set_states"] == [(0x5000, 0x76, 1)], f"{state['set_states']}"))
            results.append((f"corpse_cycler/{label}/clear", state["cleared"] == [0x5000], f"{state['cleared']}"))
            results.append((
                f"corpse_cycler/{label}/create",
                state["created"] == [(game, 0, 0x4000, 0x5000, 77, 14, 6)],
                f"{state['created']}",
            ))
            results.append((
                f"corpse_cycler/{label}/start",
                state["start_sk"] == [(unit, 0x5000, 14, 1, 0, 0, 0)],
                f"{state['start_sk']}",
            ))
        else:
            results.append((
                f"corpse_cycler/{label}/no_side_fx",
                not state["set_states"] and not state["created"] and not state["start_sk"],
                f"{state}",
            ))
        if label in ("already_used", "happy_path"):
            dump["cycler"].append((has_st, ret, len(state["created"])))


def test_pet_approach(results):
    m, _, _, _ = make_machine()
    state = {"ret": 1, "calls": []}

    def on_impl(e):
        state["calls"].append((
            reg_ecx(e), reg_edx(e),
            e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(4), e.arg(5),
        ))
        return state["ret"]

    m.hook(HOOK_APPROACH_IMPL, on_impl, 6)
    for label, want_ret in [("ret_1", 1), ("ret_0", 0)]:
        state["ret"] = want_ret
        state["calls"].clear()
        ret = m.call(FUNC_PET_APPROACH, 0x111, 0x222, ecx=0x333, edx=0x444, require_return=True)
        results.append((f"pet_approach/{label}/ret", ret == want_ret, f"{ret}"))
        results.append((
            f"pet_approach/{label}/args",
            state["calls"] == [(0x333, 0x444, 0x111, 0xF, 0, 0, 1, 0x222)],
            f"{state['calls']}",
        ))


def test_druid_wolf_dispatch(results, dump):
    m, _, _, _ = make_machine()
    calls = []
    m.hook(HOOK_SPIRIT_WOLF, lambda e: (calls.append(("spirit", reg_ecx(e), reg_edx(e), e.arg(0))), 0xA1)[1], 1)
    m.hook(HOOK_FENRIS_WOLF, lambda e: (calls.append(("fenris", reg_ecx(e), reg_edx(e), e.arg(0))), 0xB2)[1], 1)

    unit = m.alloc(0x20)
    cases = [
        ("spirit_1a4", unit, 0x1A4, "spirit", 0xA1),
        ("fenris_1a5", unit, 0x1A5, "fenris", 0xB2),
        ("null_unit", 0, 0, "fenris", 0xB2),
    ]
    for label, u_ptr, hc_idx, want_who, want_ret in cases:
        calls.clear()
        if u_ptr:
            m.w32(u_ptr + 4, hc_idx)
        ret = m.call(FUNC_DRUID_WOLF_DISPATCH, 0x55, ecx=0x66, edx=u_ptr, require_return=True)
        results.append((f"druid_wolf/{label}/ret", ret == want_ret, f"{ret:#x} != {want_ret:#x}"))
        results.append((f"druid_wolf/{label}/call", calls == [(want_who, 0x66, u_ptr, 0x55)], f"{calls}"))
        if u_ptr:
            dump["wolf"].append((hc_idx, int(want_who == "spirit")))


def test_unit_set_rider(results):
    m, _, _, _ = make_machine()
    state = {"sl": 0, "attach": [], "set_st": [], "get_sl": [], "detach": [], "free_sl": []}

    m.hook(HOOK_ATTACH_RIDER, lambda e: (state["attach"].append((reg_esi(e), reg_ebx(e), e.arg(0))), 0)[1], 1)
    m.hook(HOOK_SET_STATE, lambda e: (state["set_st"].append((e.arg(0), e.arg(1), e.arg(2))), 0)[1], 3)
    m.hook(HOOK_GET_STAT_LIST, lambda e: (state["get_sl"].append((e.arg(0), e.arg(1))), state["sl"])[1], 2)
    m.hook(HOOK_DETACH_STAT_LIST, lambda e: (state["detach"].append((e.arg(0), e.arg(1))), 0)[1], 2)
    m.hook(HOOK_FREE_STAT_LIST, lambda e: (state["free_sl"].append(e.arg(0)), 0)[1], 1)

    unit = m.alloc(0x100)
    target = m.alloc(0x40)
    m.w32(target + 0x00, 1)
    m.w32(target + 0x0C, 0x789)

    def clear_logs():
        state["attach"].clear()
        state["set_st"].clear()
        state["get_sl"].clear()
        state["detach"].clear()
        state["free_sl"].clear()

    # Non-null target -> calls 0x621c30.
    clear_logs()
    m.call(FUNC_UNIT_SET_RIDER, unit, target, require_return=True)
    results.append(("set_rider/attach", state["attach"] == [(unit, 0x789, 1)], f"{state['attach']}"))

    # Null target + null unit -> safe no-op.
    clear_logs()
    m.call(FUNC_UNIT_SET_RIDER, 0, 0, require_return=True)
    results.append((
        "set_rider/null_both",
        not state["attach"] and not state["set_st"] and not state["get_sl"],
        f"{state}",
    ))

    # Null target + no stat list ([unit+0x5c] == 0).
    clear_logs()
    m.w32(unit + 0x5C, 0)
    m.w32(unit + 0x94, 1)
    m.w32(unit + 0x98, 2)
    m.w32(unit + 0xC8, 0x405)
    m.call(FUNC_UNIT_SET_RIDER, unit, 0, require_return=True)
    results.append((
        "set_rider/detach_no_stats",
        m.r32(unit + 0x94) == 0 and m.r32(unit + 0x98) == 0 and m.r32(unit + 0xC8) == 0x5 and not state["set_st"],
        f"{m.r32(unit+0x94)} {m.r32(unit+0x98)} {m.r32(unit+0xC8):#x}",
    ))

    # Null target + stat list present, 0x6256b0 returns 0.
    clear_logs()
    state["sl"] = 0
    m.w32(unit + 0x5C, 0x9000)
    m.w32(unit + 0xC8, 0x403)
    m.call(FUNC_UNIT_SET_RIDER, unit, 0, require_return=True)
    results.append((
        "set_rider/detach_sl_null",
        state["set_st"] == [(unit, 0x62, 0)]
        and state["get_sl"] == [(unit, 0x62)]
        and not state["detach"]
        and not state["free_sl"]
        and m.r32(unit + 0xC8) == 0x3,
        f"{state}",
    ))

    # Null target + stat list present, 0x6256b0 returns handle.
    clear_logs()
    state["sl"] = 0xABCD
    m.w32(unit + 0x5C, 0x9000)
    m.w32(unit + 0xC8, 0x407)
    m.call(FUNC_UNIT_SET_RIDER, unit, 0, require_return=True)
    results.append((
        "set_rider/detach_sl_hit",
        state["set_st"] == [(unit, 0x62, 0)]
        and state["get_sl"] == [(unit, 0x62)]
        and state["detach"] == [(unit, 0xABCD)]
        and state["free_sl"] == [0xABCD]
        and m.r32(unit + 0xC8) == 0x7,
        f"{state}",
    ))


def test_has_progressive_state(results):
    m, _, _, mask_ptr = make_machine()
    state = {"ret": 1, "calls": []}
    m.hook(HOOK_HAS_STATE_MASK, lambda e: (state["calls"].append((reg_eax(e), reg_ebx(e))), state["ret"])[1], 0)
    unit = 0x7777
    for label, want_ret in [("hit", 1), ("miss", 0)]:
        state["ret"] = want_ret
        state["calls"].clear()
        ret = m.call(FUNC_HAS_PROGRESSIVE_STATE, unit, require_return=True)
        results.append((f"progressive_state/{label}/ret", ret == want_ret, f"{ret}"))
        results.append((f"progressive_state/{label}/args", state["calls"] == [(unit, mask_ptr)], f"{state['calls']}"))


def emit_dump(dump):
    print("// Generated by tools/emu/pets_hooks.py --dump")
    print("// Do not edit by hand; regenerate from stock Game.exe 1.14d.")
    print()
    print("struct VineCase { int calc1; int ret; int spawns; };")
    print("static constexpr VineCase kVineCases[] = {")
    for calc1, ret, spawns in dump["vine"]:
        print(f"    {{ {calc1}, {ret}, {spawns} }},")
    print("};")
    print()
    print("struct CyclerCase { int already_used; int ret; int spawns; };")
    print("static constexpr CyclerCase kCyclerCases[] = {")
    for used, ret, spawns in dump["cycler"]:
        print(f"    {{ {used}, {ret}, {spawns} }},")
    print("};")
    print()
    print("struct GolemCase { int frame; int spawns; int played_sound; };")
    print("static constexpr GolemCase kGolemCases[] = {")
    for frame, spawns, snd in dump["golem"]:
        print(f"    {{ {frame}, {spawns}, {snd} }},")
    print("};")
    print()
    print("struct CeDo78Case { const char* label; int m1; int m2; int prg_sound; int ret; int spawns; int played_sound; };")
    print("static constexpr CeDo78Case kCeDo78Cases[] = {")
    for label, m1_in, m2_in, snd_in, ret, spawns, snd in dump["ce_do78"]:
        print(f'    {{ "{label}", {m1_in}, {m2_in}, {snd_in}, {ret}, {spawns}, {snd} }},')
    print("};")
    print()
    print("struct WolfCase { int hc_idx; int is_spirit; };")
    print("static constexpr WolfCase kWolfCases[] = {")
    for hc_idx, is_spirit in dump["wolf"]:
        print(f"    {{ 0x{hc_idx:x}, {is_spirit} }},")
    print("};")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dump", action="store_true", help="emit C++ case table")
    parser.add_argument("--break", dest="force_break", action="store_true", help="flip one check to verify failure")
    args = parser.parse_args()

    results = []
    dump = {"vine": [], "cycler": [], "golem": [], "ce_do78": [], "wolf": []}
    test_fire_golem_death(results, dump)
    test_ce_clt_start(results)
    test_ce_clt_do78(results, dump)
    test_pet_death_notify(results)
    test_vine_launch_and_do130(results, dump)
    test_corpse_cycler_st63(results, dump)
    test_pet_approach(results)
    test_druid_wolf_dispatch(results, dump)
    test_unit_set_rider(results)
    test_has_progressive_state(results)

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
    print(f"pets_hooks: {len(results)} checks, {len(failed)} differ")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
