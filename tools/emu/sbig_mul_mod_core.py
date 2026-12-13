# SPDX-License-Identifier: GPL-3.0-or-later
"""Core of Storm's modular multiplication on local game.exe 1.14d, against Python integers.

Run: uv run python sbig_mul_mod_core.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: FUN_004245f0

The core that sbig_mul_mod (FUN_00424f30) uses to compute dst = a * b mod c.
It is called with ESI pointing at the result number's embedded scratch pool
(number + 0x14, slot counter at +0x140), EDX carrying b, and the stack
arguments (dst, a, c). The function stores the product in one temporary of
the pool via the multiply core (FUN_004242c0), then calls the divide core
(FUN_00423dc0) with dst receiving the remainder and the quotient going back
to the temporary. Each case compares dst against Python's (a * b) % c, runs
with operands up to 320 bits (moduli non-zero), requires the pool counter to
hold its entry value afterwards, and requires a normal return within an
instruction budget with the stack arguments popped. `--mutation-check` plants
defects in the model and requires each to be caught. Checks game.exe only
(source-sbig-math.md).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
NEW, FROM_BINARY, TO_BUFFER = 0x423950, 0x423850, 0x423B30
CORE = 0x4245F0
POOL_BASE, COUNTER = 0x14, 0x140          # pool at number + 0x14; counter at pool + 0x140

MUTATIONS = {   # model defects the oracle must catch
    "reduce_ignored": lambda a, b, c: a * b,               # forgets the mod-c reduction
    "quotient_returned": lambda a, b, c: (a * b) // c,     # keeps the quotient for the remainder
    "modulus_from_a": lambda a, b, c: (a * b) % a,         # divides by a instead of c
}


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.sizes = {}
        self.machine.hook(0x413020, self.allocate, 4)
        self.machine.hook(0x412650, lambda machine: 1, 4)
        self.machine.hook(0x4133D0, self.reallocate, 5)
        self.slot = self.machine.alloc(4)
        self.out = self.machine.alloc(0x100)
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
        result = machine.call(address, *args, limit=5_000_000)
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

    def value(self, handle):
        self.run(TO_BUFFER, handle, self.out, 0x100, self.used, popped=4)
        return int.from_bytes(self.machine.read(self.out, self.machine.r32(self.used)), "little")

    def core(self, dest, a, c, b, mutation=None):
        """Runs FUN_004245f0 as the wrapper calls it; returns (counter_at_entry, counter_after)."""
        machine = self.machine
        pool = dest + POOL_BASE
        before = machine.r32(pool + COUNTER)
        result = machine.call(CORE, dest, a, c, edx=b, regs={"esi": pool}, limit=5_000_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{CORE:08x} did not return within the budget")
        if machine.mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise SystemExit(f"FUN_{CORE:08x} popped the wrong number of arguments")
        return before, machine.r32(pool + COUNTER), result


def operand(rng):
    return rng.choice((0, 1, 2, 0xFFFFFFFF, 1 << 32, (1 << 64) - 1, rng.getrandbits(rng.randint(1, 320))))


FIXED_CASES = [   # a * b >= c with remainder and quotient both distinct
    (7, 5, 3),
    ((1 << 20) + 1, (1 << 26) + 3, (1 << 21) - 1),
]


def compare(rig, seed, count, mutation=None):
    """Runs the cases on game.exe and the model; returns the first difference or None."""
    rng = random.Random(seed)
    model = MUTATIONS.get(mutation, lambda a, b, c: (a * b) % c)
    count = max(count, len(FIXED_CASES))
    for number in range(count):
        if number < len(FIXED_CASES):
            a, b, c = FIXED_CASES[number]
        else:
            a, b, c = operand(rng), operand(rng) or 1, operand(rng) or 1
            if rng.random() < 0.3:   # shared factors keep the remainder non-trivial
                factor = operand(rng) | 1
                a, b = a * factor, b * factor
        dest = rig.number(0)
        before, after, _ = rig.core(dest, rig.number(a), rig.number(c), rig.number(b))
        got = rig.value(dest)
        want = model(a, b, c)
        if got != want:
            return f"case {number} FUN_{CORE:08x} a={a:#x} b={b:#x} c={c:#x}: dst {got:#x} != expected {want:#x}"
        expected_after = before + 1 if mutation == "counter_not_restored" else before
        if after != expected_after:
            return f"case {number} FUN_{CORE:08x}: pool counter {after:#x} != expected {expected_after:#x}"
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
        mutations["counter_not_restored"] = None   # defect in the post-call model, handled by compare()
        for mutation in mutations:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()