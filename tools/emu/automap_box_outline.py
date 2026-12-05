# SPDX-License-Identifier: GPL-3.0-or-late
"""FUN_0045b1a0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python automap_box_outline.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045b1a0

`FUN_0045b1a0` (`0x45b1a0..0x45b1dc`, 60 bytes) takes two coordinates in `ECX` and
`EDX` and one word on the stack, and outlines a box around the first:

    PUSH EBP ; MOV EBP,ESP ; SUB ESP,0x10
    SUB ECX,DAT_007a520c             ; x = ECX less the screen's x origin
    MOV EAX,EDX
    SUB EAX,[0x007a5208]              ; y = EDX less the screen's y origin
    LEA EDX,[ECX - 0x10]             ; the box's left edge
    MOV [EBP-0xc],EAX                ; the box's +4: y
    ADD EAX,0x10 ; ADD ECX,0x10
    MOV [EBP-4],EAX                  ; the box's +0xc: y + 0x10
    MOV EAX,[EBP+8]                  ; the stack word
    MOV [EBP-8],ECX                  ; the box's +8: x + 0x10
    PUSH EAX ; LEA ECX,[EBP-0x10] ; PUSH ECX
    MOV [EBP-0x10],EDX               ; the box's +0: x - 0x10
    CALL 0x004f6280                  ; renderer_rect_outline, ret 8
    MOV ESP,EBP ; POP EBP ; RET 0x4  ; the stack word, cleaned by this function

So the four dwords at `EBP-0x10` are `x - 0x10`, `y`, `x + 0x10` and `y + 0x10`
(a box 0x20 wide and 0x10 tall, its left edge 0x10 before x and its top at y),
`renderer_rect_outline` is called with `ECX` on that box and the stack word as its
second argument, and `EAX` at the return is its answer.

The callee is hooked (ret 8, two stack words) and answers a fresh per-case dword;
the hook records the `ESP` it is entered at, the box pointer and the four dwords it
points at, and the second argument. What a case shows is that event, the stack
region (the return word 0x45b1d6, the two pushed words, the four box dwords, the
saved EBP, `RET_MAGIC` and the caller's stack word), the `DAT_007a5208` /
`DAT_007a520c` block with a guard on each side, and `EAX`, `ECX`, `EDX`, `EBX`,
`ESI`, `EDI`, `EBP`, `ESP`, `EIP == emu.RET_MAGIC`.

The fixed cases put the two coordinates and the two origins at 0, 1, 0x10,
0x7fffffff, 0x80000000 and 0xffffffff, so the `-0x10` and the two subtractions run
on both sides of the wrap. `--mutation-check` plants one defect at a time in the
model, and `mutations()` lists them.

`d2d` keeps its own automap box (not compared).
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
ADDR = 0x45B1A0
OUTLINE = 0x4F6280                        # renderer_rect_outline (video-drivers.md)
CALL_SITE = 0x45B1D6                      # the word the CALL at 0x45b1d1 pushes
ORIGIN_Y, ORIGIN_X = 0x7A5208, 0x7A520C   # adjacent dwords: the screen's y, then x
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8                   # RET_MAGIC at [ESP], one stack word above it
ESP_AFTER_RET = ENTRY_ESP + 8             # the return word popped, then `ret 4`
HOOK_ESP = ENTRY_ESP - 0x20               # PUSH EBP, SUB 0x10, the two PUSHes, the CALL
GUARD = 0x40                              # bytes on each side nothing may touch
LOW_ORIGIN = ORIGIN_Y - GUARD
ORIGIN_BLOCK = GUARD + 8 + GUARD
FRAME_BASE, FRAME_SPAN = 0x20, 0x28       # the return word up to the caller's word
BELOW_SPAN, ABOVE_SPAN = GUARD, 0x20      # stack bytes watched under and above it
STACK_BASE = ENTRY_ESP - FRAME_BASE - BELOW_SPAN
STACK_SPAN = BELOW_SPAN + FRAME_SPAN + ABOVE_SPAN
WORD = 0xFFFFFFFF
CALL_LIMIT = 100000


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def put(data, offset, value, width=4):
    """One little-endian word (width 2) or dword (width 4) at offset of an image."""
    data[offset:offset + width] = struct.pack('<I' if width == 4 else '<H',
                                              value & (WORD if width == 4 else 0xFFFF))


def mask(value):
    return value & WORD


class Rig:
    """One emulator; each case refills the origins' block and the stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = None
        self.answer = None
        self.machine.hook(OUTLINE, self.on_outline, 2)

    def esp(self):
        return self.machine.mu.reg_read(UC_X86_REG_ESP)

    def on_outline(self, e):
        """renderer_rect_outline: records the ESP it is entered at, the box it is
        given and the word behind it, and answers a case dword."""
        machine = self.machine
        box = machine.arg(0)
        self.events.append(("outline", self.esp() - ENTRY_ESP, box - ENTRY_ESP,
                            tuple(machine.r32(box + i) for i in (0, 4, 8, 0xC)),
                            machine.arg(1)))
        return self.answer

    def run(self, case):
        """(x, y, stack word, origins, answer, seed): fill the memory, call the
        function, return what it did and left behind."""
        (x_in, y_in, stack_word, origin_y, origin_x, answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.answer = [], answer
        mu.mem_write(LOW_ORIGIN, pattern(ORIGIN_BLOCK, (seed + 3) & 0x7F))
        machine.w32(ORIGIN_Y, origin_y)
        machine.w32(ORIGIN_X, origin_x)
        mu.mem_write(STACK_BASE, pattern(STACK_SPAN, (seed + 1) & 0x7F))
        machine.call(ADDR, stack_word, ecx=x_in, edx=y_in, limit=CALL_LIMIT)
        return {
            "events": list(self.events),
            "frame": bytes(machine.read(STACK_BASE + BELOW_SPAN, FRAME_SPAN)),
            "stack_below": bytes(machine.read(STACK_BASE, BELOW_SPAN)),
            "stack_above": bytes(machine.read(STACK_BASE + BELOW_SPAN + FRAME_SPAN, ABOVE_SPAN)),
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
    """The four dwords the function builds: x - 0x10, y, x + 0x10, y + 0x10, with x
    and y the two coordinates less their origins."""
    (x_in, y_in, _stack, origin_y, origin_x, _answer, _seed) = case
    x, y = mask(x_in - origin_x), mask(y_in - origin_y)
    if mutation == "box_not_shifted":
        x, y = x_in, y_in
    elif mutation == "origins_swapped":
        x, y = mask(x_in - origin_y), mask(y_in - origin_x)
    left = mask(x - 0x10) if mutation != "left_off_by_four" else mask(x - 0xC)
    right = mask(x + 0x10) if mutation != "right_off_by_four" else mask(x + 0x14)
    return (left, y, right, mask(y + 0x10))


def events_model(case, mutation=None):
    """The one hook event: the box at EBP-0x10 (0x14 below the entry ESP) and the
    caller's word, entered 0x20 under it."""
    (_x, _y, stack_word, _oy, _ox, _answer, _seed) = case
    box = box_of(case, mutation)
    if mutation == "box_order_swapped":
        box = (box[1], box[0], box[3], box[2])
    offset = -0x14 if mutation != "box_pointer_wrong" else -0x10
    flag = 0 if mutation == "flag_word_dropped" else stack_word
    return [("outline", HOOK_ESP - ENTRY_ESP + (4 if mutation == "hook_esp_wrong" else 0),
             offset, box, flag)]


def stack_image(case, mutation=None):
    """The three stack images: the return word, the two pushed words, the four box
    dwords, the saved EBP, RET_MAGIC and the caller's word, plus the guard bands
    under and above."""
    (x_in, y_in, stack_word, _oy, _ox, _answer, seed) = case
    data = bytearray(pattern(STACK_SPAN, (seed + 1) & 0x7F))
    box = box_of(case, mutation)
    top = BELOW_SPAN
    writes = [(top, CALL_SITE), (top + 4, ENTRY_ESP - 0x14), (top + 8, stack_word),
              (top + 0xC, box[0]), (top + 0x10, box[1]), (top + 0x14, box[2]),
              (top + 0x18, box[3]), (top + 0x1C, 0), (top + 0x20, emu.RET_MAGIC),
              (top + 0x24, stack_word)]
    drops = {"call_word_dropped": 0, "box_pointer_dropped": 4, "stack_word_dropped": 8,
             "saved_ebp_dropped": 0x1C, "box_word_dropped": 0x10}
    if mutation in drops:
        writes = [w for w in writes if w[0] != top + drops[mutation]]
    if mutation == "box_word_off_by_four":
        writes = [(offset, value + 4 if offset == top + 0x10 else value) for offset, value in writes]
    if mutation == "below_guard_written":
        put(data, BELOW_SPAN // 2, 0)
    if mutation == "above_guard_written":
        put(data, BELOW_SPAN + FRAME_SPAN + ABOVE_SPAN // 2, 0)
    for offset, value in writes:
        put(data, offset, value)
    return {"frame": bytes(data[top:top + FRAME_SPAN]), "stack_below": bytes(data[:BELOW_SPAN]),
            "stack_above": bytes(data[top + FRAME_SPAN:])}


def origins_image(case, mutation=None):
    """The DAT_007a5208 / DAT_007a520c block: the pattern with the two origins, which
    the function only reads."""
    (_x, _y, _stack, origin_y, origin_x, _answer, seed) = case
    data = bytearray(pattern(ORIGIN_BLOCK, (seed + 3) & 0x7F))
    put(data, GUARD, origin_y)
    put(data, GUARD + 4, origin_x)
    if mutation == "origin_guard_written":
        put(data, GUARD // 2, 0)
    if mutation == "origin_written":
        put(data, GUARD + 8, 0)
    return bytes(data)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    (_x, y_in, _stack, _oy, _ox, answer, _seed) = case
    return dict({"events": events_model(case, mutation),
                 "origins": origins_image(case, mutation),
                 "eax": {"eax_is_zero": 0, "eax_is_y": y_in}.get(mutation, answer),
                 "ecx": 0 if mutation == "ecx_is_zero" else ENTRY_ESP - 0x14,
                 "edx": mask(_x_of(case) - 0x14) if mutation == "edx_off_by_four"
                        else (0 if mutation == "edx_is_zero" else mask(_x_of(case) - 0x10)),
                 "ebx": 0, "esi": 0, "edi": 0, "ebp": 0,
                 "esp": ESP_AFTER_RET + (4 if mutation == "esp_off_by_four" else 0),
                 "eip": emu.RET_MAGIC}, **stack_image(case, mutation))


def _x_of(case):
    (x_in, _y, _stack, _oy, origin_x, _answer, _seed) = case
    return mask(x_in - origin_x)


MUTATIONS = ("box_not_shifted", "origins_swapped", "left_off_by_four", "right_off_by_four",
             "box_order_swapped", "box_pointer_wrong", "flag_word_dropped", "hook_esp_wrong",
             "call_word_dropped", "box_pointer_dropped", "stack_word_dropped",
             "saved_ebp_dropped", "box_word_dropped", "box_word_off_by_four",
             "below_guard_written", "above_guard_written", "origin_guard_written",
             "origin_written", "eax_is_zero", "eax_is_y", "ecx_is_zero", "edx_is_zero",
             "edx_off_by_four", "esp_off_by_four")
OBSERVABLES = ("events", "frame", "stack_below", "stack_above", "origins", "eax", "ecx",
               "edx", "ebx", "esi", "edi", "ebp", "esp")


def describe(key, got, want):
    if key in ("frame", "stack_below", "stack_above", "origins"):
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
    """The two coordinates and the two origins at 0, 1, 0x10, 0x7fffffff,
    0x80000000 and 0xffffffff, so the -0x10 and the two subtractions run on both
    sides of the wrap, plus the caller's word at 0 and 0xffffffff."""
    edges = (0, 1, 0x10, 0x7FFFFFFF, 0x80000000, WORD)
    return [(x, y, stack, oy, ox, 0x4f62800 + index * 7, index)
            for index, (x, y, stack, oy, ox) in enumerate([
                (0, 0, 0, 0, 0),
                (1, 1, 1, 1, 1),
                (0x10, 0x10, 0x100, 0x10, 0x10),
                (0x7FFFFFFF, 0x80000000, WORD, 0, 0x80000000),
                (WORD, 0, 0xFFFFFFFF, WORD, 0),
                (0x11, 0x22, 0x33, 0x80000001, 0x7FFFFFFF),
            ])]


def random_case(rng):
    """Random coordinates, origins and caller's word."""
    pick = lambda: rng.choice((0, 1, 0x10, 0x7FFFFFFF, 0x80000000, WORD)) \
        if rng.randrange(2) else rng.getrandbits(32)
    return (pick(), pick(), pick(), pick(), pick(), rng.getrandbits(32), rng.getrandbits(8))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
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
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} automap_box_outline")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
