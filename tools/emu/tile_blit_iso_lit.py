# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x4f7850 isometric tile blit with lighting of game.exe 1.14d
against a model transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python tile_blit_iso_lit.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004f7850

`FUN_004f7850` (1006 bytes, 0x4f7850..0x4f7c3e, RET 0x20) blits an RLE
tile stream with the light tables. The stack args: the source stream,
the destination (the first row start), the light X coord and its
per-row delta, the light Y coord and its per-row delta, the separator
count A7 and the shift A8. ECX carries a column offset added to the
cell column, EDX the starting row X.

The light pointer starts at 0x7ca320 + ((((A3 >> sh) << 5) + (A5 >> sh))
<< 5) with sh = A8 & 31 and signed shifts. A7 <= 0 (signed) answers the
pointer at once. The row loop reads a cell pair (h0, h1) and advances
the stream by 2. A (0, 0) pair ends the row: the row start jumps one
stride (0x7d544c), X and the separator count step by 1, the light slots
step by their deltas and the light pointer rebuilds. Any other pair is
a cell: X >= 0x7c97a0 (signed) stops with the light pointer of the
cell, before its advance; otherwise the destination and the light
pointer step h0, and X < 0x7d2334 (signed) consumes the cell with h1
and no write.

A drawn cell clips its columns [t, t + h1), t = (dest - row start) +
ECX, against [0x7ca318, 0x7d233c): left = max(clip_l - t, 0), right =
min(max(clip_r - t, 0), h1), count = right - left, and a blit needs
count > 0 (signed) and count - 1 <= 31 (unsigned), the jump table at
0x4f7c40 holding one block per count. Pixel off: dest[off] =
0x7d2348[(ramp[lp + h0 + off] << 8) | src[off]], the ramp byte read at
the light pointer plus h0. The answer is the light pointer reached.

Callers: two references. XrefsTo (2026-12-12):
`004f8276 -> 004f7850 [UNCONDITIONAL_CALL] in FUN_004f8120`
`004f8a45 -> 004f7850 [UNCONDITIONAL_CALL] in d2d_tile_blit_clip_lit`

Provenance: disassembled 2026-12-12 with Ghidra headless (`Disasm
0x4f7850 0x4f7c60`, `XrefsTo 0x4f7850`, `Disasm 0x4f8120 0x4f82e0`,
`Disasm 0x4f89f0 0x4f8ac0`). The slices:

    004f787d  ADD EAX,0x7ca320            ; the light pointer start
    004f7882  CMP dword ptr [EBP + 0x20],0x0
    004f7886  JLE 0x004f7c35              ; A7 <= 0: answer lp
    ...
    004f78ad  (0,0): row_start += [0x7d544c], X++, rows++, light slots
                     step, lp rebuilds
    004f78f1  CMP EDI,[0x7c97a0] / JGE    ; the stop test
    004f7907  CMP EDI,[0x7d2334] / JL     ; the skip test
    004f791e  MOV ECX,[0x7ca318] ...      ; left = max(clip_l - t, 0)
    004f793b  MOV ECX,[0x7d233c] ...      ; right = min(max(clip_r-t,0), h1)
    004f7969  CMP ECX,0x1f / JA           ; count - 1 > 31: no blit
    004f7972  JMP [ECX*4 + 0x4f7c40]      ; the per-count blocks
    004f7979  MOVZX ECX,[EAX+0x1f] ...    ; pixel: LUT[(ramp<<8)|src]
    ...
    004f7c1f  ADD EAX,EDI                 ; lp += h1
    004f7c29  CMP rows,[A7] / JL 0x4f7892 ; the loop
    004f7c3b  RET 0x20
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F7850
END = 0x4F7C3E
NAME = "tile_blit_iso_lit"
CALL_LIMIT = 200_000
M32 = 0xFFFFFFFF

RAMP_BASE = 0x7CA320     # the light ramp table, 32-byte entries
RAMP_LEN = 0x8000        # the fill covers [0x7ca320, 0x7d2320)
LUT_ADDR = 0x7D2348      # the light look-up table, 32 levels x 256
LUT_LEN = 0x2000         # the fill covers [0x7d2348, 0x7d4348)
VIEW_W = 0x7C97A0        # the stop test: X >= it ends the blit
CLIP_L = 0x7CA318        # the clip column left edge
ROW_SKIP = 0x7D2334      # rows below it consume cells with no write
CLIP_R = 0x7D233C        # the clip column right edge
STRIDE_G = 0x7D544C      # the frame buffer row stride

SRC_SIZE = 0x4000
DEST_SIZE = 0x8000

STOCK = bytes.fromhex(
    "558bec83ec148b4510538b5d0c56894d"
    "f48b4d24d3f8578b7d18d3ffc1e0058b"
    "f3c745f80000000003c7c1e0050520a3"
    "7c00837d20000f8ea90300008955fc8b"
    "55080fb63a0fb64a0183c20183c20185"
    "ff897d08894df0754585c975418b7d18"
    "037d1c8b4d24031d4c547d00b8010000"
    "000145f80145fc8b4510034514897d18"
    "894510d3f8d3ff895d0c8bf3c1e00503"
    "c7c1e0050520a37c00e93b0300008b7d"
    "fc3b3da0977c000f8d380300008b7d08"
    "03f703c78b7dfc3b3d34237d000f8c10"
    "0300008d3c1103ce897d08894dec8b0d"
    "18a37c008bfe2bfb037df433dbf7df03"
    "cf85c90f9ec383eb0123d98b0d3c237d"
    "0003f933c985ff0f9ec183e90123cf8b"
    "7df03bcf7c028bcf2bcb85c90f8eb402"
    "000083c1ff03f303d383f91f0f87a402"
    "0000ff248d407c4f000fb6481f0fb65a"
    "1fc1e1088a8c1948237d00884e1f0fb6"
    "481e0fb65a1ec1e1088a8c1948237d00"
    "884e1e0fb6481d0fb65a1dc1e1088a8c"
    "1948237d00884e1d0fb6481c0fb65a1c"
    "c1e1088a8c1948237d00884e1c0fb648"
    "1b0fb65a1bc1e1088a8c1948237d0088"
    "4e1b0fb6481a0fb65a1ac1e1088a8c19"
    "48237d00884e1a0fb648190fb65a19c1"
    "e1088a8c1948237d00884e190fb64818"
    "0fb65a18c1e1088a8c1948237d00884e"
    "180fb648170fb65a17c1e1088a8c1948"
    "237d00884e170fb648160fb65a16c1e1"
    "088a8c1948237d00884e160fb648150f"
    "b65a15c1e1088a8c1948237d00884e15"
    "0fb648140fb65a14c1e1088a8c194823"
    "7d00884e140fb648130fb65a13c1e108"
    "8a8c1948237d00884e130fb648120fb6"
    "5a12c1e1088a8c1948237d00884e120f"
    "b648110fb65a11c1e1088a8c1948237d"
    "00884e110fb648100fb65a10c1e1088a"
    "8c1948237d00884e100fb6480f0fb65a"
    "0fc1e1088a8c1948237d00884e0f0fb6"
    "480e0fb65a0ec1e1088a8c1948237d00"
    "884e0e0fb6480d0fb65a0dc1e1088a8c"
    "1948237d00884e0d0fb6480c0fb65a0c"
    "c1e1088a8c1948237d00884e0c0fb648"
    "0b0fb65a0bc1e1088a8c1948237d0088"
    "4e0b0fb6480a0fb65a0ac1e1088a8c19"
    "48237d00884e0a0fb648090fb65a09c1"
    "e1088a8c1948237d00884e090fb64808"
    "0fb65a08c1e1088a8c1948237d00884e"
    "080fb648070fb65a07c1e1088a8c1948"
    "237d00884e070fb648060fb65a06c1e1"
    "088a8c1948237d00884e060fb648050f"
    "b65a05c1e1088a8c1948237d00884e05"
    "0fb648040fb65a04c1e1088a8c194823"
    "7d00884e040fb648030fb65a03c1e108"
    "8a8c1948237d00884e030fb648020fb6"
    "5a02c1e1088a8c1948237d00884e020f"
    "b648010fb65a01c1e1088a8c1948237d"
    "00884e010fb6080fb612c1e1088a8c11"
    "48237d00880e8b55088b75ec8b5d0c03"
    "c7eb0603f103c103d18b4df83b4d200f"
    "8c5dfcffff5f5e5b8be55dc22000"
)
assert len(STOCK) == END - FUNC


def ramp_pattern():
    """The ramp bytes: 32 levels of light, 0..31."""
    return bytes(((j * 191) ^ (j >> 5)) & 0x1F for j in range(RAMP_LEN))


def lut_pattern():
    """The look-up table bytes over the 32 x 256 index space."""
    return bytes(((i * 211) ^ (i >> 8) ^ 0x6D) & 0xFF for i in range(LUT_LEN))


RAMP = ramp_pattern()
LUT = lut_pattern()


def wrap(v):
    return v & M32


def s32(v):
    v &= M32
    return v - 0x100000000 if v >= 0x80000000 else v


def ramp_byte(addr, mutation):
    """The ramp byte at a light pointer address; bounded to the fill."""
    off = wrap(addr) - RAMP_BASE
    if not 0 <= off < RAMP_LEN:
        raise SystemExit(f"light pointer 0x{wrap(addr):08x} outside the "
                         f"ramp fill [0x{RAMP_BASE:08x}, "
                         f"0x{RAMP_BASE + RAMP_LEN:08x})")
    return RAMP[off]


def lp_of(a3slot, a5slot, sh, mutation):
    """The light pointer of the light slots: the base plus the index
    (v3 << 5 + v5) << 5, v3 and v5 the signed shifted slots."""
    if mutation == "shift_double":
        sh = 2 * sh
    v3 = s32(a3slot) >> sh
    v5 = s32(a5slot) >> sh
    if mutation == "idx_scale_dropped":
        idx = wrap(v3 + v5)
    else:
        idx = wrap(wrap(v3 << 5) + v5)
    return wrap(RAMP_BASE + wrap(idx << 5))


def model(case, mutation=None):
    """Transcribe the function: the answer register, the destination
    bytes and the untouched source mirror."""
    sh = case["a8"] & 31
    a3 = wrap(case["a3"])
    a4 = wrap(case["a4"])
    a5 = wrap(case["a5"])
    a6 = wrap(case["a6"])
    a7 = s32(case["a7"])
    ecx_base = wrap(case["ecx"])
    x = wrap(case["x"])
    view_w = wrap(case["view_w"])
    row_skip = wrap(case["row_skip"])
    clip_l = wrap(case["clip_l"])
    clip_r = wrap(case["clip_r"])
    stride = wrap(case["stride"])

    src = case["src"]
    # the reads come from the zero padded mirror: a swap mutation can
    # walk past the stream end into the zeros, as the emulator does
    src_buf = bytearray(SRC_SIZE)
    src_buf[:len(src)] = src
    dest_buf = bytearray(DEST_SIZE)

    row_start = 0
    dest = 0
    rows = 0
    lp = lp_of(a3, a5, sh, mutation)
    if a7 <= 0:
        return {"eax": lp, "dest": bytes(dest_buf), "src": bytes(src_buf)}

    pos = 0
    while True:
        if mutation == "h0_h1_read_swapped":
            h0, h1 = src_buf[pos + 1], src_buf[pos]
        else:
            h0, h1 = src_buf[pos], src_buf[pos + 1]
        pos += 2
        if h0 == 0 and h1 == 0:
            # (0, 0): the row ends, the next row starts
            if mutation != "row_stride_zero":
                row_start = wrap(row_start + stride)
            a5 = wrap(a5 + a6)
            rows += 1
            if mutation == "empty_x_by_2":
                x = wrap(x + 2)
            elif mutation != "x_static_on_empty":
                x = wrap(x + 1)
            a3 = wrap(a3 + a4)
            dest = row_start
            lp = lp_of(a3, a5, sh, mutation)
        else:
            if s32(x) >= s32(view_w) + (1 if mutation == "view_limit_inclusive" else 0):
                break
            if mutation != "dest_h0_missing":
                dest = wrap(dest + h0)
            if mutation != "light_h0_missing":
                lp += h0
            if s32(x) < s32(row_skip) + (1 if mutation == "row_skip_inclusive" else 0):
                dest = wrap(dest + h1)
                if mutation != "light_h1_missing":
                    lp += h1
                pos += h1
            else:
                next_src = pos + h1
                dest_end = wrap(dest + h1)
                if mutation == "dest_end_without_h0":
                    dest_end = wrap(dest - h0 + h1)
                if mutation == "t_without_row_start":
                    t_off = s32(dest + ecx_base)
                else:
                    t_off = s32(wrap(dest - row_start) + ecx_base)
                t = wrap(t_off)
                vL = wrap(clip_l - t)
                left = vL if s32(vL) > 0 else 0
                if mutation == "left_clip_off_by_one":
                    vL = wrap(vL + 1)
                    left = vL if s32(vL) > 0 else 0
                vR = wrap(clip_r - t)
                if mutation == "right_clip_off_by_one":
                    vR = wrap(clip_r - t + 1)
                right = vR if s32(vR) > 0 else 0
                if right >= h1:
                    right = h1
                count = wrap(right - left)
                if mutation == "count_cap_blits" and s32(count) > 32:
                    count = 32
                blit = s32(count) > 0
                if blit and (count - 1) & M32 > 31:
                    blit = False
                if blit:
                    src2 = pos + left
                    dest += left
                    for off in range(count - 1, -1, -1):
                        lb = src_buf[src2 + off]
                        rb = ramp_byte(lp + off, mutation)
                        if mutation == "lut_index_swapped":
                            # the swap cannot exceed the table; keep the
                            # mutant index inside the fill
                            idx = wrap((lb << 8) | rb) & (LUT_LEN - 1)
                        else:
                            idx = wrap((rb << 8) | lb)
                        dest_buf[dest + off] = LUT[idx]
                pos = next_src
                dest = dest_end
                if mutation != "light_h1_missing":
                    lp += h1
        if mutation == "row_counter_counts_cells":
            if not (h0 == 0 and h1 == 0):
                rows += 1
        if s32(rows) < a7:
            continue
        break
    return {"eax": wrap(lp), "dest": bytes(dest_buf), "src": bytes(src_buf)}


MUTATIONS = (
    "view_limit_inclusive",
    "row_skip_inclusive",
    "left_clip_off_by_one",
    "right_clip_off_by_one",
    "count_cap_blits",
    "lut_index_swapped",
    "light_h0_missing",
    "light_h1_missing",
    "dest_h0_missing",
    "dest_end_without_h0",
    "row_stride_zero",
    "row_counter_counts_cells",
    "shift_double",
    "idx_scale_dropped",
    "t_without_row_start",
    "x_static_on_empty",
    "empty_x_by_2",
    "h0_h1_read_swapped",
)


class Rig:
    """One emulator for many runs: the table fills and the buffers are
    set once; the globals and the destination are reset per run."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        m = self.machine
        if bytes(m.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} "
                             f"body bytes the oracle rebuilds")
        m.mu.mem_write(RAMP_BASE, RAMP)
        m.mu.mem_write(LUT_ADDR, LUT)
        self.src_buf = m.alloc(SRC_SIZE)
        self.dest_buf = m.alloc(DEST_SIZE)

    def run(self, case):
        m = self.machine
        m.w32(VIEW_W, case["view_w"])
        m.w32(CLIP_L, case["clip_l"])
        m.w32(ROW_SKIP, case["row_skip"])
        m.w32(CLIP_R, case["clip_r"])
        m.w32(STRIDE_G, case["stride"])
        src = case["src"]
        m.mu.mem_write(self.src_buf, src)
        m.mu.mem_write(self.src_buf + len(src), bytes(SRC_SIZE - len(src)))
        m.mu.mem_write(self.dest_buf, bytes(DEST_SIZE))
        eax = m.call(FUNC, self.src_buf, self.dest_buf,
                     case["a3"], case["a4"], case["a5"], case["a6"],
                     case["a7"], case["a8"],
                     ecx=case["ecx"], edx=case["x"], limit=CALL_LIMIT)
        return {"eax": eax & M32,
                "dest": bytes(m.read(self.dest_buf, DEST_SIZE)),
                "src": bytes(m.read(self.src_buf, SRC_SIZE))}


def rows_stream(rows):
    """The stream builder: each row is a list of (h0, h1, tile) cells
    followed by the (0, 0) separator."""
    out = bytearray()
    for cells in rows:
        for h0, h1, tile in cells:
            out += bytes((h0, h1))
            out += tile
        out += b"\x00\x00"
    return bytes(out)


def case(stream, *, x=0, view_w=1000, row_skip=-1000, clip_l=-1000,
         clip_r=1000, stride=64, a3=0, a4=0, a5=0, a6=0, a7=1, a8=0,
         ecx=0):
    return {"src": stream, "x": x, "view_w": view_w, "row_skip": row_skip,
            "clip_l": clip_l, "clip_r": clip_r, "stride": stride,
            "a3": a3, "a4": a4, "a5": a5, "a6": a6, "a7": a7, "a8": a8,
            "ecx": ecx}


def fixed_cases():
    """The pinned cases: one per branch and boundary the model reads."""
    return [
        # 1: one cell, the plain blit path
        case(rows_stream([[(1, 2, b"\x11\x22")]]), a7=1),
        # 2: h1 = 1, the single pixel block that reloads EDX after it
        case(rows_stream([[(3, 1, b"\x33")]]), a7=1),
        # 3: count = 32, the widest blit block
        case(rows_stream([[(0, 32, bytes(range(0x40, 0x60)))]]), a7=1),
        # 4: count = 33, past the table: no blit, the cell still moves
        case(rows_stream([[(0, 33, bytes(range(0x60, 0x81)))]]), a7=1),
        # 5: clip left inside the cell
        case(rows_stream([[(2, 5, b"\xa0\xa1\xa2\xa3\xa4")]]),
             a7=1, clip_l=3),
        # 6: clip left exactly at the cell start
        case(rows_stream([[(2, 5, b"\xa0\xa1\xa2\xa3\xa4")]]),
             a7=1, clip_l=2),
        # 7: clip right inside the cell
        case(rows_stream([[(2, 5, b"\xa0\xa1\xa2\xa3\xa4")]]),
             a7=1, clip_r=4),
        # 8: clip right at the cell start
        case(rows_stream([[(2, 5, b"\xa0\xa1\xa2\xa3\xa4")]]),
             a7=1, clip_r=2),
        # 9: clip left beyond the cell: count <= 0, no blit
        case(rows_stream([[(2, 5, b"\xa0\xa1\xa2\xa3\xa4")]]),
             a7=1, clip_l=9),
        # 10: count = 1 with left > 0, the one pixel block
        case(rows_stream([[(2, 5, b"\x51\x52\x53\x54\x55")]]),
             a7=1, clip_l=4, clip_r=5),
        # 11: X exactly at the skip threshold draws
        case(rows_stream([[(1, 2, b"\x44\x55")]]), a7=1, x=5, row_skip=5),
        # 12: row 0 skipped, separator, row 1 drawn
        case(rows_stream([[(1, 3, b"\x61\x62\x63")],
                          [(2, 2, b"\x64\x65")]]),
             a7=2, stride=64, x=4, row_skip=5),
        # 13: X exactly at the view limit stops before the cell
        case(rows_stream([[(1, 2, b"\x12\x34")]]),
             a7=1, x=7, view_w=7),
        # 14: two rows, the second clipped and light shifted
        case(rows_stream([[(1, 2, b"\xb1\xb2")],
                          [(2, 4, b"\xc1\xc2\xc3\xc4")]]),
             a7=2, stride=64, a3=0, a4=32, a5=0, a6=0, a8=1, clip_l=3),
        # 15: the shift picks the light index
        case(rows_stream([[(0, 3, b"\xd1\xd2\xd3")]]),
             a7=1, a3=16, a5=8, a8=1),
        # 16: two cells in one row, then a row of one
        case(rows_stream([[(1, 2, b"\xe1\xe2"), (2, 3, b"\xe3\xe4\xe5")],
                          [(1, 1, b"\xe6")]]), a7=2),
        # 17: an empty first row steps X into the view limit
        case(rows_stream([[], [(1, 2, b"\xf1\xf2")]]),
             a7=2, stride=64, x=6, view_w=7),
        # 18: A7 = 0 answers the light pointer at once
        case(b"", a7=0),
        # 19: a negative light slot, the signed shift on the separator
        case(rows_stream([[(1, 2, b"\x21\x22")]]),
             a7=1, a8=4, a3=0, a4=-16, a5=512, a6=0),
        # 20: h1 = 0, count = 0: no blit
        case(rows_stream([[(2, 0, b"")]]), a7=1),
        # 21: the ECX offset enters the column t
        case(rows_stream([[(2, 4, b"\x31\x32\x33\x34")]]),
             a7=1, ecx=4, clip_l=6),
        # 22: two rows below the skip threshold, both skipped
        case(rows_stream([[(1, 3, b"\x61\x62\x63")],
                          [(2, 2, b"\x64\x65")]]),
             a7=2, stride=64, x=4, row_skip=6),
    ]


def random_case(rng):
    """A random stream: up to 20 rows of up to 6 cells, the light slots
    walking forward by small deltas, the clip window around the view."""
    sh = rng.randint(0, 7)
    a7 = rng.randint(0, 20)
    stride = rng.randint(1, 400)
    x0 = rng.randint(0, 6)
    view_w = x0 + rng.randint(0, a7 + 2)
    row_skip = x0 + rng.randint(-1, a7 + 2)
    u3 = rng.randint(0, 29)
    d3 = rng.randint(0, (29 - u3) // max(a7, 1))
    u5 = rng.randint(0, 29)
    d5 = rng.randint(0, (29 - u5) // max(a7, 1))
    a3 = u3 << sh
    a4 = d3 << sh
    a5 = u5 << sh
    a6 = d5 << sh
    ecx = rng.randint(-8, 16)
    clip_l = rng.choice([-1000, rng.randint(-30, 120)])
    clip_r = rng.choice([1000, rng.randint(-30, 200)])
    rows = []
    for _ in range(a7):
        cells = []
        for _ in range(rng.randint(0, 6)):
            h0 = rng.randint(0, 40)
            h1 = rng.randint(0, 40)
            tile = bytes(rng.randrange(256) for _ in range(h1))
            cells.append((h0, h1, tile))
        rows.append(cells)
    return case(rows_stream(rows), x=x0, view_w=view_w, row_skip=row_skip,
                clip_l=clip_l, clip_r=clip_r, stride=stride,
                a3=a3, a4=a4, a5=a5, a6=a6, a7=a7, a8=sh, ecx=ecx)


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "eax":
        return f"got=0x{got:08x} want=0x{want:08x}"
    if key in ("dest", "src"):
        for index in range(len(want)):
            if got[index] != want[index]:
                return (f"offset {index} (0x{index:08x}): "
                        f"got=0x{got[index]:02x} want=0x{want[index]:02x}")
        return f"length got={len(got)} want={len(want)}"
    return f"got=0x{got:x} want=0x{want:x}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; compare the run against the
    model key by key. Return a message on the first difference, else
    None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {max(options.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()