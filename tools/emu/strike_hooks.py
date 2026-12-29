# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for 10 strike/corpse skill functions in stock game.exe 1.14d.

Verifies 10 functions in components/game/fight/strike.cpp directly against
/game/Game.exe (all executed unhooked via direct m.call):
  0x4f2060  clt_psychic_hammer (cltdo 3)
  0x4f20c0  clt_talon_start (cltst 6, Dragon Talon)
  0x4f48f0  clt_charged_strike (cltdo 19)
  0x4f4d90  clt_lightning_strike (cltdo 22)
  0x57dca0  max_claw_skill_bonus (SUnitDmg.cpp, stat 0x15c for slots 4/5)
  0x57e240  spot_skill_damage (SUnitDmg.cpp, calls 0x56e170 then 0x56e0c0)
  0x5d81c0  srv_find_potion (srvdo 69)
  0x5d8470  srv_double_bash_step (odd-frame retarget + Bash + hit)
  0x5d8780  srv_find_item (srvdo 72)
  0x5da940  srv_power_strike (Power Strike start + hit)

Usage:
  uv --directory tools/emu run --offline python strike_hooks.py
  uv --directory tools/emu run --offline python strike_hooks.py --dump
  uv --directory tools/emu run --offline python strike_hooks.py --break
"""

import argparse
import struct
import sys

import emu

GAME_EXE = "/game/Game.exe"

FUNC_CLT_PSYCHIC = 0x4F2060
FUNC_CLT_TALON_ST = 0x4F20C0
FUNC_CLT_CHARGED_STRIKE = 0x4F48F0
FUNC_CLT_LIGHTNING_STRIKE = 0x4F4D90
FUNC_MAX_CLAW_STAT = 0x57DCA0
FUNC_SPOT_DAMAGE = 0x57E240
FUNC_SRV_FIND_POTION = 0x5D81C0
FUNC_SRV_BASH_STEP = 0x5D8470
FUNC_SRV_FIND_ITEM = 0x5D8780
FUNC_SRV_POWER_STRIKE = 0x5DA940

ADDR_TABLES_PTR = 0x744304
ADDR_WIND_CB = 0x4E2ED0
SKILL_STRIDE = 0x23C
MISSILE_COUNT = 200
SEED_MUL = 0x6AC690C5

# Hooked leaf helpers (every nstack verified against RET N in Game.exe 1.14d).
HOOK_TARGET_X = 0x45ADF0        # ret
HOOK_TARGET_Y = 0x45AE20        # ret
HOOK_GET_TARGET = 0x4648F0      # ret
HOOK_CAN_STRIKE = 0x465C60      # ret
HOOK_FIND_CHAIN = 0x4C5EB0      # ret 0x14
HOOK_SPAWN_MISSILE = 0x4CD540   # ret
HOOK_FIND_UNIT = 0x553540       # ret 8
HOOK_PICK_NEAREST = 0x56BD10    # ret 0x18
HOOK_DROP_POTION = 0x56DAB0     # ret 8
HOOK_CALC_ELEM = 0x56E0C0       # ret 8
HOOK_CALC_PHYS = 0x56E170       # ret 8
HOOK_GET_RANGE = 0x56E510       # ret
HOOK_APPLY_HIT = 0x57D4F0       # ret 8
HOOK_MELEE_HIT = 0x57DBF0       # ret 0xc
HOOK_ROLL_HIT = 0x57EC10        # ret 0xc
HOOK_DROP_ITEM = 0x5A8000       # ret 8
HOOK_BASH_DO = 0x5D7EA0         # ret 8
HOOK_PICK_POTION = 0x5D8100     # ret 8
HOOK_IN_TOWN = 0x61AB00         # ret 4
HOOK_GET_SEL_SKILL = 0x620250   # ret 4
HOOK_GET_LEVEL = 0x620BB0       # ret 4
HOOK_SET_TARGET = 0x620C10      # ret 8
HOOK_GET_STATS_ARR = 0x6261D0   # ret 0x10
HOOK_ITEM_MATCH = 0x629BB0      # ret 8
HOOK_SET_STATE = 0x639DB0       # ret 0xc
HOOK_HAS_STATE = 0x639DF0       # ret 8
HOOK_GET_EQUIP = 0x63BDE0       # ret 8
HOOK_SKILL_SET_18 = 0x644560    # ret 8
HOOK_IS_CORPSE_POT = 0x645590   # ret 4
HOOK_IS_CORPSE_ITM = 0x6455E0   # ret 4
HOOK_EVAL_CALC = 0x646CA0       # ret 0x10
HOOK_CLEAR_CORPSE = 0x64C040    # ret 4


def lcg_next(low, high):
    prod = low * SEED_MUL + high
    return prod & 0xFFFFFFFF, (prod >> 32) & 0xFFFFFFFF


def write_i16(machine, addr, val):
    machine.mu.mem_write(addr, struct.pack("<h", val))


def write_u8(machine, addr, val):
    machine.mu.mem_write(addr, bytes((val & 0xFF,)))


def make_rig(exe_path):
    m = emu.Emu(exe_path)
    tables = m.alloc(0xC00)
    skills = m.alloc(SKILL_STRIDE * 16)
    m.w32(tables + 0xB6C, MISSILE_COUNT)
    m.w32(tables + 0xB98, skills)
    m.w32(tables + 0xBA0, 16)
    m.w32(ADDR_TABLES_PTR, tables)

    def put_skill(idx, calc1=101, calc2=102, calc4=104, clt_m=10,
                  params=(15, 25, 35, 25), etype=0, flag_a5=0):
        row = skills + idx * SKILL_STRIDE
        m.mu.mem_write(row, b"\x00" * SKILL_STRIDE)
        write_i16(m, row + 0xEA, clt_m)
        m.w32(row + 0x138, calc1)
        m.w32(row + 0x13C, calc2)
        m.w32(row + 0x144, calc4)
        for k, val in enumerate(params):
            m.w32(row + 0x148 + k * 4, val)
        write_u8(m, row + 0x1A5, flag_a5)
        write_u8(m, row + 0x1DC, etype)
        return row

    return m, put_skill


def run_all(exe_path, mutate=False):
    m, put_skill = make_rig(exe_path)

    # Skills:
    # 0: normal skill (clt_m=10, params=(15,25,35,25), etype=2, flag_a5=3)
    put_skill(0, clt_m=10, params=(15, 25, 35, 25), etype=2, flag_a5=3)
    # 1: missing missile (-1)
    put_skill(1, clt_m=-1)
    # 2: OOB missile (>= MISSILE_COUNT)
    put_skill(2, clt_m=MISSILE_COUNT)
    # 3: etype=0 (no elemental conversion)
    put_skill(3, etype=0, flag_a5=1)

    state = {
        "target_unit": 0,
        "found_unit": 0,
        "chain_unit": 0,
        "nearest_unit": 0,
        "unit_x": 100,
        "unit_y": 200,
        "target_x": 105,
        "target_y": 203,
        "chain_x": 112,
        "chain_y": 208,
        "unit_town": 0,
        "target_town": 0,
        "can_strike": 1,
        "sel_skill": 0xBEEF,
        "is_corpse_pot": 1,
        "is_corpse_itm": 1,
        "has_state76": 0,
        "roll_hit": 1,
        "calcs": {101: 4, 102: 7, 104: 9},
        "equip": {4: 0x4004, 5: 0x5005},
        "stat_entries": [],
        "match_map": {},
        "spawns": [],
        "set18_calls": [],
        "state_sets": [],
        "clear_calls": [],
        "potion_drops": [],
        "item_drops": [],
        "damage_calls": [],
        "bash_calls": [],
        "hit_calls": [],
        "melee_calls": [],
        "set_target_calls": [],
    }

    unit = m.alloc(0x100)
    target = m.alloc(0x100)
    chain = m.alloc(0x100)
    nearest = m.alloc(0x100)
    inv = m.alloc(0x40)
    game = m.alloc(0x80)

    m.w32(unit + 0x60, inv)
    m.w32(target + 0x00, 1)
    m.w32(target + 0x0C, 0x777)

    missile_pool = [m.alloc(0x100) for _ in range(16)]
    data_pool = [m.alloc(0x80) for _ in range(16)]
    for mp, dp in zip(missile_pool, data_pool, strict=True):
        m.w32(mp + 0x00, 3)
        m.w32(mp + 0x14, dp)

    def hook_target_x(e):
        arg = e.mu.reg_read(emu.UC_X86_REG_ECX)
        if arg == target:
            return state["target_x"]
        if arg == chain:
            return state["chain_x"]
        return state["unit_x"]

    def hook_target_y(e):
        arg = e.mu.reg_read(emu.UC_X86_REG_ECX)
        if arg == target:
            return state["target_y"]
        if arg == chain:
            return state["chain_y"]
        return state["unit_y"]

    def hook_get_target(e):
        return state["target_unit"]

    def hook_can_strike(e):
        return state["can_strike"]

    def hook_in_town(e):
        lvl = e.arg(0)
        return state["unit_town"] if lvl == 11 else state["target_town"]

    def hook_get_level(e):
        u = e.arg(0)
        return 11 if u == unit else 22

    def hook_get_sel_skill(e):
        return state["sel_skill"]

    def hook_skill_set_18(e):
        state["set18_calls"].append((e.arg(0), e.arg(1)))
        return 0

    def hook_eval_calc(e):
        return state["calcs"].get(e.arg(1), 0)

    def hook_find_chain(e):
        return state["chain_unit"]

    def hook_spawn_missile(e):
        req = e.mu.reg_read(emu.UC_X86_REG_ECX)
        idx = len(state["spawns"])
        mp = missile_pool[idx]
        dp = data_pool[idx]
        m.w32(dp + 0x28, 0)
        state["spawns"].append({
            "flags": m.r32(req + 0x00),
            "owner": m.r32(req + 0x04),
            "src": m.r32(req + 0x08),
            "row": m.r32(req + 0x10),
            "x": m.r32(req + 0x14),
            "y": m.r32(req + 0x18),
            "tx": m.r32(req + 0x1C),
            "ty": m.r32(req + 0x20),
            "skill": m.r32(req + 0x2C),
            "lvl": m.r32(req + 0x30),
            "cb": m.r32(req + 0x54),
            "idx58": m.r32(req + 0x58),
            "data": dp,
        })
        return mp

    def hook_get_equip(e):
        return state["equip"].get(e.arg(1), 0)

    def hook_get_stats_arr(e):
        buf = e.arg(2)
        cap = e.arg(3)
        n = min(len(state["stat_entries"]), cap)
        for i in range(n):
            param, val = state["stat_entries"][i]
            write_i16(m, buf + i * 8, param)
            m.w32(buf + i * 8 + 4, val)
        return n

    def hook_item_match(e):
        return state["match_map"].get((e.arg(0), e.arg(1)), 0)

    def hook_calc_phys(e):
        state["damage_calls"].append(("phys", e.mu.reg_read(emu.UC_X86_REG_ECX), e.mu.reg_read(emu.UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return 0

    def hook_calc_elem(e):
        state["damage_calls"].append(("elem", e.mu.reg_read(emu.UC_X86_REG_ECX), e.mu.reg_read(emu.UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return 0

    def hook_find_unit(e):
        return state["found_unit"]

    def hook_is_corpse_pot(e):
        return state["is_corpse_pot"]

    def hook_is_corpse_itm(e):
        return state["is_corpse_itm"]

    def hook_has_state(e):
        return state["has_state76"]

    def hook_set_state(e):
        state["state_sets"].append((e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def hook_clear_corpse(e):
        state["clear_calls"].append(e.arg(0))
        return 0

    def hook_pick_potion(e):
        return 0x33

    def hook_drop_potion(e):
        state["potion_drops"].append((e.mu.reg_read(emu.UC_X86_REG_ECX), e.mu.reg_read(emu.UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return 1

    def hook_drop_item(e):
        state["item_drops"].append((e.mu.reg_read(emu.UC_X86_REG_ECX), e.mu.reg_read(emu.UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return 1

    def hook_get_range(e):
        return 6

    def hook_pick_nearest(e):
        return state["nearest_unit"]

    def hook_set_target(e):
        state["set_target_calls"].append((e.arg(0), e.arg(1)))
        return 0

    def hook_bash_do(e):
        state["bash_calls"].append((e.arg(0), e.arg(1)))
        return 1

    def hook_apply_hit(e):
        state["hit_calls"].append((e.arg(0), e.arg(1)))
        return 1

    def hook_roll_hit(e):
        return state["roll_hit"]

    def hook_melee_hit(e):
        hit_rec = e.arg(1)
        state["melee_calls"].append((
            e.arg(0),
            m.r32(hit_rec + 0x0C),
            m.read(hit_rec + 0x65, 1)[0],
            m.r32(hit_rec + 0x68),
            e.arg(2),
        ))
        return 1

    m.hook(HOOK_TARGET_X, hook_target_x, 0)
    m.hook(HOOK_TARGET_Y, hook_target_y, 0)
    m.hook(HOOK_GET_TARGET, hook_get_target, 0)
    m.hook(HOOK_CAN_STRIKE, hook_can_strike, 0)
    m.hook(HOOK_FIND_CHAIN, hook_find_chain, 5)
    m.hook(HOOK_SPAWN_MISSILE, hook_spawn_missile, 0)
    m.hook(HOOK_FIND_UNIT, hook_find_unit, 2)
    m.hook(HOOK_PICK_NEAREST, hook_pick_nearest, 6)
    m.hook(HOOK_DROP_POTION, hook_drop_potion, 2)
    m.hook(HOOK_CALC_ELEM, hook_calc_elem, 2)
    m.hook(HOOK_CALC_PHYS, hook_calc_phys, 2)
    m.hook(HOOK_GET_RANGE, hook_get_range, 0)
    m.hook(HOOK_APPLY_HIT, hook_apply_hit, 2)
    m.hook(HOOK_MELEE_HIT, hook_melee_hit, 3)
    m.hook(HOOK_ROLL_HIT, hook_roll_hit, 3)
    m.hook(HOOK_DROP_ITEM, hook_drop_item, 2)
    m.hook(HOOK_BASH_DO, hook_bash_do, 2)
    m.hook(HOOK_PICK_POTION, hook_pick_potion, 2)
    m.hook(HOOK_IN_TOWN, hook_in_town, 1)
    m.hook(HOOK_GET_SEL_SKILL, hook_get_sel_skill, 1)
    m.hook(HOOK_GET_LEVEL, hook_get_level, 1)
    m.hook(HOOK_SET_TARGET, hook_set_target, 2)
    m.hook(HOOK_GET_STATS_ARR, hook_get_stats_arr, 4)
    m.hook(HOOK_ITEM_MATCH, hook_item_match, 2)
    m.hook(HOOK_SET_STATE, hook_set_state, 3)
    m.hook(HOOK_HAS_STATE, hook_has_state, 2)
    m.hook(HOOK_GET_EQUIP, hook_get_equip, 2)
    m.hook(HOOK_SKILL_SET_18, hook_skill_set_18, 2)
    m.hook(HOOK_IS_CORPSE_POT, hook_is_corpse_pot, 1)
    m.hook(HOOK_IS_CORPSE_ITM, hook_is_corpse_itm, 1)
    m.hook(HOOK_EVAL_CALC, hook_eval_calc, 4)
    m.hook(HOOK_CLEAR_CORPSE, hook_clear_corpse, 1)

    def reset_logs():
        state["spawns"].clear()
        state["set18_calls"].clear()
        state["state_sets"].clear()
        state["clear_calls"].clear()
        state["potion_drops"].clear()
        state["item_drops"].clear()
        state["damage_calls"].clear()
        state["bash_calls"].clear()
        state["hit_calls"].clear()
        state["melee_calls"].clear()
        state["set_target_calls"].clear()
        m.w32(unit + 0xC4, 0)

    failures = []
    checks = 0
    dump_data = {
        "psychic": [],
        "talon": [],
        "charged": [],
        "lightning": [],
        "find_item": [],
        "power_strike": [],
    }

    def check(name, got, want):
        nonlocal checks
        checks += 1
        if mutate and checks == 1:
            want = want + 1 if isinstance(want, int) else ("__mut__",)
        if got != want:
            failures.append(f"{name}: got {got!r}, want {want!r}")

    # 1. 0x4f2060: clt_psychic_hammer (cltdo 3)
    for cname, tgt, ut, tt, utype, can_s, want_ret in (
        ("no_target", 0, 0, 0, 1, 1, 0),
        ("unit_in_town", target, 1, 0, 1, 1, 0),
        ("tgt_in_town", target, 0, 1, 1, 1, 0),
        ("bad_type", target, 0, 0, 2, 1, 0),
        ("cannot_strike", target, 0, 0, 1, 0, 0),
        ("ok_type1", target, 0, 0, 1, 1, 1),
    ):
        state["target_unit"] = tgt
        state["unit_town"] = ut
        state["target_town"] = tt
        m.w32(target + 0x00, utype)
        state["can_strike"] = can_s
        reset_logs()
        got = m.call(FUNC_CLT_PSYCHIC, 5, ecx=unit, edx=0, require_return=True)
        check(f"psychic_{cname}", got, want_ret)
        check(f"psychic_{cname}_flag", m.r32(unit + 0xC4) & 0x40, 0x40 if want_ret else 0)
        dump_data["psychic"].append((cname, got))

    # 2. 0x4f20c0: clt_talon_start (cltst 6)
    state["calcs"][101] = 4
    reset_logs()
    check("talon_bad_skill", m.call(FUNC_CLT_TALON_ST, 5, ecx=unit, edx=-1, require_return=True), 0)
    state["sel_skill"] = 0
    check("talon_no_sel", m.call(FUNC_CLT_TALON_ST, 5, ecx=unit, edx=0, require_return=True), 0)
    state["sel_skill"] = 0xBEEF
    state["target_unit"] = 0
    reset_logs()
    ret = m.call(FUNC_CLT_TALON_ST, 5, ecx=unit, edx=0, require_return=True)
    check("talon_no_tgt", (ret, state["set18_calls"]), (1, [(0xBEEF, 0)]))
    dump_data["talon"].append(("no_tgt", ret, state["set18_calls"][0][1]))
    state["target_unit"] = target
    reset_logs()
    ret = m.call(FUNC_CLT_TALON_ST, 5, ecx=unit, edx=0, require_return=True)
    check("talon_with_tgt", (ret, state["set18_calls"]), (1, [(0xBEEF, 4)]))
    dump_data["talon"].append(("with_tgt", ret, state["set18_calls"][0][1]))

    # 3. 0x4f48f0: clt_charged_strike (cltdo 19)
    state["target_unit"] = 0
    reset_logs()
    check("cs_bad_skill", m.call(FUNC_CLT_CHARGED_STRIKE, 5, ecx=unit, edx=-1, require_return=True), 0)
    check("cs_no_tgt", m.call(FUNC_CLT_CHARGED_STRIKE, 5, ecx=unit, edx=0, require_return=True), 0)
    state["target_unit"] = target
    check("cs_neg_missile", m.call(FUNC_CLT_CHARGED_STRIKE, 5, ecx=unit, edx=1, require_return=True), 0)
    check("cs_oob_missile", m.call(FUNC_CLT_CHARGED_STRIKE, 5, ecx=unit, edx=2, require_return=True), 0)
    state["calcs"][101] = 3
    reset_logs()
    ret = m.call(FUNC_CLT_CHARGED_STRIKE, 5, ecx=unit, edx=0, require_return=True)
    check("cs_ok_ret", ret, 1)
    check("cs_ok_count", len(state["spawns"]), 3)
    sp0 = state["spawns"][0]
    # start = target (105, 203), aim = 2*target - unit = (110, 206)
    check("cs_ok_pos", (sp0["flags"], sp0["x"], sp0["y"], sp0["tx"], sp0["ty"], sp0["cb"]), (0x21, 105, 203, 110, 206, ADDR_WIND_CB))
    check("cs_ok_idx", [sp["idx58"] for sp in state["spawns"]], [0, 1, 2])
    dump_data["charged"].append((len(state["spawns"]), sp0["x"], sp0["y"], sp0["tx"], sp0["ty"]))

    # 4. 0x4f4d90: clt_lightning_strike (cltdo 22)
    state["target_unit"] = 0
    state["chain_unit"] = 0
    reset_logs()
    check("ls_bad_skill", m.call(FUNC_CLT_LIGHTNING_STRIKE, 5, ecx=unit, edx=-1, require_return=True), 0)
    check("ls_neg_missile", m.call(FUNC_CLT_LIGHTNING_STRIKE, 5, ecx=unit, edx=1, require_return=True), 0)
    check("ls_no_tgt", m.call(FUNC_CLT_LIGHTNING_STRIKE, 5, ecx=unit, edx=0, require_return=True), 0)
    state["target_unit"] = target
    check("ls_no_chain", m.call(FUNC_CLT_LIGHTNING_STRIKE, 5, ecx=unit, edx=0, require_return=True), 0)
    state["chain_unit"] = chain
    state["calcs"][102] = 7
    reset_logs()
    ret = m.call(FUNC_CLT_LIGHTNING_STRIKE, 5, ecx=unit, edx=0, require_return=True)
    check("ls_ok_ret", ret, 1)
    check("ls_ok_count", len(state["spawns"]), 1)
    sp = state["spawns"][0]
    check("ls_ok_fields", (sp["flags"], sp["src"], sp["tx"], sp["ty"], m.r32(sp["data"] + 0x28)), (0x20, target, 112, 208, 7))
    dump_data["lightning"].append((ret, sp["tx"], sp["ty"], m.r32(sp["data"] + 0x28)))

    # 5. 0x57dca0: max_claw_skill_bonus (EAX = unit)
    #    param == 0 unconditionally overwrites the running max (0x57dd0a -> 0x57dd3c).
    check("claw_null", m.call(FUNC_MAX_CLAW_STAT, regs={"eax": 0}, require_return=True), 0)
    state["stat_entries"] = [(0, 2), (10, 5), (20, 4), (30, 9)]
    state["match_map"] = {(0x4004, 10): 1, (0x5005, 20): 1}
    check("claw_max", m.call(FUNC_MAX_CLAW_STAT, regs={"eax": unit}, require_return=True), 5)
    state["stat_entries"] = [(0, 1), (10, 3), (20, 7)]
    check("claw_max_slot5", m.call(FUNC_MAX_CLAW_STAT, regs={"eax": unit}, require_return=True), 7)
    state["stat_entries"] = [(10, 5), (0, 2)]
    check("claw_param0_overwrites", m.call(FUNC_MAX_CLAW_STAT, regs={"eax": unit}, require_return=True), 2)

    # 6. 0x57e240: spot_skill_damage — __fastcall(unit, skill) + (lvl, hit_rec), ret 8;
    #    remaps to (ecx=unit, edx=hit_rec, skill, lvl) for both 0x56e170 and 0x56e0c0.
    hit_rec = m.alloc(0x80)
    reset_logs()
    m.call(FUNC_SPOT_DAMAGE, 3, hit_rec, ecx=unit, edx=5, require_return=True)
    check(
        "spot_dmg_args_and_order",
        state["damage_calls"],
        [("phys", unit, hit_rec, 5, 3), ("elem", unit, hit_rec, 5, 3)],
    )

    # 7. 0x5d81c0: srv_find_potion (srvdo 69)
    state["found_unit"] = target
    state["is_corpse_pot"] = 0
    state["has_state76"] = 0
    reset_logs()
    check("fp_not_corpse", m.call(FUNC_SRV_FIND_POTION, 0, 5, ecx=game, edx=unit, require_return=True), 0)
    state["is_corpse_pot"] = 1
    state["has_state76"] = 1
    check("fp_already_used", m.call(FUNC_SRV_FIND_POTION, 0, 5, ecx=game, edx=unit, require_return=True), 0)
    state["has_state76"] = 0
    # calc1 = 0 -> roll >= 0 -> marks state 0x76 + clears corpse, no potion dropped, still returns 1
    state["calcs"][101] = 0
    reset_logs()
    check("fp_miss_ret", m.call(FUNC_SRV_FIND_POTION, 0, 5, ecx=game, edx=unit, require_return=True), 1)
    check("fp_miss_marked", state["state_sets"], [(target, 0x76, 1)])
    check("fp_miss_cleared", state["clear_calls"], [target])
    check("fp_miss_no_drop", len(state["potion_drops"]), 0)
    # calc1 = 100 -> always drops potion
    state["calcs"][101] = 100
    reset_logs()
    check("fp_hit_ret", m.call(FUNC_SRV_FIND_POTION, 0, 5, ecx=game, edx=unit, require_return=True), 1)
    check("fp_hit_drop", state["potion_drops"], [(game, target, 0x33, 2)])

    # 8. 0x5d8470: srv_double_bash_step
    state["found_unit"] = 0
    reset_logs()
    check("bash_no_tgt", m.call(FUNC_SRV_BASH_STEP, 0, 5, ecx=game, edx=unit, require_return=True), 0)
    state["found_unit"] = target
    m.w32(unit + 0x38, 0)  # even frame -> no retarget
    reset_logs()
    check("bash_even_ret", m.call(FUNC_SRV_BASH_STEP, 0, 5, ecx=game, edx=unit, require_return=True), 1)
    check("bash_even_calls", (len(state["set_target_calls"]), len(state["bash_calls"]), len(state["hit_calls"])), (0, 1, 1))
    m.w32(unit + 0x38, 0x100)  # odd frame -> retargets to nearest
    state["nearest_unit"] = 0
    reset_logs()
    check("bash_odd_null_retarget", m.call(FUNC_SRV_BASH_STEP, 0, 5, ecx=game, edx=unit, require_return=True), 0)
    check("bash_odd_null_flag", m.r32(unit + 0xC4) & 0x40, 0x40)
    state["nearest_unit"] = nearest
    reset_logs()
    check("bash_odd_ret", m.call(FUNC_SRV_BASH_STEP, 0, 5, ecx=game, edx=unit, require_return=True), 1)
    check("bash_odd_flag", m.r32(unit + 0xC4) & 0x40, 0x40)
    check("bash_odd_calls", (state["set_target_calls"], len(state["bash_calls"]), state["hit_calls"]), ([(unit, nearest)], 1, [(nearest, 0)]))

    # 9. 0x5d8780: srv_find_item (srvdo 72) — test all 4 bucket tiers (params: 15, 25, 35, 25)
    state["found_unit"] = target
    state["is_corpse_itm"] = 1
    state["has_state76"] = 0
    state["calcs"][101] = 0
    reset_logs()
    check("fi_miss_ret", m.call(FUNC_SRV_FIND_ITEM, 0, 5, ecx=game, edx=unit, require_return=True), 0)
    check("fi_miss_marked", state["state_sets"], [(target, 0x76, 1)])
    check("fi_miss_cleared", state["clear_calls"], [target])
    state["calcs"][101] = 100
    seen_tiers = set()
    for seed_low in range(1, 500):
        m.w32(unit + 0x20, seed_low)
        m.w32(unit + 0x24, 666)
        reset_logs()
        ret = m.call(FUNC_SRV_FIND_ITEM, 0, 5, ecx=game, edx=unit, require_return=True)
        # Predict bucket from the second LCG draw (params 15, 25, 35, 25 -> [0,15)=1, [15,40)=2, [40,75)=3, [75,100)=4).
        lo, hi = lcg_next(seed_low, 666)
        lo, _hi = lcg_next(lo, hi)
        roll = lo % 100
        want_tier = 1 if roll < 15 else 2 if roll < 40 else 3 if roll < 75 else 4
        if want_tier not in seen_tiers:
            seen_tiers.add(want_tier)
            check(f"fi_tier_{want_tier}", (ret, state["item_drops"]), (1, [(game, target, unit, want_tier)]))
            dump_data["find_item"].append((seed_low, roll, state["item_drops"][0][3]))
        if len(seen_tiers) == 4:
            break
    check("fi_all_4_tiers", len(seen_tiers), 4)

    # 10. 0x5da940: srv_power_strike
    state["found_unit"] = 0
    reset_logs()
    m.call(FUNC_SRV_POWER_STRIKE, 0, 5, ecx=game, edx=unit, require_return=True)
    check("ps_no_tgt", len(state["melee_calls"]), 0)
    state["found_unit"] = target
    state["calcs"][101] = 4
    state["calcs"][104] = 9
    reset_logs()
    check("ps_etype2_ret", m.call(FUNC_SRV_POWER_STRIKE, 0, 5, ecx=game, edx=unit, require_return=True), 1)
    check("ps_etype2_hit", state["melee_calls"], [(target, 4, 2, 9, 3)])
    _, obs_c1, obs_et, obs_c4, obs_fa5 = state["melee_calls"][0]
    dump_data["power_strike"].append(("etype2", obs_c1, obs_et, obs_c4, obs_fa5))
    reset_logs()
    check("ps_etype0_ret", m.call(FUNC_SRV_POWER_STRIKE, 3, 5, ecx=game, edx=unit, require_return=True), 1)
    check("ps_etype0_hit", state["melee_calls"], [(target, 4, 0, 0, 1)])
    _, obs_c1, obs_et, obs_c4, obs_fa5 = state["melee_calls"][0]
    dump_data["power_strike"].append(("etype0", obs_c1, obs_et, obs_c4, obs_fa5))

    return checks, failures, dump_data


def emit_dump(dump_data):
    print("// Generated by tools/emu/strike_hooks.py --dump against stock game.exe 1.14d.")
    print("// Do not edit by hand.")
    print()
    print("struct PsychicCase { const char* name; int want_ret; };")
    print("inline constexpr PsychicCase kPsychicCases[] = {")
    for cname, ret in dump_data["psychic"]:
        print(f'    {{ "{cname}", {ret} }},')
    print("};")
    print()
    print("struct TalonCase { const char* name; int want_ret, want_kicks; };")
    print("inline constexpr TalonCase kTalonCases[] = {")
    for cname, ret, kicks in dump_data["talon"]:
        print(f'    {{ "{cname}", {ret}, {kicks} }},')
    print("};")
    print()
    print("struct ChargedStrikeCase { int count, start_x, start_y, aim_x, aim_y; };")
    print("inline constexpr ChargedStrikeCase kChargedStrikeCases[] = {")
    for count, sx, sy, ax, ay in dump_data["charged"]:
        print(f"    {{ {count}, {sx}, {sy}, {ax}, {ay} }},")
    print("};")
    print()
    print("struct LightningStrikeCase { int want_ret, aim_x, aim_y, data28; };")
    print("inline constexpr LightningStrikeCase kLightningStrikeCases[] = {")
    for ret, ax, ay, d28 in dump_data["lightning"]:
        print(f"    {{ {ret}, {ax}, {ay}, {d28} }},")
    print("};")
    print()
    print("struct FindItemBucketCase { unsigned seed_low; int roll, tier; };")
    print("inline constexpr FindItemBucketCase kFindItemBucketCases[] = {")
    for sl, roll, tier in dump_data["find_item"]:
        print(f"    {{ 0x{sl:x}u, {roll}, {tier} }},")
    print("};")
    print()
    print("struct PowerStrikeCase { const char* name; int calc1, etype, calc4, flag_a5; };")
    print("inline constexpr PowerStrikeCase kPowerStrikeCases[] = {")
    for cname, c1, et, c4, fa5 in dump_data["power_strike"]:
        print(f'    {{ "{cname}", {c1}, {et}, {c4}, {fa5} }},')
    print("};")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", default=GAME_EXE)
    parser.add_argument("--dump", action="store_true")
    parser.add_argument("--break", dest="mutate", action="store_true")
    args = parser.parse_args()

    checks, failures, dump_data = run_all(args.exe, mutate=args.mutate)
    if args.dump:
        if failures:
            for msg in failures:
                print(f"FAIL: {msg}", file=sys.stderr)
            return 1
        emit_dump(dump_data)
        return 0
    if failures:
        for msg in failures:
            print(f"FAIL: {msg}")
        print(f"{checks - len(failures)}/{checks} passed, {len(failures)} differ")
        return 1
    print(f"{checks}/{checks} passed, 0 differ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
