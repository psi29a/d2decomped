# SPDX-License-Identifier: GPL-3.0-or-later
r"""Whether a monster's path has reached its target, on game.exe 1.14d.

    cd tools/emu && .venv/bin/python path_target_reached.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00650540

FUN_00650540 (`0x650540..0x650589`, 76 bytes, one stack word, `RET 4`)
is called once, from `FUN_00649210` at `0x64926f`:

- The path is the dword at `unit + 0x2c`; a null path returns 1.
- With a target at `path + 0x58`, `FUN_00641530(target, unit)` gives
  the distance; at or below (signed) the stop byte at `path + 0x93`
  it returns 1. A null target skips this test.
- Otherwise the words at `path + 2` and `path + 0x10` (current x and
  end x) and at `path + 6` and `path + 0x12` (current y and end y)
  must all match; any difference returns 0, and matching returns 1.

## The oracle

`FUN_00650540` runs as game.exe wrote it; only the distance callee
`FUN_00641530` (two stack words) is hooked, returning a scripted
distance and logging its arguments. Fixed cases cover a null path, a
null target, the stop byte from both sides, and the end words
matching and differing; random cases re-roll the path fields and the
distance. `--mutation-check` plants defects in the model:
`stop_distance_exclusive`, `end_coords_ignored`,
`target_gate_dropped`, `null_path_returns_zero`,
`distance_args_swapped` and `stop_byte_wrong`.

No MPQs are read. `path_dynamic.py` only hooked `FUN_00650540`; this
oracle runs it for real.
"""
import argparse
import random
import struct
from pathlib import Path

import checked_emu
import emu

FUNC = 0x650540                  # whether the path reached its target
DISTANCE = 0x641530              # distance between two units (2 stack words)


def _u32(value):
    return value & 0xFFFFFFFF


def _s32(value):
    return value - 0x100000000 if value & 0x80000000 else value


def expected(case, mutation=None):
    """(distance calls, return value) the model predicts."""
    calls = []
    if case["path"] == 0:
        return calls, 0 if mutation == "null_path_returns_zero" else 1
    if case["target"] != 0 or mutation == "target_gate_dropped":
        calls.append((case["unit"], case["target"]) if mutation == "distance_args_swapped"
                     else (case["target"], case["unit"]))
        stop = case["stop_next"] if mutation == "stop_byte_wrong" else case["stop"]
        if mutation == "stop_distance_exclusive":
            reached = _s32(case["distance"]) < stop
        else:
            reached = _s32(case["distance"]) <= stop
        if reached:
            return calls, 1
    if mutation == "end_coords_ignored":
        return calls, 1
    if case["cur_x"] != case["end_x"] or case["cur_y"] != case["end_y"]:
        return calls, 0
    return calls, 1


class Rig:
    """One emulated game.exe with the distance callee hooked."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.unit = self.machine.alloc(0x100)
        self.path = self.machine.alloc(0x200)
        self.target = self.machine.alloc(0x100)
        self.calls = []
        self.distance_result = 0

        def distance(current):
            self.calls.append((current.arg(0), current.arg(1)))
            return self.distance_result

        self.machine.hook(DISTANCE, distance, 2)


def fixed_cases():
    """Null path and target, the stop byte from both sides, end words."""
    return [
        {"path": 0, "target": 0x4000, "distance": 0, "stop": 3, "stop_next": 3,
         "cur_x": 1, "end_x": 2, "cur_y": 5, "end_y": 5},
        {"path": 0x5000, "target": 0, "distance": 0, "stop": 3, "stop_next": 3,
         "cur_x": 1, "end_x": 1, "cur_y": 5, "end_y": 5},
        {"path": 0x5000, "target": 0, "distance": 0, "stop": 3, "stop_next": 3,
         "cur_x": 1, "end_x": 2, "cur_y": 5, "end_y": 5},
        {"path": 0x5000, "target": 0x4000, "distance": 3, "stop": 3, "stop_next": 9,
         "cur_x": 1, "end_x": 2, "cur_y": 5, "end_y": 5},
        {"path": 0x5000, "target": 0x4000, "distance": 4, "stop": 3, "stop_next": 3,
         "cur_x": 1, "end_x": 1, "cur_y": 5, "end_y": 5},
        {"path": 0x5000, "target": 0x4000, "distance": -1, "stop": 3, "stop_next": 3,
         "cur_x": 1, "end_x": 2, "cur_y": 5, "end_y": 5},
        {"path": 0x5000, "target": 0x4000, "distance": 4, "stop": 3, "stop_next": 3,
         "cur_x": 1, "end_x": 1, "cur_y": 5, "end_y": 6},
        {"path": 0x5000, "target": 0x4000, "distance": 5, "stop": 3, "stop_next": 9,
         "cur_x": 1, "end_x": 2, "cur_y": 5, "end_y": 5},
    ]


def random_case(rng):
    return {"path": rng.choice((0, 0x5000, 0x6000)),
            "target": rng.choice((0, 0x4000, 0x7000)),
            "distance": rng.choice((0, 1, 3, 4, 10, -1, 255, rng.randrange(-3, 300))),
            "stop": rng.randrange(256), "stop_next": rng.randrange(256),
            "cur_x": rng.choice((1, 2, 3)), "end_x": rng.choice((1, 2, 3)),
            "cur_y": rng.choice((5, 6, 7)), "end_y": rng.choice((5, 6, 7))}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        one = dict(one, unit=rig.unit, target_addr=rig.target if one["target"] else 0)
        machine = rig.machine
        machine.w32(rig.unit + 0x2C, rig.path if one["path"] else 0)
        machine.w32(rig.path + 0x58, rig.target if one["target"] else 0)
        machine.mu.mem_write(rig.path + 0x93, bytes([one["stop"], one["stop_next"]]))
        for offset, value in ((2, one["cur_x"]), (6, one["cur_y"]),
                              (0x10, one["end_x"]), (0x12, one["end_y"])):
            machine.mu.mem_write(rig.path + offset, struct.pack("<H", value & 0xFFFF))
        rig.distance_result = _u32(one["distance"])
        rig.calls.clear()
        got = _u32(machine.call(FUNC, rig.unit))
        want = expected(dict(one, target=one["target_addr"]), mutation)
        if (rig.calls, got) != want:
            return (f"case {number}: {one} gives ({rig.calls}, {got}), "
                    f"the model says {want}")
    return None


MUTATIONS = [
    "stop_distance_exclusive",  # distance == stop byte is not reached
    "end_coords_ignored",       # any distance past the stop byte is reached
    "target_gate_dropped",      # the distance is asked with a null target
    "null_path_returns_zero",   # a null path is not reached
    "distance_args_swapped",    # the distance is asked (unit, target)
    "stop_byte_wrong",          # the byte at +0x94 is the stop distance
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    rig = Rig(exe)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    total = max(args.count, len(fixed_cases()))
    print(f"ok: {total} FUN_{FUNC:08x} path target reached cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
