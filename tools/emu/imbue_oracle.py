#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Charsi's imbue, game.exe's FUN_00579d60 from its first instruction (kind 0, NPC class 0x9a), as the oracle.

    imbue_oracle.py game FIRST-LAST [codes]      game.exe's lines, one per (seed, code, clvl, eth) job
    imbue_oracle.py jobs FIRST-LAST [codes]      the job lines (seed code clvl eth, tab separated) `drop-dump imbue` reads
    imbue_oracle.py diff FIRST-LAST [codes]      both sides, line for line, mismatches listed

What runs for real (the game's own code, from the handler's first instruction): the NPC and class checks, the
eligibility test (FUN_0062c590), the record copy of the old item (FUN_00558270), the ethereal test (FUN_0062a8d0), the
level (FUN_00558200), then FUN_00558d90 and FUN_00557ab0 with the quality step (rare affixes, ethereal, sockets).
Hooked (world, not item content): the unit lookups (FUN_00552f60, FUN_00578610), the quest bit (FUN_00543520,
FUN_0065c310), the cursor and inventory (FUN_0055eea0, FUN_00560200, FUN_005761c0, FUN_0055fe00), the quest state
write (FUN_00591790) and the reply packet (FUN_0053d8d0, whose status byte is read back: 6 done, 7 refused), and the
unit maker FUN_00555230 (a fresh item whose unit and own seeds come off the game seed as the real one draws them,
the same hook the cube oracle uses). The player's level is stat 0xc through the item stat store (FUN_006253b0).

Run from tools/emu with the emulator environment (D2_MPQ_DIR, D2_PATCH_INSTALLER, D2_BUILD pointing at a build that has drop-dump)."""
import os
import re
import sys

from unicorn.x86_const import UC_X86_REG_EDX

import drops

# Bases an imbue takes (Items bitfield1 bit 0) across weapon, armor and misc groups, picked up front by `codes`.
DEFAULT_CODES = ("hax", "lsd", "cap", "buc", "lrg", "rin", "amu", "jav", "bkf", "xap", "7wb", "mbt", "spk", "8lx", "ci0", "gsd")


# The imbuable bases whose staff mods the game rolls (FUN_0062bbd0 answers a class 0..6; `imbue_oracle.py classcodes x`, V run).
CLASS_CODES = "wnd,ywn,bwn,gwn,scp,gsc,wsp,sst,lst,cst,bst,wst,9wn,9yw,9bw,9gw,9sc,9qs,9ws,8ss,8ls,8cs,8bs,8ws,9cs,9lw,9tw,9qr,7ar,7wb,7xf,7cs,7lw,7tw,7qr,7wn,7yw,7bw,7gw,7sc,7qs,7ws,6ss,6ls,6cs,6bs,6ws,ob1,ob2,ob3,ob4,ob5,ob6,ob7,ob8,ob9,oba,obb,obc,obd,obe,obf,dr1,dr2,dr3,dr4,dr5,ba1,ba2,ba3,ba4,ba5,ne1,ne2,ne3,ne4,ne5,dr6,dr7,dr8,dr9,dra,ba6,ba7,ba8,ba9,baa,ne6,ne7,ne8,ne9,nea,drb,drc,drd,dre,drf,bab,bac,bad,bae,baf,neb,neg,ned,nee,nef".split(",")


class Imbue:
    def __init__(self):
        self.o = o = drops.Oracle(items=True)
        self.cube = c = drops.Cube(o)                  # its hooks: the unit maker, the inventory stubs, the player's level stat
        e = o.e
        self.npc, self.npcdata = e.alloc(0x200), e.alloc(0x200)
        e.w32(self.npc, 1)                             # a monster unit
        e.w32(self.npc + 4, 0x9a)                      # Charsi
        e.w32(self.npc + 0x14, self.npcdata)
        e.w32(self.npcdata + 0x30, 1)
        self.old, self.olddata, self.oldpath = e.alloc(0x200), e.alloc(0x200), e.alloc(0x40)
        self.status = None
        self.client = e.alloc(0x40)
        reg = lambda r: e.mu.reg_read(r)

        def lookup(e):                                 # FUN_00552f60(ecx game, edx type; id): the NPC (1) or the cursor item (4)
            t = reg(UC_X86_REG_EDX)
            return self.npc if t == 1 else self.old if t == 4 else 0
        hooks = ((0x552f60, lookup, 1), (0x578610, lambda e: self.old, 1), (0x572da0, lambda e: 0, 0),
                 (0x543520, lambda e: 0xDEAD0000, 2), (0x65c310, lambda e: 1, 1), (0x55eea0, lambda e: 1, 1),
                 (0x5761c0, lambda e: 0, 1), (0x55fe00, lambda e: 0, 1), (0x591790, lambda e: 0, 0),
                 (0x563c00, lambda e: self.refuse(), 1))
        for addr, fn, n in hooks: e.hook(addr, fn, n)

        def send(e):                                   # FUN_0053d8d0(ecx client, edx message): {0x58, npc id, status}
            self.status = e.read(reg(UC_X86_REG_EDX) + 5, 1)[0]
            return 0
        e.hook(0x53d8d0, send, 0)

    def refuse(self):
        from unicorn.x86_const import UC_X86_REG_ESP
        self.status = "refused-%x" % self.o.e.r32(self.o.e.mu.reg_read(UC_X86_REG_ESP))   # the return address: which test said no
        return 0

    def make_old(self, code, ilvl, eth, seed):
        """The old item: a normal item made by game.exe's own item maker off game seed {seed, 666} (as a drop's)."""
        o, e = self.o, self.o.e
        item, data, args, gs = self.old, self.olddata, o.args, o.seed
        for a, n in ((item, 0x200), (data, 0x200), (args, 0x100)): e.mu.mem_write(a, b"\0" * n)
        e.w32(item, 4); e.w32(item + 4, o.codes.index(code)); e.w32(item + 0x14, data)
        e.w32(item + 0xc, 0x1234)
        e.w32(item + 0xc8, 0x2000000)                  # the expansion game's unit flag FUN_00555230 sets (the throwable test reads it)
        e.w32(item + 0x2c, self.oldpath)               # the unit's path (x at +0xc, y at +0x10), read by the record copy
        e.w32(gs, seed); e.w32(gs + 4, 666)
        e.call(0x552df0, ecx=item, edx=gs)
        e.call(0x552e90, ecx=item, edx=gs)
        e.call(0x62a6c0, item, 101)
        e.call(0x628220, item, ilvl)
        e.w32(args + 0xc, ilvl); e.w32(args + 0x30, 2); e.w32(args + 0x80, 8 | (4 if eth else 2)); e.w32(args + 0xfc, item)
        o.stats, o.mods, o.sets = {}, {}, {}
        e.mu.mem_write(o.game + 0x6d, bytes([0]))
        e.call(0x557ab0, args, 1, ecx=o.game, edx=args + 0xfc)
        if eth: e.w32(data + 0x18, e.r32(data + 0x18) | 0x400000)
        e.w32(data + 0x18, e.r32(data + 0x18) | 0x10)   # identified (the panel only takes an identified item)
        return dict(o.stats)

    def run(self, seed, code, clvl, eth):
        o, c, e = self.o, self.cube, self.o.e
        old_stats = self.make_old(code, 1 + seed % 40, eth, (seed * 0x85EBCA6B + 7) & 0xFFFFFFFF)
        o.stats = dict(old_stats); o.stats[0xc] = clvl
        o.mods, o.sets = {}, {}
        c.clvl, c.made = clvl, []
        e.w32(o.game + 0xd0, seed); e.w32(o.game + 0xd4, 666)
        e.mu.mem_write(o.game + 0x6d, bytes([0]))
        e.mu.mem_write(o.game + 0x1b24, b"\0" * 0x100)
        e.mu.mem_write(c.player, b"\0" * 0x200)
        e.w32(c.player + 0xc, 0x77)
        self.status = None
        head = f"{seed:08x} {code} c{clvl} e{eth}:"
        # FUN_00579d60(ecx game, edx player; kind 0, npc id, item id): the C->S 0x38 handler
        e.call(0x579d60, 0, 0x55, 0x1234, ecx=o.game, edx=c.player)
        if self.status != 6 or not c.made: return f"{head} refused"      # self.status says which test of the handler said no (a return address)
        made = c.made[-1]
        data, st = e.r32(made + 0x14), o.stats
        props = ",".join(f"{s}:{p}={((v & 0xffffffff ^ 0x80000000) - 0x80000000) >> o.shift.get(s, 0)}"
                         for (s, p), v in sorted(o.mods.items()) if v)
        w = [e.r16(data + off) for off in (0x32, 0x34, 0x36, 0x38, 0x3a, 0x3c, 0x3e, 0x40, 0x42)]
        return (f"{head} {o.codes[e.r32(made + 4)]} q{e.r32(data)} i{e.call(0x6281e0, made)} rare {w[0]}/{w[1]}"
                f" auto {max(w[2] - o.auto0, 0)} pre {w[3]},{w[4]},{w[5]} suf {w[6]},{w[7]},{w[8]}"
                f" eth {int(bool(e.r32(data + 0x18) & 0x400000))} sock {st.get(0xc2, 0)} def {st.get(0x1f, 0)}"
                f" dur {st.get(0x48, 0)}/{st.get(0x49, 0)} [{props}] -> {e.r32(made + 0x20):08x} {e.r32(made + 0x28):08x}"
                f" {e.r32(o.game + 0xd0):08x}")


    def eligible(self, code, quality, expansion):
        """FUN_0062c590 on a fresh item of `code` and `quality`: the imbue's eligibility test, whole."""
        o, e = self.o, self.o.e
        item, data = self.old, self.olddata
        for a in (item, data): e.mu.mem_write(a, b"\0" * 0x200)
        e.w32(item, 4); e.w32(item + 4, o.codes.index(code)); e.w32(item + 0x14, data)
        e.w32(item + 0xc8, 0x2000000 if expansion else 0)
        e.w32(item + 0x2c, self.oldpath)
        e.w32(data, quality)
        o.stats, o.mods, o.sets = {}, {}, {}
        return e.call(0x62c590, item) & 0xFF


    def class_codes(self):
        """The bases the game gives a class' staff mods (FUN_005c1260 reads FUN_0062bbd0: a class 0..6), imbuable ones only."""
        o, e = self.o, self.o.e
        item, data = self.old, self.olddata
        out = []
        for code in o.codes:
            if not code or code not in o.gear: continue
            for a in (item, data): e.mu.mem_write(a, b"\0" * 0x200)
            e.w32(item, 4); e.w32(item + 4, o.codes.index(code)); e.w32(item + 0x14, data)
            e.w32(item + 0xc8, 0x2000000); e.w32(item + 0x2c, self.oldpath)
            e.w32(data, 2)
            if e.call(0x62bbd0, item) <= 6 and e.call(0x62c590, item) & 0xFF: out.append(code)
        return out


def run_ours(stdin, mode="imbue"):
    """drop-dump's lines (drops.run_ours runs the build under D2_BUILD: rebuild to compare another tree)."""
    return drops.run_ours([mode], stdin)


def strip_staff(line):
    """A line without its item_singleskill (107) mods: what is left must be equal when only the staff mods differ."""
    return re.sub(r",?107:\d+=-?\d+", "", line)


def jobs(codes, first, last):
    for s in range(first, last + 1):
        yield ((s * 0x9E3779B1) & 0xFFFFFFFF, codes[s % len(codes)], 1 + (s * 7) % 99 if s % 3 else 1 + s % 8, (s // len(codes)) % 2)


def main():
    a = sys.argv[1:]
    if len(a) < 2: sys.exit(__doc__)
    if a[0] == "elig":                                 # every base x quality 1..9 x classic / expansion: game vs drop-dump imbuable
        im = Imbue()
        todo = [(c, q, x) for c in im.o.codes if c for q in range(1, 10) for x in (1, 0)]
        ours = run_ours("".join(f"{c}\t{q}\t{x}\n" for c, q, x in todo), "imbuable")
        bad = [(t, g, o) for t, o in zip(todo, ours) for g in [f"{t[0]} q{t[1]} x{t[2]}: {im.eligible(*t)}"] if g != o]
        for t, g, o in bad[:40]: print("game:", g, " ours:", o)
        by = {}
        for t, g, o in bad: by.setdefault((t[0], t[2], g[-1]), []).append(t[1])
        print(f"{len(todo)} cases, {len(bad)} differ")
        for (c, x, gv), qs in sorted(by.items())[:60]: print(f"  {c} x{x}: game {gv}, ours {1 - int(gv)}, qualities {qs}")
        return
    if a[0] == "classcodes":
        print(",".join(Imbue().class_codes()))
        return
    first, last = (int(v) for v in a[1].split("-"))
    codes = tuple(a[2].split(",")) if len(a) > 2 else DEFAULT_CODES
    if len(a) > 2 and a[2] == "class": codes = tuple(CLASS_CODES)
    todo = list(jobs(codes, first, last))
    if a[0] == "jobs":
        for seed, code, clvl, eth in todo: print(f"{seed}\t{code}\t{clvl}\t{eth}")
        return
    im = Imbue()
    ours = None
    if a[0] == "diff":
        ours = run_ours("".join(f"{s}\t{c}\t{l}\t{x}\n" for s, c, l, x in todo))
    bad, by_code, staff_only = 0, {}, 0
    for i, (seed, code, clvl, eth) in enumerate(todo):
        line = im.run(seed, code, clvl, eth)
        if ours is None:
            print(line)
        elif line != ours[i]:
            bad += 1
            staff_only += strip_staff(line) == strip_staff(ours[i])
            by_code[code] = by_code.get(code, 0) + 1
            if bad <= 6: print("game:", line, "\nours:", ours[i], sep="\n")
    if ours is not None: print(f"{len(todo)} jobs, {bad} mismatches ({staff_only} differ only in item_singleskill mods), by code {by_code}")


if __name__ == "__main__":
    main()
