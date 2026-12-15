# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004f71a0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python rle_light_blit.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004f71a0

`FUN_004f71a0` (849 bytes, 0x4f71a0..0x4f74f1 incl. the 32-entry table at
0x4f74f4) is the RLE half of the block light blit: lighting.md puts it on the same
path as `FUN_004f6bb0` ("Iso blocks go through FUN_004f6bb0, RLE ones
FUN_004f71a0"). Its two callers are `FUN_004f8120` (wall block: 32 columns) and
`FUN_004f8850` (block corner rows: the pair that also picks FUN_004f6bb0 on flag
bit 2 of +8).

Calling shape (from `RET 0x18` and the prologue): EDX = destination base, ECX =
the control-stream buffer pointer, then six stack dwords a1..a6 pushed right to
left. No meaningful return value; execution ends at the caller's RET_MAGIC.

Per iteration of the outer loop (counter [EBP+0x18] = a5, checked only at entry
and at the tail):

- two control bytes b0, b1 are read from the stream and consume it;
- a zero pair advances one row: t1 += a2, t2 += a4 (both 32-bit slots seeded with
  a1 / a3), dst += stride (the dword at 0x7d544c), counter -= 1; the ramp pointer
  is rebuilt from the new slots and ESI snaps to the new dst;
- otherwise a run: dst first moves by b0, then n = b1 pixels are written high to
  low — pixel i (n-1 down to 0) takes the ramp byte at ptr+i, the mask byte from
  the stream right after the pair, and writes palette[(ramp << 8) | mask] from
  the 64 KiB table at 0x7d2348 — then dst/stream/ramp pointer advance by n. A run
  with b1 - 1 > 0x1f writes nothing but still advances by n (the indirect jump at
  0x4f7231 has no entry above index 31).

The ramp pointer is ((t1 >> s) << 5 + (t2 >> s)) << 5 + 0x7ca320 with arithmetic
shifts by CL & 0x1f (s = a6; both callers pass 7 or 8), wrapped mod 2^32 at each
stage.

The oracle controls its inputs instead of waiting for game state: the ramp window,
the palette span and the control stream are filled with deterministic formulas
shared by rig and model. The observable is the ordered byte-write trace (dst
offsets and values via a write callback), plus dirty checks on the three read-only
regions and the stride global. Eight mutants (`pal_index_swapped`,
`entry_pointer_shift_dropped`, `pixel_order_reversed`,
`stride_dropped_row_advance`, `mask_base_offset`, `src_advance_dropped`,
`long_run_written`, `stride_sign_flip`) are planted in the model only; fixed case 0
carries three rows, runs of every width class and a long-run skip, so it alone
fires the whole set.

Trace date: 2026-12-13.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import unicorn.x86_const
from unicorn import UC_HOOK_MEM_WRITE

import emu

UC_X86_REG_EIP = unicorn.x86_const.UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F71A0                # the blit itself; RET 0x18, EDX dst + ECX stream
STRIDE_G = 0x7D544C            # destination row stride global (read per row)
RAMP = 0x7CA320                # light ramp base; the pointer is built from a1/a3
PAL = 0x7D2348                 # palette table base, 64 KiB of 16-bit indices

# the controlled windows. The generator keeps every computed pointer inside them
RAMP_LO, RAMP_HI = RAMP - 0x6000, RAMP + 0x5000
PAL_SPAN = 0x10000             # covers every (ramp << 8) | mask index
DST_SIZE = 0x8000              # destination span a case may touch
MARGIN = 0x100                 # slack on both sides so no store can leave the mapping
CTRL_SIZE = 0x400              # control stream, zero-padded past the case's bytes
CALL_LIMIT = 2_000_000


def ramp_fill(addr):
    """The byte the controlled ramp window holds at an absolute address."""
    return ((addr >> 3) * 41 + (addr & 0xFF) * 7 + 29) & 0xFF


def pal_fill(index):
    """The byte the controlled palette holds for a 16-bit index."""
    return ((index >> 8) * 53 + (index & 0xFF) * 131 + 17) & 0xFF


def pal_byte(index, stride):
    """The palette byte at an index, including the stride word stamped inside it."""
    offset = index - (STRIDE_G - PAL)
    if 0 <= offset < 4:
        return (stride >> (8 * offset)) & 0xFF
    return pal_fill(index)


# ---- the model ----------------------------------------------------------------

M = 0xFFFFFFFF


def _s32(v):
    v &= M
    return v - 0x100000000 if v >= 0x80000000 else v


def _sar(v, n):
    """x86 SAR: arithmetic shift with the count masked to five bits."""
    return (_s32(v) >> (n & 31)) & M


def _pointer(t1, t2, s, entry, mutation=None):
    u = _sar(t1, s)
    v = _sar(t2, s)
    if entry and mutation == "entry_pointer_shift_dropped":
        # decoy: the s1 term joins without its own << 5 stage
        inner = (u + v) << 5
    else:
        inner = (u << 5) + v
    return ((inner << 5) + RAMP) & M


def model_case(case, mutation=None):
    """The ordered write trace FUN_004f71a0 should produce on this case."""
    a1, a2, a3, a4, count, s, stride, ctrl = case
    ctrl = bytes(ctrl) + b"\x00" * (CTRL_SIZE - len(ctrl))
    writes = []
    t1, t2 = a1 & M, a3 & M
    pos = 0                    # stream cursor; masks read from here + i
    dst = 0                    # current destination offset in the buffer

    row_base = 0              # EDX / [EBP-0x4]: advances by stride only
    dst = 0                   # ESI: the intra-row cursor, reset to row_base each row

    ptr = _pointer(t1, t2, s, True, mutation)
    while count != 0:
        b0, b1 = ctrl[pos], ctrl[pos + 1]
        pos += 2
        if b0 == 0 and b1 == 0:
            t1 = (t1 + a2) & M
            t2 = (t2 + a4) & M
            if mutation != "stride_dropped_row_advance":
                sign = -1 if mutation == "stride_sign_flip" else 1
                row_base += sign * _s32(stride)
            dst = row_base                      # MOV ESI,EDX: the cursor snaps back
            count = (count - 1) & M
            ptr = _pointer(t1, t2, s, False, mutation)
        else:
            dst += b0                     # ADD ESI,EBX
            ptr = (ptr + b0) & M
            n = b1
            write_all = n <= 32 or mutation == "long_run_written"
            if write_all:
                span = min(n, 32) if mutation == "long_run_written" else n
                indexes = range(span - 1, -1, -1)
                if mutation == "pixel_order_reversed":
                    indexes = range(span)
                mask_base = pos + 2 if mutation == "mask_base_offset" else pos
                for i in indexes:
                    ramp_byte = ramp_fill(ptr + i) & 0xFF
                    mask = ctrl[mask_base + i] & 0xFF
                    index = ((ramp_byte << 8) | mask) & 0xFFFF
                    if mutation == "pal_index_swapped":
                        index = ((mask << 8) | ramp_byte) & 0xFFFF
                    writes.append((dst + i, pal_byte(index, stride)))
            tail = 0 if mutation == "src_advance_dropped" else n   # ADD ESI/EDI/EAX,ECX
            dst += tail
            pos += tail
            ptr = (ptr + n) & M
    return tuple(writes)


# ---- the rig ------------------------------------------------------------------

class Rig:
    """One emulator with the controlled windows filled; each case re-rolls its buffers."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        m = self.machine
        win_len = RAMP_HI - RAMP_LO
        self.ramp_expect = bytes(ramp_fill(RAMP_LO + k) for k in range(win_len))
        m.mu.mem_write(RAMP_LO, self.ramp_expect)
        self.pal_expect = bytes(pal_fill(k) for k in range(PAL_SPAN))
        m.mu.mem_write(PAL, self.pal_expect)
        block = m.alloc(DST_SIZE + 2 * MARGIN)
        self.D = block + MARGIN          # the writable span starts here
        self.CTRL = m.alloc(CTRL_SIZE)
        self.writes = []
        self.recording = False
        m.mu.hook_add(UC_HOOK_MEM_WRITE, self._on_write)

    def _on_write(self, mu, access, addr, size, value, user):
        if self.recording and size == 1:
            self.writes.append((addr - self.D, value))

    def run(self, case):
        a1, a2, a3, a4, count, s, stride, ctrl = case
        m = self.machine
        span_lo, span_hi = _dst_span(case)
        if span_lo < -MARGIN or span_hi >= DST_SIZE + MARGIN:
            raise AssertionError(f"case {tuple(case)!r}: dst span [{span_lo:#x},{span_hi:#x}] overflows")

        if len(ctrl) > CTRL_SIZE:
            raise AssertionError(f"case {tuple(case)!r}: control stream exceeds {CTRL_SIZE} bytes")
        ctrl_bytes = bytes(ctrl) + b"\x00" * (CTRL_SIZE - len(ctrl))
        m.mu.mem_write(self.CTRL, ctrl_bytes)
        m.w32(STRIDE_G, stride & M)
        dst_init = bytes((k * 31 + 7) & 0xFF for k in range(DST_SIZE + 2 * MARGIN))
        m.mu.mem_write(self.D - MARGIN, dst_init)   # refill the whole block incl. slack
        before = self.snapshot()

        self.recording = True
        self.writes = []
        try:
            m.call(FUNC, a1, a2, a3, a4, count, s, ecx=self.CTRL, edx=self.D, limit=CALL_LIMIT)
        finally:
            self.recording = False

        got = {"trace": tuple(self.writes),
               "eip": m.mu.reg_read(UC_X86_REG_EIP),
               "dirty": tuple(name for name in before
                              if self.snapshot()[name] != before[name])}
        return got

    def snapshot(self):
        m = self.machine
        return {
            "ramp": m.read(RAMP_LO, RAMP_HI - RAMP_LO),
            "pal": m.read(PAL, PAL_SPAN),
            "ctrl": m.read(self.CTRL, CTRL_SIZE),
            "stride": m.r32(STRIDE_G),
        }


def _dst_span(case):
    """The widest [low, high] dst offset a case can reach; used to bound the buffer."""
    _, _, _, _, _, s, stride, ctrl = case
    lo, hi = 0, 0
    t1 = case[0] & M
    t2 = case[2] & M
    ctrl = bytes(ctrl) + b"\x00" * (CTRL_SIZE - len(ctrl))   # the rig's padding: zeros keep coming
    pos, row_base, dst = 0, 0, 0
    lo, hi = None, None
    count = case[4]
    while count != 0:
        b0, b1 = ctrl[pos], ctrl[pos + 1]
        pos += 2
        if b0 == 0 and b1 == 0:
            t1 = (t1 + case[1]) & M
            t2 = (t2 + case[3]) & M
            row_base = _s32(row_base) + _s32(stride)
            dst = row_base
            count = (count - 1) & M
        else:
            base = dst + b0
            if lo is None or base < lo:
                lo = base
            top = base + min(b1, 32)
            if hi is None or top > hi:
                hi = top
            dst = base + b1
            pos += b1                     # the tail skips the n mask bytes
    return (lo or 0), (hi if hi is not None else 0)


# ---- cases --------------------------------------------------------------------

def _row_builder(rows):
    """A control stream built the way the function walks it: each run contributes its
    two pair bytes plus n mask bytes right behind them, and a row ends with one zero
    pair. Positions are correct by construction."""
    out = bytearray()
    for runs in rows:
        fill = 0
        for b0, n in runs:
            out += bytes((b0 & 0xFF, n & 0xFF))
            for k in range(n):
                out.append(((fill * 13 + 5) & 0xFF) if fill % 4 else ((k * 7 + 29) & 0xFF))
                fill += 1
        out += bytes((0, 0))
    while len(out) < 16:
        out.append(0)
    return bytes(out)


def fixed_cases():
    """Six hand-built cases; every mutant fires from at least one of them (most from
    case 0)."""
    # c0: three rows, runs of every width class and a long-run skip on the middle row
    c0 = (0x100, 0x20, -0x80, 0x40, 3, 7, 0x1C0,
          _row_builder([[(1, 5)], [(2, 9), (6, 33)], [(3, 2), (0x41, 1)]]))
    # c1: count zero — entry guard, nothing runs at all
    c1 = (0x50, 0x10, 0x30, -0x10, 0, 8, 0x40, _row_builder([[(1, 2)]]))
    # c2: edge pair values per row — b0 nonzero / b1 zero, and a long run of b1 = 255
    c2 = (0x80, 0x08, 0x90, -0x08, 2, 6, -0x60, _row_builder([[(4, 0)], [(7, 255)]]))
    # c3: only long runs — the skip path carries every row
    c3 = (0xC0, 0x18, -0xA0, 0x30, 2, 8, 0x90, _row_builder([[(0, 64)], [(5, 200)]]))
    # c4: small stride stacking rows near each other
    c4 = (-0xF0, -0x18, 0xE0, 0x28, 3, 6, 7, _row_builder([[(1, 3)], [(2, 4)], []]))
    # c5: one row only — the stream's tail sits past where the counter stops
    c5 = (0xA0, 0x30, -0x90, 0x60, 1, 7, 0xB0, _row_builder([[(1, 4), (2, 8)]]))
    return [c0, c1, c2, c3, c4, c5]


MUTATIONS = (
    "pal_index_swapped", "entry_pointer_shift_dropped", "pixel_order_reversed",
    "stride_dropped_row_advance", "mask_base_offset", "src_advance_dropped",
    "long_run_written", "stride_sign_flip",
)


def random_case(rng):
    """One random case; values stay inside the controlled windows and dst bounds."""
    while True:
        count = rng.randrange(1, 5)
        s = rng.choice((6, 7, 8))
        t1 = rng.randrange(0, 0x200)
        t2 = rng.randrange(0, 0x200)
        a2 = rng.choice((-32, -16, -8, 0, 8, 16, 32))
        a4 = rng.choice((-32, -16, -8, 0, 8, 16, 32))
        stride = rng.choice((1, 3, 7, 0x21, 0x100)) * rng.choice((1, -1))

        # a stream with `count` rows of runs; widths drawn from both sides of the gate
        rows = []
        for _ in range(count):
            rows.append([(rng.choice((0, 1, 2, 5, 8, 0x2F)),
                          rng.choice((0, 1, 1, 2, 3, 9, 17, 32, 33, 64, 0xB0)))
                         for _ in range(rng.randrange(1, 4))])
        ctrl = _row_builder(rows)
        if len(ctrl) > CTRL_SIZE:
            continue

        case = (t1, a2, t2, a4, count, s, stride, ctrl)
        try:
            lo, hi = _dst_span(case)
            ptr_ok = all(RAMP_LO + 0x40 <= p < RAMP_HI - 0x40 for p in _ptr_track(case))
        except IndexError:
            continue
        if lo >= 0 and hi < DST_SIZE and ptr_ok:
            return case


def _ptr_track(case):
    """Every ramp pointer a case can compute, for the window check."""
    _, _, _, _, _, s, _, ctrl = case
    t1, t2 = case[0] & M, case[2] & M
    pos, count = 0, case[4]
    ptrs = []
    ptr = _pointer(t1, t2, s, False)
    ptrs.append(ptr)
    while count != 0 and pos < len(ctrl):
        b0, b1 = ctrl[pos], ctrl[pos + 1] if pos + 1 < len(ctrl) else 0
        pos += 2
        if b0 == 0 and b1 == 0:
            t1 = (t1 + case[1]) & M
            t2 = (t2 + case[3]) & M
            count = (count - 1) & M
            ptr = _pointer(t1, t2, s, False)
            ptrs.append(ptr)
        else:
            ptr = (ptr + b0) & M
            ptrs.append(ptr)
            if b1:
                ptrs.append((ptr + b1 - 1) & M)
            pos += b1
            ptr = (ptr + b1) & M
    return ptrs


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = {"trace": model_case(case, mutation), "eip": emu.RET_MAGIC, "dirty": ()}
        if got["trace"] != want["trace"]:
            first = next((k for k, (g, w) in enumerate(zip(got["trace"], want["trace"], strict=False))
                          if g != w), min(len(got["trace"]), len(want["trace"])))
            return (f"case {number} FUN_{FUNC:08x}: trace[{first}] got={got['trace'][first:first+1]} "
                    f"want={want['trace'][first:first+1]}")
        if got["eip"] != want["eip"]:
            return f"case {number} FUN_{FUNC:08x}: eip got={got['eip']:08x}"
        if got["dirty"] != want["dirty"]:
            return f"case {number} FUN_{FUNC:08x}: dirty got={got['dirty']}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    data = exe.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()