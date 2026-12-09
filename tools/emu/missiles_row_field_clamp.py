# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00661a30 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python missiles_row_field_clamp.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00661a30

`FUN_00661a30` (`0x661a30..0x661af7`, 200 bytes, `DumpBytes 0x661a30 0x661af8 0x10`,
2026-12-09). Inputs: EAX a row index, EBX a list pointer, EDI a byte offset, and
three stack words and a `RET 0xc`:

    00661a30  PUSH EBP; MOV EBP,ESP       ; 55 8b ec
    00661a33  TEST EAX,EAX; PUSH ESI      ; 85 c0 56
    00661a36  JL 0x661a56                 ; 7c 1e      a negative index gives no row
    00661a38  MOV ECX,[0x744304]          ; 8b 0d ...  the table block
    00661a3e  CMP EAX,[ECX+0xb6c]         ; 3b 81 ...  the row count
    00661a44  JGE 0x661a56                ; 7d 10
    00661a46  IMUL EAX,EAX,0x1a4          ; 69 c0 ...  one Missiles.txt record
    00661a4c  ADD EAX,[ECX+0xb64]         ; 03 81 ...  the record base
    00661a52  MOV ESI,EAX; JMP 0x661a58
    00661a56  XOR ESI,ESI                 ; 33 f6      no row: the offset is the address
    00661a58  MOV ECX,[EBP+0x8]           ; the kind
    00661a5b  XOR EAX,EAX; CMP ECX,0x4; JA 0x661a84
    00661a62  JMP [ECX*4 + 0x661af8]      ; table 0x661af8, five entries:
              0  0x661a69  MOVSX EAX,byte [ESI+EDI]
              1  0x661a6f  MOVZX EAX,byte [ESI+EDI]
              2  0x661a75  MOVSX EAX,word [ESI+EDI]
              3  0x661a7b  MOVZX EAX,word [ESI+EDI]
              4  0x661a81  MOV    EAX,dword [ESI+EDI]
              a kind above 4 leaves EAX 0 and reads nothing
    00661a84  MOV EDX,[EBP+0xc]           ; low
    00661a87  CMP EAX,EDX; JL 0x661a90    ; below low: clamp
    00661a8b  CMP EAX,[EBP+0x10]; JLE 0x661af3   ; low <= value <= high: answer it
              ; 0x661a90..0x661ab5 walks 20-byte nodes off EBX ([n+0xc] against
              ; EDI, [n+4] as the stop) and both of its exits land on
              ; MOV EDX,[EBP+0xc], so it changes nothing; 0x661a99 is a
              ; seven-byte no-op LEA ESP,[ESP]
    00661ab8  ... EAX = min(max(value, low), high), all three signed
    00661ad0  MOV ECX,[EBP+0x8]; CMP ECX,0x4; JA 0x661af3
    00661ad8  JMP [ECX*4 + 0x661b0c]      ; table 0x661b0c: kinds 0,1 -> byte,
              ; 2,3 -> word, 4 -> dword, each then POP ESI; POP EBP; RET 0xc

So the function reads a field of one Missiles.txt record (`[0x744304]+0xb64`,
records of 0x1a4, the count at `+0xb6c`; datatbls.md:49) at the byte offset EDI,
clamps it signed into [low, high] and writes it back only when it was outside
that range. The kind picks the load width and sign, and the store table maps the
same kind onto a narrower width, so a kind 1 field is read as an unsigned byte
and written back as a byte. There is no xref and no dword in the image holding
`0x00661a30`, so the oracle takes the address from the frontier list.

Storing a value that was already inside the range writes back the bytes it read,
so the block looks the same whether or not the function stores there; the oracle
tells the two apart only through a value the clamp moved.
The record base is 0 and EDI is `DATA + 0x800`, so a record sits at
`DATA + 0x800 + index * 0x1a4` and the no-row case reads `DATA + 0x800` itself,
which is mapped; the rig fills `DATA` with a position pattern, so a read one
record off answers a different value.
The observables of a case: the 8 bytes the frame leaves under the entry ESP (the
saved `ESI` and the saved `EBP`), the 16 bytes at and above the entry ESP
(`RET_MAGIC` and the three stack words, which nothing writes), the 8 bytes at the
field the model predicts, `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBP` and the
ESP the `RET 0xc` leaves, with `EIP == emu.RET_MAGIC`.
`--mutation-check` plants one defect at a time in the model: the row
(`row_kept_when_out_of_range`, `row_count_check_is_off_by_one`,
`record_size_is_wrong`),
the field (`signed_load_is_unsigned`, `unsigned_load_is_signed`,
`kind_above_four_reads`), the clamp (`low_and_high_swapped`, `clamp_is_max_only`,
`clamp_is_min_only`, `store_writes_the_input`, `never_stores`,
`store_width_is_dword`)
and the frame and registers (`saved_esi_word_missing`, `esp_off_by_four`,
`answer_is_incoming_eax`, `edi_not_kept`).

`d2d` has no counterpart of this helper (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x661A30
NAME = "missiles_row_field_clamp"
STOCK = ((FUNC, "558bec85c0567c1e8b0d044374003b816c0b00007d10", "head"),
         (FUNC + 0x16, "69c0a40100000381640b0000", "the record"),
         (FUNC + 0x26, "33f68b4d0833c083f9047722", "the no-row path and the kind"),
         (FUNC + 0x32, "ff248df81a6600", "the load table jump"),
         (FUNC + 0xA8, "ff248d0c1b6600", "the store table jump"),
         (FUNC + 0xc3, "5e5dc20c00", "tail"))
ARGC = 3
M32 = 0xFFFFFFFF
CALL_LIMIT = 100000
WINDOW = 0x08                        # the saved ESI and the saved EBP
I_SAVED_ESI = 0x00
I_SAVED_EBP = 0x04
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the words
ESP_AFTER_RET = SP_INIT                   # RET 0xc pops the return word and the three
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
GLOBAL = 0x744304                   # PTR_DAT_00744304, the table block pointer
ROW_BASE = 0xB64                    # the Missiles.txt records (datatbls.md:49)
ROW_COUNT = 0xB6C
RECORD = 0x1A4                      # one Missiles.txt record
WIDTHS = (1, 1, 2, 2, 4)            # by kind: byte, byte, word, word, dword
SIGNED = (True, False, True, False, False)
DATA = 0x20000000                   # the records the rig builds
DATA_SIZE = 0x10000
OFFSET = 0x800                      # EDI: the field's distance from the record
TABLE = 0x21000000                  # the fake table block behind GLOBAL
LIST = 0x21010000                   # the fake list EBX gets
NODE = 20                           # the bytes per node the dead walk steps over
BLOCK = 8                          # the bytes read back around the field
LIST_SIZE = 0x80
PATTERN = bytes((((i * 37) ^ (i >> 8) ^ (i * i)) & 0xFF) for i in range(DATA_SIZE))


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the caller had."""
    low = seed & 0xFFFF
    return {"eax": 0, "ebx": LIST, "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": DATA + OFFSET, "ebp": 0x7FFE0000 + low}


def signed(value):
    """A dword read as a signed C int."""
    value &= M32
    return value - 0x100000000 if value & 0x80000000 else value


def field_of(index):
    """The address the field of record `index` sits at, for any index."""
    return (DATA + OFFSET + index * RECORD) & M32


def read_field(address, kind):
    """What kind reads at address, or 0 when the address is outside the block."""
    at = address - DATA
    if not 0 <= at <= DATA_SIZE - WIDTHS[kind]:
        return 0
    raw = int.from_bytes(PATTERN[at:at + WIDTHS[kind]], "little")
    if SIGNED[kind] and raw & (1 << (WIDTHS[kind] * 8 - 1)):
        raw -= 1 << (WIDTHS[kind] * 8)
    return raw


def clamp32(value, low, high):
    """min(max(value, low), high), the three compared as signed C ints."""
    return min(max(signed(value), signed(low)), signed(high)) & M32


def list_image(mode, seed):
    """The bytes at LIST: node 0 doubles as the count at +4."""
    block = bytearray(pattern(LIST_SIZE, seed))
    ids = (DATA + OFFSET, 0x11, 0x22, 0x33)
    if mode == "empty":
        struct.pack_into("<I", block, 4, 0)
    elif mode == "match":
        struct.pack_into("<I", block, 4, 3)
        struct.pack_into("<I", block, 0xC, ids[0])
        struct.pack_into("<I", block, NODE + 4, 1)
    elif mode == "match_late":
        struct.pack_into("<I", block, 4, 3)
        struct.pack_into("<I", block, NODE + 0xC, ids[1])
        struct.pack_into("<I", block, 2 * NODE + 4, 1)
        struct.pack_into("<I", block, 2 * NODE + 0xC, ids[2])
        struct.pack_into("<I", block, 3 * NODE + 4, 0)
    else:
        struct.pack_into("<I", block, 4, 3)
        for i in range(3):
            struct.pack_into("<I", block, i * NODE + 4, 1)
            struct.pack_into("<I", block, i * NODE + 0xC, ids[i + 1])
        struct.pack_into("<I", block, 3 * NODE + 4, 0)
    return bytes(block)


def fixed_cases():
    """(index, kind, low, high, count, list mode, seed), placed around the value
    the record really holds so each branch of the clamp is taken. Enumerated
    before the random cases."""
    cases = []
    for kind in range(5):
        value = read_field(field_of(0), kind)
        cases.append((0, kind, value, value + 4, 8, "empty", kind))
        cases.append((0, kind, value - 4, value + 4, 8, "empty", 100 + kind))
        cases.append((0, kind, value - 8, value - 4, 8, "empty", 200 + kind))
    cases.extend((((3, 2, 0, 0x7FFFFFFF, 8, "empty", 6),
                  (3, 4, -1, -1, 8, "empty", 7),
                  (5, 0, 0, 0x7FFFFFFF, 4, "empty", 8),
                  (0xFFFFFFFF, 1, 0, 0x7FFFFFFF, 8, "empty", 9),
                  (0, 5, 0, 0x7FFFFFFF, 8, "empty", 10),
                  (0, 0xFFFFFFFF, -4, 4, 8, "empty", 11),
                  (0, 0, 0, 0, 0, "empty", 12),
                  (2, 3, 0, 0x7FFFFFFF, 8, "match", 13),
                  (2, 3, 0, 0x7FFFFFFF, 8, "match_late", 14),
                  (2, 3, 0, 0x7FFFFFFF, 8, "walk", 15),
                  (4, 1, 0, 0x7FFFFFFF, 4, "empty", 20))))
    # indices whose signed byte and word loads come out negative, so a load that
    # drops the sign differs
    for kind, test in ((0, lambda v: v < 0), (2, lambda v: v < 0),
                       (3, lambda v: v >= 0x8000)):
        found = next(r for r in range(8)
                     if test(read_field(field_of(r), kind)))
        value = read_field(field_of(found), kind)
        cases.append((found, kind, value - 4, value + 4, 8, "empty", 30 + kind))
        cases.append((found, kind, value + 1, value + 5, 8, "empty", 40 + kind))
    return tuple(cases)


def random_case(rng):
    """An index near the count, a kind, a range drawn around the value the
    record really holds, and a list mode. Ranges that straddle the value make
    the clamp and the store branch turn on the value the load produced."""
    count = rng.randrange(0, 12)
    kind = rng.randrange(0, 5)
    index = rng.choice((rng.randrange(0, count) if count else 0, count,
                        rng.randrange(0, 40), rng.randrange(1 << 31)))
    inside = 0 <= signed(index) < count
    value = read_field(field_of(index if inside else 0), kind)
    low = value + rng.randrange(-4, 5)
    high = low + rng.randrange(1, 9)
    if rng.getrandbits(1):
        low, high = high, low
    return (index & M32, kind, low, high, count,
            rng.choice(("empty", "match", "match_late", "walk")),
            rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    index, kind, low, high, count, mode, seed = case
    incoming = incoming_of(seed)
    if mutation == "row_count_check_is_off_by_one":
        inside = 0 <= signed(index) <= count
    else:
        inside = 0 <= signed(index) < count
    if not inside:
        row = 0
        if mutation == "row_kept_when_out_of_range":
            row = (index * RECORD) & M32
    else:
        row = index * RECORD
    if mutation == "record_size_is_wrong":
        row = index * (RECORD - 4)
    at = (row + incoming["edi"]) & M32
    if kind > 4:
        value = 1 if mutation == "kind_above_four_reads" else 0
    elif mutation == "signed_load_is_unsigned":
        value = read_field(at, 1) if kind == 0 else read_field(at, kind)
    elif mutation == "unsigned_load_is_signed":
        value = read_field(at, 0) if kind == 3 else read_field(at, kind)
    else:
        value = read_field(at, kind)
    bound_low, bound_high = low, high
    if mutation == "low_and_high_swapped":
        bound_low, bound_high = high, low
    if mutation == "clamp_is_max_only":
        answer = clamp32(value, bound_low, bound_low)
    elif mutation == "clamp_is_min_only":
        answer = clamp32(value, bound_high, bound_high)
    else:
        answer = clamp32(value, bound_low, bound_high)
    inside_range = signed(bound_low) <= signed(value) <= signed(bound_high)
    if mutation == "store_when_inside":
        stores = True
    elif mutation == "never_stores":
        stores = False
    else:
        stores = not inside_range
    width = 4 if mutation == "store_width_is_dword" else (
        WIDTHS[kind] if kind <= 4 else 0)
    block = bytearray(PATTERN[at - DATA:at - DATA + 8]) if 0 <= at - DATA \
        and at - DATA + 8 <= DATA_SIZE else bytearray(8)
    if stores and width:
        raw = dword(value if mutation == "store_writes_the_input" else answer)[:width]
        block[:width] = raw
    return {
        "frame": pattern(WINDOW, seed) if mutation == "saved_esi_word_missing"
        else dword(incoming["esi"]) + dword(incoming["ebp"]),
        "above": dword(emu.RET_MAGIC) + dword(kind) + dword(low) + dword(high),
        "block": bytes(block),
        "eax": 0x1A000000 + (seed & 0xFFFF) if mutation == "answer_is_incoming_eax"
        else answer,
        "ebx": incoming["ebx"],
        "ecx": kind & M32,
        "edx": low & M32,
        "esi": incoming["esi"],
        "edi": 0 if mutation == "edi_not_kept" else incoming["edi"],
        "ebp": incoming["ebp"],
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("frame", "above", "block", "eax", "ebx", "ecx", "edx", "esi",
               "edi", "ebp", "esp")

MUTATIONS = ("row_kept_when_out_of_range", "row_count_check_is_off_by_one",
             "record_size_is_wrong", "signed_load_is_unsigned",
             "unsigned_load_is_signed", "kind_above_four_reads",
             "low_and_high_swapped", "clamp_is_max_only", "clamp_is_min_only",
             "store_writes_the_input", "never_stores", "store_width_is_dword",
             "saved_esi_word_missing", "esp_off_by_four", "answer_is_incoming_eax",
             "edi_not_kept")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "above", "block"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[6]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


class Rig:
    """One emulator; each case refills the record the case touches and the list
    EBX points at."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        machine.mu.mem_write(DATA, PATTERN)
        machine.w32(GLOBAL, TABLE)

    def run(self, case):
        """(index, kind, low, high, count, mode, seed): call and read back."""
        index, _kind, low, high, count, mode, seed = case
        machine = self.machine
        mu = machine.mu
        mu.mem_write(TABLE + ROW_BASE, dword(0))
        mu.mem_write(TABLE + ROW_COUNT, dword(count))
        mu.mem_write(LIST, list_image(mode, seed))
        address = field_of(index if 0 <= signed(index) < count else 0)
        at = address - DATA
        mu.mem_write(address, PATTERN[at:at + 4])
        incoming = incoming_of(seed)
        incoming["eax"] = index
        machine.call(FUNC, _kind, low, high, regs=incoming, limit=CALL_LIMIT)
        result = {"frame": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, 4 * (1 + ARGC))),
                  "block": bytes(mu.mem_read(address, BLOCK)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                          "UC_X86_REG_" + name.upper()))) for name in REGISTERS))
        return result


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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()