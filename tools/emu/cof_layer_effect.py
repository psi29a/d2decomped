# SPDX-License-Identifier: GPL-3.0-or-later
r"""A COF layer's draw effect, on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python cof_layer_effect.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004db140

FUN_004db140 (`0x4db140..0x4db17f`, 64 bytes, fastcall ECX header, EDX
layer id, plain `RET`) is called once, from `FUN_00470ec0` at `0x4712d0`,
when a layer is transparent:

- A null header, or a layer id at or above 16 (signed, so a negative id
  is looked up in the sense that it never matches), gives 5.
- Otherwise it scans the header's `count` layer records of 9 bytes from
  `+0x1c` and returns byte `+4` (the draw effect) of the first record
  whose byte 0 is the id; no match gives 5.

This is the fourth of the GfxUtil layer lookups (`FUN_004db050` byte 3,
`FUN_004db090` byte 1, `FUN_004db0d0` byte 2), with a default of 5
instead of 0.

## The oracle

The function runs as game.exe wrote it; it touches no callee, so nothing
is hooked. Fixed cases cover a null header, a zero count, ids at and
above the bound, first and duplicate matches, and an absent layer;
random cases re-roll all of it. `--mutation-check` plants defects in
the model: `default_wrong`, `guard_dropped`, `byte_wrong`,
`last_match` and `count_plus_one`.

No MPQs are read. `cof_effects.py` only mentioned `FUN_004db140` in its
docstring; this oracle runs it for real.
"""
import argparse
import random
from pathlib import Path

import checked_emu
import emu

FUNC = 0x4DB140                  # the layer draw effect
HEADER = 0x1C                    # layer records start here
RECORD = 9                       # bytes per layer record
DEFAULT = 5


def _u32(value):
    return value & 0xFFFFFFFF


def _s32(value):
    return value - 0x100000000 if value & 0x80000000 else value


def expected(case, mutation=None):
    """The first matching record's byte +4, or the default."""
    records, count, layer_id = case["records"], case["count"], case["layer_id"]
    if not case["header"]:
        return 0 if mutation == "default_wrong" else DEFAULT
    if _s32(layer_id) >= 0x10 and mutation != "guard_dropped":
        return 0 if mutation == "default_wrong" else DEFAULT
    scan = count + 1 if mutation == "count_plus_one" else count
    found = [record for record in records[:scan] if record[0] == layer_id]
    if not found:
        return 0 if mutation == "default_wrong" else DEFAULT
    record = found[-1] if mutation == "last_match" else found[0]
    return record[2] if mutation == "byte_wrong" else record[1]


def fixed_cases():
    """The bound, the first match, duplicates and the absent layer."""
    def case(records, layer_id, count=None, header=True):
        return {"records": records, "layer_id": layer_id,
                "count": len(records) if count is None else count, "header": header}

    return [
        case([(1, 2, 0), (2, 3, 0)], 1),                    # first record
        case([(1, 2, 0), (2, 3, 0)], 2),                    # second record
        case([(1, 2, 0), (2, 3, 0)], 7),                    # absent: default
        case([(1, 2, 0), (1, 4, 0)], 1),                    # duplicate: first wins
        case([(1, 2, 0)], 16),                              # at the bound
        case([(16, 3, 0)], 16),                             # a record at the bound is not found
        case([(1, 2, 0)], -1),                              # negative id
        case([(1, 2, 0)], 0xFFFFFFFF),                      # -1 as a dword
        case([], 0),                                        # zero count
        case([(1, 2, 0)], 1, header=False),                 # null header
        case([(1, 255, 0)], 1),                             # effect byte 255
        case([(1, 2, 9)], 1),                               # byte +4, not +3
        case([(1, 2, 0), (2, 3, 0)], 2, count=1),           # second record out of count
    ]


def random_case(rng):
    records = [(rng.choice((0, 1, 2, 5, 7, 15, 16, 0x80, 0xFF)), rng.randrange(256),
                rng.randrange(256)) for _ in range(rng.choice((0, 1, 3, 8, 16, 20)))]
    return {"records": records, "layer_id": rng.choice((0, 1, 2, 5, 7, 15, 16, 0x80, 0xFF,
                                                       0x103, 0xFFFFFF05, 0x7FFFFFFF, 0xFFFFFFFF)),
            "count": len(records), "header": rng.random() >= 0.1}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        machine = rig.machine
        if one["header"]:
            header = rig.header
            machine.mu.mem_write(header, bytes([one["count"]]) + b"\0" * (HEADER - 1))
            for slot in range(20):
                record = one["records"][slot] if slot < len(one["records"]) else (0, 0, 0)
                machine.mu.mem_write(header + HEADER + RECORD * slot,
                                  bytes([record[0], 0, 0, record[2], record[1], 0, 0, 0, 0]))
            got = machine.call(FUNC, ecx=header, edx=_u32(one["layer_id"]))
        else:
            got = machine.call(FUNC, ecx=0, edx=_u32(one["layer_id"]))
        want = expected(one, mutation)
        if got != want:
            return (f"case {number}: layer {one['layer_id']:#x} in {one['records']} "
                    f"(count {one['count']}, header {one['header']}) gives {got}, the model says {want}")
    return None


MUTATIONS = [
    "default_wrong",     # 0 where the layer is absent, instead of 5
    "guard_dropped",     # ids at or above 16 are looked up
    "byte_wrong",        # byte +3 is returned instead of byte +4
    "last_match",        # the last duplicate wins instead of the first
    "count_plus_one",    # one record past the count is scanned
]


class Rig:
    """One emulated game.exe with a spare header block for FUN_004db140."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.header = self.machine.alloc(0x200)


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
    print(f"ok: {total} FUN_{FUNC:08x} COF layer draw effect cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
