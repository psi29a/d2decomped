# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0040a7f0 (async_data_done) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python async_data_done.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0040a7f0

FUN_0040a7f0 takes the record in ECX (fastcall) and answers with a plain RET. A
null record answers 0. The record's tag word at +0x48 must have 0x41737960 in its
high bits, otherwise the run is fatal (message id 0x1c4), which this oracle does
not exercise. When bit 0 of +0x48 (the done bit) is already set the function
answers 1. Otherwise it reads the event handle from [record + 0x38], calls
WaitForSingleObject through the import pointer at 0x6cc230 with a zero timeout,
and when that answers 0 (the event signalled) it calls FUN_0040a4c0
(async_data_finish), which sets the done bit. The answer is bit 0 of +0x48 after
that, so 1 when the event was signalled or the bit was already set, 0 otherwise.

The oracle overwrites the import pointer at 0x6cc230 with a free STUB entry that
answers a per-case wait result, and hooks FUN_0040a4c0 to set the done bit and log
the call. The tag check, the done-bit test, the event read and the final bit are
run by the real function. The observables are EAX and the finish-call log.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x40A7F0               # async_data_done itself
FINISH = 0x40A4C0             # async_data_finish: hooked, sets the done bit
WAIT_IMPORT = 0x6CC230        # the WaitForSingleObject import pointer
TAG = 0x41737960              # the record tag in the high bits of +0x48
RECORD_BLOCK = 0x60
WRAP_BLOCK = 0x10
HANDLE = 0xABCD
LIMIT = 2000

WAIT_RESULT = [0]             # the value the wait stub answers


def wrap32(value):
    return value & 0xFFFFFFFF


def setup_wait_stub(machine):
    """Point the wait import at a free STUB entry answering WAIT_RESULT."""
    address = emu.STUB + 16 * len(machine.slots)
    machine.slots[address] = ("wait_for_single_object", lambda e: (WAIT_RESULT[0], 2))
    machine.w32(WAIT_IMPORT, address)


class Rig:
    """One case: the finish hook and the call log."""

    def __init__(self, machine):
        self.log = []
        machine.hook(FINISH, self.on_finish, 0)

    def on_finish(self, e):
        record = e.mu.reg_read(UC_X86_REG_ECX)
        word = e.r32(record + 0x48)
        e.w32(record + 0x48, word | 0x1)
        self.log.append("finish")
        return 0


def build_case(machine, case):
    """Lay out the record and its event wrapper; return the record address."""
    if not case["present"]:
        return 0
    record = machine.alloc(RECORD_BLOCK)
    machine.mu.mem_write(record, bytes(RECORD_BLOCK))
    wrap = machine.alloc(WRAP_BLOCK)
    machine.mu.mem_write(wrap, bytes(WRAP_BLOCK))
    machine.w32(wrap + 0x0, HANDLE)
    machine.w32(record + 0x38, wrap)
    machine.w32(record + 0x48, TAG | case["done_bit"])
    return record


def predict(case):
    """The expected (eax, log), from inputs only."""
    if not case["present"]:
        return (0, [])
    if case["done_bit"]:
        return (1, [])
    if case["wait_result"] == 0:
        return (1, ["finish"])
    return (0, [])


def mutated_predict(name, case):
    """What a bent model would answer; each bend must diverge somewhere."""
    if name == "null_returns_one":
        if not case["present"]:
            return (1, [])
        return predict(case)
    if name == "always_one":
        return (1, [])
    if name == "wait_result_ignored":
        if not case["present"]:
            return (0, [])
        if case["done_bit"]:
            return (1, [])
        return (1, ["finish"])
    if name == "finish_not_called":
        if not case["present"]:
            return (0, [])
        if case["done_bit"]:
            return (1, [])
        return (0, [])
    if name == "done_bit_is_bit_one":
        if not case["present"]:
            return (0, [])
        log = ["finish"] if (not case["done_bit"] and case["wait_result"] == 0) else []
        word = TAG | case["done_bit"]
        if log:
            word |= 0x1
        return ((word >> 1) & 0x1, log)
    if name == "wait_runs_when_done":
        if not case["present"]:
            return (0, [])
        if case["wait_result"] == 0:
            return (1, ["finish"])
        return (case["done_bit"], [])
    return predict(case)


MUTATIONS = {
    "null_returns_one": "a null record answers 1",
    "always_one": "the function answers 1 whatever the inputs",
    "wait_result_ignored": "the finish runs whatever the wait answered",
    "finish_not_called": "the finish is not called when the event is signalled",
    "done_bit_is_bit_one": "the done bit is read from bit 1",
    "wait_runs_when_done": "the wait and finish run even when the bit is already set",
}


def make_case(rng):
    return {
        "present": rng.choice([True, True, False]),
        "done_bit": rng.choice([0, 1]),
        "wait_result": rng.choice([0, 0, 1, 7, 0x102]),
    }


FIXED_CASES = [
    {"present": False, "done_bit": 0, "wait_result": 0},          # null record
    {"present": True, "done_bit": 1, "wait_result": 0},           # already done
    {"present": True, "done_bit": 0, "wait_result": 0},           # signalled, finish
    {"present": True, "done_bit": 0, "wait_result": 1},           # not signalled
    {"present": True, "done_bit": 1, "wait_result": 7},           # done, wait unused
    {"present": True, "done_bit": 0, "wait_result": 0x102},       # not signalled, other code
]


def run(machine, case):
    """One call; the observables are EAX and the finish log."""
    record = build_case(machine, case)
    WAIT_RESULT[0] = case["wait_result"]
    rig = Rig(machine)
    value = machine.call(FUNC, ecx=record, limit=LIMIT)
    return (wrap32(value), list(rig.log))


def check_case(machine, case):
    want = predict(case)
    got = run(machine, case)
    if got != want:
        raise SystemExit(f"case {case}: got {got}, the model says {want}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    bent = mutated_predict(name, case)
    got = run(machine, case)
    if got == bent:
        return None
    return f"the real run gave {got}, the bent model says {bent}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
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
    setup_wait_stub(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} async_data_done")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case)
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