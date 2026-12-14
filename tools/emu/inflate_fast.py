# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0042dca0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python inflate_fast.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0042dca0

`FUN_0042dca0` is `inflate_fast` (ECX = the z_stream, EDX = `start`). `inflate`
(`FUN_00429bb0`) is its only caller and reaches it from the LEN state with
`have >= 6 && left >= 258` (0x42a91e and 0x42a924). It decodes a run of fixed
or dynamic Huffman symbols and copies the matches, without the mode machine.

    state = strm->[0x1c]
    hold  = state->[0x38]         bits  = state->[0x3c]
    in_p  = strm->[0x00] - 1      in_limit = strm->[0x00] + strm->[0x04] - 6
    out_p = strm->[0x0c] - 1      out_limit = strm->[0x0c] - 1 + strm->[0x10] - 257
    bound = strm->[0x0c] - 1 + strm->[0x10] - start
    lmask = (1 << state->[0x54]) - 1
    dmask = (1 << state->[0x58]) - 1
    lencode = state->[0x4c]       distcode = state->[0x50]

The loop runs while `in_p < in_limit && out_p < out_limit`, and the check comes
after the symbol, so one match may write up to 258 bytes. When `bits < 15` the
entry refill pulls two bytes; after a length it pulls two more; before the
distance code it pulls two more; the distance's extra bits pull one byte at a
time, twice at most.

A table entry is a 32 bit word: byte 0 is the operator, byte 1 the number of
bits the entry shifts, bytes 2 and 3 the value. Operator 0 is a literal, the
bit 0x10 marks a length whose low nibble counts extra bits, bit 0x40 marks an
error or the end of the block (with bit 0x20 the block ends and `state->[0x00]`
becomes 0xb, without it the message "invalid literal/length code" is stored and
`state->[0x00]` becomes 0x1d). Any other operator indexes a second table at
`val + (hold & ((1 << op) - 1))`, which is how a code longer than the root
table is reached. The root index of a code of length L is the code reversed over
L bits.

The distance is resolved against `out_p - bound`. When it fits, the match is
copied from `out_p - dist` with the source walking one byte behind the
destination. When it does not, the surplus `dist - (out_p - bound)` bytes come
from the window instead: the surplus bytes ending at `state->[0x30] - 1`, read
backwards circularly through `state->[0x28]`, then the rest from `bound`. The
surplus is compared with `state->[0x2c]`, and when it is larger and the dword at
`state->[0x1bc0]` is set the call stores "invalid distance too far back" and
sets mode 0x1d.

The exit stores `next_in = in_p - (bits >> 3) + 1`, `next_out = out_p + 1`,
`avail_in` and `avail_out` from the two limits, `state->[0x3c] = bits & 7` and
`state->[0x38] = hold & ((1 << (bits & 7)) - 1)`.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

ADDR = 0x42DCA0
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

# z_stream
NEXT_IN, AVAIL_IN = 0x00, 0x04
NEXT_OUT, AVAIL_OUT = 0x0C, 0x10
STRM_MSG = 0x18
STRM_STATE = 0x1C

# inflate_state
S_MODE = 0x00
S_WSIZE, S_WHAVE, S_WNEXT, S_WINDOW = 0x28, 0x2C, 0x30, 0x34
S_HOLD, S_BITS = 0x38, 0x3C
S_LENCODE, S_DISTCODE = 0x4C, 0x50
S_LENBITS, S_DISTBITS = 0x54, 0x58
S_FAR = 0x1BC0
STATE_SIZE = 0x1BD0

MSG_TOO_FAR = 0x6D0BD8
MSG_DIST_CODE = 0x6D0BF8
MSG_LIT_CODE = 0x6D0C10
MODE_END = 0x0B
MODE_ERROR = 0x1D

STATIC_LIT = 0x6D0300
STATIC_DIST = 0x6D0B00
STATIC_LIT_BITS = 9
STATIC_DIST_BITS = 5

LEN_BASE = (3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31,
            35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258)
LEN_EXTRA = (0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2,
             3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0)
DIST_BASE = (1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193,
             257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193,
             12289, 16385, 24577)
DIST_EXTRA = (0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6,
              7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13)

WIN_CAP = 1024
OUT_CAP = 4096
IN_CAP = 4096
STRM_CAP = 0x40
# Zero guard bands below the window and the output block: a match whose source
# index goes negative reads real memory in game.exe, so the model must own the
# same bytes rather than wrap.
OGUARD = 4096
WGUARD = 4096


def rev(value, width):
    out = 0
    for i in range(width):
        if value >> i & 1:
            out |= 1 << (width - 1 - i)
    return out


def canonical(lens):
    """The RFC 1951 canonical codes for a list of code lengths."""
    codes = {}
    code = 0
    top = max(lens)
    for width in range(1, top + 1):
        if width > 1:
            code <<= 1
        for sym, length in enumerate(lens):
            if length == width:
                codes[sym] = code
                code += 1
    return codes


def lit_fields(eob_op=0x60):
    lens = [0] * 288
    vals = [0] * 288
    ops = [0] * 288
    for sym in range(0, 144):
        lens[sym] = 8
        vals[sym] = sym
    for sym in range(144, 256):
        lens[sym] = 9
        vals[sym] = sym
    for sym in range(256, 280):
        lens[sym] = 7
    for sym in range(280, 286):
        lens[sym] = 8
    for sym in (286, 287):
        lens[sym] = 8
        ops[sym] = 0x40
    ops[256] = eob_op
    for i in range(29):
        ops[257 + i] = 0x10 | LEN_EXTRA[i]
        vals[257 + i] = LEN_BASE[i]
    return lens, vals, ops


def dist_fields():
    lens = [5] * 32
    vals = [0] * 32
    ops = [0x40] * 32
    for i in range(30):
        ops[i] = 0x10 | DIST_EXTRA[i]
        vals[i] = DIST_BASE[i]
    return lens, vals, ops


class Table:
    """A root table with optional second level tables, as the binary builds them."""

    def __init__(self, lens, vals, ops, root):
        self.root = root
        self.codes = canonical(lens)
        self.words = self._build(lens, vals, ops, root)
        self.by_code = {}
        for sym, length in enumerate(lens):
            if length:
                self.by_code[(length, self.codes[sym])] = sym
        self.top = max(length for length in lens if length)

    def _build(self, lens, vals, ops, root):
        size = 1 << root
        words = [0] * size
        groups = {}
        for sym, length in enumerate(lens):
            if not length:
                continue
            code = self.codes[sym]
            if length <= root:
                entry = (vals[sym] << 16) | (length << 8) | ops[sym]
                for slot in range(rev(code, length), size, 1 << length):
                    words[slot] = entry
            else:
                key = (length, code >> (length - root))
                groups.setdefault(key, []).append(sym)
        offset = size
        slots = {}
        for key in sorted(groups):
            slots[key] = offset
            offset += 1 << (key[0] - root)
        out = [0] * offset
        out[:size] = words
        for (length, top), syms in groups.items():
            extra = length - root
            entry = (slots[(length, top)] << 16) | (root << 8) | extra
            out[rev(top, root)] = entry
            for sym in syms:
                code = self.codes[sym]
                slot = rev(code & ((1 << extra) - 1), extra)
                out[slots[(length, top)] + slot] = (
                    (vals[sym] << 16) | (extra << 8) | ops[sym])
        return out

    def decode(self, hold):
        """The symbol for `hold`, with the bits it consumed removed."""
        for width in range(1, self.top + 1):
            sym = self.by_code.get((width, rev(hold & ((1 << width) - 1), width)))
            if sym is not None:
                return sym, hold >> width
        raise SystemExit("no code for hold")


def static_tables(exe):
    """The two prebuilt trees the binary keeps in .rdata, for the model check."""
    data = Path(exe).read_bytes()
    def read(addr, count):
        off = addr - 0x400000
        end = off + 4 * count
        if end > len(data):
            raise SystemExit(f"the image is too short for the table at {addr:#x}")
        return [int.from_bytes(data[off + 4 * i:off + 4 * i + 4], "little")
                for i in range(count)]
    return (read(STATIC_LIT, 1 << STATIC_LIT_BITS),
            read(STATIC_DIST, 1 << STATIC_DIST_BITS))


def check_static_tables(exe):
    lens, vals, ops = lit_fields()
    got = Table(lens, vals, ops, STATIC_LIT_BITS).words
    want = static_tables(exe)[0]
    if got != want:
        raise SystemExit("the literal tree model does not match the binary")
    dlens, dvals, dops = dist_fields()
    got = Table(dlens, dvals, dops, STATIC_DIST_BITS).words
    want = static_tables(exe)[1]
    if got != want:
        raise SystemExit("the distance tree model does not match the binary")


class Packer:
    def __init__(self):
        self.buf = bytearray()
        self.acc = 0
        self.count = 0

    def put(self, bit):
        self.acc |= (bit & 1) << self.count
        self.count += 1
        if self.count == 8:
            self.buf.append(self.acc)
            self.acc = 0
            self.count = 0

    def code(self, value, width):
        for shift in range(width - 1, -1, -1):
            self.put(value >> shift & 1)

    def value(self, amount, count):
        for shift in range(count):
            self.put(amount >> shift & 1)

    def done(self):
        if self.count:
            self.buf.append(self.acc)
        return bytes(self.buf)


def length_symbol(length):
    for i in range(28, -1, -1):
        if length >= LEN_BASE[i] and length <= LEN_BASE[i] + ((1 << LEN_EXTRA[i]) - 1):
            return 257 + i
    raise SystemExit(f"length {length} has no symbol")


def distance_symbol(dist):
    for i in range(29, -1, -1):
        if dist >= DIST_BASE[i] and dist <= DIST_BASE[i] + ((1 << DIST_EXTRA[i]) - 1):
            return i
    raise SystemExit(f"distance {dist} has no symbol")


class Case:
    def __init__(self, label, **kw):
        self.label = label
        self.tokens = kw.get("tokens", [])
        self.start = kw.get("start", None)
        self.hold = kw.get("hold", 0)
        self.bits = kw.get("bits", 0)
        self.wsize = kw.get("wsize", 1024)
        self.whave = kw.get("whave", 512)
        self.wnext = kw.get("wnext", 300)
        self.far = kw.get("far", 0)
        self.lit_root = kw.get("lit_root", STATIC_LIT_BITS)
        self.eob_op = kw.get("eob_op", 0x60)
        self.avail_out = kw.get("avail_out", 1024)
        self.avail_in = kw.get("avail_in", None)
        self.mode = kw.get("mode", 0x13)


def pack(case):
    lens, vals, ops = lit_fields(case.eob_op)
    lit = Table(lens, vals, ops, case.lit_root)
    dlens, dvals, dops = dist_fields()
    dist = Table(dlens, dvals, dops, STATIC_DIST_BITS)
    out = Packer()
    for token in case.tokens:
        kind = token[0]
        if kind == "lit":
            out.code(lit.codes[token[1]], lens[token[1]])
        elif kind == "eob":
            out.code(lit.codes[256], lens[256])
        elif kind == "badlit":
            out.code(lit.codes[256], lens[256])
        elif kind == "match":
            _, length, distance = token
            sym = length_symbol(length)
            out.code(lit.codes[sym], lens[sym])
            out.value(length - LEN_BASE[sym - 257], ops[sym] & 0xF)
            dsym = distance_symbol(distance)
            out.code(dist.codes[dsym], dist.top)
            out.value(distance - DIST_BASE[dsym], dops[dsym] & 0xF)
        elif kind == "badmatch":
            _, length = token
            sym = length_symbol(length)
            out.code(lit.codes[sym], lens[sym])
            out.value(length - LEN_BASE[sym - 257], ops[sym] & 0xF)
            out.code(dist.codes[30], dist.top)
        else:
            raise SystemExit(f"unknown token {token}")
    return out.done(), lit, dist


def window_bytes(index, count):
    return [(index * 37 + 11) & 0xFF for index in range(count)]


DEFECTS = {
    "bound_ignores_start": {"bound_base": 0},
    "bound_off_by_one": {"bound_adj": 1},
    "entry_refill_one_byte": {"entry_pull": 1},
    "entry_refill_three": {"entry_pull": 3},
    "length_extra_shift": {"length_shift": 1},
    "length_extra_dropped": {"length_extra": False},
    "dist_base_off_by_one": {"dist_base_adj": 1},
    "dist_base_dropped": {"dist_extra": False},
    "dist_extra_shift": {"dist_shift": 1},
    "direct_src_off_by_one": {"direct_src": 1},
    "surplus_off_by_one": {"surplus_adj": 1},
    "far_flag_ignored": {"far": "ignore"},
    "far_flag_inverted": {"far": "invert"},
    "whave_guard_dropped": {"whave": False},
    "wnext_zero_ignored": {"wnext_zero": False},
    "wrap_start_off_by_one": {"wrap_adj": 1},
    "wrap_uses_whave": {"wrap_size": "whave"},
    "wrap_second_short": {"wrap_tail": 1},
    "resume_bits_shift": {"resume_shift": 2},
    "surplus_not_capped": {"cap": False},
    "end_of_block_mode": {"eob_mode": MODE_ERROR},
    "end_of_block_msg": {"eob_msg": True},
    "too_far_msg_dropped": {"msg_too_far": False},
    "invalid_dist_msg_dropped": {"msg_dist": False},
    "invalid_lit_msg_dropped": {"msg_lit": False},
    "avail_in_off_by_one": {"avail_in_adj": 1},
    "avail_out_off_by_one": {"avail_out_adj": 1},
    "next_in_off_by_one": {"next_in_adj": 1},
    "next_out_off_by_one": {"next_out_adj": 1},
    "hold_mask_dropped": {"hold_mask": False},
    "bits_mask_width": {"bits_mask": 16},
    "literal_index_off": {"lit_index": 1},
    "loop_out_limit_off": {"out_limit_adj": 1},
    "loop_in_limit_off": {"in_limit_adj": 1},
}


def poke(buf, index, value):
    """Store one byte, ignoring indices a mutated model can push off the block."""
    if 0 <= index < len(buf):
        buf[index] = value


def take(buf, index):
    if 0 <= index < len(buf):
        return buf[index]
    return 0


def model_run(case, mutation=None):
    d = DEFECTS.get(mutation, {}) if mutation else {}
    lens, vals, ops = lit_fields(case.eob_op)
    lit = Table(lens, vals, ops, case.lit_root)
    dlens, dvals, dops = dist_fields()
    dist = Table(dlens, dvals, dops, STATIC_DIST_BITS)
    data, _, _ = pack(case)
    if case.avail_in is None:
        avail_in = len(data)
    else:
        avail_in = case.avail_in
    data = data + b"\0" * 32
    avail_out = case.avail_out
    start = avail_out if case.start is None else case.start
    wsize = case.wsize
    whave = case.whave if d.get("whave", True) else 0
    wnext = case.wnext
    win = bytearray(WGUARD + WIN_CAP)
    win[WGUARD:WGUARD + wsize] = bytes(window_bytes(0, wsize))
    wrap_size = wsize if d.get("wrap_size") != "whave" else whave
    hold = case.hold
    bits = case.bits
    bound = (avail_out - 1 - start) + d.get("bound_adj", 0)
    if d.get("bound_base") is not None and d["bound_base"] == 0:
        bound = avail_out - 1
    in_pos = -1
    in_limit = avail_in - 6 + d.get("in_limit_adj", 0)
    out_limit = avail_out - 258 + d.get("out_limit_adj", 0)
    out_pos = -1
    written = bytearray(OGUARD + avail_out + 512)
    msg = 0
    mode = case.mode
    entry_pull = d.get("entry_pull", 2)
    steps = 0
    while True:
        steps += 1
        if steps > 100000:
            raise SystemExit(f"{case.label}: model did not finish")
        if bits < 15:
            for _ in range(entry_pull):
                in_pos += 1
                hold |= data[in_pos] << (bits & 31)
                bits += 8
        sym, hold = lit.decode(hold)
        bits -= lens[sym]
        op = ops[sym]
        val = vals[sym]
        if op == 0:
            out_pos += 1
            poke(written, OGUARD + out_pos + 1 - d.get("lit_index", 0), val)
        elif op & 0x10:
            length = val
            extra = op & 0xF
            if extra and d.get("length_extra", True):
                if bits < extra:
                    in_pos += 1
                    hold |= data[in_pos] << (bits & 31)
                    bits += 8
                length += hold & ((1 << extra) - 1)
                hold >>= (extra + d.get("length_shift", 0)) & 31
                bits -= extra
            if bits < 15:
                hold |= data[in_pos + 1] << (bits & 31)
                bits += 8
                in_pos += 2
                hold |= data[in_pos] << (bits & 31)
                bits += 8
            dsym, hold = dist.decode(hold)
            bits -= dlens[dsym]
            dop = dops[dsym]
            if dop & 0x40:
                if d.get("msg_dist", True):
                    msg = MSG_DIST_CODE
                mode = MODE_ERROR
                break
            base = dvals[dsym]
            dextra = dop & 0xF
            if dextra and d.get("dist_extra", True):
                for _ in range(2):
                    if bits >= dextra:
                        break
                    in_pos += 1
                    hold |= data[in_pos] << (bits & 31)
                    bits += 8
            distance = base + d.get("dist_base_adj", 0)
            if dextra and d.get("dist_extra", True):
                distance += hold & ((1 << dextra) - 1)
                hold >>= (dextra + d.get("dist_shift", 0)) & 31
                bits -= dextra
            room = (out_pos - bound) & 0xFFFFFFFF   # unsigned compare, as the listing does
            if distance <= room:
                src = distance + d.get("direct_src", 0)
                for _i in range(length):
                    out_pos += 1
                    poke(written, OGUARD + out_pos + 1,
                         take(written, OGUARD + out_pos - src + 1))
            else:
                surplus = distance - room + d.get("surplus_adj", 0)
                check = case.far
                if d.get("far") == "ignore":
                    check = 0
                elif d.get("far") == "invert":
                    check = 0 if case.far else 1
                if surplus > whave and check:
                    if d.get("msg_too_far", True):
                        msg = MSG_TOO_FAR
                    mode = MODE_ERROR
                    break
                if wnext == 0:
                    base = wnext if not d.get("wnext_zero", True) else wrap_size
                    segments = [(surplus, base - surplus)]
                elif wnext >= surplus:
                    segments = [(surplus, wnext - surplus)]
                else:
                    segments = [(surplus - wnext, wrap_size + wnext - surplus),
                                (wnext, d.get("wrap_tail", 0))]
                from_window = False
                start_index = 0
                for count, first in segments:
                    first += d.get("wrap_adj", 0)
                    if count >= length and d.get("cap", True):
                        from_window = True
                        start_index = first
                        break
                    for i in range(count):
                        out_pos += 1
                        poke(written, OGUARD + out_pos + 1,
                             take(win, WGUARD + first + i))
                    length -= count
                if from_window:
                    for i in range(length):
                        out_pos += 1
                        poke(written, OGUARD + out_pos + 1,
                             take(win, WGUARD + start_index + i))
                else:
                    for _i in range(length):
                        out_pos += 1
                        poke(written, OGUARD + out_pos + 1,
                             take(written, OGUARD + out_pos - distance + 1))
        else:
            if op & 0x40:
                if op & 0x20:
                    mode = d.get("eob_mode", MODE_END)
                    if d.get("eob_msg"):
                        msg = MSG_LIT_CODE
                else:
                    if d.get("msg_lit", True):
                        msg = MSG_LIT_CODE
                    mode = MODE_ERROR
                break
            raise SystemExit(f"{case.label}: unexpected operator {op:#x}")
        if in_pos >= in_limit:
            break
        if out_pos >= out_limit:
            break
    used = in_pos - (bits >> d.get("resume_shift", 3))
    tail = bits & d.get("bits_mask", 7)
    if not d.get("hold_mask", True):
        pass
    else:
        hold &= (1 << tail) - 1
    left_out = (out_limit - out_pos) + 257
    return (bytes(written[OGUARD + 1:OGUARD + avail_out + 1]),
            msg & 0xFFFFFFFF, mode & 0xFFFFFFFF,
            (avail_in - (used + 1) + d.get("avail_in_adj", 0)) & 0xFFFFFFFF,
            (left_out + d.get("avail_out_adj", 0)) & 0xFFFFFFFF,
            (used + 1 + d.get("next_in_adj", 0)) & 0xFFFFFFFF,
            (out_pos + 1 + d.get("next_out_adj", 0)) & 0xFFFFFFFF,
            tail & 0xFFFFFFFF, hold & 0xFFFFFFFF)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        m = self.machine
        self.strm = m.alloc(STRM_CAP)
        self.state = m.alloc(STATE_SIZE)
        self.inbuf = m.alloc(IN_CAP)
        self.outbuf = m.alloc(OGUARD + OUT_CAP)
        self.outbase = self.outbuf + OGUARD
        self.winbuf = m.alloc(WGUARD + WIN_CAP)
        self.winbase = self.winbuf + WGUARD
        self.litbuf = m.alloc(1 << 12)
        self.distbuf = m.alloc(1 << 11)
        m.w32(self.state + S_MODE, 0x13)

    def run(self, case):
        m = self.machine
        data, lit, dist = pack(case)
        avail_in = len(data) if case.avail_in is None else case.avail_in
        avail_out = case.avail_out
        start = avail_out if case.start is None else case.start
        m.mu.mem_write(self.inbuf, data + b"\0" * (IN_CAP - len(data)))
        m.mu.mem_write(self.outbuf, b"\0" * (OGUARD + OUT_CAP))
        block = bytearray(WGUARD + WIN_CAP)
        block[WGUARD:WGUARD + case.wsize] = bytes(window_bytes(0, case.wsize))
        m.mu.mem_write(self.winbuf, bytes(block))
        m.mu.mem_write(self.litbuf, struct.pack("<%dI" % len(lit.words), *lit.words))
        m.mu.mem_write(self.distbuf,
                       struct.pack("<%dI" % len(dist.words), *dist.words))
        m.w32(self.strm + NEXT_IN, self.inbuf)
        m.w32(self.strm + AVAIL_IN, avail_in)
        m.w32(self.strm + NEXT_OUT, self.outbase)
        m.w32(self.strm + AVAIL_OUT, avail_out)
        m.w32(self.strm + STRM_MSG, 0)
        m.w32(self.strm + STRM_STATE, self.state)
        m.w32(self.state + S_MODE, case.mode)
        m.w32(self.state + S_WSIZE, case.wsize)
        m.w32(self.state + S_WHAVE, case.whave)
        m.w32(self.state + S_WNEXT, case.wnext)
        m.w32(self.state + S_WINDOW, self.winbase)
        m.w32(self.state + S_HOLD, case.hold)
        m.w32(self.state + S_BITS, case.bits)
        m.w32(self.state + S_LENCODE, self.litbuf)
        m.w32(self.state + S_DISTCODE, self.distbuf)
        m.w32(self.state + S_LENBITS, case.lit_root)
        m.w32(self.state + S_DISTBITS, STATIC_DIST_BITS)
        m.w32(self.state + S_FAR, case.far)
        m.call(ADDR, ecx=self.strm, edx=start, limit=20_000_000)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_0042dca0 did not return ({case.label})")
        state = (bytes(m.read(self.outbase, avail_out)),
                 m.r32(self.strm + STRM_MSG),
                 m.r32(self.state + S_MODE),
                 m.r32(self.strm + AVAIL_IN),
                 m.r32(self.strm + AVAIL_OUT),
                 m.r32(self.strm + NEXT_IN) - self.inbuf,
                 m.r32(self.strm + NEXT_OUT) - self.outbase,
                 m.r32(self.state + S_BITS),
                 m.r32(self.state + S_HOLD))
        return None, state, ()


def tail_lits(count):
    """Literal tokens that only exist to push the stream past the six-byte tail."""
    return [("lit", 0x60 + i) for i in range(count)]


def fixed_cases():
    lit = ("lit", 0x41)
    return [
        Case("literals", tokens=[("lit", 0x41), ("lit", 0x42), ("lit", 0x43)] + tail_lits(20)),
        Case("end_of_block", tokens=[lit, ("lit", 0x44), ("eob",)] + tail_lits(20)),
        Case("direct_short", tokens=[lit, ("match", 4, 1)] + tail_lits(20)),
        Case("direct_long", tokens=[("match", 20, 1)]),
        Case("direct_edge", tokens=[("lit", 7), ("lit", 7), ("lit", 7),
                                    ("match", 6, 3)] + tail_lits(20)),
        Case("direct_distinct",
             tokens=[("lit", 0x20), ("lit", 0x21), ("lit", 0x22),
                     ("lit", 0x23), ("match", 4, 3)] + tail_lits(20)),
        Case("length_extra", tokens=[("match", 12, 1), ("match", 30, 1)] + tail_lits(20)),
        Case("distance_extra", tokens=[("match", 8, 20), ("match", 9, 300)] + tail_lits(20)),
        Case("dist_repeat", tokens=[("match", 258, 1)]),
        Case("end_of_block",
             tokens=[("lit", 0x20), ("eob",)] + tail_lits(20)),
        Case("entry_bits_fifteen",
             tokens=[("lit", 0x20), ("lit", 0x21)] + tail_lits(20),
             bits=15, hold=0x7FFF),
        # The trailing literals keep the stream longer than the six-byte tail
        # inflate_fast refuses to cross, so the match is really decoded.
        Case("window_c", tokens=tail_lits(2) + [("lit", 1), ("match", 10, 9)]
             + tail_lits(20), wnext=400, whave=512),
        Case("window_b", tokens=tail_lits(2) + [("lit", 1), ("match", 12, 9)]
             + tail_lits(20), wnext=5, whave=512),
        Case("window_a", tokens=tail_lits(2) + [("lit", 1), ("match", 12, 9)]
             + tail_lits(20), wnext=0, whave=512),
        Case("window_surplus_ge_length", tokens=[("match", 4, 9)],
             wnext=200, whave=512),
        Case("window_surplus_one", tokens=[("lit", 2), ("lit", 2), ("match", 5, 3)]
             + tail_lits(20), wnext=100, whave=512),
        Case("window_surplus_edge", tokens=[("lit", 3), ("lit", 3), ("lit", 3),
                                            ("match", 7, 4)] + tail_lits(20),
             wnext=64, whave=512),
        Case("far_error", tokens=[("match", 6, 600)], wnext=10, whave=32, far=1),
        Case("far_unchecked", tokens=[("match", 6, 600)], wnext=10, whave=32, far=0),
        Case("far_within_whave", tokens=[("match", 6, 20)] + tail_lits(20),
             wnext=32, whave=64, far=1),
        Case("invalid_distance", tokens=[lit, ("badmatch", 8)] + tail_lits(20),
             wnext=8, whave=8),
        Case("invalid_literal", tokens=[lit, ("badlit",)] + tail_lits(20),
             eob_op=0x40),
        Case("second_level", tokens=[("lit", 0x5A), ("lit", 0x5B), ("match", 5, 2)]
             + tail_lits(20), lit_root=5),
        Case("second_level_end", tokens=[("lit", 0x10), ("eob",)] + tail_lits(20),
             lit_root=5),
        Case("preset_bits", tokens=[("lit", 0x30), ("lit", 0x31)] + tail_lits(20),
             hold=0b101, bits=3),
        Case("start_offset", tokens=[("lit", 1), ("lit", 1), ("match", 5, 2)] + tail_lits(20),
             start=1000),
        Case("input_bound", tokens=[("lit", 1), ("lit", 2), ("lit", 3),
                                    ("lit", 4), ("lit", 5)],
             avail_in=11),
        Case("output_bound", tokens=[("match", 9, 1), ("match", 9, 1)],
             avail_out=300),
        Case("two_matches", tokens=[("match", 10, 1), ("match", 11, 5),
                                    ("match", 12, 9)] + tail_lits(20),
             wnext=128, whave=256),
        Case("small_window", tokens=[("lit", 4), ("match", 8, 7)] + tail_lits(20),
             wsize=256, wnext=64, whave=256),
    ]


def random_cases(rng, count):
    cases = []
    for index in range(count):
        tokens = []
        produced = 0
        for _ in range(rng.randint(1, 6)):
            choice = rng.random()
            if produced == 0 or choice < 0.35:
                tokens.append(("lit", rng.randrange(256)))
                produced += 1
            elif choice < 0.5:
                tokens.append(("eob",))
                break
            elif choice < 0.9:
                length = rng.randint(3, 258)
                reach = produced
                if reach and rng.random() < 0.4:
                    reach += rng.randint(1, 400)
                dist = rng.randint(1, max(1, reach))
                tokens.append(("match", length, dist))
                produced += length
            else:
                tokens.append(("badmatch", rng.randint(3, 20)))
                break
        case = Case(f"random {index}", tokens=tokens)
        case.wsize = rng.choice((256, 512, 1024))
        case.whave = rng.randint(1, case.wsize)
        case.wnext = rng.randrange(case.wsize)
        case.far = rng.choice((0, 1))
        case.avail_out = rng.choice((258, 400, 1024))
        case.lit_root = rng.choice((STATIC_LIT_BITS, 5))
        if rng.random() < 0.2:
            case.bits = rng.randrange(15)
            case.hold = rng.randrange(1 << case.bits)
        cases.append(case)
    return cases


def compare(rig, seed, count, mutation=None):
    cases = fixed_cases() + random_cases(random.Random(seed), count)
    for case in cases:
        got = rig.run(case)[1]
        want = model_run(case, mutation)
        if got != want:
            return (f"{case.label} seed {seed}: got {got!r} want {want!r}"
                    [:400])
    return None


MUTATIONS = (
    "bound_ignores_start",
    "bound_off_by_one",
    "entry_refill_one_byte",
    "entry_refill_three",
    "length_extra_shift",
    "length_extra_dropped",
    "dist_base_off_by_one",
    "dist_base_dropped",
    "dist_extra_shift",
    "direct_src_off_by_one",
    "surplus_off_by_one",
    "far_flag_ignored",
    "far_flag_inverted",
    "whave_guard_dropped",
    "wnext_zero_ignored",
    "wrap_start_off_by_one",
    "wrap_uses_whave",
    "wrap_second_short",
    "resume_bits_shift",
    "surplus_not_capped",
    "end_of_block_mode",
    "end_of_block_msg",
    "too_far_msg_dropped",
    "invalid_dist_msg_dropped",
    "invalid_lit_msg_dropped",
    "avail_in_off_by_one",
    "avail_out_off_by_one",
    "next_in_off_by_one",
    "next_out_off_by_one",
    "hold_mask_dropped",
    "bits_mask_width",
    "literal_index_off",
    "loop_out_limit_off",
    "loop_in_limit_off",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    check_static_tables(exe)
    rig = Rig(exe)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases of "
          f"FUN_0042dca0 (inflate_fast)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()