# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004fba30 (textbox_set_top) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python textbox_set_top.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004fba30

FUN_004fba30 (`0x4fba30..0x4fbaa3`, 116 bytes) sets the top visible row of a
kind-4 text box (frontend-text-box.md). ECX is the control, EDX the wanted top
and the function answers 1 with a plain RET. Its callers span the UI: chatdlg
scrolls its boxes with it (`FUN_004fba30`, 0), the realm list restores a kept
top through it, and textbox_list_key FUN_004fc3f0 plus d2d_scrollbar_mouse call
it when a top change scrolls (frontier-ring.md).

    if !ECX: assert line 625 then the error exit      ; the null control
    if [ECX] != 4: assert line 626 then the same exit ; not a text box
    both raises run the trio FUN_00408090 (line -> message, plain RET),
    FUN_00408a60 with the empty-string word, ADD ESP,0xc, then -1 to
    FUN_00681e09, which does not return

    EAX = [ECX+0x54]                  ; the line count
    if EDX >= EAX: EDX = EAX          ; the top clamps to min(top, count)
    EAX = [ECX+0x48]                  ; the first row
    counter at 0; while counter < EDX and the +0x1c chain continues: step
    a null next leaves EAX on the last row reached; the count limit leaves it
    on row index min(top, count) — the chain is walked for real here (one
    instruction per step)
    if EAX != 0: [ECX+0x50] = EAX; [ECX+0x58] = EDX     ; the cached top row
    ECX = [ECX+0x90]; when set, scrollbar_set_pos FUN_00507f60 (kind 5, clamps
    the value to its +0x48 range and answers 1) runs for real with EDX = the
    clamped top — the sync happens even when nothing was stored

So the box caches the row node at min(top, count) behind the top index, keeps
the old words when the list is empty, stops the walk on a null next when the
clamped top reaches past the chain's end, stores a negative top as it is and
still syncs the bar.

## The oracle

Each case plants the control (its type word, the +0x54 count matching the +0x48
chain of row nodes linked through +0x1c), two stale words behind +0x50/+0x58
that must survive a no-store run and the bar with its kind 5 and range when
linked. The assert trio and the error exit are hooked — the getter logs its
line, AppError logs the empty-string word it was handed, the exit stops the
machine; set_pos runs for real and its stored +0x4c is checked. Six fixed cases
cover the null control, a type 7 control, a top inside a six-row chain, a top
above a two-row count (the clamp and the short-chain stop together), a negative
top with the bar linked and an empty list whose stale words must stay; random
padding brings the total to 60. The comparison is the ordered trio log, EAX = 1,
ESP after the plain RET, ESI/EDI as sent, the two cached words or their survival
and the bar's position word. Six planted defects: the top not clamped to the
count, a null-ended walk predicted to store nothing, the cache one row ahead of
the real walk, the bar synced with the unclamped top, a negative top stored as 0
and EAX answering 0 instead of 1. Each diverges on a fixed case. No counterpart
in d2d: the text box is not ported.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ESI, UC_X86_REG_EDI, \
    UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FBA30
GETTER = 0x408090               # line -> message, plain RET (the caller cleans)
APP_ERROR = 0x408A60            # AppError(message, empty-string word)
EXIT_ERROR = 0x681E09           # takes -1 and does not return
SET_POS = 0x507F60              # scrollbar_set_pos, kind 5, plain RET — runs for real
EMPTY_WORD = 0x6CC837           # the empty string AppError is handed
EXIT_WORD = 0xFFFFFFFF          # the -1 word pushed to the error exit, unsigned
CALL_LIMIT = 100000
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ESI_IN = 0x5A5AA597             # the two saved-register sentinels to send and get back
EDI_IN = 0x5A5AA582
STALE = 0xA5A5C3C3              # what +0x50/+0x58 hold before, to prove a no-store run
BAR_RANGE = 10

LINE_NULL_CONTROL = 625         # the assert lines of the two raises
LINE_FOREIGN_TYPE = 626

MUTATIONS = ("top_not_clamped", "null_walk_stores_nothing", "cache_one_row_ahead",
             "bar_synced_raw_top", "negative_top_stored_zero", "eax_returns_zero")

mutation = None


class CaseFailure(Exception):
    pass


def fixed_specs():
    """The six shapes: null control, foreign type, an in-range top, a top above
    the count on a short chain, a negative top and the empty list."""
    return [
        {"null": True, "top": 3},
        {"kind": 7, "count": 2, "top": 1, "bar": True},
        {"kind": 4, "count": 6, "top": 3, "bar": True},
        {"kind": 4, "count": 2, "top": 9, "bar": True},
        {"kind": 4, "count": 3, "top": -2, "bar": True},
        {"kind": 4, "count": 0, "top": 4, "bar": True},
    ]


def random_spec(rnd):
    """Random controls: a foreign type now and then, tops around the ends of the
    list and bars linked most of the time."""
    kind = rnd.choice([4, 4, 4, 4, rnd.randrange(1, 8) | 1])
    count = 0 if kind != 4 else rnd.randrange(0, 7)
    top = rnd.choice([rnd.randrange(-3, 9), rnd.randrange(0, max(count + 1, 2)) * 2])
    return {"kind": kind, "count": count, "top": top, "bar": rnd.random() < 0.8}


def build(machine, spec):
    """Plant the control, its chain and the bar per case; returns their pointers."""
    if spec.get("null"):
        return {"box": 0, "row0": 0, "bar": 0}
    rows = spec["count"]
    box = machine.alloc(0x100)
    machine.w32(box, spec["kind"])
    machine.w32(box + 0x54, rows)                   # the count matches the chain planted
    row0 = machine.alloc(16 * max(rows, 1)) if rows else 0
    for index in range(rows - 1):
        machine.w32(row0 + 16 * index + 0x1c, row0 + 16 * (index + 1))
    machine.w32(box + 0x48, row0)
    machine.w32(box + 0x50, STALE)                  # the two words a no-store run keeps
    machine.w32(box + 0x58, STALE ^ 1)
    bar = machine.alloc(0x60) if spec["bar"] else 0
    if bar:
        machine.w32(bar, 5)
        machine.w32(bar + 0x48, BAR_RANGE)
    machine.w32(box + 0x90, bar)
    return {"box": box, "row0": row0, "bar": bar}


class Rig:
    """One emulator with the assert trio hooked; set_pos stays real."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.text = machine.alloc(16)               # what the getter answers
        machine.mu.mem_write(self.text, b"line\x00")
        machine.hook(GETTER, self.getter, 0)
        machine.hook(APP_ERROR, self.app_error, 0)
        machine.hook(EXIT_ERROR, self.exit_error, 0)

    def getter(self, machine):
        self.log.append(("line", machine.arg(0)))
        return self.text

    def app_error(self, machine):
        self.log.append(("error", machine.arg(0), machine.arg(1)))
        return 0

    def exit_error(self, machine):
        self.log.append(("exit", machine.arg(0)))   # the pushed -1 word, unsigned
        machine.mu.emu_stop()
        return 0


def expected_top(spec):
    """The clamped top L the model predicts."""
    top = spec["top"]
    if mutation == "top_not_clamped":
        return top
    return top if top < spec["count"] else spec["count"]


def check_one(machine, state, spec):
    """Run one case and compare the log, EAX, ESP, the registers and the words."""
    rig = state["rig"]
    mu = machine.mu
    case = build(machine, spec)
    box, row0, bar = case["box"], case["row0"], case["bar"]
    rig.log = []
    if spec.get("null") or spec["kind"] != 4:
        # the raise path: the trio logs and the exit stops the machine
        machine.call(FUNC, limit=CALL_LIMIT, ecx=case["box"], edx=spec["top"],
                     regs={"ESI": ESI_IN, "EDI": EDI_IN})
        line = LINE_NULL_CONTROL if spec.get("null") else LINE_FOREIGN_TYPE
        want = [("line", line), ("error", EMPTY_WORD, rig.text), ("exit", EXIT_WORD)]
        if tuple(rig.log) != tuple(want):
            raise CaseFailure(f"case {spec!r}: log {rig.log}, expected {want}")
        return
    top = spec["top"]
    L = expected_top(spec)
    rows = spec["count"]                      # the planted chain matches the count
    if rows:
        index = min(L, rows - 1) if L > 0 else 0
        final = row0 + 16 * index
        if mutation == "cache_one_row_ahead" and L > 0:
            final = row0 + 16 * min(index + 1, rows - 1)
        null_ended = L > 0 and L >= rows
        store = not (null_ended and mutation == "null_walk_stores_nothing")
    else:
        final, store = row0, False            # an empty list stores nothing
    machine.call(FUNC, limit=CALL_LIMIT, ecx=case["box"], edx=top,
                 regs={"ESI": ESI_IN, "EDI": EDI_IN})
    if rig.log:
        raise CaseFailure(f"case {spec!r}: log {rig.log}, expected no trio")
    eax = mu.reg_read(UC_X86_REG_EAX)
    want_eax = 0 if mutation == "eax_returns_zero" else 1
    if eax != want_eax:
        raise CaseFailure(f"case {spec!r}: EAX {eax:#x}, expected {want_eax:#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != SP_INIT:
        raise CaseFailure(f"case {spec!r}: post-call ESP {esp:#x}")
    got = mu.reg_read(UC_X86_REG_ESI)
    if got != ESI_IN:
        raise CaseFailure(f"case {spec!r}: ESI came back as {got:#x}, expected {ESI_IN:#x}")
    got = mu.reg_read(UC_X86_REG_EDI)
    if got != EDI_IN:
        raise CaseFailure(f"case {spec!r}: EDI came back as {got:#x}, expected {EDI_IN:#x}")
    if store:
        want50 = final & MASK
        want58 = (max(L, 0) if mutation == "negative_top_stored_zero" else L) & MASK
        got = machine.r32(box + 0x50)
        if got != want50:
            raise CaseFailure(f"case {spec!r}: +0x50 is {got:#x}, expected {want50:#x}")
        got = machine.r32(box + 0x58)
        if got != want58:
            raise CaseFailure(f"case {spec!r}: +0x58 is {got:#x}, expected {want58:#x}")
    else:
        for off, stale in ((0x50, STALE), (0x58, STALE ^ 1)):
            got = machine.r32(box + off)
            if got != stale:
                raise CaseFailure(f"case {spec!r}: +{off:#x} is {got:#x}, expected the stale word")
    if bar:
        passed = top if mutation == "bar_synced_raw_top" else L
        want_bar = (passed if passed < BAR_RANGE else BAR_RANGE) & MASK
        got = machine.r32(bar + 0x4c)
        if got != want_bar:
            raise CaseFailure(f"case {spec!r}: the bar holds {got:#x}, expected {want_bar:#x}")


def check(machine, count):
    """Run the fixed specs and random padding up to count on one rig."""
    state = {"rig": Rig(machine), "rnd": random.Random(20261217)}
    specs = fixed_specs()
    while len(specs) < count:
        specs.append(random_spec(state["rnd"]))
    for spec in specs:
        check_one(machine, state, spec)
    return len(specs)


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        env = os.environ.get("D2_GAME_EXE")
        args.exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    count = max(args.count, len(fixed_specs()))
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count)} cases for FUN_004fba30 textbox_set_top")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                check(emu.Emu(str(args.exe)), count)
            except CaseFailure as err:
                print(f"caught: {name} ({err})")
            else:
                print(f"NOT CAUGHT: {name}")
                raise SystemExit(1)


if __name__ == "__main__":
    main()