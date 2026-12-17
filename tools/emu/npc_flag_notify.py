# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005762c0 (npc_flag_notify) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python npc_flag_notify.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005762c0

FUN_005762c0 takes ECX a unit whose +0x60 word holds an inventory pointer, EDX
the object to flag, and three stack words (the second gates the rest, the third
is unused; RET 0xc). It calls FUN_006280d0(object, 0x10, 1) first — the flag
setter items.md:77 reads as setting mask bits for a non-zero third argument.
With the second stack word zero nothing else runs. Otherwise, when the object
is non-null its +0xc8 word gains bit 4; FUN_0055f590 checks the object (its
SUnitNpc type-4 gate, called with the ..\\UNIT\\SUnitNPC.CPP string at 0x6e15f0
and line 0xe9), and a non-zero answer runs FUN_006280d0 again with bit 1; then
FUN_00621000(unit, 1) and inv_changed_add (FUN_0063cc70) with the unit's +0x60
word and the object. Callers: the scmd_npc_sell handler FUN_00579510 twice
(names.tsv), FUN_005368f0 and the sibling at 0x576330. The oracle scripts fake
units in an arena, hooks the four callees, and compares the tagged call log with
a Python model, the post-call ESP after RET 0xc, the +0xc8 word, the returned
EAX and the incoming ESI/EDI sentinels; six planted defects — a dropped gate, a
missing OR bit, an ignored check answer, a zeroed notify flag word, reversed
inv_changed_add arguments and a wrong set mask — each diverge on a fixed case.
Checks game.exe only; d2d has no counterpart yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5762C0
FLAGS_SET = 0x6280D0            # ECX unused, stack (object, mask word, set flag)
TYPE_CHECK = 0x55F590           # ECX object, EDX file string, stack line; type-4 gate
NOTIFY = 0x621000               # stack (unit, flag word)
INV_CHANGED_ADD = 0x63CC70      # stack (inventory pointer, object)
FILE_STRING = 0x6E15F0          # reads "..\\UNIT\\SUnitNPC.CPP"
CHECK_LINE = 0xE9               # the type check's line word
SET_MASK = 0x10                 # first flags-set call's mask word
B_MASK = 1                      # second flags-set call's mask word, when the gate passes
SET_FLAG = 1                    # both calls' third argument (set, not clear)
OR_WORD_OFFSET = 0xC8           # gains bit 4 when the gate passes and object is set
OR_BIT = 4
JUNK_INV = 0x1DEA5BEE           # a +0x60 word that only gets passed on, not dereferenced here
FLAGS_SET_RET = 0x5A5A          # what the flags-set stub answers back
INV_RET = 0x2F00D               # what inv_changed_add answers back — also the function's EAX when gated on
MASK32 = 0xFFFFFFFF
UNIT_SIZE = 0x80                # the fake unit; +0x60 holds the inventory word
OBJECT_SIZE = 0xD0              # the fake flagged object; +0xc8 is the OR word
ESI_IN, EDI_IN = 0xF1F2F3F4, 0xFEEDFACE

MUTATIONS = ("gate_dropped", "or_bit_missing", "check_answer_ignored",
             "notify_flag_word_zeroed", "inv_args_reversed", "set_mask_wrong")

mutation = None


class CaseFailure(Exception):
    pass


def fixed_cases():
    """The gate-off case, the no-B case with bits set, a null object and a word that only passes on."""
    return [
        {"gate": 1, "check": 1, "obj_null": False, "pre": 0x0, "inv_word": JUNK_INV},
        {"gate": 1, "check": 0, "obj_null": False, "pre": 0x3A, "inv_word": JUNK_INV},
        {"gate": 0, "check": 1, "obj_null": False, "pre": 0x5A5A5A5A, "inv_word": 0},
        {"gate": 1, "check": 1, "obj_null": True, "pre": 0, "inv_word": JUNK_INV},
    ]


def random_case(rnd):
    """Random gate, check answer and object, with words chosen from a small set."""
    return {
        "gate": rnd.choice([0, 1, 2, 0x55]),
        "check": rnd.randrange(2),
        "obj_null": rnd.random() < 0.3,
        "pre": rnd.choice([0, 4, 0x3A, 0xFFF7, 0xC8F7]),
        "inv_word": rnd.choice([JUNK_INV, 0, 0x11111111]),
    }


def model(case, obj):
    """The call-log entries and the final +0xc8 word for one scripted case."""
    log = [("set", obj, SET_MASK if mutation != "set_mask_wrong" else 0x20, SET_FLAG)]
    word = None
    if case["gate"] != 0 or mutation == "gate_dropped":
        if obj:
            word = case["pre"] | OR_BIT
            if mutation == "or_bit_missing":
                word = case["pre"]
        log.append(("check", obj, FILE_STRING, CHECK_LINE))
        if case["check"] != 0 or mutation == "check_answer_ignored":
            log.append(("set", obj, B_MASK, SET_FLAG))
        notify_flag = 0 if mutation == "notify_flag_word_zeroed" else 1
        log.append(("notify", case["unit"], notify_flag))
        inv_pair = (case["inv_word"], obj)
        if mutation == "inv_args_reversed":
            inv_pair = inv_pair[::-1]
        log.append(("inv_changed_add",) + inv_pair)
    return log, word




def check_one(machine, state, case):
    """Script one case, run the function and compare with the model."""
    unit = state["arena"]
    obj = 0 if case["obj_null"] else state["object"]
    machine.w32(unit + 0x60, case["inv_word"])
    if not case["obj_null"]:
        machine.w32(state["object"] + OR_WORD_OFFSET, case["pre"])
    case["unit"] = unit
    state["log"].clear()
    got = machine.call(FUNC, 7, case["gate"], 1, ecx=unit, edx=obj, limit=2000,
                       regs={"esi": ESI_IN, "edi": EDI_IN})
    log, word = model(case, obj)
    if state["log"] != log:
        raise CaseFailure(f"case {case!r}: call log {state['log']}, model {log}")
    if word is not None:
        final_word = machine.r32(obj + OR_WORD_OFFSET) & MASK32
        if final_word != word & MASK32:
            raise CaseFailure(f"case {case!r}: +0xc8 word left at {final_word:#x}, expected {word & MASK32:#x}")
    want_eax = INV_RET if case["gate"] != 0 else FLAGS_SET_RET
    if got != want_eax:
        raise CaseFailure(f"case {case!r}: returned {got:#x}, expected {want_eax:#x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise CaseFailure(f"case {case!r}: post-call ESP {esp:#x}")
    for register, sentinel in ((UC_X86_REG_ESI, ESI_IN), (UC_X86_REG_EDI, EDI_IN)):
        actual = machine.mu.reg_read(register)
        if actual != sentinel:
            raise CaseFailure(f"case {case!r}: callee-saved register left at {actual:#x}")


def check(machine, count):
    """Run the fixed cases and random padding up to count; returns the case count."""
    state = {"log": [], "arena": machine.alloc(UNIT_SIZE), "object": machine.alloc(OBJECT_SIZE)}

    def flags_set(_emu):
        """The flag setter: log object, mask and set flag."""
        state["log"].append(("set", _emu.arg(0), _emu.arg(1), _emu.arg(2)))
        return FLAGS_SET_RET

    def type_check(_emu):
        """The SUnitNpc type check: log object, file pointer and line; answers the case's value."""
        state["log"].append(("check", _emu.mu.reg_read(UC_X86_REG_ECX) & MASK32,
                             _emu.mu.reg_read(UC_X86_REG_EDX) & MASK32, _emu.arg(0)))
        return state["answer"]

    def notify(_emu):
        """The unit notifier: log the pair."""
        state["log"].append(("notify", _emu.arg(0), _emu.arg(1)))
        return 0

    def inv_changed_add_hook(_emu):
        """inv_changed_add: log its pair; answers INV_RET so the function's EAX is known."""
        state["log"].append(("inv_changed_add", _emu.arg(0), _emu.arg(1)))
        return INV_RET

    machine.hook(FLAGS_SET, flags_set, 3)
    machine.hook(TYPE_CHECK, type_check, 1)
    machine.hook(NOTIFY, notify, 2)
    machine.hook(INV_CHANGED_ADD, inv_changed_add_hook, 2)
    rnd = random.Random(20261217)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rnd))
    for entry in cases:
        state["answer"] = entry["check"]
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
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count)} cases for FUN_005762c0 npc_flag_notify")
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