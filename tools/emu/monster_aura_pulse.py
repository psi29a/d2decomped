#!/usr/bin/env python3
"""Differential oracle for Aura Enchanted monster aura pulses:
FUN_0056b7e0 (integer-subtile area_reach, radius <= 0, aurafilter default 0x583,
kClearLine 0x200 LOS, kNotInTown 0x100 / kSkipTownRooms 0x2000) and FUN_0056c8e0 ->
FUN_0057c1e0 -> FUN_0057bf80 / FUN_0057bf10 (MDR before elemental resistance, then
% and flat gear absorb in 256ths).

What game.exe does:
  1. FUN_0056b7e0(ECX game, EDX caster, stack x, stack y, stack radius,
     stack filter, stack cb, stack ctx):
     - Returns immediately if radius <= 0.
     - Defaults filter == 0 to 0x583 (kNotInTown 0x100, living/targetable units).
     - Tests integer-subtile area_reach(dx, dy, radius).
     - Enforces kSkipTownRooms (0x2000) and kNotInTown (0x100) via FUN_0061ab00,
       and kClearLine (0x200) via FUN_0064e260 (LOS mask 0x04) — Holy Fire / Shock
       (0xA783) and Holy Freeze (0x4A283) require LOS, while Conviction (0xA583)
       and Might/Fanaticism (0x12003) do not.
  2. FUN_0056c8e0(ECX caster, EDX dmg_rec, stack etype, stack rolled, ...):
     - Writes rolled (in 256ths) into D2Damage +0x10 (fire, etype 1), +0x1c
       (lightning, etype 2), or +0x24 (cold, etype 4).
  3. FUN_0057c1e0(ECX game, EDX attacker, stack target, stack dmg_rec):
     - Subtracts MDR (stat 0x23 << 8) BEFORE elemental resistance (stat 39/41/43),
       then applies % absorb (capped at 40%) and flat absorb (FUN_0057bf10),
       keeping signed negative remainders in total (+0x4c) and recording the
       absorbed heal amount (logged to FUN_005347e0).

Run:
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \\
      /opt/emu/bin/python monster_aura_pulse.py
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \\
      /opt/emu/bin/python monster_aura_pulse.py --mutation-check
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \\
      /opt/emu/bin/python monster_aura_pulse.py --dump-cases > ../../tests/monster_aura_pulse_cases.inc.tmp \\
      && mv ../../tests/monster_aura_pulse_cases.inc.tmp ../../tests/monster_aura_pulse_cases.inc
"""
import argparse
import sys
from dataclasses import dataclass

import emu

ADDR_WALK_AREA = 0x56B7E0
ADDR_FILL_ELEM = 0x56C8E0
ADDR_REDUCE_RECORD = 0x57C1E0
ADDR_CALLBACK_TRAP = 0x401000  # unused code address hooked as walk callback

STAT_MDR = 0x23
STAT_FIRE_RES = 0x27
STAT_LTNG_RES = 0x29
STAT_COLD_RES = 0x2B
STAT_ABS_FIRE_PCT = 0x8E
STAT_ABS_FIRE_FLAT = 0x8F
STAT_ABS_LTNG_PCT = 0x90
STAT_ABS_LTNG_FLAT = 0x91
STAT_ABS_COLD_PCT = 0x94
STAT_ABS_COLD_FLAT = 0x95

# d2d etype (0 fire, 1 ltng, 2 cold) -> (game.exe EType id, res stat, abs_pct stat, abs_flat stat)
ELEM_META = {
    0: (1, STAT_FIRE_RES, STAT_ABS_FIRE_PCT, STAT_ABS_FIRE_FLAT),
    1: (2, STAT_LTNG_RES, STAT_ABS_LTNG_PCT, STAT_ABS_LTNG_FLAT),
    2: (4, STAT_COLD_RES, STAT_ABS_COLD_PCT, STAT_ABS_COLD_FLAT),
}


class OracleMismatch(AssertionError):
    """Raised when the Python model diverges from Game.exe."""


@dataclass(frozen=True)
class WalkCase:
    name: str
    radius: int
    aurafilter: int        # 0 defaults to 0x583 in FUN_0056b7e0
    dx: int
    dy: int
    in_town: int
    wall_blocks: int


@dataclass(frozen=True)
class PulseDmgCase:
    name: str
    target_type: int       # 0 player (res capped at 75), 1 monster/pet (uncapped, 100 = immune)
    etype: int             # 0 fire, 1 lightning, 2 cold
    rolled: int            # 256ths
    mdr: int
    res: int
    abs_pct: int
    abs_flat: int


WALK_CASES = [
    WalkCase("holy_fire_clear_in_range", 10, 0xA783, 6, 8, 0, 0),
    WalkCase("holy_fire_out_of_range", 10, 0xA783, 7, 8, 0, 0),
    WalkCase("holy_fire_blocked_by_wall", 10, 0xA783, 4, 0, 0, 1),
    WalkCase("holy_freeze_blocked_by_wall", 10, 0x4A283, 4, 0, 0, 1),
    WalkCase("conviction_ignores_wall", 10, 0xA583, 4, 0, 0, 1),
    WalkCase("holy_fire_blocked_in_town", 10, 0xA783, 2, 0, 1, 0),
    WalkCase("holy_freeze_blocked_in_town", 10, 0x4A283, 2, 0, 1, 0),
    WalkCase("radius_zero_skips_same_spot", 0, 0xA783, 0, 0, 0, 0),
    WalkCase("radius_neg_skips_same_spot", -5, 0xA783, 0, 0, 0, 0),
    WalkCase("default_filter_blocks_town_ignores_wall", 10, 0, 4, 0, 0, 1),
    WalkCase("default_filter_skips_in_town", 10, 0, 4, 0, 1, 0),
]

PULSE_DMG_CASES = [
    # MDR BEFORE resistance (100 - 20) * 25 / 100 = 20 (5120), NOT 100 * 25 / 100 - 20 = 5 (1280)
    PulseDmgCase("fire_mdr_before_res75", 0, 0, 100 << 8, 20, 75, 0, 0),
    # Negative resist (Conviction): (100 - 20) * 150 / 100 = 120 (30720), NOT 100 * 150 / 100 - 20 = 130
    PulseDmgCase("ltng_mdr_before_neg_res50", 0, 1, 100 << 8, 20, -50, 0, 0),
    # Fractional 256ths preserved through MDR and resistance
    PulseDmgCase("fire_fractional_256ths", 0, 0, 100 * 256 + 192, 3, 50, 0, 0),
    # Gear % absorb (Dwarf Star 15%, capped at 40%): heals and reduces dealt
    PulseDmgCase("fire_absorb_pct_15", 0, 0, 80 << 8, 5, 50, 15, 0),
    PulseDmgCase("fire_absorb_pct_cap_40", 0, 0, 80 << 8, 0, 0, 60, 0),
    # Gear flat absorb (Thundergod's Vigor +20 flat): reduces to 0 and heals full post-res amount
    PulseDmgCase("ltng_absorb_flat_20", 0, 1, 60 << 8, 4, 75, 0, 20),
    # Combined % + flat absorb on Holy Freeze cold pulse (Raven Frost)
    PulseDmgCase("cold_absorb_pct20_flat5", 0, 2, 120 << 8, 6, 50, 20, 5),
    # MDR exceeds rolled damage -> signed negative total, 0 absorb heal
    PulseDmgCase("cold_mdr_exceeds_rolled", 0, 2, 20 << 8, 30, 50, 20, 5),
    # Pet (monster unit, uncapped resist) at 100% fire immune -> 0 damage, 0 absorb heal
    PulseDmgCase("pet_fire_immune_100", 1, 0, 100 << 8, 0, 100, 0, 0),
]


def s32(v: int) -> int:
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


def trunc_div(a: int, b: int) -> int:
    return int(a / b) if a * b >= 0 else -((-a) // b) if a < 0 else -(a // (-b))


def mul_div(value: int, num: int, den: int) -> int:
    return trunc_div(value * num, den)


def model_walk(c: WalkCase, *, bug: str | None = None) -> int:
    if bug != "allow_zero_radius" and c.radius <= 0:
        return 0
    if bug == "allow_zero_radius" and c.radius < 0:
        return 0
    filt = c.aurafilter if c.aurafilter != 0 else 0x583
    if (filt & 0x2100) and c.in_town:
        return 0
    if c.dx * c.dx + c.dy * c.dy > c.radius * c.radius:
        return 0
    if bug != "ignore_clear_line" and (filt & 0x200) and c.wall_blocks:
        return 0
    return 1


def model_pulse_dmg(c: PulseDmgCase, *, bug: str | None = None) -> dict:
    if c.rolled <= 0:
        return {"total": 0, "took": 0}
    clamped_res = max(-100, min(100, c.res))
    if bug == "mdr_after_res":
        after = mul_div(c.rolled, 100 - clamped_res, 100) if clamped_res != 0 else c.rolled
        after -= c.mdr << 8
    else:
        after = c.rolled - (c.mdr << 8)
        if after > 0 and clamped_res != 0:
            after = mul_div(after, 100 - clamped_res, 100)
    if bug == "drop_256ths":
        after = (max(after, 0) >> 8) << 8
    before_abs = after
    if bug != "ignore_absorb":
        if c.abs_pct > 0:
            cap = c.abs_pct if bug == "no_absorb_cap" else min(c.abs_pct, 40)
            after -= mul_div(after, cap, 100)
        if c.abs_flat > 0:
            after -= min(c.abs_flat << 8, after)
    return {"total": after, "took": before_abs - after}


class MonsterAuraPulseOracle:
    def __init__(self) -> None:
        self.e = emu.Emu()
        e = self.e
        self.game = e.alloc(0x200)
        self.boss = e.alloc(0x100)
        self.target = e.alloc(0x100)
        self.room = e.alloc(0x100)
        self.near_arr = e.alloc(0x20)
        self.dmg = e.alloc(0x100)
        self.diff_row = e.alloc(0x100)

        self.boss_path = e.alloc(0x40)
        self.target_path = e.alloc(0x40)
        self.stats: dict[tuple[int, int], int] = {}
        self.walk_state: dict = {}
        self.took_total = 0

        # Hooks for FUN_0056b7e0 (area walk)
        e.hook(0x620BB0, lambda em: self.room, 1)  # get_room(unit)
        e.hook(0x61AB00, lambda em: self.walk_state["in_town"], 1)  # is_town(room)

        def hook_near_rooms(em):
            out_arr = em.arg(1)
            out_cnt = em.arg(2)
            em.w32(self.near_arr, self.room)
            em.w32(out_arr, self.near_arr)
            em.w32(out_cnt, 1)
            return 1

        def hook_room_rect(em):
            out_rect = em.arg(1)
            em.w32(out_rect + 0, 0)
            em.w32(out_rect + 4, 0)
            em.w32(out_rect + 8, 0x7FFF)
            em.w32(out_rect + 12, 0x7FFF)
            return out_rect

        e.hook(0x619790, hook_near_rooms, 3)
        e.hook(0x619730, hook_room_rect, 2)
        e.hook(0x45ADF0, lambda em: 100 if em.mu.reg_read(emu.UC_X86_REG_ECX) == self.boss else 100 + self.walk_state["dx"], 0)
        e.hook(0x45AE20, lambda em: 100 if em.mu.reg_read(emu.UC_X86_REG_ECX) == self.boss else 100 + self.walk_state["dy"], 0)
        e.hook(0x6488C0, lambda em: 100 if em.arg(0) == self.boss_path else 100 + self.walk_state["dx"], 1)
        e.hook(0x648900, lambda em: 100 if em.arg(0) == self.boss_path else 100 + self.walk_state["dy"], 1)
        e.hook(0x554010, lambda em: self.game, 0)
        e.hook(0x554DE0, lambda em: 0, 1)
        e.hook(0x554200, lambda em: 1, 1)  # boss and player are enemies
        e.hook(0x64E260, lambda em: self.walk_state["wall_blocks"], 4)  # LOS blocked (mask 0x04)
        e.hook(0x63E9F0, lambda em: 0, 2)
        e.hook(0x63EDC0, lambda em: 0, 1)

        def hook_walk_cb(em):
            self.walk_state["hits"] += 1
            return 1

        e.hook(ADDR_CALLBACK_TRAP, hook_walk_cb, 1)

        # Hooks for FUN_0057c1e0 (damage reduction + gear absorb)
        e.hook(0x611D30, lambda em: self.diff_row, 1)
        e.stub(0, {
            0x63EE90: 1,
            0x63E990: 1,
            0x63E940: 1,
            0x639DF0: 2,
            0x5C0C30: 3,
            0x5347D0: 7,
        })
        e.hook(0x57C060, lambda em: 100, 0)

        def hook_absorb_log(em):
            # FUN_0057bf80 (0x57c038..0x57c045) passes (before_abs - after_abs) as stack arg 1
            self.took_total += s32(em.arg(1))
            return 0

        e.hook(0x5347E0, hook_absorb_log, 3)
        e.hook(0x625480, lambda em: self.stats.get((em.arg(0), em.arg(1)), 0) & 0xFFFFFFFF, 3)
        e.hook(0x625500, lambda em: self.stats.get((em.arg(0), em.arg(1)), 0) & 0xFFFFFFFF, 3)

    def _zero(self, addr: int, size: int) -> None:
        self.e.mu.mem_write(addr, b"\x00" * size)

    def run_walk(self, c: WalkCase) -> int:
        e = self.e
        self._zero(self.game, 0x200)
        self._zero(self.boss, 0x100)
        self._zero(self.target, 0x100)
        self._zero(self.room, 0x100)

        bv = e.view("unit", self.boss)
        bv.type = 1
        bv.mode = 1
        bv.path = self.boss_path
        bv.flags = 0x0C
        bv.room_next = self.target

        tv = e.view("unit", self.target)
        tv.type = 0  # player target
        tv.mode = 1
        tv.path = self.target_path
        tv.flags = 0x0C
        tv.room_next = 0

        rv = e.view("room", self.room)
        rv.x = 0
        rv.y = 0
        rv.w = 0x7FFF
        rv.h = 0x7FFF
        rv.units = self.boss

        self.walk_state = {
            "dx": c.dx,
            "dy": c.dy,
            "in_town": c.in_town,
            "wall_blocks": c.wall_blocks,
            "hits": 0,
        }
        e.call(ADDR_WALK_AREA, 100, 100, c.radius, c.aurafilter, ADDR_CALLBACK_TRAP, 0, ecx=self.game, edx=self.boss)
        return self.walk_state["hits"]

    def run_pulse_dmg(self, c: PulseDmgCase) -> dict:
        e = self.e
        self._zero(self.game, 0x200)
        self._zero(self.boss, 0x100)
        self._zero(self.target, 0x100)
        self._zero(self.dmg, 0x100)
        self._zero(self.diff_row, 0x100)

        gv = e.view("game", self.game)
        gv.difficulty = 0
        gv.expansion = 0

        bv = e.view("unit", self.boss)
        bv.type = 1
        tv = e.view("unit", self.target)
        tv.type = c.target_type
        tv.flags = 0x04

        game_etype, res_stat, pct_stat, flat_stat = ELEM_META[c.etype]
        self.stats.clear()
        self.stats[(self.target, STAT_MDR)] = c.mdr
        self.stats[(self.target, res_stat)] = c.res
        self.stats[(self.target, pct_stat)] = c.abs_pct
        self.stats[(self.target, flat_stat)] = c.abs_flat
        self.took_total = 0

        # Real FUN_0056c8e0 fills the elemental field on self.dmg
        e.call(ADDR_FILL_ELEM, game_etype, c.rolled, 0, 0, 0, ecx=self.boss, edx=self.dmg)
        # Real FUN_0057c1e0 applies MDR -> resistance -> % absorb -> flat absorb
        e.call(ADDR_REDUCE_RECORD, self.target, self.dmg, ecx=self.game, edx=self.boss)
        dv = e.view("damage", self.dmg)
        return {"total": s32(dv.total), "took": self.took_total}


def verify(oracle: MonsterAuraPulseOracle, *, bug: str | None = None) -> tuple[list[int], list[dict]]:
    walk_out = []
    for c in WALK_CASES:
        got = oracle.run_walk(c)
        want = model_walk(c, bug=bug)
        if got != want:
            raise OracleMismatch(f"walk {c.name}: game.exe={got} model={want}")
        walk_out.append(got)
    dmg_out = []
    for c in PULSE_DMG_CASES:
        got = oracle.run_pulse_dmg(c)
        want = model_pulse_dmg(c, bug=bug)
        if got != want:
            raise OracleMismatch(f"pulse_dmg {c.name}: game.exe={got} model={want}")
        dmg_out.append(got)
    return walk_out, dmg_out


def dump_cases(walk_out: list[int], dmg_out: list[dict]) -> None:
    print("// Generated by tools/emu/monster_aura_pulse.py --dump-cases")
    print("// Frozen Game.exe 1.14d oracle vectors for FUN_0056b7e0 and FUN_0056c8e0 -> FUN_0057c1e0.")
    print("struct AuraWalkOracleCase {")
    print("    const char* name;")
    print("    int radius;")
    print("    unsigned int aurafilter;")
    print("    int dx, dy, in_town, wall_blocks, expected_hit;")
    print("};")
    print("inline constexpr AuraWalkOracleCase kAuraWalkCases[] = {")
    for c, hit in zip(WALK_CASES, walk_out, strict=True):
        print(
            f'    {{ "{c.name}", {c.radius}, {c.aurafilter}u, '
            f'{c.dx}, {c.dy}, {c.in_town}, {c.wall_blocks}, {hit} }},'
        )
    print("};")
    print("")
    print("struct AuraPulseDmgOracleCase {")
    print("    const char* name;")
    print("    int target_type, etype, rolled, mdr, res, abs_pct, abs_flat;")
    print("    int expected_total, expected_took;")
    print("};")
    print("inline constexpr AuraPulseDmgOracleCase kAuraPulseDmgCases[] = {")
    for c, r in zip(PULSE_DMG_CASES, dmg_out, strict=True):
        print(
            f'    {{ "{c.name}", {c.target_type}, {c.etype}, {c.rolled}, {c.mdr}, {c.res}, '
            f'{c.abs_pct}, {c.abs_flat}, {r["total"]}, {r["took"]} }},'
        )
    print("};")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dump-cases", action="store_true")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    oracle = MonsterAuraPulseOracle()
    walk_out, dmg_out = verify(oracle)

    if args.dump_cases:
        dump_cases(walk_out, dmg_out)
        return 0

    if args.mutation_check:
        mutations = (
            "allow_zero_radius",
            "ignore_clear_line",
            "mdr_after_res",
            "drop_256ths",
            "ignore_absorb",
            "no_absorb_cap",
        )
        for bug in mutations:
            try:
                verify(oracle, bug=bug)
            except OracleMismatch:
                continue
            print(f"FAIL: mutation {bug} was not caught", file=sys.stderr)
            return 1
        print(f"PASS: {len(WALK_CASES)} walk + {len(PULSE_DMG_CASES)} pulse cases; {len(mutations)}/{len(mutations)} mutations caught")
        return 0

    print(f"PASS: {len(WALK_CASES)} walk + {len(PULSE_DMG_CASES)} pulse cases match Game.exe")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
