# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00522530 (bitfield_set_reversed) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bitfield_set_reversed.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00522530

FUN_00522530 is a leaf with no caller in the image (XrefsTo empty, measured
2026-12-05); it may be invoked through stored function pointers. It takes ECX
as the base pointer of four dwords, EDX as an index and one byte value from the
stack, then replaces a 4-bit field: the dword at word 3 - (EDX >> 3) counts
from the far end, so indices walk the table backwards, and within that dword
the field sits at bit (EDX & 7) * 4. The old nibble field is cleared first (0xf
shifted to the field, NOTed and ANDed into the word), then (value & 0xf) is
placed there. The
function ends with RET 0x4; EAX still holds 3 - (EDX >> 3) on exit, which the
disassembly treats as a leftover rather than a return contract.

The oracle gives every word distinct nibble garbage before each case so
read-modify-write semantics and untouched neighbour fields both show up as
mismatches; `--mutation-check` plants one defect in the model at a time and
every mutant must be caught, including by the fixed cases alone. Fixed
fixtures cover both ends of the reversed walk (indices 0 and 31), a mid-table
index whose unscaled shift would diverge, and a value byte above 0xf.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x522530

# Explicit incoming words: different nibble patterns, none equal to a fixture
# value at its target field. Fixed specs (index, value): index 0 lands on the
# far word, 9 exercises an unscaled-shift divergence (shift 1 vs 4), 24 covers
# the value mask with 0xff, 31 the near word with a negative EAX tail.
FIXED_SPECS = [
    (0, 0x5),
    (9, 0xA),
    (24, 0xFF),
    (31, 0xC),
]
INCOMING_WORDS = [0xDEADBEEF, 0xC0FFEE12, 0xABABABAB, 0xFEEDFACE]


class CaseFailure(Exception):
    pass


def expected_words(words, index, value, mutation=None):
    """The four dwords the function must leave behind. `words` is the incoming
    little-endian state so mutants are measured against the same garbage."""
    out = list(words)
    word = (index >> 3) if mutation == "forward_word_order" else 3 - (index >> 3)
    shift = index & 7 if mutation == "nibble_shift_unscaled" else (index & 7) * 4
    nibble = (value & 0xFF) if mutation == "value_mask_8_bit" else value & 0xF
    old = out[word]
    if mutation == "no_clear_before_or":
        new = old | (nibble << shift)
    else:
        # The disassembly builds the clear mask as 0xf shifted to the field.
        new = (old & ~(0xF << shift)) | (nibble << shift)
    out[word] = new & 0xFFFFFFFF
    return out


def run_case(machine, base, words, index, value, mutation=None):
    pattern = struct_pack(words) + b"\x37" * 64     # trailing guard stays mapped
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
    if eax_tail != (3 - (index >> 3)) & 0xFF:
        raise CaseFailure(f"EAX low byte = {eax_tail:#x}, want {(3 - (index >> 3)) & 0xFF:#x}")


def struct_pack(words):
    return b"".join(w.to_bytes(4, "little") for w in words)


MUTATIONS = [
    "forward_word_order",
    "nibble_shift_unscaled",
    "no_clear_before_or",
    "value_mask_8_bit",
]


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

    machine = emu.Emu(str(exe))
    base = machine.alloc(96)            # 16-byte table plus slack, one allocation
    rng = random.Random(args.seed)

    specs = list(FIXED_SPECS) + [
        (rng.randrange(32), rng.randrange(256)) for _ in range(max(0, args.count - len(FIXED_SPECS)))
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