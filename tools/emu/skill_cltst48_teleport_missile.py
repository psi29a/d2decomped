#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004f0350: Skill cltst 48 teleport missile starter.

    cd tools/emu && .venv/bin/python skill_cltst48_teleport_missile.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f0350
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004F0350
GET_Y = 0x0045AE20
GET_X = 0x0045ADF0
SPAWN = 0x004CDB40
G_DATA_TABLES = 0x00744304
SKILL_STRIDE = 0x23C
NUM_SKILLS = 4
NUM_MISSILES = 100
CALL_LIMIT = 20000

CLAIMS = (
    "allow_neg_skill",
    "off_by_one_skill_bound",
    "unsigned_missile_id",
    "off_by_one_missile_bound",
    "swap_xy",
    "return_0_when_no_missile",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def s16(v):
    v &= 0xFFFF
    return v - 0x10000 if (v & 0x8000) else v


def model(unit, skill_id, level, missile_u16, num_missiles, gx, gy, defect=None):
    sk = s32(skill_id)
    if defect == "allow_neg_skill":
        sk_ok = sk < NUM_SKILLS
    elif defect == "off_by_one_skill_bound":
        sk_ok = 0 <= sk <= NUM_SKILLS
    else:
        sk_ok = 0 <= sk < NUM_SKILLS
    if not sk_ok:
        return (0, ())

    mid = (missile_u16 & 0xFFFF) if defect == "unsigned_missile_id" else s16(missile_u16)
    if defect == "off_by_one_missile_bound":
        m_ok = 0 <= mid <= num_missiles
    else:
        m_ok = 0 <= mid < num_missiles
    if not m_ok:
        return (0 if defect == "return_0_when_no_missile" else 1, ())

    ax, ay = (gy, gx) if defect == "swap_xy" else (gx, gy)
    events = [
        ("get_y", unit),
        ("get_x", unit),
        ("spawn", unit, mid & 0xFFFFFFFF, ax, ay, skill_id & 0xFFFFFFFF, level),
    ]
    return (1, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4F0350)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    tables = machine.alloc(0xC00)
    skills = machine.alloc(NUM_SKILLS * SKILL_STRIDE)
    machine.w32(G_DATA_TABLES, tables)
    machine.w32(tables + 0xB98, skills)
    machine.w32(tables + 0xBA0, NUM_SKILLS)
    machine.w32(tables + 0xB6C, NUM_MISSILES)

    state = {"events": [], "gx": 0, "gy": 0}

    def on_get_y(e):
        state["events"].append(("get_y", e.mu.reg_read(UC_X86_REG_ECX)))
        return state["gy"]

    def on_get_x(e):
        state["events"].append(("get_x", e.mu.reg_read(UC_X86_REG_ECX)))
        return state["gx"]

    def on_spawn(e):
        state["events"].append((
            "spawn",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
        ))
        return 0

    machine.hook(GET_Y, on_get_y, 0)
    machine.hook(GET_X, on_get_x, 0)
    machine.hook(SPAWN, on_spawn, 4)

    rng = random.Random(args.seed)
    cases = [
        (0x1000, 0xFFFFFFFF, 5, 10, NUM_MISSILES, 111, 222),
        (0x1000, NUM_SKILLS, 5, 10, NUM_MISSILES, 111, 222),
        (0x1000, 0, 5, 0xFFFF, 0x10000, 111, 222),
        (0x1000, 1, 5, NUM_MISSILES, NUM_MISSILES, 111, 222),
        (0x1000, 2, 7, 42, NUM_MISSILES, 333, 444),
    ]
    for _ in range(args.count):
        sk = rng.choice((0xFFFFFFFF, 0, 1, 2, 3, NUM_SKILLS))
        mid = rng.choice((0xFFFF, 0, 50, NUM_MISSILES - 1, NUM_MISSILES, 0x8001))
        cases.append((
            rng.getrandbits(32),
            sk,
            rng.getrandbits(32),
            mid,
            rng.choice((NUM_MISSILES, 0x10000)),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))

    actuals = []
    for unit, sk, lvl, mid, nm, gx, gy in cases:
        machine.w32(tables + 0xB6C, nm)
        if 0 <= s32(sk) < NUM_SKILLS:
            machine.mu.mem_write(skills + s32(sk) * SKILL_STRIDE + 0xEA, int(mid).to_bytes(2, "little"))
        state["events"].clear()
        state["gx"] = gx
        state["gy"] = gy
        eax = machine.call(FUNC, lvl, ecx=unit, edx=sk, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
