# SPDX-License-Identifier: GPL-3.0-or-later
r"""The client HUD's skill-icon state reset on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python ui_skill_icon_state_reset.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a8a30

FUN_004a8a30 (`0x4a8a30..0x4a8bf3`, 452 bytes, no arguments, plain `RET`; its only caller the init
page `FUN_00453d90`, UI/? — skills.md "The client HUD (D2Client) lives at 004a8xxx..004aaxxx") resets
the skill-icon state and loads two DC6s. In order:

- `ui_dc6_load` (`FUN_004520c0`, ECX a relative name, plain `RET`) with `0x6da460`, the string
  `Spells\Skillicon`; its answer goes to `DAT_007c07f8` (`0x4a8a3b`).
- The class byte at `[0x7a0522]` picks a slot: `ui_dc6_load` runs again with ECX
  `0x724ac4 + class * 0x22`, one dword into the class table's slot, and its answer goes to
  `0x724ac0 + class * 0x22` (`0x4a8a40..0x4a8a68`). Both index computations are the same ×34 the
  loader argument and the store differ by that one dword.
- 68 dwords take -1 (`OR EAX,0xffffffff` at `0x4a8a6f`) in two runs: 16 at `0x7c06c8..0x7c0704` and
  52 at `0x7c0728..0x7c07f4`.
- `memset(0x7c0300, 0, 0x3c5)` (`FUN_00681ef0`, cdecl, the caller cleans with `ADD ESP,0xc` at
  `0x4a8bdb`) zeroes `0x7c0300..0x7c06c4`, which covers the first 0xf0 bytes of the next run.
- `MOV ECX,0x3c; MOV EDI,0x7c05d0; STOSD.REP ES:EDI` (`0x4a8bcd..0x4a8bd7`) then writes -1 over
  `0x7c05d0..0x7c06bc`, inside the range memset just cleared, so those bytes end up -1 and the bytes
  `0x7c06c0..0x7c06c4` stay zero.
- The four dwords at `0x7c07a8..0x7c07b4` are set to zero last, inside the second -1 run
  (`0x4a8bd9..0x4a8bed`).

## The oracle

Both `ui_dc6_load` calls and the memset are hooked at their entry: the load's ECX is recorded and
answered from the case in call order, the memset's three arguments are recorded and it fills for real.
Everything else runs as game.exe wrote it. The whole affected window (`0x7c0300..0x7c07f8`) is
prefilled with 0xa5 bytes, so a byte the pass does not touch stays recognisable, and afterwards every
byte of that window plus both answer slots is compared against what the model says it must be. That
pins the two runs' bounds, the memset's size, the STOSD count, the order the memset and the STOSD run
happen in, the four zeroed dwords, which loader answer lands in which slot and the class index's byte
address.

Fixed cases cover a first class, a last class, two classes whose neighbouring bytes differ (so the
byte address is pinned) and answers that differ per call; random cases re-roll all of it.
`--mutation-check` plants defects in the model: `memset_short`, `stosd_count_off`,
`memset_after_stosd`, `dim_run_short`, `zero_stores_skipped`, `class_byte_wrong_address`,
`loader_argument_unshifted` and `answers_swapped`.

No MPQs are read. d2d loads the same DC6s in `apps/d2d/load.cpp` ("0x4a8a30, 0x4a8c80: loaded once a
class"), which resets its own typed state rather than these globals.
"""
import argparse
import random
from pathlib import Path

import checked_emu
import emu
from unicorn.x86_const import UC_X86_REG_ECX

FUNC = 0x4A8A30                # the skill-icon state reset and its two DC6 loads
UI_DC6_LOAD = 0x4520C0         # fastcall (ECX a relative name): its cel pointer (plain RET)
MEMSET = 0x681EF0              # memset(dest, value, size), cdecl; the caller cleans with ADD ESP, 0xc
GENERIC_NAME = 0x6DA460        # "Spells\Skillicon"
CLASS_SLOT = 0x724AC0          # the per-class table's slot for this class
CLASS_INDEX_BYTE = 0x7A0522    # the byte holding that class index
CLASS_STRIDE = 0x22
WINDOW_START = 0x7C0300        # the memset's destination and the start of the state it resets
WINDOW_END = 0x7C07F8           # exclusive: DAT_007c07f8 is the first loader's answer slot
DIM_RUNS = ((0x7C06C8, 0x7C0708), (0x7C0728, 0x7C07F8))   # the -1 dwords, ends exclusive
CLEAR_RANGE = (0x7C0300, 0x7C06C5)                        # memset(0x7c0300, 0, 0x3c5)
STOSD_RANGE = (0x7C05D0, 0x7C06C0)                        # STOSD.REP: 0x3c dwords of -1
ZERO_STORES = (0x7C07A8, 0x7C07B8)                        # four dwords zeroed last
FILLER = 0xA5
M32 = 0xFFFFFFFF


def _u32(value):
    return value & M32


class Rig:
    """Runs FUN_004a8a30 on game.exe with the loader and the memset hooked and recorded."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.log = []
        self.handles = ()
        machine = self.machine
        machine.hook(UI_DC6_LOAD, self.on_load, 0)
        machine.hook(MEMSET, self.on_memset, 0)

    def on_load(self, current):
        """Records the name pointer and answers from the case, one handle per call."""
        self.log.append(("load", _u32(current.mu.reg_read(UC_X86_REG_ECX))))
        ordinal = sum(1 for entry in self.log if entry[0] == "load") - 1
        return _u32(self.handles[ordinal]) if ordinal < len(self.handles) else 0

    def on_memset(self, current):
        """Records the three arguments and does the fill itself."""
        destination, value, size = (_u32(current.arg(at)) for at in range(3))
        self.log.append(("memset", destination, value, size))
        current.mu.mem_write(destination, bytes([value & 0xFF]) * size)
        return destination


def expected_window(case, mutation=None):
    """What the window must hold afterwards: the pass's stores in program order over 0xa5 filler."""
    data = bytearray([FILLER]) * (WINDOW_END - WINDOW_START)

    def fill(start, end, value):
        for at in range(start - WINDOW_START, end - WINDOW_START):
            data[at] = value & 0xFF

    runs = list(DIM_RUNS)
    if mutation == "dim_run_short":
        runs[0] = (runs[0][0], runs[0][1] - 4)                            # the dword at 0x7c0704
    steps = [((start, end), 0xFF) for start, end in runs]
    clear = list(CLEAR_RANGE)
    if mutation == "memset_short":
        clear[1] -= 1                                                     # one byte of the tail left
    stosd = list(STOSD_RANGE)
    if mutation == "stosd_count_off":
        stosd[1] -= 4                                                     # one dword short
    steps += [(tuple(clear), 0x00), (tuple(stosd), 0xFF)]                 # in program order
    if mutation == "memset_after_stosd":
        steps[-2], steps[-1] = steps[-1], steps[-2]
    if mutation != "zero_stores_skipped":
        steps.append((ZERO_STORES, 0x00))
    for (start, end), value in steps:
        fill(start, end, value)
    return bytes(data)


def expected_log(case, mutation=None):
    """The two load calls' name pointers, in call order."""
    class_index = case["class_byte"] if mutation != "class_byte_wrong_address" else case["neighbour"]
    slot_argument = CLASS_SLOT + class_index * CLASS_STRIDE
    slot_argument += 0 if mutation == "loader_argument_unshifted" else 4  # the loader gets +4 of it
    first, second = ((case["handles"][1], case["handles"][0]) if mutation == "answers_swapped"
                     else (case["handles"][0], case["handles"][1]))
    calls = [("load", GENERIC_NAME), ("load", _u32(slot_argument)),
             ("memset", WINDOW_START, 0, 0x3C5)]
    return calls, first, second


def fixed_cases():
    """One case per edge that matters."""
    def case(class_byte, neighbour, handles):
        return {"class_byte": class_byte, "neighbour": neighbour, "handles": handles}

    return [
        case(0, 3, (0x11110000, 0x22220000)),                            # the first class
        case(6, 5, (0x33330000, 0x44440000)),                            # the last class index
        case(4, 5, (0x55550000, 0x11110000)),                            # the byte's address pinned
        case(1, 2, (0x66660000, 0x66660000)),                            # both answers equal
    ]


def random_case(rng):
    return {"class_byte": rng.randrange(0, 256), "neighbour": rng.randrange(0, 256),
            "handles": (rng.randrange(1, 0x10000000), rng.randrange(1, 0x10000000))}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        rig.machine.mu.mem_write(WINDOW_START, bytes([FILLER]) * (WINDOW_END - WINDOW_START))
        rig.machine.w32(CLASS_INDEX_BYTE, _u32(one["class_byte"]))
        rig.machine.w32(CLASS_INDEX_BYTE + 2, _u32(one["neighbour"]))     # the byte above it
        for slot in (CLASS_SLOT, CLASS_SLOT + 4):
            rig.machine.w32(slot, 0)
        want_log, first_answer, second_answer = expected_log(one, mutation)
        want_window = expected_window(one, mutation)
        rig.handles, rig.log = one["handles"], []

        class_index = one["class_byte"] if mutation != "class_byte_wrong_address" else one["neighbour"]
        store_slot = CLASS_SLOT + class_index * CLASS_STRIDE
        rig.machine.call(FUNC)
        if list(rig.log) != want_log:
            return f"case {number}: the calls are {list(rig.log)}, the model says {want_log}"
        got_first, got_second = _u32(rig.machine.r32(0x7C07F8)), _u32(rig.machine.r32(store_slot))
        if (got_first, got_second) != (_u32(first_answer), _u32(second_answer)):
            return (f"case {number}: the answers landed as {got_first:#x} and {got_second:#x}, "
                    f"the model says {first_answer:#x} and {second_answer:#x}")
        got_window = bytes(rig.machine.read(WINDOW_START, WINDOW_END - WINDOW_START))
        for at in range(len(want_window)):
            if got_window[at] != want_window[at]:
                return (f"case {number}: byte {WINDOW_START + at:#x} is {got_window[at]:#02x}, "
                        f"the model says {want_window[at]:#02x}")
    return None


MUTATIONS = [
    "memset_short",               # the last byte of memset's 0x3c5 left untouched
    "stosd_count_off",            # one dword short of the 0x3c the STOSD.REP writes
    "memset_after_stosd",         # the clear taken after the -1 run, so that region reads zero
    "dim_run_short",              # the dword at 0x7c0704 never set to -1
    "zero_stores_skipped",        # the four dwords at 0x7c07a8 left as -1
    "class_byte_wrong_address",   # the class index read a byte away
    "loader_argument_unshifted",  # the loader told the slot's first dword instead of its second
    "answers_swapped",            # the two loaders' answers traded between their slots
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
    print(f"ok: {total} FUN_{FUNC:08x} skill icon state reset cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()