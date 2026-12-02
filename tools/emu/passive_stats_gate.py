#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Differential oracle for passive stat gating and active caster aura passivestats:
FUN_00646d60 (passive refresh), FUN_005cf010 (do 65 friendly aura caster, e.g.
Fanaticism), FUN_005cf3a0 (do 66 Holy Fire / Holy Shock caster), and FUN_005d0920
(do 81 Holy Freeze caster), run by game.exe 1.14d's own code.

What game.exe does:
  1. FUN_00646d60(stack unit, stack skill_id):
     - Checks Skills.txt passivestate (+0x94): if <= 0, returns immediately
       (0x646d9c..0x646da6). Skills without a passivestate (Holy Fire, Holy Freeze,
       Holy Shock, Fanaticism, Cloak of Shadows, Blade Sentinel, Fade, summons)
       NEVER grant passive stats when off!
     - If aurastate (+0x80) > 0 and FUN_00639df0(unit, aurastate) != 0, removes the
       passivestate stat list (0x646dd4..0x646e19): Resist Fire/Cold/Lightning and
       Blessed Aim suppress their passivestate while their aurastate is active.
     - Otherwise loops passivestat1..5 (+0x98), stopping at the first < 0
       (0x646e70..0x646ed5), writing each evaluated passivecalc into the
       passivestate stat list.
  2. FUN_005cf010 (do 65 friendly aura, e.g. Fanaticism / Resist Fire):
     - Calls FUN_0056b740 -> FUN_005cedc0 to put aurastat1..6 on the caster's
       aurastate list (0x5cf143).
     - When passivestate <= 0 (0x5cf15a) and mana > cost (0x5cf155), writes
       passivestat1..5 onto that SAME stat list via FUN_00627150 (SET semantics:
       Fanaticism's damagepercent = ln56 OVERWRITES aurastat3 = ln56/2 on the
       caster, rather than stacking to 1.5 * ln56).
     - When passivestate > 0 (Resist Fire), skips the passivestat loop (0x5cf162).
  3. FUN_005cf3a0 (do 66: Holy Fire, Holy Shock) and FUN_005d0920 (do 81: Holy Freeze):
     - Evaluates passivestat1..5 into the caster's aurastate list via
       FUN_0056b740 -> FUN_005cedc0 (0x5cf46d..0x5cf4f5, 0x5d0a16..0x5d0a7b) ONLY
       while that aura is active.

Run:
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \
      /opt/emu/bin/python passive_stats_gate.py
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \
      /opt/emu/bin/python passive_stats_gate.py --mutation-check
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \
      /opt/emu/bin/python passive_stats_gate.py --dump-cases \
      > ../../tests/passive_stats_gate_cases.inc.tmp \
      && mv ../../tests/passive_stats_gate_cases.inc.tmp ../../tests/passive_stats_gate_cases.inc
"""
import argparse
import struct
import sys
from dataclasses import dataclass

import emu

ADDR_PASSIVE_REFRESH = 0x646D60
ADDR_FRIENDLY_AURA = 0x5CF010
ADDR_ENEMY_AURA = 0x5CF3A0
ADDR_HOLY_FREEZE = 0x5D0920

SKILL_STRIDE = 0x23C

# Stat IDs from ItemStatCost.txt
STAT_DAMAGE_PCT = 25          # damagepercent
STAT_MAX_FIRE_RES = 40        # maxfireresist
STAT_FIRE_MIN = 48            # firemindam
STAT_FIRE_MAX = 49            # firemaxdam
STAT_LIGHT_MIN = 50           # lightmindam
STAT_LIGHT_MAX = 51           # lightmaxdam
STAT_COLD_MIN = 54            # coldmindam
STAT_COLD_MAX = 55            # coldmaxdam
STAT_ATTACK_RATE = 68         # attackrate
STAT_OTHER_ANIM = 69          # other_animrate
STAT_TOHIT_PCT = 119          # item_tohit_percent
STAT_ARMOR_PCT = 16           # item_armor_percent
STAT_MASTERY_TH = 342         # passive_mastery_melee_th
STAT_MASTERY_DMG = 343        # passive_mastery_melee_dmg
STAT_MASTERY_CRIT = 344       # passive_mastery_melee_crit

# Mode constants
MODE_PASSIVE_OFF = 0          # FUN_00646d60 alone (aura off)
MODE_PASSIVE_ON = 1           # FUN_00646d60 with aurastate active (aura on)
MODE_FRIENDLY_CASTER = 2      # FUN_005cf010 caster + FUN_00646d60 (aura on)
MODE_ENEMY_CASTER = 3         # FUN_005cf3a0 caster + FUN_00646d60 (aura on)
MODE_HOLY_FREEZE_CASTER = 4   # FUN_005d0920 caster + FUN_00646d60 (aura on)


@dataclass(frozen=True)
class PassiveGateCase:
    name: str
    mode: int
    skill_id: int
    aurastate: int          # -1 if none
    passivestate: int       # -1 if none
    mana: int
    astat1: int
    aval1: int
    astat2: int
    aval2: int
    pstat1: int
    pval1: int
    pstat2: int
    pval2: int
    pstat3: int = -1
    pval3: int = 0


CASES: tuple[PassiveGateCase, ...] = (
    # 1. Pure passive (Sword Mastery, passivestate > 0, aurastate = -1): grants pstat1 & pstat2, stops at -1.
    PassiveGateCase(
        "pure_passive_applies", MODE_PASSIVE_OFF, 127, -1, 80, 1000,
        -1, 0, -1, 0,
        STAT_MASTERY_TH, 42, STAT_MASTERY_DMG, 40, -1, 99,
    ),
    # 2. Holy Fire OFF (passivestate = -1): FUN_00646d60 grants NOTHING!
    PassiveGateCase(
        "holy_fire_off_no_passive", MODE_PASSIVE_OFF, 102, 101, -1, 1000,
        -1, 0, -1, 0,
        STAT_FIRE_MIN, 45, STAT_FIRE_MAX, 57,
    ),
    # 3. Holy Fire ON (do 66 caster): grants firemindam & firemaxdam via FUN_005cf3a0!
    PassiveGateCase(
        "holy_fire_on_caster_weapon_fire", MODE_ENEMY_CASTER, 102, 101, -1, 1000,
        -1, 0, -1, 0,
        STAT_FIRE_MIN, 45, STAT_FIRE_MAX, 57,
    ),
    # 4. Holy Freeze OFF (passivestate = -1): grants NOTHING!
    PassiveGateCase(
        "holy_freeze_off_no_passive", MODE_PASSIVE_OFF, 114, 105, -1, 1000,
        -1, 0, -1, 0,
        STAT_COLD_MIN, 35, STAT_COLD_MAX, 40,
    ),
    # 5. Holy Freeze ON (do 81 caster): grants coldmindam & coldmaxdam via FUN_005d0920!
    PassiveGateCase(
        "holy_freeze_on_caster_weapon_cold", MODE_HOLY_FREEZE_CASTER, 114, 105, -1, 1000,
        -1, 0, -1, 0,
        STAT_COLD_MIN, 35, STAT_COLD_MAX, 40,
    ),
    # 6. Holy Shock OFF (passivestate = -1): grants NOTHING!
    PassiveGateCase(
        "holy_shock_off_no_passive", MODE_PASSIVE_OFF, 118, 108, -1, 1000,
        -1, 0, -1, 0,
        STAT_LIGHT_MIN, 1, STAT_LIGHT_MAX, 180,
    ),
    # 7. Holy Shock ON (do 66 caster): grants lightmindam & lightmaxdam!
    PassiveGateCase(
        "holy_shock_on_caster_weapon_light", MODE_ENEMY_CASTER, 118, 108, -1, 1000,
        -1, 0, -1, 0,
        STAT_LIGHT_MIN, 1, STAT_LIGHT_MAX, 180,
    ),
    # 8. Cloak of Shadows OFF (passivestate = -1): grants NOTHING passively!
    PassiveGateCase(
        "cloak_of_shadows_off_no_passive", MODE_PASSIVE_OFF, 264, 153, -1, 1000,
        -1, 0, -1, 0,
        STAT_ARMOR_PCT, 55, -1, 0,
    ),
    # 9. Fanaticism OFF (passivestate = -1): grants NOTHING!
    PassiveGateCase(
        "fanaticism_off_no_passive", MODE_PASSIVE_OFF, 122, 49, -1, 1000,
        STAT_DAMAGE_PCT, 100, STAT_ATTACK_RATE, 27,
        STAT_DAMAGE_PCT, 200, -1, 0,
    ),
    # 10. Fanaticism ON (do 65 caster): passivestat damagepercent (200) OVERWRITES aurastat damagepercent (100) -> 200, NOT 300 and NOT 100!
    PassiveGateCase(
        "fanaticism_on_caster_overwrites_ed", MODE_FRIENDLY_CASTER, 122, 49, -1, 1000,
        STAT_DAMAGE_PCT, 100, STAT_ATTACK_RATE, 27,
        STAT_DAMAGE_PCT, 200, -1, 0,
    ),
    # 11. Resist Fire OFF (passivestate > 0, aurastate OFF): grants passive +5 maxfireresist!
    PassiveGateCase(
        "resist_fire_off_passive_maxres", MODE_PASSIVE_OFF, 100, 35, 110, 1000,
        STAT_MAX_FIRE_RES, 10, -1, 0,
        STAT_MAX_FIRE_RES, 5, -1, 0,
    ),
    # 12. Resist Fire ON (passivestate > 0, aurastate ON): FUN_00646d60 suppresses passivestate -> ONLY aurastat +10 maxfireresist, NOT +15!
    PassiveGateCase(
        "resist_fire_on_suppresses_passive", MODE_FRIENDLY_CASTER, 100, 35, 110, 1000,
        STAT_MAX_FIRE_RES, 10, -1, 0,
        STAT_MAX_FIRE_RES, 5, -1, 0,
    ),
    # 13. Blessed Aim OFF (passivestate = penetrate): grants passive +50% AR!
    PassiveGateCase(
        "blessed_aim_off_passive_ar", MODE_PASSIVE_OFF, 108, 40, 29, 1000,
        STAT_TOHIT_PCT, 210, -1, 0,
        STAT_TOHIT_PCT, 50, -1, 0,
    ),
    # 14. Blessed Aim ON (aurastate active via merc/self): FUN_00646d60 suppresses penetrate -> ONLY aurastat +210% AR, NOT +260%!
    PassiveGateCase(
        "blessed_aim_on_suppresses_passive", MODE_FRIENDLY_CASTER, 108, 40, 29, 1000,
        STAT_TOHIT_PCT, 210, -1, 0,
        STAT_TOHIT_PCT, 50, -1, 0,
    ),
)


def s32(v: int) -> int:
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


def model(c: PassiveGateCase, *, bug: str | None = None) -> dict[int, int]:
    out: dict[int, int] = {}

    # 1. Active aura caster list (do 65 / 66 / 81)
    aura_active = c.mode in (MODE_PASSIVE_ON, MODE_FRIENDLY_CASTER, MODE_ENEMY_CASTER, MODE_HOLY_FREEZE_CASTER)
    if c.mode == MODE_FRIENDLY_CASTER:
        aura_list: dict[int, int] = {}
        for st, val in ((c.astat1, c.aval1), (c.astat2, c.aval2)):
            if st > 0 and val != 0:
                aura_list[st] = val
                if st == STAT_ATTACK_RATE:
                    aura_list[STAT_OTHER_ANIM] = val
        if c.passivestate <= 0 and c.mana > 0:
            for st, val in ((c.pstat1, c.pval1), (c.pstat2, c.pval2), (c.pstat3, c.pval3)):
                if st > 0 and val != 0:
                    if bug == "fana_adds_instead_of_overwrites":
                        aura_list[st] = aura_list.get(st, 0) + val
                    elif bug != "no_caster_friendly_passivestat":
                        aura_list[st] = val
        for st, val in aura_list.items():
            out[st] = out.get(st, 0) + val
    elif c.mode in (MODE_ENEMY_CASTER, MODE_HOLY_FREEZE_CASTER):
        if bug != "no_caster_enemy_passivestat":
            for st, val in ((c.pstat1, c.pval1), (c.pstat2, c.pval2), (c.pstat3, c.pval3)):
                if st > 0 and val != 0:
                    out[st] = out.get(st, 0) + val

    # 2. Passive refresh (FUN_00646d60)
    run_passive = (bug == "ignore_passivestate") or (c.passivestate > 0)
    if run_passive:
        suppressed = (bug != "ignore_aurastate_suppress") and (c.aurastate > 0 and aura_active)
        if not suppressed:
            for st, val in ((c.pstat1, c.pval1), (c.pstat2, c.pval2), (c.pstat3, c.pval3)):
                if st < 0:
                    break
                out[st] = out.get(st, 0) + val
    return out


class PassiveGateOracle:
    """Runs game.exe's real FUN_00646d60, FUN_005cf010, FUN_005cf3a0, FUN_005d0920,
    FUN_0056b740, and FUN_005cedc0."""

    def __init__(self) -> None:
        self.e = emu.Emu()
        e = self.e

        self.tables = e.alloc(0x1000)
        self.skills_tbl = e.alloc(300 * SKILL_STRIDE)
        e.w32(self.tables + 0xB98, self.skills_tbl)
        e.w32(self.tables + 0xBA0, 300)
        e.w32(self.tables + 0xC4, 200)
        e.w32(self.tables + 0xBD4, 400)
        e.w32(0x744304, self.tables)

        self.game = e.alloc(0x200)
        self.unit = e.alloc(0x100)
        self.isc = e.alloc(0x40)

        self.state_lists: dict[int, int] = {}      # state_id -> list_handle
        self.list_stats: dict[int, dict[int, int]] = {}  # list_handle -> {stat: val}
        self.active_states: set[int] = set()
        self.next_list = 0x2000
        self.calc_map: dict[int, int] = {}
        self.mana = 1000

        # Stat-list & state hooks
        e.hook(0x643810, lambda _em: 0x3000, 0)    # unit_get_skill_by_id -> non-null skill node
        e.hook(0x6442A0, lambda _em: 6, 3)         # skill_get_level -> 6
        e.hook(0x45C4F0, lambda _em: self.isc, 0)  # ItemStatCost row (flags = 0)
        e.hook(0x554010, lambda _em: self.game, 0)
        e.hook(0x57AF30, lambda _em: (-50) & 0xFFFFFFFF, 0)
        e.hook(0x5C3540, lambda em: em.arg(0) & 0xFFFFFFFF, 1)
        e.hook(0x644B10, lambda _em: 0, 2)         # mana cost = 0
        e.hook(0x56CD50, lambda _em: 50, 3)        # next frame
        e.hook(0x44BE50, lambda _em: 0, 0)         # player unit (type 0)
        e.hook(0x625480, lambda em: self.mana if em.arg(1) == 8 else 0, 3)
        e.hook(0x623F50, lambda _em: 0, 3)
        e.hook(0x620BB0, lambda _em: 0x4000, 1)    # get_room
        e.hook(0x61AB00, lambda _em: 1, 1)         # in town so do 66/81 skip walk after caster self-apply
        e.hook(0x56B7E0, lambda _em: 0, 9)         # skip ally walk (testing caster + passive)
        e.hook(0x639DF0, lambda em: int(em.arg(1) in self.active_states), 2)
        e.hook(0x639E30, lambda _em: 0, 3)
        e.hook(0x625D00, lambda _em: 0, 3)

        def hook_set_state(em):
            state, on = em.arg(1), em.arg(2)
            if on:
                self.active_states.add(state)
            else:
                self.active_states.discard(state)
            return 0

        def hook_get_list(em):
            return self.state_lists.get(em.arg(1), 0)

        def hook_remove_list(em):
            handle = em.arg(1)
            for st, h in list(self.state_lists.items()):
                if h == handle:
                    del self.state_lists[st]
                    self.list_stats.pop(handle, None)
                    self.active_states.discard(st)
            return 0

        def hook_ensure_passive_list(em):
            # FUN_00643620(ECX=unit? no, EAX/EBX/stack): in 0x646e25..0x646e30:
            # EBX = passivestate, stack[0] = level, EDI = unit!
            state = em.mu.reg_read(emu.UC_X86_REG_EBX)
            if state not in self.state_lists:
                h = self.next_list
                self.next_list += 0x40
                self.state_lists[state] = h
                self.list_stats[h] = {}
                self.active_states.add(state)
            return self.state_lists[state]

        def hook_put_state(em):
            # FUN_0056e970(ECX=req): req+0x1c is state
            req = em.mu.reg_read(emu.UC_X86_REG_ECX)
            state = em.r32(req + 0x1C)
            h = self.state_lists.get(state)
            if h is None:
                h = self.next_list
                self.next_list += 0x40
                self.state_lists[state] = h
                self.list_stats[h] = {}
                self.active_states.add(state)
            return h

        def hook_set_stat(em):
            handle, stat, val = em.arg(0), em.arg(1), s32(em.arg(2))
            if handle in self.list_stats and stat not in (0x15E, 0x15F):
                self.list_stats[handle][stat] = val
            return 0

        e.hook(0x639DB0, hook_set_state, 3)
        e.hook(0x6256B0, hook_get_list, 2)
        e.hook(0x6277E0, hook_remove_list, 2)
        e.hook(0x626CD0, lambda _em: 0, 1)
        e.hook(0x643620, hook_ensure_passive_list, 1)
        e.hook(0x56E970, hook_put_state, 0)
        e.hook(0x627150, hook_set_stat, 4)
        e.hook(0x646CA0, lambda em: self.calc_map.get(em.arg(1), 0) & 0xFFFFFFFF, 4)

    def _zero(self, addr: int, size: int) -> None:
        self.e.mu.mem_write(addr, b"\x00" * size)

    def _w16(self, addr: int, val: int) -> None:
        self.e.mu.mem_write(addr, struct.pack("<h", val))

    def run(self, c: PassiveGateCase) -> dict[int, int]:
        e = self.e
        self.state_lists.clear()
        self.list_stats.clear()
        self.active_states.clear()
        self.next_list = 0x2000
        self.mana = c.mana
        self._zero(self.game, 0x200)
        self._zero(self.unit, 0x100)
        self._zero(self.isc, 0x40)

        srow = self.skills_tbl + c.skill_id * SKILL_STRIDE
        self._zero(srow, SKILL_STRIDE)
        self._w16(srow + 0x80, c.aurastate)
        self._w16(srow + 0x82, c.aurastate)
        self._w16(srow + 0x94, c.passivestate)
        self._w16(srow + 0x96, -1)  # passiveitype = none

        # Fill aurastat1..6 (+0x54, 6 x i16) and auracalc1..6 (+0x68, 6 x u32)
        self.calc_map = {}
        astats = [c.astat1, c.astat2, -1, -1, -1, -1]
        avals = [c.aval1, c.aval2, 0, 0, 0, 0]
        for k in range(6):
            self._w16(srow + 0x54 + 2 * k, astats[k])
            tok = 100 + k
            e.w32(srow + 0x68 + 4 * k, tok)
            self.calc_map[tok] = avals[k]

        # Fill passivestat1..5 (+0x98, 5 x i16) and passivecalc1..5 (+0xa4, 5 x u32)
        pstats = [c.pstat1, c.pstat2, c.pstat3, -1, -1]
        pvals = [c.pval1, c.pval2, c.pval3, 0, 0]
        for k in range(5):
            self._w16(srow + 0x98 + 2 * k, pstats[k])
            tok = 200 + k
            e.w32(srow + 0xA4 + 4 * k, tok)
            self.calc_map[tok] = pvals[k]

        # First run passive refresh (initial state before aura activates)
        e.call(ADDR_PASSIVE_REFRESH, self.unit, c.skill_id)

        # Then activate aura if mode requests it, followed by passive refresh (FUN_00646f20)
        if c.mode == MODE_FRIENDLY_CASTER:
            e.call(ADDR_FRIENDLY_AURA, c.skill_id, 6, ecx=self.game, edx=self.unit)
            e.call(ADDR_PASSIVE_REFRESH, self.unit, c.skill_id)
        elif c.mode == MODE_ENEMY_CASTER:
            e.call(ADDR_ENEMY_AURA, c.skill_id, 6, ecx=self.game, edx=self.unit)
            e.call(ADDR_PASSIVE_REFRESH, self.unit, c.skill_id)
        elif c.mode == MODE_HOLY_FREEZE_CASTER:
            e.call(ADDR_HOLY_FREEZE, c.skill_id, 6, ecx=self.game, edx=self.unit)
            e.call(ADDR_PASSIVE_REFRESH, self.unit, c.skill_id)
        elif c.mode == MODE_PASSIVE_ON:
            if c.aurastate > 0:
                self.active_states.add(c.aurastate)
            e.call(ADDR_PASSIVE_REFRESH, self.unit, c.skill_id)

        totals: dict[int, int] = {}
        for stats in self.list_stats.values():
            for st, val in stats.items():
                totals[st] = totals.get(st, 0) + val
        return {k: v for k, v in totals.items() if v != 0}


def dump_cases(oracle: PassiveGateOracle) -> None:
    print("// Stock game.exe 1.14d, FUN_00646d60 / FUN_005cf010 / FUN_005cf3a0 / FUN_005d0920; generated by tools/emu/passive_stats_gate.py --dump-cases.")
    print("struct PassiveGateCase {")
    print("    const char* name;")
    print("    int mode;")
    print("    int skill_id;")
    print("    int aurastate;")
    print("    int passivestate;")
    print("    int astat1;")
    print("    int aval1;")
    print("    int astat2;")
    print("    int aval2;")
    print("    int pstat1;")
    print("    int pval1;")
    print("    int pstat2;")
    print("    int pval2;")
    print("    int pstat3;")
    print("    int pval3;")
    print("    int want_count;")
    print("    int want_stat[4];")
    print("    int want_val[4];")
    print("};")
    print()
    print("inline constexpr PassiveGateCase kPassiveGateCases[] = {")
    for c in CASES:
        got = oracle.run(c)
        items = sorted(got.items())
        stats = [k for k, _ in items] + [-1] * (4 - len(items))
        vals = [v for _, v in items] + [0] * (4 - len(items))
        st_s = ", ".join(map(str, stats))
        vl_s = ", ".join(map(str, vals))
        print(f'    {{ "{c.name}", {c.mode}, {c.skill_id}, {c.aurastate}, {c.passivestate}, '
              f'{c.astat1}, {c.aval1}, {c.astat2}, {c.aval2}, '
              f'{c.pstat1}, {c.pval1}, {c.pstat2}, {c.pval2}, {c.pstat3}, {c.pval3}, '
              f'{len(items)}, {{ {st_s} }}, {{ {vl_s} }} }},')
    print("};")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dump-cases", action="store_true")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    oracle = PassiveGateOracle()
    if args.dump_cases:
        dump_cases(oracle)
        return 0

    mismatches = 0
    for c in CASES:
        got = oracle.run(c)
        want = model(c)
        if got != want:
            print(f"FAIL {c.name}: game.exe={got} model={want}")
            mismatches += 1
        else:
            print(f"OK   {c.name}: {got}")

    if mismatches:
        return 1

    print(f"PASS: {len(CASES)} passive-gate cases match game.exe")

    if args.mutation_check:
        muts = (
            "ignore_passivestate",
            "ignore_aurastate_suppress",
            "fana_adds_instead_of_overwrites",
            "no_caster_friendly_passivestat",
            "no_caster_enemy_passivestat",
        )
        for mut in muts:
            caught = any(oracle.run(c) != model(c, bug=mut) for c in CASES)
            if not caught:
                print(f"FAIL mutation not caught: {mut}")
                return 1
            print(f"OK   mutation caught: {mut}")
        print(f"PASS: all {len(muts)} mutations caught")

    return 0


if __name__ == "__main__":
    sys.exit(main())
