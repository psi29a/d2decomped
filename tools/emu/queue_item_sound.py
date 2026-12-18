#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004c18b0: queue an item unit's sound and set its channel's volume.

    cd tools/emu && .venv/bin/python queue_item_sound.py \
        --exe ../../../deps/bin/game.exe --mutation-check

The reading (Ghidra `Disasm 0x4c18b0 0x4c1910`, 2026-12-17) is: **EAX** the
item unit, no stack arguments, a plain `RET`. **ESI** keeps the unit; a local
volume dword at `[EBP-4]` starts at 0xc and its address goes to **EDI** for
`FUN_004c16d0` (the unit in **ESI**), whose return is the sound id and whose
output word the body later reads as the volume. It queues
`FUN_004b9a00(0xd8, unit, 0, 0, 0)` (**ECX** the sound, **EDX** the unit,
three stack words). A signed id above 0 queues
`FUN_004b9a00(id, unit, volume, 0, 0)`; a non-zero return (a channel) is then
handed to `FUN_004b9b50(channel, 0xb4)` (**EDX** 0xb4). The answer is the
last call's result, and **ECX** / **EDX** keep the last call's arguments.
XrefsTo measured the call sites `004c1990` (in `FUN_004c1910`) and `004c2638`
(in `FUN_004c25b0`); collision.md, batch 25, carries the same reading.
Re-check:

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x4c18b0 0x4c1910 /tmp/d.txt

# gaps-runs: 004c18b0
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "id_sign_test_dropped",
    "id_test_inverted",
    "base_sound_dropped",
    "base_sound_id_wrong",
    "volume_not_forwarded",
    "volume_initial_wrong",
    "channel_test_dropped",
    "channel_zero_test_inverted",
    "setvol_edx_wrong",
    "last_answer_is_first",
    "resolve_edi_wrong",
    "second_sound_id_wrong",
)

FUNC = 0x4C18B0
NAME = "queue_item_sound"
RESOLVE = 0x4C16D0                                      # FUN_004c16d0, the id and the volume
PLAY = 0x4B9A00                                         # FUN_004b9a00, the sound player
SETVOL = 0x4B9B50                                       # FUN_004b9b50, the channel volume
BASE_SOUND = 0xD8
VOLUME_SEEK = 0xB4
INITIAL_VOLUME = 0xC
CALL_LIMIT = 20000
BASE = emu.STACK + emu.STACK_SIZE - 0x1000              # where machine.call starts
VOLUME_AT = BASE - 12                                   # the local volume dword
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED


class CaseFailure(Exception):
    pass


def signed(value):
    """A word read as a signed id."""
    return value - 0x100000000 if value >> 31 else value


class Case:
    """One call: the unit, the resolve answer and volume word, the sound answers."""

    def __init__(self, unit=0x12345678, resolve_id=5, volume_out=0x1F,
                 play_answers=(0x11111111, 0x22222222), setvol=0x33333333):
        self.unit = unit & 0xFFFFFFFF
        self.resolve_id = resolve_id & 0xFFFFFFFF
        self.volume_out = volume_out
        self.play_answers = tuple(answer & 0xFFFFFFFF for answer in play_answers)
        self.setvol = setvol & 0xFFFFFFFF


def simulate(case, claim=None):
    """The calls the body makes, the answer and the two registers the tail leaves.

    Each hooked callee answers with EAX alone, so ECX and EDX keep the last
    call's arguments when the body returns.
    """
    events = []
    ident = case.resolve_id
    out = VOLUME_AT + 4 if claim == "resolve_edi_wrong" else VOLUME_AT
    events.append(("resolve", case.unit, out))
    base_id = BASE_SOUND + 1 if claim == "base_sound_id_wrong" else BASE_SOUND
    if claim != "base_sound_dropped":
        events.append(("play", base_id, case.unit, 0, 0, 0))
    second = signed(ident) > 0
    if claim == "id_sign_test_dropped":
        second = True
    elif claim == "id_test_inverted":
        second = signed(ident) <= 0
    volume = case.volume_out if case.volume_out is not None else INITIAL_VOLUME
    if claim == "volume_not_forwarded":
        volume = 0
    elif claim == "volume_initial_wrong" and case.volume_out is None:
        volume = 0
    channel = 0
    if second:
        sound_id = 0 if claim == "second_sound_id_wrong" else ident
        events.append(("play", sound_id, case.unit, volume, 0, 0))
        channel = case.play_answers[1]
    set_called = channel != 0
    if claim == "channel_test_dropped":
        set_called = True
    elif claim == "channel_zero_test_inverted":
        set_called = channel == 0
    seek = 0 if claim == "setvol_edx_wrong" else VOLUME_SEEK
    if set_called:
        events.append(("set_volume", channel, seek))
        answer, ecx, edx = case.setvol, channel, seek
    elif second:
        answer, ecx, edx = channel, ident, case.unit
    else:
        answer, ecx, edx = case.play_answers[0], BASE_SOUND, case.unit
    if claim == "last_answer_is_first":
        answer = case.play_answers[0]
    return events, answer, ecx, edx


class World:
    """The rig: the three callees hooked, each answering from the case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        self.plays = 0
        machine.hook(RESOLVE, self.on_resolve, 0)
        machine.hook(PLAY, self.on_play, 3)
        machine.hook(SETVOL, self.on_setvol, 0)

    def reset(self, case):
        self.events = []
        self.plays = 0
        self.case = case

    def reg(self, machine, constant):
        return machine.mu.reg_read(constant)

    def on_resolve(self, machine):
        out = self.reg(machine, UC_X86_REG_EDI)
        self.events.append(("resolve", self.reg(machine, UC_X86_REG_ESI), out))
        if self.case.volume_out is not None:
            machine.w32(out, self.case.volume_out)
        return self.case.resolve_id

    def on_play(self, machine):
        self.events.append(("play", self.reg(machine, UC_X86_REG_ECX), self.reg(machine, UC_X86_REG_EDX),
                            machine.arg(0), machine.arg(1), machine.arg(2)))
        answer = self.case.play_answers[min(self.plays, len(self.case.play_answers) - 1)]
        self.plays += 1
        return answer

    def on_setvol(self, machine):
        self.events.append(("set_volume", self.reg(machine, UC_X86_REG_ECX), self.reg(machine, UC_X86_REG_EDX)))
        return self.case.setvol


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & 0xFFFFFFFF:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_answer, want_ecx, want_edx = simulate(case, claim)
    diffs = []
    answer = machine.call(FUNC, regs={"eax": case.unit, "ebx": EBX_KEEP, "esi": ESI_KEEP,
                                      "edi": EDI_KEEP}, limit=CALL_LIMIT)
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if answer != (want_answer & 0xFFFFFFFF):
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    for name, register, want in (("EBP", UC_X86_REG_EBP, 0), ("EBX", UC_X86_REG_EBX, EBX_KEEP),
                                 ("ESI", UC_X86_REG_ESI, ESI_KEEP), ("EDI", UC_X86_REG_EDI, EDI_KEEP),
                                 ("ECX", UC_X86_REG_ECX, want_ecx), ("EDX", UC_X86_REG_EDX, want_edx)):
        got = mu.reg_read(register)
        if got != (want & 0xFFFFFFFF):
            diffs.append(f"{name} left at {got:#x}, the model wants {want & 0xFFFFFFFF:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    if left != BASE:
        diffs.append(f"ESP left at {left:#x}, the model wants {BASE:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    local = machine.r32(VOLUME_AT)
    want_local = case.volume_out if case.volume_out is not None else INITIAL_VOLUME
    if local != (want_local & 0xFFFFFFFF):
        diffs.append(f"the volume word left at {local:#x}, the model wants {want_local & 0xFFFFFFFF:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(),                                                                    # the long path
        Case(unit=0x23456789, resolve_id=5, volume_out=None,
             play_answers=(0xAAAA0000, 0), setvol=0x44444444),                    # the initial volume
        Case(unit=0x3456789A, resolve_id=0xFFFFFFFF,
             play_answers=(0x55555555, 0x66666666), setvol=0x77777777),           # a negative id
        Case(unit=0x456789AB, resolve_id=0,
             play_answers=(0x88888888, 0x99999999), setvol=0xAAAAAAAA),           # a zero id
        Case(unit=0x56789ABC, resolve_id=1, volume_out=0,
             play_answers=(0x44444444, 0x66666666), setvol=0),                    # a zero volume word
        Case(unit=0x6789ABC0, resolve_id=0x7FFFFFFF, volume_out=0x22,
             play_answers=(0x12121212, 0x80000000), setvol=0x77777777),           # a high channel
        Case(unit=0, resolve_id=0, play_answers=(0xBBBBCCCC, 0), setvol=0),       # a null unit
    ]


def random_cases(rng, count):
    """Units, ids, volume words and callee answers of other shapes."""
    cases = []
    for _ in range(count):
        ident = rng.choice((rng.randrange(0, 1 << 32), 0, 0xFFFFFFFF, 0x7FFFFFFF, 0x80000000,
                            rng.randrange(1, 100)))
        channel = rng.choice((0, rng.randrange(0, 1 << 32)))
        cases.append(Case(unit=rng.choice((0, rng.randrange(0, 1 << 32))),
                          resolve_id=ident,
                          volume_out=rng.choice((None, 0, rng.randrange(0, 1 << 32))),
                          play_answers=(rng.randrange(0, 1 << 32), channel),
                          setvol=rng.choice((0, rng.randrange(0, 1 << 32)))))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    volume = "unset" if case.volume_out is None else format(case.volume_out, "#x")
    answers = " ".join(format(a, "#x") for a in case.play_answers)
    return (f"unit {case.unit:#x}, id {case.resolve_id:#x}, volume word {volume}, "
            f"answers {answers}, setvol {case.setvol:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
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
    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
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
