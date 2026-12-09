# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0048bd80 (a click in the left half, upper band drives a panel and is handled) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python half_screen_click_handled.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0048bd80

`FUN_0048bd80` (0x48bd80..0x48bde6) takes one stack argument, a message record, and returns with `ret 4`:

    ebx = DAT_00711470 - 0x31                 ; the screen height minus 0x31 (char-panel.md: chat-commands.md's bottom bound)
    esi = (DAT_0071146c - sign) >> 1          ; the screen width halved, truncating toward zero on negatives
    x = cursor_x(); y = cursor_y()            ; FUN_00468730 / FUN_00468740 (cursor_in_rect reads both)
    if 0 <= x <= esi && 0 <= y <= ebx:
        FUN_00455f20(0x25, 1, 0)              ; UI id 0x25, in menu.md's left-panel group and notice_draw's test
        FUN_0044da70()                        ; zeroes DAT_007a0650/0654/066c/0670 (loading-screen.md)
        record[0x18] = 1; record[0x1c] = 0
        FUN_00420290(record)                  ; marks the message handled and hands it on

Outside that window nothing runs, including no field write, so a case with the cursor just past either bound
matters as much as one inside. The width halving uses `cdq`, `sub eax, edx`, `sar esi, 1`, which is C's signed
division rather than a floor: for non-negative widths the two agree, and the oracle sticks to those so a mutant
that swapped the two bounds cannot hide behind a negative result.

```sh
cd tools/emu
.venv/bin/python half_screen_click_handled.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x48BD80

WIDTH = 0x71146C               # the screen width (cursor-units.md: max_x)
HEIGHT = 0x711470              # the screen height; - 0x31 is the bottom bound chat-commands.md cites
Y_MARGIN = 0x31

CURSOR_X = 0x468730            # no arguments, returns eax (cursor_in_rect reads DAT_0x7a6ab0 through it)
CURSOR_Y = 0x468740            # ditto for y (DAT_0x7a6aac)

UI_PANEL = 0x455F20            # thiscall: ECX an id < 0x26, EDX an action, one stack dword
NOTICE_ID = 0x25               # menu.md groups it with the left panels; notice_draw tests FUN_004538d0(0x25)
PANEL_ACTION = 1

RESET = 0x44DA70               # zeroes DAT_007a0650/0654/066c/0670
NOTIFY = 0x420290              # receives the record pointer, after the two above

FIELD_FLAG = 0x18              # record + 0x18 set to 1 (handled)
FIELD_RESULT = 0x1C            # record + 0x1c cleared here
OFFSET_IN_BLOCK = 16           # the record sits here, so a derived pointer shows as a different offset
REC_SIZE = 48                  # watched record size
SENTINEL = 0xBAD_F00D          # what each watched word holds before the call


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, exe, width, height):
        self.machine = emu.Emu(exe)
        self.trace = []
        self.x = 0
        self.y = 0
        self.block = self.machine.alloc(OFFSET_IN_BLOCK + REC_SIZE)
        self.rec = self.block + OFFSET_IN_BLOCK
        self.machine.w32(WIDTH, width & 0xFFFFFFFF)
        self.machine.w32(HEIGHT, height & 0xFFFFFFFF)
        self.machine.hook(CURSOR_X, self.on_cursor_x, 0)
        self.machine.hook(CURSOR_Y, self.on_cursor_y, 0)
        self.machine.hook(UI_PANEL, self.on_ui_panel, 1)
        self.machine.hook(RESET, self.on_reset, 0)
        self.machine.hook(NOTIFY, self.on_notify, 1)

    def on_cursor_x(self, e):
        self.trace.append(("cursor_x",))
        return self.x & 0xFFFFFFFF

    def on_cursor_y(self, e):
        self.trace.append(("cursor_y",))
        return self.y & 0xFFFFFFFF

    def on_ui_panel(self, e):
        mu = e.mu
        self.trace.append(("ui_panel", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 1

    def on_reset(self, e):
        self.trace.append(("reset",))
        return 0

    def on_notify(self, e):
        self.trace.append(("notify", e.arg(0) - self.block))
        return 0

    def run(self, x, y, mutation=None):
        mu = self.machine.mu
        self.trace = []
        self.x, self.y = x, y
        fill = SENTINEL.to_bytes(4, "little") * ((OFFSET_IN_BLOCK + REC_SIZE) // 4)
        mu.mem_write(self.block, fill)
        try:
            self.machine.call(FUNC, self.rec, limit=600)
        except emu.UcError as err:
            raise CaseFailure(f"({x}, {y}): faulted: {err}") from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"({x}, {y}): did not return (EIP {mu.reg_read(UC_X86_REG_EIP):#x})")
        return {
            "trace": tuple(self.trace),
            "flag": self.machine.r32(self.rec + FIELD_FLAG),
            "result": self.machine.r32(self.rec + FIELD_RESULT),
        }


def expected(width, height, x, y, mutation=None):
    """The two cursor reads happen on each trace; the panel work and both writes stay inside the window."""
    left = (width // 2) if width >= 0 else -(((-width) + 1) // 2)
    top = height - Y_MARGIN

    reads = [("cursor_x",), ("cursor_y",)]           # both getters run whatever the bounds answer
    hit = 0 <= x <= left and 0 <= y <= top
    if mutation == "x_upper_strict":
        hit = hit and x < left
    elif mutation == "y_upper_strict":
        hit = hit and y < top
    elif mutation == "bounds_swapped":
        hit = 0 <= x <= top and 0 <= y <= left
    elif mutation == "left_bound_exclusive":
        hit = 0 < x <= left and 0 <= y <= top
    if not hit:
        return {"trace": tuple(reads), "flag": SENTINEL, "result": SENTINEL}

    trace = list(reads)
    if mutation != "ui_panel_dropped":
        trace.append(("ui_panel", NOTICE_ID, PANEL_ACTION, 0))
    if mutation != "reset_dropped":
        trace.append(("reset",))
    if mutation != "notify_dropped":
        trace.append(("notify", OFFSET_IN_BLOCK))

    flag = SENTINEL if mutation == "handled_write_dropped" else 1
    result = 1 if mutation == "result_stored_one" else 0
    return {"trace": tuple(trace), "flag": flag, "result": result}


def check_case(rig, width, height, x, y, mutation=None):
    got = rig.run(x, y)
    want = expected(width, height, x, y, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {want[field]!r}" for field in want if got[field] != want[field]]
    if problems:
        raise CaseFailure(f"size ({width}, {height}) at ({x}, {y}): " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=24)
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

    # Sizes chosen so the halved width is odd, which is where a floor/truncation swap would show.
    cases = []
    for width, height in ((8, 0x1C0), (7, 0x1C1)):
        left = width // 2
        top = height - Y_MARGIN
        for point in [(left, top), (0, 0), (left + 1, top), (left, top + 1), (-1, top), (left, -1), (3, 5)]:
            cases.append((width, height, point[0], point[1]))

    for width, height, x, y in cases[:args.count]:
        check_case(rig_for(exe, width, height), width, height, x, y)
    print(f"ok: {min(len(cases), args.count)} cases for FUN_{FUNC:08x} half_screen_click_handled")

    if args.mutation_check:
        width, height = 8, 0x1C0
        left, top = width // 2, height - Y_MARGIN
        mutants = [
            ("treats the halved width as exclusive", "x_upper_strict", left, top),
            ("treats the y bound as exclusive", "y_upper_strict", left, top),
            ("swaps the two bounds", "bounds_swapped", 3, 5),
            ("makes the left bound exclusive", "left_bound_exclusive", 0, 0),
            ("drops the panel call", "ui_panel_dropped", left, top),
            ("drops the reset call", "reset_dropped", left, top),
            ("leaves the handled flag alone", "handled_write_dropped", left, top),
            ("stores 1 in the result field", "result_stored_one", left, top),
            ("drops the notify call", "notify_dropped", left, top),
        ]
        for name, mutation, x, y in mutants:
            try:
                check_case(Rig(str(exe), width, height), width, height, x, y, mutation=mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught - {err}")
            else:
                raise SystemExit(f"mutant {name} was not caught at ({x}, {y})")
        print("mutants ok")


def rig_for(exe, width, height):
    """A fresh rig per size, so one run's cursor stand-ins cannot leak into the next."""
    return Rig(str(exe), width, height)


if __name__ == "__main__":
    main()