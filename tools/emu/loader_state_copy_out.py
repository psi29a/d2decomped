# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0061b8f0 (loader_state_copy_out) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python loader_state_copy_out.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0061b8f0

FUN_0061b8f0 is a leaf (XrefsTo found nothing, measured 2026-12-05) that copies
four dwords of saved table-loader state out to the caller's four pointers. The
source block sits at 0x96c8b8; its first two slots are written by FUN_0061b920
from a record's +8 and +0x468, and datatbls.md documents this neighbourhood as
per-table loader state. The mapping is deliberately out of order: *ECX takes
+0xb8, *EDX takes +0xbc, the first stack pointer takes +0xc4 and the second
takes +0xc0 (ret 8). The oracle scripts those four globals itself, so the check
runs against values this test chose rather than whatever a boot left there.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x61B8F0

SRC = 0x96C8B8            # four saved dwords; labels name them by their absolute address
SLOT_LABELS = {"+0xb8": 0x0, "+0xbc": 0x4, "+0xc0": 0x8, "+0xc4": 0xC}
SENTINEL_D = 0xDEADBEEF   # an output pointer's value before the call


class CaseFailure(Exception):
    pass


def write_word(machine, addr, value):
    machine.mu.mem_write(addr, (value & 0xFFFFFFFF).to_bytes(4, "little"))


def scenario(machine, patterns):
    """Script the four source dwords and four sentinel output slots.

    patterns is a dict mapping "+0xb8"/"+0xbc"/"+0xc0"/"+0xc4" to a value."""
    for label, delta in SLOT_LABELS.items():
        write_word(machine, SRC + delta, patterns[label])

    outs = [machine.alloc(4) for _ in range(4)]        # ecx, edx, stack1, stack2 in call order
    for slot in outs:
        machine.w32(slot, SENTINEL_D)
    return outs


def check_case(machine, patterns):
    """Call once and compare each output slot against the scripted source."""
    outs = scenario(machine, patterns)
    got_eax = machine.call(ADDR, outs[2], outs[3], ecx=outs[0], edx=outs[1]) & 0xFFFFFFFF

    want = (outs, {outs[0]: patterns["+0xb8"], outs[1]: patterns["+0xbc"],
                  outs[2]: patterns["+0xc4"], outs[3]: patterns["+0xc0"]})
    diffs = []
    for slot, expected in want[1].items():
        got = machine.r32(slot)
        if got != (expected & 0xFFFFFFFF):
            diffs.append(f"slot {got:#x}, model says {expected & 0xFFFFFFFF:#x}")
    # the function only reads its source block: those four dwords must survive untouched
    for label, delta in SLOT_LABELS.items():
        got = machine.r32(SRC + delta)
        if got != (patterns[label] & 0xFFFFFFFF):
            diffs.append(f"source {label} is {got:#x}, model says {patterns[label] & 0xFFFFFFFF:#x}")
    _ = got_eax                                          # return register unused by this path
    if diffs:
        raise CaseFailure("; ".join(diffs))


def random_patterns(rng):
    pats = {}
    for off in ("+0xb8", "+0xbc", "+0xc0", "+0xc4"):
        pats[off] = rng.choice((0, 1, -1, 0x7FFFFFFF, 0x80000000, rng.randrange(-(1 << 31), 1 << 31)))
    return pats


# Fixed scenarios: distinct patterns make every swap visible, then value edges.
FIXED_CASES = [
    {"+0xb8": 0x11111111, "+0xbc": 0x22222222, "+0xc0": 0x33333333, "+0xc4": 0x44444444},
    {"+0xb8": 0,          "+0xbc": 1,          "+0xc0": -1,        "+0xc4": 0x7FFFFFFF},
    {"+0xb8": 0x80000000, "+0xbc": 0,          "+0xc0": 0,         "+0xc4": 0xFFFFFFFF},
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("stack_offsets_swapped", "the two stack pointers take +0xc0 and +0xc4 the other way round"),
    ("second_global_skipped", "*EDX keeps its old value instead of taking +0xbc"),
    ("first_out_from_wrong_slot", "*ECX takes +0xc0 instead of +0xb8"),
]


def mutated_expect(name, patterns):
    """The per-slot expectations a bent model would hold."""
    if name == "stack_offsets_swapped":
        return {2: patterns["+0xc0"], 3: patterns["+0xc4"]}      # slots 2 and 3 are the stack outs
    if name == "second_global_skipped":
        return {1: SENTINEL_D}                                   # slot 1 is *EDX
    return {0: patterns["+0xc0"]}                                # slot 0 is *ECX


def mutated_check(machine, name, patterns):
    """One bent-expectation run; returns a mismatch description or None."""
    outs = scenario(machine, patterns)
    machine.call(ADDR, outs[2], outs[3], ecx=outs[0], edx=outs[1])

    want = mutated_expect(name, patterns)
    diffs = []
    for slot_index, expected in want.items():
        got = machine.r32(outs[slot_index])
        if got != (expected & 0xFFFFFFFF):
            diffs.append(f"slot {slot_index} {got:#x}, bent model says {expected & 0xFFFFFFFF:#x}")
    return None if not diffs else "; ".join(diffs)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261205)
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
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_patterns(rng))

    for case_index, patterns in enumerate(cases):
        try:
            check_case(machine, patterns)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, patterns in enumerate(FIXED_CASES):
            if mutated_check(machine, name, patterns) is not None:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")
    if uncaught:
        raise SystemExit(f"uncaught mutants: {uncaught}")
    print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()