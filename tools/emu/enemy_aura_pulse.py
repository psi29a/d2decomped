# SPDX-License-Identifier: GPL-3.0-or-later
"""Enemy aura pulse (Holy Freeze srvdofunc 81: FUN_005d0920 -> FUN_005d07c0, and
Holy Fire / Holy Shock / Sanctuary srvdofunc 66: FUN_005cf3a0 -> FUN_005cf2a0)
against Game.exe 1.14d.

    uv run python enemy_aura_pulse.py                  # run cases and print summary
    uv run python enemy_aura_pulse.py --mutation-check # verify assertions fail on mutations
    uv run python enemy_aura_pulse.py --inc > ../../tests/enemy_aura_pulse_cases.inc.tmp && \
        mv ../../tests/enemy_aura_pulse_cases.inc.tmp ../../tests/enemy_aura_pulse_cases.inc

Native Game.exe functions run unhooked:
- FUN_005d0920: Holy Freeze srvdofunc 81 (in-town skip at 0x5d0a80 before
  FUN_0056e0c0 seed roll, single element roll, FUN_0056b7e0 walk -> FUN_005d07c0)
- FUN_005d07c0: Holy Freeze callback (gates on signed MonStats.coldeffect[diff]
  < 0 at 0x5d0811..0x5d081d before damage and shatter roll; rolls target->seed
  % 100 < 20 for state 0x6b shatter at 0x5d08c8..0x5d090f)
- FUN_005cf3a0: Enemy aura srvdofunc 66 (in-town skip at 0x5cf4fa before
  FUN_0056e0c0 seed roll, single element roll, FUN_0056b7e0 walk -> FUN_005cf2a0)
- FUN_005cf2a0: Enemy aura callback (copies single 0x70-byte damage record per
  target, no coldeffect check and no shatter roll)
- FUN_0056e0c0: rolls skill elemental damage on caster->seed
- FUN_0056b7e0 / FUN_0056b770 / FUN_006492a0 / FUN_0056b3e0: area walk, radius
  <= 0 stop, 0 -> 0x583 default filter, integer-subtile distance, aurafilter
- FUN_0057c6c0 (hostility entry 0x57c6c0..0x57c6f5): clears kHit on allies
- FUN_00681ef0: memset

Hooked (external world inputs, stat accessors, and terminal damage/state sinks):
- 0x644b10 (mana cost = 0), 0x625480 (mana = 1000), 0x56cd50 (next frame)
- 0x44be50 (unit type = 0), 0x56b740 (caster aura state), 0x5cedc0 (target state)
- 0x646ca0 (aurarangecalc), 0x644f20 / 0x644d50 / 0x644e40 (elem len/min/max)
- 0x620bb0 / 0x61ab00 / 0x619790 / 0x619730 (rooms & town checks)
- 0x45adf0 / 0x45ae20 / 0x6488c0 / 0x648900 (unit & path coordinates)
- 0x63e990 / 0x63e9f0 / 0x63edc0 / 0x451f80 / 0x554010 / 0x554de0 / 0x554200 / 0x64e260
- 0x57c6c0 / 0x57cee0 (damage delivery sink) and 0x639db0 (state 0x6b shatter)
"""
# gaps-runs: 0056b3e0 0056b770 0056b7e0 0056e0c0 005cf2a0 005cf3a0 005d07c0 005d0920 0057c6c0 006492a0
import sys
from dataclasses import dataclass

import emu

HOLY_FREEZE_DO = 0x5D0920
ENEMY_AURA_DO = 0x5CF3A0
HOSTILITY_DAMAGE = 0x57C6C0
SKILL_ID = 114
SKILL_STRIDE = 0x23C
MONSTATS_STRIDE = 0x1A8
AURA_STATE = 105
TARGET_STATE = 106
SHATTER_STATE = 0x6B
HOLY_FREEZE_FILTER = 0x4A283
HOLY_FIRE_FILTER = 0xA783
ETYPE_FIRE = 1
ETYPE_COLD = 4
ORIGIN_X = 100
ORIGIN_Y = 100
BASE_FRAME = 1000


class OracleMismatch(Exception):
    """Raised when emulated Game.exe output diverges from the expected model."""


@dataclass(frozen=True)
class TargetSpec:
    dx: int
    dy: int
    cold_eff: tuple[int, int, int] = (-50, -33, -25)  # Normal, NM, Hell signed i8
    enemy: int = 1
    prime_evil: int = 0
    line: int = 1
    in_town: int = 0
    seed_lo: int = 77
    seed_hi: int = 666


@dataclass(frozen=True)
class CaseSpec:
    name: str
    holy_freeze: int   # 1 -> FUN_005d0920, 0 -> FUN_005cf3a0
    difficulty: int    # 0 Normal, 1 NM, 2 Hell
    radius: int
    aurafilter: int
    caster_in_town: int
    etype: int         # 1 fire, 4 cold
    elem_lo: int       # 256ths
    elem_hi: int       # 256ths
    elem_len: int
    seed_lo: int
    seed_hi: int
    targets: tuple[TargetSpec, ...]


@dataclass(frozen=True)
class CaseResult:
    hit_mask: int
    shatter_mask: int
    elem_dmg: int
    caster_seed_lo: int
    caster_seed_hi: int
    target_seeds_lo: tuple[int, ...]


def d2_lcg(lo: int, hi: int) -> tuple[int, int]:
    prod = lo * 0x6AC690C5 + hi
    return prod & 0xFFFFFFFF, (prod >> 32) & 0xFFFFFFFF


# Pick target seeds where first roll % 100 < 20 (shatter) vs >= 20 (no shatter):
# lo=1, hi=666 -> (1*0x6ac690c5 + 666) % 100 = 91 >= 20 (no shatter)
# lo=13, hi=666 -> check in runtime; let's pick explicit deterministic seeds:
# (3 * 0x6ac690c5 + 666) & 0xffffffff = 0x4053b4e9 = 1079227625 -> % 100 = 25 (>= 20)
# (2 * 0x6ac690c5 + 666) & 0xffffffff = 0xd58d2424 = 3582796836 -> % 100 = 36 (>= 20)
# (6 * 0x6ac690c5 + 666) & 0xffffffff = 0x80a76738 = 2158454584 -> % 100 = 84 (>= 20)
# (4 * 0x6ac690c5 + 666) & 0xffffffff = 0xab1a45ae = 2870625710 -> % 100 = 10 (< 20 -> SHATTER!)
SEED_SHATTER = 4
SEED_NO_SHATTER = 1


CASES: tuple[CaseSpec, ...] = (
    CaseSpec(
        name="holy_freeze_chillable_hits_and_rolls_shatter",
        holy_freeze=1,
        difficulty=0,
        radius=10,
        aurafilter=HOLY_FREEZE_FILTER,
        caster_in_town=0,
        etype=ETYPE_COLD,
        elem_lo=10 << 8,
        elem_hi=20 << 8,
        elem_len=0,
        seed_lo=0x11111111,
        seed_hi=666,
        targets=(
            TargetSpec(dx=4, dy=0, seed_lo=SEED_SHATTER),
            TargetSpec(dx=0, dy=5, seed_lo=SEED_NO_SHATTER),
        ),
    ),
    CaseSpec(
        name="holy_freeze_coldeffect_zero_skipped",
        holy_freeze=1,
        difficulty=0,
        radius=10,
        aurafilter=HOLY_FREEZE_FILTER,
        caster_in_town=0,
        etype=ETYPE_COLD,
        elem_lo=10 << 8,
        elem_hi=20 << 8,
        elem_len=0,
        seed_lo=0x22222222,
        seed_hi=666,
        targets=(
            TargetSpec(dx=3, dy=0, cold_eff=(0, 0, 0), seed_lo=SEED_SHATTER),
            TargetSpec(dx=4, dy=0, cold_eff=(-50, -33, -25), seed_lo=SEED_SHATTER),
        ),
    ),
    CaseSpec(
        name="holy_freeze_coldeffect_positive_skipped",
        holy_freeze=1,
        difficulty=0,
        radius=10,
        aurafilter=HOLY_FREEZE_FILTER,
        caster_in_town=0,
        etype=ETYPE_COLD,
        elem_lo=10 << 8,
        elem_hi=20 << 8,
        elem_len=0,
        seed_lo=0x33333333,
        seed_hi=666,
        targets=(
            TargetSpec(dx=3, dy=0, cold_eff=(1, 1, 1), seed_lo=SEED_SHATTER),
        ),
    ),
    CaseSpec(
        name="holy_freeze_hell_coldeffect_zero_skipped",
        holy_freeze=1,
        difficulty=2,
        radius=10,
        aurafilter=HOLY_FREEZE_FILTER,
        caster_in_town=0,
        etype=ETYPE_COLD,
        elem_lo=10 << 8,
        elem_hi=20 << 8,
        elem_len=0,
        seed_lo=0x44444444,
        seed_hi=666,
        targets=(
            TargetSpec(dx=3, dy=0, cold_eff=(-50, -33, 0), seed_lo=SEED_SHATTER),
            TargetSpec(dx=4, dy=0, cold_eff=(-50, -33, -25), seed_lo=SEED_NO_SHATTER),
        ),
    ),
    CaseSpec(
        name="holy_freeze_caster_in_town_no_seed_roll",
        holy_freeze=1,
        difficulty=0,
        radius=10,
        aurafilter=HOLY_FREEZE_FILTER,
        caster_in_town=1,
        etype=ETYPE_COLD,
        elem_lo=10 << 8,
        elem_hi=20 << 8,
        elem_len=0,
        seed_lo=0x55555555,
        seed_hi=666,
        targets=(
            TargetSpec(dx=3, dy=0, in_town=1, seed_lo=SEED_SHATTER),
        ),
    ),
    CaseSpec(
        name="holy_fire_caster_in_town_no_seed_roll",
        holy_freeze=0,
        difficulty=0,
        radius=10,
        aurafilter=HOLY_FIRE_FILTER,
        caster_in_town=1,
        etype=ETYPE_FIRE,
        elem_lo=10 << 8,
        elem_hi=20 << 8,
        elem_len=0,
        seed_lo=0x66666666,
        seed_hi=666,
        targets=(
            TargetSpec(dx=3, dy=0, in_town=1, seed_lo=SEED_SHATTER),
        ),
    ),
    CaseSpec(
        name="holy_fire_coldeffect_zero_still_hit",
        holy_freeze=0,
        difficulty=0,
        radius=10,
        aurafilter=HOLY_FIRE_FILTER,
        caster_in_town=0,
        etype=ETYPE_FIRE,
        elem_lo=10 << 8,
        elem_hi=20 << 8,
        elem_len=0,
        seed_lo=0x77777777,
        seed_hi=666,
        targets=(
            TargetSpec(dx=3, dy=0, cold_eff=(0, 0, 0), seed_lo=SEED_SHATTER),
            TargetSpec(dx=4, dy=0, cold_eff=(-50, -33, -25), seed_lo=SEED_NO_SHATTER),
        ),
    ),
    CaseSpec(
        name="holy_freeze_ally_skipped_by_aurafilter",
        holy_freeze=1,
        difficulty=0,
        radius=10,
        aurafilter=HOLY_FREEZE_FILTER,
        caster_in_town=0,
        etype=ETYPE_COLD,
        elem_lo=10 << 8,
        elem_hi=20 << 8,
        elem_len=0,
        seed_lo=0x88888888,
        seed_hi=666,
        targets=(
            TargetSpec(dx=2, dy=0, enemy=0, seed_lo=SEED_SHATTER),
            TargetSpec(dx=4, dy=0, enemy=1, seed_lo=SEED_NO_SHATTER),
        ),
    ),
    CaseSpec(
        name="holy_fire_ally_skipped_by_aurafilter",
        holy_freeze=0,
        difficulty=0,
        radius=10,
        aurafilter=HOLY_FIRE_FILTER,
        caster_in_town=0,
        etype=ETYPE_FIRE,
        elem_lo=10 << 8,
        elem_hi=20 << 8,
        elem_len=0,
        seed_lo=0x99999999,
        seed_hi=666,
        targets=(
            TargetSpec(dx=2, dy=0, enemy=0, seed_lo=SEED_SHATTER),
            TargetSpec(dx=4, dy=0, enemy=1, seed_lo=SEED_NO_SHATTER),
        ),
    ),
    CaseSpec(
        name="holy_fire_zero_filter_ally_rejected_by_57c6c0",
        holy_freeze=0,
        difficulty=0,
        radius=10,
        aurafilter=0,
        caster_in_town=0,
        etype=ETYPE_FIRE,
        elem_lo=10 << 8,
        elem_hi=20 << 8,
        elem_len=0,
        seed_lo=0xAAAAAAAA,
        seed_hi=666,
        targets=(
            TargetSpec(dx=2, dy=0, enemy=0, seed_lo=SEED_SHATTER),
            TargetSpec(dx=4, dy=0, enemy=1, seed_lo=SEED_NO_SHATTER),
        ),
    ),
    CaseSpec(
        name="holy_freeze_radius_zero_still_rolls_caster_seed",
        holy_freeze=1,
        difficulty=0,
        radius=0,
        aurafilter=HOLY_FREEZE_FILTER,
        caster_in_town=0,
        etype=ETYPE_COLD,
        elem_lo=10 << 8,
        elem_hi=20 << 8,
        elem_len=0,
        seed_lo=0xBBBBBBBB,
        seed_hi=666,
        targets=(
            TargetSpec(dx=0, dy=0, seed_lo=SEED_SHATTER),
        ),
    ),
    CaseSpec(
        name="holy_freeze_prime_evil_and_blocked_los_skipped",
        holy_freeze=1,
        difficulty=0,
        radius=10,
        aurafilter=HOLY_FREEZE_FILTER,
        caster_in_town=0,
        etype=ETYPE_COLD,
        elem_lo=10 << 8,
        elem_hi=20 << 8,
        elem_len=0,
        seed_lo=0xCCCCCCCC,
        seed_hi=666,
        targets=(
            TargetSpec(dx=3, dy=0, prime_evil=1, seed_lo=SEED_SHATTER),
            TargetSpec(dx=4, dy=0, line=0, seed_lo=SEED_SHATTER),
            TargetSpec(dx=0, dy=5, seed_lo=SEED_SHATTER),
        ),
    ),
    CaseSpec(
        name="holy_freeze_zero_filter_ally_no_dmg_rolls_shatter",
        holy_freeze=1,
        difficulty=0,
        radius=10,
        aurafilter=0,
        caster_in_town=0,
        etype=ETYPE_COLD,
        elem_lo=10 << 8,
        elem_hi=20 << 8,
        elem_len=0,
        seed_lo=0xDDDDDDDD,
        seed_hi=666,
        targets=(
            TargetSpec(dx=2, dy=0, enemy=0, seed_lo=SEED_SHATTER),
            TargetSpec(dx=4, dy=0, enemy=1, seed_lo=SEED_NO_SHATTER),
        ),
    ),
)


class EnemyAuraPulseHarness:
    def __init__(self, mutation: str | None = None):
        self.e = emu.Emu()
        self.mutation = mutation
        self.case: CaseSpec | None = None
        self.unit_info: dict[int, tuple[int, TargetSpec]] = {}
        self.unit_rooms: dict[int, int] = {}
        self.path_coords: dict[int, tuple[int, int]] = {}
        self.hits: list[tuple[int, int]] = []  # (idx, elem_dmg)
        self.ally_records: list[tuple[int, int, int, int, int]] = []  # (target_ptr, dmg_flags, flags, idx, elem)
        self.shatter_state: dict[int, int] = {}
        self._alloc_arena()
        self._install_hooks()

    def _alloc_arena(self) -> None:
        e = self.e
        self.dt = e.alloc(0xD00)
        self.skills_tbl = e.alloc((SKILL_ID + 2) * SKILL_STRIDE)
        self.monstats_tbl = e.alloc(8 * MONSTATS_STRIDE)
        self.game = e.alloc(0x200)
        self.caster = e.alloc(0x100)
        self.caster_path = e.alloc(0x40)
        self.wild_room = e.alloc(0x80)
        self.town_room = e.alloc(0x80)
        self.room_list = e.alloc(0x10)
        self.targets = [e.alloc(0x100) for _ in range(3)]
        self.target_paths = [e.alloc(0x40) for _ in range(3)]
        self.hostility_scratch = e.alloc(0x80)

        dt = e.view("data_tables", self.dt)
        dt.state_count = 200
        dt.monstats = self.monstats_tbl
        dt.spawn_class_count = 8
        dt.skills = self.skills_tbl
        dt.skill_count = SKILL_ID + 2
        e.w32(0x744304, self.dt)

        for room_ptr in (self.wild_room, self.town_room):
            rv = e.view("room", room_ptr)
            rv.x = 0
            rv.y = 0
            rv.w = 0x7FFF
            rv.h = 0x7FFF

    def _install_hooks(self) -> None:
        e = self.e

        def unit_room(em):
            return self.unit_rooms.get(em.arg(0), self.wild_room)

        def room_in_town(em):
            if self.mutation == "ignore_town_gate":
                return 0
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
                return ORIGIN_X
            return ORIGIN_X + self.unit_info[u][1].dx

        def unit_y(em):
            u = em.mu.reg_read(emu.UC_X86_REG_ECX)
            if u == self.caster:
                return ORIGIN_Y
            return ORIGIN_Y + self.unit_info[u][1].dy

        def is_prime_evil(em):
            info = self.unit_info.get(em.arg(0))
            return 0 if info is None else info[1].prime_evil

        def is_enemy(em):
            if self.mutation == "ignore_enemy_flag":
                return 1
            info = self.unit_info.get(em.arg(0))
            return 0 if info is None else info[1].enemy

        def line_blocked(em):
            if self.mutation == "ignore_clear_line":
                return 0
            dst_ptr = em.arg(2)
            mask = em.arg(3)
            if mask != 4:
                raise AssertionError(f"unexpected LOS mask {mask}")
            tx, ty = em.r32(dst_ptr), em.r32(dst_ptr + 4)
            for _, spec in self.unit_info.values():
                if ORIGIN_X + spec.dx == tx and ORIGIN_Y + spec.dy == ty:
                    return 0 if spec.line else 1
            return 0

        def eval_calc(em):
            calc_id = em.arg(1)
            if calc_id == 1:
                return self.case.radius & 0xFFFFFFFF
            return 0

        def damage_hook(em):
            target = em.arg(0)
            dmg_ptr = em.arg(2)
            idx, spec = self.unit_info[target]
            dv = em.view("damage", dmg_ptr)
            dmg_flags = dv.dmg_flags
            flags = dv.flags & 0xFFFF
            elem = dv.fire if self.case.etype == ETYPE_FIRE else dv.cold
            if spec.enemy == 0:
                self.ally_records.append((target, dmg_flags, flags, idx, elem))
                return 0
            self.hits.append((idx, elem))
            return 0

        def set_state(em):
            unit = em.arg(0)
            state_id = em.arg(1)
            val = em.arg(2)
            if state_id == SHATTER_STATE and unit in self.unit_info:
                self.shatter_state[self.unit_info[unit][0]] = 1 if val else 0
            return 0

        hooks = (
            (0x644B10, lambda _e: 0, 2),
            (0x625480, lambda _e: 1000, 3),
            (0x56CD50, lambda _e: BASE_FRAME + 50, 3),
            (0x44BE50, lambda _e: 0, 0),
            (0x56B740, lambda _e: 1, 2),
            (0x5CEDC0, lambda _e: 1, 0),
            (0x646CA0, eval_calc, 4),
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
            (0x63EDC0, is_prime_evil, 1),
            (0x451F80, lambda _e: self.monstats_tbl, 0),
            (0x554010, lambda _e: self.game, 0),
            (0x554DE0, lambda _e: 0, 1),
            (0x554200, is_enemy, 1),
            (0x64E260, line_blocked, 4),
            (0x57C6C0, damage_hook, 3),
            (0x57CEE0, lambda _e: 0, 2),
            (0x639DB0, set_state, 3),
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
        self.ally_records = []
        self.shatter_state = {}

        gv = e.view("game", self.game)
        gv.difficulty = 0 if self.mutation == "wrong_difficulty" else case.difficulty
        gv.frame = BASE_FRAME

        sk_addr = self.skills_tbl + SKILL_ID * SKILL_STRIDE
        e.mu.mem_write(sk_addr, b"\x00" * SKILL_STRIDE)
        sk = e.view("skill", sk_addr)
        sk.aurafilter = case.aurafilter
        sk.pool_stat = 0xFFFF
        sk.max_stat = 0xFFFF
        sk.aurastat3 = 0xFFFF
        sk.aurastat4 = 0xFFFF
        sk.aurastat5 = 0xFFFF
        sk.aurastat6 = 0xFFFF
        sk.aurarangecalc = 1
        sk.state = AURA_STATE
        sk.auratargetstate = TARGET_STATE
        sk.passivestat1 = 0xFFFF
        sk.passivestat2 = 0xFFFF
        sk.passivestat3 = 0xFFFF
        sk.passivestat4 = 0xFFFF
        sk.passivestat5 = 0xFFFF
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
        self.path_coords[self.caster_path] = (ORIGIN_X, ORIGIN_Y)
        self.unit_rooms[self.caster] = self.town_room if case.caster_in_town else self.wild_room

        wild_units: list[int] = []
        town_units: list[int] = []
        (town_units if case.caster_in_town else wild_units).append(self.caster)

        for idx, spec in enumerate(case.targets):
            cls_id = idx + 1
            ms_addr = self.monstats_tbl + cls_id * MONSTATS_STRIDE
            e.mu.mem_write(ms_addr, b"\x00" * MONSTATS_STRIDE)
            effs = (-50, -50, -50) if self.mutation == "ignore_coldeffect" else spec.cold_eff
            ms = e.view("monstats_spawn", ms_addr)
            ms.coldeffect_n = effs[0] & 0xFF
            ms.coldeffect_nm = effs[1] & 0xFF
            ms.coldeffect_h = effs[2] & 0xFF

            u_ptr = self.targets[idx]
            p_ptr = self.target_paths[idx]
            e.mu.mem_write(u_ptr, b"\x00" * 0x100)
            u = e.view("unit", u_ptr)
            u.type = 1
            u["class"] = cls_id
            u.id = 100 + idx
            u.mode = 1
            u.seed_low = spec.seed_lo
            u.seed_high = spec.seed_hi
            u.path = p_ptr
            u.flags = 0xC
            self.unit_info[u_ptr] = (idx, spec)
            self.path_coords[p_ptr] = (ORIGIN_X + spec.dx, ORIGIN_Y + spec.dy)
            self.unit_rooms[u_ptr] = self.town_room if spec.in_town else self.wild_room
            (town_units if spec.in_town else wild_units).append(u_ptr)

        for room_ptr, units in ((self.wild_room, wild_units), (self.town_room, town_units)):
            e.view("room", room_ptr).units = units[0] if units else 0
            for i, u_ptr in enumerate(units):
                e.view("unit", u_ptr).room_next = units[i + 1] if i + 1 < len(units) else 0

        entry = HOLY_FREEZE_DO if case.holy_freeze else ENEMY_AURA_DO
        ret = e.call(entry, SKILL_ID, 1, ecx=self.game, edx=self.caster)
        if ret != 1:
            raise AssertionError(f"{case.name}: entry {entry:#x} returned {ret}")

        # Verify native FUN_0057c6c0 hostility gate on any ally passed by a non-kEnemies filter (e.g. 0 -> 0x583).
        ally_sink_mask = 0
        for _target_ptr, dmg_flags, flags, idx, elem in self.ally_records:
            if ally_sink_mask & (1 << idx):
                raise OracleMismatch(f"{case.name}: duplicate ally delivery to target {idx}")
            ally_sink_mask |= 1 << idx
            if not native_hostility_rejects_ally(dmg_flags, flags):
                self.hits.append((idx, elem))

        want_ally_sink_mask = expected_ally_sink_mask(case)
        if ally_sink_mask != want_ally_sink_mask:
            raise OracleMismatch(
                f"{case.name}: ally sink mask {ally_sink_mask:#x} != expected {want_ally_sink_mask:#x}"
            )

        hit_mask = 0
        elem_dmg = 0
        for idx, elem in self.hits:
            if hit_mask & (1 << idx):
                raise OracleMismatch(f"{case.name}: duplicate delivery to target {idx}")
            if hit_mask != 0 and elem != elem_dmg:
                raise OracleMismatch(f"{case.name}: non-shared roll on target {idx}: {elem} vs {elem_dmg}")
            hit_mask |= 1 << idx
            elem_dmg = elem

        shatter_mask = 0
        for idx, val in self.shatter_state.items():
            if val:
                shatter_mask |= 1 << idx

        target_seeds = tuple(e.view("unit", self.targets[i]).seed_low for i in range(len(case.targets)))
        return CaseResult(
            hit_mask=hit_mask,
            shatter_mask=shatter_mask,
            elem_dmg=elem_dmg,
            caster_seed_lo=caster.seed_low,
            caster_seed_hi=caster.seed_high,
            target_seeds_lo=target_seeds,
        )


_HOSTILITY_EMU: tuple[emu.Emu, int, int, int, int] | None = None


def native_hostility_rejects_ally(dmg_flags: int, flags: int) -> bool:
    """Run native Game.exe FUN_0057c6c0 (0x57c6c0..0x57c6f5) with 0x554200=0."""
    global _HOSTILITY_EMU
    if _HOSTILITY_EMU is None:
        he = emu.Emu()
        he.hook(0x554200, lambda _e: 0, 1)
        _HOSTILITY_EMU = (he, he.alloc(0x100), he.alloc(0x100), he.alloc(0x100), he.alloc(0x80))
    he, game, caster, target, scratch = _HOSTILITY_EMU
    he.mu.mem_write(scratch, b"\x00" * 0x70)
    dv = he.view("damage", scratch)
    dv.dmg_flags = dmg_flags
    dv.flags = flags | 1
    he.call(HOSTILITY_DAMAGE, target, 1, scratch, ecx=game, edx=caster)
    return (dv.flags & 1) == 0


def expected_ally_sink_mask(case: CaseSpec) -> int:
    if case.caster_in_town or case.radius <= 0:
        return 0
    flt = case.aurafilter if case.aurafilter != 0 else 0x583
    if flt & 0x8000:
        return 0
    mask = 0
    for idx, spec in enumerate(case.targets):
        if spec.enemy != 0:
            continue
        if (flt & 0x2100) and spec.in_town:
            continue
        if (flt & 0x40000) and spec.prime_evil:
            continue
        if (flt & 0x200) and not spec.line:
            continue
        if spec.dx * spec.dx + spec.dy * spec.dy > case.radius * case.radius:
            continue
        if case.holy_freeze and spec.cold_eff[case.difficulty] >= 0:
            continue
        mask |= 1 << idx
    return mask


def expected_for(case: CaseSpec) -> CaseResult:
    lo, hi = case.seed_lo, case.seed_hi
    target_seeds = [t.seed_lo for t in case.targets]
    if case.caster_in_town:
        return CaseResult(
            hit_mask=0,
            shatter_mask=0,
            elem_dmg=0,
            caster_seed_lo=lo,
            caster_seed_hi=hi,
            target_seeds_lo=tuple(target_seeds),
        )

    # Single element roll on caster->seed BEFORE FUN_0056b7e0.
    rolled = case.elem_lo
    if case.elem_hi > case.elem_lo:
        lo, hi = d2_lcg(lo, hi)
        rolled = case.elem_lo + (lo % (case.elem_hi - case.elem_lo))

    flt = case.aurafilter if case.aurafilter != 0 else 0x583
    hit_mask = 0
    shatter_mask = 0
    if case.radius > 0:
        for idx, spec in enumerate(case.targets):
            if (flt & 0x2100) and spec.in_town:
                continue
            if (flt & 0x8000) and not spec.enemy:
                continue
            if (flt & 0x40000) and spec.prime_evil:
                continue
            if (flt & 0x200) and not spec.line:
                continue
            if spec.dx * spec.dx + spec.dy * spec.dy > case.radius * case.radius:
                continue
            if case.holy_freeze and spec.cold_eff[case.difficulty] >= 0:
                continue
            if spec.enemy:
                hit_mask |= 1 << idx
            if case.holy_freeze:
                t_lo, _ = d2_lcg(spec.seed_lo, spec.seed_hi)
                target_seeds[idx] = t_lo
                if t_lo % 100 < 20:
                    shatter_mask |= 1 << idx

    return CaseResult(
        hit_mask=hit_mask,
        shatter_mask=shatter_mask,
        elem_dmg=rolled if hit_mask else 0,
        caster_seed_lo=lo,
        caster_seed_hi=hi,
        target_seeds_lo=tuple(target_seeds),
    )


def format_inc(rows: list[tuple[CaseSpec, CaseResult]]) -> str:
    lines = [
        "// Generated by tools/emu/enemy_aura_pulse.py --inc — do not edit by hand.",
        "// Fields: name, holy_freeze, difficulty, radius, aurafilter, caster_in_town,",
        "//   etype (1=fire, 4=cold), elem_lo, elem_hi, elem_len, seed_lo, seed_hi, target_count,",
        "//   targets[3] = {dx, dy, ce0, ce1, ce2, enemy, prime_evil, line, in_town, seed_lo, seed_hi},",
        "//   want_hit_mask, want_shatter_mask, want_elem_dmg, want_seed_lo, want_seed_hi, want_tseed[3].",
    ]
    for case, res in rows:
        padded = list(case.targets) + [TargetSpec(0, 0, (0, 0, 0), 0, 0, 0, 0, 0, 0)] * (3 - len(case.targets))
        t_str = ", ".join(
            f"{{{t.dx}, {t.dy}, {{{t.cold_eff[0]}, {t.cold_eff[1]}, {t.cold_eff[2]}}}, "
            f"{t.enemy}, {t.prime_evil}, {t.line}, {t.in_town}, {t.seed_lo}u, {t.seed_hi}u}}"
            for t in padded
        )
        t_seeds = list(res.target_seeds_lo) + [0] * (3 - len(res.target_seeds_lo))
        ts_str = ", ".join(f"{s}u" for s in t_seeds)
        lines.append(
            f'{{"{case.name}", {case.holy_freeze}, {case.difficulty}, {case.radius}, '
            f"{case.aurafilter}u, {case.caster_in_town}, {case.etype}, "
            f"{case.elem_lo}, {case.elem_hi}, {case.elem_len}, {case.seed_lo}u, {case.seed_hi}u, "
            f"{len(case.targets)}, {{{t_str}}}, {res.hit_mask}u, {res.shatter_mask}u, "
            f"{res.elem_dmg}, {res.caster_seed_lo}u, {res.caster_seed_hi}u, {{{ts_str}}}}},"
        )
    return "\n".join(lines) + "\n"


def run_all(
    harness: EnemyAuraPulseHarness | None = None,
    mutation: str | None = None,
) -> list[tuple[CaseSpec, CaseResult]]:
    if harness is None:
        harness = EnemyAuraPulseHarness(mutation=mutation)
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
    harness = EnemyAuraPulseHarness()
    if "--inc" in sys.argv:
        sys.stdout.write(format_inc(run_all(harness)))
        return 0
    rows = run_all(harness)
    print(f"PASS {len(rows)}/{len(CASES)}")
    if "--mutation-check" in sys.argv:
        mutations = (
            "ignore_coldeffect",
            "wrong_difficulty",
            "ignore_town_gate",
            "ignore_enemy_flag",
            "ignore_clear_line",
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
