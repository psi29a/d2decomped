# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for 10 client missile launcher functions in stock game.exe 1.14d.

Verifies 10 functions in components/game/fight/missiles.cpp directly against
/game/Game.exe (all executed unhooked via direct m.call):
  0x4c5390  fan_upscale (cltdo 17 direction upscaler)
  0x4c53d0  fan_perp (cltdo 17 short perpendicular step)
  0x4f16f0  wind_launch (cltdo 67/68/69 shared launcher)
  0x4f1850  clt_firestorm (cltdo 67)
  0x4f18f0  clt_twister (cltdo 68)
  0x4f1990  clt_tornado (cltdo 69)
  0x4f1f20  clt_volcano (cltprg 91)
  0x4f2340  clt_shock_field (cltdo 5)
  0x4f4610  clt_fan (cltdo 17)
  0x4f47b0  clt_guided (cltdo 18)

Usage:
  uv --directory tools/emu run --offline python client_missile_do.py
  uv --directory tools/emu run --offline python client_missile_do.py --dump
  uv --directory tools/emu run --offline python client_missile_do.py --break
"""

import argparse
import struct
import sys

import emu

GAME_EXE = "/game/Game.exe"

FUNC_FAN_UPSCALE = 0x4C5390
FUNC_FAN_PERP = 0x4C53D0
FUNC_WIND_LAUNCH = 0x4F16F0
FUNC_CLT_FIRESTORM = 0x4F1850
FUNC_CLT_TWISTER = 0x4F18F0
FUNC_CLT_TORNADO = 0x4F1990
FUNC_CLT_VOLCANO = 0x4F1F20
FUNC_CLT_SHOCK_FIELD = 0x4F2340
FUNC_CLT_FAN = 0x4F4610
FUNC_CLT_GUIDED = 0x4F47B0

ADDR_TABLES_PTR = 0x744304
ADDR_WIND_CB = 0x4E2ED0
SKILL_STRIDE = 0x23C
CHARGE_FLAG = 4
MISSILE_COUNT = 200

# Hooked leaf helpers (every nstack verified against RET N in Game.exe 1.14d).
HOOK_TARGET_X = 0x45ADF0        # ret
HOOK_TARGET_Y = 0x45AE20        # ret
HOOK_GET_TARGET = 0x4648F0      # ret
HOOK_GET_TGT_POS = 0x4C52E0     # ret 4
HOOK_CAST_STRAIGHT = 0x4C5420   # ret 8
HOOK_SCATTER_LAUNCH = 0x4C7700  # ret 0x10
HOOK_SPAWN_MISSILE = 0x4CD540   # ret
HOOK_SET_ANIM_RATE = 0x621780   # ret 8
HOOK_IS_ALT_FLAG = 0x623C60     # ret
HOOK_FIND_STATE = 0x6256B0      # ret 8
HOOK_GET_STAT = 0x625D00        # ret 0xc
HOOK_EVAL_CALC = 0x646CA0       # ret 0x10
HOOK_PATH_X = 0x6488C0          # ret 4
HOOK_PATH_Y = 0x648900          # ret 4
HOOK_SET_PATH_SPIN = 0x649030   # ret 8


def trunc_half(val):
    """Signed division by 2 toward zero (cdq; sub eax, edx; sar eax, 1)."""
    return int(val / 2)


def model_fan_upscale(dx, dy):
    if dx * dx + dy * dy < 4:
        dx *= 4
        dy *= 4
    if dx * dx + dy * dy < 16:
        dx *= 2
        dy *= 2
    return dx, dy


def model_fan_perp(dx, dy):
    tx, ty = dy, -dx
    while tx * tx + ty * ty > 3:
        tx = trunc_half(tx)
        ty = trunc_half(ty)
    return tx, ty


def model_fan_aims(from_x, from_y, to_x, to_y, count):
    sx, sy = model_fan_upscale(to_x - from_x, to_y - from_y)
    px, py = model_fan_perp(sx, sy)
    ax = to_x - trunc_half(px * count)
    ay = to_y - trunc_half(py * count)
    aims = []
    for _ in range(max(count, 0)):
        aims.append((ax, ay))
        ax += px
        ay += py
    return aims


def pack_i16_pair(dx, dy):
    """Game.exe 0x4f48c0: ((movsx i16(dy)) << 16) + (movsx i16(dx))."""
    sx = struct.unpack("<h", struct.pack("<H", dx & 0xFFFF))[0]
    sy = struct.unpack("<h", struct.pack("<H", dy & 0xFFFF))[0]
    return ((sy << 16) + sx) & 0xFFFFFFFF


def write_i16(machine, addr, val):
    machine.mu.mem_write(addr, struct.pack("<h", val))


def write_u8(machine, addr, val):
    machine.mu.mem_write(addr, bytes((val & 0xFF,)))


def make_rig(exe_path):
    m = emu.Emu(exe_path)
    tables = m.alloc(0xC00)
    skills = m.alloc(SKILL_STRIDE * 16)
    m.w32(tables + 0xC4, 16)
    m.w32(tables + 0xB6C, MISSILE_COUNT)
    m.w32(tables + 0xB98, skills)
    m.w32(tables + 0xBA0, 16)
    m.w32(tables + 0xBD4, 32)
    m.w32(ADDR_TABLES_PTR, tables)

    def put_skill(idx, flags=0, state=5, stat=7, prg_c=(101, 102, 103),
                  aurarange=104, calc1=105, calc2=106, clt_m=(10, 11, 12)):
        row = skills + idx * SKILL_STRIDE
        m.mu.mem_write(row, b"\x00" * SKILL_STRIDE)
        write_u8(m, row + 4, flags)
        for k in range(3):
            m.w32(row + 0x38 + k * 4, prg_c[k])
            write_i16(m, row + 0xEA + k * 2, clt_m[k])
        write_i16(m, row + 0x54, stat)
        m.w32(row + 0x64, aurarange)
        write_i16(m, row + 0x80, state)
        m.w32(row + 0x138, calc1)
        m.w32(row + 0x13C, calc2)
        return row

    return m, put_skill


def run_all(exe_path, mutate=False):
    m, put_skill = make_rig(exe_path)

    # Skills setup:
    # 0: standard skill with valid cltmissilea/b/c
    put_skill(0, flags=0, clt_m=(10, 11, 12))
    # 1: missing cltmissilea (-1)
    put_skill(1, flags=0, clt_m=(-1, 11, 12))
    # 2: out-of-range cltmissilea (>= MISSILE_COUNT)
    put_skill(2, flags=0, clt_m=(MISSILE_COUNT, 11, 12))
    # 3: only cltmissilea valid (b = -1)
    put_skill(3, flags=0, clt_m=(10, -1, 12))
    # 4: cltmissilea valid, cltmissileb out of range
    put_skill(4, flags=0, clt_m=(10, MISSILE_COUNT, 12))
    # 5: neither cltmissilea nor cltmissileb valid
    put_skill(5, flags=0, clt_m=(-1, -1, -1))
    # 6: charge-up skill for Shock Field
    put_skill(6, flags=CHARGE_FLAG, state=5, stat=7, clt_m=(10, 11, 12))

    state = {
        "unit_x": 100,
        "unit_y": 200,
        "path_x": 105,
        "path_y": 205,
        "pos_ok": True,
        "pos_x": 110,
        "pos_y": 204,
        "target_unit": 0,
        "alt_flag": 1,
        "has_state": True,
        "charge_count": 2,
        "calcs": {101: 4, 102: 3, 103: 5, 104: 7, 105: 3, 106: 9},
        "spawns": [],
        "straight_calls": [],
        "scatter_calls": [],
        "rate_calls": [],
        "spin_calls": [],
        "pos_calls": [],
    }

    unit = m.alloc(0x100)
    target = m.alloc(0x100)
    unit_path = m.alloc(0x100)
    m.w32(unit + 0x28, 0x55AA)
    m.w32(unit + 0x2C, unit_path)
    m.w32(unit_path + 0x0C, 100)
    m.w32(unit_path + 0x10, 200)

    missile_pool = [m.alloc(0x100) for _ in range(32)]
    data_pool = [m.alloc(0x80) for _ in range(32)]
    for mp, dp in zip(missile_pool, data_pool, strict=True):
        m.w32(mp + 0x00, 3)
        m.w32(mp + 0x14, dp)
        m.w32(mp + 0x2C, unit_path)

    def hook_target_x(e):
        return state["unit_x"]

    def hook_target_y(e):
        return state["unit_y"]

    def hook_get_target(e):
        return state["target_unit"]

    def hook_get_tgt_pos(e):
        if not state["pos_ok"]:
            return 0
        e.w32(e.mu.reg_read(emu.UC_X86_REG_EDX), state["pos_x"])
        e.w32(e.arg(0), state["pos_y"])
        return 1

    def hook_cast_straight(e):
        mp = missile_pool[len(state["spawns"]) + len(state["straight_calls"])]
        state["straight_calls"].append((
            e.mu.reg_read(emu.UC_X86_REG_ECX),
            e.mu.reg_read(emu.UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
            mp,
        ))
        return mp

    def hook_scatter_launch(e):
        state["scatter_calls"].append((
            e.mu.reg_read(emu.UC_X86_REG_ECX),
            e.mu.reg_read(emu.UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
        ))
        return 1

    def hook_spawn_missile(e):
        req = e.mu.reg_read(emu.UC_X86_REG_ECX)
        idx = len(state["spawns"]) + len(state["straight_calls"])
        mp = missile_pool[idx]
        dp = data_pool[idx]
        m.w32(dp + 0x28, 0)
        m.w32(dp + 0x2C, 0)
        state["spawns"].append({
            "flags": m.r32(req + 0x00),
            "owner": m.r32(req + 0x04),
            "src": m.r32(req + 0x08),
            "target": m.r32(req + 0x0C),
            "row": m.r32(req + 0x10),
            "x": m.r32(req + 0x14),
            "y": m.r32(req + 0x18),
            "tx": m.r32(req + 0x1C),
            "ty": m.r32(req + 0x20),
            "skill": m.r32(req + 0x2C),
            "lvl": m.r32(req + 0x30),
            "extra44": m.r32(req + 0x44),
            "cb": m.r32(req + 0x54),
            "idx58": m.r32(req + 0x58),
            "mp": mp,
            "data": dp,
        })
        return mp

    def hook_set_anim_rate(e):
        state["rate_calls"].append((e.arg(0), e.arg(1)))
        return 0

    def hook_is_alt_flag(e):
        return state["alt_flag"]

    def hook_find_state(e):
        return 0xCAFE if state["has_state"] else 0

    def hook_get_stat(e):
        return state["charge_count"]

    def hook_eval_calc(e):
        return state["calcs"].get(e.arg(1), 0)

    def hook_path_x(e):
        state["pos_calls"].append(("x", e.arg(0)))
        return state["path_x"]

    def hook_path_y(e):
        state["pos_calls"].append(("y", e.arg(0)))
        return state["path_y"]

    def hook_set_path_spin(e):
        state["spin_calls"].append((e.arg(0), e.arg(1)))
        return 0

    m.hook(HOOK_TARGET_X, hook_target_x, 0)
    m.hook(HOOK_TARGET_Y, hook_target_y, 0)
    m.hook(HOOK_GET_TARGET, hook_get_target, 0)
    m.hook(HOOK_GET_TGT_POS, hook_get_tgt_pos, 1)
    m.hook(HOOK_CAST_STRAIGHT, hook_cast_straight, 2)
    m.hook(HOOK_SCATTER_LAUNCH, hook_scatter_launch, 4)
    m.hook(HOOK_SPAWN_MISSILE, hook_spawn_missile, 0)
    m.hook(HOOK_SET_ANIM_RATE, hook_set_anim_rate, 2)
    m.hook(HOOK_IS_ALT_FLAG, hook_is_alt_flag, 0)
    m.hook(HOOK_FIND_STATE, hook_find_state, 2)
    m.hook(HOOK_GET_STAT, hook_get_stat, 3)
    m.hook(HOOK_EVAL_CALC, hook_eval_calc, 4)
    m.hook(HOOK_PATH_X, hook_path_x, 1)
    m.hook(HOOK_PATH_Y, hook_path_y, 1)
    m.hook(HOOK_SET_PATH_SPIN, hook_set_path_spin, 2)

    def reset_logs():
        state["spawns"].clear()
        state["straight_calls"].clear()
        state["scatter_calls"].clear()
        state["rate_calls"].clear()
        state["spin_calls"].clear()
        state["pos_calls"].clear()
        m.w32(unit + 0xC4, 0)

    pair_a = m.alloc(4)
    pair_b = m.alloc(4)

    failures = []
    checks = 0
    dump_data = {
        "fan_upscale": [],
        "fan_perp": [],
        "fan": [],
        "wind": [],
        "volcano": [],
        "guided": [],
    }

    def check(name, got, want):
        nonlocal checks
        checks += 1
        if mutate and checks == 1:
            want = (want[0] + 1, want[1]) if isinstance(want, tuple) else (want + 1 if isinstance(want, int) else ("__mut__",))
        if got != want:
            failures.append(f"{name}: got {got!r}, want {want!r}")

    # 1. 0x4c5390: fan_upscale
    for dx, dy in ((0, 0), (1, 0), (1, 1), (2, 1), (4, 0), (-1, -1)):
        m.mu.mem_write(pair_a, struct.pack("<i", dx))
        m.mu.mem_write(pair_b, struct.pack("<i", dy))
        m.call(FUNC_FAN_UPSCALE, ecx=pair_a, edx=pair_b, require_return=True)
        got = (m.s32(pair_a), m.s32(pair_b))
        want = model_fan_upscale(dx, dy)
        check(f"upscale_{dx}_{dy}", got, want)
        dump_data["fan_upscale"].append((dx, dy, got[0], got[1]))

    # 2. 0x4c53d0: fan_perp
    for dx, dy in ((4, 0), (4, 2), (-6, 4), (1, 1), (0, 0)):
        m.mu.mem_write(pair_a, struct.pack("<i", dx))
        m.mu.mem_write(pair_b, struct.pack("<i", dy))
        m.call(FUNC_FAN_PERP, ecx=pair_a, edx=pair_b, require_return=True)
        got = (m.s32(pair_a), m.s32(pair_b))
        want = model_fan_perp(dx, dy)
        check(f"perp_{dx}_{dy}", got, want)
        dump_data["fan_perp"].append((dx, dy, got[0], got[1]))

    # 3. 0x4f16f0: wind_launch (type 2 direct path & type 0 helper)
    m.w32(unit + 0x00, 2)
    state["pos_ok"] = False
    reset_logs()
    check("wind_no_pos", m.call(FUNC_WIND_LAUNCH, 10, 0, 5, 0x200, 1, 0, ecx=unit, edx=3, require_return=True), 0)
    state["pos_ok"] = True
    reset_logs()
    ret = m.call(FUNC_WIND_LAUNCH, 10, 0, 5, 0x200, 1, 0, ecx=unit, edx=3, require_return=True)
    check("wind_first_ret", ret, 1)
    check("wind_first_straight", len(state["straight_calls"]), 1)
    check("wind_first_spawns", len(state["spawns"]), 2)
    check("wind_first_flags", [sp["flags"] for sp in state["spawns"]], [0x21, 0x21])
    check("wind_first_cb", [sp["cb"] for sp in state["spawns"]], [ADDR_WIND_CB, ADDR_WIND_CB])
    check("wind_first_idx", [sp["idx58"] for sp in state["spawns"]], [0, 1])
    check("wind_first_xy", (state["spawns"][0]["x"], state["spawns"][0]["y"]), (100, 200))
    check("wind_first_rates", [r for _, r in state["rate_calls"]], [0x200, 0x200, 0x200])
    check("wind_first_spins", len(state["spin_calls"]), 0)
    check("wind_type2_no_pos_calls", len(state["pos_calls"]), 0)

    m.w32(unit + 0x00, 0)
    reset_logs()
    ret = m.call(FUNC_WIND_LAUNCH, 10, 0, 5, 0x100, 0, 1, ecx=unit, edx=3, require_return=True)
    check("wind_spin_ret", ret, 1)
    check("wind_spin_straight", len(state["straight_calls"]), 0)
    check("wind_spin_spawns", len(state["spawns"]), 3)
    check("wind_spin_flags", [sp["flags"] for sp in state["spawns"]], [0x2021, 0x2021, 0x2021])
    check("wind_spin_xy", (state["spawns"][0]["x"], state["spawns"][0]["y"]), (105, 205))
    check("wind_spin_pos_calls", len(state["pos_calls"]), 2)
    check("wind_spin_spins", [v for _, v in state["spin_calls"]], [0, 0, 0])
    check("wind_spin_rates", [r for _, r in state["rate_calls"]], [0x100, 0x100, 0x100])

    # 4-6. 0x4f1850 / 0x4f18f0 / 0x4f1990: clt_firestorm / clt_twister / clt_tornado
    m.w32(unit + 0x00, 2)
    for cname, fn, want_rate, want_first, want_spin, calc1_val in (
        ("firestorm", FUNC_CLT_FIRESTORM, 0x200, 1, 0, 3),
        ("twister", FUNC_CLT_TWISTER, 0x100, 0, 1, 3),
        ("tornado", FUNC_CLT_TORNADO, 0x200, 0, 1, 2),
    ):
        state["calcs"][105] = 0
        reset_logs()
        check(f"{cname}_bad_skill", m.call(fn, 5, ecx=unit, edx=-1, require_return=True), 0)
        check(f"{cname}_neg_missile", m.call(fn, 5, ecx=unit, edx=1, require_return=True), 0)
        check(f"{cname}_oob_missile", m.call(fn, 5, ecx=unit, edx=2, require_return=True), 0)
        reset_logs()
        check(f"{cname}_calc0", m.call(fn, 5, ecx=unit, edx=0, require_return=True), 0)
        check(f"{cname}_flag40_set", m.r32(unit + 0xC4) & 0x40, 0x40)
        state["calcs"][105] = calc1_val
        reset_logs()
        check(f"{cname}_ok_ret", m.call(fn, 5, ecx=unit, edx=0, require_return=True), 1)
        check(f"{cname}_ok_straight", len(state["straight_calls"]), want_first)
        check(f"{cname}_ok_wander", len(state["spawns"]), calc1_val - want_first)
        check(f"{cname}_ok_rates", [r for _, r in state["rate_calls"]], [want_rate] * calc1_val)
        check(f"{cname}_ok_spins", len(state["spin_calls"]), calc1_val if want_spin else 0)
        dump_data["wind"].append((cname, calc1_val, want_first, len(state["spawns"]), want_rate, want_spin))

    # 7. 0x4f1f20: clt_volcano
    state["pos_ok"] = False
    reset_logs()
    check("volcano_bad_skill", m.call(FUNC_CLT_VOLCANO, 5, ecx=unit, edx=-1, require_return=True), 0)
    check("volcano_no_pos", m.call(FUNC_CLT_VOLCANO, 5, ecx=unit, edx=0, require_return=True), 0)
    state["pos_ok"] = True
    for cname, sk, want_rows in (
        ("volcano_both", 0, [10, 11]),
        ("volcano_a_only", 3, [10]),
        ("volcano_b_oob", 4, [10]),
        ("volcano_none", 5, []),
    ):
        reset_logs()
        ret = m.call(FUNC_CLT_VOLCANO, 5, ecx=unit, edx=sk, require_return=True)
        check(f"{cname}_ret", ret, 1)
        check(f"{cname}_rows", [sp["row"] for sp in state["spawns"]], want_rows)
        if 11 in want_rows:
            check(f"{cname}_b_data28", m.r32(state["spawns"][1]["data"] + 0x28), 0x55AA)
        dump_data["volcano"].append((cname, sk, len(state["spawns"])))

    # 8. 0x4f2340: clt_shock_field (runs 0x4f21b0 and 0x4f2260 unhooked)
    state["has_state"] = True
    state["charge_count"] = 2
    state["calcs"][102] = 3
    state["calcs"][104] = 7
    reset_logs()
    check("shock_bad_skill", m.call(FUNC_CLT_SHOCK_FIELD, 5, ecx=unit, edx=-1, require_return=True), 0)
    check("shock_neg_missile", m.call(FUNC_CLT_SHOCK_FIELD, 5, ecx=unit, edx=1, require_return=True), 0)
    check("shock_flag40_set", m.r32(unit + 0xC4) & 0x40, 0x40)
    state["calcs"][102] = 0
    reset_logs()
    check("shock_prg0", m.call(FUNC_CLT_SHOCK_FIELD, 5, ecx=unit, edx=6, require_return=True), 0)
    state["calcs"][102] = 3
    reset_logs()
    check("shock_ok_ret", m.call(FUNC_CLT_SHOCK_FIELD, 5, ecx=unit, edx=6, require_return=True), 1)
    check("shock_ok_call", state["scatter_calls"], [(unit, 11, 3, 7, 6, 5)])

    # 9. 0x4f4610: clt_fan (runs 0x4c5390 and 0x4c53d0 unhooked)
    state["unit_x"], state["unit_y"] = 100, 200
    state["pos_x"], state["pos_y"] = 110, 204
    state["calcs"][105] = 5
    state["calcs"][106] = 9
    reset_logs()
    check("fan_bad_skill", m.call(FUNC_CLT_FAN, 4, ecx=unit, edx=-1, require_return=True), 0)
    check("fan_flag40_set", m.r32(unit + 0xC4) & 0x40, 0x40)
    state["alt_flag"] = 1
    check("fan_oob_missile", m.call(FUNC_CLT_FAN, 4, ecx=unit, edx=2, require_return=True), 0)
    state["pos_ok"] = False
    check("fan_no_pos", m.call(FUNC_CLT_FAN, 4, ecx=unit, edx=0, require_return=True), 0)
    state["pos_ok"] = True
    for cname, sk, alt, cnt, want_row in (
        ("fan_a_5", 0, 1, 5, 10),
        ("fan_b_5", 0, 0, 5, 11),
        ("fan_b_missing_keeps_a", 3, 0, 5, 10),
        ("fan_zero", 0, 1, 0, 10),
    ):
        state["alt_flag"] = alt
        state["calcs"][105] = cnt
        reset_logs()
        ret = m.call(FUNC_CLT_FAN, 4, ecx=unit, edx=sk, require_return=True)
        check(f"{cname}_ret", ret, 1)
        got_aims = [(sp["tx"], sp["ty"]) for sp in state["spawns"]]
        want_aims = model_fan_aims(100, 200, 110, 204, cnt)
        check(f"{cname}_aims", got_aims, want_aims)
        if cnt > 0:
            check(f"{cname}_flags", state["spawns"][0]["flags"], 0x820)
            check(f"{cname}_row", state["spawns"][0]["row"], want_row)
            check(f"{cname}_calc2", state["spawns"][0]["extra44"], 9)
            dump_data["fan"].append((cname, 100, 200, 110, 204, cnt, want_row, got_aims[0], got_aims[-1]))

    # 10. 0x4f47b0: clt_guided (runs 0x4f21b0, 0x64a710, 0x64a760 unhooked)
    state["pos_ok"] = False
    reset_logs()
    check("guided_bad_skill", m.call(FUNC_CLT_GUIDED, 4, ecx=unit, edx=-1, require_return=True), 0)
    check("guided_no_pos", m.call(FUNC_CLT_GUIDED, 4, ecx=unit, edx=0, require_return=True), 0)
    state["pos_ok"] = True
    check("guided_neg_missile", m.call(FUNC_CLT_GUIDED, 4, ecx=unit, edx=1, require_return=True), 0)
    check("guided_oob_missile", m.call(FUNC_CLT_GUIDED, 4, ecx=unit, edx=2, require_return=True), 0)
    for cname, tgt, px, py, want_flags, want_d28 in (
        ("guided_tgt_pos", target, 110, 204, 0x20, 1),
        ("guided_tgt_neg", target, 95, 196, 0x20, 1),
        ("guided_notgt_pos", 0, 110, 204, 0x420, 2),
    ):
        state["target_unit"] = tgt
        state["pos_x"], state["pos_y"] = px, py
        reset_logs()
        ret = m.call(FUNC_CLT_GUIDED, 4, ecx=unit, edx=0, require_return=True)
        check(f"{cname}_ret", ret, 1)
        check(f"{cname}_count", len(state["spawns"]), 1)
        sp = state["spawns"][0]
        check(f"{cname}_flags", sp["flags"], want_flags)
        check(f"{cname}_target", sp["target"], tgt)
        check(f"{cname}_data28", m.r32(sp["data"] + 0x28), want_d28)
        want_d2c = pack_i16_pair(px - 100, py - 200)
        check(f"{cname}_data2c", m.r32(sp["data"] + 0x2C), want_d2c)
        dump_data["guided"].append((cname, int(tgt != 0), px - 100, py - 200, want_flags, want_d28, want_d2c))

    return checks, failures, dump_data


def emit_dump(dump_data):
    print("// Generated by tools/emu/client_missile_do.py --dump against stock game.exe 1.14d.")
    print("// Do not edit by hand.")
    print()
    print("struct FanUpscaleCase { int dx, dy, want_x, want_y; };")
    print("inline constexpr FanUpscaleCase kFanUpscaleCases[] = {")
    for dx, dy, wx, wy in dump_data["fan_upscale"]:
        print(f"    {{ {dx}, {dy}, {wx}, {wy} }},")
    print("};")
    print()
    print("struct FanPerpCase { int dx, dy, want_x, want_y; };")
    print("inline constexpr FanPerpCase kFanPerpCases[] = {")
    for dx, dy, wx, wy in dump_data["fan_perp"]:
        print(f"    {{ {dx}, {dy}, {wx}, {wy} }},")
    print("};")
    print()
    print("struct FanCase { const char* name; int from_x, from_y, to_x, to_y, count, row, first_x, first_y, last_x, last_y; };")
    print("inline constexpr FanCase kFanCases[] = {")
    for name, fx, fy, tx, ty, cnt, row, p0, plast in dump_data["fan"]:
        print(f'    {{ "{name}", {fx}, {fy}, {tx}, {ty}, {cnt}, {row}, {p0[0]}, {p0[1]}, {plast[0]}, {plast[1]} }},')
    print("};")
    print()
    print("struct WindCase { const char* name; int count, straight, wander, rate, spin; };")
    print("inline constexpr WindCase kWindCases[] = {")
    for name, cnt, straight, wander, rate, spin in dump_data["wind"]:
        print(f'    {{ "{name}", {cnt}, {straight}, {wander}, {rate}, {spin} }},')
    print("};")
    print()
    print("struct VolcanoCase { const char* name; int skill, spawns; };")
    print("inline constexpr VolcanoCase kVolcanoCases[] = {")
    for name, sk, sp in dump_data["volcano"]:
        print(f'    {{ "{name}", {sk}, {sp} }},')
    print("};")
    print()
    print("struct GuidedCase { const char* name; int has_target, dx, dy; unsigned flags, data28, data2c; };")
    print("inline constexpr GuidedCase kGuidedCases[] = {")
    for name, ht, dx, dy, fl, d28, d2c in dump_data["guided"]:
        print(f'    {{ "{name}", {ht}, {dx}, {dy}, 0x{fl:x}u, {d28}u, 0x{d2c:x}u }},')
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
