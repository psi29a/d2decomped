# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00555cd0 (counted_pair_push) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python counted_pair_push.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00555cd0

FUN_00555cd0 is a void push helper with no callers and no pointer references
found (XrefsTo empty plus a byte scan of game.exe for the address, measured
2026-12-05); it sits in the 0x55xxxx event/unit region but its purpose stays
unconfirmed. ECX points at an int counter, EDX at a buffer, and two dwords sit
on the stack (RET with a 0x8 cleanup). When the signed counter is below 0x3ff
it stores the first dword at buf + counter*8 + 4 and the second at
buf + counter*8, then bumps the counter by one.

The guard is signed, so a negative counter writes below the buffer; the oracle
places the counter cell after enough prefix to make those writes observable
instead of treating them as invalid. The span reaches every slot the guard
admits at either stride; it is re-poisoned before every scenario and compared
in full against an independent model once per scenario, which keeps multi-call
scenarios honest about the running counter.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x555CD0

POISON = 0xA5
PREFIX = 16               # bytes before buf_ptr so negative counters stay observable
# Covers every counter the guard admits (below 0x3ff) at the doubled mutant
# stride, so no reachable store falls outside the compared window.
SPAN = PREFIX + 0x403 * 16 + 8
COUNTER_OFF = 4           # where the counter dword sits relative to base
BUF_OFF = PREFIX          # buf_ptr = base + BUF_OFF


class CaseFailure(Exception):
    pass


def guard_passes(counter, mutation):
    """Whether this model world lets a call through the 0x3ff limit."""
    if mutation == "no_guard":
        return True
    if mutation == "guard_signed_flip":
        return 0 <= counter < 0x3FF
    return counter < 0x3FF


def model(counter_initial, pairs, mutation=None):
    """Replay a whole scenario in the model world: returns (counter_after,
    want_span). `mutation` bends the guard, the stride or the increment; the
    real code must not match it."""
    want = bytearray((POISON,) * SPAN)
    cell = counter_initial      # current value of the [ECX] word in the model world
    stride = 16 if mutation == "stride_16" else 8
    for p3, p4 in pairs:
        taken = guard_passes(cell, mutation)
        if taken:
            slot = BUF_OFF + cell * stride
            for off, value in ((slot, p4), (slot + 4, p3)):
                if 0 <= off and off + 4 <= SPAN:
                    want[off:off + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")
            if mutation != "counter_not_incremented":
                # ADD [ECX],1 reads the word back after the stores, so a slot
                # write that landed on the cell feeds into the increment.
                cell = ((p3 if slot <= COUNTER_OFF < slot + 8 else cell) + 1) & 0xFFFFFFFF
    want[COUNTER_OFF:COUNTER_OFF + 4] = (cell & 0xFFFFFFFF).to_bytes(4, "little")
    return cell, want


def compare(machine, env, counter_initial, pairs, mutation):
    """One scenario through the real code, then the model's prediction against
    it."""
    machine.mu.mem_write(env["base"], bytes((POISON,) * SPAN))
    machine.w32(env["base"] + COUNTER_OFF, counter_initial & 0xFFFFFFFF)

    for p3, p4 in pairs:
        machine.call(ADDR, p3, p4, ecx=env["base"] + COUNTER_OFF, edx=env["base"] + BUF_OFF, limit=1_000)

    got_counter = struct_counter(machine, env)
    _, want_span = model(counter_initial, pairs, mutation=mutation)
    want_counter = int.from_bytes(bytes(want_span[COUNTER_OFF:COUNTER_OFF + 4]), "little", signed=True)
    if got_counter != want_counter:
        raise CaseFailure(f"counter after {len(pairs)} call(s): {got_counter:#x}, want {want_counter:#x}")
    got_span = bytes(machine.read(env["base"], SPAN))
    if got_span != bytes(want_span):
        diff = [i for i in range(SPAN) if want_span[i] != got_span[i]]
        raise CaseFailure(f"span differs at offsets {diff[:8]} after calls with " +
                          ",".join(f"{p3:#x},{p4:#x}" for p3, p4 in pairs))


def struct_counter(machine, env):
    return int.from_bytes(machine.read(env["base"] + COUNTER_OFF, 4), "little", signed=True)


FIXED_CASES = [
    # (initial counter, [(p3, p4), ...])
    (0, [(0x11111111, 0x22222222)]),                     # first entry of an empty queue
    (2, [(3, 4), (5, 6)]),                               # two sequential pushes at entries 2 and 3
    (-1, [(0xABCDEF01, 2)]),                             # negative counter writes below the buffer
    (0x3FF, [(9, 8)]),                                   # at the limit: nothing stored, counter unchanged
    (-2, [(0x12345678, 0x9ABCDEF0)]),                    # p3 lands on the counter cell; ADD feeds on p3
]

MUTATIONS = [
    "no_guard",                 # the counter limit dropped entirely
    "guard_signed_flip",        # counter treated as unsigned
    "stride_16",                # entry stride doubled from eight bytes
    "counter_not_incremented",  # the push leaves the counter alone
]


def build_cases(count, seed):
    """Fixed scenarios first, then random counters (clamped so no chained call
    starts from a cell that the previous call clobbered) with one to three
    sequential pairs."""
    rng = random.Random(seed)
    cases = []
    while len(cases) < count:
        if len(cases) < len(FIXED_CASES):
            cases.append(FIXED_CASES[len(cases)])
            continue
        counter = rng.randrange(-1, 0x402)
        pairs = [(rng.randrange(1 << 32), rng.randrange(1 << 32))
                 for _ in range(rng.randint(1, 3))]
        cases.append((counter, pairs))
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    env = {"base": machine.alloc(SPAN)}

    cases = build_cases(args.count, args.seed)

    for case_index, (counter_initial, pairs) in enumerate(cases):
        try:
            compare(machine, env, counter_initial, pairs, None)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")
    if not args.mutation_check:
        return

    uncaught = []
    for mutation in MUTATIONS:
        caught_at = None
        for case_index, (counter_initial, pairs) in enumerate(FIXED_CASES):
            try:
                compare(machine, env, counter_initial, pairs, mutation)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {mutation}: NOT CAUGHT")
            uncaught.append(mutation)
        else:
            print(f"mutant {mutation}: caught by fixed case {caught_at}")
    if uncaught:
        raise SystemExit(f"uncaught mutants: {uncaught}")
    print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()