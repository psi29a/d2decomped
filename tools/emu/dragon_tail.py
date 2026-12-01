# SPDX-License-Identifier: GPL-3.0-or-later
"""Dragon Tail server do (FUN_005d7180, srvdofunc 50) against Game.exe 1.14d.

    uv run python dragon_tail.py                  # run cases and print summary
    uv run python dragon_tail.py --mutation-check # verify assertions fail on mutations
    uv run python dragon_tail.py --inc > ../../tests/dragon_tail_cases.inc

Native Game.exe functions run unhooked:
- FUN_005d7180: Dragon Tail srvdofunc 50 (record copy, charge release, kick
  resolve, caster-dead check, MulDiv fire damage, flags=9, FUN_0056bad0 blast)
- FUN_005541b0: checks whether the caster died during kick resolution
- FUN_00483360: MulDiv(record->physical, calc1 + passive_fire_mastery, 100)
- FUN_0056bad0: defaults aurafilter 0 to 0x8583 and runs FUN_0056b7e0 with 0x56ba90
- FUN_0056b7e0: area room/unit walk, radius <= 0 stop, FUN_0056b770 room check,
  integer-subtile distance check (FUN_006492a0) centered on kicked target
- FUN_0056b770: room bounding-box intersection
- FUN_006492a0: integer-subtile squared distance
- FUN_0056b3e0: 0x8583 aurafilter (mode, unit flags, ally/enemy, town)
- FUN_0056ba90: copies the 0x70-byte blast damage record per target
- FUN_00681ef0: memset on the stack blast record

Hooked (external world inputs and terminal sinks only):
- 0x553540 (skill target lookup), 0x57d690 (pre-built hit record lookup)
- 0x5d5220 (charge release), 0x57d4f0 (kick resolve, optionally killing caster)
- 0x646ca0 (calc1 / aurarangecalc), 0x625480 (stat 0x149 passive_fire_mastery)
- 0x620bb0 (unit_room), 0x61ab00 (room_in_town), 0x619790 (near_rooms), 0x619730 (room_rect)
- 0x45adf0 / 0x45ae20 (unit X/Y), 0x6488c0 / 0x648900 (path X/Y)
- 0x63e990 / 0x63e9f0 / 0x63edc0 / 0x451f80 / 0x554010 / 0x554de0 / 0x554200 / 0x64e260 (FUN_0056b3e0 inputs)
- 0x56b9c0 (terminal damage delivery sink recording target index, flags, and fire damage)
"""
import sys
from dataclasses import dataclass

import emu

DRAGON_TAIL_DO = 0x5D7180
SKILL_ID = 270
SKILL_STRIDE = 0x23C
CALC_DAMAGE_PCT = 1
CALC_RADIUS = 2
STAT_PASSIVE_FIRE_MASTERY = 0x149
BLAST_FLAGS = 9  # 0x01 hit | 0x08 knockback


@dataclass(frozen=True)
class TargetSpec:
    x: int
    y: int
    mode: int = 1       # 1 living, 0 dying, 0xC corpse
    ally: int = 0
    line: int = 1       # 1 clear line, 0 wall between caster and target
    flag4: int = 1
    flag8: int = 1
    in_town: int = 0


@dataclass(frozen=True)
class CaseSpec:
    name: str
    phys_fine: int
    calc1: int
    mastery: int
    radius: int
    targets: tuple[TargetSpec, ...]  # targets[0] is the kicked target (blast center)
    has_record: int = 1
    caster_dies_on_kick: int = 0


@dataclass(frozen=True)
class HitRecord:
    target: int
    flags: int
    fire_fine: int


@dataclass(frozen=True)
class CaseResult:
    ret: int
    hits: tuple[HitRecord, ...]


CASES = (
    CaseSpec(
        name="basic_blast_radius_6_subtiles",
        phys_fine=1000 << 8,
        calc1=50,
        mastery=0,
        radius=6,
        targets=(
            TargetSpec(100, 100),  # kicked target, dist 0 -> hit
            TargetSpec(106, 100),  # 6 subtiles -> hit
            TargetSpec(107, 100),  # 7 subtiles -> miss (old d2d hit out to 30!)
        ),
    ),
    CaseSpec(
        name="fire_mastery_adds_to_calc1",
        phys_fine=1000 << 8,
        calc1=50,
        mastery=50,
        radius=6,
        targets=(TargetSpec(100, 100),),
    ),
    CaseSpec(
        name="diagonal_subtile_boundary",
        phys_fine=800 << 8,
        calc1=75,
        mastery=0,
        radius=6,
        targets=(
            TargetSpec(100, 100),  # 0 <= 36 -> hit
            TargetSpec(104, 104),  # 16 + 16 = 32 <= 36 -> hit
            TargetSpec(105, 104),  # 25 + 16 = 41 > 36 -> miss
        ),
    ),
    CaseSpec(
        name="ally_skipped_by_default_0x8583",
        phys_fine=1000 << 8,
        calc1=50,
        mastery=0,
        radius=6,
        targets=(
            TargetSpec(100, 100, ally=0),
            TargetSpec(102, 100, ally=1),
        ),
    ),
    CaseSpec(
        name="untargetable_and_dead_skipped",
        phys_fine=1000 << 8,
        calc1=50,
        mastery=0,
        radius=6,
        targets=(
            TargetSpec(100, 100),
            TargetSpec(102, 100, flag4=0, flag8=0),
            TargetSpec(103, 100, mode=0xC),
        ),
    ),
    CaseSpec(
        name="in_town_skipped_by_0x8583",
        phys_fine=1000 << 8,
        calc1=50,
        mastery=0,
        radius=6,
        targets=(TargetSpec(100, 100, in_town=1),),
    ),
    CaseSpec(
        name="wall_does_not_block_0x8583",
        phys_fine=1000 << 8,
        calc1=50,
        mastery=0,
        radius=6,
        targets=(
            TargetSpec(100, 100, line=1),
            TargetSpec(104, 100, line=0),
        ),
    ),
    CaseSpec(
        name="zero_phys_still_blasts_knockback",
        phys_fine=0,
        calc1=50,
        mastery=0,
        radius=6,
        targets=(
            TargetSpec(100, 100),
            TargetSpec(103, 100),
        ),
    ),
    CaseSpec(
        name="dead_caster_after_kick_skips_blast",
        phys_fine=1000 << 8,
        calc1=50,
        mastery=0,
        radius=6,
        targets=(TargetSpec(100, 100), TargetSpec(102, 100)),
        caster_dies_on_kick=1,
    ),
    CaseSpec(
        name="zero_radius_hits_nothing",
        phys_fine=1000 << 8,
        calc1=50,
        mastery=0,
        radius=0,
        targets=(TargetSpec(100, 100),),
    ),
    CaseSpec(
        name="negative_radius_hits_nothing",
        phys_fine=1000 << 8,
        calc1=50,
        mastery=0,
        radius=-2,
        targets=(TargetSpec(100, 100),),
    ),
    CaseSpec(
        name="large_phys_mul_div_branch",
        phys_fine=6000 << 8,  # 1,536,000 > 0x100000: exercises FUN_00483360 large-value path
        calc1=240,
        mastery=60,
        radius=6,
        targets=(TargetSpec(100, 100),),
    ),
    CaseSpec(
        name="no_prebuilt_record_returns_zero",
        phys_fine=1000 << 8,
        calc1=50,
        mastery=0,
        radius=6,
        targets=(TargetSpec(100, 100),),
        has_record=0,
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
        self.record = e.alloc(0x70)
        self.room_out = e.alloc(0x100)
        self.room_town = e.alloc(0x100)
        self.near_list = e.alloc(0x10)
        self.rect = e.alloc(0x10)
        for idx, val in enumerate((0, 0, 0x7FFF, 0x7FFF)):
            e.w32(self.rect + 4 * idx, val)
        self.monstats_row = e.alloc(0x1A8)

        self.case = None
        self.kicked_unit = 0
        self.unit_info = {}
        self.path_coords = {}
        self.hits = []

        self._install_hooks()

    def _install_hooks(self):
        e = self.e

        def ecx():
            return e.mu.reg_read(emu.UC_X86_REG_ECX)

        def get_record(_emu):
            return self.record if self.case.has_record else 0

        def resolve_kick(_emu):
            if self.case.caster_dies_on_kick:
                e.view("unit", self.caster).mode = 0
            return 1

        def eval_calc(emu_ref):
            calc_id = emu_ref.arg(1)
            if calc_id == CALC_DAMAGE_PCT:
                return self.case.calc1 & 0xFFFFFFFF
            if calc_id == CALC_RADIUS:
                return self.case.radius & 0xFFFFFFFF
            raise AssertionError(f"unexpected calc_id {calc_id}")

        def get_stat(emu_ref):
            stat_id = emu_ref.arg(1)
            if stat_id == STAT_PASSIVE_FIRE_MASTERY:
                return self.case.mastery & 0xFFFFFFFF
            return 0

        def unit_room(emu_ref):
            unit = emu_ref.arg(0)
            if unit == self.caster:
                return self.room_out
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
                return self.case.targets[0].x - 1
            return self.unit_info[unit][1].x

        def unit_y(_emu):
            unit = ecx()
            if unit == self.caster:
                return self.case.targets[0].y
            return self.unit_info[unit][1].y

        def side(same):
            def answer(emu_ref):
                target = emu_ref.arg(0)
                ally = self.unit_info[target][1].ally
                return ally if same else 1 - ally
            return answer

        def deliver_damage(emu_ref):
            target = emu_ref.arg(0)
            dmg = emu_ref.arg(1)
            idx = self.unit_info[target][0]
            self.hits.append(HitRecord(
                target=idx,
                flags=emu_ref.r32(dmg + 0x04) & 0xFFFF,
                fire_fine=emu_ref.r32(dmg + 0x10),
            ))
            return 0

        hooks = (
            (0x553540, lambda _e: self.kicked_unit, 2),
            (0x57D690, get_record, 0),
            (0x5D5220, lambda _e: 1, 1),
            (0x57D4F0, resolve_kick, 2),
            (0x646CA0, eval_calc, 4),
            (0x625480, get_stat, 3),
            (0x620BB0, unit_room, 1),
            (0x61AB00, room_in_town, 1),
            (0x619790, near_rooms, 3),
            (0x619730, lambda _e: self.rect, 2),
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
            (0x64E260, lambda _e: (_ for _ in ()).throw(AssertionError("0x8583 must not call LOS")), 4),
            (0x56B9C0, deliver_damage, 3),
        )
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def run(self, case: CaseSpec) -> CaseResult:
        e = self.e
        self.case = case
        self.unit_info = {}
        self.path_coords = {}
        self.hits = []

        e.mu.mem_write(self.skill_row, bytes(SKILL_STRIDE))
        e.w32(self.skill_row + 0x64, CALC_RADIUS)
        e.w32(self.skill_row + 0x138, CALC_DAMAGE_PCT)

        e.mu.mem_write(self.record, bytes(0x70))
        e.w32(self.record + 0x04, 1)
        e.w32(self.record + 0x08, case.phys_fine & 0xFFFFFFFF)

        caster_v = e.view("unit", self.caster)
        caster_v.type = 0
        caster_v.mode = 1
        caster_v.flags = 0

        head_out = 0
        head_town = 0
        self.kicked_unit = 0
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
            if idx == 0:
                self.kicked_unit = unit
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

        ret = e.call(DRAGON_TAIL_DO, SKILL_ID, 1, ecx=self.game, edx=self.caster)
        return CaseResult(ret=ret, hits=tuple(self.hits))


def mul_div_model(value: int, times: int, over: int) -> int:
    if over == 0:
        return 0
    if value <= 0x100000:
        if times <= 0x10000:
            return int((value * times) / over)
        if over <= (times >> 4):
            return int(times / over) * value
    elif over <= (value >> 4):
        return int(value / over) * times
    return int((value * times) / over)


def model(case: CaseSpec) -> CaseResult:
    if not case.has_record:
        return CaseResult(0, ())
    if case.caster_dies_on_kick:
        return CaseResult(1, ())
    if case.radius <= 0:
        return CaseResult(1, ())
    fire_fine = mul_div_model(case.phys_fine, case.calc1 + case.mastery, 100)
    cx, cy = case.targets[0].x, case.targets[0].y
    hits = []
    for idx, spec in enumerate(case.targets):
        dx = spec.x - cx
        dy = spec.y - cy
        if dx * dx + dy * dy > case.radius * case.radius:
            continue
        if spec.mode in (0, 0xC):
            continue
        if not spec.flag4 or not spec.flag8 or spec.in_town or spec.ally:
            continue
        hits.append(HitRecord(idx, BLAST_FLAGS, fire_fine))
    return CaseResult(1, tuple(hits))


def check_all(results: dict[str, CaseResult], *, mutator=None):
    for case in CASES:
        got = results[case.name]
        want = mutator(case, model(case)) if mutator else model(case)
        if got != want:
            raise AssertionError(f"{case.name}:\n  got  {got}\n  want {want}")


def mutation_check(results: dict[str, CaseResult]):
    mutations = (
        (
            "radius_in_cells_instead_of_subtiles",
            lambda c, w: CaseResult(
                w.ret,
                w.hits + (HitRecord(2, BLAST_FLAGS, w.hits[0].fire_fine),),
            ) if c.name == "basic_blast_radius_6_subtiles" else w,
        ),
        (
            "drop_knockback_flag",
            lambda c, w: CaseResult(
                w.ret,
                tuple(HitRecord(h.target, 1, h.fire_fine) for h in w.hits),
            ) if c.name == "basic_blast_radius_6_subtiles" else w,
        ),
        (
            "hit_ally_without_0x8583",
            lambda c, w: CaseResult(
                w.ret,
                w.hits + (HitRecord(1, BLAST_FLAGS, w.hits[0].fire_fine),),
            ) if c.name == "ally_skipped_by_default_0x8583" else w,
        ),
        (
            "skip_blast_when_phys_zero",
            lambda c, w: CaseResult(w.ret, ()) if c.name == "zero_phys_still_blasts_knockback" else w,
        ),
        (
            "blast_when_caster_dead",
            lambda c, w: CaseResult(w.ret, (HitRecord(0, BLAST_FLAGS, 500 << 8),))
            if c.name == "dead_caster_after_kick_skips_blast" else w,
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
    print("// Stock game.exe 1.14d, FUN_005d7180; generated by tools/emu/dragon_tail.py --inc.")
    print("// name, phys_fine, calc1, mastery, radius, caster_dead,")
    print("// target_count, { {dx, dy, mode, ally, line, targetable, in_town} x 3 },")
    print("// want_hit_mask, want_flags, want_fire_fine")
    for case in CASES:
        if not case.has_record:
            continue
        res = results[case.name]
        hit_mask = 0
        for h in res.hits:
            hit_mask |= 1 << h.target
        flags = res.hits[0].flags if res.hits else 0
        fire_fine = res.hits[0].fire_fine if res.hits else 0
        cx, cy = case.targets[0].x, case.targets[0].y
        t_entries = []
        for idx in range(3):
            if idx < len(case.targets):
                t = case.targets[idx]
                t_entries.append(
                    f"{{ {t.x - cx}, {t.y - cy}, {t.mode}, {t.ally}, {t.line}, "
                    f"{1 if (t.flag4 and t.flag8) else 0}, {t.in_town} }}"
                )
            else:
                t_entries.append("{ 0, 0, 1, 0, 1, 1, 0 }")
        t_str = ", ".join(t_entries)
        print(
            f'    {{ "{case.name}", {case.phys_fine}, {case.calc1}, {case.mastery}, {case.radius}, '
            f"{case.caster_dies_on_kick}, {len(case.targets)}, {{ {t_str} }}, "
            f"{hit_mask}u, {flags}u, {fire_fine} }},"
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
