# SPDX-License-Identifier: GPL-3.0-or-later
r"""Loading the skill-tree back art into its class slot, on game.exe 1.14d.

    cd tools/emu && .venv/bin/python skltree_back_load.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004aa920

FUN_004aa920 (`0x4aa920..0x4aa971`, 83 bytes, no arguments, plain
`RET`) is called once, from `FUN_00453d90` at `0x453d9a`:

- The class is the byte at `0x7a0522`. The slot address
  `0x724bf0 + class * 0x22` is first tested as `+4`:
  `0x724bf4 + class * 0x22 == 0` would take the fatal path, line
  `0x88`, but a byte class makes the sum at most `0x724bf4 + 255 *
  0x22`, so the fatal path never runs.
- `FUN_004520c0` (`ui_dc6_load`) is then called with ECX still
  holding that `+4` address, and its answer is stored at the slot
  `0x724bf0 + class * 0x22`.

## The oracle

`FUN_004aa920` runs as game.exe wrote it; only `FUN_004520c0` (plain
`RET`) is hooked, logging the ECX it is handed and returning a
scripted cel pointer. The table is filled with sentinels first, so
the oracle checks that exactly one slot changes. Fixed cases cover
class 0, a middle class and class 255; random cases re-roll the
class and the loaded value. `--mutation-check` plants defects in the
model: `store_base_wrong`, `stride_wrong`, `load_ecx_wrong`,
`value_from_class` and `load_skipped`.

No MPQs are read. `ui_state.py` only stubbed `FUN_004aa920`; this
oracle runs it for real.
"""
import argparse
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import checked_emu
import emu

FUNC = 0x4AA920                  # the skltree back load
LOAD = 0x4520C0                  # ui_dc6_load (plain RET)
CLASS_ADDR = 0x7A0522            # the class byte
TABLE = 0x724BF0                 # the class slots, stride 0x22
STRIDE = 0x22
SENTINEL = 0xDEAD0000


def _u32(value):
    return value & 0xFFFFFFFF


def expected(case, mutation=None):
    """(load calls, slot index, stored value) the model predicts."""
    slot = TABLE + case["class"] * (0x20 if mutation == "stride_wrong" else STRIDE)
    if mutation == "store_base_wrong":
        slot += 4
    calls = [] if mutation == "load_skipped" else [slot + 4 if mutation != "load_ecx_wrong" else TABLE + case["class"] * STRIDE]
    value = case["class"] if mutation == "value_from_class" else (0 if mutation == "load_skipped" else case["loaded"])
    return calls, slot, _u32(value)


class Rig:
    """One emulated game.exe with the load callee hooked."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.calls = []
        self.loaded_result = 0

        def load(current):
            self.calls.append(_u32(current.mu.reg_read(UC_X86_REG_ECX)))
            return self.loaded_result

        self.machine.hook(LOAD, load, 0)


def fixed_cases():
    """Class 0, a middle class and class 255."""
    return [
        {"class": 0, "loaded": 0x11111111},
        {"class": 5, "loaded": 0x22222222},
        {"class": 255, "loaded": 0x33333333},
        {"class": 1, "loaded": 0},
    ]


def random_case(rng):
    return {"class": rng.randrange(256), "loaded": rng.getrandbits(32)}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        machine = rig.machine
        machine.mu.mem_write(CLASS_ADDR, bytes([one["class"]]))
        for index in range(256):
            machine.w32(TABLE + index * STRIDE, SENTINEL + index)
        rig.loaded_result = _u32(one["loaded"])
        rig.calls.clear()
        machine.call(FUNC)
        changed = [(TABLE + index * STRIDE, machine.r32(TABLE + index * STRIDE))
                   for index in range(256) if machine.r32(TABLE + index * STRIDE) != SENTINEL + index]
        want_calls, want_slot, want_value = expected(one, mutation)
        if rig.calls != want_calls or changed != [(want_slot, want_value)]:
            return (f"case {number}: {one} gives (calls {rig.calls}, changed {changed}), "
                    f"the model says (calls {want_calls}, changed [{(want_slot, want_value)}])")
    return None


MUTATIONS = [
    "store_base_wrong",  # the value goes to slot + 4
    "stride_wrong",      # slots are 0x20 bytes apart, not 0x22
    "load_ecx_wrong",    # the load gets the slot, not slot + 4
    "value_from_class",  # the class byte is stored, not the load's answer
    "load_skipped",      # no load, and 0 is stored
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
    print(f"ok: {total} FUN_{FUNC:08x} skltree back load cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
