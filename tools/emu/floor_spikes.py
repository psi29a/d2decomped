# SPDX-License-Identifier: GPL-3.0-or-later
"""Floor spike traps' event 3 (FUN_005818b0) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python floor_spikes.py
    .venv/bin/python floor_spikes.py inc --out ../../tests/floor_spikes_cases.inc

# gaps-runs: 005818b0

Runs the real function in each state (object data +4: 0, 1, 2) and mode, with a
room list of players and others. Hooked: the room (FUN_00620bb0), the
spot (FUN_00620870), the distance (FUN_006416d0), a unit event (FUN_00553380), the
blast (FUN_005dfa00), the mode (FUN_00624690), the objects row (FUN_00640e90:
FrameCnt1 30 << 8 at +0xdc) and the next event (FUN_005417d0). Only
players not dead (mode 0x11) and under 1 subtile off are touched: state 0 gives
each unit event 0, state 1 the blast. The .inc: state, mode, how many are
touched; then the state, the mode set (-1 none) and the frames to the next.
"""
import argparse

import emu

EVENT, FRAME, FRAMES_OP = 0x5818B0, 1000, 30
UNIT_ROOM, UNIT_POS, OBJECTS_ROW = 0x620BB0, 0x620870, 0x640E90


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", choices=("print", "inc"), default="print")
    parser.add_argument("--out")
    options = parser.parse_args()
    machine = emu.Emu()
    game, trap, data, room, row = (machine.alloc(0x200) for _ in range(5))
    units = [machine.alloc(0x100) for _ in range(5)]
    events, struck, modes, queued, near = [], [], [], [], {}
    machine.hook(UNIT_ROOM, lambda e: room, 1)
    machine.hook(UNIT_POS, lambda e: 0, 2)
    machine.hook(OBJECTS_ROW, lambda e: row, 1)
    machine.hook(0x6416D0, lambda e: near[e.arg(1)], 2)
    machine.hook(0x553380, lambda e: events.append(e.arg(0)) or 0, 1)
    machine.hook(0x5DFA00, lambda e: struck.append(e.arg(0)) or 0, 2)
    machine.hook(0x624690, lambda e: modes.append(e.arg(1)) or 0, 2)
    machine.hook(0x5417D0, lambda e: queued.append((e.arg(0), e.arg(1) - FRAME)) or 0, 4)
    machine.w32(game + 0xA8, FRAME)
    machine.w32(trap, 2)
    machine.w32(trap + 0x14, data)
    machine.w32(row + 0xDC, FRAMES_OP << 8)
    lines = "// Stock game.exe 1.14d, FUN_005818b0; tools/emu/floor_spikes.py inc.\n// state, mode, players on it; the state after, the mode set (-1 none), frames to the next\n"
    # each unit: type, mode, distance
    crowds = ((), ((0, 1, 1),), ((0, 0x11, 0),), ((1, 1, 0),), ((0, 1, 0),), ((0, 2, 0), (1, 1, 0), (0, 1, 0), (0, 1, 5)))
    for state in (0, 1, 2):
        for mode in (0, 1, 2):
            for crowd in crowds:
                for seen in (events, struck, modes, queued):
                    seen.clear()
                near.clear()
                machine.w32(room + 0x74, units[0] if crowd else 0)
                for index, (unit_type, unit_mode, distance) in enumerate(crowd):
                    machine.w32(units[index], unit_type)
                    machine.w32(units[index] + 0x10, unit_mode)
                    machine.w32(units[index] + 0xE8, units[index + 1] if index + 1 < len(crowd) else 0)
                    near[units[index]] = distance
                machine.w32(trap + 0x10, mode)
                machine.mu.mem_write(data + 4, bytes((state,)))
                machine.call(EVENT, ecx=game, edx=trap)
                touched = sum(unit_type == 0 and unit_mode != 0x11 and distance < 1 for unit_type, unit_mode, distance in crowd)
                assert len(events) == (touched if state == 0 else 0) and len(struck) == (touched if state == 1 else 0)
                assert len(queued) == 1 and queued[0][0] == 3 and len(modes) <= 1
                after = machine.read(data + 4, 1)[0]
                lines += f"    {{ {state}, {mode}, {touched}, {after}, {modes[0] if modes else -1}, {queued[0][1]} }},\n"
    if options.mode == "inc":
        with open(options.out, "w", encoding="utf-8") as out:
            out.write(lines)
        print(f"{lines.count(chr(10)) - 2} cases -> {options.out}")
    else:
        print(lines, end="")


if __name__ == "__main__":
    main()
