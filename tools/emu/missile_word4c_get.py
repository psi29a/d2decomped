# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0064a670 (missile_word4c_get) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python missile_word4c_get.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0064a670

FUN_0064a670 is a leaf (XrefsTo found nothing, measured 2026-12-05) and the
unclamped reader of the field that d2d_missile_set_4c writes clamped at +0x4c
of the same record. One stack pointer (ret 4): null or a first dword other than
3 gives 0; otherwise the word at +0x4c, sign-extended through MOVSX. The two
guards are the only branches. The oracle covers both guard sides, the sign and
clamp edges of the word (±32768, ±1, zero) plus random values, and checks that
the record body is left untouched on every path.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x64A670

MASK32 = 0xFFFFFFFF
REC_SIZE = 0x60                # room around +0x4c that must stay untouched
GUARD_FILL = 0xC3


class CaseFailure(Exception):
    pass


def extend_word(value):
    """What MOVSX of a 16-bit word produces."""
    w = value & 0xFFFF
    return (w - 0x10000 if w >= 0x8000 else w) & MASK32


PAD = 16                             # canary padding on both sides of the record


def scenario_record(machine, type_value):
    """A canary-filled record with the given first dword; returns its base.

    The allocation is PAD bytes larger on each side so the guard window below
    stays inside mapped memory even when alloc() lands at a page edge."""
    block = machine.alloc(REC_SIZE + 2 * PAD)
    machine.mu.mem_write(block, bytes((GUARD_FILL & 0xFF,) * (REC_SIZE + 2 * PAD)))
    base = block + PAD
    machine.w32(base, type_value & MASK32)
    return base


def guard_window(base):
    return base - PAD, REC_SIZE + 2 * PAD


def check_call(machine, p, want):
    got = machine.call(ADDR, p) & MASK32
    if got != (want & MASK32):
        raise CaseFailure(f"returned {got:#x}, model says {want & MASK32:#x}")


def check_guard_case(machine, type_value):
    base = scenario_record(machine, type_value)
    machine.mu.mem_write(base + 0x4C, (0x1234).to_bytes(2, "little"))   # a value that must stay unread as nonzero
    start, span = guard_window(base)
    guard_before = bytes(machine.read(start, span))
    check_call(machine, base, 0)                                        # before the call: model says 0
    if bytes(machine.read(start, span)) != guard_before:
        raise CaseFailure(f"type {type_value}: the record was modified")


def check_word_case(machine, word):
    base = scenario_record(machine, 3)
    machine.mu.mem_write(base + 0x4C, (word & 0xFFFF).to_bytes(2, "little"))
    start, span = guard_window(base)
    guard_before = bytes(machine.read(start, span))
    want = extend_word(word)                      # before the call, from inputs only
    check_call(machine, base, want)
    if bytes(machine.read(start, span)) != guard_before:
        raise CaseFailure(f"word {word:#06x}: the record was modified")


def mutated_check(machine, name, word):
    """One bent-expectation run against the real function; mismatch or None."""
    if name == "type_guard_ignored":
        base = scenario_record(machine, 4)        # wrong type: the real code returns 0
        machine.mu.mem_write(base + 0x4C, (word & 0xFFFF).to_bytes(2, "little"))
        want = extend_word(word)                  # a bent model would still read the word
    else:
        base = scenario_record(machine, 3)
        if name == "offset_bent_to_4a":           # +0x4a instead of +0x4c
            machine.mu.mem_write(base + 0x4A, (((word ^ 0x1234) & 0xFFFF).to_bytes(2, "little")))
            machine.mu.mem_write(base + 0x4C, (word & 0xFFFF).to_bytes(2, "little"))
            want = extend_word((word ^ 0x1234) & 0xFFFF)
        elif name == "zero_extend_word":
            machine.mu.mem_write(base + 0x4C, (word & 0xFFFF).to_bytes(2, "little"))
            want = word & 0xFFFF
        else:
            raise ValueError(name)
    got = machine.call(ADDR, base) & MASK32
    return None if got == (want & MASK32) else f"returned {got:#x}, bent model says {want & MASK32:#x}"


# Fixed scenarios: null pointer, three wrong-type records, and the word edges
# that separate sign extension from zero extension.
FIXED_WORDS = [0x0000, 0x0001, 0xFFFF, 0x7FFF, 0x8000, 0x4000, 0xC000]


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

    check_call(machine, 0, 0)                     # null pointer guard
    for type_value in (0, 1, 2, 4, 0xFFFFFFFF):   # wrong-type guards
        check_guard_case(machine, type_value)
    print("guards ok")

    cases = list(FIXED_WORDS)
    while len(cases) < args.count:
        cases.append(rng.randrange(0, 0x10000))
    for word in cases:
        check_word_case(machine, word)
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    mut_words = [0x8000, 0xFFFF, 0x7FFF] + list(range(0x100))[:3]
    for name in ("zero_extend_word", "type_guard_ignored", "offset_bent_to_4a"):
        caught_at = None
        for word in mut_words:
            if mutated_check(machine, name, word) is not None:
                caught_at = word
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught at word {caught_at:#06x}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()