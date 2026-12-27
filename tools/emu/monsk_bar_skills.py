# SPDX-License-Identifier: GPL-3.0-or-later
"""Berserk's start (srvstfunc 39, FUN_005d97f0), the Whirlwind's end (FUN_005d9460) and a leap's hit
(FUN_005d9c80), run by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python monsk_bar_skills.py --mutation-check
    uv run python monsk_bar_skills.py inc 40 1 > ../../tests/berserk_cases.inc

The skill row's flags, calc references, state, EType and SrcDam are written by the oracle; calcs are answered per
case. The callees are
hooked and their arguments checked (the hooks are listed in Game.__init__).

Not covered: what the hooked functions do (to-hit, damage, the apply, the stat list, the leap's swing stats), the
state's aurastats (FUN_005c6cc0), FUN_005d9d50 and FUN_005d9580 that call the two.

A Berserk case line is `hit calc1 calc2 calc4 etype srcdam listed`.
"""
# gaps-runs: 005d97f0, 005d9460, 005d9c80
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import drlg
import emu

BERSERK, WHIRL_END, LEAP_HIT = 0x5D97F0, 0x5D9460, 0x5D9C80
SKILL, STATE, FRAME = 100, 5, 1000                    # any row and state: the row's fields are written here
ROW_FLAGS, HIT_CLASS = 0x4000, 0x70
CALCS = (0x1111, 0x2222, 0x4444)                      # calc1, calc2, calc4 (+0x138, +0x13c, +0x144)
MUTANTS = ("no_minimum_length", "srcdam_zero_kept", "pct_only_when_positive", "refresh_adds_state", "state_on_hit_only",
           "monster_mask_for_player", "unstamp_without_point", "apply_before_swing")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"monsk_bar_skills: {what}")


def run_call(e, addr, *args, **registers):
    """e.call with a cap, checked to have come back."""
    result = e.call(addr, *args, limit=2_000_000, **registers)
    need(e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC, f"{addr:x} did not return")
    return result


def signed(value):
    """A dword as signed."""
    return value - (1 << 32) if value & 0x80000000 else value


class Game:
    """game.exe with its tables loaded, a unit with a path, a target, and the callees hooked."""

    def __init__(self):
        """Write the row and plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        need(e.r32(tables + 0xBA0) > SKILL and e.r32(tables + 0xC4) > STATE, "tables not loaded")
        self.row = e.r32(tables + 0xB98) + SKILL * 0x23C
        e.w32(self.row + 0x130, ROW_FLAGS)
        e.w32(self.row + 0x134, HIT_CLASS)
        e.mu.mem_write(self.row + 0x12E, bytes(2))
        for code, offset in zip(CALCS, (0x138, 0x13C, 0x144)):
            e.w32(self.row + offset, code)
        e.mu.mem_write(self.row + 0x80, STATE.to_bytes(2, "little"))
        self.game, self.unit, self.path, self.target, self.node, self.statlist = (e.alloc(0x200) for _ in range(6))
        e.w32(self.game + 0xA8, FRAME)
        e.w32(self.game + 0x1C, 0x7777)
        self.now = {}

        def regs(e):
            """ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def log(name, nargs, result=0, ecx=None, edx=None):
            """A hook that records (name, ECX / EDX where named, stack args)."""
            def run(e):
                """Record the call."""
                registers = regs(e)
                words = [name]
                if ecx is not None:
                    words.append(registers[0])
                if edx is not None:
                    words.append(registers[1])
                self.now["calls"].append(tuple(words) + tuple(e.arg(k) for k in range(nargs)))
                return result
            return run

        def target(e):
            """FUN_00553540: the unit's target."""
            need((e.arg(0), e.arg(1)) == (self.game, self.unit), "target args")
            return self.target if self.now["target"] else 0

        def rating(e):
            """FUN_006449f0: the skill's to-hit."""
            need((e.arg(0), e.arg(1), e.arg(2)) == (self.unit, SKILL, 3), "to-hit rating args")
            return 55

        def to_hit(e):
            """FUN_0057ec10: the record's result."""
            need(regs(e) == (self.game, self.unit) and (e.arg(0), e.arg(1), e.arg(2)) == (self.target, 55, 0), "to-hit args")
            return self.now["hit"]

        def calc(e):
            """FUN_00646ca0: calc1, calc2 or calc4."""
            need((e.arg(0), e.arg(2), e.arg(3)) == (self.unit, SKILL, 3), "calc args")
            return self.now["calcs"][CALCS.index(e.arg(1))] & 0xFFFFFFFF

        def apply(e):
            """FUN_0057dbf0: the record on the target."""
            need(regs(e) == (self.game, self.unit) and e.arg(0) == self.target, "apply args")
            record = e.arg(1)
            result = e.r32(record + 4) & 0xFFFF
            self.now["record"] = (result, signed(e.r32(record)), signed(e.r32(record + 0xC)), e.read(record + 0x65, 1)[0],
                                  signed(e.r32(record + 0x68)), e.r32(record + 0x60), e.arg(2) & 0xFF)
            return 0

        def new_list(e):
            """FUN_006251f0: a stat list that expires."""
            need(tuple(e.arg(k) for k in range(5)) == (0x7777, 2, self.now["until"], 0, 42), "list args")
            self.now["calls"].append(("new list",))
            return self.statlist

        e.hook(0x553540, target, 2)
        e.hook(0x6449F0, rating, 3)
        e.hook(0x57EC10, to_hit, 3)
        e.hook(0x646CA0, calc, 4)
        e.hook(0x56E0C0, log("element", 2), 2)
        e.hook(0x57DBF0, apply, 3)
        e.hook(0x6256B0, lambda e: self.statlist if self.now["listed"] else 0, 2)
        e.hook(0x6251F0, new_list, 5)
        e.hook(0x6252D0, log("list state", 2), 2)
        e.hook(0x625CE0, log("list end", 2), 2)
        e.hook(0x626E10, log("attach", 3), 3)
        e.hook(0x639DB0, log("state", 3), 3)
        e.hook(0x6260B0, log("expire", 2), 2)
        e.hook(0x5417D0, log("event", 4), 4)
        e.hook(0x5C6CC0, log("aurastats", 3), 3)
        # The Whirlwind's end.
        e.hook(0x644660, log("node flags", 2), 2)
        e.hook(0x5544B0, log("state off", 0, edx=True), 0)
        e.hook(0x571B70, log("stop", 0, edx=True), 0)
        def of_unit(answer):
            """A getter on the unit."""
            def run(e):
                """Check whose."""
                need(e.arg(0) == self.unit, "getter unit")
                return answer
            return run

        e.hook(0x649180, of_unit(9), 1)
        e.hook(0x620BB0, of_unit(0x8888), 1)
        e.hook(0x64EC10, log("unstamp", 5), 5)
        e.hook(0x648C30, log("restamp", 2), 2)
        e.hook(0x648CE0, log("mask", 2), 2)
        e.hook(0x6277E0, log("detach", 2), 2)
        e.hook(0x626CD0, log("free", 1), 1)
        # The leap's hit.
        e.hook(0x5A4F50, log("swing stats", 0, edx=True), 0)
        e.hook(0x5A5490, log("swing", 0, ecx=True, edx=True), 0)
        e.hook(0x57D4F0, log("hit", 2), 2)
        e.hook(0x6445E0, log("node type", 2), 2)
        e.hook(0x644620, log("node id", 2), 2)

    def reset(self, unit_type):
        """A unit of `unit_type` with a path, its guid 42."""
        e = self.e
        e.mu.mem_write(self.unit, bytes(0x200))
        e.w32(self.unit, unit_type)
        e.w32(self.unit + 0xC, 42)
        e.w32(self.unit + 0x2C, self.path)
        self.now = {"calls": []}

    def berserk(self, case, has_target=True):
        """One start: (return, the record, the calls after it)."""
        hit, calc1, calc2, calc4, etype, srcdam, listed = case
        e = self.e
        self.reset(0)
        until = FRAME + calc2 if calc2 > 0 else FRAME + 10
        self.now.update(target=has_target, hit=hit, calcs=(calc1, calc2, calc4), listed=listed, until=until, record=None)
        e.mu.mem_write(self.row + 0x1DC, bytes([etype]))
        e.mu.mem_write(self.row + 0x1A5, bytes([srcdam]))
        done = run_call(e, BERSERK, SKILL, 3, ecx=self.game, edx=self.unit)
        names = {self.statlist: "list", self.unit: "unit", self.game: "game", self.row: "row", 0x56E900: "remove"}
        calls = tuple(tuple(names.get(word, word) for word in call) for call in self.now["calls"] if call[0] != "element")
        return done, self.now["record"], calls, sum(call[0] == "element" for call in self.now["calls"])

    def whirl_end(self, case):
        """One end: (return, calls)."""
        unit_type, x, y, listed = case
        self.reset(unit_type)
        self.now["listed"] = listed
        done = run_call(self.e, WHIRL_END, 0x1234, SKILL, x, y, ecx=self.game, edx=self.unit)
        names = {self.statlist: "list", self.unit: "unit", self.path: "path"}
        return done, tuple(tuple(names.get(word, word) for word in call) for call in self.now["calls"])

    def leap_hit(self, has_target, has_node):
        """One hit: (return, calls)."""
        self.reset(1)
        e = self.e
        e.mu.mem_write(self.target, bytes(0x200))
        e.w32(self.target, 0)
        e.w32(self.target + 0xC, 7)
        done = run_call(e, LEAP_HIT, self.game, regs={"eax": self.target if has_target else 0, "ebx": self.node if has_node else 0, "edi": self.unit})
        names = {self.target: "target", self.unit: "unit", self.game: "game", self.node: "node"}
        return done, tuple(tuple(names.get(word, word) for word in call) for call in self.now["calls"])


def berserk_model(case, mutant=None):
    """The reading of FUN_005d97f0."""
    hit, calc1, calc2, calc4, etype, srcdam, listed = case
    landed = hit & 1
    converts = calc4 > 0 and etype
    record = (hit, ROW_FLAGS if landed else 0, calc1 if landed else 0, etype if landed and converts else 0,
              calc4 if landed and etype and (calc4 > 0 or mutant != "pct_only_when_positive") else 0, HIT_CLASS if landed else 0,   # +0x68 written even at 0 or less
              srcdam if srcdam or mutant == "srcdam_zero_kept" else 0x80)
    until = FRAME + (calc2 if calc2 > 0 or mutant == "no_minimum_length" else 10)
    calls = [] if listed and mutant != "refresh_adds_state" else [("new list",), ("list state", "list", STATE), ("list end", "list", "remove"),
                                                                 ("attach", "unit", "list", 1), ("state", "unit", STATE, 1)]
    calls += [("expire", "list", until), ("event", 0xC, until, 0, 0), ("aurastats", "row", SKILL, 3)]
    if mutant == "state_on_hit_only" and not landed:
        calls = []
    return 1, record, tuple(calls), int(bool(landed))


def whirl_model(case, mutant=None):
    """The reading of FUN_005d9460."""
    unit_type, x, y, listed = case
    monster = unit_type != 0 or mutant == "monster_mask_for_player"
    bits, mask = (0x100, 0x3C01) if monster else (0x80, 0x1C09)
    calls = [("node flags", 0x1234, 0), ("state off", 0), ("stop", SKILL)]
    if (x and y) or mutant == "unstamp_without_point":
        calls.append(("unstamp", 0x8888, x, y, 9, bits))
    calls += [("restamp", "path", bits), ("mask", "path", mask), ("state", "unit", STATE, 0)]
    if listed:
        calls += [("detach", "unit", "list"), ("free", "list")]
    return 1, tuple(calls)


def leap_model(has_target, has_node, mutant=None):
    """The reading of FUN_005d9c80."""
    if not (has_target and has_node):
        return 0, ()
    calls = [("swing stats", 4), ("swing", "unit", "game"), ("hit", "target", 0), ("node type", "node", 0), ("node id", "node", 7)]
    if mutant == "apply_before_swing":
        calls[1], calls[2] = calls[2], calls[1]
    return 1, tuple(calls)


def berserk_cases(count, rng):
    """Hits and misses, lengths either side of 0, converting or not."""
    for _ in range(count):
        yield (rng.choice((0, 1, 1, 1)), rng.randrange(0, 400), rng.choice((-5, 0, 1, 25, 75, 200)), rng.choice((-1, 0, 50, 100)),
               rng.choice((0, 4)), rng.choice((0, 64, 128)), int(rng.random() < 0.4))


def whirl_cases(count, rng):
    """A player or a monster, with and without the point to unmark."""
    for _ in range(count):
        yield rng.randrange(2), rng.choice((0, 500)), rng.choice((0, 600)), int(rng.random() < 0.5)


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    rng = random.Random(3)
    berserks = list(berserk_cases(2000, rng))
    whirls = list(whirl_cases(200, rng))
    leaps = [(True, True), (False, True), (True, False)]
    got_berserks = [game.berserk(case) for case in berserks]
    got_whirls = [game.whirl_end(case) for case in whirls]
    got_leaps = [game.leap_hit(*case) for case in leaps]
    wrong = [(c, g, berserk_model(c)) for c, g in zip(berserks, got_berserks) if g != berserk_model(c)]
    need(not wrong, f"Berserk differs from the reading: {wrong[:2]}")
    need(game.berserk(berserks[0], has_target=False) == (0, None, (), 0), "Berserk with no target")
    wrong = [(c, g, whirl_model(c)) for c, g in zip(whirls, got_whirls) if g != whirl_model(c)]
    need(not wrong, f"the Whirlwind's end differs from the reading: {wrong[:2]}")
    wrong = [(c, g, leap_model(*c)) for c, g in zip(leaps, got_leaps) if g != leap_model(*c)]
    need(not wrong, f"the leap's hit differs from the reading: {wrong[:2]}")
    print(f"ok: {len(berserks)} Berserk starts and one with no target, {len(whirls)} Whirlwind ends, {len(leaps)} leap hits")
    for mutant in MUTANTS:
        caught = sum(g != berserk_model(c, mutant) for g, c in zip(got_berserks, berserks))
        caught += sum(g != whirl_model(c, mutant) for g, c in zip(got_whirls, whirls))
        caught += sum(g != leap_model(*c, mutant) for g, c in zip(got_leaps, leaps))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def inc(count, seed):
    """Print the test's fixture: Berserk's calcs and what game.exe's start makes of them."""
    game = Game()
    print(f"// game.exe's FUN_005d97f0 (tools/emu/monsk_bar_skills.py inc {count} {seed}).")
    print("// { calc1, calc2, calc4, the record's damage %, its converted %, the state's frames }")
    print("constexpr BerserkCase kBerserkCases[] = {")
    for case in berserk_cases(count, random.Random(seed)):
        case = (1, case[1], case[2], case[3], 4, case[5], 0)
        _, record, calls, _ = game.berserk(case)
        frames = next(call[2] for call in calls if call[0] == "expire") - FRAME
        print(f"    {{ {case[1]}, {case[2]}, {case[3]}, {record[2]}, {record[4]}, {frames} }},")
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
