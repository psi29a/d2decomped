# SPDX-License-Identifier: GPL-3.0-or-later
"""Charge-up area-hit release (srvdofunc 38: FUN_005d3e80 -> FUN_005d3da0 ->
FUN_0056e170 -> FUN_0056e0c0 -> FUN_0056b7e0 -> FUN_005d3cb0 -> FUN_0056b9c0
-> FUN_0057c6c0) against Game.exe 1.14d.

    uv run python release_area_hit.py                  # run cases and print summary
    uv run python release_area_hit.py --mutation-check # verify assertions fail on mutations
    uv run python release_area_hit.py --inc > ../../tests/release_area_hit_cases.inc.tmp && \
        mv ../../tests/release_area_hit_cases.inc.tmp ../../tests/release_area_hit_cases.inc

Native Game.exe functions run unhooked:
- FUN_005d3e80: kReleaseAreaHit (srvdofunc 38, Fists of Fire / Blades of Ice charge 2):
  resolves radius via FUN_005d3da0 (prgcalc[charge]) falling back to aurarangecalc (+0x64),
  builds ONE 0x70-byte damage record via FUN_0056e170 + FUN_0056e0c0 on caster->seed,
  sets dmg_flags |= 1 and result_flags |= 1, and walks via FUN_0056b7e0 with skill->aurafilter
- FUN_005d3da0: evaluates prgcalc[clamp(charge_count, 1, 3) - 1]
- FUN_0056e170: rolls skill physical damage onto damage record using caster->seed
- FUN_0056e0c0: rolls skill elemental damage onto damage record using caster->seed
- FUN_0056b7e0: area walk (radius <= 0 stop, 0 -> 0x583 default filter, integer-subtile
  FUN_006492a0 around target center (target_x, target_y), FUN_0056b3e0 filter)
- FUN_0056b770: room bounding-box intersection
- FUN_006492a0: integer-subtile squared distance
- FUN_0056b3e0: aurafilter predicate (0x870B for Blades of Ice includes kClearLine from
  caster 0x56b65b, kEnemies, kNotInTown, kUnitFlag8; 0 -> 0x583 for Fists of Fire)
- FUN_005d3cb0: copies the single 0x70-byte damage record per target and calls FUN_0056b9c0
- FUN_0057c6c0 (hostility entry 0x57c6c0..0x57c6f5): clears kHit on allies when dmg_flags & 0x1000 == 0
- FUN_00681ef0: memset

Hooked (external world inputs, stat accessors, and terminal damage sink only):
- 0x553540 (pending target = 0), 0x56d2c0 (blast center = target_x, target_y)
- 0x6256b0 / 0x625d00 (charge stat list & charge count for FUN_005d3da0)
- 0x646ca0 (prgcalc1..3 / aurarangecalc evaluator)
- 0x647bc0 / 0x647d00 (phys min/max), 0x644f20 / 0x644d50 / 0x644e40 (elem len/min/max)
- 0x620bb0 (unit_room), 0x61ab00 (room_in_town), 0x619790 (near_rooms), 0x619730 (room_rect)
- 0x45adf0 / 0x45ae20 (unit X/Y), 0x6488c0 / 0x648900 (path X/Y)
- 0x63e990 / 0x63e9f0 / 0x63edc0 / 0x451f80 / 0x554010 / 0x554de0 / 0x554200 / 0x64e260
- 0x56b9c0 (damage delivery: runs native FUN_0057c6c0 hostility gate on allies, records hit)
"""
# gaps-runs: 0x5d3e80 0x5d3da0 0x56e170 0x56e0c0 0x56b7e0 0x56b770 0x6492a0 0x56b3e0 0x5d3cb0 0x57c6c0 0x681ef0
import sys
from dataclasses import dataclass

import emu

RELEASE_AREA_HIT = 0x5D3E80
HOSTILITY_DAMAGE = 0x57C6C0
SKILL_ID = 274
SKILL_STRIDE = 0x23C
CHARGE_STATE = 158
CHARGE_STAT = 324
BLADES_FILTER = 34571  # 0x870B: kEnemies | kUnitFlag8 | kClearLine | kNotInTown | 0x8 | kMonsters | kPlayers
ETYPE_FIRE = 1         # ElemTypes.txt row 1 = fire
ETYPE_COLD = 4         # ElemTypes.txt row 4 = cold
CASTER_X = 98
CASTER_Y = 100
CENTER_X = 100
CENTER_Y = 100

CALC_PRGCALC1 = 1
CALC_PRGCALC2 = 2
CALC_PRGCALC3 = 3
CALC_AURARANGE = 4


@dataclass(frozen=True)
class TargetSpec:
    dx: int           # offset from blast center (CENTER_X, CENTER_Y)
    dy: int
    mode: int = 1     # 1 living (NU), 0 dying (DT), 0xC corpse (DD)
    flags: int = 0xC  # 0x4 | 0x8 targetable
    enemy: int = 1    # 1 hostile enemy, 0 ally
    line: int = 1     # 1 clear LOS from caster, 0 wall-blocked
    in_town: int = 0  # 1 in town room, 0 outdoors


@dataclass(frozen=True)
class CaseSpec:
    name: str
    aurafilter: int
    charge: int
    prgcalc1: int
    prgcalc2: int
    prgcalc3: int
    aurarange: int
    etype: int        # 1 fire, 4 cold
    elem_lo: int      # 256ths
    elem_hi: int      # 256ths
    elem_len: int
    seed_lo: int
    seed_hi: int
    targets: tuple[TargetSpec, ...]


class OracleMismatch(Exception):
    """Raised when emulated Game.exe output diverges from the expected model."""


@dataclass(frozen=True)
class CaseResult:
    hit_mask: int
    elem_dmg: int     # 0 if no target hit; shared roll across all hit targets
    cold_len: int
    seed_lo: int
    seed_hi: int


CASES: tuple[CaseSpec, ...] = (
    CaseSpec(
        name="blades_of_ice_single_roll_two_enemies",
        aurafilter=BLADES_FILTER,
        charge=2,
        prgcalc1=0,
        prgcalc2=6,
        prgcalc3=3,
        aurarange=0,
        etype=ETYPE_COLD,
        elem_lo=15 << 8,
        elem_hi=35 << 8,
        elem_len=100,
        seed_lo=0x12345678,
        seed_hi=666,
        targets=(
            TargetSpec(dx=0, dy=0),
            TargetSpec(dx=4, dy=0),
        ),
    ),
    CaseSpec(
        name="fists_of_fire_default_filter_two_enemies",
        aurafilter=0,
        charge=2,
        prgcalc1=0,
        prgcalc2=4,
        prgcalc3=4,
        aurarange=0,
        etype=ETYPE_FIRE,
        elem_lo=6 << 8,
        elem_hi=10 << 8,
        elem_len=0,
        seed_lo=0x23456789,
        seed_hi=666,
        targets=(
            TargetSpec(dx=0, dy=0),
            TargetSpec(dx=3, dy=0),
        ),
    ),
    CaseSpec(
        name="fists_of_fire_ally_rejected_by_57c6c0",
        aurafilter=0,
        charge=2,
        prgcalc1=0,
        prgcalc2=4,
        prgcalc3=4,
        aurarange=0,
        etype=ETYPE_FIRE,
        elem_lo=6 << 8,
        elem_hi=10 << 8,
        elem_len=0,
        seed_lo=0x3456789A,
        seed_hi=666,
        targets=(
            TargetSpec(dx=2, dy=0, enemy=0),
            TargetSpec(dx=3, dy=0, enemy=1),
        ),
    ),
    CaseSpec(
        name="blades_of_ice_ally_rejected_by_aurafilter",
        aurafilter=BLADES_FILTER,
        charge=2,
        prgcalc1=0,
        prgcalc2=6,
        prgcalc3=3,
        aurarange=0,
        etype=ETYPE_COLD,
        elem_lo=15 << 8,
        elem_hi=35 << 8,
        elem_len=100,
        seed_lo=0x456789AB,
        seed_hi=666,
        targets=(
            TargetSpec(dx=2, dy=0, enemy=0),
            TargetSpec(dx=3, dy=0, enemy=1),
        ),
    ),
    CaseSpec(
        name="blades_of_ice_blocked_los_from_caster",
        aurafilter=BLADES_FILTER,
        charge=2,
        prgcalc1=0,
        prgcalc2=6,
        prgcalc3=3,
        aurarange=0,
        etype=ETYPE_COLD,
        elem_lo=15 << 8,
        elem_hi=35 << 8,
        elem_len=100,
        seed_lo=0x56789ABC,
        seed_hi=666,
        targets=(
            TargetSpec(dx=4, dy=0, line=0),
            TargetSpec(dx=0, dy=4, line=1),
        ),
    ),
    CaseSpec(
        name="fists_of_fire_no_clear_line_hits_through_wall",
        aurafilter=0,
        charge=2,
        prgcalc1=0,
        prgcalc2=4,
        prgcalc3=4,
        aurarange=0,
        etype=ETYPE_FIRE,
        elem_lo=6 << 8,
        elem_hi=10 << 8,
        elem_len=0,
        seed_lo=0x6789ABCD,
        seed_hi=666,
        targets=(
            TargetSpec(dx=4, dy=0, line=0),
        ),
    ),
    CaseSpec(
        name="prgcalc_zero_falls_back_to_aurarange",
        aurafilter=BLADES_FILTER,
        charge=2,
        prgcalc1=1,
        prgcalc2=0,
        prgcalc3=0,
        aurarange=5,
        etype=ETYPE_COLD,
        elem_lo=15 << 8,
        elem_hi=35 << 8,
        elem_len=100,
        seed_lo=0x789ABCDE,
        seed_hi=666,
        targets=(
            TargetSpec(dx=5, dy=0),
            TargetSpec(dx=6, dy=0),
        ),
    ),
    CaseSpec(
        name="radius_zero_skips_all_still_rolls_seed",
        aurafilter=BLADES_FILTER,
        charge=2,
        prgcalc1=4,
        prgcalc2=0,
        prgcalc3=0,
        aurarange=0,
        etype=ETYPE_COLD,
        elem_lo=15 << 8,
        elem_hi=35 << 8,
        elem_len=100,
        seed_lo=0x89ABCDEF,
        seed_hi=666,
        targets=(
            TargetSpec(dx=0, dy=0),
        ),
    ),
    CaseSpec(
        name="radius_boundary_exact_subtile",
        aurafilter=BLADES_FILTER,
        charge=2,
        prgcalc1=0,
        prgcalc2=6,
        prgcalc3=3,
        aurarange=0,
        etype=ETYPE_COLD,
        elem_lo=15 << 8,
        elem_hi=35 << 8,
        elem_len=100,
        seed_lo=0x9ABCDEF0,
        seed_hi=666,
        targets=(
            TargetSpec(dx=6, dy=0),   # 36 <= 36 IN
            TargetSpec(dx=4, dy=5),   # 41 > 36 OUT
            TargetSpec(dx=4, dy=4),   # 32 <= 36 IN
        ),
    ),
    CaseSpec(
        name="dead_dying_untargetable_skipped",
        aurafilter=BLADES_FILTER,
        charge=2,
        prgcalc1=0,
        prgcalc2=6,
        prgcalc3=3,
        aurarange=0,
        etype=ETYPE_COLD,
        elem_lo=15 << 8,
        elem_hi=35 << 8,
        elem_len=100,
        seed_lo=0xABCDEF01,
        seed_hi=666,
        targets=(
            TargetSpec(dx=1, dy=0, mode=0xC),
            TargetSpec(dx=2, dy=0, mode=0),
            TargetSpec(dx=3, dy=0, flags=0),
            TargetSpec(dx=4, dy=0),
        ),
    ),
    CaseSpec(
        name="target_in_town_skipped",
        aurafilter=BLADES_FILTER,
        charge=2,
        prgcalc1=0,
        prgcalc2=6,
        prgcalc3=3,
        aurarange=0,
        etype=ETYPE_COLD,
        elem_lo=15 << 8,
        elem_hi=35 << 8,
        elem_len=100,
        seed_lo=0xBCDEF012,
        seed_hi=666,
        targets=(
            TargetSpec(dx=2, dy=0, in_town=1),
        ),
    ),
    CaseSpec(
        name="charge_three_uses_prgcalc3",
        aurafilter=BLADES_FILTER,
        charge=3,
        prgcalc1=1,
        prgcalc2=2,
        prgcalc3=5,
        aurarange=0,
        etype=ETYPE_COLD,
        elem_lo=15 << 8,
        elem_hi=35 << 8,
        elem_len=100,
        seed_lo=0xCDEF0123,
        seed_hi=666,
        targets=(
            TargetSpec(dx=5, dy=0),
            TargetSpec(dx=6, dy=0),
        ),
    ),
)


def d2_lcg(lo: int, hi: int) -> tuple[int, int]:
    prod = lo * 0x6AC690C5 + hi
    return prod & 0xFFFFFFFF, (prod >> 32) & 0xFFFFFFFF


class ReleaseAreaHitHarness:
    def __init__(self, mutation: str | None = None):
        self.e = emu.Emu()
        self.mutation = mutation
        self.case: CaseSpec | None = None
        self.unit_info: dict[int, tuple[int, TargetSpec]] = {}
        self.unit_rooms: dict[int, int] = {}
        self.path_coords: dict[int, tuple[int, int]] = {}
        self.hits: list[tuple[int, int, int, int, int]] = []  # (idx, dmg_flags, flags, elem, cold_len)
        self.ally_check_records: list[tuple[int, int]] = []   # (target_ptr, dmg_copy_ptr)
        self._alloc_arena()
        self._install_hooks()

    def _alloc_arena(self) -> None:
        e = self.e
        self.dt = e.alloc(0xD00)
        self.skills_tbl = e.alloc((SKILL_ID + 2) * SKILL_STRIDE)
        self.game = e.alloc(0x200)
        self.caster = e.alloc(0x100)
        self.caster_path = e.alloc(0x40)
        self.stat_list = e.alloc(0x40)
        self.wild_room = e.alloc(0x80)
        self.town_room = e.alloc(0x80)
        self.room_list = e.alloc(0x10)
        self.monstats_row = e.alloc(0x40)
        self.targets = [e.alloc(0x100) for _ in range(4)]
        self.target_paths = [e.alloc(0x40) for _ in range(4)]
        self.hostility_scratch = e.alloc(0x80)

        dt = e.view("data_tables", self.dt)
        dt.state_count = 200
        dt.skills = self.skills_tbl
        dt.skill_count = SKILL_ID + 2
        dt.stat_count = 400
        e.w32(0x744304, self.dt)

        for room_ptr in (self.wild_room, self.town_room):
            rv = e.view("room", room_ptr)
            rv.x = 0
            rv.y = 0
            rv.w = 0x7FFF
            rv.h = 0x7FFF

    def _install_hooks(self) -> None:
        e = self.e

        def get_center(em):
            em.w32(em.arg(0), CENTER_X)
            em.w32(em.arg(1), CENTER_Y)
            return 1

        def eval_calc(em):
            calc_id = em.arg(1)
            case = self.case
            assert case is not None
            if calc_id == CALC_PRGCALC1:
                val = case.prgcalc1
            elif calc_id == CALC_PRGCALC2:
                val = case.prgcalc2
            elif calc_id == CALC_PRGCALC3:
                val = case.prgcalc3
            elif calc_id == CALC_AURARANGE:
                val = 0 if self.mutation == "no_aurarange_fallback" else case.aurarange
            else:
                val = 0
            if self.mutation == "clamp_radius_zero_to_one" and calc_id == CALC_AURARANGE and val <= 0:
                val = 1
            return val & 0xFFFFFFFF

        def unit_room(em):
            return self.unit_rooms.get(em.arg(0), self.wild_room)

        def room_in_town(em):
            return 1 if em.arg(0) == self.town_room else 0

        def near_rooms(em):
            em.w32(self.room_list, self.wild_room)
            em.w32(self.room_list + 4, self.town_room)
            em.w32(em.arg(1), self.room_list)
            em.w32(em.arg(2), 2)
            return 1

        def room_rect(em):
            out_rect = em.arg(1)
            em.w32(out_rect + 0, 0)
            em.w32(out_rect + 4, 0)
            em.w32(out_rect + 8, 0x7FFF)
            em.w32(out_rect + 12, 0x7FFF)
            return out_rect

        def unit_x(em):
            u = em.mu.reg_read(emu.UC_X86_REG_ECX)
            if u == self.caster:
                return CASTER_X
            return CENTER_X + self.unit_info[u][1].dx

        def unit_y(em):
            u = em.mu.reg_read(emu.UC_X86_REG_ECX)
            if u == self.caster:
                return CASTER_Y
            return CENTER_Y + self.unit_info[u][1].dy

        def is_enemy(em):
            target = em.arg(0)
            info = self.unit_info.get(target)
            return 0 if info is None else info[1].enemy

        def line_blocked(em):
            if self.mutation == "ignore_clear_line":
                return 0
            src_ptr = em.arg(1)
            dst_ptr = em.arg(2)
            mask = em.arg(3)
            if mask != 4:
                raise AssertionError(f"unexpected LOS mask {mask}")
            sx, sy = em.r32(src_ptr), em.r32(src_ptr + 4)
            if (sx, sy) != (CASTER_X, CASTER_Y):
                raise AssertionError(f"kClearLine expected caster origin {(CASTER_X, CASTER_Y)}, got {(sx, sy)}")
            tx, ty = em.r32(dst_ptr), em.r32(dst_ptr + 4)
            for _, spec in self.unit_info.values():
                if CENTER_X + spec.dx == tx and CENTER_Y + spec.dy == ty:
                    return 0 if spec.line else 1
            return 0

        def deliver_damage(em):
            target = em.arg(0)
            dmg_ptr = em.arg(1)
            idx, spec = self.unit_info[target]
            dv = em.view("damage", dmg_ptr)
            dmg_flags = dv.dmg_flags
            if self.mutation == "skip_hostile_check":
                dmg_flags |= 0x1000
            flags = dv.flags & 0xFFFF
            case = self.case
            assert case is not None
            elem = dv.fire if case.etype == ETYPE_FIRE else dv.cold
            if self.mutation == "reroll_per_target" and self.hits:
                elem += 256
            cold_len = dv.cold_len
            if spec.enemy == 0:
                # Defer to native FUN_0057c6c0 hostility entry after the walk (cannot nest e.call inside hook).
                self.ally_check_records.append((target, dmg_flags, flags, idx, elem, cold_len))
                return 0
            self.hits.append((idx, dmg_flags, flags, elem, cold_len))
            return 0

        hooks = (
            (0x553540, lambda _e: 0, 2),
            (0x56D2C0, get_center, 2),
            (0x6256B0, lambda _e: self.stat_list, 2),
            (0x625D00, lambda _e: self.case.charge, 3),
            (0x646CA0, eval_calc, 4),
            (0x647BC0, lambda _e: 0, 4),
            (0x647D00, lambda _e: 0, 4),
            (0x644F20, lambda _e: self.case.elem_len & 0xFFFFFFFF, 4),
            (0x644D50, lambda _e: self.case.elem_lo & 0xFFFFFFFF, 4),
            (0x644E40, lambda _e: self.case.elem_hi & 0xFFFFFFFF, 4),
            (0x620BB0, unit_room, 1),
            (0x61AB00, room_in_town, 1),
            (0x619790, near_rooms, 3),
            (0x619730, room_rect, 2),
            (0x45ADF0, unit_x, 0),
            (0x45AE20, unit_y, 0),
            (0x6488C0, lambda em: self.path_coords[em.arg(0)][0], 1),
            (0x648900, lambda em: self.path_coords[em.arg(0)][1], 1),
            (0x63E990, lambda _e: 0, 1),
            (0x63E9F0, lambda _e: 0, 2),
            (0x63EDC0, lambda _e: 0, 1),
            (0x451F80, lambda _e: self.monstats_row, 0),
            (0x554010, lambda _e: self.game, 0),
            (0x554DE0, lambda _e: 0, 1),
            (0x554200, is_enemy, 1),
            (0x64E260, line_blocked, 4),
            (0x56B9C0, deliver_damage, 3),
        )
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def run(self, case: CaseSpec) -> CaseResult:
        e = self.e
        self.case = case
        self.unit_info = {}
        self.unit_rooms = {}
        self.path_coords = {}
        self.hits = []
        self.ally_check_records = []

        sk_addr = self.skills_tbl + SKILL_ID * SKILL_STRIDE
        e.mu.mem_write(sk_addr, b"\x00" * SKILL_STRIDE)
        sk = e.view("skill", sk_addr)
        sk.flags4 = 0x04  # progressive
        sk.prgcalc1 = CALC_PRGCALC1
        sk.prgcalc2 = CALC_PRGCALC2
        sk.prgcalc3 = CALC_PRGCALC3
        sk.aurafilter = case.aurafilter
        sk.pool_stat = CHARGE_STAT
        sk.aurarangecalc = CALC_AURARANGE
        sk.state = CHARGE_STATE
        sk.etype = case.etype

        e.mu.mem_write(self.caster, b"\x00" * 0x100)
        caster = e.view("unit", self.caster)
        caster.type = 0
        caster.id = 1
        caster.mode = 1
        caster.seed_low = case.seed_lo
        caster.seed_high = case.seed_hi
        caster.path = self.caster_path
        caster.flags = 0xC
        self.path_coords[self.caster_path] = (CASTER_X, CASTER_Y)
        self.unit_rooms[self.caster] = self.wild_room

        wild_units = [self.caster]
        town_units: list[int] = []
        for idx, spec in enumerate(case.targets):
            u_ptr = self.targets[idx]
            p_ptr = self.target_paths[idx]
            e.mu.mem_write(u_ptr, b"\x00" * 0x100)
            u = e.view("unit", u_ptr)
            u.type = 1
            u["class"] = 10
            u.id = 100 + idx
            u.mode = spec.mode
            u.path = p_ptr
            u.flags = spec.flags
            self.unit_info[u_ptr] = (idx, spec)
            self.path_coords[p_ptr] = (CENTER_X + spec.dx, CENTER_Y + spec.dy)
            self.unit_rooms[u_ptr] = self.town_room if spec.in_town else self.wild_room
            if spec.in_town:
                town_units.append(u_ptr)
            else:
                wild_units.append(u_ptr)

        for room_ptr, units in ((self.wild_room, wild_units), (self.town_room, town_units)):
            e.view("room", room_ptr).units = units[0] if units else 0
            for i, u_ptr in enumerate(units):
                e.view("unit", u_ptr).room_next = units[i + 1] if i + 1 < len(units) else 0

        ret = e.call(RELEASE_AREA_HIT, SKILL_ID, 1, ecx=self.game, edx=self.caster)
        if ret != 1:
            raise AssertionError(f"{case.name}: FUN_005d3e80 returned {ret}")

        # Verify native FUN_0057c6c0 hostility gate on any ally passed by a non-kEnemies filter (e.g. 0 -> 0x583).
        ally_sink_mask = 0
        for target_ptr, dmg_flags, flags, idx, elem, cold_len in self.ally_check_records:
            if ally_sink_mask & (1 << idx):
                raise OracleMismatch(f"{case.name}: duplicate ally delivery to target {idx}")
            ally_sink_mask |= 1 << idx
            e.mu.mem_write(self.hostility_scratch, b"\x00" * 0x70)
            dv = e.view("damage", self.hostility_scratch)
            dv.dmg_flags = dmg_flags
            dv.flags = flags
            if dmg_flags & 0x1000:
                # Mutated friendly-fire flag would bypass 0x57c6e1 -> count as hit for mutation test.
                self.hits.append((idx, dmg_flags, flags, elem, cold_len))
            else:
                # Native FUN_0057c6c0 (0x57c6c0..0x57c6f5): calls 0x554200, clears flags &= ~3, returns immediately.
                e.call(HOSTILITY_DAMAGE, target_ptr, 1, self.hostility_scratch, ecx=self.game, edx=self.caster)
                if dv.flags & 1:
                    self.hits.append((idx, dmg_flags, dv.flags & 0xFFFF, elem, cold_len))

        want_ally_sink_mask = expected_ally_sink_mask(case)
        if ally_sink_mask != want_ally_sink_mask:
            raise OracleMismatch(
                f"{case.name}: ally sink mask {ally_sink_mask:#x} != expected {want_ally_sink_mask:#x}"
            )

        hit_mask = 0
        elem_dmg = 0
        cold_len = 0
        for idx, dmg_flags, flags, elem, clen in self.hits:
            if (dmg_flags & 1) == 0 or (flags & 1) == 0:
                raise OracleMismatch(f"{case.name}: target {idx} missing hit flags ({dmg_flags:#x}, {flags:#x})")
            if hit_mask & (1 << idx):
                raise OracleMismatch(f"{case.name}: duplicate delivery to target {idx}")
            if hit_mask != 0 and (elem != elem_dmg or clen != cold_len):
                raise OracleMismatch(f"{case.name}: non-shared roll on target {idx}: {elem} vs {elem_dmg}")
            hit_mask |= 1 << idx
            elem_dmg = elem
            cold_len = clen

        return CaseResult(
            hit_mask=hit_mask,
            elem_dmg=elem_dmg,
            cold_len=cold_len,
            seed_lo=caster.seed_low,
            seed_hi=caster.seed_high,
        )


def expected_ally_sink_mask(case: CaseSpec) -> int:
    prgs = (case.prgcalc1, case.prgcalc2, case.prgcalc3)
    radius = prgs[max(1, min(3, case.charge)) - 1]
    if radius == 0:
        radius = case.aurarange
    flt = case.aurafilter if case.aurafilter != 0 else 0x583
    if radius <= 0 or (flt & 0x8000) != 0:
        return 0
    mask = 0
    for idx, spec in enumerate(case.targets):
        if spec.enemy != 0 or spec.mode in (0, 0xC):
            continue
        if (flt & 0x80) and (spec.flags & 0x4) == 0:
            continue
        if (flt & 0x400) and (spec.flags & 0x8) == 0:
            continue
        if (flt & 0x100) and spec.in_town:
            continue
        if (flt & 0x200) and not spec.line:
            continue
        if spec.dx * spec.dx + spec.dy * spec.dy > radius * radius:
            continue
        mask |= 1 << idx
    return mask


def expected_for(case: CaseSpec) -> CaseResult:
    # Radius: prgcalc[charge - 1], fallback aurarange (FUN_005d3e80 0x5d3ef3..0x5d3f0e).
    prgs = (case.prgcalc1, case.prgcalc2, case.prgcalc3)
    radius = prgs[max(1, min(3, case.charge)) - 1]
    if radius == 0:
        radius = case.aurarange

    # Single elemental roll on caster->seed BEFORE FUN_0056b7e0 (FUN_0056e0c0).
    lo, hi = case.seed_lo, case.seed_hi
    rolled = case.elem_lo
    if case.elem_hi > case.elem_lo:
        lo, hi = d2_lcg(lo, hi)
        span = case.elem_hi - case.elem_lo
        rolled = case.elem_lo + (lo % span)
    clen = case.elem_len if case.etype == ETYPE_COLD else 0

    flt = case.aurafilter if case.aurafilter != 0 else 0x583
    hit_mask = 0
    if radius > 0:
        for idx, spec in enumerate(case.targets):
            if spec.mode in (0, 0xC):
                continue
            if (flt & 0x80) and (spec.flags & 0x4) == 0:
                continue
            if (flt & 0x400) and (spec.flags & 0x8) == 0:
                continue
            if (flt & 0x100) and spec.in_town:
                continue
            if (flt & 0x8000) and not spec.enemy:
                continue
            if (flt & 0x200) and not spec.line:
                continue
            if spec.dx * spec.dx + spec.dy * spec.dy > radius * radius:
                continue
            if not spec.enemy:  # FUN_0057c6c0 0x57c6d5 hostility gate
                continue
            hit_mask |= 1 << idx

    return CaseResult(
        hit_mask=hit_mask,
        elem_dmg=rolled if hit_mask else 0,
        cold_len=clen if hit_mask else 0,
        seed_lo=lo,
        seed_hi=hi,
    )


def format_inc(rows: list[tuple[CaseSpec, CaseResult]]) -> str:
    lines = [
        "// Generated by tools/emu/release_area_hit.py --inc — do not edit by hand.",
        "// Fields: name, aurafilter, charge, prgcalc1, prgcalc2, prgcalc3, aurarange,",
        "//   etype (1=fire, 4=cold), elem_lo, elem_hi, elem_len, seed_lo, seed_hi, target_count,",
        "//   targets[4] = {dx, dy, mode, flags, enemy, line, in_town},",
        "//   want_hit_mask, want_elem_dmg, want_cold_len, want_seed_lo, want_seed_hi.",
    ]
    for case, res in rows:
        padded = list(case.targets) + [TargetSpec(0, 0, 0, 0, 0, 0, 0)] * (4 - len(case.targets))
        t_str = ", ".join(
            f"{{{t.dx}, {t.dy}, {t.mode}, {t.flags}, {t.enemy}, {t.line}, {t.in_town}}}"
            for t in padded
        )
        lines.append(
            f'{{"{case.name}", {case.aurafilter}u, {case.charge}, '
            f"{case.prgcalc1}, {case.prgcalc2}, {case.prgcalc3}, {case.aurarange}, "
            f"{case.etype}, {case.elem_lo}, {case.elem_hi}, {case.elem_len}, "
            f"{case.seed_lo}u, {case.seed_hi}u, {len(case.targets)}, {{{t_str}}}, "
            f"{res.hit_mask}u, {res.elem_dmg}, {res.cold_len}, {res.seed_lo}u, {res.seed_hi}u}},"
        )
    return "\n".join(lines) + "\n"


def run_all(
    harness: ReleaseAreaHitHarness | None = None,
    mutation: str | None = None,
) -> list[tuple[CaseSpec, CaseResult]]:
    if harness is None:
        harness = ReleaseAreaHitHarness(mutation=mutation)
    else:
        harness.mutation = mutation
    rows: list[tuple[CaseSpec, CaseResult]] = []
    for case in CASES:
        got = harness.run(case)
        want = expected_for(case)
        if got != want:
            raise OracleMismatch(f"{case.name}: got {got}, want {want}")
        rows.append((case, got))
    return rows


def main() -> int:
    harness = ReleaseAreaHitHarness()
    if "--inc" in sys.argv:
        sys.stdout.write(format_inc(run_all(harness)))
        return 0
    rows = run_all(harness)
    print(f"PASS {len(rows)}/{len(CASES)}")
    if "--mutation-check" in sys.argv:
        mutations = (
            "reroll_per_target",
            "ignore_clear_line",
            "clamp_radius_zero_to_one",
            "no_aurarange_fallback",
            "skip_hostile_check",
        )
        for mut in mutations:
            try:
                run_all(harness, mutation=mut)
            except OracleMismatch:
                continue
            raise AssertionError(f"mutation {mut!r} was not caught!")
        print(f"MUTATION PASS {len(mutations)}/{len(mutations)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
