# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's Stand Still key check, FUN_0044ce90.

Run: cd tools/emu; .venv/bin/python -u keyconfig_stand_still_held.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0044ce90

The key state behind `DAT_007a0664`, called by `FUN_0044efa0` at 0x44f04c
(the one call site XrefsTo shows). No arguments, and the prologue saves the
caller's ESI.

Two passes run over the Stand Still action, 0x24 per controls.md. The first
asks slot 1, the second slot 0. Each pass calls `FUN_00469d90` (ECX the
function, EDX the slot) and steps on when it reports a key, then
`FUN_00469aa0` (names.tsv's keyconfig_key_of) for that slot's key, stepping on
unless the key is 0xffff. The key goes to `GetAsyncKeyState`, the import the
pointer at 0x6cc460 names, and the high bit of its word is the held bit.

The first pass stores 1 at 0x7a0664 and returns when the key is held. Any
other route reaches the second pass, which stores 1 when its key is held and
0 otherwise, and the two routes that never reach a key store 0 as well.

The rig hooks the two key helpers and the import the pointer names, records
the words each is handed, seeds 0x7a0664 and the dword after it and reads the
dword back after the run. Fixed cases cover a held first key, a first key
that is not held with a held second, a first slot without a key and a held
second, two slots without a key, a first key of 0xffff with a held second,
two keys of 0xffff, a second key whose word carries bit 7 only, and a first
key that is not held with a second slot without a key; the rest up to `--count` are random.
`--mutation-check` plants defects in the model and requires each to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x44CE90
HAS_KEY = 0x469D90                              # does the pair have a key?
KEY_OF = 0x469AA0                               # keyconfig_key_of
KEY_POINTER = 0x6CC460                          # the GetAsyncKeyState import pointer
FLAG = 0x7A0664                                 # the dword the function stores
FLAG_NEXT = 0x7A0668                            # the dword after it
FUNCTION = 0x24                                 # Stand Still, controls.md
NO_KEY = 0xFFFF                                 # the "no key" word
HELD_BIT = 0x8000                               # the held bit of the word
FLAG_SEED = 0x5A5A0000                          # what the rig leaves at the flag
FLAG_NEXT_SEED = 0x12340000                     # what the rig leaves after it
ENTRY_EAX = 0x42430000                          # what the rig hands the entry
KEEP_EBX = 0x12345678                           # a register the run must keep
KEEP_ESI = 0x9ABCDEF0                           # a register the run must restore
CALL_LIMIT = 5000


class CaseFailure(Exception):
    pass


class Case:
    """One check: the two slots' key answers and the state each key reports."""

    def __init__(self, machine, has1=1, key1=0x30, state1=0x8001,
                 has0=1, key0=0x31, state0=0x8000):
        self.has1 = has1 & 0xFFFFFFFF
        self.key1 = key1 & 0xFFFF
        self.has0 = has0 & 0xFFFFFFFF
        self.key0 = key0 & 0xFFFF
        self.states = {self.key1: state1 & 0xFFFF, self.key0: state0 & 0xFFFF}

    def state_of(self, key):
        return self.states.get(key & 0xFFFF, 0)


def entry_stack():
    """The ESP machine.call starts FUN_0044ce90 at: a return word and no arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def held(state, claim=None):
    """Whether a GetAsyncKeyState word counts as held, the way the model says."""
    if claim == "held_test_dropped":
        return True
    mask = 0x80 if claim == "held_bit_wrong" else HELD_BIT
    return bool(state & mask)


def one_pass(case, slot, kind, none, claim, first):
    """One slot's pass: its calls, the value they leave in EAX and its verdict."""
    events = []
    eax = ENTRY_EAX
    has = case.has1 if first else case.has0
    key = case.key1 if first else case.key0
    if claim != "has_call_dropped":
        events.append(("has", kind, slot))
        eax = has
    if has or claim == "has_zero_treated_set":
        if claim != "key_call_dropped":
            events.append(("key", kind, slot))
            eax = key
        if (key & 0xFFFF) != none or claim == "no_key_check_dropped":
            if claim != "async_call_dropped":
                events.append(("async", (key + 1 if claim == "async_arg_wrong" else key) & 0xFFFF))
                eax = case.state_of(key)
            if held(case.state_of(key), claim):
                return events, eax, True
            if not first:
                return events, eax, False
    return events, eax, None


def model(case, claim=None):
    """The events game.exe should record, the value in EAX and the flag word."""
    kind = FUNCTION + 1 if claim == "function_id_wrong" else FUNCTION
    none = 0xFFFE if claim == "no_key_value_wrong" else NO_KEY
    first = 0 if claim == "slot_wrong" else 1
    second = 1 if claim == "second_slot_wrong" else 0
    events, eax, verdict = one_pass(case, first, kind, none, claim, True)
    if verdict:
        value = 2 if claim == "held_store_value_wrong" else 1
        if claim != "first_pass_returns":
            return events, eax, value
    if claim == "second_pass_dropped":
        return events, eax, FLAG_SEED
    if claim == "first_pass_clears":
        return events, eax, 0
    more, eax, verdict = one_pass(case, second, kind, none, claim, False)
    events += more
    if verdict is None:
        value = FLAG_SEED if claim == "clear_store_dropped" else 0
    elif verdict:
        value = 2 if claim == "held_store_value_wrong" else 1
    else:
        value = 1 if claim == "clear_value_wrong" else 0
    return events, eax, value


class World:
    """The rig: the two key helpers and the import, each recording what it is handed."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(HAS_KEY, self.on_has, 0)
        machine.hook(KEY_OF, self.on_key, 0)
        # the import the pointer names: its stub entry answers, so the slot is replaced
        address = machine.r32(KEY_POINTER)
        machine.slots[address] = ("GetAsyncKeyState", lambda e: (self.on_async(e), 1))

    def reset(self, case):
        self.events = []
        self.case = case
        self.machine.w32(FLAG, FLAG_SEED)
        self.machine.w32(FLAG_NEXT, FLAG_NEXT_SEED)

    def on_has(self, machine):
        self.events.append(("has", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return self.case.has1 if machine.mu.reg_read(UC_X86_REG_EDX) else self.case.has0

    def on_key(self, machine):
        self.events.append(("key", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return self.case.key1 if machine.mu.reg_read(UC_X86_REG_EDX) else self.case.key0

    def on_async(self, machine):
        self.events.append(("async", machine.arg(0)))
        return self.case.state_of(machine.arg(0))


def verify(machine, world, case, claim=None):
    """One real check against the model, or against a bent model when claimed."""
    world.reset(case)
    sp = entry_stack()
    events, want, flag = model(case, claim)
    got = machine.call(ADDR, limit=CALL_LIMIT,
                       regs={"eax": ENTRY_EAX, "ebx": KEEP_EBX, "esi": KEEP_ESI})
    left_want = sp + 8 if claim == "stack_words_wrong" else sp + 4
    esi_want = KEEP_ESI + 1 if claim == "esi_not_restored" else KEEP_ESI
    answer = want + 4 if claim == "return_value_wrong" else want
    address = FLAG_NEXT if claim == "flag_address_wrong" else FLAG
    diffs = []
    if world.events != events:
        diffs.append(f"the events were {world.events}, the model wants {events}")
    if got != answer:
        diffs.append(f"EAX left at {got:#x}, the model wants {answer:#x}")
    found = machine.r32(address)
    if found != flag:
        diffs.append(f"the dword at {address:#x} is {found:#x}, the model wants {flag:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != left_want:
        diffs.append(f"ESP left at {left:#x}, the model wants {left_want:#x}")
    if machine.mu.reg_read(UC_X86_REG_ESI) != esi_want:
        diffs.append(f"ESI is {machine.mu.reg_read(UC_X86_REG_ESI):#x}, "
                     f"the model wants {esi_want:#x}")
    if machine.mu.reg_read(UC_X86_REG_EBX) != KEEP_EBX:
        diffs.append(f"EBX is {machine.mu.reg_read(UC_X86_REG_EBX):#x}, "
                     f"the model wants {KEEP_EBX:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


CLAIMS = (
    "slot_wrong",
    "second_slot_wrong",
    "function_id_wrong",
    "has_call_dropped",
    "has_zero_treated_set",
    "key_call_dropped",
    "async_call_dropped",
    "async_arg_wrong",
    "no_key_value_wrong",
    "no_key_check_dropped",
    "first_pass_returns",
    "first_pass_clears",
    "second_pass_dropped",
    "held_bit_wrong",
    "held_test_dropped",
    "held_store_value_wrong",
    "clear_value_wrong",
    "clear_store_dropped",
    "flag_address_wrong",
    "return_value_wrong",
    "esi_not_restored",
    "stack_words_wrong",
)


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                                 # the first key held
        Case(machine, state1=0x0001),                                  # the second key held
        Case(machine, has1=0, has0=1),                                 # the first slot has no key
        Case(machine, has1=0, has0=0),                                 # neither slot has a key
        Case(machine, key1=NO_KEY),                                    # a first key of 0xffff
        Case(machine, key1=NO_KEY, key0=NO_KEY),                       # two keys of 0xffff
        Case(machine, state1=0x0001, state0=0x0080),                   # bit 7 only on the second
        Case(machine, state1=0x0000, has0=0),                          # the first pass falls through
    ]


def random_cases(rng, machine, count):
    """Random checks: the two slots' answers and the states their keys report."""
    cases = []
    for _ in range(count):
        cases.append(Case(machine,
                          has1=rng.choice((0, 1, 0x2A)), key1=rng.randrange(0x40),
                          state1=rng.choice((0, 0x8000, 0x0080, 0x0100, rng.randrange(0x10000))),
                          has0=rng.choice((0, 1, 0x2A)), key0=rng.randrange(0x40),
                          state0=rng.choice((0, 0x8000, 0x0080, 0x0100, rng.randrange(0x10000)))))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"slot 1 has {case.has1:#x} key {case.key1:#x}, slot 0 has {case.has0:#x} "
            f"key {case.key0:#x}, states {case.states}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_0044ce90 keyconfig_stand_still_held")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_0044ce90.{claim}")
            print(f"caught FUN_0044ce90.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()