# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x624740 local time stamp append of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python localtime_stamp_append.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00624740

`FUN_00624740` (61 bytes, 0x624740..0x62477c) takes two stack words and leaves
with `RET 0x8`. It fills a 16-byte local with `GetLocalTime`, reads the four
time fields out of its upper half and hands them, with the two stack words and
the format `"%02u:%02u:%02u.%03u\\t"` at `0x6e8fec`, to `FUN_00413a40`, the
formatted write runtime-support.md line 121 describes.

    00624740  PUSH EBP
    00624741  MOV EBP,ESP
    00624743  SUB ESP,0x10
    00624746  LEA EAX,[EBP - 0x10]        ; the local the time lands in
    00624749  PUSH EAX
    0062474a  CALL dword ptr [0x006cc1d4] ; GetLocalTime
    00624750  MOVZX ECX,word ptr [EBP - 0x2]   ; milliseconds
    00624754  MOVZX EDX,word ptr [EBP - 0x4]   ; seconds
    00624758  MOVZX EAX,word ptr [EBP - 0x6]   ; minutes
    0062475c  PUSH ECX
    0062475d  MOVZX ECX,word ptr [EBP - 0x8]   ; hours
    00624761  PUSH EDX
    00624762  MOV EDX,dword ptr [EBP + 0xc]    ; the second stack word
    00624765  PUSH EAX
    00624766  MOV EAX,dword ptr [EBP + 0x8]    ; the first stack word
    00624769  PUSH ECX
    0062476a  PUSH 0x6e8fec                    ; "%02u:%02u:%02u.%03u\t"
    0062476f  PUSH EDX
    00624770  PUSH EAX
    00624771  CALL 0x00413a40                  ; the formatted write
    00624776  ADD ESP,0x1c
    00624779  MOV ESP,EBP
    0062477b  POP EBP
    0062477c  RET 0x8

`XrefsTo 0x624740` on 2026-12-10 lists no reference, call or data. Both
callees are replaced: `GetLocalTime` fills the local with the four fields the
case picks and the formatter records the seven words it was handed. The
observables are those two calls, the seven registers, `ESP`, the 0x40 bytes
below and at the entry `ESP`, the buffer the first stack word names and a guard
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
from unicorn.x86_const import (UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x624740
NAME = "localtime_stamp_append"
LOCAL_IAT = 0x006CC1D4                    # GetLocalTime
FORMATTER = 0x00413A40                    # the formatted write
FORMAT_AT = 0x006E8FEC                    # "%02u:%02u:%02u.%03u\t"
FORMATTER_RETURN = 0x00624776             # the word the second CALL pushes
TARGET = emu.HEAP + 0x90000               # the buffer the first stack word names
TARGET_TWO = emu.HEAP + 0x91000           # the buffer a mutant may aim at
GUARD = emu.HEAP + 0xA0000                # a buffer the entry must not touch
HEAD_WORDS = (0x0001, 0x0002, 0x0003, 0x0004)   # the local's date half
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                # PUSH EBP
                      "8bec"              # MOV EBP,ESP
                      "83ec10"            # SUB ESP,0x10
                      "8d45f0"            # LEA EAX,[EBP-0x10]
                      "50"                # PUSH EAX
                      "ff15d4c16c00"      # CALL dword ptr [0x6cc1d4]
                      "0fb74dfe"          # MOVZX ECX,word ptr [EBP-0x2]
                      "0fb755fc"          # MOVZX EDX,word ptr [EBP-0x4]
                      "0fb745fa"          # MOVZX EAX,word ptr [EBP-0x6]
                      "51"                # PUSH ECX
                      "0fb74df8"          # MOVZX ECX,word ptr [EBP-0x8]
                      "52"                # PUSH EDX
                      "8b550c"            # MOV EDX,[EBP+0xc]
                      "50"                # PUSH EAX
                      "8b4508"            # MOV EAX,[EBP+0x8]
                      "51"                # PUSH ECX
                      "68ec8f6e00"        # PUSH 0x6e8fec
                      "52"                # PUSH EDX
                      "50"                # PUSH EAX
                      "e8caf2deff"        # CALL 0x00413a40
                      "83c41c"            # ADD ESP,0x1c
                      "8be5"              # MOV ESP,EBP
                      "5d"                # POP EBP
                      "c20800")           # RET 0x8
MASK = 0xFFFFFFFF
WORD_MASK = 0xFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x40
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12                  # the return word plus two stack words
ESP_AFTER_RET = ENTRY_ESP + 4 + 8         # RET 0x8 pops the return and the words
WINDOW_BASE = ENTRY_ESP - STACK_WINDOW
FORMATTER_WORD = 12                       # the pushed return of the second CALL
ARG_ONE = 16
ARG_TWO = 20
FORMAT_WORD = 24
HOUR = 28
MINUTE = 32
SECOND = 36
MILLI = 40
LOCAL = 44                                # the 16-byte local
LOCAL_AT = ENTRY_ESP - 0x14               # the address GetLocalTime is handed
SAVED_EBP = 60
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A buffer with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def word(value):
    return struct.pack("<H", value & WORD_MASK)


def incoming_of(seed):
    """The registers the entry sees."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def local_words(times):
    """The 16 bytes GetLocalTime leaves: the date half then the four fields."""
    return (b"".join(word(v) for v in HEAD_WORDS)
            + b"".join(word(v) for v in times))


def fixed_cases():
    """Six shapes over the two buffers, a zero size and field values that put
    a zero byte where a written byte would show."""
    return [(1, TARGET, 0x40, 0x0012, 0x34, 0x56, 0x0789),
            (2, TARGET_TWO, 0, 0x0000, 0x0000, 0x0000, 0x0000),
            (3, TARGET, 0xFFFF, 0x00FF, 0x00FF, 0x00FF, 0xFFFF),
            (4, TARGET_TWO, 0x10, 0x0100, 0x0200, 0x0300, 0x0400),
            (5, TARGET, 1, 0x000A, 0x000B, 0x000C, 0x000D),
            (6, TARGET_TWO, 0x80, 0x8000, 0x7FFF, 0x1234, 0x0001)]


def random_case(rng):
    """A buffer, a size and four time fields."""
    return (rng.getrandbits(24), rng.choice((TARGET, TARGET_TWO)),
            rng.getrandbits(16),
            rng.getrandbits(16), rng.getrandbits(16),
            rng.getrandbits(16), rng.getrandbits(16))


def model(case, mutation=None):
    """What the entry should leave: the two calls, the registers, ESP, the two
    stack windows, the buffer and the guard."""
    (seed, buffer_at, size, hour, minute, second, milli) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    times = (hour, minute, second, milli)

    ran_local = mutation != "local_call_skipped"
    ran_stamp = mutation != "stamp_call_skipped"
    calls = []
    if ran_local:
        calls.append(("local", LOCAL_AT))
    if ran_stamp:
        calls.append(("stamp", (buffer_at, size, FORMAT_AT)
                      + tuple(times)))
    if mutation == "stamp_aimed_at_the_other_buffer":
        calls[-1] = ("stamp", (TARGET_TWO if buffer_at == TARGET else TARGET,
                               size, FORMAT_AT) + tuple(times))

    if mutation == "fields_rotated":
        times = (minute, second, milli, hour)
    if mutation == "hour_is_the_millisecond":
        times = (milli, minute, second, milli)
    if mutation == "size_is_the_first_word":
        size = buffer_at

    registers["eax"] = 0 if mutation == "answer_is_zero" else 0x5A5A5A5A
    registers["ecx"] = times[0]
    registers["edx"] = size
    if mutation == "ecx_clobbered":
        registers["ecx"] = 0
    if mutation == "edx_clobbered":
        registers["edx"] = 0
    if mutation == "eax_clobbered":
        registers["eax"] = 0
    for name in ("ebx", "esi", "edi", "ebp"):
        if mutation == name + "_clobbered":
            registers[name] = 0

    below = bytearray(pattern(STACK_WINDOW, seed))
    if ran_local:
        below[LOCAL:LOCAL + 16] = local_words(times)
        below[FORMATTER_WORD:FORMATTER_WORD + 4] = dword(FORMATTER_RETURN)
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if ran_stamp:
        below[ARG_ONE:ARG_ONE + 4] = dword(buffer_at)
        below[ARG_TWO:ARG_TWO + 4] = dword(size)
        below[FORMAT_WORD:FORMAT_WORD + 4] = dword(
            0 if mutation == "format_word_zeroed" else FORMAT_AT)
        below[HOUR:HOUR + 4] = dword(times[0])
        below[MINUTE:MINUTE + 4] = dword(times[1])
        below[SECOND:SECOND + 4] = dword(times[2])
        below[MILLI:MILLI + 4] = dword(times[3])
        if mutation == "arg_one_missing":
            below[ARG_ONE:ARG_ONE + 4] = dword(0)
    if mutation == "below_written":
        below[0:4] = dword(0)

    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = dword(emu.RET_MAGIC)
    above[4:8] = dword(buffer_at)
    above[8:12] = dword(size)
    if mutation == "above_written":
        above[0:4] = dword(0)

    target = pattern(0x20, seed)
    target_two = pattern(0x20, seed)
    if mutation == "target_written":
        if buffer_at == TARGET:
            target = b"\x00" * 4 + target[4:]
        else:
            target_two = b"\x00" * 4 + target_two[4:]
    guard = pattern(0x20, seed)
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]

    if mutation == "ret_is_not_eight":
        esp = ENTRY_ESP + 4
    elif mutation == "esp_off_by_four":
        esp = ESP_AFTER_RET - 4
    else:
        esp = ESP_AFTER_RET
    return {"calls": tuple(calls),
            "registers": dict((n, registers[n]) for n in REGISTERS),
            "esp": esp, "below": bytes(below), "above": bytes(above),
            "target": target, "target_two": target_two, "guard": guard}


MUTATIONS = ("local_call_skipped", "stamp_call_skipped",
             "stamp_aimed_at_the_other_buffer", "fields_rotated",
             "hour_is_the_millisecond", "size_is_the_first_word",
             "answer_is_zero", "format_word_zeroed", "arg_one_missing",
             "eax_clobbered", "ebx_clobbered", "ecx_clobbered",
             "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_clobbered", "saved_ebp_missing", "ret_is_not_eight",
             "esp_off_by_four", "below_written", "above_written",
             "target_written", "guard_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if key == "calls":
        return f"got={got!r} want={want!r}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    for index in range(min(len(got), len(want))):
        if got[index] != want[index]:
            return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                    f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
    return f"length got={len(got)} want={len(want)}"


class Rig:
    """One emulator with GetLocalTime and the formatted write replaced."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.times = (0, 0, 0, 0)
        self.answer = 0x5A5A5A5A
        stub = machine.r32(LOCAL_IAT)
        machine.slots[stub] = ("GetLocalTime", self.on_local)
        machine.hook(FORMATTER, self.on_stamp, 0)

    def on_local(self, current):
        """GetLocalTime: the buffer it was handed and the fields to leave."""
        handed = current.arg(0)
        self.calls.append(("local", handed))
        current.mu.mem_write(handed, local_words(self.times))
        return (1, 1)

    def on_stamp(self, current):
        """The formatted write: the seven words it was handed."""
        self.calls.append(("stamp", tuple(current.arg(i) for i in range(7))))
        return self.answer

    def run(self, case):
        """(the seed, the buffer, the size, the four time fields)."""
        machine = self.machine
        mu = machine.mu
        (seed, buffer_at, size, hour, minute, second, milli) = case
        registers = dict(incoming_of(seed))
        mu.mem_write(TARGET, pattern(0x20, seed))
        mu.mem_write(TARGET_TWO, pattern(0x20, seed))
        mu.mem_write(GUARD, pattern(0x20, seed))
        mu.mem_write(WINDOW_BASE, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        self.calls = []
        self.times = (hour, minute, second, milli)
        self.answer = 0x5A5A5A5A
        machine.call(FUNC, buffer_at, size, limit=CALL_LIMIT, regs=registers)
        return {"calls": tuple(self.calls),
                "registers": dict(
                    (name, mu.reg_read(getattr(x86_const,
                                               "UC_X86_REG_" + name.upper())))
                    for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(WINDOW_BASE, STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "target": bytes(mu.mem_read(TARGET, 0x20)),
                "target_two": bytes(mu.mem_read(TARGET_TWO, 0x20)),
                "guard": bytes(mu.mem_read(GUARD, 0x20))}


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:08x} "
                        f"buffer=0x{case[1]:08x} size=0x{case[2]:04x} "
                        f"{key}: {describe(key, got[key], want[key])}")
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
    print(f"ok: {max(options.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} "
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