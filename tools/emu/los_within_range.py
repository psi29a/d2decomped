# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005a94c0 (squared-range-gated LOS probe, clear answers 1) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python los_within_range.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005a94c0

FUN_005a94c0 is a `ret 0xc` probe with no stored pointer (XrefsTo finds none). It
takes the offset in registers at entry - ECX the x component, EAX the y component -
EDX a room-like pointer and three stack slots: `[ebp+8]` a squared-distance limit,
`[ebp+0xc]` the start point's x, `[ebp+0x10]` its y. A null EDX returns 0 before any
read or call; otherwise ECX*ECX + EAX*EAX (32-bit wrap, signed compare) must be at
most the limit or the probe also returns 0 with no call. When the gate passes it
calls FUN_0064e260 (the room line walk of monster-ai.md / skills.md "Line of sight",
mask 4) as (EDX, &(x,y), &(x+ecx, y+eax), 4) through two adjacent local pairs and
booleanises the answer with NEG/SBB/ADD: the probe returns 1 exactly when the walk
answers 0 (clear), mirroring FUN_00645910's `iVar1 == 0`.

The oracle hooks FUN_0064e260 with a synthetic answer and checks the four-argument
tuple - both endpoint pairs, in order - plus the returned dword.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5A94C0
LOS_WALK = 0x64E260
MASK = 4
CALL_LIMIT = 200


class CaseFailure(Exception):
    pass


def _s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.los_calls = []
        self.los_answer = 0

    def install(self):
        def on_walk(e):
            room = e.arg(0)
            pair_a = e.arg(1)
            pair_b = e.arg(2)
            mask = e.arg(3)
            self.los_calls.append((room,
                                   _s32(self.machine.s32(pair_a)),
                                   _u32(self.machine.s32(pair_a + 4)),
                                   _s32(self.machine.s32(pair_b)),
                                   _u32(self.machine.s32(pair_b + 4)),
                                   mask))
            return self.los_answer

        self.machine.hook(LOS_WALK, on_walk, 4)

    def run(self, dx, dy, room, limit, ax, ay):
        self.los_calls.clear()
        return _u32(self.machine.call(FUNC, limit, ax, ay, ecx=dx, edx=room,
                                      regs={"EAX": dy}, limit=CALL_LIMIT))


def expected(cfg, claim=None):
    """(walk calls, returned dword) for the real run to produce."""
    room = cfg["room"]
    dx, dy = cfg["dx"], cfg["dy"]
    ax, ay = cfg["ax"], cfg["ay"]
    limit = cfg["limit"] if claim != "limit_from_second_arg" else cfg["ax"]
    calls = []
    ret = 0
    if room != 0 or claim == "null_room_proceeds":
        gate_x, gate_y = dx, dy
        total = _s32(_s32(gate_x * gate_x) + _s32(gate_y * gate_y))
        strict = claim == "range_gate_strict_less"
        if (total < limit) if strict else (total <= limit):
            pair_a = (ax, ay) if claim != "pair_order_swapped" else (ay, ax)
            bx_off, by_off = dx, dy
            if claim == "point_endpoints_ignored":
                bx_off = by_off = 0
            elif claim == "dy_offset_ignored":
                by_off = 0
            pair_b = (_u32(ax + bx_off), _u32(ay + by_off))
            mask = MASK if claim != "mask_wrong" else 6
            calls = [(room, _s32(pair_a[0]), _u32(pair_a[1]), _s32(pair_b[0]), _u32(pair_b[1]), mask)]
            answer = cfg["los"]
            ret = (1 if answer == 0 else 0) if claim != "polarity_inverted" \
                else (0 if answer == 0 else 1)
    return calls, _u32(ret)


def verify(machine, rig, cfg, claim=None):
    want_calls, want_ret = expected(cfg, claim)
    rig.los_answer = cfg["los"]
    got = rig.run(cfg["dx"], cfg["dy"], cfg["room"], cfg["limit"], cfg["ax"], cfg["ay"])
    if list(rig.los_calls) != want_calls:
        raise CaseFailure(f"walk calls {rig.los_calls} want {want_calls}")
    if got != _u32(want_ret):
        raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want_ret):08x}")


def make_cfg(machine, seed):
    rng = random.Random(seed)
    dx = rng.choice([rng.randrange(-50, 51), 0, 1, -1])
    dy = rng.choice([rng.randrange(-50, 51), 0, 3, -4])
    limit = rng.choice([dx * dx + dy * dy, dx * dx + dy * dy - 1, dx * dx + dy * dy + 1,
                        rng.randrange(-64, 4096)])
    room = rng.choice([0x20000000, 0])
    return dict(dx=dx, dy=dy, limit=limit, room=room if room else 0x21000000,
                ax=rng.randrange(-5000, 5001), ay=rng.randrange(-5000, 5001),
                los=rng.choice([0, 1]))


def fixed_cfgs(machine):
    """Hand-picked corners: the equality boundary of the gate, wrap-ish sums, null room,
    both walk answers and a dy-only / dx-only offset."""
    return [
        dict(dx=3, dy=4, limit=25, room=0x20000000, ax=10, ay=20, los=0),  # sum == limit -> calls
        dict(dx=3, dy=4, limit=24, room=0x20000000, ax=10, ay=20, los=0),  # one over -> silent 0
        dict(dx=-60000, dy=0, limit=0x7FFFFFFF, room=0x20000000, ax=5, ay=5, los=1),  # big square, still <=
        dict(dx=0x4000, dy=0x4000, limit=0x7FFFFFFE, room=0x20000000, ax=5, ay=5, los=1),  # wraps in 32 bits
        dict(dx=5, dy=7, limit=1000, room=0, ax=99, ay=-99, los=1),       # null room -> 0, no call
        dict(dx=0, dy=0, limit=0, room=0x20000000, ax=7, ay=7, los=0),     # zero offset at the boundary
        dict(dx=12, dy=-5, limit=200, room=0x20000000, ax=-8, ay=-8, los=1),
    ]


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

    fixed = fixed_cfgs(machine)
    cfgs = list(fixed)
    seed = args.seed
    while len(cfgs) < args.count:
        cfgs.append(make_cfg(machine, seed + len(cfgs)))

    made = 0
    for cfg in cfgs[:args.count]:
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (cfg {cfg}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005a94c0 los_within_range")

    if args.mutation_check:
        claims = ("null_room_proceeds", "range_gate_strict_less", "limit_from_second_arg",
                  "pair_order_swapped", "point_endpoints_ignored", "dy_offset_ignored",
                  "mask_wrong", "polarity_inverted")
        for claim in claims:
            caught = False
            for cfg in fixed + cfgs:
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005a94c0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()