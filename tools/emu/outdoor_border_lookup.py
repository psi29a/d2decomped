# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0067fcd0 (outdoor_border_lookup) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python outdoor_border_lookup.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0067fcd0

FUN_0067fcd0 is a thiscall with the selector index in ECX, one stack dword at
[EBP+8] and an incoming EAX (measured 2026-12-05; XrefsTo found no caller). An
index of 0 returns 0 when bit 8 of EAX is set and 3 otherwise, touching no table.
An index of 7 whose bits 16..19 of EAX are 0x3 also returns 3. Any other case reads
one global table entry at [base + index * 8] and returns its low dword: base is
DAT_006f2684 when the stack dword is 0, DAT_006f2680 otherwise (drulg.md gives these
as the Wild Border {upper, lower} pairs). The oracle scripts distinct sentinels into
both tables and exercises each branch on both sides of every test.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x67FCD0

MASK32 = 0xFFFFFFFF
TBL_LO = 0x6F2680          # base when the stack dword is nonzero
TBL_HI = 0x6F2684          # base when the stack dword is zero


class CaseFailure(Exception):
    pass


def script_tables(machine, lo_vals, hi_vals):
    """Write one distinct sentinel dword per 8-byte entry at indices present in each dict."""
    for i, v in lo_vals.items():
        machine.w32(TBL_LO + i * 8, v & MASK32)
    for i, v in hi_vals.items():
        machine.w32(TBL_HI + i * 8, v & MASK32)


def model(index, eax_in, stack_dword):
    """Independent expectation: index/special cases first, else the low dword of the chosen entry."""
    if index == 0:
        return 0 if (eax_in & 0x100) else 3
    if index == 7 and (eax_in & 0xF0000) == 0x30000:
        return 3
    base = TBL_HI if stack_dword == 0 else TBL_LO
    # the caller of model reads the entry back from the machine, so only the addressing is modelled here
    return ("lookup", base + index * 8)


def check_case(machine, index, eax_in, stack_dword):
    want = model(index, eax_in, stack_dword)
    got = machine.call(ADDR, stack_dword & MASK32, ecx=index & MASK32, regs={"eax": eax_in}) & MASK32
    if isinstance(want, tuple):                         # a table lookup: read the addressed entry back
        want = machine.r32(want[1]) & MASK32
    if got != (want & MASK32):
        raise CaseFailure(f"index {index} eax {eax_in:#x} p2 {stack_dword}: real {got:#x}, model {want & MASK32:#x}")


def mutated_check(machine, index, eax_in, stack_dword, mutant):
    """One bent expectation; returns a note when the real function disagrees (mutant caught)."""
    got = machine.call(ADDR, stack_dword & MASK32, ecx=index & MASK32, regs={"eax": eax_in}) & MASK32
    if mutant == "table_base_swap":                     # the two tables would trade places on param_2
        base = TBL_LO if stack_dword == 0 else TBL_HI
        want = machine.r32(base + index * 8) & MASK32
    elif mutant == "null_bit8_inverted":                # the null branch would return 3 when bit 8 is set
        want = 3 if (eax_in & 0x100) else 0
    elif mutant == "index7_bits_ignored":               # index 7 would always give 3, whatever EAX holds
        want = 3
    else:
        raise ValueError(mutant)
    if got != (want & MASK32):
        return f"index {index} eax {eax_in:#x} p2 {stack_dword}: real {got:#x}, bent says {want & MASK32:#x}"
    return None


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

    idxs = list(range(-3, 8))                           # a contiguous block incl. both special indices and negatives
    lo_vals = {i: (0x1000 + i) & MASK32 for i in idxs}  # distinct per index so base/offset are visible
    hi_vals = {i: (0x9000 + i * 8) & MASK32 for i in idxs}
    hi_vals[7] = 0x4242                                 # entry 7 kept away from the special-case value 3
    script_tables(machine, lo_vals, hi_vals)

    check_case(machine, 0, 0x00000000, 1)               # null branch: bit 8 clear -> 3 (param_2 irrelevant)
    check_case(machine, 0, 0x00000100, 0)               # null branch: bit 8 set -> 0
    check_case(machine, 0, 0x00000101, 1)               # low bits ignored; only bit 8 matters
    check_case(machine, 7, 0x00030000, 1)               # index 7 with the matching high bits -> 3
    check_case(machine, 7, 0x00020000, 1)               # near-miss high bits -> table entry 7
    for i in idxs:                                      # every other index reads the low dword of its entry
        if i in (0, 7):
            continue
        for p2 in (0, 1, 5):                            # nonzero picks DAT_006f2680; zero picks DAT_006f2684
            check_case(machine, i, 0x12345678, p2)

    rng = random.Random(args.seed)                      # random selector/EAX/param_2 with sentinels in place
    for _ in range(args.count):
        index = rng.choice(idxs + [rng.randrange(0, 8)])
        eax_in = rng.getrandbits(32)
        stack_dword = rng.choice([0, 1, rng.randrange(1 << 32)])
        check_case(machine, index, eax_in, stack_dword)
    print("all scenarios ok")

    if args.mutation_check:
        script_tables(machine, lo_vals, hi_vals)        # re-script for the mutants (same sentinels)
        cases = [                                        # each mutant needs a case its bend shows up in
            ("table_base_swap", 5, 0x0, 1),              # p2 nonzero: real uses TBL_LO, bent uses TBL_HI
            ("null_bit8_inverted", 0, 0x00000100, 1),    # bit 8 set: real returns 0, bent says 3
            ("index7_bits_ignored", 7, 0x00020000, 1),   # high bits differ: real returns entry 7 (0x4242), bent says 3
        ]
        for name, index, eax_in, stack_dword in cases:
            note = mutated_check(machine, index, eax_in, stack_dword, name)
            if not note:
                raise CaseFailure(f"mutant {name} was not caught")
            print(f"mutant {name}: caught — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()