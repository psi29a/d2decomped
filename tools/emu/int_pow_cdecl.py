# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00414260 (integer power, both arguments on the stack) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python int_pow_cdecl.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00414260

FUN_00414260 is the stack-argument twin of FUN_00414220 (int_pow_reciprocal): a double
base at [EBP+8] and a signed exponent dword at [EBP+0x10], plain RET with the caller
cleaning the 12 bytes. It computes x^|n| by exponentiation-by-squaring inside the x87
registers (its own slot dance, verified identical to the twin bit-for-bit on every probe)
and returns the reciprocal for negative exponents. The model therefore comes from
int_pow_reciprocal, and this oracle only supplies its own calling harness: a frame laid
out exactly like the three real callers build it, an FSTP m64 capture stub as the return
address, and INT_MIN's NEG wrap in the exponent word.
"""
import argparse
import hashlib
import math
import os
import random
import struct
from pathlib import Path

import emu
from int_pow_reciprocal import model          # same semantics; keep one definition of truth

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x414260

NAN = float("nan")


class CaseFailure(Exception):
    pass


def call_real(machine, n: int, x: float):
    """Call FUN_00414260 with a caller-built frame; return the double stored by FSTP m64."""
    mu = machine.mu
    out = machine.alloc(16)
    cap = machine.alloc(16)                   # capture stub: store ST(0), then trap-stop
    mu.mem_write(cap, b"\xdd\x1d" + struct.pack("<I", out) + b"\xcc")
    sp = emu.STACK + emu.STACK_SIZE - 0x3000  # fresh frame area per run, away from defaults
    mu.mem_write(sp, struct.pack("<I", cap))                  # return address -> capture stub
    mu.mem_write(sp + 4, struct.pack("<d", x))                # the double base
    mu.mem_write(sp + 12, struct.pack("<I", n & 0xFFFFFFFF))  # the exponent dword (two's complement)
    mu.reg_write(emu.UC_X86_REG_ESP, sp)
    mu.reg_write(emu.UC_X86_REG_EBP, 0)
    try:
        mu.emu_start(ADDR, 0, count=400)      # the function is short; the trap ends the run
    except emu.UcError:
        pass
    return struct.unpack("<d", machine.read(out, 8))[0]


def check(machine, n: int, x: float, want=None):
    """Run the real function for one (n, x); compare stored bits exactly (NaN matches NaN)."""
    if want is None:
        want = model(n, x)
    got = call_real(machine, n, x)
    same = (math.isnan(want) and math.isnan(got)) or \
           struct.pack("<d", want) == struct.pack("<d", got)
    if not same:
        raise CaseFailure(f"n={n} x={x!r}: stored {got!r} != want {want!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261208)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))

    fixed = [                        # boundaries on both sides of every rule (shared with the twin)
        (0, 2.5), (0, NAN), (0, math.inf),                 # n=0 ignores the base entirely
        (1, 2.5), (-1, 2.5),                               # one multiply / one reciprocal
        (2, 2.5), (-2, 2.5),                               # squaring path, both exponent signs
        (3, 7.77), (5, 0.1), (7, 0.1),                     # inexact bases where order shows
        (3, 1e-30), (-5, 1e-30),                           # deep underflow via squaring
        (2, -7.77), (3, -7.77), (-3, -7.77),               # negative base parity
        (1, 0.0), (2, -0.0), (-1, -0.0), (-2, -0.0),       # signed zeros meet the reciprocal
        (1, 5e-324), (-1, 5e-324),                         # smallest double; reciprocal overflows
        (1, 1.7976931348623157e308), (-1, 1e308),         # largest double and its underflowing twin
        (2, math.inf), (-2, math.inf),                     # infinite base propagates
        (5, NAN),                                          # NaN base with a live exponent
        (-2147483648, 0.5),                                # INT_MIN word wraps: 31 squarings, underflow chain
        (2147483647, 1.0000001),                           # huge exponent near double overflow
        (-2147483647, 2.0),                                # mirror of the INT_MIN wrap
    ]
    for n, x in fixed:
        check(machine, n, x)

    rng = random.Random(args.seed)
    made = len(fixed)
    while made < args.count:
        made += 1
        n = rng.choice([rng.randrange(-2**31, 2**31), rng.randrange(-64, 64),
                        rng.randrange(0, 2**31)])
        x = 10.0 ** rng.uniform(-320, 308) * rng.choice([1.0, -1.0])
        if rng.random() < 0.15:                            # bias toward mantissa corners
            x *= rng.uniform(1.0 + 2.0 ** -52, 1.999)
        check(machine, n, x)
    print("all scenarios ok")

    if args.mutation_check:
        mutants = [
            ("skips the reciprocal for negative n", "no_neg_reciprocal", (-2, 2.5)),
            ("treats the exponent word as unsigned", "unsigned_exponent", (-2, 2.5)),
            ("squares before the first bit test", "square_first", (1, 2.5)),
        ]
        for name, mode, case in mutants:
            try:
                check(machine, *case, want=model(*case, mode=mode))
            except CaseFailure as err:
                print(f"mutant {name}: caught on n={case[0]} x={case[1]!r} — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught on {case}")
        print("mutants ok")


if __name__ == "__main__":
    main()