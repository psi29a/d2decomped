# SPDX-License-Identifier: GPL-3.0-or-later
"""game.exe's item gates as the oracle, over every item of the loaded 1.14d tables:

- FUN_00629a90: is the item of ItemTypes row T (its type or type2)? every item x every row;
- FUN_0062bc20: the most sockets, at item levels on each side of 25 / 40;
- FUN_0062bcb0: the sockets set for an asked count, per quality and asked count;
- FUN_0062c770 (Larzuk takes it) and FUN_0062c6a0 (Anya names it), over the item flags;
- FUN_00628a40: do two items share a belt column (every pair of Beltable items)?
- FUN_0062ba80: is it throwable (its ItemTypes Throwable)?

    uv run python item_gates.py [--emit] [--mutation-check]

`--emit` prints tests/game/item_gates_cases.inc (replayed against d2d by test_item_gates).
`--mutation-check` patches each function and requires a different answer.
The item is a fake unit (type 4, class +4, data +0x14: quality +0, flags +0x18, item level
+0x2c; inventory +0x60). Hooked: the stat getter FUN_00625480 (stat 0xc2 / 194, the item's
numsockets, from the case), the stat setter FUN_00627260 (recorded), and the inventory
walk FUN_0063b2c0 / FUN_0063dfd0 (a case's one socketed item). Everything else runs
game.exe's own code on its own tables.
"""
# gaps-runs: 0x629a90 0x62bc20 0x62bcb0 0x62c770 0x62c6a0 0x628a40 0x62ba80
import sys

import skill_tips

ILVLS = (1, 25, 26, 40, 41, 99)
ASKED = (0, 1, 2, 3, 4, 5, 6, 9)
QUALITIES = (2, 3, 4, 5, 6, 7, 8, 9)
# Flag / state scenarios: (item flags, holds an item, numsockets stat).
LARZUK = ((0, 0, 0), (0x1000, 0, 0), (0x100, 0, 0), (0x800, 0, 0), (0, 1, 0), (0, 0, 1), (0x4400010, 0, 0))
ANYA = ((0, 0, 0), (0x1000, 0, 0), (0x100, 0, 0), (0x1000000, 0, 0), (0x4400810, 1, 1))


class Game:
    """game.exe booted, with one fake item unit to ask about."""
    def __init__(self):
        """Boot game.exe with its data tables and build the fake units."""
        self.e = e = skill_tips.boot()
        tables = e.r32(0x744304)
        ntypes, rows = e.r32(tables + 0xbfc), e.r32(tables + 0xbf8)
        self.types = [e.read(rows + t * 0xe4, 4).split(b"\0")[0].decode("latin1").strip() for t in range(ntypes)]
        self.items = []
        for c in range(e.r32(0x96ca58)):
            record = e.call(0x6335f0, c)
            code = e.read(record + 0x80, 4).decode("latin1").strip("\0 ")
            self.items.append((c, code, record))
        self.unit, self.other = e.alloc(0x100), e.alloc(0x100)
        self.data, self.other_data = e.alloc(0x100), e.alloc(0x100)
        for unit, data in ((self.unit, self.data), (self.other, self.other_data)):
            e.w32(unit, 4)
            e.w32(unit + 0x14, data)
        self.sockets, self.numsockets, self.set = 0, 0, None
        e.hook(0x625480, lambda e: (self.sockets if e.arg(1) == 0xc2 else 0) or (self.numsockets if e.arg(1) == 0xc2 else 0), 3)
        e.hook(0x627260, self.set_stat, 4)
        e.hook(0x63b2c0, lambda e: e.arg(0), 1)
        e.hook(0x63dfd0, lambda e: e.arg(0), 1)

    def set_stat(self, e):
        """FUN_00627260: record the sockets (stat 0xc2) set."""
        if e.arg(1) == 0xc2: self.set = e.arg(2)
        return 1

    def item(self, c, quality=2, flags=0x10, ilvl=50, holds=0, numsockets=0):
        """The fake item unit as one case has it."""
        e = self.e
        e.w32(self.unit + 4, c)
        e.w32(self.unit + 0x60, holds)
        e.mu.mem_write(self.data, bytes(0x100))
        e.w32(self.data, quality)
        e.w32(self.data + 0x18, flags)
        e.w32(self.data + 0x2c, ilvl)
        self.sockets, self.numsockets, self.set = 0, numsockets, None
        return self.unit

    def types_of(self, c):
        """The ItemTypes codes FUN_00629a90 says item class c is."""
        return [self.types[t] for t in range(len(self.types)) if self.types[t] and self.e.call(0x629a90, c, t)]

    def most(self, c, ilvl):
        """FUN_0062bc20 at one item level."""
        return self.e.call(0x62bc20, self.item(c, ilvl=ilvl)) & 0xff

    def socketed(self, c, quality, asked, ilvl=99):
        """FUN_0062bcb0: the sockets set for an asked count, -1 none."""
        self.e.call(0x62bcb0, self.item(c, quality=quality, ilvl=ilvl), asked)
        return -1 if self.set is None else self.set

    def larzuk(self, c):
        """FUN_0062c770 over the LARZUK scenarios, one bit each."""
        return sum(int(self.e.call(0x62c770, self.item(c, flags=f, holds=h, numsockets=n)) & 0xff != 0) << i
                   for i, (f, h, n) in enumerate(LARZUK))

    def anya(self, c):
        """FUN_0062c6a0 over the ANYA scenarios, one bit each."""
        return sum(int(self.e.call(0x62c6a0, self.item(c, flags=f, holds=h, numsockets=n)) & 0xff != 0) << i
                   for i, (f, h, n) in enumerate(ANYA))

    def same_column(self, a, b):
        """FUN_00628a40 for two item classes."""
        e = self.e
        e.w32(self.unit + 4, a)
        e.w32(self.other + 4, b)
        return e.call(0x628a40, self.unit, self.other) != 0

    def beltable(self):
        """Items FUN_0062bad0 lets into the belt."""
        return [c for c, _, _ in self.items if self.e.call(0x62bad0, self.item(c)) & 0xff]

    def answers(self, every=1):
        """One line per item, then the belt pairs; `every` samples the items (mutation check)."""
        lines = []
        for c, code, record in self.items[::every]:
            most = ",".join(str(self.most(c, ilvl)) for ilvl in ILVLS)
            clamp = ",".join("".join(f"{self.socketed(c, q, a):+d}" for a in ASKED) for q in QUALITIES)
            compact = self.e.read(record + 0x143, 1)[0]
            throwable = int(self.e.call(0x62ba80, self.item(c)) & 0xff != 0)
            lines.append((code, " ".join(self.types_of(c)), most, clamp, self.larzuk(c), self.anya(c), compact, throwable))
        belt = self.beltable()
        codes = {c: code for c, code, _ in self.items}
        pairs = [(codes[a], codes[b]) for a in belt for b in belt if self.same_column(a, b)]
        return lines, pairs, [codes[c] for c in belt]


def emit(game):
    """Print the C++ case table the test replays."""
    lines, pairs, belt = game.answers()
    out = ["// Generated by tools/emu/item_gates.py --emit (stock game.exe 1.14d). Do not edit.",
           f"inline constexpr const char* kTypeCodes = \"{' '.join(t for t in game.types if t)}\";",
           "// code, types it is (FUN_00629a90), most sockets per ilvl 1,25,26,40,41,99, sockets set per quality 2..9",
           "// and asked count 0,1,2,3,4,5,6,9 (-1 none), Larzuk and Anya scenario masks, compact-save byte, throwable (FUN_0062ba80).",
           "struct GateRow { const char *code, *types, *most, *clamp; int larzuk, anya, compact, throwable; };",
           "inline constexpr GateRow kGates[] = {"]
    out += [f"    {{ \"{c}\", \"{t}\", \"{m}\", \"{k}\", {larzuk}, {anya}, {compact}, {throwable} }}," for c, t, m, k, larzuk, anya, compact, throwable in lines]
    out += ["};", f"inline constexpr const char* kBeltable = \"{' '.join(belt)}\";",
            "// Beltable pairs that share a column (FUN_00628a40).",
            f"inline constexpr const char* kSameColumn = \"{' '.join(a + '>' + b for a, b in pairs)}\";"]
    print("\n".join(out))


# address, expected bytes, patched bytes: what each mutant changes in game.exe.
MUTANTS = (
    ("629a90 ignores type2", 0x629b23, b"\x85\xc0", b"\x31\xc0"),
    ("62bc20 ilvl 25 threshold", 0x62bc83, b"\x19", b"\x18"),
    ("62bcb0 rare cap 2 -> 3", 0x62bd5a, b"\x02", b"\x03"),
    ("62c770 takes broken items", 0x62c7f8, b"\x00\x01", b"\x00\x00"),
    ("62c6a0 names personalized items", 0x62c73a, b"\x00\x00\x00\x01", b"\x00\x00\x00\x00"),
    ("62ba80 reads another column", 0x62baba, b"\x10", b"\x19"),
    ("628a40 hp5 leaves its group", 0x744696, b"5", b"9"),
)


def mutation_check():
    """Patch game.exe one way at a time and require a different answer."""
    game = Game()
    base = game.answers()
    for name, address, old, new in MUTANTS:
        if game.e.read(address, len(old)) != old: raise SystemExit(f"{name}: unexpected bytes at {address:x}")
        game.e.mu.mem_write(address, new)
        game.e.mu.ctl_remove_cache(address - 16, address + 16)
        caught = game.answers() != base
        game.e.mu.mem_write(address, old)
        game.e.mu.ctl_remove_cache(address - 16, address + 16)
        if not caught: raise SystemExit(f"mutant survived: {name}")
        print(f"caught: {name}")


def main():
    """Run the cases, or --emit / --mutation-check."""
    if "--mutation-check" in sys.argv: return mutation_check()
    game = Game()
    if "--emit" in sys.argv: return emit(game)
    lines, pairs, belt = game.answers()
    print(f"ok: {len(lines)} items, {len(game.types)} item types, {len(belt)} beltable, {len(pairs)} shared pairs")


if __name__ == "__main__":
    main()
