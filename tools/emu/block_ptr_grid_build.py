# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00475d30 (block_ptr_grid_build) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python block_ptr_grid_build.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00475d30

FUN_00475d30 takes two dword stack arguments, N in [ebp+8] and M in [ebp+c],
and is stdcall ret 8. It allocates 4*N*N*M bytes through FUN_00517993 (size in
ECX) and fills the buffer with dword pointers into fixed 0x100-byte blocks of
DAT_007b5c10, a BSS region that is zero at startup and has no writer found in
the image. When N == 0 it returns the fresh allocation untouched.  The oracle
hooks FUN_00517993 with a sentinel-filled block and checks the requested size,
that EAX is that block, the written dwords, and that every other byte of the
block keeps the sentinel (the whole block when N == 0).

For each outer pass i (counter [ebp-8], 0..N-1) the inner pass counter runs N
times with signed dividend A = (k - i) * 0x10000 at step k. Each pass through
the IDIV section reloads the accumulator from i << 16, computes q = IDIV(A, M)
truncated toward zero, and writes M consecutive dwords. Every written dword is
DAT_007b5c10 + idx * 0x100 where

    idx = ((acc + (sign(acc) ? 0xffff : 0)) >> 16 arithmetic) & 0xff

and acc accumulates q after each write within one IDIV pass. The only caller
is FUN_00475df0 at 0x475e99, which passes N = M = 0x20 once during init and
stores the result in DAT_007b954c; the buffer is released through FUN_00475ef0.

The CDQ/AND 0xffff fixup before the arithmetic shift exists for negative
accumulators, but with a bounded allocation acc never leaves [0, i<<16], so it
only becomes observable at N >= 0x8000; the model keeps it faithful anyway.

Draws use N and M from 0 to 6 plus a few larger pairs, so both loop counters
hit their bounds and truncated division differs visibly from floor division
whenever the dividend is negative (k < i with a remainder).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x475D30

MASK = 0xFFFFFFFF
TABLE_BASE = 0x7B5C10          # DAT_007b5c10: zero at startup, no image writer
ALLOC = 0x517993               # the allocator, size in ECX; hooked here
SENTINEL = 0xCD                # fill byte of every hooked allocation
TAIL = 16                      # sentinel bytes past the requested size


def sgn_mask(value):
    """CDQ then AND EDX,0xffff: 0 for non-negative, 0xffff when the sign bit is set."""
    return 0xFFFF if value >= 0x80000000 else 0


def signed(value):
    return value - 0x100000000 if value >= 0x80000000 else value


def model(n_in, m_in, mutation):
    """The expected sequence of written dwords, in buffer order."""
    out = []
    if (n_in & MASK) == 0:                 # CMP with ECX=0 + JBE: unsigned equal only
        return out
    carry = 0                             # used only by the reload_dropped mutant
    passes = n_in + 1 if mutation == "outer_extra_pass" else n_in   # buggy loop bound
    for i in range(passes):               # outer pass counter [ebp-8]
        pass_acc = (i << 16) & MASK       # accumulator source, reloaded per IDIV pass
        for k in range(n_in):              # inner step: signed dividend (k - i) << 16
            sa = signed((k - i) * 0x10000)
            if mutation == "q_floor_div":  # bug: Python floor division instead of IDIV truncation
                q = sa // m_in
            else:                          # IDIV truncates toward zero
                q = sa // m_in if sa >= 0 else -((-sa) // m_in)
            if mutation == "reload_dropped":       # bug: keep the accumulator across steps
                acc = carry
            else:
                acc = pass_acc
            for _ in range(m_in):
                tmp = (acc + sgn_mask(acc)) & MASK
                if mutation == "sar_is_logical":    # bug: SHR instead of SAR after the fixup
                    idx = (tmp >> 16) & 0xFF
                else:
                    idx = (signed(tmp) >> 16) & 0xFF   # SAR 16, then MOVZX AL
                if mutation == "idx_off_by_one":    # bug: block index shifted one up
                    idx = (idx + 1) & 0xFF
                stride = 0x80 if mutation == "stride_half" else 0x100
                out.append(TABLE_BASE + idx * stride)
                acc = (acc + signed(q)) & MASK
            carry = acc
    return out


def draw(rng):
    """Cases from both loop extremes plus a few larger pairs."""
    n = rng.choice((0, 0, 1, 1, 2, 3, 4, 5, 6))
    m = rng.choice((1, 1, 2, 3, 4, 5, 6))
    if rng.random() < 0.05:
        n = rng.randrange(7, 12)
        m = rng.randrange(1, 6)
    return n, m


class Allocs:
    """Hook for FUN_00517993: each call gets a fresh sentinel-filled block of
    the requested size plus TAIL bytes, and is logged as (size, pointer)."""

    def __init__(self, machine):
        self.log = []
        machine.hook(ALLOC, self.alloc, 0)

    def alloc(self, machine):
        size = machine.mu.reg_read(UC_X86_REG_ECX)
        ptr = machine.alloc(size + TAIL, zero=False)
        machine.mu.mem_write(ptr, bytes([SENTINEL]) * (size + TAIL))
        self.log.append((size, ptr))
        return ptr


def run_one(machine, allocs, n_in, m_in, mutation):
    """One call; returns (buffer pointer, list of problems).  Checks the single
    allocation's size, that EAX is that allocation, every written dword, and
    that the rest of the block (all of it when N == 0) keeps the sentinel."""
    allocs.log = []
    got_ptr = machine.call(ADDR, n_in & MASK, m_in & MASK, limit=5_000_000) & MASK
    want = model(n_in, m_in, mutation)
    size_want = (4 * n_in * n_in * m_in) & MASK
    if mutation == "alloc_size_halved":     # bug: two bytes per entry instead of four
        size_want = (2 * n_in * n_in * m_in) & MASK
    problems = []
    if len(allocs.log) != 1:
        return got_ptr, [f"{len(allocs.log)} allocations, want 1"]
    size, ptr = allocs.log[0]
    if size != size_want:
        problems.append(f"allocation size {size:#x} want {size_want:#x}")
    if got_ptr != ptr:
        problems.append(f"EAX={got_ptr:#x} want the allocation {ptr:#x}")
    image = machine.read(ptr, size + TAIL)
    for j, expected in enumerate(want):
        after = int.from_bytes(image[4 * j:4 * j + 4], "little")
        if after != expected:
            problems.append(f"entry[{j}]={after:#x} want={expected:#x}")
            break
    rest = image[4 * len(want):]
    if rest != bytes([SENTINEL]) * len(rest):
        index = next(i for i, b in enumerate(rest) if b != SENTINEL)
        problems.append(f"byte {4 * len(want) + index:#x} past the entries changed")
    return got_ptr, problems


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rng = random.Random(args.seed)
    machine = emu.Emu(str(exe))
    allocs = Allocs(machine)
    cases = [draw(rng) for _ in range(args.count)]

    def check_one(n_in, m_in, mutation):
        return run_one(machine, allocs, n_in, m_in, mutation)[1]

    for number, (n_in, m_in) in enumerate(cases):
        problems = check_one(n_in, m_in, None)
        if problems:
            raise SystemExit(f"case {number}: N={n_in} M={m_in}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_00475d30 (block_ptr_grid_build)")

    if args.mutation_check:
        for mutation in ("q_floor_div", "reload_dropped", "outer_extra_pass",
                         "idx_off_by_one", "stride_half", "alloc_size_halved"):
            caught = None
            for number, (n_in, m_in) in enumerate(cases):
                problems = check_one(n_in, m_in, mutation)
                if problems:
                    caught = (number, n_in, m_in, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: case {caught[0]} N={caught[1]} M={caught[2]} {caught[3]}")


if __name__ == "__main__":
    main()
