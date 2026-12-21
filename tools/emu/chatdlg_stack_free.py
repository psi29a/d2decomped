# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0043ea20 (chatdlg_stack_free) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python chatdlg_stack_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043ea20

FUN_0043ea20 takes no arguments and answers nothing (71 bytes,
0x43ea20..0x43ea66). chatdlg.md:26 describes it as the call that frees the
chat screen's control stack, and `FUN_0043eb00` (the button handler a message
box falls back to) and `FUN_0043f8c0` (`chatdlg_close_all`) both call it. Four
steps:

1. With `DAT_0077bbe8` (the stack count) above zero, it pushes EDI, loads
   0x77ada8 (the stack array) into EDI and walks it: `FUN_004f95c0` on EDI, the
   address of the slot, ESI stepped by one and EDI by four, while ESI stays
   below the count. A count of zero or less skips the loop and the two pushes.
2. `DAT_0077b080` (the last tab button, chatdlg-panel-build.md:39) is pushed
   as the argument of `FUN_004fa450`, and the count is zeroed before that call.
3. `DAT_0077bbf0` (the tick `FUN_004401c0` stores, chatdlg.md:338) is zeroed.
4. POP ESI, RET.

## The oracle

`FUN_004f95c0` and `FUN_004fa450` (both `ret 4`, both hooked at nstack 1) record
the word the caller pushed. Each case writes
the count, the array slots and the two globals into the emulator's own copy of
.bss, calls the function and compares the event log, the count, the two globals
and EIP, ESP and EAX against a model written from the disassembly. The 71-byte
body is compared byte for byte before any case runs. Mutants `loop_skipped`,
`walk_short_by_one`, `count_not_cleared`, `tick_not_cleared`,
`array_off_by_one` and `slot_not_stepped` plant model faults; each is caught at
the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x43EA20
NAME = "chatdlg_stack_free"
COUNT = 0x77BBE8             # DAT_0077bbe8, the stack count
ARRAY = 0x77ADA8             # the control stack
TICK = 0x77BBF0              # DAT_0077bbf0, zeroed at the end
BUTTON = 0x77B080            # DAT_0077b080, the last tab button
DESTROY = 0x4F95C0           # the per-type control destroy
RELEASE = 0x4FA450           # takes the button word on the stack
SLOT_COUNT = 0x20            # the stack holds at most this many controls
LIMIT = 1000                 # enough for a walk of SLOT_COUNT and the two calls
STOCK = ("5633f63935e8bb77007e1b57bfa8ad770057e889ab0b0083c60183c7043b35e8"
         "bb77007cec5fa180b0770050c705e8bb770000000000e8f5b90b00c705f0bb77"
         "00000000005ec3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK)
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case fills the stack and calls FUN_0043ea20."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        stock_bytes(self.machine)
        self.events = []
        self.machine.hook(DESTROY, lambda e: self._destroy(e), 1)
        self.machine.hook(RELEASE, lambda e: self._release(e), 1)

    def _destroy(self, machine):
        """FUN_004f95c0: the caller pushes the slot's address; the hook answers 0 at
        nstack 1, the real callee's `ret 4` count."""
        self.events.append(("destroy", machine.arg(0)))
        return 0

    def _release(self, machine):
        self.events.append(("release", machine.arg(0)))
        return 0

    def run(self, case):
        """(seed, count, slots, button, tick): fill the globals, then call."""
        (seed, count, slots, button, tick) = case
        machine = self.machine
        machine.w32(COUNT, count & 0xFFFFFFFF)
        for index in range(SLOT_COUNT):
            machine.w32(ARRAY + 4 * index, slots[index] if index < len(slots) else 0)
        machine.w32(BUTTON, button)
        machine.w32(TICK, tick)
        self.events = []
        machine.call(ADDR, limit=LIMIT)
        return {"events": list(self.events),
                "count": machine.r32(COUNT),
                "tick": machine.r32(TICK),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "eax": machine.mu.reg_read(UC_X86_REG_EAX)}


def model(rig, case, mutation=None):
    """What FUN_0043ea20 should leave behind, from the disassembly and the case."""
    (seed, count, slots, button, tick) = case
    events = []
    # The walk stops on the count alone; a count past SLOT_COUNT reads past the array.
    walked = count if mutation != "loop_skipped" else 0
    if mutation == "walk_short_by_one":
        walked -= 1
    if walked > 0:
        base = ARRAY + 4 if mutation == "array_off_by_one" else ARRAY
        step = 0 if mutation == "slot_not_stepped" else 4
        for index in range(walked):
            # The loop pushes EDI, so the callee sees the slot's address.
            events.append(("destroy", base + step * index))
    events.append(("release", button))
    return {"events": events,
            "count": count if mutation == "count_not_cleared" else 0,
            "tick": tick if mutation == "tick_not_cleared" else 0,
            "eip": emu.RET_MAGIC,
            # The loop's PUSH EDI and the stub's own pop balance, so the function's
            # RET leaves ESP where the call found it on both paths.
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000,
            "eax": 0}


def fixed_cases():
    """(seed, count, slots, button, tick): an empty stack, one slot and a full one."""
    return [(0x11, 0, [], 0x110000, 0x110001),
            (0x22, 1, [0x220001], 0x220002, 0x220003),
            (0x33, 2, [0x330000 + i for i in range(SLOT_COUNT)], 0x330008, 0x330009),
            (0x44, 3, [0x440001, 0, 0x440003], 0x440004, 0x440005),
            (0x55, 2, [0x550001] * SLOT_COUNT, 0x550002, 0x550003),
            (0x66, 1, [0x660001, 0x660002, 0x660003, 0x660004], 0, 0),
            # The walk stops on the count alone, so a count at or past SLOT_COUNT
            # runs over the end of the array; the callee is hooked and reads nothing.
            (0x77, SLOT_COUNT, [0x770001] * SLOT_COUNT, 0x770002, 0x770003),
            (0x88, SLOT_COUNT + 2, [], 0x880001, 0x880002)]


def random_case(rng):
    count = rng.choice((0, 1, 2, rng.getrandbits(2), SLOT_COUNT - 1, SLOT_COUNT))
    slots = [rng.choice((0, 0x700000 + rng.getrandbits(20), rng.getrandbits(32)))
             for _ in range(SLOT_COUNT)]
    button = rng.choice((0, 0x710000 + rng.getrandbits(20), rng.getrandbits(32)))
    tick = rng.choice((0, rng.getrandbits(32)))
    return (rng.getrandbits(8), count, slots, button, tick)


def describe(key, got, want):
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"events[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("events", "count", "tick", "eip", "esp", "eax"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


MUTATIONS = ("loop_skipped", "walk_short_by_one", "count_not_cleared",
             "tick_not_cleared", "array_off_by_one", "slot_not_stepped")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()