# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006634f0 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python preset_block_from_tables.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006634f0

`FUN_006634f0` (`0x6634f0..0x663713`, 550 bytes, `Disasm 0x6634f0 0x663720`,
2026-12-09). thiscall: ECX an object, EDX an output block, one stack word (a
mode byte read as `CMP byte [EBP+0x8],0x2` and again as `MOV AL,[EBP+0x8]`) with
`RET 0x4`. It answers 1, or 0 when ECX or EDX is null, the mode byte is above 2,
or the block's first dword (the type) is above 3.

    00663523  MOV word [ESI+0x38],0        ; the block's flag word starts clear
    00663529  CALL FUN_00650e30            ; state = {1, 0x29a}
    00663533  CALL FUN_00650e40            ; state = {ECX, 0x29a}
    ; four rounds, each a draw and a record read. The draw is
    ; FUN_0045c3e0(state, [BASE_k + t*4]) and the record is
    ; (draw + [BASE_k + t*4]) * stride:
    ;   k=0  stride 16, table 0x748578: +0 -> block+0x04, +4 -> +0x18,
    ;        +8 -> +0x34, +12 -> +0x20
    ;   k=1  stride 16, table 0x7485d8: +0 -> +0x08, +4 -> +0x1c,
    ;        +8 -> +0x34, +12 -> +0x20
    ;   k=2  stride 24, table 0x748638: +0 -> +0x0c when t < 3 else +0x14
    ;        (the other one gets 0), +4 tested for 0 (then block+0x38 |= 1),
    ;        +8 -> +0x24, +12 -> +0x28, +16 -> +0x34, +20 -> +0x20
    ;   k=3  stride 20, table 0x7486c8: +0 -> +0x2c, +4 -> +0x34,
    ;        +8 -> +0x20, +12 -> +0x30; +0x2c in [9, 11] sets +0x10 to 1
    ; block+0x34 and +0x20 also start from [0x748558 + t*8] and
    ; [0x748558 + t*8 + 4], and every round adds into them.
    0066369d  TEST AL,AL; JZ 0x663700      ; mode 0 skips the last round
              ; mode 1 or 2 reads a 28-byte record at 0x7487b8 + mode*28:
              ; +0 -> += +0x18, +4 -> += +0x1c, +8 -> += +0x20,
              ; +12 * +0x24 -> +0x24, +16 * +0x28 -> +0x28,
              ; +20 -> += +0x30, +24 * +0x34 -> +0x34

The table region 0x7484c0..0x748860 is game.exe's own data, so the rig writes a
position pattern over it, puts a known base in the sixteen base cells, and plants
a tested field in the round-3 records and a zero test in the round-2 records so
the two comparisons have cases on both sides. The counts stay whatever the
pattern holds, since the hooked draw ignores them.
`FUN_0045c3e0` (`seed_rand_below`, names.tsv) is hooked with no stack words to
answer one value per round and to record the seed state and the count it was
given.
The observables of a case: the 24 bytes the frame leaves under the entry ESP (the
saved `EDI`, `ESI`, `EBX`, the two seed-state words and the saved `EBP`), the 8
bytes at and above the entry ESP, the 0x40 bytes of the output block, `EAX`,
`EBX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBP` and the ESP the `RET 0x4` leaves, with
`EIP == emu.RET_MAGIC`, and the four records the hooked draw saw.
`--mutation-check` plants one defect at a time in the model: the guards
(`null_object_answered`, `null_block_answered`, `mode_check_is_off_by_one`),
the seed (`seed_high_is_not_29a`, `seed_low_is_the_type`), the records
(`record_stride_is_wrong`, `base_is_dropped`, `round_two_skipped`,
`rounds_swapped`), the block (`type_split_is_off_by_one`,
`flag_word_never_set`, `flag_word_always_set`, `mode_table_skipped`,
`mode_table_multiplies_nothing`, `mode_zero_uses_record_zero`,
`range_check_is_off_by_one`, `range_check_excludes_the_top`) and the frame
(`saved_edi_word_missing`, `esp_off_by_four`, `answer_is_zero`).

`d2d` has no counterpart of this helper (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6634F0
NAME = "preset_block_from_tables"
DRAW = 0x45C3E0                       # seed_rand_below(state, n), RET with no word
STOCK = ((FUNC, "558bec83ec08538bd9", "head"),
         (FUNC + 0x25, "8b3e83ff030f87", "the type check"),
         (FUNC + 0x210, "5f5e8bc35b8be55dc20400", "tail"))
ARGC = 1
M32 = 0xFFFFFFFF
CALL_LIMIT = 100000
WINDOW = 0x18                         # EDI, ESI, EBX, the state and EBP
OUT_SIZE = 0x40
TBL = 0x7484C0                        # the table region the rig fills
TBL_SIZE = 0x3A0
BASES = 0x7484CC                      # [BASES + k*0x24 + t*4], k a round
COUNTS = 0x7484DC                     # [COUNTS + k*0x24 + t*4]
GROUP = 0x24
TYPE_ROW = 0x748558                   # [TYPE_ROW + t*8] and +4
ROUND = (0x748578, 0x7485D8, 0x748638, 0x7486C8)
STRIDE = (16, 16, 24, 20)
TOTALS = {0: (8, 12), 1: (8, 12), 2: (16, 20), 3: (4, 8)}   # the two accumulators
TAIL = {0: (4, 12), 1: (12, 8), 2: (20, 16), 3: (8, 4)}     # what a round leaves
MODE_ROW = 0x7487B8                   # 28 bytes per mode; the last two words are
MODE_TAIL = (16, 20)                  # what the mode block leaves in ECX and EDX
MODE_STRIDE = 28
SEED_HIGH = 0x29A
PICK_FIELD = (9, 11, 20)              # the round-3 record's tested field
PICK_RECORDS = 8
FLAG_RECORDS = 6                      # the round-2 records the zero test reads
FLAG_PLANTED = 0x41414141             # even index clears, odd index keeps this
FLAG_START = 0x8000                   # what the output flag word holds before the entry runs
BASE_STEP = 1                         # each type gets a base cell of its own, one record apart
OUT = 0x22000000                      # the output block
OBJECT = 0x23000000                   # the object ECX gets
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the word
ESP_AFTER_RET = SP_INIT               # RET 0x4 pops the return word and the word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ROUNDS = 4


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def table_pattern():
    """The bytes the rig writes over the table region."""
    return bytes((((i * 53) ^ (i >> 5) ^ (i * i)) & 0xFF) for i in range(TBL_SIZE))


TABLE = table_pattern()


def dword(value):
    return struct.pack("<I", value & M32)


def word(value):
    return struct.pack("<H", value & 0xFFFF)


def signed(value):
    """A dword read as a signed int, the way CMP and JGE read it."""
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


def incoming_of(seed, kind_object, out):
    """The registers the caller had."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": kind_object,
            "edx": out, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def table_image(case):
    """The bytes of the table region for a case: the pattern, a known base in
    the sixteen base cells, and the planted fields the two comparisons read."""
    base = case[5]
    image = bytearray(TABLE)
    for k in range(ROUNDS):
        for t in range(4):
            struct.pack_into("<I", image, BASES + k * GROUP + t * 4 - TBL,
                             base + t * BASE_STEP)
    for r in range(PICK_RECORDS):
        at = ROUND[3] + r * STRIDE[3] - TBL
        struct.pack_into("<I", image, at, PICK_FIELD[r % len(PICK_FIELD)])
    for r in range(FLAG_RECORDS):
        at = ROUND[2] + r * STRIDE[2] + 4 - TBL
        struct.pack_into("<I", image, at, 0 if r % 2 == 0 else FLAG_PLANTED)
    return bytes(image)


def reader(image):
    """A read of the table region a case built, zero past its end."""
    def read(address, size=4):
        at = address - TBL
        if not 0 <= at <= TBL_SIZE - size:
            return 0
        return int.from_bytes(image[at:at + size], "little")
    return read


def out_image(kind_type, seed):
    """The bytes the output block starts with."""
    block = bytearray(pattern(OUT_SIZE, seed))
    block[0:4] = dword(kind_type)
    block[0x38:0x3A] = word(FLAG_START)
    return bytes(block)


def path_of(case):
    """Which exit the case takes: null_object, null_block, mode, type or ok."""
    kind_object, out, mode, kind_type, _picks, _base, _seed = case
    if not kind_object:
        return "null_object"
    if not out:
        return "null_block"
    if (mode & 0xFF) > 2:
        return "mode"
    if kind_type > 3:
        return "type"
    return "ok"


def order_of(mutation=None):
    """The round each of the four positions runs, in execution order."""
    return tuple((k + 1) % ROUNDS if mutation == "rounds_swapped" else k
                 for k in range(ROUNDS))


def frame_image(case, path, seed, mutation=None):
    """The 24 bytes the frame leaves under the entry ESP."""
    kind_object, _out, _mode, kind_type, _picks, _base, _seed = case
    incoming = incoming_of(seed, case[0], case[1])
    words = [None] * 6
    words[1] = incoming["esi"]
    words[2] = incoming["ebx"]
    words[5] = incoming["ebp"]
    if path in ("type", "ok") and mutation != "saved_edi_word_missing":
        words[0] = incoming["edi"]
    if path == "ok":
        low = kind_type if mutation == "seed_low_is_the_type" else kind_object
        high = SEED_HIGH + 1 if mutation == "seed_high_is_not_29a" else SEED_HIGH
        words[3] = low
        words[4] = high
    out = bytearray(pattern(WINDOW, seed))
    for index, value in enumerate(words):
        if value is not None:
            out[4 * index:4 * index + 4] = dword(value)
    return bytes(out)


def block_image(case, mutation=None):
    """What the function should leave in the output block, from the case only."""
    kind_object, _out, mode, kind_type, picks, base, seed = case
    mode_byte = mode & 0xFF
    read = reader(table_image(case))
    block = bytearray(out_image(kind_type, seed))
    if path_of(case) != "ok":
        return bytes(block)
    block[0x38:0x3A] = word(0)                  # the entry clears the flag word before the records
    total_a = read(TYPE_ROW + kind_type * 8)
    total_b = read(TYPE_ROW + kind_type * 8 + 4)
    for k, k_use in enumerate(order_of(mutation)):
        if mutation == "round_two_skipped" and k == 1:
            continue
        stride = STRIDE[k_use] + (4 if mutation == "record_stride_is_wrong" else 0)
        at = ROUND[k_use] + (picks[k] + (0 if mutation == "base_is_dropped"
                                         else base + kind_type * BASE_STEP)) * stride
        if k_use == 0:
            block[0x04:0x08] = dword(read(at))
            block[0x18:0x1C] = dword(read(at + 4))
        elif k_use == 1:
            block[0x08:0x0C] = dword(read(at))
            block[0x1C:0x20] = dword(read(at + 4))
        elif k_use == 2:
            if kind_type < (2 if mutation == "type_split_is_off_by_one" else 3):
                block[0x0C:0x10] = dword(read(at))
                block[0x14:0x18] = dword(0)
            else:
                block[0x0C:0x10] = dword(0)
                block[0x14:0x18] = dword(read(at))
            block[0x24:0x28] = dword(read(at + 8))
            block[0x28:0x2C] = dword(read(at + 12))
            tested = read(at + 4)
            if mutation == "flag_word_never_set":
                set_flag = 0
            elif mutation == "flag_word_always_set":
                set_flag = 1
            else:
                set_flag = 1 if tested == 0 else 0
            block[0x38:0x3A] = word(set_flag)
        else:
            block[0x2C:0x30] = dword(read(at))
            block[0x30:0x34] = dword(read(at + 12))
            tested = signed(read(at))
            if mutation == "range_check_is_off_by_one":
                inside = 10 <= tested <= 11
            elif mutation == "range_check_excludes_the_top":
                inside = 9 <= tested <= 10
            else:
                inside = 9 <= tested <= 11
            block[0x10:0x14] = dword(1 if inside else 0)
        total_a = (total_a + read(at + TOTALS[k_use][0])) & M32
        total_b = (total_b + read(at + TOTALS[k_use][1])) & M32
    block[0x20:0x24] = dword(total_b)
    block[0x34:0x38] = dword(total_a)
    if (mode_byte or mutation == "mode_zero_uses_record_zero") \
            and mutation != "mode_table_skipped":
        at = MODE_ROW + (mode_byte if mode_byte else 0) * MODE_STRIDE
        block[0x18:0x1C] = dword(int.from_bytes(block[0x18:0x1C], "little")
                                 + read(at))
        block[0x1C:0x20] = dword(int.from_bytes(block[0x1C:0x20], "little")
                                 + read(at + 4))
        block[0x20:0x24] = dword(int.from_bytes(block[0x20:0x24], "little")
                                 + read(at + 8))
        block[0x30:0x34] = dword(int.from_bytes(block[0x30:0x34], "little")
                                 + read(at + 20))
        if mutation != "mode_table_multiplies_nothing":
            block[0x24:0x28] = dword(read(at + 12)
                                     * int.from_bytes(block[0x24:0x28], "little"))
            block[0x28:0x2C] = dword(read(at + 16)
                                     * int.from_bytes(block[0x28:0x2C], "little"))
            block[0x34:0x38] = dword(read(at + 24)
                                     * int.from_bytes(block[0x34:0x38], "little"))
    return bytes(block)


def incoming_draws(case, mutation=None):
    """The seed state and the count each of the four draws was given."""
    kind_object, _out, _mode, kind_type, _picks, _base, _seed = case
    if path_of(case) != "ok":
        return ()
    low = kind_type if mutation == "seed_low_is_the_type" else kind_object
    high = SEED_HIGH + 1 if mutation == "seed_high_is_not_29a" else SEED_HIGH
    read = reader(table_image(case))
    return tuple((low, high, read(COUNTS + k * GROUP + kind_type * 4))
                 for k in order_of(mutation))


def tail_registers(case, mutation=None):
    """The ECX and EDX the last round and the mode block leave behind."""
    _object, _out, mode, _kind_type, picks, base, _seed = case
    kind_type = _kind_type
    incoming = incoming_of(case[6], case[0], case[1])
    if path_of(case) != "ok":
        return incoming["ecx"], incoming["edx"]
    mode_byte = mode & 0xFF
    read = reader(table_image(case))
    k_use = order_of(mutation)[ROUNDS - 1]
    stride = STRIDE[k_use] + (4 if mutation == "record_stride_is_wrong" else 0)
    pick = picks[ROUNDS - 1] + (0 if mutation == "base_is_dropped"
                               else base + kind_type * BASE_STEP)
    at = ROUND[k_use] + pick * stride
    ecx, edx = read(at + TAIL[k_use][0]), read(at + TAIL[k_use][1])
    if (mode_byte or mutation == "mode_zero_uses_record_zero") \
            and mutation != "mode_table_skipped":
        at = MODE_ROW + (mode_byte if mode_byte else 0) * MODE_STRIDE
        second = order_of(mutation).index(2)
        stride2 = STRIDE[2] + (4 if mutation == "record_stride_is_wrong" else 0)
        scale = read(ROUND[2] + (picks[second] + (0 if mutation == "base_is_dropped"
                                                  else base + kind_type * BASE_STEP))
                     * stride2 + 12)
        ecx = (read(at + MODE_TAIL[0]) * scale) & M32
        edx = read(at + MODE_TAIL[1])
    return ecx, edx


def answer_of(case, mutation=None):
    """The value the function returns, from the case only."""
    kind_object, out, mode, kind_type, _picks, _base, _seed = case
    bound = 3 if mutation == "mode_check_is_off_by_one" else 2
    if not kind_object:
        return 1 if mutation == "null_object_answered" else 0
    if not out:
        return 1 if mutation == "null_block_answered" else 0
    if (mode & 0xFF) > bound:
        return 0
    if kind_type > 3:
        return 0
    return 0 if mutation == "answer_is_zero" else 1


OBSERVABLES = ("draws", "frame", "above", "out", "eax", "ebx", "ecx", "edx",
               "esi", "edi", "ebp", "esp")

MUTATIONS = ("null_object_answered", "null_block_answered",
             "mode_check_is_off_by_one", "seed_high_is_not_29a",
             "seed_low_is_the_type", "record_stride_is_wrong", "base_is_dropped",
             "round_two_skipped", "rounds_swapped", "type_split_is_off_by_one",
             "flag_word_never_set", "flag_word_always_set", "mode_table_skipped",
             "mode_table_multiplies_nothing", "mode_zero_uses_record_zero",
             "range_check_is_off_by_one", "range_check_excludes_the_top",
             "saved_edi_word_missing", "esp_off_by_four", "answer_is_zero")


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    _object, _out, _mode, _kind_type, _picks, _base, seed = case
    incoming = incoming_of(seed, case[0], case[1])
    ecx, edx = tail_registers(case, mutation)
    return {
        "draws": incoming_draws(case, mutation),
        "frame": frame_image(case, path_of(case), seed, mutation),
        "above": dword(emu.RET_MAGIC) + dword(case[2]),
        "out": block_image(case, mutation),
        "eax": answer_of(case, mutation) & M32,
        "ebx": incoming["ebx"],
        "ecx": ecx,
        "edx": edx,
        "esi": incoming["esi"],
        "edi": incoming["edi"],
        "ebp": incoming["ebp"],
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, (bytes, tuple)) and isinstance(want, (bytes, tuple)):
        if len(got) == len(want):
            for i in range(len(got)):
                if isinstance(got[i], (bytes, tuple)):
                    if got[i] != want[i]:
                        return describe(f"{key}[{i}]", got[i], want[i])
                elif got[i] != want[i]:
                    return (f"{key}[{i}]: got=0x{got[i]:x} want=0x{want[i]:x}"
                            if key.startswith("draws") else
                            f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                            f"want=0x{want[i]:02x}")
        return f"{key}: length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"{key}: got=0x{got:08x} want=0x{want:08x}"
    return f"{key}: got={got!r} want={want!r}"


class Rig:
    """One emulator; each case refills the table region and the output block."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.seen = ()
        self.answers = ()
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        machine.hook(DRAW, self.on_draw, 0)

    def on_draw(self, machine):
        """Record the seed state and the count, then answer a chosen value."""
        mu = machine.mu
        at = mu.reg_read(UC_X86_REG_ECX)
        low = int.from_bytes(bytes(mu.mem_read(at, 4)), "little")
        high = int.from_bytes(bytes(mu.mem_read(at + 4, 4)), "little")
        self.seen += ((low, high, mu.reg_read(UC_X86_REG_EDX)),)
        return self.answers[len(self.seen) - 1]

    def run(self, case):
        """(object, out, mode, type, picks, base, seed): call and read back."""
        kind_object, out, mode, kind_type, picks, base, seed = case
        machine = self.machine
        mu = machine.mu
        mu.mem_write(TBL, table_image(case))
        mu.mem_write(OUT, pattern(OUT_SIZE, seed))
        block = machine.view("preset_block", OUT)
        block.type = kind_type
        block.flags = FLAG_START
        mu.mem_write(OBJECT, pattern(0x40, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        self.seen = ()
        self.answers = picks
        machine.call(FUNC, mode, ecx=kind_object, edx=out,
                     regs=incoming_of(seed, kind_object, out), limit=CALL_LIMIT)
        result = {"draws": self.seen,
                  "frame": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, 4 * (1 + ARGC))),
                  "out": bytes(mu.mem_read(OUT, OUT_SIZE)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                          "UC_X86_REG_" + name.upper()))) for name in REGISTERS))
        return result


def fixed_cases():
    """(object, out, mode, type, picks, base, seed): the four exits, the modes,
    both sides of the type 3 split and both sides of the two record comparisons.
    Enumerated before the random cases."""
    picks = (1, 0, 2, 1)
    return ((OBJECT, OUT, 0, 0, picks, 0, 0),
            (OBJECT, OUT, 1, 1, picks, 1, 1),
            (OBJECT, OUT, 2, 3, picks, 2, 2),
            (OBJECT, OUT, 0, 2, picks, 0, 3),
            (OBJECT, OUT, 1, 3, picks, 0, 4),
            (OBJECT, OUT, 2, 3, (0, 1, 2, 3), 1, 5),
            (OBJECT, OUT, 3, 0, picks, 0, 6),
            (OBJECT, OUT, 0xFF, 2, picks, 0, 7),
            (0, OUT, 0, 0, picks, 0, 8),
            (OBJECT, 0, 1, 1, picks, 0, 9),
            (OBJECT, OUT, 0, 4, picks, 0, 10),
            (OBJECT, OUT, 2, 0xFFFFFFFF, picks, 0, 11))


def random_case(rng):
    """An object, a block, a mode, a type, four picks and a base."""
    kind_type = rng.choice((rng.randrange(0, 4), 4, 5, rng.randrange(1 << 32)))
    return (rng.choice((OBJECT, 0)), rng.choice((OUT, 0)),
            rng.choice((0, 1, 2, 2, 3)), kind_type & M32,
            tuple(rng.randrange(0, 3) for _ in range(ROUNDS)),
            rng.randrange(0, 3), rng.getrandbits(8))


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[6]:02x} "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()