# SPDX-License-Identifier: GPL-3.0-or-later
"""A control missile's whole life (Baal Taunt's, Missiles.txt row 546), by game.exe's own code.

    D2_MPQ_DIR=... .venv/bin/python missile_do_34.py [--exe game.exe] [--mutation-check]
    D2_MPQ_DIR=... .venv/bin/python missile_do_34.py inc   # tests/missile_do_34_cases.inc

# gaps-runs: 005b04a0 004d6130

Server, FUN_005b04a0 (do 34): from a monster's own event on. The real event block (FUN_00541470),
FUN_005417d0 and the frame's walk FUN_005414d0 run a monster's think that files the missile's untimed
event as FUN_0059fa30 does (FUN_0059f8a0, after FUN_0064a2b0 / FUN_0064a330 set both counts to Range);
each frame then runs FUN_005adcc0 -> FUN_005adbb0 -> do 34 -> FUN_005ae480 -> FUN_005ae1f0, for real,
till the missile is freed (FUN_00555600). Client, FUN_004d6130 (do 56): called once a frame, its step
FUN_004d30c0 for real, till FUN_004d2d70.

Compared with the rule over made-up rows: Param1..3, SubMissile1 / 2, Range and the subtile x, all
varied: the frames each lays on, counted from the one the missile was made in, which row it lays, and
when it ends. And what each submissile does, its own life run too (do 3 / hit 58, 59; the client's hit 62,
63, for real): the do hits with the one it just made (FUN_005adf10 / FUN_004d2d70 (0, 1)) in the same run.
The server's lives on and hits again the frame after, as its Range (1) runs out; the client's is freed.
Hooked: the makers (FUN_0059fa30, FUN_004cd540: a submissile is planted, a bolt recorded), owner, room,
town, collision, animation and the removals (FUN_00555600, FUN_00465ee0). No path has a velocity (as the
shipped rows of all three).
--mutation-check: each wrong rule must differ, the count one frame either way among them.
"""
import argparse
import pathlib
import random
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

MASK = 0xFFFFFFFF
WAY_X = (0, 1, 2, 2, 2, 2, 2, 1, 0, -1, -2, -2, -2, -2, -2, -1)            # 0x6e2510
WAY_Y = (2, 2, 2, 1, 0, -1, -2, -2, -2, -2, -2, -1, 0, 1, 2, 2)            # 0x6e24d0
SPOT_Y = 33
MADE = 100                                  # the frame the monster's event makes the missile in
SUBS = (1, 2)                               # the made-up table's rows for the stock pair 654 / 655
BOLTS = (3, 4)                              # and what they send: 547, 549
SUB_PARS = (10, 2)                          # rows 654 / 655's sHitPar1 and cHitPar1
STOCK = (25, 3, 45, 1, 2, 75)           # row 546: Param1..3, SubMissile1 / 2, Range


class Rig:
    """game.exe with one missile, its row and its path planted."""

    def __init__(self, exe):
        """Maps the image and hooks what the dos ask of the world."""
        self.e = e = emu.Emu(exe=exe)
        self.bolts, self.subs, self.made, self.gone = [], [], [], []
        table, self.row = e.alloc(0x1000), e.alloc(5 * 0x1A4)
        e.w32(0x744304, table)
        e.w32(table + 0xB64, self.row)
        e.w32(table + 0xB6C, 5)
        self.owner = e.alloc(0x200)
        e.w32(self.owner, 1)                                                  # a monster's
        e.hook(0x40B430, lambda m: m.alloc(m.mu.reg_read(UC_X86_REG_EDX)), 3)  # the pool
        for address, value, nstack in ((0x552FD0, self.owner, 0), (0x4639D0, self.owner, 0), (0x463DD0, 0, 0), (0x620BB0, 0x1000, 1),
                                       (0x61AB00, 0, 1), (0x64CB90, 0, 4), (0x64EBA0, 0, 5), (0x64A280, 0, 1), (0x64A210, 1, 1), (0x64A100, 0, 1),
                                       (0x639DF0, 0, 2), (0x4DA6B0, 1, 1), (0x6217C0, 0, 1), (0x621310, 0, 1), (0x451F70, 0, 0), (0x621150, 0, 1),
                                       (0x4DC210, 0, 2)):
            e.hook(address, lambda _e, answer=value: answer, nstack)
        # The server's maker: `make`, then the new missile's event filed there and then, as FUN_00555230 (0x55542c) does.
        make, maker = e.alloc(0x10), e.alloc(0x20)
        e.hook(make, lambda m: self.make(m, UC_X86_REG_EDX), 0)
        code = b"\x51\xb8" + struct.pack("<I", make) + b"\xff\xd0\x59\x50\x6a\x01\x89\xc2\xb8" + struct.pack("<I", 0x59F8A0) + b"\xff\xd0\x58\xc3"
        e.mu.mem_write(maker, code)
        e.mu.mem_write(0x59FA30, b"\xe9" + struct.pack("<i", maker - 0x59FA35))
        e.hook(0x4CD540, lambda m: self.make(m, UC_X86_REG_ECX), 0)
        e.hook(0x555600, lambda m: self.gone.append(m.mu.reg_read(UC_X86_REG_EDX)) or 0, 0)
        e.hook(0x465EE0, lambda m: self.gone.append(m.mu.reg_read(UC_X86_REG_ECX)) or 0, 0)   # by its id: here its address

    def unit(self, row):
        """A fresh standing missile of a made-up row."""
        e = self.e
        unit, data, path = e.alloc(0x200), e.alloc(0x40), e.alloc(0x200)
        for offset, value in ((0, 3), (4, row), (0xC, unit), (0x14, data), (0x2C, path)):
            e.w32(unit + offset, value)
        e.mu.mem_write(path + 2, struct.pack("<H", self.spot))
        e.mu.mem_write(path + 6, struct.pack("<H", SPOT_Y))
        return unit

    def make(self, machine, register):
        """A maker's params block: a submissile (its row's Range 1 in both counts), or a bolt and where it's sent (from the maker)."""
        params = machine.mu.reg_read(register)
        row = machine.s32(params + 0x10)
        if row in BOLTS:
            aim = machine.s32(params + 0x1C), machine.s32(params + 0x20)
            if machine.r32(params) & 0x20:                                    # a place, else an offset (flag 2)
                aim = aim[0] - self.spot, aim[1] - SPOT_Y
            self.bolts.append((row, *aim))
            return 0
        unit = self.unit(row)
        machine.mu.mem_write(machine.r32(unit + 0x14) + 0xE, struct.pack("<2h", 1, 1))
        self.made.append(row)
        self.subs.append(unit)
        return unit

    def plant(self, case):
        """The row's columns and a fresh missile of it, both its counts at Range (0x59fd05, 0x59fd0c)."""
        first, every_one, every_two, sub_one, sub_two, span, spot = case
        e = self.e
        self.spot = spot
        e.mu.mem_write(self.row, bytes(5 * 0x1A4))
        for row in range(5):
            e.mu.mem_write(self.row + row * 0x1A4 + 0x12, struct.pack("<3h", -1, -1, -1))   # no sounds, no explosion
        e.mu.mem_write(self.row + 8, struct.pack("<h", 56))
        e.mu.mem_write(self.row + 0xC, struct.pack("<h", 34))
        for subs, params in ((0x18, 0x38), (0x1E, 0x58)):                      # the server's columns, the client's
            e.mu.mem_write(self.row + subs, struct.pack("<3h", sub_one, sub_two, -1))
            e.mu.mem_write(self.row + params, struct.pack("<3i", first, every_one, every_two))
        for sub, bolt, par in zip(SUBS, BOLTS, SUB_PARS):
            at = self.row + sub * 0x1A4
            e.mu.mem_write(at + 8, struct.pack("<4h", 1, 61 + sub, 3, 57 + sub))              # do 1, hit 62 / 63; do 3, hit 58 / 59
            e.mu.mem_write(at + 0x18, struct.pack("<16h", *(-1,) * 16))
            for column, value in ((0x24, bolt), (0x2C, bolt)):
                e.mu.mem_write(at + column, struct.pack("<h", value))
            e.w32(at + 0x4C, par)
            e.w32(at + 0x6C, par)
            e.mu.mem_write(at + 0x18C, b"\x01")                                             # AlwaysExplode, as both rows
        self.control = self.unit(0)
        for setter in (0x64A2B0, 0x64A330):
            e.call(setter, self.control, span, require_return=True)
        for record in (self.bolts, self.subs, self.made, self.gone):
            record.clear()

    def server(self, case):
        """[(frames after the one it was made in, row laid)], the frame it ends, and [(frame, bolt's row, its aim)]."""
        self.plant(case)
        e = self.e
        game = e.alloc(0x2000)
        monster = e.alloc(0x200)
        e.w32(monster, 1)
        e.call(0x541470, ecx=game, require_return=True)
        # The monster's think (its event table's 0x6e2498): FUN_0059f8a0(game, missile, id 7), then ret 8.
        think = e.alloc(0x20)
        code = b"\x6a\x07\xba" + struct.pack("<I", self.control) + b"\xb9" + struct.pack("<I", game) + b"\xb8" + struct.pack("<I", 0x59F8A0) + b"\xff\xd0\xc2\x08\x00"
        e.mu.mem_write(think, code)
        e.w32(0x6E2498, think)
        e.mu.ctl_remove_cache(think, think + len(code))
        e.call(0x5417D0, 2, MADE, 0, 0, ecx=game, edx=monster, require_return=True)

        def run(frame):
            e.w32(game + 0xA8, MADE + frame)
            freed = len(self.gone)
            e.call(0x5414D0, ecx=game, require_return=True)
            for unit in self.gone[freed:]:                                    # its events go with it (FUN_00555600 -> FUN_00540ee0)
                e.call(0x540F30, ecx=game, edx=unit, require_return=True)

        return self.life(run, 0, case[5])

    def client(self, case):
        """The client's by its runs, the first called 1 to compare with the server's. Which client frame that is
        depends on the maker (docs/research/re/missile-do-34.md)."""
        self.plant(case)
        def run(_frame):
            e = self.e
            older = [unit for unit in self.subs if unit not in self.gone]
            e.call(0x4D6130, ecx=self.control, require_return=True)
            if older:
                raise RuntimeError("a client submissile outlived its hit")

        return self.life(run, 1, case[5])

    def life(self, run, first, span):
        """Runs frames till it and its submissiles are gone; at most three past Range."""
        found, bolts, over = [], [], 0
        for frame in range(first, max(span, 1) + 4):
            self.made.clear()
            self.bolts.clear()
            if not over or first == 0:
                run(frame)
            found += [(frame, row) for row in self.made]
            bolts += [(frame, *bolt) for bolt in self.bolts]
            if self.control in self.gone and not over:
                over = frame
        if not over or len(self.gone) != len(found) + 1:
            raise RuntimeError(f"a missile never ended: {over} {found} {len(self.gone)} {bolts}")
        return found, over, bolts


def aims(spot, sub):
    """The bolts one hit sends: hit 58's subtile within its sHitPar1, on {subtile x, 666}; hit 59's ways."""
    par = SUB_PARS[sub - 1]
    if sub == 2:
        way = [(WAY_X[at], WAY_Y[at]) for at in (*range(0, 16, 2), *range(1, 16, par))]
        return [(BOLTS[1], *aim) for aim in way]
    low, high = spot, 666
    found = []
    for _ in range(2):
        low, high = (low * 0x6AC690C5 + high) & MASK, (low * 0x6AC690C5 + high) >> 32
        found.append(low % (2 * par + 1) - par)
    return [(BOLTS[0], *found)]


def rule(case, again, late=0, mutant=""):
    """The reading: the first run, the frame after it's made, has 0 frames passed; `late` shifts the count.
    `again`: the server's submissiles, which live to their Range's end."""
    first, every_one, every_two, sub_one, sub_two, span, spot = case
    delays = []
    for sub, every in ((sub_one, every_one), (sub_two, every_two)):
        if sub < 0 or every < 1:
            break
        delays.append((sub, every))
    if not delays:
        return [], 1, []                                                      # ends on its first run
    pick = ((spot * 0x6AC690C5 + 666) & MASK) % len(delays)
    if mutant == "always the first":
        pick = 0
    if mutant == "no seed high":
        pick = ((spot * 0x6AC690C5 + 667) & MASK) % len(delays)
    sub, every = delays[pick]
    found = []
    for run in range(1, max(span, 1) + 1):
        passed = run - 1 + late
        if mutant == "frames left":
            passed = span - passed
        due = passed > first if mutant == "after Param1" else passed >= first
        if mutant == "from Param1":
            due, passed = due, passed - first
        if due and passed % every == 0:
            found.append((run, sub))
    # Each submissile hits as it's laid, and the server's once more the frame after.
    hits = [(run, sub) for run, sub in found if mutant != "no hit at once"] + [(run + 1, sub) for run, sub in found if again]
    bolts = [(run, *bolt) for run, sub in hits for bolt in aims(spot, sub)]
    return found, max(span, 1) + (mutant == "a run too long"), sorted(bolts)


def cases(count, seed):
    """Row 546's own at both parities of x, then made-up rows."""
    rand = random.Random(seed)
    found = [(*STOCK, 40), (*STOCK, 41)]
    while len(found) < count:
        found.append((rand.choice((0, 0, 1, 2, 5, 9, 25)), rand.choice((-1, 0, 1, 2, 3, 3, 4, 7, 45)), rand.choice((-1, 0, 1, 2, 3, 5, 5, 8, 45)),
                      rand.choice((SUBS[0],) * 7 + (-1,)), rand.choice((SUBS[1],) * 5 + (-1,)), rand.choice((0, 1, 2, 3, 10, 26, 30, 50, 75)),
                      rand.randrange(80)))
    return found


def main():
    """Compare both sides with the rule, or write the test's cases."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", choices=("inc",))
    parser.add_argument("--exe")
    parser.add_argument("--count", type=int, default=400)
    parser.add_argument("--seed", type=int, default=34)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    rig = Rig(args.exe)
    if args.mode == "inc":
        lines = ["// Written by tools/emu/missile_do_34.py inc, by game.exe's FUN_005b04a0 from a monster's event on: the frames after the one the",
                 "// missile was made in that it lays on, the row laid (1: SubMissile1, 2: SubMissile2; the same all its life).",
                 "// Then what its submissiles send (hit 58 / 59, sHitPar1 10 / 2): the frames they hit on, bolts a hit, the first one's aim from it.",
                 "// { Param1, Param2, Param3, SubMissile1 set, SubMissile2 set, Range, subtile x, row, { frames }, { hits }, bolts, aim x, aim y }"]
        for case in (one for one in cases(60, args.seed) if one[5] > 0):         # no shipped do-34 row has Range 0
            found, _, bolts = rig.server(case)
            which = {row for _, row in found}
            if len(which) > 1:
                raise SystemExit(f"{case}: two rows in one life")
            row = SUBS.index(which.pop()) + 1 if which else 0
            frames = ", ".join(str(frame) for frame, _ in found)
            flags = ", ".join("true" if sub >= 0 else "false" for sub in case[3:5])
            sent = aims(case[6], row) if row else [(0, 0, 0)]
            hits = [bolts[at][0] for at in range(0, len(bolts), len(sent))]
            if [bolt[1:] for bolt in bolts] != sent * len(hits):
                raise SystemExit(f"{case}: two hits differ")
            first = f"{len(sent)}, {sent[0][1]}, {sent[0][2]}" if row else "0, 0, 0"
            when = ", ".join(str(frame) for frame in hits)
            lines.append(f"{{ {case[0]}, {case[1]}, {case[2]}, {flags}, {case[5]}, {case[6]}, {row}, {{ {frames} }}, {{ {when} }}, {first} }},".replace("{  }", "{}"))
        out = pathlib.Path(__file__).resolve().parents[2] / "tests" / "missile_do_34_cases.inc"
        out.write_text("\n".join(lines) + "\n", newline="\n")
        return
    lives = []
    for case in cases(args.count, args.seed):
        sides = [(found, over, sorted(bolts)) for found, over, bolts in (rig.server(case), rig.client(case))]
        lives.append((case, *sides))
    for case, server, client in lives:
        if server != rule(case, True) or client != rule(case, False):
            raise SystemExit(f"{case}: rule {rule(case, True)}\n server {server}\n client {client}")
    print(f"ok: {len(lives)} lives on each side, {sum(len(life[1][0]) for life in lives)} submissiles a side, {sum(len(life[1][2]) for life in lives)} / "
          f"{sum(len(life[2][2]) for life in lives)} bolts; row 546's at an even x: {lives[0][1]}")
    if args.mutation_check:
        for late, mutant in ((1, ""), (-1, ""), (0, "always the first"), (0, "no seed high"), (0, "frames left"), (0, "after Param1"), (0, "from Param1"),
                             (0, "a run too long"), (0, "no hit at once")):
            caught = [sum(rule(case, side == 0, late, mutant) != life[side] for case, *life in lives) for side in (0, 1)]
            if not all(caught):
                raise SystemExit(f"missile_do_34: not caught: count {late:+d} {mutant}")
            print(f"caught: {mutant or f'the count {late:+d}'}, in {caught[0]} lives")


if __name__ == "__main__":
    sys.exit(main())
