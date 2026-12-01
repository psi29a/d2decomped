# SPDX-License-Identifier: GPL-3.0-or-later
"""Trapped souls, stashes and evil urns in stock game.exe 1.14d, for rules/world/clickables.hpp.

    uv run python clickables.py                        # runs game.exe, checks the cases the test reads
    uv run python clickables.py inc > ../../tests/clickables_cases.inc
    uv run python clickables.py --mutation-check       # a wrong answer must be caught

Run for real: 0x5869f0 (OperateFn 48), 0x585ce0 (object event 9), 0x583f10
(OperateFn 51), 0x586850 (object event 10) and 0x586520 (OperateFn 68). Their
callees are hooked: the chest round (0x585b90) answers what the case says,
the mode set, the event queue, the burn, the trap and the pack are logged.
The urn's pack is checked here alone: the class it names is the region's first
that walks (0x46c140, mode 2), champions allowed, no unit and no spot.
"""
import argparse
import random

import emu

ROUND, MODE, EVENT, RECORD = 0x585b90, 0x624690, 0x5417d0, 0x640e90
SEED_HI = 666
FRAME = 1000


class Rig:
    def __init__(self):
        e = self.e = emu.Emu()
        self.game, self.unit, self.data, self.record, self.seed, self.ctx, self.region, self.player = (e.alloc(n) for n in (0x2000, 0x200, 0x40, 0x200, 0x10, 0x20, 0x600, 0x200))
        self.log = []
        self.dropped = 0
        self.walkers = set()
        reg = e.mu.reg_read
        ecx, edx = emu.UC_X86_REG_ECX, emu.UC_X86_REG_EDX

        def note(name, nstack, answer=lambda: 0, regs=()):
            def hook(e):
                self.log.append((name, *[reg(r) for r in regs], *[e.arg(i) for i in range(nstack)]))
                return answer()
            return hook
        for address, name, nstack, answer, regs in (
                (MODE, "mode", 2, lambda: 0, ()), (EVENT, "event", 4, lambda: 0, (ecx, edx)),
                (RECORD, "record", 1, lambda: self.record, ()), (ROUND, "round", 0, lambda: self.dropped, (edx,)),
                (0x620bb0, "room", 1, lambda: 0, ()), (0x546fa0, "seed", 0, lambda: self.seed, ()),
                (0x581680, "burn", 1, lambda: 0, ()), (0x623830, "footprint", 1, lambda: 0, ()),
                (0x582510, "trap", 1, lambda: 0, ()), (0x552af0, "owner", 0, lambda: 0, ()),
                (0x552b10, "owned", 0, lambda: 0, ()), (0x552f60, "find", 1, lambda: self.player, ()),
                (0x61a1b0, "level", 1, lambda: 113, ()), (0x547bb0, "region", 0, lambda: self.region, ()),
                (0x46c140, "walks", 0, lambda: int(reg(ecx) in self.walkers), (ecx, edx)),
                (0x5a43e0, "pack", 6, lambda: 1, (ecx, edx))):
            e.hook(address, note(name, nstack, answer, regs), nstack)

    def reset(self, mode, count=0, frames=(0, 0), parm=(0, 0), seed=1):
        e = self.e
        for address, size in ((self.unit, 0x200), (self.data, 0x40), (self.record, 0x200), (self.ctx, 0x20), (self.region, 0x600)):
            e.mu.mem_write(address, bytes(size))
        e.w32(self.game + 0xa8, FRAME)
        for offset, value in ((0, 2), (4, 380), (0x10, mode), (0x14, self.data), (0xc4, 0xffffffff)):
            e.w32(self.unit + offset, value)
        e.mu.mem_write(self.data + 4, bytes([count]))
        e.w32(self.record + 0xdc, frames[0] << 8)
        e.w32(self.record + 0xe4, frames[1] << 8)
        e.w32(self.record + 0x17c, parm[0])
        e.w32(self.record + 0x194, parm[1])
        e.w32(self.seed, seed)
        e.w32(self.seed + 4, SEED_HI)
        for index, value in enumerate((self.game, self.unit, self.player, self.seed, 380)):
            e.w32(self.ctx + 4 * index, value)
        self.log.clear()

    def modes(self):
        found = [entry[2] for entry in self.log if entry[0] == "mode"]
        assert len(found) <= 1 and all(entry[1] == self.unit for entry in self.log if entry[0] == "mode")
        return found[0] if found else -1

    def delay(self, number):
        """Frames on from now an event comes in, 0 when it isn't queued."""
        found = [entry for entry in self.log if entry[0] == "event" and entry[3] == number]
        assert len(found) <= 1 and all(entry[1:3] == (self.game, self.unit) and entry[5:] == (0, 0) for entry in found)
        return found[0][4] - FRAME if found else 0

    def count(self, name):
        return sum(entry[0] == name for entry in self.log)

    def soul_open(self, seed, frames_op, dropped, mode=0):
        self.reset(mode, frames=(frames_op, 0), seed=seed)
        self.dropped = dropped
        self.e.call(0x5869f0, ecx=self.ctx)
        assert all(entry[1] == 0 for entry in self.log if entry[0] == "round")       # EDX 0: nothing forced
        return self.modes(), self.delay(1), self.delay(9), self.count("round"), self.e.r32(self.seed)

    def soul_event(self, mode, count, frames_s1, dropped):
        self.reset(mode, count, (0, frames_s1))
        self.dropped = dropped
        self.e.call(0x585ce0, ecx=self.game, edx=self.unit)
        assert self.delay(1) == 0
        return self.modes(), self.delay(9), self.count("burn"), self.count("round"), self.e.read(self.data + 4, 1)[0]

    def stash(self, frames_op, parm1, mode=0):
        self.reset(mode, frames=(frames_op, 0), parm=(parm1, 0))
        self.e.call(0x583f10, ecx=self.ctx)
        if mode:
            assert not self.log
        else:
            assert self.count("round") == 0 and self.count("trap") == 1
        return self.modes(), self.delay(1), self.delay(10)

    def stash_drop(self):
        self.reset(1)
        self.e.call(0x586850, ecx=self.game, edx=self.unit)
        assert self.count("round") == 1 and self.modes() == -1 and not self.count("event")

    def urn(self, seed, parm7, dropped, types=(), walkers=(), mode=0):
        self.reset(mode, frames=(7, 0), parm=(0, parm7), seed=seed)
        self.dropped, self.walkers = dropped, set(walkers)
        self.e.mu.mem_write(self.region + 0x10, bytes([len(types)]))
        for index, row in enumerate(types):
            self.e.mu.mem_write(self.region + 0x14 + 0x34 * index, row.to_bytes(2, "little"))
        self.e.call(0x586520, ecx=self.ctx)
        packs = [entry for entry in self.log if entry[0] == "pack"]
        first = next((row for row in types if row in self.walkers), None)
        assert all(entry[2] == 2 for entry in self.log if entry[0] == "walks")
        if mode or not dropped:
            assert self.modes() == -1 and not packs and not self.count("trap")
        else:
            assert self.modes() == 1 and self.delay(1) == 8 and self.count("trap") == 1
        assert all(entry[3:] == (0, first, 1, 0, 0, 1) for entry in packs) and len(packs) <= 1
        return len(packs), self.e.r32(self.seed)


def cases(rig, rng):
    """(kind, inputs, game.exe's answer)."""
    for _ in range(600):
        given = (rng.randrange(1 << 32), rng.randrange(0, 60), rng.randrange(2))
        yield "open", given, rig.soul_open(*given)
    for mode in range(8):
        for count in (0, 1, 2, 5, 254, 255):
            for dropped in (0, 1):
                given = (mode, count, rng.randrange(0, 60), dropped)
                yield "event", given, rig.soul_event(*given)
    for frames_op, parm1 in ((3, 11), (16, 34), (14, 13), (16, 33), *((rng.randrange(60), rng.randrange(200)) for _ in range(100))):
        yield "stash", (frames_op, parm1), rig.stash(frames_op, parm1)
    for index in range(600):
        given = (rng.randrange(1 << 32), 255 if index < 60 else rng.randrange(256))
        yield "urn", given, rig.urn(*given, 1, (5, 9), (5, 9))


def model(kind, given, wrong=None):
    """The rules the port follows, for the check without the test."""
    if kind == "open":
        seed, frames_op, dropped = given
        low = (seed * 0x6AC690C5 + SEED_HI) & 0xffffffff
        bound = 89 if wrong == "bound" else 90
        if low % 100 < bound:
            return (5 if dropped else -1), 0, 0, 1, low
        return 1, frames_op + 1, 21 if wrong == "next" else 20, 0, low
    if kind == "event":
        mode, count, frames_s1, dropped = given
        if mode == 1:
            return -1, 10, 0, 0, count
        if mode == 3:
            return 4, 0, 0, 0, count
        if mode != 2:
            return -1, 0, 0, 0, count
        count = (count + 1) & 0xff
        if count <= (2 if wrong == "burns" else 1):
            return -1, 25, 1, 0, count
        return (3, frames_s1 + 1, 0, 1, count) if dropped else (-1, 0, 0, 1, count)
    if kind == "stash":
        return 1, given[0] + 1, given[1] + (0 if wrong == "drop" else 1)
    low = (given[0] * 0x6AC690C5 + SEED_HI) & 0xffffffff
    return int(low % 255 < given[1] if wrong == "urn" else low % 255 <= given[1]), low


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", nargs="?", choices=("inc",))
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    rig = Rig()
    ran = list(cases(rig, random.Random(1)))
    if args.what == "inc":
        print("// Stock game.exe 1.14d, FUN_005869f0, FUN_00585ce0, LAB_00583f10 and FUN_00586520;")
        print("// generated by tools/emu/clickables.py inc. The seeds are {low, 666}.")
        for kind, note in (("open", "low, FrameCnt1, dropped; mode, event 1, event 9, rounds, the seed after"),
                           ("event", "mode, burns, FrameCnt3, dropped; mode, event 9, burned, rounds, burns after"),
                           ("stash", "FrameCnt1, Parm1; mode, event 1, event 10"), ("urn", "low, Parm7; raised, the seed after")):
            width = next(len(given) + len(answer) for found, given, answer in ran if found == kind)
            print(f"// {note}\nconstexpr std::array<std::int64_t, {width}> k{kind.capitalize()}Cases[] = {{")
            for found, given, answer in ran:
                if found == kind:
                    print("    { %s }," % ", ".join(map(str, (*given, *answer))))
            print("};")
        return
    if args.mutation_check:
        for wrong in ("bound", "next", "burns", "drop", "urn"):
            assert any(model(kind, given, wrong) != answer for kind, given, answer in ran), wrong
        print("ok: 5 mutations caught")
        return
    bad = [case for case in ran if model(case[0], case[1]) != case[2]]
    for kind, given, answer in bad[:10]:
        print(kind, given, "game.exe", answer, "model", model(kind, given))
    # What has no row in the test: the other modes, the shut urn, the pack's class, event 10.
    for mode in range(1, 8):
        assert rig.soul_open(1, 8, 1, mode) == (-1, 0, 0, 0, 1)
        rig.stash(16, 34, mode)
        assert rig.urn(1, 255, 1, (5,), (5,), mode) == (0, 1)
    assert rig.urn(7, 255, 0, (5,), (5,)) == (0, 7)
    for types, walkers, packs in (((5, 9, 12), (9, 12), 1), ((5,), (), 0), ((), (), 0)):
        assert rig.urn(7, 255, 1, types, walkers)[0] == packs
    rig.stash_drop()
    print(f"ok: {len(ran)} cases" if not bad else f"{len(bad)} of {len(ran)} differ")
    if bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
