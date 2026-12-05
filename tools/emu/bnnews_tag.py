# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0051d260 (bnnews_tag) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bnnews_tag.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0051d260

FUN_0051d260 is a thiscall with no stack arguments and a plain `ret`. When the
global at 0x881c24 is nonzero it runs a diagnostic block first: assert_caller_address
(FUN_00408090) called with 0x2f pushed, then FUN_00408a60 with that result and an
empty string at 0x6cc837 pushed on top, then ADD ESP,0xc clearing the three dwords;
finally it pushes -1 and calls FUN_00681e09, a thunk into FUN_00681d27 — what the
game does after that handoff is outside this item. Whether or not the block ran,
it stores a tag pointer at [0x72ff80]: "BNNews-D2DV" (0x6df210) when ECX is
nonzero, "BNNews-D2XP" (0x6df21c) otherwise. The function itself never sets EAX on
the closed-gate path; on the open path EAX holds whatever FUN_00681e09 returned.

The only caller is FUN_0051c3e0 at 0x51c3f2 (XrefsTo one entry, measured
2026-12-05), which passes ECX = ([ebp+0x10] & 1). The three diagnostic callees are
hooked as black boxes: the first two with nstack 0 because the call site clears all
three dwords itself with ADD ESP, and FUN_00681e09 with nstack 1 so the -1 it is
handed is consumed and this function returns cleanly. The model computes the tag
pointer, EAX and the exact call records from (gate value, ECX) alone. Fixed cases
cover the gate on both sides, ECX zero vs nonzero and a high-bit variant;
`--mutation-check` plants one defect at a time and every mutant must be caught by
a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x51D260
M32 = 0xFFFFFFFF

GATE = 0x881C24            # the diagnostic gate global
TAG_GLOBAL = 0x72FF80      # where the tag pointer lands
TAG_D2DV = 0x6DF210        # "BNNews-D2DV"
TAG_D2XP = 0x6DF21C        # "BNNews-D2XP"
EMPTY_STRING = 0x6CC837    # a single NUL byte, followed by "Diablo 2.EXE"
ASSERT_ARG = 0x2F
FATAL_RETURN = 0xF00DBEEF  # what the FUN_00681e09 hook hands back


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


def simulate(gate_value, ecx, mutation=None):
    """Expected (tag, eax, call records) from the inputs alone."""
    open_gate = gate_value != 0
    if mutation == "gate_check_inverted":
        open_gate = not open_gate

    tag = TAG_D2DV if ecx != 0 else TAG_D2XP
    if mutation == "tags_swapped":
        tag = TAG_D2XP if ecx != 0 else TAG_D2DV
    elif mutation == "always_d2dv":
        tag = TAG_D2DV

    eax = FATAL_RETURN if open_gate else 0
    if mutation == "fatal_return_ignored":
        eax = 0

    calls = []
    if open_gate:
        calls.append(("assert", ASSERT_ARG))
        report_args = (EMPTY_STRING, 0xCAFEBABE, ASSERT_ARG)
        if mutation == "report_args_wrong":
            report_args = (0, EMPTY_STRING, ASSERT_ARG)
        calls.append(("report", *report_args))
        calls.append(("fatal", (-1) & M32))

    return tag, eax, calls


def run_case(machine, rig, gate_value, ecx, mutation=None):
    orig_gate = machine.r32(GATE)
    orig_tag = machine.r32(TAG_GLOBAL)
    machine.w32(GATE, gate_value & M32)
    machine.w32(TAG_GLOBAL, 0xDEADBEEF)   # must be replaced by the tag pointer

    rig.calls.clear()
    want_tag, want_eax, want_calls = simulate(gate_value, ecx, mutation)

    eax = machine.call(ADDR, ecx=ecx, limit=10_000)

    try:
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure("the function did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != want_esp:
            raise CaseFailure(f"stack dirty after return: {esp:#x}, want {want_esp:#x}")

        got_tag = machine.r32(TAG_GLOBAL)
        if got_tag != want_tag:
            raise CaseFailure(f"[0x72ff80] = {got_tag:#x}, want {want_tag:#x}")
        if eax != want_eax:
            raise CaseFailure(f"EAX = {eax:#x}, want {want_eax:#x}")
        if rig.calls != want_calls:
            raise CaseFailure(f"diagnostic calls {rig.calls}, want {want_calls}")
    finally:
        machine.w32(GATE, orig_gate)
        machine.w32(TAG_GLOBAL, orig_tag)


MUTATIONS = [
    "tags_swapped",
    "always_d2dv",
    "gate_check_inverted",
    "fatal_return_ignored",
    "report_args_wrong",
]

FIXED_SPECS = [
    # (gate value, ecx)
    (0, 0),                 # gate closed, ECX clear: tag D2XP, no calls, EAX untouched
    (0, 1),                 # gate closed, ECX set: tag D2DV
    (1, 0),                 # gate open: full block, EAX = the fatal hook's return
    (1, 1),                 # gate open with ECX set: tag D2DV
    (0xFFFFFFFF, 0),        # all-ones gate still opens it
    (0x80000000, 1),        # high-bit gate with ECX set
]


def random_spec(rng):
    return (rng.randrange(0, M32), rng.choice([0, 1, rng.randrange(0, M32)]))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    rng = random.Random(args.seed)
    n_random = max(0, args.count - len(FIXED_SPECS))
    specs = list(FIXED_SPECS) + [random_spec(rng) for _ in range(n_random)]

    failures = 0
    for index, (gate_value, ecx) in enumerate(specs):
        try:
            run_case(machine, rig, gate_value, ecx)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {index} gate={gate_value:#x} ecx={ecx:#x}: FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(specs)} cases failed")
    print(f"{len(specs)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, (gate_value, ecx) in enumerate(specs):
                try:
                    run_case(machine, rig, gate_value, ecx, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= len(FIXED_SPECS):
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"mutant {mutation}: caught by case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()