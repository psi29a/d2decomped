# SPDX-License-Identifier: GPL-3.0-or-late
"""FUN_0045b0b0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python automap_unit_rects.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045b0b0

`FUN_0045b0b0` (`0x45b0b0..0x45b196`, 221 bytes) takes a pointer in `ECX` and
draws what that pointer's list holds, `count` passes over it:

    PUSH EBP ; MOV EBP,ESP ; SUB ESP,0xc ; PUSH EBX ; PUSH EDI
    MOV EDI,ECX                       ; the pointer
    MOV [EBP-0x8],EDI
    PUSH &[EBP-0x4] ; PUSH &[EBP-0xc] ; PUSH EDI
    CALL 0x00619790                   ; ret 0xc: fills the two words it is given
    XOR EBX,EBX
    CMP dword ptr [EBP-0x4],EBX       ; the count 0x619790 wrote
    JBE 0x0045b191                    ; zero: the epilogue, without POP ESI
    PUSH ESI
  loop:                               ; 0x0045b0e0, EBX from 0 to count-1
    MOV ESI,[EDI+0x74]                ; the list head, read on each pass
    JZ  -> the count step
  body:                               ; 0x0045b0f0, ESI one node
    CALL 0x00620650(ESI) ; EDI = EAX - DAT_007a520c
    CALL 0x006206b0(ESI) ; EAX = EAX - DAT_007a5208
    0x004f6300(x, y, x + 4, y + 4, 0xff, 5)
    [ESI] == 5 and [ESI+0x54] then, over that chain ([EDI]+0x20 is the link):
      0x006206b0(ESI) ; 0x00620650(ESI) ; 0x004f6380(bx, by, [EDI] - DAT_007a520c,
                                                  [EDI+4] - DAT_007a5208, 0xff, 0xff)
    MOV ESI,[ESI+0xe8] ; JNZ -> the body ; else EDI = the pointer again

So the pass list is `this + 0x74`, walked by `+0xe8`, and a node whose `+0` dword
is 5 also draws one line per object of the chain at its `+0x54` (walked by
`+0x20`, those objects giving `+0` and `+4` as the far corner). `DAT_007a520c` and
`DAT_007a5208` are subtracted from the screen coordinates, and the function itself
stores nothing but the three frame words.

The five callees are hooked: `0x619790` (ret 0xc) writes the case's `other` word
at its second stack argument and its `count` word at its third and returns a word;
`0x620650`, `0x6206b0` (ret 4), `0x4f6300`, `0x4f6380` (ret 0x18) answer a fresh
per-case dword from `answer()`, which the model reads with the same slot and call
number. What a case shows is the hook events (name, the node or the arguments), the
frame region (`[ebp-0x4]` the count, `[ebp-0x8]` the pointer, `[ebp-0xc]` the
`other` word, the saved EBX/EDI/ESI and `RET_MAGIC`), the object block with a
guard on each side and the case's list written in it, the `DAT_007a5208`/`DAT_007a520c`
block with a guard, and `EAX`, `ECX`, `EDX`, `EBX`, `EBP`, `ESP`, `EIP == emu.RET_MAGIC`.

The fixed cases put the count at 0 (the `JBE` arm) and at 1, 2 and 3, with an empty
list, a list whose nodes are type 4, 5 and 6, a type-5 node with no chain and
chains of one and two objects, and with the two origins at 0 and 0x80000000.
`--mutation-check` plants one defect at a time in the model; `mutations()` lists them.

`d2d` draws its own automap (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x45B0B0
FILL, PATH_X, PATH_Y, RECT, LINE = 0x619790, 0x620650, 0x6206B0, 0x4F6300, 0x4F6380
ORIGIN_Y, ORIGIN_X = 0x7A5208, 0x7A520C     # adjacent dwords: the screen's y, then x
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4                 # RET_MAGIC at [ESP], no stack argument
ESP_AFTER_RET = ENTRY_ESP + 4           # the return word popped, no `ret n`
GUARD = 0x40                            # bytes on each side nothing may touch
LOW_ORIGIN = ORIGIN_Y - GUARD
ORIGIN_BLOCK = GUARD + 8 + GUARD
FRAME_SPAN = 0x20                       # the frame dwords that stay put: the saved ESI,
    # EDI and EBP, the three frame words, RET_MAGIC at the entry ESP. The words the
    # CALLs push between them are transient, so the ESP each hook is entered at is
    # an observable of its event instead.
OFF_ESI, OFF_EDI, OFF_EBX = 0x0, 0x4, 0x8
OFF_OTHER, OFF_THIS, OFF_COUNT, OFF_EBP, OFF_RET = 0xC, 0x10, 0x14, 0x18, 0x1C
FRAME_BASE = 0x1C                       # the saved ESI slot, that many bytes under ENTRY_ESP
GUARD_BELOW, GUARD_ABOVE = 0x60, 0x4    # the deepest CALL word sits at ENTRY_ESP-0x38
GUARD_SPAN = 0x20                       # bytes watched under and above the frame
FILL_ESP, X_ESP, RECT_ESP, INNER_Y_ESP, INNER_X_ESP, LINE_ESP = -0x28, -0x24, -0x38, -0x34, -0x38, -0x38
STACK_BASE = ENTRY_ESP - GUARD_BELOW
STACK_SPAN = GUARD_BELOW + GUARD_ABOVE + GUARD_SPAN
NODE, THIS_HEAD = 0x100, 0x74           # bytes per block, the list head in the pointer
KIND, CHILD_HEAD, CHAIN_LINK = 0x0, 0x54, 0xE8       # the node's fields
FAR_X, FAR_Y, FAR_LINK = 0x0, 0x4, 0x20              # the chain object's fields
MAX_NODES, MAX_CHILDREN = 5, 3           # the fixed cases list five nodes
OBJ_SIZE = NODE * (1 + MAX_NODES + MAX_NODES * MAX_CHILDREN)
WORD = 0xFFFFFFFF
CALL_LIMIT = 1000000


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def put(data, offset, value, width=4):
    """One little-endian word (width 2) or dword (width 4) at offset of an image."""
    data[offset:offset + width] = struct.pack('<I' if width == 4 else '<H',
                                              value & (WORD if width == 4 else 0xFFFF))


def mask(value):
    return value & WORD


def answer(case, slot, index):
    """A fresh per-case dword for one callee: mixed from the case's seed, the slot
    and the call number, so the model and the hooks read the same word without a
    log."""
    seed = case[4]
    return (seed * 0x9E3779B1 + slot * 0x85EBCA6B + index * 0xC2B2AE35
            + 0x13579BDF) & WORD


def node_offset(base, index):
    """Where the list's node sits inside the watched object block."""
    return NODE * (index + 1)


def node_at(base, index):
    return base + NODE * (index + 1)


def child_at(base, node_index, child_index):
    return base + NODE * (1 + MAX_NODES + node_index * MAX_CHILDREN + child_index)


def object_image(base, case):
    """The watched object region as the case sets it up: the pattern with the
    pointer's list written in it (the links are addresses, the blocks are NODE bytes
    apart). Nothing the function does changes it."""
    (_count, _other, _ox, _oy, seed, nodes) = case
    data = bytearray(pattern(2 * GUARD + OBJ_SIZE, seed & 0x7F))

    def slot(address):
        return GUARD + address - base

    put(data, slot(base) + THIS_HEAD, node_at(base, 0) if nodes else 0)
    for index, (kind, children) in enumerate(nodes):
        node = slot(node_at(base, index))
        put(data, node + KIND, kind)
        put(data, node + CHILD_HEAD, child_at(base, index, 0) if children else 0)
        put(data, node + CHAIN_LINK,
            node_at(base, index + 1) if index + 1 < len(nodes) else 0)
        for child_index, (far_x, far_y) in enumerate(children):
            child = slot(child_at(base, index, child_index))
            put(data, child + FAR_X, far_x)
            put(data, child + FAR_Y, far_y)
            put(data, child + FAR_LINK,
                child_at(base, index, child_index + 1) if child_index + 1 < len(children) else 0)
    return bytes(data)


class Rig:
    """One emulator; each case refills the object block, the origins' block and the
    stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = self.machine.alloc(OBJ_SIZE + 2 * GUARD) + GUARD
        self.events = None
        self.case = None
        self.calls = 0
        for address, handler, words in ((FILL, self.on_fill, 3), (PATH_X, self.on_x, 1),
                                        (PATH_Y, self.on_y, 1), (RECT, self.on_rect, 6),
                                        (LINE, self.on_line, 6)):
            self.machine.hook(address, handler, words)

    def esp(self):
        return self.machine.mu.reg_read(UC_X86_REG_ESP)

    def next(self, slot):
        """The answer for one callee at the current call number."""
        value = answer(self.case, slot, self.calls)
        self.calls += 1
        return value

    def on_fill(self, e):
        """0x619790: writes the case's `other` word and its count through the two
        pointers it is given, and answers a word."""
        machine = self.machine
        other = self.next(0)
        this, first, second = machine.arg(0), machine.arg(1), machine.arg(2)
        machine.w32(first, other)
        machine.w32(second, self.case[0])
        self.events.append(("fill", self.esp() - ENTRY_ESP, this - self.base,
                            first - ENTRY_ESP, second - ENTRY_ESP))
        return self.next(1)

    def on_x(self, e):
        node = self.machine.arg(0)
        value = self.next(1)
        self.events.append(("x", self.esp() - ENTRY_ESP, node - self.base, value))
        return value

    def on_y(self, e):
        node = self.machine.arg(0)
        value = self.next(2)
        self.events.append(("y", self.esp() - ENTRY_ESP, node - self.base, value))
        return value

    def on_rect(self, e):
        machine = self.machine
        args = tuple(machine.arg(i) for i in range(6))
        self.events.append(("rect", self.esp() - ENTRY_ESP) + args)
        return self.next(3)

    def on_line(self, e):
        machine = self.machine
        args = tuple(machine.arg(i) for i in range(6))
        self.events.append(("line", self.esp() - ENTRY_ESP) + args)
        return self.next(4)

    def run(self, case):
        """(count, other, origin y, origin x, seed, nodes): fill the memory, call the
        function, return what it did and left behind."""
        (count, other, origin_y, origin_x, seed, _nodes) = case
        machine = self.machine
        mu = machine.mu
        self.case, self.events, self.calls = case, [], 0
        mu.mem_write(self.base - GUARD, object_image(self.base, case))
        mu.mem_write(LOW_ORIGIN, pattern(ORIGIN_BLOCK, (seed + 3) & 0x7F))
        machine.w32(ORIGIN_Y, origin_y)
        machine.w32(ORIGIN_X, origin_x)
        mu.mem_write(STACK_BASE, pattern(STACK_SPAN, (seed + 1) & 0x7F))
        machine.call(ADDR, ecx=self.base, limit=CALL_LIMIT)
        return {
            "events": list(self.events),
            "frame": bytes(machine.read(STACK_BASE + GUARD_BELOW - FRAME_BASE, FRAME_SPAN)),
            "stack_below": bytes(machine.read(STACK_BASE, GUARD_SPAN)),
            "stack_above": bytes(machine.read(STACK_BASE + GUARD_BELOW + GUARD_ABOVE, GUARD_SPAN)),
            "object": bytes(machine.read(self.base - GUARD, 2 * GUARD + OBJ_SIZE)),
            "origins": bytes(machine.read(LOW_ORIGIN, ORIGIN_BLOCK)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def stack_image(case, base, mutation=None):
    """The three stack images: the frame dwords that stay put (RET_MAGIC at the entry
    ESP, the saved EBP, the count, the pointer, the `other` word and the saved
    EBX/EDI/ESI, which were zero on entry), and the guard bands under and above the
    frame that no CALL of the function reaches."""
    (count, _other, _oy, _ox, seed, _nodes) = case
    data = bytearray(pattern(STACK_SPAN, (seed + 1) & 0x7F))
    top = GUARD_BELOW - FRAME_BASE
    # the slot the loop's PUSH ESI writes once the count let it start; without that
    # push it still holds the pointer the fill call pushed there and popped
    esi = 0 if count and mutation != "saved_esi_dropped" else ENTRY_ESP - 8
    writes = [(top + OFF_RET, emu.RET_MAGIC), (top + OFF_EBP, 0), (top + OFF_COUNT, count),
              (top + OFF_THIS, base), (top + OFF_OTHER, answer(case, 0, 0)),
              (top + OFF_EBX, 0), (top + OFF_EDI, 0), (top + OFF_ESI, esi)]
    drops = {"count_word_dropped": OFF_COUNT, "this_word_dropped": OFF_THIS,
             "other_word_dropped": OFF_OTHER, "saved_ebx_dropped": OFF_EBX}
    if mutation in drops:
        writes = [w for w in writes if w[0] != top + drops[mutation]]
    if mutation == "count_off_by_one":
        writes = [(offset, value + 1 if offset == top + OFF_COUNT else value)
                  for offset, value in writes]
    if mutation == "below_guard_written":
        put(data, GUARD_SPAN // 2, 0)
    if mutation == "above_guard_written":
        put(data, GUARD_BELOW + GUARD_ABOVE + GUARD_SPAN // 2, 0)
    for offset, value in writes:
        put(data, offset, value)
    return {"frame": bytes(data[top:top + FRAME_SPAN]), "stack_below": bytes(data[:GUARD_SPAN]),
            "stack_above": bytes(data[GUARD_BELOW + GUARD_ABOVE:])}


def origins_image(case, mutation=None):
    """The DAT_007a5208 / DAT_007a520c block: the pattern with the two origins, which
    the function only reads."""
    (_count, _other, origin_y, origin_x, seed, _nodes) = case
    data = bytearray(pattern(ORIGIN_BLOCK, (seed + 3) & 0x7F))
    put(data, GUARD, origin_y)
    put(data, GUARD + 4, origin_x)
    if mutation == "origin_guard_written":
        put(data, GUARD // 2, 0)
    if mutation == "origin_written":
        put(data, GUARD + 4, origin_x ^ 1)           # a bit of the X origin flipped
    return bytes(data)


def object_image_after(base, case, mutation=None):
    """The watched object region after the call: the same image the case set up, since
    the function stores nothing in it. The two mutants claim a write it does not make.
    """
    data = bytearray(object_image(base, case))
    if mutation == "object_guard_written":
        put(data, GUARD // 2, 0)
    if mutation == "object_word_written":
        put(data, GUARD + THIS_HEAD, 0)
    return bytes(data)


def events_model(case, base, mutation=None):
    """The hook events: the fill on the two frame slots, then one pass per count over
    the list at the pointer's +0x74 (linked by +0xe8). Each node gives a rectangle at
    its screen position less the two origins, and while its +0 dword is 5 one line per
    object of its +0x54 chain (linked by +0x20)."""
    (count, _other, origin_y, origin_x, _seed, nodes) = case
    eax = answer(case, 1, 1)          # the fill's answer, while no node is drawn
    ecx = ENTRY_ESP - 0x10            # LEA ECX,[EBP-0xc], the fill call's second argument
    edx = 0
    this = -base if mutation == "fill_object_arg_zero" else 0       # arg 0 less the object
    events = [("fill", FILL_ESP + (4 if mutation == "fill_esp_off_by_four" else 0), this, -0x10, -8)]
    if mutation == "fill_pointers_swapped":
        events = [("fill", FILL_ESP, this, -8, -0x10)]
    elif mutation == "fill_event_dropped":
        events = []
    passes = {"count_zero_forced": 0, "count_always_one": 1}.get(mutation, count)
    if mutation == "passes_off_by_one":
        passes = max(0, count - 1)
    ox, oy = origin_x, origin_y
    if mutation == "origin_swapped":
        ox, oy = origin_y, origin_x
    if mutation == "origin_not_subtracted":
        ox = oy = 0
    key = 2
    for _pass in range(passes):
        for index in range(len(nodes)):
            kind, children = nodes[index]
            x_value = answer(case, 1, key); key += 1
            y_value = answer(case, 2, key); key += 1
            outer_esp = X_ESP - (4 if mutation == "x_esp_off_by_four" else 0)
            events.append(("x", outer_esp, node_offset(base, index), x_value))
            events.append(("y", outer_esp, node_offset(base, index), y_value))
            rect_key = key
            key += 1                       # the rectangle call's own answer word
            eax = answer(case, 3, rect_key)
            near_x = 0 if mutation == "x_answer_is_zero" else x_value
            near_y = 0 if mutation == "y_answer_is_zero" else y_value
            x, y = mask(near_x - ox), mask(near_y - oy)
            extra = 8 if mutation == "rect_corner_off_by_four" else 4
            rect = (x, y, mask(x + extra), mask(y + extra),
                    0xFE if mutation == "rect_colour_wrong" else 0xFF,
                    4 if mutation == "rect_kind_wrong" else 5)
            if mutation == "rect_args_swapped":
                rect = (rect[1], rect[0]) + rect[2:]
            events.append(("rect", RECT_ESP - (4 if mutation == "rect_esp_off_by_four" else 0)) + rect)
            ecx, edx = mask(x + 4), mask(y + 4)      # LEA ECX,[EDI+0x4] / LEA EDX,[EAX+0x4], 32 bits
            if mutation == "rect_registers_not_wrapped":
                ecx, edx = x + 4, y + 4              # bug: the corner registers kept past 32 bits
            drawn = kind == 5 and children
            if mutation == "child_kind_test_inverted":
                drawn = kind != 5 and children
            if drawn and mutation != "child_head_dropped":
                walk = children if mutation != "child_chain_not_walked" else children[:1]
                for far_x, far_y in walk:
                    ay_value = answer(case, 2, key); key += 1
                    ax_value = answer(case, 1, key); key += 1
                    events.append(("y", INNER_Y_ESP - (4 if mutation == "inner_y_esp_off_by_four" else 0), node_offset(base, index), ay_value))
                    events.append(("x", INNER_X_ESP - (4 if mutation == "inner_x_esp_off_by_four" else 0), node_offset(base, index), ax_value))
                    line_key = key
                    key += 1               # the line call's own answer word
                    eax = answer(case, 4, line_key)
                    line_x, line_y = mask(ax_value - ox), mask(ay_value - oy)
                    edx = mask(far_y - oy)           # the chain object's +0x4, less the origin
                    if mutation == "line_origin_swapped":
                        line_x, line_y = mask(ax_value - oy), mask(ay_value - ox)
                    if mutation == "line_near_swapped":
                        line_x, line_y = line_y, line_x
                    if mutation == "child_fields_swapped":
                        far_x, far_y = far_y, far_x
                    events.append(("line", LINE_ESP - (4 if mutation == "line_esp_off_by_four" else 0), line_x, line_y, mask(far_x - ox), mask(far_y - oy),
                                   0xFE if mutation == "line_colour_wrong" else 0xFF,
                                   0xFE if mutation == "line_colour_wrong" else 0xFF))
            if mutation == "chain_not_walked":
                break
    return events, eax, ecx, edx


def model(case, base, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    (count, _other, _oy, _ox, _seed, _nodes) = case
    events, eax, ecx, edx = events_model(case, base, mutation)
    return dict({"events": events, "eax": 0 if mutation == "eax_is_zero" else eax,
                 "object": object_image_after(base, case, mutation),
            "origins": origins_image(case, mutation), "ecx": ecx, "edx": edx,
            "ebx": 0, "ebp": 0, "esp": ESP_AFTER_RET + (4 if mutation == "esp_off_by_four" else 0),
            "eip": emu.RET_MAGIC}, **stack_image(case, base, mutation))


MUTATIONS = ("count_zero_forced", "count_always_one", "passes_off_by_one", "count_off_by_one",
             "fill_esp_off_by_four", "x_esp_off_by_four", "rect_esp_off_by_four",
             "inner_y_esp_off_by_four", "inner_x_esp_off_by_four", "line_esp_off_by_four",
             "saved_ebx_dropped", "below_guard_written", "above_guard_written", "eax_is_zero",
             "chain_not_walked", "child_head_dropped", "child_chain_not_walked",
             "child_kind_test_inverted", "child_fields_swapped", "origin_swapped",
             "origin_not_subtracted", "x_answer_is_zero", "y_answer_is_zero",
             "rect_corner_off_by_four", "rect_kind_wrong", "rect_colour_wrong",
             "rect_args_swapped", "line_origin_swapped", "line_near_swapped",
             "line_colour_wrong", "fill_event_dropped", "fill_pointers_swapped", "fill_object_arg_zero",
             "rect_registers_not_wrapped",
             "count_word_dropped", "this_word_dropped", "other_word_dropped",
             "saved_esi_dropped", "object_guard_written",
             "object_word_written", "origin_guard_written", "origin_written", "esp_off_by_four")
OBSERVABLES = ("events", "frame", "stack_below", "stack_above", "object", "origins",
               "eax", "ecx", "edx", "ebx", "ebp", "esp")


def describe(key, got, want):
    if key in ("frame", "stack_below", "stack_above", "object", "origins"):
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
    """The count at 0 (the JBE arm), 1, 2 and 3, with an empty list, nodes of type
    4, 5 and 6, a type-5 node with no chain, chains of one and two objects, and the
    two origins at 0 and 0x80000000, and a type-4 node whose origins are one more than the hook's
    answers, so both rectangle corners and `ECX`/`EDX` wrap past 32 bits."""
    two = (5, ((0x11110000, 0x22220000), (0x33330000, 0x44440000)))
    one = (5, ((0x7FFFFFFF, 0x80000000),))
    plain = ((4, ((1, 2),)), (6, ()), (5, ()), (0, ((0xFFFFFFFF, 0),)))
    probe = (0, 0, 0, 0, 7, [])           # the seed 7 answers the hooks with these words
    wrap_y, wrap_x = (answer(probe, 2, 3) + 1) & WORD, (answer(probe, 1, 2) + 1) & WORD
    return [
        (1, 0, wrap_y, wrap_x, 7, [(4, ())]),    # both origins one past the answers: -1, rectangle edges wrap to 3
        (0, 0, 0x1000, 0x2000, 1, [two, plain[0]]),
        (1, 0, 0x1000, 0x2000, 2, []),
        (1, 0, 0, 0, 3, [one]),
        (2, 0, 0x80000000, 0x80000000, 4, [two, plain[0], plain[1], plain[2], plain[3]]),
        (1, 0, 0x7FFFFFFF, 1, 5, list(plain)),
        (3, 0, 0xFFFFFFFF, 0xFFFFFFFE, 6, [one, plain[3]]),
    ]


def random_case(rng):
    """A count 0..4, random origins and a random list: a type-5 node with a chain
    four times in five, so the drawing path is the common one."""
    count = rng.randrange(5)
    length = rng.randrange(4)
    nodes = []
    for _ in range(length):
        kind = 5 if rng.randrange(5) else rng.choice((0, 4, 6, 0xFFFFFFFF))
        children = () if rng.randrange(4) == 0 else tuple(
            (rng.getrandbits(32), rng.getrandbits(32)) for _ in range(rng.randrange(1, 3)))
        nodes.append((kind, children))
    origin_y = rng.choice((0, 1, 0x7FFFFFFF, 0x80000000, WORD)) if rng.randrange(2) \
        else rng.getrandbits(32)
    origin_x = rng.choice((0, 1, 0x7FFFFFFF, 0x80000000, WORD)) if rng.randrange(2) \
        else rng.getrandbits(32)
    return (count, 0, origin_y, origin_x, rng.getrandbits(8), nodes)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig.base, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case[:5]!r} {key}: "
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
    parser.add_argument("--count", type=int, default=1000)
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
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} automap_unit_rects")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
