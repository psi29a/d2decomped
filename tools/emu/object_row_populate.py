# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00552840 (object_row_populate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python object_row_populate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00552840

FUN_00552840 takes ECX and EDX in registers and one stack word (`ret 4`), the
objects.txt row index. It pushes EDX and calls FUN_0061a1f0, the real-level check
objects.md reads in FUN_00552560's eligibility; a 0 answer returns 0 at once.
Otherwise it calls objects_row (0x640e90) with the index, requires the row's byte
at +0x1b2 -- the PopulateFn index function-ids.md line 55 tabulates -- to be below
0xa (internal error id 0xc7d otherwise), reads the ten-entry table at 0x731d00 and
returns 0 when that entry is null. With an entry it hands the pointer to
IsBadCodePtr ([0x6cc34c]) and takes internal error id 0xc80 on a non-zero answer.

Then it re-reads the row's byte, takes the table entry again and calls it with ECX
and EDX as they came in and three stack words: the byte at 0x731bbd, the row index
and 0x64. That is the PopulateFn shape objects.md gives as (param, obj_id,
density), the same call FUN_00552610 makes at 0x5527ee with the objgroup entry's
byte as the param. The answer is whatever that call returns.

XrefsTo on 0x552840 gives none, and a byte scan of game.exe for the
little-endian address finds no pointer (measured 2026-12-13), so nothing in 1.14d
reaches it; FUN_005528e0 next door has the same shape and the same empty result.

The oracle hooks the level check, objects_row and IsBadCodePtr, plants a stub in
the table slot, seeds 0x731bbd and the table, and compares the answer, the log of
the four calls with their arguments and the internal error id taken.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x552840
LEVEL_CHECK = 0x61A1F0        # FUN_0061a1f0(room): 0 when the level is not real
ROW_FN = 0x640E90             # objects_row(index): the row, stdcall
BAD_CODE = 0x6CC34C           # IsBadCodePtr: non-zero when the pointer is not code
TABLE = 0x731D00              # the ten PopulateFn pointers
PARAM_BYTE = 0x731BBD         # the byte the PopulateFn is handed as its param
ROW_SIZE = 0x1C0
OFF_FN = 0x1B2                # the row's PopulateFn index
SLOTS = 10
LINE_INDEX = 0xC7D
LINE_BAD = 0xC80
DENSITY = 0x64
LIMIT = 200_000

MUTATIONS = (
    "guard_zero_runs_on",     # the level check's 0 does not stop the call
    "guard_arg_not_edx",      # the level check is handed ECX
    "index_bound_signed",     # a row byte of 0x80 passes the below-0xa test
    "table_null_answers_one", # the null table entry answers 1
    "bad_code_ignored",       # IsBadCodePtr's non-zero is not an error
    "index_fatal_id_wrong",   # the row byte's error id
    "bad_code_fatal_id_wrong",  # IsBadCodePtr's error id
    "param_word_wrong",       # the PopulateFn's first stack word
    "density_wrong",          # the third stack word is not 0x64
    "obj_index_wrong",        # the second stack word is not the row index
    "ecx_dropped",            # ECX does not reach the PopulateFn
    "edx_dropped",            # EDX does not reach the PopulateFn
    "fn_answer_dropped",      # the PopulateFn's answer is dropped
)

Case = namedtuple("Case", "guard index row_fn has_fn bad param ecx edx answer")


class Fatal(Exception):
    """game.exe's fatal exit, carrying the error id it recorded."""

    def __init__(self, value):
        super().__init__(value)
        self.value = value


def fixed_cases(stub):
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    return [
        # the whole path: the level check passes, the row's fn is stored, the stub runs
        Case(1, 3, 4, True, 0, 0x2A, 0x11111111, 0x22222222, 0x5B5B5B5B),
        # the level check answers 0: 0 back, and neither the row nor the stub is reached
        Case(0, 3, 4, True, 0, 0x2A, 0x11111111, 0x22222222, 0x5B5B5B5B),
        # a row byte of 0x80 fails the unsigned below-0xa test
        Case(1, 3, 0x80, True, 0, 0x2A, 0x11111111, 0x22222222, 0x5B5B5B5B),
        Case(1, 3, 0x0A, True, 0, 0x2A, 0x11111111, 0x22222222, 0x5B5B5B5B),
        # the table slot is empty: 0 back with IsBadCodePtr and the stub unreached
        Case(1, 7, 9, False, 0, 0x2A, 0x11111111, 0x22222222, 0x5B5B5B5B),
        # IsBadCodePtr answers non-zero: the error id 0xc80
        Case(1, 3, 4, True, 1, 0x2A, 0x11111111, 0x22222222, 0x5B5B5B5B),
        # a zero param byte and a zero row index still reach the stub
        Case(1, 0, 0, True, 0, 0, 0, 0, 7),
        # the last slot and a negative answer from the stub
        Case(1, 0xFFFF, 9, True, 0, 0xFF, 0xDEADBEEF, 0x12345678, 0xFFFFFFFF),
    ]


def random_cases(rng, n):
    """Random shapes. Four in five keep the level check passing and the row byte
    under 0xa so the stub sees varied arguments; the rest draw a wide row byte,
    which takes the error id 0xc7d."""
    out = []
    for _ in range(n):
        wide = rng.random() < 0.2
        out.append(Case(
            rng.choice((0, 1, 1, 1, 2, 0xFFFFFFFF)),
            rng.choice((0, 1, 3, 7, 0xFFFF, rng.getrandbits(16))),
            rng.getrandbits(32) if wide else rng.getrandbits(8),
            rng.random() < 0.8,
            rng.choice((0, 0, 0, 1, 2)),
            rng.getrandbits(8),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return out


class Rig:
    def __init__(self, machine, stub):
        self.machine = machine
        self.stub = stub
        self.events = []
        self.state = None
        self.ids = []
        self.row = machine.alloc(ROW_SIZE)
        machine.w32(TABLE, 0)
        self.saved_table = [machine.r32(TABLE + 4 * i) for i in range(SLOTS)]
        self.saved_param = machine.r32(PARAM_BYTE)
        machine.hook(LEVEL_CHECK, self.on_level, 1)
        machine.hook(ROW_FN, self.on_row, 1)
        # IsBadCodePtr is an import: its table slot already points at a stub, so the
        # slot's handler is swapped rather than the address hooked
        slot = next(a for a, (name, _) in machine.slots.items() if name == "IsBadCodePtr")
        machine.slots[slot] = ("IsBadCodePtr", lambda e: (self.on_bad(e), 1))
        machine.hook(0x408090, self.on_id, 0)         # the error id, no value needed
        machine.hook(0x408A60, lambda current: 0, 0)
        machine.hook(0x681E09, self.on_fatal, 0)

    def on_level(self, current):
        self.events.append(("level", current.arg(0)))
        return self.state.guard

    def on_row(self, current):
        self.events.append(("row", current.arg(0)))
        return self.row

    def on_bad(self, current):
        self.events.append(("bad", current.arg(0)))
        return self.state.bad

    def on_id(self, current):
        self.ids.append(current.arg(0))
        return 0

    def on_fatal(self, current):
        raise Fatal(self.ids[-1] if self.ids else -1)

    def plant(self, case):
        """The table slot and the param byte the case asks for."""
        machine = self.machine
        for i in range(SLOTS):
            machine.w32(TABLE + 4 * i, 0)
        slot = case.row_fn & 0xFF if (case.row_fn & 0xFF) < SLOTS else None
        if slot is not None and case.has_fn:
            machine.w32(TABLE + 4 * slot, self.stub)
        machine.w32(PARAM_BYTE, case.param)
        machine.mu.mem_write(self.row, bytes(ROW_SIZE))
        machine.mu.mem_write(self.row + OFF_FN, bytes([case.row_fn & 0xFF]))

    def run(self, case):
        machine = self.machine
        self.plant(case)
        self.events = []
        self.ids = []
        self.state = case
        try:
            answer = machine.call(ADDR, case.index, ecx=case.ecx, edx=case.edx, limit=LIMIT)
        except Fatal as err:
            return ("fatal", err.value, list(self.events))
        return ("ok", answer, list(self.events))

    def restore(self):
        for i, value in enumerate(self.saved_table):
            self.machine.w32(TABLE + 4 * i, value)
        self.machine.w32(PARAM_BYTE, self.saved_param)


def model(case, mutation, stub):
    """What the call leaves, from the case's inputs alone.
    Returns (fatal id, answer, log)."""
    if case.guard == 0 and mutation != "guard_zero_runs_on":
        return (0, 0, [("level", case.edx if mutation != "guard_arg_not_edx" else case.ecx)])
    log = [("level", case.edx if mutation != "guard_arg_not_edx" else case.ecx),
           ("row", case.index)]
    shown = case.row_fn & 0xFF
    over = shown >= 0x80 if mutation == "index_bound_signed" else shown >= SLOTS
    if over:
        return (0xC7E if mutation == "index_fatal_id_wrong" else LINE_INDEX, 0, log)
    entry = stub if case.has_fn else 0
    if entry == 0:
        return (0, 1 if mutation == "table_null_answers_one" else 0, log)
    log.append(("bad", entry))
    if case.bad and mutation != "bad_code_ignored":
        return (LINE_INDEX if mutation == "bad_code_fatal_id_wrong" else LINE_BAD, 0, log)
    log.append(("fn",
                0 if mutation == "ecx_dropped" else case.ecx,
                0 if mutation == "edx_dropped" else case.edx,
                0 if mutation == "param_word_wrong" else case.param,
                case.ecx if mutation == "obj_index_wrong" else case.index,
                0x63 if mutation == "density_wrong" else DENSITY))
    answer = 0 if mutation == "fn_answer_dropped" else case.answer
    return (0, answer, log)


def compare(number, case, got, want):
    """got is Rig.run's result, want the model's. Raises on the first difference."""
    if want[0]:
        if got[0] != "fatal":
            raise SystemExit(f"case {number} index={case.index:#x} fn={case.row_fn & 0xFF:#x}: "
                             f"returned where the code takes the error")
        if got[1] != want[0]:
            raise SystemExit(f"case {number}: error id {got[1]:#x}, want {want[0]:#x}")
    elif got[0] != "ok":
        raise SystemExit(f"case {number}: error id {got[1]:#x} where the code returns")
    if got[2] != want[2]:
        raise SystemExit(f"case {number}: call log {got[2]}, want {want[2]}")
    if got[0] == "ok" and got[1] != want[1]:
        raise SystemExit(f"case {number}: answer {got[1]:#x}, want {want[1]:#x}")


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

    machine = emu.Emu(str(exe))
    spot = machine.alloc(16, zero=False)
    stub_answer = [0]

    def on_stub(current):
        mu = current.mu
        rig.events.append(("fn",
                           mu.reg_read(emu.UC_X86_REG_ECX),
                           mu.reg_read(emu.UC_X86_REG_EDX),
                           current.arg(0), current.arg(1), current.arg(2)))
        return stub_answer[0]

    machine.hook(spot, on_stub, 3)
    rig = Rig(machine, spot)
    rng = random.Random(args.seed)
    fixed = [(case, spot) for case in fixed_cases(spot)]
    cases = fixed + [(case, spot) for case in random_cases(rng, args.count - len(fixed))]

    def check(number, case, stub, mutation):
        stub_answer[0] = case.answer
        got = rig.run(case)
        want = model(case, mutation, stub)
        compare(number, case, got, want)

    try:
        for number, (case, stub) in enumerate(cases):
            check(number, case, stub, None)
    except SystemExit:
        rig.restore()
        raise
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (object_row_populate)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, (case, stub) in enumerate(cases):
                try:
                    check(number, case, stub, mutation)
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                rig.restore()
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")
    rig.restore()


if __name__ == "__main__":
    main()