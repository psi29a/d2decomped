#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0061c330: read three words of the environment record into three slots.

    cd tools/emu && .venv/bin/python env_time_triple_read.py \
        --exe /path/to/game.exe --mutation-check

The reading (Ghidra `Disasm 0x61c330 0x61c358`, 2026-12-19) is: four stack words,
the game pointer at [EBP+8] and three output pointers at [EBP+0xc], [EBP+0x10]
and [EBP+0x14]; the game pointer moves into ECX and goes to `FUN_0061aa60`,
which answers the environment record at game +4 on a bare `RET` (lighting.md
"Environment accessors"), and three dwords of that answer are stored through the
three pointers: +0 the phase index, +8 the time in frames, +0x30 the eclipse.
The callee's own null arm (a fatal at line 0x547 through `FUN_00408090`,
`FUN_00408a60` and `FUN_00681e09`) is out of reach here because the entry passes
whatever word it was handed, so the oracle hooks the callee and checks the word
the entry hands over.

    0061c330  PUSH EBP
    0061c331  MOV EBP,ESP
    0061c333  MOV ECX,dword ptr [EBP + 0x8]   ; the game pointer becomes ECX
    0061c336  CALL 0x0061aa60                 ; the environment record
    0061c33b  MOV ECX,dword ptr [EAX]         ; the phase index
    0061c33d  MOV EDX,dword ptr [EBP + 0xc]   ; the first output pointer
    0061c340  MOV dword ptr [EDX],ECX
    0061c342  MOV ECX,dword ptr [EAX + 0x8]   ; the time, in frames
    0061c345  MOV EDX,dword ptr [EBP + 0x10]  ; the second
    0061c348  MOV dword ptr [EDX],ECX
    0061c34a  MOV EAX,dword ptr [EAX + 0x30]  ; the eclipse
    0061c34d  MOV ECX,dword ptr [EBP + 0x14]  ; the third
    0061c350  MOV dword ptr [ECX],EAX
    0061c352  POP EBP
    0061c353  RET 0x10

The two callers both build an S->C `[53]` packet out of the three words:
`FUN_0052d7b0` (the server frame's first step, network.md "One frame") reads a
pointer at an object's +0xbc and sends the packet from 0x52d800, and
`FUN_0053abe0` (net-join.md's join path) reads `game + 0xbc + act * 4` and sends
it from 0x53ac4f; `scmd_copy_10` (`FUN_0053c900`) copies the ten bytes. The
packet's first byte is the low byte of the phase index, so the three words are
the act's time-of-day state. Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x61c330 0x61c358 /tmp/d.txt

# gaps-runs: 0061c330
"""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "call_dropped",
    "game_arg_wrong",
    "first_slot_wrong",
    "second_slot_wrong",
    "third_slot_wrong",
    "type_from_plus_4",
    "time_from_plus_c",
    "eclipse_from_plus_28",
    "order_swapped",
    "ret_word_wrong",
)

FUNC = 0x61C330
NAME = "env_time_triple_read"
ENVIRONMENT = 0x61AA60                            # FUN_0061aa60: ECX the game, a bare ret
RECORD_SIZE = 0x38                                # the environment struct (lighting.md)
SLOT_SIZE = 16                                    # sentinels around each output pointer
GUARD_SIZE = 16                                   # sentinels below the entry's frame
TYPE_OFF, TIME_OFF, ECLIPSE_OFF = 0x0, 0x8, 0x30  # the three words read of the record
ARGC = 4                                          # the game pointer and three output pointers
CALL_LIMIT = 200000
MASK = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


def pattern(size, seed):
    """A block with no zero byte in it, so a written zero shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000          # where machine.call leaves ESP
FRAME_ESP = ENTRY_ESP - 4 * (1 + ARGC)                   # the frame the entry's own RET leaves


class World:
    """The rig: the environment lookup scripted, the word it is asked for recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.asked = []
        self.answer = 0
        machine.hook(ENVIRONMENT, self.on_environment, 0)

    def reset(self, case):
        self.asked = []
        self.answer = case.record

    def on_environment(self, machine):
        self.asked.append(machine.mu.reg_read(UC_X86_REG_ECX))
        return self.answer


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    rng = random.Random(20261219)
    def word():
        return rng.randrange(1, 1 << 30)
    return [
        Case(machine, game=0x20010000, words=(word(), word(), word())),
        Case(machine, game=0, words=(word(), word(), word())),
        Case(machine, game=0x20018000, words=(0, 0, 0)),
        Case(machine, game=0x20020000, words=(MASK, MASK, MASK)),
        Case(machine, game=0x20028000, words=(word(), 0, word())),
    ]


class Case:
    """One call: the game pointer the entry is handed, the three words the
    environment record holds and the three output slots."""

    def __init__(self, machine, game, words):
        self.game = game & MASK
        self.words = tuple(word & MASK for word in words)
        self.record = machine.alloc(RECORD_SIZE)
        self.slots = [machine.alloc(SLOT_SIZE) for _ in range(3)]

    def arm(self, machine):
        """Seed the record, the three slots and the sentinels below the frame."""
        machine.mu.mem_write(self.record, pattern(RECORD_SIZE, 0x5A))
        for offset, word in zip((TYPE_OFF, TIME_OFF, ECLIPSE_OFF), self.words):
            machine.mu.mem_write(self.record + offset, dword(word))
        for slot in self.slots:
            machine.mu.mem_write(slot, pattern(SLOT_SIZE, 0xA5))
        machine.mu.mem_write(ENTRY_ESP - GUARD_SIZE, pattern(GUARD_SIZE, 0x6B))


def simulate(case, claim=None):
    """(the word the lookup is asked for, the three words the slots hold, the
    answer in EAX) for one case."""
    game = 0 if claim == "game_arg_wrong" else case.game
    words = list(case.words)
    if claim == "first_slot_wrong":
        words[0] = case.words[1]
    elif claim == "second_slot_wrong":
        words[1] = case.words[2]
    elif claim == "third_slot_wrong":
        words[2] = case.words[0]
    elif claim == "type_from_plus_4":
        words[0] = case.words[1]
    elif claim == "time_from_plus_c":
        words[1] = case.words[2]
    elif claim == "eclipse_from_plus_28":
        words[2] = case.words[1]
    elif claim == "order_swapped":
        words = [words[1], words[0], words[2]]
    asked = [] if claim == "call_dropped" else [game]
    return tuple(asked), tuple(words), game


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    world.reset(case)
    want_asked, want_words, want_eax = simulate(case, claim)
    case.arm(machine)
    diffs = []
    machine.call(FUNC, case.game, case.slots[0], case.slots[1], case.slots[2],
                 limit=CALL_LIMIT)
    mu = machine.mu
    if tuple(world.asked) != want_asked:
        diffs.append(f"the lookup was asked for {show_words(world.asked)}, the model wants {show_words(want_asked)}")
    for index, slot in enumerate(case.slots):
        got = machine.r32(slot)
        if got != want_words[index]:
            diffs.append(f"slot {index} holds {got:#x}, the model wants {want_words[index]:#x}")
        kept = bytes(mu.mem_read(slot + 4, SLOT_SIZE - 4))
        if kept != pattern(SLOT_SIZE, 0xA5)[4:]:
            diffs.append(f"slot {index} lost the bytes past its first word")
    # the entry leaves the last word it stored, the eclipse, in EAX
    answer = mu.reg_read(UC_X86_REG_EAX)
    want_eax = (want_words[2] if claim != "call_dropped" else 0)
    if answer != want_eax:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_eax:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = ENTRY_ESP + (4 if claim == "ret_word_wrong" else 0)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    for name, register in (("EBX", UC_X86_REG_EBX), ("ESI", UC_X86_REG_ESI), ("EDI", UC_X86_REG_EDI)):
        got = mu.reg_read(register)
        if got:
            diffs.append(f"{name} left at {got:#x}, the model wants 0x0")
    # the entry's own frame holds the four argument words it read
    frame = [machine.r32(FRAME_ESP + 4 + 4 * index) for index in range(ARGC)]
    if frame != [case.game] + case.slots:
        diffs.append(f"the frame held {show_words(frame)}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def show_words(words):
    return "[" + ", ".join(f"{word & MASK:#x}" for word in words) + "]"


def random_cases(rng, machine, count):
    """Game pointers and environment words of other shapes."""
    cases = []
    for _ in range(count):
        game = rng.choice((0, 0x20030000 + rng.randrange(0, 0x4000) * 16))
        words = tuple(rng.randrange(0, 1 << 32) for _ in range(3))
        cases.append(Case(machine, game=game, words=words))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    words = ", ".join(f"{word:#x}" for word in case.words)
    return f"game {case.game:#x}, record words [{words}]"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261219)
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
    cases += random_cases(random.Random(args.seed), machine, max(0, args.count - len(cases)))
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