# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0052da90 (server_record_unlock) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python server_record_unlock.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052da90

FUN_0052da90 is the generic unlock of net-join.md's "More Game.cpp functions"
table: ECX a record, +0x18 its CRITICAL_SECTION pointer. Null record and null
lock report lines 0x1063 and 0x1064 on their own fatal tail (report, exit(-1),
no return); a held lock goes to LeaveCriticalSection through the import at
0x6cc214 and the function returns. Its twin FUN_0052df40 (server_game_unlock,
frontier-ring.md) has the same body but takes its record from DAT_00882d34,
and shares both fatal lines.

The oracle watches an event log: the formatter line constant, the report
(text and site), exit's code, and the pointer LeaveCriticalSection receives —
its import slot is replaced by name so the real kernel call never runs. Fixed
cases walk a null record, a held lock (sentinels at +0x18 and +0x1c) and a
null lock; each planted defect diverges on at least one of them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x52DA90
FORMATTER = 0x408090                        # FUN_00408090: the line constant in, a site dword out
REPORT = 0x408A60                           # FUN_00408a60(text, site): the fatal report
EXIT = 0x681E09                             # FUN_00681e09(code): the game's exit path
TEXT = 0x6CC837                             # DAT_006cc837, the empty string
SITE_FAKE = 0x1234                          # what the hooked formatter hands back as a site
LINE_NULL = 0x1063                          # the null record's fatal line
LINE_NOLOCK = 0x1064                        # the null lock's fatal line (same tail)
EXIT_CODE = 0xFFFFFFFF                      # exit(-1), as an unsigned dword
REC_SIZE = 0x20
LOCK_FIELD = 0x18                           # the CRITICAL_SECTION pointer
BAD_FIELD = 0x1C                            # the next dword, a sentinel for the offset mutant


class CaseFailure(Exception):
    pass


class World:
    def __init__(self, machine):
        self.machine = machine
        self.events = []                    # ("fmt", line) / ("report", text, site) / ("exit", code) / ("leave", cs)
        self.exited = False
        machine.hook(FORMATTER, self._fmt, 1)
        machine.hook(REPORT, self._report, 0)
        machine.hook(EXIT, self._exit, 0)
        found = False
        for a, (name, _) in list(machine.slots.items()):
            if name == "LeaveCriticalSection":
                machine.slots[a] = ("leave_cs", lambda e: (self._leave(e), 1))
                found = True
        if not found:
            raise SystemExit("emu: no LeaveCriticalSection import thunk to observe")

    def _fmt(self, e):
        self.events.append(("fmt", e.arg(0)))
        return SITE_FAKE

    def _report(self, e):
        self.events.append(("report", e.arg(0), e.arg(1)))
        return 0

    def _exit(self, e):
        self.exited = True
        self.events.append(("exit", e.arg(0)))
        e.mu.emu_stop()
        return 0

    def _leave(self, e):
        self.events.append(("leave", e.arg(0)))
        return 0


def build_ctx(machine, kind, lock, other):
    if kind == "null":
        return {"rec": 0}
    rec = machine.alloc(REC_SIZE)
    machine.mu.mem_write(rec, b"\xEE" * REC_SIZE)
    machine.w32(rec + LOCK_FIELD, lock & 0xFFFFFFFF)
    machine.w32(rec + BAD_FIELD, other & 0xFFFFFFFF)
    return {"rec": rec, "lock": lock & 0xFFFFFFFF, "other": other & 0xFFFFFFFF}


def predict(ctx, mutation):
    """What a model of this entry emits as its event log for one case; `mutation`
    bends the logic and must diverge on some fixed case."""
    events = []
    line_null, line_nolock = LINE_NULL, LINE_NOLOCK
    if mutation == "lines_swapped":
        line_null, line_nolock = line_nolock, line_null
    if ctx["rec"] == 0:
        # a null record never reaches memory; the field mutant keeps its path
        events += [("fmt", line_null), ("report", TEXT, SITE_FAKE)]
    elif ctx["lock"]:
        lock_src = ctx["other"] if mutation == "lock_field_at_plus_1c" else ctx["lock"]
        times = 2 if mutation == "double_unlock" else 1
        events += [("leave", lock_src & 0xFFFFFFFF)] * times
        return events
    elif mutation != "skip_lock_null_check":
        # the checked null lock reports instead of unlocking
        events += [("fmt", line_nolock), ("report", TEXT, SITE_FAKE)]
    else:
        events += [("leave", ctx["lock"] & 0xFFFFFFFF)]
        return events
    if mutation != "no_exit_after_report":
        events.append(("exit", EXIT_CODE))
    return events


def check_case(world, ctx, mutation=None):
    want = predict(ctx, mutation)
    machine = world.machine
    world.events = []
    world.exited = False
    machine.call(ADDR, ecx=ctx["rec"], limit=200)
    halted = world.exited or machine.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
    got = list(world.events)
    diffs = []
    if not halted:
        diffs.append("instruction cap: the run neither returned nor exited")
    if got != want:
        diffs.append(f"events: got {got}, model says {want}")
    if mutation is None and world.exited and got[-1] != ("exit", EXIT_CODE):
        diffs.append(f"exit code wrong: {got[-1]}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios; each bend below must diverge from at least one of them.
FIXED_CASES = [
    ("null", None, None),         # a null record: fatal line 0x1063, report, exit(-1)
    ("block", 0xA0001, 0xB0002),  # +0x18 holds the lock: LeaveCriticalSection(0xA0001)
    ("block", 0, 0xC0003),        # +0x18 is null: fatal line 0x1064 instead
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("lines_swapped", "the two fatal lines trade places"),
    ("lock_field_at_plus_1c", "the lock is read at +0x1c instead of +0x18"),
    ("skip_lock_null_check", "a null lock unlocks instead of reporting"),
    ("no_exit_after_report", "the report runs without the exit(-1) that follows"),
    ("double_unlock", "LeaveCriticalSection runs twice on a held lock"),
]


def random_case(rng):
    if rng.random() < 0.25:
        return "null", None, None
    return "block", rng.getrandbits(32), rng.getrandbits(32)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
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
    world = World(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, (kind, lock, other) in enumerate(cases):
        ctx = build_ctx(machine, kind, lock, other)
        try:
            check_case(world, ctx)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, (kind, lock, other) in enumerate(FIXED_CASES):
            ctx = build_ctx(machine, kind, lock, other)
            try:
                check_case(world, ctx, mutation=name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()