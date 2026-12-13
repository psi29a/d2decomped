# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0041e440 (scomp_shared_buffer) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python scomp_shared_buffer.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041e440

FUN_0041e440 takes EAX the size it needs and EBX the word it answers through, and
returns with a plain RET. Under the critical section at 0x779214 it works on three
globals: the size the block holds (0x779208), the block (0x77920c) and the thread
that holds it (0x779210). With no block it takes one of the requested size through
SMemAlloc at ".\SOURCE\SCOMP.CPP" line 0x620 and records that size. With a block
whose holder word is 0 it keeps that block, freeing it and taking a new one of the
requested size when the recorded size sits below it (lines 0x62f and 0x631). With a
block a thread holds it takes a private one at line 0x626 and leaves the three
globals alone. The word at EBX becomes 1 on the two paths that hand out the shared
block and 0 on the private one, the holder becomes the calling thread on those two,
and the block leaves in EAX.

The oracle hooks SMemAlloc and SMemFree and the three imports the body reaches
through the table (EnterCriticalSection, LeaveCriticalSection, GetCurrentThreadId),
seeds the three globals, and compares the call log, the answer in EAX, the word at
EBX and the three globals the call leaves.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x41E440
SIZE_GLOBAL = 0x779208          # the size the shared block holds
BLOCK_GLOBAL = 0x77920C         # the shared block
OWNER_GLOBAL = 0x779210         # the thread holding it, 0 when nobody does
SECTION = 0x779214              # the critical section over the three
SMEM_ALLOC = 0x413020           # SMemAlloc(size, file, line, flags): the callee pops four
SMEM_FREE = 0x412650            # SMemFree(pointer, file, line, flags): the callee pops four
FILE_TAG = 0x6CFEEC             # ".\SOURCE\SCOMP.CPP"
LINE_FRESH = 0x620
LINE_PRIVATE = 0x626
LINE_GROW_FREE = 0x62F
LINE_GROW_ALLOC = 0x631
POOL = 6                        # the blocks SMemAlloc hands out, by index
OUT_SEED = 0x5A5A5A5A
LIMIT = 200_000

MUTATIONS = (
    "enter_missed",             # the section not taken
    "leave_missed",             # the section not released
    "thread_not_read",          # the holder set to 0 rather than the thread id
    "holder_not_recorded",      # the holder word left at its incoming value
    "block_check_ignored",      # the null-block test dropped, a held block still fresh
    "owner_check_ignored",      # the holder test dropped, the shared path taken
    "fresh_size_not_recorded",  # the size not written on the fresh path
    "fresh_size_arg_wrong",     # the fresh alloc takes the recorded size
    "fresh_block_not_stored",   # the fresh block not written to the global
    "fresh_line_wrong",         # the fresh alloc at another line
    "private_line_wrong",       # the private alloc at another line
    "grow_bound_wrong",         # the grow taken on an equal recorded size
    "grow_free_missed",         # the small block not freed before the new one
    "grow_free_line_wrong",     # the free at another line
    "grow_alloc_line_wrong",    # the new block at another line
    "grow_size_not_recorded",   # the recorded size left small after the grow
    "grow_block_not_stored",    # the new block not written to the global
    "shared_flag_wrong",        # the shared answer word 0
    "private_flag_wrong",       # the private answer word 1
    "private_block_not_handed", # the shared block handed out on the private path
    "answer_wrong",             # 0 in EAX rather than the block
)


class Case:
    """One run: the three globals as they stand, the size asked for and the thread id."""

    __slots__ = ("size", "size_global", "block", "owner", "thread", "answers")

    def __init__(self, size, size_global, block, owner, thread, answers):
        self.size = size
        self.size_global = size_global
        self.block = block                      # a pool index, or None for no block
        self.owner = owner
        self.thread = thread
        self.answers = tuple(answers)           # the pool indices SMemAlloc hands out


def fixed_cases():
    """The three paths, the grow check on both sides of its bound and a held block."""
    return [
        Case(0x100, 0, None, 0, 7, (1,)),                        # no block: a fresh one
        Case(0x200, 0x40, 2, 0, 3, (4,)),                        # the recorded size sits below
        Case(0x100, 0x200, 3, 0, 5, ()),                         # the recorded size sits above
        Case(0x80, 0x80, 4, 0, 9, ()),                           # the recorded size equals
        Case(0x300, 0x10, 5, 11, 2, (0,)),                       # a thread holds the block
        Case(0x40, 0x400, None, 5, 1, (2,)),                     # a fresh block over a held word
        Case(0, 0, 1, 0, 0, ()),                                 # a zero size and a zero thread
        Case(0x100, 0x100, 0, 0, 6, (3,)),                       # an equal record, held by nobody
        Case(0x400, 0x400, 2, 0, 4, ()),                         # the grow bound with a free
    ]


def random_cases(rng, n):
    out = []
    while len(out) < n:
        out.append(Case(rng.choice((0, 1, 0x10, 0x40, 0x100, 0x400, 1 << 16)),
                        rng.choice((0, 0, 1, 0x10, 0x40, 0x100, 1 << 16)),
                        rng.choice((None, 0, 1, 2, 3, 4, 5)),
                        rng.choice((0, 0, 1, 7, 0x1234)),
                        rng.choice((0, 1, 2, 9, 0x77)),
                        tuple(rng.randrange(POOL) for _ in range(rng.randrange(3)))))
    return out


def handed(answers, pool):
    """The block SMemAlloc answers with: the pool slot the case lists, or 0 when it lists none."""
    return pool[answers[0]] if answers else 0


class Rig:
    """The three globals, the block pool and the five hooks."""

    def __init__(self, machine):
        self.machine = machine
        self.trace = []
        self.pool = [machine.alloc(0x20) for _ in range(POOL)]
        self.case = None
        self.answers = []
        self.out = machine.alloc(4)

        def on_alloc(current):                     # SMemAlloc: the callee pops its four words
            self.trace.append(("alloc", current.arg(0), current.arg(2)))
            return handed(self.answers, self.pool)

        machine.hook(SMEM_ALLOC, on_alloc, 4)

        def on_free(current):                      # SMemFree: the callee pops its four words
            self.trace.append(("free", current.arg(0), current.arg(2)))
            return 0

        machine.hook(SMEM_FREE, on_free, 4)

        def on_enter(current):
            self.trace.append(("enter", current.arg(0)))
            return 0, 1

        def on_leave(current):
            self.trace.append(("leave", current.arg(0)))
            return 0, 1

        def on_thread(current):
            self.trace.append(("thread",))
            return self.case.thread, 0

        handlers = {"EnterCriticalSection": on_enter, "LeaveCriticalSection": on_leave,
                    "GetCurrentThreadId": on_thread}
        for slot, (name, _) in list(machine.slots.items()):
            if name in handlers:
                machine.slots[slot] = (name, handlers[name])

    def prepare(self, case):
        self.trace = []
        self.case = case
        self.answers = list(case.answers)
        self.machine.w32(SIZE_GLOBAL, case.size_global)
        self.machine.w32(BLOCK_GLOBAL, self.pool[case.block] if case.block is not None else 0)
        self.machine.w32(OWNER_GLOBAL, case.owner)
        self.machine.w32(self.out, OUT_SEED)


def model(case, mutation, pool):
    """The calls, the answer, the word at EBX and the three globals the case should leave."""
    trace = []
    if mutation != "enter_missed":
        trace.append(("enter", SECTION))
    trace.append(("thread",))
    size = case.size
    recorded = case.size_global
    shared = pool[case.block] if case.block is not None else 0
    fresh = case.block is None or mutation == "block_check_ignored"
    private = not fresh and case.owner != 0 and mutation != "owner_check_ignored"
    block = shared
    grow = False

    if fresh:
        asked = recorded if mutation == "fresh_size_arg_wrong" else size
        block = handed(case.answers, pool)
        trace.append(("alloc", asked,
                      LINE_FRESH + 1 if mutation == "fresh_line_wrong" else LINE_FRESH))
        if mutation != "fresh_size_not_recorded":
            recorded = size
    elif private:
        block = shared if mutation == "private_block_not_handed" else handed(case.answers, pool)
        trace.append(("alloc", size,
                      LINE_PRIVATE + 1 if mutation == "private_line_wrong" else LINE_PRIVATE))
    elif recorded < size or mutation == "grow_bound_wrong":
        grow = True
        if mutation != "grow_free_missed":
            trace.append(("free", shared,
                          LINE_GROW_FREE + 1 if mutation == "grow_free_line_wrong" else LINE_GROW_FREE))
        if mutation != "grow_size_not_recorded":
            recorded = size
        block = handed(case.answers, pool)
        trace.append(("alloc", size,
                      LINE_GROW_ALLOC + 1 if mutation == "grow_alloc_line_wrong" else LINE_GROW_ALLOC))

    stored = shared
    if fresh and mutation != "fresh_block_not_stored":
        stored = block
    elif grow and mutation != "grow_block_not_stored":
        stored = block

    if private:
        holder = case.owner
    elif mutation == "holder_not_recorded":
        holder = case.owner
    elif mutation == "thread_not_read":
        holder = 0
    else:
        holder = case.thread

    if private:
        out = 1 if mutation == "private_flag_wrong" else 0
    else:
        out = 0 if mutation == "shared_flag_wrong" else 1

    if mutation != "leave_missed":
        trace.append(("leave", SECTION))
    answer = 0 if mutation == "answer_wrong" else block
    return answer, out, (recorded, stored, holder), trace


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    rig = Rig(machine)
    fixed = fixed_cases()
    cases = list(fixed) + random_cases(rng, args.count - len(fixed))

    def run_case(case):
        rig.prepare(case)
        eax = machine.call(ADDR, regs={"EAX": case.size, "EBX": rig.out}, limit=LIMIT)
        return (eax, machine.r32(rig.out),
                (machine.r32(SIZE_GLOBAL), machine.r32(BLOCK_GLOBAL), machine.r32(OWNER_GLOBAL)),
                rig.trace)

    errors = []

    def report(number, case, why, mutation):
        note = f"case {number}: {why}"
        errors.append(note if mutation is None else f"{mutation}: {note}")

    def compare(number, case, got, want, mutation):
        for index, label in enumerate(("eax", "flag", "globals", "call")):
            if got[index] != want[index]:
                report(number, case, f"{label}: got {got[index]!r}, want {want[index]!r}", mutation)
                return

    def check_all(mutation):
        for number, case in enumerate(cases):
            compare(number, case, run_case(case), model(case, mutation, rig.pool), mutation)

    base = len(errors)
    check_all(None)
    for note in errors[base:]:
        print(f"FAIL {note}")
    failed = len(errors) > base
    if not failed:
        print(f"ok: {len(cases)} cases for FUN_0041e440 (scomp_shared_buffer)")

    caught = 0
    missed = 0
    if args.mutation_check:
        for mutation in MUTATIONS:
            before = len(errors)
            check_all(mutation)
            if len(errors) > before:
                caught += 1
                print(f"caught FUN_0041e440.{mutation}: {errors[before]}")
            else:
                print(f"FAIL mutation {mutation} not caught")
                missed += 1
        print(f"ok: {caught} mutations caught for FUN_0041e440" if caught == len(MUTATIONS)
              else f"FAIL: {caught} of {len(MUTATIONS)} mutations caught")
    # The caught mutants put their notes in errors; only a baseline failure or a
    # missed mutant is a failure of this run.
    raise SystemExit(1 if failed or missed else 0)


if __name__ == "__main__":
    main()
