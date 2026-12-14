# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0042c6a0 (compress_block: the block's symbols into the DEFLATE bit buffer)
in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python deflate_compress_block.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0042c6a0

FUN_0042c6a0 takes the literal/length tree in one stack argument and the
distance tree in the other (ret 8), and pushes the symbols of one block into
the bit buffer of the state held in EAX (zlib's compress_block).

The state keeps the output buffer at +0x8 and the bytes written at +0x14, the
symbol bytes at +0x1698 with their count at +0x16a0, the distance words at
+0x16a4, the 16-bit bit buffer at +0x16b8 and its bit count at +0x16bc.

For each index the distance word picks the shape: 0 is a literal and the
symbol byte is the tree entry. Otherwise the symbol byte is a match length:
its length code from _length_code (0x6d15d8) selects the tree entry 257 +
code, then the length's extra bits (width _extra_lbits 0x6d0d90, value the
length less base_length 0x6d16d8), then the distance code from _dist_code
(0x6d13d8 below 0x100, the 0x6d14d8 table above it at (distance - 1) >> 7)
selects the distance tree entry, then the distance's extra bits (_extra_dbits
0x6d0e18, value distance - 1 less base_dist 0x6d1750).

A value goes in with the inlined send_bits: it is shifted into the 16-bit
buffer at the current bit count, and when the bit count passes 16 the two
bytes go to the output while the value's high bits stay in the buffer. Once
the loop is done the tree entry 256 (END_BLOCK) goes in as well.

The oracle builds two trees, a symbol array and a state, runs the function and
compares the output bytes, the bit buffer, the bit count and the byte count.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x42C6A0
LENGTH_CODE = 0x6D15D8
DIST_CODE = 0x6D13D8
DIST_CODE_HIGH = 0x6D14D8
EXTRA_LBITS = 0x6D0D90
BASE_LENGTH = 0x6D16D8
EXTRA_DBITS = 0x6D0E18
BASE_DIST = 0x6D1750
CTX_OUT = 0x8
CTX_INDEX = 0x14
CTX_LBUF = 0x1698
CTX_LEN = 0x16A0
CTX_DBUF = 0x16A4
CTX_BITBUF = 0x16B8
CTX_VALID = 0x16BC
CTX_SIZE = 0x16C0
OUT_SIZE = 0x4000
LT_SIZE = 288
DT_SIZE = 32
LC_OFFSET = 257
END_SYMBOL = 256
M16 = 0xFFFF
M32 = 0xFFFFFFFF
LIMIT = 4_000_000


class CaseFailure(Exception):
    pass


class Tables:
    """The zlib tables the function reads out of the image."""

    def __init__(self, machine):
        self.length_code = list(machine.read(LENGTH_CODE, 256))
        self.dist_code = list(machine.read(DIST_CODE, 256))
        self.dist_code_high = list(machine.read(DIST_CODE_HIGH, 512))
        self.extra_lbits = [machine.s32(EXTRA_LBITS + 4 * i) for i in range(29)]
        self.base_length = [machine.s32(BASE_LENGTH + 4 * i) for i in range(29)]
        self.extra_dbits = [machine.s32(EXTRA_DBITS + 4 * i) for i in range(30)]
        self.base_dist = [machine.s32(BASE_DIST + 4 * i) for i in range(30)]


class Writer:
    """The bit buffer model of the state's +0x16b8 / +0x16bc pair."""

    def __init__(self, bitbuf, valid, index):
        self.out = []
        self.bitbuf = bitbuf
        self.valid = valid
        self.index = index

    def send(self, value, length, claim=None):
        valid = self.valid
        room = 15 - length if claim == "valid_threshold_off_by_one" else 16 - length
        if valid > room:
            shifted = (value << (valid & 0x1F)) & M32
            self.bitbuf = (self.bitbuf | shifted) & M16
            low, high = self.bitbuf & 0xFF, (self.bitbuf >> 8) & 0xFF
            if claim == "flush_bytes_swapped":
                low, high = high, low
            self.out.extend((low, high))
            self.index += 2
            if claim == "carry_dropped":
                carry = 0
            elif claim == "carry_shift_uses_valid":
                carry = (value & M16) >> (valid & 0x1F)
            else:
                carry = (value & M16) >> ((16 - (valid & 0xFF)) & 0xFF & 0x1F)
            self.valid = length if claim == "valid_reset_to_length" else valid + length - 16
            self.bitbuf = carry & M16
            return
        if claim == "bitbuf_overwritten":
            self.bitbuf = (value << (valid & 0x1F)) & M16
        else:
            self.bitbuf = (self.bitbuf | ((value << (valid & 0x1F)) & M32)) & M16
        self.valid = valid + length

    def send_symbol(self, table, symbol, claim=None):
        code, length = table[symbol]
        if claim == "symbol_code_masked":
            code &= 0xFF
        self.send(code, length, claim)


def dist_symbol(index, tables, claim=None):
    """The _dist_code lookup of one distance."""
    if index < 0x100:
        return tables.dist_code[index]
    if claim == "dist_code_high_ignored":
        return tables.dist_code[index & 0xFF]
    if claim == "dist_code_high_shift":
        return tables.dist_code_high[index >> 8]
    return tables.dist_code_high[index >> 7]


def expected(cfg, tables, claim=None):
    """The output bytes, the bit buffer, the bit count and the byte count."""
    writer = Writer(cfg["bitbuf"], cfg["valid"], cfg["index"])
    count = cfg["count"]
    if claim == "loop_skipped":
        count = 0
    if claim == "count_off_by_one":
        count = max(count - 1, 0)
    if claim == "end_symbol_first":
        writer.send_symbol(cfg["lt"], END_SYMBOL, claim)
    for item in cfg["items"][:count]:
        if item[0] == 0:
            shape = "lit"
        else:
            shape = "match"
        if claim == "literal_branch_on_length" and item[1] == 0:
            shape = "lit"
        if shape == "lit":
            writer.send_symbol(cfg["lt"], item[1] & 0xFF, claim)
            continue
        length, distance = item[1] & 0xFF, item[2] & M16
        code = tables.length_code[length]
        writer.send_symbol(cfg["lt"], code if claim == "lc_offset_dropped"
                           else LC_OFFSET + code, claim)
        bits = 0 if claim == "length_extra_dropped" else tables.extra_lbits[code]
        if bits:
            base = 0 if claim == "length_base_dropped" else tables.base_length[code]
            writer.send(length - base, bits, claim)
        index = distance if claim == "dist_minus_one_dropped" else distance - 1
        dc = dist_symbol(index, tables, claim)
        writer.send_symbol(cfg["dt"], dc, claim)
        dbits = 0 if claim == "distance_extra_dropped" else tables.extra_dbits[dc]
        if dbits:
            base = 0 if claim == "distance_base_dropped" else tables.base_dist[dc]
            writer.send(index - base, dbits, claim)
    if claim != "end_symbol_dropped":
        writer.send_symbol(cfg["lt"], 0 if claim == "end_symbol_index_wrong"
                           else END_SYMBOL, claim)
    return writer


def make_tree(rng, size, wide=()):
    """A code/length table: each entry's code fits its length."""
    tree = []
    for symbol in range(size):
        length = rng.randrange(1, 16)
        code = rng.randrange(1 << length)
        tree.append((code, length))
    for symbol in wide:
        tree[symbol] = ((0x1000 + symbol * 0x11) & M16, 15)
    return tree


def case(items, lt=None, dt=None, count=None, valid=0, bitbuf=0, index=0):
    return dict(items=list(items), lt=lt, dt=dt,
                count=len(items) if count is None else count,
                valid=valid, bitbuf=bitbuf, index=index)


def fixed_cases():
    """One case per shape: literals, the length and distance extras, the boundaries."""
    wide = (0, 256, 257, 285)
    lt = make_tree(random.Random(11), LT_SIZE, wide)
    dt = make_tree(random.Random(12), DT_SIZE)
    match = (1, 11, 8)
    long_match = (1, 255, 0x1000)
    edge = (1, 3, 1)
    return [
        case([], lt, dt),
        case([(0, byte) for byte in (0, 1, 0x41, 0xFF)], lt, dt),
        case([edge], lt, dt),
        case([match], lt, dt),
        case([long_match], lt, dt),
        case([(1, 11, 0x100), (1, 200, 0x101), (1, 4, 0xFF)], lt, dt),
        case([(1, 0, 5), (0, 7)], lt, dt),
        case([(0, 0x41), (1, 12, 9), (0, 0x42)], lt, dt, valid=1, bitbuf=0x1234),
        case([(0, 0x43)], lt, dt, valid=16, bitbuf=0xABCD),
        case([(0, 0x44)], lt, dt, valid=8, bitbuf=0x8000),
        case([(0, byte) for byte in range(40)], lt, dt, valid=13, bitbuf=0x5A5A),
        case([(1, length, distance) for length, distance in
              ((3, 1), (11, 8), (255, 0x1000), (4, 0x100), (258 & 0xFF, 0xFFFF))], lt, dt),
        case([(0, 1), (0, 2), (0, 3)], lt, dt, count=2),
        case([(0, 1), (0, 2), (0, 3)], lt, dt, count=1, index=7),
        case([(1, 5, 0x2000), (0, 0x10), (1, 9, 0x80)], lt, dt, valid=3, bitbuf=0x1),
        case([(0, 0)], lt, dt, valid=2, bitbuf=0x1234),
        case([(0, 0)], lt, dt, valid=12, bitbuf=0x1234),
    ]


def random_case(rng):
    size = rng.randrange(0, 24)
    items = []
    for _ in range(size):
        if rng.random() < 0.45:
            items.append((0, rng.randrange(256)))
        else:
            length = rng.choice((3, 4, 8, 11, 12, 20, 64, 255, 0, rng.randrange(256)))
            distance = rng.choice((1, 2, 5, 9, 0x80, 0x100, 0x1FF, 0x1000, 0xFFFF,
                                   rng.randrange(1, 0x10000)))
            items.append((1, length, distance))
    lt = make_tree(rng, LT_SIZE)
    dt = make_tree(rng, DT_SIZE)
    return case(items, lt, dt, valid=rng.randrange(0, 17), bitbuf=rng.randrange(1 << 16),
                index=rng.randrange(0, 4))


CLAIMS = ("lc_offset_dropped", "end_symbol_dropped", "end_symbol_index_wrong",
          "end_symbol_first", "length_extra_dropped", "distance_extra_dropped",
          "length_base_dropped", "distance_base_dropped", "dist_minus_one_dropped",
          "dist_code_high_ignored", "dist_code_high_shift", "valid_threshold_off_by_one",
          "valid_reset_to_length", "carry_dropped", "carry_shift_uses_valid",
          "flush_bytes_swapped", "bitbuf_overwritten", "symbol_code_masked",
          "literal_branch_on_length", "loop_skipped", "count_off_by_one")


class Rig:
    def __init__(self, machine, tables):
        self.machine = machine
        self.tables = tables

    def run(self, cfg, claim=None):
        m = self.machine
        lt, dt = cfg["lt"], cfg["dt"]
        lt_ptr = m.alloc(LT_SIZE * 4)
        dt_ptr = m.alloc(DT_SIZE * 4)
        for symbol, (code, length) in enumerate(lt):
            m.w32(lt_ptr + 4 * symbol, (code & M16) | ((length & M16) << 16))
        for symbol, (code, length) in enumerate(dt):
            m.w32(dt_ptr + 4 * symbol, (code & M16) | ((length & M16) << 16))
        out = m.alloc(OUT_SIZE)
        lbuf = m.alloc(max(len(cfg["items"]), 1) + 8)
        dbuf = m.alloc(max(len(cfg["items"]), 1) * 2 + 8)
        ctx = m.alloc(CTX_SIZE)
        for index, item in enumerate(cfg["items"]):
            m.mu.mem_write(lbuf + index, bytes((item[1] & 0xFF,)))
            value = 0 if item[0] == 0 else item[2] & M16
            m.w32(dbuf + 2 * index, value)
        m.w32(ctx + CTX_OUT, out)
        m.w32(ctx + CTX_INDEX, cfg["index"])
        m.w32(ctx + CTX_LBUF, lbuf)
        m.w32(ctx + CTX_LEN, cfg["count"])
        m.w32(ctx + CTX_DBUF, dbuf)
        m.mu.mem_write(ctx + CTX_BITBUF, (cfg["bitbuf"] & M16).to_bytes(2, "little"))
        m.w32(ctx + CTX_VALID, cfg["valid"])
        m.call(FUNC, lt_ptr, dt_ptr, regs={"EAX": ctx}, limit=LIMIT)
        want = expected(cfg, self.tables, claim)
        got_index = m.r32(ctx + CTX_INDEX)
        if got_index < cfg["index"] or got_index > OUT_SIZE:
            raise CaseFailure(f"index {got_index} outside the buffer")
        got = list(m.read(out + cfg["index"], got_index - cfg["index"]))
        if got != want.out:
            raise CaseFailure(f"out got {got} want {want.out}")
        if m.r32(ctx + CTX_VALID) != want.valid:
            raise CaseFailure(f"valid {m.r32(ctx + CTX_VALID)} want {want.valid}")
        if m.r16(ctx + CTX_BITBUF) != want.bitbuf:
            raise CaseFailure(f"bitbuf {m.r16(ctx + CTX_BITBUF):04x} want {want.bitbuf:04x}")
        if got_index != want.index:
            raise CaseFailure(f"index {got_index} want {want.index}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=1)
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

    machine = emu.Emu(str(exe))
    rig = Rig(machine, Tables(machine))
    fixed = fixed_cases()
    cases = fixed + [random_case(random.Random(args.seed + i))
                     for i in range(max(args.count - len(fixed), 0))]

    for number, cfg in enumerate(cases):
        try:
            rig.run(cfg)
        except (CaseFailure, RuntimeError) as err:
            raise SystemExit(f"case {number} FUN_{FUNC:08x} n={len(cfg['items'])} "
                             f"valid={cfg['valid']}: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} compress_block")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for number, cfg in enumerate(cases):
                try:
                    rig.run(cfg, claim=claim)
                except (CaseFailure, RuntimeError):
                    caught = (number, cfg)
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {claim} not caught")
            number, cfg = caught
            print(f"caught FUN_{FUNC:08x}.{claim} at case {number} (n={len(cfg['items'])})")
        print("mutants ok")


if __name__ == "__main__":
    main()