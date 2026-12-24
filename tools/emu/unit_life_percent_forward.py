# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005dd280 (life-percent forwarder to FUN_00621f20) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_life_percent_forward.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005dd280

FUN_005dd280 is a seven-byte thunk: PUSH ECX / CALL FUN_00621f20 / RET. It hands the
pointer in ECX to FUN_00621f20 — the whole-point life percentage (stat 6 >> 8 * 100 /
max_life >> 8, which d2d ports as monster.life_pct(), components/game/ai/units.hpp:499) —
as its one stack word (the callee reads [EBP+8] and ends on RET 4), and passes the
callee's EAX back through. The monster-AI threshold checks call it with their unit
(0x5e31bb, 0x5eff8a, 0x5f07e9, 0x5f1939) and compare the answer against a table word or
25; mon_ais.py hooks it beside the real callee. The oracle hooks FUN_00621f20 to record
the pointer it receives instead of letting the stat reads run, then compares against a
one-line model, as sbig_delete_head.py does for its sibling thunk.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5DD280
LIFE_PCT = 0x621F20           # FUN_00621f20: ret $4, one stack word (the unit), life % in EAX

STUB_RET = 0x12345678         # value the hooked callee returns; the thunk passes it through


class CaseFailure(Exception):
    pass


def model(passed_from, mode=None):
    """The observable contract: ECX itself is forwarded. `mode` plants a bug."""
    if mode == "forwards_the_head_field":      # mutant that pushes [ECX] like FUN_0041d330
        return passed_from["head"]
    if mode == "forwards_null":                 # mutant that drops the pointer to 0
        return 0
    return passed_from["obj"]


def check(machine, seen, obj_addr, fields, mode=None):
    machine.w32(obj_addr, fields[0] & 0xFFFFFFFF)

    seen.clear()
    got_eax = machine.call(ADDR, regs={"ECX": obj_addr})

    want_passed = model({"obj": obj_addr, "head": fields[0]}, mode)
    problems = []
    if len(seen) != 1:
        problems.append(f"forwarded {len(seen)} call(s), expected exactly 1")
    elif seen[0] != (want_passed & 0xFFFFFFFF):
        problems.append(f"life-percent callee got {seen[0]:#x}, expected {want_passed:#x}")
    if got_eax != STUB_RET:
        problems.append(f"eax {got_eax:#x} != stub ret {STUB_RET:#x}")
    if problems:
        raise CaseFailure("obj fields [" + ", ".join(f"{v & 0xFFFFFFFF:#x}" for v in fields)
                          + "]: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261222)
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
    seen = []

    def life_pct_stub(e):                    # the callee: record the pointer, return a marker
        seen.append(e.arg(0))
        return STUB_RET

    machine.hook(LIFE_PCT, life_pct_stub, 1)

    fixed = [
        (0x11111111, 0x22222222, 0x33333333), # distinguishable fields: a head-field push shows
        (0, 0xABCD1234, 0),                   # the pointer is forwarded even with a zero head
        (0x80000000, 1, 2),                   # high-bit pointer survives the forward
        (0xFFFFFFFF, 0xFFFFFFFE, 0),          # near-null and all-ones neighbours
    ]

    def run_fixed(fields, mode=None):
        obj = machine.alloc(16)
        check(machine, seen, obj, fields, mode)

    for fields in fixed:
        run_fixed(list(fields))

    rng = random.Random(args.seed)
    made = len(fixed)
    while made < args.count:
        made += 1
        fields = [rng.randrange(0, 2 ** 32) for _ in range(3)]
        if rng.random() < 0.25:
            fields[0] = 0                     # bias toward the zero-head path
        run_fixed(fields)
    print("all scenarios ok")

    if args.mutation_check:
        mutants = [
            ("forwards the head field instead", "forwards_the_head_field",
             (0x11111111, 0x22222222, 0)),
            ("forwards null instead of the pointer", "forwards_null",
             (0x11111111, 0, 0)),
        ]
        for name, mode, fields in mutants:
            try:
                run_fixed(list(fields), mode=mode)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught on {[hex(f) for f in fields]}")
        print("mutants ok")


if __name__ == "__main__":
    main()