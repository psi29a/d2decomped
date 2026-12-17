# SPDX-License-Identifier: GPL-3.0-or-later
"""Core of Storm's multiplication on local game.exe 1.14d, against Python integers.

Run: cd tools/emu && .venv/bin/python sbig_mul_core.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004242c0

The multiply core that `sbig_mul` (FUN_00424f10) calls, and that the cores of
`sbig_mul_mod` (FUN_004245f0), `sbig_pow` (FUN_00424640, twice), `sbig_pow_2`
(FUN_00424700, `sbig_pow_2_core`) and the divide forwarder FUN_00424fb0 reach
too: four stack arguments dst, a, b, pool with `RET 0x10`. The pool is the
result number's embedded scratch area (number + `0x14`, slot counter at
+ `0x140`, slots of `0x14` bytes). When dst aliases a or b the core takes one
slot out of the pool, multiplies into that temporary and copies the digits back
through `sbig_set_digits` (FUN_004215c0), giving the slot back at the end; with
two different numbers it multiplies dst in place and leaves the counter alone.
Inside, the schoolbook product walks the digits of a with `sbig_digit`
(FUN_004212d0), folds each 64-bit product into the running digit at position
first + i + k with a 64-bit carry chain, and grows dst through `sbig_resize`
(FUN_004216e0) plus the zero-fill of FUN_0041d300 whenever it needs a digit
further out. A first block at `004242f4` re-rounds a temporary whose first
index (+0x10) sits above both its used count (+4) and its capacity (+0), with
the grow step of `sbig_grow_step` (FUN_004210a0).

Each case builds real numbers with `SBigNew` (FUN_00423950) and
`SBigFromBinary` (FUN_00423850), runs the core once per case with dst apart
from both operands or aliased to one of them, over pool counters of 0 to 3 and
over pool slots left dirty on purpose (a first index above both the used count
and the capacity, which sends the core through the resize prologue), then
compares:
  * the digits read back with `SBigToBuffer` (FUN_00423b30) against a * b,
  * the slot counter at its entry value,
  * the used count (+4) at the first index (+0x10) plus the entry digit counts
    of a and b, the first index still 0 (or 5 on a dirty slot), and the
    capacity (+0) at least the used count,
  * a normal return inside the instruction budget with the four arguments
    popped.
Operands run up to 320 bits. `--mutation-check` plants defects in the model and
in the post-call expectations and requires each to be caught. Checks game.exe
only: d2d has no SRP or Warden big numbers (source-sbig-math.md).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
NEW, FROM_BINARY, TO_BUFFER = 0x423950, 0x423850, 0x423B30
CORE = 0x4242C0
POOL_BASE, COUNTER, SLOT = 0x14, 0x140, 0x14   # pool at number + 0x14, 0x14 a slot
CAPACITY, USED, BUFFER, STEP, FIRST = 0x0, 0x4, 0x8, 0xC, 0x10
NAME = "sbig_mul_core"

MODELS = {   # model defects the oracle must catch
    "mul_plus_a": lambda a, b: a * b + a,                # adds a to the product
    "shifted_up_one_digit": lambda a, b: (a * b) << 32,  # keeps the product one digit high
    "low_digit_dropped": lambda a, b: (a * b) >> 32,     # forgets the low digit
}
MUTATIONS = tuple(MODELS) + ("counter_not_restored",     # defects in the post-call model
                             "used_count_short_by_one", "first_index_cleared")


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
        a first index above both the used count and the capacity (004242f4)."""
        slot = handle + POOL_BASE + SLOT * counter
        self.machine.mu.mem_write(slot, struct.pack("<IIIII", 4, 2, 0, 0, 5))

    def mul(self, dest, a, b, counter, dirty):
        """Runs FUN_004242c0 as the wrappers call it; returns (before, after)."""
        machine = self.machine
        pool = dest + POOL_BASE
        machine.w32(pool + COUNTER, counter)
        if dirty:
            self.dirty(dest, counter)
        before = machine.r32(pool + COUNTER)
        machine.call(CORE, dest, a, b, pool, limit=5_000_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{CORE:08x} did not return within the budget")
        if machine.mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise SystemExit(f"FUN_{CORE:08x} popped the wrong number of arguments")
        return before, machine.r32(pool + COUNTER)


def operand(rng):
    return rng.choice((0, 1, 2, 0xFFFFFFFF, 1 << 32, (1 << 64) - 1,
                       rng.getrandbits(rng.randint(1, 320))))


FIXED_CASES = [   # (a, b, counter, dirty, alias): the zero operand, the carry chain, the prologue
    (0, (1 << 64) - 1, 0, False, None),
    (7, 5, 0, False, None),
    ((1 << 20) + 1, (1 << 26) + 3, 0, False, "a"),
    ((1 << 33) + 7, (1 << 17) + 5, 2, True, "b"),
    ((1 << 128) + 1, (1 << 64) - 1, 2, False, None),
    ((1 << 160) + 1, (1 << 160) - 1, 0, True, "a"),
]


def compare(rig, seed, count, mutation=None):
    """Runs the cases on game.exe and on the model; returns the first difference."""
    rng = random.Random(seed)
    model = MODELS.get(mutation, lambda a, b: a * b)
    restored = mutation != "counter_not_restored"
    span_kept = mutation != "used_count_short_by_one"
    first_kept = mutation != "first_index_cleared"
    total = max(count, len(FIXED_CASES))
    for number in range(total):
        if number < len(FIXED_CASES):
            value_a, value_b, counter, dirty, alias = FIXED_CASES[number]
        else:
            value_a, value_b = operand(rng), operand(rng)
            counter, dirty = rng.choice((0, 0, 1, 2, 3)), rng.random() < 0.5
            alias = rng.choice((None, "a", "b"))
        num_a, num_b = rig.number(value_a), rig.number(value_b)
        dest = {"a": num_a, "b": num_b}.get(alias) or rig.number(0)
        machine = rig.machine
        span = (machine.r32(num_a + USED) - machine.r32(num_a + FIRST)
                + machine.r32(num_b + USED) - machine.r32(num_b + FIRST))
        before, after = rig.mul(dest, num_a, num_b, counter, dirty)
        got = rig.value(dest)
        want = model(value_a, value_b)
        if got != want:
            return (f"case {number} FUN_{CORE:08x} a={value_a:#x} b={value_b:#x} "
                    f"counter={counter} dirty={dirty} alias={alias}: dst {got:#x} != expected {want:#x}")
        expected_after = before if restored else before + 1
        if after != expected_after:
            return (f"case {number} FUN_{CORE:08x}: pool counter {after:#x} != "
                    f"expected {expected_after:#x}")
        expected_first = 5 if alias and dirty and first_kept else 0
        expected_used = expected_first + span if span_kept else expected_first + span - 1
        used = machine.r32(dest + USED)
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
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    fixed = len(FIXED_CASES)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{CORE:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"mutant {mutation}: caught")
    print("mutation-check ok" if args.mutation_check else "done")


if __name__ == "__main__":
    main()