# SPDX-License-Identifier: GPL-3.0-or-later
"""Draw an isometric tile box: four edges and the tile rect, on game.exe's own code.

Run: uv run python iso_box_outline_draw.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 004dc580

`FUN_004dc580` (0x4dc580..0x4dc70e, 399 bytes, plain `RET`) is reached with ECX the
object, and only its two u16 words at +0x8c/+0x8e matter: `FUN_00643260` rewrites them
in place to X = (w1 - w2) << 4 and Y = (w1 + w2) * 8, the 2:1 isometric screen
coordinates. Four `renderer_line` calls (FUN_004f6380, six stack words, `ret 0x18`)
draw the diamond's edges around (X, Y) with the two 0xff words, using the screen
offset pair [0x7a5208]-8 and [0x7a520c]-[0x7a5214], which the tiny leaf getters
FUN_0045afd0/FUN_0045afc0 return. Then FUN_00620650/FUN_006206b0 (one argument, the
object) give the tile's rect origin, both shifted by those same offsets, and
`renderer_rect_mode` (FUN_004f6300, six stack words) gets (x, y, x + 4, y + 4, 0xff, 5).

The only CRT contact is the null-object guard at the top (`PUSH 0x61` / assert trio /
`CALL 0x681e09` at 0x4dc5a5). The oracle traps that address and asserts the arm is
never entered, which is what makes the 2026-12-10 skip ("CRT on its traced path")
inapplicable to a plausible entry. Everything else runs natively: the two getters,
the in-place isometric rewrite and the four line calls are the only stand-ins, and
each records the six words it is handed.

Note on the stack: the two `push 0xff` words and each segment's four coordinate
words are pushed before the segment's `renderer_line` call, which pops all six with
`ret 0x18`; the getters in between are plain-`RET` leaves that read globals and leave
the pending words alone. The model reproduces that, so the argument words the hook
records are the six the renderer sees, in [esp+4]..[esp+0x18] order.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4DC580

LINE = 0x4F6380            # renderer_line: six stack words, ret 0x18
RECT = 0x4F6300            # renderer_rect_mode: six stack words, ret 0x18
TILE_A = 0x620650          # first rect coordinate, one stack word
TILE_B = 0x6206B0          # second rect coordinate, one stack word
CRT_EXIT = 0x681E09        # the null-object guard's fatal call

OBJ_FIELDS = 0x8C          # u16 tile x at +0x8c, u16 tile y at +0x8e
SCREEN_A = 0x7A5208        # the leaf getters: A - 8
SCREEN_B = 0x7A520C        # and B - C
SCREEN_C = 0x7A5214

M32 = 0xFFFFFFFF


def u32(x):
    return x & M32


class Case:
    """One case's inputs; the planted object and the model read the same values."""

    def __init__(self, w1, w2, screen, tile, rect_ret):
        self.w1 = w1                  # u16 at obj+0x8c
        self.w2 = w2                  # u16 at obj+0x8e
        self.screen = screen          # ([0x7a5208], [0x7a520c], [0x7a5214])
        self.tile = tile              # (FUN_00620650 answer, FUN_006206b0 answer)
        self.rect_ret = rect_ret      # what the rect stand-in answers (the tail's EAX)


def mk(w1, w2, screen=(0x120, 0x40, 0x10), tile=(0x200, 0x180), rect_ret=1):
    return Case(w1, w2, screen, tile, rect_ret)


FIXED = {
    "plain": mk(7, 3),
    "distinct": mk(0x40, 0x11, screen=(0x200, 0x90, 0x20), tile=(0x300, 0x240)),
    "wide": mk(0x1234, 0x4321, screen=(0x300, 0x110, 0x30), tile=(0x500, 0x480)),
    "small": mk(1, 1, screen=(0x40, 0x10, 0x4), tile=(0x20, 0x30), rect_ret=0),
    "zero": mk(0, 0, screen=(0x10, 0x8, 0x2), tile=(0x20, 0x40)),
}

SHAPES = list(FIXED)
SHAPE_FOR_MUTATION = {
    "iso_x_scale_is_eight": "plain",
    "iso_y_scale_is_four": "plain",
    "first_edge_y_offset_sign": "plain",
    "third_edge_x_offset_dropped": "plain",
    "fourth_edge_y_offset_sign": "plain",
    "line_words_reversed": "plain",
    "rect_span_dropped": "plain",
    "rect_words_reversed": "small",
    "tile_answers_swapped": "distinct",
    "screen_base_not_shifted": "plain",
}


def make_case(rng):
    return Case(rng.randrange(0, 0x400), rng.randrange(0, 0x400),
                (rng.randrange(0x10, 0x400), rng.randrange(0x8, 0x200),
                 rng.randrange(0, 0x80)),
                (rng.randrange(0x10, 0x600), rng.randrange(0x10, 0x600)),
                rng.choice([0, 1, rng.randrange(0, 0x1000)]))


class Model:
    """FUN_004dc580's logic, segment by segment against the disassembly."""

    def __init__(self, mutation=None):
        self.m = mutation

    def expected(self, case):
        m = self.m
        trace = []
        # FUN_00643260 on the two dwords: EDI = (w1-w2)<<4, ECX = (w1+w2)*8
        iso_x = u32((case.w1 - case.w2) << 4)
        iso_y = u32((case.w1 + case.w2) * 8)
        if m == "iso_x_scale_is_eight":
            iso_x = u32((case.w1 - case.w2) << 3)
        if m == "iso_y_scale_is_four":
            iso_y = u32((case.w1 + case.w2) * 4)
        a, b, c = case.screen
        off_a = u32(a - 8) if m != "screen_base_not_shifted" else u32(a)
        off_b = u32(b - c)
        # (dx1, dy1, dx2, dy2) on top of X/Y; the words reach the callee as
        # (x2, y2, x1, y1, 0xff, 0xff) because x2/y2 are pushed last.
        segments = [
            (0x10, 8, 0, 0),          # 0x4dc5da..0x4dc607
            (-0x10, 8, 0, 0),         # 0x4dc60c..0x4dc648
            (0, 0x10, -0x10, 8),      # 0x4dc64d..0x4dc68c
            (0, 0x10, 0x10, 8),       # 0x4dc691..0x4dc6d0
        ]
        if m == "first_edge_y_offset_sign":
            segments[0] = (0x10, -8, 0, 0)
        if m == "third_edge_x_offset_dropped":
            segments[2] = (0, 0x10, 0, 8)
        if m == "fourth_edge_y_offset_sign":
            segments[3] = (0, -0x10, 0x10, 8)
        for dx1, dy1, dx2, dy2 in segments:
            x1, y1 = u32(iso_x - off_b + dx1), u32(iso_y - off_a + dy1)
            x2, y2 = u32(iso_x - off_b + dx2), u32(iso_y - off_a + dy2)
            words = (x2, y2, x1, y1, 0xFF, 0xFF)     # [esp+4] .. [esp+0x18]
            if m == "line_words_reversed":
                words = (x1, y1, x2, y2, 0xFF, 0xFF)
            trace.append(("line",) + words)
        first, second = case.tile
        if m == "tile_answers_swapped":
            first, second = second, first
        x = u32(first - off_b)
        y = u32(second - off_a)
        span = 4 if m != "rect_span_dropped" else 0
        words = (x, y, u32(x + span), u32(y + span), 0xFF, 5)
        if m == "rect_words_reversed":
            words = (x, y, u32(x + span), u32(y + span), 5, 0xFF)
        trace.append(("tile", u32(first), u32(second)))
        trace.append(("rect",) + words)
        return u32(case.rect_ret), trace


class Rig:
    """Runs one case on game.exe with the two renderers and the two tile getters hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.mu = self.machine.mu
        self.obj = self.machine.alloc(0x100)
        for addr, handler in ((LINE, self.on_line), (RECT, self.on_rect),
                              (TILE_A, self.on_tile_a), (TILE_B, self.on_tile_b)):
            self.machine.hook(addr, handler, 6 if addr in (LINE, RECT) else 1)
        self.machine.hook(CRT_EXIT, self.on_crt_exit, 1)
        self.case = None
        self.trace = []
        self.exit_hits = 0

    def args6(self):
        sp = self.mu.reg_read(UC_X86_REG_ESP)
        return tuple(self.machine.r32(sp + 4 + 4 * i) for i in range(6))

    def on_line(self, e):
        self.trace.append(("line",) + self.args6())
        return 0

    def on_rect(self, e):
        self.trace.append(("rect",) + self.args6())
        return self.case.rect_ret

    def on_tile_a(self, e):
        sp = self.mu.reg_read(UC_X86_REG_ESP)
        if self.machine.r32(sp + 4) != self.obj:
            raise CaseFailure("TILE_A was not handed the object")
        self.trace.append(("tile", u32(self.case.tile[0]), u32(self.case.tile[1])))
        return self.case.tile[0]

    def on_tile_b(self, e):
        sp = self.mu.reg_read(UC_X86_REG_ESP)
        if self.machine.r32(sp + 4) != self.obj:
            raise CaseFailure("TILE_B was not handed the object")
        return self.case.tile[1]

    def on_crt_exit(self, e):
        self.exit_hits += 1
        return 0

    def plant(self, case):
        self.mu.mem_write(self.obj + OBJ_FIELDS, struct.pack("<HH", case.w1, case.w2))
        a, b, c = case.screen
        self.machine.w32(SCREEN_A, a)
        self.machine.w32(SCREEN_B, b)
        self.machine.w32(SCREEN_C, c)

    def run(self, case):
        self.case = case
        self.trace = []
        self.exit_hits = 0
        self.plant(case)
        self.machine.call(FUNC, ecx=self.obj, limit=400_000)
        mu = self.mu
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure("did not return")
        if mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise CaseFailure(f"stack ended at {mu.reg_read(UC_X86_REG_ESP):#x}")
        if self.exit_hits:
            raise CaseFailure(f"the abort arm ran {self.exit_hits} time(s)")
        return mu.reg_read(UC_X86_REG_EAX), list(self.trace)


class CaseFailure(Exception):
    pass


def check_case(rig, case, mutation=None):
    ret, trace = rig.run(case)
    want_ret, want_trace = Model(mutation).expected(case)
    if ret != want_ret or trace != want_trace:
        raise CaseFailure(f"w1 {case.w1:#x} w2 {case.w2:#x} screen {case.screen}: "
                          f"got ({ret:#x}, {trace}) want ({want_ret:#x}, {want_trace})")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261211)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    rng = random.Random(args.seed)
    for name in SHAPES:
        check_case(rig, FIXED[name])
    for _ in range(max(0, args.count - len(SHAPES))):
        check_case(rig, make_case(rng))
    print(f"ok: {max(args.count, len(SHAPES))} cases for FUN_{FUNC:08x} iso_box_outline_draw")

    if args.mutation_check:
        mutants = [
            ("scales the isometric x by 8", "iso_x_scale_is_eight"),
            ("scales the isometric y by 4", "iso_y_scale_is_four"),
            ("flips the first edge's y offset", "first_edge_y_offset_sign"),
            ("drops the third edge's x offset", "third_edge_x_offset_dropped"),
            ("flips the fourth edge's y offset", "fourth_edge_y_offset_sign"),
            ("reverses the two line end points", "line_words_reversed"),
            ("draws a zero-size rect", "rect_span_dropped"),
            ("swaps the rect's 0xff and 5 words", "rect_words_reversed"),
            ("swaps the two tile answers", "tile_answers_swapped"),
            ("uses the screen base without the -8", "screen_base_not_shifted"),
        ]
        for name, mutation in mutants:
            case = FIXED[SHAPE_FOR_MUTATION[mutation]]
            try:
                check_case(rig, case, mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()
