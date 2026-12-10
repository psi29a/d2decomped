# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x6c91d0 point rect draw of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python point_rect_draw.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006c91d0

`FUN_006c91d0` (66 bytes, 0x6c91d0..0x6c9211) is a fastcall on a point in `ECX`
with a count in `DL` and one stack word. A count of 0 does nothing. Otherwise it
builds a rectangle from `point - (count - 1)` to `point + count` with `SetRect`
and hands it, with the stack word's low byte in `EDX`, to `FUN_006c90e0`, the
rectangle filler the driver table holds at `0x74c558`.

    006c91d0  PUSH EBP
    006c91d1  MOV EBP,ESP
    006c91d3  SUB ESP,0x10
    006c91d6  TEST DL,DL
    006c91d8  JZ 0x006c920c
    006c91da  ADD DL,0xff                  ; count - 1
    006c91dd  MOVZX EAX,DL
    006c91e0  MOV EDX,dword ptr [ECX + 0x4]
    006c91e3  MOV ECX,dword ptr [ECX]
    006c91e5  PUSH ESI
    006c91e6  LEA ESI,[EDX + EAX + 0x1]    ; top + count
    006c91ea  PUSH ESI
    006c91eb  LEA ESI,[ECX + EAX + 0x1]    ; left + count
    006c91ef  PUSH ESI
    006c91f0  SUB EDX,EAX                  ; top - count + 1
    006c91f2  PUSH EDX
    006c91f3  SUB ECX,EAX                  ; left - count + 1
    006c91f5  PUSH ECX
    006c91f6  LEA EAX,[EBP - 0x10]
    006c91f9  PUSH EAX
    006c91fa  CALL dword ptr [0x006cc498]  ; SetRect
    006c9200  MOV DL,byte ptr [EBP + 0x8]  ; the stack word's low byte only
    006c9203  LEA ECX,[EBP - 0x10]
    006c9206  CALL 0x006c90e0
    006c920b  POP ESI                      ; the saved ESI
    006c920c  MOV ESP,EBP
    006c920e  POP EBP
    006c920f  RET 0x4

SetRect is stdcall here, so it pops its five words and `POP ESI` puts the caller's
ESI back. `MOV DL, …` writes one byte of `EDX`, so the filler's second argument
carries the upper 24 bits the `SetRect` stub left. The oracle pins those with `SENTINEL`.
`XrefsTo 0x6c91d0` on 2026-12-10 lists one data reference, `0074c55c`, the driver
table entry next to `FUN_006c90e0` at `0x74c558`.

The observables are the two calls with their words, the rectangle, the seven
registers, `ESP`, the 0x20 bytes below and at the entry `ESP` and a guard
buffer. `--mutation-check` plants one defect at a time in the model and requires
each of them to be caught. Checks game.exe only.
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
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x6C91D0
NAME = "point_rect_draw"
RECT_FILL = 0x6C90E0                     # the rectangle filler, driver slot 0x74c558
SETRECT_IAT = 0x6CC498                   # USER32 SetRect
SETRECT_RETURN = 0x77770000              # what the SetRect stub answers
SENTINEL = 0x5A5A0000                    # the EDX the SetRect stub leaves
FILL_RETURN = 0x6C920B                   # the address the filler CALL left
FILL_RETURN_VALUE = 0x33330000            # what FUN_006c90e0 answers in the oracle
POINT = emu.HEAP + 0x100000              # the point ECX holds
GUARD = emu.HEAP + 0x40000               # a buffer the entry must not touch
GUARD_SIZE = 0x20
RECT_SIZE = 0x10
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"              # PUSH EBP
                      "8bec"            # MOV EBP,ESP
                      "83ec10"          # SUB ESP,0x10
                      "84d2"            # TEST DL,DL
                      "7432"            # JZ 0x6c920c
                      "80c2ff"          # ADD DL,0xff
                      "0fb6c2"          # MOVZX EAX,DL
                      "8b5104"          # MOV EDX,[ECX+0x4]
                      "8b09"            # MOV ECX,[ECX]
                      "56"              # PUSH ESI
                      "8d740201"        # LEA ESI,[EDX+EAX+0x1]
                      "56"              # PUSH ESI
                      "8d740101"        # LEA ESI,[ECX+EAX+0x1]
                      "56"              # PUSH ESI
                      "2bd0"            # SUB EDX,EAX
                      "52"              # PUSH EDX
                      "2bc8"            # SUB ECX,EAX
                      "51"              # PUSH ECX
                      "8d45f0"          # LEA EAX,[EBP-0x10]
                      "50"              # PUSH EAX
                      "ff1598c46c00"    # CALL dword ptr [0x6cc498]
                      "8a5508"          # MOV DL,byte ptr [EBP+0x8]
                      "8d4df0"          # LEA ECX,[EBP-0x10]
                      "e8d5feffff"      # CALL FUN_006c90e0
                      "5e"              # POP ESI
                      "8be5"            # MOV ESP,EBP
                      "5d"              # POP EBP
                      "c20400")         # RET 0x4
assert len(STOCK) == 0x6C9212 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
BYTE_MASK = 0xFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                   # the return word plus one stack word
ESP_AFTER_RET = ENTRY_ESP + 4 + 4         # RET 0x4 pops the return and the word
RECT_AT = ENTRY_ESP - 0x14                # the frame, EBP - 0x10
ARG_LEFT_WORD = 0                         # ENTRY_ESP - 0x20, the fifth SetRect word
FILL_RET_WORD = 4                         # ENTRY_ESP - 0x1c, the filler CALL's word
SAVED_ESI = 8                             # ENTRY_ESP - 0x18
RECT_WINDOW = 0xC                         # ENTRY_ESP - 0x14, the rectangle
SAVED_EBP = 0x1C                          # ENTRY_ESP - 0x4
MODE_WORD = 4                             # ENTRY_ESP + 0x4
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies
REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees beyond ECX and EDX."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """Five shapes: a count of 0, a count of 1, a large count, a negative point
    and a mode whose low byte differs from its high byte."""
    return [(0, 0, 0, 0, 51),
            (0x100, 0x200, 1, 0x11, 52),
            (0x40, 0x40, 0x7F, 0xFF, 53),
            (-0x1000, -0x2000, 3, 0x100, 54),
            (0x7FFFFFFF, 0x80000000, 2, 0xABCD00EF, 55)]


def random_case(rng):
    """The point's two halves, the count and the stack word."""
    return (rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(8),
            rng.getrandbits(32), rng.getrandbits(24))


def rect_of(case, mutation):
    """The four edges SetRect writes, in the order it writes them."""
    (left, top, count, mode, seed) = case
    if mutation == "count_is_not_minus_one":
        step = count
    else:
        step = count - 1
    low = left - step
    high = left + count
    if mutation == "edges_swapped":
        low, high = high, low
    if mutation == "top_uses_the_left":
        far = high
        near = low
    else:
        far = top + count
        near = top - step
    if mutation == "rect_not_written":
        return pattern(RECT_SIZE, seed)
    return dword(low) + dword(near) + dword(high) + dword(far)


def edges_of(case, mutation):
    """The four words SetRect is handed after the rectangle pointer."""
    (left, top, count, mode, seed) = case
    if mutation == "count_is_not_minus_one":
        step = count
    else:
        step = count - 1
    words = [left - step, top - step, left + count, top + count]
    if mutation == "edges_swapped":
        words[0], words[2] = words[2], words[0]
    if mutation == "top_uses_the_left":
        words[1], words[3] = words[0], words[2]
    return tuple(word & MASK for word in words)


def above_of(case, mutation):
    """The 0x20 bytes at the entry ESP: the return word and the mode word."""
    (left, top, count, mode, seed) = case
    above = bytearray(pattern(STACK_WINDOW, seed))
    if mutation == "return_word_written":
        above[0:4] = dword(0)
    else:
        above[0:4] = dword(emu.RET_MAGIC)
    if mutation != "mode_word_missing":
        above[MODE_WORD:MODE_WORD + 4] = dword(mode)
    return bytes(above)


def guard_of(case, mutation):
    """The guard buffer, which the entry must leave alone."""
    guard = pattern(GUARD_SIZE, case[4])
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]
    return bytes(guard)


def model(case, mutation=None):
    """What the entry should leave: the two calls, the rectangle, the registers,
    ESP, the two stack windows and the guard."""
    (left, top, count, mode, seed) = case
    registers = dict(incoming_of(seed))
    registers["ecx"] = POINT
    registers["edx"] = count
    calls = ()

    if count == 0 and mutation != "zero_count_runs":
        below = bytearray(pattern(STACK_WINDOW, seed))
        if mutation != "saved_ebp_missing":
            below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming_of(seed)["ebp"])
        if mutation == "ret_is_not_4":
            esp = ENTRY_ESP + 4
        else:
            esp = ESP_AFTER_RET
        return {"calls": calls, "rect": None, "registers": registers,
                "esp": esp, "below": bytes(below),
                "above": above_of(case, mutation), "guard": guard_of(case, mutation)}

    registers["ecx"] = RECT_AT
    registers["edx"] = (SENTINEL & ~0xFF) | (mode & BYTE_MASK)
    registers["eax"] = (0x2468ACE0 if mutation == "eax_is_not_the_fill_answer"
                        else FILL_RETURN_VALUE)
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    if mutation == "ebp_clobbered":
        registers["ebp"] = 0
    if mutation == "esi_is_the_rect_left":
        registers["esi"] = struct.unpack("<I", rect_of(case, mutation)[0:4])[0]

    calls = (("setrect", (RECT_AT,) + edges_of(case, mutation)),
             ("fill", (RECT_AT, registers["edx"])))
    if mutation == "fill_call_missing":
        calls = calls[:1]
    if mutation == "setrect_call_missing":
        calls = calls[1:]

    below = bytearray(pattern(STACK_WINDOW, seed))
    below[ARG_LEFT_WORD:ARG_LEFT_WORD + 4] = dword(left + count)
    below[FILL_RET_WORD:FILL_RET_WORD + 4] = dword(FILL_RETURN)
    below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming_of(seed)["esi"])
    rect_bytes = rect_of(case, mutation)
    below[RECT_WINDOW:RECT_WINDOW + RECT_SIZE] = rect_bytes
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming_of(seed)["ebp"])

    if mutation == "ret_is_not_4":
        esp = ENTRY_ESP + 4
    elif mutation == "esp_off_by_four":
        esp = ESP_AFTER_RET + 4
    else:
        esp = ESP_AFTER_RET
    return {"calls": calls, "rect": rect_bytes, "registers": registers,
            "esp": esp, "below": bytes(below), "above": above_of(case, mutation),
            "guard": guard_of(case, mutation)}


MUTATIONS = ("zero_count_runs", "count_is_not_minus_one", "edges_swapped",
             "top_uses_the_left", "rect_not_written", "setrect_call_missing",
             "fill_call_missing", "eax_is_not_the_fill_answer",
             "esi_is_the_rect_left", "ebx_clobbered", "edi_clobbered",
             "ebp_clobbered", "saved_ebp_missing", "mode_word_missing",
             "return_word_written", "ret_is_not_4", "esp_off_by_four",
             "guard_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator running the entry with SetRect and the rectangle filler
    hooked and the point the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.rect = None
        machine.hook(RECT_FILL, self.on_fill, 0)
        machine.slots[machine.r32(SETRECT_IAT)] = ("SetRect", self.on_setrect)

    def on_setrect(self, current):
        """SetRect: the rectangle and its four edges; the stub leaves SENTINEL in
        EDX, which the entry then halves the mode byte into."""
        words = tuple(current.arg(index) for index in range(5))
        self.calls.append(("setrect", words))
        # USER32 assigns the four edges in order, then answers a nonzero BOOL.
        current.mu.mem_write(words[0], b"".join(dword(word) for word in words[1:]))
        current.mu.reg_write(UC_X86_REG_EDX, SENTINEL)
        return (SETRECT_RETURN, 5)

    def on_fill(self, current):
        """FUN_006c90e0 is a fastcall too: the rectangle in ECX, the mode in EDX."""
        mu = current.mu
        rect_at = mu.reg_read(UC_X86_REG_ECX)
        mode = mu.reg_read(UC_X86_REG_EDX)
        self.calls.append(("fill", (rect_at, mode)))
        self.rect = bytes(self.machine.read(rect_at, RECT_SIZE))
        return FILL_RETURN_VALUE

    def run(self, case):
        """(the point's two halves, the count, the stack word, the seed)."""
        machine = self.machine
        mu = machine.mu
        (left, top, count, mode, seed) = case
        incoming = incoming_of(seed)
        self.calls = []
        self.rect = None
        mu.mem_write(POINT, dword(left) + dword(top))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, mode, limit=CALL_LIMIT, ecx=POINT, edx=count,
                     regs=dict((name, incoming[name])
                               for name in ENTRY_REGISTERS))
        return {"calls": tuple(self.calls), "rect": self.rect,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE))}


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
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} count=0x{case[2]:02x} "
                        f"mode=0x{case[3]:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {options.count} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()