# SPDX-License-Identifier: GPL-3.0-or-later
"""Blade Shield periodic strike (FUN_005d7e10 -> FUN_005d7ce0 -> FUN_005d7c40)
against Game.exe 1.14d.

    uv run python blade_shield.py                  # run cases and print summary
    uv run python blade_shield.py --mutation-check # verify assertions fail on mutations
    uv run python blade_shield.py --inc > ../../tests/blade_shield_cases.inc

Native Game.exe functions run unhooked:
- FUN_005d7e10: Blade Shield srvdofunc 54 (town gate before FUN_005d7ce0)
- FUN_005d7ce0: Blade Shield pulse (FUN_005d3da0 / aurarangecalc, single
  FUN_0056e170 + FUN_0056e0c0 roll on caster->seed, HitClass, ResultFlags,
  HitFlags, SrcDam, ToHit, FUN_0056b7e0 area walk)
- FUN_005d3da0: prgcalc1 radius lookup (0 falls back to aurarangecalc)
- FUN_0056e170: single physical damage roll on caster->seed via FUN_0045c3e0
- FUN_0056e0c0: elemental damage roll (0 for Blade Shield)
- FUN_0045c3e0: 64-bit LCG ranged roll on unit->seed (+0x20/+0x24)
- FUN_0056c8e0: writes elemental damage into the 0x70-byte record
- FUN_0056b7e0: area walk, 0 -> 0x583 default filter, radius <= 0 stop,
  integer-subtile distance check (FUN_006492a0)
- FUN_0056b770: room bounding-box intersection
- FUN_006492a0: integer-subtile squared distance
- FUN_0056b3e0: aurafilter predicate (Blade Shield's 0x8383: kEnemies,
  kClearLine LOS mask 4, kNotInTown, kUnitFlag4, living mode)
- FUN_005d7c40: per-target callback (rep movsd copy of pre-rolled record,
  FUN_0056e6f0 to-hit, HitFlags, SrcDam FUN_0057b7d0, FUN_0057dbf0, FUN_0057d4f0)
- FUN_0056e6f0: skips FUN_0057ec10 when ResultFlags & 1, else ORs ResultFlags on hit
- FUN_00681ef0: memset on the stack damage record

Hooked (external world inputs and terminal sinks only):
- 0x6439f0 (skill node lookup), 0x620bb0 (unit_room), 0x61ab00 (room_in_town)
- 0x619790 (near_rooms), 0x619730 (room_rect)
- 0x646ca0 (prgcalc1 / aurarangecalc), 0x6449f0 (ToHit %)
- 0x647bc0 / 0x647d00 (phys min/max), 0x644f20 / 0x644d50 / 0x644e40 (elem = 0)
- 0x45adf0 / 0x45ae20 (unit X/Y), 0x6488c0 / 0x648900 (path X/Y)
- 0x63e990 / 0x63e9f0 / 0x63edc0 / 0x451f80 / 0x554010 / 0x554de0 / 0x554200 / 0x64e260
- 0x57ec10 (to-hit result), 0x57b7d0 (SrcDam weapon add), 0x57dbf0 (hit sink), 0x57d4f0
"""
# gaps-runs: 0x5d7e10 0x5d7ce0 0x5d7c40
# gaps-runs: 0x45c3e0 0x56b3e0 0x56b770 0x56b7e0 0x56c8e0 0x56e0c0 0x56e170 0x56e6f0 0x5d3da0 0x6492a0
import sys
from dataclasses import dataclass

import emu

BLADE_SHIELD_DO = 0x5D7E10
SKILL_ID = 277
SKILL_STRIDE = 0x23C
BLADE_SHIELD_STATE = 158
BLADE_SHIELD_FILTER = 33667  # 0x8383
BLADE_SHIELD_RESULT_FLAGS = 32  # 0x20
BLADE_SHIELD_HIT_CLASS = 3
BLADE_SHIELD_SRCDAM = 32
CALC_PRGCALC1 = 1
CALC_AURARANGE = 2


@dataclass(frozen=True)
class TargetSpec:
    x: int
    y: int
    mode: int = 1       # 1 living, 0 dying, 0xC corpse
    ally: int = 0
    line: int = 1       # 1 clear line, 0 wall blocked
    flag4: int = 1
    flag8: int = 1
    in_town: int = 0


@dataclass(frozen=True)
class CaseSpec:
    name: str
    radius: int
    targets: tuple[TargetSpec, ...]
    prgcalc1: int = 0
    caster_x: int = 100
    caster_y: int = 100
    aurafilter: int = BLADE_SHIELD_FILTER
    result_flags: int = BLADE_SHIELD_RESULT_FLAGS
    hit_class: int = BLADE_SHIELD_HIT_CLASS
    srcdam: int = BLADE_SHIELD_SRCDAM
    caster_in_town: int = 0
    phys_lo: int = 1 << 8
    phys_hi: int = 30 << 8
    to_hit_ok: int = 1
    seed_lo: int = 0x12345678
    seed_hi: int = 666


@dataclass(frozen=True)
class HitRecord:
    target: int
    flags: int
    phys_fine: int
    hit_class: int
    srcdam: int


@dataclass(frozen=True)
class CaseResult:
    ret: int
    seed_lo_after: int
    seed_hi_after: int
    to_hit_calls: int
    hits: tuple[HitRecord, ...]


CASES = (
    CaseSpec(
        name="single_enemy_in_range",
        radius=6,
        targets=(TargetSpec(103, 100),),
        seed_lo=0x11111111,
    ),
    CaseSpec(
        name="two_enemies_share_single_skill_roll",
        radius=6,
        targets=(TargetSpec(103, 100), TargetSpec(100, 104)),
        seed_lo=0x22222222,
    ),
    CaseSpec(
        name="no_targets_still_rolls_seed",
        radius=6,
        targets=(TargetSpec(107, 100),),
        seed_lo=0x33333333,
    ),
    CaseSpec(
        name="exact_radius_boundary_and_outside",
        radius=6,
        targets=(
            TargetSpec(106, 100),  # 36 <= 36 -> hit
            TargetSpec(105, 104),  # 25 + 16 = 41 > 36 -> miss
            TargetSpec(104, 104),  # 16 + 16 = 32 <= 36 -> hit
        ),
        seed_lo=0x44444445,
    ),
    CaseSpec(
        name="wall_blocks_clear_line_0x200",
        radius=6,
        targets=(TargetSpec(100, 103, line=1), TargetSpec(104, 100, line=0)),
        seed_lo=0x55555555,
    ),
    CaseSpec(
        name="ally_skipped_by_enemies_0x8000",
        radius=6,
        targets=(TargetSpec(103, 100, ally=0), TargetSpec(104, 100, ally=1)),
        seed_lo=0x66666666,
    ),
    CaseSpec(
        name="untargetable_and_dead_skipped",
        radius=6,
        targets=(
            TargetSpec(103, 100),
            TargetSpec(104, 100, flag4=0, flag8=0),
            TargetSpec(105, 100, mode=0xC),
        ),
        seed_lo=0x77777777,
    ),
    CaseSpec(
        name="zero_aurafilter_defaults_0x583",
        radius=6,
        aurafilter=0,
        targets=(
            TargetSpec(104, 100, line=0, ally=0),  # 0x583 has no kClearLine -> hit
            TargetSpec(100, 104, line=1, flag4=0, flag8=0),  # 0x583 has kUnitFlag4/8 -> skipped
        ),
        seed_lo=0x88888888,
    ),
    CaseSpec(
        name="caster_in_town_skips_roll_and_hits",
        radius=6,
        caster_in_town=1,
        targets=(TargetSpec(101, 100),),
        seed_lo=0x99999999,
    ),
    CaseSpec(
        name="zero_radius_rolls_seed_hits_nothing",
        radius=0,
        targets=(TargetSpec(100, 100),),
        seed_lo=0xAAAAAAAA,
    ),
    CaseSpec(
        name="negative_radius_rolls_seed_hits_nothing",
        radius=-2,
        targets=(TargetSpec(100, 100),),
        seed_lo=0xBBBBBBBB,
    ),
    CaseSpec(
        name="prgcalc1_overrides_aurarange",
        radius=2,
        prgcalc1=5,
        targets=(TargetSpec(104, 100), TargetSpec(106, 100)),
        seed_lo=0xCCCCCCCD,
    ),
    CaseSpec(
        name="sure_hit_result_flag_skips_to_hit",
        radius=6,
        result_flags=33,  # 0x21 (hit | 0x20)
        to_hit_ok=0,
        targets=(TargetSpec(103, 100),),
        seed_lo=0xDDDDDDDD,
    ),
    CaseSpec(
        name="missed_to_hit_skips_damage",
        radius=6,
        to_hit_ok=0,
        targets=(TargetSpec(103, 100),),
        seed_lo=0xEEEEEEEE,
    ),
)


class Harness:
    def __init__(self, exe=None):
        e = self.e = emu.Emu(exe=exe)
        self.tables = e.alloc(0x1000)
        self.skills = e.alloc(SKILL_STRIDE * (SKILL_ID + 1))
        self.skill_row = self.skills + SKILL_STRIDE * SKILL_ID
        e.w32(0x744304, self.tables)
        tables_v = e.view("data_tables", self.tables)
        tables_v.state_count = 256
        tables_v.skills = self.skills
        tables_v.skill_count = SKILL_ID + 1

        self.game = e.alloc(0x200)
        self.caster = e.alloc(0x100)
        self.room_out = e.alloc(0x100)
        self.room_town = e.alloc(0x100)
        self.near_list = e.alloc(0x10)
        self.rect = e.alloc(0x10)
        for idx, val in enumerate((0, 0, 0x7FFF, 0x7FFF)):
            e.w32(self.rect + 4 * idx, val)
        self.monstats_row = e.alloc(0x1A8)

        self.case = None
        self.unit_info = {}
        self.path_coords = {}
        self.to_hit_calls = 0
        self.last_srcdam = 0
        self.hits = []

        self._install_hooks()

    def _install_hooks(self):
        e = self.e

        def ecx():
            return e.mu.reg_read(emu.UC_X86_REG_ECX)

        def eval_calc(emu_ref):
            calc_id = emu_ref.arg(1)
            if calc_id == CALC_PRGCALC1:
                return self.case.prgcalc1 & 0xFFFFFFFF
            if calc_id == CALC_AURARANGE:
                return self.case.radius & 0xFFFFFFFF
            return 0

        def unit_room(emu_ref):
            unit = emu_ref.arg(0)
            if unit == self.caster:
                return self.room_town if self.case.caster_in_town else self.room_out
            info = self.unit_info.get(unit)
            if info is not None and info[1].in_town:
                return self.room_town
            return self.room_out

        def room_in_town(emu_ref):
            return 1 if emu_ref.arg(0) == self.room_town else 0

        def near_rooms(emu_ref):
            emu_ref.w32(emu_ref.arg(1), self.near_list)
            emu_ref.w32(emu_ref.arg(2), 2)
            return 1

        def unit_x(_emu):
            unit = ecx()
            if unit == self.caster:
                return self.case.caster_x
            return self.unit_info[unit][1].x

        def unit_y(_emu):
            unit = ecx()
            if unit == self.caster:
                return self.case.caster_y
            return self.unit_info[unit][1].y

        def side(same):
            def answer(emu_ref):
                target = emu_ref.arg(0)
                ally = self.unit_info[target][1].ally
                return ally if same else 1 - ally
            return answer

        def line_blocked(emu_ref):
            dst_ptr, mask = emu_ref.arg(2), emu_ref.arg(3)
            if mask != 4:
                raise AssertionError(f"unexpected LOS mask {mask}")
            tx, ty = emu_ref.r32(dst_ptr), emu_ref.r32(dst_ptr + 4)
            for _, spec in self.unit_info.values():
                if spec.x == tx and spec.y == ty:
                    return 0 if spec.line else 1
            return 0

        def roll_to_hit(_emu):
            self.to_hit_calls += 1
            return 5 if self.case.to_hit_ok else 0  # 1 | 4 on hit

        def add_weapon_srcdam(emu_ref):
            self.last_srcdam = emu_ref.arg(3) & 0xFF
            return 0

        def build_hit(emu_ref):
            target = emu_ref.arg(0)
            dmg = emu_ref.arg(1)
            idx = self.unit_info[target][0]
            self.hits.append(HitRecord(
                target=idx,
                flags=emu_ref.r32(dmg + 0x04) & 0xFFFF,
                phys_fine=emu_ref.r32(dmg + 0x08),
                hit_class=emu_ref.r32(dmg + 0x60),
                srcdam=self.last_srcdam,
            ))
            self.last_srcdam = 0
            return 0

        hooks = (
            (0x6439F0, lambda _e: 1, 0),
            (0x620BB0, unit_room, 1),
            (0x61AB00, room_in_town, 1),
            (0x619790, near_rooms, 3),
            (0x619730, lambda _e: self.rect, 2),
            (0x646CA0, eval_calc, 4),
            (0x6449F0, lambda _e: 0, 3),
            (0x647BC0, lambda _e: self.case.phys_lo & 0xFFFFFFFF, 4),
            (0x647D00, lambda _e: self.case.phys_hi & 0xFFFFFFFF, 4),
            (0x644F20, lambda _e: 0, 4),
            (0x644D50, lambda _e: 0, 4),
            (0x644E40, lambda _e: 0, 4),
            (0x45ADF0, unit_x, 0),
            (0x45AE20, unit_y, 0),
            (0x6488C0, lambda em: self.path_coords[em.arg(0)][0], 1),
            (0x648900, lambda em: self.path_coords[em.arg(0)][1], 1),
            (0x63E990, lambda _e: 0, 1),
            (0x63E9F0, lambda _e: 0, 2),
            (0x63EDC0, lambda _e: 0, 1),
            (0x451F80, lambda _e: self.monstats_row, 0),
            (0x554010, lambda _e: self.game, 0),
            (0x554DE0, side(True), 1),
            (0x554200, side(False), 1),
            (0x64E260, line_blocked, 4),
            (0x57EC10, roll_to_hit, 3),
            (0x57B7D0, add_weapon_srcdam, 4),
            (0x57DBF0, build_hit, 3),
            (0x57D4F0, lambda _e: 1, 2),
        )
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def run(self, case: CaseSpec) -> CaseResult:
        e = self.e
        self.case = case
        self.unit_info = {}
        self.path_coords = {}
        self.to_hit_calls = 0
        self.last_srcdam = 0
        self.hits = []

        e.mu.mem_write(self.skill_row, bytes(SKILL_STRIDE))
        e.w32(self.skill_row + 0x38, CALC_PRGCALC1)
        e.w32(self.skill_row + 0x50, case.aurafilter)
        e.w32(self.skill_row + 0x64, CALC_AURARANGE)
        e.mu.mem_write(self.skill_row + 0x80, BLADE_SHIELD_STATE.to_bytes(2, "little"))
        e.mu.mem_write(self.skill_row + 0x12E, case.result_flags.to_bytes(2, "little"))
        e.w32(self.skill_row + 0x134, case.hit_class)
        e.mu.mem_write(self.skill_row + 0x1A5, bytes([case.srcdam]))

        caster_v = e.view("unit", self.caster)
        caster_v.type = 0
        caster_v.seed_low = case.seed_lo
        caster_v.seed_high = case.seed_hi

        head_out = 0
        head_town = 0
        for idx in range(len(case.targets) - 1, -1, -1):
            spec = case.targets[idx]
            unit = e.alloc(0x100)
            path = e.alloc(0x40)
            uv = e.view("unit", unit)
            uv.type = 1
            uv.mode = spec.mode
            uv.path = path
            uv.flags = (spec.flag4 << 2) | (spec.flag8 << 3)
            self.path_coords[path] = (spec.x, spec.y)
            self.unit_info[unit] = (idx, spec)
            if spec.in_town:
                e.w32(unit + 0xE8, head_town)
                head_town = unit
            else:
                e.w32(unit + 0xE8, head_out)
                head_out = unit

        e.w32(self.room_out + 0x74, head_out)
        e.w32(self.room_town + 0x74, head_town)
        e.w32(self.near_list + 0, self.room_out)
        e.w32(self.near_list + 4, self.room_town)

        ret = e.call(BLADE_SHIELD_DO, SKILL_ID, 1, ecx=self.game, edx=self.caster)
        return CaseResult(
            ret=ret,
            seed_lo_after=caster_v.seed_low,
            seed_hi_after=caster_v.seed_high,
            to_hit_calls=self.to_hit_calls,
            hits=tuple(self.hits),
        )


def lcg_step(seed_lo: int, seed_hi: int, bound: int) -> tuple[int, int, int]:
    if bound <= 0:
        return 0, seed_lo, seed_hi
    prod = seed_lo * 0x6AC690C5 + seed_hi
    new_lo = prod & 0xFFFFFFFF
    new_hi = (prod >> 32) & 0xFFFFFFFF
    val = (new_lo & (bound - 1)) if (bound & (bound - 1)) == 0 else (new_lo % bound)
    return val, new_lo, new_hi


def model(case: CaseSpec) -> CaseResult:
    if case.caster_in_town:
        return CaseResult(1, case.seed_lo, case.seed_hi, 0, ())
    radius = case.prgcalc1 if case.prgcalc1 != 0 else case.radius
    delta, slo, shi = lcg_step(case.seed_lo, case.seed_hi, case.phys_hi - case.phys_lo)
    phys = case.phys_lo + delta
    if radius <= 0:
        return CaseResult(1, slo, shi, 0, ())
    flt = case.aurafilter if case.aurafilter != 0 else 0x583
    hits = []
    to_hit_calls = 0
    for idx, spec in enumerate(case.targets):
        dx = spec.x - case.caster_x
        dy = spec.y - case.caster_y
        if dx * dx + dy * dy > radius * radius:
            continue
        if spec.mode in (0, 0xC):
            continue
        if (flt & 0x80) and not spec.flag4:
            continue
        if (flt & 0x400) and not spec.flag8:
            continue
        if (flt & 0x100) and spec.in_town:
            continue
        if (flt & 0x8000) and spec.ally:
            continue
        if (flt & 0x200) and not spec.line:
            continue
        if case.result_flags & 1:
            flags = case.result_flags
        else:
            to_hit_calls += 1
            if not case.to_hit_ok:
                continue
            flags = 5 | case.result_flags
        hits.append(HitRecord(idx, flags, phys, case.hit_class, case.srcdam))
    return CaseResult(1, slo, shi, to_hit_calls, tuple(hits))


def check_all(results: dict[str, CaseResult], *, mutator=None):
    for case in CASES:
        got = results[case.name]
        want = mutator(case, model(case)) if mutator else model(case)
        if got != want:
            raise AssertionError(f"{case.name}:\n  got  {got}\n  want {want}")


def mutation_check(results: dict[str, CaseResult]):
    mutations = (
        (
            "ignore_clear_line_wall",
            lambda c, w: CaseResult(
                w.ret, w.seed_lo_after, w.seed_hi_after, w.to_hit_calls + 1,
                w.hits + (HitRecord(1, 5 | c.result_flags, w.hits[0].phys_fine, c.hit_class, c.srcdam),),
            ) if c.name == "wall_blocks_clear_line_0x200" else w,
        ),
        (
            "hit_ally_without_enemies_filter",
            lambda c, w: CaseResult(
                w.ret, w.seed_lo_after, w.seed_hi_after, w.to_hit_calls + 1,
                w.hits + (HitRecord(1, 5 | c.result_flags, w.hits[0].phys_fine, c.hit_class, c.srcdam),),
            ) if c.name == "ally_skipped_by_enemies_0x8000" else w,
        ),
        (
            "clamp_zero_radius_to_1",
            lambda c, w: CaseResult(
                w.ret, w.seed_lo_after, w.seed_hi_after, 1,
                (HitRecord(0, 5 | c.result_flags, c.phys_lo, c.hit_class, c.srcdam),),
            ) if c.name == "zero_radius_rolls_seed_hits_nothing" else w,
        ),
        (
            "roll_seed_in_town",
            lambda c, w: CaseResult(w.ret, w.seed_lo_after ^ 1, w.seed_hi_after, 0, ())
            if c.name == "caster_in_town_skips_roll_and_hits" else w,
        ),
        (
            "skip_seed_roll_when_no_targets",
            lambda c, w: CaseResult(w.ret, c.seed_lo, c.seed_hi, 0, ())
            if c.name == "no_targets_still_rolls_seed" else w,
        ),
    )
    for label, mutator in mutations:
        try:
            check_all(results, mutator=mutator)
        except AssertionError:
            continue
        raise SystemExit(f"MUTATION SURVIVED: {label}")
    print(f"MUTATION PASS {len(mutations)}/{len(mutations)}")


def emit_inc(results: dict[str, CaseResult]):
    print("// Stock game.exe 1.14d, FUN_005d7e10 / FUN_005d7ce0 / FUN_005d7c40; generated by tools/emu/blade_shield.py --inc.")
    print("// name, radius, prgcalc1, aurafilter, result_flags, hit_class, caster_in_town,")
    print("// phys_lo, phys_hi, seed_lo, seed_hi, target_count, { {dx, dy, mode, ally, line, targetable} x 3 },")
    print("// want_seed_lo, want_seed_hi, want_hit_mask, want_phys_fine, want_hit_class")
    for case in CASES:
        if not case.to_hit_ok and not (case.result_flags & 1):
            continue
        res = results[case.name]
        hit_mask = 0
        for h in res.hits:
            hit_mask |= 1 << h.target
        phys_fine = res.hits[0].phys_fine if res.hits else 0
        hit_class = res.hits[0].hit_class if res.hits else 0
        t_entries = []
        for idx in range(3):
            if idx < len(case.targets):
                t = case.targets[idx]
                t_entries.append(
                    f"{{ {t.x - case.caster_x}, {t.y - case.caster_y}, {t.mode}, {t.ally}, {t.line}, "
                    f"{1 if (t.flag4 and t.flag8) else 0} }}"
                )
            else:
                t_entries.append("{ 0, 0, 1, 0, 1, 1 }")
        t_str = ", ".join(t_entries)
        print(
            f'    {{ "{case.name}", {case.radius}, {case.prgcalc1}, {case.aurafilter}u, {case.result_flags}, '
            f"{case.hit_class}, {case.caster_in_town}, {case.phys_lo}, {case.phys_hi}, "
            f"{case.seed_lo}u, {case.seed_hi}u, {len(case.targets)}, {{ {t_str} }}, "
            f"{res.seed_lo_after}u, {res.seed_hi_after}u, {hit_mask}u, {phys_fine}, {hit_class} }},"
        )


def main():
    harness = Harness()
    results = {case.name: harness.run(case) for case in CASES}
    check_all(results)
    if "--inc" in sys.argv:
        emit_inc(results)
        return
    print(f"PASS {len(CASES)}/{len(CASES)}")
    if "--mutation-check" in sys.argv:
        mutation_check(results)


if __name__ == "__main__":
    main()
