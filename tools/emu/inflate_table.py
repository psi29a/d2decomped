# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0042e120 of game.exe 1.14d, the zlib inflate_table helper of the
compressed-stream block, against a model of zlib 1.2.8 inftrees.c written from
its disassembly.

Run: cd tools/emu && .venv/bin/python inflate_table.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0042e120

`FUN_0042e120` (`0x42e120..0x42e58a`, 1163 bytes) turns a set of code lengths
into a canonical Huffman decoding table.  ECX carries the kind of table (0 for
the code-length code, 1 for the length/literal code, 2 for the distance code)
and EDX the array of lengths; the four stack arguments are the number of
lengths, the `code **` the table is written to, the `unsigned *` holding the
requested root index bits on the way in and the actual ones on the way out,
and the `work[]` the sorted symbols go to.  It returns 0 when the table is
built, -1 when the lengths are over-subscribed or incomplete, and +1 when the
table would not fit.

The oracle runs the real function over length sets and compares the return
value, `*bits`, how far `*table` moved, the whole table region and the whole
`work[]` region with the model.  The three fixed shape groups cover the empty
set, the over-subscribed and incomplete exits, the root-table-only tables, the
sub-tables, and the length/distance base and extra tables at `0x6d38a8`,
`0x6d38e8`, `0x6d3928` and `0x6d3968`; the random group builds complete codes
by splitting leaves of a binary tree, so most of them reach the fill loop.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x42E120
NAME = "inflate_table"

CODES, LENS, DISTS = 0, 1, 2
MAXBITS = 15
ENOUGH_LENS, ENOUGH_DISTS = 852, 592      # 0x354 and 0x250, compared at 0x42e349 and 0x42e355
LBASE = (3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31,
         35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258, 0, 0)
LEXT = (16, 16, 16, 16, 16, 16, 16, 16, 17, 17, 17, 17, 18, 18, 18, 18,
        19, 19, 19, 19, 20, 20, 20, 20, 21, 21, 21, 21, 16, 72, 78)
DBASE = (1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193,
         257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145,
         8193, 12289, 16385, 24577, 0, 0)
DEXT = (16, 16, 16, 16, 17, 17, 18, 18, 19, 19, 20, 20, 21, 21, 22, 22,
        23, 23, 24, 24, 25, 25, 26, 26, 27, 27, 28, 28, 29, 29, 64, 64)

# The four tables in .rdata.  The switch at 0x42e2ac loads the distance pair
# as they sit; for the length pair it subtracts 0x202 (257 entries of two
# bytes) so the index can leave out the 257 the lengths start at.
IMG_LBASE, IMG_LEXT = 0x6D38A8, 0x6D38E8
IMG_DBASE, IMG_DEXT = 0x6D3928, 0x6D3968
LENS_BIAS = 0x202

OUT_ENTRIES = 8192            # table entries the caller provides; ENOUGH_LENS is 852
WORK_ENTRIES = 320            # sorted symbols; work[] holds at most 288 of them
FILL = 0x5A                   # the byte left in both regions before a call
LIMIT = 2_000_000
RUNAWAY = 0x7ABC0000          # the model's own marker when a bug leaves the table space


def entry(op, bits, val):
    """One `struct code` as the image stores it: op, bits, then val low byte first."""
    return bytes((op & 0xFF, bits & 0xFF, val & 0xFF, (val >> 8) & 0xFF))


def signed(value):
    """EAX as the C int the routine returns."""
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value >> 31 else value


def pack16(values):
    out = bytearray()
    for value in values:
        out += bytes((value & 0xFF, (value >> 8) & 0xFF))
    return bytes(out)


def lens_of(pairs, codes):
    """A length array of `codes` entries, the listed symbols given the listed lengths."""
    lens = [0] * codes
    for symbol, length in pairs:
        lens[symbol] = length
    return lens


# ---- the model ------------------------------------------------------------

MUTATIONS = (
    "max_scan_from_one", "root_not_clamped_down", "root_not_clamped_up",
    "min_scan_from_max", "no_over_subscribed", "no_incomplete",
    "incomplete_always", "offs_step_next", "sort_symbols_reversed",
    "codes_end_18", "lens_end_257", "lens_val_from_extra", "dists_val_from_dext",
    "replicate_incr_half", "no_backwards_huff", "huff_mask_only",
    "subtable_no_drop", "subtable_curr_plus_one", "subtable_low_stale",
    "no_enough_initial", "no_enough_subtable", "enough_returns_zero",
    "val_byte_offset", "no_tail_marker", "tail_marker_op_zero",
    "table_not_advanced", "bits_not_written", "used_plus_one",
    "count_not_decremented", "empty_marker_op_zero", "empty_single",
)


class Model:
    """zlib 1.2.8 inflate_table with one planted bug per flag."""

    def __init__(self, flags=frozenset()):
        self.flags = flags
        self.overflow = 0

    def on(self, flag):
        return flag in self.flags

    def done(self, ret, bits, advance, table, work, overflow):
        self.overflow = overflow          # entries the model tried to write past the table
        return {"ret": ret, "bits": bits, "advance": advance,
                "table": bytes(table), "work": bytes(work)}

    def run(self, kind, lens, root):
        codes = len(lens)
        table = bytearray(bytes([FILL]) * (OUT_ENTRIES * 4))
        work = [(FILL << 8) | FILL] * WORK_ENTRIES
        overflow = 0

        def put(index, op, bits, val):
            nonlocal overflow
            if index < 0 or index >= OUT_ENTRIES:
                overflow += 1
                return
            table[index * 4:index * 4 + 4] = entry(op, bits, val)

        count = [0] * (MAXBITS + 1)
        for length in lens:
            count[length] += 1
        if self.on("max_scan_from_one"):
            longest = next((n for n in range(1, MAXBITS + 1) if count[n]), 0)
        else:
            longest = next((n for n in range(MAXBITS, 0, -1) if count[n]), 0)
        preset = root                     # *bits keeps the requested bits until the table is built
        root = root if self.on("root_not_clamped_down") else min(root, longest)
        if longest == 0:
            op = 0 if self.on("empty_marker_op_zero") else 64
            bits = 0 if self.on("empty_bits_zero") else 1
            for index in range(1 if self.on("empty_single") else 2):
                put(index, op, bits, 0)
            return self.done(0, 1, 2, table, pack16(work), overflow)

        if self.on("min_scan_from_max"):
            shortest = next((n for n in range(longest, 0, -1) if count[n]), longest)
        else:
            shortest = next((n for n in range(1, longest) if count[n]), longest)
        if not self.on("root_not_clamped_up") and root < shortest:
            root = shortest

        left = 1
        for length in range(1, MAXBITS + 1):
            left = (left << 1) - count[length]
            if left < 0 and not self.on("no_over_subscribed"):
                return self.done(-1, preset, 0, table, pack16(work), overflow)
        if left > 0 and not self.on("no_incomplete"):
            incomplete = self.on("incomplete_always") or kind == CODES or longest != 1
            if incomplete:
                return self.done(-1, preset, 0, table, pack16(work), overflow)

        offs = [0] * (MAXBITS + 2)
        for length in range(1, MAXBITS):
            offs[length + 1] = offs[length] + (count[length + 1] if self.on("offs_step_next")
                                               else count[length])
        symbols = range(codes - 1, -1, -1) if self.on("sort_symbols_reversed") else range(codes)
        for symbol in symbols:
            if lens[symbol]:
                index = offs[lens[symbol]]
                work[index] = symbol
                offs[lens[symbol]] = index + 1

        if kind == CODES:
            end = 18 if self.on("codes_end_18") else 19
            base = extra = None
        elif kind == LENS:
            end = 257 if self.on("lens_end_257") else 256
            base, extra = LBASE, LEXT
        else:
            end = -1
            base, extra = DBASE, DEXT

        huff = 0
        sym = 0
        length = shortest
        nxt = 0                      # the entry index the table is being filled at
        curr = root
        drop = 0
        low = 0xFFFFFFFF
        used = 1 << root
        mask = used - 1
        if ((kind == LENS and used > ENOUGH_LENS) or (kind == DISTS and used > ENOUGH_DISTS)) \
                and not self.on("no_enough_initial"):
            return self.done(1 if not self.on("enough_returns_zero") else 0, preset, 0,
                             table, pack16(work), overflow)

        steps = 0
        while True:
            steps += 1
            if steps > 10_000:
                return self.done(RUNAWAY, preset, used, table, pack16(work), overflow)
            symbol = work[sym]
            here_bits = length - drop
            if symbol < end:
                here = (0, here_bits, symbol)
            elif symbol > end:
                offset = symbol - (257 if kind == LENS else 0)
                if base is None or not 0 <= offset < len(base):
                    return self.done(RUNAWAY, preset, used, table, pack16(work), self.overflow + 1)
                if kind == LENS and self.on("lens_val_from_extra"):
                    here = (extra[offset], here_bits, extra[offset])
                elif kind == DISTS and self.on("dists_val_from_dext"):
                    here = (base[offset], here_bits, extra[offset])
                else:
                    here = (extra[offset], here_bits, base[offset])
            else:
                here = (96, here_bits, 0)
            incr = 1 << ((length - drop - 1) if self.on("replicate_incr_half") else (length - drop))
            fill = 1 << curr
            nxt_free = fill              # zlib keeps the next table's offset in min
            first = nxt + (huff >> drop)
            if first < 0 or first + fill > OUT_ENTRIES or fill % incr:
                # a planted bug that pushes the table past the caller's space, or
                # one that replicates by a step the fill count is not a multiple of
                self.overflow += fill // incr + 1
                return self.done(RUNAWAY, preset, used, table, pack16(work), self.overflow)
            while True:
                fill -= incr
                put(first + fill, here[0], here[1], here[2])
                if fill == 0:
                    break
            if self.on("no_backwards_huff"):
                huff += 1
            else:
                incr = 1 << (length - 1)
                while huff & incr:
                    incr >>= 1
                if incr:
                    huff = (huff & (incr - 1)) if self.on("huff_mask_only") else (huff & (incr - 1)) + incr
                else:
                    huff = 0
            sym += 1
            if not self.on("count_not_decremented"):
                count[length] -= 1
            if count[length] == 0:
                if length == longest:
                    break
                if sym >= codes:
                    return self.done(RUNAWAY, preset, used, table, pack16(work), self.overflow + 1)
                length = lens[work[sym]]
            if length > root and (huff & mask) != low:
                if drop == 0 and not self.on("subtable_no_drop"):
                    drop = root
                nxt += nxt_free
                curr = (length - drop + 1) if self.on("subtable_curr_plus_one") else length - drop
                left = 1 << curr
                while curr + drop < longest:
                    left -= count[curr + drop]
                    if left <= 0:
                        break
                    curr += 1
                    left <<= 1
                used += 1 << curr
                if ((kind == LENS and used > ENOUGH_LENS) or (kind == DISTS and used > ENOUGH_DISTS)) \
                        and not self.on("no_enough_subtable"):
                    return self.done(1 if not self.on("enough_returns_zero") else 0, preset, 0,
                                     table, pack16(work), overflow)
                if not self.on("subtable_low_stale"):
                    low = huff & mask
                put(low, curr, root, nxt * 4 if self.on("val_byte_offset") else nxt)

        if huff != 0 and not self.on("no_tail_marker"):
            put(huff, 0 if self.on("tail_marker_op_zero") else 64, length - drop, 0)
        advance = 0 if self.on("table_not_advanced") else ((used + 1) if self.on("used_plus_one") else used)
        bits = root if not self.on("bits_not_written") else 0
        return self.done(0, bits, advance, table, pack16(work), overflow)


# One code of every length up to 14 and two of length 15: a complete code whose
# table outgrows ENOUGH_LENS and ENOUGH_DISTS once the root is wide or narrow.
WIDE = lens_of(list(zip(range(16), (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 15))), 288)
WIDE_DISTS = lens_of(list(zip(range(16), (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 15))), 32)

# ---- the cases ------------------------------------------------------------

def fixed_cases():
    """One case per shape of the routine; --count 1 still runs these."""
    return [
        {"kind": CODES, "lens": [1, 1], "root": 1},
        {"kind": CODES, "lens": [2, 2, 2, 2], "root": 2},
        {"kind": CODES, "lens": [1, 2, 2], "root": 1},          # root raised to the shortest code
        {"kind": CODES, "lens": [2, 2, 2, 2], "root": 15},      # root lowered to the longest code
        {"kind": CODES, "lens": [0, 0, 0, 0], "root": 3},       # no symbols at all
        {"kind": CODES, "lens": [1] * 8, "root": 3},            # over-subscribed
        {"kind": CODES, "lens": [15] + [0] * 14 + [1], "root": 9},   # incomplete
        {"kind": CODES, "lens": [4] * 13 + [5] * 6, "root": 3},  # the 19 code-length symbols
        {"kind": CODES, "lens": [1, 2, 3, 4, 5, 6, 7, 8, 9, 9], "root": 5},   # sub-tables
        {"kind": LENS, "root": 3,
         "lens": lens_of([(s, 3) for s in range(256, 264)], 288)},      # end of block plus bases
        {"kind": LENS, "root": 1,
         "lens": lens_of([(s, 3) for s in range(256, 264)], 288)},      # root raised to 3
        {"kind": LENS, "root": 5,
         "lens": lens_of(list(zip(range(257, 267), (1, 2, 3, 4, 5, 6, 7, 8, 9, 9))), 288)},
        {"kind": LENS, "root": 7, "lens": [0] * 288},
        {"kind": LENS, "root": 9, "lens": WIDE},
        {"kind": LENS, "root": 10, "lens": WIDE},     # the root table alone is too big
        {"kind": LENS, "root": 1, "lens": WIDE},      # a sub-table is too big
        {"kind": LENS, "root": 9, "lens": lens_of([(0, 1)], 288)},      # incomplete, one bit long
        {"kind": LENS, "root": 5, "lens": lens_of([(s, 1) for s in range(8)], 288)},
        {"kind": LENS, "root": 0, "lens": lens_of([(257, 1), (258, 1)], 288)},
        {"kind": DISTS, "root": 5, "lens": [1, 2, 3, 4, 5, 6, 7, 8, 9, 9] + [0] * 22},
        {"kind": DISTS, "root": 6, "lens": [1] + [0] * 31},
        {"kind": DISTS, "root": 9, "lens": WIDE_DISTS},
        {"kind": DISTS, "root": 10, "lens": WIDE_DISTS},
        {"kind": DISTS, "root": 1, "lens": WIDE_DISTS},
        {"kind": DISTS, "root": 4, "lens": [1] * 8 + [0] * 24},
        {"kind": DISTS, "root": 6, "lens": [0] * 32},
        {"kind": DISTS, "root": 1, "lens": [3] * 8 + [0] * 24},
    ]


CODE_COUNTS = {CODES: (1, 2, 4, 5, 10, 19), LENS: (8, 30, 257, 286, 288), DISTS: (1, 4, 12, 30, 32)}


def random_case(rng):
    kind = rng.choice((CODES, LENS, DISTS))
    codes = rng.choice(CODE_COUNTS[kind])
    rng_want = rng.randint(2, codes) if codes >= 2 else 2
    if codes >= 2 and rng.random() < 0.6:
        # split leaves of a binary tree: the lengths always add up to a complete code
        depth = rng.randint(1, 9 if kind == CODES else MAXBITS)
        leaves = [1, 1]
        while len(leaves) < rng_want:
            picks = [i for i, d in enumerate(leaves) if d < depth]
            if not picks:
                break
            pick = rng.choice(picks)
            leaves[pick:pick + 1] = [leaves[pick] + 1, leaves[pick] + 1]
        symbols = sorted(rng.sample(range(codes), len(leaves)))
        lens = [0] * codes
        for symbol, d in zip(symbols, leaves):
            lens[symbol] = d
    else:
        lens = [rng.randint(0, MAXBITS) for _ in range(codes)]
    return {"kind": kind, "lens": lens, "root": rng.randint(0, 9)}


def cases(seed, count):
    fixed = fixed_cases()
    rng = random.Random(seed)
    return fixed + [random_case(rng) for _ in range(max(count - len(fixed), 0))]


# ---- the rig --------------------------------------------------------------

class Rig:
    """Runs FUN_0042e120 on game.exe with one length set."""

    def __init__(self, machine):
        self.machine = machine
        self.out = machine.alloc(OUT_ENTRIES * 4)
        self.work = machine.alloc(WORK_ENTRIES * 2)
        self.lens = machine.alloc(WORK_ENTRIES * 2)     # the fill write below pads up to this
        self.table_slot = machine.alloc(4)
        self.bits_slot = machine.alloc(4)

    def run(self, case):
        machine = self.machine
        lens = case["lens"]
        machine.mu.mem_write(self.lens, pack16(lens) + bytes([FILL]) * (WORK_ENTRIES * 2 - 2 * len(lens)))
        machine.mu.mem_write(self.work, bytes([FILL]) * (WORK_ENTRIES * 2))
        machine.mu.mem_write(self.out, bytes([FILL]) * (OUT_ENTRIES * 4))
        machine.w32(self.table_slot, self.out)
        machine.w32(self.bits_slot, case["root"])
        eax = machine.call(FUNC, len(lens), self.table_slot, self.bits_slot, self.work,
                           ecx=case["kind"], edx=self.lens, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            return None
        return {"ret": signed(eax), "bits": machine.r32(self.bits_slot),
            "advance": (machine.r32(self.table_slot) - self.out) // 4,
            "table": machine.read(self.out, OUT_ENTRIES * 4),
            "work": machine.read(self.work, WORK_ENTRIES * 2)}


def check(exe, seed, count, flags=frozenset()):
    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    model = Model(flags)
    for number, case in enumerate(cases(seed, count)):
        got = rig.run(case)
        if got is None:
            return f"case {number} kind {case['kind']} did not return"
        want = model.run(case["kind"], case["lens"], case["root"])
        if got != want:
            return describe(number, case, got, want, model.overflow)
    return None


def describe(number, case, got, want, model_overflow):
    head = f"case {number} kind {case['kind']} root {case['root']} lens {case['lens'][:12]}"
    if want["ret"] == RUNAWAY:
        return f"{head}: the model left the table space ({model_overflow} entries past it)"
    if got["ret"] != want["ret"]:
        return f"{head}: ret {got['ret']:#x} != {want['ret']:#x}"
    if got["bits"] != want["bits"]:
        return f"{head}: *bits {got['bits']} != {want['bits']}"
    if got["advance"] != want["advance"]:
        return f"{head}: *table moved {got['advance']} != {want['advance']}"
    if model_overflow:
        return f"{head}: the model wrote {model_overflow} entries past the table"
    for field in ("table", "work"):
        a, b = got[field], want[field]
        if a != b:
            index = next((i for i in range(min(len(a), len(b))) if a[i] != b[i]), 0)
            return f"{head}: {field} differs at byte {index}: {a[index:index + 8].hex(' ')} != {b[index:index + 8].hex(' ')}"
    return f"{head}: unknown difference"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    machine = emu.Emu(str(exe))
    for address, table in ((IMG_LBASE, LBASE), (IMG_LEXT, LEXT), (IMG_DBASE, DBASE), (IMG_DEXT, DEXT)):
        found = [machine.r16(address + 2 * i) for i in range(len(table))]
        if found != list(table):
            raise SystemExit(f"0x{address:x} does not hold the {NAME} base table of zlib 1.2.8")
    fixed = len(fixed_cases())
    found = check(exe, args.seed, args.count)
    if found:
        raise SystemExit(f"FAIL {found}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for flag in MUTATIONS:
            caught = check(exe, args.seed, args.count, frozenset((flag,)))
            if not caught:
                raise SystemExit(f"FAIL mutation {flag} not caught")
            print(f"caught FUN_{FUNC:08x}.{flag}: {caught[:140]}")


if __name__ == "__main__":
    main()