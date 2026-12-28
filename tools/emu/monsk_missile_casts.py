# SPDX-License-Identifier: GPL-3.0-or-later
"""The Finger Mages' Spider and Diablo's firestorm wall, run by game.exe's own code: srvdofunc 101
(FUN_005ccfa0), srvdofunc 102 (FUN_005cd1c0) and the wall maker's callback FUN_005cd110.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python monsk_missile_casts.py --mutation-check
    uv run python monsk_missile_casts.py inc 60 1 > ../../tests/diab_wall_wiggle_cases.inc

The skill row's srvmissilea and calc1 are written / answered by the oracle. Hooked, arguments checked: calc
evaluation FUN_00646ca0, the target FUN_00553540 / FUN_0056d2c0, the path's target set FUN_00649ef0, missile
creation FUN_0059fa30 (its argument record read back), and in the callback FUN_0064a300 / FUN_0064a2b0 /
FUN_0064a330 (frames and range), FUN_00648cf0 / FUN_00648e70 / FUN_00649970 (the path's type, steps and
recompute). The unit and path getters and the seed's init FUN_00650e40 are game.exe's own.

Not covered: FUN_0059fa30's making of the missile and its flight, the path type 10 computation (rules'
wiggle_points oracle), the homing (missile do 11).

A wall case is `target_x index frames`; its answer is `frames_after wiggles`.
"""
# gaps-runs: 005ccfa0, 005cd1c0, 005cd110
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import drlg
import emu

SPIDER, WALL_DO, WALL_CALLBACK = 0x5CCFA0, 0x5CD1C0, 0x5CD110
SKILL = 100                                           # any row: its fields are written here
MUTANTS = ("target_offset_absolute", "calc_as_level", "no_target_uses_origin", "no_frame_cap", "always_wiggle", "seed_without_index")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"monsk_missile_casts: {what}")


def run_call(e, addr, *args, **registers):
    """e.call with a cap, checked to have come back."""
    result = e.call(addr, *args, limit=2_000_000, **registers)
    need(e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC, f"{addr:x} did not return")
    return result


class Game:
    """game.exe with its tables loaded, a monster with a path, and the callees hooked."""

    def __init__(self):
        """Write the row and plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        need(e.r32(tables + 0xBA0) > SKILL, "skills not loaded")
        self.row = e.r32(tables + 0xB98) + SKILL * 0x23C
        e.mu.mem_write(self.row + 0x48, (7).to_bytes(2, "little"))
        e.w32(self.row + 0x138, 0x5A5A)
        self.game, self.unit, self.path, self.foe, self.foe_path, self.missile, self.missile_path = (e.alloc(0x200) for _ in range(7))
        self.now = {}

        def regs(e):
            """ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def calc(e):
            """FUN_00646ca0: calc1."""
            need(tuple(e.arg(k) for k in range(4)) == (self.unit, 0x5A5A, SKILL, self.now["level"]), "calc args")
            return self.now["calc"]

        def target(e):
            """FUN_00553540: the unit's target, or none."""
            need((e.arg(0), e.arg(1)) == (self.game, self.unit), "target args")
            return self.foe if self.now["foe"] else 0

        def aim(e):
            """FUN_00649ef0: the path's target point."""
            self.now["aimed"].append(tuple(e.arg(k) for k in range(4)))
            return 0

        def point(e):
            """FUN_0056d2c0: the spot cast at."""
            need(regs(e) == (self.game, self.unit), "spot context")
            if not self.now["spot"]:
                return 0
            e.w32(e.arg(0), self.now["spot"][0])
            e.w32(e.arg(1), self.now["spot"][1])
            return 1

        def create(e):
            """FUN_0059fa30: keep the argument record."""
            ecx, edx = regs(e)
            need(ecx == self.game, "create context")
            words = [e.r32(edx + 4 * k) for k in range(23)]
            self.now["made"].append(tuple(w - (1 << 32) if w & 0x80000000 else w for w in words))
            return 0

        def frames(e):
            """FUN_0064a300: the missile's total frames."""
            need(e.arg(0) == self.missile, "frames missile")
            return self.now["frames"]

        def log(name, nargs):
            """A hook that records (name, stack args)."""
            def run(e):
                """Record the call."""
                self.now["calls"].append((name, *(e.arg(k) for k in range(nargs))))
                return 0
            return run

        e.hook(0x646CA0, calc, 4)
        e.hook(0x553540, target, 2)
        e.hook(0x649EF0, aim, 4)
        e.hook(0x56D2C0, point, 2)
        e.hook(0x59FA30, create, 0)
        e.hook(0x64A300, frames, 1)
        e.hook(0x64A2B0, log("total", 2), 2)
        e.hook(0x64A330, log("range", 2), 2)
        e.hook(0x648CF0, log("type", 2), 2)
        e.hook(0x648E70, log("steps", 2), 2)
        e.hook(0x649970, log("path", 3), 3)

    def place(self, unit, path, x, y, target=(0, 0)):
        """A monster with its path's subtile and target point."""
        e = self.e
        e.mu.mem_write(unit, bytes(0x200))
        e.mu.mem_write(path, bytes(0x200))
        e.w32(unit, 1)
        e.w32(unit + 0x2C, path)
        for offset, value in ((2, x), (6, y), (0x10, target[0]), (0x12, target[1])):
            e.mu.mem_write(path + offset, value.to_bytes(2, "little"))

    def cast(self, addr, level, calc, at, foe=None, path_target=(0, 0), spot=None):
        """One do call: (return, unit flags, the records made, the path aimed)."""
        self.place(self.unit, self.path, *at, path_target)
        if foe:
            self.place(self.foe, self.foe_path, *foe)
        self.now = {"level": level, "calc": calc, "foe": foe, "spot": spot, "aimed": [], "made": []}
        done = run_call(self.e, addr, SKILL, level, ecx=self.game, edx=self.unit)
        return done, self.e.r32(self.unit + 0xC4), self.now["made"], self.now["aimed"]

    def wall(self, case):
        """One callback: (frames after, whether it wiggles)."""
        target_x, index, frames = case
        e = self.e
        e.mu.mem_write(self.missile, bytes(0x200))
        e.w32(self.missile + 0x2C, self.missile_path)
        e.mu.mem_write(self.missile_path + 0x10, target_x.to_bytes(2, "little"))
        self.now = {"frames": frames, "calls": []}
        run_call(e, WALL_CALLBACK, ecx=self.missile, edx=index)
        calls = self.now["calls"]
        capped = [c for c in calls if c[0] in ("total", "range")]
        after = 0x4D if capped else frames
        need(capped == ([("total", self.missile, 0x4D), ("range", self.missile, 0x4D)] if frames > 0x4D else []), f"cap {capped}")
        path = [c for c in calls if c[0] not in ("total", "range")]
        need(path in ([], [("type", self.missile_path, 10), ("steps", self.missile_path, after), ("path", self.missile_path, self.missile, 0)]),
             f"path calls {path}")
        return after, int(bool(path))


def record(record_words):
    """The argument record's used words: flags, owner, origin, target unit, missile, x, y, dx, dy, skill, level, calc."""
    return tuple(record_words[k] for k in (0, 1, 2, 3, 4, 5, 6, 7, 8, 11, 12, 13))


def spider_model(game, case, mutant=None):
    """The reading of FUN_005ccfa0."""
    level, calc, at, foe, path_target = case
    aimed_at = foe if foe else path_target
    origin = at
    if not foe and mutant == "no_target_uses_origin":
        aimed_at = at
    offset = aimed_at if mutant == "target_offset_absolute" else (aimed_at[0] - origin[0], aimed_at[1] - origin[1])
    words = (3, game.unit, game.unit, 0, 7, at[0], at[1], offset[0], offset[1], SKILL, calc if mutant == "calc_as_level" else level, calc)
    path = [(game.path, foe[0], foe[1], 0)] if foe else []
    return 1, 0x40, [words], path


def wall_model(case, mutant=None):
    """The reading of FUN_005cd110: 77 frames at most, seeded {target x + index, 666}, a wiggle on 20+ of 100."""
    target_x, index, frames = case
    after = frames if mutant == "no_frame_cap" else min(frames, 0x4D)
    low = (target_x + (0 if mutant == "seed_without_index" else index)) * 0x6AC690C5 + 666
    return after, int(mutant == "always_wiggle" or (low & 0xFFFFFFFF) % 100 >= 20)


def spider_cases(count, rng):
    """A caster, a target or its path's point, either side of it."""
    for _ in range(count):
        at = (rng.randrange(100, 2000), rng.randrange(100, 2000))
        foe, path_target = ((at[0] + rng.randrange(-40, 40), at[1] + rng.randrange(-40, 40)) for _ in range(2))
        yield rng.choice((1, 3, 20, 27)), rng.choice((0, 5, 40)), at, foe if rng.random() < 0.7 else None, path_target


def wall_cases(count, rng):
    """Target points, indices and frame counts either side of 77."""
    for _ in range(count):
        yield rng.randrange(100, 30000), rng.randrange(0, 24), rng.choice((1, 40, 76, 77, 78, 80, 200))


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    rng = random.Random(3)
    spiders = list(spider_cases(400, rng))
    got_spiders = []
    for level, calc, at, foe, path_target in spiders:
        done, flags, made, aimed = game.cast(SPIDER, level, calc, at, foe, path_target)
        got_spiders.append((done, flags, [record(words) for words in made], aimed))
    wrong = [(c, g, spider_model(game, c)) for c, g in zip(spiders, got_spiders) if g != spider_model(game, c)]
    need(not wrong, f"FingerMageSpider differs from the reading: {wrong[:2]}")
    # The wall's do: calc1 makers, each with its index and the callback; no spot, none and 0.
    for _ in range(200):
        at = (rng.randrange(100, 2000), rng.randrange(100, 2000))
        level, count = rng.choice((1, 3, 20, 27)), rng.choice((0, 1, 6, 9))
        spot = (at[0] + rng.randrange(-30, 30), at[1] + rng.randrange(-30, 30)) if rng.random() < 0.85 else None
        done, flags, made, _ = game.cast(WALL_DO, level, count, at, spot=spot)
        need(done == int(spot is not None) and flags == 0x40, f"wall do answered {done}, {flags:x}")
        need(len(made) == (count if spot else 0), f"wall do made {len(made)}")
        for index, words in enumerate(made):
            want = (0x21, game.unit, 0, 0, 7, at[0], at[1], spot[0], spot[1], 0, level)
            need(tuple(words[k] for k in (0, 1, 2, 3, 4, 5, 6, 7, 8, 11, 12)) == want, f"wall record {words}")
            need(words[21] == WALL_CALLBACK and words[22] == index, f"wall callback {words[21]:x} {words[22]}")
    walls = list(wall_cases(3000, rng))
    got_walls = [game.wall(case) for case in walls]
    wrong = [(c, g, wall_model(c)) for c, g in zip(walls, got_walls) if g != wall_model(c)]
    need(not wrong, f"the wall callback differs from the reading: {wrong[:3]}")
    print(f"ok: {len(spiders)} Spider casts, 200 wall casts, {len(walls)} wall makers")
    for mutant in MUTANTS:
        caught = sum(g != spider_model(game, c, mutant) for g, c in zip(got_spiders, spiders))
        caught += sum(g != wall_model(c, mutant) for g, c in zip(got_walls, walls))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def inc(count, seed):
    """Print the test's fixture: wall makers and what game.exe's callback does with them."""
    game = Game()
    print(f"// game.exe's FUN_005cd110 (tools/emu/monsk_missile_casts.py inc {count} {seed}).")
    print("// { the path's target x, the maker's index, its frames, the frames it keeps, whether it wiggles }")
    print("constexpr WallCase kWallCases[] = {")
    for case in wall_cases(count, random.Random(seed)):
        print(f"    {{ {', '.join(map(str, case + game.wall(case)))} }},")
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
