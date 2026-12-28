# SPDX-License-Identifier: GPL-3.0-or-later
"""Leap Attack's landing by its target, by game.exe's own FUN_00645ca0.

    export D2_MPQ_DIR=/path/to/d2
    uv run python leap_attack_spot.py gen 20000 1 > cases.txt
    uv run python leap_attack_spot.py game cases.txt > g.txt
    ../../build/tests/test_leap_attack_landing --cases cases.txt | diff g.txt -
    uv run python leap_attack_spot.py inc 300 1 > ../../tests/leap_attack_cases.inc   # the test's fixture
    uv run python leap_attack_spot.py --mutation-check

FUN_00645ca0 runs for real with its wrappers FUN_00645910 (the clear line) and
FUN_00645c60 (a room there, not a town), its distance FUN_006417f0 and the
path getters. Hooked, each answering from the case: FUN_00622c40 (melee reach),
FUN_00620bb0 (the room), FUN_00649180 / FUN_00620510 (the collision size and
pattern), FUN_0064d910 (the spot blocked), FUN_0064e7b0 (the free spot),
FUN_0064e260 (the line), FUN_00463740 (the room at the spot), FUN_0061ab00
(town). Every hook's arguments are checked (the mask 0x1c09 of the spot tests,
0x804 of the line).

A case line is `seq cx cy tx ty blocked found sx sy clear` and an answer
`seq b=X,Y f=X,Y l=X,Y r=X,Y`: the point asked whether blocked, the point the
free spot was sought from, the line's end, the landing (`-` for a call or a
landing that didn't happen). That is what rules::leap_attack_landing does; the
gates its callers hold (a target already in melee reach, no room at the spot, a
town) are checked here against game.exe alone, as are the kinds of unit and a
target-less call (the path's point, FUN_00648a00 / FUN_00648a10).
"""
import random
import sys

import emu

LANDING = 0x645CA0
MUTANTS = ("spot_off_x", "spot_off_y", "spot_from_landing", "line_from_target")


def gen(count, seed):
    """Caster and target subtiles (near, far, the same, on an axis) with the three answers."""
    rng = random.Random(seed)
    for seq in range(count):
        cx, cy = rng.randrange(100, 30000), rng.randrange(100, 30000)
        reach = rng.choice((0, 1, 2, 3, 8, 20, 40, 90))
        dx, dy = rng.randint(-reach, reach), rng.randint(-reach, reach)
        if rng.random() < 0.15: dx = 0
        if rng.random() < 0.15: dy = 0
        tx, ty = cx + dx, cy + dy
        sx, sy = tx + rng.randint(-3, 3), ty + rng.randint(-3, 3)
        yield f"{seq} {cx} {cy} {tx} {ty} {int(rng.random() < 0.4)} {int(rng.random() < 0.8)} {sx} {sy} {int(rng.random() < 0.75)}"


def signed(value):
    """A 32-bit value as a signed int."""
    return value - (1 << 32) if value & 0x80000000 else value


class Game:
    """game.exe with a caster, a target and the hooked world."""

    def __init__(self, exe=None):
        """game.exe with the planted world and its hooks."""
        e = self.e = emu.Emu(exe=exe)
        self.caster, self.target = e.alloc(0x100), e.alloc(0x100)
        self.paths = {self.caster: e.alloc(0x200), self.target: e.alloc(0x200)}
        for unit, path in self.paths.items():
            e.w32(unit + 0x2C, path)
        self.room, self.land_room, self.out = e.alloc(0x10), e.alloc(0x10), e.alloc(0x10)
        self.now, self.calls = {}, {}

        def only(cond, what):
            """Stop the run on a call the reading doesn't expect."""
            if not cond:
                raise SystemExit(f"leap_attack_spot: unexpected {what}")

        def reach(e):
            """FUN_00622c40: the case's melee reach."""
            only((e.arg(0), e.arg(1), e.arg(2)) == (self.caster, self.target, 0), "FUN_00622c40 args")
            return self.now["reach"]

        def room(e):
            """FUN_00620bb0: the unit's room."""
            only(e.arg(0) == self.caster, "FUN_00620bb0 unit")
            return self.room

        def size(e):
            """FUN_00620510: the unit's collision size."""
            only(e.arg(0) == self.caster, "size of another unit")
            return 2

        def pattern(e):
            """FUN_00649180: the unit's pattern."""
            only(e.arg(0) == self.caster, "pattern of another unit")
            return 1

        def blocked(e):
            """FUN_0064d910: record the spot asked, answer the case."""
            only((e.arg(0), e.arg(3), e.arg(4)) == (self.room, 1, 0x1C09), "FUN_0064d910 args")
            only("b" not in self.calls, "a second blocked test")
            self.calls["b"] = (signed(e.arg(1)), signed(e.arg(2)))
            return self.now["blocked"]

        def free(e):
            """FUN_0064e7b0: record the point, write the case's free spot."""
            only((e.arg(0), e.arg(2), e.arg(3), e.arg(4)) == (self.room, 2, 0x1C09, 0), "FUN_0064e7b0 args")
            point = e.arg(1)
            self.calls["f"] = (e.s32(point), e.s32(point + 4))
            if not self.now["found"]:
                return 0
            e.w32(point, self.now["sx"] & 0xFFFFFFFF)
            e.w32(point + 4, self.now["sy"] & 0xFFFFFFFF)
            return self.room

        def line(e):
            """FUN_0064e260: record the line's end, nonzero when blocked."""
            only(e.arg(3) == 0x804 and e.arg(0) == self.room, "FUN_0064e260 room or mask")
            only((e.s32(e.arg(1)), e.s32(e.arg(1) + 4)) == (self.now["cx"], self.now["cy"]) or self.now["mutant"] == "line_from_target",
                 "a line not from the caster")
            self.calls["l"] = (e.s32(e.arg(2)), e.s32(e.arg(2) + 4))
            return 0 if self.now["clear"] else 1

        def room_at(e):
            """FUN_00463740: the room at the spot."""
            self.calls["at"] = (signed(e.mu.reg_read(emu.UC_X86_REG_EDX)), signed(e.arg(0)))
            only(e.mu.reg_read(emu.UC_X86_REG_ECX) == self.room, "FUN_00463740 room")
            return self.land_room if self.now["there"] else 0

        def town(e):
            """FUN_0061ab00: whether its level is a town."""
            only(e.arg(0) == self.land_room, "FUN_0061ab00 on another room")
            return self.now["town"]

        e.hook(0x622C40, reach, 3)
        e.hook(0x620BB0, room, 1)
        e.hook(0x649180, pattern, 1)
        e.hook(0x620510, size, 1)
        e.hook(0x64D910, blocked, 5)
        e.hook(0x64E7B0, free, 5)
        e.hook(0x64E260, line, 4)
        e.hook(0x463740, room_at, 1)
        e.hook(0x61AB00, town, 1)

    def place(self, unit, kind, x, y):
        """A unit of `kind` at subtile (x, y): a static unit's path dwords, else a dynamic path's words."""
        e, path = self.e, self.paths[unit]
        e.mu.mem_write(path, bytes(0x200))
        e.w32(unit, kind)
        if kind in (2, 4, 5):
            e.w32(path + 0xC, x)
            e.w32(path + 0x10, y)
        else:
            e.mu.mem_write(path + 2, x.to_bytes(2, "little"))
            e.mu.mem_write(path + 6, y.to_bytes(2, "little"))

    def run(self, **now):
        """One call; returns (FUN_00645ca0's answer, the landing it wrote or None, the calls)."""
        self.now, self.calls = now, {}
        e = self.e
        self.place(self.caster, now["caster_kind"], now["cx"], now["cy"])
        target = self.target
        if now["target_kind"] is None:                      # no target: the caster's path point
            target = 0
            path = self.paths[self.caster]
            self.path_point(path, now["tx"], now["ty"])
        else:
            self.place(self.target, now["target_kind"], now["tx"], now["ty"])
        e.w32(self.out, 0xDEADBEEF)
        e.w32(self.out + 4, 0xDEADBEEF)
        took = e.call(LANDING, self.caster, target, self.out, self.out + 4) & 0xFFFFFFFF
        landed = (e.s32(self.out), e.s32(self.out + 4)) if took else None
        return took, landed, self.calls

    def path_point(self, path, x, y):
        """The point FUN_00648a00 / FUN_00648a10 read: path +0x10 and +0x12, checked against the getters."""
        e = self.e
        e.mu.mem_write(path + 0x10, x.to_bytes(2, "little") + y.to_bytes(2, "little"))
        if (e.call(0x648A00, path) & 0xFFFF, e.call(0x648A10, path) & 0xFFFF) != (x, y):
            raise SystemExit("leap_attack_spot: the path point isn't at +0x10 / +0x12")


def word(value):
    """A point as `x,y`, `-` for none."""
    return "-" if value is None else f"{value[0]},{value[1]}"


def answers(lines, exe=None, mutant=None):
    """game.exe's answer to each case line, with the callers' gates checked beside it."""
    game = Game(exe)
    for text in lines:
        seq, cx, cy, tx, ty, blocked, found, sx, sy, clear = map(int, text.split())
        rng = random.Random(seq)
        base = dict(cx=cx, cy=cy, tx=tx, ty=ty, blocked=blocked, found=found, sx=sx, sy=sy, clear=clear, mutant=mutant,
                    caster_kind=rng.choice((0, 1)), target_kind=rng.choice((0, 1, 1, 2, 4, 5, None)),
                    reach=0, there=1, town=0)
        took, landed, calls = game.run(**base)
        if took and landed != calls["at"]:
            raise SystemExit(f"leap_attack_spot: case {seq}: the room test asked {calls['at']}, landed {landed}")
        # the gates: a unit target in reach, no room at the spot, a town
        if base["target_kind"] is not None and game.run(**{**base, "reach": 1})[::2] != (0, {}):
            raise SystemExit(f"leap_attack_spot: case {seq}: a target in reach still asked for a landing")
        for gate in ({"there": 0}, {"town": 1}):
            if game.run(**{**base, **gate})[0]:
                raise SystemExit(f"leap_attack_spot: case {seq}: landed with {gate}")
        want_b, want_f = calls.get("b"), calls.get("f")
        if mutant == "spot_off_x" and want_b:
            want_b = (want_b[0] - 1, want_b[1])
        if mutant == "spot_off_y" and want_b:
            want_b = (want_b[0], want_b[1] + 1)
        if mutant == "spot_from_landing" and want_f:
            want_f = want_b
        if mutant == "line_from_target" and calls.get("l"):
            calls["l"] = (tx, ty + 1)
        yield f"{seq} b={word(want_b)} f={word(want_f)} l={word(calls.get('l'))} r={word(landed)}"


def model(case):
    """The reading, line for line, as a second witness for the mutation check."""
    seq, cx, cy, tx, ty, blocked, found, sx, sy, clear = map(int, case.split())
    dx, dy = abs(tx - cx), abs(ty - cy)
    span = (dy + dx * 2) // 2 if dy < dx else (dx + dy * 2) // 2
    if not span:
        return f"{seq} b=- f=- l=- r=-"
    spot = (int((tx - cx) * 2 / span) + tx, int((ty - cy) * 2 / span) + ty)
    asked, sought = spot, None
    if blocked:
        sought, spot = (tx, ty), (sx, sy) if found else None
    line = spot
    return f"{seq} b={word(asked)} f={word(sought)} l={word(line)} r={word(spot if clear else None)}"


def mutation_check(exe=None):
    """A baseline run against the reading, then each mutant must be caught."""
    cases = list(gen(400, 3))
    got = list(answers(cases, exe))
    if got != [model(case) for case in cases]:
        raise SystemExit("leap_attack_spot: game.exe differs from the reading")
    print("ok: 400 FUN_00645ca0 cases")
    for mutant in MUTANTS:
        wrong = sum(mutated != model(case) for mutated, case in zip(answers(cases, exe, mutant), cases))
        if not wrong:
            raise SystemExit(f"leap_attack_spot: mutant {mutant} was not caught")
        print(f"caught: {mutant}: {wrong} cases")


def inc(count, seed, exe=None):
    """Print the test's fixture: game.exe's answers to gen's cases."""
    cases = list(gen(count, seed))
    print(f"// game.exe's FUN_00645ca0 (tools/emu/leap_attack_spot.py inc {count} {seed}): a case line, then its answer.")
    for case, answer in zip(cases, answers(cases, exe)):
        print(f'    {{ "{case}", "{answer}" }},')


def main():
    """Run the command line's verb (the module docstring lists them)."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args == ["--mutation-check"]:
        mutation_check(exe)
    elif len(args) == 3 and args[0] == "gen":
        print("\n".join(gen(int(args[1]), int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        with open(args[1], encoding="ascii") as file:
            for line in answers(file, exe):
                print(line)
    elif len(args) == 3 and args[0] == "inc":
        inc(int(args[1]), int(args[2]), exe)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
