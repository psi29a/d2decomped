# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00502480 (hint_box_draw) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python hint_box_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00502480

`FUN_00502480` (`0x502480..0x502518`, a `RET 0x10`; the gap map lists it as 155
bytes) puts one hint's text on screen with a box behind it, kept inside the
buffer. ECX is the text control, EDX its width and four stack words are its
position arguments; EDI arrives with the caller's own value and is forwarded to
the width query. From `Disasm.java 0x502480..0x502518` on 2026-12-22:

    00502490  FUN_00501840 (`text_width_widest_line`, names.tsv:1840) runs with
              the control in ECX and in EAX, and that incoming EDI as its one
              stack word; what it answers is this box's text width
    0050249a  the font at DAT_0072dffc indexes a pointer table at 0x841db0 by
              font * 20, whose byte +0xa is the line height FUN_00501a40 reads
              (frontend-text-box.md); it is kept and handed to the next call in EDX
    005024b0  FUN_004f59b0 (`renderer_buffer_size`, names.tsv:1677) runs with two
              stack addresses, which is how a box learns the buffer it must stay
              inside; that line height arrives in its EDX and ECX holds the second
              address as well
    005024c0  two clamps follow, both signed: the width becomes min(its argument,
              buffer_width - text_width) and the position — the first stack word
              plus 2 — becomes min(itself, buffer_height - 0x1f)
    005024da  a position further left than the line height is doubled
              (`SUB ECX,EAX / JNS`); then FUN_004f6300 (`renderer_rect_mode`,
              names.tsv:1701) draws the box from six words and two registers, and
              FUN_00501a80 draws the text from four words with the clamped width
              in EAX

src-frontier.md:116 describes it as "a text box kept on screen (clamped to the
buffer size, 0x1f from the bottom)", and `XrefsTo 0x502480` lists one call site.
What those two clamps do when the buffer is narrower than the text is what this
reads.

## The oracle

Every callee is hooked at its entry: the width query answers from the case, the
buffer-size query writes two values through the addresses it was handed and
records what it was given, and the two draws record each word with both register
arguments. The observables are therefore the ordered calls with their arguments —
which is where the clamps show — over a control, a font table entry and a buffer
the case picks. Eleven fixed cases cover a box that fits, one whose width the buffer clamps, one
whose position is clamped from below, a negative width, a buffer narrower than its
text, the doubling on both sides of its test, a position past the bottom clamp by
more than the margin, another font index, a negative buffer width — which an
unsigned comparison would read as a wide one — and a position that only that other
word puts under the line height. Random cases draw buffer sizes, text
widths and positions around those bounds. `--mutation-check`
plants twelve model defects and requires a run to catch one:
`the_width_clamp_is_unsigned`, `the_width_clamp_ignores_the_text`,
`the_bottom_clamp_forgets_its_margin`, `the_bottom_clamp_is_unsigned`,
`the_doubling_test_keeps_its_sign`, `the_doubling_reads_another_field`,
`the_box_takes_the_position_before_the_two_plus`, `the_boxes_right_edge_moves_with_its_left`,
`the_text_draw_takes_the_original_position`, `the_colour_argument_is_another_number`,
`the_line_height_comes_from_another_byte_of_the_font` and
`the_width_query_handed_another_register`.

d2d has its own frontend boxes (`components/font/text_box.hpp`), but nothing of
this clamping is ported: the original keeps a hint off the buffer's bottom edge,
and the port draws a row wherever it places it (not compared). Run it with `cd
tools/emu && ./.venv/bin/python hint_box_draw.py --exe /path/to/game.exe`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x502480            # hint_box_draw: ECX a text control, EDX its width, four stack words, RET 0x10
TEXT_WIDTH = 0x501840      # text_width_widest_line: the control in ECX and EAX, one forwarded stack word
BUFFER_SIZE = 0x4F59B0     # renderer_buffer_size: two stack addresses it writes through
RECT_MODE = 0x4F6300       # renderer_rect_mode: six words plus ECX and EDX
DRAW_TEXT = 0x501A80       # the font's text draw: four words plus a width in EAX
FONT_TABLE = 0x841DB0      # one pointer per font, at font * 20 (font * 5 dwords)
CURRENT_FONT = 0x72DFFC    # DAT_0072dffc: the font index those pointers come from
FONT_SIZE = 0x40           # a stand-in font record; its byte +0xa is the line height
BOTTOM_MARGIN = 0x1F       # the buffer's bottom edge this box stays above
COLOUR = 1                 # the constant handed the text draw as its last word
CALL_LIMIT = 4000


class CaseFailure(RuntimeError):
    """A run could not produce its events."""


def _u32(value):
    return value & 0xFFFFFFFF


def s32(value):
    plain = _u32(value)
    return plain - 0x1_0000_0000 if plain >> 31 else plain


class Rig:
    """Runs FUN_00502480 on game.exe with each callee recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.text_width = 0            # what the width query answers this run
        self.buffer = (0, 0)           # and the buffer size the next query writes through its addresses
        self.line_height = FONT_SIZE   # the byte at +0xa of the font record

    def install(self):
        machine = self.machine

        def width(e):
            self.events.append(("width", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EAX),
                                machine.arg(0)))
            return self.text_width

        def buffer_size(e):
            size_at, room_at = machine.arg(0), machine.arg(1)      # the second address comes back in ECX too
            self.events.append(("buffer", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                                room_at, size_at))
            machine.w32(size_at, self.buffer[0])       # the width clamp reads this one
            machine.w32(room_at, self.buffer[1])
            return 0

        def rect(e):
            words = tuple(machine.arg(index) for index in range(6))
            self.events.append(("rect", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), words))
            return 0

        def text(e):
            words = tuple(machine.arg(index) for index in range(4))
            self.events.append(("text", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EAX), words))
            return 0

        machine.hook(TEXT_WIDTH, width, 1)
        machine.hook(BUFFER_SIZE, buffer_size, 2)
        machine.hook(RECT_MODE, rect, 6)
        machine.hook(DRAW_TEXT, text, 4)

    def run(self, case):
        """Point the font table at this case's record, call the function, hand back its events."""
        machine = self.machine
        record = _u32(machine.alloc(FONT_SIZE))
        for offset in range(0, FONT_SIZE, 4):
            machine.w32(record + offset, 0x1010_1010)
        machine.w32(record + 0xA, case["line_height"])
        machine.w32(CURRENT_FONT, case["font"])
        machine.w32(FONT_TABLE + case["font"] * 20, record)

        self.events.clear()
        self.text_width = case["text_width"]
        self.buffer = (_u32(case["buffer_width"]), _u32(case["buffer_height"]))    # ECX's address takes the width
        machine.call(FUNC, case["top"], case["colour_slot"], case["right_word"], case["last_word"],
                     ecx=case["control"], edx=case["width"], regs={"edi": case["forwarded"]}, limit=CALL_LIMIT)
        if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"FUN_{FUNC:08x} did not return within the budget")
        return list(self.events)


def make_case(rng):
    return {"control": 0x2000_0000 + rng.randrange(0x1000), "width": rng.choice((rng.randrange(64), -5, 0)),
            "top": rng.choice((rng.randrange(0x200), rng.randrange(-40, 8))),
            "colour_slot": rng.getrandbits(16), "right_word": rng.getrandbits(32), "last_word": rng.getrandbits(32),
            "forwarded": rng.getrandbits(32), "text_width": rng.choice((0, rng.randrange(0x100), 0xFFFF_FFC0)),
            "buffer_height": rng.choice((0x2_0000, 0x60, 48, -5)), "buffer_width": rng.getrandbits(32),
            "line_height": rng.choice((FONT_SIZE, 1, 0x40, 0xFFFF_FFE0)), "font": rng.randrange(4)}


def fixed_cases():
    """Cases whose arguments make one model defect show."""

    def case(**overrides):
        base = {"control": 0x2000_0000, "width": 40, "top": 100, "colour_slot": 3, "right_word": 7,
                "last_word": 9, "forwarded": 0x1234_5678, "text_width": 12, "buffer_height": 0x2_0000,
                "buffer_width": 0x4000, "line_height": FONT_SIZE, "font": 2}
        base.update(overrides)
        return base

    return [
        case(),                                       # a box that fits: neither clamp bites
        case(width=2),                                # the width clamped to what is left of the buffer
        case(top=-40),                                # the position clamped from below
        case(width=-5),                               # a negative width argument
        case(text_width=0x4000, buffer_width=0x4000),  # the buffer narrower than its text: that goes negative
        case(line_height=1, top=-3),                  # the doubling on one side of its test
        case(line_height=8, top=-2),                   # and on the other
        case(top=0x2_0000 - BOTTOM_MARGIN + 3),       # a position past the bottom clamp by more than the margin
        case(font=1, line_height=4),                   # another entry of the font table carries the height
        case(buffer_width=-8),                          # a buffer that narrow reads wide when unsigned
        case(top=63, line_height=20, colour_slot=300),   # a position above the line height but below that word
    ]


def derive(case, claim=None):
    """The numbers this function works out, with one planted defect applied."""
    text_width = s32(case["text_width"])
    total = s32(_u32(text_width + s32(case["width"])))     # the width and the text's own, as the ADD leaves it
    room = s32(case["buffer_width"])
    if claim == "the_width_clamp_is_unsigned":
        width = (_u32(room) - _u32(text_width)) if _u32(total) > _u32(room) else _u32(case["width"])
    elif claim == "the_width_clamp_ignores_the_text":
        width = (room - text_width) if s32(case["width"]) > room else s32(case["width"])
    else:
        width = (room - text_width) if total > room else s32(case["width"])

    position = s32(case["top"]) + 2
    if claim == "the_box_takes_the_position_before_the_two_plus":
        position = s32(case["top"])
    margin = 0 if claim == "the_bottom_clamp_forgets_its_margin" else BOTTOM_MARGIN
    floor = s32(case["buffer_height"]) - margin
    if claim == "the_bottom_clamp_is_unsigned":
        position = min(_u32(position), _u32(floor))
    elif position > floor:
        position = floor

    line_height = (_u32(case["line_height"]) >> (8 if claim == "the_line_height_comes_from_another_byte_of_the_font"
                                          else 0)) & 0xFF      # MOVZX of the font record's byte, so never negative
    other = s32(case["colour_slot"]) if claim == "the_doubling_reads_another_field" else line_height
    difference = position - other
    doubles = (difference >= 0) if claim == "the_doubling_test_keeps_its_sign" else (difference < 0)
    if doubles:
        position = _u32(position + position)

    box_top = _u32(position - line_height)
    right_edge = (_u32(_u32(position) + width) if claim == "the_boxes_right_edge_moves_with_its_left"
                  else _u32(width + text_width))
    drawn_y = (_u32(_u32(case["top"]) + 2) if claim == "the_text_draw_takes_the_original_position"
               else _u32(position - 2))
    return width, position, box_top, right_edge, drawn_y


def model(case, frame, claim=None):
    """The ordered calls with what they are handed."""
    control = _u32(case["control"])
    text_width = s32(case["text_width"])
    room_at, size_at = frame
    line_byte = _u32(case["line_height"]) & 0xFF
    if claim == "the_line_height_comes_from_another_byte_of_the_font":
        line_byte = (_u32(case["line_height"]) >> 8) & 0xFF

    width, position, box_top, right_edge, drawn_y = derive(case, claim)
    colour = 0x2 if claim == "the_colour_argument_is_another_number" else COLOUR
    handed = _u32(case["right_word"]) if claim == "the_width_query_handed_another_register" else control

    events = [("width", control, handed, _u32(case["forwarded"])),
              ("buffer", size_at, line_byte, room_at, size_at),
              ("rect", box_top, right_edge,
               (_u32(width), box_top, right_edge, _u32(position), _u32(case["colour_slot"]),
                _u32(case["right_word"]))),
              ("text", control, _u32(width), (drawn_y, _u32(text_width), _u32(case["last_word"]), colour))]
    return events


def check(rig, case, claim):
    """Runs one case; the model reads the frame addresses that run used."""
    got = rig.run(case)
    room_at, size_at = _frame_of(got)
    want = model(case, (room_at, size_at), claim)
    if got != want:
        return (f"width={s32(case['width'])} top={s32(case['top'])} text={s32(case['text_width'])} "
                f"buffer=({s32(case['buffer_height'])},{s32(case['buffer_width'])}): "
                f"did {got} where the model says {want}")
    return None


def _frame_of(events):
    """The two frame addresses the buffer-size query was handed, from a run's own record."""
    for event in events:
        if event[0] == "buffer":
            return event[3], event[4]
    raise CaseFailure("the buffer-size query never ran")


MUTATIONS = ("the_width_clamp_is_unsigned", "the_width_clamp_ignores_the_text",
             "the_bottom_clamp_forgets_its_margin", "the_bottom_clamp_is_unsigned",
             "the_doubling_test_keeps_its_sign", "the_doubling_reads_another_field",
             "the_box_takes_the_position_before_the_two_plus", "the_boxes_right_edge_moves_with_its_left",
             "the_text_draw_takes_the_original_position", "the_colour_argument_is_another_number",
             "the_line_height_comes_from_another_byte_of_the_font",
             "the_width_query_handed_another_register")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()
    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    def run(claim):
        for index, case in enumerate(cases):
            try:
                difference = check(rig, case, claim)
            except CaseFailure as err:
                return f"case {index}: {err}"
            if difference:
                return f"case {index}: {difference}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} (hint_box_draw, {len(fixed)} of them fixed)")

    if not args.mutation_check:
        return
    for mutation in MUTATIONS:
        caught = run(mutation)
        if not caught:
            raise SystemExit(f"FAIL mutation {mutation} was not caught")
        print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:150]}")
    print(f"ok: {len(MUTATIONS)} mutations for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()