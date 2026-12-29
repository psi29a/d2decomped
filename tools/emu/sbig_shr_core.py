# SPDX-License-Identifier: GPL-3.0-or-later
"""Storm's SBig right-shift core on game.exe 1.14d, against Python integers.

    cd tools/emu && .venv/bin/python sbig_shr_core.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00422e70

FUN_00422e70 (`0x422e70..0x422fb8`, EAX a shift count n, the number to shift on
the stack at [EBP+8], ESI the destination number, `RET 4`) is the core of
`sbig_shr` (FUN_00423aa0, "dst = a >> n"); sbig_pow_2_core (FUN_00424700),
FUN_00423dc0 and FUN_00425350 call it too.

It reads n as s = n & 31 bits within one dword plus w = n >> 5 whole dwords:
with the source's live digits ([ESI+0x10] up to [ESI+4], array at [ESI+8]) it
starts at output word w and for each position combines digit i shifted right by
s with digit i+1 shifted left by 32 - s into the accumulator, writing one word
per step into the destination's ring at its base [dst+0x10]. Positions past the
source's digit count read as zero. Growing the destination is internal: a word
past [dst+4] rounds up through sbig_grow_step (0x4210a0) / sbig_resize
(0x4216e0), zero-fills with FUN_0041d300, then the count at [dst+4] is stored.
The loop's exit path (0x422f76) grows the destination without the zero-fill and
without a renormalisation call, so the result keeps the source's high words out
of the way rather than shrinking the count.

## The oracle

Each case builds a fresh destination via SBigNew (FUN_00423950), calls
FUN_00422e70 on a source built through SBigFromBinary (FUN_00423850), and reads
the result back with SBigToBinaryBuffer (FUN_00423b30), which drops any high
zero bytes. The model is Python's a >> n; fixed cases cover the empty source,
s = 0 (n = 32), word-boundary counts (31/32/33) and a shift wider than the
source; random cases re-roll both values up to 320 bits and shifts up to 95.

`--mutation-check` plants defects in the model: `shr_one_less`,
`shift_32_more`, `mask_n_to_low5` (the whole-dword part of n dropped) and
`zero_result`.

d2d has no counterpart of this function (Storm's big numbers; source-sbig-api.md).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x422E70            # the shift core itself; EAX n, stack source, ESI destination, RET 4
NEW, FROM_BINARY, TO_BUFFER = 0x423950, 0x423850, 0x423B30
M32 = 0xFFFFFFFF


class Rig:
    """Builds SBig numbers and runs the core on game.exe."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.sizes = {}
        self.machine.hook(0x413020, self.allocate, 4)
        self.machine.hook(0x412650, lambda machine: 1, 4)
        self.machine.hook(0x4133D0, self.reallocate, 5)
        self.slot = self.machine.alloc(4)
        self.out = self.machine.alloc(0x2000)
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

    def run(self, address, *args, popped, regs=None):
        machine = self.machine
        result = machine.call(address, *args, limit=5_000_000, regs=regs)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{address:08x} did not return within the budget")
        if machine.mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000 + 4 * (popped - len(args)):
            raise SystemExit(f"FUN_{address:08x} popped the wrong number of arguments")
        return result

    def number(self, value):
        self.run(NEW, self.slot, popped=1)
        handle = self.machine.r32(self.slot)
        data = value.to_bytes(max(1, (value.bit_length() + 7) // 8), "little")
        self.run(FROM_BINARY, handle, self.machine.put(data), len(data), popped=3)
        return handle

    def shift(self, source, destination, count):
        self.run(FUNC, source, popped=1, regs={"eax": count, "esi": destination})

    def value(self, handle):
        self.run(TO_BUFFER, handle, self.out, 0x2000, self.used, popped=4)
        return int.from_bytes(self.machine.read(self.out, self.machine.r32(self.used)), "little")


def random_case(rng):
    a = rng.choice((0, 1, 2, M32, 1 << 32, (1 << 64) - 1, rng.getrandbits(rng.randint(1, 320))))
    n = rng.randrange(0, 96)
    return a, n


def fixed_cases():
    return [
        (0, 0),                 # empty source: the accumulator loop is skipped for a zero width
        (0, 40),                # an empty source with a wide shift
        (1, 32),                # s = 0: no high-word merge runs
        ((1 << 64) - 1, 31),    # the merge fires at its widest s
        (M32, 32),              # one digit, a whole-word shift
        ((1 << 95), 95),        # w = 2: the shift lands past the source's digits
        (0x80000001, 33),       # s = 1 across the word boundary with a high bit set
    ]


def model(a, n, mutation=None):
    """The expected destination value for one case."""
    if mutation == "shr_one_less":
        return a >> max(n - 1, 0)
    if mutation == "shift_32_more":
        return a >> (n + 32)
    if mutation == "mask_n_to_low5":
        return a >> (n & 31)
    if mutation == "zero_result":
        return 0
    return a >> n


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    for number in range(max(count, len(fixed_cases()) + 3)):
        if number < len(fixed_cases()):
            a, n = fixed_cases()[number]
        else:
            a, n = random_case(rng)
        source = rig.number(a)
        destination = rig.number(0)          # a fresh zeroed destination per case
        rig.shift(source, destination, n)
        got = rig.value(destination)
        want = model(a, n, mutation)
        if got != want:
            return f"case {number}: a={a} n={n}: result {got} != expected {want}"
    return None


MUTATIONS = [
    "shr_one_less",          # the shift loses one bit (a >> n-1)
    "shift_32_more",         # one whole word too far (a >> n+32)
    "mask_n_to_low5",        # the n >> 5 word part of the count is dropped
    "zero_result",           # the result comes back as zero
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()) + 3)} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()