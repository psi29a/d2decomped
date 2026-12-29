# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's stat set forwarder FUN_00627220 (stat_set_if_unit)
against a model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python stat_set_if_unit.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00627220

    00627220  PUSH EBP                       ; stdcall, five stack words, RET 0x14
    00627221  MOV EBP,ESP
    00627223  MOV EAX,dword ptr [EBP + 0x8]  ; argument 1, the unit
    00627226  TEST EAX,EAX
    00627228  JZ 0x00627240                  ; a null unit answers 0 without calling
    0062722a  MOV ECX,dword ptr [EBP + 0x18] ; argument 5
    0062722d  MOV EDX,dword ptr [EBP + 0x14] ; argument 4
    00627230  PUSH ECX
    00627231  MOV ECX,dword ptr [EBP + 0x10] ; argument 3, thiscall's object
    00627234  PUSH EDX
    00627235  MOV EDX,dword ptr [EBP + 0xc]  ; argument 2
    00627238  PUSH ECX
    00627239  PUSH EDX
    0062723a  PUSH EAX                       ; the five words again, in order
    0062723b  CALL 0x00627170
    00627240  POP EBP                        ; this function's own answer is the callee's
    00627241  RET 0x14

(`Disasm 00627220..00627250`, 36 bytes, read on 2026-12-21.) `FUN_00627170` takes
the same five words and cleans them itself (`RET 0x14` at 0x62717f, 0x6271ca and
0x62720f; `Disasm 00627170..00627250`), so the wrapper cleans its own copy on top.
Two facts names.tsv did not carry: the answer is the callee's — nothing between the
`CALL` and the `RET` writes EAX — and ECX and EDX leave the function holding
arguments 3 and 2 rather than what the caller passed.

`XrefsTo 00627220` lists three sites, 0x56bf9a in `FUN_0056bec0`, 0x65ca1b in
`FUN_0065c940` and 0x4c1f19 in `FUN_004c1e40`; the last is a ported caller, which
is why this row is in the queue. stat-list-exact-index.md:88 has the same callee.

A case calls with five words and one answer; `FUN_00627170` is intercepted at its
entry, where the arguments are read off ECX, EDX and the stack, EBX/ESI/EDI get a
value derived from the case, EAX takes that answer and the callee's own `RET 0x14`
is imitated. The observables are the call seen, EAX at this function's `RET`, ECX
and EDX there, EBX/ESI/EDI/EBP, ESP and EIP == emu.RET_MAGIC. `--mutation-check`
plants one defect at a time in the model.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EBX,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_ESP)

from unicorn import UC_HOOK_CODE

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x627220
STAT_SET = 0x627170                # the callee: five stack words, its own RET 0x14
ARGUMENTS = 5                      # this function's stdcall arguments
CALLEE_CLEANUP = 0x14              # what FUN_00627170 pops itself
CALL_LIMIT = 1000

MASK32 = 0xFFFFFFFF
ECX_IN, EDX_IN = 0xC0FFEE11, 0xD2D2BEEF     # the caller's registers, which it never passes on
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts


def sentinel(index, case):
    """A register value the hooked callee leaves behind: derived from the case so a
    register this function is claimed to have saved shows."""
    return ((case[index] ^ (index + 1) * 0x9E3779B9) & MASK32) | 0x40000000


class Rig:
    """One emulator; the wrapped call is intercepted where it is called."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.case = (0,) * ARGUMENTS
        self.answer = 0
        self.machine.mu.hook_add(UC_HOOK_CODE, self.stub_stat_set, begin=STAT_SET, end=STAT_SET)

    def stub_stat_set(self, machine, _address, _size, _user):
        """Record what FUN_00627170 was called with, leave registers behind and imitate
        its own argument cleanup."""
        read = machine.reg_read
        stack = read(UC_X86_REG_ESP)
        returned_to = self.machine.r32(stack)
        words = tuple(self.machine.r32(stack + 4 + 4 * index) for index in range(ARGUMENTS))
        self.events.append((read(UC_X86_REG_ECX), read(UC_X86_REG_EDX)) + words)
        for register, index in ((UC_X86_REG_EBX, 0), (UC_X86_REG_ESI, 1), (UC_X86_REG_EDI, 2)):
            machine.reg_write(register, sentinel(index, self.case))
        machine.reg_write(UC_X86_REG_EAX, self.answer & MASK32)
        machine.reg_write(UC_X86_REG_ESP, stack + 4 + CALLEE_CLEANUP)
        machine.reg_write(UC_X86_REG_EIP, returned_to)

    def run(self, case, answer):
        """Call FUN_00627220 with `case`'s five words and report what the wrapped call
        saw and what this function leaves behind."""
        self.case = case
        self.answer = answer
        self.events.clear()
        returned = self.machine.call(FUNC, *case, ecx=ECX_IN, edx=EDX_IN, limit=CALL_LIMIT)
        read = self.machine.mu.reg_read
        return {
            "calls": tuple(self.events),
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
        }


def forwarded(case):
    """The one call this function makes, or none for a null unit."""
    first, second, third, fourth, fifth = case
    return () if not first else ((third, second) + (first, second, third, fourth, fifth),)


def model(case, answer, mutation=None):
    """What FUN_00627220 does: hand its five words to FUN_00627170 in order with
    argument 3 in ECX and argument 2 in EDX, skip the call for a null unit and
    answer whatever that callee answered."""
    first, second, third, _fourth, _fifth = case
    calls = forwarded(case)
    answer_value = answer

    if not first:                                             # nothing is called, EAX stays 0
        if mutation == "null_unit_forwards_anyway":            # the TEST/JZ pair dropped
            calls = ((third, second),) + tuple(case)
        else:
            answer_value = 0
    elif mutation == "registers_swapped":                     # ECX and EDX from each other's slots
        calls = ((second, third),) + calls[0][2:]
    elif mutation == "words_reversed":                         # the pushes in the other order
        calls = (calls[0][:2],) + tuple(reversed(case))
    elif mutation == "first_word_dropped":                     # the unit not pushed at all
        calls = (calls[0][:2],) + tuple(case[1:])
    elif mutation == "fifth_word_dropped":
        calls = (calls[0][:2],) + case[:4]
    elif mutation == "no_call":                                # a set unit still not called
        calls = ()

    left = ({index: sentinel(index, case) for index in range(3)} if calls
            else {index: 0 for index in range(3)})             # no callee, nothing left behind
    if mutation == "caller_registers_restored":               # a port that puts them back
        left = {index: 0 for index in left}

    return {
        "calls": calls,
        "eax": answer_value if mutation != "answer_zeroed" else 0,
        "ecx": third if first else ECX_IN,
        "edx": second if first else EDX_IN,
        "ebx": left[0],
        "esi": left[1],
        "edi": left[2],
        "ebp": 0,
        "esp": SP_TOP - (4 if mutation == "ret_cleans_one_word_less" else 0),
        "eip": emu.RET_MAGIC,
    }


MUTATIONS = (
    "null_unit_forwards_anyway", "registers_swapped", "words_reversed", "first_word_dropped",
    "fifth_word_dropped", "no_call", "answer_zeroed", "caller_registers_restored",
    "ret_cleans_one_word_less",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip")


def fixed_cases():
    """Five words that all differ, a null unit with four live words behind it, words
    shared between slots so each forwarded slot has to come from its own one, and
    two answers."""
    return (
        ((0x1000, 0x2000, 0x3000, 0x4000, 0x5000), 0x11),
        ((0, 0x2000, 0x3000, 0x4000, 0x5000), 0x22),                  # the unit is null
        ((0x777, 0x777, 0x888, 0x999, 0xAAA), 0x33),                  # two slots share a value
        ((1, 2, 3, 4, 5), 0),                                         # the answer is zero
        ((0xFFFFFFFF, 1, 2, 3, 4), 0x627220),                         # a word that wraps
        ((0xDEAD, 0xBEEF, 0, 0, 0), 0xCAFEBABE),                      # the last three words null
    )


def random_case(rng):
    case = tuple(rng.choice((0, 1, rng.getrandbits(32))) for _ in range(ARGUMENTS))
    return case, rng.getrandbits(32) ^ 0x5A5A5A5A


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, (case, answer) in enumerate(cases):
        got = rig.run(case, answer)
        want = model(case, answer, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} answer={answer:#x} "
                        f"{key}: got={got[key]!r} want={want[key]!r}")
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} stat_set_if_unit")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()