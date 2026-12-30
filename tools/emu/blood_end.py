# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004d2d70, a client missile's end, run on game.exe 1.14d's own records of the six blood rows.

    D2_MPQ_DIR=/path/to/game uv run python blood_end.py [--mutation-check]

The table load (FUN_00619300) gives the Missiles records; every row with pCltDoFunc 2 (client do 2,
FUN_004d33e0) is ended with no unit, both as FUN_004d33e0 / a Range run out end it (stack arg 0) and as
FUN_004d30c0's wall does (1). Its callees are hooked and recorded: the end must remove the missile
(FUN_00465ee0), lay nothing (no FUN_004cdba0 missile), ask for no sound but id 0, Sounds.txt's none
(FUN_004b9a00's ECX, FUN_004ca900's EDX) and have no pCltHitFunc (+0xa). --mutation-check gives the record AlwaysExplode (+0x18c), an explosion row (+0x16),
a +0x14 and a +0x12 id in turn, each of which the same check must catch.
"""
import argparse
import struct
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

END = 0x4D2D70
ROWS_AT, COUNT_AT, DATA_TABLES = 0xB64, 0xB6C, 0x744304
RECORD = 0x1A4
CLIENT_DO = 0x8
# Each hooked callee and the stack arguments it pops.
CALLEES = {0x4639D0: 0, 0x4DC210: 2, 0x4B9A00: 3, 0x4CDBA0: 4, 0x4CA900: 0, 0x4BA790: 1, 0x621150: 1,
           0x474470: 0, 0x465EE0: 0, 0x465F00: 0}
HIT_FUNC = 0xA
# The register holding the sound id at each sound callee.
SOUND_ID = {0x4B9A00: UC_X86_REG_ECX, 0x4CA900: UC_X86_REG_EDX}


def record(machine, calls, address):
    """Note a hooked callee, with its sound id for a sound one (None otherwise)."""
    register = SOUND_ID.get(address)
    calls.append((address, None if register is None else machine.mu.reg_read(register)))


def boot():
    """game.exe with its excel tables loaded, the callees recording into the returned list."""
    machine = emu.Emu()
    emu.serve_files(machine)
    machine.crt_init()
    machine.call(0x619300, 0, 1, 1, limit=2_000_000_000, require_return=True)
    calls = []
    player = machine.alloc(0x100)
    for address, popped in CALLEES.items():
        answer = player if address == 0x4639D0 else 0
        machine.hook(address, lambda e, at=address, value=answer: record(e, calls, at) or value, popped)
    return machine, calls


def blood_rows(machine):
    """(row, address) of each Missiles record with pCltDoFunc 2."""
    tables = machine.r32(DATA_TABLES)
    base, count = machine.r32(tables + ROWS_AT), machine.r32(tables + COUNT_AT)
    return [(row, base + row * RECORD) for row in range(count)
            if struct.unpack("<H", machine.read(base + row * RECORD + CLIENT_DO, 2))[0] == 2]


def end(machine, calls, row, wall):
    """FUN_004d2d70 on a fresh missile of `row` with no unit: the callees it reached."""
    path, missile = machine.alloc(0x200), machine.alloc(0x100)
    for offset, value in ((0x0, 3), (0x4, row), (0xC, 7), (0x2C, path)):
        machine.w32(missile + offset, value)
    calls.clear()
    machine.call(END, wall, ecx=missile, edx=0, limit=1_000_000, require_return=True)
    return list(calls)


def failures(machine, calls, rows):
    """Each row and way of ending that does more than remove the missile."""
    bad = []
    for row, address in rows:
        hit_func = struct.unpack("<h", machine.read(address + HIT_FUNC, 2))[0]
        for wall in (0, 1):
            reached = end(machine, calls, row, wall)
            names = [at for at, _ in reached]
            if hit_func > 0 or 0x4CDBA0 in names or any(sound for _, sound in reached) or names.count(0x465EE0) != 1:
                bad.append((row, wall, [hex(at) for at in names]))
    return bad


def main():
    """Run the check, and its mutants when asked."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    machine, calls = boot()
    rows = blood_rows(machine)
    if len(rows) != 6:
        sys.exit(f"blood_end: {len(rows)} rows with pCltDoFunc 2, expected 6")
    bad = failures(machine, calls, rows)
    if bad:
        sys.exit(f"blood_end: {len(bad)} ends lay something: {bad}")
    print(f"ok: {len(rows)} blood rows x 2 ways of ending remove the missile and lay nothing")
    if not args.mutation_check:
        return
    mutants = {"AlwaysExplode with an explosion row": ((0x18C, b"\x01"), (0x16, struct.pack("<h", rows[0][0]))),
               "a +0x14 id": ((0x18C, b"\x01"), (0x14, struct.pack("<h", 1))),
               "a +0x12 id": ((0x12, struct.pack("<h", 1)),)}
    for name, writes in mutants.items():
        saved = [(address, machine.read(address, RECORD)) for _, address in rows]
        for _, address in rows:
            for offset, value in writes:
                machine.mu.mem_write(address + offset, value)
        caught = failures(machine, calls, rows)
        for address, record in saved:
            machine.mu.mem_write(address, record)
        if not caught:
            sys.exit(f"blood_end: mutant not caught: {name}")
        print(f"caught: {name} ({len(caught)} ends)")


if __name__ == "__main__":
    main()
