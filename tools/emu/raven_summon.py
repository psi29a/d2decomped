#!/usr/bin/env python3
"""Differential oracle for Raven summon and hit count:
FUN_005c6910 (srvdofunc 114), FUN_005ecb70 (Raven AI init),
FUN_005ecc10 (Raven AI think), and FUN_004efcb0 (Param5 + (lvl - 1) * Param6).

What game.exe does:
  1. FUN_005c6910(ECX game, EDX caster, stack skill_id, stack level):
     - Looks up Skills.txt row (stride 0x23c); calls FUN_0056e620 for mon_type
       and summode; validates signed byte pettype (skill +0xbe) in
       [0, pet_type_count); sets caster->flags |= 0x40; computes petmax via
       FUN_00646ca0(caster, skill +0xc0, skill_id, level); calls FUN_0056d940.
     - On the spawned raven unit:
       * clears unit +0xc4 bit 2 (0x4, targetable): `and [esi+0xc4], ~4`
       * zeroes stat 0x4a (hpregen): `FUN_00627260(raven, 0x4a, 0, 0)`
       * computes `forced = max(FUN_00646ca0(caster, skill +0x13c, skill_id,
         level), 1)` and calls `FUN_005c49e0(game, caster, raven, forced, level)`
       * calls `FUN_005c4470(game, caster, raven, skill_id, level, 0)`
       * returns 1 (0 on any early failure).
  2. FUN_005ecb70(ECX game, EDX raven, stack ai_think):
     - Sets ctrl[0] = -1, ctrl[1] = aip3 + 1, ctrl[2] = seed.next() & 1.
  3. FUN_005ecc10(ECX game, EDX raven, stack ai_think) -> real FUN_004efcb0:
     - On first think (ctrl[0] == -1): defaults ctrl[0] = 3; if MonStats.Skill1
       (monstats +0x170) >= 0, queries the owner's current level in Skill1
       (FUN_006439f0 / FUN_006442a0) and stores FUN_004efcb0(Skill1, owner_lvl)
       into ctrl[0], continuing the think without dying that tick.
     - FUN_004efcb0(ECX skill_id, EDX level) returns 0 for invalid skill_id or
       level <= 0, else Param5 + (level - 1) * Param6 ([+0x158] + (lvl-1)*[+0x15c]).
     - On a subsequent think with ctrl[0] == 0, kills the raven (FUN_0057ccb0).
     - On a melee swing, decrements ctrl[0] and sets ctrl[1] = frame + aip3 * 10.

Run:
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \\
      /opt/emu/bin/python raven_summon.py
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \\
      /opt/emu/bin/python raven_summon.py --mutation-check
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \\
      /opt/emu/bin/python raven_summon.py --dump-cases > ../../tests/raven_summon_cases.inc.tmp \\
      && mv ../../tests/raven_summon_cases.inc.tmp ../../tests/raven_summon_cases.inc
"""
import argparse
import sys
from dataclasses import dataclass

import emu

SKILL_STRIDE = 0x23C
SKILL_COUNT = 260
PET_TYPE_COUNT = 16
RAVEN_SKILL_ID = 221
RAVEN_MON_TYPE = 419
STAT_HPREGEN = 0x4A
CALC_PETMAX = 101
CALC_LEVEL = 102

ADDR_RAVEN_DO = 0x5C6910
ADDR_RAVEN_INIT = 0x5ECB70
ADDR_RAVEN_THINK = 0x5ECC10
ADDR_PARAM56 = 0x4EFCB0

S_TABLES = 0x744304


class OracleMismatch(AssertionError):
    """Raised when the Python model diverges from Game.exe."""


@dataclass(frozen=True)
class SummonCase:
    name: str
    skill_id: int
    cast_level: int
    pettype: int           # signed byte written into skill.pettype
    mon_type_ok: bool      # whether FUN_0056e620 returns a valid mon_type
    spawn_ok: bool         # whether FUN_0056d940 returns a non-null unit
    initial_flags: int     # spawned raven's initial +0xc4 flags
    initial_regen: int     # spawned raven's initial stat 0x4a before FUN_005c6910
    calc2_val: int         # FUN_00646ca0 return for calc2
    petmax_val: int        # FUN_00646ca0 return for petmax


@dataclass(frozen=True)
class ThinkCase:
    name: str
    skill1: int            # MonStats.Skill1 (-1 for none)
    owner_lvl_t1: int      # owner's effective Skill1 level at think 1
    owner_lvl_t2: int      # owner's effective Skill1 level at think 2
    param5: int
    param6: int
    aip3: int
    seed_low: int
    frame_t1: int
    frame_t2: int
    frame_t3: int
    melee_t1: bool         # if True, raven swings in melee on think 1
    melee_t2: bool         # if True, raven swings in melee on think 2


SUMMON_CASES = [
    SummonCase("normal_lvl5", RAVEN_SKILL_ID, 5, 5, True, True, 0x0002000E, 14, 43, 5),
    SummonCase("calc2_zero_clamps_to_1", RAVEN_SKILL_ID, 1, 5, True, True, 0x00000004, 7, 0, 1),
    SummonCase("calc2_neg_clamps_to_1", RAVEN_SKILL_ID, 1, 5, True, True, 0x80020006, 9, -4, 1),
    SummonCase("spawn_fails_returns_0", RAVEN_SKILL_ID, 5, 5, True, False, 0x00000004, 14, 43, 5),
    SummonCase("bad_pettype_neg_returns_0", RAVEN_SKILL_ID, 5, -1, True, True, 0x00000004, 14, 43, 5),
    SummonCase("bad_pettype_oob_returns_0", RAVEN_SKILL_ID, 5, PET_TYPE_COUNT, True, True, 0x00000004, 14, 43, 5),
    SummonCase("bad_montype_returns_0", RAVEN_SKILL_ID, 5, 5, False, True, 0x00000004, 14, 43, 5),
]

THINK_CASES = [
    # Standard 1.14d Raven (Param5=12, Param6=1) across levels
    ThinkCase("lvl1_default_params", RAVEN_SKILL_ID, 1, 1, 12, 1, 5, 7, 100, 120, 140, False, False),
    ThinkCase("lvl5_scales_with_param6", RAVEN_SKILL_ID, 5, 5, 12, 1, 5, 8, 100, 120, 140, False, False),
    ThinkCase("lvl20_scales_with_param6", RAVEN_SKILL_ID, 20, 20, 12, 1, 5, 9, 100, 120, 140, False, False),
    # Custom Param5 / Param6 linear scaling
    ThinkCase("custom_param5_param6", RAVEN_SKILL_ID, 7, 7, 4, 3, 5, 10, 100, 120, 140, False, False),
    # Owner swapped off +Raven item before first think -> lvl 0 -> ctrl[0]=0 on t1, dies on t2
    ThinkCase("owner_lvl0_dies_think2", RAVEN_SKILL_ID, 0, 0, 12, 1, 5, 11, 100, 120, 140, False, False),
    # Negative owner level -> FUN_004efcb0 returns 0 -> dies on t2
    ThinkCase("owner_neg_lvl_dies_think2", RAVEN_SKILL_ID, -2, -2, 12, 1, 5, 12, 100, 120, 140, False, False),
    # MonStats.Skill1 == -1 -> fallback 3 hits, survives t2
    ThinkCase("no_skill1_fallback_3", -1, 5, 5, 12, 1, 5, 13, 100, 120, 140, False, False),
    # Param5=0, Param6=0 at lvl 5 -> 0 hits -> survives t1, dies t2
    ThinkCase("zero_params_dies_think2", RAVEN_SKILL_ID, 5, 5, 0, 0, 5, 14, 100, 120, 140, False, False),
    # Param5=-2, Param6=1 at lvl 2 -> -1 -> re-evaluated on t2 with owner_lvl_t2=4 -> 1
    ThinkCase("neg_result_reevals_t2", RAVEN_SKILL_ID, 2, 4, -2, 1, 5, 15, 100, 120, 140, False, False),
    # 1 hit (Param5=1, Param6=0): melee swing on t1 spends last hit (1->0), t2 kills raven
    ThinkCase("melee_spends_last_hit", RAVEN_SKILL_ID, 1, 1, 1, 0, 5, 16, 100, 200, 300, True, False),
    # 2 hits (Param5=2, Param6=0): melee on t1 (2->1) and t2 (1->0), dies on t3
    ThinkCase("two_melee_hits_then_die", RAVEN_SKILL_ID, 1, 1, 2, 0, 5, 17, 100, 200, 300, True, True),
]


def u32(v: int) -> int:
    return v & 0xFFFFFFFF


def s32(v: int) -> int:
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


def next_seed(low: int, high: int = 666) -> tuple[int, int]:
    prod = (low & 0xFFFFFFFF) * 0x6AC690C5 + (high & 0xFFFFFFFF)
    return prod & 0xFFFFFFFF, (prod >> 32) & 0xFFFFFFFF


def model_param56(skill_id: int, level: int, param5: int, param6: int, *, bug: str | None = None) -> int:
    if skill_id < 0 or skill_id >= SKILL_COUNT:
        return 0
    if level <= 0:
        return 0
    if bug == "ignore_param6":
        return param5
    return s32(param5 + (level - 1) * param6)


def model_summon(c: SummonCase, *, bug: str | None = None) -> dict:
    if c.skill_id < 0 or c.skill_id >= SKILL_COUNT:
        return {"ret": 0, "caster_flags": 0, "raven_flags": c.initial_flags,
                "regen_set": False, "regen_val": c.initial_regen, "forced_lvl": -1, "c4470": False}
    if not c.mon_type_ok:
        return {"ret": 0, "caster_flags": 0, "raven_flags": c.initial_flags,
                "regen_set": False, "regen_val": c.initial_regen, "forced_lvl": -1, "c4470": False}
    if c.pettype < 0 or c.pettype >= PET_TYPE_COUNT:
        return {"ret": 0, "caster_flags": 0, "raven_flags": c.initial_flags,
                "regen_set": False, "regen_val": c.initial_regen, "forced_lvl": -1, "c4470": False}
    caster_flags = 0x40
    if not c.spawn_ok:
        return {"ret": 0, "caster_flags": caster_flags, "raven_flags": c.initial_flags,
                "regen_set": False, "regen_val": c.initial_regen, "forced_lvl": -1, "c4470": False}
    raven_flags = c.initial_flags if bug == "keep_targetable" else (c.initial_flags & ~4)
    regen_set = bug != "keep_regen"
    regen_val = c.initial_regen if bug == "keep_regen" else 0
    forced_lvl = c.calc2_val if bug == "no_calc2_clamp" else max(c.calc2_val, 1)
    return {
        "ret": 1,
        "caster_flags": caster_flags,
        "raven_flags": raven_flags,
        "regen_set": regen_set,
        "regen_val": regen_val,
        "forced_lvl": forced_lvl,
        "c4470": True,
    }


def model_think(c: ThinkCase, *, bug: str | None = None) -> dict:
    low, high = next_seed(c.seed_low, 666)
    ctrl0 = -1
    ctrl1 = c.aip3 + 1
    ctrl2 = low & 1
    if bug == "prebake_ctrl0":
        ctrl0 = max(c.param5, 1)

    def step(owner_lvl: int, frame: int, melee: bool) -> tuple[bool, bool]:
        nonlocal ctrl0, ctrl1, low, high
        died = False
        swung = False
        if ctrl0 == -1:
            if c.skill1 >= 0:
                ctrl0 = model_param56(c.skill1, owner_lvl, c.param5, c.param6, bug=bug)
            else:
                ctrl0 = 3
            if bug == "die_on_t1_zero" and ctrl0 == 0:
                return True, False
        elif ctrl0 == 0:
            return True, False
        if melee and ctrl1 < frame:
            low, high = next_seed(low, high)
            # In harness, aip4=100, aip5=100, distance=1 so melee always swings when ctrl1 < frame
            swung = True
            ctrl0 -= 1
            ctrl1 = frame + c.aip3 * 10
        return died, swung

    d1, s1 = step(c.owner_lvl_t1, c.frame_t1, c.melee_t1)
    c0_t1, c1_t1 = ctrl0, ctrl1
    d2, s2 = (True, False) if d1 else step(c.owner_lvl_t2, c.frame_t2, c.melee_t2)
    c0_t2, c1_t2 = ctrl0, ctrl1
    d3, s3 = (True, False) if d2 else step(c.owner_lvl_t2, c.frame_t3, False)
    c0_t3 = ctrl0
    return {
        "init_ctrl0": -1,
        "init_ctrl1": c.aip3 + 1,
        "init_ctrl2": ctrl2,
        "t1_ctrl0": c0_t1,
        "t1_ctrl1": c1_t1,
        "t1_died": int(d1),
        "t1_swung": int(s1),
        "t2_ctrl0": c0_t2,
        "t2_ctrl1": c1_t2,
        "t2_died": int(d2),
        "t2_swung": int(s2),
        "t3_ctrl0": c0_t3,
        "t3_died": int(d3),
    }


class RavenOracle:
    def __init__(self) -> None:
        self.e = emu.Emu()
        e = self.e
        self.tables = e.alloc(0xD00)
        self.skills = e.alloc(SKILL_COUNT * SKILL_STRIDE)
        self.game = e.alloc(0x200)
        self.caster = e.alloc(0x100)
        self.raven = e.alloc(0x100)
        self.foe = e.alloc(0x100)
        self.ai_ctrl = e.alloc(0x40)
        self.ai_think = e.alloc(0x40)
        self.monstats = e.alloc(0x200)

        e.w32(S_TABLES, self.tables)
        tv = e.view("data_tables", self.tables)
        tv.skills = self.skills
        tv.skill_count = SKILL_COUNT
        tv.pet_type_count = PET_TYPE_COUNT

        self.state: dict = {}

        # Hooks for FUN_005c6910
        def hook_resolve_summon(em):
            out_mode = em.arg(2)
            if not self.state["mon_type_ok"]:
                return u32(-1)
            em.w32(out_mode, 1)  # summode
            return RAVEN_MON_TYPE

        def hook_eval_calc(em):
            calc_id = em.arg(1)
            if calc_id == CALC_PETMAX:
                return u32(self.state["petmax_val"])
            if calc_id == CALC_LEVEL:
                return u32(self.state["calc2_val"])
            return 0

        def hook_spawn_pet(em):
            if not self.state["spawn_ok"]:
                return 0
            return self.raven

        def hook_set_stat(em):
            unit = em.arg(0)
            stat = em.arg(1)
            val = s32(em.arg(2))
            if unit == self.raven and stat == STAT_HPREGEN:
                self.state["regen_set"] = True
                self.state["regen_val"] = val
            return 0

        def hook_set_level(em):
            self.state["forced_lvl"] = s32(em.arg(1))
            return 0

        def hook_summon_stats(em):
            self.state["c4470"] = True
            return 0

        e.hook(0x56E620, hook_resolve_summon, 5)
        e.hook(0x646CA0, hook_eval_calc, 4)
        e.hook(0x56D940, hook_spawn_pet, 0)
        e.hook(0x627260, hook_set_stat, 4)
        e.hook(0x5C49E0, hook_set_level, 3)
        e.hook(0x5C4470, hook_summon_stats, 4)

        # Hooks for FUN_005ecc10 (leaving FUN_004efcb0 UNHOOKED so real x86 runs!)
        e.hook(0x58F0D0, lambda em: self.caster, 0)  # get_owner(pet) -> caster
        e.hook(0x6439F0, lambda em: 0x1000 + em.mu.reg_read(emu.UC_X86_REG_EDX), 1)
        e.hook(0x6442A0, lambda em: u32(self.state["owner_lvl"]), 2)
        e.hook(0x5DC380, lambda em: 10, 0)  # gap(pet, owner) = 10 (<= 28)
        e.hook(0x5DD7F0, lambda em: 0, 3)   # no extra owner target
        e.hook(0x5DE080, lambda em: 0, 1)   # stand
        e.hook(0x5E3EA0, lambda em: 0, 5)   # follow
        e.hook(0x5ECBC0, lambda em: 1, 3)   # circle succeeds
        e.hook(0x5DE6F0, lambda em: 1, 3)   # line_off succeeds
        e.hook(0x5DEC80, lambda em: 0, 2)   # walk_at

        def hook_kill_pet(em):
            self.state["died"] = True
            return 0

        def hook_melee_swing(em):
            self.state["swung"] = True
            return 0

        e.hook(0x57CCB0, hook_kill_pet, 2)
        e.hook(0x5DDF90, hook_melee_swing, 2)

    def _zero(self, addr: int, size: int) -> None:
        self.e.mu.mem_write(addr, b"\x00" * size)

    def run_summon(self, c: SummonCase) -> dict:
        e = self.e
        self._zero(self.game, 0x200)
        self._zero(self.caster, 0x100)
        self._zero(self.raven, 0x100)

        if 0 <= c.skill_id < SKILL_COUNT:
            row = self.skills + c.skill_id * SKILL_STRIDE
            self._zero(row, SKILL_STRIDE)
            sv = e.view("skill", row)
            sv.pettype = c.pettype & 0xFF
            sv.petmax = CALC_PETMAX
            sv.calc2 = CALC_LEVEL

        rv = e.view("unit", self.raven)
        rv.flags = u32(c.initial_flags)

        self.state = {
            "mon_type_ok": c.mon_type_ok,
            "spawn_ok": c.spawn_ok,
            "calc2_val": c.calc2_val,
            "petmax_val": c.petmax_val,
            "regen_set": False,
            "regen_val": c.initial_regen,
            "forced_lvl": -1,
            "c4470": False,
        }

        ret = e.call(ADDR_RAVEN_DO, c.skill_id, c.cast_level, ecx=self.game, edx=self.caster)
        cv = e.view("unit", self.caster)
        return {
            "ret": ret,
            "caster_flags": cv.flags,
            "raven_flags": rv.flags,
            "regen_set": self.state["regen_set"],
            "regen_val": self.state["regen_val"],
            "forced_lvl": self.state["forced_lvl"],
            "c4470": self.state["c4470"],
        }

    def run_think(self, c: ThinkCase) -> dict:
        e = self.e
        self._zero(self.game, 0x200)
        self._zero(self.caster, 0x100)
        self._zero(self.raven, 0x100)
        self._zero(self.foe, 0x100)
        self._zero(self.ai_ctrl, 0x40)
        self._zero(self.ai_think, 0x40)
        self._zero(self.monstats, 0x200)

        if 0 <= c.skill1 < SKILL_COUNT:
            row = self.skills + c.skill1 * SKILL_STRIDE
            self._zero(row, SKILL_STRIDE)
            sv = e.view("skill", row)
            sv.param5 = c.param5
            sv.param6 = c.param6

        gv = e.view("game", self.game)
        gv.difficulty = 0

        mv = e.view("monstats_spawn", self.monstats)
        mv.count = 10   # aip1
        mv.range = 6    # aip2
        mv.delay = c.aip3
        mv.aip4 = 100   # always pass rand(100) < aip4 when melee
        mv.aip5 = 100   # always pass distance < aip5 when melee
        mv.skill = c.skill1 & 0xFFFF

        rv = e.view("unit", self.raven)
        rv.seed_low = u32(c.seed_low)
        rv.seed_high = 666

        tv = e.view("ai_think", self.ai_think)
        tv.control = self.ai_ctrl
        tv.monstats = self.monstats

        # Step 0: real FUN_005ecb70 (Raven AI init)
        e.call(ADDR_RAVEN_INIT, self.ai_think, ecx=self.game, edx=self.raven)
        ac = e.view("ai_control", self.ai_ctrl)
        init_ctrl0 = s32(ac.scratch_one)
        init_ctrl1 = s32(ac.scratch_two)
        init_ctrl2 = s32(ac.scratch_three)

        def think(owner_lvl: int, frame: int, melee: bool) -> tuple[int, int, int, int]:
            gv.frame = u32(frame)
            tv.target = self.foe if melee else 0
            tv.distance = 1 if melee else 50
            tv.melee = 1 if melee else 0
            self.state = {"owner_lvl": owner_lvl, "died": False, "swung": False}
            e.call(ADDR_RAVEN_THINK, self.ai_think, ecx=self.game, edx=self.raven)
            return s32(ac.scratch_one), s32(ac.scratch_two), int(self.state["died"]), int(self.state["swung"])

        t1_c0, t1_c1, t1_died, t1_swung = think(c.owner_lvl_t1, c.frame_t1, c.melee_t1)
        if t1_died:
            t2_c0, t2_c1, t2_died, t2_swung = t1_c0, t1_c1, 1, 0
        else:
            t2_c0, t2_c1, t2_died, t2_swung = think(c.owner_lvl_t2, c.frame_t2, c.melee_t2)
        if t2_died:
            t3_c0, t3_died = t2_c0, 1
        else:
            t3_c0, _, t3_died, _ = think(c.owner_lvl_t2, c.frame_t3, False)

        return {
            "init_ctrl0": init_ctrl0,
            "init_ctrl1": init_ctrl1,
            "init_ctrl2": init_ctrl2,
            "t1_ctrl0": t1_c0,
            "t1_ctrl1": t1_c1,
            "t1_died": t1_died,
            "t1_swung": t1_swung,
            "t2_ctrl0": t2_c0,
            "t2_ctrl1": t2_c1,
            "t2_died": t2_died,
            "t2_swung": t2_swung,
            "t3_ctrl0": t3_c0,
            "t3_died": t3_died,
        }


def verify(oracle: RavenOracle, *, bug: str | None = None) -> tuple[list[dict], list[dict]]:
    summon_results = []
    for c in SUMMON_CASES:
        got = oracle.run_summon(c)
        want = model_summon(c, bug=bug)
        if got != want:
            raise OracleMismatch(f"summon {c.name}: game.exe={got} model={want}")
        summon_results.append(got)
    think_results = []
    for c in THINK_CASES:
        got = oracle.run_think(c)
        want = model_think(c, bug=bug)
        if got != want:
            raise OracleMismatch(f"think {c.name}: game.exe={got} model={want}")
        think_results.append(got)
    return summon_results, think_results


def dump_cases(summon_results: list[dict], think_results: list[dict]) -> None:
    print("// Generated by tools/emu/raven_summon.py --dump-cases")
    print("// Frozen Game.exe 1.14d oracle vectors for FUN_005c6910, FUN_005ecb70, FUN_005ecc10, FUN_004efcb0.")
    print("struct RavenSummonOracleCase {")
    print("    const char* name;")
    print("    int skill_id, cast_level, pettype;")
    print("    bool mon_type_ok, spawn_ok;")
    print("    unsigned int initial_flags;")
    print("    int initial_regen, calc2_val, petmax_val;")
    print("    int expected_ret;")
    print("    unsigned int expected_caster_flags, expected_raven_flags;")
    print("    bool expected_regen_set;")
    print("    int expected_regen_val, expected_forced_lvl;")
    print("    bool expected_c4470;")
    print("};")
    print("inline constexpr RavenSummonOracleCase kRavenSummonCases[] = {")
    for c, r in zip(SUMMON_CASES, summon_results, strict=True):
        print(
            f'    {{ "{c.name}", {c.skill_id}, {c.cast_level}, {c.pettype}, '
            f'{"true" if c.mon_type_ok else "false"}, {"true" if c.spawn_ok else "false"}, '
            f'{c.initial_flags}u, {c.initial_regen}, {c.calc2_val}, {c.petmax_val}, '
            f'{r["ret"]}, {r["caster_flags"]}u, {r["raven_flags"]}u, '
            f'{"true" if r["regen_set"] else "false"}, {r["regen_val"]}, {r["forced_lvl"]}, '
            f'{"true" if r["c4470"] else "false"} }},'
        )
    print("};")
    print("")
    print("struct RavenThinkOracleCase {")
    print("    const char* name;")
    print("    int skill1, owner_lvl_t1, owner_lvl_t2, param5, param6, aip3;")
    print("    unsigned int seed_low;")
    print("    int frame_t1, frame_t2, frame_t3;")
    print("    bool melee_t1, melee_t2;")
    print("    int expected_init_ctrl0, expected_init_ctrl1, expected_init_ctrl2;")
    print("    int expected_t1_ctrl0, expected_t1_ctrl1, expected_t1_died, expected_t1_swung;")
    print("    int expected_t2_ctrl0, expected_t2_ctrl1, expected_t2_died, expected_t2_swung;")
    print("    int expected_t3_ctrl0, expected_t3_died;")
    print("};")
    print("inline constexpr RavenThinkOracleCase kRavenThinkCases[] = {")
    for c, r in zip(THINK_CASES, think_results, strict=True):
        print(
            f'    {{ "{c.name}", {c.skill1}, {c.owner_lvl_t1}, {c.owner_lvl_t2}, '
            f'{c.param5}, {c.param6}, {c.aip3}, {c.seed_low}u, '
            f'{c.frame_t1}, {c.frame_t2}, {c.frame_t3}, '
            f'{"true" if c.melee_t1 else "false"}, {"true" if c.melee_t2 else "false"}, '
            f'{r["init_ctrl0"]}, {r["init_ctrl1"]}, {r["init_ctrl2"]}, '
            f'{r["t1_ctrl0"]}, {r["t1_ctrl1"]}, {r["t1_died"]}, {r["t1_swung"]}, '
            f'{r["t2_ctrl0"]}, {r["t2_ctrl1"]}, {r["t2_died"]}, {r["t2_swung"]}, '
            f'{r["t3_ctrl0"]}, {r["t3_died"]} }},'
        )
    print("};")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dump-cases", action="store_true")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    oracle = RavenOracle()
    summon_results, think_results = verify(oracle)

    if args.dump_cases:
        dump_cases(summon_results, think_results)
        return 0

    if args.mutation_check:
        for bug in ("ignore_param6", "keep_targetable", "keep_regen", "no_calc2_clamp", "prebake_ctrl0", "die_on_t1_zero"):
            try:
                verify(oracle, bug=bug)
            except OracleMismatch:
                continue
            print(f"FAIL: mutation {bug} was not caught", file=sys.stderr)
            return 1
        print(f"PASS: {len(SUMMON_CASES)} summon + {len(THINK_CASES)} think cases; 6/6 mutations caught")
        return 0

    print(f"PASS: {len(SUMMON_CASES)} summon + {len(THINK_CASES)} think cases match Game.exe")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
