# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_005011f0 (control6_key_trigger) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python control6_key_trigger.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005011f0

FUN_005011f0 takes one stack word, the D2Win message record d2win-messages.md
describes (+0 the window, +4 the message, +8 wParam), and returns with `ret 4`.
It reads the window out of the record and requires its type word at +0 to be 6,
which is the type the constructor FUN_00501290 builds; anything else takes the
assert at ".\Src\D2WinMain.cpp" line 0x259 and the fatal exit. It then answers 0
when the message is 0x102 (WM_CHAR, the code row 7 of the message table passes
to FUN_004f9b60), when the window's word at +0x50 differs from the record's
wParam, or when the window keeps no callback at +0x24.

Otherwise it stores 1 at +0x4c, requires the callback depth DAT_007d55c4 to be
above 0 (line 0x263 otherwise, after +0x4c is already 1), calls the +0x24
callback with the record and keeps its answer. When the window also keeps a
+0x28 callback it raises DAT_007d55c4 by one, calls that callback with the
address of a stack word holding the record's window read again after the first
call, lowers the depth by one and returns the first callback's answer.

The constructor FUN_00501290 stores its sixth argument at +0x50 and puts this
function at +0x30 when that argument is non-zero, so the +0x50 word is the one
key the control listens for. Its callers are FUN_0043fc20, FUN_00441b70 (the
chat front end, as names.tsv reads control6_set_5c) and FUN_004f93c0.

The oracle builds a record and a control block, plants two stub callbacks in
their own memory, seeds DAT_007d55c4, and compares the call log (which callback
ran, the argument it got, the depth it saw), the answer in EAX, the depth the
call leaves and both blocks byte for byte. One fixed case has the +0x24 stub
store another window in the record, which is what tells the re-read at 0x50125d
apart from the window the function loaded into ESI at 0x5011fc.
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
ADDR = 0x5011F0
TYPE = 6                   # the type word the control's +0 must hold
MSG_CHAR = 0x102           # WM_CHAR: the message this handler steps aside for
OFF_TYPE = 0x00
OFF_MSG = 0x04
OFF_WPARAM = 0x08
OFF_DOWN = 0x24            # the callback called with the record
OFF_UP = 0x28              # the callback called with a pointer to the window
OFF_FLAG = 0x4C            # the word set to 1 before the first callback
OFF_KEY = 0x50             # the key the control listens for
DEPTH_GLOBAL = 0x7D55C4    # the depth of callbacks running
LINE_TYPE = 0x259
LINE_DEPTH = 0x263
GUARD = 64
REC_SIZE = 0x10
CTL_SIZE = 0x80
SPAN = GUARD + REC_SIZE + GUARD + CTL_SIZE + GUARD
LIMIT = 200_000

MUTATIONS = (
    "type_check_removed",     # a window of another type runs the callbacks too
    "char_msg_not_skipped",   # WM_CHAR runs the callbacks
    "key_match_ignored",      # the record's wParam need not match +0x50
    "key_off_by_one",         # the match tests wParam + 1
    "down_null_ignored",      # the +0x24 callback runs with no callback stored
    "flag_not_set",           # +0x4c keeps its old word
    "flag_set_early",         # +0x4c is set on the paths that step aside
    "depth_check_removed",    # the depth assert is skipped
    "depth_not_raised",       # the +0x28 callback sees the depth untouched
    "depth_not_lowered",      # the depth stays raised after the +0x28 callback
    "down_result_dropped",    # the answer stays 0 whatever the callback returned
    "down_arg_is_control",    # the +0x24 callback is handed the control
    "up_before_down",         # the log lists the +0x28 callback first
    "box_stale",              # the pointer word holds the window from ESI
)

Case = namedtuple("Case", "type_value msg key wparam down up down_value depth swap")


class Fatal(Exception):
    """game.exe's fatal exit, carrying the assert line it recorded."""

    def __init__(self, value):
        super().__init__(value)
        self.value = value


def fixed_cases(stubs):
    """The cases that pin each claim; the mutation check has to catch its defects
    here so `--count 1` proves the same thing as the default run."""
    down, up = stubs
    return [
        # the whole path: both callbacks, the answer carried back, the depth restored
        Case(TYPE, 0x100, 0x41, 0x41, down, up, 7, 1, False),
        # a window of another type takes the assert at line 0x259
        Case(5, 0x100, 0x41, 0x41, down, up, 7, 1, False),
        # WM_CHAR steps aside even with the key matching and both callbacks stored
        Case(TYPE, MSG_CHAR, 0x41, 0x41, down, up, 7, 1, False),
        # wParam one below the key: the match is an equality, so this steps aside
        Case(TYPE, 0x100, 0x41, 0x40, down, up, 7, 1, False),
        # no +0x24 callback: 0 back, +0x4c left alone, and the depth assert not reached
        Case(TYPE, 0x100, 0x41, 0x41, 0, up, 7, 1, False),
        Case(TYPE, 0x100, 0x41, 0x41, 0, up, 7, 0, False),
        # no +0x28 callback: the first callback's answer still comes back
        Case(TYPE, 0x100, 0x41, 0x41, down, 0, 3, 1, False),
        # the depth at 0 takes the assert at line 0x263, +0x4c already 1
        Case(TYPE, 0x100, 0x41, 0x41, down, up, 7, 0, False),
        # the depth is signed: -1 fails the same check
        Case(TYPE, 0x100, 0x41, 0x41, down, up, 7, 0xFFFFFFFF, False),
        # the first callback swaps the record's window: the pointer word gets the new one
        Case(TYPE, 0x100, 0x41, 0x41, down, up, 7, 2, True),
        # a deep depth is carried through and back
        Case(TYPE, 0x100, 0x41, 0x41, down, up, 0x5A5A5A5A, 5, False),
    ]


def random_cases(rng, n, stubs):
    """Random shapes. Four cases in five carry the type 6 so the callback paths see
    varied keys, depths and callback pairs; the rest draw a random type, which
    takes the assert."""
    down, up = stubs
    out = []
    for _ in range(n):
        kind = TYPE if rng.random() < 0.8 else rng.getrandbits(32)
        key = rng.getrandbits(16)
        wparam = key if rng.random() < 0.7 else rng.getrandbits(16)
        out.append(Case(
            kind,
            MSG_CHAR if rng.random() < 0.15 else rng.getrandbits(16),
            key, wparam,
            down if rng.random() < 0.85 else 0,
            up if rng.random() < 0.8 else 0,
            rng.getrandbits(32),
            rng.choice((0, 1, 1, 2, 3, 0x7FFFFFFF, 0xFFFFFFFF)),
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
    guard bands, and a second window the first callback can store."""


class Budget(Exception):
    """The guest ran out of instruction budget before its return stub."""


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.state = None
        self.lines = []
        stubs = machine.alloc(32, zero=False)
        machine.hook(stubs, self.on_down, 1)
        machine.hook(stubs + 16, self.on_up, 1)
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

    def on_down(self, current):
        record = current.arg(0)
        ctl = current.r32(record)                    # the record's first dword is the control
        self.events.append(("down", record, current.r32(DEPTH_GLOBAL),
                            current.r32(ctl + OFF_FLAG)))
        if self.state.swap:
            current.w32(record, self.place.other)
        return self.state.down_value

    def on_up(self, current):
        self.events.append(("up", current.r32(current.arg(0)), current.r32(DEPTH_GLOBAL)))
        return 0

    def image(self, case, flag, swapped):
        """The bytes the span should hold after the call: the case's inputs with
        the flag and the swapped window written where the model says."""
        rec = bytearray(sentinel(7, REC_SIZE))
        put(rec, OFF_MSG, case.msg)
        put(rec, OFF_WPARAM, case.wparam)
        put(rec, 0, self.place.other if swapped else self.place.ctl)
        ctl = bytearray(sentinel(101, CTL_SIZE))
        put(ctl, OFF_TYPE, case.type_value)
        put(ctl, OFF_DOWN, case.down)
        put(ctl, OFF_UP, case.up)
        put(ctl, OFF_FLAG, 0)
        put(ctl, OFF_KEY, case.key)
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
            answer = machine.call(ADDR, place.rec, limit=LIMIT)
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

    aside_char = case.msg == MSG_CHAR
    if mutation == "char_msg_not_skipped":
        aside_char = False
    aside_key = case.key != case.wparam
    if mutation == "key_match_ignored":
        aside_key = False
    elif mutation == "key_off_by_one":
        aside_key = case.key != case.wparam + 1
    no_down = case.down == 0
    if mutation == "down_null_ignored":
        no_down = False

    if aside_char or aside_key or no_down:
        return (0, 0, mutation == "flag_set_early", depth, [], False)

    flag = mutation != "flag_not_set"
    shown = depth - 0x1_0000_0000 if depth >= 0x8000_0000 else depth
    if shown <= 0 and mutation != "depth_check_removed":     # the check is a signed jg
        return (LINE_DEPTH, 0, True, depth, [], False)

    log = [("down", place.ctl if mutation == "down_arg_is_control" else place.rec, depth,
            1 if flag else 0)]
    swapped = case.swap
    box = place.other if swapped else place.ctl
    if mutation == "box_stale":
        box = place.ctl
    if case.up:
        log.append(("up", box, depth if mutation == "depth_not_raised" else depth + 1))
        if mutation == "up_before_down":
            log.reverse()
    answer = 0 if mutation == "down_result_dropped" else case.down_value
    left = depth + 1 if mutation == "depth_not_lowered" else depth
    return (0, answer, flag, left, log, swapped)


def compare(rig, number, case, got, want, mutation):
    """got is Rig.run's result, want the model's. Raises on the first difference."""
    kind = got[0]
    if kind == "budget":
        raise Budget(f"case {number}: the call ran out of budget instead of returning")
    if want[0]:
        if kind != "fatal":
            raise SystemExit(f"case {number} type={case.type_value:#x} msg={case.msg:#x}: "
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
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (control6_key_trigger)")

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