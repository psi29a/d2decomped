# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00526430 (utf8_units_len) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python utf8_units_len.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00526430

FUN_00526430 (0x526430..0x526487) takes ECX a NUL-terminated run of 16-bit
units and EDX a signed count, and returns with a plain RET. It adds up the
UTF-8 length of each unit and stops on the count, on the run's NUL or on the
encoder's -1:

    total = 0;  index = 0
    if (word[ECX] == 0) return 0
    do {
        if (index >= EDX) break
        length = utf8_unit_encode(word[ECX + 2*index])   ; FUN_00526190, ret 4
        if (length == -1) break
        total += length;  index += 1
    } while (word[ECX + 2*index] != 0)
    return total

`utf8_unit_encode` is the table walk of tbl-strings.md: the first row of
DAT_0x7309b8 whose highest code reaches the unit gives one byte under 0x80,
two under 0x800 and three above. Its sibling `FUN_005263e0` writes those bytes
into a buffer and terminates it, so this sum is the byte count that write needs.
`XrefsTo 0x526430` lists no reference (measured 2026-12-13).

The oracle hooks the encoder; the security-cookie helper at 0x681a48 runs as it
stands, since the frame's own cookie makes its check pass. The
encoder stand-in returns the length the real table gives and -1 for the two
units 0xfffe and 0xffff, so the failure branch runs. Fixed cases cover a run
of four units, a run that starts with the NUL, the count cutting the run short,
the run's own NUL, a unit the encoder rejects at the head and in the middle,
and a negative count. The planted bugs drop each of the three stops, compare
the count with `>` instead of `>=`, start the index at 1, skip a unit per step,
add the unit instead of its length, drop the total, answer with the last length
and step the index by two.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x526430
ENCODE = 0x526190            # utf8_unit_encode: the unit on the stack, ret 4
REJECTED = (0xFFFE, 0xFFFF)  # the units the stand-in reports as unencodable
BLOCK = 64                   # bytes the unit run gets, zero past the list
LIMIT = 200_000

MUTATIONS = (
    "first_terminator_dropped",     # a run starting with 0 still enters the loop
    "first_terminator_value_wrong", # the head test compares against 1
    "count_check_dropped",          # the count never stops the loop
    "count_check_strict",           # the count test uses > instead of >=
    "inner_terminator_dropped",     # the run's own NUL is not a stop
    "sum_dropped",                  # the total stays 0
    "sum_adds_unit",                # the unit is added, not its length
    "advance_wrong",                # the run steps two units at a time
    "index_start_wrong",            # the index starts at 1
    "stop_on_minus_one_dropped",    # the encoder's -1 does not stop the loop
    "answer_from_last",             # the last length comes back, not the total
    "index_step_wrong",             # the index steps by two
)

Case = namedtuple("Case", "units count")


def encode(unit):
    """The length the stand-in reports for one unit."""
    if unit in REJECTED:
        return -1
    if unit < 0x80:
        return 1
    if unit < 0x800:
        return 2
    return 3


def unit_at(units, position):
    """The run's word, 0 past its end (the rig zero-fills the block)."""
    return units[position] if position < len(units) else 0


class Rig:
    """Runs one case against the real code with the two callees replaced."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.block = machine.alloc(BLOCK)
        machine.hook(ENCODE, self.on_encode, 1)

    def on_encode(self, current):
        unit = current.arg(0)
        self.events.append(("encode", unit))
        return encode(unit)

    def run(self, case):
        machine = self.machine
        machine.mu.mem_write(self.block, b"\x00" * BLOCK)
        for position, unit in enumerate(case.units):
            machine.w32(self.block + 2 * position, unit)
        self.events = []
        answer = machine.call(ADDR, ecx=self.block, edx=case.count, limit=LIMIT)
        return answer, list(self.events)


def model(case, mutation):
    """The answer and the calls, from the case's inputs alone."""
    events = []
    total = 0
    index = 1 if mutation == "index_start_wrong" else 0
    head = unit_at(case.units, 0)
    if mutation == "first_terminator_dropped":
        entered = True
    elif mutation == "first_terminator_value_wrong":
        entered = head != 1
    else:
        entered = head != 0
    position = 0
    last = 0
    while entered:
        if mutation == "count_check_dropped":
            stopped = False
        elif mutation == "count_check_strict":
            stopped = index > case.count
        else:
            stopped = index >= case.count
        if stopped:
            break
        unit = unit_at(case.units, position)
        length = encode(unit)
        events.append(("encode", unit))
        if length == -1 and mutation != "stop_on_minus_one_dropped":
            break
        if mutation != "sum_dropped":
            total += unit if mutation == "sum_adds_unit" else length
        last = length
        index += 1 if mutation != "index_step_wrong" else 2
        position += 1 if mutation != "advance_wrong" else 2
        if unit_at(case.units, position) == 0 and mutation != "inner_terminator_dropped":
            break
    answer = last if mutation == "answer_from_last" else total
    return answer, events


def compare(number, case, got, want):
    """got is (answer, events) from the real code, want the model's."""
    if got[1] != want[1]:
        raise SystemExit(f"case {number}: call log {got[1]}, want {want[1]}")
    if got[0] != want[0]:
        raise SystemExit(f"case {number}: answer {got[0]}, want {want[0]}")


def fixed_cases():
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    return [
        Case([0x41, 0x80, 0x800, 0x1234, 0], 10),   # four units: 1 + 2 + 3 + 3
        Case([0, 0x41], 10),                        # the run starts with its NUL
        Case([0x41, 0x42, 0], 1),                   # the count cuts the run short
        Case([0x41, 0x42, 0], 5),                   # the run's own NUL stops it
        Case([0x41, 0x42, 0x43, 0], 2),             # the count cuts a run of three
        Case([0x41, 0xFFFF, 0x42, 0], 5),           # the encoder rejects a unit in the middle
        Case([0xFFFF, 0x41, 0], 5),                 # the encoder rejects the first unit
        Case([0x41, 0x42, 0], -1),                  # a negative count stops at once
    ]


def random_cases(rng, n):
    """Random runs of units with a random NUL position and count."""
    cases = []
    for _ in range(n):
        length = rng.randint(0, 6)
        units = [rng.getrandbits(16) for _ in range(length)]
        units.append(0)
        if rng.random() < 0.2:
            units[0] = 0
        cases.append(Case(units, rng.randint(-2, 8)))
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
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (utf8_units_len)")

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