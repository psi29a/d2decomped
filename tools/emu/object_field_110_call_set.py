# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x6bc560 connect setup of game.exe 1.14d, against a model transcribed
from its disassembly.

Run: cd tools/emu && .venv/bin/python object_field_110_call_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006bc560

`FUN_006bc560` (50 bytes, 0x6bc560..0x6bc591) takes one stack word, the object,
and returns 1 with `RET 0x4`. It keeps the object in `ESI`, reads `[ESI+0x10c]`
into `EDX`, takes the address of the embedded block at `[ESI+0x128]` into `EAX`
and calls `FUN_0040e230` with `ECX` = `ESI+0x8` and three stack words: the
address `0x6bc3a0`, the object and that block address. safesock.md reads
`FUN_0040e230` as a blocking connect that forwards its three stack words to
`FUN_0040d8e0` with flags 0, so the three words are the callee's to clean. The
pointer it returns lands in `[ESI+0x110]`, the field `object_field_110_get`
(`FUN_006bc810`) and `member_110_call_guarded` (`FUN_006bc860`) read, and `EAX`
is then set to 1.

    006bc560  PUSH EBP
    006bc561  MOV EBP,ESP
    006bc563  PUSH ESI
    006bc564  MOV ESI,dword ptr [EBP + 0x8]   ; the object
    006bc567  MOV EDX,dword ptr [ESI + 0x10c]
    006bc56d  LEA EAX,[ESI + 0x128]           ; the embedded block
    006bc573  PUSH EAX
    006bc574  PUSH ESI
    006bc575  PUSH 0x6bc3a0                   ; code, a callback address
    006bc57a  LEA ECX,[ESI + 0x8]
    006bc57d  CALL 0x0040e230                 ; the blocking connect
    006bc582  MOV dword ptr [ESI + 0x110],EAX
    006bc588  MOV EAX,0x1
    006bc58d  POP ESI
    006bc58e  POP EBP
    006bc58f  RET 0x4

`FUN_0040e230` is hooked, so what this claims is the three words and `ECX` the
connect is handed, the pointer stored at `+0x110`, the 1 the entry returns, the
registers, the ESP and the two stack windows. `XrefsTo 0x6bc560` on 2026-12-10
lists no reference, call or data. The object block carries a pattern with
`+0x10c` and `+0x110` set to values of their own, so a store that does not land
shows; the fixed cases walk four `+0x10c` values and four seeds, the random
cases draw them at random. `--mutation-check` plants one defect at a time in
the model and requires each of them to be caught. Checks game.exe only.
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
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x6BC560
NAME = "object_field_110_call_set"
CALLBACK = 0x6BC3A0                         # code the connect is handed
CONNECT = 0x40E230                          # the blocking connect, safesock.md
CONNECT_ANSWER = 0x0000CAFE                 # what the hooked connect returns
CALL_RETURN = 0x006BC582                    # the word the CALL to the connect leaves
OBJECT = emu.HEAP + 0x20000                 # the object the stack word names
OBJECT_WINDOW = 0x140
VALUE_OFFSET = 0x10C                        # the dword EDX reads
FIELD_OFFSET = 0x110                        # where the answer is stored
BLOCK_OFFSET = 0x128                        # the embedded block handed over
HANDLE_OFFSET = 0x8                         # what ECX points at
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"             # PUSH EBP, MOV EBP,ESP
                      "56"                 # PUSH ESI
                      "8b7508"             # MOV ESI,[EBP+0x8]
                      "8b960c010000"       # MOV EDX,[ESI+0x10c]
                      "8d8628010000"       # LEA EAX,[ESI+0x128]
                      "50"                 # PUSH EAX
                      "56"                 # PUSH ESI
                      "68a0c36b00"         # PUSH 0x6bc3a0
                      "8d4e08"             # LEA ECX,[ESI+0x8]
                      "e8ae1cd5ff"         # CALL FUN_0040E230
                      "898610010000"       # MOV [ESI+0x110],EAX
                      "b801000000"         # MOV EAX,0x1
                      "5e"                 # POP ESI
                      "5d"                 # POP EBP
                      "c20400")            # RET 0x4
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                     # the return word and the one stack word
ESP_AFTER_RET = ENTRY_ESP + 8               # the return word, then RET 0x4
EBP_OF = ENTRY_ESP - 4                      # after PUSH EBP
SAVED_EBP = 28                              # the POP EBP word, at ENTRY_ESP - 4
SAVED_ESI = 24                              # the PUSH ESI word, at ENTRY_ESP - 8
BLOCK_INDEX = 20                            # the first push, at ENTRY_ESP - 0xc
OBJECT_INDEX = 16                           # the second push, at ENTRY_ESP - 0x10
CALLBACK_INDEX = 12                         # the last push, at ENTRY_ESP - 0x14
RETURN_INDEX = 8                            # the CALL return, at ENTRY_ESP - 0x18
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Fatal(Exception):
    """Raised when the entry does not reach its return."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees: one value each, the object on the stack."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """Four +0x10c values: 0, 1, a heap address and 0xffffffff."""
    return [(value, number + 1) for number, value in
            enumerate((0x00000000, 0x00000001, emu.HEAP + 0x9000, 0xFFFFFFFF))]


def random_case(rng):
    """A +0x10c value and a seed for the block pattern."""
    return (rng.choice((0, 1, rng.getrandbits(32), rng.getrandbits(1) << 31)),
            rng.getrandbits(24))


def object_of(value, seed):
    """The 0x140 bytes the object comes with: a pattern, +0x10c and +0x110 set."""
    block = bytearray(pattern(OBJECT_WINDOW, seed))
    block[VALUE_OFFSET:VALUE_OFFSET + 4] = dword(value)
    block[FIELD_OFFSET:FIELD_OFFSET + 4] = dword(0xDEADBEEF)
    return bytes(block)


def model(case, mutation=None):
    """What the entry should leave: the connect it makes, the seven registers,
    the ESP and the three readback blocks."""
    (value, seed) = case
    incoming = incoming_of(seed)
    block_address = OBJECT + BLOCK_OFFSET
    handle = OBJECT + HANDLE_OFFSET
    if mutation == "handle_offset_is_zero":
        handle = OBJECT
    elif mutation == "handle_offset_is_4":
        handle = OBJECT + 4
    first = block_address
    if mutation == "block_offset_is_0x120":
        first = OBJECT + 0x120
    elif mutation == "first_word_is_object":
        first = OBJECT
    second = OBJECT
    if mutation == "second_word_is_handle":
        second = handle
    third = CALLBACK
    if mutation == "third_word_is_zero":
        third = 0
    elif mutation == "third_word_is_object":
        third = OBJECT
    calls = [("connect", (handle, third, second, first))]
    if mutation == "connect_not_called":
        calls = []
    if mutation == "push_order_swapped":
        calls = [("connect", (handle, second, third, first))]
    stored = CONNECT_ANSWER
    if mutation == "field_110_not_written":
        stored = 0xDEADBEEF
    elif mutation == "field_110_is_one":
        stored = 1
    elif mutation == "field_110_is_block":
        stored = block_address
    registers = dict(incoming)
    registers["eax"] = 1
    registers["ecx"] = handle
    registers["edx"] = value
    registers["esi"] = incoming["esi"]
    if mutation == "eax_is_the_answer":
        registers["eax"] = CONNECT_ANSWER
    elif mutation == "eax_not_set":
        registers["eax"] = incoming["eax"]
    elif mutation == "eax_clobbered":
        registers["eax"] = 0
    if mutation == "ecx_kept":
        registers["ecx"] = incoming["ecx"]
    if mutation == "edx_kept":
        registers["edx"] = incoming["edx"]
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    if mutation == "esi_not_restored":
        registers["esi"] = OBJECT
    if mutation == "ebp_not_restored":
        registers["ebp"] = EBP_OF
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    below[CALLBACK_INDEX:CALLBACK_INDEX + 4] = dword(CALLBACK)
    below[OBJECT_INDEX:OBJECT_INDEX + 4] = dword(OBJECT)
    below[BLOCK_INDEX:BLOCK_INDEX + 4] = dword(first)
    below[RETURN_INDEX:RETURN_INDEX + 4] = dword(CALL_RETURN)
    if mutation == "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = pattern(STACK_WINDOW, seed)[SAVED_EBP:
                                                                     SAVED_EBP + 4]
    if mutation == "saved_esi_missing":
        below[SAVED_ESI:SAVED_ESI + 4] = pattern(STACK_WINDOW, seed)[SAVED_ESI:
                                                                     SAVED_ESI + 4]
    if mutation == "call_return_missing":
        below[RETURN_INDEX:RETURN_INDEX + 4] = pattern(STACK_WINDOW, seed)[RETURN_INDEX:
                                                                          RETURN_INDEX + 4]
    if mutation == "pushed_words_missing":
        raw = pattern(STACK_WINDOW, seed)
        below[BLOCK_INDEX:BLOCK_INDEX + 4] = raw[BLOCK_INDEX:BLOCK_INDEX + 4]
        below[OBJECT_INDEX:OBJECT_INDEX + 4] = raw[OBJECT_INDEX:OBJECT_INDEX + 4]
    if mutation == "below_written":
        below[0:4] = dword(0)
    obj = object_of(value, seed)
    obj = obj[0:FIELD_OFFSET] + dword(stored) + obj[FIELD_OFFSET + 4:]
    if mutation == "object_written_elsewhere":
        obj = obj[0:0x100] + dword(0) + obj[0x104:]
    above = dword(emu.RET_MAGIC) + dword(OBJECT) + pattern(STACK_WINDOW, seed)[8:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ESP_AFTER_RET - 4
    elif mutation == "esp_off_by_eight":
        esp = ESP_AFTER_RET - 8
    bundle = {"calls": tuple(calls), "esp": esp, "object": obj,
              "below": bytes(below), "above": bytes(above)}
    bundle.update(registers)
    return bundle


MUTATIONS = ("handle_offset_is_zero", "handle_offset_is_4", "block_offset_is_0x120",
             "first_word_is_object", "second_word_is_handle", "third_word_is_zero",
             "third_word_is_object", "connect_not_called", "push_order_swapped",
             "field_110_not_written", "field_110_is_one", "field_110_is_block",
             "object_written_elsewhere", "eax_is_the_answer", "eax_not_set",
             "eax_clobbered", "ecx_kept", "edx_kept", "ebx_clobbered",
             "edi_clobbered", "esi_not_restored", "ebp_not_restored",
             "saved_ebp_missing", "saved_esi_missing", "call_return_missing",
             "pushed_words_missing", "below_written", "above_written",
             "esp_off_by_four", "esp_off_by_eight")


def hexcalls(calls):
    """The call log with its words in hex, so a failure line stays readable."""
    return "(" + ", ".join(f"('{name}', ({', '.join(f'0x{v:08x}' for v in words)}))"
                           for name, words in calls) + ")"


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "calls":
        return f"got={hexcalls(got)} want={hexcalls(want)}"
    if key in ("object", "below", "above"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the connect hooked; each case refills the object."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        machine.hook(CONNECT, self.on_connect, 3)

    def on_connect(self, current):
        """FUN_0040E230: ECX and the three stack words."""
        self.calls.append(("connect", (current.mu.reg_read(UC_X86_REG_ECX),
                                       current.arg(0), current.arg(1),
                                       current.arg(2))))
        return CONNECT_ANSWER

    def run(self, case):
        """(the +0x10c value, the seed): run the entry and read back."""
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case[1])
        self.calls = []
        mu.mem_write(OBJECT, object_of(case[0], case[1]))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, case[1]))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, case[1]))
        machine.call(FUNC, OBJECT, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"calls": tuple(self.calls),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "object": bytes(mu.mem_read(OBJECT, OBJECT_WINDOW)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                             STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                                                      "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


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
        for key in ("calls", "esp", "object", "below", "above") + REGISTERS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[1]:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{got['eip']:08x}")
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
            if not message:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {message}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()