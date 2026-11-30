# SPDX-License-Identifier: GPL-3.0-or-later
"""The SHA-1 round steps in game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python sha1_round_steps.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004257f0 FUN_00425770 FUN_00425730 FUN_004257b0

Each function is one SHA-1 round step for one group of 20 rounds; they differ in f and K (and in the shape of the code), not in the step.

Each takes c and d on the stack (`RET 0x10`) plus a pointer to e (the
accumulator) and a pointer to the schedule word W; `ecx` holds a and `edx`
points at b. One step is
  *e += rol5(a) + f(b, c, d) + *W + K;  *b = rol(*b, 30);  *W = 0
and it returns the pointer to W. f and K are the SHA-1 round function and
constant of the step's 20 rounds:
  * 0..19:  Ch(b,c,d) = (b & c) | (~b & d),            K = 0x5a827999
  * 20..39: parity = b ^ c ^ d,                         K = 0x6ed9eba1
  * 40..59: Maj(b,c,d) = ((c | d) & b) | (c & d),       K = 0x8f1bbcdc
  * 60..79: parity = b ^ c ^ d,                         K = 0xca62c1d6
`FUN_00425850` (the block function) has the same four constants inline. The
functions have no callers. They call nothing, so no callee is simulated.

`--mutation-check` plants one defect at a time in the model of each function
(a wrong constant, a wrong round function, a wrong rotation, no accumulate, a
kept weight, a wrong return) and requires each to be caught. Checks game.exe
only: d2d has no SBig or SHA-1 round steps (no counterpart).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
K_CH, K_PARITY_1, K_MAJ, K_PARITY_2 = 0x5A827999, 0x6ED9EBA1, 0x8F1BBCDC, 0xCA62C1D6


def rol(v, n):
    """Unsigned 32-bit rotate-left by n (mod 32)."""
    n %= 32
    return ((v << n) | (v >> (32 - n))) & M32 if n else v & M32


def ch(b, c, d):
    return ((b & c) | (~b & d)) & M32


def parity(b, c, d):
    return (b ^ c ^ d) & M32


def maj(b, c, d):
    return (((c | d) & b) | (c & d)) & M32


# address: (round function, constant, a different round function and constant
# used to plant "wrong" mutants). One entry per function, in commit order.
STEPS = {
    0x4257F0: (parity, K_PARITY_2, ch, K_CH),
    0x425770: (parity, K_PARITY_1, maj, K_MAJ),
    0x425730: (ch, K_CH, parity, K_PARITY_1),
    0x4257B0: (maj, K_MAJ, parity, K_PARITY_2),
}

# Addresses the oracle runs (kept in sync with the `# gaps-runs:` line above).
ADDRESSES = tuple(STEPS)


def word(rng):
    """A 32-bit value mixing edge cases (0, small, sign, max) and random."""
    return rng.choice((0, 1, 2, 0x7FFFFFFF, 0x80000000, M32, rng.randint(0, 0x40), rng.randint(0, M32)))


def model(address, a, b, c, d, e, w, mutation=None):
    """Returns (new e, new b, new w, which pointer is returned) for one step."""
    f, k, other_f, other_k = STEPS[address]
    rot_a, rot_b = 5, 30
    if mutation == "wrong_constant":
        k = other_k
    elif mutation == "wrong_function":
        f = other_f
    elif mutation == "constant_plus_one":
        k = (k + 1) & M32
    elif mutation == "rotate_a_6":
        rot_a = 6
    elif mutation == "rotate_b_29":
        rot_b = 29
    contribution = (rol(a, rot_a) + f(b, c, d) + w + k) & M32
    new_e = e if mutation == "no_accumulate" else (e + contribution) & M32
    new_w = w if mutation == "keep_weight" else 0
    returned = "e" if mutation == "return_e" else "w"
    return new_e, rol(b, rot_b), new_w, returned


MUTATIONS = ("wrong_constant", "wrong_function", "constant_plus_one", "rotate_a_6",
             "rotate_b_29", "no_accumulate", "keep_weight", "return_e")


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def run(self, address, a, b, c, d, e, w):
        """Runs the function on fresh cells for e, b and W; returns the return
        value, the three cells and their addresses."""
        machine = self.machine
        cells = {name: machine.alloc(16) for name in ("e", "b", "w")}
        for name, value in (("e", e), ("b", b), ("w", w)):
            machine.w32(cells[name], value)
        ret = machine.call(address, c, d, cells["e"], cells["w"],
                           ecx=a, edx=cells["b"], limit=100_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{address:08x} did not return within the budget")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        base = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != base:
            raise SystemExit(f"FUN_{address:08x} left the stack dirty: "
                             f"{esp:08x} (want {base:08x})")
        return ret, {name: machine.r32(cells[name]) for name in cells}, cells


def compare(rig, seed, count, addresses, mutation=None):
    """The first difference between the functions and the model, or None."""
    rng = random.Random(seed)
    for number in range(count):
        a, b, c, d, e, w = (word(rng) for _ in range(6))
        for address in addresses:
            ret, got, cells = rig.run(address, a, b, c, d, e, w)
            want_e, want_b, want_w, returned = model(address, a, b, c, d, e, w, mutation)
            want = {"e": want_e, "b": want_b, "w": want_w}
            if (ret, got) != (cells[returned], want):
                return (f"case {number} FUN_{address:08x} a={a:08x} b={b:08x} c={c:08x} "
                        f"d={d:08x} e={e:08x} w={w:08x}: ret {ret:08x}, cells {got} != {want}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count, ADDRESSES)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases of the SHA-1 round steps "
          f"({len(ADDRESSES)} function{'s' if len(ADDRESSES) != 1 else ''})")
    if args.mutation_check:
        for address in ADDRESSES:
            for mutation in MUTATIONS:
                caught = compare(rig, args.seed, args.count, (address,), mutation)
                if not caught:
                    raise SystemExit(f"FAIL mutation {mutation} of FUN_{address:08x} not caught")
                print(f"caught {mutation} of FUN_{address:08x}: {caught[:110]}")


if __name__ == "__main__":
    main()
