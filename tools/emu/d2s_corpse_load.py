# SPDX-License-Identifier: GPL-3.0-or-later
"""A 1.10+ save's corpse list as game.exe loads it, for made-up bytes.

    uv run python d2s_corpse_load.py [--count N] [--seed S] [--mutation-check]
    uv run python d2s_corpse_load.py inc --out ../../tests/d2s_corpse_load_cases.inc

# gaps-runs: 0056a830
# gaps-runs: 0056a7e0
# gaps-runs: 005337f0
# gaps-runs: 005335e0
# gaps-runs: 00531210

FUN_0056a830 (ECX the game, EDX the player; stack: cursor, end, version, error out; the loader
FUN_0056b180's corpse step, for a save of version 0x5c and up) runs for real, and under it
FUN_0056a7e0, FUN_005337f0, the item list reader FUN_005335e0, the header reader FUN_0062ae20 and the
placement by item mode FUN_00531210. Hooked: the making of the corpse unit and its setup (FUN_005531c0,
FUN_00451f60, FUN_00555230, FUN_00553180, FUN_00538830, FUN_006220f0, FUN_00552df0, FUN_00639db0,
FUN_00451f50, FUN_0063d430, FUN_0063d470, FUN_0053df80); the item code's class (FUN_00633680); the
making of one item (FUN_00558cb0), which answers the item's length in the made-up bytes and a unit of
the mode its bits say; the places an item goes (FUN_005606b0, FUN_00560200, FUN_0055e9b0, FUN_0055fb10,
FUN_00562660, each recording) with what they call (FUN_00624690, FUN_00627d40, FUN_0063c180,
FUN_0045ae20, FUN_0045adf0); the delete of an item that found no place (FUN_00555600); and the
rune word check after it (FUN_00628110). FUN_00531520 and the quest item event FUN_00543d80 are hooked
to count: neither may run.

Claims, against the model below:

1. The list is "JM" and a count of corpses, which has to be 0 or 1 (else error 0x68); each corpse is
   12 bytes and its own "JM" item list. Another tag is error 0x67, a list cut before its count 0x66,
   a corpse record cut short 0x69. All answer 0x15.
2. Every item goes by its mode through FUN_00531210 (the mode 0 reader): 0 the grid, 1 the body (the
   requirements skipped), 2 the belt, 4 the cursor, 6 the socket of the item before it; 3 and 5 fail.
3. An item with no place is deleted, and its socketed items are read and deleted with it.
4. No item of a corpse raises event 4: FUN_00531520 (the old saves' corpse, mode 1) and FUN_00543d80
   never run.

tests/test_d2s_corpse_load.cpp gives the same bytes to d2d::d2s::parse_corpse (the accepted cases) and
checks its end, its items, their places and their socketed items. The refused cases are compared with
the model only: d2d's reader takes a missing list and a count past 1.
"""
import argparse
import random
import struct
import sys

from unicorn.x86_const import UC_X86_REG_EDX

import emu

READ = 0x56A830
STORED, WORN, BELT, DROPPED, CURSOR, DROPPING, SOCKETED = range(7)
PLACE = {STORED: "grid", WORN: "body", BELT: "belt", CURSOR: "cursor", SOCKETED: "socket"}
MUTATIONS = ("two-corpses-allowed", "socketed-stay", "body-to-grid", "event-on-corpse", "record-short")


class Bits:
    """LSB-first, as FUN_00411020 reads."""
    def __init__(self):
        """Nothing written."""
        self.value = self.size = 0

    def put(self, value, count):
        """Append `count` bits of `value`."""
        self.value |= (value & ((1 << count) - 1)) << self.size
        self.size += count

    def bytes(self):
        """The bits, padded to a whole byte."""
        return self.value.to_bytes((self.size + 7) // 8, "little")


def item_bytes(mode, at, children=None):
    """One item: compact (a potion), or with `children` given an item with that many socketed in it."""
    bits = Bits()
    bits.put(0x4D4A, 16)
    bits.put(1 << 4 | 1 << 23 | (1 << 21 if children is None else 0), 32)
    bits.put(101, 10)
    for value, width in ((mode, 3), (1 if mode == WORN else 0, 4), (at % 10, 4), (at // 10 % 4, 4), (1, 3)):
        bits.put(value, width)
    for letter in b"hp%d " % (1 + at % 5):
        bits.put(letter, 8)
    if children is None:
        bits.put(0, 1)                       # no realm data
    else:
        bits.put(children, 3)
        bits.put(1000 + at, 32)              # the item's id
        bits.put(5, 7)                       # ilvl
        bits.put(2, 4)                       # quality: normal
        for _ in range(3):                   # no picture, class affix or realm data
            bits.put(0, 1)
        bits.put(0x1FF, 9)                   # no stats
    return bits.bytes()


def list_bytes(items):
    """(the "JM" list, [(offset, length, mode, children)] of every item in file order)."""
    out, found = bytearray(b"JM" + struct.pack("<H", len(items))), []
    for index, (mode, children) in enumerate(items):
        one = item_bytes(mode, index, None if children < 0 else children)
        found.append((len(out), len(one), mode, max(children, 0)))
        out += one
        for child in range(max(children, 0)):
            part = item_bytes(SOCKETED, index + child)
            found.append((len(out), len(part), SOCKETED, 0))
            out += part
    return bytes(out), found


def section(case):
    """(bytes, items by offset) of a case (corpses, items, damage)."""
    corpses, items, damage = case
    out, found = bytearray(b"JM" + struct.pack("<H", corpses)), []
    for _ in range(min(corpses, 1)):
        out += bytes(4) + struct.pack("<II", 0x1111, 0x2222)
        base = len(out)
        listed, inner = list_bytes(items)
        out += listed
        found += [(base + at, length, mode, children) for at, length, mode, children in inner]
    if damage == "tag":
        out[0] = ord("X")
    end = len(out)
    if damage == "no-count":
        end = 3
    elif damage == "no-record":
        end = 4 + 11
    return bytes(out), end, found


def model(case, fails=frozenset(), mutation=None):
    """(answer, error, cursor past the list or 0, placements, deleted) by the rules above."""
    corpses, items, damage = case
    data, end, found = section(case)
    refused = lambda error: (0x15, error, 0, [], [])
    if end < 4 or (mutation == "record-short" and damage == "no-record"):
        return refused(0x66)
    if damage == "tag":
        return refused(0x67)
    if corpses > 1 and mutation != "two-corpses-allowed":
        return refused(0x68)
    if not corpses:
        return 0, 0, 4, [], []
    if damage == "no-record":
        return refused(0x69)
    placed, deleted, index = [], [], 0
    while index < len(found):
        at, _, mode, children = found[index]
        gone = at in fails or mode not in PLACE
        if mode in PLACE:
            placed.append(("grid" if mutation == "body-to-grid" and mode == WORN else PLACE[mode], at))
        if gone:
            deleted.append(at)
        for child in found[index + 1:index + 1 + children]:
            if gone and mutation != "socketed-stay":
                deleted.append(child[0])
            else:
                placed.append(("socket", child[0]))
        index += 1 + children
    return 0, 0, len(data), placed, deleted


class Rig:
    """FUN_0056a830 with the hooks the module docstring lists."""

    def __init__(self):
        """The units, buffers and hooks."""
        self.e = m = emu.Emu()
        self.game, self.buffer, self.cell, self.error = m.alloc(0x100), m.alloc(0x4000), m.alloc(4), m.alloc(4)
        self.player, self.corpse = m.alloc(0x100), m.alloc(0x200)
        for unit in (self.player, self.corpse):
            m.w32(unit + 0x60, m.alloc(0x40))
        self.units = [m.alloc(0x100) for _ in range(64)]
        m.stub(1, {0x5531C0: 1})
        m.stub(0, {0x451F60: 0, 0x553180: 0, 0x538830: 0, 0x6220F0: 2, 0x552DF0: 0, 0x639DB0: 3, 0x451F50: 0, 0x63D430: 2,
                   0x63D470: 4, 0x53DF80: 2, 0x633680: 1, 0x624690: 2, 0x627D40: 1, 0x63C180: 2, 0x45AE20: 0, 0x45ADF0: 0,
                   0x628110: 1})
        m.hook(0x555230, lambda e: self.corpse, 7)
        m.hook(0x558CB0, self.make_item, 6)
        m.hook(0x555600, self.delete, 0)
        # Where an item goes: the item's id is in each call's arguments, or the item pointer itself.
        m.hook(0x5606B0, lambda e: self.place("body", self.by_id(e.arg(0))), 4)
        m.hook(0x560200, lambda e: self.place("grid", self.by_id(e.arg(2))), 8)
        m.hook(0x55E9B0, lambda e: self.place("belt", self.by_id(e.arg(0))), 4)
        m.hook(0x55FB10, lambda e: self.place("cursor", self.at_of[e.arg(0)]), 1)
        m.hook(0x562660, lambda e: self.place("socket", self.by_id(e.arg(0))), 7)
        m.hook(0x531520, lambda e: self.events.append("old-corpse-place") or 0, 2)
        m.hook(0x543D80, lambda e: self.events.append("event-4") or 0, 0)

    def by_id(self, ident):
        """The offset of the item with unit id `ident`."""
        return self.at_of[self.units[ident - 1]]

    def place(self, kind, at):
        """One of the places an item goes (FUN_005606b0 and its siblings): recorded; 0 for a case's failure."""
        self.placed.append((kind, at))
        return 0 if at in self.fails else 1

    def delete(self, e):
        """FUN_00555600 (EDX the unit): which item was deleted."""
        self.deleted.append(self.at_of[e.mu.reg_read(UC_X86_REG_EDX)])
        return 0

    def make_item(self, e):
        """In FUN_00558cb0's place: the item's length, and a unit of its mode."""
        at = e.arg(0) - self.buffer
        length, mode = self.items[at]
        unit = self.units[len(self.at_of)]
        e.w32(unit + 0x0C, len(self.at_of) + 1)
        e.w32(unit + 0x10, mode)
        self.at_of[unit] = at
        e.w32(e.arg(4), length)
        return unit

    def read(self, case, fails=frozenset()):
        """Run FUN_0056a830 on a case: what it answered and did, and the events."""
        m = self.e
        data, end, found = section(case)
        self.items = {at: (length, mode) for at, length, mode, _ in found}
        self.at_of, self.placed, self.deleted, self.events, self.fails = {}, [], [], [], fails
        m.mu.mem_write(self.buffer, data + b"\xCC" * (0x4000 - len(data)))
        m.w32(self.cell, self.buffer)
        m.w32(self.error, 0)
        answer = m.call(READ, self.cell, self.buffer + end, 0x60, self.error, ecx=self.game, edx=self.player, limit=5_000_000)
        cursor = m.r32(self.cell) - self.buffer if answer == 0 else 0
        return (answer, m.r32(self.error), cursor, self.placed, self.deleted), self.events


def check(rig, case, fails=frozenset(), mutation=None):
    """A line on what differs, or None."""
    got, events = rig.read(case, fails)
    want = model(case, fails, mutation)
    if events != (["event-4"] if mutation == "event-on-corpse" and got[3] else []):
        return f"events {events}"
    if (got[0], got[1], got[2], sorted(got[3]), sorted(got[4])) != (want[0], want[1], want[2], sorted(want[3]), sorted(want[4])):
        return f"{got}, the model {want}"
    return None


def cases(count, seed):
    """(corpses, ((mode, socketed count or -1 for compact), ...), damage)."""
    out = [(0, (), ""), (1, (), ""), (1, ((WORN, -1),), ""), (1, ((STORED, -1), (WORN, 0), (BELT, -1), (CURSOR, -1)), ""),
           (1, ((WORN, 3), (WORN, -1)), ""), (1, ((WORN, 2), (STORED, 1)), ""), (2, ((WORN, -1),), ""), (3, (), ""),
           (1, ((WORN, -1),), "tag"), (1, ((WORN, -1),), "no-count"), (1, ((WORN, -1),), "no-record")]
    rng = random.Random(seed)
    for _ in range(count):
        items = tuple((rng.choice((STORED, WORN, WORN, WORN, BELT, CURSOR)), rng.choice((-1, -1, 0, 1, 3, 6))) for _ in range(rng.randrange(8)))
        out.append((rng.choice((1, 1, 1, 0, 2)), items, ""))
    return out


def fixture(rig, chosen):
    """The accepted cases for tests/test_d2s_corpse_load.cpp."""
    lines = ["// Stock game.exe 1.14d, FUN_0056a830 (FUN_005335e0, FUN_00531210); tools/emu/d2s_corpse_load.py inc.",
             "// the corpse section's bytes; how far it is read; corpses; each item's place (its mode), in the file's order, +N its socketed items"]
    for case in chosen:
        if (problem := check(rig, case)) is not None:
            raise SystemExit(f"{case}: {problem}")
        data, _, found = section(case)
        (answer, _, cursor, _, _), _ = rig.read(case)
        if answer:
            continue
        tops, index = [], 0
        while index < len(found):
            _, _, mode, children = found[index]
            tops.append(f"{mode}+{children}")
            index += 1 + children
        lines.append(f'{{ "{data.hex()}", {cursor}, {case[0]}, "{" ".join(tops)}" }},')
    return "\n".join(lines) + "\n"


def main():
    """`check` or `inc`."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", nargs="?", default="check", choices=("check", "inc"))
    parser.add_argument("--count", type=int, default=400)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--out")
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    rig = Rig()
    if options.mode == "inc":
        text = fixture(rig, cases(30, options.seed))
        if options.out:
            with open(options.out, "w", encoding="utf-8", newline="\n") as out:
                out.write(text)
        else:
            sys.stdout.write(text)
        return 0
    rng = random.Random(options.seed + 1)
    runs = []
    for case in cases(options.count, options.seed):
        offsets = [item[0] for item in section(case)[2]]
        runs.append((case, frozenset()))
        if offsets:
            runs.append((case, frozenset(at for at in offsets if rng.randrange(3) == 0) or frozenset(offsets[:1])))
    wrong = [f"{case} {sorted(fails)}: {problem}" for case, fails in runs if (problem := check(rig, case, fails)) is not None]
    for line in wrong[:10]:
        print(line)
    print(f"{len(runs)} corpse loads, {len(wrong)} differ")
    if options.mutation_check:
        for mutation in MUTATIONS:
            caught = any(check(rig, case, fails, mutation) is not None for case, fails in runs[:60])
            print(f"mutation {mutation}: {'caught' if caught else 'NOT CAUGHT'}")
            if not caught:
                wrong.append(mutation)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
