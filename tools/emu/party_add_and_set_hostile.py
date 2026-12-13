# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005a60e0 (party_add_and_set_hostile) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python party_add_and_set_hostile.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005a60e0

FUN_005a60e0 takes the self unit in ECX, the other unit in EDX and one stack
pointer X; `ret 4`. It adds the pair to the party relation list with
`FUN_0055b140` (register arguments preserved, X on the stack), then stamps
the hostile bit on: `FUN_0055b260` with the same registers and the stack
words X, 8 (mask), 1 (on). It returns no value. party.md documents the pair
as the one-way hostile setter that d2d_party_hostile_check calls twice with
the operands swapped.

A null other unit or a nonzero first dword of it raises the stock fatal
assert (id 0x24, message at 0x6cc837) and must not terminate the run; the
oracle hooks the three error/exit calls on that path so the abort is
observed as an event instead. Both internal callees are hooked with
recorders, so this test checks the forwarded registers and stack words of
each call rather than their internals (covered by party's own oracles).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5A60E0
ADD = 0x55B140                # party relation add (registers + one stack word)
SET_RELATION = 0x55B260       # party relation set/clear bits (registers + three words)
ASSERT_ALLOC = 0x408090       # assert context allocation, id first
ASSERT_REPORT = 0x408A60      # message reporting, then the exit call follows
EXIT_CALL = 0x681E09          # never returns in the stock image


class FatalAssertPath(Exception):
    pass


class CaseFailure(Exception):
    pass


def predict(case):
    """What must happen, from inputs only: ('abort',) or the event list."""
    if case["other"] == 0 or case["other_word"] != 0:
        return ("abort",)
    events = [("add", case["self"], case["other"], case["x"]),
              ("set", case["self"], case["other"], case["x"], 8, 1)]
    return events


def mutated_events(name, case):
    """A bent copy of the event list; each bend must diverge somewhere."""
    if name == "add_call_dropped":                 # only the stamp survives
        return [("set", case["self"], case["other"], case["x"], 8, 1)]
    add_ev = ("add", case["self"], case["other"], case["x"])
    set_ev = ("set", case["self"], case["other"], case["x"], 8, 1)
    if name == "stamp_mask_zeroed":                # the mask word is 0
        set_ev = ("set", case["self"], case["other"], case["x"], 0, 1)
    elif name == "stamp_turned_off":               # on becomes 0
        set_ev = ("set", case["self"], case["other"], case["x"], 8, 0)
    elif name == "operands_swapped_on_stamp":      # self and other exchange places
        set_ev = ("set", case["other"], case["self"], case["x"], 8, 1)
    return [add_ev, set_ev]


# Model defects; each must diverge from the real code on some case.
MUTATIONS = {
    "add_call_dropped": "the relation add never runs",
    "stamp_mask_zeroed": "the stamped mask word is 0 instead of 8",
    "stamp_turned_off": "the stamp carries on=0 instead of 1",
    "operands_swapped_on_stamp": "self and other swap places in the stamp call",
}


class Rig:
    """Hooks both internals as recorders plus the fatal path."""

    def __init__(self, machine):
        self.events = []
        self.aborted = False
        machine.hook(ADD, self.on_add, 1)          # one stack word (x), callee pops it
        machine.hook(SET_RELATION, self.on_set, 3)  # three stack words, callee pops them
        # The two assert-path callees clean nothing themselves (plain RETs); the
        # real code's ADD ESP runs after them.
        machine.hook(ASSERT_ALLOC, self.noop, 0)
        machine.hook(ASSERT_REPORT, self.noop, 0)
        machine.hook(EXIT_CALL, self.on_exit, 0)

    def reg(self, e, name):
        import unicorn.x86_const as xc
        return e.mu.reg_read(getattr(xc, "UC_X86_REG_" + name))

    def stack_word(self, e, index):
        return e.r32(self.reg(e, "ESP") + 4 + 4 * index)

    def on_add(self, e):
        self.events.append(("add", self.reg(e, "ECX"), self.reg(e, "EDX"),
                            self.stack_word(e, 0)))

    def on_set(self, e):
        self.events.append(("set", self.reg(e, "ECX"), self.reg(e, "EDX"),
                            self.stack_word(e, 0), self.stack_word(e, 1),
                            self.stack_word(e, 2)))

    def noop(self, e):
        return 0

    def on_exit(self, e):
        self.aborted = True
        raise FatalAssertPath()


def scenario(machine, case):
    """Script the other unit's first dword when it is a real pointer."""
    if case["other"] != 0 and case["other_word"] != 0:
        machine.w32(case["other"], case["other_word"])


def check_case(machine, case, rig):
    scenario(machine, case)
    want = predict(case)                        # from inputs, before the call

    try:
        machine.call(ADDR, case["x"], ecx=case["self"], edx=case["other"])
        returned_normally = True
    except FatalAssertPath:
        returned_normally = False

    diffs = []
    if want[0] == "abort":
        if returned_normally or not rig.aborted:
            diffs.append(f"the fatal path ran (returned={returned_normally}, aborted={rig.aborted}), the model says abort")
        if rig.events:
            diffs.append("an internal call ran before the assert fired")
    else:
        if returned_normally is False:
            diffs.append("the run took the fatal path, the model says a normal return")
        got = rig.events
        if got != want:
            diffs.append(f"events {got}, the model expects {want}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def make_case(rng):
    other_word = 0
    other = rng.choice((rng.randrange(0x20000000, 0x30000000), 0))
    if other != 0 and rng.random() < 0.15:
        other_word = rng.randrange(1, 8)        # the assert's second condition
    return {"self": rng.randrange(0x20000000, 0x30000000),
            "other": other, "other_word": other_word,
            "x": rng.choice((rng.randrange(0x20000000, 0x30000000), 0))}


# Fixed scenarios: the normal stamping pair plus both fatal conditions.
FIXED_CASES = [
    {"self": 0x2A100000, "other": 0x2B100000, "other_word": 0, "x": 0x2C100000},
    {"self": 0x2A200000, "other": 0,           "other_word": 0, "x": 0x2C200000},   # null other
    {"self": 0x2A300000, "other": 0x2B300000, "other_word": 6,  "x": 0x2C300000},   # nonzero word
    {"self": 0, "other": 0x2B400000, "other_word": 0, "x": 0},                      # null self and x pass through
]


def mutated_check(machine, name, case, rig):
    """One bent-expectation run against the real function; None when it matches."""
    scenario(machine, case)
    try:
        machine.call(ADDR, case["x"], ecx=case["self"], edx=case["other"])
    except FatalAssertPath:
        pass
    got = rig.events
    bent = mutated_events(name, case)
    if predict(case)[0] == "abort":
        return None                              # the bends only touch the normal path
    return None if got == bent else f"events {got}, the bent model says {bent}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        rig = Rig(machine)
        try:
            check_case(machine, case, rig)
        except CaseFailure as e:
            raise SystemExit(f"case {index}: FAIL: {e}") from None
    print(f"ok: {len(cases)} calls of FUN_005a60e0")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(cases):
            rig = Rig(machine)
            problem = mutated_check(machine, name, case, rig)
            if problem is not None:
                caught_at = f"case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()