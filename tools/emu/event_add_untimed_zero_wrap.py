#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00541650: the untimed-event wrapper that pushes a constant zero, verified on local game.exe 1.14d.

Run: uv run python event_add_untimed_zero_wrap.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 00541650

The reading (capstone over the raw bytes, re-run 2026-12-25; Ghidra agrees that
the body is one call) of 0x541650..0x54166e, stdcall with three stack words
plus ECX the game and EDX the unit: `mov ebx,[ebp+8]` takes the first word
(the event id), `mov eax,edx` the unit, `mov edi,ecx` the game; then it pushes
its third word, its second word and a constant 0 (in that order, so the callee
sees 0, arg2, arg3 above the return address) and calls `event_add_untimed`
(0x5415e0, names.tsv). Nothing between the call and the epilogue touches EAX:
the callee's answer goes out on it. The wrapper pops EDI/EBX/EBP back — the
incoming EBX survives — and `ret 0xc` cleans its own three words; the constant
zero and the two payload words belong to the callee, whose `ret 0xc` at
0x54164a pops them (so the hook below takes nstack 3). The callee checks the
event id against 15 (`cmp ebx,0xf` at 0x5415e3), allocates its node through
FUN_00540df0 with ECX = the game, flags it 4 and frame -1, and stores the
three words at node +0x2c, +0x14 and +0x18. The sibling FUN_00541680 forwards
all four of its own stack words (`ret 0x10` at 0x5416a0); the constant zero is
what sets this one apart. Three call sites (game-calls.tsv): FUN_00553f00
pushes three zeros at 0x553f0f..0x553f13, FUN_0059f8a0 pushes three zeros at
0x59f8c9..0x59f8cd (missile-unit-reset-mode.md:17), and FUN_005d18e0 pushes
event id 5 at 0x5d197c above two words of its own frame. The function is
unnamed in names.tsv, so this doc names it `event_add_untimed_zero_wrap` for
what it does. Checks game.exe only; mutants are planted in the model.

Re-check with:

    cd tools/emu && .venv/bin/python event_add_untimed_zero_wrap.py \
        --exe /path/to/game.exe --mutation-check
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "event_id_from_second_arg",
    "unit_game_swapped",
    "game_register_dropped",
    "zero_word_replaced_by_event_id",
    "payload_order_swapped",
    "stack_words_rotated",
    "return_value_zeroed",
    "ebx_restore_dropped",
)

FUNC = 0x541650
NAME = "event_add_untimed_zero_wrap"
CALLEE = 0x5415E0                                   # event_add_untimed: id in EBX, unit EAX, game EDI; ret 0xc at 0x54164a
INCOMING_EBX = 0x0ABCD123                           # a value the incoming EBX can hold; it must come back
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    """The one call the wrapper makes and what it carries; every case reaches it (no branches)."""
    event_id = case.event_id
    if claim == "event_id_from_second_arg":
        event_id = case.payload_a
    eax, edi = case.unit, case.game
    if claim == "unit_game_swapped":
        eax, edi = case.game, case.unit
    if claim == "game_register_dropped":
        edi = 0
    words = [0, case.payload_a, case.payload_b]
    if claim == "zero_word_replaced_by_event_id":
        words[0] = case.event_id
    if claim == "payload_order_swapped":
        words[1], words[2] = words[2], words[1]
    if claim == "stack_words_rotated":
        words = [case.payload_b, 0, case.payload_a]
    answer = 0 if claim == "return_value_zeroed" else case.answer
    return [(event_id, eax, edi, *words)], answer


def entry_stack():
    """The ESP machine.call starts FUN_00541650 at (before its return word)."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class World:
    """The rig: event_add_untimed hooked, answering a distinct value per case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(CALLEE, self.on_callee, 3)      # the callee pops its three words (ret 0xc at 0x54164a)

    def reset(self, case):
        self.events = []
        self.case = case

    def on_callee(self, e):
        mu = e.mu
        self.events.append((mu.reg_read(UC_X86_REG_EBX) & 0xFFFFFFFF,
                            mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF,
                            mu.reg_read(UC_X86_REG_EDI) & 0xFFFFFFFF,
                            e.arg(0), e.arg(1), e.arg(2)))
        return self.case.answer


def show(events):
    return "[" + ", ".join("(" + ", ".join(f"{v:#x}" for v in event) + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_answer = simulate(case, claim)
    diffs = []
    answer = machine.call(FUNC, case.event_id, case.payload_a, case.payload_b,
                          ecx=case.game, edx=case.unit, limit=CALL_LIMIT,
                          regs={"EBX": case.ebx_value})
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if answer != want_answer & 0xFFFFFFFF:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x} "
                     f"(the callee's answer carried through untouched)")
    got_ebx = mu.reg_read(UC_X86_REG_EBX)
    want_ebx = case.event_id if claim == "ebx_restore_dropped" else case.ebx_value
    if got_ebx != want_ebx & 0xFFFFFFFF:
        diffs.append(f"EBX left at {got_ebx:#x}, the model wants {want_ebx & 0xFFFFFFFF:#x} "
                     f"(the incoming EBX must come back through the saved word)")
    for name, register in (("EBP", UC_X86_REG_EBP), ("ESI", UC_X86_REG_ESI)):
        got = mu.reg_read(register)
        if got:
            diffs.append(f"{name} left at {got:#x}, the model wants 0x0")
    left = mu.reg_read(UC_X86_REG_ESP)
    if left != entry_stack():
        diffs.append(f"ESP left at {left:#x}, the model wants {entry_stack():#x} "
                     f"(the callee pops three words, the wrapper ret 0xc its own)")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


class Case:
    """One call: the three stack words, the two register sources and the answer.

    Each shape keeps its fields apart where a claim needs them to differ.
    """

    def __init__(self, event_id, payload_a, payload_b, game, unit, answer,
                 ebx_value=INCOMING_EBX):
        self.event_id = event_id & 0xFFFFFFFF
        self.payload_a = payload_a & 0xFFFFFFFF
        self.payload_b = payload_b & 0xFFFFFFFF
        self.game = game & 0xFFFFFFFF
        self.unit = unit & 0xFFFFFFFF
        self.answer = answer & 0xFFFFFFFF
        self.ebx_value = ebx_value & 0xFFFFFFFF


def distinct(values):
    return len(set(values)) == len(values)


def make_case(rng, shape=None):
    """One case per shape; the two shapes are the real call sites' own."""
    if shape is None:
        shape = rng.choice(("callers_zeros", "id_and_payload"))

    def nonzero():
        return rng.randrange(1, 0x7FFF_FFFE)

    if shape == "callers_zeros":                     # FUN_00553f00 and FUN_0059f8a0: three zeros
        while True:
            case = Case(0, 0, 0, nonzero(), nonzero(), nonzero())
            if distinct((case.game, case.unit, case.answer)):
                return case
    while True:                                      # FUN_005d18e0: an id and two payload words
        case = Case(rng.randrange(1, 15), nonzero(), nonzero(), nonzero(), nonzero(), nonzero())
        if distinct((case.event_id, case.payload_a, case.payload_b,
                     case.game, case.unit, case.answer)):
            return case


def fixed_cases():
    """The cases that pin each part of the reading, including every mutant's witness."""
    rng = random.Random(20261225)
    cases = [make_case(rng, "callers_zeros"), make_case(rng, "id_and_payload")]
    for _ in range(4):
        cases.append(make_case(rng))
    return cases


def random_cases(rng, count):
    return [make_case(rng) for _ in range(count)]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"id {case.event_id:#x}, payload {case.payload_a:#x}/{case.payload_b:#x}, "
            f"game {case.game:#x}, unit {case.unit:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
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
    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from exc
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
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
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()