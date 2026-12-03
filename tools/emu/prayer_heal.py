#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Differential oracle for who a hitpoints aura heals (Prayer): FUN_0056b740,
FUN_0056b7e0 (-> FUN_0056b3e0) and FUN_005cedc0, run by game.exe 1.14d's own code.

What game.exe does (do 65, FUN_005cf010):
  - FUN_0056b740 (0x5cf143) runs FUN_005cedc0 on the caster itself: no radius, town,
    aurafilter or noAura test.
  - FUN_0056b7e0 (0x5cf224, check_no_aura = 1) then walks every unit of the rooms
    around the caster: a radius <= 0 walks nothing; a unit is in when its whole
    subtile is within the radius (dx^2 + dy^2 <= r^2); Prayer's aurafilter 0x12003
    takes a living player or a living monster of the caster's side (0x10000, 0x2),
    and none in a town (0x2000); a monster whose MonStats.noAura (+0xc bit 0x1b) is
    set is skipped.
  - FUN_005cedc0 moves the unit's current hitpoints (stat 6) by the aurastat
    (FUN_005c3540, FUN_00625480 / FUN_00627260), capped at its maximum (stat 7, the
    ItemStatCost +0x32 stat), and counts a unit whose hitpoints it changed (ctx +0x40).
So a Prayer heals the player's pets and the merc as it does the player, not only the
two of them, and none of them in a town.

Run:
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... python3 prayer_heal.py
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... python3 prayer_heal.py --mutation-check
  cd tools/emu && D2_MPQ_DIR=... D2_PATCH_INSTALLER=... python3 prayer_heal.py --dump-cases \\
      > ../../tests/prayer_heal_cases.inc.tmp \\
      && mv ../../tests/prayer_heal_cases.inc.tmp ../../tests/prayer_heal_cases.inc
"""
import argparse
import sys
from dataclasses import dataclass

import emu

ADDR_SELF_APPLY = 0x56B740
ADDR_WALK_AREA = 0x56B7E0
ADDR_AURA_APPLY = 0x5CEDC0

SKILL_PRAYER = 99
STATE_PRAYER = 63          # the state's number only keys the list
STAT_HITPOINTS = 6
STAT_MAXHP = 7
FILTER_PRAYER = 0x12003

MODE_ALIVE = 1
MODE_DYING = 0
MODE_DEAD = 0xC

MAX_ALLIES = 3


@dataclass(frozen=True)
class Unit:
    kind: int          # 0 a player, 1 a monster
    align: int         # 2 the caster's side
    dx: int            # subtiles from the caster
    dy: int
    hp: int            # 256ths
    maxhp: int
    mode: int
    no_aura: int       # MonStats.noAura


@dataclass(frozen=True)
class Case:
    name: str
    radius: int
    heal: int          # 256ths
    in_town: int
    caster_kind: int   # 0 a player, 1 a monster (the merc)
    caster_hp: int
    caster_maxhp: int
    allies: tuple


def pet(dx, dy, hp=100 << 8, maxhp=200 << 8, align=2, mode=MODE_ALIVE, no_aura=0):
    return Unit(1, align, dx, dy, hp, maxhp, mode, no_aura)


def player(dx, dy, hp=100 << 8, maxhp=200 << 8, mode=MODE_ALIVE):
    return Unit(0, 2, dx, dy, hp, maxhp, mode, 0)


HEAL = 40 << 8
CASES = [
    Case("self_only", 18, HEAL, 0, 0, 100 << 8, 200 << 8, ()),
    Case("self_capped_at_max", 18, HEAL, 0, 0, 190 << 8, 200 << 8, ()),
    Case("self_full_counts_nothing", 18, HEAL, 0, 0, 200 << 8, 200 << 8, ()),
    Case("pet_in_range_healed", 18, HEAL, 0, 0, 100 << 8, 200 << 8, (pet(5, 3),)),
    Case("pet_capped_at_max", 18, HEAL, 0, 0, 100 << 8, 200 << 8, (pet(5, 3, hp=190 << 8),)),
    Case("pet_out_of_range", 18, HEAL, 0, 0, 100 << 8, 200 << 8, (pet(18, 3),)),
    Case("pet_full_only_self_counts", 18, HEAL, 0, 0, 100 << 8, 200 << 8, (pet(4, 4, hp=200 << 8),)),
    Case("pets_mixed_reach", 10, HEAL, 0, 0, 100 << 8, 200 << 8, (pet(6, 8), pet(7, 8), pet(0, -10))),
    Case("pet_corner_inside_circle", 10, HEAL, 0, 0, 100 << 8, 200 << 8, (pet(7, 7), pet(8, 6), pet(-8, -6))),
    Case("pet_corner_outside_circle", 10, HEAL, 0, 0, 100 << 8, 200 << 8, (pet(8, 7), pet(-9, 5), pet(9, -5))),
    Case("pet_no_aura_skipped", 18, HEAL, 0, 0, 100 << 8, 200 << 8, (pet(3, 3, no_aura=1), pet(-3, 3))),
    Case("enemy_monster_skipped", 18, HEAL, 0, 0, 100 << 8, 200 << 8, (pet(3, 3, align=0), pet(-3, 3))),
    Case("dead_pet_skipped", 18, HEAL, 0, 0, 100 << 8, 200 << 8, (pet(3, 3, mode=MODE_DEAD), pet(-3, 3))),
    Case("dying_pet_skipped", 18, HEAL, 0, 0, 100 << 8, 200 << 8, (pet(3, 3, mode=MODE_DYING), pet(-3, 3))),
    Case("party_player_healed", 18, HEAL, 0, 0, 100 << 8, 200 << 8, (player(4, 0), player(-4, 0, mode=0x11))),
    Case("town_heals_only_caster", 18, HEAL, 1, 0, 100 << 8, 200 << 8, (pet(3, 3), player(-3, 3))),
    Case("zero_radius_heals_only_caster", 0, HEAL, 0, 0, 100 << 8, 200 << 8, (pet(0, 0), pet(1, 0))),
    Case("negative_radius_heals_only_caster", -4, HEAL, 0, 0, 100 << 8, 200 << 8, (pet(0, 0),)),
    Case("merc_caster_heals_player_and_pet", 18, HEAL, 0, 1, 100 << 8, 200 << 8, (player(6, 0), pet(0, 6))),
    Case("merc_caster_in_town", 18, HEAL, 1, 1, 100 << 8, 200 << 8, (player(6, 0), pet(0, 6))),
]


def area_reach(dx, dy, radius):
    return dx * dx + dy * dy <= radius * radius


def model(c, *, bug=None):
    """What the claim says: hp of the caster then each ally, and the changed count."""
    def heal(hp, maxhp):
        return min(hp + c.heal, maxhp)
    out, changed = [], 0
    new = heal(c.caster_hp, c.caster_maxhp)
    changed += new != c.caster_hp
    out.append(new)
    for u in c.allies:
        take = c.radius > 0 and area_reach(u.dx, u.dy, c.radius)
        if bug == "hypot_reach":
            take = c.radius > 0 and (u.dx * u.dx + u.dy * u.dy) ** 0.5 + 0.5 <= c.radius
        if c.in_town and bug != "ignore_town":
            take = False
        if u.align != 2 and bug != "ignore_side":
            take = False
        dead_mode = 0x11 if u.kind == 0 else MODE_DEAD
        if u.mode in (MODE_DYING, dead_mode) and bug != "ignore_dead":
            take = False
        if u.no_aura and bug != "ignore_no_aura":
            take = False
        if bug == "caster_only":
            take = False
        new = heal(u.hp, u.maxhp) if take else u.hp
        changed += new != u.hp
        out.append(new)
    return tuple(out), changed


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


class Oracle:
    def __init__(self):
        self.e = emu.Emu()
        e = self.e
        self.tables = e.alloc(0x1000)
        self.states_tbl = e.alloc(200 * 0x3C)
        self.monstats_tbl = e.alloc(8 * 0x1A8)
        e.w32(self.tables + 0xBC, self.states_tbl)
        e.w32(self.tables + 0xC4, 200)
        e.w32(self.tables + 0xA78, self.monstats_tbl)
        e.w32(self.tables + 0xA80, 8)
        e.w32(self.tables + 0xBD4, 400)
        e.w32(0x744304, self.tables)
        self.mon2 = e.alloc(0x134)
        e.mu.mem_write(self.mon2 + 5, bytes([e.r32(0x6CE26C) & 0xFF]))
        # ItemStatCost rows: hitpoints carries the current-value flag (+4 & byte 0x6ce278)
        # and its maximum stat at +0x32; any other stat is a statlist stat.
        self.isc_plain = e.alloc(0x40)
        self.isc_hp = e.alloc(0x40)
        flag = e.r32(0x6CE278) & 0xFF
        e.mu.mem_write(self.isc_hp + 4, bytes([flag or 1]))
        e.mu.mem_write(self.isc_hp + 0x32, (STAT_MAXHP).to_bytes(2, "little"))
        self.game = e.alloc(0x200)
        self.room = e.alloc(0x100)
        self.near_arr = e.alloc(0x20)
        self.units = [e.alloc(0x100) for _ in range(1 + MAX_ALLIES)]
        self.paths = [e.alloc(0x40) for _ in range(1 + MAX_ALLIES)]
        self.aura_ctx = e.alloc(0x80)
        self.coords = {}
        self.path_coords = {}
        self.aligns = {}
        self.classes = {}
        self.no_aura_classes = {1}
        self.in_town = 0
        self.stats = {}
        self.unit_nodes = {}
        self.node_info = {}
        self.next_node_id = 0x1000

        e.hook(0x620BB0, lambda _em: self.room, 1)
        e.hook(0x61AB00, lambda _em: self.in_town, 1)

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
        e.hook(0x45ADF0, lambda em: self.coords[em.mu.reg_read(emu.UC_X86_REG_ECX)][0], 0)
        e.hook(0x45AE20, lambda em: self.coords[em.mu.reg_read(emu.UC_X86_REG_ECX)][1], 0)
        e.hook(0x6488C0, lambda em: self.path_coords[em.arg(0)][0], 1)
        e.hook(0x648900, lambda em: self.path_coords[em.arg(0)][1], 1)
        e.hook(0x554010, lambda _em: self.game, 0)
        e.hook(0x554DE0, lambda em: int(self.aligns[em.mu.reg_read(emu.UC_X86_REG_EDX)] == self.aligns[em.arg(0)]), 1)
        e.hook(0x554200, lambda em: int(self.aligns[em.mu.reg_read(emu.UC_X86_REG_EDX)] != self.aligns[em.arg(0)]), 1)
        e.hook(0x64E260, lambda _em: 0, 4)
        e.hook(0x63E9F0, lambda _em: 0, 2)
        e.hook(0x63EDC0, lambda _em: 0, 1)
        e.hook(0x457490, lambda em: int(em.mu.reg_read(emu.UC_X86_REG_EDX) == 0x1B
                                        and em.mu.reg_read(emu.UC_X86_REG_ECX) in self.no_aura_classes), 0)

        e.hook(0x451FE0, lambda _em: self.mon2, 0)
        e.hook(0x45C4F0, lambda em: self.isc_hp if em.mu.reg_read(emu.UC_X86_REG_ECX) == STAT_HITPOINTS else self.isc_plain, 0)
        e.hook(0x5C3540, lambda em: em.arg(0) & 0xFFFFFFFF, 1)
        e.hook(0x57AF30, lambda _em: 0, 0)
        e.hook(0x63A420, lambda _em: 0, 1)
        e.hook(0x63A6B0, lambda _em: 0, 1)
        e.hook(0x639DF0, lambda _em: 0, 2)
        e.hook(0x639DB0, lambda _em: 0, 3)
        e.hook(0x639E30, lambda _em: 0, 3)
        e.hook(0x64C040, lambda _em: 0, 1)
        e.hook(0x5417D0, lambda _em: 0, 4)
        e.hook(0x623F50, lambda _em: 0, 3)
        e.hook(0x625CE0, lambda _em: 0, 2)
        e.hook(0x625D00, lambda _em: 0, 3)
        e.hook(0x626CD0, lambda _em: 0, 1)
        # a unit's current stat (FUN_00625480: unit, stat, 0) and its set (FUN_00627260: unit, stat, value, 0)
        e.hook(0x625480, lambda em: self.stats.get((em.arg(0), em.arg(1)), 0) & 0xFFFFFFFF, 3)
        e.hook(0x627260, self._set_unit_stat, 4)

        def find_state(em):
            unit, state = em.arg(0), em.arg(1)
            for node in self.unit_nodes.get(unit, ()):
                if self.node_info[node]["state"] == state:
                    return node
            return 0

        def new_node(em):
            node = self.next_node_id
            self.next_node_id += 0x40
            self.node_info[node] = {"state": -1, "skill": -1, "level": -1, "end": em.arg(2), "stats": {}}
            return node

        def attach(em):
            self.unit_nodes.setdefault(em.arg(0), []).append(em.arg(1))
            return 0

        def remove(em):
            nodes = self.unit_nodes.get(em.arg(0), [])
            if em.arg(1) in nodes:
                nodes.remove(em.arg(1))
            return 0

        def set_stat(em):
            node, stat, val = em.arg(0), em.arg(1), s32(em.arg(2))
            if node in self.node_info and stat not in (0x15E, 0x15F):
                self.node_info[node]["stats"][stat] = val
            return 0

        e.hook(0x6256B0, find_state, 2)
        e.hook(0x6251F0, new_node, 5)
        e.hook(0x626E10, attach, 3)
        e.hook(0x6277E0, remove, 2)
        e.hook(0x627150, set_stat, 4)
        e.hook(0x6252D0, lambda em: self._set_field(em, "state"), 2)
        e.hook(0x6260D0, lambda em: self._set_field(em, "skill"), 2)
        e.hook(0x6260F0, lambda em: self._set_field(em, "level"), 2)
        e.hook(0x625310, lambda em: self._set_field(em, "end"), 2)
        e.hook(0x6252F0, lambda em: self.node_info[em.arg(0)]["state"] & 0xFFFFFFFF, 1)
        e.hook(0x6260E0, lambda em: self.node_info[em.arg(0)]["skill"] & 0xFFFFFFFF, 1)
        e.hook(0x626100, lambda em: self.node_info[em.arg(0)]["level"] & 0xFFFFFFFF, 1)

    def _set_field(self, em, key):
        self.node_info[em.arg(0)][key] = em.arg(1)
        return 0

    def _set_unit_stat(self, em):
        self.stats[(em.arg(0), em.arg(1))] = s32(em.arg(2))
        return 0

    def _setup_unit(self, addr, kind, class_id, mode, path, room_next):
        self.e.mu.mem_write(addr, b"\x00" * 0x100)
        uv = self.e.view("unit", addr)
        uv.type = kind
        setattr(uv, "class", class_id)
        uv.mode = mode
        uv.path = path
        uv.flags = 0x0C
        uv.room_next = room_next

    def run(self, c):
        e = self.e
        self.unit_nodes.clear()
        self.node_info.clear()
        self.stats.clear()
        self.next_node_id = 0x1000
        e.mu.mem_write(self.game, b"\x00" * 0x200)
        e.mu.mem_write(self.room, b"\x00" * 0x100)
        self.in_town = c.in_town
        rv = e.view("room", self.room)
        rv.x, rv.y, rv.w, rv.h = 0, 0, 0x7FFF, 0x7FFF
        rv.units = self.units[0]
        everyone = [(c.caster_kind, 2, 0, 0, c.caster_hp, c.caster_maxhp, MODE_ALIVE, 0)]
        everyone += [(u.kind, u.align, u.dx, u.dy, u.hp, u.maxhp, u.mode, u.no_aura) for u in c.allies]
        self.coords, self.path_coords, self.aligns = {}, {}, {}
        for index, (kind, align, dx, dy, hp, maxhp, mode, no_aura) in enumerate(everyone):
            addr = self.units[index]
            nxt = self.units[index + 1] if index + 1 < len(everyone) else 0
            self._setup_unit(addr, kind, 1 if no_aura else 0, mode, self.paths[index], nxt)
            self.coords[addr] = (100 + dx, 100 + dy)
            self.path_coords[self.paths[index]] = self.coords[addr]
            self.aligns[addr] = align
            self.stats[(addr, STAT_HITPOINTS)] = hp
            self.stats[(addr, STAT_MAXHP)] = maxhp
        ctx = self.aura_ctx
        e.mu.mem_write(ctx, b"\x00" * 0x80)
        e.w32(ctx + 0x00, STATE_PRAYER)
        e.w32(ctx + 0x04, SKILL_PRAYER)
        e.w32(ctx + 0x08, 5)
        e.w32(ctx + 0x0C, 51)
        stats = [STAT_HITPOINTS, -1, -1, -1, -1, -1]
        vals = [c.heal, 0, 0, 0, 0, 0]
        for k in range(6):
            e.w32(ctx + 0x10 + 4 * k, stats[k] & 0xFFFFFFFF)
            e.w32(ctx + 0x28 + 4 * k, vals[k] & 0xFFFFFFFF)
        caster = self.units[0]
        e.call(ADDR_SELF_APPLY, ADDR_AURA_APPLY, ctx, ecx=self.game, edx=caster)
        e.call(ADDR_WALK_AREA, 0, 0, c.radius, FILTER_PRAYER, ADDR_AURA_APPLY, ctx, 1, 0, 0,
               ecx=self.game, edx=caster)
        hps = tuple(s32(self.stats[(self.units[i], STAT_HITPOINTS)]) for i in range(len(everyone)))
        return hps, s32(e.r32(ctx + 0x40))


def fmt_unit(u):
    return f"{{ {u.kind}, {u.align}, {u.dx}, {u.dy}, {u.hp}, {u.maxhp}, {u.mode}, {u.no_aura} }}"


def dump_cases(oracle):
    print("// Stock game.exe 1.14d, FUN_0056b740 / FUN_0056b7e0 -> FUN_005cedc0 on Prayer's hitpoints; generated by tools/emu/prayer_heal.py --dump-cases.")
    print("struct PrayerUnit {")
    for field in ("kind", "align", "dx", "dy", "hp", "maxhp", "mode", "no_aura"):
        print(f"    int {field};")
    print("};")
    print()
    print("struct PrayerHealCase {")
    print("    const char* name;")
    print("    int radius;")
    print("    int heal;")
    print("    int in_town;")
    print("    int caster_kind;")
    print("    int caster_hp;")
    print("    int caster_maxhp;")
    print("    int count;")
    print("    PrayerUnit allies[3];")
    print("    int want_hp[4];")
    print("    int want_changed;")
    print("};")
    print()
    print("inline constexpr PrayerHealCase kPrayerHealCases[] = {")
    for c in CASES:
        hps, changed = oracle.run(c)
        allies = list(c.allies) + [Unit(0, 0, 0, 0, 0, 0, 0, 0)] * (MAX_ALLIES - len(c.allies))
        want = list(hps) + [0] * (1 + MAX_ALLIES - len(hps))
        print(f'    {{ "{c.name}", {c.radius}, {c.heal}, {c.in_town}, {c.caster_kind}, {c.caster_hp}, {c.caster_maxhp}, {len(c.allies)},'
              f' {{ {", ".join(fmt_unit(u) for u in allies)} }}, {{ {", ".join(str(w) for w in want)} }}, {changed} }},')
    print("};")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dump-cases", action="store_true")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    oracle = Oracle()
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
            print(f"OK   {c.name}: hp={[h >> 8 for h in got[0]]} changed={got[1]}")
    if mismatches:
        return 1
    print(f"PASS: {len(CASES)} cases match game.exe")
    if args.mutation_check:
        for bug in ("hypot_reach", "ignore_town", "ignore_side", "ignore_dead", "ignore_no_aura", "caster_only"):
            if not any(oracle.run(c) != model(c, bug=bug) for c in CASES):
                print(f"FAIL mutation not caught: {bug}")
                return 1
            print(f"OK   mutation caught: {bug}")
        print("PASS: all 6 mutations caught")
    return 0


if __name__ == "__main__":
    sys.exit(main())
