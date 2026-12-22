# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's event timer wrapper FUN_00541800 (event_add_timed_wrap)
against a model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python event_add_timed_wrap.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00541800

    00541803  MOV EAX,EDX                   ; the caller's EDX, saved for a stack word
    00541805  MOV EDX,ECX                   ; the caller's ECX, into the callee's EDX
    00541807  MOV ECX,[EBP + 0x18] ; PUSH ECX        ; its argument 5
    0054180b  MOV ECX,[EBP + 0x14] ; PUSH ECX        ; its argument 4
    0054180f  MOV ECX,[EBP + 0x10] ; PUSH ECX        ; its argument 3
    00541813  MOV ECX,[EBP + 0x8]  ; PUSH EAX        ; the saved caller's EDX, and argument 1 into ECX
    00541817  MOV EAX,[EBP + 0xc]           ; its argument 2 into EAX
    0054181a  CALL 0x005416b0
    0054181f  POP EBP
    00541820  RET 0x14                      ; its own five arguments

(`Disasm 00541800..00541830`, 35 bytes.) So the wrapped call `FUN_005416b0` gets
ECX and EAX from this function's arguments 1 and 2, EDX from its caller's ECX,
and four stack words whose first is its caller's EDX and whose rest are its own
arguments 3 to 5; `FUN_005416b0` ends `RET 0x10` (`Disasm 005416B0..00541800`,
three of them), so the `RET 0x14` here is this function's own five arguments and
nothing it writes survives.

Its one call site is `FUN_00554ea0` at 0x555046 (`XrefsTo 00541800`,
2026-12-21), which pushes the event id 0xe, `[unit+0xa8] + 0x32` and the callback
`0x554570` with two zero words after ECX = the unit and EDX a value of its own
(`Disasm 00555020..00555060`).

A case gives seven values — the caller's ECX and EDX and the five arguments — and
an answer plus register sentinels for the hooked callee to leave behind. The
observables are everything the hook saw (the three registers and the four stack
words), EAX, EBX, ECX, EDX, ESI, EDI and EBP at this function's `RET`, ESP and
EIP == emu.RET_MAGIC.

`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught.  d2d has no counterpart yet; `components/game/events.cpp`'s
side of the timed events is what such a port would feed this.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x541800
TIMED_ADD = 0x5416B0                  # the wrapped call: ECX, EAX, EDX and four stack words, RET 0x10
CALLEE_CLEANUP = 0x10                 # what TIMED_ADD's own RET pops
ARGUMENTS = 5                         # this function's stdcall arguments
CALL_LIMIT = 1000
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000    # where emu.Emu.call starts


def sentinel(index, case):
    """A register value the hooked callee leaves behind: derived from the case so
    a register this function is claimed to have cleared shows."""
    return ((case[index] ^ (index + 1) * 0x9E3779B9) & 0xFFFFFFFF) | 0x40000000


class Rig:
    """One emulator; the wrapped call is intercepted where it is called."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.case = (0,) * 7
        self.answer = 0
        self.machine.mu.hook_add(UC_HOOK_CODE, self.stub_timed_add, begin=TIMED_ADD, end=TIMED_ADD)

    def stub_timed_add(self, machine, _address, _size, _user):
        read = machine.reg_read
        stack = read(UC_X86_REG_ESP)
        returned_to = self.machine.r32(stack)
        words = tuple(self.machine.r32(stack + 4 + 4 * index) for index in range(4))
        self.events.append((read(UC_X86_REG_ECX), read(UC_X86_REG_EDX), read(UC_X86_REG_EAX)) + words)
        for register, index in ((UC_X86_REG_EBX, 0), (UC_X86_REG_ECX, 1), (UC_X86_REG_EDX, 2),
                                (UC_X86_REG_ESI, 3), (UC_X86_REG_EDI, 4)):
            machine.reg_write(register, sentinel(index, self.case))
        machine.reg_write(UC_X86_REG_EAX, self.answer & 0xFFFFFFFF)
        machine.reg_write(UC_X86_REG_ESP, stack + 4 + CALLEE_CLEANUP)
        machine.reg_write(UC_X86_REG_EIP, returned_to)

    def run(self, case, answer):
        """Call FUN_00541800 with `case`'s seven values and report what the wrapped
        call saw and what this function leaves behind."""
        self.case = case
        self.answer = answer
        self.events.clear()
        caller_ecx, caller_edx, *arguments = case
        returned = self.machine.call(FUNC, *arguments, ecx=caller_ecx, edx=caller_edx, limit=CALL_LIMIT)
        read = self.machine.mu.reg_read
        return {
            "calls": tuple(self.events),
            "eax": returned,
            "ebx": read(UC_X86_REG_EBX),
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
        }


def fixed_cases():
    """Seven values that all differ, so a forwarded value taken from the wrong
    slot shows: the shape FUN_00554ea0 gives (an event id, a frame and a callback
    then two zero words) with a live EDX, and every word distinct."""
    return [
        ((0x100, 0x200, 0xe, 0x300, 0x554570, 0, 0), 0x11),
        ((0xDEAD, 0xBEEF, 1, 2, 3, 4, 5), 0x22),
        ((0, 0, 0xe, 0, 0, 0, 0), 0),                    # the caller's two registers null
        ((7, 8, 9, 10, 11, 12, 13), 0xCAFEBABE),
        ((0xFFFFFFFF, 1, 2, 3, 4, 5, 6), 0x541800),
    ]


def model(case, answer, mutation=None):
    """What FUN_00541800 does: hand arguments 1 and 2 to ECX and EAX, its caller's
    ECX to EDX, and push its caller's EDX ahead of its own arguments 3 to 5."""
    caller_ecx, caller_edx, first, second, third, fourth, fifth = case

    callee_ecx, callee_edx, callee_eax = first, caller_ecx, second
    words = (caller_edx, third, fourth, fifth)
    if mutation == "edx_from_the_first_argument":
        callee_edx = first
    elif mutation == "caller_ecx_dropped":
        callee_edx = 0
    elif mutation == "first_and_second_swapped":
        callee_ecx, callee_eax = second, first
    elif mutation == "words_reversed":
        words = words[::-1]
    elif mutation == "caller_edx_dropped":               # its EDX never becomes a stack word
        words = (0,) + words[1:]

    left = {index: sentinel(index, case) for index in range(5)}
    if mutation == "registers_cleared":
        left = {index: 0 for index in left}

    return {
        "calls": ((callee_ecx, callee_edx, callee_eax) + words,) if mutation != "no_call" else (),
        "eax": answer,
        "ebx": left[0],
        "ecx": left[1],
        "edx": left[2],
        "esi": left[3],
        "edi": left[4],
        "ebp": 0,
        "esp": SP_TOP - 4 * (ARGUMENTS + 1) + 4 + ARGUMENTS * 4,
    }


RET_CLEANUP = 4 * ARGUMENTS                 # its own RET 0x14


def random_case(rng):
    values = tuple(rng.getrandbits(32) for _ in range(ARGUMENTS + 2))
    return values, rng.getrandbits(32) ^ 0x5A5A5A5A


MUTATIONS = (
    "edx_from_the_first_argument", "caller_ecx_dropped", "first_and_second_swapped",
    "words_reversed", "caller_edx_dropped", "no_call", "answer_not_passed_on",
    "registers_cleared", "ret_cleans_one_word_less",
)

KEYS = ("calls", "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, (case, answer) in enumerate(cases):
        got = rig.run(case, answer)
        want = model(case, answer, mutation)
        if mutation == "answer_not_passed_on":
            want["eax"] = 0
        if mutation == "ret_cleans_one_word_less":
            want["esp"] -= RET_CLEANUP - 4
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
