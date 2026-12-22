# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00570080 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python skill_learn.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00570080

`skill_learn` spends stat 5 to learn a skill (0x570080..0x5701a5, ECX the
unit, EDX the skill id, no stack words; the record table hangs off the
global at 0x744304):

    skill < 0, or skill >= [[0x744304]+0xba0] (the record count):
      return 0
    rec = [[0x744304]+0xb98] + 0x23c*skill; rec == 0: return 0
    cost = 1 when [rec+0x170] == -1, else:
        entry = FUN_006439b0 (unit, skill, -1)          (hooked)
        level = FUN_006442a0 (unit, entry, 1) when entry != 0 else 0
        cost = FUN_00646ca0 (unit, [rec+0x170], skill, level)
    stat5 = FUN_006253b0 (unit, 5, 0); stat5 < cost (signed): return 0
    FUN_006272b0 (unit, 5, -cost, 0)                    (the point spend)
    granted = FUN_00647110 (unit, skill)                (entry granted)
    FUN_00646f20 (unit)                                 (passive sweep)
    unit != 0 and [unit] == 0 (a player): FUN_00554010 (unit), then
      FUN_00575900 (game, unit)                         (pet-limit sweep)
    granted == 0: FUN_006272b0 (unit, 5, +cost, 0) returns the cost;
      return 0
    level2 = FUN_006442a0 (unit, granted, 0)
    FUN_005531c0 (unit, ".\\SKILLS\\Skills.cpp", 0xd73, skill, level2, 0)
    FUN_0053c4a0 (its result, unit)
    ps = FUN_00643690 (skill); ps != 0: FUN_00639db0 (unit, ps, 1)
    FUN_00646d60 (unit, skill)
    return 1

The record table, the count word and the per-record cost offset live in a
fixture block on the emu heap, seeded per case; the global at 0x744304
points at it, and the unit block carries the type word at +0. Each callee
is hooked and answers from the case spec; the observables are the logged
calls with their arguments, in order, and EAX (0 on the exits, 1 once the
skill is granted).

The fixed cases take the flat cost-1 path on a player with a passive
state, the calc path on a monster at the stat boundary with no passive
state, a negative skill id, an id at the table count, a null record, a
poor unit, a null grant with the refund, a null entry, a null unit and a
negative cost. `--mutation-check` plants one defect per run; a mutant
must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x570080                  # skill_learn
TABLE_PTR = 0x744304             # [ptr] the skill record table
TABLE_BASE = 0xB98               # [table+0xb98] the record array base
TABLE_COUNT = 0xBA0              # [table+0xba0] the record count
REC_SIZE = 0x23C                 # bytes per skill record
COST_FIELD = 0x170               # [rec+0x170] the cost offset, -1 = flat 1
LOG_CODE = 0xD73                 # the log message code
LOG_STRING = 0x6DAB88            # ".\SKILLS\Skills.cpp"
STAT_ID = 5                      # the stat the cost is paid in
ENTRY_FIND = 0x6439B0            # FUN_006439b0 (unit, skill, -1) -> entry
SKILL_LEVEL = 0x6442A0           # FUN_006442a0 (unit, entry, with) -> level
SKILL_CALC = 0x646CA0            # FUN_00646ca0 (unit, off, skill, level)
STAT_GET = 0x6253B0              # FUN_006253b0 (unit, id, mode) -> stat
STAT_MOD = 0x6272B0              # FUN_006272b0 (unit, id, delta, mode)
SKILL_GRANT = 0x647110           # FUN_00647110 (unit, skill) -> entry
PASSIVE_SWEEP = 0x646F20         # FUN_00646f20 (unit)
UNIT_GAME = 0x554010             # FUN_00554010 (unit) -> game
PET_LIMITS = 0x575900            # FUN_00575900 (game, unit)
LOG_MSG = 0x5531C0               # FUN_005531c0 (unit, string, code, ...)
AFTER_LOG = 0x53C4A0             # FUN_0053c4a0 (logged, unit)
PASSIVE_STATE = 0x643690         # FUN_00643690 (skill) -> passive state
SET_STATE = 0x639DB0             # FUN_00639db0 (unit, state, on)
PASSIVE_REFRESH = 0x646D60       # FUN_00646d60 (unit, skill)
CALL_LIMIT = 100000


def u32(v):
    return v & 0xFFFFFFFF


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(case, mutation=None):
    """What the function should do, from the case only."""
    events = []
    unit = case["unit"]
    skill = case["skill"]
    mirror = case["mirror"]

    def stop():
        return {"events": events, "eax": 0}

    if skill < 0 and mutation != "skill_negative_allowed":
        return stop()
    if skill >= case["count"] and mutation != "count_guard_dropped":
        return stop()
    rec = u32(case["base"] + REC_SIZE * skill)
    if rec == 0 and mutation != "null_record_guard_dropped":
        return stop()
    cost_off = mirror.get(rec + COST_FIELD, 0)
    cost = 1
    if cost_off != u32(-1):
        entry = case["entry"]
        events.append(("entry_find", u32(-1), u32(unit), u32(skill)))
        level = 0
        if entry != 0:
            level = case["level"]
            events.append(("level", u32(unit), u32(entry), 1))
        elif mutation == "entry_null_level_one":
            level = 1
        off = 0 if mutation == "calc_offset_zero" else cost_off
        cost = case["cost"]
        events.append(("calc", u32(unit), u32(off), u32(skill), u32(level)))
    elif mutation == "cost_default_zero":
        cost = 0
    events.append(("stat_get", u32(unit), STAT_ID, 0))
    stat5 = s32(case["stat5"])
    if (stat5 <= s32(cost)) if mutation == "stat_check_off_by_one" \
            else (stat5 < s32(cost)):
        return stop()
    spend = u32(cost) if mutation == "deduct_sign_wrong" else u32(-cost)
    events.append(("stat_mod", u32(unit), STAT_ID, spend, 0))
    granted = 0 if mutation == "grant_forced_zero" else case["granted"]
    events.append(("grant", u32(unit), u32(skill)))

    def player_block():
        if mutation == "player_block_for_all" or (unit != 0 and case["unit_type"] == 0):
            events.append(("unit_game", u32(unit)))
            pair = (u32(case["game"]), u32(unit))
            if mutation == "pet_limits_args_swapped":
                pair = (u32(unit), u32(case["game"]))
            events.append(("pet_limits",) + pair)

    if mutation == "player_block_moved_after_refresh":
        player_block()
        events.append(("passive_sweep", u32(unit)))
    else:
        events.append(("passive_sweep", u32(unit)))
        player_block()
    if granted == 0:
        if mutation != "refund_dropped":
            events.append(("stat_mod", u32(unit), STAT_ID, u32(cost), 0))
        return stop()
    level2 = case["level"]
    events.append(("level", u32(unit), u32(granted), 0))
    if mutation != "log_skipped":
        args = (u32(skill), u32(level2))
        if mutation == "log_args_swapped":
            args = (u32(level2), u32(skill))
        events.append(("log", u32(unit), LOG_STRING, LOG_CODE) + args + (0,))
        events.append(("after_log", u32(case["log_ret"]), u32(unit)))
    events.append(("passivestate", u32(skill)))
    ps = case["ps"]
    if ps != 0 or mutation == "set_state_when_zero":
        events.append(("set_state", u32(unit), u32(ps), 1))
    events.append(("passive_refresh", u32(unit), u32(skill)))
    return {"events": events, "eax": 0 if mutation == "success_returns_zero" else 1}


MUTATIONS = ("skill_negative_allowed", "count_guard_dropped",
             "null_record_guard_dropped", "cost_default_zero",
             "entry_null_level_one", "calc_offset_zero",
             "stat_check_off_by_one", "deduct_sign_wrong",
             "grant_forced_zero", "refund_dropped",
             "player_block_moved_after_refresh", "player_block_for_all",
             "pet_limits_args_swapped", "set_state_when_zero",
             "success_returns_zero", "log_args_swapped", "log_skipped")

OBSERVABLES = ("events", "eax")


class Rig:
    """One emulator; each case seeds the record table and the unit block,
    and hooks the fourteen callees so they answer from the case spec and
    log the call."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {}
        m = self.machine
        m.hook(ENTRY_FIND, self.on_entry_find, 1)
        m.hook(SKILL_LEVEL, self.on_level, 3)
        m.hook(SKILL_CALC, self.on_calc, 4)
        m.hook(STAT_GET, self.on_stat_get, 3)
        m.hook(STAT_MOD, self.on_stat_mod, 4)
        m.hook(SKILL_GRANT, self.on_grant, 2)
        m.hook(PASSIVE_SWEEP, self.on_passive_sweep, 1)
        m.hook(UNIT_GAME, self.on_unit_game, 0)
        m.hook(PET_LIMITS, self.on_pet_limits, 0)
        m.hook(LOG_MSG, self.on_log, 4)
        m.hook(AFTER_LOG, self.on_after_log, 0)
        m.hook(PASSIVE_STATE, self.on_passivestate, 1)
        m.hook(SET_STATE, self.on_set_state, 3)
        m.hook(PASSIVE_REFRESH, self.on_passive_refresh, 2)

    @staticmethod
    def rcx(e):
        return e.mu.reg_read(UC_X86_REG_ECX)

    @staticmethod
    def rdx(e):
        return e.mu.reg_read(UC_X86_REG_EDX)

    def on_entry_find(self, e):
        self.events.append(("entry_find", e.arg(0), self.rcx(e), self.rdx(e)))
        return self.answers["entry"]

    def on_level(self, e):
        self.events.append(("level", e.arg(0), e.arg(1), e.arg(2)))
        return self.answers["level"]

    def on_calc(self, e):
        self.events.append(("calc", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return self.answers["cost"]

    def on_stat_get(self, e):
        self.events.append(("stat_get", e.arg(0), e.arg(1), e.arg(2)))
        return self.answers["stat5"]

    def on_stat_mod(self, e):
        self.events.append(("stat_mod", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def on_grant(self, e):
        self.events.append(("grant", e.arg(0), e.arg(1)))
        return self.answers["granted"]

    def on_passive_sweep(self, e):
        self.events.append(("passive_sweep", e.arg(0)))
        return 0

    def on_unit_game(self, e):
        self.events.append(("unit_game", self.rcx(e)))
        return self.answers["game"]

    def on_pet_limits(self, e):
        self.events.append(("pet_limits", self.rcx(e), self.rdx(e)))
        return 0

    def on_log(self, e):
        self.events.append(("log", self.rcx(e), self.rdx(e),
                            e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return self.answers["log_ret"]

    def on_after_log(self, e):
        self.events.append(("after_log", self.rcx(e), self.rdx(e)))
        return 0

    def on_passivestate(self, e):
        self.events.append(("passivestate", e.arg(0)))
        return self.answers["ps"]

    def on_set_state(self, e):
        self.events.append(("set_state", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_passive_refresh(self, e):
        self.events.append(("passive_refresh", e.arg(0), e.arg(1)))
        return 0

    def setup(self, spec):
        """A spec: the skill id, the table count and base, the per-record
        cost offset, and the answers the hooks give. The table holds one
        extra record past the count so the boundary cases stay in range."""
        m = self.machine
        self.events = []
        count = spec["count"]
        size = 0xC00 + REC_SIZE * (count + 1)
        table = m.alloc(size)
        base = 0 if spec["base_zero"] else table + 0xC00
        m.w32(table + TABLE_BASE, base)
        m.w32(table + TABLE_COUNT, count)
        if base:
            for i in range(count + 1):
                m.w32(base + REC_SIZE * i + COST_FIELD, spec["cost_off"])
        m.w32(TABLE_PTR, table)
        unit = m.alloc(0x100) if spec["unit"] else 0
        if unit:
            m.w32(unit, spec["unit_type"])
        self.answers = {"entry": spec["entry"], "level": spec["level"],
                        "cost": spec["cost"], "stat5": spec["stat5"],
                        "granted": spec["granted"], "game": spec["game"],
                        "log_ret": spec["log_ret"], "ps": spec["ps"]}
        mirror = {}
        for addr in range(table, table + size, 4):
            mirror[addr] = m.r32(addr)
        if unit:
            for addr in range(unit, unit + 0x100, 4):
                mirror[addr] = m.r32(addr)
        return dict(spec, table=table, base=base, unit=unit, mirror=mirror)

    def run(self, case):
        m = self.machine
        self.eax = m.call(FUNC, ecx=case["unit"], edx=case["skill"],
                          limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")

    def observe(self, case):
        return {"events": list(self.events), "eax": self.eax & 0xFFFFFFFF}


def case(skill=4, count=6, cost_off=-1, entry=0xE10, level=2, cost=3,
         stat5=3, granted=0x610, unit=1, unit_type=0, game=0x900,
         log_ret=0xA10, ps=0x22, base_zero=False):
    return {"skill": skill, "count": count, "cost_off": cost_off,
            "entry": entry, "level": level, "cost": cost, "stat5": stat5,
            "granted": granted, "unit": unit, "unit_type": unit_type,
            "game": game, "log_ret": log_ret, "ps": ps,
            "base_zero": base_zero}


def fixed_cases():
    """The flat cost-1 path on a player with a passive state; the calc path
    on a monster at the stat boundary with no passive state; a negative
    skill id; an id at the table count; a null record; a poor unit; a null
    grant with the refund; a null entry; a null unit; a negative cost."""
    return [
        case(),                                          # f1 the cost-1 path
        case(skill=2, cost_off=5, cost=3, stat5=3,       # f2 the calc path
             unit_type=1, ps=0),
        case(skill=-1),                                  # f3 negative id
        case(skill=3, count=3, cost_off=-1, stat5=0),    # f4 at the count
        case(skill=0, cost_off=5, base_zero=True),       # f5 null record
        case(cost_off=-1, stat5=0),                      # f6 poor unit
        case(granted=0, stat5=1, cost=1),                # f7 refund on null grant
        case(entry=0, cost_off=5, cost=2),               # f8 null entry
        case(unit=0, cost_off=-1, stat5=5),              # f9 null unit
        case(cost_off=5, entry=0, cost=-2, stat5=0),     # f10 negative cost
    ]


def random_case(rng):
    """The skill id from two below zero to one past the count; the cost
    offset, the entry, the grant and the passive state from their fixed
    choices; the calc cost, the stat and the level any small value; the
    unit type any of three; the unit occasionally null."""
    count = rng.randrange(1, 9)
    return case(skill=rng.randrange(-2, count + 2), count=count,
                cost_off=rng.choice([-1, 0, 3, 5, 0x230]),
                entry=rng.choice([0, 0xE10]),
                level=rng.randrange(0, 21),
                cost=rng.randrange(-3, 11),
                stat5=rng.randrange(-1, 13),
                granted=rng.choice([0, 0x610]),
                unit=rng.randrange(6) != 0,
                unit_type=rng.choice([0, 1, 2]),
                ps=rng.choice([0, 0x22, 0x55]))


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, spec in enumerate(cases):
        try:
            case = rig.setup(spec)
            rig.run(case)
            got = rig.observe(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} skill_learn")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()