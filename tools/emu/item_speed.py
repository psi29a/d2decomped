# SPDX-License-Identifier: GPL-3.0-or-later
"""An armor's and a weapon's speed on the unit that wears it, in stock game.exe 1.14d.

    uv run python item_speed.py                     # N cases
    uv run python item_speed.py --mutation-check    # a wrong answer must be caught

Run for real, on units and items made here:
- 0x557ab0 (a made item's base stats): the armor's stat 0x43 (velocitypercent)
  and the weapon's stat 0x44 (attackrate) are minus its record's speed (+0xd8);
  its other callees are hooked, the sets (0x627260) logged.
- 0x626d40 (a unit's stat list), 0x627260 (a base stat), 0x627910 (an item put
  on or off a unit) and 0x625480 (a unit's stat) with all they call but the
  allocator: the wearer reads its own stat and its items' together, a player
  (type 0) and a monster (type 1, a mercenary) alike, and not an item in the
  other weapon set (body locations 11 and 12). 0x627910 with 0 mutes only the
  damage-related stats (row +4 bit 4: ItemStatCost has it on attackrate alone
  of the two), as the hand not swinging is.
"""
import argparse
import random

from unicorn.x86_const import UC_X86_REG_EDX

import emu

STATS = 359                # ItemStatCost rows, each 0x144 bytes (zero: no op, no item event)
VELOCITY, ATTACK = 0x43, 0x44
ARMOR, WEAPON = 0x32, 0x2d
PLAYER, MONSTER, ITEM = 0, 1, 4


def signed(value):
    return (value + (1 << 31)) % (1 << 32) - (1 << 31)


class Rig:
    def __init__(self):
        e = self.e = emu.Emu()
        tables, rows = e.alloc(0x1000), e.alloc(STATS * 0x144)
        e.w32(0x744304, tables)
        e.w32(tables + 0xbcc, rows)
        e.w32(tables + 0xbd4, STATS)
        for stat in range(STATS):
            e.mu.mem_write(rows + stat * 0x144, stat.to_bytes(2, "little"))
        e.mu.mem_write(rows + ATTACK * 0x144 + 4, b"")               # damagerelated
        e.hook(0x40b430, lambda e: e.alloc(0x2000), 3)                  # the pool allocator: file, line, 0
        e.hook(0x40b480, lambda e: 1, 3)
        e.hook(0x40b4b0, lambda e: e.mu.reg_read(UC_X86_REG_EDX) or e.alloc(0x2000), 4)   # grow: EDX the block, room enough already
        self.next_id = 1

    def unit(self, kind, location=0):
        e = self.e
        unit, data = e.alloc(0x200), e.alloc(0x100)
        e.w32(unit, kind)
        e.w32(unit + 0xc, self.next_id)
        e.w32(unit + 0x14, data)
        e.mu.mem_write(data + 0x44, bytes([location]))
        self.next_id += 1
        e.call(0x626d40, unit, 0, 0, 0)
        return unit

    def set(self, unit, stat, value):
        self.e.call(0x627260, unit, stat, value, 0)

    def get(self, unit, stat):
        return signed(self.e.call(0x625480, unit, stat, 0))

    def wear(self, kind, base, worn):
        """worn: (stat, value, body location, whether it stays unmuted)"""
        wearer = self.unit(kind)
        for stat in (VELOCITY, ATTACK):
            self.set(wearer, stat, base[stat])
        for stat, value, location, on in worn:
            item = self.unit(ITEM, location)
            self.set(item, stat, value)
            self.e.call(0x627910, wearer, item, 1)
            if not on:
                self.e.call(0x627910, wearer, item, 0)
        return {stat: self.get(wearer, stat) for stat in (VELOCITY, ATTACK)}


class Made:
    """0x557ab0 on a record."""

    def __init__(self):
        e = self.e = emu.Emu()
        self.item, self.record, self.args = e.alloc(0x100), e.alloc(0x200), e.alloc(0x10)
        self.sets, self.kind = [], ARMOR
        e.hook(0x627260, lambda e: self.sets.append((e.arg(1), signed(e.arg(2)))) or 0, 4)
        e.hook(0x629bb0, lambda e: int(e.arg(1) == self.kind), 2)
        for address, nstack, answer in ((0x62b400, 1, 1), (0x62e740, 1, 0), (0x6335f0, 1, self.record), (0x6289f0, 1, 0), (0x45c3e0, 0, 0),
                                        (0x5563d0, 0, 0), (0x556360, 0, 0), (0x62e8d0, 1, 0)):
            e.hook(address, lambda e, answer=answer: answer, nstack)

    def stats(self, kind, speed):
        self.kind = kind
        self.sets.clear()
        e = self.e
        e.w32(self.item, ITEM)
        e.w32(self.args, self.item)
        e.w32(self.record + 0xd8, speed)
        e.call(0x557ab0, 0, 0, ecx=0, edx=self.args)
        return {stat: value for stat, value in self.sets if stat in (VELOCITY, ATTACK)}


def model(base, worn, wrong=None):
    out = dict(base)
    for stat, value, location, on in worn:
        if (on or (stat == VELOCITY and wrong != "muted")) and (location not in (11, 12) or wrong == "swap") and wrong != "items":
            out[stat] += value
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    made = Made()
    records = 0
    for speed in (0, 5, 10, -10, -30, 20, 100):
        assert made.stats(ARMOR, speed) == {VELOCITY: -speed}
        assert made.stats(WEAPON, speed) == {ATTACK: -speed}
        records += 2
    rig, rng = Rig(), random.Random(1)
    ran = []
    for case in range(120):
        kind = MONSTER if case % 2 else PLAYER
        base = {VELOCITY: 75 if kind == MONSTER else 100, ATTACK: 100}
        worn = [(rng.choice((VELOCITY, ATTACK)), rng.choice((-10, -5, 5, 10, -30, 20)), rng.choice((1, 3, 4, 5, 9, 10, 11, 12)), rng.random() < 0.75)
                for _ in range(rng.randrange(5))]
        ran.append((base, worn, rig.wear(kind, base, worn)))
    if args.mutation_check:
        for wrong in ("items", "swap", "muted"):
            assert any(model(base, worn, wrong) != got for base, worn, got in ran), wrong
        print("ok: 3 mutations caught")
        return
    bad = [(base, worn, got) for base, worn, got in ran if model(base, worn) != got]
    for base, worn, got in bad[:5]:
        print(base, worn, "game.exe", got, "model", model(base, worn))
    print(f"ok: {records} records and {len(ran)} wearers" if not bad else f"{len(bad)} of {len(ran)} wearers differ")
    if bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
