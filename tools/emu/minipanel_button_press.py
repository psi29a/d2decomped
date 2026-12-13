# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004952b0 (a press on the minipanel button lights its pressed cel) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python minipanel_button_press.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004952b0

`FUN_004952b0` (0x4952b0..0x495318) takes one stack argument, a message record, and returns with `ret 4`:

    if DAT_007bef08 != 0: return                    ; the gate sits before any cursor read
    left = DAT_0071146c - 0x4b; bottom = DAT_00711470 - 0xa0
    cursor_x = FUN_00468730(); cursor_y = FUN_00468740()
    if cursor_x < left or cursor_x > left + 0x23:   return   ; the button's x span, 0x23 wide
    if cursor_y < bottom - 0x24 or cursor_y > bottom: return
    DAT_007bef04 = 1                                ; minipanel_button_draw draws frame 1 on its second cel over it
    record[0x18] = 1; record[0x1c] = 0; FUN_00420290(record)

The four comparisons are signed and inclusive, as `cursor_in_offset_rect` (`FUN_00494ff0`) does. The two screen
constants are the ones menu.md and names.tsv give for this button: `minipanel_button_draw` (`FUN_00495180`) draws a cel
at (width - 0x4b, height - 0xa0) and takes its second cel's frame from `DAT_007bef04 != 0`.

```sh
cd tools/emu
.venv/bin/python minipanel_button_press.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4952B0

WIDTH = 0x71146C               # the screen width (cursor-units.md: max_x)
HEIGHT = 0x711470              # the screen height
X_SHIFT = -0x4B                # the button's left edge: width + this
Y_SPAN = 0x23                   # how far right the x window reaches past that edge
Y_DROP = -0xA0                  # the button's bottom edge: height + this
Y_WINDOW = 0x24                 # how much of the y span the cursor may sit in

CURSOR_X = 0x7A6AB0            # FUN_00468730 returns this dword
CURSOR_Y = 0x7A6AAC            # FUN_00468740 returns this dword

PRESSED = 0x7BEF04             # set to 1 on a hit; minipanel_button_draw reads it for its frame
HOLDING = 0x7BEF08             # the gate: non-zero skips the whole body

NOTIFY = 0x420290              # receives the record pointer

FIELD_FLAG = 0x18              # record + 0x18 set to 1 (handled)
FIELD_RESULT = 0x1C            # record + 0x1c cleared here
OFFSET_IN_BLOCK = 16           # the record sits here, so a derived pointer shows as a different offset
REC_SIZE = 48                  # watched record size
SENTINEL = 0xC0FF_EE          # what each watched word holds before the call


class CaseFailure(Exception):
    pass


def window(width, height):
    """The four edges the four tests compare against."""
    left = width + X_SHIFT
    bottom = height + Y_DROP
    return left, left + Y_SPAN, bottom - Y_WINDOW, bottom


def want(gate, cursor_x, cursor_y, width, height, mutation=None):
    left, right, top, bottom = window(width, height)

    if gate and mutation != "gate_dropped":
        # 0x4952ba jumps straight to the epilogue: nothing is written, not even the pressed word.
        return {"hits_pressed": SENTINEL, "flag": SENTINEL, "result": SENTINEL}

    x_hits = not (cursor_x < left) and not (cursor_x > right)
    y_hits = not (cursor_y < top) and not (cursor_y > bottom)
    if mutation in ("x_left_strict", "x_right_strict"):
        x_hits = (left < cursor_x < right) if mutation == "x_left_strict" else (left <= cursor_x < right)
    if mutation in ("y_top_strict", "y_bottom_strict"):
        y_hits = (top < cursor_y < bottom) if mutation == "y_top_strict" else (top <= cursor_y < bottom)

    inside = x_hits and y_hits
    if mutation == "left_off_by_one":
        inside = left - 1 <= cursor_x <= right and y_hits
    hits = inside or mutation in ("gate_inverted", "always_hit")

    if not hits:
        return {"hits_pressed": SENTINEL, "flag": SENTINEL, "result": SENTINEL}

    pressed = 1
    if mutation == "pressed_value_zero":
        pressed = 0
    flag = 1 if mutation != "handled_write_dropped" else SENTINEL
    result = 0 if mutation != "result_stored_one" else 1
    return {"hits_pressed": pressed, "flag": flag, "result": result}


def check_case(exe, gate, cursor_x, cursor_y, width, height, mutation=None):
    machine = emu.Emu(exe)
    machine.w32(CURSOR_X, cursor_x & 0xFFFFFFFF)
    machine.w32(CURSOR_Y, cursor_y & 0xFFFFFFFF)
    machine.w32(WIDTH, width & 0xFFFFFFFF)
    machine.w32(HEIGHT, height & 0xFFFFFFFF)
    machine.w32(PRESSED, SENTINEL)
    machine.w32(HOLDING, gate & 0xFFFFFFFF)
    block = machine.alloc(OFFSET_IN_BLOCK + REC_SIZE)
    rec = block + OFFSET_IN_BLOCK
    machine.mu.mem_write(block, SENTINEL.to_bytes(4, "little") * ((OFFSET_IN_BLOCK + REC_SIZE) // 4))
    machine.hook(NOTIFY, lambda e: 0, 1)                 # stubs the queue push; the record layout is ours to watch
    try:
        machine.call(FUNC, rec, limit=200)
    except emu.UcError as err:
        raise CaseFailure(f"gate {gate} cursor ({cursor_x}, {cursor_y}): faulted: {err}") from None
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"gate {gate} cursor ({cursor_x}, {cursor_y}): did not return")

    got = {"hits_pressed": machine.r32(PRESSED),
           "flag": machine.r32(rec + FIELD_FLAG),
           "result": machine.r32(rec + FIELD_RESULT)}
    expected = want(gate, cursor_x, cursor_y, width, height, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {expected[field]!r}" for field in expected if got[field] != expected[field]]
    if problems:
        raise CaseFailure(f"gate {gate} cursor ({cursor_x}, {cursor_y}) screen {width}x{height}: "
                          + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=16)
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

    screens = [(800, 600), (640, 480)]
    left, _, top, bottom = window(800, 600)          # x 725..760 and y 404..440 at 800x600
    points = [(left - 1, bottom), (left, bottom), (left + Y_SPAN, bottom), (left + Y_SPAN + 1, bottom),
              (left, top - 1), (left, top), (left, bottom), (left, bottom + 1)]
    gates = [0, 1]
    sweep = [(gate, cx, cy, width, height)
             for gate in gates for (cx, cy) in points for (width, height) in screens]
    # The sweep is fixed: every gate, boundary point and screen size runs at any --count.
    cases = [sweep[i % len(sweep)] for i in range(max(args.count, len(sweep)))]

    for gate, cursor_x, cursor_y, width, height in cases:
        check_case(exe, gate, cursor_x, cursor_y, width, height)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} minipanel_button_press")

    if args.mutation_check:
        mutants = [
            ("mutant compares the left edge exclusively", "x_left_strict"),
            ("mutant compares the right edge exclusively", "x_right_strict"),
            ("mutant compares the top edge exclusively", "y_top_strict"),
            ("mutant compares the bottom edge exclusively", "y_bottom_strict"),
            ("mutant moves the left edge one pixel left", "left_off_by_one"),
            ("mutant runs with the gate word set", "gate_dropped"),
            ("mutant runs when the gate word is clear", "gate_inverted"),
            ("mutant hits whatever the cursor does", "always_hit"),
            ("mutant stores 0 in the pressed word", "pressed_value_zero"),
            ("mutant leaves the handled flag at its sentinel", "handled_write_dropped"),
            ("mutant stores 1 in the result field", "result_stored_one"),
        ]
        for label, mutation in mutants:
            for gate, cursor_x, cursor_y, width, height in sweep:
                try:
                    check_case(exe, gate, cursor_x, cursor_y, width, height, mutation=mutation)
                except CaseFailure as err:
                    print(f"{label}: caught - {err}")
                    break
            else:
                raise SystemExit(f"{label} was not caught on any of the {len(sweep)} sweep cases")
        print("mutants ok")


if __name__ == "__main__":
    main()