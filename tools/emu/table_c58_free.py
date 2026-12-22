# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0061dc60 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python table_c58_free.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0061dc60

`FUN_0061dc60` (`0x61dc60..0x61dc96`, 54 bytes) frees the data table the tables
object holds at `+0xc58` (unnamed-frontier.md; its only caller is
`d2d_tables_unload_all` at 0x619251):

    EAX = [0x744304]                     ; the tables object, read again after the free
    [EAX+0xc58] == 0  ->  [EAX+0xc5c] = 0;  RET
    else:  PUSH [EAX+0xc58];  CALL FUN_006125c0        ; table_free, one stack argument
           ECX = [0x744304];  [ECX+0xc5c] = 0;  RET

The slot at `+0xc58` keeps its value: only the word at `+0xc5c` is cleared, on
both paths, and the clear happens after the free. The object pointer itself is
left untested for null, and `EAX` leaves as the tables object on the empty path
and as whatever `table_free` returned on the other.

`table_free` is hooked, so the run keeps the value it was handed and the word at
`+0xc5c` as it stood at that moment. A case's observables are those, the two
words after the call, `EAX`, the ESP after the `ret` and EIP.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x61DC60
TABLES = 0x744304              # the global holding the tables object
TABLE_SLOT = 0xC58             # the data table's pointer
COUNT_SLOT = 0xC5C             # the word cleared on both paths
TABLE_FREE = 0x6125C0          # table_free, one stack argument (DataTbls.cpp 0x924)
OBJECT = 0xC80                 # how much of the tables object the run maps
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ESP_AFTER_RET = SP_INIT         # no stack arguments and no cleanup
KEYS = ("freed", "count_at_free", "after", "eax", "esp")


class Rig:
    """One emulator with table_free hooked; each case scripts the slot and the count."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.object = self.machine.alloc(OBJECT)
        self.table = self.machine.alloc(0x40)
        self.freed = []
        self.count_at_free = []
        self.answer = 0
        self.machine.w32(TABLES, self.object)
        self.machine.hook(TABLE_FREE, self.table_free, 1)

    def table_free(self, machine):
        self.freed.append(machine.arg(0))
        self.count_at_free.append(machine.r32(self.object + COUNT_SLOT))
        return self.answer

    def run(self, table, count, answer):
        """Call FUN_0061dc60 with the case's slot and count; return what it did."""
        machine = self.machine
        self.freed = []
        self.count_at_free = []
        self.answer = answer
        machine.w32(self.object + TABLE_SLOT, table)
        machine.w32(self.object + COUNT_SLOT, count)
        machine.call(FUNC, limit=CALL_LIMIT)
        mu = machine.mu
        return {"freed": tuple(self.freed), "count_at_free": tuple(self.count_at_free),
                "after": (machine.r32(self.object + TABLE_SLOT), machine.r32(self.object + COUNT_SLOT)),
                "eax": mu.reg_read(UC_X86_REG_EAX), "esp": mu.reg_read(UC_X86_REG_ESP),
                "eip": mu.reg_read(UC_X86_REG_EIP)}


def fixed_cases():
    """The empty slot, a set slot and the extremes of the count word."""
    return [
        (0, 0),
        (0, 0xFFFF_FFFF),
        (0x1234, 1),
        (0x8000_0000, 0x8000_0000),
        (0xFFFF_FFFF, 0),
    ]


def random_case(rng):
    pick = rng.choice
    words = [0, 1, 0xFFFF, 0x8000_0000, 0xFFFF_FFFF, rng.getrandbits(32)]
    return pick(words), pick(words)


def model(table, count, answer, rig, mutation=None):
    """What FUN_0061dc60 should do, from the disassembly only."""
    if table or mutation == "free_when_empty":
        pushed = count if mutation == "wrong_slot_freed" else table
        freed = (pushed,) * (2 if mutation == "free_twice" else 1)
        at_free = 0 if mutation == "count_cleared_first" else count
        eax = answer
    else:
        freed, at_free, eax = (), 0, rig.object
    slot = 0 if mutation == "slot_cleared" else table
    kept = count if mutation == "count_kept" else 0
    if mutation == "eax_dropped":
        eax = 0
    return {"freed": freed, "count_at_free": (at_free,) * len(freed), "after": (slot, kept),
            "eax": eax, "esp": ESP_AFTER_RET, "eip": emu.RET_MAGIC}


MUTATIONS = (
    "slot_cleared", "count_kept", "count_cleared_first", "free_when_empty", "wrong_slot_freed",
    "free_twice", "eax_dropped",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        table, count_word = case
        answer = rig.rng.randrange(1, 1 << 32)
        got = rig.run(table, count_word, answer)
        want = model(table, count_word, answer, rig, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={(table, count_word)!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} (table_c58_free)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()