#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Differential oracle for Aura Enchanted boss aura deduplication, walk filters,
and no_aura gating: FUN_0056b740, FUN_0056b7e0 (-> FUN_0056b3e0), FUN_005cedc0,
and FUN_0056e970 run by game.exe 1.14d's own code.

What game.exe does:
  1. Enemy aura over a player (Holy Freeze do 81 FUN_005d07c0 / do 66 FUN_005cf2a0
     -> FUN_0056b7e0 -> FUN_005cedc0 -> FUN_0056e970):
     - FUN_0056b7e0 skips radius <= 0, checks integer-subtile area_reach(dx, dy, radius),
       and enforces aurafilter (Holy Freeze 0x4a283: kSkipTownRooms 0x2000,
       kClearLine 0x200 LOS mask 0x04, kEnemies 0x8000 rejecting allied align==2
       bosses, kPlayers 0x1, alive target).
     - FUN_005cedc0 -> FUN_0056e970 keeps ONE stat list per aura state on the player:
       a higher aura level replaces a lower one, an equal level refreshes it, and a
       lower level returns 0 (refused). Multiple Holy Freeze bosses NEVER stack their
       velocitypercent / attackrate / other_animrate on the player.
     - FUN_005cedc0 floors velocitypercent (67) and attackrate (68) at FUN_0057af30
       (-50 for a player) and mirrors stat 68 to other_animrate (69).
  2. Friendly aura over monsters (do 65 FUN_005cf010 -> FUN_0056b740 on caster,
     then FUN_0056b7e0(check_no_aura=1) on allies -> FUN_005cedc0 -> FUN_0056e970):
     - Caster self-apply (FUN_0056b740, 0x5cf143) applies directly to the caster
       regardless of town, radius <= 0, aurafilter, or no_aura.
     - Ally walk (FUN_0056b7e0, 0x5cf224) requires radius > 0, area_reach, aurafilter
       (0x12003: kSkipTownRooms 0x2000, kAllies 0x10000, kMonsters 0x2), and
       !MonStats.noAura (check_no_aura = 1 at 0x5cf20e -> FUN_00457490(class, 0x1b)).
     - FUN_0056e970 keeps ONE stat list per state: two bosses with the same friendly
       aura (Might + Might, Fanaticism + Fanaticism) never stack — only the highest
       level applies — while two bosses with DIFFERENT friendly auras (Might +
       Fanaticism) keep separate stat lists and sum.

Run:
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \
      /opt/emu/bin/python boss_aura_stack.py
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \
      /opt/emu/bin/python boss_aura_stack.py --mutation-check
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \
      /opt/emu/bin/python boss_aura_stack.py --dump-cases \
      > ../../tests/boss_aura_stack_cases.inc.tmp \
      && mv ../../tests/boss_aura_stack_cases.inc.tmp ../../tests/boss_aura_stack_cases.inc
"""
import argparse
import sys
from dataclasses import dataclass

import emu

ADDR_SELF_APPLY = 0x56B740
ADDR_WALK_AREA = 0x56B7E0
ADDR_AURA_APPLY = 0x5CEDC0

# 1.14d Skills.txt constants
SKILL_MIGHT = 98
SKILL_HOLY_FREEZE = 114
SKILL_FANATICISM = 122

STATE_HOLY_FREEZE = 11   # holywindcold
STATE_MIGHT = 33         # might
STATE_FANATICISM = 49    # fanaticism

FILTER_FRIENDLY = 0x12003
FILTER_HOLY_FREEZE = 0x4A283

STAT_DAMAGE_PCT = 25     # damagepercent
STAT_VELOCITY_PCT = 67   # velocitypercent
STAT_ATTACK_RATE = 68    # attackrate
STAT_OTHER_ANIM = 69     # other_animrate
STAT_TOHIT_PCT = 119     # item_tohit_percent

PLAYER_COLD_FLOOR = -50


@dataclass(frozen=True)
class BossSpec:
    skill: int
    state: int
    level: int
    radius: int
    aurafilter: int
    dx: int          # target_x - boss_x (subtiles)
    dy: int          # target_y - boss_y (subtiles)
    align: int       # 0 = monster/enemy, 2 = allied with player
    wall_blocks: int
    stat1: int
    val1: int
    stat2: int
    val2: int


@dataclass(frozen=True)
class EnemyPlayerCase:
    """Two Aura Enchanted bosses around a player target (Holy Freeze slow)."""
    name: str
    in_town: int
    player_dead: int
    boss1: BossSpec
    boss2: BossSpec


@dataclass(frozen=True)
class FriendlyMonsterCase:
    """Two Aura Enchanted bosses and a monster target (self or ally)."""
    name: str
    in_town: int
    target_is_boss1: int   # 1 = target IS boss1 (tests self-apply vs boss2 ally walk)
    target_align: int      # 0 = monster side, 2 = player side
    target_no_aura: int    # MonStats.noAura flag
    boss1: BossSpec
    boss2: BossSpec


def _hf(level: int, slow: int, radius: int = 10, dx: int = 4, dy: int = 0,
        align: int = 0, wall: int = 0, flt: int = FILTER_HOLY_FREEZE) -> BossSpec:
    return BossSpec(SKILL_HOLY_FREEZE, STATE_HOLY_FREEZE, level, radius, flt,
                    dx, dy, align, wall, STAT_VELOCITY_PCT, slow, STAT_ATTACK_RATE, slow)


def _might(level: int, ed: int, radius: int = 10, dx: int = 4, dy: int = 0,
           align: int = 0, flt: int = FILTER_FRIENDLY) -> BossSpec:
    return BossSpec(SKILL_MIGHT, STATE_MIGHT, level, radius, flt,
                    dx, dy, align, 0, STAT_DAMAGE_PCT, ed, 0, 0)


def _fana(level: int, ias: int, th: int, radius: int = 10, dx: int = 4, dy: int = 0,
          align: int = 0, flt: int = FILTER_FRIENDLY) -> BossSpec:
    return BossSpec(SKILL_FANATICISM, STATE_FANATICISM, level, radius, flt,
                    dx, dy, align, 0, STAT_ATTACK_RATE, ias, STAT_TOHIT_PCT, th)


ENEMY_PLAYER_CASES = [
    # Two Holy Freeze bosses: low then high -> highest level wins (no stacking!)
    EnemyPlayerCase(
        "hf_two_bosses_low_then_high", 0, 0,
        _hf(level=3, slow=-30, dx=3, dy=0),
        _hf(level=6, slow=-45, dx=0, dy=4),
    ),
    # Reverse order: high then low -> lower level refused by FUN_0056e970
    EnemyPlayerCase(
        "hf_two_bosses_high_then_low", 0, 0,
        _hf(level=6, slow=-45, dx=3, dy=0),
        _hf(level=3, slow=-30, dx=0, dy=4),
    ),
    # Equal level bosses -> single state, no stacking
    EnemyPlayerCase(
        "hf_two_bosses_equal_level", 0, 0,
        _hf(level=4, slow=-35, dx=2, dy=0),
        _hf(level=4, slow=-35, dx=0, dy=2),
    ),
    # High-level slow clamped at player cold floor (-50)
    EnemyPlayerCase(
        "hf_player_cold_floor_minus50", 0, 0,
        _hf(level=12, slow=-55, dx=2, dy=0),
        _hf(level=2, slow=-25, dx=0, dy=2),
    ),
    # Exact subtile area_reach boundary: (6, 8) within 10 -> hits; (7, 8) -> misses
    EnemyPlayerCase(
        "hf_subtile_boundary_hit_vs_miss", 0, 0,
        _hf(level=3, slow=-30, radius=10, dx=6, dy=8),
        _hf(level=8, slow=-48, radius=10, dx=7, dy=8),
    ),
    # Radius <= 0 skips even at (0, 0)
    EnemyPlayerCase(
        "hf_zero_radius_skips_same_spot", 0, 0,
        _hf(level=6, slow=-45, radius=0, dx=0, dy=0),
        _hf(level=4, slow=-35, radius=-3, dx=0, dy=0),
    ),
    # LOS blocked (0x4a283 has kClearLine 0x200): higher boss behind wall skipped, lower clear boss applies
    EnemyPlayerCase(
        "hf_higher_behind_wall_lower_clear", 0, 0,
        _hf(level=8, slow=-48, dx=3, dy=0, wall=1),
        _hf(level=3, slow=-30, dx=0, dy=3, wall=0),
    ),
    # Both blocked by wall -> 0 slow
    EnemyPlayerCase(
        "hf_both_behind_wall", 0, 0,
        _hf(level=6, slow=-45, dx=2, dy=0, wall=1),
        _hf(level=4, slow=-35, dx=0, dy=2, wall=1),
    ),
    # In town: 0x4a283 has kSkipTownRooms 0x2000 -> 0 slow
    EnemyPlayerCase(
        "hf_blocked_in_town", 1, 0,
        _hf(level=6, slow=-45, dx=2, dy=0),
        _hf(level=4, slow=-35, dx=0, dy=2),
    ),
    # Allied/converted boss (align == 2): kEnemies 0x8000 rejects player
    EnemyPlayerCase(
        "hf_allied_boss_skipped", 0, 0,
        _hf(level=8, slow=-48, dx=2, dy=0, align=2),
        _hf(level=3, slow=-30, dx=0, dy=2, align=0),
    ),
    # Dead player rejected by aurafilter
    EnemyPlayerCase(
        "hf_dead_player_skipped", 0, 1,
        _hf(level=6, slow=-45, dx=2, dy=0),
        _hf(level=4, slow=-35, dx=0, dy=2),
    ),
]

FRIENDLY_MONSTER_CASES = [
    # Two Might bosses over an allied minion: low then high -> highest level wins (no stacking!)
    FriendlyMonsterCase(
        "might_two_bosses_low_then_high", 0, 0, 0, 0,
        _might(level=4, ed=70, dx=3, dy=0),
        _might(level=8, ed=110, dx=0, dy=4),
    ),
    # Two Might bosses: high then low -> lower level refused
    FriendlyMonsterCase(
        "might_two_bosses_high_then_low", 0, 0, 0, 0,
        _might(level=8, ed=110, dx=3, dy=0),
        _might(level=4, ed=70, dx=0, dy=4),
    ),
    # Two Fanaticism bosses: equal level -> single state, no stacking
    FriendlyMonsterCase(
        "fana_two_bosses_equal_level", 0, 0, 0, 0,
        _fana(level=5, ias=25, th=60, dx=2, dy=0),
        _fana(level=5, ias=25, th=60, dx=0, dy=2),
    ),
    # Two DIFFERENT friendly auras (Might + Fanaticism): distinct states SUM!
    FriendlyMonsterCase(
        "might_plus_fana_distinct_states_sum", 0, 0, 0, 0,
        _might(level=4, ed=70, dx=3, dy=0),
        _fana(level=6, ias=27, th=65, dx=0, dy=3),
    ),
    # Target IS boss1 (lvl 4 Might) inside boss2 (lvl 8 Might): boss2's higher level replaces boss1's self-apply
    FriendlyMonsterCase(
        "self_lower_replaced_by_higher_ally_boss", 0, 1, 0, 0,
        _might(level=4, ed=70, dx=0, dy=0),
        _might(level=8, ed=110, dx=4, dy=0),
    ),
    # Target IS boss1 (lvl 8 Might) inside boss2 (lvl 4 Might): boss2's lower level refused
    FriendlyMonsterCase(
        "self_higher_keeps_over_lower_ally_boss", 0, 1, 0, 0,
        _might(level=8, ed=110, dx=0, dy=0),
        _might(level=4, ed=70, dx=4, dy=0),
    ),
    # Target IS boss1 in town with radius 0: caster self-apply (FUN_0056b740) still applies; boss2 ally walk skipped
    FriendlyMonsterCase(
        "self_apply_in_town_zero_radius_skips_ally_boss", 1, 1, 0, 0,
        _might(level=4, ed=70, radius=0, dx=0, dy=0),
        _fana(level=6, ias=27, th=65, radius=10, dx=2, dy=0),
    ),
    # Non-caster minion with MonStats.noAura = 1: skipped by FUN_0056b7e0(check_no_aura=1)
    FriendlyMonsterCase(
        "no_aura_minion_skipped_by_ally_walk", 0, 0, 0, 1,
        _might(level=6, ed=90, dx=2, dy=0),
        _fana(level=6, ias=27, th=65, dx=0, dy=2),
    ),
    # Converted minion (align == 2) is not ally of enemy bosses (align == 0) -> skipped by kAllies 0x10000
    FriendlyMonsterCase(
        "converted_minion_skipped_by_kAllies", 0, 0, 2, 0,
        _might(level=6, ed=90, dx=2, dy=0),
        _fana(level=6, ias=27, th=65, dx=0, dy=2),
    ),
    # Higher boss out of subtile area_reach (7, 8 > 10), lower boss in reach (6, 8 <= 10)
    FriendlyMonsterCase(
        "might_higher_out_of_reach_lower_in_reach", 0, 0, 0, 0,
        _might(level=8, ed=110, radius=10, dx=7, dy=8),
        _might(level=4, ed=70, radius=10, dx=6, dy=8),
    ),
]


def s32(v: int) -> int:
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


def _apply_stats_model(spec: BossSpec, floor: int) -> dict[int, int]:
    out: dict[int, int] = {}
    for stat, val in ((spec.stat1, spec.val1), (spec.stat2, spec.val2)):
        if stat <= 0 or val == 0:
            continue
        floored = max(val, floor) if stat in (STAT_VELOCITY_PCT, STAT_ATTACK_RATE) else val
        out[stat] = floored
        if stat == STAT_ATTACK_RATE:
            out[STAT_OTHER_ANIM] = floored
    return out


def model_enemy_player(c: EnemyPlayerCase, *, bug: str | None = None) -> tuple[int, int, int]:
    held: dict[int, tuple[int, dict[int, int]]] = {}
    stacked = {STAT_VELOCITY_PCT: 0, STAT_ATTACK_RATE: 0, STAT_OTHER_ANIM: 0}
    for b in (c.boss1, c.boss2):
        if bug != "allow_zero_radius" and b.radius <= 0:
            continue
        if bug == "allow_zero_radius" and b.radius < 0:
            continue
        if b.dx * b.dx + b.dy * b.dy > b.radius * b.radius:
            continue
        if bug != "ignore_town" and (b.aurafilter & 0x2100) and c.in_town:
            continue
        if bug != "ignore_wall" and (b.aurafilter & 0x200) and b.wall_blocks:
            continue
        if bug != "ignore_ally" and (b.aurafilter & 0x8000) and b.align == 2:
            continue
        if bug != "ignore_dead" and c.player_dead:
            continue
        stats = _apply_stats_model(b, PLAYER_COLD_FLOOR)
        if bug == "stack_same_state":
            for k in stacked:
                stacked[k] += stats.get(k, 0)
            continue
        prev = held.get(b.state)
        if prev is None or b.level >= prev[0]:
            held[b.state] = (b.level, stats)
    if bug == "stack_same_state":
        return stacked[STAT_VELOCITY_PCT], stacked[STAT_ATTACK_RATE], stacked[STAT_OTHER_ANIM]
    total = {STAT_VELOCITY_PCT: 0, STAT_ATTACK_RATE: 0, STAT_OTHER_ANIM: 0}
    for _, stats in held.values():
        for k in total:
            total[k] += stats.get(k, 0)
    return total[STAT_VELOCITY_PCT], total[STAT_ATTACK_RATE], total[STAT_OTHER_ANIM]


def model_friendly_monster(c: FriendlyMonsterCase, *, bug: str | None = None) -> tuple[int, int, int]:
    held: dict[int, tuple[int, dict[int, int]]] = {}
    stacked = {STAT_DAMAGE_PCT: 0, STAT_TOHIT_PCT: 0, STAT_ATTACK_RATE: 0}
    for idx, b in enumerate((c.boss1, c.boss2)):
        is_self = (idx == 0 and c.target_is_boss1 == 1)
        if not is_self:
            if b.radius <= 0:
                continue
            if b.dx * b.dx + b.dy * b.dy > b.radius * b.radius:
                continue
            if (b.aurafilter & 0x2100) and c.in_town:
                continue
            if (b.aurafilter & 0x10000) and b.align != c.target_align:
                continue
            if bug != "ignore_no_aura" and c.target_no_aura:
                continue
        stats = _apply_stats_model(b, -50)
        if bug == "stack_friendly":
            for k in stacked:
                stacked[k] += stats.get(k, 0)
            continue
        prev = held.get(b.state)
        if prev is None or b.level >= prev[0]:
            held[b.state] = (b.level, stats)
    if bug == "stack_friendly":
        return stacked[STAT_DAMAGE_PCT], stacked[STAT_TOHIT_PCT], stacked[STAT_ATTACK_RATE]
    total = {STAT_DAMAGE_PCT: 0, STAT_TOHIT_PCT: 0, STAT_ATTACK_RATE: 0}
    for _, stats in held.values():
        for k in total:
            total[k] += stats.get(k, 0)
    return total[STAT_DAMAGE_PCT], total[STAT_TOHIT_PCT], total[STAT_ATTACK_RATE]


class BossAuraStackOracle:
    """Runs game.exe's real FUN_0056b740, FUN_0056b7e0 (-> FUN_0056b3e0),
    FUN_005cedc0, and FUN_0056e970 in Unicorn."""

    def __init__(self) -> None:
        self.e = emu.Emu()
        e = self.e

        # Minimal sgptDataTables at 0x744304 for FUN_005cedc0 + FUN_0056e970
        self.tables = e.alloc(0x1000)
        self.states_tbl = e.alloc(200 * 0x3C)
        self.monstats_tbl = e.alloc(8 * 0x1A8)
        e.w32(self.tables + 0xBC, self.states_tbl)
        e.w32(self.tables + 0xC4, 200)
        e.w32(self.tables + 0xA78, self.monstats_tbl)
        e.w32(self.tables + 0xA80, 8)
        e.w32(self.tables + 0xBD4, 400)
        e.w32(0x744304, self.tables)

        self.mon2 = e.alloc(0x134)
        e.mu.mem_write(self.mon2 + 5, bytes([e.r32(0x6CE26C) & 0xFF]))  # isAtt bit
        self.isc = e.alloc(0x40)  # ItemStatCost row (flags=0 -> statlist stat)

        self.game = e.alloc(0x200)
        self.room = e.alloc(0x100)
        self.near_arr = e.alloc(0x20)
        self.boss1 = e.alloc(0x100)
        self.boss2 = e.alloc(0x100)
        self.target = e.alloc(0x100)
        self.boss1_path = e.alloc(0x40)
        self.boss2_path = e.alloc(0x40)
        self.target_path = e.alloc(0x40)
        self.aura_ctx = e.alloc(0x80)

        self.coords: dict[int, tuple[int, int]] = {}
        self.path_coords: dict[int, tuple[int, int]] = {}
        self.aligns: dict[int, int] = {}
        self.no_aura_classes: set[int] = {1}
        self.in_town = 0
        self.wall_blocks = 0

        # Per-unit statlist store backing FUN_0056e970 + FUN_005cedc0
        self.unit_nodes: dict[int, list[int]] = {}
        self.node_info: dict[int, dict] = {}
        self.next_node_id = 0x1000

        # Room & position hooks for FUN_0056b7e0 / FUN_0056b3e0
        e.hook(0x620BB0, lambda _em: self.room, 1)
        e.hook(0x61AB00, lambda _em: self.in_town, 1)

        def hook_near_rooms(em):
            em.w32(self.near_arr, self.room)
            em.w32(em.arg(1), self.near_arr)
            em.w32(em.arg(2), 1)
            return 1

        def hook_room_rect(em):
            r = em.arg(1)
            em.w32(r + 0, 0)
            em.w32(r + 4, 0)
            em.w32(r + 8, 0x7FFF)
            em.w32(r + 12, 0x7FFF)
            return r

        e.hook(0x619790, hook_near_rooms, 3)
        e.hook(0x619730, hook_room_rect, 2)
        e.hook(0x45ADF0, lambda em: self.coords[em.mu.reg_read(emu.UC_X86_REG_ECX)][0], 0)
        e.hook(0x45AE20, lambda em: self.coords[em.mu.reg_read(emu.UC_X86_REG_ECX)][1], 0)
        e.hook(0x6488C0, lambda em: self.path_coords[em.arg(0)][0], 1)
        e.hook(0x648900, lambda em: self.path_coords[em.arg(0)][1], 1)
        e.hook(0x554010, lambda _em: self.game, 0)
        e.hook(0x554DE0, lambda em: int(self.aligns[em.mu.reg_read(emu.UC_X86_REG_EDX)] == self.aligns[em.arg(0)]), 1)
        e.hook(0x554200, lambda em: int(self.aligns[em.mu.reg_read(emu.UC_X86_REG_EDX)] != self.aligns[em.arg(0)]), 1)
        e.hook(0x64E260, lambda _em: self.wall_blocks, 4)
        e.hook(0x63E9F0, lambda _em: 0, 2)
        e.hook(0x63EDC0, lambda _em: 0, 1)
        e.hook(0x457490, lambda em: int(em.mu.reg_read(emu.UC_X86_REG_EDX) == 0x1B
                                        and em.mu.reg_read(emu.UC_X86_REG_ECX) in self.no_aura_classes), 0)

        # Stat-list & state hooks for FUN_0056e970 + FUN_005cedc0
        e.hook(0x451FE0, lambda _em: self.mon2, 0)
        e.hook(0x45C4F0, lambda _em: self.isc, 0)
        e.hook(0x5C3540, lambda em: em.arg(0) & 0xFFFFFFFF, 1)
        e.hook(0x57AF30, lambda _em: PLAYER_COLD_FLOOR & 0xFFFFFFFF, 0)
        e.hook(0x63A420, lambda _em: 0, 1)  # aura states are not curse states
        e.hook(0x63A6B0, lambda _em: 0, 1)
        e.hook(0x639DF0, lambda _em: 0, 2)
        e.hook(0x639DB0, lambda _em: 0, 3)
        e.hook(0x639E30, lambda _em: 0, 3)
        e.hook(0x64C040, lambda _em: 0, 1)
        e.hook(0x5417D0, lambda _em: 0, 4)
        e.hook(0x623F50, lambda _em: 0, 3)
        e.hook(0x625480, lambda _em: 0, 3)
        e.hook(0x625CE0, lambda _em: 0, 2)
        e.hook(0x625D00, lambda _em: 0, 3)
        e.hook(0x626CD0, lambda _em: 0, 1)

        def find_state(em):
            unit, state = em.arg(0), em.arg(1)
            for node in self.unit_nodes.get(unit, ()):
                if self.node_info[node]["state"] == state:
                    return node
            return 0

        def new_node(em):
            node = self.next_node_id
            self.next_node_id += 0x40
            self.node_info[node] = {"state": -1, "skill": -1, "level": -1, "end": em.arg(2), "stats": {}}
            return node

        def attach(em):
            unit, node = em.arg(0), em.arg(1)
            self.unit_nodes.setdefault(unit, []).append(node)
            return 0

        def remove(em):
            unit, node = em.arg(0), em.arg(1)
            nodes = self.unit_nodes.get(unit, [])
            if node in nodes:
                nodes.remove(node)
            return 0

        def set_stat(em):
            node, stat, val = em.arg(0), em.arg(1), s32(em.arg(2))
            if node in self.node_info and stat not in (0x15E, 0x15F):
                self.node_info[node]["stats"][stat] = val
            return 0

        e.hook(0x6256B0, find_state, 2)
        e.hook(0x6251F0, new_node, 5)
        e.hook(0x626E10, attach, 3)
        e.hook(0x6277E0, remove, 2)
        e.hook(0x627150, set_stat, 4)
        e.hook(0x6252D0, lambda em: self._set_field(em, "state"), 2)
        e.hook(0x6260D0, lambda em: self._set_field(em, "skill"), 2)
        e.hook(0x6260F0, lambda em: self._set_field(em, "level"), 2)
        e.hook(0x625310, lambda em: self._set_field(em, "end"), 2)
        e.hook(0x6252F0, lambda em: self.node_info[em.arg(0)]["state"] & 0xFFFFFFFF, 1)
        e.hook(0x6260E0, lambda em: self.node_info[em.arg(0)]["skill"] & 0xFFFFFFFF, 1)
        e.hook(0x626100, lambda em: self.node_info[em.arg(0)]["level"] & 0xFFFFFFFF, 1)

    def _set_field(self, em, key: str) -> int:
        self.node_info[em.arg(0)][key] = em.arg(1)
        return 0

    def _zero(self, addr: int, size: int) -> None:
        self.e.mu.mem_write(addr, b"\x00" * size)

    def _fill_ctx(self, spec: BossSpec) -> None:
        e = self.e
        self._zero(self.aura_ctx, 0x80)
        e.w32(self.aura_ctx + 0x00, spec.state)
        e.w32(self.aura_ctx + 0x04, spec.skill)
        e.w32(self.aura_ctx + 0x08, spec.level)
        e.w32(self.aura_ctx + 0x0C, 51)
        stats = [spec.stat1, spec.stat2, -1, -1, -1, -1]
        vals = [spec.val1, spec.val2, 0, 0, 0, 0]
        for k in range(6):
            e.w32(self.aura_ctx + 0x10 + 4 * k, stats[k] & 0xFFFFFFFF)
            e.w32(self.aura_ctx + 0x28 + 4 * k, vals[k] & 0xFFFFFFFF)

    def _sum_stats(self, unit: int) -> dict[int, int]:
        out: dict[int, int] = {}
        for node in self.unit_nodes.get(unit, ()):
            for stat, val in self.node_info[node]["stats"].items():
                out[stat] = out.get(stat, 0) + val
        return out

    def _setup_unit(self, addr: int, unit_type: int, class_id: int, mode: int,
                    path: int, flags: int, room_next: int) -> None:
        self._zero(addr, 0x100)
        uv = self.e.view("unit", addr)
        uv.type = unit_type
        setattr(uv, "class", class_id)
        uv.mode = mode
        uv.path = path
        uv.flags = flags
        uv.room_next = room_next

    def run_enemy_player(self, c: EnemyPlayerCase) -> tuple[int, int, int]:
        e = self.e
        self.unit_nodes.clear()
        self.node_info.clear()
        self.next_node_id = 0x1000
        self._zero(self.game, 0x200)
        self._zero(self.room, 0x100)
        self.in_town = c.in_town

        rv = e.view("room", self.room)
        rv.x, rv.y, rv.w, rv.h = 0, 0, 0x7FFF, 0x7FFF
        rv.units = self.boss1

        # Player at (100, 100); each boss at (100 - dx, 100 - dy)
        player_mode = 17 if c.player_dead else 1
        self._setup_unit(self.boss1, 1, 0, 1, self.boss1_path, 0x0C, self.boss2)
        self._setup_unit(self.boss2, 1, 0, 1, self.boss2_path, 0x0C, self.target)
        self._setup_unit(self.target, 0, 0, player_mode, self.target_path, 0x0C, 0)

        self.coords = {
            self.boss1: (100 - c.boss1.dx, 100 - c.boss1.dy),
            self.boss2: (100 - c.boss2.dx, 100 - c.boss2.dy),
            self.target: (100, 100),
        }
        self.path_coords = {
            self.boss1_path: self.coords[self.boss1],
            self.boss2_path: self.coords[self.boss2],
            self.target_path: self.coords[self.target],
        }
        self.aligns = {
            self.boss1: c.boss1.align,
            self.boss2: c.boss2.align,
            self.target: 2,  # player side
        }

        for boss_addr, spec in ((self.boss1, c.boss1), (self.boss2, c.boss2)):
            self.wall_blocks = spec.wall_blocks
            self._fill_ctx(spec)
            e.call(ADDR_WALK_AREA, 0, 0, spec.radius, spec.aurafilter,
                   ADDR_AURA_APPLY, self.aura_ctx, 1, 0, 0,
                   ecx=self.game, edx=boss_addr)

        totals = self._sum_stats(self.target)
        return (totals.get(STAT_VELOCITY_PCT, 0),
                totals.get(STAT_ATTACK_RATE, 0),
                totals.get(STAT_OTHER_ANIM, 0))

    def run_friendly_monster(self, c: FriendlyMonsterCase) -> tuple[int, int, int]:
        e = self.e
        self.unit_nodes.clear()
        self.node_info.clear()
        self.next_node_id = 0x1000
        self._zero(self.game, 0x200)
        self._zero(self.room, 0x100)
        self.in_town = c.in_town
        self.wall_blocks = 0

        rv = e.view("room", self.room)
        rv.x, rv.y, rv.w, rv.h = 0, 0, 0x7FFF, 0x7FFF
        rv.units = self.boss1

        target_addr = self.boss1 if c.target_is_boss1 else self.target
        target_class = 1 if c.target_no_aura else 0

        if c.target_is_boss1:
            self._setup_unit(self.boss1, 1, target_class, 1, self.boss1_path, 0x0C, self.boss2)
            self._setup_unit(self.boss2, 1, 0, 1, self.boss2_path, 0x0C, 0)
        else:
            self._setup_unit(self.boss1, 1, 0, 1, self.boss1_path, 0x0C, self.boss2)
            self._setup_unit(self.boss2, 1, 0, 1, self.boss2_path, 0x0C, self.target)
            self._setup_unit(self.target, 1, target_class, 1, self.target_path, 0x0C, 0)

        self.coords = {
            self.boss1: (100 - c.boss1.dx, 100 - c.boss1.dy),
            self.boss2: (100 - c.boss2.dx, 100 - c.boss2.dy),
            self.target: (100, 100),
        }
        self.path_coords = {
            self.boss1_path: self.coords[self.boss1],
            self.boss2_path: self.coords[self.boss2],
            self.target_path: self.coords[self.target],
        }
        self.aligns = {
            self.boss1: c.boss1.align,
            self.boss2: c.boss2.align,
            self.target: c.target_align,
        }

        for boss_addr, spec in ((self.boss1, c.boss1), (self.boss2, c.boss2)):
            self._fill_ctx(spec)
            # FUN_005cf010 0x5cf143: caster self-apply via FUN_0056b740
            e.call(ADDR_SELF_APPLY, ADDR_AURA_APPLY, self.aura_ctx,
                   ecx=self.game, edx=boss_addr)
            # FUN_005cf010 0x5cf224: ally walk via FUN_0056b7e0(check_no_aura=1)
            e.call(ADDR_WALK_AREA, 0, 0, spec.radius, spec.aurafilter,
                   ADDR_AURA_APPLY, self.aura_ctx, 1, 0, 0,
                   ecx=self.game, edx=boss_addr)

        totals = self._sum_stats(target_addr)
        return (totals.get(STAT_DAMAGE_PCT, 0),
                totals.get(STAT_TOHIT_PCT, 0),
                totals.get(STAT_ATTACK_RATE, 0))


def _fmt_boss(b: BossSpec) -> str:
    return (f"{{ {b.skill}, {b.state}, {b.level}, {b.radius}, {b.aurafilter}u, "
            f"{b.dx}, {b.dy}, {b.align}, {b.wall_blocks}, "
            f"{b.stat1}, {b.val1}, {b.stat2}, {b.val2} }}")


def dump_cases(oracle: BossAuraStackOracle) -> None:
    print("// Stock game.exe 1.14d, FUN_0056b740 / FUN_0056b7e0 -> FUN_005cedc0 -> FUN_0056e970; generated by tools/emu/boss_aura_stack.py --dump-cases.")
    print("struct BossAuraSpec {")
    print("    int skill;")
    print("    int state;")
    print("    int level;")
    print("    int radius;")
    print("    unsigned int aurafilter;")
    print("    int dx;")
    print("    int dy;")
    print("    int align;")
    print("    int wall_blocks;")
    print("    int stat1;")
    print("    int val1;")
    print("    int stat2;")
    print("    int val2;")
    print("};")
    print()
    print("struct EnemyPlayerAuraCase {")
    print("    const char* name;")
    print("    int in_town;")
    print("    int player_dead;")
    print("    BossAuraSpec boss1;")
    print("    BossAuraSpec boss2;")
    print("    int want_vel;")
    print("    int want_attack_rate;")
    print("    int want_other_anim;")
    print("};")
    print()
    print("inline constexpr EnemyPlayerAuraCase kEnemyPlayerAuraCases[] = {")
    for c in ENEMY_PLAYER_CASES:
        vel, atk, anim = oracle.run_enemy_player(c)
        print(f'    {{ "{c.name}", {c.in_town}, {c.player_dead}, '
              f'{_fmt_boss(c.boss1)}, {_fmt_boss(c.boss2)}, {vel}, {atk}, {anim} }},')
    print("};")
    print()
    print("struct FriendlyMonsterAuraCase {")
    print("    const char* name;")
    print("    int in_town;")
    print("    int target_is_boss1;")
    print("    int target_align;")
    print("    int target_no_aura;")
    print("    BossAuraSpec boss1;")
    print("    BossAuraSpec boss2;")
    print("    int want_dmg;")
    print("    int want_tohit;")
    print("    int want_rate;")
    print("};")
    print()
    print("inline constexpr FriendlyMonsterAuraCase kFriendlyMonsterAuraCases[] = {")
    for c in FRIENDLY_MONSTER_CASES:
        dmg, th, rate = oracle.run_friendly_monster(c)
        print(f'    {{ "{c.name}", {c.in_town}, {c.target_is_boss1}, {c.target_align}, {c.target_no_aura}, '
              f'{_fmt_boss(c.boss1)}, {_fmt_boss(c.boss2)}, {dmg}, {th}, {rate} }},')
    print("};")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dump-cases", action="store_true")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    oracle = BossAuraStackOracle()
    if args.dump_cases:
        dump_cases(oracle)
        return 0

    mismatches = 0
    for c in ENEMY_PLAYER_CASES:
        got = oracle.run_enemy_player(c)
        want = model_enemy_player(c)
        if got != want:
            print(f"FAIL enemy-player {c.name}: game.exe={got} model={want}")
            mismatches += 1
        else:
            print(f"OK   enemy-player {c.name}: vel={got[0]} atk={got[1]} anim={got[2]}")

    for c in FRIENDLY_MONSTER_CASES:
        got = oracle.run_friendly_monster(c)
        want = model_friendly_monster(c)
        if got != want:
            print(f"FAIL friendly-monster {c.name}: game.exe={got} model={want}")
            mismatches += 1
        else:
            print(f"OK   friendly-monster {c.name}: dmg={got[0]} th={got[1]} rate={got[2]}")

    if mismatches:
        return 1

    print(f"PASS: {len(ENEMY_PLAYER_CASES)} enemy-player + {len(FRIENDLY_MONSTER_CASES)} friendly-monster cases match game.exe")

    if args.mutation_check:
        ep_muts = ("stack_same_state", "allow_zero_radius", "ignore_town",
                   "ignore_wall", "ignore_ally", "ignore_dead")
        for mut in ep_muts:
            caught = any(oracle.run_enemy_player(c) != model_enemy_player(c, bug=mut)
                         for c in ENEMY_PLAYER_CASES)
            if not caught:
                print(f"FAIL mutation not caught: {mut}")
                return 1
            print(f"OK   mutation caught: {mut}")
        fm_muts = ("stack_friendly", "ignore_no_aura")
        for mut in fm_muts:
            caught = any(oracle.run_friendly_monster(c) != model_friendly_monster(c, bug=mut)
                         for c in FRIENDLY_MONSTER_CASES)
            if not caught:
                print(f"FAIL mutation not caught: {mut}")
                return 1
            print(f"OK   mutation caught: {mut}")
        print("PASS: all 8 mutations caught")

    return 0


if __name__ == "__main__":
    sys.exit(main())
