# SPDX-License-Identifier: GPL-3.0-or-later
"""What a finisher's charges add to its hit record (FUN_005d3ac0 / FUN_005d3ba0), by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python charge_damage.py --mutation-check
    uv run python charge_damage.py inc 80 1 > ../../tests/charge_damage_cases.inc

FUN_005d3ac0 (before the weapon's roll: prgdam 1, FUN_005d3680) and FUN_005d3ba0
(after it: prgdam 2, FUN_005d3790; 4, FUN_005d3970) walk the progressive states on
1.14d's tables. FUN_004e6ca0, FUN_004e6c70, FUN_0056e0c0 (with the unit's seed),
FUN_00483360 and FUN_0056c8e0 run for real. Hooked, with their arguments checked:
the states and their stats (FUN_00639df0, FUN_006256b0, FUN_00625d00), the current
skill level (FUN_006439f0 / FUN_006442a0), the calc FUN_00646ca0 (the case's value
for the row's calc1), the element's minimum, maximum and length (FUN_00644d50,
FUN_00644e40, FUN_00644f20: the case's) and the overlay's target (FUN_00554010,
FUN_00553540).

Not covered: prgdam 3 (FUN_005d3880, no 1.14d row), the calcs' and element's own
values, the overlay, and what the record does once built.

A case line is `hit phys state:count:stored:current:calc:lo:hi:len...`; an answer is
`ed life mana freeze converted draws skill:level...` (the element rolls in call order).
"""
# gaps-runs: 0x5d3ac0 0x5d3ba0 0x5d3680 0x5d3790 0x5d3970 0x56e0c0
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import drlg

BEFORE, AFTER = 0x5D3AC0, 0x5D3BA0
STAT_SKILL, STAT_LEVEL = 0x15E, 0x15F
SEED = (0x12345678, 0x29A)
MULTIPLIER = 0x6AC690C5
MUTANTS = ("no_count", "cobra_no_double", "cobra_mana_at_one", "freeze_at_two", "conv_uncapped", "stored_level", "ignore_hit")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"charge_damage: {what}")


def signed(value, bits=16):
    """A field as the game reads it."""
    return value - (1 << bits) if value >= 1 << (bits - 1) else value


class Game:
    """game.exe with its tables loaded, a unit, a hit record and the hooks."""

    def __init__(self):
        """Read the charge-up rows and plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        order = e.r32(tables + 0x16C)
        self.states = [e.r16(order + 2 * at) for at in range(e.r16(tables + 0x170))]
        rows, count = e.r32(tables + 0xB98), e.r32(tables + 0xBA0)
        self.rows = {}   # state -> {skill, stat, prgdam, par0, par1, par5, etype, calc}
        for skill in range(count):
            row = rows + skill * 0x23C
            state = signed(e.r16(row + 0x80))
            if state in self.states and e.r32(row + 4) & 4:
                self.rows[state] = {"skill": skill, "stat": signed(e.r16(row + 0x54)), "prgdam": e.read(row + 0x44, 1)[0],
                                    "par0": e.r32(row + 0x148), "par1": e.r32(row + 0x14C), "par5": e.r32(row + 0x158),
                                    "etype": e.read(row + 0x1DC, 1)[0], "calc": e.r32(row + 0x138)}
        need(len(self.rows) == len(self.states) == 6, f"six charge-up states: {self.states}")
        # prgdam 3's arm (FUN_005d3880) is never taken: no row of the table holds 3 in that byte (+0x44).
        third = [skill for skill in range(count) if e.read(rows + skill * 0x23C + 0x44, 1)[0] == 3]
        need(not third, f"rows with prgdam 3: {third}")
        self.unit, self.record = e.alloc(0x200), e.alloc(0x80)
        self.now = {}

        def by_skill(skill):
            """The case's charge for that skill."""
            state = next(s for s, row in self.rows.items() if row["skill"] == skill)
            return self.now["held"][state]

        def has(e):
            """FUN_00639df0: the unit has the state."""
            need(e.arg(0) == self.unit and e.arg(1) in self.states, "state test args")
            return int(e.arg(1) in self.now["held"])

        def list_of(e):
            """FUN_006256b0: the state's stat list, standing for the state."""
            need(e.arg(0) == self.unit, "list args")
            return 0x10000 + e.arg(1) if e.arg(1) in self.now["held"] else 0

        def stat(e):
            """FUN_00625d00: the list's skill, level or count."""
            state = e.arg(0) - 0x10000
            need(e.arg(2) == 0 and state in self.now["held"], "stat args")
            charge, row = self.now["held"][state], self.rows[state]
            if e.arg(1) == STAT_SKILL:
                return row["skill"]
            if e.arg(1) == STAT_LEVEL:
                return charge["stored"]
            need(e.arg(1) == row["stat"], f"stat {e.arg(1)} of state {state}")
            return charge["count"]

        def node(e):
            """FUN_006439f0: the unit's node for the skill, standing for the skill."""
            need(e.mu.reg_read(UC_X86_REG_ECX) == self.unit, "node unit")
            return 0x20000 + e.mu.reg_read(UC_X86_REG_EDX)

        def level(e):
            """FUN_006442a0: the unit's current level in it."""
            need(e.arg(0) == self.unit and e.arg(2) == 1, "level args")
            return by_skill(e.arg(1) - 0x20000)["current"]

        def calc(e):
            """FUN_00646ca0: the row's calc1."""
            skill, lvl = e.arg(2), e.arg(3)
            charge = by_skill(skill)
            row = next(row for row in self.rows.values() if row["skill"] == skill)
            need((e.arg(0), e.arg(1), lvl) == (self.unit, row["calc"], charge["level"]), f"calc args {skill} {lvl}")
            return charge["calc"] & 0xFFFFFFFF

        def element(key):
            """FUN_00644d50 / FUN_00644e40 / FUN_00644f20: the element's minimum, maximum, length."""
            def run(e):
                """The case's value, the arguments checked."""
                skill, lvl = e.arg(1), e.arg(2)
                need((e.arg(0), lvl, e.arg(3)) == (self.unit, by_skill(skill)["level"], 1), f"element args {skill} {lvl}")
                if key == "lo":
                    self.now["rolls"].append(f"{skill}:{lvl}")
                return by_skill(skill)[key]
            return run

        e.hook(0x639DF0, has, 2)
        e.hook(0x6256B0, list_of, 2)
        e.hook(0x625D00, stat, 3)
        e.hook(0x6439F0, node, 0)
        e.hook(0x6442A0, level, 3)
        e.hook(0x646CA0, calc, 4)
        e.hook(0x644D50, element("lo"), 4)
        e.hook(0x644E40, element("hi"), 4)
        e.hook(0x644F20, element("len"), 4)
        e.hook(0x554010, lambda e: 0, 0)
        e.hook(0x553540, lambda e: 0, 2)

    def answer(self, line):
        """Both walks on one record, as Attack's do calls them round the weapon's roll."""
        hit, phys, *entries = line.split()
        held = {}
        for text in entries:
            state, count, stored, current, calc, lo, hi, length = map(int, text.split(":"))
            held[state] = {"count": count, "stored": stored, "current": current, "level": max(stored, current),
                           "calc": calc, "lo": lo, "hi": hi, "len": length}
        self.now = {"held": held, "rolls": []}
        e, record = self.e, self.record
        e.mu.mem_write(record, bytes(0x80))
        e.w32(record + 4, int(hit))
        e.w32(record + 8, int(phys))
        e.w32(self.unit + 0x20, SEED[0])
        e.w32(self.unit + 0x24, SEED[1])
        e.call(BEFORE, ecx=self.unit, edx=record)
        e.call(AFTER, ecx=self.unit, edx=record)
        low, high, draws = SEED[0], SEED[1], 0
        while (low, high) != (e.r32(self.unit + 0x20), e.r32(self.unit + 0x24)):
            product = low * MULTIPLIER + high
            low, high, draws = product & 0xFFFFFFFF, product >> 32, draws + 1
            need(draws <= 8, "seed")
        converted = int(phys) - e.r32(record + 8)
        need(e.r32(record + 0x10) == 0 or any(self.rows[s]["etype"] == 1 for s in held), "fire field")
        need(draws == sum(held[s]["hi"] > held[s]["lo"] for s, r in self.rows.items() if f"{r['skill']}:{held.get(s, {}).get('level')}" in self.now["rolls"]),
             f"a draw per rolled range: {draws} {line}")
        out = [signed(e.r32(record + at), 32) for at in (0xC, 0x38, 0x3C, 0x34)] + [converted, draws]
        return " ".join(map(str, out + self.now["rolls"]))


def model(line, rows, states, mutant=None):
    """The reading: what each prgdam adds at the higher level and the count."""
    hit, phys, *entries = line.split()
    phys = int(phys)
    ed = life = mana = freeze = converted = draws = 0
    rolls = []
    held = sorted((tuple(map(int, t.split(":"))) for t in entries), key=lambda c: states.index(c[0]))
    if int(hit) or mutant == "ignore_hit":
        for kind_pass in ((1,), (2, 4)):
            for state, count, stored, current, calc, lo, hi, length in held:
                row = rows[state]
                lvl = stored if mutant == "stored_level" else max(stored, current)
                if row["prgdam"] not in kind_pass or lvl <= 0:
                    continue
                if row["prgdam"] == 1:
                    ed += calc * (1 if mutant == "no_count" else count)
                elif row["prgdam"] == 2:
                    steal = row["par0"] + row["par1"] * (lvl - 1)
                    if count == 3 and mutant != "cobra_no_double":
                        steal *= 2
                    life += steal
                    if count >= (1 if mutant == "cobra_mana_at_one" else 2):
                        mana += steal
                else:
                    rolls.append(f"{row['skill']}:{lvl}")
                    draws += hi > lo
                    if row["etype"] == 4 and count >= (2 if mutant == "freeze_at_two" else 3) and row["par5"]:
                        freeze += length // row["par5"]
                    if calc > 0:
                        pct = calc if mutant == "conv_uncapped" else min(calc, 100)
                        moved = (phys - converted) * pct // 100
                        converted += moved if mutant == "conv_uncapped" else min(moved, phys - converted)
    return " ".join(map(str, [ed, life, mana, freeze, converted, draws] + rolls))


def gen(rows, states, count, seed):
    """Charges in any order: counts 1 to 3, levels from none to over 20, calcs under 0 and over 100 %."""
    rng = random.Random(seed)
    for _ in range(count):
        entries = []
        for s in rng.sample(states, rng.randrange(1, 7)):
            calc = 0 if rows[s]["calc"] == 0xFFFFFFFF else rng.choice((-5, 0, 3, 60, 75, 101, 300))
            lo = rng.randrange(0, 500)
            entries.append(f"{s}:{rng.randrange(1, 4)}:{rng.choice((0, 1, 20, 25))}:{rng.choice((0, 1, 20, 25))}:{calc}:"
                           f"{lo}:{lo + rng.choice((0, 1, 900))}:{rng.randrange(0, 400)}")
        yield " ".join([str(int(rng.random() < 0.9)), str(rng.choice((0, 1, 255, 2560, 100000)))] + entries)


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    cases = list(gen(game.rows, game.states, 2000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c, game.rows, game.states)) for c, g in zip(cases, got) if g != model(c, game.rows, game.states)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} charged records; no Skills.txt row has prgdam 3 (FUN_005d3880)")
    for mutant in MUTANTS:
        caught = sum(g != model(c, game.rows, game.states, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def inc(count, seed):
    """Print the test's fixture: the tables' charge-up rows, then hit cases and what game.exe put in the record."""
    game = Game()
    print(f"// game.exe's FUN_005d3ac0 / FUN_005d3ba0 on 1.14d's tables (tools/emu/charge_damage.py inc {count} {seed}).")
    print("// The charge-up rows: { state, skill, prgdam, par1, par2, par5, EType }.")
    print("constexpr DamageRow kDamageRows[] = {")
    for state in game.states:
        r = game.rows[state]
        print(f"    {{ {state}, {r['skill']}, {r['prgdam']}, {r['par0']}, {r['par1']}, {r['par5']}, {r['etype']} }},")
    print("};")
    print('// { "state:count:stored:current:calc:lo:hi:len...", "ed life mana freeze converted", physical }')
    print("constexpr DamageCase kDamageCases[] = {")
    for case in [c for c in gen(game.rows, game.states, count * 2, seed) if c.startswith("1 ")][:count]:
        _hit, phys, *entries = case.split()
        answer = " ".join(game.answer(case).split()[:5])
        print(f'    {{ "{" ".join(entries)}", "{answer}", {phys} }},')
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
