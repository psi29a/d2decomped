# SPDX-License-Identifier: GPL-3.0-or-later
"""game.exe's monster mode clock as the oracle: the ticks to a mode's action and to its end.

    uv run python mode_end.py [cases] [seed] > ../../tests/mode_end_cases.inc

FUN_005539b0 walks a mode's AnimData record from frame 0 (FUN_00623b10 is 0 for a monster) at the unit's
rate (+0x4c, FUN_00623f50's) and files the action (the first flag byte set, event type 0) and the end
(event type 1) on the ticks the position reaches them. Each case is a made-up record (frames 1..60, one
flag byte or none, at any frame) and a rate (1..512): no game data. A line is
`frames action rate action_tick end_tick`, action -1 for none and its tick -1 when none was filed; the
first line names this script. tests/game/test_mode_end.cpp checks d2d's rules (frame_tick, mode_end_tick)
against each.

Hooked: FUN_00623b10 (the start frame: 0) and FUN_005417d0 (the event queue: it records each event).
"""
import random
import struct
import sys

from unicorn.x86_const import UC_X86_REG_EIP

from emu import RET_MAGIC, Emu


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
    rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 20261206)
    machine = Emu()
    game = machine.alloc(0x200)
    events = []
    machine.hook(0x623b10, lambda emulated: 0, 1)
    machine.hook(0x5417d0, lambda emulated: events.append(tuple(emulated.arg(index) for index in range(4))) or 0, 4)
    unit = machine.alloc(0x200)
    record_at = machine.alloc(160)
    print("// tools/emu/mode_end.py: game.exe's FUN_005539b0 on made-up records, `frames action rate action_tick end_tick`.")
    for _ in range(cases):
        frames = rng.randint(1, 60)
        action = rng.choice((-1, rng.randrange(frames)))
        rate = rng.choice((rng.randint(1, 512), rng.randint(200, 512), rng.randint(1, 60)))
        record = bytearray(160)
        record[:7] = b"XXA1HTH"
        struct.pack_into("<II", record, 8, frames, 256)
        if action >= 0:
            record[16 + action] = 1
        machine.mu.mem_write(record_at, bytes(record))
        machine.mu.mem_write(unit, bytes(0x200))
        machine.w32(unit, 1)
        machine.w32(unit + 0x10, 4)
        machine.w32(unit + 0x48, frames << 8)
        machine.mu.mem_write(unit + 0x4c, struct.pack("<h", rate))
        machine.w32(unit + 0x50, record_at)
        machine.w32(game + 0xa8, 1000)
        events.clear()
        machine.call(0x5539b0, ecx=game, edx=unit, limit=200000)
        assert machine.mu.reg_read(UC_X86_REG_EIP) == RET_MAGIC
        action_ticks = [when - 1000 for kind, when, _, _ in events if kind == 0]
        end_ticks = [when - 1000 for kind, when, _, _ in events if kind == 1]
        assert len(end_ticks) == 1 and len(action_ticks) <= 1, events
        print(f"\"{frames} {action} {rate} {action_ticks[0] if action_ticks else -1} {end_ticks[0]}\",")


if __name__ == "__main__":
    main()
