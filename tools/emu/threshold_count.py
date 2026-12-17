# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's threshold_count, FUN_0044cca0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u threshold_count.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 0044cca0

FUN_0044cca0 (`threshold_count`) takes the value n in ECX and one stack word m
(`RET 0x4`) and returns, in EAX, how many of five signed tests hold: m < 7,
n > 1, n > 9, n > 0x13, n > 0x1d — net-join.md:410's row. The only caller is
the main loop `FUN_0044efa0` at 0x44f1c5, which passes a scaled counter as n
and DAT_007a04a8 as m, then tests the answer against DAT_007a0704.

The oracle is a pure function run: no hooks, and the entry's frame plus the
`RET 0x4` are checked through the settled ESP. The mutants bend one comparison
at a time: the m test's boundary, the signedness of either operand, one
threshold boundary, one threshold value, or a dropped test.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x44CCA0
THRESHOLDS = (1, 9, 0x13, 0x1D)
M_LIMIT = 7


class CaseFailure(Exception):
    pass


class Case:
    """One call: the value n (ECX) and the stack word m."""

    def __init__(self, n, m):
        self.n = n & 0xFFFFFFFF
        self.m = m & 0xFFFFFFFF


def signed(word):
    return word - 0x100000000 if word >= 0x80000000 else word


def model(case, claim=None):
    """How many tests hold: computed from the case alone."""
    n, m = case.n, case.m
    if claim == "unsigned_m":
        m_n = m
    else:
        m_n = signed(m)
    if claim == "unsigned_n":
        n_s = n
    else:
        n_s = signed(n)
    limit = M_LIMIT + 1 if claim == "m_test_wrong" else M_LIMIT
    count = 1 if m_n < limit else 0
    for threshold in THRESHOLDS:
        if claim == "threshold_boundary" and threshold == THRESHOLDS[0]:
            count += 1 if n_s >= threshold else 0
        elif claim == "threshold_value" and threshold == 0x13:
            count += 1 if n_s > 0x12 else 0
        else:
            count += 1 if n_s > threshold else 0
    if claim == "first_test_dropped":
        count = max(0, count - (1 if (1 if m_n < M_LIMIT else 0) else 0))
    return count


CLAIMS = (
    "m_test_wrong",
    "unsigned_m",
    "unsigned_n",
    "threshold_boundary",
    "threshold_value",
    "first_test_dropped",
)


def fixed_cases():
    return [
        Case(2, 0),                    # m yes, n > 1: 2
        Case(0x14, 7),                 # m no, n > 1/9/0x13: 3
        Case(0xFFFFFFFF, 0),           # n = -1: only m: 1
        Case(0, 0x80000000),           # m = INT_MIN (< 7): 1
        Case(1, 0),                    # n = 1 is not > 1: 1
        Case(0x13, 0),                 # n = 0x13 is not > 0x13: 1
        Case(0, 0),                    # only m: 1
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        if rng.random() < 0.5:
            n = rng.choice([rng.getrandbits(32), rng.randrange(-40, 40),
                            rng.randrange(-0x100, 0x100)])
        else:
            n = rng.getrandbits(32)
        if rng.random() < 0.5:
            m = rng.choice([rng.getrandbits(32), rng.randrange(-20, 20),
                            rng.randrange(0, 16)])
        else:
            m = rng.getrandbits(32)
        cases.append(Case(n, m))
    return cases[:count]


def describe(case):
    return f"n={signed(case.n):#x} m={signed(case.m):#x}"


def verify(machine, case, entry_sp, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    eax = machine.call(ADDR, case.m, ecx=case.n, limit=200)
    want = model(case, claim)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(case)}: the call did not return")
    if eax != want:
        raise CaseFailure(f"{describe(case)}: EAX {eax:#x}, model says {want:#x}")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != entry_sp + 8:
        raise CaseFailure(f"{describe(case)}: ESP {sp:#x}, the RET 0x4 wants {entry_sp + 8:#x}")
    return eax


def main():
    parser = argparse.ArgumentParser(description="the threshold count")
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 8      # the return word plus one argument
    cases = fixed_cases()
    cases += random_cases(rng, max(0, args.count - len(cases)))

    for number, case in enumerate(cases):
        try:
            verify(machine, case, entry_sp)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} threshold_count")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, case, entry_sp, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{ADDR:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()
