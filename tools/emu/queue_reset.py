# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00520b30 (queue_reset) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python queue_reset.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00520b30

FUN_00520b30 is a no-argument reset with plain `ret` that returns 1 in EAX. It
zeroes two global ranges with STOSD.REP, B first then A: 0x5e dwords (376 bytes)
at 0x8822a8, then the same count at 0x882128. The two ranges are disjoint and
leave the eight bytes at [0x8822a0, 0x8822a8) untouched; final state does not
depend on the order because both passes write zeros. It then stores 0xff into
the dword at 0x72ffa8, zeroes the dword at 0x882528, and calls FUN_00520520 with
ECX zeroed (that callee takes a lock around 0x882004, stores ECX into [0x88201c]
and unlocks; its internals are outside this item). No name exists for it in
names.tsv on this branch, so it is cited by address.

The only caller is FUN_0051d1c0 at 0x51d224 (XrefsTo one entry, measured
2026-12-05), a BnClient shutdown path that first tears down handles through
FUN_0051c470 and the table calls at 0x6cc3a4/0x6cc258.

The oracle patterns every byte the function may touch: a guarded window across
both ranges (gap bytes must survive), plus sentinel dwords written into 0x72ffa8
and 0x882528 before each case so a missing write diverges from the model. It
hooks FUN_00520520 to record ECX, and checks EAX, EIP and ESP after the run.
`--mutation-check` plants one defect at a time in the expectations; every mutant
must be caught. The function touches only fixed addresses with idempotent writes,
so each case is the same deterministic run and the count exercises the sweep.
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x520B30

RANGE_A_START = 0x882128         # second STOSD target in code order
RANGE_B_START = 0x8822A8         # first STOSD target in code order
STOSD_DWORDS = 0x5E              # 94 dwords = 376 bytes per pass
MARKER_ADDR = 0x72FFA8           # gets the byte 0xff (low byte of a 0xff dword)
SLOT_ADDR = 0x882528             # gets 0
WINDOW_START = min(RANGE_A_START, RANGE_B_START)
WINDOW_END = max(RANGE_A_START + STOSD_DWORDS * 4, RANGE_B_START + STOSD_DWORDS * 4)
GUARD = 32
SENTINEL_DWORD = 0x12345678      # pre-filled into 0x72ffa8 and 0x882528 each case
SENTINEL_BYTES = SENTINEL_DWORD.to_bytes(4, "little")


class CaseFailure(Exception):
    pass


class Rig:
    """Hooks FUN_00520520 and records the ECX it receives."""

    def __init__(self, machine):
        self.calls = []
        machine.hook(0x520520, self.release_queue, 0)

    def release_queue(self, machine):
        self.calls.append(machine.mu.reg_read(UC_X86_REG_ECX))
        return 1


def paint(img, lo_start, n_dwords):
    """Zero [lo_start - WINDOW_START, +4*n_dwords] of the window image."""
    lo = lo_start - WINDOW_START
    hi = lo + 4 * n_dwords
    img[lo:hi] = b"\x00" * (hi - lo)


def expected_window(mutation=None):
    """Window image the function must leave behind. The pattern fill stands in
    for the oracle's own pre-fill, so any byte neither range covers stays as
    written here."""
    img = bytearray(b"\x11" * (WINDOW_END - WINDOW_START))
    if mutation == "first_range_shorter":
        paint(img, RANGE_A_START, STOSD_DWORDS - 1)
        paint(img, RANGE_B_START, STOSD_DWORDS)
    elif mutation == "first_range_overrun":
        # One extra dword at A lands in the untouched gap, so expecting zeros
        # there diverges from the real function.
        paint(img, RANGE_A_START, STOSD_DWORDS + 1)
        paint(img, RANGE_B_START, STOSD_DWORDS)
    elif mutation == "second_range_skipped":
        paint(img, RANGE_A_START, STOSD_DWORDS)
    else:
        paint(img, RANGE_A_START, STOSD_DWORDS)
        paint(img, RANGE_B_START, STOSD_DWORDS)
    return bytes(img)


def run_case(machine, rig, mutation=None):
    saved = bytes(machine.read(WINDOW_START - GUARD, (WINDOW_END - WINDOW_START) + 2 * GUARD))
    saved_marker = machine.read(MARKER_ADDR, 4)
    saved_slot = machine.read(SLOT_ADDR, 4)
    machine.mu.mem_write(WINDOW_START - GUARD, b"\x11" * len(saved))
    machine.mu.mem_write(MARKER_ADDR, bytes(SENTINEL_BYTES))
    machine.mu.mem_write(SLOT_ADDR, SENTINEL_DWORD.to_bytes(4, "little"))

    rig.calls.clear()
    try:
        eax = machine.call(ADDR, limit=10_000)

        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure("the function did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != want_esp:
            raise CaseFailure(f"stack dirty after return: {esp:#x}, want {want_esp:#x}")
        if eax != 1:
            raise CaseFailure(f"EAX = {eax:#x}, want 1")

        # Include the 0x11 guard rings in the comparison: a store just past the
        # window would otherwise be erased by the restore in the finally block.
        span = (WINDOW_END - WINDOW_START) + 2 * GUARD
        got_window = machine.read(WINDOW_START - GUARD, span)
        want_window = b"\x11" * GUARD + expected_window(mutation) + b"\x11" * GUARD
        if got_window != want_window:
            diffs = [i for i in range(len(want_window)) if got_window[i] != want_window[i]]
            raise CaseFailure(f"padded window differs at {diffs[:8]} of {len(diffs)} bytes")

        marker_byte = machine.read(MARKER_ADDR, 1)[0]
        if mutation == "marker_not_written":
            want_marker = SENTINEL_BYTES[0]     # model: the function never writes it
        else:
            want_marker = 0xFF
        if marker_byte != want_marker:
            raise CaseFailure(f"byte at 0x72ffa8 = {marker_byte:#x}, want {want_marker:#x}")

        slot = int.from_bytes(machine.read(SLOT_ADDR, 4), "little")
        if mutation == "slot_not_zeroed":
            want_slot = SENTINEL_DWORD          # model: the function never writes it
        else:
            want_slot = 0
        if slot != want_slot:
            raise CaseFailure(f"[0x882528] = {slot:#x}, want {want_slot:#x}")

        want_calls = [] if mutation == "queue_release_skipped" else [0]
        if rig.calls != want_calls:
            raise CaseFailure(f"FUN_00520520 saw {[hex(x) for x in rig.calls]}, want {want_calls}")
    finally:
        machine.mu.mem_write(WINDOW_START - GUARD, saved)
        machine.mu.mem_write(MARKER_ADDR, saved_marker)
        machine.mu.mem_write(SLOT_ADDR, saved_slot)


MUTATIONS = [
    "first_range_shorter",
    "first_range_overrun",
    "second_range_skipped",
    "marker_not_written",
    "slot_not_zeroed",
    "queue_release_skipped",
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

    # The function touches only fixed addresses with idempotent writes; each
    # case repeats the same run and the count feeds the mutation sweep.
    failures = 0
    for index in range(args.count):
        try:
            run_case(machine, rig)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {index}: FAIL: {e}")
            break
    if failures:
        raise SystemExit(f"{failures} case(s) failed")
    print(f"{args.count} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            try:
                run_case(machine, rig, mutation=mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
                uncaught.append(mutation)
            except (CaseFailure, RuntimeError):
                print(f"mutant {mutation}: caught")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()