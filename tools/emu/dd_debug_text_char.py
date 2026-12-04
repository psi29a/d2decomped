# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005125e0 (dd_debug_text_char) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python dd_debug_text_char.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005125e0

FUN_005125e0 draws one debug-font glyph into the draw buffer. The caller
FUN_00512680 (DirectDraw driver slot +0xc8, wvsprintfA over a 512-byte
buffer, '\n' drops the line by 0xc) leaves the character in AL and passes
the column x in EDX and the row offset y on the stack (`ret 4`).

Paths, in order:
- x > 640 (signed): return 0, write nothing.
- x < 0: return the dword at 0x881428 + 4 * movsx(al), write nothing. The
  signed index spans -128..127, so this read reaches past a 64-entry table
  into neighbouring globals (DAT_0x8815ac sits at slot +97).
- al - 0x20 outside 0..0x5f unsigned: return the dword at 0x881428, write
  nothing.
- Otherwise draw: dst starts at 0x7c9154 + 0x7c9138 * y + x; glyph data is
  read byte by byte from [0x8812a8 + 4 * (al - 0x20)] + DAT_0x8815ac. The
  walk consumes 16 rows of 8 columns: dst advances one byte per column and,
  after each row of eight, by width minus eight, so a glyph occupies an
  8-wide x 16-tall block whose rows sit one buffer line (0x7c9138 bytes)
  apart; the write lands at dst_start + r * width + col. A 0xff is stored
  only where the glyph byte is nonzero, and a dst byte with a zero glyph
  byte keeps its previous content. Returns the dword at
  0x881428 + 4 * (al - 0x20).

Only caller FUN_00512680 at 0x5126bb (XrefsTo and a byte scan, measured
2026-12-04).

The oracle writes deterministic values into the two tables and DAT_0x8815ac,
gives the run a fake glyph block with known bytes, and requires: EIP at
RET_MAGIC; the returned dword exactly as an input-only model says; the whole
destination buffer equal to the model, guards included; the glyph table, the
advance-table slots in range, the font pointer and the width/base globals
unmodified. `--mutation-check` plants one defect at a time in the
expectations and requires each of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5125E0
WIDTH_G = 0x7C9138          # buffer width global
BASE_G = 0x7C9154           # buffer base global
GLYPH_TAB = 0x8812A8        # dword table, index (al - 0x20), stride 4
ADV_TAB = 0x881428          # dword table returned as the column advance
FONT_G = 0x8815AC           # DAT_0x8815ac, added to the glyph table entry
X_LIMIT = 640               # signed x bound; x <= X_LIMIT proceeds
ADV_LO, ADV_HI = -128, 191  # advance-table slots the oracle fills
GUARD = 32                  # guard bytes on both sides of the destination
MARGIN = 256                # extra room so a mutant's offsets stay allocated
FONT_VAL = 0x11110000       # stand-in value of DAT_0x8815ac, never dereferenced
GLYPH_SIZE = 128


def adv_pattern(i):
    """Deterministic value written at advance-table slot i."""
    return (i * 0x9E37 + 7) & 0xFFFFFFFF


def sign_extend(low):
    """movsx al: the low byte of a register as a signed int32."""
    return low - 0x100 if low >= 0x80 else low


def glyph_bytes(seed):
    """128 deterministic glyph bytes: all set, all clear, or mixed."""
    mode = seed % 4
    out = bytearray(GLYPH_SIZE)
    for k in range(GLYPH_SIZE):
        if mode == 0:
            out[k] = 0xFF
        elif mode == 1:
            out[k] = 0x00
        else:
            out[k] = 0x01 if (k + seed) % 3 == 0 else 0x00
    return bytes(out)


def stride(width, mutation):
    """Row placement formula; the mutants plant the wrong one."""
    if mutation == "row_stride_plus_one":
        return width + 1                       # bug: rows land a byte further apart
    return width


def rows(mutation):
    return 15 if mutation == "row_count_15" else 16


def cols(mutation):
    return 7 if mutation == "column_shift" else 8   # only used as the mutant's walk bound


def true_span(width):
    """(lo, hi) of the glyph-relative dst offsets the real code writes."""
    offs = [r * width + col for r in range(16) for col in range(8)]
    return min(offs), max(offs)


def model(width, x, y, c, glyph, mutation):
    """Expected (ret, writes) from the inputs only.

    ret is the returned dword; writes is a list of dst-relative offsets that
    must end at 0xff. Each mutant computes its own wrong answer on the
    inputs where the real behaviour differs.
    """
    low = c & 0xFF
    index = (low - 0x20) & 0xFF
    out_of_range = index > 0x5F

    if x > X_LIMIT or (mutation == "gate_upper_exclusive" and x == X_LIMIT):
        return 0, []

    swapped = mutation == "branch_order_swapped"
    if x < 0 and not (out_of_range and swapped):
        return adv_pattern(sign_extend(low)), []
    if out_of_range:
        return adv_pattern(0), []

    if mutation == "no_draw":
        # bug: the function skips drawing but still returns the advance
        return adv_pattern(index), []

    s = stride(width, mutation)
    writes = []
    for r in range(rows(mutation)):
        for col in range(cols(mutation)):
            byte = glyph[r * 8 + col]
            hit = (byte == 0) if mutation == "bit_zero_writes" else bool(byte)
            if hit:
                off = r * s + col
                if mutation == "column_shift":
                    off += 1                  # bug: columns land one byte later
                writes.append(off)
    return adv_pattern(index), writes


def fixed_cases():
    # Geometry fixtures around the announced bounds, both sides inclusive:
    # x = -2 and -1 (negative path), 0 and 640 (last accepted column),
    # 641 (first rejected); width 7 (narrow rows) and 40.
    cases = []
    for x in (-2, -1, 0, 640, 641):
        for width, y in ((40, 1), (7, 3)):
            cases.append((x, y, width, 0x41))
    # character acceptance boundaries at a drawing column: just below the
    # accepted range, its first and last value, and the first rejection.
    for c in (0x1F, 0x20, 0x7F, 0x80):
        cases.append((100, 1, 40, c))
    # an out-of-range character at a negative column: only the swapped-branch
    # mutant answers differently there.
    cases.append((-1, 1, 40, 0xFF))
    return cases


def canonical_sweep():
    """Every byte value for the character at one fixed geometry."""
    return [(100, 1, 40, c) for c in range(256)]


def random_cases(rng, n):
    cases = []
    for _ in range(n):
        x = rng.choice((-2, -1, 0, 1, rng.randrange(0, 642), 639, 640, 641,
                        rng.randrange(0, 700)))
        y = rng.randint(0, 2)
        width = rng.randint(7, 64)
        c = rng.getrandbits(8)
        cases.append((x, y, width, c))
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=420)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    def run_case(x, y, width, c, seed):
        machine = emu.Emu(str(exe))
        low = c & 0xFF
        index = (low - 0x20) & 0xFF
        glyph = glyph_bytes(seed)

        _, hi = true_span(width)
        size = GUARD + max(x, 0) + width * y + hi + MARGIN + GUARD
        block = machine.alloc(size)
        initial = bytes((i % 253) for i in range(size))   # never 0xff: writes stay visible
        machine.mu.mem_write(block, initial)
        origin = GUARD                                   # dst as BASE_G points to it

        # For a negative x, movsx(al) can index DAT_0x8815ac itself (slot +97):
        # the planted pattern must be the value the model expects there, so no
        # draw-path global is written on that path.
        adv_len = (ADV_HI - ADV_LO + 1) * 4
        for i in range(ADV_LO, ADV_HI + 1):
            machine.w32(ADV_TAB + 4 * i, adv_pattern(i))
        if x >= 0:
            machine.w32(FONT_G, FONT_VAL)
        machine.w32(WIDTH_G, width)
        machine.w32(BASE_G, block + origin)

        gb = machine.alloc(GLYPH_SIZE + 2 * GUARD)
        machine.mu.mem_write(gb, b"\xcd" * GUARD + glyph + b"\xcd" * GUARD)
        if not (x > X_LIMIT or x < 0 or index > 0x5F):
            machine.w32(GLYPH_TAB + 4 * index, gb + GUARD - FONT_VAL)

        adv_len = (ADV_HI - ADV_LO + 1) * 4
        before = {
            "tab": machine.read(GLYPH_TAB, GLYPH_SIZE),
            "adv": machine.read(ADV_TAB + 4 * ADV_LO, adv_len),
            "globals": (machine.read(WIDTH_G, 4), machine.read(BASE_G, 4),
                        machine.read(FONT_G, 4)),
        }

        ret = machine.call(ADDR, y, edx=x & 0xFFFFFFFF, regs={"eax": low},
                           limit=200_000)
        got = {
            "ret": ret,
            "eip": machine.mu.reg_read(emu.UC_X86_REG_EIP),
            "buf": machine.read(block, size),
            "tab_after": machine.read(GLYPH_TAB, GLYPH_SIZE),
            "adv_after": machine.read(ADV_TAB + 4 * ADV_LO, adv_len),
            "globals_after": (machine.read(WIDTH_G, 4), machine.read(BASE_G, 4),
                              machine.read(FONT_G, 4)),
        }
        return got, initial, before

    failures = 0

    def check(case, seed, mutation):
        x, y, width, c = case
        got, initial, before = run_case(x, y, width, c, seed)
        want_ret, writes = model(width, x, y, c, glyph_bytes(seed), mutation)
        expected = bytearray(initial)
        # a write only happens on the draw path, which requires 0 <= x; the
        # function itself adds width * y + x to BASE_G before drawing.
        first = GUARD + (width * y + x if 0 <= x else 0)
        for off in writes:
            idx = first + off
            if not 0 <= idx < len(expected):
                raise SystemExit(f"offset out of buffer: case {case} mutation {mutation}")
            expected[idx] = 0xFF
        problems = []
        if got["eip"] != emu.RET_MAGIC:
            problems.append(f"EIP {got['eip']:#x} != RET_MAGIC")
        if got["ret"] != want_ret:
            problems.append(f"ret got={got['ret']:#x} want={want_ret:#x}")
        if got["buf"] != bytes(expected):
            diff = next(i for i, (g, w) in enumerate(zip(got["buf"], expected)) if g != w)
            problems.append(
                f"buffer first differs at index {diff}: "
                f"got={got['buf'][diff]:#04x} want={expected[diff]:#04x}")
        for key in ("tab", "adv", "globals"):
            if got[key + "_after"] != before[key]:
                problems.append(f"{key} was modified")
        return problems

    fixed = fixed_cases() + canonical_sweep()
    rng = random.Random(args.seed)
    cases = fixed + random_cases(rng, max(0, args.count - len(fixed)))
    for number, case in enumerate(cases):
        problems = check(case, number % 4, None)
        if problems:
            failures += 1
            print(f"case {number} {case}: " + "; ".join(problems))
    if failures:
        raise SystemExit(f"FAIL: {failures} of {len(cases)} cases")
    print(f"ok: {len(cases)} cases of FUN_005125e0 (dd_debug_text_char)")

    if args.mutation_check:
        for mutation in ("gate_upper_exclusive", "branch_order_swapped",
                         "row_stride_plus_one", "row_count_15", "no_draw",
                         "bit_zero_writes", "column_shift"):
            caught = False
            for number, case in enumerate(cases):
                problems = check(case, number % 4, mutation)
                if problems:
                    print(f"caught {mutation}: case {number} {case}: {problems[0]}")
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")


if __name__ == "__main__":
    main()