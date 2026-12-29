# SPDX-License-Identifier: GPL-3.0-or-later
"""The mouse on an NPC menu's box: game.exe 1.14d's move (FUN_004b7270), press
(FUN_004b73e0) and release (FUN_004b72e0) run for real, with the line under the
mouse (FUN_004b7180, FUN_004b7200), against a model.

Run: cd tools/emu && uv run python npc_menu_click.py --exe /path/to/game.exe --mutation-check
     (--count 220 --out ../../tests/npc_menu_click_cases.inc writes tests/test_npc_menu_click.cpp's cases)

# gaps-runs: FUN_004b72e0 FUN_004b73e0 FUN_004b7270

Given: a box with 1 to 7 lines, some not choosable (a title), no widget, and a
few moves, presses and releases, each in the box or up to 7 px round it, at a tick
since it opened, until one shuts it. Hooked: the mini-panel (UI 0x15) and chat tests (0), GetTickCount,
the sound (logged), the lines' callbacks (logged) and the box's close (logged).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CHOSEN, CLOSED = 0x4b8a30, 0x4b8a80               # two callbacks' addresses, hooked
X, Y, WIDTH, LINE, OPEN_MS = 200, 150, 160, 15, 80
MOVE, PRESS, RELEASE = 0x4b7270, 0x4b73e0, 0x4b72e0
PASS = 1                                           # Sounds.txt cursor_pass
MUTATIONS = ("runs_on_press", "title_closes", "only_the_pressed_line", "no_move_sound", "no_80_ms",
             "sound_off_the_lines", "release_needs_no_press", "edge_at_3", "edge_at_5")


def height(lines):
    return LINE * len(lines) + 6


def line_at(lines, x, y):
    """The choosable line under the mouse: 15 px in from the sides, 10 above its foot to 3 below."""
    if X + 15 < x < X + WIDTH - 15:
        for index, choosable in enumerate(lines):
            foot = Y + LINE * (index + 1)
            if choosable and foot - 11 < y < foot + 4:
                return index
    return -1


def model(case, bug=None):
    """Per event: (the lit line, a sound, the line run, the box shut), up to the one that shuts it."""
    (lines, first, events) = case
    lit, pressed_line, pressed, out = first, -1, False, []
    margin = {"edge_at_3": 3, "edge_at_5": 5}.get(bug, 4)
    for kind, x, y, tick in events:
        if tick < OPEN_MS and bug != "no_80_ms":
            out.append((lit, 0, -1, 0))
            continue
        at, sound, ran, closed = line_at(lines, x, y), 0, -1, 0
        if kind in (MOVE, PRESS):
            sound = int(at != lit and (at >= 0 or bug == "sound_off_the_lines") and bug != "no_move_sound")
            lit = at
        if kind == PRESS:
            pressed, pressed_line = True, at
            if bug == "runs_on_press":
                ran = at
            inside = X - margin <= x <= X + WIDTH + margin and Y - margin <= y <= Y + height(lines) + margin
            closed = int(at < 0 and (not inside or bug == "title_closes"))
        elif kind == RELEASE:
            if (pressed or bug == "release_needs_no_press") and at >= 0 and at == lit \
                    and not (bug == "only_the_pressed_line" and at != pressed_line) and bug != "runs_on_press":
                ran = at                              # it answers 1: the press stays
            else:
                pressed = False
        out.append((lit, sound, ran, closed))
        if closed:
            break
    return out


class Rig:
    def __init__(self, exe):
        self.machine = machine = emu.Emu(str(exe))
        self.box, self.message, self.tick = machine.alloc(0xb10), machine.alloc(0x40), 0

        def log(*values):
            self.log.append(values)
            return 1

        for address, answer, count in (
                (0x4538d0, lambda _: 0, 0), (0x420290, lambda _: 0, 1),
                (0x4b9a00, lambda _: log("sound", machine.mu.reg_read(UC_X86_REG_ECX)), 3),
                (CHOSEN, lambda _: log("line", machine.r32(self.box + 0x44)), 0),
                (CLOSED, lambda _: log("close"), 0)):
            machine.hook(address, answer, count)
        for slot in [slot for slot, (name, _) in machine.slots.items() if name == "GetTickCount"]:
            machine.slots[slot] = ("GetTickCount", lambda _: (1000 + self.tick, 0))

    def run(self, case):
        (lines, first, events) = case
        machine, out = self.machine, []
        machine.mu.mem_write(self.box, bytes(0xb10))
        machine.w32(0x7c0e54, self.box)
        for offset, value in ((0, 1000), (0x2c, X), (0x30, Y), (0x34, WIDTH), (0x38, height(lines)),
                              (0x44, first), (0x48, 0xffffffff), (0x4c, sum(lines)), (0x50, len(lines)),
                              (0x54, 9), (0x60, CLOSED)):
            machine.w32(self.box + offset, value & 0xffffffff)
        for index, choosable in enumerate(lines):
            machine.w32(self.box + 0x158 + index * 0x110, LINE)
            machine.w32(self.box + 0x170 + index * 0x110, CHOSEN)
            machine.w32(self.box + 0x174 + index * 0x110, int(choosable))
        for kind, x, y, self.tick in events:
            self.log = []
            machine.mu.mem_write(self.message, bytes(0x40))
            machine.mu.mem_write(self.message + 0xc, x.to_bytes(2, "little") + y.to_bytes(2, "little"))
            machine.call(kind, self.message, limit=20000)
            if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
                raise SystemExit(f"FUN_{kind:08x} did not return")
            lit, names = machine.r32(self.box + 0x44), [entry[0] for entry in self.log]
            if any(entry == "sound" and self.log[index][1] != PASS for index, entry in enumerate(names)) or max(map(names.count, names), default=0) > 1:
                raise SystemExit(f"an event the model has no word for: {self.log}")
            ran = next((entry[1] for entry in self.log if entry[0] == "line"), -1)
            out.append((lit - (1 << 32) if lit >> 31 else lit, names.count("sound"), ran, names.count("close")))
            if "close" in names:
                break
        return out


def cases(seed, count):
    rng = random.Random(seed)
    for _ in range(count):
        lines = (rng.random() < 0.3,) + tuple(rng.random() < 0.85 for _ in range(rng.randrange(7)))
        first = next((index for index, choosable in enumerate(lines) if choosable), -1)
        events, tick = [], rng.choice((0, 40, 79, 80, 200))
        for _ in range(rng.randrange(1, 7)):
            events.append((rng.choice((MOVE, MOVE, PRESS, RELEASE)), rng.randrange(X - 7, X + WIDTH + 8),
                           rng.randrange(Y - 7, Y + height(lines) + 8), tick))
            if rng.random() < 0.5:
                events.append((PRESS, *events[-1][1:]))
                events.append((RELEASE, *events[-1][1:]))
            tick += rng.randrange(60)
        yield lines, first, tuple(events)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=3000)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(exe)
    menus = list(cases(args.seed, args.count))
    runs = [rig.run(case) for case in menus]

    def difference(bug=None):
        return next((f"lines {case[0]}, {[(hex(kind), x, y, tick) for kind, x, y, tick in case[2]]}: game.exe {got}, model {model(case, bug)}"
                     for case, got in zip(menus, runs, strict=True) if got != model(case, bug)), None)

    if found := difference():
        raise SystemExit(f"FAIL {found}")
    chosen = sum(event[2] >= 0 for run in runs for event in run)
    print(f"ok: {len(runs)} menus, {sum(len(case[2]) for case in menus)} events, {chosen} lines run, {sum(run[-1][3] for run in runs)} boxes shut")
    if args.out:
        rows = [f"// tools/emu/npc_menu_click.py --seed {args.seed} --count {args.count} --out: game.exe's box after each event",
                "// menu, its lines, the choosable ones (bits), event (0 move, 1 press, 2 release), x, y, ms open, lit line, sound, line run, shut"]
        for menu, (case, run) in enumerate(zip(menus, runs, strict=True)):
            for (kind, x, y, tick), event in zip(case[2], run, strict=False):
                values = (menu, len(case[0]), sum(1 << index for index, choosable in enumerate(case[0]) if choosable),
                          (MOVE, PRESS, RELEASE).index(kind), x, y, tick, *event)
                rows.append("{" + ", ".join(map(str, values)) + "},")
        args.out.write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")
    if args.mutation_check:
        for bug in MUTATIONS:
            if not (caught := difference(bug)):
                raise SystemExit(f"FAIL mutation {bug} not caught")
            print(f"caught {bug}: {caught}")


if __name__ == "__main__":
    main()
