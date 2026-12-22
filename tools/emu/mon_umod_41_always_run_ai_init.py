#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005a1330: MonUMod 41 (always_run_ai) init queuing unit event 7 at frame+75.

    cd tools/emu && .venv/bin/python mon_umod_41_always_run_ai_init.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005a1330
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005A1330
UNIT_GAME = 0x00554010
QUEUE_EVENT = 0x005417D0
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_unit_guard",
    "skip_monster_type_check",
    "skip_null_game_guard",
    "wrong_frame_delay",
    "wrong_event_type",
    "wrong_trailing_arg",
)


def model(has_unit, unit_type, has_game, cur_frame, unit_addr, game_addr, defect=None):
    if not has_unit and defect != "skip_null_unit_guard":
        return ()
    u = unit_addr if has_unit else 0
    if has_unit and unit_type != 1 and defect != "skip_monster_type_check":
        return ()
    events = [("unit_game", u)]
    if not has_game and defect != "skip_null_game_guard":
        return tuple(events)
    g = game_addr if has_game else 0
    delay = 0x4A if defect == "wrong_frame_delay" else 0x4B
    ev_type = 6 if defect == "wrong_event_type" else 7
    arg3 = 1 if defect == "wrong_trailing_arg" else 0
    events.append(("queue", g, u, ev_type, (cur_frame + delay) & 0xFFFFFFFF, 0, arg3))
    return tuple(events)


def fixed_cases():
    return [
        (False, 1, True, 100),
        (True, 0, True, 100),
        (True, 1, False, 100),
        (True, 1, True, 0),
        (True, 1, True, 0xFFFFFFE0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((False, True, True)),
            rng.choice((0, 1, 1, 2)),
            rng.choice((False, True, True)),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5A1330)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x40)
    game = machine.alloc(0x100)
    state = {"events": [], "has_game": True}

    def on_unit_game(e):
        state["events"].append(("unit_game", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return game if state["has_game"] else 0

    def on_queue(e):
        state["events"].append((
            "queue",
            e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
        ))
        return 0

    machine.hook(UNIT_GAME, on_unit_game, 0)
    machine.hook(QUEUE_EVENT, on_queue, 4)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_unit, unit_type, has_game, cur_frame in cases:
        machine.w32(unit, unit_type & 0xFFFFFFFF)
        machine.w32(game + 0xA8, cur_frame & 0xFFFFFFFF)
        state["events"].clear()
        state["has_game"] = has_game
        machine.call(FUNC, 0, ecx=(unit if has_unit else 0), limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, unit, game)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, unit, game, defect=defect)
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
