# SPDX-License-Identifier: GPL-3.0-or-later
"""Town portal 0x51 assignment and client frame steps on 1.14d.

From tools/emu with D2_MPQ_DIR, D2_GAME_EXE, D2_PATCH_INSTALLER and D2_BUILD set:
    uv run python portal_seed.py

Run the packet handler, object initialization, room and unit RNG, mode rate
and client object tick with the loaded Objects.txt row 59. Supply a room
and zeroed allocation, stub path placement, room links, lighting, graphics
and registration. The synthetic room starts at a specified point in its
stream. This does not assume which other units arrived before the packet.
"""
import argparse
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP

import drlg
import emu


def step(seed):
    product = seed[0] * 0x6AC690C5 + seed[1]
    return product & 0xFFFFFFFF, product >> 32


def check(machine, room, unit, start, mode, number):
    packet = machine.alloc(14)
    machine.w32(room + 0x6c, start[0])
    machine.w32(room + 0x70, start[1])
    machine.mu.mem_write(packet, struct.pack("<BBIHHHBB", 0x51, 2, number, 59, 17, 31, mode, 0))

    def pair(address):
        return machine.r32(address), machine.r32(address + 4)

    def verify(expected_mode, seed):
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise AssertionError(f"packet {number}: instruction limit reached")
        delta = int.from_bytes(machine.read(unit + 0x4c, 2), "little")
        got = (pair(room + 0x6c), machine.r32(unit + 0x28), pair(unit + 0x20), machine.r32(unit + 0x10), delta)
        want = (advanced, advanced[0], seed, expected_mode, 188 + seed[0] % 25)
        if got != want:
            raise AssertionError(f"packet {number}: {got} != {want}")
        return delta

    machine.call(0x45cbd0, ecx=packet, limit=50000)
    advanced = step(start)
    seed = step((advanced[0], 666))
    first = verify(mode, seed)
    ticks = 0
    if mode == 1:
        ticks = (14 * 256 + first - 1) // first + 1
        for tick in range(1, ticks + 1):
            machine.call(0x4bcbb0, regs={"eax": unit}, limit=10000)
            if tick < ticks:
                verify(1, seed)
        seed = step(seed)
    opened = verify(2, seed)
    for _ in range(24):
        machine.call(0x4bcbb0, regs={"eax": unit}, limit=10000)
        verify(2, seed)
    return advanced, first, ticks, opened


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rooms", type=Path, help="convert pre-assignment room states (objects.md) to TP1")
    args = parser.parse_args()
    machine = drlg.boot()
    room = machine.alloc(0x100)
    # A single hook follows the current assignment across the whole trace.
    unit = 0
    machine.hook(0x620290, lambda e: unit, 2)
    machine.hook(0x465420, lambda e: room, 0)
    machine.hook(0x465f20, lambda e: e.mu.reg_read(UC_X86_REG_EAX), 0)
    machine.hook(0x40b380, lambda e: e.alloc(0x38), 2)
    machine.stub(1, {0x44dcc0: 0, 0x61a1b0: 1})
    machine.stub(0, {0x623520: 1, 0x620ae0: 4, 0x620a70: 4, 0x64c350: 2,
                     0x4dc510: 0, 0x4bc580: 3, 0x470610: 0, 0x623830: 1})
    if args.rooms:
        rows = []
        for number, line in enumerate(args.rooms.read_text(encoding="ascii").splitlines(), 1):
            fields = line.split()
            if len(fields) != 9 or fields[0] != "ROOM1" or fields[6] not in ("1", "2"):
                parser.error(f"invalid room assignment at line {number}")
            start = tuple(int(word, 16) for word in fields[7:])
            if any(not 0 <= word <= 0xffffffff for word in start):
                parser.error(f"invalid room seed at line {number}")
            unit = machine.alloc(0x200)
            seed, _, _, _ = check(machine, room, unit, start, int(fields[6]), number)
            rows.append(" ".join(["TP1", *fields[1:7], f"{seed[0]:x}"]))
        if not rows:
            parser.error("empty room trace")
        print("\n".join(rows))
        return
    for start in ((0x13579bdf, 666), (1, 666), (0xffffffff, 0x12345678)):
        for mode in (1, 2):
            seed = start
            for number in range(1, 4):
                unit = machine.alloc(0x200)
                seed, first, ticks, opened = check(machine, room, unit, seed, mode, number)
                print(f"{seed[0]:08x} {mode} {first} {ticks} {opened}")


if __name__ == "__main__":
    main()
