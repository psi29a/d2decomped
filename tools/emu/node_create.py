# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00517669 (node_create) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python node_create.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00517669

FUN_00517669 is a thiscall factory (ECX the container L) taking three stack
arguments a1 = [ebp+8], a2 = [ebp+c] and a3 = [ebp+10]; it returns the new node
pointer in EAX with `ret 0xc`. It calls storm_mem_alloc (FUN_00413020) once as
storm_mem_alloc(a2 + 0xc, ".?AUTMESSAGESOURCE@@" at 0x72f9fc, -2, a3 | 8); when
that returns nonzero it zeroes the two dwords at [node] and [node+4] whatever a1
is. When the allocation returns zero nothing is written anywhere and ESI stays 0;
the node argument passed on to the insert is then 0. The insert through
FUN_0051755c happens only when a1 != 0, with ECX still L and the stack pushes
node, a1 and 0 in that order (node ends up lowest, so it reads as [esp+4]). The
result of FUN_0051755c is discarded; EAX is the node pointer or 0 either way.

The only caller is FUN_005177b2 (XrefsTo one entry, measured 2026-12-05), which
passes a1 = 1, a2 = 0, a3 = 0 with ECX = the static object at 0x72fa14 and then
stores its own pointer at [node+8]. FUN_0051755c has no entry in names.tsv, so
it is cited by address; its list semantics are not explained here, and this oracle
hooks it as a black box that records its three arguments and returns junk, which
proves the factory ignores whatever comes back.

The model below is computed from the case inputs alone (a1, a2, a3, whether the
scripted allocation succeeds and which buffer the rig hands out); it never reads
the hook log. Fixed cases cover both sides of every branch: allocation success
and failure, a1 zero and nonzero (including 0xffffffff), the flags OR with a3
zero, set and all-ones, and the size arithmetic including the wraparound to 0
that a2 = 0xfffffff4 produces. `--mutation-check` plants one defect at a time in
the model; every mutant must be caught by a fixed case so a single defective run
is distinguishable from a clean one.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x517669
M32 = 0xFFFFFFFF

BLOCK = 32                        # bytes the rig hands out as one node buffer
GUARD = 32                        # sentinel block after each node buffer
PATTERN = b"\xc3" * BLOCK         # what an untouched buffer must look like
SENTINEL = b"\x7e" * GUARD
TYPEINFO = 0x72F9FC               # the ".?AUTMESSAGESOURCE@@" string passed as file
JUNK = 0xDEADBEEF                 # what the FUN_0051755c hook returns


class CaseFailure(Exception):
    pass


class Rig:
    """Hooks storm_mem_alloc and FUN_0051755c; records everything they see."""

    def __init__(self, machine):
        self.machine = machine
        self.alloc_calls = []     # (size, file ptr, line, flags) as pushed
        self.insert_calls = []    # (node, a1, third, ecx)
        self.node_ptr = None      # buffer the next allocation must return, or None for failure
        machine.hook(0x413020, self.allocate, 4)
        machine.hook(0x51755c, self.insert, 3)

    def allocate(self, machine):
        size = machine.arg(0)
        file_ptr = machine.arg(1)
        line = machine.arg(2)
        flags = machine.arg(3)
        self.alloc_calls.append((size, file_ptr, line, flags))
        return self.node_ptr or 0

    def insert(self, machine):
        node = machine.arg(0)
        a1 = machine.arg(1)
        third = machine.arg(2)
        ecx = machine.mu.reg_read(UC_X86_REG_ECX)
        self.insert_calls.append((node, a1, third, ecx))
        return JUNK


def simulate(a1, a2, a3, alloc_ok, node_ptr, mutation=None):
    """Expected outcome from the inputs alone.

    Returns (eax, expected block bytes, expected alloc tuple, expected insert list).
    """
    size = (a2 + 0xC) & M32 if mutation != "add_c_dropped" else a2 & M32
    flags = (a3 | 8) & M32 if mutation != "or_flag_dropped" else a3 & M32
    alloc_call = (size, TYPEINFO, (-2) & M32, flags)

    # On success the factory zeroes both dwords; on failure nothing is written.
    node = node_ptr if alloc_ok else 0
    block = b"\x00\x00\x00\x00\x00\x00\x00\x00" + PATTERN[8:] if alloc_ok else PATTERN
    if mutation == "zero_head_dropped":           # model forgets the first zeroed dword
        block = PATTERN[:4] + block[4:]
    elif mutation == "zero_next_dropped":         # model forgets the second one
        block = block[:4] + PATTERN[4:]

    insert_called = a1 != 0 or mutation == "insert_gate_off"
    if not alloc_ok and mutation == "skip_insert_on_alloc_fail":
        insert_called = False
    want_insert = [(node, a1, 0)] if insert_called else []

    eax = node_ptr if alloc_ok else 0
    if mutation == "returns_zero_on_success" and alloc_ok:
        eax = 0
    if want_insert and mutation == "propagates_insert_result":
        eax = JUNK

    return eax, block, alloc_call, want_insert


def check_block(machine, ptr, want):
    got = bytes(machine.read(ptr, BLOCK))
    if got != want:
        where = next((i for i in range(BLOCK) if got[i] != want[i]), -1)
        raise CaseFailure(f"node buffer differs at byte {where}: got {got.hex()}, want {want.hex()}")


FIXED_SPECS = [
    # (a1, a2, a3, alloc_ok)
    (1, 0x0, 0x00, True),          # the real caller's arguments: zeroing + insert with a1 = 1
    (0, 0x24, 0x07, True),         # gate closed; flags must come out 0x0f from the OR
    (1, 0xA, 0x1F, False),         # failure still inserts, with node = 0 on the stack
    (0, 0xFFFFFFF4, 0x08, True),   # size wraps to exactly 0; gate closed
    (0xFFFFFFFF, 0x10, 0x0, True), # a1 huge but nonzero: insert happens
    (0, 0x0, 0xFFFFFFFF, False),   # total silence expected: no writes, no insert
]


def random_spec(rng):
    a2 = rng.choice([rng.randrange(0, 0x1000), M32 - rng.randrange(0, 16)])
    return (
        rng.choice([0, 1, rng.randrange(0, M32)]),
        a2,
        rng.randrange(0, M32),
        rng.random() < 0.75,          # the success path dominates random cases
    )


def run_case(machine, rig, spec, mutation=None):
    a1, a2, a3, alloc_ok = spec
    rig.alloc_calls.clear()
    rig.insert_calls.clear()

    node_buf = machine.alloc(BLOCK)
    machine.mu.mem_write(node_buf, PATTERN)
    guard_buf = machine.alloc(GUARD)
    machine.mu.mem_write(guard_buf, SENTINEL)

    rig.node_ptr = node_buf if alloc_ok else None
    want_eax, want_block, want_alloc, want_insert = simulate(
        a1, a2, a3, alloc_ok, node_buf, mutation)

    eax = machine.call(ADDR, a1, a2, a3, ecx=0x72FA14, limit=100_000)

    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
    if esp != want_esp:
        raise CaseFailure(f"stack dirty after return: {esp:#x}, want {want_esp:#x}")
    if eax != want_eax:
        raise CaseFailure(f"EAX = {eax:#x}, want {want_eax:#x}")

    if len(rig.alloc_calls) != 1:
        raise CaseFailure(f"{len(rig.alloc_calls)} storm_mem_alloc calls, want 1")
    got_alloc = rig.alloc_calls[0]
    if got_alloc != want_alloc:
        raise CaseFailure(f"alloc args {got_alloc}, want {want_alloc}")

    check_block(machine, node_buf, want_block)
    if bytes(machine.read(guard_buf, GUARD)) != SENTINEL:
        raise CaseFailure("guard sentinel after the node buffer was modified")

    got_insert = [(n, x, t, e) for (n, x, t, e) in rig.insert_calls]
    if len(got_insert) != len(want_insert):
        raise CaseFailure(f"{len(got_insert)} FUN_0051755c calls, want {len(want_insert)}")
    for got, (wnode, wa1, wthird) in zip(got_insert, want_insert, strict=True):
        if got != (wnode, wa1, wthird, 0x72FA14):
            raise CaseFailure(f"insert args {got}, want {(wnode, wa1, wthird, 0x72FA14)}")


MUTATIONS = [
    "zero_head_dropped",
    "zero_next_dropped",
    "skip_insert_on_alloc_fail",
    "insert_gate_off",
    "returns_zero_on_success",
    "propagates_insert_result",
    "or_flag_dropped",
    "add_c_dropped",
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
    specs = list(FIXED_SPECS) + [random_spec(rng) for _ in range(n_random)]

    failures = 0
    for index, spec in enumerate(specs):
        try:
            run_case(machine, rig, spec)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {index} {spec}: FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(specs)} cases failed")
    print(f"{len(specs)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, spec in enumerate(specs):
                try:
                    run_case(machine, rig, spec, mutation=mutation)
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
                print(f"mutant {mutation}: caught by case {caught_at} {specs[caught_at]}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()