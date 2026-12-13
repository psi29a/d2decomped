# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004760e0 (view_pair_sum_dispatch) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python view_pair_sum_dispatch.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004760e0

FUN_004760e0 (0x4760e0..0x476139) takes ECX and EDX plus three stack words and
returns with `ret 0xc`. It checks its three inputs in turn and raises the
internal error when one is null, then hands two sums and the two pointers to
`pair_sum_div_32_biased` (0x643400, `ret 0x10`):

    if (ECX == 0)                 assert line 0x1cd;  ; the same report and exit
    ESI = stack word 2;  if (ESI == 0)  assert line 0x1ce;
    EAX = stack word 3;  if (EAX == 0)  assert line 0x1cf;
    pair_sum_div_32_biased([ECX+0x24] + EDX, [ECX+0x28] + word 1, ESI, EAX);

The three asserts are the internal-error path of runtime-support.md: the helper
FUN_00408090 hands back its caller's return address, the report takes
`&DAT_0x6cc837`, that address and the line, and FUN_00681e09(-1) does not come
back. The negative arms push their line and jump back into the first arm's
report at 0x4760ec, so the three sites share the report and the exit.

`pair_sum_div_32_biased` takes its first two arguments as the pair's values and
stores `2*b + a` and `2*b - a` through the last two, then rescales both by 32.
`XrefsTo 0x4760e0` lists no call site (measured 2026-12-13); the View.cpp
region rows around it are view_scroll_reset (0x476140) and view_create
(0x476b10).

The oracle hooks the assert helper, the report, the exit and the pair helper.
The exit stand-in raises, which is what game.exe's crt_exit does. The pair
stand-in returns a fixed value, so the answer says the body ran to its end.
Fixed cases cover a good call, each null input on its own and the two pointers
null together; the planted bugs are a dropped check on each input, a wrong line
on each site, the two pointer checks in the other order, a sum built from the
wrong field or the wrong addend, the two pointers traded, a dropped report, a
wrong exit value and a wrong tag.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4760E0
PAIR = 0x643400                # pair_sum_div_32_biased (a, b, out1, out2), ret 0x10
ASSERT = 0x408090              # assert_caller_address: mov eax,[esp]; ret
REPORT = 0x408A60              # the internal-error report; the caller pops 0xc
EXIT = 0x681E09                # crt_exit's caller; it does not come back
TAG = 0x6CC837                 # &DAT_0x6cc837, the report's first word
OTHER_TAG = 0x6CC830           # the dword below it, for a planted wrong tag
ASSERT_RET = 0x4760F1          # the address after the assert call site
LINE_OBJECT = 0x1CD            # the site for the ECX input
LINE_OUT_ONE = 0x1CE           # the site for the second stack word
LINE_OUT_TWO = 0x1CF           # the site for the third stack word
LINE_ECHO = 0x1CC              # a planted wrong line
FIELD_ONE = 0x24               # the struct field added to EDX
FIELD_TWO = 0x28               # the struct field added to stack word 1
BLOCK = 0x30                   # the bytes the ECX stand-in needs
STRUCT = 0x20000000            # the address machine.alloc(BLOCK) hands back
PAIR_ANSWER = 0x5A5A0000       # what the pair stand-in returns
LIMIT = 200_000

MUTATIONS = (
    "object_check_dropped",     # a null ECX still runs the body
    "out_one_check_dropped",    # a null second stack word still runs the body
    "out_two_check_dropped",    # a null third stack word still runs the body
    "checks_reordered",         # the two pointer checks run in the other order
    "line_one_wrong",           # the first site reports 0x1cc
    "line_two_wrong",           # the second site reports 0x1cd
    "line_three_wrong",         # the third site reports 0x1ce
    "sum_a_field_wrong",        # the first sum uses the field at +0x28
    "sum_a_addend_wrong",       # the first sum adds stack word 1
    "sum_b_field_wrong",        # the second sum uses the field at +0x24
    "outputs_swapped",          # the two pointers trade places
    "report_dropped",           # the report does not run
    "exit_value_wrong",         # crt_exit is called with 0
    "tag_wrong",                # the report gets the dword below the tag
)

Case = namedtuple("Case", "ecx edx word1 out1 out2 field1 field2")


class FatalPath(RuntimeError):
    """The internal-error exit was reached, which game.exe never returns from."""


class Rig:
    """Runs one case against the real code with the four callees replaced."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        self.struct = machine.alloc(BLOCK)
        machine.hook(PAIR, self.on_pair, 4)
        machine.hook(ASSERT, self.on_assert, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 0)

    def on_pair(self, current):
        self.events.append(("pair", current.arg(0), current.arg(1),
                            current.arg(2), current.arg(3)))
        return PAIR_ANSWER

    def on_assert(self, current):
        self.events.append(("assert", current.arg(0)))
        return ASSERT_RET

    def on_report(self, current):
        self.events.append(("report", current.arg(0), current.arg(1), current.arg(2)))
        return 0

    def on_exit(self, current):
        self.events.append(("exit", current.arg(0)))
        raise FatalPath("crt_exit ran")

    def run(self, case):
        machine = self.machine
        machine.w32(self.struct + FIELD_ONE, case.field1)
        machine.w32(self.struct + FIELD_TWO, case.field2)
        self.events = []
        self.case = case
        try:
            answer = machine.call(ADDR, case.word1, case.out1, case.out2,
                                  ecx=case.ecx, edx=case.edx, limit=LIMIT)
        except FatalPath:
            return None, list(self.events), True
        return answer, list(self.events), False


def model(case, mutation):
    """What the call leaves, from the case's inputs alone."""
    events = []
    object_ptr = 0 if mutation == "object_check_dropped" else case.ecx
    out_one = 0 if mutation == "out_one_check_dropped" else case.out1
    out_two = 0 if mutation == "out_two_check_dropped" else case.out2
    order = [("out_two", out_two, LINE_OUT_TWO), ("out_one", out_one, LINE_OUT_ONE)] \
        if mutation == "checks_reordered" else \
        [("out_one", out_one, LINE_OUT_ONE), ("out_two", out_two, LINE_OUT_TWO)]
    checks = [("object", object_ptr, LINE_OBJECT)] + order
    for _name, pointer, line in checks:
        if pointer != 0:
            continue
        line_word = line
        if mutation == "line_one_wrong":
            line_word = LINE_ECHO
        elif mutation == "line_two_wrong":
            line_word = LINE_OBJECT
        elif mutation == "line_three_wrong":
            line_word = LINE_OUT_ONE
        events.append(("assert", line_word))
        if mutation != "report_dropped":
            tag = OTHER_TAG if mutation == "tag_wrong" else TAG
            events.append(("report", tag, ASSERT_RET, line_word))
        events.append(("exit", 0 if mutation == "exit_value_wrong" else 0xFFFFFFFF))
        return None, events, True
    first = case.field2 if mutation == "sum_a_field_wrong" else case.field1
    addend = case.word1 if mutation == "sum_a_addend_wrong" else case.edx
    second = case.field1 if mutation == "sum_b_field_wrong" else case.field2
    a = (first + addend) & 0xFFFFFFFF
    b = (second + case.word1) & 0xFFFFFFFF
    out_a, out_b = (case.out2, case.out1) if mutation == "outputs_swapped" else (case.out1, case.out2)
    events.append(("pair", a, b, out_a, out_b))
    return PAIR_ANSWER, events, False


def compare(number, case, got, want):
    """got is (answer, events, fatal) from the real code, want the model's."""
    if got[1] != want[1]:
        raise SystemExit(f"case {number}: call log {got[1]}, want {want[1]}")
    if got[2] != want[2]:
        raise SystemExit(f"case {number}: exit reached {got[2]}, want {want[2]}")
    if got[0] != want[0]:
        raise SystemExit(f"case {number}: answer "
                         f"{got[0] if got[0] is None else hex(got[0])}, want "
                         f"{want[0] if want[0] is None else hex(want[0])}")


def fixed_cases():
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    return [
        Case(STRUCT, 7, 9, 0x30000000, 0x40000000, 11, 13),   # a good call
        Case(0, 7, 9, 0x30000000, 0x40000000, 11, 13),            # the ECX input is null
        Case(STRUCT, 7, 9, 0, 0x40000000, 11, 13),            # the second stack word is null
        Case(STRUCT, 7, 9, 0x30000000, 0, 11, 13),            # the third stack word is null
        Case(STRUCT, 7, 9, 0, 0, 11, 13),                     # both pointers null: the order
        Case(0, 7, 9, 0, 0x40000000, 11, 13),                     # the first two checks: the order
    ]


def random_cases(rng, n):
    """Random inputs, with the three checked values null in one case in four so
    each site runs often. ECX is the stand-in struct so the body reads the two
    fields the model sets."""
    def checked():
        return 0 if rng.random() < 0.25 else STRUCT

    return [Case(checked(), rng.getrandbits(32), rng.getrandbits(32), checked(), checked(),
                 rng.getrandbits(32), rng.getrandbits(32)) for _ in range(n)]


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
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (view_pair_sum_dispatch)")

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