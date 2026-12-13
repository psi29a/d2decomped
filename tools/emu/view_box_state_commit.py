# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004f8de0 (view_box_state_commit) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python view_box_state_commit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f8de0

FUN_004f8de0 (0x4f8de0..0x4f8e37) takes ECX, EDX and two stack words and
returns with `ret 0x8`. It writes the four arguments into the view record at
DAT_0x7d5448..DAT_0x7d5454, then does two conditional jobs:

    DAT_0x7d5448 = ECX;  DAT_0x7d544c = EDX
    DAT_0x7d5450 = word 1; DAT_0x7d5454 = word 2
    if (EDX != DAT_0x7d557c) { DAT_0x7d557c = EDX; view_step_fill(); }
    if (DAT_0x7c8cc4 != DAT_0x72dbfc) view_box_set(EDX, word 1);

The first job refills the step table when the second argument moved; the second
recomputes the view box when the light-table mode differs from the mode the box
was last built for. `view_step_fill` (0x4f7e70) and `view_box_set` (0x4f7da0)
both end in a plain RET, so the hook takes no stack arguments. The box call
passes EDX in ECX and word 1 in EDX.

The answer is whatever the last callee left in EAX: word 2 when both jobs are
skipped, `view_step_fill`'s bound when only the first runs and
`view_box_set`'s value when the second runs. Slot 0 of the 3D driver callback
table at DAT_0x72da60 holds this address; `XrefsTo 0x4f8de0` lists that one
data reference and no call site (measured 2026-12-13).

The oracle writes the four record slots to a known value before each run, so a
dropped store shows up in the record, and sets DAT_0x7d557c, DAT_0x7c8cc4 and
DAT_0x72dbfc from the case. Fixed cases cover both jobs running, each job on
its own, neither job, word 1 equal to DAT_0x7d557c and an all-zero call. The
planted bugs drop one store, take the wrong register for the second slot,
invert each test, compare the wrong word with DAT_0x7d557c, drop the
DAT_0x7d557c update, drop each call and hand the box call the wrong pair.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4F8DE0
STEP_FILL = 0x4F7E70            # view_step_fill: plain RET, no stack arguments
BOX_SET = 0x4F7DA0              # view_box_set: plain RET, ECX and EDX
REC_ONE = 0x7D5448              # the record slot ECX lands in
REC_TWO = 0x7D544C              # the record slot EDX lands in
REC_THREE = 0x7D5450            # the record slot word 1 lands in
REC_FOUR = 0x7D5454             # the record slot word 2 lands in
LAST = 0x7D557C                 # the EDX value of the previous call
MODE = 0x7C8CC4                 # the light-table mode
MODE_KEEP = 0x72DBFC            # the mode the view box was built for
PRE = {REC_ONE: 0x0BEEF001, REC_TWO: 0x0BEEF002, REC_THREE: 0x0BEEF003,
       REC_FOUR: 0x0BEEF004}    # what the rig writes before each run
STEP_ANSWER = 0x5A5A0001        # what the step stand-in returns
BOX_ANSWER = 0x5A5A0002         # what the box stand-in returns
LIMIT = 200_000

MUTATIONS = (
    "store_one_dropped",        # DAT_0x7d5448 keeps its old value
    "store_two_dropped",        # DAT_0x7d544c keeps its old value
    "store_three_dropped",      # DAT_0x7d5450 keeps its old value
    "store_four_dropped",       # DAT_0x7d5454 keeps its old value
    "store_two_register_wrong", # DAT_0x7d544c takes ECX
    "last_check_inverted",      # the step job runs when EDX matches
    "last_compare_word_wrong",  # word 1 is compared with DAT_0x7d557c
    "last_update_dropped",      # DAT_0x7d557c keeps the old value
    "step_call_dropped",        # view_step_fill does not run
    "mode_check_inverted",      # the box job runs when the modes match
    "box_call_dropped",         # view_box_set does not run
    "box_args_swapped",         # the box call gets word 1 in ECX and EDX in EDX
    "box_arg_two_wrong",        # the box call gets word 2 in EDX
)

Case = namedtuple("Case", "ecx edx word1 word2 last mode keep")


class Rig:
    """Runs one case against the real code with the two callees replaced."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(STEP_FILL, self.on_step_fill, 0)
        machine.hook(BOX_SET, self.on_box_set, 0)

    def on_step_fill(self, current):
        self.events.append(("step_fill",))
        return STEP_ANSWER

    def on_box_set(self, current):
        self.events.append(("box_set", current.mu.reg_read(UC_X86_REG_ECX),
                            current.mu.reg_read(UC_X86_REG_EDX)))
        return BOX_ANSWER

    def run(self, case):
        machine = self.machine
        for address, value in PRE.items():
            machine.w32(address, value)
        machine.w32(LAST, case.last)
        machine.w32(MODE, case.mode)
        machine.w32(MODE_KEEP, case.keep)
        self.events = []
        answer = machine.call(ADDR, case.word1, case.word2, ecx=case.ecx,
                              edx=case.edx, limit=LIMIT)
        state = {address: machine.r32(address) for address in PRE}
        state[LAST] = machine.r32(LAST)
        return answer, list(self.events), state


def model(case, mutation):
    """The record, the calls and the answer, from the case's inputs alone."""
    events = []
    writes = [(REC_ONE, case.ecx),
              (REC_TWO, case.ecx if mutation == "store_two_register_wrong" else case.edx),
              (REC_THREE, case.word1),
              (REC_FOUR, case.word2)]
    dropped = {"store_one_dropped": REC_ONE, "store_two_dropped": REC_TWO,
               "store_three_dropped": REC_THREE, "store_four_dropped": REC_FOUR}
    state = dict(PRE)
    state[LAST] = case.last
    for address, value in writes:
        if address != dropped.get(mutation):
            state[address] = value

    key = case.word1 if mutation == "last_compare_word_wrong" else case.edx
    moved = (key != case.last) if mutation != "last_check_inverted" else (key == case.last)
    step = False
    if moved:
        step = True
        if mutation != "last_update_dropped":
            state[LAST] = case.edx
        if mutation != "step_call_dropped":
            events.append(("step_fill",))

    box = case.mode != case.keep
    if mutation == "mode_check_inverted":
        box = not box
    if box:
        box_ecx, box_edx = ((case.word1, case.edx) if mutation == "box_args_swapped"
                            else (case.edx, case.word1))
        if mutation == "box_arg_two_wrong":
            box_edx = case.word2
        if mutation != "box_call_dropped":
            events.append(("box_set", box_ecx, box_edx))

    answer = case.word2
    if step:
        answer = STEP_ANSWER
    if box:
        answer = BOX_ANSWER
    return answer, events, state


def compare(number, case, got, want):
    """got is (answer, events, state) from the real code, want the model's."""
    if got[1] != want[1]:
        raise SystemExit(f"case {number}: call log {got[1]}, want {want[1]}")
    if got[2] != want[2]:
        raise SystemExit(f"case {number}: record {got[2]}, want {want[2]}")
    if got[0] != want[0]:
        raise SystemExit(f"case {number}: answer {got[0]:#x}, want {want[0]:#x}")


def fixed_cases():
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    return [
        Case(0x11, 0x22, 0x33, 0x44, 0x99, 1, 2),   # both jobs run
        Case(0x11, 0x99, 0x33, 0x44, 0x99, 1, 2),   # EDX matches: the step job is skipped
        Case(0x11, 0x22, 0x33, 0x44, 0x99, 1, 1),   # the modes match: the box job is skipped
        Case(0x11, 0x99, 0x33, 0x44, 0x99, 1, 1),   # both jobs are skipped
        Case(0x11, 0x99, 0x22, 0x44, 0x99, 1, 2),   # word 1 matches DAT_0x7d557c
        Case(0, 0, 0, 0, 0, 0, 0),                  # an all-zero call
    ]


def random_cases(rng, n):
    """Random inputs. In one case in four the second argument equals
    DAT_0x7d557c and the two modes are equal, so each skip path runs often."""
    cases = []
    for _ in range(n):
        last = rng.getrandbits(32)
        mode = rng.getrandbits(32)
        cases.append(Case(rng.getrandbits(32),
                          last if rng.random() < 0.25 else rng.getrandbits(32),
                          rng.getrandbits(32), rng.getrandbits(32), last, mode,
                          mode if rng.random() < 0.25 else rng.getrandbits(32)))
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
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (view_box_state_commit)")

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