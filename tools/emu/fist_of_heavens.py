#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Differential oracle for Fist of the Heavens missile hit function 22:
FUN_005add20 -> FUN_005a89a0 / FUN_005adcd0 (single-target lightning hit) and
FUN_0056b7e0 (-> FUN_0056b3e0, check_no_aura=0) -> FUN_005ab630 (Holy Bolts),
run by game.exe 1.14d's own code.

What game.exe does:
  1. FUN_005add20(ECX game, EDX missile, stack hit_unit):
     - Returns 1 immediately (no hit, no bolts) when HitSubMissile1 < 0 (0x5add6b),
       when FUN_00552fd0 finds no owner (0x5add79), or when FUN_00552f60 finds no
       target unit for missile target (type, id) (0x5adde4).
     - Reads burst center (missile_x, missile_y) from the missile itself
       (0x5addf9..0x5ade0a), NOT from the moved target unit.
     - radius = sHitPar1 > 0 ? sHitPar1 : max(aurarange, 1) (0x5ade0d..0x5ade3b).
     - max_bolts = sHitPar2 > 0 ? sHitPar2 : max(calc4, 1) (0x5ade3b..0x5ade6c).
     - Applies lightning damage ONLY to the single target unit via FUN_005a89a0 +
       FUN_005adcd0 (0x5ade6c..0x5ade8d) — NOT an area blast!
     - Walks owner's near rooms around (missile_x, missile_y) via
       FUN_0056b7e0(game, owner, missile_x, missile_y, radius, filter,
                    FUN_005ab630, &ctx, check_no_aura=0) (0x5ade92..0x5adeea):
       * filter = skill->aurafilter != 0 ? skill->aurafilter : 0xa683.
       * 1.14d FoH aurafilter is 42375 = 0xa587 (kPlayers | kMonsters | kUndead |
         kUnitFlag4 | kNotInTown | kUnitFlag8 | kSkipTownRooms | kEnemies):
         undead enemies only, allies (align==2) skipped, town skipped, no LOS gate.
       * Fallback 0xa683 has kClearLine (0x200) and no kUndead (0x4).
       * check_no_aura = 0: MonStats.noAura monsters ARE included.
       * Integer-subtile squared distance area_reach(dx, dy, radius).
  2. FUN_005ab630(ECX walk_ctx, EDX unit):
     - Stops (returns 0) once count >= max_bolts (0x5ab63d..0x5ab654).
     - Spawns HitSubMissile1 (flags 0x20, origin = missile, target = unit pos).

Run:
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \
      /opt/emu/bin/python fist_of_heavens.py
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \
      /opt/emu/bin/python fist_of_heavens.py --mutation-check
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... \
      /opt/emu/bin/python fist_of_heavens.py --dump-cases \
      > ../../tests/fist_of_heavens_cases.inc.tmp \
      && mv ../../tests/fist_of_heavens_cases.inc.tmp ../../tests/fist_of_heavens_cases.inc
"""
import argparse
import struct
import sys
from dataclasses import dataclass

import emu

ADDR_FOH_HIT = 0x5ADD20

SKILL_FOH = 121
FILTER_FOH_114D = 0xA587   # 42375: kPlayers|kMonsters|kUndead|kUnitFlag4|kNotInTown|kUnitFlag8|kSkipTownRooms|kEnemies
FILTER_FOH_DEFAULT = 0xA683

TOKEN_AURARANGE = 1001
TOKEN_CALC4 = 1004


@dataclass(frozen=True)
class MonSpec:
    dx: int        # subtile_x - missile_x
    dy: int        # subtile_y - missile_y
    undead: int
    align: int     # 0 = enemy, 2 = ally (player side)
    no_aura: int
    alive: int
    wall: int      # LOS blocked from owner -> monster


@dataclass(frozen=True)
class FohCase:
    name: str
    has_sub: int
    has_owner: int
    target_idx: int     # index in mons (-1 = target missing)
    in_town: int
    aurafilter: int
    hit_par1: int
    aurarange: int
    hit_par2: int
    calc4: int
    mons: tuple[MonSpec, ...]


def _m(dx: int, dy: int, undead: int = 1, align: int = 0,
       no_aura: int = 0, alive: int = 1, wall: int = 0) -> MonSpec:
    return MonSpec(dx, dy, undead, align, no_aura, alive, wall)


CASES = [
    # 1. Single-target lightning hit ONLY on target (idx 0, non-undead); nearby non-undead (idx 1) NOT hit by lightning or bolt; undead (idx 2, 3) get bolts.
    FohCase(
        "single_target_lightning_undead_bolts", 1, 1, 0, 0, FILTER_FOH_114D,
        0, 20, 0, 6,
        (_m(0, 0, undead=0), _m(2, 0, undead=0), _m(4, 0, undead=1), _m(0, 4, undead=1)),
    ),
    # 2. calc4 caps Holy Bolts: 4 undead in range, calc4 = 2 -> only first 2 in room order get bolts.
    FohCase(
        "calc4_caps_holy_bolts", 1, 1, 0, 0, FILTER_FOH_114D,
        0, 20, 0, 2,
        (_m(0, 0, undead=1), _m(2, 0, undead=1), _m(0, 2, undead=1), _m(-2, 0, undead=1)),
    ),
    # 3. sHitPar2 overrides calc4 when positive.
    FohCase(
        "hit_par2_overrides_calc4", 1, 1, 0, 0, FILTER_FOH_114D,
        0, 20, 1, 6,
        (_m(0, 0, undead=1), _m(2, 0, undead=1), _m(0, 2, undead=1)),
    ),
    # 4. Negative/zero calc4 clamps max_bolts to 1 (0x5ade5d..0x5ade65).
    FohCase(
        "nonpositive_calc4_clamps_to_1", 1, 1, 0, 0, FILTER_FOH_114D,
        0, 20, 0, 0,
        (_m(0, 0, undead=1), _m(2, 0, undead=1), _m(0, 2, undead=1)),
    ),
    # 5. Subtile area_reach boundary around missile: (6, 8) within 10 -> bolt; (7, 8) -> no bolt.
    FohCase(
        "subtile_area_reach_boundary", 1, 1, 0, 0, FILTER_FOH_114D,
        0, 10, 0, 6,
        (_m(0, 0, undead=0), _m(6, 8, undead=1), _m(7, 8, undead=1)),
    ),
    # 6. Target moved far away from missile during 10-frame delay: target still takes lightning, walk centers on missile!
    FohCase(
        "target_moved_walk_centers_on_missile", 1, 1, 0, 0, FILTER_FOH_114D,
        0, 10, 0, 6,
        (_m(15, 0, undead=1), _m(3, 0, undead=1), _m(16, 0, undead=1)),
    ),
    # 7. Allied/converted undead (align == 2) skipped by kEnemies (0x8000 in 0xa587).
    FohCase(
        "allied_undead_skipped_by_kEnemies", 1, 1, 0, 0, FILTER_FOH_114D,
        0, 20, 0, 6,
        (_m(0, 0, undead=0), _m(2, 0, undead=1, align=2), _m(0, 2, undead=1, align=0)),
    ),
    # 8. In town: 0xa587 has kSkipTownRooms (0x2000) + kNotInTown (0x100) -> 0 bolts (lightning still reaches target).
    FohCase(
        "in_town_skips_bolts", 1, 1, 0, 1, FILTER_FOH_114D,
        0, 20, 0, 6,
        (_m(0, 0, undead=1), _m(2, 0, undead=1)),
    ),
    # 9. 1.14d FoH aurafilter 0xa587 has NO kClearLine (0x200) -> undead behind wall STILL gets a bolt!
    FohCase(
        "foh_114d_filter_ignores_wall", 1, 1, 0, 0, FILTER_FOH_114D,
        0, 20, 0, 6,
        (_m(0, 0, undead=0), _m(3, 0, undead=1, wall=1)),
    ),
    # 10. aurafilter == 0 defaults to 0xa683 (has kClearLine 0x200, NO kUndead 0x4): non-undead clear gets bolt, walled skipped!
    FohCase(
        "zero_filter_defaults_0xa683_los_and_nonundead", 1, 1, 0, 0, 0,
        0, 20, 0, 6,
        (_m(0, 0, undead=0, wall=0), _m(3, 0, undead=1, wall=1), _m(0, 3, undead=0, wall=0)),
    ),
    # 11. check_no_aura == 0 (0x5adec7): undead with MonStats.noAura = 1 STILL gets a bolt!
    FohCase(
        "check_no_aura_zero_takes_noaura_undead", 1, 1, 0, 0, FILTER_FOH_114D,
        0, 20, 0, 6,
        (_m(0, 0, undead=0), _m(2, 0, undead=1, no_aura=1)),
    ),
    # 12. Dead undead skipped by aurafilter (no kCorpses 0x1000).
    FohCase(
        "dead_undead_skipped", 1, 1, 0, 0, FILTER_FOH_114D,
        0, 20, 0, 6,
        (_m(0, 0, undead=0), _m(2, 0, undead=1, alive=0), _m(0, 2, undead=1, alive=1)),
    ),
    # 13. Missing HitSubMissile1 (< 0): returns early without hitting target or firing bolts (0x5add6b).
    FohCase(
        "no_sub_missile_returns_early", 0, 1, 0, 0, FILTER_FOH_114D,
        0, 20, 0, 6,
        (_m(0, 0, undead=1), _m(2, 0, undead=1)),
    ),
    # 14. Missing target unit: returns early without hitting or firing bolts (0x5adde4).
    FohCase(
        "missing_target_returns_early", 1, 1, -1, 0, FILTER_FOH_114D,
        0, 20, 0, 6,
        (_m(0, 0, undead=1), _m(2, 0, undead=1)),
    ),
    # 15. sHitPar1 overrides aurarange when positive; non-positive aurarange clamps to 1.
    FohCase(
        "hit_par1_and_min_radius_1", 1, 1, 0, 0, FILTER_FOH_114D,
        0, 0, 0, 6,
        (_m(0, 0, undead=0), _m(1, 0, undead=1), _m(2, 0, undead=1)),
    ),
]


def model(c: FohCase, *, bug: str | None = None) -> tuple[int, int]:
    """Returns (lightning_hit_mask, bolt_target_mask)."""
    if bug != "ignore_no_sub" and not c.has_sub:
        return 0, 0
    if not c.has_owner:
        return 0, 0
    if c.target_idx < 0 or c.target_idx >= len(c.mons):
        return 0, 0

    radius = c.hit_par1 if c.hit_par1 > 0 else max(c.aurarange, 1)
    max_bolts = c.hit_par2 if c.hit_par2 > 0 else max(c.calc4, 1)
    flt = c.aurafilter if c.aurafilter != 0 else FILTER_FOH_DEFAULT

    if bug == "aoe_lightning":
        hit_mask = 0
        for idx, m in enumerate(c.mons):
            if m.alive and m.dx * m.dx + m.dy * m.dy <= radius * radius:
                hit_mask |= 1 << idx
    else:
        hit_mask = 1 << c.target_idx

    # Center of walk
    cx, cy = (c.mons[c.target_idx].dx, c.mons[c.target_idx].dy) if bug == "center_on_target" else (0, 0)

    bolt_mask = 0
    sent = 0
    for idx, m in enumerate(c.mons):
        if bug != "no_bolt_cap" and sent >= max_bolts:
            break
        if bug == "no_bolt_cap_clamp" and c.hit_par2 <= 0 and c.calc4 <= 0 and sent >= c.calc4:
            break
        if not m.alive:
            continue
        dx, dy = m.dx - cx, m.dy - cy
        if dx * dx + dy * dy > radius * radius:
            continue
        if bug != "ignore_town" and (flt & 0x2100) and c.in_town:
            continue
        if bug != "ignore_filter_undead":
            if (flt & 0x4) and not m.undead:
                continue
        else:
            if not m.undead:
                continue
        if bug != "ignore_ally" and (flt & 0x8000) and m.align == 2:
            continue
        if bug != "ignore_los" and (flt & 0x200) and m.wall:
            continue
        if bug == "skip_no_aura" and m.no_aura:
            continue
        bolt_mask |= 1 << idx
        sent += 1
    return hit_mask, bolt_mask


class FohOracle:
    """Runs game.exe's real FUN_005add20, FUN_0056b7e0 (-> FUN_0056b3e0), and FUN_005ab630."""

    def __init__(self) -> None:
        self.e = emu.Emu()
        e = self.e

        self.tables = e.alloc(0x1000)
        self.missiles_tbl = e.alloc(8 * 0x1A4)
        self.skills_tbl = e.alloc(200 * 0x23C)
        self.monstats_tbl = e.alloc(8 * 0x1A8)
        e.w32(self.tables + 0xB64, self.missiles_tbl)
        e.w32(self.tables + 0xB6C, 8)
        e.w32(self.tables + 0xB98, self.skills_tbl)
        e.w32(self.tables + 0xBA0, 200)
        e.w32(self.tables + 0xA78, self.monstats_tbl)
        e.w32(self.tables + 0xA80, 8)
        e.w32(0x744304, self.tables)
        # Class 1 row in MonStats.txt carries noAura (flag 0x1b, byte +0x0f bit 3 = 1 << 0x1b at +0x0c);
        # real FUN_00457490 reads it directly without a hook.
        e.w32(self.monstats_tbl + 1 * 0x1A8 + 0x0C, 1 << 0x1B)
        assert e.call(0x457490, ecx=0, edx=0x1B) == 0
        assert e.call(0x457490, ecx=1, edx=0x1B) != 0

        self.game = e.alloc(0x200)
        self.room = e.alloc(0x100)
        self.near_arr = e.alloc(0x20)
        self.owner = e.alloc(0x100)
        self.owner_path = e.alloc(0x40)
        self.missile = e.alloc(0x100)
        self.mon_addrs = [e.alloc(0x100) for _ in range(6)]
        self.mon_paths = [e.alloc(0x40) for _ in range(6)]

        self.case_state: dict = {}

        # Table & accessor hooks
        e.hook(0x552FD0, lambda _em: self.owner if self.case_state["has_owner"] else 0, 0)
        e.hook(0x64A280, lambda _em: SKILL_FOH, 1)
        e.hook(0x64A210, lambda _em: 1, 1)
        e.hook(0x64A730, lambda _em: 1, 1)
        e.hook(0x64A780, lambda _em: 42, 1)
        e.hook(0x552F60, lambda _em: self.case_state["target_addr"], 1)

        def hook_calc(em):
            token = em.arg(1)
            if token == TOKEN_AURARANGE:
                return self.case_state["aurarange"] & 0xFFFFFFFF
            if token == TOKEN_CALC4:
                return self.case_state["calc4"] & 0xFFFFFFFF
            return 0

        e.hook(0x646CA0, hook_calc, 4)
        e.hook(0x45ADF0, lambda em: self.case_state["coords"][em.mu.reg_read(emu.UC_X86_REG_ECX)][0], 0)
        e.hook(0x45AE20, lambda em: self.case_state["coords"][em.mu.reg_read(emu.UC_X86_REG_ECX)][1], 0)
        e.hook(0x6488C0, lambda em: self.case_state["path_coords"][em.arg(0)][0], 1)
        e.hook(0x648900, lambda em: self.case_state["path_coords"][em.arg(0)][1], 1)

        # Single-target lightning damage hooks
        def hook_build_dmg(em):
            # FUN_005a89a0(ECX=game, EDX=owner, stack missile, stack target, stack dmg)
            target = em.arg(1)
            idx = self.case_state["addr_to_idx"].get(target)
            if idx is not None:
                self.case_state["hit_mask"] |= 1 << idx
            return 1

        e.hook(0x5A89A0, hook_build_dmg, 3)
        e.hook(0x5ADCD0, lambda _em: 1, 0)

        # Area walk & filter hooks
        e.hook(0x620BB0, lambda _em: self.room, 1)
        e.hook(0x61AB00, lambda _em: self.case_state["in_town"], 1)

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
        e.hook(0x554010, lambda _em: self.game, 0)
        e.hook(0x63E990, lambda em: self.case_state["undead"].get(em.arg(0), 0), 1)
        e.hook(0x63E9F0, lambda _em: 0, 2)
        e.hook(0x63EDC0, lambda _em: 0, 1)
        e.hook(0x554DE0, lambda em: int(self.case_state["align"][em.mu.reg_read(emu.UC_X86_REG_EDX)]
                                        == self.case_state["align"][em.arg(0)]), 1)
        e.hook(0x554200, lambda em: int(self.case_state["align"][em.mu.reg_read(emu.UC_X86_REG_EDX)]
                                        != self.case_state["align"][em.arg(0)]), 1)
        e.hook(0x64E260, lambda em: self.case_state["wall_by_xy"].get(
            (em.r32(em.arg(2)), em.r32(em.arg(2) + 4)), 0), 4)

        # Sub-missile create hook (FUN_005ab630 -> FUN_0059fa30)
        def hook_create_missile(em):
            params = em.mu.reg_read(emu.UC_X86_REG_EDX)
            flags = em.r32(params + 0x00)
            origin = em.r32(params + 0x08)
            tx = em.r32(params + 0x1C)
            ty = em.r32(params + 0x20)
            assert flags == 0x20 and origin == self.missile, f"unexpected spawn flags={flags:#x} origin={origin:#x}"
            idx = self.case_state["xy_to_idx"][(tx, ty)]
            self.case_state["bolt_mask"] |= 1 << idx
            return 1

        e.hook(0x59FA30, hook_create_missile, 0)

    def _zero(self, addr: int, size: int) -> None:
        self.e.mu.mem_write(addr, b"\x00" * size)

    def _w16(self, addr: int, val: int) -> None:
        self.e.mu.mem_write(addr, struct.pack("<h", val))

    def run(self, c: FohCase) -> tuple[int, int]:
        e = self.e
        self._zero(self.game, 0x200)
        self._zero(self.room, 0x100)
        self._zero(self.owner, 0x100)
        self._zero(self.missile, 0x100)

        # Configure Missiles.txt row 0 (fistoftheheavensdelay)
        mrow = self.missiles_tbl
        self._zero(mrow, 0x1A4)
        self._w16(mrow + 0x24, 1 if c.has_sub else -1)
        e.w32(mrow + 0x4C, c.hit_par1 & 0xFFFFFFFF)
        e.w32(mrow + 0x50, c.hit_par2 & 0xFFFFFFFF)

        # Configure Skills.txt row SKILL_FOH
        srow = self.skills_tbl + SKILL_FOH * 0x23C
        self._zero(srow, 0x23C)
        e.w32(srow + 0x50, c.aurafilter & 0xFFFFFFFF)
        e.w32(srow + 0x64, TOKEN_AURARANGE)
        e.w32(srow + 0x144, TOKEN_CALC4)

        # Setup missile at (100, 100)
        mv = e.view("unit", self.missile)
        mv.type = 3
        setattr(mv, "class", 0)

        # Setup owner (player) at (95, 100)
        ov = e.view("unit", self.owner)
        ov.type = 0
        ov.mode = 1
        ov.path = self.owner_path
        ov.flags = 0x0C
        ov.room_next = self.mon_addrs[0] if c.mons else 0

        coords = {self.missile: (100, 100), self.owner: (95, 100)}
        path_coords = {self.owner_path: (95, 100)}
        align = {self.owner: 2}
        undead = {}
        addr_to_idx = {}
        xy_to_idx = {}
        wall_by_xy = {}

        for idx, m in enumerate(c.mons):
            addr = self.mon_addrs[idx]
            path = self.mon_paths[idx]
            self._zero(addr, 0x100)
            uv = e.view("unit", addr)
            uv.type = 1
            setattr(uv, "class", 1 if m.no_aura else 0)
            uv.mode = 1 if m.alive else 12
            uv.path = path
            uv.flags = 0x0C if m.alive else 0
            uv.room_next = self.mon_addrs[idx + 1] if idx + 1 < len(c.mons) else 0
            pos = (100 + m.dx, 100 + m.dy)
            coords[addr] = pos
            path_coords[path] = pos
            align[addr] = m.align
            undead[addr] = m.undead
            addr_to_idx[addr] = idx
            xy_to_idx[pos] = idx
            wall_by_xy[pos] = m.wall

        rv = e.view("room", self.room)
        rv.x, rv.y, rv.w, rv.h = 0, 0, 0x7FFF, 0x7FFF
        rv.units = self.owner

        self.case_state = {
            "has_owner": c.has_owner,
            "target_addr": self.mon_addrs[c.target_idx] if 0 <= c.target_idx < len(c.mons) else 0,
            "in_town": c.in_town,
            "aurarange": c.aurarange,
            "calc4": c.calc4,
            "coords": coords,
            "path_coords": path_coords,
            "align": align,
            "undead": undead,
            "addr_to_idx": addr_to_idx,
            "xy_to_idx": xy_to_idx,
            "wall_by_xy": wall_by_xy,
            "hit_mask": 0,
            "bolt_mask": 0,
        }

        e.call(ADDR_FOH_HIT, 0, ecx=self.game, edx=self.missile)
        return self.case_state["hit_mask"], self.case_state["bolt_mask"]


def dump_cases(oracle: FohOracle) -> None:
    print("// Stock game.exe 1.14d, FUN_005add20 -> FUN_005adcd0 + FUN_0056b7e0 -> FUN_005ab630; generated by tools/emu/fist_of_heavens.py --dump-cases.")
    print("struct FohMonSpec {")
    print("    int dx;")
    print("    int dy;")
    print("    int undead;")
    print("    int align;")
    print("    int no_aura;")
    print("    int alive;")
    print("    int wall;")
    print("};")
    print()
    print("struct FohHitCase {")
    print("    const char* name;")
    print("    int has_sub;")
    print("    int has_owner;")
    print("    int target_idx;")
    print("    int in_town;")
    print("    unsigned int aurafilter;")
    print("    int hit_par1;")
    print("    int aurarange;")
    print("    int hit_par2;")
    print("    int calc4;")
    print("    int mon_count;")
    print("    FohMonSpec mons[4];")
    print("    unsigned int want_hit_mask;")
    print("    unsigned int want_bolt_mask;")
    print("};")
    print()
    print("inline constexpr FohHitCase kFohHitCases[] = {")
    for c in CASES:
        hit_mask, bolt_mask = oracle.run(c)
        padded = list(c.mons) + [MonSpec(0, 0, 0, 0, 0, 0, 0)] * (4 - len(c.mons))
        ms = ", ".join(f"{{ {m.dx}, {m.dy}, {m.undead}, {m.align}, {m.no_aura}, {m.alive}, {m.wall} }}" for m in padded)
        print(f'    {{ "{c.name}", {c.has_sub}, {c.has_owner}, {c.target_idx}, {c.in_town}, '
              f'{c.aurafilter}u, {c.hit_par1}, {c.aurarange}, {c.hit_par2}, {c.calc4}, '
              f'{len(c.mons)}, {{ {ms} }}, {hit_mask}u, {bolt_mask}u }},')
    print("};")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dump-cases", action="store_true")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    oracle = FohOracle()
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
            print(f"OK   {c.name}: hit_mask={got[0]:#x} bolt_mask={got[1]:#x}")

    if mismatches:
        return 1

    print(f"PASS: {len(CASES)} FUN_005add20 cases match game.exe")

    if args.mutation_check:
        muts = (
            "aoe_lightning",
            "no_bolt_cap",
            "no_bolt_cap_clamp",
            "center_on_target",
            "ignore_town",
            "ignore_filter_undead",
            "ignore_ally",
            "ignore_los",
            "skip_no_aura",
            "ignore_no_sub",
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
