# SPDX-License-Identifier: GPL-3.0-or-later
"""Sacrifice's server do (FUN_005ce8e0, srvdofunc 64) + native FUN_0057d4f0 resolve.

    uv run python sacrifice_do.py
    uv run python sacrifice_do.py --mutation-check
    uv run python sacrifice_do.py --inc > ../../tests/sacrifice_do_cases.inc

# gaps-runs: FUN_005ce8e0 FUN_0057d4f0 FUN_0057ca80 FUN_0057d690 FUN_0057c9f0 FUN_00483360

Runs game.exe 1.14d's own FUN_005ce8e0, FUN_0057d4f0, FUN_0057ca80, FUN_0057d690,
FUN_0057c9f0, FUN_0044be50, FUN_00451f50, FUN_00483360, and FUN_00681ef0 in Unicorn.

Key behaviors verified directly from game.exe 1.14d:
1. FUN_005ce8e0 looks up the pre-built hit record via FUN_0057d690(caster, target)
   (0x5ce934); with no record it returns 1 immediately (no self-damage, no hit).
2. Self-damage is computed in 256ths BEFORE FUN_0057d4f0 runs:
   capped = min(record->physical, target->life) (signed 256ths, 0x5ce95b..0x5ce984)
   self_dmg = MulDiv(capped, eval_calc(calc2), 100) (FUN_00483360, 0x5ce9a3).
3. Self-damage is applied via FUN_0057c6c0(game, caster, caster, reduce=0, &self_dmg)
   (dmg_flags=0x1000, result_flags=0, physical=total=self_dmg) followed by
   FUN_0057cee0 BEFORE FUN_0057d4f0 is called:
   - If self_dmg takes caster life below 0x100 (1 whole point), caster dies
     (mode becomes 0 = DT) BEFORE FUN_0057d4f0 runs.
   - Native FUN_0057d4f0 (0x57d5a8) then sees caster->mode == 0 on a hit record
     and ABORTS without damaging the target, without life leech, and without
     dropping the hit record!
   - If caster survives and target moved out of reach (FUN_00622c40 == 0), caster
     STILL paid self_dmg, while native FUN_0057d4f0 drops the record without
     damaging the target.
   - If caster survives and target is in reach, caster paid self_dmg FIRST, then
     native FUN_0057d4f0 damages the target (allowing life leech to heal back from
     post-Sacrifice life) and drops the hit record.
"""
import argparse
import sys
from dataclasses import dataclass

from unicorn.x86_const import UC_X86_REG_EDX

import emu

# Native functions executed in Unicorn
SACRIFICE_DO = 0x5CE8E0
RESOLVE_HIT = 0x57D4F0
HIT_ADD = 0x57CA80
HIT_FIND = 0x57D690
HIT_DROP = 0x57C9F0
MULDIV = 0x483360

DATATABLES_PTR = 0x744304

# Hooked engine boundaries
ALLOC = 0x40B430
FREE = 0x40B480
GET_TARGET = 0x553540
GET_STAT = 0x625480
EVAL_CALC = 0x646CA0
APPLY_DMG = 0x57C6C0
FINISH_DMG = 0x57CEE0
IN_REACH = 0x622C40
PLAY_OVERLAY = 0x621E40
WEAPON_HIT_CLASS = 0x623C20
POST_HIT = 0x57D3D0
UNIT_EVENT = 0x5C0C30
ON_HIT_HOOK = 0x5D10C0

SKILL_STRIDE = 0x23C
SACRIFICE_ID = 96
EXPR_CALC2 = 2002
N_SKILLS = 360


@dataclass(frozen=True)
class Case:
    name: str
    skill_id: int = SACRIFICE_ID
    level: int = 5
    has_target: int = 1
    has_record: int = 1
    record_hit: int = 1
    record_phys_fine: int = 200 << 8
    in_reach: int = 1
    calc2_pct: int = 8
    caster_life_fine: int = 500 << 8
    target_life_fine: int = 1000 << 8


@dataclass(frozen=True)
class Outcome:
    ret: int
    self_dmg_called: int
    self_dmg_fine: int
    self_dmg_flags: int
    self_dmg_reduce: int
    caster_died: int
    caster_life_after: int
    target_dmg_called: int
    records_left: int


def mul_div_ref(val: int, num: int, den: int) -> int:
    num64 = val * num
    if den == 0:
        return 0
    q = abs(num64) // abs(den)
    return -q if (num64 < 0) ^ (den < 0) else q


def model(c: Case, mutate: str | None = None) -> Outcome:
    if c.skill_id < 0 or c.skill_id >= N_SKILLS:
        return Outcome(0, 0, 0, 0, -1, 0, c.caster_life_fine, 0, c.has_record)
    if not c.has_target:
        return Outcome(0, 0, 0, 0, -1, 0, c.caster_life_fine, 0, c.has_record)
    if not c.has_record:
        return Outcome(1, 0, 0, 0, -1, 0, c.caster_life_fine, 0, 0)

    # Self-damage runs BEFORE FUN_0057d4f0 (unless mutated to run after reach / after target hit)
    if mutate == "skip_self_when_out_of_reach" and not c.in_reach:
        return Outcome(1, 0, 0, 0, -1, 0, c.caster_life_fine, 0, 0)

    phys = c.record_phys_fine
    if mutate == "no_target_life_cap":
        capped = phys
    elif mutate == "truncate_target_life_whole":
        capped = min(phys, (c.target_life_fine >> 8) << 8)
    else:
        capped = min(phys, c.target_life_fine)

    self_dmg = mul_div_ref(capped, c.calc2_pct, 100)
    life = c.caster_life_fine
    died = 0
    if self_dmg > 0:
        life -= self_dmg
        if life < 0x100:
            life = 0
            died = 1

    # Native FUN_0057d4f0:
    if not c.in_reach:
        # 0x57d58b -> 0x57d678: drops record, no target hit
        return Outcome(1, 1, self_dmg, 0x1000, 0, died, life, 0, 0)

    if c.record_hit:
        if died and mutate != "hit_target_even_if_caster_died":
            # 0x57d5a8: caster->mode == 0 (DT) -> returns without hitting target OR dropping record!
            return Outcome(1, 1, self_dmg, 0x1000, 0, died, life, 0, 1)
        target_hit = 1
    else:
        target_hit = 0

    if mutate == "keep_record_after_resolve":
        records_left = 1
    else:
        records_left = 0

    return Outcome(1, 1, self_dmg, 0x1000, 0, died, life, target_hit, records_left)


class SacrificeOracle:
    def __init__(self, exe: str | None = None):
        e = self.e = emu.Emu(exe)
        self.game_addr = e.alloc(0x200)
        self.caster_addr = e.alloc(0x100)
        self.target_addr = e.alloc(0x100)
        self.record_addr = e.alloc(0x70)
        self.dt_addr = e.alloc(0xC10)
        self.skills_addr = e.alloc(N_SKILLS * SKILL_STRIDE)

        e.w32(DATATABLES_PTR, self.dt_addr)
        dt = e.view("data_tables", self.dt_addr)
        dt.skills = self.skills_addr
        dt.skill_count = N_SKILLS

        self.game = e.view("game", self.game_addr)
        self.game.pool = 0x5EED
        self.caster = e.view("unit", self.caster_addr)
        self.target = e.view("unit", self.target_addr)
        self.dmg_rec = e.view("damage", self.record_addr)

        self.live_nodes: set[int] = set()
        self.spare_nodes: list[int] = []
        self.case: Case | None = None
        self.state: dict = {}

        e.hook(ALLOC, self._alloc, 3)
        e.hook(FREE, self._free, 3)
        e.hook(GET_TARGET, self._get_target, 2)
        e.hook(GET_STAT, self._get_stat, 3)
        e.hook(EVAL_CALC, self._eval_calc, 4)
        e.hook(APPLY_DMG, self._apply_dmg, 3)
        e.hook(FINISH_DMG, self._finish_dmg, 2)
        e.hook(IN_REACH, self._in_reach, 3)
        e.hook(PLAY_OVERLAY, self._noop, 3)
        e.hook(WEAPON_HIT_CLASS, self._noop, 0)
        e.hook(POST_HIT, self._noop, 2)
        e.hook(UNIT_EVENT, self._noop, 3)
        e.hook(ON_HIT_HOOK, self._noop, 2)

    def _noop(self, e):
        return 0

    def _alloc(self, e):
        size = e.mu.reg_read(UC_X86_REG_EDX)
        assert size == 0x88, f"unexpected alloc size {size:#x}"
        node = self.spare_nodes.pop() if self.spare_nodes else e.alloc(0x88)
        e.mu.mem_write(node, b"\x00" * 0x88)
        self.live_nodes.add(node)
        return node

    def _free(self, e):
        node = e.mu.reg_read(UC_X86_REG_EDX)
        assert node in self.live_nodes, f"freeing non-live node {node:#x}"
        self.live_nodes.discard(node)
        self.spare_nodes.append(node)
        return 1

    def _get_target(self, e):
        return self.target_addr if self.case.has_target else 0

    def _get_stat(self, e):
        unit, stat_id = e.arg(0), e.arg(1)
        assert stat_id == 6, f"unexpected stat_id {stat_id}"
        if unit == self.target_addr:
            return self.case.target_life_fine
        if unit == self.caster_addr:
            return self.state["caster_life"]
        raise AssertionError(f"unexpected unit {unit:#x}")

    def _eval_calc(self, e):
        assert e.arg(1) == EXPR_CALC2
        return self.case.calc2_pct

    def _in_reach(self, e):
        assert e.arg(0) == self.caster_addr
        assert e.arg(1) == self.target_addr
        return self.case.in_reach

    def _apply_dmg(self, e):
        attacker = e.mu.reg_read(UC_X86_REG_EDX)
        defender = e.arg(0)
        reduce_flag = e.arg(1)
        rec_ptr = e.arg(2)
        rec = e.view("damage", rec_ptr)
        if attacker == self.caster_addr and defender == self.caster_addr:
            # Self-damage from FUN_005ce8e0 (0x5ce9bc)
            assert self.state["target_dmg_called"] == 0, "self-damage must precede target damage"
            assert rec.physical == rec.total
            assert (rec.flags & 0xFFFF) == 0
            self.state["self_dmg_called"] = 1
            self.state["self_dmg_fine"] = rec.total
            self.state["self_dmg_flags"] = rec.dmg_flags
            self.state["self_dmg_reduce"] = reduce_flag
            if rec.total > 0:
                self.state["caster_life"] -= rec.total
                if self.state["caster_life"] < 0x100:
                    self.state["caster_life"] = 0
                    # FUN_0057c6c0 sets result_flags |= 2 (kill bit) at 0x57c93d
                    rec.flags = rec.flags | 2
        elif attacker == self.caster_addr and defender == self.target_addr:
            # Target hit from native FUN_0057d4f0 (0x57d5c7)
            self.state["target_dmg_called"] = 1
        else:
            raise AssertionError(f"unexpected apply_dmg {attacker:#x} -> {defender:#x}")
        return 0

    def _finish_dmg(self, e):
        defender = e.arg(0)
        rec_ptr = e.arg(1)
        rec = e.view("damage", rec_ptr)
        if defender == self.caster_addr and (rec.flags & 2):
            # FUN_0057cee0 (0x57d2e4 -> 0x580a70) sets caster mode to 0 (kModeDT)
            self.caster.mode = 0
            self.state["caster_died"] = 1
        return 0

    def run(self, c: Case) -> Outcome:
        e = self.e
        self.case = c
        self.spare_nodes.extend(self.live_nodes)
        self.live_nodes.clear()
        self.state = {
            "self_dmg_called": 0,
            "self_dmg_fine": 0,
            "self_dmg_flags": 0,
            "self_dmg_reduce": -1,
            "caster_life": c.caster_life_fine,
            "caster_died": 0,
            "target_dmg_called": 0,
        }

        self.caster.type = 0
        self.caster.id = 1
        self.caster.mode = 7  # A1 attack mode (alive)
        self.caster.hit_records = 0

        self.target.type = 1
        self.target.id = 42
        self.target.mode = 1  # NU neutral mode (alive)

        if 0 <= c.skill_id < N_SKILLS:
            sk = e.view("skill", self.skills_addr + c.skill_id * SKILL_STRIDE)
            sk.calc2 = EXPR_CALC2

        if c.has_record:
            e.mu.mem_write(self.record_addr, b"\x00" * 0x70)
            self.dmg_rec.flags = 1 if c.record_hit else 0
            self.dmg_rec.physical = c.record_phys_fine
            self.dmg_rec.total = c.record_phys_fine
            e.call(
                HIT_ADD,
                self.record_addr,
                ecx=self.game_addr,
                regs={"eax": self.target_addr, "ebx": self.caster_addr},
            )

        ret = e.call(SACRIFICE_DO, c.skill_id, c.level, ecx=self.game_addr, edx=self.caster_addr)
        found = e.call(HIT_FIND, ecx=self.caster_addr, edx=self.target_addr)

        return Outcome(
            ret=ret,
            self_dmg_called=self.state["self_dmg_called"],
            self_dmg_fine=self.state["self_dmg_fine"],
            self_dmg_flags=self.state["self_dmg_flags"],
            self_dmg_reduce=self.state["self_dmg_reduce"],
            caster_died=self.state["caster_died"],
            caster_life_after=self.state["caster_life"],
            target_dmg_called=self.state["target_dmg_called"],
            records_left=1 if found != 0 else 0,
        )


def build_cases() -> list[Case]:
    return [
        # 1. Normal hit, caster survives: 8% of 200<<8 = 4096 (16 whole), target hit, record dropped
        Case("normal_hit_survives", record_phys_fine=200 << 8, target_life_fine=1000 << 8,
             caster_life_fine=500 << 8, calc2_pct=8),
        # 2. Target life caps physical damage (record 500<<8, target has 100<<8 -> 8% of 100<<8)
        Case("capped_at_target_life", record_phys_fine=500 << 8, target_life_fine=100 << 8,
             caster_life_fine=500 << 8, calc2_pct=8),
        # 3. Fractional target life (256ths) preserved in cap and MulDiv: (100<<8)+150 = 25750, 8% = 2060
        Case("fractional_target_life_cap", record_phys_fine=500 << 8, target_life_fine=(100 << 8) + 150,
             caster_life_fine=500 << 8, calc2_pct=8),
        # 4. Fractional physical damage (256ths) preserved in MulDiv: 25750 * 8 / 100 = 2060
        Case("fractional_phys_muldiv", record_phys_fine=(100 << 8) + 150, target_life_fine=1000 << 8,
             caster_life_fine=500 << 8, calc2_pct=8),
        # 5. CRITICAL: Sacrifice kills caster BEFORE target hit -> caster_died=1, target_dmg_called=0, record NOT dropped!
        Case("self_kill_aborts_target_hit", record_phys_fine=500 << 8, target_life_fine=1000 << 8,
             caster_life_fine=40 << 8, calc2_pct=8),
        # 6. Exact survival edge: 41<<8 - 40<<8 = 256 (0x100 -> survives!)
        Case("exact_survival_256", record_phys_fine=500 << 8, target_life_fine=1000 << 8,
             caster_life_fine=41 << 8, calc2_pct=8),
        # 7. Sub-1-point death threshold: (41<<8)-1 - 40<<8 = 255 (< 0x100 -> dies, aborts target hit!)
        Case("sub_one_point_death_255", record_phys_fine=500 << 8, target_life_fine=1000 << 8,
             caster_life_fine=(41 << 8) - 1, calc2_pct=8),
        # 8. Target walked out of reach mid-swing: caster STILL pays self-damage, record dropped, no target hit!
        Case("out_of_reach_still_pays_self_dmg", record_phys_fine=200 << 8, target_life_fine=1000 << 8,
             caster_life_fine=500 << 8, in_reach=0, calc2_pct=8),
        # 9. Out of reach + lethal self-damage: caster dies AND record dropped (reach fails at 0x57d58b before 0x57d5a8!)
        Case("out_of_reach_lethal_self_dmg", record_phys_fine=500 << 8, target_life_fine=1000 << 8,
             caster_life_fine=40 << 8, in_reach=0, calc2_pct=8),
        # 10. Missed pre-built record (flags=0, phys=0): 0 self-damage, no target hit, record dropped
        Case("missed_record_zero_self_dmg", record_hit=0, record_phys_fine=0,
             caster_life_fine=500 << 8, calc2_pct=8),
        # 11. Physical immune target (hit=1, phys=0): 0 self-damage, target hit still resolves, record dropped
        Case("phys_immune_zero_self_dmg", record_hit=1, record_phys_fine=0,
             caster_life_fine=500 << 8, calc2_pct=8),
        # 12. No pre-built hit record: returns 1 immediately, 0 self-damage, 0 target damage
        Case("no_hit_record_noop", has_record=0, caster_life_fine=500 << 8, calc2_pct=8),
        # 13. Zero calc2 percent: 0 self-damage, target still hit
        Case("calc2_zero_no_self_dmg", record_phys_fine=200 << 8, calc2_pct=0),
        # 14. Invalid skill id / null target
        Case("invalid_skill_id", skill_id=N_SKILLS),
        Case("null_target", has_target=0),
    ]


def emit_inc(cases: list[Case], results: list[Outcome]) -> None:
    print("// Generated by tools/emu/sacrifice_do.py --inc (game.exe 1.14d FUN_005ce8e0 / FUN_0057d4f0).")
    print("struct SacrificeDoCase {")
    print("    const char* name;")
    print("    int has_record, record_hit, record_phys_fine, in_reach, calc2_pct;")
    print("    int caster_life_fine, target_life_fine;")
    print("    int want_self_dmg_fine, want_caster_died, want_caster_life_after;")
    print("    int want_target_dmg_called, want_records_left;")
    print("};")
    print("inline constexpr SacrificeDoCase kSacrificeDoCases[] = {")
    for c, o in zip(cases, results, strict=True):
        if not c.has_target or c.skill_id != SACRIFICE_ID:
            continue
        print(
            f'    {{ "{c.name}", {c.has_record}, {c.record_hit}, {c.record_phys_fine}, '
            f'{c.in_reach}, {c.calc2_pct}, {c.caster_life_fine}, {c.target_life_fine}, '
            f'{o.self_dmg_fine}, {o.caster_died}, {o.caster_life_after}, '
            f'{o.target_dmg_called}, {o.records_left} }},'
        )
    print("};")


MUTATIONS = (
    "skip_self_when_out_of_reach",
    "no_target_life_cap",
    "truncate_target_life_whole",
    "hit_target_even_if_caster_died",
    "keep_record_after_resolve",
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=None)
    ap.add_argument("--mutation-check", action="store_true")
    ap.add_argument("--inc", action="store_true")
    args = ap.parse_args()

    oracle = SacrificeOracle(args.exe)
    cases = build_cases()
    results = []
    mismatches = 0
    for c in cases:
        got = oracle.run(c)
        want = model(c)
        results.append(got)
        if got != want:
            mismatches += 1
            print(f"MISMATCH {c.name}:\n  game={got}\n  want={want}", file=sys.stderr)

    if args.inc:
        if mismatches:
            return 1
        emit_inc(cases, results)
        return 0

    print(f"{'PASS' if mismatches == 0 else 'FAIL'} {len(cases) - mismatches}/{len(cases)} "
          f"(9 native functions: FUN_005ce8e0, FUN_0057d4f0, FUN_0057ca80, FUN_0057d690, "
          f"FUN_0057c9f0, FUN_0044be50, FUN_00451f50, FUN_00483360, FUN_00681ef0)")
    if mismatches:
        return 1

    if args.mutation_check:
        killed = 0
        for m in MUTATIONS:
            diffs = sum(1 for c, g in zip(cases, results, strict=True) if model(c, mutate=m) != g)
            print(f"  mutation {m}: {diffs} diffs -> {'KILLED' if diffs else 'SURVIVED'}")
            if diffs:
                killed += 1
        print(f"MUTATION {'PASS' if killed == len(MUTATIONS) else 'FAIL'} {killed}/{len(MUTATIONS)}")
        if killed != len(MUTATIONS):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
