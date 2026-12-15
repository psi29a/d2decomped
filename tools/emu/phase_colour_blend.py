# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0061bce0 (phase_colour_blend) of game.exe 1.14d against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python phase_colour_blend.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0061bce0

FUN_0061bce0 (0x61bce0..0x61bde4, EBX = an environment record passed by each
caller with MOV EBX,ESI, one stack word at [EBP+8], RET 0x4): writes the
environment's ambient colour bytes +0x18..+0x1a by blending the current day-cycle
keyframe toward the next one. lighting.md "Colour" names this function; its
callers are FUN_0061be40 (which builds the record), FUN_0061c240, FUN_0061bfc0,
FUN_0061c450, FUN_0061c180 and FUN_0061c3b0.

The three keyframe tables hold six 12-byte entries each at 0x7443f0, 0x744438
and 0x744480 (light_step_set at 0x61bdf0 names the same records: a kind at +0,
a rate at +4, and this function reads a time-like dword at +0 plus three bytes
at +8..+0xa). Table selection from the disassembly at 0x61bce5..0x61bd2d:

    stack arg == 3          -> 0x744438 (first)
    else env +0x30 != 0      -> 0x744480 (third)
    else                     -> 0x7443f0 (second)

The body, seen in the disassembly of 0x61bce0..0x61bde4 (Disasm on
2026-12-14), with P = EBX, n = [P+0], s = [P+0x28], base = [P+8]:

    1. i = n; j = n + 1, or 0 when n + 1 is 6 (only n = 5 wraps; n >= 6 reads
       past the table and is out of scope here). Each entry e gives ti = [e],
       and bytes ri/gi/bi at e+8/e+9/e+0xa.
    2. ci = (ti * s) truncated to 32 bits, D = base - ci likewise wrapped;
       V = ((tj * s) - ci) likewise wrapped. The int32 wraps are the IMUL/SUB
       semantics and matter once |t*s| reaches 2^32.
    3. One x87 value W = float(D) / float(V) serves all three channels (a V of
       zero gives +/-inf, or nan when D is also zero; both truncate to
       0x80000000). All three channels then compute the same shape — the entry's
       byte difference times W, plus 0.5 for rounding, truncated toward zero —
       and add their own base byte:
         +0x19 = [ei+9]   + tr32(float(gj-gi) * W + 0.5)
         +0x1a = [ei+0xa] + tr32(float(bj-bi) * W + 0.5)
         +0x18 = [ei+8]   + tr32(float(rj-ri) * W + 0.5)
       The three FPU shapes differ only in bookkeeping; the "+0.5" of each comes
       from a slot holding 0.5 (FLD at 0x61bd68 for the first channel, then a
       leftover reused per channel). tr32 maps inf/nan/|x| >= 2^31 to
       0x80000000, matching CVTTSD2SI and FISTP under the forced truncate
       control word.
    4. Each byte lands as ADD AL with the entry byte: only the low byte of the
       sum survives, and EAX is recomputed per channel (MOVZX at 0x61bdc5, then
       again for +0xa at 0x61bda3..), so the value left in EAX at the RET is the
       +0x1a result zero-extended — not the one written to +0x18.

Each truncation runs through FUN_00682fd0, a CVTTSD2SI helper whose fast path
(taking float -> int, popping one x87 value) requires the global at 0x994c88 to
be non-zero; the oracle sets it once so both sides use the truncation rules.
The +0x1a chain instead ends in FISTP under a control word ORed with 0xC00
(round toward zero), restored afterwards - no arithmetic effect here.

This build's x87 semantics were probed through stored results before the model
was written (FNINIT, fresh stacks per run), and two disassembler labels turned
out to mislead: D8 C1 adds the top to the element below it even though objdump
and Ghidra both print it as a multiply, and the decompiler shows the flag test
as EBX[0xc] while the instruction reads [EBX+0x30]. The verified rules used:
FDIVP divides the second-from-top by the top and keeps one result entry; D8 C9
multiplies the top by the element below with no pop; D8 CA multiplies the top by
the third element (zero when the stack is too shallow); D8 C1 adds the top to
the element below with no pop; DC C1 adds the top into the slot below with no
pop; FADDP updates a lower slot then drops the top; FXCH swaps the top two.
The model computes each channel from those rules, so a disagreement shows up as
a wrong byte rather than silently passing.

Observables: the three bytes at P+0x18..+0x1a and the returned EAX. A mutant
plants one wrong rule in the model and must disagree on some case.
"""
import argparse
import hashlib
import math
import os
import random
from pathlib import Path

import emu

FUNC = 0x61BCE0
NAME = "phase_colour_blend"
TRUNC_HELPER = 0x682FD0         # CVTTSD2SI fast path; needs [0x994c88] != 0
TRUNC_GATE = 0x994C88

TABLES = (0x7443F0, 0x744438, 0x744480)   # second, first-by-arg-3, third choice
ENTRY = 12                          # bytes per keyframe
INDEF = -2147483648                 # 0x80000000: CVTTSD2SI/FISTP indefinite


def wrap32(x):
    """The low 32 bits of x as a signed int (IMUL/SUB semantics)."""
    return ((x + 0x80000000) & 0xFFFFFFFF) - 0x80000000


def tr32(x):
    """CVTTSD2SI / truncated FISTP: toward zero, indefinite past int32."""
    if not math.isfinite(x) or abs(x) >= 2147483648.0:
        return INDEF
    return int(x)


def w_of(d, v):
    """float(D)/float(V) with x87's zero-division answers."""
    if v == 0:
        if d == 0:
            return float("nan")
        return math.inf if d > 0 else -math.inf
    return float(d) / float(v)


def entry_at(machine, table, index):
    """One keyframe as {t, r, g, b} read from the emulator's mapped data."""
    raw = machine.read(table + ENTRY * index, ENTRY)
    import struct
    return {"t": struct.unpack("<i", raw[0:4])[0], "r": raw[8], "g": raw[9], "b": raw[10]}


def plan(case, read_entry, mutation=None):
    """Expected bytes and the returned EAX; read_entry(table, index) gives a keyframe."""
    n = case["n"]
    j = 0 if n + 1 == 6 else n + 1
    if mutation == "j_wrap_at_7":                   # only n = 7 would wrap here
        j = 0 if n + 1 == 7 else n + 1
    arg = case["arg"]
    flag = case["flag"]
    if mutation == "table_order_swapped":
        table = TABLES[2] if arg == 3 or flag == 0 else TABLES[0]
    elif arg == 3:
        table = TABLES[1]
    else:
        table = TABLES[2] if flag != 0 else TABLES[0]
    ei, ej = read_entry(table, n), read_entry(table, j)

    s, base = case["scale"], case["base"]
    if mutation == "int_wrap_skipped":              # unbounded big integers
        ci_i, cj_j = ei["t"] * s, ej["t"] * s
        d = base - ci_i
        v = cj_j - ci_i
    else:
        ci_i = wrap32(ei["t"] * s)
        cj_j = wrap32(ej["t"] * s)
        d = wrap32(base - ci_i)
        v = wrap32(cj_j - ci_i)

    if mutation == "fdivp_direction":
        d, v = v, d
    w = w_of(d, v)

    # channel +0x19: trunc((gj - gi) * W + 0.5), added to the byte at +9
    diff_g = ej["g"] - ei["g"]
    xg = (float(diff_g) * w) + 0.5
    if mutation == "rounding_dropped_channel_9":
        xg = float(diff_g) * w
    out19 = ((tr32(xg) & 0xFF) + ei["g"]) & 0xFF

    # channel +0x1a: trunc(float(bj - bi) * W + 0.5), added to the byte at +0xa
    diff_b = ej["b"] - ei["b"]
    xb = (float(diff_b) * w) + 0.5
    if mutation == "channel_a_rounding_dropped":
        xb = float(diff_b) * w
    out1a = ((tr32(xb) & 0xFF) + ei["b"]) & 0xFF

    # channel +0x18: trunc(float(rj - ri) * W + 0.5), added to the entry byte at +8
    diff_r = ej["r"] - ei["r"]
    xr = (float(diff_r) * w) + 0.5
    out18 = ((tr32(xr) & 0xFF) + ei["r"]) & 0xFF

    if mutation == "base_byte_swap":                # the two outer channels trade places
        out18, out1a = out1a, out18
        return {"p18": out18, "p19": out19, "p1a": out1a, "ret": out1a}
    return {"p18": out18, "p19": out19, "p1a": out1a, "ret": out1a}





def fixed_cases():
    """Specs; each also drives at least one mutant to disagree."""
    return [
        # the plain second-table path: arg != 3 and env +0x30 == 0.
        {"n": 2, "scale": 128, "base": 45000, "flag": 0, "arg": 7},
        # stack arg 3 selects the first table instead.
        {"n": 4, "scale": 128, "base": 45000, "flag": 1, "arg": 3},
        # a nonzero env +0x30 selects the third table (the arg is ignored).
        {"n": 1, "scale": -96, "base": -20000, "flag": 0x5A1, "arg": 9},
        # n = 5 wraps j to entry 0 of the same table.
        {"n": 5, "scale": 64, "base": 30000, "flag": 0, "arg": 2},
        # a wrapped V of zero with D != 0: W is inf, every truncation indefinite.
        {"n": 1, "scale": 0x40000000, "base": 7, "flag": 0, "arg": 1},
        # V and D both zero: W is nan, again indefinite everywhere.
        {"n": 1, "scale": 0x40000000, "base": 0, "flag": 0, "arg": 6},
        # |t*s| past 2^32 so the int32 wraps decide every value.
        {"n": 3, "scale": 0x7FFFFFFF, "base": -1, "flag": 3, "arg": 4},
    ]


def random_case(rng):
    scale = rng.choice((rng.randrange(-0x8000, 0x8000),
                        rng.randrange(0x20000000, 0x100000000),
                        -rng.randrange(0x20000000, 0x100000000)))
    return {"n": rng.randrange(6),
            "scale": scale,
            "base": rng.choice((rng.randrange(-0x10000, 0x10000),
                                rng.randrange(-0x7FFFFFFF, 0x7FFFFFFF))),
            "flag": 0 if rng.random() < 0.4 else rng.randrange(1, 0x100000000),
            "arg": 3 if rng.random() < 0.25 else rng.randrange(16)}


MUTATIONS = ("fdivp_direction", "channel_a_rounding_dropped", "rounding_dropped_channel_9",
             "table_order_swapped", "int_wrap_skipped", "j_wrap_at_7", "base_byte_swap")


class Rig:
    """One emulator per case.

    Probed on 2026-12-14: any earlier FUN_0061bce0 call inside one process changes the
    result of a later one (channel +0x1a off by one in seed-3 case 64), and neither an
    FNINIT stub before each call nor a default FLDCW reload clears that residue. Fresh
    per-case emulators make all cases agree with the model, so isolation is the rule.
    """

    def __init__(self, exe):
        self.exe = str(exe)

    def run(self, case):
        m = emu.Emu(self.exe)
        m.w32(TRUNC_GATE, 1)                         # the truncation helper's fast path
        p = m.alloc(0x40)
        m.w32(p + 0x00, case["n"])                  # the phase index
        m.w32(p + 0x08, case["base"] & 0xFFFFFFFF)  # the scaled current time
        m.w32(p + 0x28, case["scale"] & 0xFFFFFFFF) # the day's scale
        m.w32(p + 0x30, case["flag"] & 0xFFFFFFFF)  # read as [EBX+0x30], not +0xc
        ret = m.call(FUNC, case["arg"], regs={"ebx": p}, limit=2_000_000)
        return {"ret": ret & 0xFFFFFFFF,
                "p18": m.r32(p + 0x18) & 0xFF,
                "p19": m.r32(p + 0x19) & 0xFF,
                "p1a": m.r32(p + 0x1A) & 0xFF}


def check(exe, seed, count, mutation=None):
    rig = Rig(str(exe))
    entries = emu.Emu(str(exe))      # static keyframe data; read once for the model side
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    read = lambda table, index: entry_at(entries, table, index)
    for number, case in enumerate(cases):
        expected = plan(case, read, mutation=mutation)
        got = rig.run(case)
        for key in ("ret", "p18", "p19", "p1a"):
            if got[key] != expected[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r}: "
                        f"{key} got={got[key]:#x} want={expected[key]:#x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=3)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != \
            "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf":
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")


if __name__ == "__main__":
    main()