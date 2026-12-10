# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005bf060 (item stat carry to unit) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_stat_carry_to_unit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005bf060

FUN_005bf060 is a frame function that reads one stack argument at [ebp+8] (a source
object A, which the callees below treat as type-4) with the destination unit in EDX,
and cleans 0x14 bytes of stack arguments. It resolves a code from A through
FUN_00629da0, keeps that code when it is non-negative and below the row count at the
data tables +0xbd4 (the same bound unit_stat_value uses), reads stat 0x47 from A with
unit_stat_value(A, 0x47, 0), and when both come out usable adds the stat value to the
unit's list through FUN_006272b0, returning 1; every rejected path returns 0. The code
or the stat value being zero (signed below, at or above the bound) stops the run with
no later calls. XrefsTo for the entry came back empty (measured 2026-12-10).

The oracle stages its own tables pointer at the global 0x744304 with a chosen row
count, hooks the three callees with their real stack cleanups (RET 4, RET 0xc and
RET 0x10), and checks each call tuple plus the return against the model; mutants cover
both bounds directions, the zero-stat gate, the stat id, the layer argument and the
order of the set tuple.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5BF060
ID_GET = 0x629DA0
STAT_VALUE = 0x625480
SET_STAT = 0x6272B0
TABLES_GLOBAL = 0x744304
ROW_COUNT_OFF = 0xBD4
CALL_LIMIT = 600


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.id_calls = []
        self.stat_calls = []
        self.set_calls = []
        self.id_val = 5
        self.stat_val = 9

    def install(self):
        m = self.machine

        def on_id_get(e):
            self.id_calls.append(_u32(e.arg(0)))
            return _s32(self.id_val) & 0xFFFFFFFF

        def on_stat_value(e):
            self.stat_calls.append((_u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
            return _s32(self.stat_val) & 0xFFFFFFFF

        def on_set_stat(e):
            self.set_calls.append((_u32(e.arg(0)), _u32(e.arg(1)),
                                   _u32(e.arg(2)), _u32(e.arg(3))))
            return 0x7

        m.hook(ID_GET, on_id_get, 1)
        m.hook(STAT_VALUE, on_stat_value, 3)
        m.hook(SET_STAT, on_set_stat, 4)


def expected(cfg, claim=None):
    a = _u32(cfg["a"])
    unit = _u32(cfg["unit"])
    id_val = _s32(_u32(cfg["id_val"]))
    count = _u32(cfg["count"])
    id_calls = [a]
    upper_fail = id_val > count if claim == "count_gate_inclusive" else id_val >= count
    if (id_val < 0 and claim != "neg_id_gate_open") or upper_fail:
        return id_calls, [], [], 0
    stat_id = 0x46 if claim == "stat_id_wrong" else 0x47
    layer = 1 if claim == "layer_wrong" else 0
    stat_calls = [(a, _u32(stat_id), _u32(layer))]
    if _s32(_u32(cfg["stat_val"])) == 0 and claim != "zero_stat_sets_anyway":
        return id_calls, stat_calls, [], 0
    first, second = (id_val, _s32(_u32(cfg["stat_val"]))) \
        if claim != "set_tuple_swapped" else (_s32(_u32(cfg["stat_val"])), id_val)
    set_calls = [(unit, _s32(first) & 0xFFFFFFFF,
                  _s32(second) & 0xFFFFFFFF, 0)]
    return id_calls, stat_calls, set_calls, 1


def verify(machine, rig, cfg, claim=None):
    want_id, want_stat, want_set, want_ret = expected(cfg, claim)
    for lst in (rig.id_calls, rig.stat_calls, rig.set_calls):
        lst.clear()
    rig.id_val = _s32(_u32(cfg["id_val"]))
    rig.stat_val = _s32(_u32(cfg["stat_val"]))
    machine.w32(TABLES_GLOBAL, _u32(cfg["tables"]))
    machine.w32(_u32(cfg["tables"]) + ROW_COUNT_OFF, _u32(cfg["count"]))
    got = machine.call(FUNC, _u32(cfg["a"]), 0, 0, 0, 0, edx=_u32(cfg["unit"]),
                       limit=CALL_LIMIT)
    checks = (("id_get", rig.id_calls, want_id), ("stat_value", rig.stat_calls,
              want_stat), ("set_stat", rig.set_calls, want_set))
    for name, got_l, want_l in checks:
        if list(got_l) != list(want_l):
            raise CaseFailure(f"{name} calls {list(got_l)} want {list(want_l)}")
    if got != _u32(want_ret):
        raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want_ret):08x}")


def make_case(machine, seed):
    rng = random.Random(seed)
    tables = _u32(machine.alloc(16))
    count = rng.randrange(2, 40)
    pick = rng.randrange(10)
    if pick < 3:
        id_val = -rng.randrange(1, 50)
    elif pick < 5:
        id_val = count
    else:
        id_val = rng.randrange(0, count)
    stat_val = 0 if rng.randrange(3) == 0 else rng.randrange(-9, 40) or 7
    return dict(a=_u32(machine.alloc(16)), unit=_u32(machine.alloc(16)),
                tables=tables, count=count, id_val=id_val, stat_val=stat_val)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261219)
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

    made = 0
    seed = args.seed
    while made < args.count:
        cfg = make_case(machine, seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005bf060 item_stat_carry_to_unit")

    if args.mutation_check:
        claims = ("neg_id_gate_open", "count_gate_inclusive", "zero_stat_sets_anyway",
                  "stat_id_wrong", "layer_wrong", "set_tuple_swapped")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = make_case(machine, args.seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005bf060.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()