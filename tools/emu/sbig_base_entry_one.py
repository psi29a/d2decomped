# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00422c60 (sbig_base_entry_one) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sbig_base_entry_one.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00422c60

A number travels in EDI (sbig_set_one loads its argument into EDI and calls
here; sbig_pow_mod does the same when the modulus is empty). The struct keeps
its capacity at +0, used count at +4, its dword buffer at +8, its grow step
at +0xc and its first digit's index at +0x10 (source-sbig-arrays.md).

The stock body: n = [+0x10] + 1. When both caps (+4 and +0) are below n it
grows: the step comes from +0xc or, when that is 0, sbig_grow_step(n); size
is n rounded up to a multiple of the step; sbig_resize takes that size (one
stack word, ECX the number). Then +4 := n, then sbig_reserve(num, 0) — which
zero-fills the next entry and leaves used alone in practice — and finally the
buffer entry at index [+0x10] is set to 1. Callers treat that pair as making
the number one (source-sbig-api.md's sbig_set_one row). The oracle hooks all
three helpers as recorders, so no memory machinery runs, and checks the event
list plus the two writes it must leave behind.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x422C60
GROW_STEP = 0x4210A0       # sbig_grow_step(n), ECX the number, answer in EAX
RESIZE = 0x4216E0          # sbig_resize(num, size): one stack word after ECX setup
RESERVE = 0x421FE0         # sbig_reserve(num, 0): one stack word


class CaseFailure(Exception):
    pass


def step_of(case):
    """The grow step this case must end up using."""
    if case["step"]:
        return case["step"]
    return case["grow_answer"]                # the scripted sbig_grow_step answer


def size_for(n, step):
    """n rounded up to a multiple of the unsigned step (DIV wraps like the game)."""
    return n if n % step == 0 else (step - n % step) + n


def predict(case):
    """(events, memory expectations) from inputs only."""
    n = case["first"] + 1
    events = []
    grow = n > case["used"] and n > case["cap"]
    if grow:
        if not case["step"]:
            events.append(("grow_step", case["num"], n))
        events.append(("resize", case["num"], size_for(n, step_of(case))))
    events.append(("reserve", case["num"], 0))
    return events


def mutated_events(name, case):
    """A bent copy of the event list; each bend must diverge somewhere."""
    n = case["first"] + 1
    events = []
    grow = n > case["used"] and n > case["cap"]
    if name == "grow_gate_always":            # grow whatever the caps say
        grow = True
    if name == "reserve_with_one":            # reserve is asked for one entry
        arg = 1
    else:
        arg = 0
    if grow:
        if not case["step"]:
            events.append(("grow_step", case["num"], n))
        size = size_for(n, step_of(case))
        if name == "round_size_down":         # the multiple below instead of above
            rem = n % step_of(case)
            size = n - rem if rem else size
        events.append(("resize", case["num"], size))
    events.append(("reserve", case["num"], arg))
    return events


def mutated_memory(name, case):
    """Bent memory expectations (used count and the marked entry's value)."""
    n = case["first"] + 1
    used = case["first"] if name == "used_stays_at_first" else n
    value = 0 if name == "digit_not_marked" else 1
    return used, value


# Model defects; each must diverge from the real code on some fixed case.
MUTATIONS = {
    "grow_gate_always": "the grow runs whatever the caps say",
    "used_stays_at_first": "the used count stays at the first digit's index",
    "digit_not_marked": "the entry at the first digit's index keeps its old value",
    "reserve_with_one": "sbig_reserve is called with one instead of zero",
    "round_size_down": "the size rounds down to the step multiple below n",
}


class Rig:
    """Hooks the three helpers as recorders; grow_step answers from the case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.grow_answer = 1
        machine.hook(GROW_STEP, self.on_grow_step, 1)   # one stack word (n), ECX the number
        machine.hook(RESIZE, self.on_resize, 1)         # one stack word (size)
        machine.hook(RESERVE, self.on_reserve, 1)       # one stack word

    def reset(self):
        self.events = []

    def reg(self, e, name):
        import unicorn.x86_const as xc
        return e.mu.reg_read(getattr(xc, "UC_X86_REG_" + name))

    def on_grow_step(self, e):
        self.events.append(("grow_step", self.reg(e, "ECX"), e.arg(0)))
        return self.grow_answer

    def on_resize(self, e):
        self.events.append(("resize", self.reg(e, "ECX"), e.arg(0)))

    def on_reserve(self, e):
        self.events.append(("reserve", self.reg(e, "ECX"), e.arg(0)))


def scenario(machine, rig, case):
    """Script the number's fields; a fresh buffer of dwords per case."""
    machine.w32(case["num"] + 0x0, case["cap"])
    machine.w32(case["num"] + 0x4, case["used"])
    machine.w32(case["num"] + 0x8, case["buf"])
    machine.w32(case["num"] + 0xc, case["step"])
    machine.w32(case["num"] + 0x10, case["first"])
    for i, value in enumerate(case["buffer"]):
        machine.w32(case["buf"] + 4 * i, value)
    rig.grow_answer = case["grow_answer"]


def check_case(machine, rig, case):
    want_events = predict(case)                    # from inputs, before the call
    scenario(machine, rig, case)
    rig.reset()
    machine.call(ADDR, regs={"EDI": case["num"]})
    got = list(rig.events)
    diffs = []
    if got != want_events:
        diffs.append(f"events {got}, the model expects {want_events}")
    used_after = machine.r32(case["num"] + 0x4)
    if used_after != case["first"] + 1:
        diffs.append(f"+4 holds {used_after:#x}, the model says {case['first'] + 1:#x}")
    marked = machine.r32(case["buf"] + 4 * case["first"])
    if marked != 1:
        diffs.append(f"the entry at +0x10 holds {marked:#x}, the model says 1")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def mutated_check(machine, rig, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    want_events = mutated_events(name, case)
    want_used, want_marked = mutated_memory(name, case)
    scenario(machine, rig, case)
    rig.reset()
    machine.call(ADDR, regs={"EDI": case["num"]})
    got = list(rig.events)
    used_after = machine.r32(case["num"] + 0x4)
    marked = machine.r32(case["buf"] + 4 * case["first"])
    if (got, used_after, marked) == (want_events, want_used, want_marked):
        return None
    return (f"the real run gave events {got}, +4 {used_after:#x} and the entry "
            f"{marked:#x}; the bent model says {want_events}, +4 {want_used:#x} and {want_marked:#x}")


NUM = 0x2A100000          # a number block this test scripts itself in main()
BUF = 0x2B100000          # its dword buffer
# Fixed scenarios: no grow, the full grow with a zero step, and gates crossed.
FIXED_CASES = [
    {"cap": 8, "used": 8, "step": 4, "first": 3, "grow_answer": 1, "buffer": [0] * 8},
    {"cap": 2, "used": 1, "step": 0, "first": 5, "grow_answer": 7, "buffer": [0] * 8},
    {"cap": 9, "used": 6, "step": 3, "first": 8, "grow_answer": 2, "buffer": [7] * 8},
    {"cap": 4, "used": 4, "step": 1, "first": 0, "grow_answer": 1, "buffer": [9, 0, 0, 0]},
]


def make_case(rng):
    first = rng.randrange(0, 8)
    return {"cap": rng.choice((rng.randrange(0, 9), first + 2)),
            "used": rng.randrange(0, 9),
            "step": rng.choice((0, rng.randrange(1, 7))),
            "first": first,
            "grow_answer": rng.randrange(1, 7),
            "buffer": [rng.randrange(256) for _ in range(8)]}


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
    rig = Rig(machine)
    machine.mu.mem_write(NUM, b"\x00" * 0x20)      # the scripted number block
    machine.mu.mem_write(BUF, b"\x00" * 0x20)      # its dword buffer

    rng = random.Random(args.seed)
    cases = []
    for fixed in FIXED_CASES:
        made = dict(fixed)
        made["num"], made["buf"] = NUM, BUF
        cases.append(made)
    while len(cases) < args.count:
        made = make_case(rng)
        made["num"], made["buf"] = NUM, BUF
        cases.append(made)

    for index, case in enumerate(cases):
        try:
            check_case(machine, rig, case)
        except CaseFailure as e:
            raise SystemExit(f"case {index}: FAIL: {e}") from None
    print(f"ok: {len(cases)} calls of FUN_00422c60")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(cases):
            problem = mutated_check(machine, rig, name, case)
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