# SPDX-License-Identifier: GPL-3.0-or-later
"""Hurricane active pulse (FUN_005c8380, srvactivefunc 145) against Game.exe 1.14d.

    uv run python hurricane_pulse.py                  # run cases and print summary
    uv run python hurricane_pulse.py --mutation-check # verify assertions fail on mutations
    uv run python hurricane_pulse.py --inc > ../../tests/hurricane_pulse_cases.inc

Native Game.exe functions run unhooked:
- FUN_005c8380: Hurricane active pulse (town strip, radius <= 0 cancel, reschedule,
  single 0x70-byte damage record, FUN_0056bad0 area walk)
- FUN_004efc80: reads Skills.txt Param4 (+0x154) for the next event 5 frame
- FUN_0056e170: physical damage roll on caster->seed via native FUN_0045c3e0
- FUN_0056e0c0: elemental damage roll on caster->seed via native FUN_0045c3e0
- FUN_0045c3e0: 64-bit LCG ranged roll on unit->seed (+0x20/+0x24)
- FUN_0056c8e0: writes elemental damage and length into the 0x70-byte damage record
- FUN_0056bad0: defaults aurafilter == 0 to 0x8583 and runs FUN_0056b7e0 with 0x56ba90
- FUN_0056b7e0: area room/unit walk, town-room skip (0x2000), FUN_0056b770 room check,
  integer-subtile distance check (FUN_006492a0)
- FUN_0056b770: room bounding-box intersection
- FUN_006492a0: integer-subtile squared distance
- FUN_0056b3e0: aurafilter predicate (mode, unit flags, ally/enemy, town, LOS mask 4)
- FUN_0056ba90: copies the single pre-rolled 0x70-byte damage record per target
- FUN_00681ef0: memset on the stack damage record

Hooked (external world inputs and terminal sinks only):
- 0x639df0 (has_state), 0x639db0 (set_state), 0x6256b0 (stat list lookup)
- 0x540e60 (cancel_event), 0x5417d0 (schedule_event)
- 0x620bb0 (unit_room), 0x61ab00 (room_in_town), 0x619790 (near_rooms), 0x619730 (room_rect)
- 0x646ca0 (aurarangecalc), 0x647bc0 / 0x647d00 (phys min/max), 0x644f20 / 0x644d50 / 0x644e40 (elem len/min/max)
- 0x45adf0 / 0x45ae20 (unit X/Y), 0x6488c0 / 0x648900 (path X/Y)
- 0x63e990 / 0x63e9f0 / 0x63edc0 / 0x451f80 / 0x554010 / 0x554de0 / 0x554200 / 0x64e260 (FUN_0056b3e0 inputs)
- 0x56b9c0 (terminal damage delivery sink recording the copied damage record)
"""
import sys
from dataclasses import dataclass

import emu

HURRICANE_ACTIVE = 0x5C8380
SKILL_ID = 250
SKILL_STRIDE = 0x23C
HURRICANE_STATE = 144
HURRICANE_FILTER = 42883  # 0xA783
HURRICANE_RESULT_FLAGS = 1
HURRICANE_HIT_FLAGS = 2
HURRICANE_ETYPE_COLD = 4  # ElemTypes.txt row 4 = cold
HURRICANE_PAR4 = 20
HURRICANE_COLD_LEN = 50
BASE_FRAME = 1000


@dataclass(frozen=True)
class TargetSpec:
    x: int
    y: int
    mode: int = 1       # 1 living, 0 dying, 0xC corpse
    ally: int = 0
    line: int = 1       # 1 clear line, 0 blocked wall
    flag4: int = 1
    flag8: int = 1
    in_town: int = 0


@dataclass(frozen=True)
class CaseSpec:
    name: str
    radius: int
    targets: tuple[TargetSpec, ...]
    caster_x: int = 100
    caster_y: int = 100
    aurafilter: int = HURRICANE_FILTER
    has_state: int = 1
    caster_in_town: int = 0
    skill_in_town: int = 0
    phys_lo: int = 0
    phys_hi: int = 0
    cold_lo: int = 25 << 8
    cold_hi: int = 50 << 8
    cold_len: int = HURRICANE_COLD_LEN
    seed_lo: int = 0x12345678
    seed_hi: int = 666


@dataclass(frozen=True)
class HitRecord:
    target: int
    dmg_flags: int
    flags: int
    phys: int
    cold: int
    cold_len: int


@dataclass(frozen=True)
class CaseResult:
    ret: int
    state_cleared: int
    cancelled: int
    scheduled_frame: int
    seed_lo_after: int
    seed_hi_after: int
    hits: tuple[HitRecord, ...]


CASES = (
    CaseSpec(
        name="single_enemy_in_range",
        radius=9,
        targets=(TargetSpec(105, 100),),
        seed_lo=0x11111111,
    ),
    CaseSpec(
        name="two_enemies_share_single_roll",
        radius=9,
        targets=(TargetSpec(103, 100), TargetSpec(100, 104)),
        seed_lo=0x22222222,
    ),
    CaseSpec(
        name="no_targets_still_rolls_seed",
        radius=9,
        targets=(TargetSpec(110, 100),),
        seed_lo=0x33333333,
    ),
    CaseSpec(
        name="exact_radius_boundary_and_outside",
        radius=9,
        targets=(
            TargetSpec(109, 100),  # 9^2 = 81 <= 81 -> hit
            TargetSpec(106, 107),  # 36 + 49 = 85 > 81 -> miss
            TargetSpec(106, 106),  # 36 + 36 = 72 <= 81 -> hit
        ),
        seed_lo=0x44444444,
    ),
    CaseSpec(
        name="wall_blocks_clear_line_0x200",
        radius=9,
        targets=(TargetSpec(100, 103, line=1), TargetSpec(104, 100, line=0)),
        seed_lo=0x55555555,
    ),
    CaseSpec(
        name="ally_skipped_by_enemies_0x8000",
        radius=9,
        targets=(TargetSpec(103, 100, ally=0), TargetSpec(104, 100, ally=1)),
        seed_lo=0x66666666,
    ),
    CaseSpec(
        name="untargetable_and_dead_skipped",
        radius=9,
        targets=(
            TargetSpec(103, 100),
            TargetSpec(104, 100, flag4=0, flag8=0),
            TargetSpec(105, 100, mode=0xC),
        ),
        seed_lo=0x77777777,
    ),
    CaseSpec(
        name="target_in_town_room_skipped",
        radius=9,
        targets=(TargetSpec(103, 100, in_town=0), TargetSpec(104, 100, in_town=1)),
        seed_lo=0x88888888,
    ),
    CaseSpec(
        name="zero_aurafilter_defaults_0x8583",
        radius=9,
        aurafilter=0,
        targets=(
            TargetSpec(104, 100, line=0, ally=0),  # 0x8583 has no kClearLine -> hit
            TargetSpec(100, 104, line=1, ally=1),  # 0x8583 has kEnemies -> skipped
        ),
        seed_lo=0x99999999,
    ),
    CaseSpec(
        name="zero_radius_cancels_event_no_roll",
        radius=0,
        targets=(TargetSpec(100, 100),),
        seed_lo=0xAAAAAAAA,
    ),
    CaseSpec(
        name="negative_radius_cancels_event_no_roll",
        radius=-2,
        targets=(TargetSpec(100, 100),),
        seed_lo=0xBBBBBBBB,
    ),
    CaseSpec(
        name="caster_in_town_strips_state_no_roll",
        radius=9,
        caster_in_town=1,
        skill_in_town=0,
        targets=(TargetSpec(101, 100),),
        seed_lo=0xCCCCCCCC,
    ),
    CaseSpec(
        name="caster_in_town_with_intown_flag_keeps_state_no_hit",
        radius=9,
        caster_in_town=1,
        skill_in_town=1,
        targets=(TargetSpec(101, 100),),
        seed_lo=0xDDDDDDDD,
    ),
    CaseSpec(
        name="missing_hurricane_state_cancels_event",
        radius=9,
        has_state=0,
        targets=(TargetSpec(101, 100),),
        seed_lo=0xEEEEEEEE,
    ),
    CaseSpec(
        name="physical_and_cold_single_pulse_roll",
        radius=9,
        phys_lo=10 << 8,
        phys_hi=30 << 8,
        cold_lo=25 << 8,
        cold_hi=50 << 8,
        targets=(TargetSpec(102, 100), TargetSpec(100, 102)),
        seed_lo=0x13579BDF,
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
        self.state_cleared = 0
        self.cancelled = 0
        self.scheduled_frame = 0
        self.hits = []

        self._install_hooks()

    def _install_hooks(self):
        e = self.e

        def ecx():
            return e.mu.reg_read(emu.UC_X86_REG_ECX)

        def has_state(emu_ref):
            unit, state = emu_ref.arg(0), emu_ref.arg(1)
            if unit == self.caster and state == HURRICANE_STATE:
                return self.case.has_state
            return 0

        def set_state(emu_ref):
            unit, state, val = emu_ref.arg(0), emu_ref.arg(1), emu_ref.arg(2)
            if unit == self.caster and state == HURRICANE_STATE and val == 0:
                self.state_cleared = 1
            return 0

        def cancel_event(emu_ref):
            ev_type, sk = emu_ref.arg(0), emu_ref.arg(1)
            if ev_type == 5 and sk == SKILL_ID:
                self.cancelled += 1
            return 0

        def schedule_event(emu_ref):
            ev_type, frame, sk = emu_ref.arg(0), emu_ref.arg(1), emu_ref.arg(2)
            if ev_type == 5 and sk == SKILL_ID:
                self.scheduled_frame = frame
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

        def deliver_damage(emu_ref):
            target = emu_ref.arg(0)
            dmg = emu_ref.arg(1)
            idx = self.unit_info[target][0]
            self.hits.append(HitRecord(
                target=idx,
                dmg_flags=emu_ref.r32(dmg + 0x00),
                flags=emu_ref.r32(dmg + 0x04) & 0xFFFF,
                phys=emu_ref.r32(dmg + 0x08),
                cold=emu_ref.r32(dmg + 0x24),
                cold_len=emu_ref.r32(dmg + 0x30),
            ))
            return 0

        hooks = (
            (0x639DF0, has_state, 2),
            (0x639DB0, set_state, 3),
            (0x6256B0, lambda _e: 0, 2),
            (0x540E60, cancel_event, 2),
            (0x5417D0, schedule_event, 4),
            (0x620BB0, unit_room, 1),
            (0x61AB00, room_in_town, 1),
            (0x619790, near_rooms, 3),
            (0x619730, lambda _e: self.rect, 2),
            (0x646CA0, lambda _e: self.case.radius & 0xFFFFFFFF, 4),
            (0x647BC0, lambda _e: self.case.phys_lo & 0xFFFFFFFF, 4),
            (0x647D00, lambda _e: self.case.phys_hi & 0xFFFFFFFF, 4),
            (0x644F20, lambda _e: self.case.cold_len & 0xFFFFFFFF, 4),
            (0x644D50, lambda _e: self.case.cold_lo & 0xFFFFFFFF, 4),
            (0x644E40, lambda _e: self.case.cold_hi & 0xFFFFFFFF, 4),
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
            (0x56B9C0, deliver_damage, 3),
        )
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def run(self, case: CaseSpec) -> CaseResult:
        e = self.e
        self.case = case
        self.unit_info = {}
        self.path_coords = {}
        self.state_cleared = 0
        self.cancelled = 0
        self.scheduled_frame = 0
        self.hits = []

        # Populate Skills.txt Hurricane row
        e.mu.mem_write(self.skill_row, bytes(SKILL_STRIDE))
        e.mu.mem_write(self.skill_row + 0x05, bytes([1 if case.skill_in_town else 0]))
        e.w32(self.skill_row + 0x50, case.aurafilter)
        e.w32(self.skill_row + 0x64, 1)  # aurarangecalc id
        e.mu.mem_write(self.skill_row + 0x80, HURRICANE_STATE.to_bytes(2, "little"))
        e.mu.mem_write(self.skill_row + 0x12E, HURRICANE_RESULT_FLAGS.to_bytes(2, "little"))
        e.w32(self.skill_row + 0x130, HURRICANE_HIT_FLAGS)
        e.w32(self.skill_row + 0x154, HURRICANE_PAR4)
        e.mu.mem_write(self.skill_row + 0x1DC, bytes([HURRICANE_ETYPE_COLD]))

        # Game frame + caster state
        e.view("game", self.game).frame = BASE_FRAME
        caster_v = e.view("unit", self.caster)
        caster_v.type = 0
        caster_v.seed_low = case.seed_lo
        caster_v.seed_high = case.seed_hi

        # Populate outdoor and town room unit lists in target index order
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

        ret = e.call(HURRICANE_ACTIVE, SKILL_ID, 1, ecx=self.game, edx=self.caster)
        return CaseResult(
            ret=ret,
            state_cleared=self.state_cleared,
            cancelled=self.cancelled,
            scheduled_frame=self.scheduled_frame,
            seed_lo_after=caster_v.seed_low,
            seed_hi_after=caster_v.seed_high,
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
    if not case.has_state:
        return CaseResult(0, 0, 1, 0, case.seed_lo, case.seed_hi, ())
    if not case.skill_in_town and case.caster_in_town:
        return CaseResult(0, 1, 1, 0, case.seed_lo, case.seed_hi, ())
    if case.radius <= 0:
        return CaseResult(0, 0, 1, 0, case.seed_lo, case.seed_hi, ())
    scheduled = BASE_FRAME + HURRICANE_PAR4
    if case.caster_in_town:
        return CaseResult(0, 0, 1, scheduled, case.seed_lo, case.seed_hi, ())
    phys_delta, slo, shi = lcg_step(case.seed_lo, case.seed_hi, case.phys_hi - case.phys_lo)
    phys = case.phys_lo + phys_delta
    cold_delta, slo, shi = lcg_step(slo, shi, case.cold_hi - case.cold_lo)
    cold = case.cold_lo + cold_delta
    flt = case.aurafilter if case.aurafilter != 0 else 0x8583
    hits = []
    for idx, spec in enumerate(case.targets):
        if (flt & 0x2000) and spec.in_town:
            continue
        dx = spec.x - case.caster_x
        dy = spec.y - case.caster_y
        if dx * dx + dy * dy > case.radius * case.radius:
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
        hits.append(HitRecord(idx, HURRICANE_HIT_FLAGS, HURRICANE_RESULT_FLAGS, phys, cold, case.cold_len))
    return CaseResult(1, 0, 1, scheduled, slo, shi, tuple(hits))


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
                w.ret, w.state_cleared, w.cancelled, w.scheduled_frame,
                w.seed_lo_after, w.seed_hi_after,
                w.hits + (HitRecord(1, HURRICANE_HIT_FLAGS, HURRICANE_RESULT_FLAGS, 0, w.hits[0].cold, c.cold_len),),
            ) if c.name == "wall_blocks_clear_line_0x200" else w,
        ),
        (
            "hit_ally_without_enemies_filter",
            lambda c, w: CaseResult(
                w.ret, w.state_cleared, w.cancelled, w.scheduled_frame,
                w.seed_lo_after, w.seed_hi_after,
                w.hits + (HitRecord(1, HURRICANE_HIT_FLAGS, HURRICANE_RESULT_FLAGS, 0, w.hits[0].cold, c.cold_len),),
            ) if c.name == "ally_skipped_by_enemies_0x8000" else w,
        ),
        (
            "clamp_zero_radius_to_1",
            lambda c, w: CaseResult(1, 0, 1, BASE_FRAME + HURRICANE_PAR4, w.seed_lo_after, w.seed_hi_after, w.hits)
            if c.name == "zero_radius_cancels_event_no_roll" else w,
        ),
        (
            "skip_seed_roll_when_no_targets",
            lambda c, w: CaseResult(
                w.ret, w.state_cleared, w.cancelled, w.scheduled_frame, c.seed_lo, c.seed_hi, w.hits
            ) if c.name == "no_targets_still_rolls_seed" else w,
        ),
        (
            "skip_town_strip",
            lambda c, w: CaseResult(
                w.ret, 0, w.cancelled, w.scheduled_frame, w.seed_lo_after, w.seed_hi_after, w.hits
            ) if c.name == "caster_in_town_strips_state_no_roll" else w,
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
    print("// Stock game.exe 1.14d, FUN_005c8380; generated by tools/emu/hurricane_pulse.py --inc.")
    print("// name, radius, aurafilter, caster_in_town, skill_in_town, phys_lo, phys_hi, cold_lo, cold_hi,")
    print("// seed_lo, seed_hi, target_count, { {dx, dy, mode, ally, line, targetable, in_town} x 3 },")
    print("// want_ret, want_state_cleared, want_rescheduled, want_seed_lo, want_seed_hi,")
    print("// want_hit_mask, want_cold_fine, want_phys_fine")
    for case in CASES:
        if not case.has_state:
            continue
        res = results[case.name]
        hit_mask = 0
        for h in res.hits:
            hit_mask |= 1 << h.target
        cold_fine = res.hits[0].cold if res.hits else 0
        phys_fine = res.hits[0].phys if res.hits else 0
        t_entries = []
        for idx in range(3):
            if idx < len(case.targets):
                t = case.targets[idx]
                t_entries.append(
                    f"{{ {t.x - case.caster_x}, {t.y - case.caster_y}, {t.mode}, {t.ally}, {t.line}, "
                    f"{1 if (t.flag4 and t.flag8) else 0}, {t.in_town} }}"
                )
            else:
                t_entries.append("{ 0, 0, 1, 0, 1, 1, 0 }")
        t_str = ", ".join(t_entries)
        print(
            f'    {{ "{case.name}", {case.radius}, {case.aurafilter}u, {case.caster_in_town}, {case.skill_in_town}, '
            f"{case.phys_lo}, {case.phys_hi}, {case.cold_lo}, {case.cold_hi}, "
            f"{case.seed_lo}u, {case.seed_hi}u, {len(case.targets)}, {{ {t_str} }}, "
            f"{res.ret}, {res.state_cleared}, {1 if res.scheduled_frame else 0}, "
            f"{res.seed_lo_after}u, {res.seed_hi_after}u, {hit_mask}u, {cold_fine}, {phys_fine} }},"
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
