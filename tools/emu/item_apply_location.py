# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c2540 (item_apply_location) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_apply_location.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004c2540

FUN_004c2540 is the placement tail eight item-action handlers call (items.md
documents the callers; XrefsTo on 2026-12-17 lists FUN_004c2c80, FUN_004c3070,
FUN_004c3380, FUN_004c3760, FUN_004c3f60, FUN_004c42a0, FUN_004c44d0 and
FUN_004c4740). ECX/ESI an item-unit object — the callers fetch it from their own
constructors — BX and DI carry 16-bit coordinates the room finder reads as x and y
(MOVZX ECX,BX and MOVZX EDX,DI; collision.md:2026), then three stack words
(RET 0xc): a location code, a gate and a stamp value. With ESI zero the assert trio runs — `assert_caller_address`
(FUN_00408090) with line 0xac pushed, its answer and the word at 0x6cc837 (an
empty string in the table) to AppError (FUN_00408a60), then exit -1 through
FUN_00681e09 — and the code falls through anyway; the stock exit does not
return, so the oracle hooks the trio and lets execution continue to the
dispatcher.

    PUSH EBP ; MOV EBP,ESP ; TEST ESI,ESI ; JNZ 0x4c2566   ; the assert block
    XOR EAX,EAX ; CMP [EBP+0xc],EAX ; JZ 0x4c2582          ; the gate word
    TEST BX,BX ; JNZ 0x4c2577 ; TEST DI,DI ; JZ 0x4c2582   ; both 16-bit coords zero skip
    MOVZX ECX,BX ; MOVZX EDX,DI ; CALL 0x465420            ; room under (x, y)
    MOV ECX,[EBP+8] ; PUSH 0 ; PUSH ECX                    ; the location code
    MOVZX EDX,DI ; MOVZX ECX,BX ; PUSH EDX ; PUSH ECX      ; then the 16-bit pair
    MOV EDX,EAX ; MOV ECX,ESI ; CALL 0x4c1910              ; the mode dispatcher
    MOV EDX,[EBP+0x10] ; PUSH EDX ; PUSH ESI ; CALL 0x628280
    POP EBP ; RET 0xc

The room finder FUN_00465420 runs only when the gate word is non-zero and at
least one 16-bit coordinate is non-zero; its answer becomes the dispatcher's EDX,
skipped
paths leave EDX zero. The dispatcher (RET 0x10 over its four words) and the tail
FUN_00628280 (RET 0x8: a type-4 object gate stores the stamp's low byte at the
sub-object's +0x14 +0x45) are hooked, each answering a fresh random value; the
function's own EAX is the tail's answer. The real callees keep ESI and EBX/DI
alive across their calls — the code re-reads each of them after the dispatcher —
which the hooks honour by not touching registers; the oracle checks they come
back as it sent them.

Six fixed cases cover a normal placement, a zero gate, both 16-bit coordinates
zero with the gate set, a null object, a lone x coordinate and BX=0x100 (which
still triggers the lookup and passes 0x100); random padding covers the rest up
to 60. Planted defects — a lost both-coordinates-zero guard, a dropped room
answer, the coordinate pair swapped into the dispatcher, the stamp word replaced
by the gate, a null object returning early as the game would and an assert line
off by one — each diverge on a fixed case. Checks game.exe only; d2d has no counterpart yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_EDX,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4C2540
ASSERTER = 0x408090           # assert_caller_address, a plain RET returning its caller word
APP_ERROR = 0x408A60          # AppError; the caller cleans its three words
EXITER = 0x681E09             # exit -1 through here does not return in the game
INNER = 0x465420              # the room finder, ECX x and EDX y, no stack word
CORE = 0x4C1910               # the mode dispatcher, four stack words, RET 0x10
TAIL = 0x628280               # the type-4 byte store, two stack words, RET 0x8
ASSERT_LINE = 0xAC            # the line pushed on the null-object path
STR_WORD = 0x6CC837           # an empty string in the table at that address
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
MASK = 0xFFFFFFFF

MUTATIONS = ("inner_guard_lost", "room_answer_dropped", "byte_pair_swapped",
             "stamp_word_replaced", "null_early_return", "assert_line_off")

mutation = None


class CaseFailure(Exception):
    pass


def fixed_cases():
    """A normal placement, both skip paths, a null object and a lone x coordinate."""
    obj = 0x20001234
    return [
        {"esi": obj, "bx": 5, "di": 9, "z": 3, "y": 1, "x": 0x7A},
        {"esi": obj, "bx": 6, "di": 7, "z": 5, "y": 0, "x": 0},
        {"esi": obj + 0x40, "bx": 0, "di": 0, "z": 8, "y": 0x80000000, "x": 0xFF},
        {"esi": 0, "bx": 2, "di": 4, "z": 1, "y": 2, "x": 0x3C},
        {"esi": obj + 0x80, "bx": 9, "di": 0, "z": 6, "y": 1, "x": 0x11},
        {"esi": obj + 0xc0, "bx": 0x100, "di": 0, "z": 2, "y": 1, "x": 0x22},
    ]


def random_case(rnd):
    """Random objects, 16-bit coordinate pairs (often zero), gates, codes and stamps."""
    esi = 0 if rnd.random() < 0.25 else 0x20000000 + rnd.randrange(0x1000, 0x40000) * 4
    bx = rnd.choice([0, 0, rnd.randrange(256)])
    di = rnd.choice([0, 0, rnd.randrange(256)])
    y = rnd.choice([0, rnd.randrange(MASK + 1), 0x80000000])
    return {
        "esi": esi, "bx": bx, "di": di,
        "z": rnd.choice([rnd.randrange(32), 6, 7, 8]),
        "y": y, "x": rnd.randrange(MASK + 1),
    }


def model(case, answers):
    """The ordered hook events and the function's final EAX."""
    events = []
    esi, bx, di = case["esi"], case["bx"], case["di"]
    if esi == 0:
        line = 0xAD if mutation == "assert_line_off" else ASSERT_LINE
        events.append(("assert", line))
        events.append(("app_error", (STR_WORD, answers["assert"], line)))
        events.append(("exit", MASK))
        if mutation == "null_early_return":
            return events, answers["tail"]
    room = 0
    runs_inner = case["y"] != 0 and (bx or di)
    if mutation == "inner_guard_lost":
        runs_inner = case["y"] != 0
    if runs_inner:
        events.append(("inner", bx, di))
        room = answers["inner"]
    words = (bx, di, case["z"], 0)
    if mutation == "byte_pair_swapped":
        words = (di, bx, case["z"], 0)
    core_dx = room
    if mutation == "room_answer_dropped":
        core_dx = 0
    events.append(("core", esi, core_dx, words))
    stamp = case["x"]
    if mutation == "stamp_word_replaced":
        stamp = case["y"]
    events.append(("notify", esi, stamp))
    return events, answers["tail"]


class Rig:
    """One emulator with the six callees hooked; each case re-rolls the answers."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.answers = {}
        machine = self.machine
        machine.hook(ASSERTER, self.assert_caller, 0)
        machine.hook(APP_ERROR, self.app_error, 0)
        machine.hook(EXITER, self.exit_run, 1)
        machine.hook(INNER, self.room_finder, 0)
        machine.hook(CORE, self.dispatcher, 4)
        machine.hook(TAIL, self.byte_store, 2)

    def assert_caller(self, machine):
        self.events.append(("assert", machine.arg(0)))
        return self.answers["assert"]

    def app_error(self, machine):
        self.events.append(("app_error", (machine.arg(0), machine.arg(1), machine.arg(2))))
        return 0

    def exit_run(self, machine):
        self.events.append(("exit", machine.arg(0)))
        return self.answers["tail"]

    def room_finder(self, machine):
        mu = machine.mu
        self.events.append(("inner", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX)))
        return self.answers["inner"]

    def dispatcher(self, machine):
        mu = machine.mu
        self.events.append(("core", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                            (machine.arg(0), machine.arg(1), machine.arg(2), machine.arg(3))))
        return self.answers["tail"]

    def byte_store(self, machine):
        self.events.append(("notify", machine.arg(0), machine.arg(1)))
        return self.answers["tail"]


def check_one(machine, state, case):
    """Run one case and compare the event log, EAX, ESP and the saved registers."""
    rig = state["rig"]
    rnd = state["rnd"]
    rig.events = []
    for name in ("assert", "inner", "tail"):
        rig.answers[name] = rnd.getrandbits(32) | 1
    expected_events, expected_eax = model(case, rig.answers)
    machine.call(FUNC, case["z"], case["y"], case["x"], limit=CALL_LIMIT,
                 regs={"ECX": case["esi"], "EBX": case["bx"], "EDI": case["di"],
                       "ESI": case["esi"], "EBP": 0x5A5AA5A5})
    got = tuple(rig.events)
    if got != tuple(expected_events):
        raise CaseFailure(f"case {case!r}: events {got}, expected {tuple(expected_events)}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX)
    if eax != expected_eax:
        raise CaseFailure(f"case {case!r}: EAX {eax:#x}, expected {expected_eax:#x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != SP_INIT:
        raise CaseFailure(f"case {case!r}: post-call ESP {esp:#x}")
    for name, reg in (("EBX", UC_X86_REG_EBX), ("EDI", UC_X86_REG_EDI), ("ESI", UC_X86_REG_ESI)):
        sent = {"EBX": case["bx"], "EDI": case["di"], "ESI": case["esi"]}[name]
        got_reg = machine.mu.reg_read(reg)
        if got_reg != sent:
            raise CaseFailure(f"case {case!r}: {name} came back as {got_reg:#x}, expected {sent:#x}")
    ebp = machine.mu.reg_read(UC_X86_REG_EBP)
    if ebp != 0x5A5AA5A5:
        raise CaseFailure(f"case {case!r}: EBP came back as {ebp:#x}")


def check(machine, count):
    """Run the fixed cases and random padding up to count on one rig."""
    state = {"rig": Rig(machine), "rnd": random.Random(20261217)}
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(state["rnd"]))
    for entry in cases:
        check_one(machine, state, entry)
    return len(cases)


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        env = os.environ.get("D2_GAME_EXE")
        args.exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    count = max(args.count, len(fixed_cases()))
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count)} cases for FUN_004c2540 item_apply_location")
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