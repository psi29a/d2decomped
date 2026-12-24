# SPDX-License-Identifier: GPL-3.0-or-later
"""D2Win's scroll bar (FUN_00508120, FUN_00508310) in stock game.exe 1.14d: presses, a held thumb, the release.

    cd tools/emu && uv run --no-sync python scroll_bar.py check       # 400 sessions against the model below
    cd tools/emu && uv run --no-sync python scroll_bar.py inc         # C++ rows for tests/test_scroll_bar.cpp

# gaps-runs: FUN_00508120 FUN_00508310

A made-up control (kind 5, shown and live) and the mouse's two globals. A session is one bar: up to three presses, each held
over some frames with the mouse moving (FUN_00508370 sends the press again only while the thumb is held), then let go.
"""
import random
import sys

import emu

MOUSE, RELEASE, MOUSE_X, MOUSE_Y = 0x508120, 0x508310, 0x7D55A4, 0x7D55A8
LEFT, BOTTOM, WIDTH = 585, 457, 12


def quotient(value, by):
    return abs(value) // by * (1 if value >= 0 else -1)


class Model:
    def __init__(self, height, row, last):
        self.height, self.row, self.last, self.up, self.down, self.thumb = height, row, last, 0, 0, 0

    def press(self, mouse_x, mouse_y):
        run, down = self.height - 30, mouse_y - (BOTTOM - self.height)
        if not self.last or not 0 <= mouse_x - LEFT <= WIDTH:
            return
        top = self.row * run // self.last
        if top + 10 <= down <= top + 20:
            self.thumb = 1
        if down < 11 and not self.down and not self.thumb:
            self.up, self.row = 1, self.row - 1
        elif down > self.height - 10 and not self.up and not self.thumb:
            self.down, self.row = 1, self.row + 1
        elif not self.up and not self.down:
            page = max(self.last // max(run // 10, 1), 1)
            if self.thumb:
                self.row = quotient((down - 11) * self.last, run)
            else:
                self.row += -page if down < top + 10 else page
        self.row = min(max(self.row, 0), self.last)

    def release(self):
        self.up = self.down = self.thumb = 0

    def state(self):
        return self.row, self.up, self.down, self.thumb


class Machine(emu.Emu):
    def __init__(self):
        super().__init__()
        self.crt_init()
        self.bar, self.message = self.alloc(0x60), self.alloc(0x20)

    def set(self, height, row, last):
        for at, value in {0: 5, 8: 5, 0xC: LEFT, 0x10: BOTTOM, 0x14: WIDTH, 0x18: height, 0x40: 0, 0x44: 0, 0x48: last, 0x4C: row, 0x50: 0, 0x54: 0, 0x58: 0, 0x5C: 0, 0x34: 0}.items():
            self.w32(self.bar + at, value)
        self.w32(self.message, self.bar)

    def press(self, mouse_x, mouse_y):
        self.w32(MOUSE_X, mouse_x)
        self.w32(MOUSE_Y, mouse_y)
        self.w32(self.message + 4, 0x201)
        self.call(MOUSE, self.message)

    def release(self):
        self.w32(self.message + 4, 0x202)
        self.call(RELEASE, self.message)

    def state(self):
        return tuple(self.r32(self.bar + at) for at in (0x4C, 0x40, 0x44, 0x58))


def session(rng, machine, bar):
    """(mouse x, mouse y, row, up, down, thumb) after each press or held frame; a let-go is (-1, -1, ...)."""
    height, last = rng.choice((363, 363, 120, 60)), rng.choice((0, 1, 2, 5, 17, 60, 200))
    row = rng.randint(0, last)
    machine.set(height, row, last)
    bar.__init__(height, row, last)
    steps, top = [], BOTTOM - height
    for _ in range(rng.randint(1, 3)):
        thumb = top + 15 + (bar.row * (height - 30) // last if last else 0)
        mouse_x = LEFT + rng.randint(-1, WIDTH + 1)
        mouse_y = rng.choice((rng.randint(top - 3, top + 12), rng.randint(BOTTOM - 12, BOTTOM + 3), rng.randint(top, BOTTOM), thumb + rng.randint(-7, 7)))
        for held in range(rng.randint(1, 4)):
            if held:
                mouse_x, mouse_y = mouse_x + rng.randint(-6, 6), mouse_y + rng.randint(-60, 60)
            if held and not bar.thumb:
                continue
            machine.press(mouse_x, mouse_y)
            bar.press(mouse_x, mouse_y)
            assert machine.state() == bar.state(), (height, row, last, steps, mouse_x, mouse_y, machine.state(), bar.state())
            steps.append((mouse_x, mouse_y, *bar.state()))
        machine.release()
        bar.release()
        assert machine.state() == bar.state()
        steps.append((-1, -1, *bar.state()))
    return height, row, last, steps


def main():
    if sys.argv[1:] not in (["check"], ["inc"]):
        raise SystemExit(__doc__)
    rng, machine, bar = random.Random(508), Machine(), Model(363, 0, 1)
    sessions = [session(rng, machine, bar) for _ in range(400 if sys.argv[1] == "check" else 60)]
    if sys.argv[1] == "check":
        print(f"scroll_bar: {len(sessions)} sessions, {sum(len(steps) for *_, steps in sessions)} steps: 0 differ")
        return
    print("// tools/emu/scroll_bar.py inc: { session, height, row, last } then its steps: { mouse x, mouse y, row, up, down, thumb }, -1 let go.")
    for index, (height, row, last, steps) in enumerate(sessions):
        for step in steps:
            print(f"{{ {index}, {height}, {row}, {last}, {', '.join(map(str, step))} }},")


if __name__ == "__main__":
    main()
