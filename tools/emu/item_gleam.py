# SPDX-License-Identifier: GPL-3.0-or-later
"""The gleam of an item on the ground: game.exe 1.14d's FUN_004c1ad0 (an item's
client step), FUN_00470390 (add an overlay) and FUN_00470c30 (step the overlays),
run in FUN_00480810's order (overlays, then the item) over 40 ms ticks, against
a model of when the gleam shows and which frame.

Run: cd tools/emu && uv run python item_gleam.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004c1ad0

Overlay.txt row 0x46 (itemgleam: AnimRate 16, LoopWaitTime 4000, Trans 3) and
Gleam.dcc's 8 frames are given as numbers: no MPQ is read. Hooked: the unit's
graphics record, the player, the expansion test, the frame count (FUN_004dbe20),
the allocation, the end of the flippy (FUN_006217c0, FUN_00621310) and
GetTickCount. d2d has no such overlay.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ROW, FRAMES, RATE, WAIT = 0x46, 8, 16, 4000
SELECTABLE = 2
MUTATIONS = ("no_gleam", "phase_first_draw", "phase_zero", "wait_from_landing", "wait_3960",
             "shows_frame_0", "twice_as_fast", "gleams_in_flight", "every_mode_selectable",
             "landing_selectable")


class Rig:
    def __init__(self, exe):
        self.machine = machine = emu.Emu(str(exe))
        self.now, self.landed = 0, False
        self.graphics, self.unit, self.player = (machine.alloc(0x100) for _ in range(3))
        tables, rows = machine.alloc(0x1000), machine.alloc(0x84 * (ROW + 1))
        machine.w32(0x744304, tables)
        machine.w32(tables + 0xbbc, rows)
        machine.w32(tables + 0xbc0, ROW + 1)
        machine.w32(rows + ROW * 0x84 + 0x6c, RATE)
        machine.w32(rows + ROW * 0x84 + 0x78, WAIT)
        self.nodes = [machine.alloc(0xb0) for _ in range(4)]
        for address, answer, stack in (
                (0x463e10, lambda _: self.graphics, 0), (0x463dd0, lambda _: self.player, 0),
                (0x408f20, lambda _: 1, 0), (0x4dbe20, lambda _: FRAMES << 8, 0),
                (0x40b380, self.allocate, 2), (0x6217c0, lambda _: int(self.landed), 1),
                (0x621310, lambda _: 0, 1)):
            machine.hook(address, answer, stack)
        clocks = [slot for slot, (name, _) in machine.slots.items() if name == "GetTickCount"]
        if not clocks:
            raise SystemExit("no GetTickCount import")
        for slot in clocks:
            machine.slots[slot] = ("GetTickCount", lambda _: (self.now, 0))

    def allocate(self, _):
        self.used += 1
        return self.nodes[self.used - 1]

    def step(self, address):
        self.machine.call(address, ecx=self.unit, limit=20000)
        if self.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{address:08x} did not return")

    def run(self, case):
        """Per tick: (mode, selectable, overlays on the unit, frame shown or -1)."""
        (mode, land, seed, start, ticks) = case
        machine, self.used = self.machine, 0
        machine.mu.mem_write(self.unit, bytes(0x100))
        machine.w32(self.unit, 4)
        machine.w32(self.unit + 0x10, mode)
        machine.w32(self.unit + 0xc4, SELECTABLE if mode not in (3, 5) else 0)
        machine.w32(self.graphics + 0x2c, 0)
        machine.w32(self.player + 0x20, seed)
        machine.w32(self.player + 0x24, 666)
        out = []
        for tick in range(ticks):
            self.now, self.landed = start + tick * 40, tick == land
            self.step(0x470c30)
            self.step(0x4c1ad0)
            node, shown = machine.r32(self.graphics + 0x2c), -1
            if node and machine.r32(node) == 6 and machine.r32(node + 4) == ROW and machine.r32(node + 8):
                shown = machine.r32(node + 0x18) >> 8
            out.append((machine.r32(self.unit + 0x10),
                        bool(machine.r32(self.unit + 0xc4) & SELECTABLE), self.used, shown))
        return out


def model(case, bug=None):
    """An item lands (mode 5 to 3) or lies there (3): one overlay, its counter a
    random phase of the player's seed (the second of two rolls). It steps a frame a
    tick while shown, hides at the wrap, and shows again 4000 ms after, already on
    the next frame. The first step needs no wait (the clock is past 4000 ms), but from
    the last frame it wraps, so nothing shows until the wait is over."""
    (mode, land, seed, start, ticks) = case
    low, high, rolls = seed, 666, []
    for _ in range(2):
        state = low * 0x6ac690c5 + high
        low, high = state & 0xffffffff, state >> 32
        rolls.append(low & (FRAMES * 256 - 1))
    phase = 0 if bug == "phase_zero" else rolls[0 if bug == "phase_first_draw" else 1]
    wait = 3960 if bug == "wait_3960" else WAIT
    selectable = mode not in (3, 5)
    have, on, counter, hidden_at, out = False, False, 0, 0, []
    for tick in range(ticks):
        now = start + tick * 40
        if have:
            if not on and now - hidden_at >= wait:
                on = True
                if bug == "shows_frame_0" and hidden_at:
                    counter -= RATE * 16
            if on:
                counter += RATE * (32 if bug == "twice_as_fast" else 16)
                if counter >= FRAMES * 256:
                    counter, on, hidden_at = counter - FRAMES * 256, False, now
        add = False
        if mode == 5:
            if tick == land:
                mode, add = 3, True
                selectable = selectable or bug == "landing_selectable"
            add = add or bug == "gleams_in_flight"
        elif mode == 3:
            selectable, add = True, True
        else:
            selectable = bug == "every_mode_selectable"
        if add and not have and bug != "no_gleam":
            have, counter = True, phase
            hidden_at = now if bug == "wait_from_landing" else 0
        out.append((mode, selectable, int(have), counter >> 8 if on else -1))
    return out


def cases(seed):
    rng = random.Random(seed)
    fixed = [(mode, -1, 1, 5000, 4) for mode in (0, 1, 2, 4, 6)]
    fixed += [(5, land, rng.getrandbits(32), 5000 + land, 240) for land in (0, 1, 12)]
    fixed += [(5, -1, 1, 5000, 20)]
    return fixed + [(3, -1, rng.getrandbits(32), rng.randrange(4000, 1 << 30), 330) for _ in range(40)]


def check(exe, seed, bug=None, runs=None):
    rig = Rig(exe) if runs is None else None
    got_all = [rig.run(case) for case in cases(seed)] if rig else runs
    for case, got in zip(cases(seed), got_all):
        for tick, (have, want) in enumerate(zip(got, model(case, bug))):
            if have != want:
                return got_all, f"mode {case[0]} seed 0x{case[2]:08x} tick {tick}: game.exe {have}, model {want}"
    return got_all, None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    runs, difference = check(exe, args.seed)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(runs)} items, {sum(map(len, runs))} ticks")
    if args.mutation_check:
        for bug in MUTATIONS:
            _, caught = check(exe, args.seed, bug, runs)
            if not caught:
                raise SystemExit(f"FAIL mutation {bug} not caught")
            print(f"caught {bug}: {caught}")


if __name__ == "__main__":
    main()
