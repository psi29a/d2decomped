#!/usr/bin/env python3
"""Differential oracle for object blasts: FUN_00584240 -> FUN_00641890
(exploding barrel integer-subtile reach <= 3) and FUN_005dfa00 -> FUN_0057c1e0
-> FUN_0057c6c0 / FUN_0057a980 (physical and fire blast reduction, -100..100
resist clamp, 64-bit MulDiv without 32-bit overflow, MDR before fire resist,
and gear fire absorb heal-before-damage).

What game.exe 1.14d does:
  1. FUN_00641890(stack unit, stack point_xy, stack radius):
     - Reads the unit's integer subtile coordinates (FUN_006488c0 / FUN_00648900
       for players/monsters) and returns 1 iff dx*dx + dy*dy <= radius*radius.
     - FUN_00584240 calls FUN_00641890(unit, &barrel_pos, 3) for every player
       and monster in the barrel's room.
  2. FUN_005dfa00 -> FUN_0057c1e0 -> FUN_0057c6c0:
     - Type 0 (exploding barrel / physical trap) sets D2Damage.physical (+0x08);
       FUN_0057c1e0 subtracts flat DR (stat 34 << 8) first, clamps physical
       resist (stat 36) to [-100, 100], and scales via 64-bit MulDiv (FUN_00483360).
     - Type 1 (Burning Soul / fire trap) sets D2Damage.fire (+0x10);
       FUN_0057c1e0 -> FUN_0057bf80 subtracts MDR (stat 35 << 8) before fire
       resist (stat 39), then FUN_0057bf10 applies % fire absorb (stat 142,
       capped at 40%) and flat fire absorb (stat 143 << 8).
     - FUN_0057c6c0 calls FUN_0057a980 (0057c844) with the absorbed total (+0x48)
       BEFORE subtracting the damage total (+0x4c) from life (stat 6), clamping
       heal at max_life and setting life < 256 to 0.

Run:
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \\
      /opt/emu/bin/python object_blast.py
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \\
      /opt/emu/bin/python object_blast.py --mutation-check
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \\
      /opt/emu/bin/python object_blast.py --dump-cases > ../../tests/object_blast_cases.inc.tmp \\
      && mv ../../tests/object_blast_cases.inc.tmp ../../tests/object_blast_cases.inc
"""
import argparse
import sys
from dataclasses import dataclass

import emu

ADDR_SUBTILE_REACH = 0x641890
ADDR_REDUCE_RECORD = 0x57C1E0
ADDR_APPLY_RECORD = 0x57C6C0

STAT_LIFE = 6
STAT_MAX_LIFE = 7
STAT_DR_FLAT = 34
STAT_MDR = 35
STAT_DR_PCT = 36
STAT_FIRE_RES = 39
STAT_ABS_FIRE_PCT = 142
STAT_ABS_FIRE_FLAT = 143


def s32(v: int) -> int:
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def mul_div(value: int, times: int, over: int) -> int:
    return int((value * times) / over)


@dataclass(frozen=True)
class BarrelReachCase:
    name: str
    dx: int
    dy: int
    radius: int


@dataclass(frozen=True)
class BlastLifeCase:
    name: str
    kind: int  # 0 = physical, 1 = fire
    target_type: int  # 0 = player, 1 = monster
    life: int
    max_life: int
    damage: int
    flat: int
    res: int
    abs_pct: int
    abs_flat: int


REACH_CASES = [
    BarrelReachCase("same_subtile", 0, 0, 3),
    BarrelReachCase("cardinal_edge_3", 3, 0, 3),
    BarrelReachCase("cardinal_out_4", 4, 0, 3),
    BarrelReachCase("diag_2_2_in", 2, 2, 3),
    BarrelReachCase("diag_3_1_out", 3, 1, 3),
    BarrelReachCase("neg_2_2_in", -2, -2, 3),
]

BLAST_CASES = [
    # Physical blasts (type 0): flat DR before % DR, [-100, 100] clamp, 64-bit MulDiv
    BlastLifeCase("phys_flat_then_pct50", 0, 0, 20000, 20000, 10000, 10, 50, 0, 0),
    BlastLifeCase("phys_monster_amp_floor_neg100", 0, 1, 50000, 50000, 10000, 0, -150, 0, 0),
    BlastLifeCase("phys_large_no_i32_overflow", 0, 1, 200000000, 200000000, 30000000, 0, 25, 0, 0),
    BlastLifeCase("phys_immune_100", 0, 1, 20000, 20000, 10000, 0, 100, 0, 0),
    BlastLifeCase("phys_leaves_under_256_kills", 0, 0, 1255, 20000, 1000, 0, 0, 0, 0),
    # Fire blasts (type 1): MDR before fire resist, % absorb (cap 40%), flat absorb, heal-before-damage
    BlastLifeCase("fire_mdr_before_res75", 1, 0, 30000, 30000, 25600, 20, 75, 0, 0),
    BlastLifeCase("fire_absorb_pct20_net_damage", 1, 0, 20000, 30000, 25600, 0, 50, 20, 0),
    BlastLifeCase("fire_absorb_pct_cap40", 1, 0, 20000, 30000, 25600, 0, 0, 60, 0),
    BlastLifeCase("fire_absorb_flat_heals_player", 1, 0, 20000, 30000, 15360, 4, 75, 0, 20),
    BlastLifeCase("fire_absorb_heal_capped_at_max", 1, 0, 29000, 30000, 15360, 4, 75, 0, 20),
    BlastLifeCase("fire_absorb_saves_from_lethal", 1, 0, 15000, 30000, 25600, 0, 0, 40, 0),
    BlastLifeCase("fire_mdr_exceeds_dmg_no_heal", 1, 0, 20000, 30000, 5120, 30, 50, 20, 5),
]


def model_reach(c: BarrelReachCase) -> int:
    return int(c.dx * c.dx + c.dy * c.dy <= c.radius * c.radius)


def model_blast_life(c: BlastLifeCase, *, bug: str | None = None) -> int:
    if c.life < 256 or c.damage <= 0:
        return c.life
    clamped_res = min(c.res, 100) if bug == "no_neg_res_floor" else max(-100, min(100, c.res))
    if c.kind == 0:
        after_flat = max(c.damage - (c.flat << 8), 0)
        if bug == "i32_overflow":
            prod = s32(after_flat * (100 - clamped_res))
            total = int(prod / 100)
        else:
            total = mul_div(after_flat, 100 - clamped_res, 100)
        life = c.life - max(total, 0)
        return 0 if life < 256 else life

    # Fire blast (type 1)
    after_mdr = c.damage - (c.flat << 8)
    after_res = mul_div(after_mdr, 100 - clamped_res, 100) if after_mdr > 0 else after_mdr
    after_abs = after_res
    if bug != "ignore_fire_absorb":
        if c.abs_pct > 0:
            cap = c.abs_pct if bug == "no_absorb_cap" else min(c.abs_pct, 40)
            after_abs -= mul_div(after_abs, cap, 100)
        if c.abs_flat > 0:
            after_abs -= min(c.abs_flat << 8, after_abs)
    took = after_res - after_abs
    life = c.life
    if bug == "heal_after_damage":
        if after_abs > 0:
            life -= after_abs
            if life < 256:
                return 0
        if took > 0:
            life = min(life + took, c.max_life)
        return life

    if took > 0:
        life = min(life + took, c.max_life)
    if after_abs > 0:
        life -= after_abs
        if life < 256:
            return 0
    return life


class ObjectBlastOracle:
    def __init__(self) -> None:
        self.e = emu.Emu()
        e = self.e
        self.game = e.alloc(0x200)
        self.attacker = e.alloc(0x100)
        self.target = e.alloc(0x100)
        self.target_path = e.alloc(0x40)
        self.point = e.alloc(0x10)
        self.dmg = e.alloc(0x100)
        self.diff_row = e.alloc(0x100)
        self.stats: dict[tuple[int, int], int] = {}
        self.state: dict = {}

        # Hooks for FUN_00641890
        e.hook(0x6488C0, lambda em: 100 + self.state["dx"], 1)
        e.hook(0x648900, lambda em: 100 + self.state["dy"], 1)

        # Hooks for FUN_0057c1e0 -> FUN_0057c6c0 -> FUN_0057a980
        e.hook(0x611D30, lambda em: self.diff_row, 1)
        e.hook(0x57C060, lambda em: 100, 0)
        e.stub(1, {0x554200: 1, 0x620BB0: 1, 0x457490: 0})
        e.stub(
            0,
            {
                0x63EE90: 1,
                0x63E990: 1,
                0x63E940: 1,
                0x63E9F0: 2,
                0x63EDC0: 1,
                0x639DF0: 2,
                0x5C0C30: 3,
                0x5347D0: 7,
                0x5347E0: 3,
                0x61AB00: 1,
                0x621D50: 2,
                0x57AA60: 0,
                0x57AAA0: 0,
                0x57AAE0: 2,
                0x57AF80: 2,
                0x57B230: 2,
                0x57AC50: 3,
                0x57ADD0: 3,
                0x5D6410: 0,
                0x451F80: 0,
            },
        )
        e.hook(0x625480, lambda em: self.stats.get((em.arg(0), em.arg(1)), 0) & 0xFFFFFFFF, 3)
        e.hook(0x625500, lambda em: self.stats.get((em.arg(0), em.arg(1)), 0) & 0xFFFFFFFF, 3)
        e.hook(0x625D10, lambda em: self.state["max_life"] & 0xFFFFFFFF, 1)

        def hook_set_stat(em):
            self.stats[(em.arg(0), em.arg(1))] = s32(em.arg(2))
            return 0

        e.hook(0x627260, hook_set_stat, 4)
        e.hook(0x5541B0, lambda em: 1 if self.stats.get((self.target, STAT_LIFE), 0) <= 0 else 0, 0)

    def _zero(self, addr: int, size: int) -> None:
        self.e.mu.mem_write(addr, b"\x00" * size)

    def run_reach(self, c: BarrelReachCase) -> int:
        e = self.e
        self._zero(self.target, 0x100)
        tu = e.view("unit", self.target)
        tu.type = 0  # player
        tu.path = self.target_path
        e.w32(self.point + 0, 100)
        e.w32(self.point + 4, 100)
        self.state = {"dx": c.dx, "dy": c.dy}
        return int(e.call(ADDR_SUBTILE_REACH, self.target, self.point, c.radius) & 0xFF)

    def run_blast(self, c: BlastLifeCase) -> int:
        e = self.e
        self._zero(self.game, 0x200)
        self._zero(self.attacker, 0x100)
        self._zero(self.target, 0x100)
        self._zero(self.dmg, 0x100)
        self._zero(self.diff_row, 0x100)

        gv = e.view("game", self.game)
        gv.difficulty = 0
        gv.expansion = 0

        au = e.view("unit", self.attacker)
        au.type = 2  # object (barrel / burning soul / trap)
        au.id = 10

        tu = e.view("unit", self.target)
        tu.type = c.target_type
        tu["class"] = 1
        tu.id = 20
        tu.mode = 1

        self.state = {"max_life": c.max_life}
        self.stats.clear()
        self.stats[(self.target, STAT_LIFE)] = c.life
        self.stats[(self.target, STAT_MAX_LIFE)] = c.max_life
        if c.kind == 0:
            self.stats[(self.target, STAT_DR_FLAT)] = c.flat
            self.stats[(self.target, STAT_DR_PCT)] = c.res
        else:
            self.stats[(self.target, STAT_MDR)] = c.flat
            self.stats[(self.target, STAT_FIRE_RES)] = c.res
            self.stats[(self.target, STAT_ABS_FIRE_PCT)] = c.abs_pct
            self.stats[(self.target, STAT_ABS_FIRE_FLAT)] = c.abs_flat

        dv = e.view("damage", self.dmg)
        dv.flags = 1 | 4
        if c.kind == 0:
            dv.physical = c.damage
        else:
            dv.fire = c.damage

        e.call(ADDR_REDUCE_RECORD, self.target, self.dmg, ecx=self.game, edx=self.attacker)
        e.call(ADDR_APPLY_RECORD, self.target, 0, self.dmg, ecx=self.game, edx=self.attacker)
        return self.stats.get((self.target, STAT_LIFE), 0)


def dump_cases(oracle: ObjectBlastOracle) -> None:
    print("// Generated by tools/emu/object_blast.py --dump-cases")
    print("// Frozen Game.exe 1.14d oracle vectors for FUN_00641890 and FUN_005dfa00 -> FUN_0057c1e0 -> FUN_0057c6c0.")
    print("struct BarrelReachOracleCase {")
    print("    const char* name;")
    print("    int dx, dy, radius, expected_hit;")
    print("};")
    print("inline constexpr BarrelReachOracleCase kBarrelReachCases[] = {")
    for c in REACH_CASES:
        hit = oracle.run_reach(c)
        print(f'    {{ "{c.name}", {c.dx}, {c.dy}, {c.radius}, {hit} }},')
    print("};")
    print()
    print("struct BlastLifeOracleCase {")
    print("    const char* name;")
    print("    int kind, target_type, life, max_life, damage, flat, res, abs_pct, abs_flat;")
    print("    int expected_life;")
    print("};")
    print("inline constexpr BlastLifeOracleCase kBlastLifeCases[] = {")
    for c in BLAST_CASES:
        life = oracle.run_blast(c)
        print(
            f'    {{ "{c.name}", {c.kind}, {c.target_type}, {c.life}, {c.max_life}, '
            f"{c.damage}, {c.flat}, {c.res}, {c.abs_pct}, {c.abs_flat}, {life} }},"
        )
    print("};")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump-cases", action="store_true")
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    oracle = ObjectBlastOracle()
    if args.dump_cases:
        dump_cases(oracle)
        return 0

    mismatches = 0
    for c in REACH_CASES:
        got = oracle.run_reach(c)
        want = model_reach(c)
        if got != want:
            print(f"MISMATCH reach {c.name}: game.exe={got} model={want}", file=sys.stderr)
            mismatches += 1
    for c in BLAST_CASES:
        got = oracle.run_blast(c)
        want = model_blast_life(c)
        if got != want:
            print(f"MISMATCH blast {c.name}: game.exe={got} model={want}", file=sys.stderr)
            mismatches += 1
    if mismatches:
        return 1

    if args.mutation_check:
        bugs = [
            "no_neg_res_floor",
            "i32_overflow",
            "ignore_fire_absorb",
            "no_absorb_cap",
            "heal_after_damage",
        ]
        caught = 0
        for bug in bugs:
            if any(model_blast_life(c, bug=bug) != oracle.run_blast(c) for c in BLAST_CASES):
                caught += 1
            else:
                print(f"UNCAUGHT mutation: {bug}", file=sys.stderr)
        if caught != len(bugs):
            return 1
        print(f"PASS: {len(REACH_CASES)} reach + {len(BLAST_CASES)} blast cases; {caught}/{len(bugs)} mutations caught")
    else:
        print(f"PASS: {len(REACH_CASES)} reach + {len(BLAST_CASES)} blast cases match Game.exe")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
