# SPDX-License-Identifier: GPL-3.0-or-later
"""Conversion's server do (FUN_005d0350, srvdofunc 79) and gate (FUN_005d02b0).

    uv run python conversion_do.py
    uv run python conversion_do.py --mutation-check
    uv run python conversion_do.py --inc > ../../tests/conversion_do_cases.inc

# gaps-runs: FUN_005d0350 FUN_005d02b0 FUN_0057ca80 FUN_0057d690 FUN_0057c9f0 FUN_0063ee90 FUN_0045c390 FUN_00483360

Runs game.exe 1.14d's own FUN_005d0350, FUN_005d02b0, FUN_0057ca80, FUN_0057d690,
FUN_0057c9f0, FUN_0044be50, FUN_00451f50, FUN_0063ee90, FUN_0045c390 and
FUN_00483360 in Unicorn.

Key behaviors verified against game.exe 1.14d:
1. FUN_005d0350 looks up the pre-built hit record via FUN_0057d690(caster, target)
   (0x5d03b4) and calls FUN_005d02b0 whenever a record exists — it does NOT test
   record->flags & 1 (hit bit), so even a missed pre-built record rolls conversion.
2. When FUN_005d02b0 returns 1 AND auratargetstate is valid (0 <= state < nStates),
   FUN_005d0350 jumps to 0x5d040d and SKIPS FUN_0057d4f0 completely: zero damage
   is dealt, hit records are NOT dropped, alignment becomes 2, caster's target is
   cleared (FUN_00620c10), duration is max(frame + auralen, frame + 1), an existing
   state node has its expiry updated via FUN_006260b0, and mlvl > clvl scales life
   and max life by MulDiv(whole, clvl, mlvl) << 8 (clamped >= 1 in 256ths).
3. Otherwise (no hit record, ineligible target, rand(100) >= calc1, or invalid
   auratargetstate), FUN_005d0350 falls through to FUN_0057d4f0(game, caster,
   target, 0) at 0x5d03fa, which resolves and drops the pair's hit records.
"""
import argparse
import sys
from dataclasses import dataclass

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

# Native functions executed in Unicorn
CONV_DO = 0x5D0350
CONV_ROLL = 0x5D02B0
CONV_END_CB = 0x5D01A0
HIT_ADD = 0x57CA80
HIT_FIND = 0x57D690
HIT_DROP = 0x57C9F0
IS_HIRELING = 0x63EE90
UNIT_RNG = 0x45C390
MULDIV = 0x483360

# Global pointer to sgptDataTables
DATATABLES_PTR = 0x744304

# Hooked engine functions
ALLOC = 0x40B430
FREE = 0x40B480
GET_TARGET = 0x553540
GET_ALIGN = 0x6259B0
SWAPS_AI = 0x56E2F0
EVAL_CALC = 0x646CA0
RESOLVE_HIT = 0x57D4F0
FIND_STATE = 0x6256B0
ALLOC_LIST = 0x6251F0
SET_LIST_STATE = 0x6252D0
SET_LIST_CB = 0x625CE0
LINK_LIST = 0x626E10
SET_UNIT_STATE = 0x639DB0
SET_LIST_EXPIRE = 0x6260B0
SCHED_EVENT = 0x5417D0
DISMOUNT = 0x56E580
SET_ALIGN = 0x5543B0
MOVE_LIST = 0x5B1900
CLEAR_TARGET = 0x620C10
FIND_FLAG_LIST = 0x625760
UNLINK_LIST = 0x6277E0
FREE_LIST = 0x626CD0
GET_STAT = 0x625480
GET_MAX_LIFE = 0x625D10
SET_LIST_STAT = 0x627150
SET_BASE_STAT = 0x627260

SKILL_STRIDE = 0x23C
CONVERSION_ID = 116
STATE_CONVERSION = 0x35
STATE_OWN_LIFE = 0x6D
EXPR_CALC1 = 1001
EXPR_AURALEN = 1002
N_STATES = 200
N_SKILLS = 360


@dataclass(frozen=True)
class Case:
    name: str
    skill_id: int = CONVERSION_ID
    level: int = 5
    has_target: int = 1
    has_record: int = 1
    record_hit: int = 1
    target_type: int = 1
    target_class: int = 20          # fallen1 (not a hireling)
    target_align: int = 0
    swaps_ai: int = 1
    auratargetstate: int = STATE_CONVERSION
    chance: int = 50
    auralen: int = 400
    frame: int = 1000
    seed_low: int = 12345
    seed_high: int = 666
    already_conv_state: int = 0
    already_own_state: int = 0
    flag8_count: int = 2
    caster_level: int = 24
    target_level: int = 40
    target_life_fine: int = 300 << 8
    target_max_fine: int = 400 << 8


@dataclass(frozen=True)
class Outcome:
    ret: int
    converted: int
    dmg_called: int
    records_left: int
    seed_low: int
    seed_high: int
    state_applied: int
    new_list_alloc: int
    expiry: int
    callback: int
    align_set: int
    target_cleared: int
    flag8_removed: int
    scaled: int
    new_level: int
    new_life_fine: int
    new_max_fine: int
    saved_level: int
    saved_max_whole: int


def step_rng(low: int, high: int) -> tuple[int, int, int]:
    prod = low * 0x6AC690C5 + high
    new_low = prod & 0xFFFFFFFF
    new_high = (prod >> 32) & 0xFFFFFFFF
    return new_low, new_high, new_low


def mul_div_ref(val: int, num: int, den: int) -> int:
    # FUN_00483360: 64-bit truncating signed division (int64(val) * num) / den
    num64 = val * num
    if den == 0:
        return 0
    q = abs(num64) // abs(den)
    return -q if (num64 < 0) ^ (den < 0) else q


def model(c: Case, mutate: str | None = None) -> Outcome:
    low, high = c.seed_low & 0xFFFFFFFF, c.seed_high & 0xFFFFFFFF
    if c.skill_id < 0 or c.skill_id >= N_SKILLS:
        return Outcome(0, 0, 0, c.has_record, low, high, -1, 0, 0, 0, -1, 0, 0, 0,
                       c.target_level, c.target_life_fine, c.target_max_fine, 0, 0)
    if not c.has_target:
        return Outcome(0, 0, 0, c.has_record, low, high, -1, 0, 0, 0, -1, 0, 0, 0,
                       c.target_level, c.target_life_fine, c.target_max_fine, 0, 0)

    # 0x5d03b4: check hit record presence (NOT record_hit unless mutated)
    can_check = bool(c.has_record)
    if mutate == "gate_on_hit_bit":
        can_check = bool(c.has_record and c.record_hit)

    conv_ok = 0
    if can_check:
        is_hireling = c.target_type == 1 and c.target_class in (0x10F, 0x152, 0x167, 0x230, 0x231)
        if mutate == "skip_hireling_check":
            is_hireling = False
        if (not is_hireling and c.target_type == 1 and c.target_align == 0 and c.swaps_ai):
            low, high, draw = step_rng(low, high)
            roll = draw % 100
            if mutate == "roll_le_instead_of_lt":
                conv_ok = 1 if roll <= c.chance else 0
            else:
                conv_ok = 1 if roll < c.chance else 0

    state_valid = 0 <= c.auratargetstate < N_STATES
    if mutate == "skip_state_bounds":
        state_valid = True

    if not (state_valid and conv_ok):
        # Fall through to FUN_0057d4f0 (resolves & drops hit records)
        return Outcome(1, 0, 1, 0, low, high, -1, 0, 0, 0, -1, 0, 0, 0,
                       c.target_level, c.target_life_fine, c.target_max_fine, 0, 0)

    # Conversion succeeded (0x5d040d) — SKIPS FUN_0057d4f0 (unless mutated)
    dmg_called = 1 if mutate == "deal_damage_on_convert" else 0
    records_left = 0 if mutate == "deal_damage_on_convert" else c.has_record

    expiry = c.frame + c.auralen
    if mutate != "skip_auralen_floor" and expiry <= c.frame + 1:
        expiry = c.frame + 1

    new_list_alloc = 0 if c.already_conv_state else 1
    callback = 0 if c.already_conv_state else CONV_END_CB

    new_level = c.target_level
    new_life_fine = c.target_life_fine
    new_max_fine = c.target_max_fine
    saved_level = 0
    saved_max_whole = 0
    scaled = 0
    if c.target_level != 0 and c.caster_level < c.target_level and not c.already_own_state:
        scaled = 1
        saved_level = c.target_level
        whole_life = c.target_life_fine >> 8
        whole_max = c.target_max_fine >> 8
        saved_max_whole = whole_max
        scaled_life = mul_div_ref(whole_life, c.caster_level, c.target_level) << 8
        scaled_max = mul_div_ref(whole_max, c.caster_level, c.target_level) << 8
        if scaled_max < 1:
            scaled_max = 1
        if scaled_life <= 1:
            scaled_life = 1
        if scaled_life >= scaled_max:
            scaled_life = scaled_max
        new_level = c.caster_level
        new_life_fine = scaled_life
        new_max_fine = scaled_max

    return Outcome(1, 1, dmg_called, records_left, low, high,
                   c.auratargetstate, new_list_alloc, expiry, callback, 2, 1,
                   c.flag8_count, scaled, new_level, new_life_fine, new_max_fine,
                   saved_level, saved_max_whole)


class ConversionOracle:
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
        dt.state_count = N_STATES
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
        e.hook(GET_ALIGN, self._get_align, 1)
        e.hook(SWAPS_AI, self._swaps_ai, 0)
        e.hook(EVAL_CALC, self._eval_calc, 4)
        e.hook(RESOLVE_HIT, self._resolve_hit, 2)
        e.hook(FIND_STATE, self._find_state, 2)
        e.hook(ALLOC_LIST, self._alloc_list, 5)
        e.hook(SET_LIST_STATE, self._set_list_state, 2)
        e.hook(SET_LIST_CB, self._set_list_cb, 2)
        e.hook(LINK_LIST, self._link_list, 3)
        e.hook(SET_UNIT_STATE, self._set_unit_state, 3)
        e.hook(SET_LIST_EXPIRE, self._set_list_expire, 2)
        e.hook(SCHED_EVENT, self._sched_event, 4)
        e.hook(DISMOUNT, self._dismount, 0)
        e.hook(SET_ALIGN, self._set_align, 1)
        e.hook(MOVE_LIST, self._move_list, 2)
        e.hook(CLEAR_TARGET, self._clear_target, 2)
        e.hook(FIND_FLAG_LIST, self._find_flag_list, 2)
        e.hook(UNLINK_LIST, self._unlink_list, 2)
        e.hook(FREE_LIST, self._free_list, 1)
        e.hook(GET_STAT, self._get_stat, 3)
        e.hook(GET_MAX_LIFE, self._get_max_life, 1)
        e.hook(SET_LIST_STAT, self._set_list_stat, 4)
        e.hook(SET_BASE_STAT, self._set_base_stat, 4)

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

    def _get_align(self, e):
        assert e.arg(0) == self.target_addr
        return self.case.target_align

    def _swaps_ai(self, e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == self.target_addr
        assert e.mu.reg_read(UC_X86_REG_EDX) == 0xB
        return self.case.swaps_ai

    def _eval_calc(self, e):
        expr_id = e.arg(1)
        if expr_id == EXPR_CALC1:
            return self.case.chance
        if expr_id == EXPR_AURALEN:
            return self.case.auralen
        raise AssertionError(f"unexpected expr_id {expr_id}")

    def _resolve_hit(self, e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == self.game_addr
        assert e.mu.reg_read(UC_X86_REG_EDX) == self.caster_addr
        assert e.arg(0) == self.target_addr
        self.state["dmg_called"] = 1
        return 0

    def _find_state(self, e):
        st = e.arg(1)
        if st == self.case.auratargetstate:
            return 0xCAFE0001 if self.case.already_conv_state else 0
        if st == STATE_OWN_LIFE:
            return 0xCAFE0002 if self.case.already_own_state else 0
        return 0

    def _alloc_list(self, e):
        flags = e.arg(1)
        if flags == 0x802:
            self.state["new_list_alloc"] += 1
            return 0xBEEF0001
        return 0xBEEF0002

    def _set_list_state(self, e):
        lst, st = e.arg(0), e.arg(1)
        if lst == 0xBEEF0001:
            self.state["state_applied"] = st
        return 0

    def _set_list_cb(self, e):
        lst, cb = e.arg(0), e.arg(1)
        if lst == 0xBEEF0001:
            self.state["callback"] = cb
        return 0

    def _link_list(self, e):
        return 0

    def _set_unit_state(self, e):
        self.state["state_applied"] = e.arg(1)
        return 0

    def _set_list_expire(self, e):
        self.state["expiry"] = e.arg(1)
        self.state["converted"] = 1
        if self.state["state_applied"] < 0:
            self.state["state_applied"] = self.case.auratargetstate
        return 0

    def _sched_event(self, e):
        assert e.arg(0) == 0xC
        assert e.arg(1) == self.state["expiry"]
        return 0

    def _dismount(self, e):
        return 0

    def _set_align(self, e):
        self.state["align_set"] = e.mu.reg_read(UC_X86_REG_EDX) & 0xFF
        return 0

    def _move_list(self, e):
        return 0

    def _clear_target(self, e):
        assert e.arg(0) == self.caster_addr
        assert e.arg(1) == 0
        self.state["target_cleared"] = 1
        return 0

    def _find_flag_list(self, e):
        assert e.arg(1) == 8
        if self.state["flag8_left"] > 0:
            return 0xF8000000 + self.state["flag8_left"]
        return 0

    def _unlink_list(self, e):
        self.state["flag8_left"] -= 1
        self.state["flag8_removed"] += 1
        return 0

    def _free_list(self, e):
        return 0

    def _get_stat(self, e):
        unit, stat_id = e.arg(0), e.arg(1)
        if stat_id == 0xC:
            return self.case.caster_level if unit == self.caster_addr else self.case.target_level
        if stat_id == 6:
            return self.case.target_life_fine
        raise AssertionError(f"unexpected stat_id {stat_id}")

    def _get_max_life(self, e):
        assert e.arg(0) == self.target_addr
        return self.case.target_max_fine

    def _set_list_stat(self, e):
        stat_id, val = e.arg(1), e.arg(2)
        if stat_id == 0xB0:
            self.state["saved_level"] = val
        elif stat_id == 0xB1:
            self.state["saved_max_whole"] = val
        return 0

    def _set_base_stat(self, e):
        stat_id, val = e.arg(1), e.arg(2)
        self.state["scaled"] = 1
        if stat_id == 0xC:
            self.state["new_level"] = val
        elif stat_id == 6:
            self.state["new_life_fine"] = val
        elif stat_id == 7:
            self.state["new_max_fine"] = val
        return 0

    def run(self, c: Case) -> Outcome:
        e = self.e
        self.case = c
        self.spare_nodes.extend(self.live_nodes)
        self.live_nodes.clear()
        self.state = {
            "converted": 0,
            "dmg_called": 0,
            "state_applied": -1,
            "new_list_alloc": 0,
            "expiry": 0,
            "callback": 0,
            "align_set": -1,
            "target_cleared": 0,
            "flag8_left": c.flag8_count,
            "flag8_removed": 0,
            "scaled": 0,
            "new_level": c.target_level,
            "new_life_fine": c.target_life_fine,
            "new_max_fine": c.target_max_fine,
            "saved_level": 0,
            "saved_max_whole": 0,
        }

        self.game.frame = c.frame
        self.caster.type = 0
        self.caster.id = 1
        self.caster.seed_low = c.seed_low & 0xFFFFFFFF
        self.caster.seed_high = c.seed_high & 0xFFFFFFFF
        self.caster.hit_records = 0
        self.caster.flags = 0
        self.caster.unit_list = 4

        self.target.type = c.target_type
        setattr(self.target, "class", c.target_class)
        self.target.id = 42

        if 0 <= c.skill_id < N_SKILLS:
            sk = e.view("skill", self.skills_addr + c.skill_id * SKILL_STRIDE)
            sk.calc1 = EXPR_CALC1
            sk.auralencalc = EXPR_AURALEN
            sk.auratargetstate = c.auratargetstate & 0xFFFF

        # Attach pre-built hit record via native FUN_0057ca80
        if c.has_record:
            e.mu.mem_write(self.record_addr, b"\x00" * 0x70)
            self.dmg_rec.flags = 1 if c.record_hit else 0
            self.dmg_rec.physical = 50 << 8
            e.call(
                HIT_ADD,
                self.record_addr,
                ecx=self.game_addr,
                regs={"eax": self.target_addr, "ebx": self.caster_addr},
            )

        # Run native FUN_005d0350(ecx=game, edx=caster, skill_id, level)
        ret = e.call(CONV_DO, c.skill_id, c.level, ecx=self.game_addr, edx=self.caster_addr)

        # When FUN_0057d4f0 was reached, its real epilogue calls FUN_0057c9f0 to drop records
        if self.state["dmg_called"]:
            e.call(HIT_DROP, self.target_addr, ecx=self.game_addr, edx=self.caster_addr)

        # Check remaining hit record via native FUN_0057d690
        found = e.call(HIT_FIND, ecx=self.caster_addr, edx=self.target_addr)
        records_left = 1 if found != 0 else 0

        return Outcome(
            ret=ret,
            converted=self.state["converted"],
            dmg_called=self.state["dmg_called"],
            records_left=records_left,
            seed_low=self.caster.seed_low,
            seed_high=self.caster.seed_high,
            state_applied=self.state["state_applied"],
            new_list_alloc=self.state["new_list_alloc"],
            expiry=self.state["expiry"],
            callback=self.state["callback"],
            align_set=self.state["align_set"],
            target_cleared=self.state["target_cleared"],
            flag8_removed=self.state["flag8_removed"],
            scaled=self.state["scaled"],
            new_level=self.state["new_level"],
            new_life_fine=self.state["new_life_fine"],
            new_max_fine=self.state["new_max_fine"],
            saved_level=self.state["saved_level"],
            saved_max_whole=self.state["saved_max_whole"],
        )


def find_seed_for_roll(target_roll: int) -> int:
    for s in range(1, 100000):
        _, _, draw = step_rng(s, 666)
        if draw % 100 == target_roll:
            return s
    raise RuntimeError(f"no seed for roll {target_roll}")


def build_cases() -> list[Case]:
    s_0 = find_seed_for_roll(0)
    s_49 = find_seed_for_roll(49)
    s_50 = find_seed_for_roll(50)
    s_99 = find_seed_for_roll(99)
    return [
        # 1. Core bug: successful conversion on landed hit SKIPS damage (dmg_called=0, record kept)
        Case("convert_landed_hit_skips_dmg", record_hit=1, chance=50, seed_low=s_49),
        # 2. Core bug: successful conversion on MISSED hit record (flags&1 == 0) STILL converts!
        Case("convert_missed_record_still_converts", record_hit=0, chance=50, seed_low=s_0),
        # 3. Strict < boundary: roll == chance (50 == 50) FAILS conversion and deals damage!
        Case("roll_equal_chance_fails_deals_dmg", record_hit=1, chance=50, seed_low=s_50),
        # 4. Roll 99 vs chance 50 fails conversion and deals damage
        Case("roll_high_fails_deals_dmg", record_hit=1, chance=50, seed_low=s_99),
        # 5. Chance 0 never converts even on roll 0
        Case("chance_zero_fails", record_hit=1, chance=0, seed_low=s_0),
        # 6. Chance 100 converts even on roll 99
        Case("chance_100_converts", record_hit=1, chance=100, seed_low=s_99),
        # 7. No pre-built hit record: FUN_005d02b0 NOT called (seed unchanged), falls to FUN_0057d4f0
        Case("no_hit_record_skips_roll", has_record=0, chance=100, seed_low=s_0),
        # 8. Target align 1 (neutral): ineligible, seed unchanged, deals damage
        Case("align_neutral_ineligible", target_align=1, chance=100, seed_low=s_0),
        # 9. Target align 2 (already good): ineligible, seed unchanged, deals damage
        Case("align_good_ineligible", target_align=2, chance=100, seed_low=s_0),
        # 10. swaps_ai == 0 (boss/unique/champ/dead): ineligible, seed unchanged, deals damage
        Case("swaps_ai_false_ineligible", swaps_ai=0, chance=100, seed_low=s_0),
        # 11-15. Hireling classes rejected by FUN_0063ee90, seed unchanged, deals damage
        Case("hireling_rogue_0x10f", target_class=0x10F, chance=100, seed_low=s_0),
        Case("hireling_act2_0x152", target_class=0x152, chance=100, seed_low=s_0),
        Case("hireling_act3_0x167", target_class=0x167, chance=100, seed_low=s_0),
        Case("hireling_act5_0x230", target_class=0x230, chance=100, seed_low=s_0),
        Case("hireling_act5_0x231", target_class=0x231, chance=100, seed_low=s_0),
        # 16. Non-monster target (type 0 player): ineligible, seed unchanged, deals damage
        Case("player_target_ineligible", target_type=0, chance=100, seed_low=s_0),
        # 17. Invalid auratargetstate (-1): rolls RNG, then falls through to FUN_0057d4f0
        Case("invalid_state_neg1_falls_to_dmg", auratargetstate=-1, chance=100, seed_low=s_0),
        # 18. Out-of-range auratargetstate (>= nStates): rolls RNG, falls through to FUN_0057d4f0
        Case("invalid_state_oob_falls_to_dmg", auratargetstate=N_STATES, chance=100, seed_low=s_0),
        # 19. Already holding conversion state: updates expiry in place (no new list), skips dmg
        Case("existing_state_updates_expiry", already_conv_state=1, chance=100, seed_low=s_0, auralen=400),
        # 20. auralen <= 0 clamps expiry to frame + 1
        Case("auralen_zero_clamps_to_1", auralen=0, frame=1000, chance=100, seed_low=s_0),
        Case("auralen_neg_clamps_to_1", auralen=-50, frame=1000, chance=100, seed_low=s_0),
        # 21. Level scaling: mlvl <= clvl does NOT scale
        Case("mlvl_eq_clvl_no_scale", caster_level=40, target_level=40, chance=100, seed_low=s_0),
        Case("mlvl_lt_clvl_no_scale", caster_level=50, target_level=40, chance=100, seed_low=s_0),
        # 22. Level scaling: mlvl > clvl with fractional life drops fraction (sar 8 -> MulDiv -> shl 8)
        Case("mlvl_gt_clvl_scales_life", caster_level=24, target_level=40,
             target_life_fine=(300 << 8) + 200, target_max_fine=(400 << 8) + 150, chance=100, seed_low=s_0),
        # 23. Level scaling: tiny life clamps to 1/256th in game.exe (1, not 256)
        Case("mlvl_gt_clvl_tiny_life_clamp", caster_level=1, target_level=99,
             target_life_fine=10 << 8, target_max_fine=10 << 8, chance=100, seed_low=s_0),
        # 24. Already has state 0x6d (own life saved): does NOT re-scale
        Case("already_own_state_no_rescale", already_own_state=1, caster_level=24, target_level=40,
             chance=100, seed_low=s_0),
        # 25. Invalid skill id / null target
        Case("invalid_skill_id", skill_id=N_SKILLS, chance=100, seed_low=s_0),
        Case("null_target", has_target=0, chance=100, seed_low=s_0),
    ]


def emit_inc(cases: list[Case], results: list[Outcome]) -> None:
    print("// Generated by tools/emu/conversion_do.py --inc (game.exe 1.14d FUN_005d0350 / FUN_005d02b0).")
    print("struct ConversionDoCase {")
    print("    const char* name;")
    print("    int has_record, record_hit, target_align, swaps_ai, valid_state;")
    print("    int chance, auralen, frame;")
    print("    unsigned seed_low, seed_high;")
    print("    int already_state, caster_level, target_level, target_life_fine, target_max_fine;")
    print("    int want_converted, want_dmg_called, want_records_left;")
    print("    unsigned want_seed_low, want_seed_high;")
    print("    int want_expiry_frames, want_level, want_life_fine, want_max_fine;")
    print("};")
    print("inline constexpr ConversionDoCase kConversionDoCases[] = {")
    for c, o in zip(cases, results, strict=True):
        if not c.has_target or c.skill_id != CONVERSION_ID or c.target_type != 1:
            continue
        if c.target_class in (0x10F, 0x152, 0x167, 0x230, 0x231) or c.already_own_state:
            continue
        valid_state = 1 if 0 <= c.auratargetstate < N_STATES else 0
        exp_frames = (o.expiry - c.frame) if o.converted else 0
        print(
            f'    {{ "{c.name}", {c.has_record}, {c.record_hit}, {c.target_align}, {c.swaps_ai}, '
            f'{valid_state}, {c.chance}, {c.auralen}, {c.frame}, {c.seed_low}u, {c.seed_high}u, '
            f'{c.already_conv_state}, {c.caster_level}, {c.target_level}, '
            f'{c.target_life_fine}, {c.target_max_fine}, '
            f'{o.converted}, {o.dmg_called}, {o.records_left}, '
            f'{o.seed_low}u, {o.seed_high}u, {exp_frames}, '
            f'{o.new_level}, {o.new_life_fine}, {o.new_max_fine} }},'
        )
    print("};")


MUTATIONS = (
    "deal_damage_on_convert",
    "gate_on_hit_bit",
    "roll_le_instead_of_lt",
    "skip_hireling_check",
    "skip_state_bounds",
    "skip_auralen_floor",
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=None)
    ap.add_argument("--mutation-check", action="store_true")
    ap.add_argument("--inc", action="store_true")
    args = ap.parse_args()

    oracle = ConversionOracle(args.exe)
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
          f"(10 native functions: FUN_005d0350, FUN_005d02b0, FUN_0057ca80, FUN_0057d690, "
          f"FUN_0057c9f0, FUN_0044be50, FUN_00451f50, FUN_0063ee90, FUN_0045c390, FUN_00483360)")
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
