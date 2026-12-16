# SPDX-License-Identifier: GPL-3.0-or-later
"""Core of Storm's squaring on local game.exe 1.14d, against Python integers.

Run: uv run python sbig_square_core.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: FUN_00424b00

The squaring core that `sbig_square` (FUN_00424f90) and `sbig_pow_mod`
(FUN_00425150) call: three stack arguments (dst, a, pool) with `RET 0xc`. When
dst and a are the same number the core takes one temporary out of the result
number's embedded pool (`POOL_BASE`, 0x14 bytes a slot, its slot counter at
`COUNTER`), squares into that temporary and copies the digits back with
`sbig_set_digits` (FUN_004215c0), giving the temporary back at the end; with two
different numbers it squares dst in place and leaves the counter alone. Inside,
the schoolbook product walks the digits of a with `sbig_digit` (FUN_004212d0),
folds each 64-bit product into a 65-bit accumulator with `sbig_add_carry`
(FUN_00420eb0) and grows dst through `sbig_resize` (FUN_004216e0) plus the
zero-fill of FUN_0041d300 whenever it needs a digit further out.

Each case builds real numbers with `SBigNew` (FUN_00423950) and
`SBigFromBinary` (FUN_00423850), runs the core once with dst aliased to a and
once with the two apart, over pool counters of 0 and 2 and over pool slots left
dirty on purpose (a first index above both the used count and the capacity,
which sends the core through its resize prologue), then compares:
  * the digits read back with `SBigToBuffer` (FUN_00423b30) against a * a,
  * the slot counter at its entry value,
  * the used count (+4) at twice the entry count of a, the first index (+0x10)
    still 0 and the capacity (+0) at least the used count,
  * a normal return inside the instruction budget with the three arguments
    popped.
Operands run up to 320 bits. `--mutation-check` plants defects in the model and
in the post-call expectations and requires each to be caught. Checks game.exe
only: d2d has no SRP or Warden big numbers (source-sbig-math.md).
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
NEW, FROM_BINARY, TO_BUFFER = 0x423950, 0x423850, 0x423B30
CORE = 0x424B00
POOL_BASE, COUNTER, SLOT = 0x14, 0x140, 0x14   # pool at number + 0x14, 0x14 a slot
CAPACITY, USED, BUFFER, STEP, FIRST = 0x0, 0x4, 0x8, 0xC, 0x10

MUTATIONS = {   # model defects the oracle must catch
    "low_half_squared": lambda a: (a & 0xFFFFFFFF) ** 2,   # squares only the low digit
    "shifted_up_one_digit": lambda a: (a * a) << 32,       # keeps the product one digit high
    "low_digit_dropped": lambda a: (a * a) >> 32,          # forgets the low digit
}


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.sizes = {}
        self.machine.hook(0x413020, self.allocate, 4)
        self.machine.hook(0x412650, lambda machine: 1, 4)
        self.machine.hook(0x4133D0, self.reallocate, 5)
        self.slot = self.machine.alloc(4)
        self.out = self.machine.alloc(0x800)
        self.used = self.machine.alloc(4)

    def allocate(self, machine):
        pointer = machine.alloc(max(machine.arg(0), 1))
        self.sizes[pointer] = machine.arg(0)
        return pointer

    def reallocate(self, machine):
        old, size = machine.arg(0), machine.arg(1)
        pointer = machine.alloc(max(size, 1))
        if old:
            machine.mu.mem_write(pointer, machine.read(old, min(size, self.sizes[old])))
        self.sizes[pointer] = size
        return pointer

    def run(self, address, *args, popped):
        machine = self.machine
        machine.call(address, *args, limit=5_000_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{address:08x} did not return within the budget")
        if machine.mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000 \
                + 4 * (popped - len(args)):
            raise SystemExit(f"FUN_{address:08x} popped the wrong number of arguments")

    def number(self, value):
        self.run(NEW, self.slot, popped=1)
        handle = self.machine.r32(self.slot)
        data = value.to_bytes(max(1, (value.bit_length() + 7) // 8), "little")
        self.run(FROM_BINARY, handle, self.machine.put(data), len(data), popped=3)
        return handle

    def value(self, handle):
        self.run(TO_BUFFER, handle, self.out, 0x800, self.used, popped=4)
        return int.from_bytes(self.machine.read(self.out, self.machine.r32(self.used)), "little")

    def dirty(self, handle, counter):
        """Leaves the pool slot the next temporary will take looking used up, with
        a first index above both the used count and the capacity (0x424b2f)."""
        slot = handle + POOL_BASE + SLOT * counter
        self.machine.mu.mem_write(slot, struct.pack("<IIIII", 4, 2, 0, 0, 5))

    def square(self, dest, operand, counter, dirty):
        """Runs FUN_00424b00 as the wrappers call it; returns (before, after)."""
        machine = self.machine
        pool = dest + POOL_BASE
        machine.w32(pool + COUNTER, counter)
        if dirty:
            self.dirty(dest, counter)
        before = machine.r32(pool + COUNTER)
        machine.call(CORE, dest, operand, pool, limit=5_000_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{CORE:08x} did not return within the budget")
        if machine.mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise SystemExit(f"FUN_{CORE:08x} popped the wrong number of arguments")
        return before, machine.r32(pool + COUNTER)


def operand(rng):
    return rng.choice((0, 1, 2, 0xFFFFFFFF, 1 << 32, (1 << 64) - 1,
                       rng.getrandbits(rng.randint(1, 320))))


FIXED_CASES = [   # (value, counter, dirty, alias): the low carry, the top digit, the prologue
    (0, 0, False, True),
    (1, 0, False, False),
    (0xFFFFFFFF, 2, False, True),
    (0x1_0000_0000, 0, True, True),
    ((1 << 128) - 1, 2, True, False),
    ((1 << 128) + 1, 0, False, False),
]


def compare(rig, seed, count, mutation=None):
    """Runs the cases on game.exe and on the model; returns the first difference."""
    rng = random.Random(seed)
    model = MUTATIONS.get(mutation, lambda a: a * a)
    doubled = mutation != "used_count_not_doubled"
    restored = mutation != "counter_not_restored"
    total = max(count, len(FIXED_CASES))
    for number in range(total):
        if number < len(FIXED_CASES):
            value, counter, dirty, alias = FIXED_CASES[number]
        else:
            value = operand(rng)
            counter, dirty = rng.choice((0, 0, 1, 2, 3)), rng.random() < 0.5
            alias = rng.random() < 0.5
        source = rig.number(value)
        dest = source if alias else rig.number(0)
        used_before = rig.machine.r32(source + USED)
        before, after = rig.square(dest, source, counter, dirty)
        got = rig.value(dest)
        want = model(value)
        if got != want:
            return (f"case {number} FUN_{CORE:08x} a={value:#x} counter={counter} "
                    f"dirty={dirty} alias={alias}: dst {got:#x} != expected {want:#x}")
        machine = rig.machine
        expected_after = before if restored else before + 1
        if after != expected_after:
            return (f"case {number} FUN_{CORE:08x}: pool counter {after:#x} != "
                    f"expected {expected_after:#x}")
        used = machine.r32(dest + USED)
        expected_first = 5 if alias and dirty else 0
        if doubled:
            expected_used = expected_first + 2 * used_before
        else:
            expected_used = expected_first + used_before
        if used != expected_used:
            return (f"case {number} FUN_{CORE:08x}: used count {used:#x} != "
                    f"expected {expected_used:#x}")
        if machine.r32(dest + FIRST) != expected_first:
            return (f"case {number} FUN_{CORE:08x}: first index "
                    f"{machine.r32(dest + FIRST):#x} != expected {expected_first:#x}")
        if machine.r32(dest + CAPACITY) < used:
            return (f"case {number} FUN_{CORE:08x}: capacity "
                    f"{machine.r32(dest + CAPACITY):#x} below the used count {used:#x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES))} calls of FUN_{CORE:08x}")
    if args.mutation_check:
        mutations = dict(MUTATIONS)
        mutations["counter_not_restored"] = None       # defect in the post-call model
        mutations["used_count_not_doubled"] = None     # defect in the post-call model
        for mutation in mutations:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()