# SPDX-License-Identifier: GPL-3.0-or-later
"""A kick's physical damage (FUN_005d54b0) and Dragon Talon's start (FUN_005d5970), by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python kick_damage.py --mutation-check
    uv run python kick_damage.py inc > ../../tests/kick_damage_cases.inc

FUN_005d54b0 on a record carrying the ED, its unit with no inventory: the
range is the skill's own physical plus the kick's, the roll a draw on the
unit's seed below maximum minus minimum (none when that isn't above 0).
Hooked: the charges' first pass FUN_005d3ac0, the skill's physical
FUN_00647bc0 / FUN_00647d00, the kick's points and percent FUN_00646280 and the
element roll FUN_0056e0c0. FUN_005d5970 on row 255: hooked are the skill's
node FUN_00620250, the target FUN_00553540, the reach FUN_00622c40, the calc
FUN_00646ca0, the node's count FUN_00644560 and the kick FUN_005d5880
(tools/emu/talon_kick.py runs it).

Not covered: the weapon's share and the charges' second pass (a unit with an
inventory; FUN_005d3ba0 is tools/emu/charge_damage.py), what FUN_00646280 sums.

A damage case is `ed skill_lo skill_hi kick_lo kick_hi kick_pct seed` (the
skill's in 256ths, the kick's in points), its answer `damage seed_low
seed_high`. A start case is `level target reach kicks`, its answer the node
count written (none: -2) and whether the kick is the last (-1: no kick).
"""
# gaps-runs: 0x5d54b0 0x5d5970
import random
import sys

import drlg

DAMAGE, START, TALON = 0x5D54B0, 0x5D5970, 255
M32 = 0xFFFFFFFF
MULTIPLIER = 0x6AC690C5
MUTANTS = ("inclusive_maximum", "ed_on_skill_dropped", "kick_pct_without_ed", "one_product", "always_draws")
START_MUTANTS = ("count_as_calc", "last_off_by_one", "out_of_reach_clears")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"kick_damage: {what}")


def over(value, percent):
    """value x percent / 100, C division."""
    product = value * percent
    return -(-product // 100) if product < 0 else product // 100


class Game:
    """game.exe with its tables loaded, a unit and the hooks."""

    def __init__(self):
        """Plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        self.calc = e.r32(e.r32(tables + 0xB98) + TALON * 0x23C + 0x138)
        self.game, self.unit, self.target, self.record = (e.alloc(0x200) for _ in range(4))
        self.now = {}

        def phys(key):
            """FUN_00647bc0 / FUN_00647d00: the skill's own end, in 256ths."""
            def run(e):
                """The case's end."""
                need((e.arg(0), e.arg(1), e.arg(3)) == (self.unit, TALON, 0), "phys args")
                return self.now[key]
            return run

        def kick(e):
            """FUN_00646280: the kick's points and percent, added."""
            need(e.arg(0) == self.unit, "kick unit")
            for k, key in ((1, "kick_lo"), (2, "kick_hi"), (3, "kick_pct")):
                e.w32(e.arg(k), (e.r32(e.arg(k)) + self.now[key]) & M32)
            return 0

        def count(e):
            """FUN_00644560: the node's kicks left."""
            need(e.arg(0) == 0x20000, "node")
            value = e.arg(1)
            self.now["count"] = value - (1 << 32) if value >> 31 else value
            return 0

        def calc(e):
            """FUN_00646ca0: calc1."""
            need((e.arg(0), e.arg(1), e.arg(2), e.arg(3)) == (self.unit, self.calc, TALON, self.now["level"]), "calc args")
            return self.now["kicks"]

        def first(e):
            """FUN_005d5880."""
            need((e.arg(0), e.arg(1), e.arg(3)) == (self.game, self.target, self.now["level"]), "kick args")
            self.now["last"] = e.arg(4)
            return 0

        e.hook(0x5D3AC0, lambda e: 0, 0)
        e.hook(0x647BC0, phys("skill_lo"), 4)
        e.hook(0x647D00, phys("skill_hi"), 4)
        e.hook(0x646280, kick, 4)
        e.hook(0x56E0C0, lambda e: 0, 2)
        e.hook(0x620250, lambda e: 0x20000, 1)
        e.hook(0x553540, lambda e: self.target if self.now["target"] else 0, 2)
        e.hook(0x622C40, lambda e: self.now["reach"], 3)
        e.hook(0x644560, count, 2)
        e.hook(0x646CA0, calc, 4)
        e.hook(0x5D5880, first, 5)

    def damage(self, line):
        """One FUN_005d54b0 on a case line."""
        ed, skill_lo, skill_hi, kick_lo, kick_hi, kick_pct, seed = map(int, line.split())
        e = self.e
        self.now = {"skill_lo": skill_lo, "skill_hi": skill_hi, "kick_lo": kick_lo, "kick_hi": kick_hi, "kick_pct": kick_pct}
        e.mu.mem_write(self.record, bytes(0x70))
        e.w32(self.record + 0xC, ed)
        e.w32(self.unit + 0x20, seed)
        e.w32(self.unit + 0x24, 0x29A)
        e.w32(self.unit + 0x60, 0)
        e.call(DAMAGE, self.game, self.record, self.target, TALON, 1, regs={"ebx": self.unit})
        return f"{e.r32(self.record + 8)} {e.r32(self.unit + 0x20)} {e.r32(self.unit + 0x24)}"

    def start(self, line):
        """One FUN_005d5970 on a case line."""
        level, target, reach, kicks = map(int, line.split())
        self.now = {"level": level, "target": target, "reach": reach, "kicks": kicks, "count": -2, "last": -1}
        self.e.call(START, TALON, level, ecx=self.game, edx=self.unit)
        return f"{self.now['count']} {self.now['last']}"


def damage_model(line, mutant=None):
    """The reading: ED on the skill's ends, ED plus the kick's percent on its points, one draw between."""
    ed, skill_lo, skill_hi, kick_lo, kick_hi, kick_pct, seed = map(int, line.split())
    percent = kick_pct + (0 if mutant == "kick_pct_without_ed" else ed)

    def end(skill, points):
        """One end of the range."""
        scaled = points * 256
        skill_part = skill + (0 if mutant == "ed_on_skill_dropped" else over(skill, ed))
        if mutant == "one_product":
            return skill_part + over(scaled, 100 + percent)
        return skill_part + scaled + over(scaled, percent)

    low, high = end(skill_lo, kick_lo), end(skill_hi, kick_hi)
    span = high - low + (1 if mutant == "inclusive_maximum" else 0)
    state = (seed, 0x29A)
    roll = 0
    if span > 0 or mutant == "always_draws":
        product = state[0] * MULTIPLIER + state[1]
        state = (product & M32, product >> 32)
        if span > 0:
            roll = state[0] & (span - 1) if span & (span - 1) == 0 else state[0] % span
    return f"{low + roll} {state[0]} {state[1]}"


def start_model(line, mutant=None):
    """The reading: no target clears the node's count; out of reach nothing; else calc1 - 1 and the first kick."""
    level, target, reach, kicks = map(int, line.split())
    if not target:
        return "0 -1"
    if not reach:
        return "0 -1" if mutant == "out_of_reach_clears" else "-2 -1"
    left = kicks - (0 if mutant == "count_as_calc" else 1)
    return f"{left} {int(left == (1 if mutant == 'last_off_by_one' else 0))}"


def damage_cases(count, seed):
    """Ranges empty, a power of two and not; percents below 0 (the game's floor is -90) and large."""
    rng = random.Random(seed)
    for _ in range(count):
        skill_lo = rng.choice((0, 256, 512, 1000, 25600))
        kick_lo = rng.choice((0, 3, 10, 63, 500))
        yield " ".join(map(str, [rng.choice((0, 30, 125, 505)), skill_lo, skill_lo + rng.choice((0, 0, 512, 4096, 777)),
                                 kick_lo, kick_lo + rng.choice((0, 0, 1, 8, 16, 37)), rng.choice((-90, -37, -1, 0, 45, 200)),
                                 rng.getrandbits(32)]))


def start_cases(count, seed):
    """No target, out of reach, and calc1 from 1."""
    rng = random.Random(seed)
    for _ in range(count):
        yield " ".join(map(str, [rng.choice((1, 6, 20)), int(rng.random() < 0.8), int(rng.random() < 0.8), rng.choice((1, 2, 3, 7))]))


def inc():
    """The C++ tests' frozen answers."""
    game = Game()
    print("// Stock game.exe 1.14d's FUN_005d54b0 and FUN_005d5970 (tools/emu/kick_damage.py inc): a case line")
    print("// and its answer (the module docstring gives both).")
    print("constexpr KickCase kDamageCases[] = {")
    for line in damage_cases(300, 5):
        print(f'    {{ "{line}", "{game.damage(line)}" }},')
    print("};")
    print("constexpr KickCase kStartCases[] = {")
    for line in sorted(set(start_cases(200, 5))):
        print(f'    {{ "{line}", "{game.start(line)}" }},')
    print("};")


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    for run, reading, cases, mutants, what in (
            (game.damage, damage_model, list(damage_cases(3000, 3)), MUTANTS, "kick rolls"),
            (game.start, start_model, list(start_cases(1000, 3)), START_MUTANTS, "Dragon Talon starts")):
        got = [run(case) for case in cases]
        wrong = [(c, g, reading(c)) for c, g in zip(cases, got) if g != reading(c)]
        need(not wrong, f"{len(wrong)} differ from the reading: {wrong[:3]}")
        print(f"ok: {len(cases)} {what}")
        for mutant in mutants:
            caught = sum(g != reading(c, mutant) for g, c in zip(got, cases))
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")


def main():
    """Run the command line's verb (the module docstring lists them)."""
    if sys.argv[1:] == ["--mutation-check"]:
        mutation_check()
    elif sys.argv[1:] == ["inc"]:
        inc()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
