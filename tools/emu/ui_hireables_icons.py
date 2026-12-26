# SPDX-License-Identifier: GPL-3.0-or-later
r"""The seven hireable class icons game.exe loads at startup, against a model of it.

    cd tools/emu && .venv/bin/python ui_hireables_icons.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00492c20

FUN_00492c20 (`0x492c20..0x492eb8`, 665 bytes, no arguments and no return value; its one call site
is `FUN_00456970` at `0x456990`) fills the seven DC6 handle slots at `0x7beeb0..0x7beec8` and the
row array pointer at `0x7beeac`. In order:

- Seven 0x20-byte name buffers are built in its frame (`0x492c2c..0x492d6f`) from the string
  constants `Hireables\AmazonIcon` (0x6d9e38), `Hireables\SorceressIcon` (0x6d9e20),
  `Hireables\BarbarianIcon` (0x6d9e08), `Hireables\PaladinIcon` (0x6d9df0),
  `Hireables\NecromancerIcon` (0x6d9dd4) and, in the second group, `Hireables\AssassinIcon`
  (0x6d9dbc) and `Hireables\DruidIcon` (0x6d9da8). Five spare slots are zeroed with
  `memset([ebp-0x144], 0, 0xa0)` (`0x492dad..0x492de4`) so the walk below can find an empty name.
- The seven slots are then cleared (`0x492de9..0x492e0c`) and `ui_dc6_load` (`FUN_004520c0`, ECX a
  relative name; client-frontier.md) is called once per slot of the first group, five times, with
  its results stored to `0x7beeb0 + 4 * i` (`0x492e11..0x492e37`). The storage order is Amazon,
  Sorceress, Barbarian, Paladin, Necromancer.
- `FUN_00408f20` (the expansion test) decides the second group (`0x492e39..0x492e40`). When it
  answers non-zero the code walks the second group's slots from `[ebp-0x184]`, 0x20 apart, calling
  `ui_dc6_load` for each and storing to slot 5 on; a slot whose first byte is the NUL ends the walk
  (`0x492e51..0x492e61`) and seven entries is the ceiling (`CMP EDI,7 / JL`). AssassinIcon and
  DruidIcon are that group's only named slots, so the expansion adds exactly two loads.
- Finally it reads the row count at `[[0x744304] + 0xbf0]`, allocates `count * 0x14` bytes with
  `alloc_checked(".\\UI\\Hireables.cpp" (0x6d9d94), 0x96, 0)` and the same size in EDX
  (`0x492e7a..0x492e9c`, names.tsv's alloc_checked), stores the pointer at `0x7beeac` and zeroes it
  with `memset` (`0x492ea1..0x492eaf`).

The slot order is not the d2s class order: the party-portrait reader `FUN_00493b50` picks a slot
through the jump table at `0x493cc4` (`0x493bd7..0x493bee`, ui-hireables-frontier.md), so class 2
reads `0x7beec0` (Necromancer, the fifth load) and class 4 reads `0x7beeb8` (Barbarian, the third).
d2d's counterpart is `apps/d2d/load.cpp:353`, which reads the seven names by class into its own
array with no expansion test; that mapping reaches the same sprite per class for classes 0 to 4.
This trace has no d2d code of its own to diff against (the port reads MPQs instead of DC6 handles).
"""
import argparse
import random
from pathlib import Path

import checked_emu
import emu
from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX

FUNC = 0x492C20                # the startup loader this trace covers
UI_DC6_LOAD = 0x4520C0         # ui_dc6_load(ECX a relative name) -> its cel object
EXPANSION_TEST = 0x408F20      # non-zero when the expansion is installed
ALLOC_CHECKED = 0x40B430       # alloc_checked(file, line, flag), size in EDX, ret 12
MEMSET = 0x681EF0              # memset(destination, value, count)
SLOT_BASE = 0x7BEEB0           # the seven DC6 handle slots
ICONS_POINTER = 0x7BEEAC       # where the row array's pointer is stored
TABLES_POINTER = 0x744304      # the game-tables block pointer
ROW_COUNT_AT = 0xBF0           # [[0x744304] + 0xbf0]: the hireable rows
SOURCE_FILE = ".\\UI\\Hireables.cpp"     # 0x6d9d94
SOURCE_LINE = 0x96             # UI/Hireables.cpp line 150
FRAME_CLEAR = 0xA0             # memset([ebp-0x144], 0, 0xa0): the five spare name slots
FRAME_SLOT_AT = 0x144          # [ebp - 0x144]: where those five slots sit below the frame pointer
SLOT_BYTES = 0x14              # one row of the array the allocator returns
BASE_NAMES = ("Hireables\\AmazonIcon", "Hireables\\SorceressIcon", "Hireables\\BarbarianIcon",
              "Hireables\\PaladinIcon", "Hireables\\NecromancerIcon")
EXTRA_NAMES = ("Hireables\\AssassinIcon", "Hireables\\DruidIcon")
D2D_CLASS_ORDER = ("Hireables\\AmazonIcon", "Hireables\\SorceressIcon", "Hireables\\NecromancerIcon",
                   "Hireables\\PaladinIcon", "Hireables\\BarbarianIcon")
SLOTS = 7                      # the seven handles game.exe keeps
EXTRA_CEILING = 7              # the second walk's counter bound
M32 = 0xFFFFFFFF


def _u32(value):
    return value & M32


class Rig:
    """Runs FUN_00492c20 on game.exe with its three callees and memset hooked."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.log = []
        self.case = None
        self.loads = 0
        self.install()

    def reset(self, case):
        """Points the globals at this case's data and clears the log."""
        machine = self.machine
        self.case, self.log, self.loads = case, [], 0
        self.tables = machine.alloc(0xC00)
        machine.w32(TABLES_POINTER, self.tables)
        machine.w32(self.tables + ROW_COUNT_AT, case["rows"])
        machine.w32(ICONS_POINTER, 0x5A5A)
        for index, value in enumerate(case["junk"]):
            machine.w32(SLOT_BASE + 4 * index, value)

    def install(self):
        machine = self.machine
        machine.hook(UI_DC6_LOAD, self.on_load, 0)
        machine.hook(EXPANSION_TEST, self.on_expansion, 0)
        machine.hook(ALLOC_CHECKED, self.on_alloc, 3)
        machine.hook(MEMSET, self.on_memset, 0)

    def on_load(self, current):
        """Answers ui_dc6_load with the case's next handle and records the name asked for."""
        name = self.machine.cstr(current.mu.reg_read(UC_X86_REG_ECX))
        self.log.append(("load", name))
        handles = self.case["handles"]
        answer = handles[self.loads] if self.loads < len(handles) else 0
        self.loads += 1
        return _u32(answer)

    def on_expansion(self, current):
        self.log.append(("expansion",))
        return _u32(self.case["expansion"])

    def on_alloc(self, current):
        """Records the file, line and size asked of the allocator and hands back the case's block."""
        self.log.append(("alloc", self.machine.cstr(current.arg(0)), current.arg(1),
                         _u32(current.mu.reg_read(UC_X86_REG_EDX))))
        return _u32(self.case["scratch"])

    def on_memset(self, current):
        """Zeroes what the real memset would and records its size, and where in the frame it lands."""
        destination, value, size = current.arg(0), current.arg(1), current.arg(2)
        if not value:
            self.machine.mu.mem_write(destination, b"\x00" * size)
        if emu.STACK <= destination < emu.STACK + emu.STACK_SIZE:
            frame = current.mu.reg_read(UC_X86_REG_EBP) - destination
            self.log.append(("frame-clear", size, frame))
        else:
            self.log.append(("memset", size))
        return _u32(destination)


def build(machine, case):
    """Gives the case the block its allocation returns."""
    case["scratch"] = machine.alloc(SLOT_BYTES * max(case["rows"], 1))
    return case


def model(case, mutation=None):
    """The calls, the seven stored handles and the row pointer this case should produce."""
    log = []
    if mutation != "frame_slots_kept":
        log.append(("frame-clear", FRAME_CLEAR, FRAME_SLOT_AT if mutation != "spare_slot_region_wrong"
                    else FRAME_SLOT_AT - 0x20))
    names = D2D_CLASS_ORDER if mutation == "d2d_class_order" else BASE_NAMES
    for name in names:
        log.append(("load", name))
    loaded = len(names)
    log.append(("expansion",))
    extra = ()
    if case["expansion"] or mutation == "extra_names_without_expansion":
        extra = EXTRA_NAMES
    for name in extra:
        log.append(("load", name))
        loaded += 1
    if mutation == "empty_slots_walked" and case["expansion"]:
        for _ in range(EXTRA_CEILING - len(extra)):
            log.append(("load", ""))
            loaded += 1
    first = 1 if mutation == "stores_start_one_slot_late" else 0
    slots = [case["handles"][index] for index in range(min(loaded, len(case["handles"])))]
    stored = list(case["junk"]) if mutation == "slots_keep_junk" else [0] * SLOTS
    at = first
    for value in slots:
        if at < SLOTS:
            stored[at] = value
        at += 1
    size = case["rows"] * SLOT_BYTES + (SLOT_BYTES if mutation == "row_size_one_more" else 0)
    log.append(("alloc", SOURCE_FILE, 0xB7 if mutation == "alloc_line_wrong" else SOURCE_LINE, size))
    log.append(("memset", size))
    pointer = case["scratch"] if mutation != "icons_pointer_kept" else 0x5A5A
    return log, tuple(stored), pointer


def fixed_cases():
    """The cases a hand-written reading predicts, one per branch of it."""
    return [
        {"expansion": 0, "rows": 3, "handles": (0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77),
         "junk": (0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF, 0x12)},        # the classic build: five loads
        {"expansion": 1, "rows": 3, "handles": (0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77),
         "junk": (0, 0, 0, 0, 0, 0, 0)},                             # the expansion: seven loads
        {"expansion": 0x2a, "rows": 0, "handles": (1, 2, 3, 4, 5, 6, 7),
         "junk": (9, 9, 9, 9, 9, 9, 9)},                             # a version number, no rows
        {"expansion": 0, "rows": 8, "handles": (0x100, 0x200, 0x300, 0x400, 0x500, 0, 0),
         "junk": (7, 7, 7, 7, 7, 7, 7)},                             # more rows than handles
    ]


def random_case(rng):
    """A case over the edition answer, the row count and the handles."""
    return {"expansion": rng.choice((0, 1, rng.randrange(2, 256))), "rows": rng.randrange(0, 12),
            "handles": tuple(rng.randrange(1, 1 << 24) for _ in range(rng.randrange(0, 8))),
            "junk": tuple(rng.randrange(0, 1 << 24) for _ in range(SLOTS))}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        case = build(rig.machine, fixed[number] if number < len(fixed) else random_case(rng))
        rig.reset(case)
        rig.machine.call(FUNC)
        want_log, want_slots, want_pointer = model(case, mutation)
        if list(rig.log) != [tuple(entry) for entry in want_log]:
            got_log = [tuple(entry) for entry in rig.log]
            for at in range(max(len(got_log), len(want_log))):
                have = got_log[at] if at < len(got_log) else None
                expected = want_log[at] if at < len(want_log) else None
                if have != expected:
                    return f"case {number}: call {at} is {have}, the model says {expected}"
            return f"case {number}: {len(got_log)} calls against the expected {len(want_log)}"
        got_slots = tuple(rig.machine.r32(SLOT_BASE + 4 * index) for index in range(SLOTS))
        if got_slots != want_slots:
            return f"case {number}: slots {got_slots}, the model says {want_slots}"
        if rig.machine.r32(ICONS_POINTER) != want_pointer:
            return (f"case {number}: 0x7beeac is {rig.machine.r32(ICONS_POINTER):#x}, "
                    f"the model says {want_pointer:#x}")
    return None


MUTATIONS = [
    "frame_slots_kept",                # the spare name slots left un-zeroed
    "d2d_class_order",                 # the five base names in d2d's class order
    "extra_names_without_expansion",   # the expansion's two icons on the classic build too
    "empty_slots_walked",              # the second walk runs past the first empty name
    "stores_start_one_slot_late",      # the handles stored from 0x7beeb4
    "slots_keep_junk",                 # the slots the loader does not fill keep their old value
    "row_size_one_more",               # one extra row of 0x14 bytes asked for and cleared
    "alloc_line_wrong",                # the allocation registered at line 0xb7 instead of 0x96
    "icons_pointer_kept",              # 0x7beeac left holding what was there before
    "spare_slot_region_wrong",         # the frame slots cleared from 0x20 bytes further down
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
    print(f"ok: {total} FUN_{FUNC:08x} hireable class icon load cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()