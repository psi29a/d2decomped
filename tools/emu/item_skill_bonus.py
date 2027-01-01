# SPDX-License-Identifier: GPL-3.0-or-later
"""What a player's gear adds to a skill (FUN_00644180), by game.exe's own code.

    uv run python item_skill_bonus.py --mutation-check
    uv run python item_skill_bonus.py inc > ../../tests/item_skill_bonus_cases.inc

A planted Skills row (charclass +0xc, EType +0x1dc) and skill node (nothing loaded from the MPQs). FUN_00644180 and
the skill shrine's test FUN_00644150 run whole, the unit in ESI a player. Hooked: the stat getter FUN_00625480 (the
case's properties, summed by stat and param), the SkillDesc row FUN_004a89d0 (its page, +2) and the state test
FUN_00639df0 (state 0x86, the shrine).

A case line is `skill_class page etype unit_class shrine`, then eight `{ stat, param, value }` (stat 0 unused), then
the bonus. skill_class -1 is a classless skill; etype is the game's (0 none, 1 fire, 2 lightning, 3 magic, 4 cold,
5 poison).

Not covered: the node's +0x2c (the client's copy of the server's bonus; 0 here) and the branch for a unit that
is not a player.
"""
# gaps-runs: 00644180 00644150
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP

import emu

BONUS = 0x644180
ROW, SKILL_ID, NODE_LEVEL, CLIENT = 0x23C, 36, 0x28, 0x2C
PROPS = 8
MUTANTS = {
    "oskill_not_capped": (0x64424F, "7e05", "eb05"),
    "other_class_gets_class_skills": (0x6441E6, "753c", "9090"),
    "no_shrine": (0x6441C8, "03f8", "9090"),
    "tab_param_not_less_one": (0x644207, "8d44c8ff", "8d44c800"),
}


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"item_skill_bonus: {what}")


class Game:
    """game.exe with one planted skill, node and player."""

    def __init__(self):
        """Plant the tables and the hooks."""
        e = self.e = emu.Emu()
        tables = e.alloc(0x1000)
        e.w32(0x744304, tables)
        self.rows = e.alloc(ROW * (SKILL_ID + 1))
        e.w32(tables + 0xB98, self.rows)
        e.w32(tables + 0xBA0, SKILL_ID + 1)
        self.row = self.rows + ROW * SKILL_ID
        self.node, self.record, self.unit, self.desc = (e.alloc(0x100) for _ in range(4))
        self.now = {}

        def stat(e):
            """FUN_00625480(unit, stat, param)."""
            need(e.arg(0) == self.unit, "stat's unit")
            return self.now["stats"].get((e.arg(1), e.arg(2)), 0)

        def desc(e):
            """FUN_004a89d0(ECX skill): the SkillDesc row."""
            need(e.mu.reg_read(UC_X86_REG_ECX) == SKILL_ID, "desc's skill")
            return self.desc

        def state(e):
            """FUN_00639df0(unit, state)."""
            need((e.arg(0), e.arg(1)) == (self.unit, 0x86), "state args")
            return self.now["shrine"]

        e.hook(0x625480, stat, 3)
        e.hook(0x4A89D0, desc, 0)
        e.hook(0x639DF0, state, 2)

    def patch(self, mutant):
        """Change game.exe's bytes for a mutant; returns the undo."""
        addr, old, new = MUTANTS[mutant]
        old, new = bytes.fromhex(old), bytes.fromhex(new)
        need(self.e.read(addr, len(old)) == old, f"{mutant}: bytes at {addr:x} are {self.e.read(addr, len(old)).hex()}")

        def write(data):
            self.e.mu.mem_write(addr, data)
            self.e.mu.ctl_remove_cache(addr, addr + len(data))

        write(new)
        return lambda: write(old)

    def bonus(self, case):
        """game.exe's answer for one case."""
        skill_class, page, etype, unit_class, shrine, props = case
        e = self.e
        e.mu.mem_write(self.row, bytes(ROW))
        e.mu.mem_write(self.row, SKILL_ID.to_bytes(2, "little"))
        e.mu.mem_write(self.row + 0xC, (skill_class & 0xFF).to_bytes(1, "little"))
        e.mu.mem_write(self.row + 0x1DC, etype.to_bytes(1, "little"))
        e.mu.mem_write(self.desc + 2, page.to_bytes(1, "little"))
        e.w32(self.node, self.row)
        e.w32(self.node + NODE_LEVEL, 1)
        e.w32(self.node + CLIENT, 0)
        e.w32(self.unit, 0)                                            # a player
        e.w32(self.unit + 4, unit_class)
        stats = {}
        for stat, param, value in props:
            stats[(stat, param)] = stats.get((stat, param), 0) + value
        self.now = {"stats": stats, "shrine": shrine}
        done = e.call(BONUS, self.node, regs={"esi": self.unit}, limit=100_000)
        need(e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC, "the call did not return")
        return done - (1 << 32) if done >> 31 else done


def model(case):
    """The reading: +all skills, the shrine's 2, the single skill, the element, and the class's or another's oskill."""
    skill_class, page, etype, unit_class, shrine, props = case

    def total(stat, param):
        return sum(value for s, p, value in props if (s, p) == (stat, param))

    out = total(127, 0) + 2 * shrine + total(107, SKILL_ID) + (total(126, etype) if etype else 0)
    if skill_class == unit_class:
        out += total(83, unit_class) + min(total(97, SKILL_ID), 3)
        if page:
            out += total(188, unit_class * 8 + page - 1)
    else:
        out += total(97, SKILL_ID)
    return out


def cases(count, seed):
    """Random skills, players and gear; the params near the ones that count."""
    rand = random.Random(seed)
    out = []
    while len(out) < count:
        unit_class = rand.randrange(7)
        skill_class = rand.choice((unit_class, unit_class, rand.randrange(7), -1))
        page, etype = rand.randrange(4), rand.randrange(6)
        props = []
        for _ in range(rand.randrange(PROPS + 1)):
            stat = rand.choice((127, 83, 188, 97, 126, 107))
            param = {127: (0,), 83: (unit_class, (unit_class + 1) % 7),
                     188: (unit_class * 8 + rand.randrange(4), unit_class * 8 + max(page - 1, 0)),
                     97: (SKILL_ID, SKILL_ID, SKILL_ID + 1), 126: (max(etype, 1), rand.randrange(1, 6)),
                     107: (SKILL_ID, SKILL_ID + 1)}[stat]
            props.append((stat, rand.choice(param), rand.choice((1, 1, 2, 3, 4, 7))))
        out.append((skill_class, page, etype, unit_class, rand.randrange(2), props))
    return out


def main():
    """Check the reading, then its mutants; or print the test's cases."""
    game = Game()
    if "inc" in sys.argv[1:]:
        print("// Stock game.exe 1.14d, FUN_00644180 (a player's item skill bonus); generated by "
              "tools/emu/item_skill_bonus.py.")
        print("// skill class, page, EType, unit class, shrine, eight { stat, param, value }, the bonus")
        for case in cases(300, 20261231):
            props = case[5] + [(0, 0, 0)] * (PROPS - len(case[5]))
            listed = ", ".join(f"{{ {s}, {p}, {v} }}" for s, p, v in props)
            head = ", ".join(str(v) for v in case[:5])
            print(f"    {{ {head}, {{{{ {listed} }}}}, {game.bonus(case)} }},")
        return
    all_cases = cases(4000, 1)
    differ = sum(game.bonus(case) != model(case) for case in all_cases)
    need(differ == 0, f"{differ} of {len(all_cases)} cases differ")
    print(f"ok: {len(all_cases)} FUN_00644180 bonuses as the reading says")
    if "--mutation-check" in sys.argv[1:]:
        for mutant in MUTANTS:
            undo = game.patch(mutant)
            caught = sum(game.bonus(case) != model(case) for case in all_cases)
            undo()
            need(caught > 0, f"mutant {mutant} not caught")
            print(f"ok: mutant {mutant} caught ({caught} cases)")


if __name__ == "__main__":
    main()
