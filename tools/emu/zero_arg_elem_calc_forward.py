# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005a9f90 (zero-arg forward to the element calc) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python zero_arg_elem_calc_forward.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005a9f90

FUN_005a9f90 is a 26-byte thunk reached only through the pointer table at 0x73c84c
(XrefsTo shows one data xref among the 0x5a9xxx callback slots; no direct caller). It
takes one stack argument: when that argument is zero it pushes another zero and calls
FUN_005a9e10 (T361 in TODO.md, the item-table based calculation), letting the callee's
answer pass through untouched; any non-zero argument returns 0 without calling.

The oracle hooks FUN_005a9e10 with a synthetic answer and checks which calls happen
and the returned dword on both branches.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5A9F90
ELEM_CALC = 0x5A9E10
CALL_LIMIT = 40


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.calc_calls = []
        self.answer = 0

    def install(self):
        def on_calc(e):
            self.calc_calls.append(e.arg(0))
            return self.answer

        self.machine.hook(ELEM_CALC, on_calc, 1)

    def run(self, arg):
        self.calc_calls.clear()
        return _u32(self.machine.call(FUNC, arg, limit=CALL_LIMIT))


def _u32(v):
    return v & 0xFFFFFFFF


def expected(cfg, claim=None):
    """(calc calls, returned dword) for the real run."""
    if claim == "always_calls":
        # wrong model: a non-zero arg would also call and return the answer
        return [cfg["expected_call_arg"]], _u32(cfg["answer"])
    if cfg["arg"] != 0 and claim != "nonzero_arg_forwards":
        return [], 0
    calls = [cfg["expected_call_arg"]]
    if claim == "call_with_one":
        calls = [1]
    ret = 0 if claim == "return_zero_instead" else cfg["answer"]
    return calls, _u32(ret)


def verify(machine, rig, cfg, claim=None):
    want_calls, want_ret = expected(cfg, claim)
    rig.answer = cfg["answer"]
    got = rig.run(cfg["arg"])
    if list(rig.calc_calls) != want_calls:
        raise CaseFailure(f"calc calls {rig.calc_calls} want {want_calls}")
    if got != _u32(want_ret):
        raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want_ret):08x}")


def make_cfgs():
    rng = random.Random(0x5A9F)
    fixed = [
        dict(arg=0, expected_call_arg=0, answer=7),
        dict(arg=1, expected_call_arg=0, answer=-3),
        dict(arg=0, expected_call_arg=0, answer=0),
        dict(arg=-1, expected_call_arg=0, answer=99),
        dict(arg=0x7FFFFFFF, expected_call_arg=0, answer=-1),
    ]
    cfgs = list(fixed)
    while len(cfgs) < 32:
        arg = rng.choice([0, rng.randrange(1, 1 << 16), -rng.randrange(1, 1 << 16)])
        cfgs.append(dict(arg=arg, expected_call_arg=0,
                         answer=rng.choice([0, 1, -1, 42, -0x5A])) )
    return cfgs


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261210)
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
    rig.install()
    cfgs = make_cfgs()

    made = 0
    for cfg in cfgs[:args.count]:
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (cfg {cfg}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005a9f90 zero_arg_elem_calc_forward")

    if args.mutation_check:
        claims = ("nonzero_arg_forwards", "call_with_one", "return_zero_instead", "always_calls")
        for claim in claims:
            caught = False
            for cfg in cfgs:
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005a9f90.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()