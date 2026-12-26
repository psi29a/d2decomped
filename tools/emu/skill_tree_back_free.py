# SPDX-License-Identifier: GPL-3.0-or-later
r"""The current class's skill-tree background cel free, on game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_tree_back_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004aa980

FUN_004aa980 (`0x4aa980..0x4aa9b7`, 56 bytes, no arguments, plain `RET`) is
called from `FUN_00453de0` at `0x453dea` and from `FUN_00456d80` at
`0x456dff`:

- The byte at `0x7a0522` is the character class. The slot is
  `0x724bf0 + class * 0x22`, the per-class table `FUN_004aa920` loads
  `Spells\skltree_<class>_back` into (skills.md).
- When the slot is non-zero, it frees it through `FUN_00478a00` (fastcall
  ECX the slot value, plain `RET`), then re-reads the class byte and
  zeroes the slot it then computes. The re-read matters: a callee that
  changed the class byte would make the clear land on another slot.

## The oracle

The function runs as game.exe wrote it. Only `FUN_00478a00` is hooked at
its entry and recorded. Fixed cases cover a full slot, an empty slot,
class 0 and class 15, and a callee that moves the class byte to another
slot during the free; random cases re-roll all of it. `--mutation-check`
plants defects in the model: `gate_dropped`, `not_cleared`,
`free_arg_wrong`, `index_not_reread` and `clear_wrong_slot`.

No MPQs are read. `ui_state.py` only hooked `FUN_004aa980` in its callee
list; this oracle runs it for real.
"""
import argparse
import random
from pathlib import Path

import checked_emu
import emu
from unicorn.x86_const import UC_X86_REG_ECX

FUNC = 0x4AA980                  # the skill-tree background cel free
FREE_CEL = 0x478A00               # cel release, fastcall ECX the cel
CLASS = 0x7A0522                  # the character class byte
TABLE = 0x724BF0                  # per-class cel slots, stride 0x22
STRIDE = 0x22
SLOTS = 16                        # slots checked, classes 0..15


def _u32(value):
    return value & 0xFFFFFFFF


class Rig:
    """Runs FUN_004aa980 on game.exe with only FUN_00478a00 hooked."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.log = []
        self.reselect = None      # class byte the free hook writes, when set
        self.machine.hook(FREE_CEL, self.on_free, 0)

    def on_free(self, current):
        self.log.append(("free", _u32(current.mu.reg_read(UC_X86_REG_ECX))))
        if self.reselect is not None:
            current.mu.mem_write(CLASS, bytes([self.reselect]))
        return 0


def expected(case, mutation=None):
    """What the call log and the sixteen slots must hold afterwards."""
    index, slot, reselect = case["index"], case["slot"], case["reselect"]
    want = [0x10000 + i * 0x1000 for i in range(SLOTS)]
    want[index] = slot
    log = []
    if slot or mutation == "gate_dropped":
        if mutation != "free_arg_wrong":
            log.append(("free", slot))
        else:
            log.append(("free", index))
        clear = index
        if reselect is not None and mutation != "index_not_reread":
            clear = reselect
        if mutation == "clear_wrong_slot":
            clear = (index + 1) % SLOTS
        if mutation != "not_cleared":
            want[clear] = 0
    return log, tuple(want)


def fixed_cases():
    """Full and empty slots, first and last class, and a callee reselection."""
    def case(index, slot, reselect=None):
        return {"index": index, "slot": slot, "reselect": reselect}

    return [
        case(0, 0x1111),          # first class, full
        case(3, 0),               # empty slot: nothing
        case(3, 0x3333),          # full slot
        case(15, 0xFFFF),         # last checked class, full
        case(2, 0x2222, 5),       # the free moves the class byte: slot 5 cleared
        case(2, 0, 5),            # empty slot: no free, so no reselection
    ]


def random_case(rng):
    index = rng.randrange(SLOTS)
    reselect = rng.choice((None, None, None, rng.randrange(SLOTS)))
    return {"index": index, "slot": rng.choice((0, 0x1111, rng.randrange(1, 0x10000))),
            "reselect": reselect}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        machine = rig.machine
        machine.mu.mem_write(CLASS, bytes([one["index"]]))
        for slot in range(SLOTS):
            machine.w32(TABLE + slot * STRIDE, one["slot"] if slot == one["index"] else 0x10000 + slot * 0x1000)
        rig.reselect, rig.log = one["reselect"], []
        want_log, want_slots = expected(one, mutation)
        machine.call(FUNC)
        if list(rig.log) != want_log:
            return f"case {number}: the calls are {list(rig.log)}, the model says {want_log}"
        got = tuple(_u32(machine.r32(TABLE + slot * STRIDE)) for slot in range(SLOTS))
        if got != want_slots:
            return (f"case {number}: the slots are {got}, the model says {want_slots} "
                    f"(index {one['index']}, reselect {one['reselect']})")
    return None


MUTATIONS = [
    "gate_dropped",       # the slot is freed even when it is zero
    "not_cleared",        # the slot keeps its value after the free
    "free_arg_wrong",     # FUN_00478a00 gets the class byte, not the slot value
    "index_not_reread",   # the clear uses the class byte from before the free
    "clear_wrong_slot",   # the clear lands on the next slot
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
    print(f"ok: {total} FUN_{FUNC:08x} skill-tree background cel free cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
