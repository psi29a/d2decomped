# SPDX-License-Identifier: GPL-3.0-or-later
"""The warping shrine's monster filter, by game.exe's own FUN_00582750.

    export D2_MPQ_DIR=/path/to/d2
    uv run python shrine_warp_filter.py [--mutation-check]

The filter and what it asks run for real over a planted MonStats / MonStats2
row and monster data; only FUN_006259b0 (a unit's alignment) is hooked. Every
combination of: unit type and mode, the alignments, MonStats2 mWL and Height,
MonStats boss and primeevil, and the monster data's type flags.
"""
# gaps-runs: 0x582750
import itertools
import sys

import emu

FILTER = 0x582750
TABLES = 0x744304
MUTANTS = ("any_mode", "good_passes", "minion_passes", "boss_passes", "no_height")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"shrine_warp_filter: {what}")


def observe(exe=None):
    """Each case with game.exe's answer."""
    e = emu.Emu(exe=exe)
    player, unit, data, tables, stats, stats2 = (e.alloc(0x2000) for _ in range(6))
    e.w32(TABLES, tables)
    e.w32(tables + 0xA78, stats)
    e.w32(tables + 0xA80, 1)
    e.w32(tables + 0xA90, stats2)
    e.w32(tables + 0xA98, 1)
    e.mu.mem_write(stats + 0x18, b"\0\0")                  # MonStatsEx: row 0
    e.w32(data, stats)
    e.w32(unit + 0x14, data)
    aligns = {}
    e.hook(0x6259B0, lambda e: aligns[e.arg(0)], 1)

    for kind, mode, align, walks, height, flags, type_flags in itertools.product(
            (0, 1), (0, 1, 2, 3, 12), (0, 1, 2), (0, 1), (0, 3), (0, 0x40, 0x80, 0xC0), (0, 1, 2, 4, 8, 0x10, 0x20, 0x40)):
        aligns.update({player: 2, unit: align})
        e.w32(unit, kind)
        e.w32(unit + 0x10, mode)
        e.mu.mem_write(stats + 0xC, bytes([flags]))
        e.mu.mem_write(stats2 + 0xF0, bytes([walks << 2]))
        e.mu.mem_write(stats2 + 0xB, bytes([height]))
        e.mu.mem_write(data + 0x16, type_flags.to_bytes(2, "little"))
        yield (kind, mode, align, walks, height, flags, type_flags), e.call(FILTER, ecx=unit, edx=player) & 0xFFFFFFFF


def model(case, mutant=None):
    """The reading, line for line."""
    kind, mode, align, walks, height, flags, type_flags = case
    plain = 0x0F if mutant == "minion_passes" else 0x1F
    return int(kind == 1
               and (align == 0 or (mutant == "good_passes" and align == 1))
               and (mode in (1, 2) or mutant == "any_mode")
               and bool(walks)
               and (height != 0 or mutant == "no_height")
               and (not flags & 0x40 or mutant == "boss_passes")
               and not flags & 0x80
               and not type_flags & plain)


def main():
    """Run the check, with --mutation-check the mutants too."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args not in ([], ["--mutation-check"]):
        sys.exit(__doc__)
    seen = list(observe(exe))
    wrong = [(case, got, model(case)) for case, got in seen if got != model(case)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(seen)} warping shrine filter cases, {sum(got for _case, got in seen)} pass")
    if args:
        for mutant in MUTANTS:
            caught = sum(got != model(case, mutant) for case, got in seen)
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")


if __name__ == "__main__":
    main()
