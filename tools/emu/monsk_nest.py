# SPDX-License-Identifier: GPL-3.0-or-later
"""Nest's start and do (srvstfunc 49 FUN_005cbd10, srvdofunc 91 FUN_005cbe00), run by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python monsk_nest.py --mutation-check
    uv run python monsk_nest.py inc 60 1 > ../../tests/nest_birth_cases.inc

A monster at a random spot, its path aimed at another one (the point a think hands FUN_005dead0), casts Nest.
The start runs with FUN_0056e620 / FUN_0063ea70 on the loaded tables, whose MonStats row has its spawn, spawnx,
spawny and spawnmode overwritten with made-up values; the do then reads what the start stored. Hooked, arguments
checked: the current skill instance FUN_00620250, the room lookups FUN_00620bb0 / FUN_00463740, the spot mark
FUN_0064ea90 and its removal FUN_0064ec10, the state 0x36 set FUN_005544b0, the event drop FUN_00540e60, the
spawn FUN_005b2f20 and the overlay FUN_00621e40.

Not covered: FUN_005b2f20's search for a free spot (tools/emu/monsters.py), the state and the events, the
overlay, and the think that picks a point.

A case line is `x y aim_x aim_y spawnx spawny`; an answer is the spot the young are spawned round.
"""
# gaps-runs: 0x5cbd10, 0x5cbe00
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import drlg
import emu

START, DO = 0x5CBD10, 0x5CBE00
NEST = 167                                              # Skills.txt Nest
CROWNEST = 0xCE                                         # crownest1's MonStats row, overwritten per case
MUTANTS = ("aim_point", "no_spawn_offset", "offset_swapped", "offset_unsigned")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"monsk_nest: {what}")


def run_call(e, addr, *args, **registers):
    """e.call with a cap, checked to have come back."""
    result = e.call(addr, *args, limit=2_000_000, **registers)
    need(e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC, f"{addr:x} did not return")
    return result


class Game:
    """game.exe with its tables loaded, a monster, and the two functions' callees hooked."""

    def __init__(self):
        """Find the row and plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        self.stats = e.r32(tables + 0xA78) + CROWNEST * 0x1A8
        self.row = e.r32(tables + 0xB98) + NEST * 0x23C
        need(e.r32(tables + 0xBA0) > NEST, "skills not loaded")
        self.game, self.unit, self.path, self.node, self.room, self.young = (e.alloc(0x200) for _ in range(6))
        self.now = {}

        def regs(e):
            """ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def node(e):
            """FUN_00620250: the unit's current skill instance."""
            need(e.arg(0) == self.unit, "skill instance unit")
            return self.node

        def room_of(e):
            """FUN_00620bb0: the unit's room."""
            need(e.arg(0) == self.unit, "room unit")
            return self.room

        def room_at(e):
            """FUN_00463740: the room holding a point."""
            ecx, edx = regs(e)
            need(ecx == self.room, "room search from")
            self.now["looked"].append((edx, e.arg(0)))
            return self.room

        def mark(name):
            """FUN_0064ea90 / FUN_0064ec10: the spot's mark set or taken off."""
            def run(e):
                """Keep the room, spot, pattern and bits."""
                need(e.arg(0) == self.room, "mark room")
                self.now[name].append((e.arg(1), e.arg(2), e.arg(3), e.arg(4)))
                return 0
            return run

        def uninterruptable(e):
            """FUN_005544b0: state 0x36 on (the start) or off (the do)."""
            ecx, edx = regs(e)
            need(ecx == self.unit, "state unit")
            self.now["state"].append(edx)
            return 0

        def events(e):
            """FUN_00540e60: the unit's events of a type dropped."""
            need(regs(e) == (self.game, self.unit), "event args")
            self.now["events"].append((e.arg(0), e.arg(1)))
            return 0

        def spawn(e):
            """FUN_005b2f20: the young made."""
            ecx, edx = regs(e)
            need(ecx == self.game and edx == self.room, "spawn context")
            self.now["spawn"] = tuple(e.arg(k) for k in range(6))
            return self.young if self.now["spawned"] else 0

        def overlay(e):
            """FUN_00621e40: the skill's overlay on the young."""
            need((e.arg(0), e.arg(1)) == (self.young, self.now["overlay_id"]), "overlay args")
            self.now["overlay"] += 1
            return 0

        e.hook(0x620250, node, 1)
        e.hook(0x620BB0, room_of, 1)
        e.hook(0x463740, room_at, 1)
        e.hook(0x64EA90, mark("marked"), 5)
        e.hook(0x64EC10, mark("cleared"), 5)
        e.hook(0x5544B0, uninterruptable, 0)
        e.hook(0x540E60, events, 2)
        e.hook(0x5B2F20, spawn, 6)
        e.hook(0x621E40, overlay, 3)

    def answer(self, line, spawned=True, overlay=-1):
        """One start and do on a case line."""
        x, y, aim_x, aim_y, spawn_x, spawn_y = map(int, line.split())
        e = self.e
        young_class, mode = 19, 8
        e.mu.mem_write(self.stats + 0x20, young_class.to_bytes(2, "little") + bytes([spawn_x & 0xFF, spawn_y & 0xFF, mode]))
        e.mu.mem_write(self.row + 0xE6, (overlay & 0xFFFF).to_bytes(2, "little"))
        e.mu.mem_write(self.unit, bytes(0x200))
        e.mu.mem_write(self.node, bytes(0x40))
        e.mu.mem_write(self.young, bytes(0x200))
        e.w32(self.unit, 1)
        e.w32(self.unit + 4, CROWNEST)
        e.w32(self.unit + 0x2C, self.path)
        for offset, value in ((2, x), (6, y), (0x10, aim_x), (0x12, aim_y)):
            e.mu.mem_write(self.path + offset, value.to_bytes(2, "little"))
        self.now = {"looked": [], "marked": [], "cleared": [], "state": [], "events": [], "spawn": None, "overlay": 0, "spawned": spawned, "overlay_id": overlay}
        need(run_call(e, START, NEST, 1, ecx=self.game, edx=self.unit) == 1, f"the start refused: {line}")
        stored = tuple(e.r32(self.node + at) for at in (0x18, 0x1C, 0x20, 0x24))
        spot = (stored[1], stored[2])
        need(stored[0] == young_class and stored[3] == mode, f"class and mode {stored}: {line}")
        need(self.now["marked"] == [(spot[0], spot[1], 1, 0x100)], f"mark {self.now['marked']}: {line}")
        need(self.now["state"] == [1] and self.now["events"] == [(1, 0)], f"start side effects: {line}")
        done = run_call(e, DO, NEST, 1, ecx=self.game, edx=self.unit)
        need(done == int(spawned), f"the do answered {done}: {line}")
        need(self.now["cleared"] == [(spot[0], spot[1], 1, 0x100)], f"unmark {self.now['cleared']}: {line}")
        need(self.now["spawn"] == (spot[0], spot[1], young_class, mode, 1, 0), f"spawn {self.now['spawn']}: {line}")
        need(self.now["state"] == [1, 0] and self.now["events"] == [(1, 0), (1, 0)], f"do side effects: {line}")
        need(e.r32(self.young + 0xC4) == (0x4020000 if spawned else 0), f"young flags: {line}")
        need(self.now["overlay"] == int(spawned and overlay >= 0), f"overlay {self.now['overlay']}: {line}")
        return f"{spot[0]} {spot[1]}"


def model(line, mutant=None):
    """The reading: the monster's own spot plus its row's spawnx / spawny (signed bytes), the aimed point unread."""
    x, y, aim_x, aim_y, spawn_x, spawn_y = map(int, line.split())
    if mutant == "aim_point":
        return f"{aim_x} {aim_y}"
    if mutant == "no_spawn_offset":
        spawn_x = spawn_y = 0
    if mutant == "offset_swapped":
        spawn_x, spawn_y = spawn_y, spawn_x
    if mutant == "offset_unsigned":
        spawn_x, spawn_y = spawn_x & 0xFF, spawn_y & 0xFF
    return f"{x + spawn_x} {y + spawn_y}"


def gen(count, seed):
    """Spots, an aimed point away from them, made-up offsets either side of 0."""
    rng = random.Random(seed)
    for _ in range(count):
        x, y = rng.randrange(200, 2000), rng.randrange(200, 2000)
        aim_x, aim_y = x + rng.choice((-19, -7, 9, 15)), y + rng.choice((-12, -5, 6, 19))
        yield f"{x} {y} {aim_x} {aim_y} {rng.randrange(-6, 7)} {rng.randrange(-6, 7)}"


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    cases = list(gen(600, 3))
    rng = random.Random(9)
    extras = [(rng.random() < 0.85, rng.choice((-1, 3))) for _ in cases]
    got = [game.answer(case, *extra) for case, extra in zip(cases, extras)]
    wrong = [(c, g, model(c)) for c, g in zip(cases, got) if g != model(c)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} Nest casts, {sum(not s for s, _ in extras)} with no young")
    for mutant in MUTANTS:
        caught = sum(g != model(c, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def inc(count, seed):
    """Print the test's fixture: casts and the spot game.exe spawns round."""
    game = Game()
    print(f"// game.exe's FUN_005cbd10 / FUN_005cbe00 (tools/emu/monsk_nest.py inc {count} {seed}).")
    print("// { monster x, y, the point its think aimed at, spawnx, spawny, the spot the young are spawned round }")
    print("constexpr NestCase kNestCases[] = {")
    for case in gen(count, seed):
        values = case.split() + game.answer(case).split()
        print(f"    {{ {', '.join(values)} }},")
    print("};")


def main():
    """Run the command line's verb (the module docstring lists them)."""
    args = sys.argv[1:]
    if args == ["--mutation-check"]:
        mutation_check()
    elif len(args) == 3 and args[0] == "inc":
        inc(int(args[1]), int(args[2]))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
