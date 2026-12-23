#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00463d90: Set global client player unit, tearing down/initializing HUD panels.

    cd tools/emu && .venv/bin/python player_unit_set.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00463d90
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00463D90
PANELS_FREE = 0x00453DE0
PATH_SETUP = 0x006488A0
SET_7A0664 = 0x0044BEA0
PANELS_INIT = 0x00453D90
G_PLAYER_UNIT = 0x007A6A70
G_PLAYER_CLASS = 0x007A0522
CALL_LIMIT = 20000

CLAIMS = (
    "always_call_teardown",
    "skip_teardown",
    "wrong_path_arg1",
    "skip_class_byte_store",
    "wrong_set_7a0664_arg",
    "skip_store_player_unit",
)


def fixed_cases():
    return [
        (0, False, 0x11111111, 0x03, 0xAA),
        (0x12340000, False, 0x22222222, 0x04, 0xBB),
        (0, True, 0x33333333, 0x05, 0xCC),
        (0x56780000, True, 0x44444444, 0x12340002, 0xDD),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.choice((0, 0x10000000, rng.getrandbits(32))),
            rng.choice((False, True, True)),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(8),
        )
        for _ in range(count)
    ]


def model(old_player, has_unit, path_ptr, class_id, init_cls, unit_addr, defect=None):
    events = []
    if defect == "always_call_teardown":
        events.append(("free",))
    elif old_player != 0 and defect != "skip_teardown":
        events.append(("free",))

    cls_out = init_cls & 0xFF
    if has_unit:
        parg1 = 1 if defect == "wrong_path_arg1" else 0
        events.append(("path", path_ptr & 0xFFFFFFFF, parg1))
        if defect != "skip_class_byte_store":
            cls_out = class_id & 0xFF
        sarg = 1 if defect == "wrong_set_7a0664_arg" else 0
        events.append(("set_7a0664", sarg))
        events.append(("init",))

    new_ptr = unit_addr if has_unit else 0
    player_out = (old_player & 0xFFFFFFFF) if defect == "skip_store_player_unit" else new_ptr
    return (tuple(events), cls_out, player_out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x463D90)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x40)
    events = []

    def on_free(_e):
        events.append(("free",))
        return 0

    def on_path(e):
        events.append(("path", e.arg(0), e.arg(1)))
        return 0

    def on_set_7a0664(e):
        events.append(("set_7a0664", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_init(_e):
        events.append(("init",))
        return 0

    machine.hook(PANELS_FREE, on_free, 0)
    machine.hook(PATH_SETUP, on_path, 2)
    machine.hook(SET_7A0664, on_set_7a0664, 0)
    machine.hook(PANELS_INIT, on_init, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for old_player, has_unit, path_ptr, class_id, init_cls in cases:
        machine.w32(G_PLAYER_UNIT, old_player)
        machine.mu.mem_write(G_PLAYER_CLASS, bytes([init_cls & 0xFF]))
        machine.w32(unit + 0x04, class_id)
        machine.w32(unit + 0x2C, path_ptr)
        events.clear()
        machine.call(FUNC, ecx=(unit if has_unit else 0), limit=CALL_LIMIT)
        actuals.append((
            tuple(events),
            machine.read(G_PLAYER_CLASS, 1)[0],
            machine.r32(G_PLAYER_UNIT),
        ))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, unit)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, unit, defect=defect)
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
