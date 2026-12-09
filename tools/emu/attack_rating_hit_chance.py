# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005a88e0 (kToHit-stat rating into the hit roll, normalised to 0/1) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python attack_rating_hit_chance.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005a88e0

FUN_005a88e0 is a 42-byte adapter with no stored pointer (XrefsTo finds none). Two
stack arguments arrive ([ebp+8] attacker, [ebp+0xc] target) and ECX an extra unit.
When that incoming ECX is non-null the stat read FUN_00625480(unit, 0x13= kToHit, 0)
supplies a rating; a null one skips the stat read and leaves the rating at 0 - so
the rating unit and the rolled attacker are two different values by design. The
adapter then calls d2d_combat_hit_chance (FUN_0057d9b0, fastcall) as
(attacker, target, rating, 1) and normalises its answer with NEG/SBB/NEG: any
non-zero becomes exactly 1, zero stays 0.

The oracle hooks the stat getter and the hit roll, keeping a synthetic rating and
roll answer; it checks which calls happen and each tuple: (unit, kToHit, 0) for the
read, (attacker, target, rating, 1) for the roll, and the strict boolean return.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5A88E0
GET_STAT = 0x625480
HIT_ROLL = 0x57D9B0
K_TO_HIT = 0x13


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.gets = []
        self.rolls = []
        self.rating = 0
        self.roll = 0

    def run(self, attacker, target, unit_in):
        self.gets.clear()
        self.rolls.clear()
        self.machine.call(FUNC, attacker & 0xFFFFFFFF, target & 0xFFFFFFFF,
                          ecx=unit_in & 0xFFFFFFFF, limit=200)
        return self.machine.mu.reg_read(UC_X86_REG_EAX)


def install(machine, rig):
    def on_get(e):
        rig.gets.append((e.arg(0), e.arg(1), e.arg(2)))
        return rig.rating

    def on_roll(e):
        rig.rolls.append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                          e.arg(0), e.arg(1)))
        return rig.roll

    machine.hook(GET_STAT, on_get, 3)
    machine.hook(HIT_ROLL, on_roll, 2)


def model(cfg, claim=None):
    """(gets, rolls, returned) the real run should produce."""
    attacker, target = cfg["attacker"], cfg["target"]
    unit = cfg["unit_in"]
    gets = []
    rating = 0
    stat_unit = attacker if claim == "stat_from_stack_attacker" else unit
    if stat_unit != 0 or claim == "null_unit_reads_stat":
        gets = [(stat_unit, K_TO_HIT, 0)]
        rating = cfg["rating"]
    want_rating = 0 if claim == "rating_not_passed" else rating
    rolls = [(attacker, target, want_rating, 1 if claim != "last_stack_arg_zero" else 0)]
    raw = cfg["roll"]
    returned = raw & 0xFFFF if claim == "roll_result_not_normalized" else (1 if raw != 0 else 0)
    return (gets, rolls, returned)


def verify(machine, rig, cfg, claim=None):
    want_gets, want_rolls, want_ret = model(cfg, claim)
    got = rig.run(cfg["attacker"], cfg["target"], cfg["unit_in"])
    if list(rig.gets) != want_gets:
        raise CaseFailure(f"gets {rig.gets} want {want_gets}")
    if list(rig.rolls) != want_rolls:
        raise CaseFailure(f"rolls {rig.rolls} want {want_rolls}")
    if got != (want_ret & 0xFFFFFFFF):
        raise CaseFailure(f"eax=0x{got:x} want 0x{want_ret & 0xFFFFFFFF:x}")


def make_cfgs():
    rng = random.Random(0x5A88)
    # distinct attacker / unit_in values so the two-value design is visible; a null
    # unit_in exercises the skipped stat read; roll spans zero, negative and large.
    fixed = [(11, 22, 33, 3, -5), (7, 8, 0, 5, 1), (9, 9, 4, 0, 0x20),
             (0, 5, 33, 5, 0), (16, 16, 0, 5, -7)]
    cfgs = [dict(attacker=a, target=t, unit_in=u, rating=r, roll=x)
            for a, t, u, r, x in fixed]
    while len(cfgs) < 32:
        unit_in = rng.choice([0, rng.randrange(1, 64), rng.randrange(1, 64)])
        cfgs.append(dict(attacker=rng.randrange(64), target=rng.randrange(64),
                         unit_in=unit_in, rating=rng.randrange(-4, 300),
                         roll=rng.choice([0, 1, -1, -7, 2, 0x7F])))
    return cfgs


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

    cfgs = make_cfgs()
    made = 0
    while made < args.count:
        cfg = dict(cfgs[made % len(cfgs)])
        rig.rating = cfg["rating"]
        rig.roll = cfg["roll"]
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (cfg {cfg}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005a88e0 attack_rating_hit_chance")

    if args.mutation_check:
        claims = ("null_unit_reads_stat", "rating_not_passed", "last_stack_arg_zero",
                  "roll_result_not_normalized", "stat_from_stack_attacker")
        for claim in claims:
            caught = False
            for base in cfgs:
                cfg = dict(base)
                rig.rating = cfg["rating"]
                rig.roll = cfg["roll"]
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005a88e0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()