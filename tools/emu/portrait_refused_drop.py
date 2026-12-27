# SPDX-License-Identifier: GPL-3.0-or-later
"""A left press on the mercenary's portrait with an item in hand: game.exe 1.14d's
handler table rows FUN_0044bf40 (the world, on from the start) and FUN_004936e0
(the portrait, on later), registered with FUN_00426420 and given one WM_LBUTTONDOWN
by FUN_00426f90, against a model.

Run: cd tools/emu && uv run python portrait_refused_drop.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004936e0 FUN_004934d0 FUN_0044bf40 FUN_00462d00 FUN_004629a0

The press goes through the portrait's own test (FUN_004934d0) and break
(FUN_00420290), the world's click (FUN_00462d00, FUN_004629a0, FUN_00464600) and
Storm's dispatch, all run for real. Given by hooks: the player, the merc, the item
and what it is. Logged: the C->S opcodes (FUN_004785b0, FUN_00478680) and the voice.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
TAG, WINDOW, PRESS = 0x534D5347, 0x1234, 0x201
WORLD, PORTRAIT, LEFT = 0x44BF40, 0x4936E0, 20
STORM = (0x426420, 0x426F90, 0x426270, 0x426C80, 0x426F20, 0x426E80)
ROGUE, POTION, BOW, HELM, SWORD = 0x10F, 0x4C, 0x1B, 0x25, 0x1E
GIVE, DROP = 0x61, 0x17
MUTATIONS = ("refused_stays", "accepted_drops_too", "off_portrait_given", "unmet_given", "unidentified_given")


def model(case, bug=None):
    """The opcodes sent: 0x61 for an item the merc takes, else 0x17 drops it on the ground."""
    (x, y, merc, kind, flags, meets) = case
    over = LEFT <= x <= LEFT + 0x2E and 0x18 <= y <= 0x3C
    usable = flags == 0x10 or bug == "unidentified_given"
    fits = kind == POTION or (kind in (BOW, HELM) and (meets or bug == "unmet_given"))
    if merc and (over or bug == "off_portrait_given") and usable and fits:
        return [GIVE, DROP] if bug == "accepted_drops_too" else [GIVE]
    return [] if bug == "refused_stays" and over else [DROP]


class Rig:
    def __init__(self, exe):
        self.machine = machine = emu.Emu(str(exe), real=STORM)
        self.player, self.item, self.merc = (machine.alloc(0x100) for _ in range(3))
        machine.w32(self.player + 0x60, 1)
        machine.w32(self.player + 0x10, 1)
        machine.w32(self.item + 0xC, 77)
        machine.w32(self.merc, 1)

        def stack(index):
            return machine.r32(machine.mu.reg_read(UC_X86_REG_ESP) + 4 + 4 * index)

        def sent(_):
            self.sent.append(machine.mu.reg_read(UC_X86_REG_ECX) & 0xFF)
            return 1

        for address, answer, count in (
                (0x413020, lambda now: now.alloc(max(now.arg(0), 1)), 4), (0x412650, lambda _: 1, 4),
                (0x44dcc0, lambda _: 1, 0), (0x463dd0, lambda _: self.player, 0), (0x63c1e0, lambda _: self.item, 1),
                (0x478f20, lambda _: 9 if self.case[2] else 0xFFFFFFFF, 1), (0x463990, lambda _: self.merc, 0),
                (0x479120, lambda _: ROGUE, 0), (0x6280a0, lambda _: self.case[4] & stack(1), 4),
                (0x629bb0, lambda _: int(stack(1) == self.case[3]), 2), (0x6289c0, lambda _: 0, 1),
                (0x62eaf0, lambda _: int(self.case[5]), 6), (0x4cbde0, lambda _: 1, 1),
                (0x683824, lambda _: 0, 0), (0x4538d0, lambda _: 0, 0), (0x45aff0, lambda _: 0, 0), (0x467a10, lambda _: 0, 0),
                (0x620190, lambda _: 0, 1), (0x468830, lambda _: 0, 0),
                (0x4785b0, sent, 0), (0x478680, sent, 0)):
            machine.hook(address, answer, count)
        self.call(0x6ca900)                            # the break list's own constructor
        for handler in (WORLD, PORTRAIT):              # the start-up's table first, FUN_00455720's later
            self.call(0x426420, TAG, WINDOW, PRESS, 0, handler)

    def call(self, address, *args):
        self.machine.call(address, *args, limit=2_000_000)
        if self.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{address:08x} did not return")

    def run(self, case):
        self.case, self.sent, machine = case, [], self.machine
        for address, value in ((0x7BEECC, 0), (0x7BEED4, LEFT), (0x7A061C, 1), (0x7A5264, 0)):
            machine.w32(address, value)
        message = machine.alloc(0x40)
        machine.mu.mem_write(message + 0xC, case[0].to_bytes(2, "little") + case[1].to_bytes(2, "little"))
        self.call(0x426F90, TAG, WINDOW, PRESS, message)
        return self.sent


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=2000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig, rng = Rig(exe), random.Random(args.seed)
    cases = [(rng.choice((rng.randrange(10, 80), LEFT - 1, LEFT, LEFT + 0x2E, LEFT + 0x2F)), rng.choice((0x17, 0x18, 0x30, 0x30, 0x3C, 0x3D)),
              rng.random() < 0.8, rng.choice((POTION, BOW, HELM, SWORD)), rng.choice((0x10, 0x10, 0, 0x110)), rng.random() < 0.6)
             for _ in range(args.count)]
    runs = [rig.run(case) for case in cases]

    def difference(bug=None):
        return next((f"press {case[0]},{case[1]:#x}, merc {case[2]}, type {case[3]:#x}, flags {case[4]:#x}, meets {case[5]}: "
                     f"game.exe {list(map(hex, got))}, model {list(map(hex, model(case, bug)))}"
                     for case, got in zip(cases, runs) if got != model(case, bug)), None)

    if found := difference():
        raise SystemExit(f"FAIL {found}")
    print(f"ok: {len(runs)} presses, {sum(got == [GIVE] for got in runs)} given, {sum(got == [DROP] for got in runs)} dropped")
    if args.mutation_check:
        for bug in MUTATIONS:
            if not (caught := difference(bug)):
                raise SystemExit(f"FAIL mutation {bug} not caught")
            print(f"caught {bug}: {caught}")


if __name__ == "__main__":
    main()
