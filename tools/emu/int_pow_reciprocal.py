# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00414220 (integer power with a reciprocal for negative exponents) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python int_pow_reciprocal.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00414220

FUN_00414220 takes one double on the stack (cleaned with RET 8) and a signed exponent in
ECX. It computes x^|n| by exponentiation-by-squaring entirely inside the x87 registers,
with no rounding back to double between steps, then returns that result or its reciprocal
when n < 0. |n| comes from a two's-complement NEG, so INT_MIN keeps bit 31 set and runs
31 squarings. The oracle models every step exactly with Fractions carried at the
extended-precision limits (overflow becomes +/-inf, underflow a signed zero) and compares
bit-for-bit with what the real function stores through an FSTP m64 thunk. XrefsTo found
no caller (measured 2026-12-08).
"""
import argparse
import hashlib
import math
import os
import random
import struct
from fractions import Fraction
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x414220

NAN = float("nan")
INF = math.inf
# Largest finite extended value (~1.19e4932): beyond it x87 overflow gives +/-inf.
EXT_MAX = Fraction(2) ** 16383
# Below half this magnitude the value cannot survive a double store; x87 gives a signed zero.
FLUSH_LO = Fraction(1, 2) ** 16450                # = 2^-16450


class CaseFailure(Exception):
    pass


def _special(v) -> bool:
    """inf / nan / signed-zero markers ride through the model as floats."""
    return isinstance(v, float)


def _neg32(n: int) -> int:
    """Two's-complement |n| as NEG EAX produces it: INT_MIN stays 0x80000000."""
    return (-n) & 0xFFFFFFFF if n < 0 else n


def d2f(x: float) -> Fraction:
    """Exact rational value of a finite double (zero included)."""
    b = struct.unpack("<Q", struct.pack("<d", x))[0]
    s = -1 if b >> 63 else 1
    ee = (b >> 52) & 0x7FF
    mm = b & ((1 << 52) - 1)
    if ee == 0:
        return Fraction(s * mm, 1) * Fraction(2) ** (-1074)
    return Fraction(s * ((1 << 52) + mm), 1) * Fraction(2) ** (ee - 1075)


def round_ext(t: Fraction):
    """One x87 extended result of an exact rational: the stored value, +/-inf on overflow,
    a signed-zero marker on underflow."""
    if t == 0:
        return t
    mag = abs(t)
    if mag > EXT_MAX:
        return INF if t > 0 else -INF
    if mag < FLUSH_LO:
        return -0.0 if t < 0 else 0.0
    k = mag.numerator.bit_length() - mag.denominator.bit_length()
    while mag / Fraction(2) ** k >= 2:
        k += 1
    while mag / Fraction(2) ** k < 1:
        k -= 1
    prod = mag * Fraction(2) ** (63 - k)            # mantissa in [2^63, 2^64)
    fl = prod.numerator // prod.denominator
    rem = prod - fl
    if rem > Fraction(1, 2):
        m = fl + 1
    elif rem < Fraction(1, 2):
        m = fl
    else:
        m = fl + (fl & 1)                           # exact tie -> the even neighbour
    if m >= 1 << 64:                                # rounding pushed it up a binade
        m >>= 1
        k += 1
    v = Fraction(m) * Fraction(2) ** (k - 63)
    return -v if t < 0 else v


def _sgn(v):
    """+1 / -1 for any model value, marker or Fraction."""
    if _special(v):
        return math.copysign(1.0, v)
    return 1.0 if v > 0 else -1.0


def mul_ext(p, q):
    """Extended multiply of two model values (Fractions and float markers mixed freely)."""
    if (_special(p) and math.isnan(p)) or (_special(q) and math.isnan(q)):
        return NAN
    p_inf = _special(p) and not p == 0.0 and math.isinf(p)
    q_inf = _special(q) and not q == 0.0 and math.isinf(q)
    p_zero = _special(p) and p == 0.0
    q_zero = _special(q) and q == 0.0
    ps, qs = _sgn(p), _sgn(q)      # zeros only ever arrive as float markers, so _sgn is total here
    if p_inf or q_inf:
        if p_zero or q_zero:
            return NAN                              # inf * 0 is the invalid case
        return INF if ps * qs > 0 else -INF
    if p_zero or q_zero:
        return -0.0 if ps * qs < 0 else 0.0
    return round_ext(p * q)


def recip_ext(v):
    """The reciprocal FDIVP leaves for a negative exponent, already stored to double."""
    if _special(v):
        if math.isnan(v):
            return NAN
        if math.isinf(v):
            return 0.0 if v > 0 else -0.0           # 1/(+-inf) = +-0
        return INF if math.copysign(1.0, v) > 0 else -INF   # 1/(+-0 marker) = +-inf
    return _store_double(round_ext(Fraction(1) / v))


def _store_double(v):
    """What FSTP m64 shows once an extended value lands in a double register slot."""
    if _special(v):
        return v                                    # markers survive the store unchanged
    if abs(v) >= Fraction(2) ** 1024:               # past double range
        return INF if v > 0 else -INF
    try:
        return float(v)
    except OverflowError:
        return INF if v > 0 else -INF


def model(n: int, x: float, mode: str = "ok"):
    """Expected stored double for one call; `mode` names a planted mutant the check must catch."""
    a = _neg32(n)
    negative = n < 0
    if mode == "no_neg_reciprocal":                 # decoy: forgets the 1/r step
        negative = False
    if mode == "unsigned_exponent":                 # decoy: uses n & 0xFFFFFFFF, not |n|
        a = n & 0xFFFFFFFF

    if math.isnan(x):
        return NAN if a else 1.0                    # n=0 never multiplies, even with NaN
    if a == 0:
        return 1.0                                  # loop skipped; base irrelevant (incl. inf)

    # infinite or zero bases stay as float markers so their signs survive; finite go exact
    b = x if math.isinf(x) or x == 0.0 else d2f(x)
    r = Fraction(1)
    if mode == "square_first":                      # decoy: squares before the first bit test
        b = mul_ext(b, b)
    while a:
        if a & 1:
            r = mul_ext(r, b)
        a >>= 1
        if a:
            b = mul_ext(b, b)
    return recip_ext(r) if negative else _store_double(r)


def call_real(machine, n: int, x: float):
    """Call FUN_00414220 through a thunk that stores ST(0) with FSTP m64; return the double."""
    mu = machine.mu
    out = machine.alloc(16)
    thunk = machine.alloc(64)
    bits = struct.unpack("<II", struct.pack("<d", x))
    code = b"\x68" + struct.pack("<I", bits[1])     # push the high word of x
    code += b"\x68" + struct.pack("<I", bits[0])    # push the low word: [esp] now holds the double
    code += b"\xe8" + struct.pack("<i", ADDR - (thunk + len(code) + 5))
    code += b"\xdd\x1d" + struct.pack("<I", out)    # FSTP m64 [out]: extended -> double, RNE
    code += b"\xc3"                                 # ret; the callee already did its RET 8 cleanup
    mu.mem_write(thunk, code)
    mu.ctl_remove_cache(thunk, thunk + len(code))
    machine.call(thunk, ecx=n & 0xFFFFFFFF)
    if mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"n={n} x={x!r}: call did not return")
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

    fixed = [                        # boundaries on both sides of every rule
        (0, 2.5), (0, float("nan")), (0, INF),           # n=0 ignores the base entirely
        (1, 2.5), (-1, 2.5),                             # one multiply / one reciprocal
        (2, 2.5), (-2, 2.5),                             # squaring path, both exponent signs
        (3, 7.77), (5, 0.1), (7, 0.1),                   # inexact bases where order shows
        (3, 1e-30), (-5, 1e-30),                         # deep underflow via squaring
        (2, -7.77), (3, -7.77), (-3, -7.77),             # negative base parity
        (1, 0.0), (2, -0.0), (-1, -0.0), (-2, -0.0),     # signed zeros meet the reciprocal
        (1, 5e-324), (-1, 5e-324),                       # smallest double; reciprocal overflows
        (1, 1.7976931348623157e308),                     # largest double
        (-1, 1e308),                                     # its reciprocal underflows to zero
        (2, INF), (-2, INF), (2, -INF), (-3, -INF),      # infinite base propagates
        (5, float("nan")),                               # NaN base with a live exponent
        (-2147483648, 0.5),                              # INT_MIN wraps to 2^31: underflow chain
        (2147483647, 1.0000001),                         # huge exponent near double overflow
        (-2147483647, 2.0),                              # mirror of the INT_MIN wrap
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
        if rng.random() < 0.15:                          # bias toward mantissa corners
            x *= rng.uniform(1.0 + 2.0 ** -52, 1.999)
        check(machine, n, x)
    print("all scenarios ok")

    if args.mutation_check:
        mutants = [
            ("skips the reciprocal for negative n", "no_neg_reciprocal", (-2, 2.5)),
            ("treats n as an unsigned word", "unsigned_exponent", (-2, 2.5)),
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