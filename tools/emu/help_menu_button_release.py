# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00495320 (the release over the minipanel button opens Help and remembers it) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python help_menu_button_release.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00495320

`FUN_00495320` (0x495320..0x4953b8) takes one stack argument, a message record, and returns with `ret 4`. Its rectangle
is the one `minipanel_button_press` (`FUN_004952b0`) tests; on a hit it opens the Help screen and writes the option that
says Help has been seen:

    if DAT_007bef08 != 0: return                    ; the gate runs before any cursor read
    left = DAT_0071146c - 0x4b; bottom = DAT_00711470 - 0xa0
    cursor_x = FUN_00468730(); cursor_y = FUN_00468740()
    if cursor_x < left or cursor_x > left + 0x23:   return
    if cursor_y < bottom - 0x24 or cursor_y > bottom: return
    FUN_00455f20(0x22, 1)                           ; the panel toggle: id in ECX, action in EDX
    FUN_00455f20(0x21, 2)                           ; 0x21 is the Help screen (help.md)
    DAT_00722310 = 1                                ; read once by FUN_004942d0 through this word
    FUN_004150e0("Diablo II", "Help Menu", 1, 1)     ; four stack dwords, the callee cleans them (ret 0x10)
    DAT_007bef04 = 0                                ; drops the pressed cel minipanel_button_press stored
    record[0x18] = 1; record[0x1c] = 0; FUN_00420290(record)

`FUN_004942d0` reads `DAT_00722310`, and while it holds -1 the "Help Menu" option through `FUN_00414f10`; help.md calls
that flag's first write what this screen sets. Both screens are opened through the same toggle, so ids and actions are
recorded rather than resolved here: 0x21 is documented as the Help screen by help.md, 0x22 has no row yet.

```sh
cd tools/emu
.venv/bin/python help_menu_button_release.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x495320

WIDTH = 0x71146C               # the screen width (cursor-units.md: max_x)
HEIGHT = 0x711470              # the screen height
X_SHIFT = -0x4B                # the button's left edge: width + this
Y_SPAN = 0x23                  # how far right the x window reaches past that edge
Y_DROP = -0xA0                 # the button's bottom edge: height + this
Y_WINDOW = 0x24                # how much of the y span the cursor may sit in

CURSOR_X = 0x7A6AB0            # FUN_00468730 returns this dword
CURSOR_Y = 0x7A6AAC            # FUN_00468740 returns this dword

PRESSED = 0x7BEF04             # zeroed on a hit; the press counterpart stores 1 here
HOLDING = 0x7BEF08             # the gate: non-zero skips the whole body
HELP_SEEN = 0x722310           # set to 1; FUN_004942d0 reads it while it is -1

PANEL_TOGGLE = 0x455F20        # ECX id, EDX action, one stack dword (the callee cleans it)
OPTION_WRITE = 0x4150E0        # key, value name, type, value: four stack dwords (ret 0x10)
NOTIFY = 0x420290              # receives the record pointer

HELP_KEY = 0x6CC8B8            # the option key pointer, read back as "Diablo II" through machine.cstr
HELP_OPTION = 0x6D6B98         # the option name pointer, read back as "Help Menu"
HELP_ID = 0x21                 # help.md: UI 0x21 is the Help screen
FIRST_ID = 0x22                # the other toggle of this body; no names row yet

FIELD_FLAG = 0x18              # record + 0x18 set to 1 (handled)
FIELD_RESULT = 0x1C            # record + 0x1c cleared here
OFFSET_IN_BLOCK = 16           # the record sits here, so a derived pointer shows as a different offset
REC_SIZE = 48                  # watched record size
SENTINEL = 0xD00D_F00D         # what each watched word holds before the call


class CaseFailure(Exception):
    pass


def window(width, height):
    left = width + X_SHIFT
    bottom = height + Y_DROP
    return left, left + Y_SPAN, bottom - Y_WINDOW, bottom


def want(gate, cursor_x, cursor_y, width, height, mutation=None):
    """What the four globals hold and which calls ran, on this combination."""
    if gate and mutation != "gate_dropped":
        return {"trace": (), "pressed": SENTINEL, "help_seen": SENTINEL,
                "flag": SENTINEL, "result": SENTINEL}

    left, right, top, bottom = window(width, height)
    x_hits = not (cursor_x < left) and not (cursor_x > right)
    y_hits = not (cursor_y < top) and not (cursor_y > bottom)
    if mutation in ("x_left_strict", "x_right_strict"):
        x_hits = (left < cursor_x < right) if mutation == "x_left_strict" else (left <= cursor_x < right)
    if mutation in ("y_top_strict", "y_bottom_strict"):
        y_hits = (top < cursor_y < bottom) if mutation == "y_top_strict" else (top <= cursor_y < bottom)

    hits = x_hits and y_hits
    if mutation == "always_hit":
        hits = True

    trace = ()
    pressed, help_seen = SENTINEL, SENTINEL
    if hits:
        trace += (("panel_toggle", FIRST_ID, 1),) if mutation != "first_toggle_dropped" else ()
        trace += (("panel_toggle", HELP_ID, 2),) if mutation != "second_toggle_dropped" else ()
        if mutation != "option_write_dropped":
            kind = 0 if mutation == "option_type_zeroed" else 1
            value = 0 if mutation == "option_value_zeroed" else 1
            trace += (("option_write", "Diablo II", "Help Menu", kind, value),)
        pressed = SENTINEL if mutation == "pressed_left_alone" else 0
        help_seen = SENTINEL if mutation == "help_seen_dropped" else 1

    flag = SENTINEL if not hits else (SENTINEL if mutation == "handled_write_dropped" else 1)
    result = SENTINEL if not hits else (1 if mutation == "result_stored_one" else 0)
    if hits and mutation != "notify_dropped":
        trace += (("notify", OFFSET_IN_BLOCK),)
    return {"trace": tuple(trace), "pressed": pressed, "help_seen": help_seen, "flag": flag, "result": result}


def check_case(exe, gate, cursor_x, cursor_y, width, height, mutation=None):
    machine = emu.Emu(exe)
    trace = []

    def on_toggle(e):
        index = e.mu.reg_read(UC_X86_REG_ECX)
        action = e.mu.reg_read(UC_X86_REG_EDX)
        trace.append(("panel_toggle", index, action))
        return 0

    def on_option(e):
        key = machine.cstr(e.arg(0))
        name = machine.cstr(e.arg(1))
        trace.append(("option_write", key, name, e.arg(2), e.arg(3)))
        return 0

    def on_notify(e):
        trace.append(("notify", e.arg(0) - block))
        return 0

    machine.w32(CURSOR_X, cursor_x & 0xFFFFFFFF)
    machine.w32(CURSOR_Y, cursor_y & 0xFFFFFFFF)
    machine.w32(WIDTH, width & 0xFFFFFFFF)
    machine.w32(HEIGHT, height & 0xFFFFFFFF)
    machine.w32(PRESSED, SENTINEL)
    machine.w32(HELP_SEEN, SENTINEL)
    machine.w32(HOLDING, gate & 0xFFFFFFFF)
    block = machine.alloc(OFFSET_IN_BLOCK + REC_SIZE)
    rec = block + OFFSET_IN_BLOCK
    machine.mu.mem_write(block, SENTINEL.to_bytes(4, "little") * ((OFFSET_IN_BLOCK + REC_SIZE) // 4))
    machine.hook(PANEL_TOGGLE, on_toggle, 1)
    machine.hook(OPTION_WRITE, on_option, 4)
    machine.hook(NOTIFY, on_notify, 1)
    try:
        machine.call(FUNC, rec, limit=400)
    except emu.UcError as err:
        raise CaseFailure(f"gate {gate} cursor ({cursor_x}, {cursor_y}): faulted: {err}") from None
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"gate {gate} cursor ({cursor_x}, {cursor_y}): did not return")

    got = {"trace": tuple(trace), "pressed": machine.r32(PRESSED), "help_seen": machine.r32(HELP_SEEN),
           "flag": machine.r32(rec + FIELD_FLAG), "result": machine.r32(rec + FIELD_RESULT)}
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

    left, _, top, bottom = window(800, 600)          # x 725..760 and y 404..440 at 800x600
    points = [(left - 1, bottom), (left, bottom), (left + Y_SPAN, bottom), (left + Y_SPAN + 1, bottom),
              (left, top - 1), (left, top), (left, bottom), (left, bottom + 1)]
    sweep = [(gate, cx, cy, width, height) for gate in (0, 1)
             for cx, cy in points for width, height in ((800, 600), (640, 480))]
    # The sweep is fixed: every gate, boundary point and screen size runs at any --count.
    cases = [sweep[i % len(sweep)] for i in range(max(args.count, len(sweep)))]

    for gate, cursor_x, cursor_y, width, height in cases:
        check_case(exe, gate, cursor_x, cursor_y, width, height)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} help_menu_button_release")

    if args.mutation_check:
        mutants = [
            ("mutant compares the left edge exclusively", "x_left_strict"),
            ("mutant compares the right edge exclusively", "x_right_strict"),
            ("mutant compares the top edge exclusively", "y_top_strict"),
            ("mutant compares the bottom edge exclusively", "y_bottom_strict"),
            ("mutant hits whatever the cursor does", "always_hit"),
            ("mutant runs with the gate word set", "gate_dropped"),
            ("mutant drops the first toggle", "first_toggle_dropped"),
            ("mutant drops the second toggle", "second_toggle_dropped"),
            ("mutant zeroes the option type", "option_type_zeroed"),
            ("mutant zeroes the option value", "option_value_zeroed"),
            ("mutant drops the option write", "option_write_dropped"),
            ("mutant leaves the pressed word alone", "pressed_left_alone"),
            ("mutant leaves the Help seen word alone", "help_seen_dropped"),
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