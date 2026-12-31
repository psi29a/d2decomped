#!/usr/bin/env python3
"""Differential oracle for Cloak of Shadows (FUN_005d6630 / FUN_005d6520 /
FUN_0056b7e0) and unit defense (FUN_006223f0).

What game.exe 1.14d does:
  1. FUN_005d6630(ECX game, EDX caster, stack skill_id, stack level):
     - Checks FUN_00639df0(caster, aurastate) at 005d6693; if already active,
       returns 0 immediately (recast refused; FUN_0056f7f0 at 0056fa3d skips
       mana payment).
     - Creates the caster's aurastate (153, cloak_of_shadows) stat list with
       passivestat1..5 / passivecalc1..5 (+0x98..+0xb4, item_armor_percent =
       +ln78) rather than aurastat1..6.
     - Evaluates aurarangecalc (+0x64) and walks enemies via FUN_0056b7e0 with
       aurafilter (+0x50 = 0xE003: kPlayers | kMonsters | kSkipTownRooms 0x2000
       | kNoBosses 0x4000 | kEnemies 0x8000) and callback FUN_005d6520.
  2. FUN_005d6520(ECX walk_ctx, EDX target):
     - Skips dead units (FUN_005541b0).
     - Puts auratargetstate (154, cloaked) on the target with aurastat1..6
       (skill_armor_percent = -min(ln56, 95)) and end callback FUN_005c3370.
     - If monster and FUN_0056e2f0(target, 10) passes, calls FUN_005b0e00 to
       switch to special AI 10.
  3. FUN_006223f0(stack unit):
     - Base defense = armorclass (stat 31) + dex (stat 2) / 4.
     - Adds BOTH skill_armor_percent (stat 171) AND unit item_armor_percent
       (stat 16, from states such as cloak_of_shadows) via FUN_00625500, scales
       base defense by (pct / 100), then applies armor_override_percent (stat 182).

Run:
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \\
      /opt/emu/bin/python cloak_of_shadows.py
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \\
      /opt/emu/bin/python cloak_of_shadows.py --mutation-check
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \\
      /opt/emu/bin/python cloak_of_shadows.py --dump-cases > ../../tests/cloak_of_shadows_cases.inc.tmp \\
      && mv ../../tests/cloak_of_shadows_cases.inc.tmp ../../tests/cloak_of_shadows_cases.inc
"""
# gaps-runs: 0x5d6630 0x5d6520
# gaps-runs: 0x56b7e0 0x6223f0
import argparse
import struct
import sys
from dataclasses import dataclass

import emu

ADDR_CLOAK_DO = 0x5D6630
ADDR_UNIT_DEFENSE = 0x6223F0
ADDR_DATA_TABLES_PTR = 0x744304

SKILL_CLOAK_ID = 264
SKILL_STRIDE = 0x23C
STATE_CLOAK_CASTER = 153
STATE_CLOAK_TARGET = 154
AURAFILTER_CLOAK = 0xE003  # 57347

STAT_DEX = 2
STAT_ITEM_ARMOR_PCT = 16
STAT_ARMORCLASS = 31
STAT_SKILL_ARMOR_PCT = 171
STAT_ARMOR_OVERRIDE_PCT = 182

# Skill row offsets not yet merged in structs.tsv (pending in #901)
OFF_SKILL_AURASTAT3 = 0x58
OFF_SKILL_AURACALC1 = 0x68
OFF_SKILL_PASSIVESTAT1 = 0x98
OFF_SKILL_PASSIVECALC1 = 0xA4

CALC_AURALEN = 10
CALC_PASSIVE1 = 11
CALC_AURASTAT1 = 20
CALC_AURARANGE = 30

HANDLE_CASTER_LIST = 0x51000001
HANDLE_TARGET_LIST = 0x51000002


def s32(v: int) -> int:
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def mul_div(value: int, times: int, over: int) -> int:
    return int((value * times) / over)


@dataclass(frozen=True)
class CloakCastCase:
    name: str
    level: int
    already_cloaked: int
    radius: int
    auralen: int
    caster_def_pct: int
    enemy_def_pct: int
    dx: int
    dy: int
    in_town: int
    target_is_boss: int
    target_is_ally: int
    wall_blocks: int
    can_swap_ai: int


@dataclass(frozen=True)
class UnitDefCase:
    name: str
    armorclass: int
    dex: int
    skill_armor_pct: int
    unit_item_armor_pct: int
    override_pct: int


CAST_CASES = [
    CloakCastCase("fresh_cast_in_range", 1, 0, 30, 200, 10, -15, 18, 24, 0, 0, 0, 0, 1),
    CloakCastCase("recast_refused_while_active", 1, 1, 30, 200, 10, -15, 4, 0, 0, 0, 0, 0, 1),
    CloakCastCase("level_10_scaling", 10, 0, 30, 425, 37, -42, 10, 0, 0, 0, 0, 0, 1),
    CloakCastCase("out_of_range_subtile", 1, 0, 30, 200, 10, -15, 19, 24, 0, 0, 0, 0, 1),
    CloakCastCase("boss_excluded_by_0x4000", 1, 0, 30, 200, 10, -15, 4, 0, 0, 1, 0, 0, 1),
    CloakCastCase("ally_excluded_by_0x8000", 1, 0, 30, 200, 10, -15, 4, 0, 0, 0, 1, 0, 1),
    CloakCastCase("town_skipped_by_0x2000", 1, 0, 30, 200, 10, -15, 4, 0, 1, 0, 0, 0, 1),
    CloakCastCase("radius_zero_skips_walk", 1, 0, 0, 200, 10, -15, 0, 0, 0, 0, 0, 0, 1),
    CloakCastCase("wall_does_not_block_0xE003", 1, 0, 30, 200, 10, -15, 4, 0, 0, 0, 0, 1, 1),
    CloakCastCase("unique_non_boss_no_ai_swap", 1, 0, 30, 200, 10, -15, 4, 0, 0, 0, 0, 0, 0),
]

DEF_CASES = [
    UnitDefCase("cloak_caster_bonus_lv1", 200, 40, 0, 10, 0),
    UnitDefCase("cloak_caster_plus_shout", 200, 40, 100, 37, 0),
    UnitDefCase("cloak_caster_with_conviction", 200, 40, -50, 37, 0),
    UnitDefCase("cloak_enemy_debuff_lv1", 200, 0, -15, 0, 0),
    UnitDefCase("cloak_enemy_debuff_cap95", 200, 0, -95, 0, 0),
    UnitDefCase("cloak_with_override_pct", 200, 40, 0, 25, 10),
]


def model_cast(c: CloakCastCase, *, bug: str | None = None) -> dict:
    if bug != "allow_recast" and c.already_cloaked:
        return {
            "ret": 0,
            "caster_state": 0,
            "caster_stat": -1,
            "caster_val": 0,
            "target_cloaked": 0,
            "target_stat": -1,
            "target_val": 0,
            "ai_toggled": 0,
        }
    if bug == "caster_uses_aurastat":
        c_stat, c_val = STAT_SKILL_ARMOR_PCT, c.enemy_def_pct
    else:
        c_stat, c_val = STAT_ITEM_ARMOR_PCT, c.caster_def_pct

    walk_ok = True
    if bug != "allow_zero_radius" and c.radius <= 0:
        walk_ok = False
    if bug == "allow_zero_radius" and c.radius < 0:
        walk_ok = False
    if c.in_town:
        walk_ok = False
    if c.dx * c.dx + c.dy * c.dy > c.radius * c.radius:
        walk_ok = False
    if bug != "ignore_boss_filter" and c.target_is_boss:
        walk_ok = False
    if bug != "ignore_enemy_filter" and c.target_is_ally:
        walk_ok = False

    return {
        "ret": 1,
        "caster_state": STATE_CLOAK_CASTER,
        "caster_stat": c_stat,
        "caster_val": c_val,
        "target_cloaked": 1 if walk_ok else 0,
        "target_stat": STAT_SKILL_ARMOR_PCT if walk_ok else -1,
        "target_val": c.enemy_def_pct if walk_ok else 0,
        "ai_toggled": 1 if (walk_ok and c.can_swap_ai) else 0,
    }


def model_def(c: UnitDefCase, *, bug: str | None = None) -> int:
    base = c.armorclass + (c.dex >> 2)
    pct = c.skill_armor_pct if bug == "ignore_unit_item_armor_pct" else (c.skill_armor_pct + c.unit_item_armor_pct)
    scaled = base + int((base * pct) / 100)
    if c.override_pct != 0:
        scaled += mul_div(scaled, c.override_pct, 100)
    return scaled


class CloakOracle:
    def __init__(self) -> None:
        self.e = emu.Emu()
        e = self.e
        self.tables = e.alloc(0x1000)
        self.skills = e.alloc((SKILL_CLOAK_ID + 2) * SKILL_STRIDE)
        self.game = e.alloc(0x200)
        self.caster = e.alloc(0x100)
        self.target = e.alloc(0x100)
        self.target_data = e.alloc(0x40)
        self.target_ai = e.alloc(0x40)
        self.room = e.alloc(0x100)
        self.near_arr = e.alloc(0x20)
        self.caster_path = e.alloc(0x40)
        self.target_path = e.alloc(0x40)
        self.state: dict = {}
        self.unit_stats: dict[tuple[int, int], int] = {}
        self.unit_base_stats: dict[tuple[int, int], int] = {}

        # Wire data tables singleton
        e.w32(ADDR_DATA_TABLES_PTR, self.tables)
        dt = e.view("data_tables", self.tables)
        dt.state_count = 200
        dt.skills = self.skills
        dt.skill_count = SKILL_CLOAK_ID + 2

        # Hooks for FUN_005d6630 / FUN_005d6520 / FUN_0056b7e0
        def hook_has_state(em):
            unit = em.arg(0)
            st = em.arg(1)
            if unit == self.caster and st == STATE_CLOAK_CASTER:
                return self.state.get("already_cloaked", 0)
            return 0

        def hook_eval_calc(em):
            calc_id = em.arg(1)
            return self.state.get("calcs", {}).get(calc_id, 0) & 0xFFFFFFFF

        def hook_statlist_create(em):
            ctx = em.mu.reg_read(emu.UC_X86_REG_ECX)
            target = em.r32(ctx + 0x04)
            stat0 = s32(em.r32(ctx + 0x14))
            val0 = s32(em.r32(ctx + 0x18))
            st_id = s32(em.r32(ctx + 0x1C))
            if target == self.caster:
                self.state["caster_state"] = st_id
                self.state["caster_stat"] = stat0
                self.state["caster_val"] = val0
                return HANDLE_CASTER_LIST
            self.state["target_cloaked"] = 1
            self.state["target_state"] = st_id
            self.state["target_stat"] = stat0
            self.state["target_val"] = val0
            return HANDLE_TARGET_LIST

        def hook_statlist_set(em):
            return 0

        e.hook(0x639DF0, hook_has_state, 2)
        e.hook(0x646CA0, hook_eval_calc, 4)
        e.hook(0x56E970, hook_statlist_create, 0)
        e.hook(0x627150, hook_statlist_set, 4)
        e.hook(0x639E30, lambda em: 0, 3)
        e.hook(0x5541B0, lambda em: 0, 0)  # target alive
        e.hook(0x56E2F0, lambda em: self.state.get("can_swap_ai", 0), 0)

        def hook_ai_toggle(em):
            self.state["ai_toggled"] = 1
            return 0

        e.hook(0x5B0E00, hook_ai_toggle, 2)

        # Area walk hooks (FUN_0056b7e0)
        e.hook(0x620BB0, lambda em: self.room, 1)
        e.hook(0x61AB00, lambda em: self.state.get("in_town", 0), 1)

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
        e.hook(0x45ADF0, lambda em: 100 if em.mu.reg_read(emu.UC_X86_REG_ECX) == self.caster else 100 + self.state["dx"], 0)
        e.hook(0x45AE20, lambda em: 100 if em.mu.reg_read(emu.UC_X86_REG_ECX) == self.caster else 100 + self.state["dy"], 0)
        e.hook(0x6488C0, lambda em: 100 if em.arg(0) == self.caster_path else 100 + self.state["dx"], 1)
        e.hook(0x648900, lambda em: 100 if em.arg(0) == self.caster_path else 100 + self.state["dy"], 1)
        e.hook(0x554010, lambda em: self.game, 0)
        e.hook(0x554200, lambda em: 0 if self.state.get("target_is_ally", 0) else 1, 1)
        e.hook(0x554DE0, lambda em: 1 if self.state.get("target_is_ally", 0) else 0, 1)
        e.hook(0x64E260, lambda em: self.state.get("wall_blocks", 0), 4)
        e.hook(0x63E9F0, lambda em: self.state.get("target_is_boss", 0), 2)
        e.hook(0x63EDC0, lambda em: 0, 1)
        e.hook(0x63E990, lambda em: 0, 1)

        # Stat hooks for FUN_006223f0 (unit defense)
        e.hook(0x625480, lambda em: self.unit_stats.get((em.arg(0), em.arg(1)), 0) & 0xFFFFFFFF, 3)
        e.hook(0x625500, lambda em: self.unit_base_stats.get((em.arg(0), em.arg(1)), 0) & 0xFFFFFFFF, 3)

    def _zero(self, addr: int, size: int) -> None:
        self.e.mu.mem_write(addr, b"\x00" * size)

    def _w16(self, addr: int, val: int) -> None:
        self.e.mu.mem_write(addr, struct.pack("<H", val & 0xFFFF))

    def run_cast(self, c: CloakCastCase) -> dict:
        e = self.e
        self._zero(self.game, 0x200)
        self._zero(self.caster, 0x100)
        self._zero(self.target, 0x100)
        self._zero(self.target_data, 0x40)
        self._zero(self.target_ai, 0x40)
        self._zero(self.room, 0x100)

        sk_addr = self.skills + SKILL_CLOAK_ID * SKILL_STRIDE
        self._zero(sk_addr, SKILL_STRIDE)
        sk = e.view("skill", sk_addr)
        sk.aurafilter = AURAFILTER_CLOAK
        sk.pool_stat = STAT_SKILL_ARMOR_PCT
        sk.max_stat = 0xFFFF
        for idx in range(4):
            self._w16(sk_addr + OFF_SKILL_AURASTAT3 + idx * 2, 0xFFFF)
        sk.auralencalc = CALC_AURALEN
        sk.aurarangecalc = CALC_AURARANGE
        e.w32(sk_addr + OFF_SKILL_AURACALC1, CALC_AURASTAT1)
        sk.state = STATE_CLOAK_CASTER
        sk.auratargetstate = STATE_CLOAK_TARGET
        self._w16(sk_addr + OFF_SKILL_PASSIVESTAT1, STAT_ITEM_ARMOR_PCT)
        for idx in range(1, 5):
            self._w16(sk_addr + OFF_SKILL_PASSIVESTAT1 + idx * 2, 0xFFFF)
        e.w32(sk_addr + OFF_SKILL_PASSIVECALC1, CALC_PASSIVE1)

        cu = e.view("unit", self.caster)
        cu.type = 0  # player
        cu.id = 1
        cu.mode = 1
        cu.path = self.caster_path
        cu.flags = 0x0C

        tu = e.view("unit", self.target)
        tu.type = 1  # monster
        tu.id = 2
        tu.mode = 1
        tu.data = self.target_data
        tu.path = self.target_path
        tu.flags = 0x0C
        tu.room_next = 0
        e.view("monster_data", self.target_data).ai_control = self.target_ai

        rm = e.view("room", self.room)
        rm.x = 0
        rm.y = 0
        rm.w = 0x7FFF
        rm.h = 0x7FFF
        rm.units = self.target

        self.state = {
            "already_cloaked": c.already_cloaked,
            "dx": c.dx,
            "dy": c.dy,
            "in_town": c.in_town,
            "target_is_boss": c.target_is_boss,
            "target_is_ally": c.target_is_ally,
            "wall_blocks": c.wall_blocks,
            "can_swap_ai": c.can_swap_ai,
            "calcs": {
                CALC_AURALEN: c.auralen,
                CALC_PASSIVE1: c.caster_def_pct,
                CALC_AURASTAT1: c.enemy_def_pct,
                CALC_AURARANGE: c.radius,
            },
            "caster_state": 0,
            "caster_stat": -1,
            "caster_val": 0,
            "target_cloaked": 0,
            "target_stat": -1,
            "target_val": 0,
            "ai_toggled": 0,
        }

        ret = e.call(ADDR_CLOAK_DO, SKILL_CLOAK_ID, c.level, ecx=self.game, edx=self.caster) & 0xFFFFFFFF
        return {
            "ret": int(ret != 0),
            "caster_state": self.state["caster_state"],
            "caster_stat": self.state["caster_stat"],
            "caster_val": self.state["caster_val"],
            "target_cloaked": self.state["target_cloaked"],
            "target_stat": self.state["target_stat"],
            "target_val": self.state["target_val"],
            "ai_toggled": self.state["ai_toggled"],
        }

    def run_def(self, c: UnitDefCase) -> int:
        self._zero(self.caster, 0x100)
        self.state = {"already_cloaked": 0}
        self.unit_stats = {
            (self.caster, STAT_ARMORCLASS): c.armorclass,
            (self.caster, STAT_DEX): c.dex,
            (self.caster, STAT_ARMOR_OVERRIDE_PCT): c.override_pct,
        }
        self.unit_base_stats = {
            (self.caster, STAT_SKILL_ARMOR_PCT): c.skill_armor_pct,
            (self.caster, STAT_ITEM_ARMOR_PCT): c.unit_item_armor_pct,
        }
        return s32(self.e.call(ADDR_UNIT_DEFENSE, self.caster))


def dump_cases(oracle: CloakOracle) -> None:
    print("// Generated by tools/emu/cloak_of_shadows.py --dump-cases")
    print("// Frozen Game.exe 1.14d oracle vectors for FUN_005d6630 / FUN_005d6520 / FUN_0056b7e0 and FUN_006223f0.")
    print("struct CloakCastOracleCase {")
    print("    const char* name;")
    print("    int level, already_cloaked, radius, auralen, caster_def_pct, enemy_def_pct;")
    print("    int dx, dy, in_town, target_is_boss, target_is_ally, wall_blocks, can_swap_ai;")
    print("    int expected_ret, expected_caster_stat, expected_caster_val;")
    print("    int expected_target_cloaked, expected_target_stat, expected_target_val, expected_ai_toggled;")
    print("};")
    print("inline constexpr CloakCastOracleCase kCloakCastCases[] = {")
    for c in CAST_CASES:
        r = oracle.run_cast(c)
        print(
            f'    {{ "{c.name}", {c.level}, {c.already_cloaked}, {c.radius}, {c.auralen}, '
            f"{c.caster_def_pct}, {c.enemy_def_pct}, {c.dx}, {c.dy}, {c.in_town}, "
            f"{c.target_is_boss}, {c.target_is_ally}, {c.wall_blocks}, {c.can_swap_ai}, "
            f'{r["ret"]}, {r["caster_stat"]}, {r["caster_val"]}, '
            f'{r["target_cloaked"]}, {r["target_stat"]}, {r["target_val"]}, {r["ai_toggled"]} }},'
        )
    print("};")
    print()
    print("struct UnitDefenseOracleCase {")
    print("    const char* name;")
    print("    int armorclass, dex, skill_armor_pct, unit_item_armor_pct, override_pct;")
    print("    int expected_defense;")
    print("};")
    print("inline constexpr UnitDefenseOracleCase kUnitDefenseCases[] = {")
    for c in DEF_CASES:
        d = oracle.run_def(c)
        print(
            f'    {{ "{c.name}", {c.armorclass}, {c.dex}, {c.skill_armor_pct}, '
            f"{c.unit_item_armor_pct}, {c.override_pct}, {d} }},"
        )
    print("};")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump-cases", action="store_true")
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    oracle = CloakOracle()
    if args.dump_cases:
        dump_cases(oracle)
        return 0

    mismatches = 0
    for c in CAST_CASES:
        got = oracle.run_cast(c)
        want = model_cast(c)
        if got != want:
            print(f"MISMATCH cast {c.name}: game.exe={got} model={want}", file=sys.stderr)
            mismatches += 1
    for c in DEF_CASES:
        got = oracle.run_def(c)
        want = model_def(c)
        if got != want:
            print(f"MISMATCH def {c.name}: game.exe={got} model={want}", file=sys.stderr)
            mismatches += 1
    if mismatches:
        return 1

    if args.mutation_check:
        cast_bugs = [
            "allow_recast",
            "caster_uses_aurastat",
            "ignore_boss_filter",
            "ignore_enemy_filter",
            "allow_zero_radius",
        ]
        caught = 0
        for bug in cast_bugs:
            if any(model_cast(c, bug=bug) != oracle.run_cast(c) for c in CAST_CASES):
                caught += 1
            else:
                print(f"UNCAUGHT cast mutation: {bug}", file=sys.stderr)
        def_bugs = ["ignore_unit_item_armor_pct"]
        for bug in def_bugs:
            if any(model_def(c, bug=bug) != oracle.run_def(c) for c in DEF_CASES):
                caught += 1
            else:
                print(f"UNCAUGHT def mutation: {bug}", file=sys.stderr)
        total = len(cast_bugs) + len(def_bugs)
        if caught != total:
            return 1
        print(f"PASS: {len(CAST_CASES)} cast + {len(DEF_CASES)} defense cases; {caught}/{total} mutations caught")
    else:
        print(f"PASS: {len(CAST_CASES)} cast + {len(DEF_CASES)} defense cases match Game.exe")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
