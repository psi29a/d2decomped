# SPDX-License-Identifier: GPL-3.0-or-later
"""Run game.exe's own "is the player busy" test and the movie flag's clear.

    uv run python player_busy.py [--exe /path/to/Game.exe] [--mutation-check]

FUN_00535060 (ECX unit) for real, with FUN_00554100 (the interaction fields)
for real too: 0 for a null unit or a unit whose first word isn't 0 (not a
player); 1 when the interaction byte at +0x6c is set or the inventory at +0x60
holds a cursor item (FUN_0063c1e0); else the player data's +0x4c, the movie
flag. FUN_005350b0 (ECX unit) sets +0x4c to 0, the C->S 0x48 handler's step
(FUN_0054c590), and is fatal (line 0x1c7) when it was 0 already. Hooked:
FUN_006221a0 (player data), FUN_0063c1e0 (cursor item), the fatal path
FUN_00408090 / FUN_00408a60 / FUN_00681e09. d2d is not compared: its
World::player_busy (components/game/world/busy.cpp) is checked by
tests/game/test_talk_gate.cpp.

`--mutation-check` patches one instruction of each function in a fresh emulator
and requires its check to fail.
"""
import argparse
import sys

import emu

if not __debug__:
    sys.exit("player_busy.py requires assertions; do not use python -O")

CALL_LIMIT = 100000      # instruction cap so a looping mutation fails instead of hanging


class Fatal(Exception):
    """Raised by the hooked fatal exit so a guard failure ends the call."""


def check_busy(engine):
    """FUN_00535060: null and non-player 0; interaction or cursor item 1; else the flag word."""
    unit = engine.alloc(0x100)
    data = engine.alloc(0x100)
    held_item = 0
    asked = []

    def cursor(machine):
        """FUN_0063c1e0 stand-in: record the inventory it was asked and answer the case's item."""
        asked.append(("cursor", machine.arg(0)))
        return held_item

    def player_data(machine):
        """FUN_006221a0 stand-in: record the unit and answer the player data."""
        asked.append(("data", machine.arg(0)))
        return data

    engine.hook(0x63C1E0, cursor, 1)
    engine.hook(0x6221A0, player_data, 1)
    inventory = 0x24681357
    cases = 0
    assert engine.call(0x535060, ecx=0, limit=CALL_LIMIT) == 0
    assert asked == [], asked
    cases += 1
    for unit_type in (1, 2, 4, 0xFFFFFFFF):
        engine.w32(unit, unit_type)
        engine.w32(data + 0x4C, 1)
        engine.mu.mem_write(unit + 0x6C, b"\x01")
        assert engine.call(0x535060, ecx=unit, limit=CALL_LIMIT) == 0, unit_type
        cases += 1
    assert asked == [], asked
    engine.w32(unit, 0)
    engine.w32(unit + 0x60, inventory)
    for flag in (0, 1, 2, 0xFF):
        for held_item in (0, 0x7777):
            for movie in (0, 1, 2, 0x80000000):
                engine.mu.mem_write(unit + 0x6C, bytes((flag,)))
                engine.w32(data + 0x4C, movie)
                asked.clear()
                got = engine.call(0x535060, ecx=unit, limit=CALL_LIMIT)
                if flag:
                    assert got == 1 and asked == [], (flag, held_item, movie, got, asked)
                elif held_item:
                    assert got == 1 and asked == [("cursor", inventory)], (flag, held_item, movie, got, asked)
                else:
                    assert got == movie and asked == [("cursor", inventory), ("data", unit)], (flag, held_item, movie, got, asked)
                cases += 1
    return cases


def check_clear(engine):
    """FUN_005350b0 clears +0x4c, and a flag already 0 is fatal with line 0x1c7."""
    unit = engine.alloc(0x100)
    data = engine.alloc(0x100)
    fatal = []

    def player_data(machine):
        """FUN_006221a0 stand-in: answer the player data."""
        return data

    def message(machine):
        """FUN_00408090 stand-in: remember the assert line."""
        fatal.append(machine.arg(0))
        return machine.arg(0)

    def die(machine):
        """FUN_00408a60 stand-in: record the call and end the emulated call."""
        fatal.append(("report", machine.arg(1)))
        raise Fatal

    engine.hook(0x6221A0, player_data, 1)
    engine.hook(0x408090, message, 1)
    engine.hook(0x408A60, die, 0)
    engine.hook(0x681E09, lambda machine: (_ for _ in ()).throw(Fatal), 1)
    cases = 0
    for flag in (1, 2, 0x80000000, 0xFFFFFFFF):
        engine.w32(data + 0x4C, flag)
        engine.call(0x5350B0, ecx=unit, limit=CALL_LIMIT)
        assert engine.r32(data + 0x4C) == 0 and not fatal, (flag, fatal)
        cases += 1
    engine.w32(data + 0x4C, 0)
    try:
        engine.call(0x5350B0, ecx=unit, limit=CALL_LIMIT)
    except Fatal:
        pass
    else:
        raise AssertionError("an already clear flag was not fatal")
    assert fatal == [0x1C7, ("report", 0x1C7)], fatal
    return cases + 1


CHECKS = (
    ("FUN_00535060", check_busy),
    ("FUN_005350b0", check_clear),
)

# One real defect per function: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_00535060": ((0x53506D, b"\x83\x3e\x00", b"\x83\x3e\x01"),     # cmp [esi], 0 -> 1: player word
                     (0x535084, b"\xb8\x01\x00\x00\x00", b"\xb8\x02\x00\x00\x00"),   # busy answers 2
                     (0x5350A1, b"\x8b\x40\x4c", b"\x8b\x40\x50"),    # the movie flag read at +0x50
                     (0x535099, b"\x75", b"\x74")),                    # cursor item inverted
    "FUN_005350b0": ((0x5350DB, b"\xc7\x40\x4c\x00\x00\x00\x00", b"\xc7\x40\x4c\x01\x00\x00\x00"),
                     (0x5350BA, b"\x75", b"\x74")),
}


def run_check(executable, check, patches=()):
    """Run one check in a fresh emulator after applying byte patches; return its case count."""
    engine = emu.Emu(exe=executable)
    for address, _, broken in patches:
        engine.mu.mem_write(address, broken)
        engine.mu.ctl_remove_cache(address, address + len(broken))
    return check(engine)


def main():
    """Run every check, or with --mutation-check require each patched function to fail."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", default=None, help="local game.exe 1.14d (default: D2_MPQ_DIR/bin/game.exe)")
    parser.add_argument("--mutation-check", action="store_true", help="require every patched function to fail")
    options = parser.parse_args()
    if not options.mutation_check:
        total = 0
        for name, check in CHECKS:
            cases = run_check(options.exe, check)
            total += cases
            print(f"ok: {name}: {cases} cases")
        print(f"ok: {total} cases over {len(CHECKS)} functions")
        return
    caught = 0
    pristine = emu.Emu(exe=options.exe)
    for name, check in CHECKS:
        for address, original, _ in MUTATIONS[name]:
            assert pristine.read(address, len(original)) == original, hex(address)
        for patch in MUTATIONS[name]:
            try:
                run_check(options.exe, check, (patch,))
            except (AssertionError, RuntimeError, Fatal):
                caught += 1
                print(f"mutation {name} @{patch[0]:x}: caught")
            except SystemExit as stop:
                if str(stop).startswith("emu:"):
                    raise SystemExit(f"mutation {name} @{patch[0]:x}: emulator fault, not a check failure: {stop}") from None
                caught += 1
                print(f"mutation {name} @{patch[0]:x}: caught")
            else:
                raise SystemExit(f"mutation {name} @{patch[0]:x}: NOT caught")
    print(f"ok: {caught} mutations caught")


if __name__ == "__main__":
    main()
