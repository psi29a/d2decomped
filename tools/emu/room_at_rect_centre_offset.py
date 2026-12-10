# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0066ae30 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python room_at_rect_centre_offset.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0066ae30

`FUN_0066ae30` (`0x66ae30..0x66ae64`, 53 bytes, `DumpBytes 0x66ae30 0x66ae65 0x1`,
2026-12-09):

    0066ae30  PUSH EBP; MOV EBP,ESP       ; 55 8b ec
    0066ae33  MOV EAX,[ECX+0x24]          ; 8b 41 24   the rect width
    0066ae36  CDQ; SUB EAX,EDX            ; 99 2b c2   signed, toward zero
    0066ae39  MOV EDX,[EBP+0x8]           ; 8b 55 08   arg0
    0066ae3c  SAR EAX,1                   ; d1 f8
    0066ae3e  ADD EAX,[ECX+0x1c]          ; 03 41 1c   the rect x
    0066ae41  PUSH ESI                    ; 56
    0066ae42  LEA ESI,[EAX+EDX-0x2]       ; 8d 74 10 fe
    0066ae46  MOV EAX,[ECX+0x28]          ; 8b 41 28   the rect height
    0066ae49  CDQ; SUB EAX,EDX            ; 99 2b c2
    0066ae4c  MOV EDX,[EBP+0xc]           ; 8b 55 0c   arg1
    0066ae4f  SAR EAX,1                   ; d1 f8
    0066ae51  ADD EAX,[ECX+0x20]          ; 03 41 20   the rect y
    0066ae54  LEA EAX,[EAX+EDX-0x2]       ; 8d 44 10 fe
    0066ae58  PUSH EAX                    ; 50        y on the stack
    0066ae59  MOV EDX,ESI                 ; 8b d6      x in EDX
    0066ae5b  CALL FUN_00642630           ; e8 d0 77 fd ff
    0066ae60  POP ESI; POP EBP; RET 0x8   ; 5e 5d c2 08 00

Two stack words and `RET 0x8`. ECX carries the level, so the level rect at
`+0x1c..+0x28` (x, y, w, h; drlg-barracks.md:57) is read through it. The call
gets `x = w/2 + rect.x + arg0 - 2` and `y = h/2 + rect.y + arg1 - 2`, where the
halves are C signed division (truncation toward zero, `CDQ/SUB/SAR`), x goes in
EDX and y both in EAX and on the stack. `FUN_00642630(level, x, y)` is the first
room holding the point (drlg.md:1861) and pops one stack word (`RET 0x4` at
`0x64268a`). Nothing writes EAX after the call, so the room it answers is this
function's answer. There is no xref and no dword in the image holding
`0x0066ae30`, so the oracle takes the address from the frontier list.

The observables of a case: the 16 bytes the frame leaves under the entry ESP (the
`CALL`'s return word, the pushed y, the saved `ESI` and the saved `EBP`), the 12
bytes at and above the entry ESP (`RET_MAGIC` and the two stack words, which
nothing writes), `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBP`, the ESP the
`RET 0x8` leaves, with `EIP == emu.RET_MAGIC`, and the four words the hooked
`FUN_00642630` saw (`ECX`, `EDX`, `EAX` and its one stack word).
The rig hooks `FUN_00642630` and answers a value that depends on the case, so a
model that reports the incoming `EAX` instead differs.
`--mutation-check` plants one defect at a time in the model: the point
(`width_term_dropped`, `height_term_dropped`, `width_floor_divides`,
`height_floor_divides`, `width_reads_unsigned`, `height_reads_unsigned`,
`offset_is_minus_one`, `offset_is_minus_two_on_y`, `axes_swapped`,
`dx_reads_the_second_word`, `origin_dropped`), the call record
(`pushed_word_is_x`, `answer_is_zero`, `answer_is_incoming_eax`) and the frame
(`saved_ebp_word_missing`, `saved_esi_word_missing`, `frame_omits_return_word`,
`ebp_not_restored`, `esi_not_kept`, `esp_off_by_four`).

`d2d` has no counterpart of this helper (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x66AE30
NAME = "room_at_rect_centre_offset"
CALLEE = 0x642630                    # FUN_00642630(level, x, [esp]=y), RET 0x4
CALLEE_STACK = 1                     # the one stack word the callee pops
STOCK = ((FUNC, "558bec8b4124992bc28b5508d1f803411c", "head"),
         (FUNC + 0x11, "568d7410fe", "the x point"),
         (FUNC + 0x16, "8b4128992bc28b550cd1f8034120", "the y fields"),
         (FUNC + 0x24, "8d4410fe508bd6e8d077fdff5e5dc20800", "tail"))
ARGC = 2
M32 = 0xFFFFFFFF
CALL_LIMIT = 100000
WINDOW = 0x10                        # the return word, the pushed y and two saved
I_CALL_RET = 0x00
I_PUSHED = 0x04
I_SAVED_ESI = 0x08
I_SAVED_EBP = 0x0C
RET_CALL = FUNC + 0x30               # the word the CALL leaves under the frame
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the words
ESP_AFTER_RET = SP_INIT                   # RET 0x8 pops the return word and both
OFF = 0x2                             # the -2 both points carry
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
LEVEL = 0x22000000                   # the fake level the rig builds
LEVEL_SIZE = 0x40
RECT_X = 0x1C
RECT_Y = 0x20
RECT_W = 0x24
RECT_H = 0x28


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the caller had; ECX is the level."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": LEVEL,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def answer_of(seed):
    """What the hooked FUN_00642630 answers: a room the rig chose."""
    return 0x3A000000 + (seed & 0xFFFF)


def level_of(rect):
    """The 0x40 bytes of the level: the four rect words, the rest a pattern."""
    block = bytearray(pattern(LEVEL_SIZE, 3))
    for at, value in ((RECT_X, rect[0]), (RECT_Y, rect[1]),
                      (RECT_W, rect[2]), (RECT_H, rect[3])):
        block[at:at + 4] = dword(value)
    return bytes(block)


def signed(value):
    """A dword read as a signed C int."""
    return value - 0x100000000 if value & 0x80000000 else value


def halve(value, mode=None):
    """value / 2. None is the C signed division the function does; the other
    modes are the defects --mutation-check plants."""
    if mode == "unsigned":
        return value >> 1
    number = signed(value)
    if mode != "floor":
        number += 1 if number < 0 else 0
    return (number >> 1) & M32


def fixed_cases():
    """(rect, arg0, arg1, seed): the usual rect, one with a negative width and
    height, zero, the dword extremes, a rect whose halved size is 1 and one
    whose odd negative sides truncate toward zero when halved. Enumerated
    before the random cases."""
    return (((64, 96, 20, 30), 5, 7, 0),
            ((0x80000000, 0, 0xFFFFFFF8, 0xFFFFFFFE), 0, 0, 1),
            ((0, 0, 0, 0), 0, 0, 2),
            ((0xFFFFFFFF, 0xFFFFFFFF, 1, 3), 1, 1, 3),
            ((0x7FFFFFFF, 0x80000000, 0x7FFFFFFE, 0x7FFFFFFF), 2, 3, 4),
            ((12, 34, 56, 78), 0xFFFFFFFE, 0x00000002, 5),
            ((0, 0, 0xFFFFFFF9, 0xFFFFFFFB), 0, 0, 6))


def random_case(rng):
    """A rect and two offsets whose widths and heights are signed sometimes."""
    def side():
        return rng.randrange(1 << 32) if rng.getrandbits(1) else signed(
            rng.randrange(1 << 31)) & M32

    return ((side(), side(), side(), side()), rng.randrange(1 << 32),
            rng.randrange(1 << 32), rng.getrandbits(8))


def point_of(case, mutation=None):
    """The (x, y) the call gets, from the disassembly and the case only."""
    (rect_x, rect_y, rect_w, rect_h), arg0, arg1, _seed = case
    x = (halve(rect_w) + rect_x + arg0 - OFF) & M32
    y = (halve(rect_h) + rect_y + arg1 - OFF) & M32
    if mutation == "width_term_dropped":
        x = (rect_x + arg0 - OFF) & M32
    elif mutation == "height_term_dropped":
        y = (rect_y + arg1 - OFF) & M32
    elif mutation == "width_floor_divides":
        x = (halve(rect_w, "floor") + rect_x + arg0 - OFF) & M32
    elif mutation == "height_floor_divides":
        y = (halve(rect_h, "floor") + rect_y + arg1 - OFF) & M32
    elif mutation == "width_reads_unsigned":
        x = (halve(rect_w, "unsigned") + rect_x + arg0 - OFF) & M32
    elif mutation == "height_reads_unsigned":
        y = (halve(rect_h, "unsigned") + rect_y + arg1 - OFF) & M32
    elif mutation == "offset_is_minus_one":
        x = (halve(rect_w) + rect_x + arg0 - 1) & M32
    elif mutation == "offset_is_minus_two_on_y":
        y = (halve(rect_h) + rect_y + arg1 - 3) & M32
    elif mutation == "axes_swapped":
        x, y = y, x
    elif mutation == "dx_reads_the_second_word":
        x = (halve(rect_w) + rect_x + arg1 - OFF) & M32
    elif mutation == "origin_dropped":
        x = (halve(rect_w) + arg0 - OFF) & M32
        y = (halve(rect_h) + arg1 - OFF) & M32
    return x, y


def frame_image(seed, pushed, ret_word=True, saved_esi=True, saved_ebp=True):
    """The 16 bytes the frame leaves under the entry ESP."""
    incoming = incoming_of(seed)
    words = (RET_CALL if ret_word else 0, pushed,
             incoming["esi"] if saved_esi else 0,
             incoming["ebp"] if saved_ebp else 0)
    return b"".join(dword(word) for word in words)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    _rect, _arg0, _arg1, seed = case
    incoming = incoming_of(seed)
    x, y = point_of(case, mutation)
    if mutation == "pushed_word_is_x":
        pushed = x
    else:
        pushed = y
    frame = frame_image(seed, pushed,
                        ret_word=mutation != "frame_omits_return_word",
                        saved_esi=mutation != "saved_esi_word_missing",
                        saved_ebp=mutation != "saved_ebp_word_missing")
    if mutation == "answer_is_zero":
        answer = 0
    elif mutation == "answer_is_incoming_eax":
        answer = incoming["eax"]
    else:
        answer = answer_of(seed)
    return {
        "calls": (("call", incoming["ecx"], x, y, y),),
        "frame": frame,
        "above": dword(emu.RET_MAGIC) + dword(case[1]) + dword(case[2]),
        "eax": answer & M32,
        "ebx": incoming["ebx"],
        "ecx": incoming["ecx"],
        "edx": x,
        "esi": 0x7A0E14 if mutation == "esi_not_kept" else incoming["esi"],
        "edi": incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_restored" else incoming["ebp"],
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("calls", "frame", "above", "eax", "ebx", "ecx", "edx", "esi",
               "edi", "ebp", "esp")

MUTATIONS = ("width_term_dropped", "height_term_dropped", "width_floor_divides",
             "height_floor_divides", "width_reads_unsigned",
             "height_reads_unsigned", "offset_is_minus_one",
             "offset_is_minus_two_on_y", "axes_swapped", "dx_reads_the_second_word",
             "origin_dropped", "pushed_word_is_x", "answer_is_zero",
             "answer_is_incoming_eax", "saved_ebp_word_missing",
             "saved_esi_word_missing", "frame_omits_return_word",
             "ebp_not_restored", "esi_not_kept", "esp_off_by_four")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "above"):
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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[3]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


class Rig:
    """One emulator; each case rebuilds the level and refills the stack region
    under the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = ()
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        machine.hook(CALLEE, self.on_call, CALLEE_STACK)

    def on_call(self, machine):
        """Record what FUN_00642630 was called with and answer a room."""
        mu = machine.mu
        self.calls += ((mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                        mu.reg_read(UC_X86_REG_EAX), machine.arg(0)),)
        return self.answer

    def run(self, case):
        """(rect, arg0, arg1, seed): call the function and read back what it left."""
        rect, arg0, arg1, seed = case
        machine = self.machine
        mu = machine.mu
        mu.mem_write(LEVEL, pattern(LEVEL_SIZE, 3))
        level = machine.view("level_rect", LEVEL)
        level.x, level.y, level.w, level.h = rect
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        self.calls = ()
        self.answer = answer_of(seed)
        incoming = incoming_of(seed)
        machine.call(FUNC, arg0, arg1, regs=incoming, limit=CALL_LIMIT)
        result = {"calls": tuple(("call", ecx, edx, eax, word)
                                 for ecx, edx, eax, word in self.calls),
                  "frame": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, 4 * (1 + ARGC))),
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()