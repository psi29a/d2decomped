#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0043e9d0 (chatdlg_stack_push) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python chatdlg_stack_push.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043e9d0

FUN_0043e9d0 takes the table entry in EAX (80 bytes, 0x43e9d0..0x43ea1f).
Its callers build ChatDlg's message boxes (chatdlg.md): entries at
0x70ce50 + EAX x 0x30 describe controls, and `chatdlg_stack_free`
(FUN_0043ea20) later frees whatever it pushed. Measured body:

1. DAT_0077bbe8 is the screen's control-stack count; at 0x20 or above the
   stack is full and the fatal path reports assertion line 0x1475 (string
   0x6cc837) through `assert_caller_address`/report and exits -1.
2. Otherwise the entry's descriptor address goes to the control constructor
   FUN_004f93c0, which returns the control; it is stored at slot[count] of
   DAT_0077ada8, the count grows by one and EAX answers with the control.

## The oracle

Each case seeds the count, zeroes the slots and calls with a planted entry;
the observations are EAX (on paths that answer), the recorded constructor
argument and line number, the exit code and report of the fatal path, the
count after the call and every nonzero slot. Mutants `bound_off_by_one`,
`wrong_descriptor_stride`, `store_at_new_index`, `skip_count_increment`,
`wrong_assert_line` and `wrong_exit_code` plant model faults; each is caught
at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x43E9D0
NAME = "chatdlg_stack_push"
CONSTRUCT = 0x4F93C0          # the control constructor: one stack word, the descriptor
ASSERT_CALLER = 0x408090      # assert_caller_address(line)
REPORT = 0x408A60             # reports the assertion
FATAL_EXIT = 0x681E09         # exits the process
TABLE = 0x70CE50              # one 0x30-byte descriptor per entry
STRIDE = 0x30
SLOTS = 0x77ADA8              # the control stack: DAT_0077ada8 + count*4
COUNT = 0x77BBE8              # its occupancy, full at 0x20
FULL = 0x20
SLOT_WORDS = FULL             # slots observed: 0x77ada8 .. 0x77bde7
ASSERT_STR = 0x6CC837
ASSERT_LINE = 0x1475
CONTROL = 0xD2C0DE            # what the hooked constructor answers
CALLER_RET = 0xC0FFEE         # what the hooked assert_caller_address answers
REPORT_RET = 5                # what the hooked report leaves in EAX on the fatal path
LIMIT = 5000
STOCK = ("83 3d e8 bb 77 00 20" "7c 1f" "68 75 14 00 00" "e8 ad 96 fc ff"
         "50" "68 37 c8 6c 00" "e8 72 a0 fc ff" "83 c4 0c" "6a ff"
         "e8 11 34 24 00" "8d 04 40" "c1 e0 04" "05 50 ce 70 00" "50"
         "e8 b7 a9 0b 00" "8b 0d e8 bb 77 00" "89 04 8d a8 ad 77 00"
         "83 c1 01" "89 0d e8 bb 77 00" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case seeds the count and pushes one entry."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.line = None
        self.report = None
        self.exited = False
        self.exit_code = None
        self.call_arg = None

        def on_construct(e):
            self.call_arg = e.arg(0)
            return CONTROL

        def on_caller(e):
            self.line = e.arg(0)
            return CALLER_RET

        def on_report(e):
            self.report = (e.arg(0), e.arg(1))
            return REPORT_RET

        def on_exit(e):
            self.exited = True
            self.exit_code = e.arg(0)
            e.mu.emu_stop()
            return 0

        machine.hook(CONSTRUCT, on_construct, 1)
        machine.hook(ASSERT_CALLER, on_caller, 1)
        machine.hook(REPORT, on_report, 1)
        machine.hook(FATAL_EXIT, on_exit, 1)

    def run(self, case):
        (entry, count) = case
        machine = self.machine
        self.line = None
        self.report = None
        self.exited = False
        self.exit_code = None
        self.call_arg = None
        machine.w32(COUNT, count & 0xFFFFFFFF)
        machine.mu.mem_write(SLOTS, b"\0" * (4 * SLOT_WORDS))
        result = machine.call(ADDR, regs={"EAX": entry}, limit=LIMIT)
        slots = tuple((index, machine.r32(SLOTS + 4 * index))
                      for index in range(SLOT_WORDS) if machine.r32(SLOTS + 4 * index))
        observation = {"call_arg": self.call_arg,
                       "line": self.line, "report": self.report,
                       "exit_code": self.exit_code,
                       "count_after": machine.r32(COUNT), "slots": slots}
        if not self.exited:
            # A stopped case never answers; EAX there is only the exit hook's own.
            observation["eax"] = result & 0xFFFFFFFF
        return observation


def model(rig, case, mutation=None):
    """What FUN_0043e9d0 should answer: the push it makes or the fatal report."""
    (entry, count) = case
    full = count >= FULL - 1 if mutation == "bound_off_by_one" else count >= FULL
    observation = {"call_arg": None, "line": None, "report": None, "exit_code": None,
                   "count_after": count & 0xFFFFFFFF, "slots": ()}
    if full:
        # A fatal case answers nothing; EAX there is only the exit hook's own.
        line = ASSERT_LINE + 1 if mutation == "wrong_assert_line" else ASSERT_LINE
        observation.update(line=line, report=(ASSERT_STR, CALLER_RET),
                           exit_code=0 if mutation == "wrong_exit_code" else 0xFFFFFFFF)
    else:
        stride = STRIDE + 0x10 if mutation == "wrong_descriptor_stride" else STRIDE
        observation["call_arg"] = (TABLE + entry * stride) & 0xFFFFFFFF
        slot = count + 1 if mutation == "store_at_new_index" else count
        grown = count if mutation == "skip_count_increment" else count + 1
        observation.update(eax=CONTROL, count_after=grown & 0xFFFFFFFF,
                           slots=((slot & 0xFFFFFFFF, CONTROL),))
    return observation


def fixed_cases():
    """(entry, count): message-box entries, the last free slot and two full stacks."""
    return [
        (0x21, 0),            # a fresh stack: the one-line box goes to slot 0
        (0x22, 3),            # an occupied stack: the button lands above it
        (0x24, FULL - 1),     # the last free slot: count reaches 0x20
        (0x23, FULL),         # a full stack: the fatal report and exit -1
        (0x27, FULL + 5),     # far past full: the same fatal path
    ]


def random_case(rng):
    entry = rng.choice((rng.getrandbits(6), 0x21, 0x24)) & 0xFFFFFFFF
    count = rng.choice((rng.getrandbits(6), FULL - 1, FULL, FULL + rng.getrandbits(3)))
    return (entry, count & 0xFFFFFFFF)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        if got.keys() != want.keys():
            return (f"case {number} FUN_{ADDR:08x} inputs={case!r} keys: "
                    f"got={sorted(got)} want={sorted(want)}")
        for key in sorted(got):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("bound_off_by_one", "wrong_descriptor_stride", "store_at_new_index",
             "skip_count_increment", "wrong_assert_line", "wrong_exit_code")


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