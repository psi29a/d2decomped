# SPDX-License-Identifier: GPL-3.0-or-later
"""DiabRun's do (srvdofunc 103, FUN_005cd380), run by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python monsk_diab_run.py --mutation-check
    uv run python monsk_diab_run.py inc 40 1 > ../../tests/diab_run_cases.inc

The skill row's Param2..6, hit flags and hit class are written by the oracle; calc1 is answered per case. Hooked, arguments checked: the skill
instance FUN_00620250 and its flags FUN_006446a0 / FUN_00644660, the sequence frame and event FUN_00621810, the
frame set FUN_006212c0, calc evaluation FUN_00646ca0, the stat reads FUN_00625480, the path calls FUN_00648690 /
FUN_00648cf0 / FUN_00649970, the target FUN_006444a0 / FUN_006444d0 / FUN_00552f60, reach FUN_00622c40 and the
strike FUN_0056e680, FUN_0056e170, FUN_0056e0c0, FUN_0057c6c0, FUN_0057cee0. The two record builders that draw a
monster's critical hit, FUN_0057b7d0 and FUN_0056b9c0, stop the run if reached. FUN_00483360 (muldiv) is real.

Not covered: the path finding and the run's end (FUN_00649970), the sequence's event column, the strike's rolls
and reductions (rules' own oracles), the start.

A case line is `record_flags frame event calc1 stat43 reach hit dead`.
"""
# gaps-runs: 005cd380
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import drlg
import emu

DO = 0x5CD380
DIAB_RUN = 169
P2, P3, P4, P5, P6 = 14, 5, 13, 16, 6                 # DiabRun's Param2..6 in Skills.txt
ROW_FLAGS = 0x4000                                    # made up: the row's hit flags (+0x130)
MUTANTS = ("unscaled_velocity", "no_velocity_floor", "no_reach_test", "any_event", "no_add_flag", "stop_first")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"monsk_diab_run: {what}")


def run_call(e, addr, *args, **registers):
    """e.call with a cap, checked to have come back."""
    result = e.call(addr, *args, limit=2_000_000, **registers)
    need(e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC, f"{addr:x} did not return")
    return result


class Game:
    """game.exe with its tables loaded, a monster, and the do's callees hooked."""

    def __init__(self):
        """Check the row and plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        row = self.row = e.r32(tables + 0xB98) + DIAB_RUN * 0x23C
        need(e.r32(tables + 0xBA0) > DIAB_RUN, "skills not loaded")
        for offset, value in ((0x130, ROW_FLAGS), (0x134, 0), (0x138, 0x5A5A), (0x14C, P2), (0x150, P3), (0x154, P4), (0x158, P5), (0x15C, P6)):
            e.w32(row + offset, value)
        self.game, self.unit, self.path, self.node, self.target = (e.alloc(0x200) for _ in range(5))
        self.now = {}

        def regs(e):
            """ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def log(name, nargs, result=lambda e: 0):
            """A hook that records (name, stack args) and answers result(e)."""
            def run(e):
                """Record the call."""
                self.now["calls"].append((name, *(e.arg(k) for k in range(nargs))))
                return result(e)
            return run

        def frame(e):
            """FUN_00621810: the sequence's frame."""
            need(e.arg(0) == self.unit, "frame unit")
            e.w32(e.arg(1), self.now["case"][1])
            e.w32(e.arg(2), 0)
            return 0

        def target(e):
            """FUN_00552f60: the unit named by the record's type and id."""
            need(regs(e) == (self.game, 77) and e.arg(0) == 1, "target lookup")
            return self.target

        def to_hit(e):
            """FUN_0056e680: the record's hit bit."""
            need(regs(e) == (self.game, self.unit), "to-hit context")
            need((e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(5)) == (self.target, self.row, DIAB_RUN, 3, 0), "to-hit args")
            self.now["calls"].append(("tohit",))
            e.w32(e.arg(4) + 4, self.now["case"][6])
            return 0

        def strike(name):
            """FUN_0056e170 / FUN_0056e0c0: physical and element into the record."""
            def run(e):
                """Check the unit and keep the record's flags."""
                need(regs(e)[0] == self.unit and (e.arg(0), e.arg(1)) == (DIAB_RUN, 3), f"{name} args")
                self.now["calls"].append((name, e.r32(regs(e)[1])))
                return 0
            return run

        def apply(e):
            """FUN_0057c6c0: the record on the target."""
            need(regs(e) == (self.game, self.unit) and (e.arg(0), e.arg(1)) == (self.target, 1), "apply args")
            self.now["calls"].append(("apply",))
            return 0

        def after(e):
            """FUN_0057cee0: the record's reactions, its death bit set."""
            need(regs(e) == (self.game, self.unit) and e.arg(0) == self.target, "reaction args")
            self.now["calls"].append(("after", e.r32(e.arg(1) + 4) & 0xFFFF))
            return 0

        def stat(e):
            """FUN_00625480: velocitypercent of the runner, life of the target."""
            unit, stat_id, layer = e.arg(0), e.arg(1), e.arg(2)
            need(layer == 0 and (unit, stat_id) in ((self.unit, 0x43), (self.target, 6)), f"stat {stat_id:x}")
            return self.now["case"][4] if stat_id == 0x43 else int(not self.now["case"][7])

        def calc(e):
            """FUN_00646ca0: calc1."""
            need(tuple(e.arg(k) for k in range(4)) == (self.unit, e.r32(self.row + 0x138), DIAB_RUN, 3), "calc args")
            return self.now["case"][3]

        def reach(e):
            """FUN_00622c40: in melee reach."""
            need(tuple(e.arg(k) for k in range(3)) == (self.unit, self.target, 0), "reach args")
            self.now["calls"].append(("reach",))
            return self.now["case"][5]

        def forbidden(name):
            """A record builder with a critical draw: the do must not reach it."""
            def run(e):
                """Fail."""
                raise SystemExit(f"monsk_diab_run: {name} reached")
            return run

        def of(owner, what, answer):
            """A getter on `owner` (the unit or its skill instance), answering answer()."""
            def run(e):
                """Check whose."""
                need(e.arg(0) == owner, what)
                return answer()
            return run

        e.hook(0x620250, of(self.unit, "skill instance unit", lambda: self.node), 1)
        e.hook(0x6446A0, of(self.node, "flags node", lambda: self.now["case"][0]), 1)
        e.hook(0x644660, log("flags", 2), 2)
        e.hook(0x621810, frame, 3)
        e.hook(0x6212C0, log("frame", 2), 2)
        e.hook(0x646CA0, calc, 4)
        e.hook(0x625480, stat, 3)
        e.hook(0x648690, log("velocity", 2), 4)
        e.hook(0x648CF0, log("pathtype", 2), 2)
        e.hook(0x649970, log("path", 3), 3)
        e.hook(0x6444A0, of(self.node, "target type node", lambda: 1), 1)
        e.hook(0x6444D0, of(self.node, "target id node", lambda: 77), 1)
        e.hook(0x552F60, target, 1)
        e.hook(0x622C40, reach, 3)
        e.hook(0x56E680, to_hit, 6)
        e.hook(0x56E170, strike("physical"), 2)
        e.hook(0x56E0C0, strike("element"), 2)
        e.hook(0x57C6C0, apply, 3)
        e.hook(0x57CEE0, after, 2)
        e.hook(0x57B7D0, forbidden("FUN_0057b7d0"), 0)
        e.hook(0x56B9C0, forbidden("FUN_0056b9c0"), 0)

    def answer(self, case):
        """One run of the do: (return, the calls and writes)."""
        e = self.e
        e.mu.mem_write(self.unit, bytes(0x200))
        e.w32(self.unit, 1)
        e.w32(self.unit + 0x2C, self.path)
        e.mu.mem_write(self.unit + 0x4E, bytes([case[2]]))
        self.now = {"case": case, "calls": []}
        done = run_call(e, DO, DIAB_RUN, 3, ecx=self.game, edx=self.unit)
        calls = []
        for call in self.now["calls"]:
            if call[0] == "path":
                need(call[1:3] == (self.path, self.unit), "path args")
                calls.append(("path", call[3]))
            elif call[0] in ("flags", "pathtype", "velocity", "frame"):
                need(call[1] == {"flags": self.node, "frame": self.unit}.get(call[0], self.path), f"{call[0]} on {call[1]:x}")
                calls.append((call[0], call[2]))
            else:
                calls.append(call)
        return done, e.r32(self.unit + 0x48), e.read(self.unit + 0x4E, 1)[0], tuple(calls)


def model(case, row_flags, mutant=None):
    """The reading, as the same tuple answer() gives."""
    record, frame, event, calc1, stat43, reach, hit, dead = case
    over = record & 2 and not (mutant == "stop_first" and frame == P3)
    if over:
        return 1, None, event, (("flags", 0), ("frame", P2))
    if frame == P3:
        base = calc1 << 8
        if mutant != "no_velocity_floor":
            base = max(base, 0x100)
        velocity = base if mutant == "unscaled_velocity" else int(base * stat43 / 100)
        return 1, 0, event, (("velocity", velocity & 0xFFFFFFFF), ("pathtype", 1), ("path", 0), ("flags", 1))
    if frame == P4:
        return 1, None, event, (("frame", P6),)
    if not (event == 1 or mutant == "any_event" and event):
        return 1, 0, event, ()
    calls = [("reach",)]
    if not reach and mutant != "no_reach_test":
        return 1, 0, event, tuple(calls)
    calls.append(("tohit",))
    if hit & 1:
        flags = row_flags if mutant == "no_add_flag" else row_flags | 0x20
        calls += [("physical", flags), ("element", flags), ("apply",), ("after", hit | (2 if dead else 0))]
    return 1, 0, 0, tuple(calls)


def differs(got, want):
    """Whether game.exe's answer leaves the model's (None: a row value, not compared)."""
    return any(w is not None and g != w for g, w in zip(got, want))


def gen(count, seed):
    """Cases over every branch."""
    rng = random.Random(seed)
    for _ in range(count):
        yield (2 if rng.random() < 0.1 else 0, rng.choice((P3, P4, 18, 18, 18, 7)), rng.choice((0, 1, 1, 2)),
               rng.choice((-3, 0, 1, 20, 45)), rng.choice((0, 25, 50, 75, 100, 150)), int(rng.random() < 0.7),
               int(rng.random() < 0.8), int(rng.random() < 0.2))


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    row_flags = ROW_FLAGS
    cases = list(gen(3000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c, row_flags)) for c, g in zip(cases, got) if differs(g, model(c, row_flags))]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} DiabRun do calls")
    for mutant in MUTANTS:
        caught = sum(differs(g, model(c, row_flags, mutant)) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def inc(count, seed):
    """Print the test's fixture: calc1, velocitypercent and the velocity game.exe sets."""
    game = Game()
    rng = random.Random(seed)
    print(f"// game.exe's FUN_005cd380 (tools/emu/monsk_diab_run.py inc {count} {seed}).")
    print("// { calc1, velocitypercent (stat 0x43), the velocity it puts on the path }")
    print("constexpr RunCase kRunCases[] = {")
    for _ in range(count):
        calc1, stat43 = rng.choice((1, 10, 20, 33)), rng.choice((25, 50, 75, 90, 100, 120))
        calls = game.answer((0, P3, 0, calc1, stat43, 1, 1, 0))[3]
        need(calls[0][0] == "velocity", "no velocity")
        print(f"    {{ {calc1}, {stat43}, {calls[0][1]} }},")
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
