# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0041e510 (scomp_buffer_release) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python scomp_buffer_release.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041e510

FUN_0041e510 (0x41e510..0x41e55f) takes ESI a buffer pointer and one stack word
and returns with `ret 0x4`. Inside the SCOMP.CPP critical section it either
clears the borrow marker or frees the buffer:

    if (ESI == 0) return
    EnterCriticalSection(&DAT_0x779214)
    if (stack word != 0) DAT_0x779210 = 0
    else SMemFree(ESI, ".\SOURCE\SCOMP.CPP", 0x647, 0)
    LeaveCriticalSection(&DAT_0x779214)

The neighbour `FUN_0041e440` owns those globals: it allocates through SMemAlloc
into DAT_0x77920c under the same critical section and keeps DAT_0x779210 as a
marker beside it. The two callers are the compressor dispatcher `FUN_0041e570`
(at 0x41e704) and the dispatcher core `FUN_0041e720` (at 0x41e8ad); each hands
over a scratch buffer and a mode word.

The oracle hooks SMemFree (0x412650, `ret 0x10`) and replaces the two
EnterCriticalSection / LeaveCriticalSection import slots with recorders, so the
critical-section pointer of each call is checked too. Fixed cases cover a buffer
with the mode word 0, the same buffer with the mode word 1, a null buffer under
both mode words, a buffer whose marker is already 0 and a mode word of 2. The
planted bugs drop the null test, drop either critical-section call, pass the
wrong critical-section pointer, invert the mode test and compare it against 1,
drop or wrong-value the marker store, and drop the free or hand it a wrong
pointer, file, line or flags.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x41E510
SMEM_FREE = 0x412650            # SMemFree(ptr, file, line, flags), ret 0x10
ENTER = "EnterCriticalSection"
LEAVE = "LeaveCriticalSection"
CS = 0x779214                   # the critical section both functions use
MARKER = 0x779210               # the marker DAT_0x779210, cleared here
POOL = 0x77920C                 # the pool pointer FUN_0041e440 keeps, a planted wrong CS
FILE = 0x6CFEEC                 # ".\SOURCE\SCOMP.CPP"
OTHER_FILE = 0x6CFF00           # "1.1.3", a planted wrong file
LINE = 0x647
OTHER_LINE = 0x648
BLOCK = 16                      # the buffer stand-in
LIMIT = 200_000

MUTATIONS = (
    "null_check_dropped",        # a null buffer still takes the critical section
    "enter_dropped",             # the section is not entered
    "leave_dropped",             # the section is not left
    "cs_pointer_wrong",          # the section pointer is the pool word
    "flag_test_inverted",        # the marker branch runs for mode 0
    "flag_test_wrong",           # the mode test compares against 1
    "marker_store_dropped",      # DAT_0x779210 keeps its value
    "marker_value_wrong",        # DAT_0x779210 takes 1
    "free_call_dropped",         # the buffer is not freed
    "free_pointer_wrong",        # the buffer's neighbour is freed
    "free_file_wrong",           # the free reports the version string
    "free_line_wrong",           # the free reports line 0x648
    "free_flags_wrong",          # the free takes flags 1
)

Case = namedtuple("Case", "pointer word marker")


class Rig:
    """Runs one case against the real code with the free and the two imports recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(SMEM_FREE, self.on_free, 4)
        for name in (ENTER, LEAVE):
            for address, (slot, _) in list(machine.slots.items()):
                if slot == name:
                    machine.slots[address] = (slot, self.recorder(name))

    def recorder(self, name):
        def handler(machine):
            self.events.append((name, machine.arg(0)))
            return 0, 1

        return handler

    def on_free(self, current):
        self.events.append(("free", current.arg(0), current.arg(1),
                            current.arg(2), current.arg(3)))
        return 0

    def run(self, case):
        machine = self.machine
        machine.w32(MARKER, case.marker)
        self.events = []
        machine.call(ADDR, case.word, regs={"esi": case.pointer}, limit=LIMIT)
        return list(self.events), machine.r32(MARKER)


def model(case, mutation):
    """The calls and the marker, from the case's inputs alone."""
    events = []
    marker = case.marker
    pointer = case.pointer + 4 if mutation == "free_pointer_wrong" else case.pointer
    if case.pointer != 0 or mutation == "null_check_dropped":
        if mutation != "enter_dropped":
            events.append((ENTER, POOL if mutation == "cs_pointer_wrong" else CS))
        word = case.word
        if mutation == "flag_test_inverted":
            marked = word == 0
        elif mutation == "flag_test_wrong":
            marked = word != 1
        else:
            marked = word != 0
        if marked:
            if mutation != "marker_store_dropped":
                marker = 1 if mutation == "marker_value_wrong" else 0
        elif mutation != "free_call_dropped":
            events.append(("free", pointer,
                           OTHER_FILE if mutation == "free_file_wrong" else FILE,
                           LINE if mutation != "free_line_wrong" else OTHER_LINE,
                           1 if mutation == "free_flags_wrong" else 0))
        if mutation != "leave_dropped":
            events.append((LEAVE, POOL if mutation == "cs_pointer_wrong" else CS))
    return events, marker


def compare(number, case, got, want):
    """got is (events, marker) from the real code, want the model's."""
    if got[0] != want[0]:
        raise SystemExit(f"case {number}: call log {got[0]}, want {want[0]}")
    if got[1] != want[1]:
        raise SystemExit(f"case {number}: marker {got[1]:#x}, want {want[1]:#x}")


def fixed_cases():
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    return [
        Case(0x20000000, 0, 0x1234),   # mode 0: the buffer goes to SMemFree
        Case(0x20000000, 1, 0x1234),   # mode 1: the marker is cleared
        Case(0, 0, 0x1234),            # a null buffer with mode 0
        Case(0, 1, 0x1234),            # a null buffer with mode 1
        Case(0x20000000, 0, 0),        # the marker is already 0
        Case(0x20000000, 2, 0x1234),   # a mode word of 2
    ]


def random_cases(rng, n):
    """Random buffers and mode words, one in four with a null buffer so both
    sides of the null test run."""
    cases = []
    for _ in range(n):
        pointer = 0 if rng.random() < 0.25 else 0x20000000
        cases.append(Case(pointer, rng.choice((0, 0, 1, 2, rng.getrandbits(32))),
                          rng.getrandbits(32)))
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(emu.Emu(str(exe)))
    rng = random.Random(args.seed)
    cases = list(fixed_cases()) + random_cases(rng, args.count - len(fixed_cases()))

    def check(number, case, mutation):
        want = model(case, mutation)
        got = rig.run(case)
        compare(number, case, got, want)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (scomp_buffer_release)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()