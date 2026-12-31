# SPDX-License-Identifier: GPL-3.0-or-later
"""game.exe's vendor price (FUN_0062efb0: buy 0, sell 1, repair 3) as the oracle.

    uv run python price_oracle.py gen 100000 7 > cases.tsv
    uv run python price_oracle.py game cases.tsv > game.tsv
    ../../build/tests/test_game --price cases.tsv | grep -E '^[0-9]+ ' > d2d.tsv
    diff game.tsv d2d.tsv

FUN_0062efb0 and everything it calls run natively on the loaded 1.14d
tables. Hooked: the stat getters (FUN_00625480 total, FUN_006253b0 base,
FUN_00625e00 max durability, FUN_006261d0 one stat's layers, FUN_00625c30
the whole list, FUN_00625560 full less base) answer from the case: its
durability / quantity / defence and its magic stats (`mods`, which stand
for the full list less the base one; FUN_00628e70, staff mods FUN_0062edd0);
FUN_0065c310 (quest flags) answers 0. The item is a fake unit
{type 4, class, data +0x14, inventory +0x60 = 0 (no sockets)} with item data
{+0 quality, +0x18 flags (0x10 identified, 0x400000 ethereal), +0x28
unique / set row, +0x38 prefixes, +0x3e suffixes}. Affix ids: game.exe's
are combined-table ids (FUN_00633ee0); the case carries d2d's MagicPrefix /
MagicSuffix rows (d2d's prefix_cost index p is game.exe's record
prefixes + (p - 1) * 0x90: `map` and test_game --price-tables line them up).

A case is `id code quality p0 s0 p1 s1 p2 s2 uid identified ethereal dur
maxdur qty ac npc diff mods [sockets]`, mods `stat:param:value,...` or `-`
(values as the save keeps them: game.exe's are << ItemStatCost ValShift),
sockets the codes of the items in it (inventory +0x60, walked by
FUN_006292f0; `gen` puts jewels, whose own stats are the mods'); `game` prints `id buy sell repair`.

`emit` prints tests/game/price_wrap_cases.inc (replayed by test_price_wrap): sampled cases
and ones whose 32-bit products wrap. `--mutation-check` patches the pricing and requires a
different answer.
"""
# gaps-runs: 0x62efb0 0x628e70 0x62edd0 0x628d30 0x6292f0 0x62c060 0x629a90 0x629bb0 0x629570 0x633ed0 0x6335f0
import random
import struct
import sys

import skill_tips

STAT_QTY, STAT_DUR, STAT_MAXDUR, STAT_AC, STAT_CLVL, STAT_REDUCED = 0x46, 0x48, 0x49, 0x1f, 0xc, 0x57
VENDORS = ["Akara", "Gheed", "Charsi", "Fara", "Lysander", "Drognan", "Elzix", "Hratli", "Alkor", "Ormus",
           "Asheara", "Halbu", "Jamella", "Malah", "Larzuk", "Drehya", "Nihlathak"]


def txt(e, name):
    raw = e.mpq_file(f"data\\global\\excel\\{name}.txt").decode("latin1").split("\r\n")
    head = raw[0].split("\t")
    return [dict(zip(head, line.split("\t"))) for line in raw[1:] if line]


class Oracle:
    def __init__(self):
        self.e = e = skill_tips.boot()
        self.items = []
        for c in range(e.r32(0x96ca58)):
            rec = e.call(0x6335f0, c)
            code = e.read(rec + 0x80, 4).decode("latin1").strip("\0 ")
            self.items.append((code, rec))
        self.cls = {}
        for c, (code, _) in enumerate(self.items): self.cls.setdefault(code, c)
        mon = txt(e, "monstats")
        self.hc = {}
        for row in mon:
            if row.get("Id") and row.get("hcIdx", "").lstrip("-").isdigit(): self.hc[row["Id"].lower()] = int(row["hcIdx"])
        self.npc_ids = [r["npc"] for r in txt(e, "npc") if r.get("npc")]
        aff = e.call(0x633ed0)
        rows, self.suffixes, self.prefixes = e.r32(aff + 4), e.r32(aff + 8), e.r32(aff + 12)   # {count, rows, suffixes, prefixes, automagic}
        self.pre0 = (self.prefixes - rows) // 0x90       # combined id of MagicPrefix row r: pre0 + r + 1
        self.suf0 = (self.suffixes - rows) // 0x90
        self.npre = (e.r32(aff + 16) - self.prefixes) // 0x90
        self.nsuf = (self.prefixes - self.suffixes) // 0x90
        self.nuniq = e.r32(e.r32(0x744304) + 0xc28)
        self.nset = e.r32(e.r32(0x744304) + 0xc1c)
        self.player, self.item, self.data = e.alloc(0x100), e.alloc(0x100), e.alloc(0x100)
        e.w32(self.item, 4)
        e.w32(self.item + 0x14, self.data)
        self.quests = e.alloc(0x100)
        self.inventory = e.alloc(0x20)
        e.w32(self.inventory, 0x1020304)
        self.fillers = [(e.alloc(0x100), e.alloc(0x100)) for _ in range(6)]
        for unit, data in self.fillers:
            e.w32(unit, 4)
            e.w32(unit + 0x14, data)
        self.pstats, self.istats = {}, {}
        self.mods = {}                                     # (stat, layer) -> value, game.exe's scale
        isc = e.r32(0x744304)
        self.isc, self.nstats, self.nskills = e.r32(isc + 0xbcc), e.r32(isc + 0xbd4), e.r32(isc + 0xba0)

        def stat_list(e, only=None):
            out = [(layer, stat, value) for (stat, layer), value in sorted(self.mods.items()) if only is None or stat == only]
            buf, room = (e.arg(1), e.arg(2)) if only is None else (e.arg(2), e.arg(3))
            out = out[:room]
            for i, (layer, stat, value) in enumerate(out):
                e.mu.mem_write(buf + 8 * i, struct.pack("<HHi", layer, stat, value))
            return len(out)

        def stats(u):
            return self.pstats if u == self.player else self.istats if u == self.item else {}
        def total(e):   # an item's total takes its magic stats too: item_extra_stack (0xfe), replenish (0xfc / 0xfd)
            unit, stat, layer = e.arg(0), e.arg(1), e.arg(2)
            magic = self.mods.get((stat, layer), 0) if unit == self.item else 0
            return (stats(unit).get(stat, 0) + magic) & 0xFFFFFFFF
        e.hook(0x625480, total, 3)
        e.hook(0x6253b0, lambda e: stats(e.arg(0)).get(e.arg(1), 0) & 0xFFFFFFFF, 3)
        e.hook(0x625e00, lambda e: stats(e.arg(0)).get(STAT_MAXDUR, 0), 1)
        e.hook(0x6261d0, lambda e: stat_list(e, e.arg(1)) if e.arg(0) == self.item else 0, 4)
        e.hook(0x625c30, lambda e: stat_list(e) if e.arg(0) == self.item else 0, 3)
        e.hook(0x625560, lambda e: self.mods.get((e.arg(1), e.arg(2)), 0) & 0xFFFFFFFF if e.arg(0) == self.item else 0, 3)
        e.hook(0x65c310, lambda e: 0, 3)

    def price(self, case, mode):
        e = self.e
        (_, code, quality, p0, s0, p1, s1, p2, s2, uid, ident, eth, dur, maxdur, qty, ac, npc, diff, mods, sockets) = case
        mem = bytearray(0x100)
        struct.pack_into("<I", mem, 0, quality)
        struct.pack_into("<I", mem, 0x18, (0x10 if ident else 0) | (0x400000 if eth else 0))
        struct.pack_into("<i", mem, 0x28, uid)
        for i, (p, s) in enumerate(((p0, s0), (p1, s1), (p2, s2))):
            struct.pack_into("<H", mem, 0x38 + 2 * i, self.pre0 + p if p else 0)
            struct.pack_into("<H", mem, 0x3e + 2 * i, self.suf0 + s if s else 0)
        e.mu.mem_write(self.data, bytes(mem))
        e.w32(self.item + 4, self.cls[code])
        e.w32(self.item + 0x60, self.inventory if sockets else 0)
        e.w32(self.inventory + 0xc, self.fillers[0][0] if sockets else 0)
        for i, filler in enumerate(sockets):
            unit, data = self.fillers[i]
            e.w32(unit + 4, self.cls[filler])
            e.w32(data + 0x64, self.fillers[i + 1][0] if i + 1 < len(sockets) else 0)
        self.istats = {STAT_DUR: dur, STAT_MAXDUR: maxdur, STAT_QTY: qty, STAT_AC: ac}
        self.pstats = {STAT_CLVL: 1, STAT_REDUCED: 0}
        self.mods = {}
        for stat, layer, value in mods:
            shift = e.read(self.isc + stat * 0x144 + 0x18, 1)[0]
            self.mods[(stat, layer)] = self.mods.get((stat, layer), 0) + (value << shift)
        r = e.call(0x62efb0, diff, self.quests, self.hc[npc.lower()], mode, ecx=self.player, edx=self.item)
        return r - (1 << 32) if r & 0x80000000 else r   # signed

    def gen(self, n, seed):
        rnd = random.Random(seed)
        # Stats with a cost (Multiply / Add) or a skill encoding, each with param 0 unless encoded.
        self.priced = [s for s in range(self.nstats) if s not in (STAT_QTY, STAT_DUR, STAT_MAXDUR, STAT_AC, 75)   # 73 / 75 would change d2d's max durability
                       and (self.e.s32(self.isc + s * 0x144 + 0x10) or self.e.s32(self.isc + s * 0x144 + 0x14) or self.e.read(self.isc + s * 0x144 + 0x30, 1)[0])]
        probe = self.e.alloc(0x20)
        self.e.w32(probe, 4)
        def body(code):                                   # ItemTypes 0x28 (body parts): the price reads the monster row in +0x28
            self.e.w32(probe + 4, self.cls[code])
            return self.e.call(0x629bb0, probe, 0x28)
        pool = [(code, rec) for code, rec in self.items if code in self.cls and not body(code)]
        pool = [(code, rec) for code, rec in pool if self.e.s32(rec + 0xe0) > 0 and code in self.cls and code not in ("tbk", "ibk")]   # a tome's book row is its suffix word (PR #127)
        out = []
        # Jewels in the sockets, from their own generator so the rest of a case doesn't change. A gem's
        # or rune's stats would have to come back from the hooked stat getters too (not modelled).
        socket_rnd = random.Random(seed + 1)
        for i in range(n):
            code, rec = rnd.choice(pool)
            c = self.cls[code]
            e = self.e
            quality = rnd.choice([1, 2, 2, 3, 4, 4, 5, 6, 7, 8])
            aff = [0] * 6
            uid = -1
            if quality == 4:
                aff[0], aff[1] = rnd.randrange(self.npre) * rnd.randrange(2), rnd.randrange(self.nsuf) * rnd.randrange(2)
            elif quality in (6, 8):
                aff = [rnd.randrange(self.npre if k % 2 == 0 else self.nsuf) * rnd.randrange(2) for k in range(6)]
            elif quality == 5: uid = rnd.randrange(self.nset)
            elif quality == 7: uid = rnd.randrange(self.nuniq)
            stack = e.read(rec + 0x132, 1)[0]
            maxstack = e.call(0x629570, c) if stack else 0
            qty = rnd.randint(1, max(maxstack, 1)) if stack else 0
            basedur = e.read(rec + 0x112, 1)[0] if not e.read(rec + 0x113, 1)[0] else 0
            maxdur = basedur if rnd.random() < 0.7 else rnd.randint(0, 255)
            dur = rnd.randint(0, maxdur) if rnd.random() < 0.8 else maxdur
            lo, hi = e.s32(rec + 0xcc), e.s32(rec + 0xd0)
            ac = rnd.randint(min(lo, hi), max(lo, hi)) if hi > 0 else 0
            npc = rnd.choice(VENDORS).lower()   # npc.txt keys (d2d looks them up as written)
            mods = []
            for _ in range(rnd.choice([0, 0, 1, 2, 3, 5])):
                stat = rnd.choice(self.priced)
                enc = e.read(self.isc + stat * 0x144 + 0x30, 1)[0]
                skill = rnd.randrange(1, self.nskills)
                if enc == 1: mods.append((stat, skill, rnd.randint(1, 20)))
                elif enc in (2, 3):
                    param, value = skill << 6 | rnd.randint(1, 40), rnd.randint(1, 100)
                    if stat == 204: value = value // 3 | (value + value % 7) << 8   # charges left | most
                    mods.append((stat, param, value))
                else: mods.append((stat, 0, rnd.randint(-20, 300) if rnd.random() < 0.1 else rnd.randint(1, 300)))
            if rnd.random() < 0.2: mods.append((107, rnd.randrange(1, self.nskills), rnd.randint(1, 3)))
            mod_text = ",".join(f"{s}:{p}:{v}" for s, p, v in mods) or "-"
            out.append(f"{i} {code} {quality} {' '.join(map(str, aff))} {uid} {rnd.randrange(2) if rnd.random() < 0.3 else 1} "
                       f"{int(rnd.random() < 0.15)} {dur} {maxdur} {qty} {ac} {npc} {rnd.randrange(3)} {mod_text}")
            if socket_rnd.random() < 0.15:
                out[-1] += " " + ",".join(["jew"] * socket_rnd.randint(1, 3))
        return out


def parse(line):
    f = line.split()
    mods = [tuple(int(x) for x in m.split(":")) for m in f[18].split(",")] if len(f) > 18 and f[18] != "-" else []
    sockets = f[19].split(",") if len(f) > 19 else []
    return [f[0], f[1]] + [int(x) for x in f[2:16]] + [f[16], int(f[17]), mods, sockets]


def answers(oracle, lines):
    """FUN_0062efb0 buy, sell and repair for each case line."""
    out = []
    for line in lines:
        case = parse(line)
        out.append((case[0],) + tuple(oracle.price(case, mode) for mode in (0, 1, 3)))
    return out


# Cases of `gen 20000 11` whose repair product passes 2^31.
WRAPPING = (307, 2873, 10216, 10785, 11178)


def emit():
    """Print the C++ case table the test replays."""
    oracle = Oracle()
    lines = oracle.gen(20000, 11)
    picked = lines[:1500] + [lines[i] for i in WRAPPING]
    print("// Generated by tools/emu/price_oracle.py emit (stock game.exe 1.14d). Do not edit.")
    print("// A price_oracle.py case and FUN_0062efb0's buy, sell and repair prices for it.")
    print("struct PriceCase { const char* line; int buy, sell, repair; };")
    print("inline constexpr PriceCase kPriceCases[] = {")
    for line, (_, buy, sell, repair) in zip(picked, answers(oracle, picked)):
        print(f"    {{ \"{line}\", {buy}, {sell}, {repair} }},")
    print("};")


# name, address, expected bytes, patched bytes.
MUTANTS = (
    ("a filler adds its whole cost", 0x629343, b"\xd1\xf8", b"\x90\x90"),
    ("a class item sells whole", 0x62c097, b"\x80\x78\x21\x07", b"\x80\x78\x21\x00"),
    ("a charge's level counts by /3", 0x628dea, b"\x8d\x54\x47\x02", b"\x8d\x54\x87\x02"),
    ("staff mods are worth 2 x level", 0x62eea8, b"\x8d\x4c\x00\xff", b"\x8d\x4c\x00\x00"),
)


def mutation_check():
    """Patch game.exe one way at a time and require a different answer."""
    oracle = Oracle()
    lines = oracle.gen(1500, 11)
    base = answers(oracle, lines)
    for name, address, old, new in MUTANTS:
        if oracle.e.read(address, len(old)) != old: raise SystemExit(f"{name}: unexpected bytes at {address:x}")
        oracle.e.mu.mem_write(address, new)
        oracle.e.mu.ctl_remove_cache(address - 16, address + 16)
        caught = answers(oracle, lines) != base
        oracle.e.mu.mem_write(address, old)
        oracle.e.mu.ctl_remove_cache(address - 16, address + 16)
        if not caught: raise SystemExit(f"mutant survived: {name}")
        print(f"caught: {name}")


def main():
    if "--mutation-check" in sys.argv: return mutation_check()
    if sys.argv[1] == "emit": return emit()
    if sys.argv[1] == "gen":
        print("\n".join(Oracle().gen(int(sys.argv[2]), int(sys.argv[3]))))
    elif sys.argv[1] == "game":
        o = Oracle()
        for line in open(sys.argv[2]):
            if not line.strip(): continue
            case = parse(line)
            print(case[0], o.price(case, 0), o.price(case, 1), o.price(case, 3))
    elif sys.argv[1] == "map":
        o = Oracle()
        e = o.e
        pre = [f"{e.s32(o.prefixes + r * 0x90 + 0x88)},{e.s32(o.prefixes + r * 0x90 + 0x8c)}" for r in range(o.npre - 1)]
        suf = [f"{e.s32(o.suffixes + r * 0x90 + 0x88)},{e.s32(o.suffixes + r * 0x90 + 0x8c)}" for r in range(o.nsuf - 1)]
        print(" ".join(pre)); print(" ".join(suf))
        print("pre0", o.pre0, "suf0", o.suf0, "npre", o.npre, "nsuf", o.nsuf, "vendors", [v for v in VENDORS if v.lower() not in o.hc], o.npc_ids)


if __name__ == "__main__":
    main()
