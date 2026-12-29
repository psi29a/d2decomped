# SPDX-License-Identifier: GPL-3.0-or-later
"""The Druid's Fire Claws (srvstfunc 58, FUN_005c7e00) and Hunger (srvdofunc 122, FUN_005c7f10), run by game.exe's
own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python monsk_druid_strikes.py --mutation-check
    uv run python monsk_druid_strikes.py inc 40 1 > ../../tests/fire_claws_cases.inc

The skill row's hit flags, hit class, calc references and SrcDam are written by the oracle; the calcs are answered
per case. Hooked, arguments checked: the target FUN_00553540, to-hit FUN_0056e680, calc evaluation FUN_00646ca0,
the physical damage FUN_0057b7d0 (answering the record's physical), the element FUN_0056e0c0, the apply
FUN_0057dbf0 and, for Hunger, FUN_0057d4f0. FUN_00483360 (muldiv) is real.

Not covered: what the hooked functions roll and reduce (their own oracles), the to-hit itself.

A case line is `skill hit physical calc1 calc2 calc3`.
"""
# gaps-runs: 005c7e00, 005c7f10
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import drlg
import emu

FIRE_CLAWS, HUNGER = 0x5C7E00, 0x5C7F10
SKILL = 100                                           # any row: its fields are written here
ROW_FLAGS, HIT_CLASS, SRCDAM = 0x4000, 0x70, 128
CALCS = (0x1111, 0x2222, 0x3333)                      # calc1..3's code references (+0x138..)
MUTANTS = ("hunger_additive", "no_flag_2", "no_row_flags", "steals_swapped", "apply_on_miss", "claws_calc2")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"monsk_druid_strikes: {what}")


def run_call(e, addr, *args, **registers):
    """e.call with a cap, checked to have come back."""
    result = e.call(addr, *args, limit=2_000_000, **registers)
    need(e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC, f"{addr:x} did not return")
    return result


def signed(value):
    """A dword as signed."""
    return value - (1 << 32) if value & 0x80000000 else value


class Game:
    """game.exe with its tables loaded, a user, a target, and the callees hooked."""

    def __init__(self):
        """Write the row and plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        need(e.r32(tables + 0xBA0) > SKILL, "skills not loaded")
        self.row = e.r32(tables + 0xB98) + SKILL * 0x23C
        e.w32(self.row + 0x130, ROW_FLAGS)
        e.w32(self.row + 0x134, HIT_CLASS)
        e.mu.mem_write(self.row + 0x12E, bytes(2))
        for k, code in enumerate(CALCS):
            e.w32(self.row + 0x138 + 4 * k, code)
        e.mu.mem_write(self.row + 0x1A5, bytes([SRCDAM]))
        self.game, self.unit, self.target = (e.alloc(0x200) for _ in range(3))
        self.now = {}

        def regs(e):
            """ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def target(e):
            """FUN_00553540: the unit's target."""
            need((e.arg(0), e.arg(1)) == (self.game, self.unit), "target args")
            return self.target if self.now["target"] else 0

        def to_hit(e):
            """FUN_0056e680: the record's hit bit."""
            need(regs(e) == (self.game, self.unit), "to-hit context")
            args = tuple(e.arg(k) for k in range(4)) + (e.arg(5),)
            need(args == (self.target, self.row, SKILL, 3, 0), f"to-hit args {args}")
            self.now["record"] = e.arg(4)
            e.w32(e.arg(4) + 4, self.now["hit"])
            return 0

        def calc(e):
            """FUN_00646ca0: calc1..3."""
            need((e.arg(0), e.arg(2), e.arg(3)) == (self.unit, SKILL, 3), "calc args")
            return self.now["calcs"][CALCS.index(e.arg(1))] & 0xFFFFFFFF

        def physical(e):
            """FUN_0057b7d0: the finished physical into the record."""
            need(regs(e) == (self.game, self.unit), "physical context")
            need((e.arg(0), e.arg(1), e.arg(2), e.arg(3)) == (self.target, self.now["record"], 0, SRCDAM), "physical args")
            e.w32(e.arg(1) + 8, self.now["physical"])
            self.now["calls"].append("physical")
            return 0

        def element(e):
            """FUN_0056e0c0: the element."""
            need(regs(e)[0] == self.unit and regs(e)[1] == self.now["record"] and (e.arg(0), e.arg(1)) == (SKILL, 3), "element args")
            self.now["calls"].append("element")
            return 0

        def apply(e):
            """FUN_0057dbf0: the record on the target."""
            need(regs(e) == (self.game, self.unit) and (e.arg(0), e.arg(1), e.arg(2)) == (self.target, self.now["record"], 0x80), "apply args")
            record = self.now["record"]
            self.now["applied"] = tuple(signed(e.r32(record + at)) for at in (0, 8, 0x38, 0x3C))
            self.now["ed"] = signed(e.r32(record + 0xC)) if self.now["claws"] else 0
            self.now["class"] = e.r32(record + 0x60)
            self.now["calls"].append("apply")
            return 0

        def after(e):
            """FUN_0057d4f0: Hunger's hit on the target."""
            need(regs(e) == (self.game, self.unit) and (e.arg(0), e.arg(1)) == (self.target, 0), "after args")
            self.now["calls"].append("after")
            return 0

        e.hook(0x553540, target, 2)
        e.hook(0x56E680, to_hit, 6)
        e.hook(0x646CA0, calc, 4)
        e.hook(0x57B7D0, physical, 4)
        e.hook(0x56E0C0, element, 2)
        e.hook(0x57DBF0, apply, 3)
        e.hook(0x57D4F0, after, 2)

    def answer(self, case, has_target=True):
        """One run: (return, unit flags, calls, flags, physical, life steal, mana steal, ed %)."""
        claws, hit, physical, calcs = case[0] == 0, case[1], case[2], case[3:6]
        e = self.e
        e.mu.mem_write(self.unit, bytes(0x200))
        self.now = {"claws": claws, "hit": hit, "physical": physical, "calcs": calcs, "target": has_target, "calls": [],
                    "applied": (0, 0, 0, 0), "ed": 0, "class": 0}
        done = run_call(e, FIRE_CLAWS if claws else HUNGER, SKILL, 3, ecx=self.game, edx=self.unit)
        flags, total, life, mana = self.now["applied"]
        if "apply" in self.now["calls"]:
            need(self.now["class"] in (HIT_CLASS, 0), "hit class")
        return done, e.r32(self.unit + 0xC4), tuple(self.now["calls"]), flags, total, life, mana, self.now["ed"]


def model(case, mutant=None):
    """The reading, as the same tuple answer() gives."""
    skill, hit, physical, calc1, calc2, calc3 = case
    claws = skill == 0
    flag = 0 if claws else 0x40
    if not hit & 1 and mutant != "apply_on_miss":
        return 1, flag, (), 0, 0, 0, 0, 0
    flags = (0 if mutant == "no_row_flags" else ROW_FLAGS) | (0 if mutant == "no_flag_2" else 2)
    if claws:
        return 1, flag, ("physical", "element", "apply"), flags, physical, 0, 0, calc2 if mutant == "claws_calc2" else calc1
    more = int(physical * calc1 / 100)
    total = physical + more
    if mutant == "hunger_additive":
        total = physical * (100 + 50 + calc1) // 150
    life, mana = (calc3, calc2) if mutant == "steals_swapped" else (calc2, calc3)
    return 1, flag, ("physical", "element", "apply", "after"), flags, total, life, mana, 0


def gen(count, seed):
    """Both skills, hits and misses, a physical damage in 256ths, calcs of either sign."""
    rng = random.Random(seed)
    for _ in range(count):
        yield (rng.randrange(2), int(rng.random() < 0.85), rng.randrange(0, 4000) * 256 + rng.randrange(256),
               rng.choice((-75, -30, 0, 45, 200)), rng.randrange(0, 40), rng.randrange(0, 40))


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    cases = list(gen(3000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c)) for c, g in zip(cases, got) if g != model(c)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    for case in cases[:20]:
        need(game.answer(case, has_target=False)[:3] == (0, 0, ()), "no target")
    print(f"ok: {len(cases)} Fire Claws and Hunger strikes, 20 with no target")
    for mutant in MUTANTS:
        caught = sum(g != model(c, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def inc(count, seed):
    """Print the test's fixture: calc1 and the damage % game.exe puts on a Fire Claws record."""
    game = Game()
    rng = random.Random(seed)
    print(f"// game.exe's FUN_005c7e00 (tools/emu/monsk_druid_strikes.py inc {count} {seed}).")
    print("// { calc1, the damage % on the strike's record }")
    print("constexpr ClawCase kClawCases[] = {")
    for _ in range(count):
        calc1 = rng.randrange(-50, 400)
        print(f"    {{ {calc1}, {game.answer((0, 1, 256, calc1, 0, 0))[7]} }},")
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
