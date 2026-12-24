#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00502190 (text_draw_lines) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python text_draw_lines.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00502190

FUN_00502190 draws wide text glyph by glyph (src-frontier.md "D2Win: controls,
fonts, D2Comp"): ECX the text, EAX the starting y and EDX the starting x, no
return value. One call to FUN_00526800 counts the words before the first zero
and a count of 0 leaves through the epilogue without drawing; otherwise each
unit is looked up in the glyph finder installed at DAT_0x841da0 and blitted by
the cel draw relay FUN_004f6480 with (&record, x, y, -1, 5, 0), where record is
a zeroed 0x48-byte block holding the glyph's cel word at +0 (the word at +8 of
the finder's record) and the dword *[DAT_0x841d88] at +0x34. A line break
consumes no draw: it restores x to its entry value and steps y by -15h/10 where
h is byte +0xa of the font record pointed to by the table entry at
DAT_0x841db0 + current_font*0x14 (the register dance with 0x66666667). Each drawn glyph then adds byte +3 of its
record to x. A 0xff unit swallows the two words after it without drawing (the
colour code of src-frontier.md:68; the same rule text_width_widest_line
documents), which is why every case keeps its colour codes off the last two
positions — a skip there would leave the planted words.

The scan has no exit at the NUL — a non-empty text keeps drawing into whatever
follows (measured: an "ABC" text drew 81k glyphs under a 3M-instruction cap) —
so every case plants its words followed by one zero word, and the oracle stops
the run at the relay call that draws that last zero: the hooked relay writes the
return magic over its own return address once the expected number of draws is
reached. The zero-word glyph is part of the model then; the empty-text case is
the clean-epilogue path instead.

Fixed cases cover an empty text, a plain line, one line break each with two
line heights, markers mid-text and at the end, a double marker, a word of 0x100
and up (the >= 0x100 branch) and multi-line mixes; planted defects — the marker
not swallowing its word, the line break not resetting x, the line height read
from +0xb, the advance read from +2, the cel word read misaligned at +9, the
relay's trailing mode word, the +0x34 source dword dropped, the line step's sign
flipped and the empty-text gate dropped — each diverge on one of them. Checks
game.exe only: stubs.md lists this function under "orphan's callee", not ported.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_ESP
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_ESI, UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x502190
WIDE_LEN = 0x526800                 # counts the words before the first zero word
MEMCLR = 0x681EF0                   # the 0x48-byte block fill (hooked: unicorn leaves its REP STOSD unrolled)
RELAY = 0x4F6480                    # cel draw relay, six stack words, RET 0x18
FINDER_SLOT = 0x841DA0              # the data word the code calls through
FONT_TABLE = 0x841DB0               # per-font table entries, 0x14 bytes each, holding font-record pointers; +0xa of the record is the line height
FONT_ID = 0x72DFFC                  # the current font id
SRC_PTR = 0x841D88                  # a pointer whose first dword lands at block +0x34
STUB_CODE = emu.STUB + 0x4100       # past the import-slot region of the stub page
RECORD_CELL = emu.STUB + 0x4120     # data cell holding this case's next fake record
N_RECORDS = 32
FAKE_RECORD_SIZE = 0x10
LINEFEED = 0xA
MARKER = 0xFF
MASK = 0xFFFFFFFF
CLRET = 0x4D4D4D4D                  # what the hooked block fill answers with; the empty-text path returns it
RELAY_RET = 0x5A5AC0DE              # what the hooked relay answers with
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


def pattern(size, seed):
    """A block with no zero byte, so any write shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def advance_byte(index):
    return ((0x1F * index + 7) & 0xE0) | 1


def cel_word(index):
    return (0xC0DE + index * 0x271) & 0xFFFF


def misaligned_cel(index):
    # the fake record carries 0x5C at +0xa, so the word at +9 differs from the one at +8
    return ((0x5C << 8) | ((cel_word(index) >> 8) & 0xFF)) & 0xFFFF


def line_step(height):
    """y's change on a line break: -15h through the IMUL 0x66666667 / SAR 2 dance."""
    product = (-15 * height) * 0x66666667
    edx = (product >> 32) & MASK
    if edx >= 0x80000000:
        edx -= 1 << 32
    unsigned = (edx >> 2) & MASK
    return (unsigned + (unsigned >> 31)) & MASK


class World:
    """Per-case state the relay hook needs: how many draws to expect."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.seen = 0
        self.stop_at = 0
        machine.hook(WIDE_LEN, self._wide_len, 0)
        machine.hook(MEMCLR, self._memclr, 0)
        machine.hook(RELAY, self._relay, 6)

    def _wide_len(self, e):
        pointer = e.mu.reg_read(UC_X86_REG_ECX) & MASK
        count = 0
        while True:
            raw = bytes(e.mu.mem_read(pointer, 2))
            if len(raw) != 2:
                raise ValueError(f"short UTF-16 read at {pointer:#x}")
            word = int.from_bytes(raw, "little")
            if word == 0:
                return count
            pointer += 2
            count += 1

    def _memclr(self, e):
        dst = e.arg(0) & MASK
        size = e.arg(2) & MASK
        self.machine.mu.mem_write(dst, b"\0" * size)
        return CLRET

    def _relay(self, e):
        block = e.arg(0) & MASK
        snapshot = bytes(self.machine.mu.mem_read(block, 0x48))
        self.log.append((e.arg(1), e.arg(2), e.arg(3), e.arg(4), e.arg(5), snapshot.hex()))
        self.seen += 1
        if self.stop_at and self.seen == self.stop_at:
            # the run ends here: hand the stub's return over to the magic so the
            # endless scan stops at the draw the model also stops at
            sp = self.machine.mu.reg_read(UC_X86_REG_ESP) & MASK
            self.machine.w32(sp, emu.RET_MAGIC)
        return RELAY_RET


def build(machine, case):
    seed = case["_seed"]
    units = case["units"]
    tail = units[-2:]                                     # a skip here would leave the planted words
    if any(word == MARKER for word in tail):
        raise CaseFailure(f"{case['tag']}: text ends on a colour code")
    words = b"".join(struct.pack("<H", u) for u in units) + struct.pack("<H", 0)
    text_block = machine.alloc(len(words) + 64)
    machine.mu.mem_write(text_block, words + pattern(64, seed))

    records = machine.alloc(N_RECORDS * FAKE_RECORD_SIZE)
    for index in range(N_RECORDS):
        body = bytearray(pattern(FAKE_RECORD_SIZE, seed + index))
        body[2] = 0xA5                                   # not the advance: a wrong-offset read must differ
        body[3] = advance_byte(index)
        struct.pack_into("<H", body, 8, cel_word(index))
        body[10] = 0x5C                                  # feeds misaligned_cel above
        machine.mu.mem_write(records + index * FAKE_RECORD_SIZE, bytes(body))
    machine.w32(RECORD_CELL, records)

    font_record = machine.alloc(FAKE_RECORD_SIZE * 2)
    fb = bytearray(pattern(2 * FAKE_RECORD_SIZE, seed + 1))
    height = case["line_height"]
    fb[0xA] = height
    fb[0xB] = (height ^ 0x37) & 0xFF                     # a wrong-byte read must differ
    machine.mu.mem_write(font_record, bytes(fb))
    machine.w32(FONT_TABLE + case["font_id"] * 0x14, font_record)
    machine.w32(FONT_ID, case["font_id"])

    src_cell = machine.alloc(8)
    machine.w32(src_cell, case["src_word"])
    machine.w32(SRC_PTR, src_cell)

    # the finder stub: hand back one fake record per call and walk to the next
    machine.mu.mem_write(STUB_CODE, b"\xA1" + struct.pack("<I", RECORD_CELL)
                         + b"\x81\x05" + struct.pack("<I", RECORD_CELL)
                         + struct.pack("<I", FAKE_RECORD_SIZE) + b"\xC3")
    machine.w32(FINDER_SLOT, STUB_CODE)
    case["_text"] = text_block
    case["_records"] = records


def expected(case, mutation=None):
    """The full model from the case alone; a planted defect only changes this."""
    units = list(case["units"])
    height_alt = (case["line_height"] ^ 0x37) & 0xFF
    src_word = case["src_word"] if mutation != "src_word_dropped" else 0

    count = 0
    for word in units:
        if word == 0:
            break
        count += 1
    if count == 0 and mutation != "empty_gate_dropped":
        return {"log": [], "stop_at": 0, "clean": True}

    height = case["line_height"] if mutation != "height_wrong_byte" else height_alt
    log = []
    x = case["x0"]
    y = case["y0"]
    used = 0
    words = units + [0]                                   # the planted zero word is scanned like any other
    index = 0
    while index < len(words):
        word = words[index]
        if word == MARKER and mutation != "marker_no_swallow":
            # the colour code skips ahead four more bytes on top of its own two,
            # so it swallows the marker's word and the one after that (same rule
            # as text_width_widest_line: a unit 0xff and the two after it)
            index += 3
            continue
        if word == LINEFEED:
            step = line_step(height)
            if mutation == "y_sign_flipped":
                step = (-step) & MASK
            y = (y + step) & MASK
            if mutation != "newline_no_reset":
                x = case["x0"]
            index += 1
            continue
        # a draw: the block goes out with this glyph's cel word and the source dword,
        # and the advance moves x for the next unit
        cel = misaligned_cel(used) if mutation == "cel_misaligned" else cel_word(used)
        block = bytearray(0x48)
        struct.pack_into("<H", block, 0, cel)
        struct.pack_into("<I", block, 0x34, src_word)
        mode = 1 if mutation == "mode_arg_one" else 0
        log.append((x, y, -1 & MASK, 5, mode, bytes(block).hex()))
        advance = 0xA5 if mutation == "advance_wrong_offset" else advance_byte(used)
        used += 1
        x = (x + advance) & MASK
        index += 1
    return {"log": log, "stop_at": len(log), "clean": False}


def run_one(machine, world, case):
    build(machine, case)
    mutation = case.get("mutation")
    model = expected(case, mutation)
    world.log = []
    world.seen = 0
    world.stop_at = model["stop_at"]

    machine.call(FUNC, ecx=case["_text"], edx=case["x0"], limit=200_000,
                 regs={"eax": case["y0"]})

    diffs = []
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append("EIP is not the return magic")
    got_log = list(world.log)
    want_log = model["log"]
    for i in range(max(len(got_log), len(want_log))):
        got = got_log[i] if i < len(got_log) else None
        want = want_log[i] if i < len(want_log) else None
        if got != want:
            diffs.append(f"draw {i}: got {got} want {want}")
            break
    if model["clean"]:
        want_esp = STACK_BASE
        want_eax = CLRET
        want_edi = want_ebx = want_esi = 0   # the epilogue restores the cleared incoming registers
    else:
        # the entry sits at BASE-4 (the magic word) and the prologue holds 0x64:
        # PUSH EBP + SUB 0x54 + three saved registers; the glyph's six pushes and the
        # relay's return address cancel out, leaving the loop head's depth
        want_esp = STACK_BASE - 0x68
        want_eax = RELAY_RET
        last = model["log"][-1] if model["log"] else (case["x0"], case["y0"])
        want_edi, want_ebx = last[0], last[1]
        want_esi = case["_records"] + (len(want_log) - 1) * FAKE_RECORD_SIZE
    for name, reg, want in (("esp", UC_X86_REG_ESP, want_esp), ("eax", UC_X86_REG_EAX, want_eax),
                            ("edi", UC_X86_REG_EDI, want_edi & MASK),
                            ("ebx", UC_X86_REG_EBX, want_ebx & MASK),
                            ("esi", UC_X86_REG_ESI, want_esi)):
        got = machine.mu.reg_read(reg)
        if got != want:
            diffs.append(f"{name} {got:#x} != model {want & MASK:#x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'} ({case['tag']}): " + "; ".join(diffs))


MUTATIONS = [
    ("marker_no_swallow", "the word after a 0xff marker is processed like any other"),
    ("newline_no_reset", "a line break does not restore x to the entry value"),
    ("height_wrong_byte", "the line height is read from record +0xb instead of +0xa"),
    ("y_sign_flipped", "a line break steps y the other way"),
    ("advance_wrong_offset", "the glyph advance is read from record +2 instead of +3"),
    ("cel_misaligned", "the cel word is read from record +9 instead of +8"),
    ("mode_arg_one", "the relay's trailing word goes out as 1 instead of 0"),
    ("src_word_dropped", "the block's +0x34 dword stays zero instead of *[DAT_0x841d88]"),
    ("empty_gate_dropped", "an empty text still draws one glyph"),
]


def fixed_cases():
    """Each case names the bend it pins; each defect diverges on one of them."""
    return [
        {"tag": "empty text", "units": [], "line_height": 0x10, "src_word": 0xC1C1DEED,
         "font_id": 3, "x0": 0x2468, "y0": 0x1357},
        {"tag": "plain line", "units": [0x41, 0x42, 0x43], "line_height": 0x10, "src_word": 0xDEADBEEF,
         "font_id": 3, "x0": 0x1234, "y0": 0x5678},
        {"tag": "one line break", "units": [0x41, LINEFEED, 0x42], "line_height": 0x10,
         "src_word": 0x12345678, "font_id": 1, "x0": 0xFFFF, "y0": 0xABCD},
        {"tag": "line break, other height", "units": [0x41, 0x42, LINEFEED, 0x43],
         "line_height": 0x29, "src_word": 0xFEEDFACE, "font_id": 7, "x0": 0x333, "y0": 0xC0DE},
        {"tag": "marker mid-text", "units": [MARKER, 0x64, 0x41, 0x42], "line_height": 0x10,
         "src_word": 0xA5A5A5A5, "font_id": 3, "x0": 0x8000, "y0": 0x100},
        {"tag": "marker at the end", "units": [0x41, MARKER, 0x39, 0x42], "line_height": 0x10,
         "src_word": 0x5EEDD00D, "font_id": 2, "x0": 0x1F, "y0": 0x2A},
        {"tag": "double marker", "units": [MARKER, 0x31, MARKER, 0x32, 0x43],
         "line_height": 0x18, "src_word": 0x0BADC0DE, "font_id": 4, "x0": 0xF00D, "y0": 0xBEEF},
        {"tag": "high character", "units": [0x104, 0x41, 0x1FF], "line_height": 0x10,
         "src_word": 0x7F5A4C39, "font_id": 3, "x0": 0x7FFF, "y0": 0xFFFE},
        {"tag": "multi-line mix", "units": [0x41, LINEFEED, MARKER, 0x64, 0x42, LINEFEED, 0x43],
         "line_height": 0x40, "src_word": 0xDE123456, "font_id": 0, "x0": 0x42, "y0": 0x84},
    ]


def random_case(rng):
    length = rng.randint(1, 8)
    units = []
    while len(units) < length:
        pick = rng.random()
        if pick < 0.15:
            units += [MARKER, rng.randint(0x30, 0x39)]
        elif pick < 0.4:
            units.append(LINEFEED)
        elif pick < 0.5:
            units.append(rng.randint(0x100, 0x2FF))
        else:
            units.append(rng.randint(0x20, 0x7E))
    while units[-1] == MARKER or (len(units) > 1 and units[-2] == MARKER):
        units.append(rng.randint(0x30, 0x39))             # give a trailing colour code words to eat
    return {"tag": "random", "units": units,
            "line_height": rng.choice([3, 0x10, 0x29, 0x40, 0xFF]),
            "src_word": rng.getrandbits(32),
            "font_id": rng.randint(0, 7),
            "x0": rng.choice([0x1F, 0x80, 0x246, 0xF00D, 0xFFFF]),
            "y0": rng.choice([0x10, 0x77, 0xC0DE, 0xFFFE])}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = list(fixed_cases())
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, case in enumerate(cases):
        case["_seed"] = 0x1000 * (case_index + 1)
        try:
            run_one(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {case_index} ({case['tag']}): FAIL: {err}") from None
    print(f"{len(cases)} cases ok for FUN_00502190 text_draw_lines")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, case in enumerate(fixed_cases()):
            bent = dict(case)
            bent["mutation"] = name
            bent["_seed"] = 0x1000 * (case_index + 1)
            try:
                run_one(machine, world, bent)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()