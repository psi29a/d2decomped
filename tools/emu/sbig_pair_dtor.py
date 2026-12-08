# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041d530 (destroys the two SBig handles of a slot pair) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sbig_pair_dtor.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041d530

FUN_0041d530 is the destructor twin of FUN_0041d4d0 (sbig_pair_ctor): with the slot pair in
ECX it calls sbig_delete (FUN_00424e40, named) twice — first on the pointer at slot + 4, then
on the pointer at slot + 0 — and does not clear either slot. Five call sites exist (four in
FUN_0041d590, one in FUN_0041d6d0, all unnamed); they mirror the constructor's stack locals.
The trailing EAX is whatever sbig_delete leaves behind, so the oracle checks the deletion
sequence only and documents the register tail as incidental.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x41D530
SBIG_DELETE = 0x424E40       # sbig_delete (names.tsv): frees its argument when non-null, ret $4

STUB_RET = 0x12345678        # value the hooked callee returns; not part of the contract


class CaseFailure(Exception):
    pass


SENTINELS = (0xAAAA1111, 0xBBBB2222)   # fake handles seeded into the two slots


def model(s_head, s_second, mode=None):
    """The observable contract: the sequence of pointers handed to sbig_delete."""
    if mode == "swapped":
        return [s_head, s_second]
    if mode == "head_only":
        return [s_head]
    if mode == "second_member_twice":   # deletes slot+4 twice (a plausible copy-paste bug)
        return [s_second, s_second]
    return [s_second, s_head]


def check(machine, seen, counter, v, sentinels, mode=None):
    machine.w32(v, sentinels[0])            # *V   = first handle
    machine.w32(v + 4, sentinels[1])        # *(V+4) = second handle
    want_seq = model(sentinels[0], sentinels[1], mode)
    seen.clear()
    counter[0] = 0

    machine.call(ADDR, regs={"ECX": v})         # trailing EAX is incidental; not compared

    problems = []
    if seen != want_seq:
        problems.append(f"sbig_delete called with {[hex(a) for a in seen]}, "
                        f"expected {[hex(a) for a in want_seq]}")
    if problems:
        raise CaseFailure(f"slots at {v:#x}: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261208)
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
    seen, counter = [], [0]

    def delete_stub(e):             # sbig_delete stand-in: record the pointer it receives
        counter[0] += 1
        seen.append(e.arg(0))
        return STUB_RET

    machine.hook(SBIG_DELETE, delete_stub, 1)

    def run(v, sentinels=SENTINELS, mode=None):
        check(machine, seen, counter, v, sentinels, mode)

    fixed = [machine.alloc(8), machine.alloc(16)]       # distinct slot pairs
    run(fixed[0])                                       # default sentinels
    run(fixed[1], sentinels=(0, 0))                     # NULL handles pass through verbatim

    rng = random.Random(args.seed)
    made = 2
    while made < args.count:
        made += 1
        base = rng.randrange(0x10000000, 0x40000000)
        run(machine.alloc(8), sentinels=(base + rng.randrange(0, 256), base + rng.randrange(256, 512)))
    print("all scenarios ok")

    if args.mutation_check:
        mutants = [
            ("deletes the slots in construction order", "swapped", fixed[0], SENTINELS),
            ("deletes only the head slot", "head_only", fixed[1], SENTINELS),
            ("deletes the second member twice", "second_member_twice", fixed[0], SENTINELS),
        ]
        for name, mode, v, sentinels in mutants:
            try:
                run(v, sentinels=sentinels, mode=mode)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught at {v:#x}")
        print("mutants ok")


if __name__ == "__main__":
    main()