# SPDX-License-Identifier: GPL-3.0-or-later
"""A monster mode whose AnimData record has no event frame files no action.

uv run python mode_no_marker.py

FUN_005539b0 walks a mode's animation at the unit's rate and files a type-0
event (the mode's action, FUN_005a7ba0) for each marker of flag 1, 2 or 4 it
reaches (council-s1.md). This runs it on every monster attack and skill
record of the install's data\\global\\animdata.d2 (modes A1, A2, SC, S1..S4)
with no marker, at three game ticks and three rates, and checks it files no
type-0 event; then on one record that has a marker (ZMA1HTH), which must file
one. It prints the marker-less records and `PASS`, or the first failure. A
record with no type-0 event never runs its mode's do (FUN_005a8030, the end,
runs none): ai.cpp `action_due_ms`.
"""
import struct
import sys

from unicorn.x86_const import UC_X86_REG_EIP

from emu import RET_MAGIC, Emu, mpq_cache

MODES = {"A1": 4, "A2": 5, "SC": 7, "S1": 8, "S2": 9, "S3": 10, "S4": 11}


def records():
    blob = mpq_cache().read("data\\global\\animdata.d2")
    offset = 0
    while offset + 4 <= len(blob):
        count = struct.unpack_from("<I", blob, offset)[0]
        offset += 4
        if offset + count * 160 > len(blob):
            raise SystemExit("animdata.d2 is cut short")
        for _ in range(count):
            yield blob[offset:offset + 160]
            offset += 160


def actions(machine, game, record, mode, now, rate):
    frames = struct.unpack_from("<I", record, 8)[0]
    unit = machine.alloc(0x200)
    machine.w32(unit, 1)
    machine.w32(unit + 0x10, mode)
    machine.w32(unit + 0x48, frames << 8)
    machine.mu.mem_write(unit + 0x4c, struct.pack("<h", rate))
    machine.w32(unit + 0x50, machine.put(record))
    machine.w32(game + 0xa8, now)
    filed.clear()
    machine.call(0x5539b0, ecx=game, edx=unit, limit=100000)
    if machine.mu.reg_read(UC_X86_REG_EIP) != RET_MAGIC:
        raise SystemExit(f"FUN_005539b0 did not return on {record[:7]!r}")
    return [event for event in filed if event[0] == 0]


filed = []


def main():
    machine = Emu()
    game = machine.alloc(0x200)
    machine.hook(0x623b10, lambda emulated: 0, 1)   # the starting frame: 0 for a monster
    machine.hook(0x5417d0, lambda emulated: filed.append(tuple(emulated.arg(index) for index in range(4))) or 0, 4)
    bare, control = [], None
    for record in records():
        name = record[:8].split(b"\0", 1)[0].decode("latin-1").upper()
        if len(name) != 7 or name[2:4] not in MODES:
            continue
        marked = any(record[16:16 + 144])
        if name == "ZMA1HTH":
            control = record
        if not marked:
            bare.append((name, record))
    if control is None:
        raise SystemExit("no ZMA1HTH record (the control)")
    cases = 0
    for name, record in bare:
        for now in (0, 1, 1000):
            for rate in (128, 256, 512):
                found = actions(machine, game, record, MODES[name[2:4]], now, rate)
                if found:
                    raise SystemExit(f"FAIL: {name} at tick {now}, rate {rate} filed {found}")
                cases += 1
    if not actions(machine, game, control, MODES["A1"], 1000, 256):
        raise SystemExit("FAIL: the control ZMA1HTH filed no action")
    print("marker-less:", " ".join(name for name, _ in bare))
    print(f"PASS: {len(bare)} records, {cases} runs, no action filed; the control's filed one")
    return 0


if __name__ == "__main__":
    sys.exit(main())
