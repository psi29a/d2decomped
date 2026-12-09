# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00494ff0 (the cursor hit test with two edges derived by arithmetic) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python cursor_in_offset_rect.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00494ff0

`FUN_00494ff0` (0x494ff0..0x49502d) takes EAX and EBX in registers plus two stack dwords (`ret 8`), and returns 1 or 0
in EAX:

    left = EAX; width = [ESP+4]; bottom = EBX; margin = [ESP+8]     ; ECX is never read
    cursor_x = FUN_00468730(); cursor_y = FUN_00468740()             ; DAT_0x7a6ab0, DAT_0x7a6aac
    if cursor_x < left:            return 0                          ; jl after cmp esi,edi (signed)
    if cursor_x > left + width:    return 0                          ; jg against the sum in EDI
    if cursor_y < bottom - margin: return 0                           ; jl against EDX = EBX - [ESP+8]
    if cursor_y > bottom:          return 0                           ; jg against EBX
    return 1

The four edges are inclusive, as `cursor_in_rect` (`FUN_0048a790`, names.tsv) does with the values it is handed; here
the right edge comes from an add and the top edge from a subtract, so a negative width or margin empties the window.
Both getters run whatever the four tests decide, before any comparison.

```sh
cd tools/emu
.venv/bin/python cursor_in_offset_rect.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x494FF0

CURSOR_X = 0x7A6AB0            # FUN_00468730 returns this dword (cursor-in-rect's doc, names.tsv:635)
CURSOR_Y = 0x7A6AAC            # FUN_00468740 returns this dword

MUTANT_LABELS = {
    "x_lower_strict": "compares the left edge exclusively",
    "x_upper_strict": "compares the right edge exclusively",
    "y_lower_strict": "compares the top edge exclusively",
    "y_upper_strict": "compares the bottom edge exclusively",
    "width_dropped": "takes the right edge for the left one",
    "margin_dropped": "takes the top edge for the bottom one",
    "axes_swapped": "tests each cursor axis against the other axis' edges",
}


class CaseFailure(Exception):
    pass


def want(cursor_x, cursor_y, left, width, bottom, margin, mutation=None):
    """The four inclusive tests, with the mutant's altered edges or comparisons applied."""
    right = left if mutation == "width_dropped" else left + width
    top = bottom if mutation == "margin_dropped" else bottom - margin

    x_axis, y_axis = cursor_x, cursor_y
    if mutation == "axes_swapped":
        x_axis, y_axis = cursor_y, cursor_x

    low_hit = not (x_axis < left) if mutation != "x_lower_strict" else x_axis > left
    high_hit = not (x_axis > right) if mutation != "x_upper_strict" else x_axis < right
    top_hit = not (y_axis < top) if mutation != "y_lower_strict" else y_axis > top
    bottom_hit = not (y_axis > bottom) if mutation != "y_upper_strict" else y_axis < bottom
    return 1 if low_hit and high_hit and top_hit and bottom_hit else 0


def check_case(exe, cursor_x, cursor_y, left, width, bottom, margin, mutation=None):
    machine = emu.Emu(exe)
    machine.w32(CURSOR_X, cursor_x & 0xFFFFFFFF)
    machine.w32(CURSOR_Y, cursor_y & 0xFFFFFFFF)
    try:
        eax = machine.call(FUNC, width, margin, regs={"EAX": left, "EBX": bottom}, limit=200)
    except emu.UcError as err:
        raise CaseFailure(f"cursor ({cursor_x}, {cursor_y}) box {left}+{width}/{bottom}-{margin}: faulted: {err}") from None
    got = eax & 0xFFFFFFFF
    expected = want(cursor_x, cursor_y, left, width, bottom, margin, mutation=mutation)
    if got != expected:
        raise CaseFailure(f"cursor ({cursor_x}, {cursor_y}) box x {left}..{left + width}, y {bottom - margin}.."
                          f"{bottom}: {got} != {expected}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=8)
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

    # Each box puts its two edges at a cursor position; the last three have an empty or reversed window.
    boxes = [
        (100, 50, 400, 30),          # x 100..150, y 370..400
        (100, 50, 180, 90),          # x 100..150, y 90..180: the overlap point below sits inside both windows
        (200, -40, 300, 20),         # right edge below the left one: no x can pass
        (150, 60, 300, -20),         # top edge above the bottom one: no y can pass
    ]
    points = [(99, 371), (100, 370), (150, 400), (151, 401), (120, 120), (170, 120), (0, 0), (-1, -1)]
    per_point = [[(cx, cy, *box) for box in boxes] for cx, cy in points]
    sweep = [case for column in per_point for case in column]
    cases = sweep[:args.count]

    for cursor_x, cursor_y, left, width, bottom, margin in cases:
        check_case(exe, cursor_x, cursor_y, left, width, bottom, margin)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} cursor_in_offset_rect")

    if args.mutation_check:
        mutants = [
            ("mutant compares the left edge exclusively", "x_lower_strict"),
            ("mutant compares the right edge exclusively", "x_upper_strict"),
            ("mutant compares the top edge exclusively", "y_lower_strict"),
            ("mutant compares the bottom edge exclusively", "y_upper_strict"),
            ("mutant takes the right edge for the left one", "width_dropped"),
            ("mutant takes the top edge for the bottom one", "margin_dropped"),
            ("mutant tests each axis against the other's edges", "axes_swapped"),
        ]
        for label, mutation in mutants:
            for cursor_x, cursor_y, left, width, bottom, margin in sweep:
                try:
                    check_case(exe, cursor_x, cursor_y, left, width, bottom, margin, mutation=mutation)
                except CaseFailure as err:
                    print(f"{label}: caught - {err}")
                    break
            else:
                raise SystemExit(f"{label} was not caught on any of the {len(sweep)} sweep cases")
        print("mutants ok")


if __name__ == "__main__":
    main()