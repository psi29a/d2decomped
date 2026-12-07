# SPDX-License-Identifier: GPL-3.0-or-later
"""The quest records' leave hooks (+0xc8), as the oracle: what each one
takes the leaver's unit id out of.

    uv run python quest_leave.py > cases.tmp && mv cases.tmp ../../tests/quest_leave_cases.inc

FUN_00543bd0 (0x543c9b: event 10) has FUN_005438e0 call every record's
+0xc8 with ECX the record and EDX the event (+0 the game, +0xc the unit,
whose id is at +0xc). Each hook below is the one its record's init stores
(docs/research/re/quests.md "Leaves"). One probe fills one list (ids 5,
the leaver, 7; its count word 3) in a zeroed record and data block, then
runs the hook: FUN_00545240 and FUN_00545530 run for real; the player-data
lookup (FUN_006221a0), the quest-bit test (FUN_0065c310, answering bit 0
and bit 1 from the case) and the carry test (FUN_00558110 'ice ') are
hooked. Probe 0 fills nothing and reads data +0xd8 (2 before). Prints one
`{hook, probe, bits, carries, removed, d8}` line per run; bits is bit 0 |
bit 1 << 1; removed 1 the leaver out (the swap-in: 5, 7), 0 the list as
it was, 2 changed some other way: the probe's ids lie over another list's
count word the hook works on (Tower's +0x8c list counts at +0x10c). The
file d2d's test_quest_leave reads.
"""
import struct

import emu

# gaps-runs: 00545240 00545530 (the hooks in HOOKS are labels, not function entries)

HOOKS = (0x5901F0, 0x590C10, 0x591A60, 0x592CF0, 0x594BB0, 0x5961C0, 0x5987B0, 0x598980, 0x599A10, 0x599FB0,
         0x59AD40, 0x59BF70, 0x59C6B0, 0x5B7610, 0x5B7FE0, 0x5BA990, 0x5BB400, 0x5BC710, 0x5B3E30, 0x5B6050,
         0x5870D0, 0x587F20, 0x589D20, 0x58B460, 0x58C750, 0x58DCF0)
# (in the record, offset, count word's offset): probe n is PROBES[n - 1].
PROBES = ((True, 0x1C, 0x9C), (False, 0x0, 0x80), (False, 0x14, 0x94), (False, 0x1C, 0x9C), (False, 0x84, 0x104),
          (False, 0x8C, 0x10C), (False, 0x108, 0x188), (False, 0xB4, 0x134), (False, 0x138, 0x1B8),
          (False, 0x0, 0x30), (False, 0x34, 0x64))
LEAVER = 0x63
D8_BEFORE = 2


def main():
    e = emu.Emu()
    assert e.read(0x543C9B, 7) == bytes((0xC7, 0x45, 0xE4, 0x0A, 0, 0, 0)), "no event 10 at 0x543c9b"
    game, record, data, event, unit, pdata = (e.alloc(size) for size in (0x1100, 0x100, 0x200, 0x20, 0x20, 0x40))
    case = {"bits": 0, "carries": 0}
    e.hook(0x6221A0, lambda emu_: pdata, 1)
    e.hook(0x65C310, lambda emu_: (case["bits"] >> emu_.arg(2)) & 1, 3)

    def carry(emu_):
        assert emu_.arg(0) == 0x20656369, "not 'ice '"
        return case["carries"]
    e.hook(0x558110, carry, 1)
    print("// tools/emu/quest_leave.py: {hook, probe (0 none, n PROBES[n - 1]), bits (0 | 1 << 1), carries, removed, data +0xd8 after}")
    for hook in HOOKS:
        for probe in range(len(PROBES) + 1):
            for bits in range(4):
                for carries in range(2):
                    case.update(bits=bits, carries=carries)
                    for base, size in ((record, 0x100), (data, 0x200), (game, 0x1100), (event, 0x20), (unit, 0x20), (pdata, 0x40)):
                        e.mu.mem_write(base, bytes(size))
                    e.w32(record + 4, game)
                    e.w32(record + 0x18, data)
                    e.w32(record + 0xE0, 7)
                    e.w32(pdata + 0x10, pdata)                  # the difficulty-0 flags pointer: any nonzero
                    e.w32(event, game)
                    e.w32(event + 0xC, unit)
                    e.w32(unit + 0xC, LEAVER)
                    if probe == 0:
                        e.w32(data + 0xD8, D8_BEFORE)
                    else:
                        in_record, offset, count_at = PROBES[probe - 1]
                        base = record if in_record else data
                        for index, player in enumerate((5, LEAVER, 7)):
                            e.w32(base + offset + 4 * index, player)
                        e.mu.mem_write(base + count_at, struct.pack("<H", 3))
                    e.call(hook, ecx=record, edx=event)
                    removed = 0
                    if probe:
                        in_record, offset, count_at = PROBES[probe - 1]
                        base = record if in_record else data
                        count = e.r16(base + count_at)
                        ids = [e.r32(base + offset + 4 * index) for index in range(count)]
                        removed = 1 if count == 2 and ids == [5, 7] else 0 if count == 3 and ids == [5, LEAVER, 7] else 2
                    d8 = e.s32(data + 0xD8) if probe == 0 else 0
                    print(f"{{0x{hook:06x}u, {probe}, {bits}, {carries}, {removed}, {d8}}},")


if __name__ == "__main__":
    main()
