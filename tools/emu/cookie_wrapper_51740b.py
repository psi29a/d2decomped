# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x51793e cookie-guarded wrapper of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python cookie_wrapper_51740b.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051793e

`FUN_0051793e` (85 bytes, 0x51793e..0x517993) is a stack-cookie wrapper. It
builds a 0x404-byte frame holding two 0x200-byte buffers and the cookie, hands
the first stack word to `FUN_00517804` with the second buffer and a count of
0x200, calls the pointer at `0x6cc4ac` with the two buffers and the address of
the caller's second stack word, runs `FUN_0051740b` on the first buffer, and
finally checks the cookie through `FUN_00681a48`.

    0051793e  PUSH EBP
    0051793f  MOV EBP,ESP
    00517941  SUB ESP,0x404
    00517947  MOV EAX,dword ptr [0x00749de0]   ; the cookie
    0051794c  XOR EAX,EBP
    0051794e  MOV dword ptr [EBP - 0x4],EAX
    00517951  MOV ECX,dword ptr [EBP + 0x8]    ; the first stack word
    00517954  PUSH 0x200
    00517959  LEA EDX,[EBP - 0x204]            ; the second buffer
    0051795f  CALL 0x00517804                  ; takes the count and returns with it
    00517964  LEA EAX,[EBP + 0xc]              ; the address of the second stack word
    00517967  PUSH EAX
    00517968  LEA EAX,[EBP - 0x204]
    0051796e  PUSH EAX
    0051796f  LEA EAX,[EBP - 0x404]            ; the first buffer
    00517975  PUSH EAX
    00517976  CALL dword ptr [0x006cc4ac]
    0051797c  LEA ECX,[EBP - 0x404]
    00517982  CALL 0x0051740b
    00517987  MOV ECX,dword ptr [EBP - 0x4]
    0051798a  XOR ECX,EBP
    0051798c  CALL 0x00681a48                  ; the cookie check
    00517991  LEAVE
    00517992  RET

The frame is exactly the two buffers plus the cookie word: `0x200 + 0x200 + 4`
is the `0x404` the `SUB` reserves. `FUN_00517804` returns with `RET 0x4`
(0x517868), so the count is gone before the three pushes that follow, and those
pushes plus the two return words are what the window below the frame shows.
`LEAVE` restores `ESP` from `EBP`, so the wrapper's own `RET` leaves the caller's
words in place. The pointer at `0x6cc4ac` is filled by the loader; the file holds
`0x303f78`, so the oracle stores its own stand-in there. `XrefsTo 0x51793e` on
2026-12-10 lists three callers, `d2d_renderer_open_window`,
`d2d_renderer_start` and `FUN_006b4c90`. `DumpBytes 0x51793e 0x517993 85` on
2026-12-10.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught. Checks game.exe only.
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

FUNC = 0x51793E
NAME = "cookie_wrapper_51740b"
COOKIE = 0x749DE0                           # DAT_00749de0, the stack cookie
PREPARE = 0x517804                          # FUN_00517804, RET 0x4 at 0x517868
INDIRECT_POINTER = 0x6CC4AC                 # the loader-filled pointer the entry calls
TAIL = 0x51740B                             # FUN_0051740b, a plain RET at 0x517422
CHECK = 0x681A48                            # FUN_00681a48, the cookie check
INDIRECT_SLOT = emu.STUB + 16 * 2000        # the stand-in stored at the pointer
PREPARE_COUNT = 0x200                       # the count handed to FUN_00517804
BUFFER = 0x200                              # each of the two buffers
PREPARE_RETURN = 0x517964                   # the address the CALL at 0x51790a left
INDIRECT_RETURN = 0x51797C                  # the address the CALL at 0x517921 left
TAIL_RETURN = 0x517987                      # the address the CALL at 0x51792d left
CHECK_RETURN = 0x517991                     # the address the CALL at 0x517937 left
CHECK_ANSWER = 0x7A5C3E10                   # what the cookie-check stand-in answers
ARG_COUNT = 2                               # the stack words the entry reads
GUARD = emu.HEAP + 0x40000                  # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                  # PUSH EBP
                      "8bec"                # MOV EBP,ESP
                      "81ec04040000"        # SUB ESP,0x404
                      "a1e09d7400"          # MOV EAX,[0x749de0]
                      "33c5"                # XOR EAX,EBP
                      "8945fc"              # MOV dword ptr [EBP-0x4],EAX
                      "8b4d08"              # MOV ECX,[EBP+0x8]
                      "6800020000"          # PUSH 0x200
                      "8d95fcfdffff"        # LEA EDX,[EBP-0x204]
                      "e8a0feffff"          # CALL 0x517804
                      "8d450c"              # LEA EAX,[EBP+0xc]
                      "50"                  # PUSH EAX
                      "8d85fcfdffff"        # LEA EAX,[EBP-0x204]
                      "50"                  # PUSH EAX
                      "8d85fcfbffff"        # LEA EAX,[EBP-0x404]
                      "50"                  # PUSH EAX
                      "ff15acc46c00"        # CALL dword ptr [0x6cc4ac]
                      "8d8dfcfbffff"        # LEA ECX,[EBP-0x404]
                      "e884faffff"          # CALL 0x51740b
                      "8b4dfc"              # MOV ECX,[EBP-0x4]
                      "33cd"                # XOR ECX,EBP
                      "e8b7a01600"          # CALL 0x681a48
                      "c9"                  # LEAVE
                      "c3")                 # RET
assert len(STOCK) == 0x517993 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4 * (1 + ARG_COUNT)   # the return word and the two arguments
ESP_AFTER_RET = ENTRY_ESP + 4               # the plain RET pops the return word
EBP_VALUE = ENTRY_ESP - 4                   # MOV EBP,ESP right after the PUSH
FIRST_BUFFER = EBP_VALUE - 0x404            # [EBP-0x404]
SECOND_BUFFER = EBP_VALUE - 0x204           # [EBP-0x204]
CALLER_WORD = EBP_VALUE + 0xC               # the address of the second argument
WIN_BASE = ENTRY_ESP - 0x430                # the frame plus the words below it
WIN_SIZE = 0x42C                            # up to ENTRY_ESP - 0x4
COUNT_WORD = 0x24                           # WIN_BASE + 0x40c, the PUSH 0x200 slot
INDIRECT_RET = 0x18                         # WIN_BASE + 0x418
ARG3_WORD = 0x1C                            # WIN_BASE + 0x414, [EBP-0x404]
ARG2_WORD = 0x20                            # WIN_BASE + 0x410, [EBP-0x204]
FIRST = 0x28                                # WIN_BASE + 0x408, the first buffer
SECOND = 0x228                              # WIN_BASE + 0x208, the second buffer
CANARY = 0x428                              # WIN_BASE + 0x8, [EBP-0x4]
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


def pattern(size, seed):
    """Deterministic non-zero bytes, so a missed write shows up."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The seven registers the entry sees."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x0C0C0000 + low, "edx": 0x99990000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def model(case, mutation=None):
    """What the entry should leave: the seven registers, `ESP`, the four calls it
    makes, the window it built, the guard and the stack above it."""
    arg1, arg2, cookie, seed = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    registers["eax"] = CHECK_ANSWER
    registers["ecx"] = cookie
    registers["edx"] = SECOND_BUFFER
    if mutation == "ebp_is_not_popped":
        registers["ebp"] = EBP_VALUE
    calls = []
    if mutation != "prepare_call_missing":
        calls.append(("prepare", (
            0 if mutation == "prepare_ecx_is_not_the_argument" else arg1,
            FIRST_BUFFER if mutation == "prepare_edx_is_not_the_first_buffer"
            else SECOND_BUFFER,
            PREPARE_COUNT if mutation != "prepare_count_is_wrong" else 0x100)))
    if mutation != "indirect_call_missing":
        calls.append(("indirect", (
            SECOND_BUFFER if mutation == "indirect_arg1_is_not_the_second_buffer"
            else FIRST_BUFFER,
            FIRST_BUFFER if mutation == "indirect_arg2_is_not_the_first_buffer"
            else SECOND_BUFFER,
            ENTRY_ESP + 4 if mutation == "indirect_arg3_is_not_the_caller_word"
            else CALLER_WORD)))
    if mutation != "tail_call_missing":
        calls.append(("tail", (
            SECOND_BUFFER if mutation == "tail_ecx_is_not_the_second_buffer"
            else FIRST_BUFFER,)))
    if mutation != "check_call_missing":
        calls.append(("check", (
            0 if mutation == "check_ecx_is_not_the_cookie" else cookie,)))
    esp = ESP_AFTER_RET
    if mutation == "ret_does_not_pop":
        esp = ENTRY_ESP
    for name in REGISTERS:
        if mutation == f"{name}_clobbered":
            registers[name] = 0
    win = bytearray(pattern(WIN_SIZE, seed))
    # FUN_00517804 takes the count with it, so the three pushes land one word
    # higher than they would if it left the count behind.
    shift = 4 if mutation == "prepare_leaves_the_count" else 0
    if mutation != "indirect_call_site_missing":
        win[INDIRECT_RET - shift:INDIRECT_RET - shift + 4] = dword(
            TAIL if mutation == "indirect_call_site_is_wrong" else INDIRECT_RETURN)
    if mutation != "arg3_word_missing":
        win[ARG3_WORD - shift:ARG3_WORD - shift + 4] = dword(
            0 if mutation == "arg3_word_is_zeroed" else FIRST_BUFFER)
    if mutation != "arg2_word_missing":
        win[ARG2_WORD - shift:ARG2_WORD - shift + 4] = dword(
            0 if mutation == "arg2_word_is_zeroed" else SECOND_BUFFER)
    # The cookie check pushes its return word over the same slot the tail call
    # used, so that slot ends up holding the check's site.
    if mutation == "check_call_site_is_wrong":
        win[COUNT_WORD:COUNT_WORD + 4] = dword(0x517995)
    elif mutation != "check_call_site_missing":
        win[COUNT_WORD:COUNT_WORD + 4] = dword(CHECK_RETURN)
    canary = cookie ^ EBP_VALUE
    if mutation == "canary_is_the_cookie_alone":
        canary = cookie
    if mutation == "canary_is_xor_edx":
        canary = cookie ^ SECOND_BUFFER
    if mutation != "canary_missing":
        win[CANARY:CANARY + 4] = dword(canary)
    if mutation == "first_buffer_written":
        win[FIRST:FIRST + 4] = b"\x00" * 4
    guard = bytearray(pattern(GUARD_SIZE, seed))
    if mutation == "guard_written":
        guard = bytearray(b"\x00" * 4) + guard[4:]
    above = bytearray(pattern(0x10, seed))
    above[0:4] = (dword(0) if mutation == "return_word_written"
                  else dword(emu.RET_MAGIC))
    above[4:8] = dword(0 if mutation == "argument_words_cleared" else arg1)
    above[8:12] = dword(0 if mutation == "second_argument_cleared" else arg2)
    return {"calls": tuple(calls), "registers": registers, "esp": esp,
            "win": bytes(win), "guard": bytes(guard), "above": bytes(above)}


MUTATIONS = ("prepare_call_missing", "prepare_ecx_is_not_the_argument",
             "prepare_edx_is_not_the_first_buffer", "prepare_count_is_wrong",
             "prepare_leaves_the_count", "indirect_call_missing",
             "indirect_arg1_is_not_the_second_buffer",
             "indirect_arg2_is_not_the_first_buffer",
             "indirect_arg3_is_not_the_caller_word", "indirect_call_site_is_wrong",
             "indirect_call_site_missing", "tail_call_missing",
             "tail_ecx_is_not_the_second_buffer", "check_call_missing",
             "check_ecx_is_not_the_cookie", "check_call_site_is_wrong",
             "check_call_site_missing", "canary_is_the_cookie_alone",
             "canary_is_xor_edx", "canary_missing", "arg2_word_missing",
             "arg2_word_is_zeroed", "arg3_word_missing", "arg3_word_is_zeroed",
             "first_buffer_written", "guard_written", "ebp_is_not_popped",
             "ret_does_not_pop", "eax_clobbered", "ebx_clobbered",
             "ecx_clobbered", "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_clobbered", "return_word_written", "argument_words_cleared",
             "second_argument_cleared")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if key == "calls":
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return f"record {index}: got={got[index]!r} want={want[index]!r}"
        return f"got={len(got)} records want={len(want)}"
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
    """One emulator running the entry with its four callees hooked, the stand-in
    stored at the loader-filled pointer, and the cookie and the guard the case
    seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        if INDIRECT_SLOT in machine.slots:
            raise SystemExit(f"the stub slot 0x{INDIRECT_SLOT:x} is taken")
        self.calls = []
        machine.hook(PREPARE, self.on_prepare, 1)
        machine.hook(TAIL, self.on_tail, 0)
        machine.hook(CHECK, self.on_check, 0)
        machine.slots[INDIRECT_SLOT] = ("indirect", self.on_indirect)
        machine.w32(INDIRECT_POINTER, INDIRECT_SLOT)

    def on_prepare(self, current):
        """FUN_00517804: the word in ECX, a buffer in EDX and a count on the
        stack, which it takes with it."""
        self.calls.append(("prepare", (
            current.mu.reg_read(UC_X86_REG_ECX),
            current.mu.reg_read(UC_X86_REG_EDX), current.arg(0))))
        return 0

    def on_indirect(self, current):
        """The pointer at 0x6cc4ac: two buffers and the caller's word address."""
        self.calls.append(("indirect", tuple(current.arg(index)
                                             for index in range(3))))
        return (0, 3)

    def on_tail(self, current):
        """FUN_0051740b: the first buffer in ECX."""
        self.calls.append(("tail", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return 0

    def on_check(self, current):
        """FUN_00681a48: the cookie, and a word."""
        self.calls.append(("check", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return CHECK_ANSWER

    def run(self, case):
        """(the first stack word, the second, the cookie, the seed)."""
        machine = self.machine
        mu = machine.mu
        arg1, arg2, cookie, seed = case
        incoming = incoming_of(seed)
        self.calls = []
        machine.w32(COOKIE, cookie)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(WIN_BASE, pattern(WIN_SIZE, seed))
        mu.mem_write(ENTRY_ESP, pattern(0x10, seed))
        machine.call(FUNC, arg1, arg2, limit=CALL_LIMIT,
                     ecx=incoming["ecx"], edx=incoming["edx"],
                     regs=dict((name, incoming[name]) for name in ENTRY_REGISTERS))
        return {"calls": tuple(self.calls), "ended": "return",
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "win": bytes(mu.mem_read(WIN_BASE, WIN_SIZE)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "above": bytes(mu.mem_read(ENTRY_ESP, 0x10))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}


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
                return (f"case {number} FUN_{FUNC:08x} arg1={case[0]:#x} "
                        f"arg2={case[1]:#x} cookie={case[2]:#x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Five shapes: two ordinary words, a null first word, a null second word,
    words that look like pointers into the image, and a zero cookie."""
    return [(1, 2, 0xBB40E64E, 3), (0, 2, 0xBB40E64E, 5), (1, 0, 0xBB40E64E, 7),
            (0x6CC837, 0x7BF1B0, 0xBB40E64E, 11),
            (0x1234, 0x5678, 0, 13)]


def random_case(rng):
    """Two stack words, the cookie and the seed."""
    words = (rng.choice((0, 1, 2, 0x6CC837, 0x7BF1B0, rng.getrandbits(24), MASK)),
             rng.choice((0, 1, 2, 0x6CC837, 0x7BF1B0, rng.getrandbits(24), MASK)))
    cookie = rng.choice((0, 1, 0xBB40E64E, 0x7BF1B0, rng.getrandbits(32)))
    return (words[0], words[1], cookie, rng.getrandbits(24))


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