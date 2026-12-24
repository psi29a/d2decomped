#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0054da10: Call unit_mode_send_still and sync stat 0xaf if unit == client_player_unit.

    cd tools/emu && .venv/bin/python player_mode_send_still_sync.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0054da10
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0054DA10
UNIT_MODE_SEND_STILL = 0x00548350
CLIENT_PLAYER_UNIT = 0x00537860
UNIT_STAT_VALUE = 0x00625480
SCMD_STAT_UPDATE = 0x00548520
CALL_LIMIT = 20000

CLAIMS = (
    "skip_still_call",
    "invert_player_match",
    "always_sync_stat",
    "wrong_stat_id",
    "swap_stat_update_args",
    "skip_stat_update",
)


def model(ecx_v, unit, game, arg, player, stat_val, defect=None):
    events = []
    if defect != "skip_still_call":
        events.append(("still", ecx_v & 0xFFFFFFFF, unit & 0xFFFFFFFF, game & 0xFFFFFFFF, arg & 0xFFFFFFFF))
    events.append(("player", game & 0xFFFFFFFF, 0))
    match = (unit & 0xFFFFFFFF) == (player & 0xFFFFFFFF)
    if defect == "invert_player_match":
        do_sync = not match
    elif defect == "always_sync_stat":
        do_sync = True
    else:
        do_sync = match

    if do_sync:
        sid = 0xAE if defect == "wrong_stat_id" else 0xAF
        events.append(("stat", unit & 0xFFFFFFFF, sid, 0))
        if defect != "skip_stat_update":
            if defect == "swap_stat_update_args":
                events.append(("scmd", unit & 0xFFFFFFFF, sid, unit & 0xFFFFFFFF, stat_val & 0xFFFFFFFF))
            else:
                events.append(("scmd", unit & 0xFFFFFFFF, sid, stat_val & 0xFFFFFFFF, unit & 0xFFFFFFFF))
    return tuple(events)


def fixed_cases():
    return [
        (0x10, 0x1000, 0x2000, 3, 0x1000, 0x77),
        (0x20, 0x1000, 0x2000, 4, 0x9999, 0x88),
        (0x30, 0x5555, 0x6666, 0, 0x5555, 0x1234),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        u = rng.getrandbits(32)
        p = u if rng.random() < 0.5 else rng.getrandbits(32)
        cases.append((
            rng.getrandbits(32),
            u,
            rng.getrandbits(32),
            rng.getrandbits(32),
            p,
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x54DA10)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "player": 0, "stat_val": 0}

    def h_still(e):
        state["events"].append((
            "still",
            e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
            e.arg(0),
            e.arg(1),
        ))
        return 0

    def h_player(e):
        state["events"].append(("player", e.arg(0), e.arg(1)))
        return state["player"]

    def h_stat(e):
        state["events"].append(("stat", e.arg(0), e.arg(1), e.arg(2)))
        return state["stat_val"]

    def h_scmd(e):
        state["events"].append((
            "scmd",
            e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
            e.arg(0),
            e.arg(1),
        ))
        return 0

    machine.hook(UNIT_MODE_SEND_STILL, h_still, 2)
    machine.hook(CLIENT_PLAYER_UNIT, h_player, 2)
    machine.hook(UNIT_STAT_VALUE, h_stat, 3)
    machine.hook(SCMD_STAT_UPDATE, h_scmd, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for ecx_v, unit, game, arg, player, stat_val in cases:
        state["events"].clear()
        state["player"] = player
        state["stat_val"] = stat_val
        machine.call(FUNC, game, arg, ecx=ecx_v, edx=unit, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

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
