# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c1820 (calc_tag_arity) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python calc_tag_arity.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c1820

FUN_006c1820 is the Skills.txt calc compiler's arity lookup at operator
pop (skills.md "The calc-text compiler"). It takes the token class byte in
AL, a callback pointer in EDX and one stack pointer (ret 4). The index is
`(tag - 1)` unsigned; above 21 it returns 0. The 22 class bytes at 0x6c1880
map each tag to a five-entry jump table at 0x6c186c:

    class 0 (tag 1):  null callback -> 2, else the callback's EAX
    class 4 (tags 2..9): 0
    class 1 (tags 10..20): 2
    class 2 (tag 21):  1
    class 3 (tag 22):  3

Only the low byte of the incoming EAX matters; tag 0 and tags above 22 fall
off the unsigned bound and return 0. Callers: `FUN_006c18a0` (the emitter,
at `006c18f2`) and `FUN_006c1ae0` (the compiler's pop path, at `006c1be5`).
The oracle passes a stub callback whose return value comes from a scratch
dword this test writes, so the dynamic answer is supplied per case too.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6C1820
CLASS_BASE = 0x6C1880         # the 22 class bytes live in game.exe's own image
MASK32 = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


# The stock class-by-tag table, read from the image once per run.
def class_table(machine):
    return list(machine.read(CLASS_BASE, 22))


# Return constants per class byte (the jump table at 0x6c186c).
STATIC_ARITY = {4: 0, 1: 2, 2: 1, 3: 3}


def stock_index(case):
    """The low byte is what reaches the table (MOVZX EAX,AL before the -1)."""
    return ((case["tag"] & 0xFF) - 1) & MASK32


def model_expect(case, classes):
    """The value the stock code must produce, from inputs only."""
    index = stock_index(case)
    if index > 21:
        return 0
    klass = classes[index]
    if klass == 0:
        return case["callback_result"] if case["callback"] else 2
    return STATIC_ARITY[klass]


def mutated_expect(name, case, classes):
    """What a bent model would expect; each bend must diverge on a fixed case."""
    index = (case["tag"] & 0xFF) & MASK32 if name == "off_by_one_index" else stock_index(case)
    if index > 21:
        return 0
    klass = classes[index]
    if name == "null_callback_returns_zero":       # the null path yields 0
        if klass == 0:
            return 0
    elif name == "arity_one_two_swapped":          # classes 1 and 2 exchange answers
        if klass == 1:
            return 1
        if klass == 2:
            return 2
    elif name == "callback_value_ignored":         # the callback's answer is dropped
        if klass == 0:
            return 2
    if klass == 0:
        return case["callback_result"] if case["callback"] else 2
    return STATIC_ARITY[klass]


class Rig:
    """Builds the stub callback and its scratch cells."""

    def __init__(self, machine, case):
        self.machine = machine
        self.scratch = machine.alloc(16)           # [0]: result, [8]: marker byte
        self.stub = machine.alloc(32)              # mov byte [marker],1; mov eax,[s]; ret
        code = (b"\xC6\x05" + struct.pack("<I", self.scratch + 8) + b"\x01"
                + b"\xA1" + struct.pack("<I", self.scratch) + b"\xC3")
        machine.mu.mem_write(self.stub, code)
        self.marker = self.scratch + 8

    def arm(self, case):
        """Point the scratch at the wanted result and reset the marker."""
        self.machine.w32(self.scratch, case["callback_result"] & MASK32)
        self.machine.w32(self.marker, 0xDEADBEEF)


def scenario(machine, case):
    rig = Rig(machine, case)
    rig.arm(case)
    return rig


def check_case(machine, case, classes):
    rig = scenario(machine, case)
    want = model_expect(case, classes)             # from inputs, before the call

    got = machine.call(ADDR, 0x12345678, regs={"EAX": case["tag"]},
                       edx=rig.stub if case["callback"] else 0) & MASK32

    diffs = []
    if got != want:
        diffs.append(f"returned {got:#x}, the model says {want:#x}")
    index = stock_index(case)
    ran = bool(case["callback"]) and index <= 21 and classes[index] == 0
    marker = machine.r32(rig.marker) & 0xFF
    if marker != (1 if ran else 0xEF):           # 0xEF is the low byte of the reset fill
        diffs.append("the callback ran when the model says it should not, or the reverse")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def random_case(rng):
    tag = rng.choice([rng.randrange(0, 64), rng.randrange(0x100), rng.randrange(1 << 32)])
    callback = rng.random() < 0.5
    result = rng.randrange(1 << 32) if callback else 0     # EAX is compared unsigned
    return {"tag": tag & MASK32, "callback": callback, "callback_result": result}


# Fixed scenarios: both sides of every table bound and every answer class.
FIXED_CASES = [
    {"tag": 1, "callback": False, "callback_result": 0},        # null path yields 2
    {"tag": 1, "callback": True, "callback_result": 7},         # the callback's answer wins
    {"tag": 2, "callback": False, "callback_result": 0},        # first class-4 tag: 0
    {"tag": 9, "callback": False, "callback_result": 0},        # last class-4 tag: 0
    {"tag": 10, "callback": False, "callback_result": 0},       # first class-1 tag: 2
    {"tag": 20, "callback": False, "callback_result": 0},       # last class-1 tag: 2
    {"tag": 21, "callback": False, "callback_result": 0},       # class 2: 1
    {"tag": 22, "callback": False, "callback_result": 0},       # class 3: 3
    {"tag": 0, "callback": True, "callback_result": 5},         # wraps to 0xffffffff: 0
    {"tag": 23, "callback": False, "callback_result": 0},       # just past the table: 0
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = {
    "off_by_one_index": "the tag is used as the index without the -1",
    "null_callback_returns_zero": "a null callback yields 0 instead of 2",
    "arity_one_two_swapped": "the class-1 and class-2 answers exchange places",
    "callback_value_ignored": "the dynamic path always returns 2",
}


def mutated_check(machine, name, case, classes):
    """One bent-expectation run against the real function; None when it matches."""
    rig = scenario(machine, case)
    got = machine.call(ADDR, 0x12345678, regs={"EAX": case["tag"]},
                       edx=rig.stub if case["callback"] else 0) & MASK32
    want = mutated_expect(name, case, classes)
    return None if got == want else f"returned {got:#x}, the bent model says {want:#x}"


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
    classes = class_table(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case, classes)
        except CaseFailure as e:
            raise SystemExit(f"case {index}: FAIL: {e}") from None
    print(f"ok: {len(cases)} calls of FUN_006c1820")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(cases):
            problem = mutated_check(machine, name, case, classes)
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