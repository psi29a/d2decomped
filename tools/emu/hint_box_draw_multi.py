# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's multi-line hint box, FUN_005025c0.

Run: cd tools/emu; .venv/bin/python -u hint_box_draw_multi.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 005025c0

Read from the disassembly (0x5025c0..0x502680, RET 0x14) and from item-names.md
("Text: colour codes, line breaks, widths", which has FUN_00501a80 drawing text
and a font's byte 10 setting a line's drop), d2win_frame_draw.py (FUN_004f59b0
is renderer_buffer_size, RET 8) and engine_rect_size.py (FUN_004f6300 is the
rect renderer, six words, RET 0x18): ECX the text and EDX its x, then five
stack words. FUN_005019c0 answers a height h that goes to [EBP - 4]; the font
word at [0x72dffc] picks a record through [index * 20 + 0x841db0], whose byte
+0xa times four over ten (the magic multiply and shift at 0x5025f2..0x502603)
is the box's line count; renderer_buffer_size then fills two frame slots with a
width and a height, and x becomes edx + that width clamped back to edx when it
would pass the measured width (0x502616..0x50262b). y is stack word 0 plus 2,
clamped down to the measured height minus 0x1f (0x50262b..0x502637) and doubled
while y - h reads negative (0x502639..0x50263e). The rect takes (x - 4, the line
count less h plus y, that line count plus x - 4, y, stack word 2 and stack word
3) at 0x502656, and the text takes (that x in EAX, the text in ECX, y - 2, 0,
stack word 4 and 0) at 0x50266c -- so a doubled y reaches the rect while the
text is drawn two below the undoubled one. ESI, EDI and EBX come back as they
went in. One call site: FUN_004fbf30 at 0x4fc207 (XrefsTo, measured today).

Twelve planted defects are caught by --mutation-check: the_height_is_not_used,
the_line_count_skips_its_times_four, the_font_byte_comes_from_another_offset,
the_width_clamp_goes_the_other_way, the_height_clamp_drops_it,
the_y_plus_two_is_dropped, the_double_when_short_is_dropped,
the_rect_takes_the_undoubled_y, the_text_keeps_the_doubled_y,
the_line_count_is_not_reduced_by_the_height,
the_last_text_word_is_a_stack_word and the_bottom_slack_moves_two_pixels. Each
run reads back the registers and ESP too.

Re-check with "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript
Disasm 0x5025c0 0x502680 and XrefsTo 0x5025c0.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x5025C0
NAME = "hint_box_draw_multi"
MEASURE = 0x5019C0                       # answers the height h
BUFFER_SIZE = 0x4F59B0                   # renderer_buffer_size, RET 8
RECT = 0x4F6300                          # the rect renderer, six words
TEXT = 0x501A80                          # the text draw, four words, RET 0x10
FONT_INDEX = 0x72DFFC                    # which font record's line height to use
FONT_TABLE = 0x841DB0                    # one pointer per index, 20 bytes apart
LINE_BYTE = 0xA                          # the record's byte a line is from
MAGIC = 0x66666667                       # the divide-by-ten multiply at 0x5025f2
BOTTOM_SLACK = 0x1F                      # what the height clamp leaves below it
ENTRY_EBX = 0x2B000000                   # registers the run must restore
ENTRY_ESI = 0x5E000000
ENTRY_EDI = 0x6F000000
ENTRY_EBP = 0x7FFE0000
MEASURE_ANSWER = 0x18                    # what FUN_005019c0 answers in the oracle
RECT_ANSWER = 0x41410000                 # what FUN_004f6300 answers
TEXT_ANSWER = 0x52520000                 # what FUN_00501a80 answers, and so EAX at the RET
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 24                 # the return word plus five stack words
ESP_AFTER_RET = ENTRY_ESP + 4 + 0x14     # RET 0x14 pops the return and those words
FRAME_EBP = ENTRY_ESP - 4                # what PUSH EBP leaves in EBP (0x5025c1)
WIDTH_SLOT = FRAME_EBP - 0x8             # what renderer_buffer_size fills with a width
HEIGHT_SLOT = FRAME_EBP - 0x10           # and with a height
CALL_LIMIT = 40000

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "the_height_is_not_used",
    "the_line_count_skips_its_times_four",
    "the_font_byte_comes_from_another_offset",
    "the_width_clamp_goes_the_other_way",
    "the_height_clamp_drops_it",
    "the_y_plus_two_is_dropped",
    "the_double_when_short_is_dropped",
    "the_rect_takes_the_undoubled_y",
    "the_text_keeps_the_doubled_y",
    "the_line_count_is_not_reduced_by_the_height",
    "the_last_text_word_is_a_stack_word",
    "the_bottom_slack_moves_two_pixels",
)


class CaseFailure(Exception):
    pass


def show(values):
    """One event's words, nested ones flattened, as hex for a failure message."""
    out = []
    for value in values:
        if isinstance(value, tuple):
            out.extend(show(value))
        else:
            out.append(f"{value:#x}")
    return out


def s32(value):
    """A 32-bit value read as a signed integer, the way CMP/JGE read it."""
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


class Rig:
    """One emulator running the entry with its four callees hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.width = 0
        self.height = 0
        machine.hook(MEASURE, self.on_measure, 0)
        machine.hook(BUFFER_SIZE, self.on_buffer_size, 2)   # RET 8 pops its two pointers
        machine.hook(RECT, self.on_rect, 6)                 # RET 0x18
        machine.hook(TEXT, self.on_text, 4)                 # RET 0x10

    def on_measure(self, current):
        """FUN_005019c0: the text in ECX and its x in EDX; it answers a height."""
        self.events.append(("measure", current.mu.reg_read(UC_X86_REG_ECX),
                            current.mu.reg_read(UC_X86_REG_EDX)))
        return MEASURE_ANSWER

    def on_buffer_size(self, current):
        """FUN_004f59b0: two frame slots to fill and the line count in ECX."""
        width_slot = current.arg(0)
        height_slot = current.arg(1)
        self.events.append(("buffer_size", current.mu.reg_read(UC_X86_REG_ECX),
                            width_slot, height_slot))
        machine = self.machine
        machine.w32(width_slot, self.width & 0xFFFFFFFF)
        machine.w32(height_slot, self.height & 0xFFFFFFFF)
        return 0

    def on_rect(self, current):
        """FUN_004f6300: the box's six words."""
        self.events.append(("rect", tuple(current.arg(index) for index in range(6))))
        return RECT_ANSWER

    def on_text(self, current):
        """FUN_00501a80: the text, its x and the four words below it."""
        self.events.append(("text",
                            current.mu.reg_read(UC_X86_REG_EAX),
                            current.mu.reg_read(UC_X86_REG_ECX),
                            tuple(current.arg(index) for index in range(4))))
        return TEXT_ANSWER


class Case:
    """One call: the text, its x, five stack words and what the fonts say."""

    def __init__(self, text=0x0C0FFEE0, x=0x100, words=(20, 40, 3, 5, 7),
                 font_index=1, line_byte=16, width=64, height=48):
        self.text = text & 0xFFFFFFFF
        self.x = x & 0xFFFFFFFF
        self.words = [word & 0xFFFFFFFF for word in words]
        self.font_index = font_index & 0xFFFF
        self.line_byte = line_byte & 0xFF
        self.width = width & 0xFFFFFFFF
        self.height = height & 0xFFFFFFFF
        self.font_record = None

    def arm(self, machine):
        """Write the font table entry and the record's line-height byte."""
        if self.font_record is None:
            self.font_record = machine.alloc(16)
        machine.w32(FONT_INDEX, self.font_index)
        machine.w32(FONT_TABLE + 20 * self.font_index, self.font_record)
        machine.mu.mem_write(self.font_record, bytes(16))
        machine.mu.mem_write(self.font_record + LINE_BYTE, bytes([self.line_byte]))


def font_scaled(case, claim=None):
    """What the font's byte becomes in ECX before the divide: it times four (0x5025ee)."""
    value = (case.line_byte + 1) & 0xFF \
        if claim == "the_font_byte_comes_from_another_offset" else case.line_byte
    return value if claim == "the_line_count_skips_its_times_four" else value * 4


def line_count(case, claim=None):
    """The box's line count: that over ten, by the magic multiply and shift."""
    high = ((font_scaled(case, claim) * MAGIC) >> 32) & 0xFFFFFFFF   # IMUL's high word
    shifted = s32(high) >> 2 if s32(high) >= 0 else -((-s32(high)) >> 2)
    return (shifted + (1 if shifted < 0 else 0)) & 0xFFFFFFFF


def model(case, rig, claim=None):
    """What one call does: the four calls with their words, and EAX at the RET."""
    height = 0 if claim == "the_height_is_not_used" else MEASURE_ANSWER
    count = line_count(case, claim)
    measured_y = (case.words[0] + (0 if claim == "the_y_plus_two_is_dropped" else 2)) & 0xFFFFFFFF

    passed = s32((case.x + case.words[1]) & 0xFFFFFFFF) > s32(rig.width)
    if claim == "the_width_clamp_goes_the_other_way":
        passed = not passed
    x = ((rig.width - case.words[1]) & 0xFFFFFFFF) if passed else case.x

    limit = (rig.height - BOTTOM_SLACK) & 0xFFFFFFFF      # ADD EAX,-0x1f at 0x50262e
    if claim == "the_bottom_slack_moves_two_pixels":
        limit = (limit + 2) & 0xFFFFFFFF
    if s32(measured_y) > s32(limit) and claim != "the_height_clamp_drops_it":
        measured_y = limit

    reduced = count - height
    if claim == "the_line_count_is_not_reduced_by_the_height":
        reduced = count
    short = s32((measured_y - height) & 0xFFFFFFFF) < 0     # SUB EDX,[EBP-4] / JNS at 0x502639
    drawn = (measured_y + measured_y) & 0xFFFFFFFF if short \
        and claim != "the_double_when_short_is_dropped" else measured_y

    box_y = drawn if claim != "the_rect_takes_the_undoubled_y" else measured_y
    text_y = measured_y if claim == "the_text_keeps_the_doubled_y" else drawn
    rect_x = (x - 4) & 0xFFFFFFFF
    last_word = case.words[4] if claim == "the_last_text_word_is_a_stack_word" else 0
    events = [("measure", case.text, case.x),
              ("buffer_size", font_scaled(case, claim), WIDTH_SLOT, HEIGHT_SLOT),
              ("rect", (rect_x, (reduced + box_y) & 0xFFFFFFFF,
                        (case.words[1] + rect_x) & 0xFFFFFFFF, box_y,
                        case.words[2], case.words[3])),
              ("text", x, case.text, ((text_y - 2) & 0xFFFFFFFF, 0, case.words[4], last_word))]
    return events, TEXT_ANSWER


def verify(machine, rig, case, claim=None):
    """One real call against the model, or against a bent one when claimed."""
    case.arm(machine)
    rig.width = case.width
    rig.height = case.height
    want_events, want_eax = model(case, rig, claim)
    rig.events = []
    machine.call(FUNC, *case.words, ecx=case.text, edx=case.x, limit=CALL_LIMIT,
                 regs={"ebx": ENTRY_EBX, "esi": ENTRY_ESI, "edi": ENTRY_EDI,
                       "ebp": ENTRY_EBP})
    mu = machine.mu
    diffs = []
    if len(rig.events) != len(want_events):
        diffs.append(f"the run made {len(rig.events)} calls, the model wants "
                     f"{len(want_events)}")
    for position, (got, want) in enumerate(zip(rig.events, want_events)):
        if got != want:
            diffs.append(f"call {position} is {got[0]} {show(got[1:])}, "
                         f"the model wants {show(want[1:])}")
    got = mu.reg_read(UC_X86_REG_EAX)
    if got != want_eax:
        diffs.append(f"EAX is {got:#x}, the model wants {want_eax:#x}")
    for name, register, keep in (("EBX", UC_X86_REG_EBX, ENTRY_EBX),
                                 ("ESI", UC_X86_REG_ESI, ENTRY_ESI),
                                 ("EDI", UC_X86_REG_EDI, ENTRY_EDI),
                                 ("EBP", UC_X86_REG_EBP, ENTRY_EBP)):
        got = mu.reg_read(register)
        if got != keep:
            diffs.append(f"{name} is {got:#x}, the model wants {keep:#x}")
    got = mu.reg_read(UC_X86_REG_ESP)
    if got != ESP_AFTER_RET:
        diffs.append(f"ESP is {got:#x}, RET 0x14 leaves it at {ESP_AFTER_RET:#x}")
    got = mu.reg_read(UC_X86_REG_EIP)
    if got != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {got:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs[:4]))


def fixed_cases():
    """The cases that pin each part of the reading; none needs the emulator."""
    return [
        Case(),                                                     # a box inside the screen
        Case(words=(20, 400, 3, 5, 7), width=64),                   # x plus the width passes it
        Case(words=(1, 8, 3, 5, 7), height=4),                      # y clamped to the height
        Case(words=(-20 & 0xFFFFFFFF, 8, 3, 5, 7), height=400),     # y - h negative, doubled
        Case(line_byte=1, height=400),                              # a line count below the height
        Case(line_byte=255, words=(100, 8, 3, 5, 7)),               # the largest line byte
        Case(font_index=0, line_byte=32),                           # another font record
    ]


def random_cases(rng, count):
    """Calls with other stack words, fonts, widths and heights."""
    cases = []
    for _ in range(count):
        y = rng.choice([rng.randrange(0, 200), rng.randrange(0, 40),
                        -(rng.randrange(1, 60)), 0])
        width = rng.choice([rng.randrange(8, 300), 0])
        height = rng.choice([rng.randrange(0, 300), rng.getrandbits(32)])
        cases.append(Case(text=rng.getrandbits(32) or 1, x=rng.getrandbits(32),
                          words=(y, rng.randrange(0, 400), rng.getrandbits(8),
                                 rng.getrandbits(8), rng.getrandbits(8)),
                          font_index=rng.randrange(0, 8),
                          line_byte=rng.randrange(0, 256), width=width, height=height))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"text {case.text:#x}, x {case.x:#x}, words {[hex(w) for w in case.words]}, "
            f"font {case.font_index} byte {case.line_byte}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--count", type=int, default=40)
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
    rig = Rig(machine)
    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()