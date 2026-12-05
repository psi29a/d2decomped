# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005225a0 (bitflag_set_reversed) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bitflag_set_reversed.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005225a0

FUN_005225a0 is a leaf with no caller in the image (XrefsTo empty, measured
2026-12-05), twin in shape to FUN_00522530 but one bit wide: ECX is the base
pointer of four dwords, EDX an index, and one byte from the stack. It replaces
the single flag at word 3 - (EDX >> 5), bit (EDX & 31): the old bit is cleared
first (a mask built as 1 shifted there, NOTed and ANDed into the word), then
(value & 1) is placed in. RET 0x4; EAX still holds 3 - (EDX >> 5), a leftover
rather than a return contract.

The oracle patterns the words with distinct bits so a wrong word index alone
changes the result; `--mutation-check` plants one defect in the model at a time
and every mutant must be caught, including by the fixed cases alone. Fixed
fixtures are searched at startup (T117 lesson: degenerate states prove nothing)
until each separates its mutant class, plus boundary specs for both ends of the
reversed walk.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5225A0

INCOMING_WORDS = [0xA5A5A5A5, 0x12345678, 0xC0FFEEED, 0xFFAA55CC]

MUTATIONS = [
    "forward_word_order",
    "bit_shift_plus_one",
    "mask_too_wide",
    "no_clear_before_or",
    "value_mask_not_applied",
]


class CaseFailure(Exception):
    pass


def expected_words(words, index, value, mutation=None):
    """The four dwords the function must leave behind. `words` is the incoming
    little-endian state so mutants are measured against the same garbage."""
    out = list(words)
    word = (index >> 5) if mutation == "forward_word_order" else 3 - (index >> 5)
    shift = index & 31
    if mutation == "bit_shift_plus_one":
        shift = (shift + 1) & 31
    nibble = value & 0xFF if mutation == "value_mask_not_applied" else value & 1
    old = out[word]
    if mutation == "mask_too_wide":
        new = (old & ~(0xFF << shift)) | (nibble << shift)
    elif mutation == "no_clear_before_or":
        new = old | (nibble << shift)
    else:
        new = (old & ~(1 << shift)) | (nibble << shift)
    out[word] = new & 0xFFFFFFFF
    return out


def run_case(machine, base, words, index, value, mutation=None):
    pattern = b"".join(w.to_bytes(4, "little") for w in words) + b"\x37" * 64
    machine.mu.mem_write(base, pattern)

    eax = machine.call(ADDR, value, ecx=base, edx=index, limit=10_000)

    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
    if esp != want_esp:
        raise CaseFailure(f"stack dirty after return: {esp:#x}, want {want_esp:#x}")

    got_words = [int.from_bytes(machine.read(base + 4 * w, 4), "little") for w in range(4)]
    want_words = expected_words(words, index, value, mutation)
    if got_words != want_words:
        raise CaseFailure(f"words differ: {[hex(w) for w in got_words]} vs {[hex(w) for w in want_words]}")

    eax_tail = eax & 0xFF
    if eax_tail != (3 - (index >> 5)) & 0xFF:
        raise CaseFailure(f"EAX low byte = {eax_tail:#x}, want {(3 - (index >> 5)) & 0xFF:#x}")


def search_fixtures(rng):
    """Pick fixed specs so every mutant diverges from the real code inside the
    fixed block, then append boundary fixtures for both walk ends."""
    def real(index, value):
        return expected_words(INCOMING_WORDS, index, value)

    specs = []
    seen = set()
    for mutation in MUTATIONS:
        found = None
        for _ in range(20000):
            cand = (rng.randrange(96), rng.randrange(256))
            if cand not in seen and expected_words(INCOMING_WORDS, *cand, mutation=mutation) != real(*cand):
                found = cand
                break
        if found is None:
            raise SystemExit(f"no fixture separates {mutation}")
        specs.append(found)
        seen.add(found)
    for cand in ((0, 1), (95, 1)):
        if cand not in seen:
            specs.append(cand)
            seen.add(cand)
    return specs


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rng = random.Random(args.seed)
    fixed = search_fixtures(rng)
    if len(fixed) > args.count:
        raise SystemExit("--count smaller than the fixed fixture count")

    machine = emu.Emu(str(exe))
    base = machine.alloc(96)            # 16-byte table plus slack, one allocation

    specs = list(fixed) + [
        (rng.randrange(96), rng.randrange(256)) for _ in range(args.count - len(fixed))
    ]

    failures = 0
    for case_index, (index, value) in enumerate(specs):
        try:
            run_case(machine, base, INCOMING_WORDS, index, value)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {case_index} (index={index}, value={value:#x}): FAIL: {e}")
            break
    if failures:
        raise SystemExit(f"{failures} case(s) failed")
    print(f"{len(specs)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for case_index, (index, value) in enumerate(specs):
                try:
                    run_case(machine, base, INCOMING_WORDS, index, value, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = case_index
                    break
            if caught_at is None:
                print(f"mutant {mutation}: NOT CAUGHT")
                uncaught.append(mutation)
            else:
                print(f"mutant {mutation}: caught by case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()