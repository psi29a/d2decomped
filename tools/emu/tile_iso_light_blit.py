# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004f6bb0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python tile_iso_light_blit.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004f6bb0

`FUN_004f6bb0` (871 bytes counted to `0x4f6f14`, next symbol at `0x4f6f60`) blits
fifteen tile rows through the light tables.  lighting.md places it on the iso path
("Iso blocks go through FUN_004f6bb0, RLE ones FUN_004f71a0"); its one caller is
`FUN_004f8850`, which picks it against the RLE blitter on flag bit 2 at +8.

Calling shape (confirmed by `RET 0x10` and the prologue's saves): ECX = p1, the mask
buffer base; EDX = p2, the destination-row base; then four stack dwords s1, d1, s2, d2
(the caller pushes them right to left).  No meaningful return value: EAX is whatever
the last group block left in it.

Per row i (counter c = 0,4,...,0x38, so fifteen rows):

- A  = dword at 0x72db48 + c   — row offset shared by the source and the destination
- w  = dword at 0x72db84 + c   — width selector in bytes; only multiples of 4 from
       4 up to 0x20 write anything (v-4 unsigned <= 0x1c, then a byte table at
       0x4f6f3c feeds an indirect jump; a width outside that set skips the row)
- B  = dword at 0x72dbc0 + c   — mask-buffer offset, added to p1
- T  = (((s1 >> 7) << 5) + (s2 >> 7)) << 5 — two stages, and asymmetric: the s1
       term is scaled by 32 first, then added to the unscaled s2 term, and the sum
       is scaled by 32 again; arithmetic shifts, wrapped mod 2^32. The source byte
       j sits at 0x7ca320 + A + T + j inside the light ramp
- dst byte j goes to A + p2 + i*stride + j, where stride is the dword at 0x7d544c,
       read once per row and added after the row's writes
- each written byte is palette[(src_byte << 8) | mask_byte] from the table at
       0x7d2348 (a 16-bit index by construction).

Within a writing row the bytes go out high to low, j = w-1 down to 0.  Skipped rows
still advance both selectors and the destination accumulator.

The oracle controls its inputs instead of waiting for game state: the ramp window
[0x7be320, 0x7d1320), the palette span at 0x7d2348 (0x10000 bytes) and the mask
buffer are filled with one deterministic formula each, shared by the rig and the
model; the three row arrays and the stride global keep their real .data values
unless a case overrides them.  STRIDE_G sits inside the palette span, so its four
stamped bytes override the palette fill for lookups there (`pal_byte_at`).
Observables: the destination buffer in full (guards
included), the halt EIP, and side-effect checks that the ramp window, palette, mask
buffer and the array/stride globals come away untouched.

Fixed cases cover the real tables, invalid widths on both sides of the gate, a
negative-stride overlap, selector swings across positive and negative territory and
untouched globals; `--mutation-check` plants one defect at a time in the model and
requires each to be caught by some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F6BB0               # the blit itself; fastcall + four stack dwords

# data addresses (all inside .data, as the PE section table shows)
AR_A, AR_W, AR_B = 0x72DB48, 0x72DB84, 0x72DBC0   # per-row offset / width / mask offsets
STRIDE_G = 0x7D544C           # destination row stride global (0 in the static image)
RAMP = 0x7CA320               # light ramp base (light_ramp_build fills [0x7ca320, 0x7d2320))
PAL = 0x7D2348                # blend table base; indices are (src << 8) | mask
WTBL = 0x4F6F3C               # 29 byte entries mapping v-4 to a fall-through block
ROWS, CTR_LIMIT = 15, 0x3C
ARR_SPAN = 3 * ROWS * 4       # the three arrays sit back to back from 0x72db48

# the controlled input windows.  Both sides fill these with formulas, so any read
# address outside them is a case-design bug detectable by construction.  The lower
# edge sits 0xc000 below the ramp base because the s1 term dominates T: cases may
# push the source base far under 0x7ca320 (case 0 reaches 0x7c24ae).
SRC_LO, SRC_HI = RAMP - 0xC000, RAMP + 0x7000    # ramp window we overwrite with our fill
PAL_SPAN = 0x10000                                # palette span covering every 16-bit index
MASK_SIZE = 0x200                                 # mask buffer; B stays below this
DST_SIZE = 0x1200                                 # destination buffer, guards included
CENTER = 0x900                                    # p2 sits here inside the dst buffer

CALL_LIMIT = 2_000_000


def _s32(x):
    """The x86 view of a dword: what ADD leaves after wrapping, re-signed."""
    x &= 0xFFFFFFFF
    return x - 0x100000000 if x & 0x80000000 else x


def ramp_fill(addr):
    """The byte the controlled ramp window holds at an absolute address."""
    return ((addr >> 3) * 41 + (addr & 0xFF) * 7 + 29) & 0xFF


def pal_fill(index):
    """The byte the controlled palette holds for a 16-bit index."""
    return ((index >> 8) * 53 + (index & 0xFF) * 131 + 17) & 0xFF


def pal_byte_at(index, stride_u):
    """The palette byte a lookup sees: the four stride-global bytes inside the span
    override the fill, because the rig stamps STRIDE_G after writing pal_expect."""
    off = index - (STRIDE_G - PAL)
    if 0 <= off < 4:
        return (stride_u >> (8 * off)) & 0xFF
    return pal_fill(index)


def mask_fill(k, seed):
    """Mask buffer contents: deterministic per case seed."""
    return (((k * k + k * seed + seed) & 0xFF) ^ 0x5A)


def dst_fill(k, seed):
    """Destination-buffer starting contents (guards included)."""
    return ((k >> 4) * 37 + (k & 0xFF) * 61 + seed * 3) & 0xFF


# ---- the static image, read without an emulator (same approach as implode_main_loop)

_SECTIONS = []
_IMG_BASE = 0
_IMG = None


def install_image(data):
    global _SECTIONS, _IMG, _IMG_BASE
    e_lfanew = int.from_bytes(data[0x3C:0x40], "little")
    if data[e_lfanew:e_lfanew + 4] != b"PE\0\0":
        raise ValueError("not a PE file")
    nsec = int.from_bytes(data[e_lfanew + 6:e_lfanew + 8], "little")
    opt_size = int.from_bytes(data[e_lfanew + 20:e_lfanew + 22], "little")
    _IMG_BASE = int.from_bytes(data[e_lfanew + 24 + 28:e_lfanew + 24 + 32], "little")
    _SECTIONS, p = [], e_lfanew + 24 + opt_size
    for i in range(nsec):
        b = data[p + 40 * i:p + 40 * (i + 1)]
        vsize, va = int.from_bytes(b[8:12], "little"), int.from_bytes(b[12:16], "little")
        rsize, raw = int.from_bytes(b[16:20], "little"), int.from_bytes(b[20:24], "little")
        if rsize and raw:
            _SECTIONS.append((_IMG_BASE + va, _IMG_BASE + va + max(vsize, rsize), raw))
    _IMG = data


def _image_read(addr, n):
    for start, end, foff in _SECTIONS:
        if start <= addr < end:
            i = foff + addr - start
            return _IMG[i:i + n]
    raise KeyError(f"address {addr:#x} is not mapped")


class Statics:
    """The three arrays, the stride global and the width byte table as they sit in
    the exe image; read once from the raw bytes so rig and model agree without an
    emulator."""

    def __init__(self):
        self.A = [int.from_bytes(_image_read(AR_A + 4 * i, 4), "little") for i in range(ROWS)]
        self.W = [int.from_bytes(_image_read(AR_W + 4 * i, 4), "little") for i in range(ROWS)]
        self.B = [int.from_bytes(_image_read(AR_B + 4 * i, 4), "little") for i in range(ROWS)]
        self.stride = _s32(int.from_bytes(_image_read(STRIDE_G, 4), "little"))
        self.wtbl = bytes(_image_read(WTBL, WTBL_LEN))
        self.orig_arrays = _image_read(AR_A, ARR_SPAN)      # pristine region for restores

    def packed(self, A, W, B):
        out = bytearray()
        for values in (A, W, B):
            for v in values:
                out += (v & 0xFFFFFFFF).to_bytes(4, "little")
        return bytes(out)


WTBL_LEN = 0x1D                # entries for v-4 = 0..0x1c (0x4f6f3c..0x4f6f58)


# ---- the model ----------------------------------------------------------------

def write_at(dst, delta, value):
    """Record one store at signed offset `delta` below p2; CENTER places it in the buffer."""
    rel = CENTER + delta
    if not 0 <= rel < DST_SIZE:
        raise AssertionError(f"store at delta {delta:#x} escapes the destination buffer")
    dst[rel] = value


def model_case(statics, case, mutation=None):
    """What FUN_004f6bb0 should produce on this case, from the disassembly only.

    The loop below is a line-for-line transcription of 0x4f6bb0..0x4f6f14; every
    decoy under `mutation` is documented at its site.  Destination stores are tracked
    as signed offsets from p2 (the EDI accumulation wrapped mod 2^32 reads back the
    same way); reads use the absolute controlled-window formulas.
    """
    s1, d1, s2, d2, stride, arrays, p1seed, dstseed = case
    A_l, W_l, B_l = arrays if arrays else (statics.A, statics.W, statics.B)

    dst = bytearray(DST_SIZE)
    for k in range(DST_SIZE):
        dst[k] = dst_fill(k - CENTER, dstseed)         # the pattern under everything

    sel1, sel2 = _s32(s1), _s32(s2)
    c = 4 if mutation == "first_row_skipped" else 0     # decoy: skip row zero
    limit = 0x38 if mutation == "row_limit_short" else CTR_LIMIT   # decoy: stop one row early
    row_off = 0                                         # EDI minus p2, signed view

    while c < limit:
        i = c // 4
        A_i, w, B_i = A_l[i], W_l[i], B_l[i]
        if mutation == "width_table_wrong_source":      # decoy: widths read from the mask table
            w = B_l[i]

        if mutation == "selector_preupdate":             # decoy: selectors advance before the row
            sel1 = _s32(sel1 + d1)
            sel2 = _s32(sel2 + d2)

        # two stages, as the prologue does them: SAR/SHL on s1 first, ADD the plain
        # s2 >> 7, then SHL again; every step wraps mod 2^32.  A signedness slip on
        # sel1 is invisible here by construction — a 2^25 difference survives both
        # <<5 stages as 2^35 == 0 (mod 2^32) — while sel2 passes only the last <<5,
        # where the same slip would change T by 2^30; no such decoy exists
        a = sel1 >> 7
        b = sel2 >> 7
        first_shift = 4 if mutation == "term_scale_half" else 5   # decoy: halve the s1 scaling
        term = (((a << first_shift) + b) & 0xFFFFFFFF)
        T = (term << 5) & 0xFFFFFFFF
        src_base = (RAMP + A_i + T) & 0xFFFFFFFF

        # the real gate: v-4 unsigned <= 0x1c, then the byte table at 0x4f6f3c maps
        # it to a fall-through block; every entry outside the multiples of 4 holds
        # index 8, the loop tail, so those rows write nothing either
        q = (w - 4) & 0xFFFFFFFF
        def blocked(qv):
            return qv <= 0x1C and statics.wtbl[qv] != 8
        writes = blocked(q)
        if not writes and mutation == "width_clamp_fallback":   # decoy: clamp instead of skipping
            w2 = w & 0x1F
            q2 = (w2 - 4) & 0xFFFFFFFF
            if blocked(q2) and w2 >= 4:
                w, writes = w2, True

        if writes:
            for j in range(w - 1, -1, -1):
                shift = 1 if mutation == "src_off_by_one" else 0   # decoy: one byte late
                a_src = (src_base + j + shift) & 0xFFFFFFFF
                if not SRC_LO <= a_src < SRC_HI:
                    if mutation is None:
                        raise AssertionError(f"case {case!r}: src read {a_src:#x} outside the window")
                    # a decoy may compute an out-of-window address (an unsigned shift,
                    # say); fold it into the window so it stays observable instead of
                    # crashing, and keep this branch mutation-only so the baseline
                    # never tolerates a bad address
                    a_src = SRC_LO + (a_src - SRC_LO) % (SRC_HI - SRC_LO)
                sb = ramp_fill(a_src)
                mb = mask_fill(B_i + j, p1seed)
                index = (mb << 8) | sb if mutation == "palette_index_swap" else (sb << 8) | mb
                write_at(dst, row_off + A_i + j,
                         pal_byte_at(index, _s32(stride) & 0xFFFFFFFF))

        if mutation != "selector_preupdate":
            sel1 = _s32(sel1 + d1)
            sel2 = _s32(sel2 + d2)
        if mutation != "stride_dropped":                # decoy: the accumulator never moves
            row_off = _s32((row_off + stride) & 0xFFFFFFFF)
        c += 4
    return dst


# ---- the rig ------------------------------------------------------------------

class Rig:
    """One emulator with the controlled windows filled; each case re-rolls its buffers."""

    def __init__(self, exe, statics):
        self.machine = emu.Emu(exe)
        self.statics = statics
        m = self.machine
        # the fills we own: written once, verified after every call (the function
        # only reads these regions, so a mismatch is always a stray write)
        win_len = SRC_HI - SRC_LO
        self.ramp_expect = bytes(ramp_fill(SRC_LO + k) for k in range(win_len))
        m.mu.mem_write(SRC_LO, self.ramp_expect)
        self.pal_expect = bytes(pal_fill(k) for k in range(PAL_SPAN))
        m.mu.mem_write(PAL, self.pal_expect)
        self.D = m.alloc(DST_SIZE)
        self.M = m.alloc(MASK_SIZE)

    def _globals_state(self, case):
        """What the array/stride globals should hold around this case's call."""
        stride, arrays = case[4], case[5]
        packed = self.statics.packed(*arrays) if arrays else self.statics.orig_arrays
        return packed, _s32(stride) & 0xFFFFFFFF

    def run(self, case):
        s1, d1, s2, d2, stride, arrays, p1seed, dstseed = case
        m = self.machine
        A_l, W_l, B_l = arrays if arrays else (self.statics.A, self.statics.W, self.statics.B)

        # place p2 so no store can leave the buffer: conservative bounds from the
        # case's own tables (j covered up to 0x1f for every row)
        lo = min(_s32(i * stride) + A_l[i] for i in range(ROWS))
        hi = max(_s32(i * stride) + A_l[i] for i in range(ROWS)) + 0x1F
        if CENTER + lo < 8 or CENTER + hi > DST_SIZE - 8:
            raise AssertionError(f"case {case!r}: dst span [{lo:#x},{hi:#x}] overflows")

        packed, stride_u = self._globals_state(case)
        m.mu.mem_write(AR_A, packed)
        m.w32(STRIDE_G, stride_u)

        D = self.D
        dst_init = bytes(dst_fill(k - CENTER, dstseed) for k in range(DST_SIZE))
        m.mu.mem_write(D, dst_init)
        M = self.M
        mask_init = bytes(mask_fill(k, p1seed) for k in range(MASK_SIZE))
        m.mu.mem_write(M, mask_init)

        eax = m.call(FUNC, s1, d1, s2, d2, ecx=M, edx=D + CENTER, limit=CALL_LIMIT)
        del eax                                        # undefined by design; EIP and dst are checked

        dirty = []
        got_globals = m.read(AR_A, ARR_SPAN)
        if got_globals != packed:
            dirty.append("arrays")
        if m.r32(STRIDE_G) != stride_u:
            dirty.append("stride")
        if m.read(SRC_LO, SRC_HI - SRC_LO) != self.ramp_expect:
            dirty.append("ramp")
        # STRIDE_G sits inside the palette span, so stamp the value we just wrote
        # into the expectation before comparing (the function only reads it)
        pal_want = bytearray(self.pal_expect)
        off = STRIDE_G - PAL
        pal_want[off:off + 4] = stride_u.to_bytes(4, "little")
        if m.read(PAL, PAL_SPAN) != bytes(pal_want):
            dirty.append("pal")
        if m.read(M, MASK_SIZE) != mask_init:
            dirty.append("mask")

        # restore pristine globals so the next real-tables case starts clean
        m.mu.mem_write(AR_A, self.statics.orig_arrays)
        m.w32(STRIDE_G, self.statics.stride & 0xFFFFFFFF)

        return {
            "dst": m.read(D, DST_SIZE),
            "eip": m.mu.reg_read(UC_X86_REG_EIP),
            "dirty": tuple(dirty),
        }


# ---- cases --------------------------------------------------------------------

def fixed_cases(statics):
    """Five hand-built cases; each mutant below is caught by at least one of them,
    so --count 1 still exercises the whole mutation set."""
    # real tables, a negative selector and a positive stride
    c0 = (-0x1234, 0x100, 0x5678, -0x40, 7, None, 0x11, 0x22)
    # wild widths around the gate, both sides, including a wrapped one
    A1 = [2] * ROWS
    B1 = [0x30] * ROWS
    W1 = [0x24, 0x21, 4, 0, 0x28, 0xFFFFFFFC, 7, 8, 0, 0x20, 0x23, 0x1C, 4, 0x10, 0x20]
    c1 = (0x100, 0x40, 0x80, -0x40, -5, (A1, W1, B1), 0x33, 0x44)
    # negative stride stacking all rows on top of each other
    c2 = (0x280, 0, 0, 0, -13, ([3] * ROWS, [0x20] * ROWS, [0x10] * ROWS), 0x55, 0x66)
    # untouched globals at the real stride (0), s1 sliding down through zero while
    # s2 climbs: every row stacks on nearly the same destination offsets
    c3 = (0x300, -0x80, 0x180, 0x80, statics.stride, None, 0x77, 0x88)
    # opposite drifts: s1 climbs out of the negatives while s2 falls through zero
    c4 = (-0x180, 0xC0, 0x380, -0x100, 17, None, 0x99, 0xAA)
    return [c0, c1, c2, c3, c4]


def random_case(rng):
    """One random case; every generated value stays inside the controlled windows."""
    widths = [0] + [4 * k for k in range(1, 9)] + [rng.choice([3, 5, 7, 0x21, 0x24, 0xFFFFFFFC])]
    A = [rng.randrange(0, 0x21) for _ in range(ROWS)]
    W = [rng.choice(widths) for _ in range(ROWS)]
    B = [rng.randrange(0, MASK_SIZE - 0x20) for _ in range(ROWS)]
    arrays = (A, W, B) if rng.randrange(2) else None
    stride = rng.choice([-1, 1]) * rng.randrange(1, 49)
    # selectors: initial shift results u, v in [-4, 8] with deltas of at most ±128
    # (±1 per row after the >>7), so over fifteen rows |u|,|v| stay ≤ 22 and the
    # worst term 32*u+v stays inside [-594, 726] — the range the windows cover for
    # every source address of every row
    u = rng.randrange(-4, 9)
    v = rng.randrange(-4, 9)
    d1 = rng.choice([-128, -64, 0, 64, 128])
    d2 = rng.choice([-128, -64, 0, 64, 128])
    s1 = (u << 7) + rng.randrange(128)
    s2 = (v << 7) + rng.randrange(128)
    p1seed = rng.randrange(1, 256)
    dstseed = rng.randrange(0, 256)
    return (s1, d1, s2, d2, stride, arrays, p1seed, dstseed)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig.statics)
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                         # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = {"dst": bytes(model_case(rig.statics, case, mutation)),
                "eip": emu.RET_MAGIC, "dirty": ()}
        for key in ("dst", "eip", "dirty"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r}"[:120] + f" {key}: "
                        f"got={str(got[key])[:200]} want={str(want[key])[:200]}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=60)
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
    install_image(data)
    statics = Statics()
    rig = Rig(str(exe), statics)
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


MUTATIONS = (
    "selector_preupdate", "term_scale_half", "palette_index_swap",
    "width_table_wrong_source", "stride_dropped",
    "row_limit_short", "first_row_skipped", "src_off_by_one",
    "width_clamp_fallback",
)

if __name__ == "__main__":
    main()