# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0049e810 (around the NPC speech box, drop the latched unit and install a no-pick rectangle) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python speech_box_no_pick_rect.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0049e810

`FUN_0049e810` (0x49e810..0x49e85a, 74 bytes) takes no argument and returns with a plain `ret`. It builds one
four-dword rectangle from three globals and hands it to two helpers:

    bottom = min(DAT_0x7225fc + 0xb6, DAT_0x711470 - 0x35)          ; unsigned compare (jl), so a wrap keeps the small side
    rect   = { DAT_0x7bf278 - 0xa, DAT_0x7225fc, DAT_0x7bf278 + 0x14f, bottom }
    FUN_00467430(&rect)      ; copies the four dwords to DAT_0x7a6a7c..+0xc and sets DAT_0x7a6a9c = 1
    FUN_00466fe0()           ; zeroes DAT_0x7a6a94 and DAT_0x7a6a98

Those globals are the cursor's hover state (cursor-units.md:286 and :3-4): `FUN_00467130` leaves a rectangle out of
the unit pick while `DAT_0x7a6a9c` is set, and 0x7a6a94 / 0x7a6a98 hold the unit latched under the cursor. `DAT_0x7bf278`
and `DAT_0x7225fc` are that box's own x and top: game_all.c derives 0x7bf278 as `(DAT_0x71146c - 0x145) / 2`, the same
expression npc-talk.md gives for the speech box's x, and npc-talk.md gives 12 for its top.

Both helpers are small enough to run for real here, so the assertions read the globals they touch rather than a trace.

```sh
cd tools/emu
.venv/bin/python speech_box_no_pick_rect.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x49E810

BOX_X = 0x7BF278              # the speech box's x (game_all.c: (DAT_0x71146c - 0x145) / 2)
BOX_TOP = 0x7225FC            # its top; npc-talk.md gives 12
SCREEN_H = 0x711470           # the screen height

HOVER_RECT = 0x7A6A7C         # four dwords the unit picker skips while DAT_0x7a6a9c is set (cursor-units.md:286)
NO_PICK_FLAG = 0x7A6A9C       # FUN_00467430 sets it with a rectangle and clears it with none
LATCH_ID = 0x7A6A94           # the unit latched under the cursor (cursor-units.md:3-4)
LATCH_WORD = 0x7A6A98         # its partner word, cleared by FUN_00466fe0

BOX_SPAN_Y = 0xB6             # the rectangle's height past the box top
BOTTOM_SLACK = 0x35           # how far up the screen height caps that bottom
LEFT_PAD = 0xA                # the rectangle reaches this far left of the box
RIGHT_PAD = 0x14F             # and this far right of it

LATCH_VALUE = 0x1234_ABCD     # preloaded so a missing clear is visible


class CaseFailure(Exception):
    pass


def want(top, height, x, mutation=None):
    """The four rect dwords, the no-pick flag and the two latch words after the call."""
    left = (x - LEFT_PAD) & 0xFFFFFFFF if mutation != "left_pad_added" else (x + LEFT_PAD) & 0xFFFFFFFF
    right = (x + RIGHT_PAD) & 0xFFFFFFFF if mutation != "right_pad_small" else (x + RIGHT_PAD - 5) & 0xFFFFFFFF

    candidate = (top + BOX_SPAN_Y) & 0xFFFFFFFF
    cap = (height - BOTTOM_SLACK) & 0xFFFFFFFF
    if mutation == "bottom_never_clamped":
        bottom = candidate
    elif mutation == "bottom_clamp_loose":
        bottom = max(candidate, cap)                    # the wrong side of the comparison
    else:
        bottom = candidate if candidate < cap else cap

    fields = [left, (top + 1) & 0xFFFFFFFF if mutation == "rect_fields_swapped" else top,
              right, bottom] if mutation == "rect_fields_swapped" else [left, top, right, bottom]

    flag = 0 if mutation == "flag_never_set" else 1
    latch_id = LATCH_VALUE if mutation == "latch_left_alone" else 0
    latch_word = LATCH_VALUE if mutation == "latch_partner_left" else 0
    return {"rect": tuple(fields), "flag": flag, "latch_id": latch_id, "latch_word": latch_word}


def check_case(exe, top, height, x, mutation=None):
    machine = emu.Emu(exe)
    machine.w32(BOX_TOP, top & 0xFFFFFFFF)
    machine.w32(SCREEN_H, height & 0xFFFFFFFF)
    machine.w32(BOX_X, x & 0xFFFFFFFF)
    machine.w32(LATCH_ID, LATCH_VALUE)
    machine.w32(LATCH_WORD, LATCH_VALUE)

    label = f"top {top:#x} height {height:#x} box x {x:#x}"
    try:
        machine.call(FUNC, limit=200)
    except emu.UcError as err:
        raise CaseFailure(f"{label}: faulted: {err}") from None
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: did not return")

    got = {"rect": tuple(machine.r32(HOVER_RECT + 4 * i) for i in range(4)),
           "flag": machine.r32(NO_PICK_FLAG), "latch_id": machine.r32(LATCH_ID), "latch_word": machine.r32(LATCH_WORD)}
    expected = want(top, height, x, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {expected[field]!r}" for field in expected if got[field] != expected[field]]
    if problems:
        raise CaseFailure(f"{label}: " + "; ".join(problems))


def build_sweep(count):
    """Three tops, three screen heights (one small enough to clamp) and three box x values."""
    tops = (12, 0x1F0, 0x3C0)
    heights = (0x2A0, 0x1FF, 0x4B0)          # 0x1FF - 0x35 is below the first two tops' candidate bottoms
    x_values = (0x14E, 0x40, 0xFFFE_FFFF)
    cases = [(top, height, x) for top in tops for height in heights for x in x_values]
    return cases[:count], cases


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

    cases, sweep = build_sweep(args.count)
    for case in cases:
        check_case(exe, *case)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} speech_box_no_pick_rect")

    if args.mutation_check:
        mutants = [
            ("mutant leaves the rectangle unclamped at the bottom", "bottom_never_clamped"),
            ("mutant picks the wrong side of the height clamp", "bottom_clamp_loose"),
            ("mutant widens left instead of narrowing", "left_pad_added"),
            ("mutant falls five pixels short on the right", "right_pad_small"),
            ("mutant swaps the rectangle's second and third fields", "rect_fields_swapped"),
            ("mutant leaves the no-pick flag at 0", "flag_never_set"),
            ("mutant leaves the latched unit id in place", "latch_left_alone"),
            ("mutant leaves its partner word in place", "latch_partner_left"),
        ]
        for label, mutation in mutants:
            hit = False
            for case in sweep:
                try:
                    check_case(exe, *case, mutation=mutation)
                except CaseFailure as err:
                    print(f"{label}: caught - {err}")
                    hit = True
                    break
            if not hit:
                raise SystemExit(f"{label} was not caught on any of the {len(sweep)} sweep cases")
        print("mutants ok")


if __name__ == "__main__":
    main()