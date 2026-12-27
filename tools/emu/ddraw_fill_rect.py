# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00512D90 (ddraw_fill_rect), the software driver's filled rectangle.

    cd tools/emu && .venv/bin/python ddraw_fill_rect.py --exe <game.exe> --mutation-check

# gaps-runs: 00512d90

Fastcall (ECX a rectangle {x0, y0, x1, y1}, EDX the colour): x0 past x1 is
the assert at line 0x165, y0 past y1 the one at 0x166, and a rectangle that
misses [0, DAT_007c9138) x [0, DAT_007c913c) — the buffer width and height —
returns silently with the rectangle untouched. Otherwise x0/y0 clamp up to 0
and x1/y1 down to the bound minus one, written back into the caller's
rectangle, and each of the y1 - y0 rows takes `x1 - x0` bytes of the colour
through memset (FUN_00681ef0) at DAT_007c9154 + y*width + x. An empty side
returns before any write. The only caller builds one via SetRect
(gdi_draw_point_square, names.tsv); the software driver reads the slot
(stubs.md, video-drivers.md "+0xb0").

The memset stand-in writes the same low byte the real one fills. Checks game.exe
only: d2d's renderer clears and paints its own surfaces.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "x_order_assert_line",
    "y_order_assert_line",
    "clamp_writeback_missing",
    "upper_clamp_off_by_one",
    "last_pixel_included",
    "extra_row_filled",
    "dst_offset_wrong",
    "stride_is_height",
    "memset_color_zeroed",
    "zero_width_row_filled",
    "esi_clobbered",
    "edi_clobbered",
)

FUNC = 0x512D90
NAME = "ddraw_fill_rect"
WIDTH_GLOBAL = 0x7C9138           # DAT_007c9138, the draw buffer's width
HEIGHT_GLOBAL = 0x7C913C          # DAT_007c913c, the draw buffer's height
FRAME_GLOBAL = 0x7C9154           # DAT_007c9154, the frame base
MEMSET = 0x681EF0                 # (dst, colour, size; cdecl, ret cleaned by the caller)
ASSERT_CALLER = 0x408090          # returns its answer; the pushes are cleaned by ADD ESP
ERROR_REPORT = 0x408A60           # takes the file pointer and the assert's answer
EXIT_PROCESS = 0x681E09           # ends emulation for real via Fatal below
X_ORDER_LINE = 0x165              # x0 past x1
Y_ORDER_LINE = 0x166              # y0 past y1
ERROR_FILE = 0x6CC837             # the empty string the report reads
ASSERT_ANSWER = 0x1A1A1A1A        # what the assert hook hands back to the report
BACKGROUND = 0x5A                 # what the frame holds before a run
SENTINEL_SI = 0xE51E51E5          # ESI and EDI are pushed and restored on every path
SENTINEL_DI = 0xD1D1D1D1


def base():
    """The stack top machine.call starts at; this function takes no stack arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


def signed(word):
    """A 32-bit memory word as the assembly sees it: signed."""
    return word - 0x100000000 if word >= 0x80000000 else word


class Fatal(Exception):
    """Raised when the exit hook fires, so a case can assert it happened."""

    def __init__(self, value):
        super().__init__(f"exit({value:#x})")
        self.value = value


class CaseFailure(Exception):
    pass


class Rig:
    """The memset recorded and faithfully written; the triad hooks end a run."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(MEMSET, self.on_memset, 0)   # bare RET thunk: the caller pops its three words
        machine.hook(ASSERT_CALLER, self.on_assert, 0)
        machine.hook(ERROR_REPORT, self.on_error, 0)
        machine.hook(EXIT_PROCESS, self.on_exit, 0)

    def on_memset(self, machine):
        destination = machine.arg(0)
        colour = machine.arg(1)
        size = machine.arg(2)
        machine.mu.mem_write(destination, bytes([colour & 0xFF]) * size)
        self.events.append(("memset", destination, colour, size))
        return 0

    def on_assert(self, machine):
        self.events.append(("assert", machine.arg(0)))
        return ASSERT_ANSWER

    def on_error(self, machine):
        self.events.append(("error", machine.arg(0), machine.arg(1)))
        return 0

    def on_exit(self, machine):
        value = machine.arg(0)
        if value >= 0x80000000:
            value -= 1 << 32                        # the only code seen: -1
        self.events.append(("exit", value))
        raise Fatal(value)


class Case:
    """One run: a rectangle, a colour and the buffer it draws into."""

    def __init__(self, rect=(2, 1, 6, 4), colour=0x11223344, width=10, height=6):
        self.rect = tuple(signed_value & 0xFFFFFFFF for signed_value in rect)
        self.colour = colour & 0xFFFFFFFF
        self.width = width
        self.height = height
        self.frame = None         # where arm() plants the frame
        self.address = None       # where arm() plants the rectangle

    def plant(self, machine):
        """The rectangle and a fresh frame; returns nothing the model needs back."""
        self.address = machine.alloc(0x20)
        for index, value in enumerate(self.rect):
            machine.w32(self.address + 4 * index, value)
        self.frame = machine.alloc(self.width * self.height + 0x20)
        machine.mu.mem_write(self.frame, bytes([BACKGROUND]) * (self.width * self.height))
        machine.w32(WIDTH_GLOBAL, self.width)
        machine.w32(HEIGHT_GLOBAL, self.height)
        machine.w32(FRAME_GLOBAL, self.frame)


def triad(line):
    return [("assert", line), ("error", ERROR_FILE, ASSERT_ANSWER), ("exit", -1)]


def plan(case, mutation=None):
    """The events and the expected rectangle and frame; one expectation bends per claim.

    The port mirrors the assembly: signed guards on every side, clamps written
    back into the caller's rectangle, then one memset per row.
    """
    x0, y0, x1, y1 = (signed(value) for value in case.rect)
    width, height, frame = case.width, case.height, case.frame
    events = []

    if signed(x0) > signed(x1):
        line = 0x164 if mutation == "x_order_assert_line" else X_ORDER_LINE
        return triad(line), None, []
    if signed(y0) > signed(y1):
        line = 0x167 if mutation == "y_order_assert_line" else Y_ORDER_LINE
        return triad(line), None, []

    bounds = (signed(x0), signed(y0), signed(x1), signed(y1))
    if x1 < 0 or x0 >= width or y1 < 0 or y0 >= height:
        return events, case.rect, []            # the silent miss; nothing clamped

    work = list(bounds)                         # what the fill loop draws with
    upper_x = width if mutation == "upper_clamp_off_by_one" else width - 1
    upper_y = height if mutation == "upper_clamp_off_by_one" else height - 1
    if work[0] < 0:
        work[0] = 0
    if work[2] >= width:
        work[2] = upper_x
    if work[1] < 0:
        work[1] = 0
    if work[3] >= height:
        work[3] = upper_y

    start_x, start_y = work[0], work[1]
    size = work[2] - start_x + (1 if mutation == "last_pixel_included" else 0)
    rows = work[3] - start_y + (1 if mutation == "extra_row_filled" else 0)
    expected = tuple(v & 0xFFFFFFFF for v in bounds)
    if mutation != "clamp_writeback_missing":   # the clamps land in the caller's rectangle
        expected = tuple(v & 0xFFFFFFFF for v in work)
    if size <= 0 or rows <= 0:
        if mutation == "zero_width_row_filled" and rows > 0:
            for row in range(rows):     # a port that fills anyway walks the rows on x's width
                destination = (frame + ((start_y + row) * width + start_x)) & 0xFFFFFFFF
                events.append(("memset", destination, case.colour, size))
        return events, expected, []

    stride = height if mutation == "stride_is_height" else width
    colour = 0 if mutation == "memset_color_zeroed" else case.colour
    column = 0 if mutation == "dst_offset_wrong" else start_x
    for row in range(rows):
        destination = (frame + ((start_y + row) * stride + column)) & 0xFFFFFFFF
        events.append(("memset", destination, colour, size))
    return events, expected, None


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [str(v) if isinstance(v, (str, bool))
                           else f"{v & 0xFFFFFFFF:#x}" for v in event[1:]]) + ")"
                          for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    case.plant(machine)
    want_events, want_rect, _ = plan(case, claim)
    fatal_value = None
    try:
        machine.call(FUNC, edx=case.colour, ecx=case.address,
                     regs={"esi": SENTINEL_SI, "edi": SENTINEL_DI}, limit=200000)
    except Fatal as err:
        fatal_value = err.value
    mu = machine.mu
    diffs = []
    if rig.events != want_events:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want_events)}")
    if fatal_value is not None:
        if fatal_value != -1:
            diffs.append(f"the exit carried {fatal_value:#x}, the model wants -1")
    else:
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
        esp = mu.reg_read(UC_X86_REG_ESP)
        if esp != base():
            diffs.append(f"ESP left at {esp:#x}, the model wants {base():#x}")
        for name, register, sentinel in (("ESI", UC_X86_REG_ESI, SENTINEL_SI),
                                             ("EDI", UC_X86_REG_EDI, SENTINEL_DI)):
            expect = 0 if claim == f"{name.lower()}_clobbered" else sentinel
            got = mu.reg_read(register)
            if got != expect:
                diffs.append(f"{name} left at {got:#x}, the model wants {expect:#x}")
    after = tuple(machine.r32(case.address + 4 * index) for index in range(4))
    if want_rect is not None and after != want_rect:
        diffs.append(f"the rectangle became {[f'{v & 0xFFFFFFFF:#x}' for v in after]}, "
                     f"the model wants {[f'{v & 0xFFFFFFFF:#x}' for v in want_rect]}")
    expected_frame = bytearray(bytes([BACKGROUND] * (case.width * case.height)))
    for event in want_events:
        if event[0] == "memset":
            _, destination, colour, size = event
            expected_frame[destination - case.frame:destination - case.frame + size] = \
                bytes([colour & 0xFF]) * size
    frame_now = machine.read(case.frame, case.width * case.height)
    for offset, (old, new) in enumerate(zip(expected_frame, frame_now)):
        if old != new:
            diffs.append(f"the frame differs at +{offset:#x}: {new:#x}, expected {old:#x}")
            break
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(),                                            # a plain rectangle inside the buffer
        Case(rect=(-3, 1, 4, 2)),                          # x0 clamped up to 0 and written back
        Case(rect=(1, 1, 15, 2)),                          # x1 clamped down to width - 1
        Case(rect=(5, 2, 1, 9)),                           # x0 past x1: the assert at 0x165
        Case(rect=(1, 5, 5, 3)),                           # y0 past y1: the assert at 0x166
        Case(rect=(-5, -2, -1, 0)),                        # the rectangle misses on x1: silent
        Case(rect=(4, 4, 4, 9)),                           # an empty side: silent after the clamp
        Case(rect=(2, 4, 6, 4)),                           # zero rows: silent
    ]


def random_cases(rng, count):
    """Rectangles and colours of their own, often across a bound."""
    cases = []
    for _ in range(count):
        width = rng.randrange(4, 20)
        height = rng.randrange(4, 16)
        x0 = rng.choice([rng.randrange(-4, width + 4), -1, width - 1, width])
        y0 = rng.choice([rng.randrange(-3, height + 3), -1, height - 1, height])
        rect = (x0, y0, x0 + rng.randrange(-2, 9), y0 + rng.randrange(-2, 6))
        cases.append(Case(rect=rect, colour=rng.getrandbits(32),
                          width=width, height=height))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    words = [signed(value) for value in case.rect]
    return (f"rect {words}, colour {case.colour:#x}, buffer {case.width} x {case.height}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    rig = Rig(machine)
    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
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
                    verify(machine, rig, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()