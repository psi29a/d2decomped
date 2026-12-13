# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00496720 (the release over the Help screen's close button shuts it) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python help_screen_close_release.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00496720

`FUN_00496720` (0x496720..0x49679c) takes one stack argument, a message record, and returns with `ret 4`. It is the
release half of help.md's "Input": the press handler `FUN_00494f30` holds the close button through `DAT_007beefc`, and
this one acts on that hold.

    held = DAT_007beefc; x = record[0xc] word; y = record[0xe] word     ; both read before the gate
    if held == 0: goto released_elsewhere
    mode = FUN_004f5160()                                              ; returns DAT_0x7c8cb8
    shift = -0x2ad if mode == 2 else -0x20d                            ; the close button's x depends on the layout
    if x + shift > 0x20: goto released_elsewhere                       ; unsigned compare (ja)
    if y - 0x18 > 0x20: goto released_elsewhere
    FUN_00455f20(0x21, 2, 0)                                           ; UI 0x21, the Help screen (help.md)
    FUN_00494fc0()                                                     ; puts the mini-panel away again (help.md)
    goto handled                                                       ; note: DAT_007beefc keeps its 1 here
released_elsewhere:
    DAT_007beefc = 0
    FUN_0044da70()
handled:
    record[0x18] = 1; record[0xc word untouched]; record[0x1c] = 0; FUN_00420290(record)

`FUN_004f5160` is one instruction, `mov eax,[ds:0x7c8cb8]; ret`, and the press handler at 0x494f30 runs the same
layout test with the same two shifts, so a layout of 2 is the wide screen's close button at x 0x2ad..0x2cd over
y 0x18..0x38; any other mode moves that box to x 0x20d..0x22d.

```sh
cd tools/emu
.venv/bin/python help_screen_close_release.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x496720

HELD = 0x7BEEFC               # the press handler stores 1 here; this function clears it off the button
LAYOUT_WORD = 0x7C8CB8        # FUN_004f5160 returns this dword; 2 picks the x shift -0x2ad

X_SHIFT_WIDE = -0x2AD         # the close button's left edge in layout 2
X_SHIFT_SMALL = -0x20D        # its left edge otherwise
Y_SHIFT = -0x18               # its top edge, both layouts
BOX_SPAN = 0x20               # the box is this many pixels wide and tall past those two edges

MODE_WIDE = 2

UI_TOGGLE = 0x455F20          # ECX an id, EDX an action, one stack dword (the callee cleans it)
PANEL_AWAY = 0x494FC0         # argumentless; help.md: puts the mini-panel away when Help closes
WORD_RESET = 0x44DA70         # argumentless; zeroes four words (cube-screen-close-request.md cites it too)
NOTIFY = 0x420290             # receives the record pointer

HELP_ID = 0x21                # help.md: UI 0x21 is the Help screen
SHUT_ACTION = 2

X_FIELD = 0xC                 # the record's x, a word read with movzx
Y_FIELD = 0xE                 # the record's y, likewise
FIELD_FLAG = 0x18             # record + 0x18 set to 1 (handled)
FIELD_RESULT = 0x1C           # record + 0x1c cleared here
OFFSET_IN_BLOCK = 16          # the record sits here, so a derived pointer shows as a different offset
REC_SIZE = 48                 # watched record size
SENTINEL = 0xBEEF_C0DE        # what each watched word holds before the call


class CaseFailure(Exception):
    pass


def box_x(mode, mutation=None):
    """The close button's x window for this layout, unsigned bounds inclusive."""
    small_only = mutation == "shift_fixed_small" and mode == MODE_WIDE
    shift = X_SHIFT_SMALL if small_only or mode != MODE_WIDE else X_SHIFT_WIDE
    return -shift, -shift + BOX_SPAN


def want(held, x, y, mode, mutation=None):
    """Which calls run, what the held word ends up at and what the record holds."""
    low, high = box_x(mode, mutation)
    x_ok = (x > low) if mutation == "x_lower_strict" else (low <= x)
    x_ok = x_ok and x <= high            # 0x49674d: the span past the edge is checked too
    top = -Y_SHIFT
    bottom = top + BOX_SPAN
    y_ok = (y < bottom) if mutation == "y_upper_strict" else (y <= bottom)
    y_ok = y_ok and top <= y             # 0x496755
    on_button = x_ok and y_ok

    flag = SENTINEL if mutation == "handled_write_dropped" else 1
    result = 1 if mutation == "result_stored_one" else 0

    if not held or not on_button or mutation in ("held_test_dropped", "always_on_button"):
        trace = () if mutation == "reset_dropped" else (("word_reset",),)
        if mutation != "notify_dropped":
            trace += (("notify", OFFSET_IN_BLOCK),)      # both paths reach the tail at 0x496784
        return {"trace": tuple(trace), "held_after": 0, "flag": flag, "result": result}

    trace = []
    if mutation != "ui_toggle_dropped":
        trace.append(("ui_toggle", HELP_ID, SHUT_ACTION))
    if mutation != "panel_away_dropped":
        trace.append(("panel_away",))
    # The measured body jumps past the reset on this path, so the press's 1 stays in place.
    held_after = 0 if mutation == "held_word_cleared" else 1
    if mutation != "notify_dropped":
        trace.append(("notify", OFFSET_IN_BLOCK))
    return {"trace": tuple(trace), "held_after": held_after, "flag": flag, "result": result}


def check_case(exe, held, x, y, mode, mutation=None):
    machine = emu.Emu(exe)
    trace = []

    def on_layout(e):
        return mode & 0xFFFFFFFF

    def on_toggle(e):
        trace.append(("ui_toggle", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_panel_away(e):
        trace.append(("panel_away",))
        return 0

    def on_word_reset(e):
        trace.append(("word_reset",))
        return 0

    def on_notify(e):
        trace.append(("notify", e.arg(0) - block))
        return 0

    machine.w32(HELD, held & 0xFFFFFFFF)
    block = machine.alloc(OFFSET_IN_BLOCK + REC_SIZE)
    rec = block + OFFSET_IN_BLOCK
    machine.mu.mem_write(block, SENTINEL.to_bytes(4, "little") * ((OFFSET_IN_BLOCK + REC_SIZE) // 4))
    machine.mu.mem_write(rec + X_FIELD, x.to_bytes(2, "little"))
    machine.mu.mem_write(rec + Y_FIELD, y.to_bytes(2, "little"))
    for address, handler, depth in ((0x4F5160, on_layout, 0), (UI_TOGGLE, on_toggle, 1),
                                    (PANEL_AWAY, on_panel_away, 0), (WORD_RESET, on_word_reset, 0),
                                    (NOTIFY, on_notify, 1)):
        machine.hook(address, handler, depth)
    try:
        machine.call(FUNC, rec, limit=400)
    except emu.UcError as err:
        raise CaseFailure(f"held {held} cursor ({x}, {y}) mode {mode}: faulted: {err}") from None
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"held {held} cursor ({x}, {y}) mode {mode}: did not return")

    got = {"trace": tuple(trace), "held_after": machine.r32(HELD),
           "flag": machine.r32(rec + FIELD_FLAG), "result": machine.r32(rec + FIELD_RESULT)}
    expected = want(held, x, y, mode, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {expected[field]!r}" for field in expected if got[field] != expected[field]]
    if problems:
        raise CaseFailure(f"held {held} cursor ({x}, {y}) mode {mode}: " + "; ".join(problems))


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

    # Two layouts, one cursor on each box edge and one pixel outside each of them;
    # (0x2AD, 0x17) sits one pixel above the top edge, where 0x496755's y - top
    # test sends the release down the reset path.
    points = [(0x2AD - 1, 0x18), (0x2AD, 0x18), (0x2AD, 0x17), (0x2CD, 0x38), (0x2CE, 0x39),
              (0x20D - 1, 0x18), (0x20D, 0x38), (0x22D, 0x18), (0x22E, 0x39)]
    sweep = [(held, x, y, mode) for held in (0, 1) for mode in (MODE_WIDE, 0) for x, y in points]
    # The sweep is fixed: every gate, boundary point and screen size runs at any --count.
    cases = [sweep[i % len(sweep)] for i in range(max(args.count, len(sweep)))]

    for held, x, y, mode in cases:
        check_case(exe, held, x, y, mode)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} help_screen_close_release")

    if args.mutation_check:
        mutants = [
            ("mutant uses the small box in both layouts", "shift_fixed_small"),
            ("mutant compares x exclusively at the top edge", "x_lower_strict"),
            ("mutant compares y exclusively at the bottom edge", "y_upper_strict"),
            ("mutant ignores whether the press held", "held_test_dropped"),
            ("mutant closes whatever the cursor does", "always_on_button"),
            ("mutant drops the toggle of UI 0x21", "ui_toggle_dropped"),
            ("mutant drops the mini-panel call", "panel_away_dropped"),
            ("mutant drops the word reset", "reset_dropped"),
            ("mutant clears the held word after closing", "held_word_cleared"),
            ("mutant leaves the handled flag at its sentinel", "handled_write_dropped"),
            ("mutant stores 1 in the result field", "result_stored_one"),
            ("mutant drops the notify call", "notify_dropped"),
        ]
        for label, mutation in mutants:
            hit = False
            for held, x, y, mode in sweep:
                try:
                    check_case(exe, held, x, y, mode, mutation=mutation)
                except CaseFailure as err:
                    print(f"{label}: caught - {err}")
                    hit = True
                    break
            if not hit:
                raise SystemExit(f"{label} was not caught on any of the {len(sweep)} sweep cases")
        print("mutants ok")


if __name__ == "__main__":
    main()