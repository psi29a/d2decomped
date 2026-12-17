# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0044e040 (tick_window_check) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python tick_window_check.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044e040

FUN_0044e040 checks whether a tick window is still open. The fastcall
argument is ECX: a pair of dwords, the window start at +0 and the duration
at +4. The body ends on a bare RET with no frame of its own.

A duration of 0 answers 0 with the pair left as it came in and GetTickCount
not called. Otherwise the body calls GetTickCount ([0x6cc260]) and forms
end = (start + duration) & 0xFFFFFFFF. A tick at or past end (unsigned)
zeroes both words of the pair and answers 0; a tick below end keeps the
pair and answers 1. The keep path then computes base - tick + duration,
which is end - tick and so nonzero for any tick below end. EDX carries
the duration on the two paths that call GetTickCount and stays 0 on the
short path; ECX comes back holding the same value as EAX.

XrefsTo measured two call sites (2026-12-17), both against the global pair
at 0x7a0684: FUN_0044e380 (the disconnect, which then restarts the window
with a fresh tick and 0x9c4 = 2500 ms at 0x7a0688) returns early while the
window is open, and FUN_0044f360 skips its leaving-thread setup once the
window has closed. See docs/research/re/loading-screen.md:120.

The oracle takes the GetTickCount slot over and scripts the pair and the
tick per case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44E040
TICK_IMPORT = 0x6CC260                 # the GetTickCount import slot
LIMIT = 200
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000   # entry ESP sits 4 below; bare RET


def s32(v):
    """The signed view of a 32-bit word, for the signed-compare bend."""
    return v - 0x100000000 if v >= 0x80000000 else v


class Rig:
    """Takes the GetTickCount slot over and scripts the tick it returns."""

    def __init__(self, machine):
        self.machine = machine
        self.tick = 0
        self.calls = 0
        stand = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[stand] = ("GetTickCount", self.on_tick)
        machine.w32(TICK_IMPORT, stand)

    def on_tick(self, machine):
        """GetTickCount: the scripted tick; no stack args."""
        self.calls += 1
        return (self.tick, 0)


def scenario(machine, case, rig):
    """Script the pair and the tick; the pair starts out holding the case."""
    obj = machine.alloc(0x10)
    machine.w32(obj, case["base"])
    machine.w32(obj + 4, case["duration"])
    rig.tick = case["tick"]
    rig.calls = 0
    case["obj"] = obj


def predict(case):
    """What must happen, from inputs only."""
    base, duration, tick = case["base"], case["duration"], case["tick"]
    if duration == 0:
        return ("done", 0, base, duration, False)
    end = (base + duration) & 0xFFFFFFFF
    if tick >= end:
        return ("done", 0, 0, 0, True)
    return ("done", 1, base, duration, True)


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    base, duration, tick = case["base"], case["duration"], case["tick"]
    if name == "zero_duration_returns_one":          # a 0 duration answers 1
        if duration == 0:
            return ("done", 1, base, duration, False)
        return predict(case)
    if name == "zero_duration_clears":               # a 0 duration clears the pair
        if duration == 0:
            return ("done", 0, 0, 0, False)
        return predict(case)
    if name == "zero_duration_calls_tick":           # a 0 duration still reads the tick
        if duration == 0:
            return ("done", 0, base, duration, True)
        return predict(case)
    want = predict(case)
    end = (base + duration) & 0xFFFFFFFF
    if name == "window_inverted":                    # the open side flips to the closed side
        if duration != 0 and tick < end:
            return ("done", 0, 0, 0, True)
        if duration != 0 and tick >= end:
            return ("done", 1, base, duration, True)
        return want
    if name == "equal_takes_open_path":              # a tick at end keeps the pair
        if duration != 0 and tick == end:
            return ("done", 1, base, duration, True)
        return want
    if name == "compare_signed":                     # the tick and end compare as signed
        if duration != 0 and s32(tick) < s32(end):
            return ("done", 1, base, duration, True)
        if duration != 0 and s32(tick) >= s32(end):
            return ("done", 0, 0, 0, True)
        return want
    if name == "end_is_base_only":                   # the duration drops out of the bound
        if duration != 0 and tick < base:
            return ("done", 1, base, duration, True)
        if duration != 0 and tick >= base:
            return ("done", 0, 0, 0, True)
        return want
    if name == "answer_inverted":                    # the answer flips
        return ("done", 1 - want[1], want[2], want[3], want[4])
    if name == "fields_kept_on_clear":               # the clear path leaves the pair
        if want == ("done", 0, 0, 0, True):
            return ("done", 0, base, duration, True)
        return want
    if name == "clear_writes_one":                   # the clear path writes 1s
        if want == ("done", 0, 0, 0, True):
            return ("done", 0, 1, 1, True)
        return want
    if name == "keep_double_counts_duration":        # the keep path reads the sum as end - tick + duration
        if duration != 0 and tick < end and ((end - tick + duration) & 0xFFFFFFFF) == 0:
            return ("done", 0, base, duration, True)
        return want
    if name == "keep_answer_is_the_sum_check":       # the keep path answers 0 even when the sum is nonzero
        if duration != 0 and tick < end:
            return ("done", 0, base, duration, True)
        return want


MUTATIONS = {
    "zero_duration_returns_one": "a duration of 0 answers 1 instead of 0",
    "zero_duration_clears": "a duration of 0 clears the pair instead of leaving it",
    "zero_duration_calls_tick": "a duration of 0 reads GetTickCount instead of skipping the call",
    "window_inverted": "the open and closed sides of the window swap",
    "equal_takes_open_path": "a tick exactly at the end keeps the pair instead of clearing it",
    "compare_signed": "the tick and end compare as signed values",
    "end_is_base_only": "the bound is the start instead of the start plus the duration",
    "answer_inverted": "the answer flips",
    "fields_kept_on_clear": "the clear path leaves the pair in place",
    "clear_writes_one": "the clear path writes 1s instead of zeros",
    "keep_double_counts_duration": "the keep path reads the closing sum as end - tick + duration and answers 0 on it",
    "keep_answer_is_the_sum_check": "the keep path answers 0 even when the closing sum is nonzero",
}


def make_case(rng):
    pick = rng.randrange(6)
    if pick == 0:
        base = rng.randrange(0, 0x100000)
        duration = rng.randrange(0, 5001)
    elif pick == 1:
        base = rng.randrange(0, 0x100000)
        duration = 0
    elif pick == 2:                                  # the wrapped-end region
        base = rng.randrange(0xFFFFF000, 0x100000000)
        duration = rng.randrange(1, 0x10000)
    elif pick == 3:                                  # the sum-zero region
        base = rng.randrange(0, 0x10000)
        duration = rng.choice((0x80000000, 0x7FFFFFFF, 0x80000001))
    elif pick == 4:
        base = rng.randrange(0, 0x100000000)
        duration = rng.randrange(0, 0x1000000)
    else:
        base = rng.randrange(0, 0x10000)
        duration = rng.randrange(1, 5001)
    end = (base + duration) & 0xFFFFFFFF
    tick = rng.choice((rng.randrange(0, 0x1000000), end, (end - 1) & 0xFFFFFFFF,
                       (end + 1) & 0xFFFFFFFF, rng.randrange(0, 0x100000000),
                       (end + duration) & 0xFFFFFFFF))
    return {"base": base, "duration": duration, "tick": tick}


FIXED_CASES = [
    {"base": 100000, "duration": 2500, "tick": 101000},    # inside the window: keep, 1
    {"base": 100000, "duration": 2500, "tick": 102500},    # a tick at the end: clear, 0
    {"base": 100000, "duration": 2500, "tick": 102501},    # one past the end: clear, 0
    {"base": 1234, "duration": 0, "tick": 999999},         # a 0 duration: 0, no call, pair left
    {"base": 0, "duration": 5, "tick": 0xFFFFFFF0},        # unsigned past the end: clear, 0
    {"base": 100000, "duration": 2500, "tick": 102499},    # the last tick below the end: keep, 1
    {"base": 0xFFFFFFFF, "duration": 2, "tick": 0},        # the end wraps to 1: keep, 1
    {"base": 0, "duration": 0x80000000, "tick": 0},        # the double-counted-sum trap: keep, 1
    {"base": 0x80000000, "duration": 0x80000002, "tick": 2},  # wrapped end below the start: clear, 0
]


def describe(outcome):
    kind, answer, base_after, duration_after, called = outcome
    state = "the pair kept" if (base_after, duration_after) != (0, 0) else "the pair cleared"
    return (f"answer {answer}, {state}, GetTickCount "
            + ("called" if called else "not called"))


def run(machine, case, rig):
    """One call. Returns the left-behind state."""
    mu = machine.mu
    machine.call(FUNC, ecx=case["obj"], limit=LIMIT,
                 regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
    return {"eax": mu.reg_read(UC_X86_REG_EAX), "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX), "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI), "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP), "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP)}


def check_case(machine, case, rig):
    scenario(machine, case, rig)
    want = predict(case)
    got = run(machine, case, rig)
    diffs = []
    outcome = ("done", got["eax"], machine.r32(case["obj"]),
               machine.r32(case["obj"] + 4), rig.calls != 0)
    if outcome != want:
        diffs.append(f"the run gave {describe(outcome)}, the model says {describe(want)}")
    want_edx = case["duration"] if want[4] else 0
    if got["edx"] != want_edx:
        diffs.append(f"EDX came back {got['edx']:#010x}, want {want_edx:#010x}")
    if got["ecx"] != want[1]:
        diffs.append(f"ECX came back {got['ecx']:#010x}, want the answer {want[1]:#x}")
    for name, keep in (("ebx", EBX_KEEP), ("esi", ESI_KEEP), ("edi", EDI_KEEP)):
        if got[name] != keep:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {keep:#010x}")
    if got["ebp"] != 0:
        diffs.append(f"EBP came back {got['ebp']:#010x}, want 0")
    if got["esp"] != FINAL_ESP:
        diffs.append(f"ESP came back {got['esp']:#010x}, want {FINAL_ESP:#010x}")
    if got["eip"] != emu.RET_MAGIC:
        diffs.append(f"EIP came back {got['eip']:#010x}, want {emu.RET_MAGIC:#010x}")
    if diffs:
        raise SystemExit(f"case FAIL: {'; '.join(diffs)}")


def mutated_check(machine, name, case, rig):
    """One bent-expectation run against the real function; None when it matches."""
    scenario(machine, case, rig)
    bent = mutated_predict(name, case)
    got = run(machine, case, rig)
    outcome = ("done", got["eax"], machine.r32(case["obj"]),
               machine.r32(case["obj"] + 4), rig.calls != 0)
    if outcome == bent:
        return None
    return f"the real run gave {describe(outcome)}, the bent model says {describe(bent)}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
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
        try:
            check_case(machine, case, Rig(machine))
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} tick_window_check")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            rig = Rig(machine)
            problem = mutated_check(machine, name, case, rig)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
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