# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for charge-up release functions in stock game.exe 1.14d.

Verifies 14 functions in components/game/fight/states.cpp directly against
/game/Game.exe:
  0x4c70d0  nova_ring (client 64-point nova launcher)
  0x4f2260  clt_prgcalc (client charge-up prgcalc selector)
  0x4f29f0  clt_prg_scatter (cltprg 9)
  0x4f2ac0  ring_path_cb (cltprg 11 path callback)
  0x4f2b20  ring_launch (cltprg 11 launcher)
  0x4f2be0  wobble_path_cb (cltprg 83 wobbling route callback)
  0x4f2dd0  wobble_launch (cltprg 83 launcher)
  0x4f2e90  clt_prg_nova (cltprg 10)
  0x4f2f20  clt_prg_ring (cltprg 11)
  0x4f2fe0  clt_prg_wobble_ring (cltprg 83)
  0x4f3290  spread_launch (cltprg 15 launcher)
  0x4f33b0  clt_prg_at_target (cltprg 14)
  0x4f3430  clt_prg_spread (cltprg 15)
  0x5d3cf0  srv_missile_pick (server charge-up srvmissile selector)

Usage:
  uv --directory tools/emu run --offline python charge_releases.py
  uv --directory tools/emu run --offline python charge_releases.py --dump
  uv --directory tools/emu run --offline python charge_releases.py --break
"""

import argparse
import struct
import sys

import emu

GAME_EXE = "/game/Game.exe"

FUNC_NOVA_RING = 0x4C70D0
FUNC_CLT_PRGCALC = 0x4F2260
FUNC_CLT_PRG_SCATTER = 0x4F29F0
FUNC_RING_PATH_CB = 0x4F2AC0
FUNC_RING_LAUNCH = 0x4F2B20
FUNC_WOBBLE_PATH_CB = 0x4F2BE0
FUNC_WOBBLE_LAUNCH = 0x4F2DD0
FUNC_CLT_PRG_NOVA = 0x4F2E90
FUNC_CLT_PRG_RING = 0x4F2F20
FUNC_CLT_PRG_WOBBLE_RING = 0x4F2FE0
FUNC_SPREAD_LAUNCH = 0x4F3290
FUNC_CLT_PRG_AT_TARGET = 0x4F33B0
FUNC_CLT_PRG_SPREAD = 0x4F3430
FUNC_SRV_MISSILE_PICK = 0x5D3CF0

ADDR_TABLES_PTR = 0x744304
ADDR_MISSILES_PTR = 0x96C794
ADDR_MISSILES_COUNT = 0x96C79C
ADDR_CHARGE_MASK = 0x6CE270
ADDR_NOVA_X = 0x6DACC0
ADDR_NOVA_Y = 0x6DABC0
ADDR_RING_X = 0x6DBFE8
ADDR_RING_Y = 0x6DC0E8
ADDR_WOBBLE_X = 0x6DC228
ADDR_WOBBLE_Y = 0x6DC328
ADDR_STEP_X = 0x6DC208
ADDR_STEP_Y = 0x6DC1E8
ADDR_WOBBLE_FLIP = 0x72D98C
ADDR_WOBBLE_MIN_TURN = 0x72D990

SKILL_STRIDE = 0x23C
MISSILE_STRIDE = 0x1A4
CHARGE_FLAG = 4
DIABFIRE_ROW = 0xB0
SEED_MUL = 0x6AC690C5
SEED_HIGH_INIT = 666

# Hooked leaf helpers (every nstack verified against RET N in Game.exe 1.14d).
HOOK_TARGET_X = 0x45ADF0       # ret
HOOK_TARGET_Y = 0x45AE20       # ret
HOOK_GET_TARGET = 0x4648F0     # ret
HOOK_GET_TGT_POS = 0x4C52E0    # ret 4
HOOK_CAST_TARGET = 0x4C5470    # ret 8
HOOK_NOVA_MIXED = 0x4C7000     # ret 4
HOOK_SPAWN_MISSILE = 0x4CD540  # ret
HOOK_SCATTER_LAUNCH = 0x4F28A0 # ret 0x18
HOOK_DIR64 = 0x621DC0          # ret 0xc
HOOK_FIND_STATE = 0x6256B0     # ret 8
HOOK_GET_STAT = 0x625D00       # ret 0xc
HOOK_EVAL_CALC = 0x646CA0      # ret 0x10
HOOK_PATH_X = 0x6488C0         # ret 4
HOOK_PATH_Y = 0x648900         # ret 4
HOOK_PATH_TX = 0x648A00        # ret 4
HOOK_PATH_TY = 0x648A10        # ret 4
HOOK_PATH_TYPE = 0x648CF0      # ret 8
HOOK_PATH_FRAMES = 0x648E70    # ret 8
HOOK_MOVE_ROUTE = 0x649970     # ret 0xc
HOOK_SET_RANGE = 0x64A2B0      # ret 8
HOOK_GET_RANGE = 0x64A300      # ret 4
HOOK_SET_RANGE2 = 0x64A330     # ret 8


def s16(val):
    val &= 0xFFFF
    return val - 0x10000 if val >= 0x8000 else val


def lcg_step(low, high):
    prod = low * SEED_MUL + high
    return prod & 0xFFFFFFFF, (prod >> 32) & 0xFFFFFFFF


def model_spread(seed_low, count):
    low, high = seed_low & 0xFFFFFFFF, SEED_HIGH_INIT
    out = []
    for _ in range(max(count, 0)):
        low, high = lcg_step(low, high)
        dx = (low % 40) - 20
        low, high = lcg_step(low, high)
        dy = (low % 40) - 20
        if dx == 0 and dy == 0:
            dx = 20
        out.append((dx, dy, low))
    return out


def model_wobble(start_x, start_y, init_dir, frames, seed_low, flip_every, min_turn):
    low, high = seed_low & 0xFFFFFFFF, SEED_HIGH_INIT
    low, high = lcg_step(low, high)
    sign = 1 if (low & 1) else -1
    low, high = lcg_step(low, high)
    turn = (low % 3) + min_turn
    heading = init_dir & 0xFF
    x, y = start_x, start_y
    pts = []
    step_x = (2, 2, 0, -2, -2, -2, 0, 2)
    step_y = (0, 2, 2, 2, 0, -2, -2, -2)
    for i in range(frames):
        heading = (heading + turn * sign) & 0xFFFFFFFF
        way = (((heading & 0x3F) + 4) // 8) & 7
        x += step_x[way]
        y += step_y[way]
        pts.append((s16(x), s16(y)))
        if i % flip_every == 0:
            sign = -sign
            low, high = lcg_step(low, high)
            turn = (low % 3) + min_turn
    return pts


def find_zero_spread_seed():
    for candidate in range(1, 100000):
        low, high = lcg_step(candidate, SEED_HIGH_INIT)
        dx = (low % 40) - 20
        low, high = lcg_step(low, high)
        dy = (low % 40) - 20
        if dx == 0 and dy == 0:
            return candidate
    raise RuntimeError("no seed produced (0, 0) spread offset")


def write_i16(machine, addr, val):
    machine.mu.mem_write(addr, struct.pack("<h", val))


def write_u8(machine, addr, val):
    machine.mu.mem_write(addr, bytes((val & 0xFF,)))


def read_i32_table(machine, addr, count):
    return list(struct.unpack(f"<{count}i", machine.read(addr, count * 4)))


def make_rig(exe_path):
    machine = emu.Emu(exe_path)
    tables = machine.alloc(0xC00)
    skills = machine.alloc(SKILL_STRIDE * 16)
    missiles = machine.alloc(MISSILE_STRIDE * 200)
    machine.w32(tables + 0xC4, 16)
    machine.w32(tables + 0xB98, skills)
    machine.w32(tables + 0xBA0, 16)
    machine.w32(tables + 0xBD4, 32)
    machine.w32(ADDR_TABLES_PTR, tables)
    machine.w32(ADDR_MISSILES_PTR, missiles)
    machine.w32(ADDR_MISSILES_COUNT, 200)

    def put_skill(idx, flags=CHARGE_FLAG, state=5, stat=7, prg_m=(10, 11, 12),
                  srv_m=(20, 21, 22), prg_c=(101, 102, 103), aurarange=104, param2=3):
        row = skills + idx * SKILL_STRIDE
        machine.mu.mem_write(row, b"\x00" * SKILL_STRIDE)
        write_u8(machine, row + 4, flags)
        for k in range(3):
            machine.w32(row + 0x38 + k * 4, prg_c[k])
            write_i16(machine, row + 0x48 + k * 2, srv_m[k])
            write_i16(machine, row + 0xEA + k * 2, prg_m[k])
        write_i16(machine, row + 0x54, stat)
        machine.w32(row + 0x64, aurarange)
        write_i16(machine, row + 0x80, state)
        machine.w32(row + 0x14C, param2)
        return row

    def put_missile(idx, vel, lev_vel=0):
        row = missiles + idx * MISSILE_STRIDE
        machine.mu.mem_write(row, b"\x00" * MISSILE_STRIDE)
        write_u8(machine, row + 0x9A, vel)
        write_u8(machine, row + 0x9B, lev_vel)

    return machine, tables, skills, put_skill, put_missile


def run_all(exe_path, mutate=False):
    m, tables, _skills, put_skill, put_missile = make_rig(exe_path)

    # Verify image constants match our assumptions.
    mask_byte = m.read(ADDR_CHARGE_MASK, 1)[0]
    assert mask_byte == CHARGE_FLAG, f"0x6ce270={mask_byte}"
    flip_every = m.s32(ADDR_WOBBLE_FLIP)
    min_turn = m.s32(ADDR_WOBBLE_MIN_TURN)
    assert (flip_every, min_turn) == (15, 2), f"wobble constants={(flip_every, min_turn)}"

    nova_xs = read_i32_table(m, ADDR_NOVA_X, 64)
    nova_ys = read_i32_table(m, ADDR_NOVA_Y, 64)
    ring_xs = read_i32_table(m, ADDR_RING_X, 64)
    ring_ys = read_i32_table(m, ADDR_RING_Y, 64)
    wobble_xs = read_i32_table(m, ADDR_WOBBLE_X, 64)
    wobble_ys = read_i32_table(m, ADDR_WOBBLE_Y, 64)
    step_xs = read_i32_table(m, ADDR_STEP_X, 8)
    step_ys = read_i32_table(m, ADDR_STEP_Y, 8)
    assert step_xs == [2, 2, 0, -2, -2, -2, 0, 2]
    assert step_ys == [0, 2, 2, 2, 0, -2, -2, -2]

    # Configure synthetic skills and missiles.
    put_skill(0, flags=0, prg_m=(10, 11, 12), srv_m=(20, 21, 22), prg_c=(101, 102, 103), aurarange=104, param2=3)
    put_skill(1, flags=CHARGE_FLAG, state=5, stat=7, prg_m=(10, 11, 12), srv_m=(20, 21, -1), prg_c=(101, 102, 103), aurarange=104, param2=4)
    put_skill(2, flags=CHARGE_FLAG, state=20, stat=7, prg_m=(10, 11, 12), srv_m=(20, 21, 22), prg_c=(101, 102, 103), aurarange=104, param2=0)
    put_skill(3, flags=CHARGE_FLAG, state=5, stat=40, prg_m=(10, 11, 12), srv_m=(20, 21, 22), prg_c=(101, 102, 103), aurarange=104, param2=0)
    put_skill(4, flags=CHARGE_FLAG, state=5, stat=7, prg_m=(-1, -1, -1), srv_m=(20, 21, 22), prg_c=(101, 102, 103), aurarange=104, param2=0)
    put_skill(5, flags=CHARGE_FLAG, state=5, stat=7, prg_m=(10, 11, 12), srv_m=(20, 21, 22), prg_c=(101, 102, 103), aurarange=104, param2=6)
    put_missile(10, vel=12, lev_vel=8)
    put_missile(11, vel=15, lev_vel=0)
    put_missile(12, vel=9, lev_vel=0)
    put_missile(DIABFIRE_ROW, vel=10, lev_vel=0)

    state = {
        "has_state": True,
        "charge_count": 2,
        "calcs": {101: 11, 102: 22, 103: 33, 104: 16},
        "target_unit": 0,
        "target_x": 500,
        "target_y": 600,
        "pos_ok": True,
        "pos_x": 700,
        "pos_y": 800,
        "frames": 50,
        "path_x": 100,
        "path_y": 200,
        "path_tx": 105,
        "path_ty": 204,
        "init_dir": 10,
        "spawns": [],
        "mixed_calls": [],
        "scatter_calls": [],
        "cast_calls": [],
        "path_calls": [],
        "range_sets": [],
        "range_sets2": [],
        "pos_calls": [],
    }

    unit = m.alloc(0x100)
    target = m.alloc(0x100)
    target_path = m.alloc(0x200)
    m.w32(target + 0x2C, target_path)
    m.w32(target_path + 0x0C, 300)
    m.w32(target_path + 0x10, 400)

    missile_pool = [m.alloc(0x100) for _ in range(80)]
    data_pool = [m.alloc(0x80) for _ in range(80)]
    for mp, dp in zip(missile_pool, data_pool, strict=True):
        m.w32(mp + 0x00, 3)
        m.w32(mp + 0x14, dp)
        m.w32(mp + 0x2C, target_path)

    def hook_find_state(e):
        return 0xCAFE if state["has_state"] else 0

    def hook_get_stat(e):
        return state["charge_count"]

    def hook_eval_calc(e):
        calc_id = e.arg(1)
        return state["calcs"].get(calc_id, 0)

    def hook_get_target(e):
        return state["target_unit"]

    def hook_target_x(e):
        return state["target_x"]

    def hook_target_y(e):
        return state["target_y"]

    def hook_get_tgt_pos(e):
        if not state["pos_ok"]:
            return 0
        e.w32(e.mu.reg_read(emu.UC_X86_REG_EDX), state["pos_x"])
        e.w32(e.arg(0), state["pos_y"])
        return 1

    def hook_cast_target(e):
        unit_arg = e.mu.reg_read(emu.UC_X86_REG_ECX)
        row_arg = e.mu.reg_read(emu.UC_X86_REG_EDX)
        state["cast_calls"].append((unit_arg, row_arg, e.arg(0), e.arg(1)))
        return 1

    def hook_nova_mixed(e):
        req1 = e.mu.reg_read(emu.UC_X86_REG_EDI)
        req2 = e.arg(0)
        state["mixed_calls"].append((m.r32(req1 + 0x10), m.r32(req2 + 0x10), m.r32(req1 + 0x28)))
        return 1

    def hook_spawn_missile(e):
        req = e.mu.reg_read(emu.UC_X86_REG_ECX)
        idx = len(state["spawns"])
        mp = missile_pool[idx]
        dp = data_pool[idx]
        m.w32(dp + 0x28, 0)
        m.w32(dp + 0x2C, 0)
        state["spawns"].append({
            "flags": m.r32(req + 0x00),
            "unit": m.r32(req + 0x04),
            "row": m.r32(req + 0x10),
            "x": m.r32(req + 0x14),
            "y": m.r32(req + 0x18),
            "dx": m.s32(req + 0x1C),
            "dy": m.s32(req + 0x20),
            "vel": m.r32(req + 0x28),
            "skill": m.r32(req + 0x2C),
            "lvl": m.r32(req + 0x30),
            "cb": m.r32(req + 0x54),
            "seed_word": m.r32(req + 0x58),
            "data": dp,
        })
        return mp

    def hook_scatter_launch(e):
        state["scatter_calls"].append((
            e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(4), e.arg(5)
        ))
        return 1

    def hook_get_range(e):
        return state["frames"]

    def hook_set_range(e):
        state["range_sets"].append((e.arg(0), e.arg(1)))
        return 0

    def hook_set_range2(e):
        state["range_sets2"].append((e.arg(0), e.arg(1)))
        return 0

    def hook_path_x(e):
        state["pos_calls"].append(("x", e.arg(0)))
        return state["path_x"]

    def hook_path_y(e):
        state["pos_calls"].append(("y", e.arg(0)))
        return state["path_y"]

    def hook_path_tx(e):
        return state["path_tx"]

    def hook_path_ty(e):
        return state["path_ty"]

    def hook_path_type(e):
        state["path_calls"].append(("type", e.arg(0), e.arg(1)))
        return 0

    def hook_path_frames(e):
        state["path_calls"].append(("frames", e.arg(0), e.arg(1)))
        return 0

    def hook_move_route(e):
        state["path_calls"].append(("move", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def hook_dir64(e):
        return state["init_dir"]

    m.hook(HOOK_FIND_STATE, hook_find_state, 2)
    m.hook(HOOK_GET_STAT, hook_get_stat, 3)
    m.hook(HOOK_EVAL_CALC, hook_eval_calc, 4)
    m.hook(HOOK_GET_TARGET, hook_get_target, 0)
    m.hook(HOOK_TARGET_X, hook_target_x, 0)
    m.hook(HOOK_TARGET_Y, hook_target_y, 0)
    m.hook(HOOK_GET_TGT_POS, hook_get_tgt_pos, 1)
    m.hook(HOOK_CAST_TARGET, hook_cast_target, 2)
    m.hook(HOOK_NOVA_MIXED, hook_nova_mixed, 1)
    m.hook(HOOK_SPAWN_MISSILE, hook_spawn_missile, 0)
    m.hook(HOOK_SCATTER_LAUNCH, hook_scatter_launch, 6)
    m.hook(HOOK_GET_RANGE, hook_get_range, 1)
    m.hook(HOOK_SET_RANGE, hook_set_range, 2)
    m.hook(HOOK_SET_RANGE2, hook_set_range2, 2)
    m.hook(HOOK_PATH_X, hook_path_x, 1)
    m.hook(HOOK_PATH_Y, hook_path_y, 1)
    m.hook(HOOK_PATH_TX, hook_path_tx, 1)
    m.hook(HOOK_PATH_TY, hook_path_ty, 1)
    m.hook(HOOK_PATH_TYPE, hook_path_type, 2)
    m.hook(HOOK_PATH_FRAMES, hook_path_frames, 2)
    m.hook(HOOK_MOVE_ROUTE, hook_move_route, 3)
    m.hook(HOOK_DIR64, hook_dir64, 3)

    def reset_logs():
        state["spawns"].clear()
        state["mixed_calls"].clear()
        state["scatter_calls"].clear()
        state["cast_calls"].clear()
        state["path_calls"].clear()
        state["range_sets"].clear()
        state["range_sets2"].clear()
        state["pos_calls"].clear()

    failures = []
    checks = 0
    dump_data = {
        "srv_pick": [],
        "clt_prgcalc": [],
        "nova": [],
        "ring": [],
        "wobble": [],
        "spread": [],
    }

    def check(name, got, want):
        nonlocal checks
        checks += 1
        if mutate and checks == 1:
            want = want + 1 if isinstance(want, int) else ("__mutated__",)
        if got != want:
            failures.append(f"{name}: got {got!r}, want {want!r}")

    # 1. 0x5d3cf0: srv_missile_pick (unhooked)
    for name, sk, has_st, cnt, want in (
        ("srv_pick_neg", -1, True, 2, -1),
        ("srv_pick_oob", 16, True, 2, -1),
        ("srv_pick_noncharge", 0, True, 3, 20),
        ("srv_pick_nostate", 1, False, 2, 20),
        ("srv_pick_badstate", 2, True, 2, 20),
        ("srv_pick_badstat", 3, True, 2, 20),
        ("srv_pick_cnt0", 1, True, 0, 20),
        ("srv_pick_cnt1", 1, True, 1, 20),
        ("srv_pick_cnt2", 1, True, 2, 21),
        ("srv_pick_cnt3", 1, True, 3, -1),
        ("srv_pick_cnt5", 1, True, 5, -1),
    ):
        state["has_state"] = has_st
        state["charge_count"] = cnt
        raw = m.call(FUNC_SRV_MISSILE_PICK, ecx=unit, edx=sk, require_return=True)
        got = raw - 0x100000000 if raw >= 0x80000000 else raw
        check(name, got, want)
        if 0 <= sk < 16:
            dump_data["srv_pick"].append((name, sk, int(has_st), cnt, got))

    # 2. 0x4f2260: clt_prgcalc (unhooked)
    state["calcs"] = {101: 11, 102: 22, 103: 33, 104: 16}
    for name, sk, has_st, cnt, want in (
        ("clt_prg_neg", -1, True, 2, 0),
        ("clt_prg_oob", 16, True, 2, 0),
        ("clt_prg_noncharge", 0, True, 3, 11),
        ("clt_prg_nostate", 1, False, 2, 11),
        ("clt_prg_badstate", 2, True, 2, 11),
        ("clt_prg_badstat", 3, True, 2, 11),
        ("clt_prg_cnt0", 1, True, 0, 11),
        ("clt_prg_cnt1", 1, True, 1, 11),
        ("clt_prg_cnt2", 1, True, 2, 22),
        ("clt_prg_cnt3", 1, True, 3, 33),
        ("clt_prg_cnt5", 1, True, 5, 33),
    ):
        state["has_state"] = has_st
        state["charge_count"] = cnt
        got = m.call(FUNC_CLT_PRGCALC, 5, ecx=unit, edx=sk, require_return=True)
        check(name, got, want)
        dump_data["clt_prgcalc"].append((name, sk, int(has_st), cnt, got))

    # 3. 0x4c70d0: nova_ring (type 2 direct path, type 0 helper, diabfire toggle, second_row)
    m.w32(target + 0x00, 2)
    m.w32(target_path + 0x0C, 300)
    m.w32(target_path + 0x10, 400)
    reset_logs()
    m.call(FUNC_NOVA_RING, 10, -1, 1, 5, 0, ecx=unit, edx=target, require_return=True)
    check("nova_vel0_count", len(state["spawns"]), 64)
    check("nova_vel0_flags", state["spawns"][0]["flags"], 0x0003)
    check("nova_vel0_xy", (state["spawns"][0]["x"], state["spawns"][0]["y"]), (300, 400))
    check("nova_vel0_dxy0", (state["spawns"][0]["dx"], state["spawns"][0]["dy"]), (nova_xs[0], nova_ys[0]))
    check("nova_vel0_dxy63", (state["spawns"][63]["dx"], state["spawns"][63]["dy"]), (nova_xs[63], nova_ys[63]))
    check("nova_type2_no_pos_calls", len(state["pos_calls"]), 0)
    dump_data["nova"].append(("vel0_normal", 10, 0, len(state["spawns"]), state["spawns"][0]["flags"], 0))

    reset_logs()
    m.call(FUNC_NOVA_RING, DIABFIRE_ROW, -1, 1, 5, 9, ecx=unit, edx=target, require_return=True)
    diab_hi = sum(1 for sp in state["spawns"] if sp["flags"] & 0x4000)
    check("nova_diabfire_count", len(state["spawns"]), 64)
    check("nova_diabfire_vel", state["spawns"][0]["vel"], 9)
    check("nova_diabfire_flags_base", state["spawns"][0]["flags"], 0x4007)
    check("nova_diabfire_toggle_count", diab_hi, 32)
    dump_data["nova"].append(("diabfire_vel9", DIABFIRE_ROW, 9, len(state["spawns"]), state["spawns"][0]["flags"], diab_hi))

    m.w32(target + 0x00, 0)
    state["path_x"], state["path_y"] = 111, 222
    reset_logs()
    m.call(FUNC_NOVA_RING, 10, -1, 1, 5, 7, ecx=unit, edx=target, require_return=True)
    check("nova_type0_xy", (state["spawns"][0]["x"], state["spawns"][0]["y"]), (111, 222))
    check("nova_type0_pos_calls", len(state["pos_calls"]), 2)

    reset_logs()
    m.call(FUNC_NOVA_RING, 10, 11, 1, 5, 8, ecx=unit, edx=target, require_return=True)
    check("nova_second_row_mixed", state["mixed_calls"], [(10, 11, 8)])

    # 4. 0x4f2e90: clt_prg_nova (runs 0x4f21b0, 0x663270, 0x4c70d0 unhooked)
    m.w32(target + 0x00, 2)
    state["has_state"] = True
    state["charge_count"] = 1
    state["target_unit"] = target
    reset_logs()
    check("clt_nova_bad_skill", m.call(FUNC_CLT_PRG_NOVA, 3, ecx=unit, edx=-1, require_return=True), 0)
    check("clt_nova_no_missile", m.call(FUNC_CLT_PRG_NOVA, 3, ecx=unit, edx=4, require_return=True), 0)
    state["target_unit"] = 0
    check("clt_nova_no_target", m.call(FUNC_CLT_PRG_NOVA, 3, ecx=unit, edx=1, require_return=True), 0)
    state["target_unit"] = target
    reset_logs()
    check("clt_nova_ok_ret", m.call(FUNC_CLT_PRG_NOVA, 3, ecx=unit, edx=1, require_return=True), 1)
    # missile 10: vel=12, lev_vel=8 -> 12 + (8 * 3) // 8 = 15
    check("clt_nova_ok_count", len(state["spawns"]), 64)
    check("clt_nova_ok_vel", state["spawns"][0]["vel"], 15)
    check("clt_nova_ok_row", state["spawns"][0]["row"], 10)

    # 5. 0x4f29f0: clt_prg_scatter (cltprg 9; runs 0x4f21b0, 0x4f2260 unhooked)
    state["calcs"] = {101: 0, 102: 5, 103: 0, 104: 9}
    state["charge_count"] = 2
    state["target_unit"] = target
    state["target_x"], state["target_y"] = 510, 610
    reset_logs()
    check("clt_scatter_bad_skill", m.call(FUNC_CLT_PRG_SCATTER, 4, ecx=unit, edx=-1, require_return=True), 0)
    check("clt_scatter_no_missile", m.call(FUNC_CLT_PRG_SCATTER, 4, ecx=unit, edx=4, require_return=True), 0)
    check("clt_scatter_prg_ret", m.call(FUNC_CLT_PRG_SCATTER, 4, ecx=unit, edx=1, require_return=True), 1)
    check("clt_scatter_prg_args", state["scatter_calls"], [(11, 510, 610, 5, 1, 4)])
    state["charge_count"] = 3
    reset_logs()
    check("clt_scatter_aurarange_ret", m.call(FUNC_CLT_PRG_SCATTER, 4, ecx=unit, edx=1, require_return=True), 1)
    check("clt_scatter_aurarange_args", state["scatter_calls"], [(12, 510, 610, 9, 1, 4)])
    state["target_unit"] = 0
    state["pos_ok"] = False
    reset_logs()
    check("clt_scatter_no_pos", m.call(FUNC_CLT_PRG_SCATTER, 4, ecx=unit, edx=1, require_return=True), 0)
    state["pos_ok"] = True
    state["pos_x"], state["pos_y"] = 710, 810
    reset_logs()
    check("clt_scatter_pos_fallback_ret", m.call(FUNC_CLT_PRG_SCATTER, 4, ecx=unit, edx=1, require_return=True), 1)
    check("clt_scatter_pos_fallback_args", state["scatter_calls"], [(12, 710, 810, 9, 1, 4)])

    # 6. 0x4f2ac0: ring_path_cb (runs 0x650e40 unhooked)
    mp = missile_pool[0]
    m.w32(mp + 0x20, 0)
    m.w32(mp + 0x24, 0)
    reset_logs()
    m.call(FUNC_RING_PATH_CB, ecx=0, edx=1234, require_return=True)
    check("ring_cb_null", len(state["path_calls"]), 0)
    for cname, fr, want_fr, want_clamped in (
        ("ring_cb_50", 50, 50, False),
        ("ring_cb_78", 78, 77, True),
        ("ring_cb_120", 120, 77, True),
    ):
        state["frames"] = fr
        reset_logs()
        m.call(FUNC_RING_PATH_CB, ecx=mp, edx=0x1357, require_return=True)
        check(f"{cname}_seed", (m.r32(mp + 0x20), m.r32(mp + 0x24)), (0x1357, SEED_HIGH_INIT))
        check(f"{cname}_clamped", len(state["range_sets"]), 1 if want_clamped else 0)
        if want_clamped:
            check(f"{cname}_clamp_val", state["range_sets"][0][1], 77)
            check(f"{cname}_clamp2_val", state["range_sets2"][0][1], 77)
        check(f"{cname}_path_calls", state["path_calls"], [
            ("type", target_path, 10),
            ("frames", target_path, want_fr),
            ("move", target_path, mp, 0),
        ])

    # 7. 0x4f2b20: ring_launch (runs 0x650e40, 0x681ef0, 0x4efc20, 0x64a710 unhooked)
    for cname, step, want_n in (("ring_step8", 8, 8), ("ring_step16", 16, 4)):
        reset_logs()
        m.call(FUNC_RING_LAUNCH, unit, 10, 300, 400, 3, step, edx=42, regs={"ebx": 1}, require_return=True)
        check(f"{cname}_count", len(state["spawns"]), want_n)
        check(f"{cname}_cb", state["spawns"][0]["cb"], FUNC_RING_PATH_CB)
        check(f"{cname}_hops", m.r32(state["spawns"][0]["data"] + 0x28), 5)  # skill 1 param2=4 -> +1
        check(f"{cname}_dxy0", (state["spawns"][0]["dx"], state["spawns"][0]["dy"]), (ring_xs[0], ring_ys[0]))
        dump_data["ring"].append((cname, step, len(state["spawns"]), m.r32(state["spawns"][0]["data"] + 0x28)))

    # 8. 0x4f2f20: clt_prg_ring (runs 0x4f21b0, 0x4f2260, 0x4f2b20 unhooked)
    state["target_unit"] = target
    state["target_x"], state["target_y"] = 310, 410
    state["calcs"] = {101: 8, 102: 0, 103: 0, 104: 16}
    state["charge_count"] = 1
    reset_logs()
    check("clt_ring_bad_skill", m.call(FUNC_CLT_PRG_RING, 3, ecx=unit, edx=-1, require_return=True), 0)
    check("clt_ring_no_missile", m.call(FUNC_CLT_PRG_RING, 3, ecx=unit, edx=4, require_return=True), 0)
    check("clt_ring_prg_ret", m.call(FUNC_CLT_PRG_RING, 3, ecx=unit, edx=1, require_return=True), 1)
    check("clt_ring_prg_count", len(state["spawns"]), 8)
    check("clt_ring_prg_cb", state["spawns"][0]["cb"], FUNC_RING_PATH_CB)
    state["charge_count"] = 2
    reset_logs()
    check("clt_ring_aurarange_ret", m.call(FUNC_CLT_PRG_RING, 3, ecx=unit, edx=1, require_return=True), 1)
    check("clt_ring_aurarange_count", len(state["spawns"]), 4)

    # 9. 0x4f2be0: wobble_path_cb (runs 0x650e40, 0x63e7a0, 0x6487d0, 0x648790 unhooked)
    reset_logs()
    m.call(FUNC_WOBBLE_PATH_CB, ecx=0, edx=1234, require_return=True)
    check("wobble_cb_null", len(state["path_calls"]), 0)
    for cname, utype, start_x, start_y, idir, fr, s_low in (
        ("wobble_t2_20", 2, 100, 200, 10, 20, 0x1234),
        ("wobble_t3_85", 3, 50, -40, 33, 85, 0x9E37),
    ):
        want_fr = min(fr, 77)
        m.w32(mp + 0x00, utype)
        m.w32(target_path + 0x0C, start_x)
        m.w32(target_path + 0x10, start_y)
        m.w32(target_path + 0x28, 0)
        state["path_x"], state["path_y"] = start_x, start_y
        state["init_dir"] = idir
        state["frames"] = fr
        reset_logs()
        m.call(FUNC_WOBBLE_PATH_CB, ecx=mp, edx=s_low, require_return=True)
        got_n = m.r32(target_path + 0x28)
        raw_pts = m.read(target_path + 0x9C, got_n * 4)
        got_pts = [struct.unpack_from("<hh", raw_pts, i * 4) for i in range(got_n)]
        want_pts = model_wobble(start_x, start_y, idir, want_fr, s_low, flip_every, min_turn)
        check(f"{cname}_count", got_n, want_fr)
        check(f"{cname}_pts", got_pts, want_pts)
        dump_data["wobble"].append((cname, start_x, start_y, idir, want_fr, s_low, got_pts[0], got_pts[15], got_pts[-1]))

    # 10. 0x4f2dd0: wobble_launch (runs 0x650e40, 0x681ef0, 0x4efc20, 0x64a710 unhooked)
    reset_logs()
    m.call(FUNC_WOBBLE_LAUNCH, unit, 11, 300, 400, 3, 8, edx=99, regs={"ebx": 5}, require_return=True)
    check("wobble_step8_count", len(state["spawns"]), 8)
    check("wobble_step8_cb", state["spawns"][0]["cb"], FUNC_WOBBLE_PATH_CB)
    check("wobble_step8_hops", m.r32(state["spawns"][0]["data"] + 0x28), 7)  # skill 5 param2=6 -> +1
    check("wobble_step8_dxy0", (state["spawns"][0]["dx"], state["spawns"][0]["dy"]), (wobble_xs[0], wobble_ys[0]))

    # 11. 0x4f2fe0: clt_prg_wobble_ring (runs 0x4f21b0, 0x4f2260, 0x4f2dd0 unhooked)
    state["calcs"] = {101: 8, 102: 0, 103: 0, 104: 16}
    state["charge_count"] = 1
    reset_logs()
    check("clt_wobble_bad_skill", m.call(FUNC_CLT_PRG_WOBBLE_RING, 3, ecx=unit, edx=-1, require_return=True), 0)
    check("clt_wobble_prg_ret", m.call(FUNC_CLT_PRG_WOBBLE_RING, 3, ecx=unit, edx=1, require_return=True), 1)
    check("clt_wobble_prg_count", len(state["spawns"]), 8)
    check("clt_wobble_prg_cb", state["spawns"][0]["cb"], FUNC_WOBBLE_PATH_CB)
    state["charge_count"] = 2
    reset_logs()
    check("clt_wobble_aurarange_ret", m.call(FUNC_CLT_PRG_WOBBLE_RING, 3, ecx=unit, edx=1, require_return=True), 1)
    check("clt_wobble_aurarange_count", len(state["spawns"]), 4)

    # 12. 0x4f3290: spread_launch (runs 0x650e40, 0x650e50, 0x681ef0, 0x64a710, 0x64a760 unhooked)
    reset_logs()
    m.call(FUNC_SPREAD_LAUNCH, unit, 300, 400, 1, 3, 10, edx=77, regs={"eax": 0}, require_return=True)
    check("spread_cnt0", len(state["spawns"]), 0)
    reset_logs()
    m.call(FUNC_SPREAD_LAUNCH, unit, 300, 400, 1, 3, 10, edx=77, regs={"eax": 0xFFFFFFFD}, require_return=True)
    check("spread_cnt_neg", len(state["spawns"]), 0)

    zero_seed = find_zero_spread_seed()
    for cname, s_low, cnt in (("spread_3", 77, 3), ("spread_zero_fallback", zero_seed, 1)):
        reset_logs()
        m.call(FUNC_SPREAD_LAUNCH, unit, 300, 400, 1, 3, 10, edx=s_low, regs={"eax": cnt}, require_return=True)
        want = model_spread(s_low, cnt)
        got = [
            (sp["dx"], sp["dy"], m.r32(sp["data"] + 0x28), m.r32(sp["data"] + 0x2C))
            for sp in state["spawns"]
        ]
        want_packed = [
            (dx, dy, sl, ((dy & 0xFFFF) << 16) | (dx & 0xFFFF))
            for dx, dy, sl in want
        ]
        check(cname, got, want_packed)
        for dx, dy, sl in want:
            dump_data["spread"].append((cname, s_low, cnt, dx, dy, sl))

    # 13. 0x4f33b0: clt_prg_at_target (runs 0x4f21b0 unhooked)
    state["pos_ok"] = False
    reset_logs()
    check("clt_at_target_bad_skill", m.call(FUNC_CLT_PRG_AT_TARGET, 3, ecx=unit, edx=-1, require_return=True), 0)
    check("clt_at_target_no_missile", m.call(FUNC_CLT_PRG_AT_TARGET, 3, ecx=unit, edx=4, require_return=True), 0)
    check("clt_at_target_no_pos", m.call(FUNC_CLT_PRG_AT_TARGET, 3, ecx=unit, edx=1, require_return=True), 0)
    check("clt_at_target_no_calls", len(state["cast_calls"]), 0)
    state["pos_ok"] = True
    state["charge_count"] = 2
    reset_logs()
    check("clt_at_target_ok_ret", m.call(FUNC_CLT_PRG_AT_TARGET, 3, ecx=unit, edx=1, require_return=True), 1)
    check("clt_at_target_ok_calls", state["cast_calls"], [(unit, 11, 1, 3)])

    # 14. 0x4f3430: clt_prg_spread (runs 0x4f21b0, 0x4f2260, 0x4f3290 unhooked)
    state["calcs"] = {101: 5, 102: 0, 103: 3, 104: 9}
    state["pos_x"], state["pos_y"] = 777, 888
    state["pos_ok"] = False
    reset_logs()
    check("clt_spread_bad_skill", m.call(FUNC_CLT_PRG_SPREAD, 4, ecx=unit, edx=-1, require_return=True), 0)
    check("clt_spread_no_missile", m.call(FUNC_CLT_PRG_SPREAD, 4, ecx=unit, edx=4, require_return=True), 0)
    check("clt_spread_no_pos", m.call(FUNC_CLT_PRG_SPREAD, 4, ecx=unit, edx=1, require_return=True), 0)
    state["pos_ok"] = True
    state["charge_count"] = 2  # prgcalc[1] == 0 -> NO fallback to prgcalc[0] or aurarange!
    reset_logs()
    check("clt_spread_zero_ret", m.call(FUNC_CLT_PRG_SPREAD, 4, ecx=unit, edx=1, require_return=True), 0)
    check("clt_spread_zero_spawns", len(state["spawns"]), 0)
    state["charge_count"] = 3  # prgcalc[2] == 3
    reset_logs()
    check("clt_spread_ok_ret", m.call(FUNC_CLT_PRG_SPREAD, 4, ecx=unit, edx=1, require_return=True), 1)
    check("clt_spread_ok_spawns", len(state["spawns"]), 3)
    want_777 = model_spread(777, 3)
    check("clt_spread_ok_seed",
          [(sp["dx"], sp["dy"]) for sp in state["spawns"]],
          [(dx, dy) for dx, dy, _ in want_777])

    return checks, failures, dump_data


def emit_dump(dump_data):
    print("// Generated by tools/emu/charge_releases.py --dump against stock game.exe 1.14d.")
    print("// Do not edit by hand.")
    print()
    print("struct SrvPickCase { const char* name; int skill, has_state, count, want; };")
    print("inline constexpr SrvPickCase kSrvPickCases[] = {")
    for name, sk, has_st, cnt, want in dump_data["srv_pick"]:
        print(f'    {{ "{name}", {sk}, {has_st}, {cnt}, {want} }},')
    print("};")
    print()
    print("struct NovaCase { const char* name; int row, vel, count; unsigned flags0; int hi_count; };")
    print("inline constexpr NovaCase kNovaCases[] = {")
    for name, row, vel, cnt, flags0, hi in dump_data["nova"]:
        print(f'    {{ "{name}", {row}, {vel}, {cnt}, 0x{flags0:x}u, {hi} }},')
    print("};")
    print()
    print("struct RingCase { const char* name; int step, count, hops; };")
    print("inline constexpr RingCase kRingCases[] = {")
    for name, step, cnt, hops in dump_data["ring"]:
        print(f'    {{ "{name}", {step}, {cnt}, {hops} }},')
    print("};")
    print()
    print("struct WobbleCase {")
    print("    const char* name;")
    print("    int start_x, start_y, init_dir, frames;")
    print("    unsigned seed_low;")
    print("    int p0x, p0y, p15x, p15y, last_x, last_y;")
    print("};")
    print("inline constexpr WobbleCase kWobbleCases[] = {")
    for name, sx, sy, idir, fr, sl, p0, p15, plast in dump_data["wobble"]:
        print(f'    {{ "{name}", {sx}, {sy}, {idir}, {fr}, 0x{sl:x}u, {p0[0]}, {p0[1]}, {p15[0]}, {p15[1]}, {plast[0]}, {plast[1]} }},')
    print("};")
    print()
    print("struct SpreadCase { const char* name; unsigned seed_low; int count, dx, dy; unsigned way_seed; };")
    print("inline constexpr SpreadCase kSpreadCases[] = {")
    for name, sl, cnt, dx, dy, ws in dump_data["spread"]:
        print(f'    {{ "{name}", 0x{sl:x}u, {cnt}, {dx}, {dy}, 0x{ws:x}u }},')
    print("};")
    print()
    print("struct CltPrgCalcCase { const char* name; int skill, has_state, count, want; };")
    print("inline constexpr CltPrgCalcCase kCltPrgCalcCases[] = {")
    for name, sk, has_st, cnt, want in dump_data["clt_prgcalc"]:
        print(f'    {{ "{name}", {sk}, {has_st}, {cnt}, {want} }},')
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
