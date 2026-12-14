# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0052e860 (server_game_find_locked) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python server_game_find_locked.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052e860

FUN_0052e860 (`0x52e860..0x52e8df`, fastcall ECX the key, plain RET) is the
server-side game lookup net-join.md and network.md describe. It reads the table
pointer at `DAT_00883d38` (0 means "no table" and it returns 0), then:

1. enters the table lock whose address it pushes (`table + 0x50`),
2. asks FUN_0052e650 for the key with the lookup pointer `table + 0x44` pushed
   beside it (self-cleaning, so its hook pops two words),
3. on a miss leaves the table lock and returns 0,
4. on a hit whose record's +0x18 word is 0 runs the Game.cpp line-0x1181
   assert pair (FUN_00408090 with 0x1181, then FUN_00408a60 with the pointer at
   `0x6cc837` and its answer) followed by exit(-1); those two pushes are cleaned
   together by one ADD ESP, so neither hook pops any,
5. otherwise enters the record's own lock (the +0x18 word), leaves the table
   lock and hands back the record in EAX.

## The oracle

One flat event list drives the comparison: every enter/leave value, the lookup
arguments and the assert/error/exit chain are recorded in order, so a defect
that changes order, argument or count all show up. Fixed cases cover a hit with
a held lock; a null table; a miss; and the guard-zero assert path. Random cases
re-roll the key, the record lock value and which shape runs.

`--mutation-check` flips one expectation per defect; case 0 catches most of them:
`lock_pointer_wrong`, `inner_enter_missing`, `leave_order_swapped`,
`lookup_ptr_wrong`, `returns_zero_on_hit`, `assert_line_wrong`. The guard mutant
`guard_check_missing` needs the fourth fixed case.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x52E860
TABLE_GLOBAL = 0x883D38      # the .?AUSGAMEDATA@@ table pointer, read first
LOOKUP = 0x52E650            # table lookup; self-cleaning (ret 8), so its hook pops two
ASSERT_CALLER = 0x408090     # d2d_assert_caller_address; cdecl here, caller cleans it
ERROR_REPORT = 0x408A60      # the error report taking the assert's answer
EXIT_PROCESS = 0x681E09      # exits the process: the hook ends emulation for real
ASSERT_LINE = 0x1181         # the Game.cpp line number the assert carries
ERROR_FILE = 0x6CC837        # the file pointer the report reads
ASSERT_ANSWER = 0x1A1A1A1A   # what the assert hook hands back to the report
TABLE_SIZE = 0x60            # enough for the +0x44 lookup word and the +0x50 lock
CALL_LIMIT = 2000


class Fatal(Exception):
    """Raised when the exit hook fires, so a case can assert it happened."""

    def __init__(self, value):
        super().__init__(f"exit({value:#x})")
        self.value = value


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_0052e860 on game.exe with every callee replaced by a recorder."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []              # one flat tuple list per case
        self.assert_answer = ASSERT_ANSWER
        self.lookup_answer = 0

    def install(self):
        m = self.machine

        def lookup(e):                # fastcall ECX the table, key then the pointer pushed
            key = _u32(e.arg(0))
            ptr = _u32(e.arg(1))
            ecx = _u32(e.mu.reg_read(emu.UC_X86_REG_ECX))
            self.events.append(("lookup", key, ptr, ecx))
            return self.lookup_answer

        def enter(e):                 # the CS hooks are stdcall; each pops its one word
            self.events.append(("enter", _u32(e.arg(0))))
            return (1, 1)

        def leave(e):
            self.events.append(("leave", _u32(e.arg(0))))
            return (1, 1)

        def assert_caller(e):         # cdecl: the later ADD ESP cleans this push too
            self.events.append(("assert", _u32(e.arg(0))))
            return self.assert_answer

        def error_report(e):          # takes the file pointer and the assert's answer
            self.events.append(("error", _u32(e.arg(0)), _u32(e.arg(1))))
            return 0

        def exit_process(e):
            value = _u32(e.arg(0))
            self.events.append(("exit", value))
            raise Fatal(value)

        m.hook(LOOKUP, lookup, 2)     # ret 8: the stub pops key + lookup pointer itself
        m.slots[next(a for a, (n, _) in m.slots.items() if n == "EnterCriticalSection")] = ("EnterCriticalSection", enter)
        m.slots[next(a for a, (n, _) in m.slots.items() if n == "LeaveCriticalSection")] = ("LeaveCriticalSection", leave)
        m.hook(ASSERT_CALLER, assert_caller, 0)
        m.hook(ERROR_REPORT, error_report, 0)
        m.hook(EXIT_PROCESS, exit_process, 0)

    def run_case(self, case):
        """Set the table pointer and the scripted answers, call, and report back."""
        m = self.machine
        self.events.clear()
        self.lookup_answer = 0
        if case["record"]:
            record = _u32(m.alloc(0x20))                 # a real block the game can read
            m.mu.mem_write(record, b"\x00" * 0x20)
            if case["lock_word"]:
                m.w32(record + 0x18, case["lock_word"])
            self.lookup_answer = record
        if case["table"] == 0:
            m.w32(TABLE_GLOBAL, 0)
        else:
            table = _u32(m.alloc(TABLE_SIZE))
            m.mu.mem_write(table, b"\x00" * TABLE_SIZE)
            m.w32(TABLE_GLOBAL, table)
        try:
            ret = _u32(m.call(FUNC, ecx=case["key"], limit=CALL_LIMIT))
            fatal = None
        except Fatal as err:
            ret, fatal = 0, err.value
        if fatal is None and m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return ret, list(self.events), fatal


def expectation(case):
    """The flat event list and the answer the real function must produce."""
    if case["table"] == 0:
        return [], 0, None
    record = case["_record"]
    table_lock = case["_table"] + 0x50
    lookup_ptr = case["_table"] + 0x44
    events = [("enter", table_lock), ("lookup", case["key"], lookup_ptr, case["_table"])]
    if record == 0:
        return events + [("leave", table_lock)], 0, None
    if case["lock_word"] == 0:
        chain = [("assert", ASSERT_LINE), ("error", ERROR_FILE, ASSERT_ANSWER), ("exit", 0xFFFFFFFF)]
        return events + chain, 0, 0xFFFFFFFF
    return events + [("enter", case["lock_word"]), ("leave", table_lock)], record, None


def mutate(exp, case, name):
    """Apply one planted defect to the expectation, by name."""
    if case["table"] == 0:
        return exp
    table_lock = case["_table"] + 0x50
    events, ret, fatal = exp
    if name == "lock_pointer_wrong":
        events = [tuple((v + 4) if isinstance(v, int) and v == table_lock else v for v in e) for e in events]
    elif name == "inner_enter_missing" and case["_record"] != 0 and case["lock_word"] != 0:
        events = [e for e in events if not (e[0] == "enter" and e[1] == case["lock_word"])]
    elif name == "leave_order_swapped" and len(events) > 2:
        inner = next((i for i, e in enumerate(events) if e == ("enter", case["lock_word"])), None)
        out = next((i for i, e in enumerate(events) if e == ("leave", table_lock)), None)
        if inner is not None and out is not None:
            events[inner], events[out] = events[out], events[inner]
    elif name == "lookup_ptr_wrong" and len(events) > 1:
        _, key, ptr, table = events[1]
        events[1] = ("lookup", key, ptr + 4, table)
    elif name == "returns_zero_on_hit" and ret != 0:
        ret = 0
    elif name == "assert_line_wrong":
        events = [("assert", ASSERT_LINE - 1) if e == ("assert", ASSERT_LINE) else e for e in events]
    elif name == "guard_check_missing" and case["_record"] != 0 and case["lock_word"] == 0:
        # a port that skips the guard would enter the record's (zero) lock and return it
        return events[:2] + [("enter", 0), ("leave", table_lock)], case["record"], None
    return events, ret, fatal


MUTATIONS = [
    "lock_pointer_wrong",
    "inner_enter_missing",
    "leave_order_swapped",
    "lookup_ptr_wrong",
    "returns_zero_on_hit",
    "assert_line_wrong",
    "guard_check_missing",
]


def case_from(fixed, rng):
    if fixed is not None:
        return {"table": fixed[0], "key": fixed[1], "record": fixed[2], "lock_word": fixed[3]}
    shapes = [(1, 0x42424242, 0x1000, 0x2000), (0, 7, 0, 0), (1, 9, 0, 0), (1, 11, 0x1000, 0)]
    table, key, record, lock = shapes[rng.randrange(len(shapes))]
    if record:
        key = rng.randrange(1, 0xFFFFFF)
    return {"table": table, "key": key, "record": record, "lock_word": lock}


FIXED_CASES = [
    (1, 0x42424242, 0x1000, 0x2000),   # a hit with its own lock held: the richest path
    (0, 7, 0, 0),                       # no table at all
    (1, 9, 0, 0),                       # the lookup misses
    (1, 11, 0x1000, 0),                 # a hit whose record lock word is 0: the assert path
]


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    total = max(count, len(FIXED_CASES))
    for number in range(total):
        case = case_from(FIXED_CASES[number] if number < len(FIXED_CASES) else None, rng)
        ret, events, fatal = rig.run_case(case)
        case["_table"] = 0
        case["_record"] = rig.lookup_answer
        if case["table"]:
            case["_table"] = rig.machine.r32(TABLE_GLOBAL)
        want_events, want_ret, want_fatal = expect_with_table(case, mutation)

        problems = []
        if events != want_events:
            problems.append(f"events {[tuple(e[:2]) for e in events]} != expected {[tuple(e[:2]) for e in want_events]}")
        if fatal != want_fatal:
            problems.append(f"exit value {fatal} != expected {want_fatal}")
        if (fatal is None) and ret != want_ret:
            problems.append(f"EAX {ret:#x} != expected {want_ret:#x}")
        if problems:
            return f"case {number}: " + "; ".join(problems)
    return None


def expect_with_table(case, mutation):
    """expectation() once the real table address is known, then the mutation if any."""
    events, ret, fatal = expectation(case)
    if mutation:
        return mutate((events, ret, fatal), case, mutation)
    return events, ret, fatal


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()