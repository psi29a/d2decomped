# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00524280 (md5_state_init) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python md5_state_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00524280

FUN_00524280 is a thiscall with no stack argument and a plain `ret` that leaves
EAX holding the computed base. It takes an index in ECX with no bounds check,
computes 0x882760 + ECX * 92, and writes seven dwords there: the four standard
MD5 initial values (0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476), the extra
constant 0xc3d2e1f0 at +0x10, and three zero words from +0x14 through +0x18 —
the shape of a hash context with its tail fields cleared.

The callers are both in FUN_00522c30 at 0x522cf6 and 0x522ddd (XrefsTo two
entries, measured 2026-12-05); that function has no name of its own in names.tsv
and is cited by address.

The oracle pre-fills a window covering the computed entry with a distinct
pattern, restores it after every case, and compares all window bytes plus EAX
against an independent model. `--mutation-check` plants one defect in the model
per run; every mutant must be caught by a fixed case. Fixed fixtures use small
indices so the window stays inside comfortably mapped memory; larger indices
were not probed because the function performs no bounds check itself.
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x524280

BASE = 0x882760             # table base
STRIDE = 92                 # IMUL EAX,ECX,0x5c
CONSTANTS = (0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476, 0xC3D2E1F0, 0x00000000, 0x00000000)
WINDOW_N = 32               # covers the 28-byte context plus visible neighbours
FILL = bytes((0x5A + i % 7) for i in range(WINDOW_N))   # shared by run_case and simulate

FIXED_SPECS = [0, 1, 3]


class CaseFailure(Exception):
    pass


def simulate(index, mutation=None):
    """Return (eax, expected window bytes). The window is indexed from the real
    entry; mutants move or reshape what the model believes gets written."""
    if mutation == "stride_wrong":
        return (BASE + index * 91) & 0xFFFFFFFF, FILL      # model writes nowhere near the real entry
    if mutation == "base_off_by_one":
        return ((BASE + index * STRIDE) + 1) & 0xFFFFFFFF, FILL

    constants = list(CONSTANTS)
    if mutation == "iv_order_swapped":
        constants[1], constants[2] = constants[2], constants[1]
    elif mutation == "extra_constant_wrong":
        constants[4] = 0xC3D2E1F1
    elif mutation == "length_words_not_zeroed":
        constants = constants[:4] + constants[4:5] + [None, None, None]  # the tail stays untouched

    window = bytearray(FILL)
    for i, value in enumerate(constants):
        if value is not None:
            window[4 * i:4 * i + 4] = value.to_bytes(4, "little")

    return (BASE + index * STRIDE) & 0xFFFFFFFF, bytes(window)


def run_case(machine, index, mutation=None):
    entry = BASE + index * STRIDE

    saved = machine.read(entry, WINDOW_N)
    machine.mu.mem_write(entry, FILL)

    try:
        eax = machine.call(ADDR, ecx=index, limit=10_000)

        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure("the function did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != want_esp:
            raise CaseFailure(f"stack dirty after return: {esp:#x}, want {want_esp:#x}")

        got = machine.read(entry, WINDOW_N)
        want_eax, want_window = simulate(index, mutation=mutation)
        if got != want_window:
            diffs = [i for i in range(len(want_window)) if got[i] != want_window[i]]
            raise CaseFailure(f"window differs at {diffs[:8]} of {len(diffs)} bytes")
        if eax != want_eax:
            raise CaseFailure(f"EAX = {eax:#x}, want {want_eax:#x}")
    finally:
        machine.mu.mem_write(entry, saved)


MUTATIONS = [
    "stride_wrong",
    "base_off_by_one",
    "iv_order_swapped",
    "extra_constant_wrong",
    "length_words_not_zeroed",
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

    failures = 0
    for case_index, index in enumerate(FIXED_SPECS):
        try:
            run_case(machine, index)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {case_index} (index={index}): FAIL: {e}")
            break
    if failures:
        raise SystemExit(f"{failures} case(s) failed")

    repeats = max(0, args.count // len(FIXED_SPECS) - 1)
    for _ in range(repeats):
        for index in FIXED_SPECS:
            run_case(machine, index)

    print(f"{(repeats + 1) * len(FIXED_SPECS)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for case_index, index in enumerate(FIXED_SPECS):
                try:
                    run_case(machine, index, mutation=mutation)
                except (CaseFailure, RuntimeError):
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