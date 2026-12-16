# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004faec0 (game_data_archives_open) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python game_data_archives_open.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004faec0

1. FUN_004faec0 (0x4faec0..0x4fb008, 328 bytes, `RET 8`) takes `ECX` a key,
   `EDX` a handle and two stack words: a path and a pointer the body reads
   `+0x211` from. It is one of the game-data archive openers switches.md
   places next to `FUN_004fab90` and `FUN_004fad10`, and it leaves its five
   archive handles in the globals `0x7d5610`, `0x7d5628`, `0x7d5604`,
   `0x7d5618` and `0x7d562c`.
2. `FUN_00406d20` (`get_74c82c`, unnamed-frontier.md) nonzero clears both
   the key and the handle. `0x7d562c` is cleared before anything else runs.
3. `FUN_00408f20`, the expansion check, answers 0 and the body takes the
   short road: two opens of the path (`FUN_00517332`,
   archive_open_with_retry) into `0x7d5610` and `0x7d5628`, the two other
   globals cleared, and 1 when both handles came back.
4. The expansion check answering 1 and the stack pointer 0 also take the
   long road: five opens, the first two of a null path with the 0x3e8
   timeout and the last three of the path with the handle as their second
   word and the 0xbb8 timeout. The stack pointer runs its `+0x211` entry
   first, and an answer of 0 sends the body down the short road.
5. The five handles are then weighed in the order `0x7d5610`, `0x7d5628`,
   `0x7d5604`, `0x7d5618` and the last open's own return: a zero anywhere
   runs `FUN_004fad70` (which closes `0x7d5628` and `0x7d5610` through
   `FUN_005173ac`) and answers 0, and a clean set answers 1.

## The oracle

The five helpers are the oracle's: `FUN_00406d20` and `FUN_00408f20` answer
scripted values, `FUN_00517332` records the archive object, the path, the two
stack words and hands back a scripted handle per call, `FUN_004fad70` is
recorded as the teardown, and the `+0x211` entry of the stack pointer is a stub
slot that records and answers a scripted value. Each case compares the ordered
events, the answer and the five globals against an input-only model. The fixed
cases cover both roads, each of the five zero handles, the key cleared by
`get_74c82c` and the pointer's three answers. The five globals are poisoned
before each run, so a road that leaves one alone shows it. Eighteen planted
bugs are checked: the `get_74c82c` clearing and the entry clearing dropped, the
expansion check ignored, the pointer's call and its answer dropped and a null
pointer taking the short road, the open order and the archive objects moved,
two globals swapped and a handle stored in the wrong one, the null path and the
key word dropped, both timeouts swapped, the short road's words and its
clearing moved, the teardown dropped and the failure answering 1.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FAEC0
NAME = "game_data_archives_open"

MPQ_FLAG = 0x406D20           # FUN_00406d20 (get_74c82c)
EXPANSION = 0x408F20          # FUN_00408f20, the expansion check
ARCHIVE_OPEN = 0x517332       # FUN_00517332 (archive_open_with_retry)
TEARDOWN = 0x4FAD70           # FUN_004fad70, closes the handles it finds
UI_ENTRY = 0x211              # the entry of the stack pointer the body runs
UI_SIZE = 0x300
SLOT_A, SLOT_B = 0x7D5610, 0x7D5628    # the two the short road fills
SLOT_C, SLOT_D, SLOT_E = 0x7D5604, 0x7D5618, 0x7D562C
SLOTS = (SLOT_A, SLOT_B, SLOT_C, SLOT_D, SLOT_E)
OBJECTS = (0x6DC77C, 0x6DC7B4, 0x6DC7A4, 0x6DC798, 0x6DC788)   # the five `this`
SHORT_TIME, LONG_TIME = 0x3E8, 0xBB8
POISON = 0x5E5E5E5E          # what the globals hold before a run
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """One emulator for many runs; the five helpers and the pointer's entry
    are the oracle's, and the body runs as game.exe wrote it."""

    def __init__(self, machine):
        self.machine = machine
        self.trace = []
        self.ui = machine.alloc(UI_SIZE)
        self.mpq_flag = 0
        self.expansion = 1
        self.ui_answer = 1
        self.handles = []
        stub = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[stub] = ("ui_check", self.ui_check)
        machine.w32(self.ui + UI_ENTRY, stub)

    def install(self):
        m = self.machine
        m.hook(MPQ_FLAG, self.mpq, 0)
        m.hook(EXPANSION, self.expansion_check, 0)
        m.hook(ARCHIVE_OPEN, self.open, 2)
        m.hook(TEARDOWN, self.teardown, 0)

    def mpq(self, e):
        self.trace.append(("mpq",))
        return _u32(self.mpq_flag)

    def expansion_check(self, e):
        self.trace.append(("expansion",))
        return _u32(self.expansion)

    def ui_check(self, e):
        self.trace.append(("ui", _u32(e.mu.reg_read(UC_X86_REG_ECX))))
        return (_u32(self.ui_answer), 0)

    def open(self, e):
        this = _u32(e.mu.reg_read(UC_X86_REG_ECX))
        path = _u32(e.mu.reg_read(UC_X86_REG_EDX))
        first, second = _u32(e.arg(0)), _u32(e.arg(1))
        self.trace.append(("open", this, path, first, second))
        index = sum(1 for row in self.trace if row[0] == "open") - 1
        handle = self.handles[index] if index < len(self.handles) else 0
        return _u32(handle)

    def teardown(self, e):
        self.trace.append(("teardown",))
        return 0

    def run(self, cfg):
        m = self.machine
        del self.trace[:]
        self.mpq_flag = cfg["mpq_flag"]
        self.expansion = cfg["expansion"]
        self.ui_answer = cfg["ui_answer"]
        self.handles = cfg["handles"]
        for slot in SLOTS:
            m.w32(slot, POISON)
        ret = m.call(FUNC, cfg["path"], cfg["ui"], ecx=cfg["key"], edx=cfg["handle"],
                     limit=CALL_LIMIT)
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        # the body's RET 8 pops its two stack words, so the stack ends where
        # the call started it
        want = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != want:
            raise SystemExit(f"FUN_{FUNC:08x} left the stack dirty: {esp:08x} "
                             f"(want {want:08x})")
        slots = tuple(m.r32(slot) for slot in SLOTS)
        return ret, list(self.trace), slots


def self_check(machine):
    """The four helper entries the oracle replaces hold code."""
    for name, addr in (("get_74c82c", MPQ_FLAG), ("the expansion check", EXPANSION),
                       ("archive_open_with_retry", ARCHIVE_OPEN),
                       ("the teardown", TEARDOWN)):
        first = machine.read(addr, 1)
        if first == b"\x00":
            raise SystemExit(f"{name} at {addr:#x} holds no code")


def build(machine, seed, block, **overrides):
    """A key, a handle, a path, a pointer and the handles the opens hand back."""
    rng = random.Random(seed)
    cfg = dict(key=rng.randint(0, 0xFFFFFFFF), handle=rng.randint(0, 0xFFFFFFFF),
               path=rng.choice((0, 0x1234, rng.randint(0, 0xFFFFFFFF))),
               ui=rng.choice((0, block)), mpq_flag=rng.choice((0, 0, 0, 1, 2)),
               expansion=rng.choice((0, 1, 1)), ui_answer=rng.choice((0, 1)),
               handles=[rng.choice((0, 1, 2, rng.randint(0, 0xFFFFFFFF)))
                        for _ in range(5)])
    cfg.update(overrides)
    if cfg["ui"] == "block":
        cfg["ui"] = block
    return cfg


def _handle(cfg, index):
    """The handle the open at that place hands back; the oracle answers 0 past
    the end of the scripted list."""
    return cfg["handles"][index] if index < len(cfg["handles"]) else 0


def _short(cfg, key, slots, events, claim):
    """The two-open road the body takes when the expansion check, or the
    pointer's entry, sends it there."""
    events.append(("open", OBJECTS[0], cfg["path"], key, SHORT_TIME))
    slots[0] = _handle(cfg, 0)
    second = key if claim != "short_words_swapped" else SHORT_TIME
    third = SHORT_TIME if claim != "short_words_swapped" else key
    events.append(("open", OBJECTS[1] if claim != "short_objects_moved" else OBJECTS[2],
                   cfg["path"], second, third))
    slots[1] = _handle(cfg, 1)
    if claim != "short_clear_dropped":
        slots[2], slots[3] = 0, 0
    if not slots[0] or not slots[1]:
        if claim != "teardown_dropped":
            events.append(("teardown",))
        return events, (1 if claim == "fail_answers_one" else 0), slots
    return events, 1, slots


def _long(cfg, key, handle, slots, events, claim):
    """The five-open road: two of a null path with the 0x3e8 timeout, then
    three of the path with the 0xbb8 one."""
    steps = (0, 1, 2, 3, 4)
    objects = list(OBJECTS)
    placed = (0, 1, 2, 3, 4)
    if claim == "open_order_moved":
        steps = (0, 1, 3, 2, 4)
    if claim == "object_swapped":
        objects[0], objects[4] = objects[4], objects[0]
    if claim == "slot_swapped":
        placed = (0, 1, 3, 2, 4)
    if claim == "last_slot_dropped":
        placed = (0, 1, 2, 3, 2)
    for index, step in enumerate(steps):
        if step < 2:
            path = 0
            first, second = key, SHORT_TIME
            if claim == "null_path_dropped":
                path = cfg["path"]
            if claim == "timeout_dropped":
                second = LONG_TIME
        else:
            path = cfg["path"]
            first = 0 if claim == "key_word_dropped" else handle
            second = LONG_TIME
            if claim == "timeout_dropped":
                second = SHORT_TIME
        events.append(("open", objects[step], path, first, second))
        slots[placed[step]] = _handle(cfg, index)
    if not all(slots):
        if claim != "teardown_dropped":
            events.append(("teardown",))
        return events, (1 if claim == "fail_answers_one" else 0), slots
    return events, 1, slots


def model(cfg, claim=None):
    """The events, the answer and the five globals the run should give; a claim
    plants one wrong rule the real code has to break."""
    events = [("mpq",), ("expansion",)]
    key, handle = cfg["key"], cfg["handle"]
    if cfg["mpq_flag"] and claim != "mpq_clear_dropped":
        key = handle = 0
    slots = [POISON] * 5
    if claim != "entry_clear_dropped":
        slots[4] = 0

    expansion = 1 if claim == "expansion_ignored" else cfg["expansion"]
    short = not expansion
    if not short and cfg["ui"]:
        if claim != "ui_call_dropped":
            events.append(("ui", cfg["key"]))
        answer = 1 if claim == "ui_answer_dropped" else cfg["ui_answer"]
        if not answer:
            short = True
    if not short and cfg["ui"] == 0 and claim == "ui_zero_takes_short":
        events.append(("ui", cfg["key"]))
        short = True
    if short:
        return _short(cfg, key, slots, events, claim)
    return _long(cfg, key, handle, slots, events, claim)


def verify(rig, cfg, machine, claim=None):
    want_events, want_code, want_slots = model(cfg, claim)
    code, got, slots = rig.run(cfg)
    if got != want_events:
        raise CaseFailure(f"events {got!r} want {want_events!r}")
    if code != want_code:
        raise CaseFailure(f"the answer {code:#x} want {want_code:#x}")
    for name, slot, got_slot, want in zip(("A", "B", "C", "D", "E"), SLOTS, slots,
                                          want_slots, strict=True):
        if got_slot != want:
            raise CaseFailure(f"the global {name} {slot:#x}: {got_slot:#x} "
                              f"want {want:#x}")



FIXED = (
    ("fit", dict(ui=0, expansion=1, mpq_flag=0, ui_answer=1,
                 handles=[1, 2, 3, 4, 5])),
    ("mpq_set", dict(ui=0, expansion=1, mpq_flag=1, handles=[1, 2, 3, 4, 5])),
    ("expansion_off", dict(ui=0, expansion=0, handles=[1, 2])),
    ("expansion_off_ui", dict(ui="block", expansion=0, handles=[1, 2])),
    ("ui_zero", dict(ui=0, expansion=1, handles=[1, 2, 3, 4, 5])),
    ("ui_answer_zero", dict(ui="block", expansion=1, ui_answer=0, handles=[1, 2])),
    ("ui_answer_one", dict(ui="block", expansion=1, ui_answer=1, handles=[1, 2, 3, 4, 5])),
    ("a_first_zero", dict(ui=0, expansion=1, handles=[0, 2, 3, 4, 5])),
    ("a_second_zero", dict(ui=0, expansion=1, handles=[1, 0, 3, 4, 5])),
    ("a_third_zero", dict(ui=0, expansion=1, handles=[1, 2, 0, 4, 5])),
    ("a_fourth_zero", dict(ui=0, expansion=1, handles=[1, 2, 3, 0, 5])),
    ("a_fifth_zero", dict(ui=0, expansion=1, handles=[1, 2, 3, 4, 0])),
    ("short_first_zero", dict(ui=0, expansion=0, handles=[0, 2])),
    ("short_second_zero", dict(ui=0, expansion=0, handles=[1, 0])),
    ("short_mpq", dict(ui=0, expansion=0, mpq_flag=1, handles=[1, 2])),
    ("ui_and_mpq", dict(ui="block", expansion=1, mpq_flag=2, ui_answer=1,
                        handles=[1, 2, 3, 4, 5])),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    self_check(machine)
    rig = Rig(machine)
    rig.install()

    made = 0
    for name, overrides in FIXED:
        cfg = build(machine, args.seed + made, rig.ui, **overrides)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(machine, args.seed + made, rig.ui)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        claims = ("mpq_clear_dropped", "entry_clear_dropped", "expansion_ignored",
                  "short_objects_moved", "ui_call_dropped", "ui_answer_dropped",
                  "ui_zero_takes_short", "open_order_moved", "object_swapped",
                  "slot_swapped", "last_slot_dropped", "null_path_dropped",
                  "key_word_dropped", "timeout_dropped", "short_words_swapped",
                  "short_clear_dropped", "teardown_dropped", "fail_answers_one")
        for claim in claims:
            caught = False
            for index, (_label, overrides) in enumerate(FIXED):
                cfg = build(machine, args.seed + 900000 + index, rig.ui, **overrides)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(machine, args.seed + 9000 + probe, rig.ui)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()