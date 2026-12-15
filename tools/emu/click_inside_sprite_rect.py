#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00463fe0: a click inside the unit's sprite rectangle.

    cd tools/emu && .venv/bin/python click_inside_sprite_rect.py \
        --exe ../../../deps/bin/game.exe --mutation-check

The reading (Ghidra `Disasm 0x463fe0 0x4640a0`, 2026-12-15) is: **EAX** the
unit, **EDI** the Objects row, **EBX** the click x, the click y on the stack
(`RET 4`). The unit's map x and y come from the static path (`[unit+0x2c]` then
`+0xc` / `+0x10`) for the unit types 2, 4 and 5, otherwise from
`FUN_006488c0` / `FUN_00648900` on the dynamic path (0 when that pointer is
null). `FUN_00643260` rewrites the pair in place into screen coordinates. The
row's `+0x1a0` and `+0x1a4` are the left and the top, `+0x1a8` and `+0x1ac` the
width and the height, and the answer is 1 when `left <= x <= left + width` and
`top <= y <= top + height`, the four compares being signed. Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x463fe0 0x4640a0 /tmp/d.txt

# gaps-runs: 00463fe0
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
    "static_types_wrong",
    "static_types_dropped",
    "static_x_offset_wrong",
    "static_y_offset_wrong",
    "path_x_call_dropped",
    "path_y_call_dropped",
    "null_path_guard_dropped",
    "unit_field_written",
    "screen_dx_shift_wrong",
    "screen_dy_shift_wrong",
    "left_offset_wrong",
    "top_offset_wrong",
    "width_offset_wrong",
    "height_offset_wrong",
    "left_add_dropped",
    "top_add_dropped",
    "width_sum_wrong",
    "height_sum_wrong",
    "first_test_dropped",
    "second_test_dropped",
    "third_test_dropped",
    "fourth_test_dropped",
    "compare_unsigned_wrong",
    "answer_inverted",
    "ret_word_wrong",
)

FUNC = 0x463FE0
NAME = "click_inside_sprite_rect"
UNIT_SIZE = 0x40
PATH_SIZE = 0x20
ROW_SIZE = 0x1C0
UNIT_TYPE = 0x0
UNIT_PATH = 0x2C
STATIC_X = 0xC
STATIC_Y = 0x10
SUBTILE_X = 0x2
SUBTILE_Y = 0x6
ROW_LEFT = 0x1A0
ROW_TOP = 0x1A4
ROW_WIDTH = 0x1A8
ROW_HEIGHT = 0x1AC
PATH_GET_X = 0x6488C0                                # FUN_006488c0, path_get_x
PATH_GET_Y = 0x648900                                # FUN_00648900, path_get_y
SCREEN = 0x643260                                    # FUN_00643260, the pair to screen pixels
STATIC_TYPES = (2, 4, 5)
DX_SHIFT = -0x40                                     # the screen hook's transform
DY_SHIFT = 0x20
WORD_MASK = 0xFFFFFFFF
SIGN_BIT = 0x80000000
ARG_BYTES = 4                                        # the click y
ENTRY_BYTES = 4 + ARG_BYTES                          # the return word and the click y
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 17 + 3) & 0xFF) for i in range(size))


def signed(value):
    """A dword read as a signed word, the way the four compares read it."""
    value &= WORD_MASK
    return value - (1 << 32) if value & SIGN_BIT else value


class Case:
    """One click: the unit, its path, the row and the two click coordinates."""

    def __init__(self, machine, kind=1, path_words=(3, 5), path=None, rect=(0x40, 0x20, 0x60, 0x30),
                 click=(0x50, 0x30), static_words=(7, 9)):
        self.kind = kind
        self.path_words = list(path_words)
        self.static_words = list(static_words)
        self.rect = list(rect)
        self.click = list(click)
        self.unit = machine.alloc(UNIT_SIZE)
        self.row = machine.alloc(ROW_SIZE)
        self.path = machine.alloc(PATH_SIZE) if path is None else path

    def arm(self, machine):
        """Seed the unit, the path and the row."""
        machine.mu.mem_write(self.unit, pattern(UNIT_SIZE))
        unit = machine.view("unit", self.unit)
        unit.type = self.kind
        unit.path = self.path
        if self.path:
            machine.mu.mem_write(self.path, pattern(PATH_SIZE))
            machine.w32(self.path + STATIC_X, self.static_words[0])
            machine.w32(self.path + STATIC_Y, self.static_words[1])
            machine.w32(self.path + SUBTILE_X, self.path_words[0])
            machine.w32(self.path + SUBTILE_Y, self.path_words[1])
        machine.mu.mem_write(self.row, pattern(ROW_SIZE))
        for offset, value in zip((ROW_LEFT, ROW_TOP, ROW_WIDTH, ROW_HEIGHT), self.rect, strict=True):
            machine.w32(self.row + offset, value)


def simulate(case, claim=None):
    """The calls one click makes, the answer and the registers left behind.

    ESI is pushed and popped, so it comes back as it arrived; ECX holds the top
    throughout and EDX the dy local address until 0x464066 reloads it with the
    click y.
    """
    events = []
    static = case.kind in STATIC_TYPES
    if claim == "static_types_wrong":
        static = case.kind in (2, 3, 5)
    elif claim == "static_types_dropped":
        static = False
    if static:
        dx = case.static_words[1] if claim == "static_x_offset_wrong" else case.static_words[0]
        dy = case.static_words[0] if claim == "static_y_offset_wrong" else case.static_words[1]
    else:
        if case.path and claim != "null_path_guard_dropped":
            if claim != "path_x_call_dropped":
                events.append(("path_x", case.path))
                dx = case.path_words[0]
            else:
                dx = 0
            if claim != "path_y_call_dropped":
                events.append(("path_y", case.path))
                dy = case.path_words[1]
            else:
                dy = 0
        elif claim == "null_path_guard_dropped":
            events.append(("path_x", 0))
            events.append(("path_y", 0))
            dx = case.path_words[0]
            dy = case.path_words[1]
        else:
            dx = 0
            dy = 0
    dx_out = (dx - DX_SHIFT) if claim == "screen_dx_shift_wrong" else (dx + DX_SHIFT)
    dy_out = (dy - DY_SHIFT) if claim == "screen_dy_shift_wrong" else (dy + DY_SHIFT)
    dx_out &= WORD_MASK
    dy_out &= WORD_MASK
    events.append(("screen", dx & WORD_MASK, dy & WORD_MASK, dx_out, dy_out))
    left = case.rect[0] + (0 if claim == "left_add_dropped" else dx_out)
    top = case.rect[1] + (0 if claim == "top_add_dropped" else dy_out)
    if claim == "left_offset_wrong":
        left = case.rect[1]
    elif claim == "top_offset_wrong":
        top = case.rect[0]
    left &= WORD_MASK
    top &= WORD_MASK
    x = signed(case.click[0])
    y = signed(case.click[1])
    if claim == "compare_unsigned_wrong":
        x, y = case.click[0] & WORD_MASK, case.click[1] & WORD_MASK
    width = case.rect[3] if claim == "width_offset_wrong" else case.rect[2]
    height = case.rect[2] if claim == "height_offset_wrong" else case.rect[3]
    right = width + (left if claim != "width_sum_wrong" else 0)
    bottom = height + (top if claim != "height_sum_wrong" else 0)
    if claim != "first_test_dropped" and x < signed(left):
        return events, 0, top, entry_stack() - 12      # EDX still holds the dy local
    edx_after = case.click[1] & WORD_MASK
    if claim != "second_test_dropped" and y < signed(top):
        return events, 0, top, edx_after
    right &= WORD_MASK
    if claim != "third_test_dropped" and x > signed(right):
        return events, 0, top, edx_after
    bottom &= WORD_MASK
    if claim != "fourth_test_dropped" and y > signed(bottom):
        return events, 0, top, edx_after
    answer = 0 if claim == "answer_inverted" else 1
    return events, answer, top, edx_after


def entry_stack():
    """The ESP machine.call starts FUN_00463fe0 at."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_BYTES


class World:
    """The rig: the two path getters and the screen transform hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(PATH_GET_X, self.on_path_x, 1)
        machine.hook(PATH_GET_Y, self.on_path_y, 1)
        machine.hook(SCREEN, self.on_screen, 2)

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_path_x(self, machine):
        self.events.append(("path_x", machine.arg(0)))
        return self.case.path_words[0]

    def on_path_y(self, machine):
        self.events.append(("path_y", machine.arg(0)))
        return self.case.path_words[1]

    def on_screen(self, machine):
        dx_in = machine.r32(machine.arg(0))
        dy_in = machine.r32(machine.arg(1))
        dx_out = (dx_in + DX_SHIFT) & WORD_MASK
        dy_out = (dy_in + DY_SHIFT) & WORD_MASK
        machine.w32(machine.arg(0), dx_out)
        machine.w32(machine.arg(1), dy_out)
        self.events.append(("screen", dx_in, dy_in, dx_out, dy_out))
        return 0


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & WORD_MASK:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real click against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_answer, want_ecx, want_edx = simulate(case, claim)
    diffs = []
    answer = machine.call(FUNC, case.click[1], regs={"eax": case.unit, "edi": case.row,
                                                     "ebx": case.click[0]}, limit=CALL_LIMIT)
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if answer != want_answer & WORD_MASK:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_answer & WORD_MASK:#x}")
    for name, register, want in (("EBP", UC_X86_REG_EBP, 0), ("EBX", UC_X86_REG_EBX, case.click[0]),
                                 ("EDI", UC_X86_REG_EDI, case.row), ("ESI", UC_X86_REG_ESI, 0),
                                 ("ECX", UC_X86_REG_ECX, want_ecx), ("EDX", UC_X86_REG_EDX, want_edx)):
        got = mu.reg_read(register)
        if got != want & WORD_MASK:
            diffs.append(f"{name} left at {got:#x}, the model wants {want & WORD_MASK:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + ENTRY_BYTES + (4 if claim == "ret_word_wrong" else 0)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    unit = machine.view("unit", case.unit)
    for name, want in (("type", case.kind), ("path", 0 if claim == "unit_field_written" else case.path)):
        got = getattr(unit, name)
        if got != want & WORD_MASK:
            diffs.append(f"the unit field {name} left at {got:#x}, the model wants "
                         f"{want & WORD_MASK:#x}")
    for offset, value in zip((ROW_LEFT, ROW_TOP, ROW_WIDTH, ROW_HEIGHT), case.rect, strict=True):
        got = machine.r32(case.row + offset)
        if got != value & WORD_MASK:
            diffs.append(f"the row word at {offset:#x} left at {got:#x}, the model wants "
                         f"{value & WORD_MASK:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine, kind=2),                                           # a static type
        Case(machine, kind=4),                                           # another static type
        Case(machine, kind=5, static_words=(11, 13)),                    # a third static type
        Case(machine, kind=1),                                           # a dynamic type with a path
        Case(machine, kind=3, path_words=(2, 8)),                        # 3 is dynamic
        Case(machine, kind=6, path_words=(4, 4)),                        # a type above 5, dynamic
        Case(machine, kind=1, path=0),                                   # a null path
        Case(machine, kind=1, click=(0, 0x30), rect=(0x40, 0x20, 0x60, 0x30)),   # x below the left
        Case(machine, kind=1, click=(0x50, 0), rect=(0x40, 0x20, 0x60, 0x30)),   # y below the top
        Case(machine, kind=1, click=(0x200, 0x50), rect=(0x40, 0x20, 0x10, 0x30)),  # x past the right, y inside
        Case(machine, kind=1, click=(0x50, 0x200), rect=(0x40, 0x20, 0x60, 0x10)),  # y past the bottom
        Case(machine, kind=1, click=(3, 69), rect=(0x40, 0x20, 0x60, 0x30)),         # on the left and the top (bounds 3,69..99,117)
        Case(machine, kind=1, click=(99, 117), rect=(0x40, 0x20, 0x60, 0x30)),       # on the right and the bottom
        Case(machine, kind=1, click=(-1, 0x30), rect=(0, 0, 0x60, 0x30)),           # a negative click x
        Case(machine, kind=1, click=(0x10, 0x80), rect=(0x40, 0x20, 0x10, 0x60)),   # a narrow, tall rectangle
        Case(machine, kind=1, click=(0x62, 0x50), rect=(0x40, 0x20, 0x60, 0x30)),   # inside the shifted edge
    ]


def random_cases(rng, machine, count):
    """Clicks of other kinds, paths, rectangles and coordinates."""
    cases = []
    for _ in range(count):
        kind = rng.choice((0, 1, 2, 3, 4, 5, 6, 7))
        path_words = (rng.randrange(-8, 16), rng.randrange(-8, 16))
        null_draw = rng.randrange(6) == 0
        static_words = (rng.randrange(-8, 16), rng.randrange(-8, 16))
        rect = (rng.randrange(-0x40, 0x80), rng.randrange(-0x40, 0x80),
                rng.randrange(0, 0x80), rng.randrange(0, 0x80))
        click = (rng.randrange(-0x80, 0xC0), rng.randrange(-0x80, 0xC0))
        cases.append(Case(machine, kind=kind, path_words=path_words,
                          path=0 if (null_draw and kind not in STATIC_TYPES) else None,
                          static_words=static_words, rect=rect, click=click))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"type {case.kind}, path {case.path and 'set' or 'null'} {case.path_words}, "
            f"static {case.static_words}, rect {case.rect}, click {case.click}")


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