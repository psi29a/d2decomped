# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005156a0 (sample_play) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sample_play.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005156a0

FUN_005156a0 is a fastcall: ECX is the sample pointer. It takes the lock at
0x88174c (EnterCriticalSection), reads the sample's sound buffer at +0 and
calls that buffer's play method (the vtable slot at +0x30) with 0, 0, 1. A
non-negative HRESULT sets the sample's playing flag at +0x1c to 1 and returns
1; a negative HRESULT returns 0 and leaves the flag alone. LeaveCriticalSection
runs on both paths. A null sample would end the run in the assert at line 0x279
and is not exercised.

The oracle builds the sample, a fake sound buffer and a fake vtable whose +0x30
slot is hooked to log its arguments and answer a programmed HRESULT, calls the
function and compares the play-method log, the return value and the +0x1c flag.
The two critical-section imports are emu's own stubs and are not checked.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5156a0               # sample_play itself
PLAY_SLOT = 0x30              # the sound buffer vtable slot that is the play method
FLAG = 0x1c                   # the sample field set to 1 on success
BUFFER = 0x0                  # the sample field holding the sound buffer
SAMPLE_BLOCK = 0x20
BUFFER_BLOCK = 8
VTABLE_BLOCK = 0x40
LIMIT = 2000


class Rig:
    """One case: the play-method hook and its log."""

    def __init__(self, machine, method_addr, answer):
        self.log = []
        self.answer = answer
        machine.hook(method_addr, self.on_play, 4)

    def on_play(self, e):
        sp = e.mu.reg_read(UC_X86_REG_ESP)
        self.log.append([e.r32(sp + 4), e.r32(sp + 8), e.r32(sp + 0xC), e.r32(sp + 0x10)])
        return self.answer


def build_case(machine, case):
    """Lay out the sample, the sound buffer and the fake vtable."""
    case["method"] = machine.alloc(16)
    vtable = machine.alloc(VTABLE_BLOCK)
    machine.mu.mem_write(vtable, bytes(VTABLE_BLOCK))
    machine.w32(vtable + PLAY_SLOT, case["method"])
    buffer = machine.alloc(BUFFER_BLOCK)
    machine.w32(buffer + 0, vtable)
    sample = machine.alloc(SAMPLE_BLOCK)
    machine.mu.mem_write(sample, bytes(SAMPLE_BLOCK))
    machine.w32(sample + BUFFER, buffer)
    machine.w32(sample + FLAG, case["flag0"])
    case["sample"] = sample
    case["buffer"] = buffer


def predict(case):
    """The expected (play log, return value, +0x1c flag), from inputs only."""
    log = [[case["buffer"], 0, 0, 1]]
    if case["answer"] >= 0:
        return log, 1, 1
    return log, 0, case["flag0"]


def mutated_predict(name, case):
    """What a bent model would produce; each bend must diverge somewhere."""
    log = [[case["buffer"], 0, 0, 1]]
    if name == "priority_arg_zero":
        log[0][3] = 0
    elif name == "buffer_arg_dropped":
        log[0][0] = 0
    success = case["answer"] >= 0
    if name == "result_sign_ignored":
        success = True
    if success:
        ret, flag = 1, 1
        if name == "success_returns_zero":
            ret = 0
        if name == "playing_flag_not_set":
            flag = case["flag0"]
    else:
        ret, flag = 0, case["flag0"]
        if name == "failure_sets_flag":
            flag = 1
    return log, ret, flag


MUTATIONS = {
    "result_sign_ignored": "the HRESULT sign is ignored and a negative answer still counts as success",
    "playing_flag_not_set": "the playing flag at +0x1c is left alone on success",
    "success_returns_zero": "a non-negative HRESULT still returns 0",
    "failure_sets_flag": "a negative HRESULT sets the playing flag at +0x1c",
    "priority_arg_zero": "the play method is called with a zero third argument instead of 1",
    "buffer_arg_dropped": "the play method is called without the sound buffer as its first argument",
}


def signed32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >= (1 << 31) else v


def make_case(rng):
    return {
        "answer": signed32(rng.randrange(1 << 32)),
        "flag0": rng.choice([0, 1, rng.randrange(1 << 32)]),
    }


FIXED_CASES = [
    # S_OK: the flag goes to 1 and the function answers 1
    {"answer": 0, "flag0": 0},
    # a failure HRESULT: the flag stays and the function answers 0
    {"answer": -1, "flag0": 3},
    # the largest positive HRESULT: success
    {"answer": 0x7FFFFFFF, "flag0": 9},
    # INT_MIN: a negative HRESULT
    {"answer": -2147483648, "flag0": 0},
    # a positive HRESULT with the flag already 1
    {"answer": 1, "flag0": 1},
]


def check_case(machine, case):
    build_case(machine, case)
    want_log, want_ret, want_flag = predict(case)
    rig = Rig(machine, case["method"], case["answer"])
    got_ret = machine.call(FUNC, ecx=case["sample"], limit=LIMIT)
    got_log = list(rig.log)
    got_flag = machine.r32(case["sample"] + FLAG)
    if got_log != want_log:
        raise SystemExit(f"case {case}: play log {got_log}, the model says {want_log}")
    if got_ret != want_ret:
        raise SystemExit(f"case {case}: return {got_ret:#x}, the model says {want_ret:#x}")
    if got_flag != want_flag:
        raise SystemExit(f"case {case}: flag +0x{FLAG:x} is {got_flag:#x}, the model says {want_flag:#x}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    build_case(machine, case)
    bent_log, bent_ret, bent_flag = mutated_predict(name, case)
    rig = Rig(machine, case["method"], case["answer"])
    got_ret = machine.call(FUNC, ecx=case["sample"], limit=LIMIT)
    got_log = list(rig.log)
    got_flag = machine.r32(case["sample"] + FLAG)
    if got_log != bent_log:
        return f"the real run logged {got_log}, the bent model says {bent_log}"
    if got_ret != bent_ret:
        return f"the real return is {got_ret:#x}, the bent model says {bent_ret:#x}"
    if got_flag != bent_flag:
        return (f"the real flag +0x{FLAG:x} is {got_flag:#x}, "
                f"the bent model says {bent_flag:#x}")
    return None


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
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} sample_play")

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