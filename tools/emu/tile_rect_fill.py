# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004fd340 (tile_rect_fill) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python tile_rect_fill.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fd340

FUN_004fd340 walks a rectangle and calls renderer_cel_clipped (0x4f6510) once
per tile. Stdcall `ret 8`. Arg1 ([ebp+8]) points at four dwords A0..A3; ESI
points at four read-only dwords B0..B3; arg2 ([ebp+0xc]) is passed through to
the callee untouched. dx = A1-A0 and dy = A3-A2 (signed). If dx == B1-B0 and
dy == B3-B2, one call goes out with (arg2, B0-A0, (B3-A3)+0x100, the ESI block,
5). Otherwise nx = ((B1-B0)+dx-1)/dx and ny = ((B3-B2)+dy-1)/dy by signed IDIV
truncating toward zero; if ny <= 0 nothing is called. Else it loops ny rows,
each restarting xacc at B0-A0, calling renderer_cel_clipped(arg2, xacc, yband,
&quad, 5) per tile with the local quad [left, right, top, bottom], where
left = max(A0+xacc, B0), right = min(B1, left+dx), top = max(A2+yband-0x100,
B2) and bottom = min(B3, top+dy). yband starts at (B2-A2)+0x100 and advances by
dy after every row, including rows whose inner loop never ran. All arithmetic
wraps 32 bits; comparisons are signed. The function writes nothing outside its
frame, so the oracle checks the full call sequence plus both blocks staying
byte-identical to what was written into them. renderer_cel_clipped is hooked
(nstack 5) to log and swallow each call; only caller FUN_004fd470 at 0x4fd57a
(measured 2026-12-04).

The expected call sequence is built from the inputs alone, never from the hook
log. A slow-path case with dx == 0 or dy == 0 would hit an IDIV #DE that is out
of scope for this function, so the generator rejects those combinations and the
random fast-path cases are built only from equal-size blocks (which never
divide).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4FD340
CALLEE = 0x4F6510      # renderer_cel_clipped, hooked: (arg2, x, y, &quad, 5) -> eax
GUARD = 64             # guard bytes on both sides of each block, so a stray store is visible
BLOCK = 16             # four dwords per rectangle block
LIMIT = 2_000_000


def i32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >= (1 << 31) else v


def sdiv(num, den):
    """x86 IDIV: signed division truncating toward zero."""
    q = abs(num) // abs(den)
    if num and (num < 0) != (den < 0):
        q = -q
    return q


def model(a, b, mutation=None):
    """The tiles FUN_004fd340 should ask renderer_cel_clipped for, as a list of
    (xacc, yband, left, right, top, bottom) records with arg2 spliced in front
    and the 5 behind by the harness. `a` and `b` are lists of four signed dwords."""
    a0, a1, a2, a3 = a
    b0, b1, b2, b3 = b
    dx = i32(a1 - a0)
    dy = i32(a3 - a2)
    if (dx == i32(b1 - b0)) and (dy == i32(b3 - b2)) and mutation != "no_fast_path":
        yoff = 0 if mutation == "fast_y_no_offset" else 0x100        # bug: drops the +0x100
        # the quad argument on the fast path is the ESI block itself, so the
        # recorded quad is b0..b3 read back from that pointer
        return [(b0 - a0, i32((b3 - a3) + yoff), b0, b1, b2, b3)]

    dbx = i32(b1 - b0)
    dby = i32(b3 - b2)
    if mutation == "numerator_off_by_one":                            # bug: forgets the -1
        nx = sdiv(i32(dbx + dx), dx)
        ny = sdiv(i32(dby + dy), dy)
    else:
        nx = sdiv(i32(dbx + dx - 1), dx)
        ny = sdiv(i32(dby + dy - 1), dy)
    if ny <= 0:
        return []

    calls = []
    ybase = i32(b2 - a2) + 0x100
    carried = b0 - a0           # xacc after the last tile of the previous row
    for _row in range(ny):
        xacc = carried if mutation == "stale_xacc" else b0 - a0
        for _col in range(nx):
            left = i32(a0 + xacc)
            if mutation != "left_unclamped":                          # bug: forgets max(..., B0)
                left = max(left, b0)
            right = min(i32(b1), i32(left + dx))
            if mutation == "right_unclamped":                         # bug: forgets the clamp at B1
                right = i32(left + dx)
            top = max(i32(a2 + ybase - 0x100), b2)
            bottom = min(i32(b3), i32(top + dy))
            calls.append((xacc, ybase, left, right, top, bottom))
            xacc = carried = i32(xacc + dx)
        ybase = i32(ybase + dy)   # advances even when the inner loop never ran
    return calls


def fmt(a2, call):
    rec = (a2 & 0xFFFFFFFF,) + tuple(v & 0xFFFFFFFF for v in call[:6]) + (5,)
    return rec


def fixed_cases():
    """(A words, B words). Every fixture announces a bound and hits it."""
    return [
        # Fast path: both differences equal, positive and negative strides.
        ((10, 25, -3, 7), (90, 105, -9, 1)),           # dx = dbx = 15, dy = dby = 10
        ((30, 26, 9, 7), (5, 1, 4, 2)),                # dx = dbx = -4, dy = dby = -2
        # dx == dbx but dby != dy: the second comparison alone keeps it slow.
        ((4, 7, -2, 1), (10, 13, 6, 8)),               # nx = ny = 1
        # Single tile: both quotients are exactly 1.
        ((0, 3, 5, 7), (9, 10, 4, 5)),                 # dx=3 dy=2; dbx=dby=1
        # Non-exact quotients with different signs on both axes.
        ((0, 3, -4, 1), (6, 11, -6, 0)),               # nx = trunc(7/3) = 2, ny = trunc(8/3) = 2
        # Negative dx: every tile after the first clamps left up to B0.
        ((10, 8, -5, -2), (3, -6, 2, 9)),              # nx = (-12)/(-2) = 6, ny = 9/3 = 3
        # dbx + dx hits the divisor exactly: a dropped "-1" would change nx.
        ((0, 3, -4, 1), (7, 10, -2, 4)),               # nx = trunc(5/3) = 1 (mutant: 6/3 = 2)
        # ny truncates to 0: no call at all, memory and return path only.
        ((0, 4, -6, 1), (4, 4, 5, -4)),                # ny = trunc(-3/7) = 0
        # nx truncates negative while ny is positive: rows run, inner never does.
        ((5, 2, -7, -3), (3, 11, 2, 11)),              # nx = trunc(4/-3) = -1, ny = 12/4 = 3
    ]


def random_cases(rng, n):
    """Random cases in both regimes. One in four is a fast-path case: B is A
    shifted by one constant offset per axis, which makes both differences
    equal without any division. The rest draw words in [-512, 512] and skip
    dx == 0 or dy == 0, since signed IDIV by zero on the slow path would raise
    #DE (out of scope)."""
    cases = []
    while len(cases) < n:
        av = [rng.randint(-512, 512) for _ in range(4)]
        if len(cases) % 4 == 3:
            dx = rng.choice((-64, -8, -3, 3, 8, 64))
            dy = rng.choice((-97, -7, -2, 2, 5, 101))
            bv = [av[0] + dx, av[1] + dx, av[2] + dy, av[3] + dy]
        else:
            bv = [rng.randint(-512, 512) for _ in range(4)]
            if i32(av[1] - av[0]) == 0 or i32(av[3] - av[2]) == 0:
                continue                               # IDIV #DE unless the fast path matches too
        cases.append((av, bv))
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    fixed = fixed_cases()
    if args.count < len(fixed) + 1:
        raise SystemExit(f"--count must be at least {len(fixed) + 1} ({len(fixed)} fixed cases plus one random)")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    state = {"calls": None}

    def hook_fn(e):
        quad_ptr = e.arg(3)
        quad = tuple(machine.r32(quad_ptr + 4 * k) for k in range(BLOCK // 4))
        # record the call including arg2 (index 0) and the trailing constant 5 (index 4)
        state["calls"].append((e.arg(0), e.arg(1), e.arg(2), *quad, e.arg(4)))
        return 0x77

    machine.hook(CALLEE, hook_fn, 5)

    layout = GUARD + BLOCK + GUARD + BLOCK + GUARD
    off_a, off_b = GUARD, 2 * GUARD + BLOCK

    def seed_words(a_words, b_words):
        region = bytearray(((i * 37 + 11) & 0xFF for i in range(layout)))  # pattern so a stray store is visible
        struct.pack_into("<4i", region, off_a, *[i32(v) for v in a_words])
        struct.pack_into("<4i", region, off_b, *[i32(v) for v in b_words])
        return bytes(region)

    def run_case(a_words, b_words, a2):
        state["calls"] = []
        region = seed_words(a_words, b_words)
        base = machine.alloc(layout)
        machine.mu.mem_write(base, region)
        got_ret = machine.call(ADDR, base + off_a, a2, regs={"esi": base + off_b}, limit=LIMIT)
        eip_after = machine.mu.reg_read(emu.UC_X86_REG_EIP)
        if eip_after != emu.RET_MAGIC:      # the stdcall ret 8 unwound to a real return
            raise SystemExit(
                f"A={a_words} B={b_words}: did not reach the return (EIP {eip_after:#x}, eax {got_ret:#x})")
        return list(state["calls"]), machine.read(base, layout), region

    def want_calls(a_words, b_words, a2, mutation):
        return [fmt(a2, call) for call in model(a_words, b_words, mutation)]

    def check(mutation):
        for number, (a_words, b_words) in enumerate(cases):
            a2 = (0xAAAA1234 + 0x9E3779B9 * number) & 0xFFFFFFFF
            got_calls, got_mem, region_in = run_case(a_words, b_words, a2)
            want = want_calls(a_words, b_words, a2, mutation)
            if len(got_calls) != len(want):
                raise SystemExit(f"{tag(mutation)} case {number}: got {len(got_calls)} calls, want {len(want)}")
            for i, (g, w) in enumerate(zip(got_calls, want)):
                if g != w:
                    raise SystemExit(
                        f"{tag(mutation)} case {number}: call {i} differs: "
                        f"got[{i}]={tuple(g)!r} want[{i}]={tuple(w)!r}")
            if got_mem != region_in:      # the function writes nothing outside its frame
                bad = next(k for k in range(layout) if got_mem[k] != region_in[k])
                raise SystemExit(
                    f"{tag(mutation)} case {number}: memory differs at offset {bad}: "
                    f"got 0x{got_mem[bad]:02x} want 0x{region_in[bad]:02x}")

    def tag(mutation):
        return "" if mutation is None else f"mutation {mutation}"

    rng = random.Random(args.seed)
    cases = fixed + random_cases(rng, args.count - len(fixed))
    check(None)
    print(f"ok: {len(cases)} cases of FUN_004fd340 (tile_rect_fill)")
    if args.mutation_check:
        for mutation in ("no_fast_path", "fast_y_no_offset", "numerator_off_by_one",
                         "left_unclamped", "right_unclamped", "stale_xacc"):
            try:
                check(mutation)
            except SystemExit as err:
                print(f"caught {mutation}: {err}")
            except RuntimeError as err:
                # a mutant that makes the real code divide by zero crashes it too,
                # which is proof the expected sequence changed
                print(f"caught {mutation}: game.exe faulted (mutant diverges): {err}")
            else:
                raise SystemExit(f"FAIL mutation {mutation} not caught")


if __name__ == "__main__":
    main()