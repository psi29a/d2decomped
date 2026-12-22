# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0061b7b0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python room_entry_or_default.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0061b7b0

`FUN_0061b7b0` (`0x61b7b0..0x61b7d6`, 12 instructions) is a forwarding thunk.  It
takes one stack argument — the dword `A` at `[EBP+8]` — in `ECX` (`C`) and `EDX`
(`D`), and `ret 0x4`:

    PUSH 0; EDX = A; PUSH 0; PUSH C; ECX = D; CALL FUN_00642c30
    (a room-entry lookup, RET 0xc: this = D, EDX = A, and three stack dwords
     C, 0, 0 — the lookup's two filter dwords are both null here)
    EAX = the entry; if it is null: XOR EAX,EAX; POP EBP; RET 0x4
    otherwise ECX = EAX; CALL FUN_0061b730; POP EBP; RET 0x4   (that one is a
     plain RET, so its EAX is what comes back)

So the whole function is "look the entry up; hand it to `FUN_0061b730` as `this`
and return that call's answer, or 0 when there is no entry".  Nothing else is
read or written: the three stack dwords of the lookup, the incoming stack word
and the registers of the thunk itself are the only inputs, and the callees are
hooked, so neither their bodies nor the globals they touch enter a case.

The observables of a case are the hook events (each call with the registers and
the stack dwords it was handed), the returned EAX, EIP and the ESP after the
`ret`, and the incoming stack word.  `--mutation-check` plants one defect at a
time in the model and requires each of them to be caught.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP,
)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x61B7B0
LOOKUP = 0x642C30              # RET 0xc: three stack dwords
HELPER = 0x61B730              # plain RET: no stack argument
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8        # one stack argument plus the return address
CALL_LIMIT = 100000
KEYS = ("events", "returned", "esp", "slot")


class Rig:
    """One emulator with both callees hooked; each case re-rolls the answer the
    lookup gives and the answer the helper gives."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.found = 0
        self.answer = 0
        self.machine.hook(LOOKUP, self.lookup, 3)
        self.machine.hook(HELPER, self.helper, 0)

    def lookup(self, machine):
        self.events.append(("lookup",
                            machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX),
                            machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.found

    def helper(self, machine):
        self.events.append(("helper", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.answer

    def run(self, case, found, answer):
        """Call FUN_0061b7b0 with the case's ECX, EDX and stack dword, with the
        lookup answering `found` and the helper answering `answer`."""
        machine = self.machine
        c, d, arg = case
        self.events = []
        self.found = found
        self.answer = answer
        machine.call(FUNC, arg, ecx=c, edx=d, limit=CALL_LIMIT)
        mu = machine.mu
        return {
            "events": tuple(self.events),
            "returned": mu.reg_read(UC_X86_REG_EAX),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "slot": machine.r32(ENTRY_ESP + 4) == arg,
        }


def fixed_cases():
    """(ECX, EDX, the stack word, the lookup's answer): both sides of the null
    test, with the register values that tell the three sources apart."""
    return [
        (0x11111111, 0x22222222, 0x33333333, 0),          # no entry: 0 comes back
        (0x11111111, 0x22222222, 0x33333333, 0x44444444),  # the helper runs
        (0, 0, 0, 0),
        (0, 0, 0, 0x55555555),
        (0xFFFFFFFF, 0, 0, 0x66666666),
        (0, 0xFFFFFFFF, 0xFFFFFFFF, 0),
        (0x80000000, 0x00000001, 0x7FFFFFFF, 0x00000002),
        (0x0000ABCD, 0x0000ABCD, 0x0000ABCD, 0x0000ABCD),  # one value everywhere
        (0x22222222, 0x11111111, 0x33333333, 0x11111111),  # ECX and EDX swapped
        (0x00000001, 0x00000002, 0x00000000, 0x00000001),
    ]


def random_case(rng):
    pool = [0, 1, 0x80000000, 0xFFFFFFFF, rng.randrange(0, 1 << 32)]
    return (rng.choice(pool), rng.choice(pool), rng.choice(pool),
            rng.choice([0, 0, rng.randrange(1, 1 << 32)]))


def model(case, found, answer, mutation=None):
    """What FUN_0061b7b0 should do, from the disassembly only."""
    c, d, arg = case[:3]
    this = c if mutation == "lookup_this_is_ecx" else d
    passed_edx = 0 if mutation == "edx_not_forwarded" else arg
    first = 0 if mutation == "lookup_first_arg_is_zero" else c
    second = c if mutation == "lookup_second_arg_is_ecx" else 0
    result = {"events": (("lookup", this, passed_edx, first, second, 0),),
              "esp": ENTRY_ESP + 8, "slot": True}
    if mutation == "cleanup_plain_ret":
        result["esp"] = ENTRY_ESP + 4                    # bug: RET 0x0
    if found == 0:
        if mutation != "zero_found_calls_helper":
            result["returned"] = 0
            if mutation == "zero_found_returns_one":
                result["returned"] = 1                   # bug: the null path is 1
        else:
            result["events"] = result["events"] + (("helper", found),)
            result["returned"] = answer if mutation != "return_dropped" else 0
        return result
    helper_this = c if mutation == "helper_this_is_the_incoming_ecx" else found
    if mutation == "helper_not_called":
        result["returned"] = found                       # bug: the entry itself
    else:
        result["events"] = result["events"] + (("helper", helper_this),)
        result["returned"] = 0 if mutation == "return_dropped" else answer
    return result


MUTATIONS = (
    "zero_found_calls_helper", "zero_found_returns_one", "helper_not_called",
    "helper_this_is_the_incoming_ecx", "lookup_this_is_ecx", "edx_not_forwarded",
    "lookup_first_arg_is_zero", "lookup_second_arg_is_ecx", "return_dropped",
    "cleanup_plain_ret",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        found, answer = case[3], rig.rng.randrange(1, 1 << 32)
        got = rig.run(case[:3], found, answer)
        want = model(case, found, answer, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} "
          f"(room_entry_or_default)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()