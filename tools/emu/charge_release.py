# SPDX-License-Identifier: GPL-3.0-or-later
"""A finishing hit's charge releases (FUN_005d5220), run by game.exe's own code on 1.14d's tables.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python charge_release.py --mutation-check
    uv run python charge_release.py inc 80 1 > ../../tests/charge_release_cases.inc

The six charge-up skills' states (States.txt progressive: the list at the data
tables' +0x16c) are given counts and levels, and the release is run with the
real skill rows. Hooked, with their arguments checked: the target lookup
FUN_00553540 and the range test FUN_00622c40, the unit's states (FUN_00639df0,
FUN_006256b0, FUN_00625d00, the state list's set 0x627150), the current skill
level (FUN_006439f0 / FUN_006442a0), the overlay packet FUN_00571aa0, the list's
removal (FUN_006277e0, FUN_00626cd0, FUN_0063a2d0) and the srvdofunc slots
(table 0x7322b0) the rows' srvprgfunc1..3 name, which only record their call.
The unit's seed around the overlay's draw (FUN_00650e70 / FUN_0045c370 /
FUN_00650e60) runs for real and must come back unchanged.

Not covered: what each srvprgfunc does, the target and reach tests themselves,
the overlay, and the state's expiry.

A case line is `hit target reach state:count:stored:current...`; an answer is
`skill:func:count:level...` in call order.
"""
# gaps-runs: 0x5d5220
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import drlg

RELEASE = 0x5D5220
STAT_SKILL, STAT_LEVEL = 0x15E, 0x15F
FUNCS = 0x7322B0
MUTANTS = ("held_order", "stored_level", "current_level", "no_stack", "all_stack", "ignore_hit")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"charge_release: {what}")


def signed(value):
    """A 16-bit field as the game reads it."""
    return value - 0x10000 if value >= 0x8000 else value


class Game:
    """game.exe with its tables loaded, a unit, and the release's callees hooked."""

    def __init__(self):
        """Read the charge-up rows and plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        order = e.r32(tables + 0x16C)
        self.states = [e.r16(order + 2 * at) for at in range(e.r16(tables + 0x170))]
        rows, count = e.r32(tables + 0xB98), e.r32(tables + 0xBA0)
        self.rows = {}                                   # state -> (skill, stat1, prgstack, funcs)
        for skill in range(count):
            row = rows + skill * 0x23C
            state = signed(e.r16(row + 0x80))
            funcs = tuple(signed(e.r16(row + 0x30 + 2 * k)) for k in range(3))
            if state in self.states and e.r32(row + 4) & 4:
                self.rows[state] = (skill, signed(e.r16(row + 0x54)), int(bool(e.read(row + 4, 1)[0] & e.read(0x6CE284, 1)[0])), funcs)
        need(len(self.rows) == len(self.states) == 6, f"six charge-up states: {self.states} {self.rows}")
        self.game, self.unit, self.target, self.record = (e.alloc(0x200) for _ in range(4))
        self.now = {}
        self.funcs = sorted({f for row in self.rows.values() for f in row[3] if f > 0})

        def ecx_edx(e):
            """The call's ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def held(e, state):
            """The case's charge in that state, or None."""
            return self.now["held"].get(state)

        def target(e):
            """FUN_00553540: the swing's target."""
            need((e.arg(0), e.arg(1)) == (self.game, self.unit), "target args")
            return self.target if self.now["target"] else 0

        def reach(e):
            """FUN_00622c40: the target in range."""
            need((e.arg(0), e.arg(1), e.arg(2)) == (self.unit, self.target, 0), "range args")
            return self.now["reach"]

        def has(e):
            """FUN_00639df0: the unit has the state."""
            need(e.arg(0) == self.unit and e.arg(1) in self.states, "state test args")
            return int(held(e, e.arg(1)) is not None)

        def list_of(e):
            """FUN_006256b0: the state's stat list, standing for the state."""
            need(e.arg(0) == self.unit, "list args")
            return 0x10000 + e.arg(1) if held(e, e.arg(1)) else 0

        def stat(e):
            """FUN_00625d00: the list's skill, level or count."""
            state = e.arg(0) - 0x10000
            need(e.arg(2) == 0 and held(e, state), "stat args")
            skill, stat1, _stack, _funcs = self.rows[state]
            charge = self.now["held"][state]
            if e.arg(1) == STAT_SKILL:
                return skill
            if e.arg(1) == STAT_LEVEL:
                return charge["stored"]
            need(e.arg(1) == stat1, f"stat {e.arg(1)} of state {state}")
            return charge["count"]

        def node(e):
            """FUN_006439f0: the unit's node for the skill, standing for the skill."""
            need(ecx_edx(e)[0] == self.unit, "node unit")
            return 0x20000 + ecx_edx(e)[1]

        def level(e):
            """FUN_006442a0: the unit's current level in it."""
            need(e.arg(0) == self.unit and e.arg(2) == 1, "level args")
            skill = e.arg(1) - 0x20000
            state = next(s for s, row in self.rows.items() if row[0] == skill)
            return self.now["held"][state]["current"]

        def set_stat(e):
            """0x627150: the count, set before each slot function."""
            state = e.arg(0) - 0x10000
            need(e.arg(1) == self.rows[state][1] and e.arg(3) == 0, "set args")
            self.now["held"][state]["count"] = e.arg(2)
            return 0

        def removed(e):
            """FUN_006277e0: a charge's state list off the unit."""
            need(e.arg(0) == self.unit, "detach unit")
            self.now["removed"].append(e.arg(1) - 0x10000)
            return 0

        def slot(func):
            """A srvdofunc slot: the call, kept."""
            def run(e):
                """Record the slot's skill, level and the count it would read."""
                need(ecx_edx(e) == (self.game, self.unit), "slot unit")
                skill, lvl = e.arg(0), e.arg(1)
                state = next(s for s, row in self.rows.items() if row[0] == skill)
                self.now["calls"].append(f"{skill}:{func}:{self.now['held'][state]['count']}:{lvl}")
                return 1
            return run

        e.hook(0x553540, target, 2)
        e.hook(0x622D00, lambda e: 0, 1)
        e.hook(0x622C40, reach, 3)
        e.hook(0x639DF0, has, 2)
        e.hook(0x6256B0, list_of, 2)
        e.hook(0x625D00, stat, 3)
        e.hook(0x6439F0, node, 0)
        e.hook(0x6442A0, level, 3)
        e.hook(0x627150, set_stat, 4)
        e.hook(0x571AA0, lambda e: 0, 5)
        e.hook(0x6277E0, removed, 2)
        e.hook(0x626CD0, lambda e: 0, 1)
        e.hook(0x63A2D0, lambda e: 0, 1)
        for func in self.funcs:
            e.hook(e.r32(FUNCS + 4 * func), slot(func), 2)

    def answer(self, line):
        """One FUN_005d5220 on a case line."""
        hit, target, reach, *entries = line.split()
        held = {}
        for text in entries:
            state, count, stored, current = map(int, text.split(":"))
            held[state] = {"count": count, "stored": stored, "current": current}
        self.now = {"held": held, "target": int(target), "reach": int(reach), "calls": [], "removed": []}
        e = self.e
        e.w32(self.record + 4, int(hit))
        e.w32(self.unit + 0xC4, 0)
        e.w32(self.unit + 0x20, 0x12345678)
        e.w32(self.unit + 0x24, 0x9ABCDEF0)
        e.call(RELEASE, self.record, ecx=self.game, edx=self.unit)
        need((e.r32(self.unit + 0x20), e.r32(self.unit + 0x24)) == (0x12345678, 0x9ABCDEF0), "the unit's seed moved")
        fired = int(hit) and int(target) and int(reach)
        need(self.now["removed"] == ([s for s in self.states if s in held] if fired else []), f"removed {self.now['removed']}: {line}")
        need((e.r32(self.unit + 0xC4) == 0x40) == bool(fired), f"unit flags: {line}")
        return " ".join(self.now["calls"])


def model(line, rows, states, mutant=None):
    """The reading: state-table order, the higher level, the count's slot (every slot up to it with prgstack)."""
    hit, target, reach, *entries = line.split()
    if (not int(hit) and mutant != "ignore_hit") or not int(target) or not int(reach):
        return ""
    held = [tuple(map(int, t.split(":"))) for t in entries]
    if mutant != "held_order":
        held.sort(key=lambda c: states.index(c[0]))
    calls = []
    for state, count, stored, current in held:
        skill, _stat, stack, funcs = rows[state]
        lvl = stored if mutant == "stored_level" else current if mutant == "current_level" else max(stored, current)
        if lvl <= 0:
            continue
        first = count
        if (stack and mutant != "no_stack") or mutant == "all_stack":
            first = 1
        calls += [f"{skill}:{funcs[k - 1]}:{k}:{lvl}" for k in range(first, count + 1) if 0 < funcs[k - 1] < 0xBF]
    return " ".join(calls)


def gen(states, count, seed):
    """Charges in any order of acquiring; counts 1 to 3 (FUN_005d3320's cap), levels from none to over 20."""
    rng = random.Random(seed)
    for _ in range(count):
        entries = [f"{s}:{rng.randrange(1, 4)}:{rng.choice((0, 1, 20, 25))}:{rng.choice((0, 1, 20, 25))}"
                   for s in rng.sample(states, rng.randrange(1, 7))]
        yield " ".join([str(int(rng.random() < 0.9)), str(int(rng.random() < 0.95)), str(int(rng.random() < 0.9))] + entries)


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    cases = list(gen(game.states, 2000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c, game.rows, game.states)) for c, g in zip(cases, got) if g != model(c, game.rows, game.states)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} charge releases; states {game.states}")
    for mutant in MUTANTS:
        caught = sum(g != model(c, game.rows, game.states, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def inc(count, seed):
    """Print the test's fixture: the tables' charge-up rows, then released cases and their calls."""
    game = Game()
    print(f"// game.exe's FUN_005d5220 on 1.14d's tables (tools/emu/charge_release.py inc {count} {seed}).")
    print("// The charge-up rows in state-table order: { state, skill, prgstack, srvprgfunc1..3 }.")
    print("constexpr ReleaseRow kReleaseRows[] = {")
    for state in game.states:
        skill, _stat, stack, funcs = game.rows[state]
        print(f"    {{ {state}, {skill}, {'true' if stack else 'false'}, {{ {funcs[0]}, {funcs[1]}, {funcs[2]} }} }},")
    print("};")
    print('// { "state:count:stored:current..." in the order acquired, "skill:func:count:level..." in call order }')
    print("constexpr ReleaseCase kReleaseCases[] = {")
    cases = [c for c in gen(game.states, count * 2, seed) if c.startswith("1 1 1 ")][:count]
    for case in cases:
        print(f'    {{ "{case[6:]}", "{game.answer(case)}" }},')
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
