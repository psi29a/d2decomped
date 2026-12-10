# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0048a0f0 (cube screen mouse position picked against two rectangles) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python cube_screen_region_pick.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0048a0f0

`FUN_0048a0f0` (0x48a0f0..0x48a185) takes one stack argument, a message record, and returns with `ret 4`:

    if DAT_007bcbf0 == 0xe:                      ; menu.md: the cube panel sets this value from FUN_0048a460
        x = (u16)record[0xc]; y = (u16)record[0xe]
        DAT_007bca4c = x; DAT_007bcbd8 = y       ; written whatever the tests answer
        if box A or box B contains (x, y):
            FUN_004873a0(record)                 ; char-panel.md: walks the box table at 0x7bcc58
        else:
            DAT_007bcbe4/bbe8/bf4/bf8 = 0; FUN_00502280(ECX 0, EDX -1, -1, 0, 0)

Box A is `DAT_007bcaa0 <= x < DAT_007bcaa4` with `DAT_007bcaa8 <= y <= DAT_007bcaac`; box B is
`DAT_007bcb74 <= x < DAT_007bcb78` with `DAT_007bcb7c <= y <= DAT_007bcb80`. Both are strict on the upper x
bound and inclusive on the upper y bound, the same pair of edges trade_screen_region_pick (`FUN_004894d0`) uses
on its first rectangle.

The miss path is also where this differs from that handler: it clears the four hovered-item globals here (the
ones stash_screen_hover_clear writes) and calls the hover-text routine `FUN_00502280`, whose shape act1-end.md
cites for a press handler; there, FUN_00487990 runs first instead.

The four rectangle bounds are runtime data rather than constants in the text, so the cases write them into the
globals themselves before each call. The record's two coordinate words are read with `movzx`, so they arrive as
words; a negative or high half-word would show up as a different point.
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x48A0F0

PANEL_MODE = 0x7BCBF0           # the panel-mode global (menu.md: 0xe is the cube)
CUBE_MODE = 0xE

RECT_A = (0x7BCAA0, 0x7BCAA4, 0x7BCAA8, 0x7BCAAC)   # global addresses: x lo, x hi, y lo, y hi
RECT_B = (0x7BCB74, 0x7BCB78, 0x7BCB7C, 0x7BCB80)

# The bounds the cases write into those globals, so a case can reason about them without reading memory back.
CASE_A = (100, 200, 300, 400)
CASE_B = (500, 600, 700, 800)

CURSOR_WORDS = (0x7BCA4C, 0x7BCBD8)                 # the two words the record's coordinates go to
HOVERED = (0x7BCBE4, 0x7BCBE8, 0x7BCBF4, 0x7BCBF8)  # cleared on the miss path only

BOX_TABLE = 0x4873A0            # one stack argument: the record
HOVER_TEXT = 0x502280           # three dwords below it plus ECX and EDX

OFFSET_IN_BLOCK = 16            # the record sits here, so a derived pointer shows as a different offset
REC_SIZE = 48                   # watched record size
SENTINEL = 0xC0FFEE              # what each watched word holds before the call


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.trace = []
        self.block = self.machine.alloc(OFFSET_IN_BLOCK + REC_SIZE)
        self.rec = self.block + OFFSET_IN_BLOCK
        self.machine.hook(BOX_TABLE, self.on_box_table, 1)
        self.machine.hook(HOVER_TEXT, self.on_hover_text, 3)

    def on_box_table(self, e):
        self.trace.append(("box_table", e.arg(0) - self.block))
        return 0

    def on_hover_text(self, e):
        mu = e.mu
        self.trace.append(("hover_text", mu.reg_read(UC_X86_REG_EDX), mu.reg_read(UC_X86_REG_ECX),
                           e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def set_rects(self, a=CASE_A, b=CASE_B):
        for addr, value in zip(RECT_A, a, strict=False):
            self.machine.w32(addr, value)
        for addr, value in zip(RECT_B, b, strict=False):
            self.machine.w32(addr, value)

    def run(self, mode, x, y):
        mu = self.machine.mu
        self.trace = []
        fill = SENTINEL.to_bytes(4, "little") * ((OFFSET_IN_BLOCK + REC_SIZE) // 4)
        mu.mem_write(self.block, fill)
        self.machine.w32(self.rec + 0xC, x & 0xFFFF)     # the body reads these two words as u16
        self.machine.w32(self.rec + 0xE, y & 0xFFFF)
        for addr in list(CURSOR_WORDS) + list(HOVERED):
            self.machine.w32(addr, SENTINEL)
        self.machine.w32(PANEL_MODE, mode & 0xFFFFFFFF)
        try:
            self.machine.call(FUNC, self.rec, limit=600)
        except emu.UcError as err:
            raise CaseFailure(f"mode {mode:#x} ({x}, {y}): faulted: {err}") from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"mode {mode:#x} ({x}, {y}): did not return (EIP {mu.reg_read(UC_X86_REG_EIP):#x})")
        return {
            "trace": tuple(self.trace),
            "cursor_words": tuple(self.machine.r32(addr) for addr in CURSOR_WORDS),
            "hovered": tuple(self.machine.r32(addr) for addr in HOVERED),
        }


def expected(mode, x, y, rect_a=CASE_A, rect_b=CASE_B, box_a_rule=None, box_b_rule=None):
    """The two coordinate words on this mode; one of the two callees depending on where the point lands."""
    inside = mode == CUBE_MODE or (box_a_rule == "gate_widened" and mode == 0xF)
    if not inside:
        return {"trace": (), "cursor_words": (SENTINEL, SENTINEL), "hovered": (SENTINEL,) * len(HOVERED)}

    words = (x & 0xFFFF, y & 0xFFFF)

    def contains(rect, rule=None):
        x_lo, x_hi, y_lo, y_hi = rect
        upper_x_inclusive = rule == "upper_x_inclusive"
        lower_x_exclusive = rule == "lower_x_exclusive"
        upper_y_exclusive = rule == "upper_y_exclusive"
        top = x_hi + 1 if upper_x_inclusive else x_hi          # strict on the upper x bound by default
        bottom = y_hi + 1 if not upper_y_exclusive else y_hi   # inclusive on the upper y bound by default
        return (x_lo < x if lower_x_exclusive else x_lo <= x) and x < top and y < bottom

    hit = contains(rect_a, box_a_rule) or contains(rect_b, box_b_rule)

    if hit:
        trace = () if box_a_rule == "box_table_dropped" and not box_b_rule else (("box_table", OFFSET_IN_BLOCK),)
        return {"trace": trace, "cursor_words": words, "hovered": (SENTINEL,) * len(HOVERED)}

    hovered = (0,) * len(HOVERED)
    if box_a_rule == "hovered_left":
        hovered = (SENTINEL,) * len(HOVERED)
    trace = ()
    if box_a_rule != "hover_text_dropped":
        trace = (("hover_text", -1 & 0xFFFFFFFF, 0, -1 & 0xFFFFFFFF, 0, 0),)
    return {"trace": trace, "cursor_words": words, "hovered": hovered}


def check_case(rig, mode, x, y, rule_a=None, rule_b=None):
    got = rig.run(mode, x, y)
    want = expected(mode, x, y, box_a_rule=rule_a, box_b_rule=rule_b)
    problems = [f"{field}: {got[field]!r} != {want[field]!r}" for field in want if got[field] != want[field]]
    if problems:
        raise CaseFailure(f"mode {mode:#x} ({x}, {y}): " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=30)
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
    rig.set_rects()

    # Points on and just outside each rectangle's edges, where strictness and inclusiveness show.
    inside_a = [(150, 350), (100, 300), (99, 350), (200, 350), (150, 400), (150, 401)]
    inside_b = [(550, 750), (500, 800), (499, 750), (600, 750)]
    outside = [(10, 10), (300, 299), (600, 801), (400, 200)]
    refusals = [0xD, 0xF, 0xA] * 2

    points = inside_a + inside_b + outside
    cases = [(CUBE_MODE, x, y) for x, y in points]
    cases += [(mode, x, y) for mode in refusals for (x, y) in outside[:3]]

    for mode, x, y in cases[:args.count]:
        check_case(rig, mode, x, y)
    print(f"ok: {min(len(cases), args.count)} cases for FUN_{FUNC:08x} cube_screen_region_pick")

    if args.mutation_check:
        # Each mutant sits on a point where real and mutant answer differently.
        mutants = [
            ("lets panel mode 0xf through the gate", 0xF, (150, 350), "gate_widened", None),
            ("treats box A's upper x bound as inclusive", CUBE_MODE, (200, 350), "upper_x_inclusive", None),
            ("makes box A's lower x bound exclusive", CUBE_MODE, (100, 300), "lower_x_exclusive", None),
            ("treats box A's upper y bound as exclusive", CUBE_MODE, (150, 400), "upper_y_exclusive", None),
            ("makes box B's lower x bound exclusive", CUBE_MODE, (500, 800), None, "lower_x_exclusive"),
            ("drops the box-table call on a hit", CUBE_MODE, (150, 350), "box_table_dropped", None),
            ("drops the hover-text call on a miss", CUBE_MODE, (10, 10), "hover_text_dropped", None),
            ("leaves the hovered globals on a miss", CUBE_MODE, (10, 10), "hovered_left", None),
        ]
        for name, mode, (x, y), rule_a, rule_b in mutants:
            try:
                check_case(rig, mode, x, y, rule_a=rule_a, rule_b=rule_b)
            except CaseFailure as err:
                print(f"mutant {name}: caught - {err}")
            else:
                raise SystemExit(f"mutant {name} was not caught on mode {mode:#x} ({x}, {y})")
        print("mutants ok")


if __name__ == "__main__":
    main()