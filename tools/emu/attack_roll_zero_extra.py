# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005a5470 (forwards two arguments to the hit roll with a zero third) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python attack_roll_zero_extra.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005a5470

FUN_005a5470 is a 22-byte wrapper with no stored pointer anywhere (XrefsTo finds
none): it takes two stack arguments, pushes the constant 0 as a third and calls
FUN_0057ec10 - the To-hit roll documented in combat.md, where a zero third
argument selects the extra derived from the attacker kind - then returns whatever
the roll answered (nothing between the call and the `ret 0xc` touches EAX).

The oracle hooks FUN_0057ec10 with a synthetic answer and checks both halves: the
forwarded tuple (first, second, 0) in push order and that T257's own return equals
the roll's. Mutants cover a nonzero third argument, swapped incoming arguments and
a dropped return value.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5A5470
HIT_ROLL = 0x57EC10


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.answer = 0

    def run(self, a1, a2):
        self.calls.clear()
        self.machine.call(FUNC, a1 & 0xFFFF, a2 & 0xFFFF, limit=200)
        return self.machine.mu.reg_read(UC_X86_REG_EAX)


def install(machine, rig):
    def on_roll(e):
        rig.calls.append((e.arg(0), e.arg(1), e.arg(2)))
        return rig.answer

    machine.hook(HIT_ROLL, on_roll, 3)


def model(a1, a2, claim=None):
    """The forwarded call tuple the real run should produce."""
    call = (a1 & 0xFFFF, a2 & 0xFFFF, 1 if claim == "third_arg_not_zero" else 0)
    if claim == "args_swapped":
        call = (call[1], call[0], call[2])
    return call


def verify(machine, rig, a1, a2, claim=None):
    want_call = model(a1, a2, claim)
    got = rig.run(a1, a2)
    if rig.calls != [want_call]:
        raise CaseFailure(f"call {rig.calls} want {[want_call]}")
    want_ret = 0 if claim == "return_dropped" else rig.answer & 0xFFFF
    if got != (want_ret & 0xFFFF):
        raise CaseFailure(f"eax=0x{got:x} want 0x{want_ret & 0xFFFF:x}")


def make_cases():
    rng = random.Random(0x5A54)
    cases = [(0, 1), (7, 9), (0xFFFE, 0xABCD)]
    while len(cases) < 32:
        cases.append((rng.randrange(0x10000), rng.randrange(0x10000)))
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261209)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    install(machine, rig)

    cases = make_cases()
    made = 0
    for a1, a2 in cases[:args.count]:
        rig.answer = random.Random(a1 ^ (a2 << 3)).randrange(0x10000)
        try:
            verify(machine, rig, a1, a2)
        except CaseFailure as err:
            raise SystemExit(f"base case failed ({a1:#x}, {a2:#x}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005a5470 attack_roll_zero_extra")

    if args.mutation_check:
        claims = ("third_arg_not_zero", "args_swapped", "return_dropped")
        for claim in claims:
            caught = False
            for a1, a2 in cases[:8]:
                rig.answer = random.Random(a1 ^ (a2 << 3)).randrange(1, 0x10000)
                try:
                    verify(machine, rig, a1, a2, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005a5470.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()