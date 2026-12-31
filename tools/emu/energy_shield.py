# SPDX-License-Identifier: GPL-3.0-or-later
"""Energy Shield's absorb (state event 0xb, FUN_005ca6c0) by game.exe's own code, on one damage record.

    uv run python energy_shield.py gen N SEED > cases.txt
    uv run python energy_shield.py game cases.txt > g.txt
    ../../build/tests/test_energy_shield --cases cases.txt | diff g.txt -
    uv run python energy_shield.py inc 300 1 > ../../tests/energy_shield_cases.inc
    uv run python energy_shield.py --mutation-check

A case line is `id pct per16 mana attacker physical fire lightning cold magic life mana_drain stamina`: calc1, calc2,
the wearer's mana (stat 8, 256ths), the attacker (0 none, 1 monster, 2 player, 3 hireling) and the record's +0x08,
+0x10, +0x1c, +0x24, +0x20, +0x38, +0x3c, +0x40 (256ths). `game` prints `id` and those eight fields after the call,
then the mana left and whether the state is still on.

FUN_005ca6c0, MulDiv (FUN_00483360), the hireling test (FUN_0063ee90) and the field table 0x6e30e0 run as in the exe.
Hooked (not the claim): the skill's state list (FUN_006256b0), its two calcs (FUN_00646ca0), the mana getter and
setter (FUN_00625480 / FUN_00627260) and the state's removal (FUN_006277e0, FUN_00626cd0, FUN_00639db0). The row's
overlay (+0x10c) is -1, so none is drawn.
"""
import random
import sys

# gaps-runs: 005ca6c0 00483360 0063ee90

SHIELD, SKILL, RECORD_SIZE = 0x5CA6C0, 40, 0x23C
CALC1, CALC2 = 0x1111, 0x2222
FIELDS = (0x08, 0x10, 0x1C, 0x24, 0x20, 0x38, 0x3C, 0x40)


def field(rng):
    """One damage field of a case, drawn across its sizes and signs."""
    return rng.choice((0, 0, 0, rng.randint(1, 0x300), rng.randint(1, 0x20000), rng.randint(1, 0x20000),
                       rng.randint(0x100001, 0x800000)))


def gen(count, seed):
    """Write `count` random cases from `seed`."""
    rng = random.Random(seed)
    for index in range(count):
        pct = rng.choice((0, -5, 1, 20, 40, 95, 100, rng.randint(1, 100)))  # Skills.txt's calc1 stops at 95
        per16 = rng.choice((1, 16, 32, rng.randint(1, 40)))
        mana = rng.choice((0, 1, rng.randint(1, 0x400), rng.randint(1, 0x40000), rng.randint(1, 0x400000), 0x2000000))
        attacker = rng.choice((0, 1, 1, 1, 1, 1, 2, 3))
        print(index, pct, per16, mana, attacker, *(field(rng) for _ in FIELDS))


class Shield:
    """game.exe with what FUN_005ca6c0 calls outside the claim hooked."""
    def __init__(self):
        """Plant the hooks."""
        import emu
        self.e = e = emu.Emu()
        tables, self.row = e.alloc(0xC00), None
        skills = e.alloc(RECORD_SIZE * 0x80)
        e.w32(0x744304, tables)
        e.w32(tables + 0xB98, skills)
        e.w32(tables + 0xBA0, 0x80)
        e.w32(tables + 0xC4, 0x100)
        e.w32(tables + 0xBC0, 0x100)
        row = skills + SKILL * RECORD_SIZE
        e.mu.mem_write(row + 0x80, (30).to_bytes(2, "little"))
        e.mu.mem_write(row + 0x10C, b"\xff\xff")
        e.w32(row + 0x138, CALC1)
        e.w32(row + 0x13C, CALC2)
        self.unit, self.attacker, self.record = e.alloc(0x200), e.alloc(0x200), e.alloc(0x100)
        self.pct = self.per16 = self.mana = self.removed = 0
        state_list = e.alloc(0x40)
        e.hook(0x6256B0, lambda h: state_list, 2)
        e.hook(0x646CA0, lambda h: {CALC1: self.pct, CALC2: self.per16}[h.arg(1)] & 0xFFFFFFFF, 4)
        e.hook(0x625480, lambda h: self.mana, 3)
        e.hook(0x627260, self.set_mana, 4)
        e.hook(0x6277E0, self.remove, 2)
        e.hook(0x626CD0, lambda h: 0, 1)
        e.hook(0x639DB0, self.remove, 3)

    def set_mana(self, h):
        """Record the caster's mana the function writes."""
        self.mana = h.arg(2)
        return 0

    def remove(self, h):
        """Record that the state was removed."""
        self.removed = 1
        return 0

    def run(self, case):
        """Run FUN_005ca6c0 on one case and return what it wrote."""
        e = self.e
        _, self.pct, self.per16, self.mana, attacker, *fields = case
        self.removed = 0
        e.mu.mem_write(self.record, b"\0" * 0x100)
        for offset, value in zip(FIELDS, fields):
            e.w32(self.record + offset, value)
        striker = 0
        if attacker:
            striker = self.attacker
            e.w32(striker, 0 if attacker == 2 else 1)
            e.w32(striker + 4, 0x10F if attacker == 3 else 19)
        e.call(SHIELD, self.unit, striker, self.record, SKILL, 1)
        return [e.s32(self.record + offset) for offset in FIELDS] + [self.mana, 1 - self.removed]


def read(path):
    """The case lines of a file."""
    with open(path, encoding="utf-8") as cases:
        return [list(map(int, line.split())) for line in cases if line.strip()]


def rows(count, seed):
    """`count` cases from `seed`, for the committed include."""
    import contextlib
    import io
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        gen(count, seed)
    return [list(map(int, line.split())) for line in out.getvalue().splitlines()]


def mutation_check():
    """Each mutant changes one thing the oracle depends on; a run that matches the plain one anyway fails the check."""
    oracle = Shield()
    cases = rows(600, 1)
    plain = [oracle.run(case) for case in cases]
    mutants = (
        ("a player strikes instead of a monster", lambda c: c[:4] + [2 if c[4] == 1 else c[4]] + c[5:]),
        ("calc2 one higher", lambda c: c[:2] + [c[2] + 1] + c[3:]),
        ("one 256th of mana more", lambda c: c[:3] + [c[3] + 1] + c[4:]),
        ("the fields in another order", lambda c: c[:5] + c[5:][::-1]),
    )
    for name, change in mutants:
        if [oracle.run(change(list(case))) for case in cases] == plain:
            raise SystemExit(f"mutant not caught: {name}")
        print(f"caught: {name}")


def main():
    """gen, game, inc or --mutation-check."""
    args = sys.argv[1:]
    if args[:1] == ["gen"] and len(args) == 3:
        gen(int(args[1]), int(args[2]))
    elif args[:1] == ["game"] and len(args) == 2:
        oracle = Shield()
        for case in read(args[1]):
            print(case[0], *oracle.run(case))
    elif args[:1] == ["inc"] and len(args) == 3:
        oracle = Shield()
        print("// Made by tools/emu/energy_shield.py inc: each row a case line, then game.exe's `game` line without its id.")
        for case in rows(int(args[1]), int(args[2])):
            print("{ " + ", ".join(map(str, case + oracle.run(case))) + " },")
    elif args == ["--mutation-check"]:
        mutation_check()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
