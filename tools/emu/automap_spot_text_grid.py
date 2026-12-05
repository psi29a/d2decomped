# SPDX-License-Identifier: GPL-3.0-or-late
"""FUN_0045b4f0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python automap_spot_text_grid.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045b4f0

`FUN_0045b4f0` (`0x45b4f0..0x45b5e3`, 244 bytes) takes one word on the stack,
cleaned by its `ret 4`, and draws a box outline plus a debug text on a grid of
spots:

    PUSH EBP ; MOV EBP,ESP ; MOV ECX,[EBP+8] ; SUB ESP,0x38
    PUSH EDI ; LEA EAX,[EBP-0x38] ; PUSH EAX ; PUSH ECX
    CALL 0x00619730                 ; the room's rect, ret 8, four dwords written
    MOV EDX,[EBP-0x34] ; MOV EAX,[EBP-0x2c]
    LEA EDI,[EDX+2] ; LEA ECX,[EAX+EDX*1+0x5] ; CMP EDI,ECX ; JGE end
    PUSH EBX ; LEA EAX,[EAX+ECX*0x1+0x5] ; PUSH ESI   (once, before the first pass)
    LEA ESI,[ECX+0x3]               ; the inner counter starts at rect[0] + 3
    ...

The rect's four dwords drive two nested counters, each stepping by 5 and each
tested with a signed `JGE`: the outer one from `rect[4] + 2` up to
`rect[4] + rect[12] + 5`, the inner one from `rect[0] + 3` up to
`rect[0] + rect[8] + 5`. The inner loop restarts on each pass of the outer one
(its back edge lands on `LEA ESI,[ECX+3]` with `ECX` still `rect[0]`). Per pair of
counters the body runs

    MOV ECX,[EBP+8] ; PUSH EDI ; PUSH ESI ; PUSH ECX
    CALL 0x0061b130                 ; the spot's area id, ret 0xc, EBX keeps it
    MOV [EBP-4],ESI ; MOV [EBP-8],EDI
    CALL 0x00643260                 ; the two spots in world pixels, ret 8
    <x = [EBP-4] less DAT_007a520c, y = [EBP-8] less DAT_007a5208>
    CALL 0x004f6280                 ; renderer_rect_outline on x-0x10, y, x+0x10,
                                    ;   y+0x10 with colour 0x46
    CALL 0x004f6890                 ; renderer_debug_text on x-7, y, 0x6d57bc, EBX

`0x4f6890` is the one callee whose words the caller cleans: the four pushed words
go back with `ADD ESP,0x10` at 0x45b5bb, so it is entered with 0 words to pop.

The four rect dwords, the two pixel coordinates, the area id and the three answers
the caller does not use all come from hooked callees, so each hook answers a fresh
per-case value and the model repeats it. What a case shows is the hook events (the
ESP each callee is entered at, its arguments, the two slots `0x643260` reads before
it answers and the four box dwords), the stack from `EBP-0x50` to `EBP+0x10` (the
return words, the pushed words, the rect, the box and the two locals) with a guard
band under it, the room block the pointer aims at, the `DAT_007a5208` /
`DAT_007a520c` block with a guard on each side, and `EAX`, `ECX`, `EDX`, `EBX`,
`ESI`, `EDI`, `EBP`, `ESP`, `EIP == emu.RET_MAGIC`.

At the return `EAX` is `rect[12]` when the outer test sends the function past the
loops and `rect[0] + rect[8] + 5` when it runs them; `ECX` is `rect[0]`, `EDX`
`rect[4]`; `EBX`, `ESI` and `EDI` come back from their `POP` as they went in.

The fixed cases take the counters over 0 and over their signed bounds, with 0, 1, 2
and 3 passes and both arms of both tests; the random cases draw the counters' bases
from anywhere in 32 bits and keep the trip counts at or under 12 so the model stays
small. `--mutation-check` plants one defect at a time in the model, and
`MUTATIONS` lists them.

`d2d` keeps its own automap drawing (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x45B4F0
CALL_RECT = 0x619730                      # the room's rect, ret 8
CALL_AREA = 0x61B130                      # a spot's area id, ret 0xc
CALL_PIXELS = 0x643260                    # two spots in world pixels, ret 8
CALL_OUTLINE = 0x4F6280                   # renderer_rect_outline, ret 8
CALL_TEXT = 0x4F6890                      # renderer_debug_text, plain RET
TEXT_STRING = 0x6D57BC                    # the debug text's format word
OUTLINE_COLOR = 0x46
RET_RECT, RET_AREA = 0x45B504, 0x45B53B   # the words the first two CALLs push
RET_PIXELS, RET_OUTLINE, RET_TEXT = 0x45B550, 0x45B582, 0x45B5AE
ORIGIN_Y, ORIGIN_X = 0x7A5208, 0x7A520C   # adjacent dwords: the screen's y, then x
ROOM_BASE = emu.HEAP                      # the bump allocator's first block is mapped
ROOM_BYTES, ROOM_AT = 0x80, 0x20          # its size and where the room pointer aims
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                   # RET_MAGIC plus the one stack word
EBP = ENTRY_ESP - 4                       # PUSH EBP ; MOV EBP,ESP
ESP_AFTER_RET = ENTRY_ESP + 8             # the return word popped, then `ret 4`
GUARD = 0x40                              # bytes under the stack frame nothing may touch
ORIGIN_GUARD = 0x40
LOW_ORIGIN = ORIGIN_Y - ORIGIN_GUARD
ORIGIN_BLOCK = ORIGIN_GUARD + 8 + ORIGIN_GUARD
FRAME_BASE = EBP - 0x60                   # the deepest word the body writes
BELOW_SPAN, FRAME_SPAN = GUARD, 0x70      # the guard band, then FRAME_BASE up to EBP+0x10
STACK_BASE = FRAME_BASE - BELOW_SPAN
HOOK_RECT = EBP - 0x48 - ENTRY_ESP        # the ESP each callee is entered at, less ENTRY_ESP
HOOK_AREA = EBP - 0x54 - ENTRY_ESP        # the two saved registers sit under the body
HOOK_PIXELS = EBP - 0x50 - ENTRY_ESP
HOOK_OUTLINE = EBP - 0x50 - ENTRY_ESP
HOOK_TEXT = EBP - 0x58 - ENTRY_ESP
WORD = 0xFFFFFFFF
TRIP_LIMIT = 12                           # largest trip count a case may ask for
CALL_LIMIT = 200000


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def put(data, offset, value, width=4):
    """One little-endian word (width 2) or dword (width 4) at offset of an image."""
    data[offset:offset + width] = struct.pack('<I' if width == 4 else '<H',
                                              value & (WORD if width == 4 else 0xFFFF))


def mask(value):
    return value & WORD


def signed(value):
    return value - 0x100000000 if value >= 0x80000000 else value


def trips(start, end):
    """How many times a counter stepping by 5 runs from start while signed(start) <
    signed(end); over TRIP_LIMIT comes back as TRIP_LIMIT + 1."""
    count, value = 0, mask(start)
    while signed(value) < signed(end):
        value = mask(value + 5)
        count += 1
        if count > TRIP_LIMIT:
            return TRIP_LIMIT + 1
    return count


def outer_trips(case):
    """The passes of the outer loop: rect[4] + 2 up to rect[4] + rect[12] + 5."""
    (_room, rect, _oy, _ox, _px, _py, _answers, _seed) = case
    return trips(mask(rect[1] + 2), mask(rect[1] + rect[3] + 5))


def inner_trips(case):
    """The spots of one pass: rect[0] + 3 up to rect[0] + rect[8] + 5."""
    (_room, rect, _oy, _ox, _px, _py, _answers, _seed) = case
    return trips(mask(rect[0] + 3), mask(rect[0] + rect[2] + 5))


class Rig:
    """One emulator; each case refills the origins' block, the room block and the
    stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = None
        self.values = None
        self.machine.hook(CALL_RECT, self.on_rect, 2)
        self.machine.hook(CALL_AREA, self.on_area, 3)
        self.machine.hook(CALL_PIXELS, self.on_pixels, 2)
        self.machine.hook(CALL_OUTLINE, self.on_outline, 2)
        self.machine.hook(CALL_TEXT, self.on_text, 0)

    def esp(self):
        return self.machine.mu.reg_read(UC_X86_REG_ESP)

    def on_rect(self, e):
        """0x619730: the room argument and the rect it fills with the case's four
        dwords; its answer is not read by the caller."""
        machine = self.machine
        rect = machine.arg(1)
        for index, value in enumerate(self.values["rect"]):
            machine.w32(rect + 4 * index, value)
        self.events.append(("rect", self.esp() - ENTRY_ESP, machine.arg(0) - ENTRY_ESP,
                            rect - ENTRY_ESP, tuple(self.values["rect"])))
        return self.values["rect_answer"]

    def on_area(self, e):
        """0x61b130: the room, the inner counter and the outer counter; its answer
        goes to EBX and on to the debug text."""
        machine = self.machine
        self.events.append(("area", self.esp() - ENTRY_ESP, machine.arg(0) - ENTRY_ESP,
                            machine.arg(1), machine.arg(2)))
        return self.values["area"]

    def on_pixels(self, e):
        """0x643260: the two slots the caller filled with the counters, which it
        reads before answering the two world-pixel coordinates."""
        machine = self.machine
        first, second = machine.arg(0), machine.arg(1)
        self.events.append(("pixels", self.esp() - ENTRY_ESP, first - ENTRY_ESP,
                            second - ENTRY_ESP, machine.r32(first), machine.r32(second)))
        machine.w32(first, self.values["px"])
        machine.w32(second, self.values["py"])
        return self.values["pixels_answer"]

    def on_outline(self, e):
        """renderer_rect_outline: the box pointer, its four dwords, the colour."""
        machine = self.machine
        box = machine.arg(0)
        self.events.append(("outline", self.esp() - ENTRY_ESP, box - ENTRY_ESP,
                            tuple(machine.r32(box + i) for i in (0, 4, 8, 0xC)),
                            machine.arg(1)))
        return self.values["outline"]

    def on_text(self, e):
        """renderer_debug_text: x - 7, y, the format word and the area id; the
        caller cleans its four words, so nothing is popped here."""
        machine = self.machine
        self.events.append(("text", self.esp() - ENTRY_ESP, machine.arg(0), machine.arg(1),
                            machine.arg(2), machine.arg(3)))
        return self.values["text"]

    def run(self, case):
        """(room, rect, origins, pixels, answers, seed): fill the memory, call the
        function, return what it did and left behind."""
        machine = self.machine
        mu = machine.mu
        (room, rect, origin_y, origin_x, px, py, answers, seed) = case
        self.events = []
        self.values = {"rect": tuple(rect), "px": px, "py": py, "area": answers[0],
                       "outline": answers[1], "text": answers[2],
                       "rect_answer": answers[3], "pixels_answer": answers[4]}
        mu.mem_write(LOW_ORIGIN, pattern(ORIGIN_BLOCK, (seed + 3) & 0x7F))
        machine.w32(ORIGIN_Y, origin_y)
        machine.w32(ORIGIN_X, origin_x)
        mu.mem_write(ROOM_BASE, pattern(ROOM_BYTES, (seed + 5) & 0x7F))
        mu.mem_write(STACK_BASE, pattern(BELOW_SPAN + FRAME_SPAN, (seed + 1) & 0x7F))
        machine.call(ADDR, room, limit=CALL_LIMIT)
        return {
            "events": list(self.events),
            "stack_below": bytes(machine.read(STACK_BASE, BELOW_SPAN)),
            "frame": bytes(machine.read(FRAME_BASE, FRAME_SPAN)),
            "room": bytes(machine.read(ROOM_BASE, ROOM_BYTES)),
            "origins": bytes(machine.read(LOW_ORIGIN, ORIGIN_BLOCK)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def box_of(case, mutation=None):
    """x and y: the pixel coordinates the caller answered less the screen's x and y
    origin."""
    (_room, _rect, origin_y, origin_x, px, py, _answers, _seed) = case
    if mutation == "origins_swapped":
        return mask(py - origin_x), mask(px - origin_y)
    if mutation == "origin_y_dropped":
        return mask(px - origin_x), py
    if mutation == "pixel_values_swapped":
        return mask(py - origin_y), mask(px - origin_x)
    return mask(px - origin_x), mask(py - origin_y)


def prologue_writes(case, mutation=None):
    """The words the frame holds before the loops: the saved EDI, the rect
    argument's pointer and word, the rect call's return word, and the four rect
    dwords its callee writes."""
    (room, rect, _oy, _ox, _px, _py, _answers, _seed) = case
    writes = [(-0x3C, 0), (-0x40, EBP - 0x38), (-0x44, mask(room)), (-0x48, RET_RECT),
              (-0x38, rect[0]), (-0x34, rect[1]), (-0x30, rect[2]), (-0x2C, rect[3])]
    drops = {"rect_word_dropped": -0x30, "rect_pointer_dropped": -0x40,
             "rect_call_word_dropped": -0x48, "saved_edi_dropped": -0x3C}
    if mutation in drops:
        writes = [w for w in writes if w[0] != drops[mutation]]
    if mutation == "rect_word_swapped":
        swapped = {-0x38: rect[1], -0x34: rect[0]}
        writes = [(offset, swapped.get(offset, value)) for offset, value in writes]
    if mutation == "rect_word_off_by_four":
        writes = [(offset, value + 4 if offset == -0x34 else value)
                  for offset, value in writes]
    return writes


def body_writes(case, inner, outer, mutation=None):
    """The words one pass of the body writes, in program order: the three call
    arguments and the return word, the two slots 0x643260 answers, the box, the
    four debug text arguments and the two locals the body stores at the end. The
    saved EBX and ESI sit just below them, so the body works 8 lower than the
    rect call does."""
    (room, _rect, _oy, _ox, _px, _py, answers, _seed) = case
    x, y = box_of(case, mutation)
    writes = [(-0x48, mask(outer)), (-0x4C, mask(inner)), (-0x50, mask(room)),
              (-0x54, RET_AREA),
              (-0x48, EBP - 8), (-0x4C, EBP - 4), (-0x50, RET_PIXELS),
              (-4, mask(x)), (-8, mask(y)),
              (-0x10, mask(x + 0x10)), (-0x14, mask(y)),
              (-0x48, OUTLINE_COLOR),
              (-0x4C, EBP - 0x18), (-0x50, RET_OUTLINE),
              (-0x18, mask(x - 0x10) if mutation != "box_left_off_by_four"
               else mask(x - 0xC)),
              (-0xC, mask(y + 0x10)),
              (-0x48, mask(answers[0])), (-0x4C, TEXT_STRING), (-0x50, mask(y)),
              (-0x54, mask(x - 7) if mutation != "text_x_off_by_one" else mask(x - 8)),
              (-0x58, RET_TEXT), (-4, mask(x - 7)), (-8, mask(y))]
    if mutation == "text_argument_dropped":
        writes = [w for w in writes if w != (-0x4C, TEXT_STRING)]
    return writes


def events_model(case, mutation=None):
    """The hook events, in the order the function raises them: the rect callee
    once, then per pass and per spot the area id, the pixel call, the box outline
    and the debug text."""
    (room, rect, _oy, _ox, _px, _py, answers, _seed) = case
    (x, y) = box_of(case, mutation)
    shift = 4 if mutation == "hook_esp_wrong" else 0
    events = []
    if mutation != "rect_hook_skipped":
        events.append(("rect", HOOK_RECT + shift, mask(room) - ENTRY_ESP,
                       (EBP - 0x38) - ENTRY_ESP, tuple(rect)))
    if mutation != "area_hook_skipped":
        for outer_pass in range(outer_trips(case)):
            outer = mask(rect[1] + 2 + 5 * outer_pass)
            for step in range(inner_trips(case)):
                inner = mask(rect[0] + 3 + 5 * step)
                events.append(("area", HOOK_AREA + shift, mask(room) - ENTRY_ESP,
                               inner, outer))
                events.append(("pixels", HOOK_PIXELS + shift, (EBP - 4) - ENTRY_ESP,
                               (EBP - 8) - ENTRY_ESP, inner, outer))
                box = (mask(x - 0x10), mask(y), mask(x + 0x10), mask(y + 0x10))
                if mutation == "box_order_swapped":
                    box = (box[1], box[0], box[3], box[2])
                events.append(("outline", HOOK_OUTLINE + shift,
                               (EBP - 0x18 if mutation != "box_pointer_wrong"
                                else EBP - 0x14) - ENTRY_ESP,
                               box,
                               OUTLINE_COLOR if mutation != "outline_color_wrong" else 0x6D))
                events.append(("text", HOOK_TEXT + shift,
                               mask(x - 7) if mutation != "text_x_event_wrong"
                               else mask(x - 8),
                               mask(y), TEXT_STRING,
                               answers[0] if mutation != "text_event_area_wrong"
                               else answers[1]))
    return events


def stack_image(case, mutation=None):
    """The stack: the guard band under the frame, then EBP-0x50 up to EBP+0x10 -
    the return words, the pushed words, the rect, the box, the two locals, the
    saved EBP, RET_MAGIC and the caller's word. The saved EBX and ESI stay down
    across the whole of the loops, so the body's words sit 8 under the rect
    call's."""
    (room, rect, _oy, _ox, _px, _py, _answers, seed) = case
    data = bytearray(pattern(BELOW_SPAN + FRAME_SPAN, (seed + 1) & 0x7F))
    writes = prologue_writes(case, mutation)
    if outer_trips(case):
        if mutation != "pushes_dropped":
            writes += [(-0x40, 0), (-0x44, 0)]
        for outer_pass in range(outer_trips(case)):
            outer = mask(rect[1] + 2 + 5 * outer_pass)
            for step in range(inner_trips(case)):
                inner = mask(rect[0] + 3 + 5 * step)
                writes += body_writes(case, inner, outer, mutation)
    writes += [(0, 0), (4, emu.RET_MAGIC), (8, mask(room))]
    if mutation == "below_guard_written":
        put(data, BELOW_SPAN // 2, 0)
    if mutation == "frame_top_written":
        put(data, BELOW_SPAN + FRAME_SPAN - 4, 0)
    for offset, value in writes:
        index = BELOW_SPAN + 0x60 + offset
        if 0 <= index < len(data):
            put(data, index, value)
    return {"stack_below": bytes(data[:BELOW_SPAN]),
            "frame": bytes(data[BELOW_SPAN:])}


def room_image(case, mutation=None):
    """The room block: the pattern only, the function passes its pointer and writes
    through nothing."""
    (_room, _rect, _oy, _ox, _px, _py, _answers, seed) = case
    data = bytearray(pattern(ROOM_BYTES, (seed + 5) & 0x7F))
    if mutation == "room_written":
        put(data, ROOM_AT, 0)
    return bytes(data)


def origins_image(case, mutation=None):
    """The DAT_007a5208 / DAT_007a520c block: the pattern with the two origins,
    which the function only reads."""
    (_room, _rect, origin_y, origin_x, _px, _py, _answers, seed) = case
    data = bytearray(pattern(ORIGIN_BLOCK, (seed + 3) & 0x7F))
    put(data, ORIGIN_GUARD, origin_y)
    put(data, ORIGIN_GUARD + 4, origin_x)
    if mutation == "origin_guard_written":
        put(data, ORIGIN_GUARD // 2, 0)
    if mutation == "origin_written":
        put(data, ORIGIN_GUARD + 8, 0)
    return bytes(data)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    (_room, rect, _oy, _ox, px, _py, _answers, _seed) = case
    ran = outer_trips(case)
    if ran:
        eax = mask(rect[0] + rect[2] + 5)
        ecx, edx = rect[0], rect[1]
        esi = 0                       # POP ESI at the end restores the saved ESI
        if mutation == "eax_is_rect_end":
            eax = rect[3]
        elif mutation == "eax_is_pixels":
            eax = px
        elif mutation == "ecx_is_room":
            ecx = case[0]
        elif mutation == "edx_is_rect8":
            edx = rect[2]
        elif mutation == "esi_is_bound":
            esi = mask(rect[1] + rect[3] + 5)
    else:
        eax = mask(rect[3])
        ecx = mask(rect[1] + rect[3] + 5)
        edx = mask(rect[1])
        esi = 0                       # no POP ESI on this path, and nothing set it
        if mutation == "esi_is_rect_end":
            esi = rect[3]
    return dict({"events": events_model(case, mutation),
                 "room": room_image(case, mutation),
                 "origins": origins_image(case, mutation),
                 "eax": eax, "ecx": mask(ecx), "edx": mask(edx),
                 "ebx": answers_or_zero(case, mutation), "esi": mask(esi),
                 "edi": 0 if mutation != "edi_is_area" else case[6][0], "ebp": 0,
                 "esp": ESP_AFTER_RET + (4 if mutation == "esp_off_by_four" else 0),
                 "eip": emu.RET_MAGIC}, **stack_image(case, mutation))


def answers_or_zero(case, mutation):
    return case[6][0] if mutation == "ebx_is_area" else 0


MUTATIONS = ("rect_word_dropped", "rect_pointer_dropped", "rect_call_word_dropped",
             "saved_edi_dropped", "rect_word_swapped", "rect_word_off_by_four",
             "pushes_dropped", "pixel_values_swapped", "outline_color_wrong",
             "box_left_off_by_four", "text_x_off_by_one", "text_argument_dropped",
             "box_order_swapped", "box_pointer_wrong", "hook_esp_wrong",
             "rect_hook_skipped", "area_hook_skipped",
             "text_x_event_wrong", "text_event_area_wrong", "origins_swapped",
             "origin_y_dropped", "below_guard_written", "frame_top_written",
             "room_written", "origin_guard_written", "origin_written",
             "eax_is_rect_end", "eax_is_pixels", "ecx_is_room", "edx_is_rect8",
             "esi_is_bound", "esi_is_rect_end", "ebx_is_area", "edi_is_area",
             "esp_off_by_four")
OBSERVABLES = ("events", "stack_below", "frame", "room", "origins", "eax", "ecx",
               "edx", "ebx", "esi", "edi", "ebp", "esp")


def describe(key, got, want):
    if key in ("stack_below", "frame", "room", "origins"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def fixed_cases():
    """The counters over 0 and over their signed bounds, with 0, 1, 2 and 3 passes
    and both arms of both tests."""
    return [
        (0x1000, (0x100, 0x200, 8, 13), 0x100, 0x100, 0x300, 0x500,
         (0x11111111, 0x22222222, 0x33333333, 0x44444444, 0x55555555), 1),
        (0x2000, (0x400, 0x800, -3, 3), 0, 0xFFFFFFFF, 0x7FFFFFFF, 0x7FFFFFFF,
         (0x66666666, 0x77777777, 0x88888888, 0x99999999, 0xAAAAAAAA), 2),
        (0x3000, (0x500, 0x600, -3, 8), 0x10, 0x20, 0x500, 0x700,
         (0x12121212, 0x23232323, 0x34343434, 0x45454545, 0x56565656), 3),
        (0x4000, (0x600, 0x700, -3, -3), 0x80000000, 0x7FFFFFFF, 0, WORD,
         (0x67676767, 0x78787878, 0x89898989, 0x9A9A9A9A, 0xBBBBBBBB), 4),
        (0x5000, (0x7FFFFFF8, 0x80000000, 0x80000000, WORD), 0x7FFFFFFF, 0x80000000,
         0x7FFFFFFF, 0x80000000,
         (0xCCCCCCCC, 0xDDDDDDDD, 0xEEEEEEEE, 0x01010101, 0x02020202), 5),
        (0x6000, (WORD, 0x7FFFFFFF, 5, 5), 1, 1, 0x10, 0x20,
         (0x03030303, 0x04040404, 0x05050505, 0x06060606, 0x07070707), 6),
    ]


SMALL = (-8, -7, -6, -5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 0x7FFFFFFF,
         0x80000000, WORD, 0x7FFFFFF8)
PICKS = (0, 1, 0x10, 0x7FFFFFFF, 0x80000000, WORD)


def pick(rng):
    return rng.choice(PICKS) if rng.randrange(2) else rng.getrandbits(32)


def random_case(rng):
    """Random counter bases, rect words and origins; the trip counts stay at or
    under TRIP_LIMIT so the model stays small."""
    for _attempt in range(500):
        case = (pick(rng), (pick(rng), pick(rng), rng.choice(SMALL), rng.choice(SMALL)),
                pick(rng), pick(rng), pick(rng), pick(rng),
                tuple(rng.getrandbits(32) for _ in range(5)), rng.getrandbits(8))
        if max(outer_trips(case), inner_trips(case)) <= TRIP_LIMIT:
            return case
    return fixed_cases()[2]


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case[:2]!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{ADDR:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{ADDR:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases for FUN_{ADDR:08x} automap_spot_text_grid")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()