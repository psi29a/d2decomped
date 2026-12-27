# SPDX-License-Identifier: GPL-3.0-or-later
"""A click on the waypoint panel: game.exe 1.14d's press (FUN_0049d160) and
release (FUN_0049d010) handlers with their hit tests, tab clamp and row list run
for real at 800x600, expansion, against a model of what each click does.

Run: cd tools/emu && uv run python waypoint_clicks.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0049d160 FUN_0049d010 FUN_0049c490 FUN_0049c510 FUN_0049c760 FUN_0049c7f0

Given: the quests done, the waypoints lit, the level the player is in, where the
button goes down and where it comes up. Hooked and logged: the C->S 0x49 send
(FUN_004786a0), the panel switch (FUN_00455f20), the sounds (FUN_004b9a00). Also
hooked: the mini-panel test (0), the player and its room, the quest and waypoint
bits, the level list (synthetic: nine levels an act, five in act 4).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
WIDTH, HEIGHT, LEFT, TOP, OBJECT = 800, 600, 80, 60, 77
FIRST_LEVEL = (1, 40, 75, 103, 109)
ROWS = (9, 9, 9, 5, 9)                             # act 4 holds five levels (0x7224ac: 103..107)
ROW_TOP = (60, 96, 132, 168, 205, 241, 277, 313, 349)
ACT_QUEST = (None, 7, 15, 23, 28)                  # the tab clamp's records
CLICK, SWITCH, ENTER, PANEL = 4, 6, 0x8b7, 0x14
MUTATIONS = ("travels_on_press", "travels_from_another_row", "current_level_travels", "shut_tab_ignored",
             "last_tab_needs_26", "outside_keeps_panel", "no_switch_sound", "no_travel_sound", "tab_edge_80")


def model(case, bug=None):
    """(tab after, handled, calls) of a press at `down`, then a release at `up`."""
    (tab, quests, lit, here, down, up) = case
    calls, x, y = [], down[0] - LEFT, down[1] - TOP

    def row_at(act, px, py):
        for index, top in enumerate(ROW_TOP[:ROWS[act]]):
            level = FIRST_LEVEL[act] + index
            if act * 9 + index in lit and (level != here or bug == "current_level_travels") \
                    and 17 < px < 297 and top < py < top + 30:
                return index
        return -1

    if down[0] > WIDTH // 2 or down[1] > HEIGHT - 0x31:           # off the panel's half: shut, and the click goes on
        return (tab, 0, []) if bug == "outside_keeps_panel" else (tab, 0, [("send", OBJECT, 0), ("off", PANEL, 1, 1)])
    if y <= 30 and x <= 320:
        want = max(0, min(x // (80 if bug == "tab_edge_80" else 64), 4))
        if want != tab and bug != "no_switch_sound":
            calls.append(("sound", SWITCH))
        ask = ACT_QUEST[:4] + (26,) if bug == "last_tab_needs_26" else ACT_QUEST
        if bug == "shut_tab_ignored" and want and ask[want] not in quests:
            want = tab
        for act in range(want, 0, -1):                            # down past each act not open yet
            if ask[act] not in quests:
                want = act - 1
        tab = want
    cancel = 0x111 <= x < 0x135 and 0x183 <= y < 0x1a5
    row = -1 if cancel else row_at(tab, x, y)
    if cancel or row >= 0:
        calls.append(("sound", CLICK))
    travel = [("send", OBJECT, FIRST_LEVEL[tab] + row), ("off", PANEL, 1, 0)]
    travel += [("sound", ENTER)] if bug != "no_travel_sound" else []
    if bug == "travels_on_press" and row >= 0:
        return tab, 1, calls + travel
    x, y = up[0] - LEFT, up[1] - TOP
    if up[1] <= HEIGHT - 0x31:
        if cancel:
            calls += [("off", PANEL, 1, 0)] if 0x111 <= x < 0x135 and 0x183 <= y < 0x1a5 else []
        elif row >= 0 and (row_at(tab, x, y) == row or bug == "travels_from_another_row"):
            calls += travel
    return tab, 1, calls


class Rig:
    def __init__(self, exe):
        self.machine = machine = emu.Emu(str(exe))
        self.message = machine.alloc(0x40)
        read = machine.mu.reg_read

        def stack(index):
            return machine.r32(read(UC_X86_REG_ESP) + 4 + 4 * index)

        def log(*values):
            self.calls.append(values)
            return 1

        def index_of(_):
            for act, first in enumerate(FIRST_LEVEL):
                if first <= stack(0) < first + ROWS[act]:
                    machine.w32(stack(1), act * 9 + stack(0) - first)
                    return 1
            return 0

        def level_of(_):
            if stack(0) >= 45 or stack(0) % 9 >= ROWS[stack(0) // 9]:
                return 0
            machine.w32(stack(1), FIRST_LEVEL[stack(0) // 9] + stack(0) % 9)
            return 1

        for address, answer, count in (
                (0x47f210, lambda _: 0, 0), (0x463dd0, lambda _: 1, 0), (0x620bb0, lambda _: 1, 1),
                (0x61a1b0, lambda _: self.here, 1), (0x408f20, lambda _: 1, 0), (0x44dcc0, lambda _: 1, 0),
                (0x4b32d0, lambda _: 1, 0), (0x65c310, lambda _: int(stack(1) in self.quests), 3),
                (0x660e00, index_of, 2), (0x660d90, level_of, 2),
                (0x660e50, lambda _: int(stack(1) in self.lit), 2),
                (0x4786a0, lambda _: self.send(read(UC_X86_REG_ECX) & 0xff, read(UC_X86_REG_EDX), stack(0)), 1),
                (0x455f20, lambda _: log("off", read(UC_X86_REG_ECX), read(UC_X86_REG_EDX), stack(0)), 1),
                (0x4b9a00, lambda _: log("sound", read(UC_X86_REG_ECX)), 3),
                (0x49c6c0, lambda _: 0, 0), (0x420290, lambda _: 0, 1)):
            machine.hook(address, answer, count)

    def send(self, command, target, level):
        if command != 0x49:
            raise SystemExit(f"another command is sent: {command:#x}")
        self.calls.append(("send", target, level))
        return 1

    def call(self, address, *args, **regs):
        self.machine.call(address, *args, regs=regs, limit=100000)
        if self.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{address:08x} did not return")

    def click(self, address, spot):
        self.machine.mu.mem_write(self.message, bytes(0x40))
        self.machine.mu.mem_write(self.message + 0xc, spot[0].to_bytes(2, "little") + spot[1].to_bytes(2, "little"))
        self.call(address, self.message)
        return self.machine.r32(self.message + 0x18)

    def run(self, case):
        (tab, self.quests, self.lit, self.here, down, up) = case
        machine, self.calls = self.machine, []
        for address, value in ((0x71146c, WIDTH), (0x711470, HEIGHT), (0x7a2858, LEFT), (0x7a285c, -TOP),
                               (0x7bf086, tab), (0x7bf081, 1), (0x7bf07d, OBJECT), (0x7bf06d, 0xffffffff)):
            machine.w32(address, value & 0xffffffff)
        machine.mu.mem_write(0x7bf085, b"\0")
        machine.mu.mem_write(0x7bf06c, b"\0")
        self.call(0x49c7f0)
        handled = self.click(0x49d160, down)
        if ("off", PANEL, 1, 1) not in self.calls:
            self.click(0x49d010, up)
        return machine.r32(0x7bf086), handled, self.calls


def cases(seed, count):
    rng = random.Random(seed)
    for number in range(count):
        opened = rng.randrange(5)
        quests = {ACT_QUEST[act] for act in range(1, opened + 1)}
        if rng.random() < 0.3:                                    # Diablo dead (26), Harrogath not reached (28)
            quests |= {26}
        if rng.random() < 0.1:
            quests = {quest for quest in (7, 15, 23, 26, 28) if rng.random() < 0.5}
        lit = {index for index in range(45) if rng.random() < 0.7}
        tab = rng.randrange(opened + 1)
        here = FIRST_LEVEL[tab] + rng.randrange(ROWS[tab])
        kind = number % 5
        if kind == 0:
            down = (rng.randrange(WIDTH), rng.randrange(HEIGHT))
        elif kind == 1:
            down = (rng.randrange(0, 402), rng.randrange(0, 93))  # the tabs, and the border over and beside them
        elif kind == 2:
            down = (LEFT + rng.randrange(0x10e, 0x138), TOP + rng.randrange(0x180, 0x1a8))
        else:
            down = (LEFT + rng.randrange(14, 300), TOP + rng.randrange(58, 382))
        up = down if rng.random() < 0.6 else (min(max(down[0] + rng.randrange(-40, 40), 0), WIDTH - 1),
                                              min(max(down[1] + rng.randrange(-40, 40), 0), HEIGHT - 1))
        yield tab, frozenset(quests), frozenset(lit), here, down, up


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=4000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(exe)
    clicks = list(cases(args.seed, args.count))
    runs = [rig.run(case) for case in clicks]

    def difference(bug=None):
        for case, got in zip(clicks, runs):
            if got != (want := model(case, bug)):
                return (f"tab {case[0]}, quests {sorted(case[1])}, in level {case[3]}, down {case[4]}, up {case[5]}: "
                        f"game.exe {got}, model {want}")
        return None

    if found := difference():
        raise SystemExit(f"FAIL {found}")
    travels = sum(("sound", ENTER) in run[2] for run in runs)
    print(f"ok: {len(runs)} clicks, {travels} travel, {sum(('off', PANEL, 1, 1) in run[2] for run in runs)} shut it from outside")
    if args.mutation_check:
        for bug in MUTATIONS:
            if not (caught := difference(bug)):
                raise SystemExit(f"FAIL mutation {bug} not caught")
            print(f"caught {bug}: {caught}")


if __name__ == "__main__":
    main()
