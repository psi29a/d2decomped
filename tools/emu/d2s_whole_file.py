# SPDX-License-Identifier: GPL-3.0-or-later
"""A whole .d2s written by game.exe's own code, and the ends its readers find in it.

    uv run python d2s_whole_file.py [--count N] [--mutation-check]
    uv run python d2s_whole_file.py inc --out ../../tests/d2s_whole_file_cases.inc

# gaps-runs: FUN_00569ad0
# gaps-runs: FUN_005697b0
# gaps-runs: FUN_005697f0
# gaps-runs: FUN_005699a0
# gaps-runs: FUN_00569a00
# gaps-runs: FUN_0056ac10
# gaps-runs: FUN_0056ae50

FUN_00569ad0 (stack: buffer, size out, limit, two caller words; ECX the game, EDX the player) runs for real with
the list writers under it: the items (FUN_005697b0, FUN_00531bb0, FUN_005317b0, FUN_00531750, FUN_005316d0), the
corpse (FUN_005697f0), "jf" (FUN_005699a0), "kf" (FUN_00569a00) and the checksum (FUN_00411130). Hooked: the six
section writers before the items (d2s_merc_fields.py, d2s_sections_write.py and d2s_stats_write.py run those), which here
copy the bytes a made-up character has; the inventory walk; and FUN_006313e0 (item_write.py), which copies one
item's bytes, or answers 0 when they don't fit.

Claims, against the model below, which is the file d2s::write_save makes from nothing (components/d2s/d2s_write.hpp):

1. The file is the header .. skills, "JM" count items, "JM" 0 or 1 and a corpse's 12 bytes and its own list, and in
   an expansion game "jf" with the hired merc's list, then "kf", 1 and the golem's item, or 0. A classic game writes
   neither. +8 is the size, +0xc the checksum. A corpse with no item isn't written (FUN_0063cd60: inventory +0x28).
2. A corpse's 12 bytes are a dword FUN_005697f0 never sets (0x56994e reads its own frame), then the corpse's x and y.
   Its reader steps over them (FUN_0056a830). d2d writes zeros, so the sum in the fixture is game.exe's over the file
   with those bytes zeroed.
3. Every caller passes 0x2000. A file longer than that isn't written: the second pass's items get only the room that
   the rest leaves, the item past it answers 0, and FUN_005316d0 ends the process (line 0x75c, 0x53171b). d2d writes
   the whole file.
4. The readers of the last two sections, FUN_0056ac10 (stack: merc unit, cursor, end, version, error out; ECX the
   game) and FUN_0056ae50 (stack: cursor, end, version; EDX the player), run for real down to FUN_00558cb0, the
   making of one item, whose length is answered from the file. Each ends where the model's section does, having
   made that section's items. In a classic game, or with no room for a tag, both answer 0 and move nothing; another
   tag answers 0x16 and 0x17. FUN_0056ac10 sets a living merc's life (stat 6) to
   its maximum (FUN_00625d10, stat 7), a dead one's stays.

A size of 0 in the fixture: game.exe ends the process.
"""
import argparse
import random
import struct
import sys

import emu

SAVE, READ_MERC, READ_GOLEM, CHECKSUM = 0x569AD0, 0x56AC10, 0x56AE50, 0x411130
LIMIT = 0x2000
PLAYER, CORPSE, MERC, GOLEM = 1, 2, 3, 4
MERC_PET, GOLEM_PET, GOLEM_CLASS = 7, 3, 0x123
MUTATIONS = ("pets-in-classic", "no-merc-keeps-tag-out", "golem-before-merc", "corpse-list-bare", "sum-with-field",
             "count-off", "limit-ignored", "merc-fills-maximum", "merc-life-not-maximum")
LIFE, MAX_LIFE, MERC_MAXIMUM = 6, 7, 4321       # stats, and what the merc's FUN_00625d10 answers


class Bits:
    def __init__(self):
        self.value = self.size = 0

    def put(self, value, count):
        self.value |= (value & ((1 << count) - 1)) << self.size
        self.size += count

    def bytes(self):
        return self.value.to_bytes((self.size + 7) // 8, "little")


def item_bytes(index, which):
    """Item `index` of a list: an ear or a potion, as tests/test_d2s_whole_file.cpp makes it."""
    ear = (index + which) % 3 == 0
    bits = Bits()
    bits.put(0x4D4A, 16)
    bits.put(1 << 4 | 1 << 21 | 1 << 23 | (1 << 16 if ear else 0), 32)
    bits.put(101, 10)
    for value, width in ((0, 3), (0, 4), (index % 10, 4), (index // 10 % 4, 4), (1, 3)):
        bits.put(value, width)
    if ear:
        bits.put(index % 7, 3)
        bits.put(1 + index % 99, 7)
        for letter in range(1 + (index * 5 + which) % 15):
            bits.put(ord("A") + (index + letter) % 26, 7)
        bits.put(0, 7)
    else:
        for letter in b"hp%d " % (1 + index % 5):
            bits.put(letter, 8)
    bits.put(0, 1)                       # no realm data
    return bits.bytes()


def sections(case):
    """The bytes before the items: the header (to 0x14f), quests, waypoints, speeches, stats and skills."""
    expansion, items, _, merc, _ = case
    head = bytearray(0x2FD)
    struct.pack_into("<II", head, 0, 0xAA55AA55, 0x60)
    head[0x14:0x19] = b"Whole"
    head[0x24], head[0x28], head[0x29], head[0x2A], head[0x2B] = 0x20 * expansion, items % 5, 0x10, 0x1E, 1 + items % 99
    struct.pack_into("<I", head, 0x34, 0xFFFFFFFF)
    if merc >= 0:
        struct.pack_into("<IHHI", head, 0xB3, 0x1234, 3, 5, 777)
    head[0x14F:0x159] = b"Woo!" + struct.pack("<IH", 6, 0x12A)
    head[0x279:0x281] = b"WS" + struct.pack("<IH", 1, 0x50)
    for difficulty in range(3):
        head[0x281 + 24 * difficulty:0x283 + 24 * difficulty] = b"\x02\x01"
    head[0x2C9:0x2CD] = b"\x01w4\0"
    skills = b"if" + bytes((skill * 7 + items) % 50 for skill in range(30))
    return [bytes(head[:0x14F]), bytes(head[0x14F:0x279]), bytes(head[0x279:0x2C9]), bytes(head[0x2C9:]), b"gf\xff\x01", skills]


def item_list(count, which):
    return b"JM" + struct.pack("<H", count) + b"".join(item_bytes(index, which) for index in range(count))


def checksum(data):
    total = 0
    for at, byte in enumerate(data):
        total = ((total << 1 | total >> 31) + (0 if 0xC <= at < 0x10 else byte)) & 0xFFFFFFFF
    return total


def model(case, spot=bytes(12), mutation=None):
    """(the file, the merc section's end, the golem's); (b"", 0, 0) where game.exe ends the process."""
    expansion, items, corpse, merc, golem = case
    out = b"".join(sections(case)) + item_list(items, PLAYER)
    if mutation == "count-off":
        at = len(b"".join(sections(case))) + 2
        out = out[:at] + struct.pack("<H", items + 1) + out[at + 2:]
    out += b"JM\0\0" if corpse < 1 else b"JM\1\0" + (b"" if mutation == "corpse-list-bare" else spot) + item_list(corpse, CORPSE)
    merc_end = golem_end = len(out)
    if expansion or mutation == "pets-in-classic":
        merc_part = b"jf" + (item_list(merc, MERC) if merc >= 0 else b"JM\0\0" if mutation == "no-merc-keeps-tag-out" else b"")
        golem_part = b"kf" + (b"\1" + item_bytes(0, GOLEM) if golem else b"\0")
        if mutation == "golem-before-merc":
            merc_part, golem_part = golem_part, merc_part
        merc_end = len(out) + len(merc_part)
        golem_end = merc_end + len(golem_part)
        out += merc_part + golem_part
    if len(out) > LIMIT and mutation != "limit-ignored":
        return b"", 0, 0
    out = out[:8] + struct.pack("<I", len(out)) + bytes(4) + out[0x10:]
    total = checksum(out) if mutation != "sum-with-field" else checksum(out) + 1 & 0xFFFFFFFF
    return out[:0xC] + struct.pack("<I", total) + out[0x10:], merc_end, golem_end


class Ended(Exception):
    pass


class Rig:
    def __init__(self):
        self.e = m = emu.Emu()
        self.game, self.units = m.alloc(0x100), {}
        for which in (PLAYER, CORPSE, MERC, GOLEM):
            unit = self.units[which] = m.alloc(0x100)
            m.w32(unit, 0 if which in (PLAYER, CORPSE) else 1)
            m.w32(unit + 0x60, m.alloc(0x40))
            m.w32(m.r32(unit + 0x60), 0x1020304)           # an inventory's magic; +0x28 its item count (FUN_0063cd60)
        m.w32(self.units[GOLEM] + 4, GOLEM_CLASS)
        self.inventories = {m.r32(unit + 0x60): which for which, unit in self.units.items()}
        self.nodes = m.alloc(0x100 * 600)          # an item each, also its own inventory node
        self.buffer, self.cell = m.alloc(0x4000), m.alloc(0x10)
        self.listed, self.after, self.head = {}, {}, []
        self.records, self.made, self.filled, self.dead = {}, [], [], 0
        for index, writer in enumerate((0x568F20, 0x569320, 0x5693E0, 0x569490, 0x569540, 0x5696F0)):
            m.hook(writer, lambda e, index=index: self.section(index), 2)
        # The inventory: first item, next, the node's item, nothing on the cursor or wielded.
        m.hook(0x63B2C0, lambda e: self.listed.get(self.inventories.get(e.arg(0)), [0])[0], 1)
        m.hook(0x63DFA0, lambda e: self.after[e.arg(0)], 1)
        m.hook(0x63DFD0, lambda e: e.arg(0), 1)
        m.stub(1, {0x63E020: 1, 0x629BB0: 2, 0x6439B0: 1, 0x6439F0: 0, 0x5531C0: 1})
        m.stub(0, {0x627D40: 1, 0x63C1E0: 1, 0x63BEF0: 1, 0x63BDE0: 2, 0x63D610: 1, 0x633680: 1, 0x531210: 2, 0x564CB0: 0,
                   0x628110: 1, 0x55DF00: 2, 0x55F4F0: 1, 0x620210: 2, 0x624690: 2, 0x538700: 0})
        m.hook(0x6313E0, self.write_item, 6)
        # The corpse the player's inventory keeps, by its guid.
        m.hook(0x63D570, lambda e: 1 if self.listed.get(CORPSE) is not None else 0, 1)
        m.hook(0x63D630, lambda e: 77, 1)
        m.hook(0x552F60, lambda e: self.units[CORPSE], 1)
        m.hook(0x45ADF0, lambda e: 0x1111, 0)
        m.hook(0x45AE20, lambda e: 0x2222, 0)
        m.hook(0x574EC0, self.pet, 2)
        m.hook(0x408A60, self.end_process, 0)
        m.hook(0x558CB0, self.make_item, 6)
        m.hook(0x5541B0, lambda e: self.dead, 0)
        m.hook(0x625D10, lambda e: MERC_MAXIMUM if e.arg(0) == self.units[MERC] else 0, 1)
        m.hook(0x627260, lambda e: self.filled.append(tuple(e.arg(at) for at in range(4))) or 0, 4)

    def end_process(self, _):
        raise Ended

    def section(self, index):
        m = self.e
        cell, end = m.arg(0), m.arg(1)
        at, data = m.r32(cell), self.head[index]
        if at + len(data) > end:
            return 1
        m.mu.mem_write(at, data)
        m.w32(cell, at + len(data))
        return 0

    def write_item(self, e):
        item, at, room = e.arg(0), e.arg(1), e.s32(e.mu.reg_read(emu.UC_X86_REG_ESP) + 12)
        data = self.records[item]
        if len(data) > room:
            return 0
        e.mu.mem_write(at, data)
        return len(data)

    def pet(self, e):
        which = {MERC_PET: MERC, GOLEM_PET: GOLEM}[e.arg(0)]
        return self.units[which] if self.listed.get(which) is not None else 0

    def make_item(self, e):
        at = e.arg(0) - self.buffer
        self.made.append(at)
        e.w32(e.arg(4), self.lengths[at])
        return self.nodes

    def write(self, case):
        m = self.e
        expansion, items, corpse, merc, golem = case
        m.w32(self.game + 0x70, expansion)
        self.head = sections(case)
        self.listed, self.after, self.records = {}, {}, {}
        used = 0
        for which, count in ((PLAYER, items), (CORPSE, corpse), (MERC, merc), (GOLEM, 1 if golem else -1)):
            m.w32(m.r32(self.units[which] + 0x60) + 0x28, max(count, 0))
            if count < 0:
                continue
            nodes = [self.nodes + 0x100 * (used + index) for index in range(count)]
            used += count
            self.listed[which] = nodes or [0]
            for index, node in enumerate(nodes):
                self.records[node] = item_bytes(index, which)
                self.after[node] = nodes[index + 1] if index + 1 < count else 0
        assert used < 600
        m.mu.mem_write(self.buffer, b"\xCC" * 0x4000)
        m.w32(self.cell, 0xDEAD)
        try:
            m.call(SAVE, self.buffer, self.cell, LIMIT, 0, 0, ecx=self.game, edx=self.units[PLAYER], limit=5_000_000)
        except Ended:
            return b""
        return m.read(self.buffer, m.r32(self.cell))

    def place(self, data, case):
        """`data` in the buffer, and each pet item's length by its place."""
        self.e.mu.mem_write(self.buffer, data + b"\xCC" * (0x4000 - len(data)))
        self.lengths = {}
        _, _, _, merc, golem = case
        plain, merc_end, golem_end = model(case)
        merc_items = [item_bytes(index, MERC) for index in range(max(merc, 0))]
        at = merc_end - sum(map(len, merc_items))
        for one in merc_items:
            self.lengths[at] = len(one)
            at += len(one)
        if golem:
            self.lengths[merc_end + 3] = golem_end - merc_end - 3

    def read_merc(self, at, end, unit):
        m = self.e
        m.w32(self.cell, self.buffer + at)
        self.made, self.filled = [], []
        answer = m.call(READ_MERC, unit, self.cell, self.buffer + end, 0x60, self.cell + 4, ecx=self.game, limit=5_000_000)
        return answer, m.r32(self.cell) - self.buffer, self.made

    def read_golem(self, at, end):
        m = self.e
        m.w32(self.cell, self.buffer + at)
        self.made = []
        answer = m.call(READ_GOLEM, self.cell, self.buffer + end, 0x60, ecx=self.game, edx=self.units[PLAYER], limit=5_000_000)
        return answer, m.r32(self.cell) - self.buffer, self.made

    def sum(self, data):
        """FUN_00411130's sum with the field zeroed, as its callers do."""
        self.e.mu.mem_write(self.buffer, data[:0xC] + bytes(4) + data[0x10:])
        return self.e.call(CHECKSUM, self.buffer, len(data), limit=5_000_000)


def spot_at(case):
    """The corpse's 12 bytes, or None."""
    _, items, corpse, _, _ = case
    return None if corpse < 1 else len(b"".join(sections(case))) + len(item_list(items, PLAYER)) + 4


def model_life(rig, case, mutation=None):
    """The stats FUN_0056ac10 sets (unit, stat, value, param): a living merc's life to its maximum (0x56acbc..0x56acc7)."""
    expansion, _, _, merc, _ = case
    if not expansion or merc < 0 or rig.dead:
        return []
    return [(rig.units[MERC], MAX_LIFE if mutation == "merc-fills-maximum" else LIFE,
             MERC_MAXIMUM - 1 if mutation == "merc-life-not-maximum" else MERC_MAXIMUM, 0)]


def check(rig, case, mutation=None):
    """A line on what differs, or None."""
    data = rig.write(case)
    at = spot_at(case)
    spot = data[at:at + 12] if data and at is not None else bytes(12)
    if data and at is not None and spot[4:] != struct.pack("<II", 0x1111, 0x2222):
        return f"the corpse's spot {spot.hex()}"
    want, merc_end, golem_end = model(case, spot, mutation)
    if data != want:
        return f"{len(data)} bytes, the model {len(want)}"
    if not data:
        return None
    rig.place(data, case)
    expansion, _, corpse, merc, _ = case
    begin = merc_end - (2 + (len(item_list(merc, MERC)) if merc >= 0 else 0)) if expansion else merc_end
    items = sorted(place for place in rig.lengths if place < merc_end)
    got = rig.read_merc(begin, len(data), rig.units[MERC] if merc >= 0 else 0)
    if got != (0, merc_end, items):
        return f"the merc's reader {got}, the model {(0, merc_end, items)}"
    filled = model_life(rig, case, mutation)
    if rig.filled != filled:
        return f"the merc's life {rig.filled}, the model {filled}"
    items = sorted(place for place in rig.lengths if place >= merc_end)
    got = rig.read_golem(merc_end, len(data))
    if got != (0, golem_end, items):
        return f"the golem's reader {got}, the model {(0, golem_end, items)}"
    return None


def refusals(rig):
    """Other tags, no room, a classic game, a dead merc: the readers' other answers."""
    case = (1, 2, -1, 2, 1)
    data, merc_end, golem_end = model(case)
    begin = merc_end - 2 - len(item_list(2, MERC))
    rig.write(case)
    rig.place(data, case)
    wrong = []
    for name, got, want in (
            ("the golem's tag for the merc's", rig.read_merc(merc_end, golem_end, rig.units[MERC]), (0x16, merc_end, [])),
            ("the merc's tag for the golem's", rig.read_golem(begin, golem_end), (0x17, begin, [])),
            ("no room for the merc's tag", rig.read_merc(begin, begin + 1, rig.units[MERC]), (0, begin, [])),
            ("no room for the golem's tag", rig.read_golem(merc_end, merc_end + 1), (0, merc_end, []))):
        if got != want:
            wrong.append(f"{name}: {got}, not {want}")
    rig.dead = 1
    if (problem := check(rig, case)) is not None:
        wrong.append(f"a dead merc: {problem}")
    rig.dead = 0
    rig.write(case)
    rig.place(data, case)
    rig.e.w32(rig.game + 0x70, 0)
    for name, got, want in (("a classic game's merc", rig.read_merc(begin, golem_end, rig.units[MERC]), (0, begin, [])),
                            ("a classic game's golem", rig.read_golem(merc_end, golem_end), (0, merc_end, []))):
        if got != want:
            wrong.append(f"{name}: {got}, not {want}")
    return wrong


def cases(count, seed):
    """(expansion, items, corpse's or -1, merc's or -1, golem)."""
    out = [(0, 0, -1, -1, 0), (1, 0, -1, -1, 0), (1, 0, 0, 0, 0), (1, 1, 1, 1, 1), (0, 3, 4, -1, 0), (1, 5, -1, 4, 0),
           (1, 5, -1, -1, 1), (1, 7, 6, -1, 0), (0, 40, -1, -1, 0), (1, 300, 3, 2, 1)]
    for expansion, corpse, merc, golem in ((0, -1, -1, 0), (1, 11, 3, 1)):      # the last file that fits, the first that doesn't
        items = next(n for n in range(1, 600) if not model((expansion, n, corpse, merc, golem))[0])
        out += [(expansion, items - 1, corpse, merc, golem), (expansion, items, corpse, merc, golem)]
    rng = random.Random(seed)
    for _ in range(count):
        expansion = rng.randrange(2)
        out.append((expansion, rng.choice((0, 1, 2, rng.randrange(60), rng.randrange(260))), rng.choice((-1, 0, rng.randrange(12))),
                    rng.choice((-1, 0, rng.randrange(1, 5))) if expansion else -1, rng.randrange(2) if expansion else 0))
    return out


def fixture(rig, chosen):
    lines = ["// Stock game.exe 1.14d, FUN_00569ad0, FUN_0056ac10, FUN_0056ae50; tools/emu/d2s_whole_file.py inc.",
             "// expansion, items, the corpse's (-1 none), the merc's (-1 none), golem; size (0: game.exe ends the process), checksum, the merc section's end, the golem's"]
    for case in chosen:
        if (problem := check(rig, case)) is not None:
            raise SystemExit(f"{case}: {problem}")
        data = rig.write(case)
        size, total, merc_end, golem_end = len(data), 0, 0, 0
        if data:
            at = spot_at(case)
            total = rig.sum(data if at is None else data[:at] + bytes(12) + data[at + 12:])
            _, merc_end, golem_end = model(case)
        lines.append("{ " + ", ".join(map(str, case)) + f", {size}, {total:#010x}u, {merc_end}, {golem_end} }},")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", nargs="?", default="check", choices=("check", "inc"))
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--out")
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    rig = Rig()
    if options.mode == "inc":
        text = fixture(rig, cases(50, options.seed))
        if options.out:
            with open(options.out, "w", encoding="utf-8", newline="\n") as out:
                out.write(text)
        else:
            sys.stdout.write(text)
        return 0
    chosen = cases(options.count, options.seed)
    wrong = [f"{case}: {problem}" for case in chosen if (problem := check(rig, case)) is not None] + refusals(rig)
    for line in wrong[:10]:
        print(line)
    ended = sum(not model(case)[0] for case in chosen)
    print(f"{len(chosen)} files ({ended} past 0x2000 bytes: the process ends), {len(wrong)} differ")
    if options.mutation_check:
        for mutation in MUTATIONS:
            caught = any(check(rig, case, mutation) is not None for case in chosen[:40])
            print(f"mutation {mutation}: {'caught' if caught else 'NOT CAUGHT'}")
            if not caught:
                wrong.append(mutation)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
