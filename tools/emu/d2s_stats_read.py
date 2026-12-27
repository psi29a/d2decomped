# SPDX-License-Identifier: GPL-3.0-or-later
"""A character save's stats ("gf") read back on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python d2s_stats_read.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0056a4f0

FUN_0056a4f0 (`0x56a4f0..0x56a61c`, three stack words — the address of the cursor, the end
of the block and a third word the body never reads — plus EDX the unit that receives the
stats; `RET 0xc`) decodes the stat section of a character save into a live unit. In order:

- The block starts at `*cursor`. `block + 2 > end` (unsigned) or a word at the block other
  than `0x6667` (`gf`) returns `0x12`, cursor and stats untouched (`0x56a4ff`, `0x56a520`).
- A bit reader (`FUN_00410e40`, bit-buffer.md) covers the bytes from `block + 2` up to
  `end`. Each round reads a 9-bit id: at or above `0x1ff` (a signed test, and a 9-bit read
  cannot come back negative) the stream ends; an id at or above the ItemStatCost count
  (`[[0x744304] + 0xbd4]`) or a row whose `+0xa` byte is 0 returns `0x12` with the cursor
  still where it was, after the setter calls this stream already made.
- The row (`isc + id * 0x144`, `isc` at `[tables + 0xbcc]`) gives its widths: the `+0xb`
  byte (CSvParam) bits are read with `FUN_00411030` when that byte is nonzero and kept as
  their low 16 bits (`MOVZX EBX,AX`, `0x56a59d`). The value's width at `+0xa`: below 32 and
  the row's `+5` byte carrying the bit held by the mask byte at `0x6ce27c` (`0x20` in
  game.exe's image; a real table load sets it from ItemStatCost's CSvSigned column) reads
  it signed with `FUN_00411030`; any other row reads it unsigned with `FUN_00411020`.
- `FUN_00627260` (`RET 0x10`) takes the unit, the id, that value and the parameter
  (`0x56a5d5`). At the end of the stream the cursor moves to `block + 2 +` the bytes
  `FUN_00410e90` counts (`0x56a5fa`, `0x56a606`) and the function returns 0.

## The oracle

Only the setter is hooked, at its entry and recorded as (id, value, param), with its first
argument checked against the unit EDX named; the bit reader, the ItemStatCost walk and this
function's own control flow run for real. The rows are fake ones (`0x144` bytes a row from
`[0x744304] + 0xbcc`, the count at `+0xbd4`, as `d2s_stats_write.py` builds them): CSvBits
at `+0xa`, CSvParam at `+0xb`, CSvSigned as bit `0x20` of `+5`. The mask byte at `0x6ce27c`
is set per case, so the signedness gate runs both ways.

Fixed cases cover each part of the claim: a plain unsigned entry, a signed value whose top
bit is set below 32 bits, the same row with the mask byte without `0x20`, a signed row of 32
bits and of 40 bits (both read unsigned, the wide one folded by x86's shift masking), a
parameter wider than 16 bits whose sign extension is truncated, a block that ends at its
tag with no room for a terminator, an id past the table count and one whose row has no
width — each of the last three after a good entry, so the calls already made stay on the
record — a wrong tag and a block with no terminator, which spins. Random cases re-roll the
rows, the widths, the values, the mask and the end. The observables are the ordered setter
log with its arguments, whether the function returned at all, the EAX it returned and the
cursor's movement.

The width test at `0x56a5a3` cannot be seen from outside: FUN_00411030 sign-extends only
below 32 bits, so a row of 32 bits or more is decoded the same way whichever reader takes
it.

`--mutation-check` plants defects in the model: `param_skipped`, `param_read_unsigned`,
`signed_ignored`, `mask_gate_dropped`, `param_not_truncated`, `zero_width_accepted`,
`cursor_moved_on_failure`, `bytes_used_without_bit` and `terminator_test_strict`.

d2d's counterpart is `d2s::parse_stats` (components/d2s/d2s_items.hpp:531): it reads the
9-bit id, then the value in CSvBits bits, and stops at `0x1ff`, skipping no parameter and
decoding every value unsigned, so a row with CSvParam or CSvSigned differs from game.exe.
"""
import argparse
import random
from pathlib import Path

import emu

FUNC = 0x56A4F0                # the "gf" decoder itself: three stack words, EDX the unit
SETTER = 0x627260              # FUN_00627260, ret 0x10: (unit, id, value, param)
TABLES_WORD = 0x744304         # PTR_DAT_00744304, the live data-tables pointer
ISC_AT = 0xBCC                 # its ItemStatCost array pointer
COUNT_AT = 0xBD4               # and its row count, tested signed against the id
SIGNED_MASK_BYTE = 0x6CE27C    # the mask byte a row's +5 is tested against (0x20 in image)
TAG = 0x6667                   # "gf"
END_OF_STREAM = 0x1FF          # the 9-bit terminator
ROW_SIZE = 0x144
SIGN_FLAG = 0x20               # CSvSigned inside a row's +5 byte
MAX_ROWS = 64
CALL_LIMIT = 300_000           # an unterminated block spins; both sides stop here
M32 = 0xFFFFFFFF


def _u32(value):
    return value & M32


class Bits:
    """An LSB-first bit writer, as FUN_00410eb0's and d2s_stats_write.py's: the value shifted
    down one bit at a time, so a negative value repeats its sign."""

    def __init__(self):
        self.bits = []

    def put(self, value, width):
        for bit in range(width):
            self.bits.append((value >> bit) & 1)

    def bytes(self):
        out = bytearray((len(self.bits) + 7) // 8)
        for at, bit in enumerate(self.bits):
            out[at // 8] |= bit << (at % 8)
        return bytes(out)


class Reader:
    """The model of game.exe's reader over one block (bit-buffer.md: FUN_00410f60,
    FUN_00411030, FUN_00410e90): LSB first, a read past the end returns the bits left and
    sets the overflow flag, the index moving with the bytes used."""

    def __init__(self, data):
        self.data = data
        self.index = 0             # +8: whole bytes consumed
        self.bit = 0               # +0xc: bits used inside the current byte
        self.overflow = False      # +0x10

    def read(self, count, signed=False):
        if count <= 0:
            return 0
        length_bits = len(self.data) * 8
        past = self.index * 8 + self.bit + count - length_bits       # 0x410f81's sum
        if past < 0:
            past = 0
        elif past:
            self.overflow = True
        take, value, done = count - past, 0, 0
        while take > 0:
            chunk = min(take, 8 - self.bit)                          # up to a byte's worth
            piece = (self.data[self.index] >> self.bit) & ((1 << chunk) - 1)
            # The chunks are shifted into place by the bits read so far, masked to 5 bits as x86
            # masks a shift count, and added, not ORed: over 32 bits they overlap and carry.
            value = _u32(value + ((piece << (done & 31)) & M32))     # 0x410fd3 then 0x410fdb
            done += chunk
            take -= chunk
            self.bit += chunk
            if self.bit >= 8:
                self.bit = 0
                self.index += 1
        if signed and count < 32 and (value >> (count - 1)) & 1:     # FUN_00411030's extension
            value |= ~((1 << count) - 1) & M32
        return _u32(value)

    def bytes_used(self):
        return self.index + (1 if self.bit else 0)                   # FUN_00410e90


ZERO_ROW = (0, 0, False)          # a row the table does not hold: no width, no parameter


def model(case, mutation=None):
    """The expected (setter log, whether game.exe returns at all, EAX, cursor movement).

    A `None` EAX and movement mean the block never terminates, so only that fact is compared;
    a movement of 0 is the failure paths, which leave the cursor where it was.
    """
    block = case["bytes"]
    end_from_block = len(block) if case["end_from_block"] is None else case["end_from_block"]
    tag = int.from_bytes(block[:2], "little")
    refused = end_from_block < 2 or (tag != TAG and mutation != "tag_ignored")
    if refused:
        return [], True, 0x12, 0

    rows, count, mask = case["rows"], case["count"], case["mask"]
    stream = Reader(block[2:end_from_block])
    log = []

    def failed(code):
        moved = 0 if mutation != "cursor_moved_on_failure" else 2 + stream.bytes_used()
        return log, True, code, moved

    for _ in range(CALL_LIMIT):
        stat = stream.read(9)
        stop = stat > END_OF_STREAM if mutation == "terminator_test_strict" else stat >= END_OF_STREAM
        if stop:                                                     # 0x56a53e, a signed test
            used = stream.bytes_used()
            if mutation == "bytes_used_without_bit":
                used = stream.index
            return log, True, 0, 2 + used
        row = rows[stat] if stat < min(len(rows), count) else ZERO_ROW
        width, param_bits, signed = row
        if width == 0 and mutation != "zero_width_accepted":         # 0x56a581, unsigned
            return failed(0x12)
        param = 0
        if param_bits and mutation != "param_skipped":               # 0x56a58e
            signed_read_of_param = mutation != "param_read_unsigned"  # 0x56a598, FUN_00411030
            raw = stream.read(param_bits, signed=signed_read_of_param)
            param = raw if mutation == "param_not_truncated" else raw & 0xFFFF
        if mutation == "mask_gate_dropped":
            gate = bool(signed)
        elif mutation == "signed_ignored":
            gate = False
        else:
            gate = bool(signed and (SIGN_FLAG & mask))               # 0x56a5ad, the byte at 0x6ce27c
        signed_read = gate and width < 32                              # 0x56a5a3, then 0x411030
        log.append((stat, stream.read(width, signed=signed_read), param))
    return None, False, None, None                                   # it spins


class Rig:
    """Runs FUN_0056a4f0 on game.exe over fake ItemStatCost rows with the setter recorded."""

    def __init__(self, exe=None):
        self.machine = emu.Emu(str(exe) if exe else None)
        machine = self.machine
        self.tables = machine.alloc(0x1000)
        self.rows = machine.alloc(ROW_SIZE * MAX_ROWS)
        machine.w32(self.tables + ISC_AT, self.rows)
        machine.w32(TABLES_WORD, self.tables)
        self.unit = machine.alloc(0x100)
        self.buffer = machine.alloc(0x800)
        self.block_at = self.buffer + 0x40          # padding before it stays dirty from a case
        self.cursor = machine.alloc(8)
        self.log = []
        machine.hook(SETTER, self.on_setter, 4)

    def on_setter(self, current):
        if _u32(current.arg(0)) != _u32(self.unit):
            raise SystemExit(f"FUN_{FUNC:08x} set the stats of 0x{current.arg(0):x}, not its own unit")
        self.log.append((_u32(current.arg(1)), _u32(current.arg(2)), _u32(current.arg(3))))
        return 0

    def run(self, case):
        machine = self.machine
        self.log = []
        machine.mu.mem_write(self.rows, bytes(ROW_SIZE * MAX_ROWS))
        for stat, (width, param_bits, signed) in enumerate(case["rows"]):
            row = self.rows + ROW_SIZE * stat
            machine.mu.mem_write(row + 5, bytes([SIGN_FLAG if signed else 0]))
            machine.mu.mem_write(row + 0xA, bytes([width & 0xFF, param_bits & 0xFF]))
        machine.w32(self.tables + COUNT_AT, _u32(case["count"]))
        machine.mu.mem_write(SIGNED_MASK_BYTE, bytes([case["mask"] & 0xFF]))
        machine.mu.mem_write(self.buffer, b"\xa5" * 0x800)
        machine.mu.mem_write(self.block_at, case["bytes"])
        machine.w32(self.cursor, self.block_at)
        end = _u32(self.block_at + (len(case["bytes"]) if case["end_from_block"] is None
                                    else case["end_from_block"]))
        eax = machine.call(FUNC, self.cursor, end, case.get("unused", 0), edx=self.unit, limit=CALL_LIMIT)
        returned = machine.mu.reg_read(emu.UC_X86_REG_EIP) == emu.RET_MAGIC
        moved = _u32(machine.r32(self.cursor)) - self.block_at
        return list(self.log), returned, (_u32(eax) if returned else None), (moved if returned else None)


def encode(tag, words, terminator=True):
    """The bytes of a block: the tag word, then each (value, width) word, then the terminator."""
    out = Bits()
    out.put(tag, 16)
    for value, width in words:
        out.put(value, width)
    if terminator:
        out.put(END_OF_STREAM, 9)
    return out.bytes()


def entry(rows, stat, value, param=0):
    """The words of one saved entry, as its row says to write them."""
    width, param_bits, _ = rows[stat]
    words = [(stat, 9)]
    if param_bits:
        words.append((param, param_bits))
    words.append((value, width))
    return words


def case(rows, count, mask, words, tag=TAG, pad=8, end_from_block=None, unused=0):
    return {"rows": rows, "count": count, "mask": mask, "tag": tag,
            "bytes": encode(tag, words) + bytes(pad), "end_from_block": end_from_block,
            "unused": unused}


def fixed_cases():
    """One case per part of the function and per mutant."""
    plain = [(8, 0, False), (9, 0, True), (10, 3, False), (11, 20, False)]
    rows = plain + [(40, 0, True)]
    signed_row = [(7, 0, True)]
    zero_rows = [(5, 0, False), (0, 0, False)]
    return [
        # a plain entry: an unsigned stat read and stored, then the terminator consumed
        case(rows, len(rows), SIGN_FLAG, entry(rows, 0, 0x1234) + entry(rows, 2, 5, 5)),
        # a signed row below 32 bits: its top bit sign-extends into the setter's value
        case(signed_row, 1, SIGN_FLAG, entry(signed_row, 0, -1)),
        # the same row with the mask byte without 0x20: read unsigned instead
        case(signed_row, 1, 0x00, entry(signed_row, 0, 0xFF)),
        # a signed row of exactly 32 bits: the width test is below 32, so unsigned
        case([(32, 0, True)], 1, SIGN_FLAG, entry([(32, 0, True)], 0, 0x80000000)),
        # a signed row of 40 bits: still unsigned, and x86 folds the shift past 32
        case(rows, len(rows), SIGN_FLAG, entry(rows, 4, -1)),
        # a parameter wider than 16 bits: sign-extended by the reader, then truncated
        case(plain, len(plain), SIGN_FLAG, entry(plain, 3, 7, param=-2)),
        # an empty stream over a table of count 0: the read past the end answers 0, which is
        # already at the count, so 0x12 before any setter call
        case([(3, 0, True)], 0, SIGN_FLAG, [], pad=0, end_from_block=2),
        # a block whose end sits below its own tag: the bounds test refuses it unread
        case(rows, len(rows), SIGN_FLAG, entry(rows, 0, 1), end_from_block=1),
        # an id past the table count, after a good entry: the calls already made stay recorded
        case(rows, len(plain), SIGN_FLAG, entry(rows, 0, 3) + [(17, 9)]),
        # a good entry, then a row with no width at all: 0x12 after the first setter, cursor untouched
        case(zero_rows, 2, SIGN_FLAG, entry(zero_rows, 0, 4) + entry(zero_rows, 1, 0)),
        # a wrong tag: 0x12 without reading a single bit
        case(rows, len(rows), SIGN_FLAG, entry(rows, 0, 1), tag=0x6668),
        # no terminator in the block: every read past it answers 0, so it spins
        {"rows": rows, "count": len(rows), "mask": SIGN_FLAG, "tag": TAG,
         "bytes": encode(TAG, entry(rows, 0, 1), terminator=False) + bytes(8),
         "end_from_block": None, "unused": 0},
    ]


def random_case(rng):
    """Random rows and a random stream: valid ids, an out-of-range one, a zero-width row."""
    width_pool = (0, 1, 3, 7, 8, 12, 16, 20, 31, 32, 33, 40)
    count = rng.randint(0, 12)
    rows = [(rng.choice(width_pool), rng.choice((0, 0, 0, 3, 8, 17)), rng.random() < 0.5)
            for _ in range(count)]
    mask = rng.choice((SIGN_FLAG, SIGN_FLAG, 0x00, 0x40, 0xFF))
    words = []
    for _ in range(rng.randint(0, 6)):
        if rows and rng.random() < 0.85:
            stat = rng.randrange(len(rows))
            width, param_bits, _ = rows[stat]
            words.append((stat, 9))
            if param_bits:
                words.append((rng.randint(-(1 << (param_bits - 1)), (1 << param_bits) - 1), param_bits))
            if width:
                words.append((rng.randint(-(1 << min(width, 33)), (1 << min(width, 40))), width))
        else:
            words.append((rng.randrange(64), 9))                    # an id no row holds
    if rng.random() < 0.15:
        return case(rows, count, mask, words, pad=rng.randint(0, 8))     # no terminator: it spins
    block = case(rows, count, mask, words, tag=TAG if rng.random() < 0.9 else rng.randrange(0x10000),
                 pad=rng.randint(0, 8), unused=rng.randrange(0x100000000))
    if rng.random() < 0.2:                                            # cut the block short
        block["end_from_block"] = rng.randint(0, len(block["bytes"]))
    return block


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        want = model(one, mutation)
        got_log, returned, got_eax, moved = rig.run(one)
        want_log, want_returned, want_eax, want_moved = want
        if returned != want_returned:
            return (f"case {number}: game.exe {'returned' if returned else 'spun on'}, "
                    f"the model says {'returns' if want_returned else 'spins'}")
        if not want_returned:
            continue                                                    # both spun: nothing else to compare
        for name, have, expected in (("log", got_log, want_log), ("eax", got_eax, want_eax),
                                     ("cursor", moved, want_moved)):
            if have != expected:
                return f"case {number}: the {name} {have} differs from the expected {expected}"
    return None


MUTATIONS = [
    "param_skipped",             # the CSvParam bits are left in the stream, not read
    "signed_ignored",            # every value is read unsigned
    "param_read_unsigned",       # the parameter goes through FUN_00411020, not the signed read
    "terminator_test_strict",    # only an id above 0x1ff ends the stream
    "mask_gate_dropped",         # the mask byte at 0x6ce27c no longer gates the signed path
    "param_not_truncated",       # the parameter keeps its whole sign extension
    "zero_width_accepted",       # a row with no CSvBits is read instead of failing
    "cursor_moved_on_failure",   # the failure paths move the cursor as well
    "bytes_used_without_bit",    # the bytes used drop the partly read byte
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    rig = Rig(exe)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    total = max(args.count, len(fixed_cases()))
    print(f"ok: {total} FUN_{FUNC:08x} d2s stats read cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
