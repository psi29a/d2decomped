# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0046cab0 (unit_sound_request) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python unit_sound_request.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0046cab0

`FUN_0046cab0` (`0x46cab0..0x46cb3a`, 139 bytes, plain `RET`, no stack
argument)
keeps the unit in ESI and builds the seven-dword sound request of
collision.md's position records. The body, from `Disasm.java
0046cab0..0046cb3a` on 2026-12-22:

    0046cab0  PUSH EBP / MOV EBP,ESP / SUB ESP,0x1c, then seven dwords
              cleared from [ebp-0x1c] to [ebp-0x4]: the request block
    0046cacd  the type word at [unit+0] picks where the position comes
              from. Types 2, 4 and 5 read the unit's path struct at
              [unit+0x2c] with no null test: +0xc for the first field,
              +0x10 for the second (0046caf1)
    0046cafa  the other types -- 0, 1, 3 and anything above 5 -- call
              path_get_x (0x6488c0, a word at +2, RET 4) then
              path_get_y (0x648900, a word at +6, likewise) on that
              struct, and 0 takes the place of either when it is null
    0046cb24  LEA EDX,[ebp-0x1c], pushed; the unit goes out in EDX and
              the id 8 in ECX, then FUN_004aff60 runs. Its answer is
              not stored: EAX answers with what it gave back

The four call sites of `XrefsTo 0x46cab0` are the ambient-sound wrappers
`FUN_0046d070`, `FUN_0046d110`, `FUN_0046d280` and `FUN_0046d310`.

## The oracle

The rig owns a unit block, an optional path struct with its two live
words and three dwords behind the static pair, and hooks the two helpers
and the sound caller at the stack counts their own `RET`s take. Each run
fills the request's frame words with a sentinel first, so the seven clears
are visible in what they leave; the observables are the ordered calls with
their arguments, those seven frame dwords after the call, EAX and ESP on
the way out, and whether the read of the static path through a null struct
faults. Eight fixed cases cover a live path on each side of the type test,
both boundaries of that test (type 3 dynamic, type 6 dynamic), a null path
on the dynamic side, a null path on the static side -- which faults before
either store -- and one whose words are equal on both sides.

`--mutation-check` plants twelve model defects and requires a run to catch
one: `the_type_test_takes_other_types`, `the_null_path_check_is_gone`,
`the_missing_position_is_not_zero`, `the_static_x_is_the_other_word`,
`the_second_static_word_comes_from_plus_twenty`,
`the_live_coordinates_switch_places`,
`the_cleared_words_stop_at_the_second`,
`the_position_words_start_one_slot_later`,
`the_type_is_read_from_the_path_pointer`,
`the_sound_id_is_another_number`,
`the_unit_is_not_handed_to_the_sound_caller` and
`the_block_goes_out_one_word_higher`.

Run it with `cd tools/emu && ./.venv/bin/python unit_sound_request.py
--exe /path/to/game.exe [--count N] [--mutation-check]`. The d2d side of
these ambient sounds is not compared here.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x46CAB0
NAME = "unit_sound_request"

PATH_X = 0x6488C0            # path_get_x: a word at +2, RET 4 over the caller's word
PATH_Y = 0x648900            # path_get_y: a word at +6, likewise
SOUND = 0x4AFF60             # (id in ECX, unit in EDX, the block on the stack), one word

LIVE_X_OFF = 0x2             # the words both helpers read, out of the path struct
LIVE_Y_OFF = 0x6
STATIC_FIRST_OFF = 0xC       # the two dwords types 2, 4 and 5 read directly
STATIC_SECOND_OFF = 0x10
STATIC_THIRD_OFF = 0x14      # a third dword behind them, for one mutant only

TYPE_OFF = 0x0               # the unit's type word
PATH_FIELD_OFF = 0x2C        # and its path struct
BLOCK_WORDS = 7              # the dwords cleared before the position goes in
SOUND_ID = 8                 # the constant this call site hands to FUN_004aff60
STATIC_TYPES = (2, 4, 5)     # types 4 and 5 join type 2; anything above 5 does not

SENTINEL = 0xDEADBEEF        # what a frame word would still hold when nothing clears it
KEEP_EBX = 0xEB3EB3EB        # registers this function leaves alone
KEEP_EDI = 0xED1ED1ED
BASE = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.call leaves the stack pointer
BLOCK = BASE - 8 - 0x1C      # EBP is BASE-8 once it pushed, and the frame starts at -0x1c
WORD_MASK = 0xFFFF_FFFF
CALL_LIMIT = 400


class CaseFailure(Exception):
    """A difference between a run and the model."""


def _u32(value):
    return value & WORD_MASK


def u16(value):
    """The low word of a planted coordinate, as both helpers hand it back."""
    return _u32(value) & 0xFFFF


class Rig:
    """The emulated game with the two path helpers and the sound caller hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.answer = 0
        machine.hook(PATH_X, lambda e: self.on_helper(e, LIVE_X_OFF), 1)
        machine.hook(PATH_Y, lambda e: self.on_helper(e, LIVE_Y_OFF), 1)
        machine.hook(SOUND, self.on_sound, 1)

    def on_helper(self, machine, offset):
        """Which coordinate was asked for, the struct it was asked about and its word."""
        path = _u32(machine.arg(0))
        word = u16(machine.r16(path + offset)) if path else 0
        self.calls.append(("path", offset, path, word))
        return word

    def on_sound(self, machine):
        """The id and the unit it was given and the request block's address."""
        pointer = _u32(machine.arg(0))
        calls = self.calls
        calls.append(("sound", _u32(machine.mu.reg_read(emu.UC_X86_REG_ECX)),
                      _u32(machine.mu.reg_read(emu.UC_X86_REG_EDX)), pointer))
        return self.answer


def plant(machine, case):
    """The unit's type and struct, the struct's words, and a filled request frame."""
    unit, path = _u32(case["unit"]), _u32(case["path"])
    machine.w32(unit + TYPE_OFF, _u32(case["type"]))
    machine.w32(unit + PATH_FIELD_OFF, _u32(path))
    if path:
        machine.mu.mem_write(path + LIVE_X_OFF, struct.pack("<H", u16(case["live_x"])))
        machine.mu.mem_write(path + LIVE_Y_OFF, struct.pack("<H", u16(case["live_y"])))
        machine.w32(path + STATIC_FIRST_OFF, _u32(case["static_first"]))
        machine.w32(path + STATIC_SECOND_OFF, _u32(case["static_second"]))
        machine.w32(path + STATIC_THIRD_OFF, _u32(case["third"]))
    machine.mu.mem_write(BLOCK, struct.pack("<" + "I" * BLOCK_WORDS,
                                            *((SENTINEL,) * BLOCK_WORDS)))


def expected(case, claim=None):
    """What one case hands over: its calls in order and the frame after them."""
    unit, path = _u32(case["unit"]), _u32(case["path"])
    kind = _u32(case["type"])
    group = kind in STATIC_TYPES
    if claim == "the_type_test_takes_other_types":
        group = not group
    if claim == "the_type_is_read_from_the_path_pointer":
        # a struct pointer read as the type word lands outside both sets, null or not
        group = False

    calls = []
    if group:
        first, second = _u32(case["static_first"]), _u32(case["static_second"])
        if claim == "the_static_x_is_the_other_word":
            first = _u32(case["static_second"])
        if claim == "the_second_static_word_comes_from_plus_twenty":
            second = _u32(case["third"])
        faulted = not path          # both of those reads go through the null struct
    else:
        faulted = False
        if path or claim == "the_null_path_check_is_gone":
            calls += [("path", LIVE_X_OFF, path, u16(case["live_x"]))]
            calls += [("path", LIVE_Y_OFF, path, u16(case["live_y"]))]
            first, second = u16(case["live_x"]), u16(case["live_y"])
            if claim == "the_live_coordinates_switch_places":
                first, second = second, first
        else:
            missing = 0xFFFF if claim == "the_missing_position_is_not_zero" else 0
            first, second, faulted = missing, missing, False

    block = [0] * BLOCK_WORDS
    if not faulted:
        if claim == "the_position_words_start_one_slot_later":
            block[1], block[2] = first, second
        else:
            block[0], block[1] = first, second
        if claim == "the_cleared_words_stop_at_the_second":
            block = [first, second] + [SENTINEL] * (BLOCK_WORDS - 2)

    if not faulted:                 # a fault during the first field never reaches the sound caller
        calls.append(("sound",
                      SOUND_ID + 1 if claim == "the_sound_id_is_another_number" else SOUND_ID,
                      0 if claim == "the_unit_is_not_handed_to_the_sound_caller" else unit,
                      BLOCK + 4 if claim == "the_block_goes_out_one_word_higher" else BLOCK))
    return {"calls": tuple(tuple(call) for call in calls), "block": tuple(block), "faulted": faulted}


def verify(machine, rig, case, claim=None):
    """One run of the real function against the model's expectation."""
    plant(machine, case)
    rig.calls = []
    rig.answer = _u32(case["answer"])

    try:
        machine.call(FUNC, regs={"esi": _u32(case["unit"]), "ebx": KEEP_EBX, "edi": KEEP_EDI},
                     limit=CALL_LIMIT)
    except RuntimeError:                     # Emu.call turns a unicorn fault into RuntimeError
        observed = {"calls": tuple(rig.calls), "block": frame(machine), "faulted": True}
    else:
        observed = {"calls": tuple(rig.calls), "block": frame(machine), "faulted": False,
                    "registers": (_u32(machine.mu.reg_read(UC_X86_REG_EAX)),
                                  _u32(machine.mu.reg_read(UC_X86_REG_ESP)))}

    def require(label, got, want):
        if got != want:
            raise CaseFailure(f"{label}: got {got!r} want {want!r}")

    want = expected(case, claim)
    require("calls", observed["calls"], want["calls"])
    require("request block", observed["block"], want["block"])
    if want["faulted"] != observed["faulted"]:
        raise CaseFailure(f"the call faulted: {observed['faulted']} want {want['faulted']}")
    if not want["faulted"]:
        # a bare RET leaves the stack pointer where this call's own return marker sat
        require("EAX and ESP", observed["registers"], (_u32(case["answer"]), BASE))

    for name, register, value in (("EBX", UC_X86_REG_EBX, KEEP_EBX), ("EDI", UC_X86_REG_EDI, KEEP_EDI)):
        if _u32(machine.mu.reg_read(register)) != value:
            raise CaseFailure(f"{name} did not come back what it was given")


def frame(machine):
    """The request's dwords as the call left them, at their own addresses."""
    return tuple(_u32(machine.r32(BLOCK + 4 * index)) for index in range(BLOCK_WORDS))


def make_case(machine, rng, **overrides):
    """A unit with a struct or without one, and words to plant in it."""
    path = _u32(machine.alloc(0x40)) if overrides.pop("with_path", True) else 0
    case = {"unit": _u32(machine.alloc(0x100)), "path": path, "type": rng.randrange(8),
            "live_x": rng.choice((0, 1, 9, 0xFF, 0xFFFF, rng.randrange(1 << 16))),
            "live_y": rng.choice((0, 1, 9, 0x1234, rng.randrange(1 << 16))),
            "static_first": rng.choice((0, 5, 0x1F0, rng.randrange(1 << 16))),
            "static_second": rng.choice((0, 5, 0x2E0, rng.randrange(1 << 16))),
            "third": rng.choice((0, 7, 0x3D0, rng.randrange(1 << 16))),
            "answer": rng.choice((0, 1, 0x2A00_0007))}
    case.update(overrides)
    return case


def fixed_cases(machine):
    """One case per shape the type test and the null struct make."""
    def case(**overrides):
        base = {"unit": _u32(machine.alloc(0x100)), "path": _u32(machine.alloc(0x40)),
                "type": 0, "live_x": 0x2A, "live_y": 0x5B, "static_first": 0x1234,
                "static_second": 0x5678, "third": 0x9ABC, "answer": 0x2A00_0007}
        base.update(overrides)
        return base

    return [
        case(),                                      # a live path on the dynamic side
        case(type=2),                                # and on the static side of type 2
        case(type=5),                                # type 5 joins it
        case(type=3, live_x=7, live_y=8),            # the boundary that stays dynamic
        case(type=6, live_x=7, live_y=8),            # and a type above five
        case(path=0),                                # a null struct on the dynamic side
        case(type=4, path=0),                        # one on the static side: the read faults
        case(live_x=12, live_y=12,                   # equal words on both sides
             static_first=30, static_second=30, third=30),
    ]


MUTATIONS = ("the_type_test_takes_other_types", "the_null_path_check_is_gone",
             "the_missing_position_is_not_zero", "the_static_x_is_the_other_word",
             "the_second_static_word_comes_from_plus_twenty",
             "the_live_coordinates_switch_places", "the_cleared_words_stop_at_the_second",
             "the_position_words_start_one_slot_later", "the_type_is_read_from_the_path_pointer",
             "the_sound_id_is_another_number", "the_unit_is_not_handed_to_the_sound_caller",
             "the_block_goes_out_one_word_higher")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    fixed = fixed_cases(machine)
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(machine, rng))

    def run(claim):
        for index, case in enumerate(cases):
            try:
                verify(machine, rig, case, claim)
            except CaseFailure as err:
                return f"case {index} type={case['type']} path={case['path']}: {err}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} ({NAME}, {len(fixed)} of them fixed)")

    if not args.mutation_check:
        return
    for mutation in MUTATIONS:
        caught = run(mutation)
        if not caught:
            raise SystemExit(f"FAIL mutation {mutation} was not caught")
        print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:150]}")
    print(f"ok: {len(MUTATIONS)} mutations for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()