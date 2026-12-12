# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006b0a10 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python implode_main_loop.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 006b0a10

`FUN_006b0a10` (884 bytes at `0x6b0a10`) is the main compression loop of the PKWARE
implode.  It takes the work record `W` that the entry `FUN_006b0870` fills in:
`+0xc` dictionary bits, `+0x10` its mask, `+0x14` the type, `+0x18` the dictionary
size D (0x400/0x800/0x1000 give 4/5/6 bits and masks 0xf/0x1f/0x3f), `+0x9b0` the
user value, and at `+0x9b4`/`+0x9b8` the read/write callbacks.  Offsets below are
W-relative (the model's address space; the rig adds the allocation base):

    +0x1c   0x40 bytes copied from 0x74bab0 (distance code lengths)
    +0x5c   0x40 bytes copied from 0x74baf0 (distance codes)
    +0x9c   literal bit widths, continuing into the length-group entries at +0x100+
    +0x3a2 code words; the match length reads land at +0x19a+L and +0x59e+2L
    +0x1fca output buffer, 0x802 bytes up to +0x27cc; +4 byte count (CNT), +8 bit offset
    +0x9ac final-code bit count and +0x3a1 its value: both zero on the traced path

Each round reads up to 0x1000 bytes through the read callback into `W+D+off+0x29d0`,
indexes the range (`FUN_006b1290`), then walks the cursor: a position with no match,
or a two-byte one whose distance word is 0x100 or more, emits a literal; a match
emits its length code, the distance's high bits and its low 2 or dictionary bits.  A
match under 8 bytes is weighed against the one a byte later — kept when that is no
longer, or only one longer while the saved distance word is under 0x81; otherwise the
byte goes out as a literal and the later match is taken.  On the last block (E grows
by 0x204 at EOF) a match crossing E is truncated to what fits; between full blocks
the window slides (`+0x27cc <- +0x37cc`, D+0x204 bytes) and the cursor rebases by
-0x1000.  At the end it emits the final code (n=+0x3a1, value=word@+0x9ac), bumps CNT
when a bit offset remains, and hands the buffer to the write callback with the count
pointer at +4.

Boundaries, all caller-clean (`ADD ESP` after every CALL here, so slots answer with
nstack 0):

- read/write callbacks at STUB slots: the read answer follows one shared rule
  (short reads on a fixed cadence, zero at end of stream) consumed identically by
  the rig and the model.
- `FUN_006b0d90` (longest match over hash chains) is replaced by one canned policy
  both sides share: the longest backward reference within LOOKBACK bytes, ties to
  the closest candidate, runs capped at MAXRUN; it writes W[0] = C-cand+L-1 on a
  match (one less at the cap) and leaves it alone otherwise.  The real matcher is
  its own item.
- `FUN_006b1290` (indexer) is logged and inert; the canned matcher ignores its tables.
- `FUN_006b1210` (flush at CNT >= 0x800) is hooked: capture the 0x800 payload, drop
  CNT by 0x800, zero the buffer region, restore one byte at the start when CNT is
  non-zero — exactly the disassembly except for its write of an uninitialised stack
  byte at +CNT+0x1fca when OFF != 0, which cannot be predicted; both sides omit it.
- append (`FUN_006b10d0`) runs for real in the rig and is transcribed instruction by
  instruction in the model — an n>8 value goes out as its low byte first, then its
  high n-8 bits — with every store mirrored so the two agree byte for byte.

Observables: the whole event stream (reads with their dst offsets, index calls,
matcher answers, flush payloads, the tail write), the final W region byte for byte,
and the return sentinel EIP.  `--check-setup` proves the model's table build and
W setup against a real entry run; fixed cases are sized to reach the block,
lookahead, truncate, EOF and flush branches so even `--count 1` exercises them;
`--mutation-check` plants one defect at a time in the model.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6B0A10              # the main loop; called as FUN_006b0a10(W), cdecl, one arg
ENTRY = 0x6B0870             # the builder entry FUN_006b0870 (used by --check-setup)
MATCH = 0x6B0D90             # FUN_006b0d90 longest match (caller adds 8 -> nstack 0)
INDEX = 0x6B1290             # FUN_006b1290 indexer (caller adds 0xc -> nstack 0)
FLUSH = 0x6B1210             # the flush helper append calls at CNT >= 0x800
CALL_LIMIT = 6_000_000       # instruction budget for one case

# W field offsets (dwords unless noted); the model works in this offset space
CNT, OFF = 4, 8              # +4 output byte count, +8 bit offset within that byte
W0 = 0                       # the matcher's distance word at W+0
DBITS, DMASK = 0xC, 0x10     # dictionary bits and mask, set by the entry
LITBITS, LITCODES = 0x9C, 0x3A2       # literal bit widths / code words (continues at 0x100)
MATCHBITS, MATCHCODES = 0x19A, 0x59E  # where match length codes are read (+L, +2L)
DISTLENS, DISTCODES = 0x1C, 0x5C      # the two 0x40-byte copies from statics
BUF = 0x1FCA                 # output buffer base; region BUF..BUF+0x802
GUARD = 0x27CA               # byte the flush reads just below the window
WIN = 0x27CC                 # window start and slide destination
READBASE = 0x29D0            # read callback dst = W + D + off + this
SLIDE_SRC = 0x37CC           # slide source (fixed, like the disassembly's LEAs)
USER = 0xC0DE0001            # the user value stored raw at W+0x9b0

# reserved STUB slots holding the read/write callbacks; both sides store these very
# addresses in W+0x9b4/+0x9b8 so their memory images agree (emu's own allocations end
# far below 0xE000 slots for any enumeration of this exe's imports)
CB_READ = emu.STUB + 0xE000
CB_WRITE = emu.STUB + 0xE010

# static table addresses the entry reads; read through --check-setup / the rig
ST_BITS, ST_EXTRA, ST_CVAL = 0x74BB30, 0x74BB40, 0x74BB50   # 16 entries each
ST_LITBITS = 0x74BB60        # type-1 literal bit lengths, 0x100 bytes
ST_LITCODES = 0x74BC60       # type-1 literal code words, 0x100 words
COPY_A, COPY_B = 0x74BAB0, 0x74BAF0   # the two 0x40-byte copies

LOOKBACK = 0x200             # canned matcher candidate span (a documented cap; the real
MAXRUN = 0x204               #         d90 walks hash chains over the whole window)
EOF_MARGIN = 0x204           # E grows by this on the last block; slide length adds it too

# W region size every case allocates and compares: covers the farthest reach of any
# cursor (E + EOF margin at WIN+D+0x1000) plus slack, so reads never fault.
W_SIZE = 0x6000


def chunk_given(remaining, cap, call_no, mod):
    """The one read-callback rule: full or short reads on a fixed cadence, zero at EOF."""
    if remaining <= 0:
        return 0
    given = min(cap, remaining)
    if mod and call_no % mod == mod - 1:
        given = min(given, 1 + (call_no * 13) % 7)
    return given


def canned_match(read_seg, C, lo):
    """The shared matcher policy over W-relative addresses.

    read_seg(a, n) -> bytes.  Returns (L, cand) with L >= 2 and cand the reference
    position, or None when no backward reference of at least two bytes exists in
    [max(lo, C-LOOKBACK), C).  Longest common prefix with the window at C, capped at
    MAXRUN; ties update on >=, so the closest candidate wins — like the real chain
    walk, whose JL keeps only a strictly shorter answer.
    """
    start = max(lo, C - LOOKBACK)
    if start >= C:
        return None
    seg = read_seg(start, C + MAXRUN - start)
    tail = C - start
    base = seg[tail]
    best_L, best_cand = 0, None
    b = seg[tail:]
    i = seg.find(base)                       # only positions before the cursor count
    while 0 <= i < tail:
        a = seg[i:]
        n = min(len(a), len(b), MAXRUN)
        L = 0
        while L < n and a[L] == b[L]:
            L += 1
        if L >= best_L and L >= 2:           # ties update on >=, so the closest wins
            best_L, best_cand = L, start + i     # the absolute position, for W[0]
        i = seg.find(base, i + 1)
    return (best_L, best_cand) if best_cand is not None else None


def matcher_answer(view, C):
    """What both sides do with a match at cursor C: the policy's W[0] update rule."""
    result = canned_match(view.read_seg, C, WIN)
    if result is None:
        return 0
    L, cand = result
    w0 = (C - cand + L - 1) & 0xFFFFFFFF
    if L == MAXRUN:                       # the real d90 decrements W[0] once at the cap
        w0 = (w0 - 1) & 0xFFFFFFFF
    view.w32(W0, w0)
    return L


def append_ref(view, n, value, mutation=None):
    """FUN_006b10d0 transcribed instruction by instruction; every store mirrored.

    An n>8 request recurses with the unshifted value and n=8 (the push happens before
    the SHR), then the frame continues with its high n-8 bits — so the stream gets the
    low byte first, which packs identically to writing all n bits at once.
    """
    if n > 8:
        append_ref(view, 8, value, mutation)
        n -= 8
        value >>= 8
    off = view.r32(OFF)                   # EAX; AL also feeds the spill shift below
    base = view.r32(CNT)                  # EBP: the OR target uses CNT at entry
    new_off = off + n                     # ECX
    view.put_byte(BUF + base, view.byte(BUF + base) | ((value << off) & 0xFF))
    if new_off > 8:                       # cmp ecx,8 / jbe
        view.w32(OFF, new_off)            # mov [esi+8],ecx happens raw first...
        cnt = base + 1                    # inc edx
        spill = (value >> (8 - off)) & 0xFF   # sub cl,al; shr ebx,cl (cl = 8-off_old)
        view.w32(CNT, cnt)                # mov [esi+4],edx
        view.put_byte(BUF + cnt, spill)   # mov byte [edx+esi+0x1fca],bl
        view.w32(OFF, new_off & 7)        # and dword [esi+8],7
    else:
        masked = new_off & 7              # and ecx,7; mov [esi+8],ecx
        view.w32(OFF, masked)
        if masked == 0:                   # jnz skips the INC only for a non-zero mask...
            view.w32(CNT, base + 1)       # ...inc [esi+4] runs when the byte just closed
    if view.r32(CNT) >= 0x800:            # cmp/jb then call flush
        if mutation != "append_flush_never":      # decoy: the flush call never happens
            flush_ref(view, mutation)


def flush_ref(view, mutation=None):
    """The hooked FUN_006b1210, shared text for the rig stub and the model.

    Captures the 0x800-byte payload at BUF, drops CNT by 0x800, zeroes BUF..BUF+0x802
    (FUN_006b11a0(BUF, 0, 0x802)), then stores the saved GUARD byte back at BUF when the
    new CNT is non-zero.  The real function additionally writes an uninitialised stack
    byte at BUF+CNT when OFF != 0; that write cannot be predicted, so both sides omit it.
    """
    payload = view.read_seg(BUF, 0x800)
    view.events.append(("flush", BUF, 0x800, USER, payload))
    bl = view.byte(GUARD)                 # read before the subtract, like 0x6b1241
    drop = 0x7FF if mutation == "flush_sub_wrong" else 0x800   # decoy: short subtract
    cnt = (view.r32(CNT) - drop) & 0xFFFFFFFF
    view.w32(CNT, cnt)
    view.put_span(BUF, b"\0" * 0x802)
    if cnt != 0:                          # test eax,eax / mov byte [esi],bl at 0x6b1271
        view.put_byte(BUF, bl)


class SimView:
    """The model's W: one zeroed bytearray in offset space."""

    def __init__(self):
        self.mem = None                   # set by the caller to a bytearray of W size
        self.events = []

    def byte(self, a): return self.mem[a]
    def put_byte(self, a, v): self.mem[a] = v & 0xFF
    def r32(self, a): return int.from_bytes(self.mem[a:a + 4], "little")
    def w32(self, a, v): self.mem[a:a + 4] = (v & 0xFFFFFFFF).to_bytes(4, "little")
    def read_seg(self, a, n): return bytes(self.mem[a:a + n])
    def put_span(self, a, data): self.mem[a:a + len(data)] = data


class EmuView:
    """Rig-side view over real W memory; the handlers translate absolute addresses."""

    def __init__(self, m, W):
        self.m = m
        self.W = W
        self.events = []

    def _a(self, off): return self.W + off

    def byte(self, a): return self.m.read(self._a(a), 1)[0]
    def put_byte(self, a, v): self.m.mu.mem_write(self._a(a), bytes([v & 0xFF]))
    def r32(self, a): return self.m.r32(self._a(a))
    def w32(self, a, v): self.m.w32(self._a(a), v)
    def read_seg(self, a, n): return self.m.read(self._a(a), n)
    def put_span(self, a, data): self.m.mu.mem_write(self._a(a), data)


# ---- the static image, read without an emulator -------------------------------

_SECTIONS = []          # (vaddr_start, vaddr_end, file_offset); absolute vaddrs
_IMG_BASE = 0
_IMG = None             # whole exe bytes


def install_image(data):
    """Cache the exe image so build_tables can reach its static tables."""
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
    for start, end, foff in _SECTIONS:          # absolute vaddrs, as install_image stores them
        if start <= addr < end:
            i = foff + addr - start
            return _IMG[i:i + n]
    raise KeyError(f"address {addr:#x} is not mapped")


def build_tables(read_img, type_, D):
    """The W table regions FUN_006b0870 builds, computed purely from the static image.

    Validated against real entry runs by --check-setup.  The literal loop fills
    +0x9c with bit widths and +0x3a2 with code words for all 0x100 byte values; the
    length groups then continue the same two arrays from index 0x100 on — the entry
    counter never resets between groups, and each group writes exactly 2^bits entries
    (the accumulator is re-seeded to 1 per group, so a zero result would skip it).
    """
    lit_bits = bytearray(0x400)           # literals 0..0xff plus the group entries
    lit_codes = bytearray(0x800)          # word array; indices written below
    dist_a = read_img(COPY_A, 0x40)
    dist_b = read_img(COPY_B, 0x40)
    bits_arr = read_img(ST_BITS, 16)
    extra_arr = read_img(ST_EXTRA, 16)
    cval_arr = read_img(ST_CVAL, 16)

    if type_ == 1:
        t_bits = read_img(ST_LITBITS, 0x100)
        t_codes = read_img(ST_LITCODES, 0x200)
        for b in range(0x100):
            lit_bits[b] = (t_bits[b] + 1) & 0xFF
            word = int.from_bytes(t_codes[2 * b:2 * b + 2], "little")
            lit_codes[2 * b:2 * b + 2] = ((word * 2) & 0xFFFF).to_bytes(2, "little")
    else:
        for b in range(0x100):
            lit_bits[b] = 9
            lit_codes[2 * b:2 * b + 2] = ((2 * b) & 0xFFFF).to_bytes(2, "little")

    # The 16 length groups at 0x74bb30/40/50.  Per group EDI is re-seeded to 1 and
    # shifted by bits[i] (masked to 5 bits by x86), giving the entry count; a zero
    # result skips the group.  Each entry stores bits_i+extra_i+1 and the code word
    # (e << (extra_i+1)) | (c_i*2) | 1 for its in-group ordinal e.  idx_end is where
    # the written entries stop — copies and comparisons use exactly that span, since
    # the arrays sit right against the next field (+0x9b0 follows the code words).
    idx = 0x100
    for i in range(16):
        b_i = bits_arr[i]
        limit = (1 << (b_i & 0x1F)) & 0xFFFFFFFF
        if limit == 0:
            continue
        e_i, c_i = extra_arr[i], cval_arr[i]
        for e in range(limit):
            lit_bits[idx] = (b_i + e_i + 1) & 0xFF
            word = ((e << ((e_i + 1) & 0x1F)) | (c_i << 1) | 1) & 0xFFFF
            lit_codes[2 * idx:2 * idx + 2] = word.to_bytes(2, "little")
            idx += 1
    return {"lit_bits": bytes(lit_bits[:idx]), "lit_codes": bytes(lit_codes[:2 * idx]),
            "dist_a": dist_a, "dist_b": dist_b}


def setup_state(view, type_, D, tables):
    """Write the entry's W state into a view; returns 1 for an invalid size."""
    if D not in (0x400, 0x800, 0x1000):
        return 1
    view.w32(0x9B4, CB_READ)           # the callbacks stand in for the entry's real ones
    view.w32(0x9B8, CB_WRITE)
    view.w32(0x18, D)
    view.w32(0x14, type_)
    view.w32(0x9B0, USER)
    if D == 0x400:
        view.w32(DBITS, 4); view.w32(DMASK, 0xF)
    elif D == 0x800:
        view.w32(DBITS, 5); view.w32(DMASK, 0x1F)
    else:
        view.w32(DBITS, 6); view.w32(DMASK, 0x3F)
    view.put_span(LITBITS, tables["lit_bits"])
    view.put_span(LITCODES, tables["lit_codes"])
    view.put_span(DISTLENS, tables["dist_a"])
    view.put_span(DISTCODES, tables["dist_b"])
    return 0


class Rig:
    """One emulator with the boundaries hooked; each case re-rolls its W."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        m = self.machine
        m.hook(MATCH, lambda e: self._match(e), 0)      # caller adds 8 after the call
        m.hook(INDEX, lambda e: self._index(e), 0)      # caller adds 0xc
        m.hook(FLUSH, lambda e: (flush_ref(self.view), self.view.r32(CNT))[1], 0)
        if len(m.slots) >= CB_READ // 16 - emu.STUB // 16:
            raise SystemExit("reserved callback slots collide with the import table")
        m.mu.mem_write(CB_READ, b"\xc3" * 16)           # claim two STUB slots up front
        m.mu.mem_write(CB_WRITE, b"\xc3" * 16)
        m.slots[CB_READ] = ("read_cb", lambda e: (self._read(e), 0))
        m.slots[CB_WRITE] = ("write_cb", lambda e: (self._write(e), 0))

    def _read(self, e):
        m = self.machine
        dst, cap_ptr = e.arg(0), e.arg(1)
        cap = m.r32(cap_ptr)
        given = chunk_given(len(self.stream) - self.pos, cap, self.call_no, self.case_mod)
        if given > 0:
            m.mu.mem_write(dst, bytes(self.stream[self.pos:self.pos + given]))
            self.pos += given
        self.call_no += 1
        self.view.events.append(("read", dst - self.W, cap, given))
        return given                                  # the caller adds 0xc itself

    def _write(self, e):
        m = self.machine
        data, cnt_ptr = e.arg(0), e.arg(1)
        count = m.r32(cnt_ptr)
        body = m.read(data, count) if 0 < count <= 0x900 else b""
        self.view.events.append(("tail", data - self.W, count, bytes(body)))
        return 0

    def _match(self, e):
        W, C = e.arg(0), e.arg(1)
        L = matcher_answer(self.view, C - W)
        self.view.events.append(("match", C - W, L, self.view.r32(W0)))
        return L                                      # the caller adds 8 itself

    def _index(self, e):
        W = e.arg(0)
        start, endp = e.arg(1), e.arg(2)
        self.view.events.append(("index", start - W, endp - W))
        return 0                                      # inert; the canned matcher ignores it

    def run(self, case):
        type_, D, stream, mod = case
        m = self.machine
        W = m.alloc(W_SIZE)                           # zeroed, like the caller's alloc
        self.W = W
        self.stream = bytes(stream)
        self.pos = 0
        self.call_no = 0
        self.case_mod = mod
        self.view = EmuView(m, W)
        tables = build_tables(lambda a, n: m.read(a, n), type_, D)
        setup_state(self.view, type_, D, tables)
        eax = m.call(FUNC, W, limit=CALL_LIMIT)
        return {
            "events": tuple(self.view.events),
            "returned": eax,                          # the write callback answers 0
            "eip": m.mu.reg_read(UC_X86_REG_EIP),
            "wmem": bytes(m.read(W, W_SIZE)),
        }


def check_setup(exe_path):
    """Prove build_tables/setup_state reproduce what FUN_006b0870 writes for real."""
    m = emu.Emu(str(exe_path))
    m.hook(FUNC, lambda e: 0, 0)        # entry only builds W; the main loop is stubbed out
    problems = []
    for type_ in (0, 1):
        for D in (0x400, 0x800, 0x1000):
            W = m.alloc(W_SIZE)
            tbuf, dbuf = m.alloc(8), m.alloc(8)
            m.w32(tbuf, type_); m.w32(dbuf, D)
            eax = m.call(ENTRY, 0xC0FFEED, 0xDEADBEA, W, USER, tbuf, dbuf,
                         limit=2_000_000)
            if eax:
                problems.append(f"type={type_} D={D:#x}: entry returned {eax}")
                continue
            want = build_tables(lambda a, n: m.read(a, n), type_, D)
            view = SimView(); view.mem = bytearray(W_SIZE)
            setup_state(view, type_, D, want)
            checks = (("lit_bits", LITBITS), ("lit_codes", LITCODES),
                      ("dist_a", DISTLENS), ("dist_b", DISTCODES))
            for name, off in checks:
                got = bytes(m.read(W + off, len(want[name])))
                if got != want[name]:
                    problems.append(f"type={type_} D={D:#x}: {name} differs")
            scalars = {"bits": (W + DBITS, m.r32(W + DBITS), view.r32(DBITS)),
                       "mask": (W + DMASK, m.r32(W + DMASK), view.r32(DMASK)),
                       "type": (W + 0x14, m.r32(W + 0x14), view.r32(0x14)),
                       "D": (W + 0x18, m.r32(W + 0x18), view.r32(0x18)),
                       "user": (W + 0x9B0, m.r32(W + 0x9B0), view.r32(0x9B0))}
            for key, (_, got, want_v) in scalars.items():
                if got != want_v:
                    problems.append(f"type={type_} D={D:#x}: {key} {got:#x} != {want_v:#x}")
    if problems:
        raise SystemExit("check-setup FAILED: " + "; ".join(problems))
    print("ok: setup matches FUN_006b0870 for type 0/1 and D 0x400/0x800/0x1000")


# ---- the model ---------------------------------------------------------------

def _emit_literal(view, C, mutation=None):
    """The literal path: bit width then code word for the byte at C."""
    b = view.byte(C)
    n = view.byte(LITBITS + b)
    if mutation == "lit_width_off_by_one":          # decoy: widths read one entry on
        n = view.byte(LITBITS + b + 1)
    append_ref(view, n, int.from_bytes(
        view.read_seg(LITCODES + 2 * b, 2), "little"), mutation)


def _emit_match(view, C, L, mutation=None):
    """The match path; returns the cursor after it, advanced exactly as the emit block.

    The length code pair goes first, then the distance's high bits and its low 2 or
    dictionary bits — with W[0] read before any pointer moves, as the disassembly does.
    """
    nb = MATCHBITS + L
    if mutation == "len_code_off_by_one":           # decoy: codes read one entry on
        nb += 1
    append_ref(view, view.byte(nb), int.from_bytes(
        view.read_seg(MATCHCODES + (2 * L if mutation != "len_code_off_by_one" else 2 * (L + 1)), 2),
        "little"), mutation)
    w0 = view.r32(W0)
    if L == 2:
        i = w0 >> 2
        append_ref(view, view.byte(DISTLENS + i), view.byte(DISTCODES + i), mutation)
        C += 2
        append_ref(view, 2, w0 & 3, mutation)
    else:
        if mutation == "dist_shift_field":          # decoy: the shift read from the mask field
            shift = view.r32(DMASK) & 0x1F
        else:
            shift = view.r32(DBITS) & 0x1F
        i = (w0 >> shift) & 0xFFFFFFFF
        append_ref(view, view.byte(DISTLENS + i), view.byte(DISTCODES + i), mutation)
        C += L
        value = w0 if mutation == "dist_mask_dropped" else view.r32(DMASK) & w0
        append_ref(view, view.r32(DBITS), value, mutation)
    return C


def _final_code_and_tail(view):
    """The final code append, the CNT bump when a bit offset remains, and the tail."""
    append_ref(view, view.byte(0x3A1), int.from_bytes(view.read_seg(0x9AC, 2), "little"))
    if view.r32(OFF) != 0:
        view.w32(CNT, view.r32(CNT) + 1)
    count = view.r32(CNT)
    body = view.read_seg(BUF, count) if 0 < count <= 0x900 else b""
    view.events.append(("tail", BUF, count, bytes(body)))


def finish(view):
    return {
        "events": tuple(view.events),
        "returned": 0,                              # the write callback's answer is 0
        "eip": emu.RET_MAGIC,
        "wmem": bytes(view.mem[:W_SIZE]),
    }


def model_case(case, mutation=None):
    """What FUN_006b0a10 should do on this case, from the disassembly only.

    The loop below is a line-for-line transcription of 0x6b0a10..0x6b0d90 with the
    addresses kept W-relative; append_ref/flush_ref/matcher_answer are the shared
    transcriptions the rig hooks use too, so a defect planted here shows up as a
    difference against game.exe's own run.  `mutation` decoys are documented at each.
    """
    type_, D, stream, mod = case
    view = SimView()
    view.mem = bytearray(W_SIZE)
    tables = build_tables(_image_read, type_, D)
    setup_state(view, type_, D, tables)

    # the function's own stores: two header bytes, CNT=2, OFF=0 (the entry fill of
    # +0x1fcc..+0x802 is a no-op here because both sides start from zeroed memory)
    view.put_byte(BUF, view.r32(0x14) & 0xFF)          # *(char*)(W+0x1fca) = type
    header_bits = view.r32(DBITS) & 0xFF              # *(char*)(W+0x1fcb) = dictionary bits
    if mutation == "header_swap":                      # decoy: the two header bytes swapped
        view.put_byte(BUF, header_bits)
        view.put_byte(BUF + 1, view.r32(0x14) & 0xFF)
    else:
        view.put_byte(BUF + 1, header_bits)
    view.w32(CNT, 2)                                   # param_1[1] = 2
    view.w32(OFF, 0)                                   # param_1[2] = 0

    K = 0                                              # the indexer pass counter
    eof = False                                        # bVar2: set once, kept across blocks
    C = D + READBASE                                   # cursor, W-relative
    pos = 0                                            # next unread stream byte
    call_no = 0                                        # read-callback invocations so far
    while True:
        B = 0                                          # bytes read this block (iVar7)
        budget = 0x1000                                # local_8 / EBP
        while budget > 0:                              # the inner read loop
            given = chunk_given(len(stream) - pos, budget, call_no, mod)
            call_no += 1
            dst_off = D + B + READBASE
            view.events.append(("read", dst_off, budget, given))
            if given == 0:
                if B == 0 and K == 0:                  # the empty-input path (0x6b0d3c)
                    _final_code_and_tail(view)
                    return finish(view)
                eof = True                             # bVar2 = true; break for E's computation
                break
            if mutation == "read_dst_off":             # decoy: the window dst is off by one
                dst_off += 1
            view.put_span(dst_off, stream[pos:pos + given])
            pos += given
            B += given
            budget -= given
        E = D + B + WIN                                # pbStack_10 (W-relative)
        if eof and mutation != "eof_margin_drop":      # decoy: the EOF margin not added
            E += EOF_MARGIN
        # ---- the three indexer variants (0x6b0acf..) -------------------------
        if K == 0:
            view.events.append(("index", C, E + 1))
            K += 1
            if D != 0x1000 and mutation != "k_double_inc":   # decoy: the second INC dropped
                K += 1
        elif K == 1:
            start = C + EOF_MARGIN - D
            if mutation == "idx_second_off":           # decoy: one byte less of lookbehind
                start -= 1
            view.events.append(("index", start, E + 1))
            K += 1
        elif K >= 2 and mutation != "idx_third_dropped":    # decoy: the third variant skipped
            view.events.append(("index", C - D, E + 1))
        # ---- the match loop (joined_r0x006b0b2e) ------------------------------
        while C < E:
            L = matcher_answer(view, C)                # d90(C): may write W[0]
            view.events.append(("match", C, L, view.r32(W0)))
            while True:                                # inner decisions (re-entry at 0x6b0b48)
                if L == 0 or (L == 2 and view.r32(W0) >= 0x100):
                    _emit_literal(view, C, mutation)
                    C += 1
                    break                              # back to the C<E check; d90 runs again
                if eof and C + L > E:                  # the truncate-on-cross path (0x6b0c8b)
                    t = E - C
                    if t < 2 or (t == 2 and view.r32(W0) >= 0x100):
                        _emit_literal(view, C, mutation)
                        C += 1
                        break
                    L = t                              # the truncated length is emitted as-is
                    C = _emit_match(view, C, L, mutation)
                    break
                if L >= 8 or C + 1 >= E:               # long enough / no room after: emit
                    C = _emit_match(view, C, L, mutation)
                    break
                old_w0 = view.r32(W0)                  # the lookahead weigh-in (0x6b0b83..)
                if mutation != "lookahead_call_dropped":       # decoy: second d90 never runs
                    L2 = matcher_answer(view, C + 1)
                    view.events.append(("match", C + 1, L2, view.r32(W0)))
                else:
                    L2 = 0                             # the model pretends there is none
                if mutation == "keep_rule_inverted":   # decoy: the 0x80 rule flipped
                    keep = L2 <= L or (L2 == L + 1 and old_w0 > 0x80)
                else:
                    keep = L2 <= L or (L2 == L + 1 and old_w0 <= 0x80)
                if keep:
                    view.w32(W0, old_w0)               # *param_1 = uVar6 at 0x6b0cad
                    C = _emit_match(view, C, L, mutation)
                    break
                _emit_literal(view, C, mutation)       # the later match wins; byte goes out
                C += 1
                L = L2                                 # re-enter the top with the new length
        if not eof:                                    # the slide + rebase (0x6b0c13..)
            n = D + (EOF_MARGIN if mutation != "slide_len_drop" else 0)   # decoy length
            view.put_span(WIN, view.read_seg(SLIDE_SRC, n))
            C -= 0xFFF if mutation == "rebase_off_by_one" else 0x1000     # decoy rebase
            continue
        _final_code_and_tail(view)                     # the last block finished it
        return finish(view)


def random_case(rng):
    """A smaller mixed case: random noise with repeated copies of recent windows."""
    type_ = rng.choice([0, 1])
    D = rng.choice([0x400, 0x800, 0x1000])
    mod = rng.choice([0, 1, 2, 3, 4])
    length = rng.randrange(0x100, 0x2500)
    out = bytearray(rng.randbytes(length))
    for _ in range(length // 96):                       # sprinkle backward copies
        if len(out) < 8:
            break
        src = rng.randrange(0, max(1, len(out) - 0x204))
        n = rng.randrange(2, 41)
        at = min(len(out), src + LOOKBACK + rng.randrange(-LOOKBACK, LOOKBACK // 2))
        piece = bytes(out[src:src + n])
        if at + n <= len(out):
            out[at:at + n] = piece                      # overwrite: makes matches appear
    return type_, D, bytes(out), mod


# Two snippets found by searching the shared matcher policy for lookahead sites that
# distinguish keep_rule_inverted from the real rule.  A site with L2 == L + 1 and a
# distance word at or below 0x80 makes the real code KEEP the match while the decoy
# discards it; one with the word above 0x80 does the opposite.  The offsets below were
# chosen against the assembled base stream so the sites land mid-block, away from the
# EOF tail; --mutation-check re-proves them on every run.
KEEP_SNIP = bytes.fromhex(
    "9643d592000847b096fa6c3d6293d00ab6168492b09643d5189cc32dac6036e5")
FAR_SNIP = bytes.fromhex(
    "32505bd375648dd2dcab1694a1386daba7ae5222b1bbc98cb34e12e49d2f4b99ead8c43"
    "74995d2d3b72d36332060ffffa9e151915f62640eb492b7694bd463a83ab1f8d36fd9bc"
    "7e2ab8a1b9b818a8dc38ec66f76d5f4581eee992150c894de0fa440593ca097340422"
    "9c48445324f47abb2e575065bbd24d17e5b699be8feb4905d6c75522db7f8a762df42"
    "af02beb8c4a12ad5f875727296315be1eb85ef850db52e97b5317bff8fe7f1ea3513ca"
    "f3548b751263282d26d188eba2eaaa66794b47a35470a5badd1d3f18dde491a6dbf3bc"
    "e1517036f721016f62454604ca5a392ed617bc416e782bae38f8faa7c4a53f3ec6c82"
    "9828ec9e6bae09b832c236cfb79a697e5b27a4e2625e60ed0150227a9b7166d15c10e"
    "3161359c8626f3af61eecdade4b890e744266c675f4e49d020a0c3eacdf57aa891c65"
    "00af96574a3d030b828470776f85932b1f9e10fcdb1c4794a63971c8fe35761b3e5ae"
    "13972c838d1109bfcc16731eef23a5f1938675bb9919f3946cf1cd2c0a5acc800e7bb"
    "74595ac0c9aecb637b42cb6b8e6e673913072769301bf983da6010b3b14c63f4cd5c7"
    "b631f1543bd7dde85392bccad46993e1e8e6483ffd6955fbb3986333f9d85d69129f1"
    "159cb05e57f67b4805be2615aea2d2dcd55d8b4e5b919363d42386ead8281057ab044"
    "4c010e9dbb5d2a01944ac13c420475484700bf27088cc20fc23de589883b8c124270b"
    "896c784de176ae23ea199b7d17c3789cd6f1103d6a40a4d493c85ee4e8e5173b934fe"
    "2d0884cd6a980995e17c0977e35775261f58f86e1d2f98fcf7ed64beff71b03d0e1be"
    "7a655a38c93a39b81aebadf8ed7798006ed43cc90ea43b8e7ee4e26255d9c0452f4bf"
    "dddb3a670ea7db92148927416340")
OFF_KEEP = 0x100             # splice points, verified against _sink_base() below; the
OFF_FAR = 0x100               # sites they produce sit at C=276 and C=902 in case 0


def _sink_base():
    """The deterministic body of case 0 before the lookahead snippets are placed."""
    rng = random.Random(0xC0FFEE)

    def runs(n, fill):
        return (bytes([fill]) * n) if isinstance(fill, int) else fill

    parts = []
    parts.append(rng.randbytes(0x300))                  # early literals only
    # gate site: "AB" copied at distance >= 0xff so W[0] reaches the 0x100 threshold
    parts.append(b"\x41\x42\x43")
    parts.append(rng.randbytes(0xff + rng.randrange(0, 0x60)))
    parts.append(b"\x41\x42\x44" + rng.randbytes(8))     # the two-byte gate must fire here
    # repeated blocks with one perturbed byte: lookahead keep AND discard sites, and
    # distances past the dictionary mask for dist_mask_dropped
    block = bytes(rng.randrange(0x100) for _ in range(24))
    pos_copy = 0
    while len(b"".join(parts)) < 0x1800:
        parts.append(block[:rng.randrange(6, 20)])
        if rng.randrange(2):
            perturbed = bytearray(block)
            perturbed[rng.randrange(len(perturbed))] ^= rng.choice([1, 2, 0x40, 0x80])
            parts.append(bytes(perturbed[:rng.randrange(6, 20)]))
        parts.append(rng.randbytes(rng.randrange(0x40, 0xd0)))
        pos_copy += 1
    parts.append(rng.randbytes(0x500))
    # tail: a long run that crosses the EOF boundary when the margin is counted
    run_byte = rng.randrange(0x100)
    parts.append(runs(0x260, run_byte))                 # truncated on the last block
    parts.append(rng.randbytes(0x90))
    return b"".join(parts)


def fixed_cases():
    """Deterministic cases; case 0 is sized to exercise the tricky branches itself."""
    base = _sink_base()
    stream0 = (base[:OFF_KEEP] + KEEP_SNIP + base[OFF_KEEP:])
    shift = len(KEEP_SNIP) if OFF_FAR >= OFF_KEEP else 0
    far_at = OFF_FAR + shift
    stream0 = stream0[:far_at] + FAR_SNIP + stream0[far_at:]

    # ---- case 1: small dictionary (D=0x400 exercises the double K increment) --------
    # grown past two read budgets so the second block's indexer variant is reached
    rng1 = random.Random(0xBEEF)
    parts1 = [rng1.randbytes(0x200)]
    while len(b"".join(parts1)) < 0x2400:
        parts1.append(rng1.randbytes(rng1.randrange(0x100, 0x300)))
        if rng1.randrange(2):
            piece = bytes(rng1.randbytes(rng1.randrange(4, 24)))
            rng1.randrange(8, 0x300)  # draw kept: case 1's stream depends on the sequence
            parts1.append(piece)
    stream1 = b"".join(parts1)[:0x2400]

    # ---- case 2: empty input — the early final path ----------------------------------
    return [(1, 0x1000, stream0, 4), (0, 0x400, stream1, 3), (1, 0x1000, b"", 1)]


MUTATIONS = (
    "header_swap", "read_dst_off", "eof_margin_drop", "slide_len_drop",
    "rebase_off_by_one", "k_double_inc", "idx_second_off", "idx_third_dropped",
    "lookahead_call_dropped", "keep_rule_inverted", "lit_width_off_by_one",
    "len_code_off_by_one", "dist_shift_field", "dist_mask_dropped",
    "append_flush_never", "flush_sub_wrong",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                         # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model_case(case, mutation)
        for key in ("events", "returned", "eip", "wmem"):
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
    parser.add_argument("--check-setup", action="store_true",
                        help="compare build_tables/setup_state against FUN_006b0870 and exit")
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
    if args.check_setup:
        check_setup(exe)
        return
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