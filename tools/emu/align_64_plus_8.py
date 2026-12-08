# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00523020 (align_64_plus_8) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python align_64_plus_8.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00523020

FUN_00523020 is a thiscall with no stack argument and a plain `ret`. When ECX
is zero it first runs a diagnostic block — FUN_00408090 (a caller-address check,
unnamed in names.tsv; cited by address) with 0xf2 pushed, then FUN_00408a60 with
the result and the empty string at 0x6cc837, ADD ESP clears the three dwords,
then a -1 goes into FUN_00681e09 (also unnamed; cited by address) — and then
continues. It rounds ECX up to the next multiple of 64 when the low six bits are
not already zero, leaves it unchanged otherwise, and returns that value plus 8.

The only caller is FUN_00523060 at 0x5230b9 (XrefsTo one entry, measured
2026-12-05); it compares the result against a size field at [EBP+0x8] and runs
the same diagnostic style with codes 0x105/0x106/0x108 when inputs are zero or
mismatched, so this function acts as the capacity computation of a validation
path.

The oracle hooks the three diagnostic callees with the nstacks taken from the
call site's cleanups (the first two 0 because ADD ESP clears them there, the
last 1 so the -1 is consumed), records their arguments, and checks EIP, ESP and
EAX against an independent model. `--mutation-check` plants one defect per run;
every mutant must be caught by a fixed case. Fixed fixtures cover the zero
input, each side of an aligned value, values whose rounding crosses a multiple
of 64, and two inside a 64-byte block.
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x523020

M32 = 0xFFFFFFFF
ASSERT_ARG = 0xF2
EMPTY_STRING = 0x6CC837     # a single NUL byte, followed by "Diablo 2.EXE"
FATAL_RETURN = 0xF00DBEEF   # what the FUN_00681e09 hook hands back
ALIGN_MASK = 0x3F           # AND EAX,0x3f — the low six bits
ROUND_TO = 0x40             # SUB EDX, 0x40 - remainder; the multiple itself
END_ADD = 8                 # LEA EAX,[ECX+8]


class CaseFailure(Exception):
    pass


class Rig:
    """Hooks the diagnostic callees; records their arguments."""

    def __init__(self, machine):
        self.calls = []
        machine.hook(0x408090, self.assert_address, 0)
        machine.hook(0x408A60, self.report, 0)
        machine.hook(0x681E09, self.fatal, 1)

    def assert_address(self, machine):
        self.calls.append(("assert", machine.arg(0)))
        return 0xCAFEBABE

    def report(self, machine):
        self.calls.append(("report", machine.arg(0), machine.arg(1), machine.arg(2)))
        return 0

    def fatal(self, machine):
        self.calls.append(("fatal", machine.arg(0)))
        return FATAL_RETURN


def simulate(ecx, mutation=None):
    """Expected (eax, call records) from the input alone."""
    remainder = ecx & (0x1F if mutation == "mask_width_wrong" else ALIGN_MASK)

    if remainder:
        rounded = (ecx + ROUND_TO - remainder) & M32
        if mutation == "round_down_instead_of_up":
            rounded = (ecx - remainder) & M32
    else:
        if mutation == "skip_condition_inverted":
            rounded = (ecx + ROUND_TO) & M32     # model adds although already aligned
        else:
            rounded = ecx

    if mutation == "end_addition_removed":
        eax = rounded
    else:
        eax = (rounded + END_ADD) & M32

    calls = []
    if ecx == 0 and mutation != "diagnostic_expected_never":
        calls.append(("assert", ASSERT_ARG))
        report_args = (EMPTY_STRING, 0xCAFEBABE, ASSERT_ARG)
        if mutation == "report_arg_wrong":
            report_args = (0, EMPTY_STRING, ASSERT_ARG)
        calls.append(("report", *report_args))
        calls.append(("fatal", (-1) & M32))

    return eax, calls


def run_case(machine, rig, ecx, mutation=None):
    rig.calls.clear()
    want_eax, want_calls = simulate(ecx, mutation)

    eax = machine.call(ADDR, ecx=ecx, limit=10_000)

    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
    if esp != want_esp:
        raise CaseFailure(f"stack dirty after return: {esp:#x}, want {want_esp:#x}")
    if eax != want_eax:
        raise CaseFailure(f"EAX = {eax:#x}, want {want_eax:#x}")
    if rig.calls != want_calls:
        raise CaseFailure(f"diagnostic calls {rig.calls}, want {want_calls}")


MUTATIONS = [
    "diagnostic_expected_never",
    "round_down_instead_of_up",
    "end_addition_removed",
    "mask_width_wrong",
    "report_arg_wrong",
    "skip_condition_inverted",
]

FIXED_SPECS = [
    0,        # diagnostic path, returns 8
    1,        # rounds up to 64, returns 72
    32,       # inside the first block; mask_width_wrong diverges here
    63,       # one below an aligned value
    64,       # already aligned; skip_condition_inverted diverges here
    96,       # mid-block rounder-up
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
    rig = Rig(machine)

    failures = 0
    for case_index, ecx in enumerate(FIXED_SPECS):
        try:
            run_case(machine, rig, ecx)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {case_index} (ecx={ecx}): FAIL: {e}")
            break
    if failures:
        raise SystemExit(f"{failures} case(s) failed")

    repeats = max(0, args.count // len(FIXED_SPECS) - 1)
    for _ in range(repeats):
        for ecx in FIXED_SPECS:
            run_case(machine, rig, ecx)

    print(f"{(repeats + 1) * len(FIXED_SPECS)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for case_index, ecx in enumerate(FIXED_SPECS):
                try:
                    run_case(machine, rig, ecx, mutation=mutation)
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