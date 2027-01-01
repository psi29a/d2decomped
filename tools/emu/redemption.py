# SPDX-License-Identifier: GPL-3.0-or-later
"""Redemption aura pulse (FUN_005d0e90 -> FUN_0056b7e0 -> FUN_005d0d70 ->
FUN_006456d0) against Game.exe 1.14d.

    uv run python redemption.py                  # run cases and print summary
    uv run python redemption.py --mutation-check # verify assertions fail on mutations
    uv run python redemption.py --inc > ../../tests/redemption_cases.inc

Native Game.exe functions run unhooked:
- FUN_005d0e90: Redemption srvdofunc 82 (in-town gate, aurarangecalc,
  aurafilter, check_no_aura = 1, FUN_0056b7e0 area walk)
- FUN_0056b7e0: area walk, 0 -> 0x583 default filter, radius <= 0 stop,
  integer-subtile distance check (FUN_006492a0), check_no_aura (0x457490)
- FUN_0056b770: room bounding-box intersection
- FUN_006492a0: integer-subtile squared distance
- FUN_0056b3e0: aurafilter predicate (Redemption's 0x1102: kCorpses 0x1000,
  kNotInTown 0x100, kMonsters 0x2)
- FUN_005d0d70: Redemption callback (FUN_006456d0 corpse gate, calc1 chance
  roll via FUN_0045c390 on caster->seed, calc2 life / calc3 mana restore
  capped at max, state 0x63 redeemed, unit flags &= ~6)
- FUN_006456d0: corpse usability gate (type == 1, mode == 0xC,
  FUN_0063a770 == 0, FUN_004638a0(class, 7) corpseSel != 0)
- FUN_0045c390: 64-bit LCG ranged roll on caster->seed (+0x20/+0x24)
- FUN_00681ef0: memset

Hooked (external world inputs and stat accessors only):
- 0x644b10 (mana cost = 0), 0x56cd50 (next pulse frame), 0x56b740 (aura state)
- 0x620bb0 (unit_room), 0x61ab00 (room_in_town), 0x619790 (near_rooms), 0x619730 (room_rect)
- 0x646ca0 (aurarangecalc / calc1 / calc2 / calc3)
- 0x45adf0 / 0x45ae20 (unit X/Y), 0x6488c0 / 0x648900 (path X/Y)
- 0x457490 (MonStats noAura flag 0x1b), 0x63a770 (corpse hide/shatter/redeemed mask)
- 0x4638a0 (MonStats2 corpseSel flag 7)
- 0x625d10 / 0x625d60 (max life/mana), 0x625480 / 0x627260 (get/set life/mana), 0x639db0 (set_state)
- 0x63e990 / 0x63e9f0 / 0x63edc0 / 0x451f80 / 0x554010 / 0x554de0 / 0x554200
"""
# gaps-runs: 0045c390 0056b3e0 0056b770 0056b7e0 005d0d70 005d0e90 006456d0 006492a0
import sys
from dataclasses import dataclass

import emu

REDEMPTION_DO = 0x5D0E90
SKILL_ID = 124
SKILL_STRIDE = 0x23C
REDEMPTION_STATE = 124
REDEMPTION_FILTER = 4354  # 0x1102: kCorpses | kNotInTown | kMonsters
CALC_AURARANGE = 1
CALC_CHANCE = 2
CALC_LIFE = 3
CALC_MANA = 4
STATE_REDEEMED = 0x63
BASE_FRAME = 1000


@dataclass(frozen=True)
class TargetSpec:
    x: int
    y: int
    mode: int = 0xC      # 0xC corpse (DD), 0 dying (DT), 1 living (NU)
    corpse_sel: int = 1  # MonStats2 corpseSel
    no_aura: int = 0     # MonStats noAura
    hidden: int = 0      # already redeemed / corpse_used / shattered (FUN_0063a770)
    ally: int = 0
    in_town: int = 0


@dataclass(frozen=True)
class CaseSpec:
    name: str
    radius: int
    targets: tuple[TargetSpec, ...]
    chance: int = 100
    life_gain: int = 25
    mana_gain: int = 25
    cur_life: int = 100 << 8
    max_life: int = 200 << 8
    cur_mana: int = 50 << 8
    max_mana: int = 150 << 8
    aurafilter: int = REDEMPTION_FILTER
    caster_in_town: int = 0
    caster_x: int = 100
    caster_y: int = 100
    seed_lo: int = 0x12345678
    seed_hi: int = 666


@dataclass(frozen=True)
class CaseResult:
    ret: int
    redeemed_mask: int
    life_after: int
    mana_after: int
    seed_lo_after: int
    seed_hi_after: int


CASES = (
    CaseSpec(
        name="redeem_two_corpses_restore_life_mana",
        radius=16,
        targets=(TargetSpec(103, 100), TargetSpec(100, 104)),
        seed_lo=0x11111111,
    ),
    CaseSpec(
        name="restore_clamped_to_max_life_and_mana",
        radius=16,
        life_gain=80,
        mana_gain=80,
        cur_life=150 << 8,
        max_life=200 << 8,
        cur_mana=100 << 8,
        max_mana=150 << 8,
        targets=(TargetSpec(102, 100), TargetSpec(100, 102)),
        seed_lo=0x22222222,
    ),
    CaseSpec(
        name="exact_radius_boundary_and_outside",
        radius=10,
        targets=(
            TargetSpec(110, 100),  # 10^2 = 100 <= 100 -> redeemed
            TargetSpec(108, 107),  # 64 + 49 = 113 > 100 -> out of range (no roll!)
            TargetSpec(106, 108),  # 36 + 64 = 100 <= 100 -> redeemed
        ),
        seed_lo=0x33333333,
    ),
    CaseSpec(
        name="skip_non_corpse_sel_and_shattered_no_roll",
        radius=16,
        targets=(
            TargetSpec(102, 100, corpse_sel=1, hidden=0),  # eligible -> redeemed
            TargetSpec(103, 100, corpse_sel=0, hidden=0),  # skeleton/boss/egg -> skipped, no roll
            TargetSpec(104, 100, corpse_sel=1, hidden=1),  # shattered/used -> skipped, no roll
        ),
        seed_lo=0x44444444,
    ),
    CaseSpec(
        name="skip_no_aura_corpse_no_roll",
        radius=16,
        targets=(
            TargetSpec(102, 100, no_aura=0),  # eligible -> redeemed
            TargetSpec(103, 100, no_aura=1),  # MonStats noAura -> skipped by check_no_aura=1, no roll
        ),
        seed_lo=0x55555555,
    ),
    CaseSpec(
        name="skip_living_and_dying_no_roll",
        radius=16,
        targets=(
            TargetSpec(102, 100, mode=0xC),  # DD corpse -> redeemed
            TargetSpec(103, 100, mode=0),    # DT dying -> skipped by 0x1000, no roll
            TargetSpec(104, 100, mode=1),    # NU living -> skipped by 0x1000, no roll
        ),
        seed_lo=0x66666666,
    ),
    CaseSpec(
        name="ally_corpse_still_redeemed_0x1102",
        radius=16,
        targets=(TargetSpec(102, 100, ally=1),),  # 0x1102 has no kEnemies -> redeemed
        seed_lo=0x77777777,
    ),
    CaseSpec(
        name="caster_in_town_skips_walk_and_rolls",
        radius=16,
        caster_in_town=1,
        targets=(TargetSpec(101, 100),),
        seed_lo=0x88888888,
    ),
    CaseSpec(
        name="zero_radius_skips_all_no_roll",
        radius=0,
        targets=(TargetSpec(100, 100),),
        seed_lo=0x99999999,
    ),
    CaseSpec(
        name="negative_radius_skips_all_no_roll",
        radius=-2,
        targets=(TargetSpec(100, 100),),
        seed_lo=0xAAAAAAAA,
    ),
    CaseSpec(
        name="zero_aurafilter_defaults_0x583_rejects_corpse",
        radius=16,
        aurafilter=0,  # 0x583 has kCorpses clear -> rejects corpses
        targets=(TargetSpec(102, 100),),
        seed_lo=0xBBBBBBBB,
    ),
    CaseSpec(
        name="partial_chance_rolls_seed_per_eligible_corpse",
        radius=16,
        chance=50,
        targets=(TargetSpec(102, 100), TargetSpec(103, 100), TargetSpec(104, 100)),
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
        self.monstats_row = e.alloc(0x1A8)

        self.case = None
        self.unit_info = {}
        self.class_specs = {}
        self.path_coords = {}
        self.cur_life = 0
        self.cur_mana = 0
        self.redeemed_mask = 0

        self._install_hooks()

    def _install_hooks(self):
        e = self.e

        def ecx():
            return e.mu.reg_read(emu.UC_X86_REG_ECX)

        def edx():
            return e.mu.reg_read(emu.UC_X86_REG_EDX)

        def eval_calc(emu_ref):
            calc_id = emu_ref.arg(1)
            if calc_id == CALC_AURARANGE:
                return self.case.radius & 0xFFFFFFFF
            if calc_id == CALC_CHANCE:
                return self.case.chance & 0xFFFFFFFF
            if calc_id == CALC_LIFE:
                return self.case.life_gain & 0xFFFFFFFF
            if calc_id == CALC_MANA:
                return self.case.mana_gain & 0xFFFFFFFF
            return 0

        def get_stat(emu_ref):
            stat_id = emu_ref.arg(1)
            if stat_id == 6:
                return self.cur_life & 0xFFFFFFFF
            if stat_id == 8:
                return self.cur_mana & 0xFFFFFFFF
            return 0

        def set_stat(emu_ref):
            stat_id, val = emu_ref.arg(1), emu_ref.arg(2)
            if stat_id == 6:
                self.cur_life = val
            elif stat_id == 8:
                self.cur_mana = val
            return 0

        def set_state(emu_ref):
            unit, state, val = emu_ref.arg(0), emu_ref.arg(1), emu_ref.arg(2)
            if state == STATE_REDEEMED and val == 1 and unit in self.unit_info:
                idx = self.unit_info[unit][0]
                self.redeemed_mask |= 1 << idx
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

        def check_no_aura(_emu):
            mon_class, flag = ecx(), edx()
            if flag != 0x1B:
                raise AssertionError(f"unexpected FUN_00457490 flag {flag:#x}")
            return self.class_specs[mon_class].no_aura

        def check_corpse_hidden(emu_ref):
            unit = emu_ref.arg(0)
            return self.unit_info[unit][1].hidden

        def check_corpse_sel(_emu):
            mon_class, flag = ecx(), edx()
            if flag != 7:
                raise AssertionError(f"unexpected FUN_004638a0 flag {flag}")
            return self.class_specs[mon_class].corpse_sel

        def side(same):
            def answer(emu_ref):
                target = emu_ref.arg(0)
                ally = self.unit_info[target][1].ally
                return ally if same else 1 - ally
            return answer

        def room_rect(emu_ref):
            out_rect = emu_ref.arg(1)
            for idx, val in enumerate((0, 0, 0x7FFF, 0x7FFF)):
                emu_ref.w32(out_rect + 4 * idx, val)
            return out_rect

        hooks = (
            (0x644B10, lambda _e: 0, 2),
            (0x56CD50, lambda _e: BASE_FRAME + 50, 3),
            (0x56B740, lambda _e: 1, 2),
            (0x620BB0, unit_room, 1),
            (0x61AB00, room_in_town, 1),
            (0x619790, near_rooms, 3),
            (0x619730, room_rect, 2),
            (0x646CA0, eval_calc, 4),
            (0x45ADF0, unit_x, 0),
            (0x45AE20, unit_y, 0),
            (0x6488C0, lambda em: self.path_coords[em.arg(0)][0], 1),
            (0x648900, lambda em: self.path_coords[em.arg(0)][1], 1),
            (0x457490, check_no_aura, 0),
            (0x63A770, check_corpse_hidden, 1),
            (0x4638A0, check_corpse_sel, 0),
            (0x625D10, lambda _e: self.case.max_life & 0xFFFFFFFF, 1),
            (0x625D60, lambda _e: self.case.max_mana & 0xFFFFFFFF, 1),
            (0x625480, get_stat, 3),
            (0x627260, set_stat, 4),
            (0x639DB0, set_state, 3),
            (0x63E990, lambda _e: 0, 1),
            (0x63E9F0, lambda _e: 0, 2),
            (0x63EDC0, lambda _e: 0, 1),
            (0x451F80, lambda _e: self.monstats_row, 0),
            (0x554010, lambda _e: self.game, 0),
            (0x554DE0, side(True), 1),
            (0x554200, side(False), 1),
        )
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def run(self, case: CaseSpec) -> CaseResult:
        e = self.e
        self.case = case
        self.unit_info = {}
        self.class_specs = {}
        self.path_coords = {}
        self.cur_life = case.cur_life
        self.cur_mana = case.cur_mana
        self.redeemed_mask = 0

        e.mu.mem_write(self.skill_row, bytes(SKILL_STRIDE))
        e.w32(self.skill_row + 0x50, case.aurafilter)
        e.w32(self.skill_row + 0x64, CALC_AURARANGE)
        e.mu.mem_write(self.skill_row + 0x80, REDEMPTION_STATE.to_bytes(2, "little"))
        # Mark passivestat1..5 (+0x98..+0xa0) as -1 so FUN_005d0e90 skips passive stats.
        for slot in range(5):
            e.mu.mem_write(self.skill_row + 0x98 + 2 * slot, (-1).to_bytes(2, "little", signed=True))
        e.w32(self.skill_row + 0x138, CALC_CHANCE)
        e.w32(self.skill_row + 0x13C, CALC_LIFE)
        e.w32(self.skill_row + 0x140, CALC_MANA)

        e.view("game", self.game).frame = BASE_FRAME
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
            mon_class = 10 + idx
            uv = e.view("unit", unit)
            uv.type = 1
            uv["class"] = mon_class
            uv.mode = spec.mode
            uv.path = path
            uv.flags = 0xC if spec.mode == 1 else 0
            self.path_coords[path] = (spec.x, spec.y)
            self.unit_info[unit] = (idx, spec)
            self.class_specs[mon_class] = spec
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

        ret = e.call(REDEMPTION_DO, SKILL_ID, 1, ecx=self.game, edx=self.caster)
        return CaseResult(
            ret=ret,
            redeemed_mask=self.redeemed_mask,
            life_after=self.cur_life,
            mana_after=self.cur_mana,
            seed_lo_after=caster_v.seed_low,
            seed_hi_after=caster_v.seed_high,
        )


def lcg_step_100(seed_lo: int, seed_hi: int) -> tuple[int, int, int]:
    prod = seed_lo * 0x6AC690C5 + seed_hi
    new_lo = prod & 0xFFFFFFFF
    new_hi = (prod >> 32) & 0xFFFFFFFF
    return new_lo % 100, new_lo, new_hi


def model(case: CaseSpec) -> CaseResult:
    if case.caster_in_town or case.radius <= 0:
        return CaseResult(1, 0, case.cur_life, case.cur_mana, case.seed_lo, case.seed_hi)
    flt = case.aurafilter if case.aurafilter != 0 else 0x583
    slo, shi = case.seed_lo, case.seed_hi
    life, mana = case.cur_life, case.cur_mana
    mask = 0
    for idx, spec in enumerate(case.targets):
        dx = spec.x - case.caster_x
        dy = spec.y - case.caster_y
        if dx * dx + dy * dy > case.radius * case.radius:
            continue
        # FUN_0056b3e0
        if (flt & 0x1000) != 0:
            if spec.mode != 0xC:
                continue
        else:
            if spec.mode in (0, 0xC):
                continue
        if (flt & 0x100) and spec.in_town:
            continue
        # FUN_0056b7e0 check_no_aura = 1
        if spec.no_aura:
            continue
        # FUN_006456d0
        if spec.mode != 0xC or spec.hidden or not spec.corpse_sel:
            continue
        roll, slo, shi = lcg_step_100(slo, shi)
        if roll < case.chance:
            mask |= 1 << idx
            life = min(case.max_life, life + (case.life_gain << 8))
            mana = min(case.max_mana, mana + (case.mana_gain << 8))
    return CaseResult(1, mask, life, mana, slo, shi)


def check_all(results: dict[str, CaseResult], *, mutator=None):
    for case in CASES:
        got = results[case.name]
        want = mutator(case, model(case)) if mutator else model(case)
        if got != want:
            raise AssertionError(f"{case.name}:\n  got  {got}\n  want {want}")


def mutation_check(results: dict[str, CaseResult]):
    mutations = (
        (
            "redeem_non_corpse_sel",
            lambda c, w: CaseResult(w.ret, w.redeemed_mask | 2, w.life_after, w.mana_after, w.seed_lo_after, w.seed_hi_after)
            if c.name == "skip_non_corpse_sel_and_shattered_no_roll" else w,
        ),
        (
            "redeem_no_aura_corpse",
            lambda c, w: CaseResult(w.ret, w.redeemed_mask | 2, w.life_after, w.mana_after, w.seed_lo_after, w.seed_hi_after)
            if c.name == "skip_no_aura_corpse_no_roll" else w,
        ),
        (
            "redeem_in_town",
            lambda c, w: CaseResult(w.ret, 1, w.life_after, w.mana_after, w.seed_lo_after, w.seed_hi_after)
            if c.name == "caster_in_town_skips_walk_and_rolls" else w,
        ),
        (
            "redeem_at_zero_radius",
            lambda c, w: CaseResult(w.ret, 1, w.life_after, w.mana_after, w.seed_lo_after, w.seed_hi_after)
            if c.name == "zero_radius_skips_all_no_roll" else w,
        ),
        (
            "skip_ally_corpse",
            lambda c, w: CaseResult(w.ret, 0, c.cur_life, c.cur_mana, c.seed_lo, c.seed_hi)
            if c.name == "ally_corpse_still_redeemed_0x1102" else w,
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
    print("// Stock game.exe 1.14d, FUN_005d0e90 / FUN_005d0d70 / FUN_006456d0; generated by tools/emu/redemption.py --inc.")
    print("// name, radius, aurafilter, caster_in_town, chance, life_gain, mana_gain,")
    print("// cur_life, max_life, cur_mana, max_mana, seed_lo, seed_hi,")
    print("// target_count, { {dx, dy, mode, corpse_sel, no_aura, hidden, ally} x 3 },")
    print("// want_redeemed_mask, want_life_after, want_mana_after, want_seed_lo, want_seed_hi")
    for case in CASES:
        res = results[case.name]
        t_entries = []
        for idx in range(3):
            if idx < len(case.targets):
                t = case.targets[idx]
                t_entries.append(
                    f"{{ {t.x - case.caster_x}, {t.y - case.caster_y}, {t.mode}, "
                    f"{t.corpse_sel}, {t.no_aura}, {t.hidden}, {t.ally} }}"
                )
            else:
                t_entries.append("{ 0, 0, 12, 1, 0, 0, 0 }")
        t_str = ", ".join(t_entries)
        print(
            f'    {{ "{case.name}", {case.radius}, {case.aurafilter}u, {case.caster_in_town}, '
            f"{case.chance}, {case.life_gain}, {case.mana_gain}, "
            f"{case.cur_life}, {case.max_life}, {case.cur_mana}, {case.max_mana}, "
            f"{case.seed_lo}u, {case.seed_hi}u, {len(case.targets)}, {{ {t_str} }}, "
            f"{res.redeemed_mask}u, {res.life_after}, {res.mana_after}, "
            f"{res.seed_lo_after}u, {res.seed_hi_after}u }},"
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
