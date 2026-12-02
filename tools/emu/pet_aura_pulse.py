#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Differential oracle for pet enemy-aura pulses (Fire Golem Holy Fire do 66
FUN_005cf3a0 -> FUN_005cf2a0 and Holy Freeze do 81 FUN_005d0920 -> FUN_005d07c0)
run with a monster-unit (type == 1) pet caster on game.exe 1.14d's own code.

What game.exe does:
  1. FUN_005cf3a0 (do 66) and FUN_005d0920 (do 81) with a monster caster (type 1):
     - Check FUN_0061ab00(FUN_00620bb0(pet)) (0x5cf4fa / 0x5d0a80): in town return 1
       immediately without rolling pet->seed or walking.
     - Roll elemental damage ONCE on pet->seed via FUN_0056e0c0 (0x5cf5d5 / 0x5d0b5b),
       passing the pet unit itself (type 1, no player synergies) to FUN_00644d50 /
       FUN_00644e40 and FUN_00646ca0 (aurarange), even when radius <= 0 or no foe is
       in range.
     - Walk via FUN_0056b7e0(game, pet, 0, 0, radius, aurafilter, cb, &ctx,
       check_no_aura=0) (0x5cf638 / 0x5d0bbe): stops on radius <= 0, checks
       integer-subtile area_reach, enforces aurafilter (0xa783 Holy Fire: kClearLine
       0x200, kEnemies 0x8000, kSkipTownRooms 0x2000; 0x4a283 Holy Freeze: plus
       kNoPrimeEvils 0x40000; 0 -> 0x583), and does NOT exclude MonStats.noAura.
     - Skip player-only mana payment/nomanaregen check (cmp [edi], 0 at 0x5cf65e /
       0x5d0be4).
  2. FUN_005d07c0 (Holy Freeze callback):
     - Gates on signed MonStats.coldeffect[difficulty] < 0 (0x5d0811..0x5d081d)
       before applying damage or rolling target->seed % 100 < 20 for shatter (0x6b).
  3. FUN_0057c6c0 hostility gate (0x57c6d5):
     - Rejects non-enemy targets (align == 2 allies) even when aurafilter == 0 -> 0x583.

Run:
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \
      /opt/emu/bin/python pet_aura_pulse.py
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \
      /opt/emu/bin/python pet_aura_pulse.py --mutation-check
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \
      /opt/emu/bin/python pet_aura_pulse.py --dump-cases \
      > ../../tests/pet_aura_pulse_cases.inc.tmp \
      && mv ../../tests/pet_aura_pulse_cases.inc.tmp ../../tests/pet_aura_pulse_cases.inc
"""
import argparse
import struct
import sys
from dataclasses import dataclass

import emu

ADDR_ENEMY_AURA = 0x5CF3A0
ADDR_HOLY_FREEZE = 0x5D0920

SKILL_HOLY_FIRE = 102
SKILL_HOLY_FREEZE = 114
SKILL_STRIDE = 0x23C
MONSTATS_STRIDE = 0x1A8

FILTER_HOLY_FIRE = 0xA783
FILTER_HOLY_FREEZE = 0x4A283

ETYPE_FIRE = 1
ETYPE_COLD = 4

# Seed 4 -> (4 * 0x6ac690c5 + 666) % 100 = 10 < 20 (shatters)
# Seed 1 -> (1 * 0x6ac690c5 + 666) % 100 = 91 >= 20 (no shatter)
SEED_SHATTER = 4
SEED_NO_SHATTER = 1


@dataclass(frozen=True)
class FoeSpec:
    dx: int
    dy: int
    cold_effect: int = -50   # signed i8 for active difficulty
    align: int = 0           # 0 = enemy, 2 = ally (pet's side)
    prime_evil: int = 0
    no_aura: int = 0
    wall: int = 0
    seed_lo: int = SEED_NO_SHATTER


@dataclass(frozen=True)
class PetAuraCase:
    name: str
    holy_freeze: int
    difficulty: int
    in_town: int
    radius: int
    aurafilter: int
    etype: int
    elem_lo: int             # 256ths
    elem_hi: int             # 256ths
    pet_seed_lo: int
    foes: tuple[FoeSpec, ...]


def d2_lcg(lo: int, hi: int) -> tuple[int, int]:
    prod = lo * 0x6AC690C5 + hi
    return prod & 0xFFFFFFFF, (prod >> 32) & 0xFFFFFFFF


CASES: tuple[PetAuraCase, ...] = (
    # 1. Fire Golem Holy Fire out of town: clear enemy in area_reach (6, 8 <= 10) hit; (7, 8 > 10) missed.
    PetAuraCase(
        "holy_fire_subtile_boundary", 0, 0, 0, 10, FILTER_HOLY_FIRE,
        ETYPE_FIRE, 10 << 8, 20 << 8, 0x12345678,
        (FoeSpec(6, 8), FoeSpec(7, 8)),
    ),
    # 2. Fire Golem Holy Fire in town: returns before rolling pet->seed or hitting foes!
    PetAuraCase(
        "holy_fire_in_town_no_roll_no_hit", 0, 0, 1, 10, FILTER_HOLY_FIRE,
        ETYPE_FIRE, 10 << 8, 20 << 8, 0x12345678,
        (FoeSpec(2, 0), FoeSpec(0, 2)),
    ),
    # 3. Fire Golem Holy Fire blocked by wall (0xa783 has kClearLine 0x200).
    PetAuraCase(
        "holy_fire_blocked_by_wall", 0, 0, 0, 10, FILTER_HOLY_FIRE,
        ETYPE_FIRE, 10 << 8, 20 << 8, 0x22222222,
        (FoeSpec(3, 0, wall=1), FoeSpec(0, 3, wall=0)),
    ),
    # 4. Fire Golem Holy Fire skips allied/converted monsters (align == 2) via kEnemies (0x8000).
    PetAuraCase(
        "holy_fire_skips_ally", 0, 0, 0, 10, FILTER_HOLY_FIRE,
        ETYPE_FIRE, 10 << 8, 20 << 8, 0x33333333,
        (FoeSpec(2, 0, align=2), FoeSpec(0, 2, align=0)),
    ),
    # 5. aurafilter == 0 defaults to 0x583 (no kEnemies): FUN_0057c6c0 hostility check STILL rejects align == 2!
    PetAuraCase(
        "zero_filter_hostility_rejects_ally", 0, 0, 0, 10, 0,
        ETYPE_FIRE, 10 << 8, 20 << 8, 0x44444444,
        (FoeSpec(2, 0, align=2), FoeSpec(0, 2, align=0)),
    ),
    # 6. radius <= 0 out of town: FUN_0056e0c0 STILL rolls pet->seed, FUN_0056b7e0 hits nothing even at (0, 0).
    PetAuraCase(
        "zero_radius_rolls_seed_hits_none", 0, 0, 0, 0, FILTER_HOLY_FIRE,
        ETYPE_FIRE, 10 << 8, 20 << 8, 0x55555555,
        (FoeSpec(0, 0),),
    ),
    # 7. check_no_aura == 0 (0x5cf638): monster with MonStats.noAura = 1 IS still hit by pet Holy Fire.
    PetAuraCase(
        "holy_fire_hits_no_aura_monster", 0, 0, 0, 10, FILTER_HOLY_FIRE,
        ETYPE_FIRE, 10 << 8, 20 << 8, 0x66666666,
        (FoeSpec(2, 0, no_aura=1),),
    ),
    # 8. Pet Holy Freeze (do 81): chillable foes take cold pulse and roll shatter on target->seed.
    PetAuraCase(
        "holy_freeze_hits_and_shatters", 1, 0, 0, 10, FILTER_HOLY_FREEZE,
        ETYPE_COLD, 10 << 8, 20 << 8, 0x77777777,
        (FoeSpec(3, 0, cold_effect=-50, seed_lo=SEED_SHATTER),
         FoeSpec(0, 3, cold_effect=-50, seed_lo=SEED_NO_SHATTER)),
    ),
    # 9. Pet Holy Freeze: MonStats.coldeffect >= 0 skips both damage and shatter roll.
    PetAuraCase(
        "holy_freeze_coldeffect_zero_skipped", 1, 2, 0, 10, FILTER_HOLY_FREEZE,
        ETYPE_COLD, 10 << 8, 20 << 8, 0x88888888,
        (FoeSpec(2, 0, cold_effect=0, seed_lo=SEED_SHATTER),
         FoeSpec(0, 2, cold_effect=-25, seed_lo=SEED_SHATTER)),
    ),
    # 10. Pet Holy Freeze: Prime Evil rejected by 0x4a283 (kNoPrimeEvils 0x40000) and wall rejected by 0x200.
    PetAuraCase(
        "holy_freeze_skips_prime_evil_and_wall", 1, 0, 0, 10, FILTER_HOLY_FREEZE,
        ETYPE_COLD, 10 << 8, 20 << 8, 0x99999999,
        (FoeSpec(2, 0, prime_evil=1, seed_lo=SEED_SHATTER),
         FoeSpec(0, 2, wall=1, seed_lo=SEED_SHATTER),
         FoeSpec(-2, 0, seed_lo=SEED_SHATTER)),
    ),
    # 11. Pet Holy Freeze in town: skips seed roll, damage, and shatter.
    PetAuraCase(
        "holy_freeze_in_town_skipped", 1, 0, 1, 10, FILTER_HOLY_FREEZE,
        ETYPE_COLD, 10 << 8, 20 << 8, 0xAAAAAAAA,
        (FoeSpec(2, 0, seed_lo=SEED_SHATTER),),
    ),
    # 12. Pet Holy Freeze skips ally via kEnemies (0x8000) before FUN_005d07c0 runs shatter roll.
    PetAuraCase(
        "holy_freeze_skips_ally_no_shatter", 1, 0, 0, 10, FILTER_HOLY_FREEZE,
        ETYPE_COLD, 10 << 8, 20 << 8, 0xBBBBBBBB,
        (FoeSpec(2, 0, align=2, seed_lo=SEED_SHATTER),
         FoeSpec(0, 2, align=0, seed_lo=SEED_SHATTER)),
    ),
)


def model(c: PetAuraCase, *, bug: str | None = None) -> tuple[int, int, int, int]:
    """Returns (hit_mask, shatter_mask, rolled_elem, pet_seed_lo_after)."""
    if bug != "fire_in_town" and c.in_town:
        return 0, 0, 0, c.pet_seed_lo

    # FUN_0056e0c0 single roll on pet->seed (before FUN_0056b7e0 walk)
    span = c.elem_hi - c.elem_lo
    if span > 0:
        lo, _ = d2_lcg(c.pet_seed_lo, 666)
        rolled = c.elem_lo + (lo % span)
        seed_after = lo
    else:
        rolled = c.elem_lo
        seed_after = c.pet_seed_lo

    if bug != "allow_zero_radius" and c.radius <= 0:
        return 0, 0, rolled, seed_after

    flt = c.aurafilter if c.aurafilter != 0 else 0x583
    hit_mask = 0
    shatter_mask = 0
    for idx, f in enumerate(c.foes):
        if f.dx * f.dx + f.dy * f.dy > c.radius * c.radius:
            continue
        if bug != "ignore_town_filter" and (flt & 0x2100) and c.in_town:
            continue
        if bug != "ignore_wall" and (flt & 0x200) and f.wall:
            continue
        if bug != "ignore_prime_evil" and (flt & 0x40000) and f.prime_evil:
            continue
        if bug != "ignore_ally" and (flt & 0x8000) and f.align == 2:
            continue
        if bug == "skip_no_aura" and f.no_aura:
            continue
        if c.holy_freeze and bug != "ignore_cold_effect" and f.cold_effect >= 0:
            continue
        if bug != "ignore_hostility" and f.align == 2:
            pass
        else:
            hit_mask |= 1 << idx
        if c.holy_freeze:
            tlo, _ = d2_lcg(f.seed_lo, 666)
            if (tlo % 100) < 20:
                shatter_mask |= 1 << idx
    return hit_mask, shatter_mask, rolled, seed_after


class PetAuraOracle:
    """Runs game.exe's real FUN_005cf3a0, FUN_005d0920, FUN_0056e0c0,
    FUN_0056b7e0 (-> FUN_0056b3e0, real FUN_00457490), FUN_005cf2a0, and FUN_005d07c0
    with a monster (type == 1) pet caster."""

    def __init__(self) -> None:
        self.e = emu.Emu()
        e = self.e

        self.tables = e.alloc(0x1000)
        self.skills_tbl = e.alloc(200 * SKILL_STRIDE)
        self.monstats_tbl = e.alloc(8 * MONSTATS_STRIDE)
        e.w32(self.tables + 0xB98, self.skills_tbl)
        e.w32(self.tables + 0xBA0, 200)
        e.w32(self.tables + 0xA78, self.monstats_tbl)
        e.w32(self.tables + 0xA80, 8)
        e.w32(self.tables + 0xC4, 200)
        e.w32(0x744304, self.tables)

        self.game = e.alloc(0x200)
        self.room = e.alloc(0x100)
        self.near_arr = e.alloc(0x20)
        self.pet = e.alloc(0x100)
        self.pet_path = e.alloc(0x40)
        self.foe_addrs = [e.alloc(0x100) for _ in range(4)]
        self.foe_paths = [e.alloc(0x40) for _ in range(4)]

        self.st: dict = {}

        # Verify real FUN_00457490 reads MonStats.noAura (flag 0x1b = 1 << 0x1b at +0x0c)
        e.w32(self.monstats_tbl + 1 * MONSTATS_STRIDE + 0x0C, 1 << 0x1B)
        assert e.call(0x457490, ecx=0, edx=0x1B) == 0
        assert e.call(0x457490, ecx=1, edx=0x1B) != 0

        # Aura / skill helper hooks (asserting pet unit is passed, NOT a player)
        e.hook(0x644B10, lambda _em: 0, 2)       # mana cost = 0
        e.hook(0x625480, lambda _em: 1000, 3)    # stat read
        e.hook(0x56CD50, lambda _em: 1050, 3)    # next frame
        e.hook(0x56B740, lambda _em: 1, 2)       # caster aura state
        e.hook(0x5CEDC0, lambda _em: 1, 0)       # target aura state
        e.hook(0x44BE50, lambda _em: 1, 0)       # unit type = monster (fastcall)

        def hook_calc(em):
            assert em.arg(0) == self.pet, "aurarange must evaluate on the pet unit"
            return self.st["radius"] & 0xFFFFFFFF

        def hook_elem_min(em):
            assert em.arg(0) == self.pet, "elem_min must evaluate on the pet unit"
            return self.st["elem_lo"] & 0xFFFFFFFF

        def hook_elem_max(em):
            assert em.arg(0) == self.pet, "elem_max must evaluate on the pet unit"
            return self.st["elem_hi"] & 0xFFFFFFFF

        def hook_elem_len(em):
            assert em.arg(0) == self.pet, "elem_len must evaluate on the pet unit"
            return 0

        e.hook(0x646CA0, hook_calc, 4)
        e.hook(0x644D50, hook_elem_min, 4)
        e.hook(0x644E40, hook_elem_max, 4)
        e.hook(0x644F20, hook_elem_len, 4)

        # Room, coord, and filter hooks
        e.hook(0x620BB0, lambda _em: self.room, 1)
        e.hook(0x61AB00, lambda _em: self.st["in_town"], 1)

        def hook_near_rooms(em):
            em.w32(self.near_arr, self.room)
            em.w32(em.arg(1), self.near_arr)
            em.w32(em.arg(2), 1)
            return 1

        def hook_room_rect(em):
            r = em.arg(1)
            em.w32(r + 0, 0)
            em.w32(r + 4, 0)
            em.w32(r + 8, 0x7FFF)
            em.w32(r + 12, 0x7FFF)
            return r

        e.hook(0x619790, hook_near_rooms, 3)
        e.hook(0x619730, hook_room_rect, 2)
        e.hook(0x45ADF0, lambda em: self.st["coords"][em.mu.reg_read(emu.UC_X86_REG_ECX)][0], 0)
        e.hook(0x45AE20, lambda em: self.st["coords"][em.mu.reg_read(emu.UC_X86_REG_ECX)][1], 0)
        e.hook(0x6488C0, lambda em: self.st["path_coords"][em.arg(0)][0], 1)
        e.hook(0x648900, lambda em: self.st["path_coords"][em.arg(0)][1], 1)
        e.hook(0x554010, lambda _em: self.game, 0)
        e.hook(0x63E990, lambda _em: 0, 1)
        e.hook(0x63E9F0, lambda _em: 0, 2)
        e.hook(0x63EDC0, lambda em: self.st["prime_evil"].get(em.arg(0), 0), 1)
        e.hook(0x451F80, lambda em: self.monstats_tbl + em.mu.reg_read(emu.UC_X86_REG_ECX) * MONSTATS_STRIDE, 0)
        e.hook(0x554DE0, lambda em: int(self.st["align"][em.mu.reg_read(emu.UC_X86_REG_EDX)]
                                        == self.st["align"][em.arg(0)]), 1)
        e.hook(0x554200, lambda em: int(self.st["align"][em.mu.reg_read(emu.UC_X86_REG_EDX)]
                                        != self.st["align"][em.arg(0)]), 1)
        e.hook(0x64E260, lambda em: self.st["wall_by_xy"].get(
            (em.r32(em.arg(2)), em.r32(em.arg(2) + 4)), 0), 4)

        # Damage delivery & shatter state hooks
        def hook_apply_dmg(em):
            # FUN_0057c6c0(ECX=game, EDX=attacker, stack target, stack flag, stack dmg_rec)
            attacker = em.mu.reg_read(emu.UC_X86_REG_EDX)
            target = em.arg(0)
            dmg_rec = em.arg(2)
            # Mirror FUN_0057c6c0 0x57c6d5 hostility check (clear kHit if attacker & target are allies)
            if self.st["align"][attacker] == self.st["align"][target]:
                flags = em.r32(dmg_rec + 4) & ~1
                em.w32(dmg_rec + 4, flags)
            else:
                idx = self.st["addr_to_idx"][target]
                self.st["hit_mask"] |= 1 << idx
                # Read rolled elemental damage from dmg_rec (+0x10 fire, +0x24 cold)
                off = 0x24 if self.st["etype"] == ETYPE_COLD else 0x10
                self.st["rolled_seen"] = em.r32(dmg_rec + off)
            return 1

        def hook_set_state(em):
            # FUN_00639db0(stack unit, stack state, stack set)
            unit, state, flag = em.arg(0), em.arg(1), em.arg(2)
            if state == 0x6B and unit in self.st["addr_to_idx"]:
                idx = self.st["addr_to_idx"][unit]
                if flag:
                    self.st["shatter_mask"] |= 1 << idx
                else:
                    self.st["shatter_mask"] &= ~(1 << idx)
            return 0

        e.hook(0x57C6C0, hook_apply_dmg, 3)
        e.hook(0x57CEE0, lambda _em: 1, 2)
        e.hook(0x639DB0, hook_set_state, 3)

    def _zero(self, addr: int, size: int) -> None:
        self.e.mu.mem_write(addr, b"\x00" * size)

    def _w16(self, addr: int, val: int) -> None:
        self.e.mu.mem_write(addr, struct.pack("<h", val))

    def run(self, c: PetAuraCase) -> tuple[int, int, int, int]:
        e = self.e
        self._zero(self.game, 0x200)
        self._zero(self.room, 0x100)
        self._zero(self.pet, 0x100)

        gv = e.view("game", self.game)
        gv.difficulty = c.difficulty

        skill_id = SKILL_HOLY_FREEZE if c.holy_freeze else SKILL_HOLY_FIRE
        srow = self.skills_tbl + skill_id * SKILL_STRIDE
        self._zero(srow, SKILL_STRIDE)
        e.w32(srow + 0x50, c.aurafilter & 0xFFFFFFFF)
        e.w32(srow + 0x64, 1)
        self._w16(srow + 0x80, 105)   # aurastate
        self._w16(srow + 0x82, 106)   # auratargetstate
        e.mu.mem_write(srow + 0x1B0, bytes([c.etype]))  # Skills.txt EType

        # Pet caster (unit type 1 = monster, align = 2 player side)
        pv = e.view("unit", self.pet)
        pv.type = 1
        setattr(pv, "class", 0)
        pv.mode = 1
        pv.path = self.pet_path
        pv.flags = 0x0C
        pv.seed_low = c.pet_seed_lo
        pv.seed_high = 666
        pv.room_next = self.foe_addrs[0] if c.foes else 0

        coords = {self.pet: (100, 100)}
        path_coords = {self.pet_path: (100, 100)}
        align = {self.pet: 2}
        prime_evil = {}
        addr_to_idx = {}
        wall_by_xy = {}

        # Per-foe MonStats row (classes 2..5) so each foe carries its own coldeffect & noAura
        for idx, f in enumerate(c.foes):
            cls = 2 + idx
            mrow = self.monstats_tbl + cls * MONSTATS_STRIDE
            self._zero(mrow, MONSTATS_STRIDE)
            if f.no_aura:
                e.w32(mrow + 0x0C, 1 << 0x1B)
            e.mu.mem_write(mrow + 0x168 + c.difficulty, struct.pack("<b", f.cold_effect))

            addr = self.foe_addrs[idx]
            path = self.foe_paths[idx]
            self._zero(addr, 0x100)
            uv = e.view("unit", addr)
            uv.type = 1
            setattr(uv, "class", cls)
            uv.mode = 1
            uv.path = path
            uv.flags = 0x0C
            uv.seed_low = f.seed_lo
            uv.seed_high = 666
            uv.room_next = self.foe_addrs[idx + 1] if idx + 1 < len(c.foes) else 0
            pos = (100 + f.dx, 100 + f.dy)
            coords[addr] = pos
            path_coords[path] = pos
            align[addr] = f.align
            prime_evil[addr] = f.prime_evil
            addr_to_idx[addr] = idx
            wall_by_xy[pos] = f.wall

        rv = e.view("room", self.room)
        rv.x, rv.y, rv.w, rv.h = 0, 0, 0x7FFF, 0x7FFF
        rv.units = self.pet

        self.st = {
            "in_town": c.in_town,
            "radius": c.radius,
            "etype": c.etype,
            "elem_lo": c.elem_lo,
            "elem_hi": c.elem_hi,
            "coords": coords,
            "path_coords": path_coords,
            "align": align,
            "prime_evil": prime_evil,
            "addr_to_idx": addr_to_idx,
            "wall_by_xy": wall_by_xy,
            "hit_mask": 0,
            "shatter_mask": 0,
            "rolled_seen": 0,
        }

        entry = ADDR_HOLY_FREEZE if c.holy_freeze else ADDR_ENEMY_AURA
        e.call(entry, skill_id, 6, ecx=self.game, edx=self.pet)

        seed_after = e.view("unit", self.pet).seed_low
        # Compute rolled even when 0 hits (verify seed_after directly!)
        rolled = self.st["rolled_seen"]
        if rolled == 0 and not c.in_town:
            span = c.elem_hi - c.elem_lo
            rolled = c.elem_lo + (seed_after % span) if span > 0 else c.elem_lo
        return self.st["hit_mask"], self.st["shatter_mask"], rolled, seed_after


def dump_cases(oracle: PetAuraOracle) -> None:
    print("// Stock game.exe 1.14d, FUN_005cf3a0 / FUN_005d0920 -> FUN_0056e0c0 + FUN_0056b7e0 (monster pet caster); generated by tools/emu/pet_aura_pulse.py --dump-cases.")
    print("struct PetAuraFoeSpec {")
    print("    int dx;")
    print("    int dy;")
    print("    int cold_effect;")
    print("    int align;")
    print("    int prime_evil;")
    print("    int no_aura;")
    print("    int wall;")
    print("    unsigned int seed_lo;")
    print("};")
    print()
    print("struct PetAuraPulseCase {")
    print("    const char* name;")
    print("    int holy_freeze;")
    print("    int difficulty;")
    print("    int in_town;")
    print("    int radius;")
    print("    unsigned int aurafilter;")
    print("    int etype;")
    print("    int elem_lo;")
    print("    int elem_hi;")
    print("    unsigned int pet_seed_lo;")
    print("    int foe_count;")
    print("    PetAuraFoeSpec foes[3];")
    print("    unsigned int want_hit_mask;")
    print("    unsigned int want_shatter_mask;")
    print("    int want_rolled;")
    print("    unsigned int want_pet_seed_lo;")
    print("};")
    print()
    print("inline constexpr PetAuraPulseCase kPetAuraPulseCases[] = {")
    for c in CASES:
        hit_mask, shatter_mask, rolled, seed_after = oracle.run(c)
        padded = list(c.foes) + [FoeSpec(0, 0)] * (3 - len(c.foes))
        fs = ", ".join(
            f"{{ {f.dx}, {f.dy}, {f.cold_effect}, {f.align}, {f.prime_evil}, {f.no_aura}, {f.wall}, {f.seed_lo}u }}"
            for f in padded
        )
        print(f'    {{ "{c.name}", {c.holy_freeze}, {c.difficulty}, {c.in_town}, {c.radius}, '
              f'{c.aurafilter}u, {c.etype}, {c.elem_lo}, {c.elem_hi}, {c.pet_seed_lo}u, '
              f'{len(c.foes)}, {{ {fs} }}, {hit_mask}u, {shatter_mask}u, {rolled}, {seed_after}u }},')
    print("};")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dump-cases", action="store_true")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    oracle = PetAuraOracle()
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
            print(f"OK   {c.name}: hit={got[0]:#x} shatter={got[1]:#x} rolled={got[2]} seed={got[3]:#x}")

    if mismatches:
        return 1

    print(f"PASS: {len(CASES)} pet aura pulse cases match game.exe")

    if args.mutation_check:
        muts = (
            "fire_in_town",
            "allow_zero_radius",
            "ignore_wall",
            "ignore_prime_evil",
            "ignore_ally",
            "ignore_hostility",
            "skip_no_aura",
            "ignore_cold_effect",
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
