# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005c0d20 (list element at) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python list_element_at.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005c0d20

FUN_005c0d20 is the guarded read side of the affix-list family (names.tsv's
`affix_pick_add`, FUN_005c0d00, writes entries at +count×8 of a list its caller
passes in ECX). It takes EAX an element index and ECX the list base, with one stack
argument at [ebp+8] holding the entry count; it cleans 0x4 bytes. A signed compare
against that count picks the branch: below it, the pointer to entry `index`
(base + index×8) comes back in EAX; at or above it, zero does. Both operands are
read as signed dwords, so a negative index still indexes forward — the function is
a raw address computation with no clamping beyond the upper bound.

XrefsTo for the entry came back empty (measured 2026-12-10), matching the TODO's
zero-callers note; the affix-list shape it serves is named by its neighbour, not
by this function's own call sites. It is a leaf — no internal calls to hook — so
the oracle checks the returned dword against a model across index values around
the bound, negative and zero indices, and two bases, with mutants that plant an
off-by-one bound, an unsigned comparison and a wrong stride in the model.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5C0D20
CALL_LIMIT = 200


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def expected(cfg, claim=None):
    index = cfg["index"]
    limit = _s32(_u32(cfg["limit"]))
    base = cfg["base"]
    stride = 4 if claim == "stride_4" else 8
    if claim == "unsigned_cmp":
        passes = (index & 0xFFFFFFFF) < (limit & 0xFFFFFFFF)
    elif claim == "off_by_one":
        passes = index <= limit
    else:
        passes = index < limit
    return _u32(base + index * stride) if passes else 0


def verify(machine, cfg, claim=None):
    want = expected(cfg, claim)
    got = machine.call(FUNC, _u32(cfg["limit"]), ecx=cfg["base"],
                       regs={"EAX": _s32(cfg["index"])}, limit=CALL_LIMIT)
    if got != want:
        raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want):08x}")


def make_case(machine, seed):
    rng = random.Random(seed)
    base = _u32(machine.alloc(0x100))
    limit = rng.choice((0, rng.randrange(1, 0x40)))   # small entry counts, and zero
    index = rng.choice((rng.randrange(-4, max(limit, 1)), limit - 1 if limit else -1,
                        limit, limit + 1, -1, 0,
                        0x7FFFFFFF, -0x7FFFFFFF - 1))
    return dict(base=base, index=index, limit=limit)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261231)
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

    made = 0
    seed = args.seed
    while made < args.count:
        cfg = make_case(machine, seed + made)
        try:
            verify(machine, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005c0d20 list_element_at")

    if args.mutation_check:
        claims = ("off_by_one", "unsigned_cmp", "stride_4")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = make_case(machine, args.seed + 9000 + probe)
                try:
                    verify(machine, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005c0d20.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()