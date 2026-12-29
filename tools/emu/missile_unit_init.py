# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004cd0a0 (missile_unit_init) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python missile_unit_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004cd0a0

The missile arm of the unit spawn path, described in units.md:312: ECX the unit,
EDX the room, and three stack words (x, y and a flag) that the caller pops, RET 0xc.
The row is the Missiles.txt table at `[0x744304] + 0xb64`, one 0x1a4 block per row,
with the count at +0xb6c and the index at unit + 4. A null unit, a negative index or
an index at or past the count leaves the unit untouched; otherwise the row's own
fields drive four calls and two flag writes on the unit.

    PUSH EBP ; MOV EBP,ESP ; PUSH EBX ; PUSH ESI
    MOV ESI,ECX ; MOV EBX,EDX ; TEST ESI,ESI ; JZ done
    MOV EAX,[ESI+4] ; TEST EAX,EAX ; JL done   ; a negative index leaves the unit alone
    MOV ECX,[0x744304] ; CMP EAX,[ECX+0xb6c] ; JGE done
    IMUL EAX,EAX,0x1a4 ; ADD EAX,[ECX+0xb64] ; PUSH EDI ; MOV EDI,EAX ; JZ done
      ; the row pointer is never null in practice: the imul sets the flag, and a
        null base with index 0 would take this branch too
    PUSH ESI ; CALL 0x64a100                   ; missile_data_alloc(unit), RET 4
    MOVZX EAX,[EDI+0x183] ; PUSH EAX ; PUSH ESI ; CALL 0x624690
                                               ; SetMode(unit, row's +0x183 byte)
    MOV ECX,[EBP+0xc] ; MOV EDX,[EBP+8]        ; the caller's third and second stack words
    PUSH 1 ; PUSH ESI ; PUSH ECX ; PUSH EDX ; PUSH EBX ; PUSH 0 ; CALL 0x649d00
                                               ; unit_path_make(0, room, 0, x2, y2, 1), RET 0x18
    CMP byte [EDI+0x184],0 ; MOV EBX,[ESI+0x2c] ; JZ zero
      PUSH 0x40 ; JMP stamp
    zero: PUSH 0
    stamp: PUSH EBX ; CALL 0x648c30            ; path_restamp_bits(path, 0x40 or 0)
    MOVZX EAX,[EDI+0x183] ; MOV ECX,[EAX*8 + 0x72a354]
    PUSH ECX ; PUSH EBX ; CALL 0x648ce0        ; stores the word at +0x72a354+8k in [path+0x50]
    MOV DL,[0x6ce278] ; TEST byte [EDI+4],DL ; JZ clear
      OR dword [ESI+0xc4],4 ; JMP tail
    clear: AND dword [ESI+0xc4],0xfffffffb
    tail:  MOV EAX,[ESI+0xc4] ; AND EAX,0xfffffff5 ; OR EAX,0x20 ; MOV [ESI+0xc4],EAX
    done: POP EDI ; POP ESI ; POP EBX ; POP EBP ; RET 0xc

Each callee is hooked and records what it was handed, then performs the store the
real one makes: the missile data at unit +0x14, the mode at unit +0x10, the path
record at unit +0x2c and the collision pattern at record +0x50. So the row lookup,
the two gates and both flag writes are part of what the cases pin. The row's +0x183
and +0x184 bytes and its own +4 word are planted per case, and the mask byte at
0x6ce278 (stock 0x10) and the words at 0x72a354 are scripted per case too, so the
stamp bits and the pattern stored through 0x648ce0 follow the data. A case whose
mode byte reaches past the scripted words reads the word planted at that table slot,
which is how an index off by one shows up.

The fifteen fixed cases cover an in-range index, the first and last row, the first
index past the count, a negative index, a null unit, a count short of the rows
planted, rows planted past the count, both sides of the +0x184 gate, both sides of
the +4 test on a word that already carries the bit either branch writes, a mode
byte past the field table and a flag word carrying bits the tail's own mask clears;
the rest are random. `--mutation-check` plants one defect in the model per run and
requires each to be caught.

The unit's mode at +0x10, its path record at +0x2c and its flag word at +0xc4 are
named in structs.tsv; the row's +0x183 and +0x184 bytes and the table at 0x72a354
are read here for the first time. The unit's own row index sits at +4, the slot
structs.tsv names `class`.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import UcError
from unicorn.x86_const import (UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4CD0A0
DATA_ALLOC = 0x64A100                       # missile_data_alloc, ECX the unit, RET 4
MODE_SET = 0x624690                         # SetMode(unit, mode), two stack words
PATH_MAKE = 0x649D00                        # unit_path_make, six stack words
RESTAMP = 0x648C30                          # path_restamp_bits(path, bits), two words
FIELD_SET = 0x648CE0                        # stores arg(1) at [arg(0)+0x50], RET 8
TABLE = 0x744304                            # the pointer to the record table
ROWS = 0xB64                                # the table's row array
COUNT = 0xB6C                               # the table's row count
STRIDE = 0x1A4                              # one Missiles.txt row
MODE_BYTE = 0x183                           # the row's mode byte
GATE_BYTE = 0x184                           # the row's byte that picks the stamp bits
TEST_BYTE_OFF = 0x187                       # the row's own byte, tested against TEST_BYTE
FIELD_TABLE = 0x72A354                      # nine words, one per mode byte value
TEST_BYTE = 0x6CE278                        # the mask tested against the row's +4 byte
UNIT_TYPE = 0x00                            # the unit's type word
UNIT_MODE = 0x10                            # the unit's current mode
UNIT_PATH = 0x2C                            # the unit's path record
UNIT_FLAGS = 0xC4                           # the unit's flag word
ROW_FLAG = 0x04                             # the row's byte tested against TEST_BYTE
WORDS = (0x11111111, 0x22222222, 0x33333333, 0x44444444, 0x55555555,
         0x66666666, 0x77777777, 0x88888888, 0x99999999)   # the nine scripted words
STAMP_BITS = 0x40                           # the bits the +0x184 gate selects
FLAG_SET = 0x04                             # the bit the +4 test sets or clears
FLAG_KEEP = 0xFFFFFFFB                      # the clear's mask
FLAG_FORCE = 0x20                           # the bit the tail always sets
FLAG_FORCE_OFF = 0xFFFFFFF5                 # the tail's clear mask, from AND EAX,0xfffffff5
CALL_LIMIT = 20000
MASK = 0xFFFFFFFF
FILL_BYTE = 0xA5
UNIT_BYTES = 0xE0                           # the unit's planted footprint
PATH_BYTES = 0x60                           # the path record's planted footprint
PATH_SLOT = 0x50                            # where 0x648ce0 stores its second word
ROW_BLOCK_PAD = 0x20                        # slack past the last row
SENTINEL = 0xDEADBEEF                       # the unit's untouched words
UNMAPPED = 0xFFFFFFFF                       # what a read outside the planted memory yields

MUTATIONS = ("index_gate_off_by_one", "count_gate_off_by_one", "index_gate_dropped",
             "row_base_wrong", "mode_byte_wrong", "gate_byte_inverted",
             "stamp_bits_wrong", "stamp_bits_swapped", "field_index_off_by_one",
             "test_byte_wrong", "test_gate_inverted", "flag_bit_wrong",
             "flag_clear_mask_wrong", "flag_force_missing", "path_call_dropped",
             "field_call_dropped")

mutation = None
GAME_EXE = None


class CaseFailure(Exception):
    pass


def fixed_specs():
    """Rows and units that pin each gate, both sides of each branch, and the edges."""
    plain = ((1, 2, 3), (4, 5, 6), (7, 8, 9))
    return [
        # an ordinary in-range row whose row word sets bit 4: the set branch
        {"rows": ((1, 2, 3), (4, 5, 0x16), (7, 8, 9)), "index": 1, "unit": 3,
         "mode": 0x11, "path": 0x22, "flags": 0, "row_flag": 0, "test_byte": 0x04,
         "x": 0x22, "y": 0x33, "z": 1, "words": WORDS},
        # the first row, mode 0, gate byte clear, row flag set: the clear branch
        {"rows": plain, "index": 0, "unit": 3, "mode": 0, "path": 0x33,
         "flags": 0, "row_flag": 0xFF, "test_byte": 0x02, "x": 0x33, "y": 0x44, "z": 2, "words": WORDS},
        # the last row, mode 1, flags already carrying 0x20 and 0x04
        {"rows": plain, "index": 2, "unit": 3, "mode": 1, "path": 0x44,
         "flags": 0x24, "row_flag": 1, "test_byte": 0x08, "x": 0x44, "y": 0x55, "z": 3, "words": WORDS},
        # the last row's tested byte (9) misses a 0x02 mask but would hit 0x03
        {"rows": plain, "index": 2, "unit": 3, "mode": 1, "path": 0x45,
         "flags": 0, "row_flag": 0, "test_byte": 0x02, "x": 0x45, "y": 0x56, "z": 4, "words": WORDS},
        # no rows planted: the count gate turns the index away before the lookup
        {"rows": (), "index": 0, "unit": 3, "mode": 0, "path": 0x55,
         "flags": 0, "row_flag": 0, "test_byte": 0x04,
         "x": 0x55, "y": 0x66, "z": 4, "words": WORDS},
        # the first index past the count
        {"rows": plain, "index": 3, "unit": 3, "mode": 0, "path": 0x66,
         "flags": 0, "row_flag": 0, "test_byte": 0x04, "x": 0x66, "y": 0x77, "z": 5, "words": WORDS},
        # a negative index: the signed test leaves the unit alone
        {"rows": plain, "index": -1, "unit": 3, "mode": 0, "path": 0x77,
         "flags": 0, "row_flag": 0, "test_byte": 0x04, "x": 0x77, "y": 0x88, "z": 6, "words": WORDS},
        # a null unit: nothing runs and nothing is written
        {"rows": plain, "index": 1, "unit": 0, "mode": 0, "path": 0x88,
         "flags": 0, "row_flag": 0, "test_byte": 0x04, "x": 0x88, "y": 0x99, "z": 7, "words": WORDS},
        # a mode byte past the field table: the word read there is whatever is planted
        {"rows": ((0x77, 5, 6),), "index": 0, "unit": 3, "mode": 0x77, "path": 0x99,
         "flags": 0, "row_flag": 0, "test_byte": 0x04, "x": 0x99, "y": 0xAA, "z": 8, "words": WORDS},
        # the gate byte set with the row flag clear: the set branch on a clean word
        {"rows": ((9, 9, 0x10),), "index": 0, "unit": 3, "mode": 3, "path": 0xAA,
         "flags": 0x100, "row_flag": 0, "test_byte": 0x04, "x": 0xAA, "y": 0xBB, "z": 9, "words": WORDS},
        # the count short of the rows planted: the last row is out of range
        {"rows": plain, "index": 2, "unit": 3, "mode": 0, "path": 0xBB,
         "flags": 0, "row_flag": 0, "test_byte": 0x04, "count": 2,
         "x": 0xBB, "y": 0xCC, "z": 10, "words": WORDS},
        # the index one past the last row: the count gate is the only thing left
        {"rows": plain, "index": 3, "unit": 3, "mode": 0, "path": 0xCC,
         "flags": 0x20, "row_flag": 0, "test_byte": 0x10, "x": 0xCC, "y": 0xDD, "z": 11,
         "words": WORDS},
        # rows planted past the count: the gate stops the lookup on a row that is there
        {"rows": ((2, 1, 0x14), (3, 0, 0x02), (4, 1, 0x04), (5, 0, 0x10)), "count": 3,
         "index": 3, "unit": 3, "mode": 0x02, "path": 0xDD, "flags": 0, "row_flag": 0,
         "test_byte": 0x04, "x": 0xDD, "y": 0xEE, "z": 12, "words": WORDS},
        # the clear branch on a word carrying bit 2 alone: the tail's mask spares
        # that bit, so a clear that misses it is the only thing that shows
        {"rows": ((6, 0, 0x08),), "index": 0, "unit": 3, "mode": 0x06, "path": 0xEE,
         "flags": 0x04, "row_flag": 0x04, "test_byte": 0x10,
         "x": 0xEE, "y": 0xFF, "z": 13, "words": WORDS},
        # the clear branch on a word carrying bit 2 with bit 1 set: the tail clears
        # bit 1 itself, so only the branch's own write is left to check
        {"rows": ((7, 1, 0x08),), "index": 0, "unit": 3, "mode": 0x07, "path": 0xF0,
         "flags": 0x06, "row_flag": 0x08, "test_byte": 0x10,
         "x": 0xF0, "y": 0xF1, "z": 14, "words": WORDS},
        # the set branch on a word carrying bit 2 with bit 3 set: the tail clears
        # bit 3 itself, so the branch's write of bit 2 is what shows
        {"rows": ((8, 0, 0x10),), "index": 0, "unit": 3, "mode": 0x08, "path": 0xF1,
         "flags": 0x0C, "row_flag": 0x08, "test_byte": 0x10,
         "x": 0xF1, "y": 0xF2, "z": 15, "words": WORDS},
    ]


def random_spec(rng):
    """Random rows and units: indices around the edges, both branch sides."""
    rows = tuple((rng.randrange(0, 0x80), rng.randrange(0, 8), rng.randrange(0, 0x20))
                 for _ in range(rng.randrange(1, 4)))
    index = rng.choice([rng.randrange(-2, len(rows) + 2), 0, len(rows) - 1, len(rows)])
    return {
        "rows": rows,
        "index": index,
        "unit": rng.choice([3, 3, 3, 0]),
        "mode": rng.randrange(0, 0x80),
        "path": rng.getrandbits(32) | 1,
        "flags": rng.choice([0, 0x20, 0x04, 0x24, rng.getrandbits(32)]),
        "row_flag": rng.choice([0, 1, 0xFF, rng.randrange(0, 0x100)]),
        "test_byte": rng.choice([0x04, 0x02, 0x08, rng.randrange(0, 0x100)]),
        "count": rng.randrange(1, len(rows) + 2),
        "x": rng.getrandbits(32), "y": rng.getrandbits(32), "z": rng.getrandbits(32),
        "words": tuple(rng.getrandbits(32) for _ in range(rng.randrange(1, 10))),
    }


def plant_unit(machine, spec):
    """A unit block with planted words and a sentinel at the offsets nothing writes."""
    if spec["unit"] == 0:
        return 0                 # the null-unit case: ECX is zero, no block is planted
    unit = machine.alloc(UNIT_BYTES)
    machine.mu.mem_write(unit, bytes([FILL_BYTE]) * UNIT_BYTES)
    machine.w32(unit + UNIT_TYPE, 3)
    machine.mu.mem_write(unit + ROW_FLAG, bytes([spec["row_flag"] & 0xFF]))
    machine.w32(unit + 0x04, spec["index"] & MASK)
    machine.w32(unit + UNIT_MODE, spec["mode"] ^ 0x5A5A5A5A)
    machine.w32(unit + UNIT_PATH, SENTINEL)
    machine.w32(unit + UNIT_FLAGS, spec["flags"])
    machine.w32(unit + 0x14, SENTINEL)
    machine.w32(unit + 0x28, SENTINEL)
    return unit


def plant_rows(machine, spec):
    """The row table and the row blocks; returns the planted block address.
    Each row's own +4 word carries the byte the +4 test reads, so a row differs from
    its neighbours and from the padding that follows them."""
    rows = spec["rows"]
    count = spec.get("count")
    count = len(rows) if count is None else count
    table = machine.alloc(count + 8)
    block = machine.alloc(STRIDE * (len(rows) + 1) + ROW_BLOCK_PAD)
    machine.mu.mem_write(block, bytes([FILL_BYTE]) * (STRIDE * (len(rows) + 1) + ROW_BLOCK_PAD))
    machine.w32(table + ROWS, block)
    machine.w32(table + COUNT, count)
    for position, row in enumerate(rows):
        base = block + STRIDE * position
        machine.mu.mem_write(base + MODE_BYTE, struct.pack("<BB", row[0] & 0xFF, row[1] & 0xFF))
        machine.mu.mem_write(base + TEST_BYTE_OFF, bytes([row[2] & 0xFF]))
        machine.w32(base + 4, row[2] & 0xFF)
    return table, block


def build(machine, spec):
    """Plant the case's memory and return the model's input."""
    unit = plant_unit(machine, spec)
    table, block = plant_rows(machine, spec)
    words = tuple(spec["words"][i] for i in range(len(spec["words"])))
    return {"machine": machine, "unit": unit, "table": table, "block": block,
            "words": words, "spec": spec}


def row_of(case):
    """The planted row the index selects, read back out of the block the model's own
    base points at. game.exe reads whatever sits at that slot, so an index past the
    planted rows reads the padding after them."""
    base = case["block"] + STRIDE * case["spec"]["index"]
    machine = case["machine"]
    mode = machine.read(base + MODE_BYTE, 1)[0]
    gate = machine.read(base + GATE_BYTE, 1)[0]
    tested = machine.read(base + TEST_BYTE_OFF, 1)[0]
    return mode, gate, tested


def model(machine, rig, case):
    """The events game.exe should record, and the memory it should leave behind."""
    spec = case["spec"]
    unit = case["unit"]
    if unit == 0:
        # the null-unit gate: nothing runs and no unit word the check reads moves
        return [], {"mode": 0, "path": 0, "flags": 0, "slot": SENTINEL, "data": 0}
    index = spec["index"]
    count = len(spec["rows"]) if spec.get("count") is None else spec["count"]
    limit = count + 1 if mutation == "count_gate_off_by_one" else count
    signed = index < 0 or index >= limit
    if mutation == "index_gate_off_by_one":
        signed = index < 0 or index >= limit + 1
    if mutation == "index_gate_dropped":
        signed = False
    base = case["block"]
    if mutation == "row_base_wrong":
        base = (case["block"] + STRIDE) & MASK
    row = None if signed else row_of({**case, "block": base})
    if row is None:
        return [], {"mode": spec["mode"] ^ 0x5A5A5A5A, "path": SENTINEL,
                    "flags": spec["flags"], "slot": SENTINEL,
                    "data": machine.r32(unit + 0x14)}
    events = [("data_alloc", unit)]
    mode = row[0] if mutation != "mode_byte_wrong" else (row[0] + 1) & 0xFF
    events.append(("mode", unit, mode))
    record = rig.record if mutation != "path_call_dropped" else SENTINEL
    events.append(("path", 0, spec["path"], spec["x"], spec["y"], unit, 1))
    gate = row[1]
    if mutation == "gate_byte_inverted":
        gate = 0 if gate else 1
    bits = (STAMP_BITS if gate else 0)
    if mutation == "stamp_bits_wrong":
        bits = 0x80 if gate else 0
    if mutation == "stamp_bits_swapped":
        bits = 0 if gate else STAMP_BITS
    events.append(("restamp", record, bits))
    slot = mode if mutation != "field_index_off_by_one" else (mode + 1) & 0xFF
    words = case["words"]
    word = words[slot] if slot < len(words) else machine.r32(FIELD_TABLE + 8 * slot)
    events.append(("field", record, word))
    tested = row[2]
    mask = machine.r32(TEST_BYTE) & 0xFF
    if mutation == "test_byte_wrong":
        mask ^= 0x01
    hit = bool(tested & mask & 0xFF)
    if mutation == "test_gate_inverted":
        hit = not hit
    flags = spec["flags"]
    keep = FLAG_KEEP
    if mutation == "flag_clear_mask_wrong":
        # the clear branch masks bit 4 instead of bit 2; the tail clears bit 1 and
        # bit 3 itself, so a defect there would be invisible
        keep = 0xFFFFFFEF
    if mutation == "flag_bit_wrong":
        # the set branch ORs bit 0 instead of bit 2; the tail leaves bit 0 alone
        flags = (flags | 0x01) if hit else (flags & keep)
    elif hit:
        flags |= FLAG_SET
    else:
        flags &= keep
    if mutation != "flag_force_missing":
        flags = (flags & FLAG_FORCE_OFF) | FLAG_FORCE
    slot = SENTINEL if mutation == "field_call_dropped" else word
    return events, {"mode": mode, "path": record, "flags": flags, "slot": slot,
                    "data": machine.r32(unit + 0x14)}


class Rig:
    """One emulator with the five callees hooked; each case re-plants and re-runs."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.spec = None
        self.record = 0
        machine.hook(DATA_ALLOC, self.on_data_alloc, 1)
        machine.hook(MODE_SET, self.on_mode_set, 2)
        machine.hook(PATH_MAKE, self.on_path_make, 6)
        machine.hook(RESTAMP, self.on_restamp, 2)
        machine.hook(FIELD_SET, self.on_field_set, 2)

    def reset(self, spec):
        self.events = []
        self.spec = spec
        self.record = 0

    def on_data_alloc(self, machine):
        """The real callee allocates 0x34 bytes and hangs them off [arg(0) + 0x14]."""
        self.events.append(("data_alloc", machine.arg(0)))
        if machine.arg(0):
            self.record = machine.alloc(PATH_BYTES)
            machine.w32(machine.arg(0) + 0x14, self.record)
        return 0

    def on_mode_set(self, machine):
        """The real callee stores the mode it is handed at [arg(0) + 0x10]."""
        self.events.append(("mode", machine.arg(0), machine.arg(1)))
        if machine.arg(0):
            machine.w32(machine.arg(0) + UNIT_MODE, machine.arg(1))
        return 0

    def on_path_make(self, machine):
        """The real callee allocates the record and stores it at [arg(4) + 0x2c]."""
        self.events.append(("path", machine.arg(0), machine.arg(1), machine.arg(2),
                            machine.arg(3), machine.arg(4), machine.arg(5)))
        if machine.arg(4):
            self.record = machine.alloc(PATH_BYTES)
            machine.w32(machine.arg(4) + UNIT_PATH, self.record)
        return 0

    def on_restamp(self, machine):
        self.events.append(("restamp", machine.arg(0), machine.arg(1)))
        return 0

    def on_field_set(self, machine):
        """The real callee stores its second word at [arg(0) + 0x50]."""
        self.events.append(("field", machine.arg(0), machine.arg(1)))
        if machine.arg(0):
            machine.w32(machine.arg(0) + PATH_SLOT, machine.arg(1))
        return 0


def read(machine, address):
    """A planted word; an address outside the mapped memory reads as unmapped, which
    is how a model that points somewhere the run never went shows up."""
    try:
        return machine.r32(address)
    except UcError:
        return UNMAPPED


def check_one(machine, rig, spec):
    """Run one case and compare the events, the unit's words and the register state."""
    case = build(machine, spec)
    rig.reset(spec)
    machine.w32(TABLE, case["table"])
    machine.mu.mem_write(TEST_BYTE, bytes([spec["test_byte"] & 0xFF]))
    for slot, word in enumerate(case["words"]):
        machine.w32(FIELD_TABLE + 8 * slot, word)
    try:
        machine.call(ADDR, spec["x"], spec["y"], spec["z"],
                     ecx=case["unit"], edx=spec["path"], limit=CALL_LIMIT)
    except (UcError, RuntimeError) as err:
        # A fault means the run left the planted memory, which is what a defect in
        # the lookup does; report it as a mismatch against the model's own reads.
        # emu.call re-raises a fault raised inside emu_start as a RuntimeError.
        raise CaseFailure(f"the run faulted at {machine.mu.reg_read(UC_X86_REG_EIP):#x} "
                          f"({err}); the model expected no fault") from None
    events, want = model(machine, rig, case)
    diffs = []
    if rig.events != events:
        diffs.append(f"the events were {rig.events}, the model wants {events}")
    mu = machine.mu
    for offset, name in ((UNIT_MODE, "mode"), (UNIT_PATH, "path"), (UNIT_FLAGS, "flags")):
        got = machine.r32(case["unit"] + offset) if case["unit"] else 0
        if got != want[name]:
            diffs.append(f"unit +{offset:#x} ({name}) is {got:#x}, the model wants {want[name]:#x}")
    if case["unit"]:
        if machine.r32(case["unit"] + 0x28) != SENTINEL:
            diffs.append("unit +0x28 moved")
        if machine.r32(case["unit"] + UNIT_TYPE) != 3:
            diffs.append("the unit's type word moved")
        if want["path"] != SENTINEL:
            got = read(machine, want["path"] + PATH_SLOT)
            if got != want["slot"]:
                diffs.append(f"record +{PATH_SLOT:#x} is {got:#x}, the model wants {want['slot']:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    if left != emu.STACK + emu.STACK_SIZE - 0x1000:
        diffs.append(f"ESP left at {left:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if mu.reg_read(UC_X86_REG_ESI) != 0:
        diffs.append(f"ESI came back as {mu.reg_read(UC_X86_REG_ESI):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))
    return len(rig.events)


def check(machine, count):
    """Run the fixed specs and random padding up to count on one rig."""
    global mutation
    rig = Rig(machine)
    specs = fixed_specs()
    rng = random.Random(20261225)
    while len(specs) < count:
        specs.append(random_spec(rng))
    for spec in specs:
        check_one(machine, rig, spec)
    return len(specs)


def mutants(count):
    """Run the planted defects one at a time; each must be caught."""
    global mutation
    for name in MUTATIONS:
        mutation = name
        try:
            check(emu.Emu(str(GAME_EXE)), count)
        except CaseFailure as err:
            print(f"caught: {name} ({err})"[:190])
        else:
            raise SystemExit(f"NOT CAUGHT: {name}")
    mutation = None
    print("mutants ok")


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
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
    count = max(args.count, len(fixed_specs()))
    global GAME_EXE
    GAME_EXE = exe
    print(f"ok: {check(emu.Emu(str(exe)), count)} cases for FUN_004cd0a0 missile_unit_init")
    if args.mutation_check:
        mutants(count)


if __name__ == "__main__":
    main()