#!/usr/bin/env python3
"""Differential oracle for death blasts (FUN_005a2620 Fire Enchanted,
FUN_005a3ef0 Suicide Minion) and MonProp thorns (FUN_005bf670) through real
Game.exe FUN_0057c1e0 -> FUN_0057c140 -> FUN_0057bf80 -> FUN_0057be00 /
FUN_0057bf10.

What game.exe does:
  1. FUN_005bf670(ECX game, EDX unused, stack defender, stack striker, ...,
     stack stat_key):
     - Checks striker->flags & 4 (UNITFLAG_TARGETABLE); returns 0 if clear.
     - Reads stat_key on defender via FUN_00625500; returns 0 if <= 0.
     - Builds a D2Damage record with flags |= 0x4021 and physical (+0x08) =
       thorns << 8, then calls FUN_0057c6c0 -> FUN_0057c1e0 -> FUN_0057bf80.
  2. FUN_005a2620 (Fire Enchanted death blast):
     - Builds a D2Damage record with physical (+0x08) = roll << 6 and fire
       (+0x10) = roll << 6 (keeping 256ths precision, no early / 256), then
       calls FUN_0057e090 -> FUN_0057c6c0 -> FUN_0057c1e0.
  3. FUN_005a3ef0 (Suicide Minion death blast):
     - Builds a D2Damage record with physical (+0x08) = pts << 8 plus fire
       (+0x10) = pts << 8 (aip1 == 1) or cold (+0x24) = pts << 8 and cold_len
       (+0x30) = aip1 (aip1 >= 2), then calls FUN_0057e090 -> FUN_0057c6c0 ->
       FUN_0057c1e0.
  4. FUN_0057c1e0:
     - FUN_0057c140 zeroes cold_len on cannot_be_frozen (stat 0x99), else
       halves it on half_freeze (stat 0x76).
     - FUN_0057bf80 subtracts flat DR (stat 0x22 << 8) BEFORE percent DR
       (stat 0x24) on physical, and subtracts MDR (stat 0x23 << 8) BEFORE
       elemental resistance and gear absorb (FUN_0057bf10) on fire / cold,
       storing signed negative remainders when flat exceeds the field.
     - cold_len (+0x30) takes cold resist only (flat_idx 0, never MDR).
     - Sums all reduced fields signed into total (+0x4c); excess flat DR
       offsets fire/cold and excess MDR offsets physical in the same blast.

Run:
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \\
      /opt/emu/bin/python death_blast_thorns.py
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \\
      /opt/emu/bin/python death_blast_thorns.py --mutation-check
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \\
      /opt/emu/bin/python death_blast_thorns.py --dump-cases > ../../tests/death_blast_thorns_cases.inc.tmp \\
      && mv ../../tests/death_blast_thorns_cases.inc.tmp ../../tests/death_blast_thorns_cases.inc
"""
import argparse
import sys
from dataclasses import dataclass

import emu

ADDR_THORNS = 0x5BF670
ADDR_REDUCE_RECORD = 0x57C1E0

STAT_DR_FLAT = 0x22
STAT_MDR = 0x23
STAT_DR_PCT = 0x24
STAT_FIRE_RES = 0x27
STAT_COLD_RES = 0x2B
STAT_THORNS = 78
STAT_HALF_FREEZE = 0x76
STAT_ABS_FIRE_PCT = 0x8E
STAT_ABS_FIRE_FLAT = 0x8F
STAT_ABS_COLD_PCT = 0x94
STAT_ABS_COLD_FLAT = 0x95
STAT_CBF = 0x99


class OracleMismatch(AssertionError):
    """Raised when the Python model diverges from Game.exe."""


@dataclass(frozen=True)
class ThornsCase:
    name: str
    striker_type: int      # 0 player, 1 monster/pet
    striker_flags: int     # bit 2 (0x4) = targetable
    thorns: int
    dr_pct: int
    dr_flat: int


@dataclass(frozen=True)
class BlastCase:
    name: str
    phys_fine: int
    elem_type: int         # -1 none, 0 fire, 2 cold
    elem_fine: int
    chill_frames: int
    dr_pct: int
    dr_flat: int
    mdr: int
    fire_res: int
    cold_res: int
    abs_pct: int
    abs_flat: int
    half_freeze: int
    cannot_freeze: int


THORNS_CASES = [
    ThornsCase("player_test_game_dr20_flat3", 0, 0x04, 40, 20, 3),
    ThornsCase("player_dr50_flat20", 0, 0x04, 100, 50, 20),
    ThornsCase("player_amp_neg100_flat10", 0, 0x04, 40, -100, 10),
    ThornsCase("player_flat_exceeds_thorns", 0, 0x04, 40, 25, 50),
    ThornsCase("pet_fade_dr25", 1, 0x04, 40, 25, 0),
    ThornsCase("pet_decrep_dr_neg50", 1, 0x04, 40, -50, 0),
    ThornsCase("untargetable_raven_skipped", 1, 0x00, 40, 0, 0),
]

BLAST_CASES = [
    # Fire Enchanted (roll << 6 keeps 256ths fractional bits: 103 << 6 = 6592 = 25.75 pts)
    BlastCase("fe_fractional_dr_mdr", 103 << 6, 0, 103 << 6, 0, 20, 5, 4, 50, 0, 0, 0, 0, 0),
    BlastCase("fe_dr_flat_overflow_into_fire", 103 << 6, 0, 103 << 6, 0, 20, 40, 0, 0, 0, 0, 0, 0, 0),
    BlastCase("fe_mdr_overflow_into_phys", 103 << 6, 0, 103 << 6, 0, 0, 0, 40, 0, 0, 0, 0, 0, 0),
    BlastCase("fe_fire_absorb_pct_and_flat", 200 << 6, 0, 200 << 6, 0, 10, 2, 3, 50, 0, 20, 5, 0, 0),
    BlastCase("fe_amp_neg100_flat_before_pct", 160 << 6, 0, 160 << 6, 0, -100, 10, 5, 75, 0, 0, 0, 0, 0),
    # Suicide Minion (pts << 8 physical + cold/fire + chill)
    BlastCase("suicide_cold_dr_mdr_chill", 60 << 8, 2, 60 << 8, 15, 25, 10, 8, 0, 50, 0, 0, 0, 0),
    BlastCase("suicide_cold_mdr_exceeds_still_chills", 60 << 8, 2, 60 << 8, 15, 0, 0, 80, 0, 50, 0, 0, 0, 0),
    BlastCase("suicide_cold_cbf_zeroes_chill", 60 << 8, 2, 60 << 8, 15, 0, 0, 0, 0, 0, 0, 0, 0, 1),
    BlastCase("suicide_cold_half_freeze", 60 << 8, 2, 60 << 8, 15, 0, 0, 0, 0, 0, 0, 0, 1, 0),
    BlastCase("suicide_fire_dr_mdr", 50 << 8, 0, 50 << 8, 0, 50, 10, 10, 75, 0, 0, 0, 0, 0),
    BlastCase("suicide_phys_only", 50 << 8, -1, 0, 0, 50, 10, 0, 0, 0, 0, 0, 0, 0),
]


def s32(v: int) -> int:
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


def trunc_div(a: int, b: int) -> int:
    return int(a / b) if a * b >= 0 else -((-a) // b) if a < 0 else -(a // (-b))


def mul_div(value: int, num: int, den: int) -> int:
    return trunc_div(value * num, den)


def reduce_fine_signed(fine: int, pct: int, flat: int, *, bug: str | None = None) -> int:
    if fine <= 0:
        return 0
    clamped = max(-100, min(100, pct))
    if bug == "flat_after_pct":
        after = mul_div(fine, 100 - clamped, 100) if clamped != 0 else fine
        return after - (flat << 8)
    after = fine - (flat << 8)
    if after > 0 and clamped != 0:
        after = mul_div(after, 100 - clamped, 100)
    return after


def elemental_fine(field: int, mdr: int, res: int, abs_pct: int, abs_flat: int, *, bug: str | None = None) -> tuple[int, int]:
    if field <= 0:
        return 0, 0
    if bug == "ignore_mdr":
        mdr = 0
    after = field - (mdr << 8)
    if after > 0 and res != 0:
        clamped = max(-100, min(100, res))
        after = mul_div(after, 100 - clamped, 100)
    before_abs = after
    if bug != "ignore_absorb":
        if abs_pct > 0:
            after -= mul_div(after, min(abs_pct, 40), 100)
        if abs_flat > 0:
            after -= min(abs_flat << 8, after)
    return after, before_abs - after


def model_thorns(c: ThornsCase, *, bug: str | None = None) -> dict:
    if (c.striker_flags & 4) == 0 or c.thorns <= 0:
        return {"ret": 0, "called": 0, "phys_fine": 0, "total": 0}
    pct = min(c.dr_pct, 50) if c.striker_type == 0 else c.dr_pct
    if bug == "pet_ignore_dr" and c.striker_type == 1:
        pct = 0
    fine = reduce_fine_signed(c.thorns << 8, pct, c.dr_flat, bug=bug)
    return {"ret": 1, "called": 1, "phys_fine": fine, "total": fine}


def model_blast(c: BlastCase, *, bug: str | None = None) -> dict:
    phys_in = ((c.phys_fine >> 8) << 8) if bug == "truncate_fe_fine" else c.phys_fine
    elem_in = ((c.elem_fine >> 8) << 8) if bug == "truncate_fe_fine" else c.elem_fine

    phys = reduce_fine_signed(phys_in, min(c.dr_pct, 50), c.dr_flat, bug=bug)
    fire = 0
    cold = 0
    took = 0
    if c.elem_type == 0 and elem_in > 0:
        fire, took = elemental_fine(elem_in, c.mdr, c.fire_res, c.abs_pct, c.abs_flat, bug=bug)
    elif c.elem_type == 2 and elem_in > 0:
        cold, took = elemental_fine(elem_in, c.mdr, c.cold_res, c.abs_pct, c.abs_flat, bug=bug)

    chill = 0
    if c.elem_type == 2 and c.chill_frames > 0:
        if c.cannot_freeze:
            chill = 0
        else:
            base = c.chill_frames // 2 if c.half_freeze else c.chill_frames
            chill = mul_div(base, 100 - max(-100, min(100, c.cold_res)), 100)
        if bug == "gate_chill_on_cold_dmg" and cold <= 0:
            chill = 0

    if bug == "clamp_each_field":
        total = max(phys, 0) + max(fire, 0) + max(cold, 0)
    else:
        total = phys + fire + cold
    return {
        "phys_fine": phys,
        "fire_fine": fire,
        "cold_fine": cold,
        "cold_len": chill,
        "absorbed": took,
        "total": total,
    }


class DeathBlastThornsOracle:
    def __init__(self) -> None:
        self.e = emu.Emu()
        e = self.e
        self.game = e.alloc(0x200)
        self.defender = e.alloc(0x100)
        self.striker = e.alloc(0x100)
        self.dmg = e.alloc(0x100)
        self.diff_row = e.alloc(0x100)

        self.stats: dict[tuple[int, int], int] = {}
        self.thorns_capture: dict = {}

        # DifficultyLevels row (classic Normal: 0 resist penalty, 0 offsets)
        e.hook(0x611D30, lambda em: self.diff_row, 1)
        # Unit predicates (no prime evil, no undead/demon, no player-owned check)
        e.stub(0, {
            0x63EE90: 1,   # is_player_owned_monster
            0x63E990: 1,   # is_undead
            0x63E940: 1,   # is_demon
            0x639DF0: 2,   # check_state
            0x5C0C30: 3,   # raise_event 0xb (no Bone/Cyclone Armor active)
            0x5347D0: 7,   # damage debug log
            0x5347E0: 3,   # absorb debug log
            0x57CEE0: 2,   # apply_hit_result (called by FUN_005bf670 after FUN_0057c6c0)
        })
        e.hook(0x57C060, lambda em: 100, 0)  # pair damage percent = 100%

        def hook_get_stat(em):
            unit = em.arg(0)
            stat = em.arg(1)
            return self.stats.get((unit, stat), 0) & 0xFFFFFFFF

        def hook_get_stat_accr(em):
            unit = em.arg(0)
            stat = em.arg(1)
            return self.stats.get((unit, stat), 0) & 0xFFFFFFFF

        e.hook(0x625480, hook_get_stat, 3)
        e.hook(0x625500, hook_get_stat_accr, 3)

        # FUN_005bf670 calls FUN_0057c6c0(ECX game, EDX defender, stack striker, stack 1, stack dmg).
        # Capture the 0x70-byte D2Damage record it built, then run_thorns feeds it
        # into REAL unhooked FUN_0057c1e0 at top level (avoiding nested Unicorn emu_start).
        def hook_apply_damage(em):
            rec = em.arg(2)
            self.thorns_capture["called"] = 1
            self.thorns_capture["attacker"] = em.mu.reg_read(emu.UC_X86_REG_EDX)
            self.thorns_capture["victim"] = em.arg(0)
            self.thorns_capture["record"] = bytes(em.mu.mem_read(rec, 0x70))
            return 0

        e.hook(0x57C6C0, hook_apply_damage, 3)

    def _zero(self, addr: int, size: int) -> None:
        self.e.mu.mem_write(addr, b"\x00" * size)

    def run_thorns(self, c: ThornsCase) -> dict:
        e = self.e
        self._zero(self.game, 0x200)
        self._zero(self.defender, 0x100)
        self._zero(self.striker, 0x100)
        self._zero(self.diff_row, 0x100)

        gv = e.view("game", self.game)
        gv.difficulty = 0
        gv.expansion = 0

        dv = e.view("unit", self.defender)
        dv.type = 1
        sv = e.view("unit", self.striker)
        sv.type = c.striker_type
        sv.flags = c.striker_flags & 0xFFFFFFFF

        self.stats.clear()
        self.stats[(self.defender, STAT_THORNS)] = c.thorns
        self.stats[(self.striker, STAT_DR_PCT)] = c.dr_pct
        self.stats[(self.striker, STAT_DR_FLAT)] = c.dr_flat

        self.thorns_capture = {"called": 0}
        # FUN_005bf670(ECX game, EDX unused, stack defender, stack striker, stack dmg_rec, stack stat_key, stack unused)
        ret = e.call(ADDR_THORNS, self.defender, self.striker, 0, STAT_THORNS << 16, 0, ecx=self.game, edx=0)
        phys_fine = 0
        total = 0
        if self.thorns_capture["called"]:
            e.mu.mem_write(self.dmg, self.thorns_capture["record"])
            e.call(ADDR_REDUCE_RECORD, self.thorns_capture["victim"], self.dmg, ecx=self.game, edx=self.thorns_capture["attacker"])
            rec = e.view("damage", self.dmg)
            phys_fine = s32(rec.physical)
            total = s32(rec.total)
        return {
            "ret": ret,
            "called": self.thorns_capture["called"],
            "phys_fine": phys_fine,
            "total": total,
        }

    def run_blast(self, c: BlastCase) -> dict:
        e = self.e
        self._zero(self.game, 0x200)
        self._zero(self.defender, 0x100)
        self._zero(self.striker, 0x100)
        self._zero(self.dmg, 0x100)
        self._zero(self.diff_row, 0x100)

        gv = e.view("game", self.game)
        gv.difficulty = 0
        gv.expansion = 0

        # Monster attacker -> player target (classic Normal: 0 resist penalty, 50% player physical DR cap)
        av = e.view("unit", self.defender)
        av.type = 1
        tv = e.view("unit", self.striker)
        tv.type = 0
        tv.flags = 0x04

        rec = e.view("damage", self.dmg)
        rec.physical = c.phys_fine
        if c.elem_type == 0:
            rec.fire = c.elem_fine
        elif c.elem_type == 2:
            rec.cold = c.elem_fine
            rec.cold_len = c.chill_frames

        self.stats.clear()
        self.stats[(self.striker, STAT_DR_PCT)] = c.dr_pct
        self.stats[(self.striker, STAT_DR_FLAT)] = c.dr_flat
        self.stats[(self.striker, STAT_MDR)] = c.mdr
        self.stats[(self.striker, STAT_FIRE_RES)] = c.fire_res
        self.stats[(self.striker, STAT_COLD_RES)] = c.cold_res
        if c.elem_type == 0:
            self.stats[(self.striker, STAT_ABS_FIRE_PCT)] = c.abs_pct
            self.stats[(self.striker, STAT_ABS_FIRE_FLAT)] = c.abs_flat
        elif c.elem_type == 2:
            self.stats[(self.striker, STAT_ABS_COLD_PCT)] = c.abs_pct
            self.stats[(self.striker, STAT_ABS_COLD_FLAT)] = c.abs_flat
        self.stats[(self.striker, STAT_HALF_FREEZE)] = c.half_freeze
        self.stats[(self.striker, STAT_CBF)] = c.cannot_freeze

        e.call(ADDR_REDUCE_RECORD, self.striker, self.dmg, ecx=self.game, edx=self.defender)
        return {
            "phys_fine": s32(rec.physical),
            "fire_fine": s32(rec.fire),
            "cold_fine": s32(rec.cold),
            "cold_len": s32(rec.cold_len),
            "absorbed": s32(rec.absorbed),
            "total": s32(rec.total),
        }


def verify(oracle: DeathBlastThornsOracle, *, bug: str | None = None) -> tuple[list[dict], list[dict]]:
    thorns_out = []
    for c in THORNS_CASES:
        got = oracle.run_thorns(c)
        want = model_thorns(c, bug=bug)
        if got != want:
            raise OracleMismatch(f"thorns {c.name}: game.exe={got} model={want}")
        thorns_out.append(got)
    blast_out = []
    for c in BLAST_CASES:
        got = oracle.run_blast(c)
        want = model_blast(c, bug=bug)
        if got != want:
            raise OracleMismatch(f"blast {c.name}: game.exe={got} model={want}")
        blast_out.append(got)
    return thorns_out, blast_out


def dump_cases(thorns_out: list[dict], blast_out: list[dict]) -> None:
    print("// Generated by tools/emu/death_blast_thorns.py --dump-cases")
    print("// Frozen Game.exe 1.14d oracle vectors for FUN_005bf670 and FUN_0057c1e0 (FUN_005a2620 / FUN_005a3ef0).")
    print("struct ThornsOracleCase {")
    print("    const char* name;")
    print("    int striker_type;")
    print("    unsigned int striker_flags;")
    print("    int thorns, dr_pct, dr_flat;")
    print("    int expected_ret, expected_called, expected_phys_fine, expected_total;")
    print("};")
    print("inline constexpr ThornsOracleCase kThornsCases[] = {")
    for c, r in zip(THORNS_CASES, thorns_out, strict=True):
        print(
            f'    {{ "{c.name}", {c.striker_type}, {c.striker_flags}u, '
            f'{c.thorns}, {c.dr_pct}, {c.dr_flat}, '
            f'{r["ret"]}, {r["called"]}, {r["phys_fine"]}, {r["total"]} }},'
        )
    print("};")
    print("")
    print("struct BlastOracleCase {")
    print("    const char* name;")
    print("    int phys_fine, elem_type, elem_fine, chill_frames;")
    print("    int dr_pct, dr_flat, mdr, fire_res, cold_res, abs_pct, abs_flat;")
    print("    int half_freeze, cannot_freeze;")
    print("    int expected_phys_fine, expected_fire_fine, expected_cold_fine;")
    print("    int expected_cold_len, expected_absorbed, expected_total;")
    print("};")
    print("inline constexpr BlastOracleCase kBlastCases[] = {")
    for c, r in zip(BLAST_CASES, blast_out, strict=True):
        print(
            f'    {{ "{c.name}", {c.phys_fine}, {c.elem_type}, {c.elem_fine}, {c.chill_frames}, '
            f'{c.dr_pct}, {c.dr_flat}, {c.mdr}, {c.fire_res}, {c.cold_res}, {c.abs_pct}, {c.abs_flat}, '
            f'{c.half_freeze}, {c.cannot_freeze}, '
            f'{r["phys_fine"]}, {r["fire_fine"]}, {r["cold_fine"]}, '
            f'{r["cold_len"]}, {r["absorbed"]}, {r["total"]} }},'
        )
    print("};")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dump-cases", action="store_true")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    oracle = DeathBlastThornsOracle()
    thorns_out, blast_out = verify(oracle)

    if args.dump_cases:
        dump_cases(thorns_out, blast_out)
        return 0

    if args.mutation_check:
        mutations = (
            "flat_after_pct",
            "ignore_mdr",
            "ignore_absorb",
            "truncate_fe_fine",
            "clamp_each_field",
            "gate_chill_on_cold_dmg",
            "pet_ignore_dr",
        )
        for bug in mutations:
            try:
                verify(oracle, bug=bug)
            except OracleMismatch:
                continue
            print(f"FAIL: mutation {bug} was not caught", file=sys.stderr)
            return 1
        print(f"PASS: {len(THORNS_CASES)} thorns + {len(BLAST_CASES)} blast cases; {len(mutations)}/{len(mutations)} mutations caught")
        return 0

    print(f"PASS: {len(THORNS_CASES)} thorns + {len(BLAST_CASES)} blast cases match Game.exe")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
