# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005176b4 (node_release) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python node_release.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005176b4

FUN_005176b4 is a thiscall helper (ECX the list head S) with one stack argument,
the flag at [ebp+8], and `ret 0x4`. It saves S in ESI, calls FUN_005174e2 once
with ECX still S (that callee removes the front node of the list; its semantics
are characterized elsewhere and are not part of this function), then tests bit 0
of the flag: when set it pushes S and calls FUN_004053f0, which releases the head
through the debug free at FUN_00412650 (tag string 0x6cc824); the caller's own
POP ECX drops the pushed dword. It returns S unchanged in EAX whatever happened;
this function performs no writes of its own beyond the stack pushes.

Both callees are hooked as black boxes: FUN_005174e2 records ECX (nstack 0, the
call site pushes nothing) and FUN_004053f0 records its one pushed dword (nstack
also 0 here because FUN_005176b4 pops it itself after the call). The model is
computed from the inputs alone: which calls happen, with what arguments, and the
returned pointer. Fixed cases cover the flag on both sides of bit 0 (including
0x02, where bit 1 is set but bit 0 is not), and a guard sentinel after the run
proves no stray write lands anywhere near the buffers in play. `--mutation-check`
plants one defect at a time in the model; every mutant must be caught by a fixed
case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5176B4
M32 = 0xFFFFFFFF

GUARD = 32
SENTINEL = b"\xa5" * GUARD


class CaseFailure(Exception):
    pass


class Rig:
    """Hooks FUN_005174e2 and FUN_004053f0; records what they see."""

    def __init__(self, machine):
        self.machine = machine
        self.removals = []        # ecx seen by FUN_005174e2
        self.frees = []           # pushed dwords seen by FUN_004053f0
        machine.hook(0x5174E2, self.remove, 0)
        machine.hook(0x4053F0, self.release, 0)

    def remove(self, machine):
        self.removals.append(machine.mu.reg_read(UC_X86_REG_ECX))
        return 0

    def release(self, machine):
        self.frees.append(machine.arg(0))
        return 0


def simulate(s, flag, mutation=None):
    """Expected (eax, removals, frees) from the inputs alone."""
    eax = s if mutation != "returns_zero" else 0

    removals = []
    if mutation != "removal_skipped":
        if mutation != "removal_only_inside_gate" or (flag & 1):
            removals.append(s)

    frees = []
    gate = flag & 1
    if mutation == "free_gate_inverted":
        gate = not gate
    elif mutation == "free_gate_bit_wrong":
        gate = (flag >> 1) & 1
    if gate:
        arg = s
        if mutation == "wrong_arg_to_free":
            arg = (s + 4) & M32
        frees.append(arg)

    return eax, removals, frees


FIXED_SPECS = [
    # (flag) — the sentinel address S varies per case, flag from the list below
    0x00,          # bit 0 clear: removal only, no free
    0x01,          # bit 0 set: removal then free of S
    0x02,          # bit 1 set but bit 0 clear: still no free (kills a wrong-bit gate)
    0xFF,          # all bits set: one free of S
]


def random_flag(rng):
    return rng.randrange(0, M32)


def run_case(machine, rig, s, flag, mutation=None):
    rig.removals.clear()
    rig.frees.clear()

    guard = machine.alloc(GUARD)
    machine.mu.mem_write(guard, SENTINEL)

    want_eax, want_removals, want_frees = simulate(s, flag, mutation)
    eax = machine.call(ADDR, flag, ecx=s, limit=10_000)

    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
    if esp != want_esp:
        raise CaseFailure(f"stack dirty after return: {esp:#x}, want {want_esp:#x}")
    if eax != want_eax:
        raise CaseFailure(f"EAX = {eax:#x}, want {want_eax:#x}")

    if rig.removals != want_removals:
        raise CaseFailure(f"FUN_005174e2 saw {[hex(x) for x in rig.removals]}, "
                         f"want {[hex(x) for x in want_removals]}")
    if rig.frees != want_frees:
        raise CaseFailure(f"FUN_004053f0 saw {[hex(x) for x in rig.frees]}, "
                         f"want {[hex(x) for x in want_frees]}")

    if bytes(machine.read(guard, GUARD)) != SENTINEL:
        raise CaseFailure("guard sentinel was modified")


MUTATIONS = [
    "removal_skipped",
    "removal_only_inside_gate",
    "free_gate_inverted",
    "free_gate_bit_wrong",
    "wrong_arg_to_free",
    "returns_zero",
]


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
    flags = list(FIXED_SPECS) + [random_flag(rng) for _ in range(n_random)]
    cases = [(0x1000 + 16 * i, flag) for i, flag in enumerate(flags)]

    failures = 0
    for index, (s, flag) in enumerate(cases):
        try:
            run_case(machine, rig, s, flag)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {index} S={s:#x} flag={flag:#x}: FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(cases)} cases failed")
    print(f"{len(cases)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, (s, flag) in enumerate(cases):
                try:
                    run_case(machine, rig, s, flag, mutation=mutation)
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
                print(f"mutant {mutation}: caught by case {caught_at} flag={cases[caught_at][1]:#x}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()