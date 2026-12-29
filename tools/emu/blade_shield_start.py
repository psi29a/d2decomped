# SPDX-License-Identifier: GPL-3.0-or-later
"""Blade Shield's start (FUN_005d7a00), by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python blade_shield_start.py --mutation-check
    uv run python blade_shield_start.py inc 60 1 > ../../tests/blade_shield_start_cases.inc

Skills.txt row 277 of 1.14d's tables, its srvmissilea and aurastate varied.
The count's missile FUN_005d3cf0 runs for real. Hooked, with their arguments
checked: the skill's gate FUN_006439f0, the calc FUN_00646ca0, the state group's
removal FUN_0056c740, the state's put FUN_0056e970 (its record read),
FUN_005c6cc0, the stat writes FUN_00627150 and FUN_00639e30.

Checked: a refused gate, a missing missile, auralencalc not over 0 or an
aurastate outside States.txt return 0 before anything changes; else the group
comes off, the state goes on for auralencalc, and its list takes the aurastats,
stat 0x15e the skill and 0x15f the level. A put that fails returns 0. Not
covered: what the hooked calls compute.

A case line is `level gate missile len state put`; an answer is the calls in
order, then the return.
"""
# gaps-runs: 0x5d7a00
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import drlg

START, SHIELD = 0x5D7A00, 277
MUTANTS = ("no_missile_check", "endless_on_zero", "no_group_removal", "state_on_after_failed_put", "level_stat_swapped")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"blade_shield_start: {what}")


class Game:
    """game.exe with its tables loaded, a unit and the hooks."""

    def __init__(self):
        """Read the row and plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        self.row = e.r32(tables + 0xB98) + SHIELD * 0x23C
        self.len_calc, self.state = e.r32(self.row + 0x60), e.r16(self.row + 0x80)
        self.missile, self.states = e.r16(self.row + 0x48), e.r32(tables + 0xC4)
        need(self.state == 158 and self.missile != 0xFFFF and not e.read(self.row + 4, 1)[0] & 4, "row 277")
        self.game, self.unit, self.list = (e.alloc(0x200) for _ in range(3))
        self.now = {}

        def regs(e):
            """The call's ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def note(text):
            """One call, kept."""
            self.now["calls"].append(text)

        def gate(e):
            """FUN_006439f0."""
            need(regs(e) == (self.unit, SHIELD), "gate args")
            return self.now["gate"]

        def calc(e):
            """FUN_00646ca0: auralencalc."""
            need((e.arg(0), e.arg(1), e.arg(2), e.arg(3)) == (self.unit, self.len_calc, SHIELD, self.now["level"]), "calc args")
            return self.now["len"] & 0xFFFFFFFF

        def group(e):
            """FUN_0056c740."""
            need(regs(e) == (self.unit, self.now["state"]) and e.arg(0) == 0, "group args")
            note("group")
            return 0

        def put(e):
            """FUN_0056e970: the record."""
            record = regs(e)[0]
            words = [e.r32(record + 4 * k) for k in range(9)]
            need(words[0] == words[1] == self.unit, "record units")
            note("put:" + ",".join(str(word) for word in words[2:]))
            return self.list if self.now["put"] else 0

        def aurastats(e):
            """FUN_005c6cc0."""
            need(regs(e) == (self.unit, self.list) and (e.arg(0), e.arg(1), e.arg(2)) == (self.row, SHIELD, self.now["level"]), "aurastat args")
            note("aurastats")
            return 0

        def stat(e):
            """FUN_00627150."""
            need((e.arg(0), e.arg(3)) == (self.list, 0), "stat args")
            note(f"stat:{e.arg(1):x}={e.arg(2)}")
            return 0

        def on(e):
            """FUN_00639e30."""
            need((e.arg(0), e.arg(1), e.arg(2)) == (self.unit, self.now["state"], 1), "state args")
            note("on")
            return 0

        e.hook(0x6439F0, gate, 0)
        e.hook(0x646CA0, calc, 4)
        e.hook(0x56C740, group, 1)
        e.hook(0x56E970, put, 0)
        e.hook(0x5C6CC0, aurastats, 3)
        e.hook(0x627150, stat, 4)
        e.hook(0x639E30, on, 3)

    def answer(self, line):
        """One FUN_005d7a00 on a case line."""
        lvl, gate, missile, length, state, put = map(int, line.split())
        e = self.e
        self.now = {"level": lvl, "gate": gate, "len": length, "state": self.state if state else self.states, "put": put, "calls": []}
        e.mu.mem_write(self.row + 0x48, (self.missile if missile else 0xFFFF).to_bytes(2, "little"))
        e.mu.mem_write(self.row + 0x80, self.now["state"].to_bytes(2, "little"))
        ret = e.call(START, SHIELD, lvl, ecx=self.game, edx=self.unit)
        return " ".join(self.now["calls"] + [f"ret:{ret}"])


def model(line, game_state, mutant=None):
    """The reading: the four refusals, then group, put, aurastats, the two stats and the state."""
    lvl, gate, missile, length, state, put = map(int, line.split())
    calls, ret = [], 0
    if (gate and (missile or mutant == "no_missile_check") and (length > 0 or (mutant == "endless_on_zero" and length == 0))
            and state):
        calls = [] if mutant == "no_group_removal" else ["group"]
        calls.append(f"put:{SHIELD},{lvl},{length & 0xFFFFFFFF},{0xFFFFFFFF},0,{game_state},0")
        if put:
            first, second = (lvl, SHIELD) if mutant == "level_stat_swapped" else (SHIELD, lvl)
            calls += ["aurastats", f"stat:15e={first}", f"stat:15f={second}", "on"]
            ret = 1
        elif mutant == "state_on_after_failed_put":
            calls.append("on")
    return " ".join(calls + [f"ret:{ret}"])


def gen(count, seed):
    """Levels about 1, 20 and over; each refusal now and then."""
    rng = random.Random(seed)
    for _ in range(count):
        yield " ".join(map(str, [rng.choice((1, 20, 25, 60)), int(rng.random() < 0.9), int(rng.random() < 0.9),
                                 rng.choice((-25, 0, 1, 500, 2875, 3500)), int(rng.random() < 0.9), int(rng.random() < 0.85)]))


def inc(count, seed):
    """The C++ test's frozen answers: level and auralencalc, and the frames the state is put on for."""
    game = Game()
    print(f"// game.exe's FUN_005d7a00 (tools/emu/blade_shield_start.py inc {count} {seed}):")
    print("// { level, auralencalc, the frames the state goes on for (0: none) }")
    print("constexpr ShieldCase kShieldCases[] = {")
    for lvl, length in sorted({(int(line.split()[0]), int(line.split()[3])) for line in gen(count, seed)}):
        put = [word for word in game.answer(f"{lvl} 1 1 {length} 1 1").split() if word.startswith("put:")]
        print(f"    {{ {lvl}, {length}, {int(put[0].split(',')[2]) if put else 0} }},")
    print("};")


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    cases = list(gen(1000, 3))
    want = [model(c, game.state) for c in cases]
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, w) for c, g, w in zip(cases, got, want) if g != w]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} Blade Shield starts (row 277: state {game.state}, missile {game.missile})")
    for mutant in MUTANTS:
        caught = sum(g != model(c, game.state, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def main():
    """Run the command line's verb (the module docstring lists them)."""
    if sys.argv[1:] == ["--mutation-check"]:
        mutation_check()
    elif len(sys.argv) == 4 and sys.argv[1] == "inc":
        inc(int(sys.argv[2]), int(sys.argv[3]))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
