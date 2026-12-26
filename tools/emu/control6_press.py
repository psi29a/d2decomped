# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00500ab0 (control6_press) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python control6_press.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00500ab0

FUN_00500ab0 takes the D2Win message record in ECX (d2win_esc_key_handler.md:
the Esc handler writes `[msg] = DAT_007d55d0` and calls it with ECX = msg) and
returns with a plain `ret`: no stack argument, nothing popped. It reads the
control out of the record and requires its type word at +0 to be 6, the type
the constructor FUN_00501290 builds; anything else takes the assert at line
0xbc (d2win-messages.md "it presses it with FUN_00500ab0. That function asserts
type 6"), the diagnostic in the empty string DAT_0x6cc837, and the fatal exit.

Otherwise it reads the +0x24 callback of the control: when that word is zero
the function answers with the zero it loaded and runs nothing else - the +0x28
callback waits behind the +0x24 one, not beside it. With a callback stored it
sets +0x4c to 1, calls the callback with the record itself (ECX still holds
it), and keeps the answer in EAX. When the control also keeps a +0x28 callback
it raises the callback depth DAT_007d55c4 by one - there is no minimum-depth
check here, unlike the key handler FUN_005011f0 - writes the record's control
word read again after the first call into a stack slot and calls the +0x28
callback with that slot (its own ECX points at it too), lowers the depth back,
and answers with the second callback's answer, not the first one's.

The oracle builds a record and a control block, plants two stub callbacks in
their own memory, seeds DAT_007d55c4, and compares the call log (which
callback ran, the argument it got, the depth it saw), the answer in EAX, the
depth the call leaves, both blocks byte for byte, and the final record word.
One fixed case has the +0x24 stub store another control in the record, which
is what tells the re-read at 0x500af7 apart from the pointer the function
loaded into ESI at 0x500aba.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x500AB0
TYPE = 6                   # the type word the control's +0 must hold
OFF_TYPE = 0x00
OFF_PRESS = 0x24           # the callback called with the record
OFF_RELEASE = 0x28         # the callback called with a stack slot holding the control
OFF_FLAG = 0x4C            # the word set to 1 before the press callback
DEPTH_GLOBAL = 0x7D55C4    # the depth of callbacks running (no minimum here)
LINE_TYPE = 0xBC
GUARD = 64
REC_SIZE = 0x10            # only +0 (the control) is read or written
CTL_SIZE = 0x60
SPAN = GUARD + REC_SIZE + GUARD + CTL_SIZE + GUARD
LIMIT = 200_000

MUTATIONS = (
    "type_check_removed",     # a control of another type runs the callbacks too
    "press_null_ignored",     # both callbacks run with no press callback stored
    "flag_not_set",           # +0x4c keeps its old word
    "press_answer_dropped",   # the answer stays 0 when only the press callback ran
    "release_answer_dropped", # the first callback's answer comes back, not the second's
    "record_stale",           # the slot holds the pointer loaded before the press call
    "depth_not_raised",       # the release callback sees the depth untouched
    "depth_not_lowered",      # the depth stays raised after the release callback
)

Case = namedtuple("Case", "type_value press release press_value release_value depth swap")


class Fatal(Exception):
    """game.exe's fatal exit, carrying the assert line it recorded."""

    def __init__(self, value):
        super().__init__(value)
        self.value = value


def fixed_cases(stubs):
    """The cases that pin each claim; the mutation check has to catch its defects
    here so `--count 1` proves the same thing as the default run."""
    press, release = stubs
    return [
        # the whole path: both callbacks, the second answer coming back, depth restored
        Case(TYPE, press, release, 7, 9, 1, False),
        # a control of another type takes the assert at line 0xbc
        Case(5, press, release, 7, 9, 1, False),
        # no +0x24 callback: the zero it loaded is the answer and nothing runs
        Case(TYPE, 0, release, 7, 9, 1, False),
        # no +0x28 callback: the press callback's answer still comes back
        Case(TYPE, press, 0, 3, 9, 1, False),
        # a depth of 0 passes: there is no minimum-depth check here
        Case(TYPE, press, release, 8, 2, 0, False),
        # the depth wraps: the release callback sees 0 and the call leaves -1
        Case(TYPE, press, release, 4, 6, 0xFFFFFFFF, False),
        # the first callback swaps the record's control: the slot gets the new one
        Case(TYPE, press, release, 7, 9, 1, True),
    ]


def random_cases(rng, n, stubs):
    """Random shapes. Four cases in five carry the type 6 so the callback paths
    see varied callback pairs, answers and depths; the rest draw a random type,
    which takes the assert."""
    press, release = stubs
    out = []
    for _ in range(n):
        kind = TYPE if rng.random() < 0.8 else rng.getrandbits(32)
        out.append(Case(
            kind,
            press if rng.random() < 0.85 else 0,
            release if rng.random() < 0.7 else 0,
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice((0, 1, 2, 3, 0x7FFFFFFF, 0xFFFFFFFF)),
            rng.random() < 0.25,
        ))
    return out


def sentinel(seed, size):
    """Non-zero filler, so a write anywhere in a block shows up."""
    return bytes(((i * 31 + seed) % 251) or 0x5B for i in range(size))


def put(block, offset, value):
    block[offset:offset + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")


class Place(namedtuple("Place", "base rec ctl other")):
    """Where the buffers live: the record and the control inside one span with
    guard bands, and a second control the press callback can store."""


class Budget(Exception):
    """The guest ran out of instruction budget before its return stub."""


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.state = None
        self.lines = []
        stubs = machine.alloc(32, zero=False)
        machine.hook(stubs, self.on_press, 1)
        machine.hook(stubs + 16, self.on_release, 1)
        self.stubs = (stubs, stubs + 16)
        machine.hook(0x408090, self.on_line, 0)      # the assert's line, no value needed
        machine.hook(0x408A60, lambda current: 0, 0)
        machine.hook(0x681E09, self.on_fatal, 0)
        self.depth_saved = machine.r32(DEPTH_GLOBAL)
        base = machine.alloc(SPAN)
        self.place = Place(base, base + GUARD, base + GUARD + REC_SIZE + GUARD,
                           machine.alloc(CTL_SIZE))
        machine.mu.mem_write(self.place.other, sentinel(211, CTL_SIZE))

    def on_line(self, current):
        self.lines.append(current.arg(0))
        return 0

    def on_fatal(self, current):
        raise Fatal(self.lines[-1] if self.lines else -1)

    def on_press(self, current):
        record = current.arg(0)
        ctl = current.r32(record)                    # the record's first dword is the control
        self.events.append(("press", record, current.r32(DEPTH_GLOBAL),
                            current.r32(ctl + OFF_FLAG)))
        if self.state.swap:
            current.w32(record, self.place.other)
        return self.state.press_value

    def on_release(self, current):
        self.events.append(("release", current.r32(current.arg(0)),
                            current.r32(DEPTH_GLOBAL)))
        return self.state.release_value

    def image(self, case, flag, swapped):
        """The bytes the span should hold after the call: the case's inputs with
        the flag and the swapped control written where the model says."""
        rec = bytearray(sentinel(7, REC_SIZE))
        put(rec, 0, self.place.other if swapped else self.place.ctl)
        ctl = bytearray(sentinel(101, CTL_SIZE))
        put(ctl, OFF_TYPE, case.type_value)
        put(ctl, OFF_PRESS, case.press)
        put(ctl, OFF_RELEASE, case.release)
        put(ctl, OFF_FLAG, 0)
        if flag:
            put(ctl, OFF_FLAG, 1)
        return (sentinel(3, GUARD) + bytes(rec) + sentinel(5, GUARD)
                + bytes(ctl) + sentinel(9, GUARD))

    def run(self, case):
        """One call against the real code. Returns (kind, ...) plus the log."""
        machine = self.machine
        place = self.place
        machine.mu.mem_write(place.base, self.image(case, False, False))
        machine.w32(DEPTH_GLOBAL, case.depth)
        self.events = []
        self.lines = []
        self.state = case
        try:
            answer = machine.call(ADDR, ecx=place.rec, limit=LIMIT)
        except Fatal as err:
            return ("fatal", err.value, list(self.events), machine.r32(DEPTH_GLOBAL))
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            return ("budget", 0, list(self.events), machine.r32(DEPTH_GLOBAL))
        return ("ok", answer, list(self.events), machine.r32(DEPTH_GLOBAL))


def model(case, mutation, place):
    """What the call leaves, from the case's inputs alone.
    Returns (fatal line, answer, flag, depth left, log, swapped)."""
    depth = case.depth
    if case.type_value != TYPE and mutation != "type_check_removed":
        return (LINE_TYPE, 0, False, depth, [], False)

    no_press = case.press == 0 and mutation != "press_null_ignored"
    if no_press:
        # the function answers with the zero +0x24 word it loaded; neither callback runs
        return (0, 0, False, depth, [], False)

    flag = mutation != "flag_not_set"
    log = [("press", place.rec, depth, 1 if flag else 0)]
    answer = case.press_value
    if mutation == "press_answer_dropped" and case.release == 0:
        answer = 0
    box = place.other if case.swap else place.ctl
    if mutation == "record_stale":
        box = place.ctl                        # the pointer loaded before the press call ran
    raised = (depth + 1) & 0xFFFFFFFF          # the dword wraps like the guest's does
    left = depth
    if case.release:
        log.append(("release", box, depth if mutation == "depth_not_raised" else raised))
        answer = case.press_value if mutation == "release_answer_dropped" else case.release_value
        left = raised if mutation == "depth_not_lowered" else depth
    return (0, answer, flag, left, log, case.swap)


def compare(rig, number, case, got, want, mutation):
    """got is Rig.run's result, want the model's. Raises on the first difference."""
    kind = got[0]
    if kind == "budget":
        raise Budget(f"case {number}: the call ran out of budget instead of returning")
    if want[0]:
        if kind != "fatal":
            raise SystemExit(f"case {number} type={case.type_value:#x}: "
                             f"returned where the code asserts")
        if got[1] != want[0]:
            raise SystemExit(f"case {number}: assert at line {got[1]:#x}, want {want[0]:#x}")
    elif kind != "ok":
        raise SystemExit(f"case {number}: assert at line {got[1]:#x} where the code returns")
    if got[2] != want[4]:
        raise SystemExit(f"case {number}: call log {got[2]}, want {want[4]}")
    if got[3] != want[3]:
        raise SystemExit(f"case {number}: depth left at {got[3]:#x}, want {want[3]:#x}")
    if kind == "ok" and got[1] != want[1]:
        raise SystemExit(f"case {number}: answer {got[1]:#x}, want {want[1]:#x}")
    want_bytes = rig.image(case, want[2], want[5])
    region = rig.machine.read(rig.place.base, SPAN)
    if region != want_bytes:
        idx = next(k for k in range(len(region)) if region[k] != want_bytes[k])
        raise SystemExit(f"case {number}: memory differs at offset {idx:#x} of the span: "
                         f"got={region[idx]:#02x} want={want_bytes[idx]:#02x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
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
    fixed = fixed_cases(rig.stubs)
    rng = random.Random(args.seed)
    cases = list(fixed) + random_cases(rng, args.count - len(fixed), rig.stubs)

    def check(number, case, mutation):
        got = rig.run(case)
        want = model(case, mutation, rig.place)
        compare(rig, number, case, got, want, mutation)

    try:
        for number, case in enumerate(cases):
            check(number, case, None)
    except SystemExit:
        rig.machine.w32(DEPTH_GLOBAL, rig.depth_saved)
        raise
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (control6_press)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except Budget as err:
                    rig.machine.w32(DEPTH_GLOBAL, rig.depth_saved)
                    raise SystemExit(f"FAIL {err}") from None
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                rig.machine.w32(DEPTH_GLOBAL, rig.depth_saved)
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")
    rig.machine.w32(DEPTH_GLOBAL, rig.depth_saved)


if __name__ == "__main__":
    main()