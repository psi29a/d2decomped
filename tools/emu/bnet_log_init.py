# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00518c30 (bnet_log_init) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bnet_log_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00518c30

FUN_00518c30 is a one-shot claim with no stack arguments and a plain `ret`. It
tests bit 0 of the byte at 0x88187c; when that bit is clear it sets it with
`OR dword ptr [0x88187c], 1` (a full dword read-modify-write, so the other bits
of that dword survive), then opens the log through slog_open (FUN_0041fd40) as
slog_open("BnetLog.txt" at 0x6dee48, 0, 0x881878) and hands the .text address
0x6cb430 to FUN_00683824, the CRT registration call other docs describe for
destructors (celcmp.md), dropping that pushed dword itself with ADD ESP, 4. It
always returns the address 0x881878 in EAX; when the bit is already set nothing
runs and it still returns 0x881878.

The only caller is FUN_00518c70 (XrefsTo one entry, measured 2026-12-05), which
duplicates this claim inline and follows the same sequence at 0x518cab..0x518cf1.
Both callees are hooked as black boxes: slog_open with nstack 3 (its own `ret
0xc` pops the three pushes) recording name, second argument and output slot;
FUN_00683824 with nstack 0 because this function pops its pushed dword itself.
The oracle writes a test pattern over the 32-byte window around 0x88187c, plants
an initial flag dword per case, and requires the window plus both call records to
match an independent model computed from that dword alone — including that a
second call in a row leaves everything untouched. `--mutation-check` plants one
defect at a time; every mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x518C30
M32 = 0xFFFFFFFF

WINDOW_BASE = 0x881870           # 32 bytes around the flag and pointer fields
WINDOW_SIZE = 32
FLAG_OFF = 0x0C                  # 0x88187c inside the window
PTR_OFF = 0x08                   # 0x881878
PATTERN = b"\x5a" * WINDOW_SIZE
SENTINEL_PTR = 0x1234ABCD        # planted content of the pointer field
REGISTER_TARGET = 0x6CB430


class CaseFailure(Exception):
    pass


class Rig:
    """Hooks slog_open and FUN_00683824; records what they see."""

    def __init__(self, machine):
        self.machine = machine
        self.slog_calls = []     # (name bytes, second arg, output slot)
        self.registrations = []  # pushed dwords handed to FUN_00683824
        machine.hook(0x41FD40, self.slog_open, 3)
        machine.hook(0x683824, self.register, 0)

    def slog_open(self, machine):
        name = machine.cstr(machine.arg(0))
        self.slog_calls.append((name, machine.arg(1), machine.arg(2)))
        return 0

    def register(self, machine):
        self.registrations.append(machine.arg(0))
        return 0


def simulate(init_dword, runs, mutation=None):
    """Expected (window bytes, slog calls, registrations, eax) from the inputs."""
    flag = init_dword & M32
    calls, regs = [], []
    for _ in range(runs):
        claimed = (flag & 1) != 0
        if mutation == "flag_test_uses_dword":
            claimed = flag != 0
        do_run = not claimed
        if mutation == "claim_does_nothing_calls":
            do_run = False
        if mutation == "skip_path_still_calls":
            do_run = True
        if mutation == "second_call_also_claims" and runs > 1:
            do_run = True
        if do_run:
            flag = (init_dword | 1) & M32 if mutation != "other_bits_cleared" else 1
            second, out = 0, 0x881878
            if mutation == "slog_args_swapped":
                second, out = out, second
            calls.append(("BnetLog.txt", second, out))
            regs.append(REGISTER_TARGET if mutation != "register_target_wrong" else 0xDEAD0000)

    window = bytearray(PATTERN)
    struct.pack_into("<I", window, FLAG_OFF, flag)
    struct.pack_into("<I", window, PTR_OFF, SENTINEL_PTR)
    eax = SENTINEL_PTR if mutation == "returns_global_contents" else 0x881878
    return bytes(window), calls, regs, eax


def run_case(machine, rig, init_dword, twice, mutation=None):
    original = bytes(machine.read(WINDOW_BASE, WINDOW_SIZE))
    machine.mu.mem_write(WINDOW_BASE, PATTERN)
    machine.w32(WINDOW_BASE + PTR_OFF, SENTINEL_PTR)
    machine.w32(WINDOW_BASE + FLAG_OFF, init_dword & M32)

    rig.slog_calls.clear()
    rig.registrations.clear()
    want_window, want_slog, want_regs, want_eax = simulate(
        init_dword, 2 if twice else 1, mutation)

    runs = 2 if twice else 1
    eax = 0
    for _ in range(runs):
        eax = machine.call(ADDR, limit=10_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure("the function did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != want_esp:
            raise CaseFailure(f"stack dirty after return: {esp:#x}, want {want_esp:#x}")

    got_window = bytes(machine.read(WINDOW_BASE, WINDOW_SIZE))
    machine.mu.mem_write(WINDOW_BASE, original)   # restore the live globals

    if eax != want_eax:
        raise CaseFailure(f"EAX = {eax:#x}, want {want_eax:#x}")
    if got_window != want_window:
        where = next((i for i in range(WINDOW_SIZE)
                      if got_window[i] != want_window[i]), -1)
        raise CaseFailure(f"window differs at +{where:#x}: got {got_window.hex()}, "
                         f"want {want_window.hex()}")
    if rig.slog_calls != want_slog:
        raise CaseFailure(f"slog_open saw {rig.slog_calls}, want {want_slog}")
    if rig.registrations != want_regs:
        raise CaseFailure(f"FUN_00683824 saw {[hex(x) for x in rig.registrations]}, "
                         f"want {[hex(x) for x in want_regs]}")


MUTATIONS = [
    "flag_test_uses_dword",
    "other_bits_cleared",
    "skip_path_still_calls",
    "claim_does_nothing_calls",
    "slog_args_swapped",
    "register_target_wrong",
    "returns_global_contents",
    "second_call_also_claims",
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
    fixed = [
        # (initial flag dword, run twice?)
        (0x00000000, True),       # claim then an immediate second call: pure skip
        (0x00000000, False),      # plain claim path
        (0x00000002, False),      # bit 1 set, bit 0 clear: still claims; OR keeps 0x3
        (0x00000001, False),      # already claimed: no writes, no calls at all
        (0xFFFFFFFE, False),      # upper bits all set: the claim leaves 0xffffffff
        (0x80000001, False),      # high bit plus claimed: skip despite the sign
    ]
    n_random = max(0, args.count - len(fixed))
    randoms = []
    for _ in range(n_random):
        init = rng.randrange(0, M32)
        if rng.random() < 0.4:
            init |= 1                  # bias towards the claim path
        else:
            init &= ~1
        randoms.append((init, False))
    specs = fixed + randoms

    failures = 0
    for index, (init, twice) in enumerate(specs):
        try:
            run_case(machine, rig, init, twice)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {index} init={init:#x} twice={twice}: FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(specs)} cases failed")
    print(f"{len(specs)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, (init, twice) in enumerate(specs):
                try:
                    run_case(machine, rig, init, twice, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= len(fixed):
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"mutant {mutation}: caught by case {caught_at} init={specs[caught_at][0]:#x}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()