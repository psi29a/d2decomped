# SPDX-License-Identifier: GPL-3.0-or-later
"""The quest lines and jingles unit sound events play, by game.exe's own client.

    export D2_MPQ_DIR=/path/to/d2 D2_BUILD=/path/to/build
    uv run python quest_music_events.py [--mutation-check]

FUN_004cb9c0 runs for real on the local player, an Amazon, for every unit event
0x21..0x53, with the sequence's start (FUN_004dcd40) and the sound calls
hooked. Each event that starts a sequence is compared with its row of
components/rules/quests/quest_music.hpp, and each line's sound row is named
from Sounds.txt.
"""
import argparse
import re
from pathlib import Path

import emu

HEADER = Path(__file__).resolve().parents[2] / "components/rules/quests/quest_music.hpp"
ROW = re.compile(r'\{ (0x\w+), "(\w*)", (\w+), (\w+), (\w+), (true|false), (true|false) \}')
# The defeats of act 5's bosses, by event: the Sounds.txt line, after the class.
ACT5 = {0x50: "act5_defeat_overseer", 0x52: "act5_defeat_nihlathak", 0x53: "act5_defeat_baal"}


def sequences(exe=None, mutant=None):
    """event -> (jingle row name, its delay, back, line delay, speaks, from_block), and event -> line name."""
    e = emu.Emu(exe=exe)
    names = [row.split("\t")[0] for row in e.mpq_file("data\\global\\excel\\Sounds.txt").decode("latin-1").split("\r\n")][1:]
    unit = e.alloc(0x200)
    started, spoken = [], []

    def start(e):
        """FUN_004dcd40 (ECX jingle, EDX delay; back, from_block, line, line delay, speaks)."""
        started.append((e.mu.reg_read(emu.UC_X86_REG_ECX), e.mu.reg_read(emu.UC_X86_REG_EDX), *(e.arg(i) for i in range(5))))
        return 0

    def play(e):
        """FUN_004b9a00 (ECX sound, EDX unit)."""
        spoken.append(e.mu.reg_read(emu.UC_X86_REG_ECX))
        return 0

    e.hook(0x4DCD40, start, 5)
    e.hook(0x4B9A00, play, 3)
    e.hook(0x463DD0, lambda e: unit, 0)
    e.hook(0x463DF0, lambda e: 0, 0)
    e.hook(0x4B9E90, lambda e: 0, 0)
    e.hook(0x4B9CA0, lambda e: 0, 0)
    e.hook(0x4A0200, lambda e: 0, 0)
    rows, lines = {}, {}
    for event in range(0x21, 0x54):
        started.clear()
        spoken.clear()
        e.call(0x4CB9C0, ecx=unit, edx=event + 1 if mutant == "next_event" else event)
        if started:
            jingle, delay, back, from_block, line, line_at, speaks = started[0]
            rows[event] = (names[jingle] if jingle else "", delay, back, line_at, bool(speaks), bool(from_block))
            lines[event] = names[line] if speaks else None
    return rows, lines


def check(exe=None, mutant=None):
    """What differs from the header's rows and act 5's line names."""
    table = {int(event, 0): (jingle, int(at, 0), int(back, 0), int(line_at, 0), speaks == "true", from_block == "true")
             for event, jingle, at, back, line_at, speaks, from_block in ROW.findall(HEADER.read_text())}
    rows, lines = sequences(exe, mutant)
    if mutant == "row_dropped":
        del table[0x50]
    wrong = [f"event {event:#x}: game.exe {rows.get(event)}, d2d {table.get(event)}"
             for event in sorted(set(rows) | (set(table) - {0})) if rows.get(event) != table.get(event)]
    wrong += [f"event {event:#x}: line {lines.get(event)}" for event, line in ACT5.items() if lines.get(event) != f"amazon_{line}"]
    return wrong, len(rows)


def main():
    """Compare, then run the mutants."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", help="game.exe 1.14d")
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    wrong, count = check(options.exe)
    if wrong:
        raise SystemExit("quest_music_events:\n" + "\n".join(wrong))
    print(f"ok: {count} event sequences")
    if options.mutation_check:
        for mutant in ("next_event", "row_dropped"):
            caught, _ = check(options.exe, mutant)
            if not caught:
                raise SystemExit(f"quest_music_events: mutant {mutant} was not caught")
            print(f"caught: {mutant}: {len(caught)} differences")


if __name__ == "__main__":
    main()
