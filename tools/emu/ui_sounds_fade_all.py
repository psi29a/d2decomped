#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00515020: Fade out all active UI sound slots over 200 ms.

    cd tools/emu && .venv/bin/python ui_sounds_fade_all.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00515020
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00515020
SAMPLE_KEY_GET = 0x00515710
SAMPLE_FADE = 0x00515C60
G_SLOTS = 0x008817DC
G_ENABLED = 0x008817FC
NUM_SLOTS = 8
CALL_LIMIT = 20000

CLAIMS = (
    "skip_enabled_guard",
    "stop_at_seven_slots",
    "skip_key_check",
    "wrong_fade_duration",
    "wrong_fade_target_edx",
    "invert_key_check",
)


def model(enabled, slots, keys, defect=None):
    events = []
    if enabled == 0 and defect != "skip_enabled_guard":
        return tuple(events)
    count = 7 if defect == "stop_at_seven_slots" else NUM_SLOTS
    for i in range(count):
        handle = slots[i]
        key_val = keys[i]
        events.append(("key_get", handle))
        if defect == "skip_key_check":
            do_fade = True
        elif defect == "invert_key_check":
            do_fade = key_val == 0
        else:
            do_fade = key_val != 0
        if do_fade:
            dur = 0xC9 if defect == "wrong_fade_duration" else 0xC8
            target = 1 if defect == "wrong_fade_target_edx" else 0
            events.append(("fade", handle, target, dur))
    return tuple(events)


def fixed_cases():
    base_slots = tuple(0x1000 + i for i in range(NUM_SLOTS))
    return [
        (0, base_slots, (1, 1, 1, 1, 1, 1, 1, 1)),
        (1, base_slots, (0, 0, 0, 0, 0, 0, 0, 0)),
        (1, base_slots, (1, 0, 0, 0, 0, 0, 0, 0)),
        (1, base_slots, (0, 0, 0, 0, 0, 0, 0, 1)),
        (1, base_slots, (1, 0, 2, 0, 3, 0, 4, 5)),
        (7, base_slots, (0, 1, 0, 1, 0, 1, 0, 1)),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        enabled = rng.choice((0, 1, 2, rng.getrandbits(32)))
        slots = tuple(rng.getrandbits(32) for _ in range(NUM_SLOTS))
        keys = tuple(rng.choice((0, 0, 1, rng.getrandbits(32))) for _ in range(NUM_SLOTS))
        cases.append((enabled, slots, keys))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x515020)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "keys": (), "idx": 0}

    def on_key_get(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        state["events"].append(("key_get", ecx))
        ret = state["keys"][state["idx"]]
        state["idx"] += 1
        return ret

    def on_fade(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        dur = e.arg(0)
        state["events"].append(("fade", ecx, edx, dur))
        return 0

    machine.hook(SAMPLE_KEY_GET, on_key_get, 0)
    machine.hook(SAMPLE_FADE, on_fade, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for enabled, slots, keys in cases:
        machine.w32(G_ENABLED, enabled)
        for i, h in enumerate(slots):
            machine.w32(G_SLOTS + i * 4, h)
        state["events"].clear()
        state["keys"] = keys
        state["idx"] = 0
        machine.call(FUNC, limit=CALL_LIMIT)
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
