# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x5069f0 control type 9 pair store of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python control_type9_pair_store.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005069f0

`FUN_005069f0` (72 bytes, 0x5069f0..0x506a37) takes three stack arguments, a
record, a pair's low dword and its high dword, removes them with `RET 0xc` and
answers 1. The record's first dword is a type tag; anything but 9 runs the
internal error path.

    005069f0  PUSH EBP
    005069f1  MOV EBP,ESP
    005069f3  MOV EAX,dword ptr [EBP + 0x8]  ; the record
    005069f6  CMP dword ptr [EAX],0x9        ; the type tag
    005069f9  JZ 0x00506a17
    005069fb  PUSH 0x7b                      ; the line
    005069fd  CALL 0x00408090                ; the call site
    00506a02  PUSH EAX
    00506a03  PUSH 0x6cc837                  ; the empty file name
    00506a08  CALL 0x00408a60                ; the diagnostic
    00506a0d  ADD ESP,0xc
    00506a10  PUSH -0x1
    00506a12  CALL 0x00681e09                ; the fatal exit
    00506a17  MOV ECX,dword ptr [EBP + 0xc]  ; the pair's low dword
    00506a1a  MOV EDX,dword ptr [EBP + 0x10] ; and its high dword
    00506a1d  MOV dword ptr [EAX + 0xc],ECX
    00506a20  MOV dword ptr [EAX + 0x10],EDX
    00506a23  MOV dword ptr [EAX + 0x148],ECX
    00506a29  MOV dword ptr [EAX + 0x14c],EDX
    00506a2f  MOV EAX,0x1
    00506a34  POP EBP
    00506a35  RET 0xc

The pair is written twice, once at `+0xc`/`+0x10` and once at `+0x148`/`+0x14c`.
The tag test is the same shape as `FUN_00506a40` (`control_destroy_type9`,
frontier-ring.md), which asserts the same tag at line `0x8c`; this one asserts it
at line `0x7b`. `XrefsTo 0x5069f0` on 2026-12-10 lists no reference. The
observables are the three calls with their words, the record, the seven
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

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x5069F0
NAME = "control_type9_pair_store"
TYPE = 9                                  # the tag the record must carry
LINE = 0x7B                               # the line the error path pushes
ADDRESS_CALL = 0x408090                   # FUN_00408090, hands back its call site
REPORT = 0x408A60                         # FUN_00408a60, the diagnostic
TEXT = 0x6CC837                           # DAT_006cc837, the empty file name
OTHER_TEXT = emu.HEAP + 0x80000           # a stand-in the model can claim instead
FATAL_EXIT = 0x681E09                     # FUN_00681e09, exit(-1)
SITE = 0x506A02                           # the address FUN_00408090 hands back
REPORT_RETURN = 0x506A0D                  # the address the diagnostic CALL left
EXIT_RETURN = 0x506A17                    # the address the exit CALL left
RECORD = emu.HEAP + 0x100000              # the record the first word names
RECORD_SIZE = 0x160
TAG_OFFSET = 0x0                          # the type tag
LOW_OFFSET = 0xC                          # the pair's first home
HIGH_OFFSET = 0x10
SECOND_LOW = 0x148                        # the pair's second home
SECOND_HIGH = 0x14C
GUARD = emu.HEAP + 0x40000                # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"            # PUSH EBP, MOV EBP,ESP
                      "8b4508"            # MOV EAX,[EBP+0x8]
                      "833809"            # CMP dword ptr [EAX],0x9
                      "741c"              # JZ 0x506a17
                      "6a7b"              # PUSH 0x7b
                      "e88e16f0ff"        # CALL FUN_00408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e85320f0ff"        # CALL FUN_00408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -0x1
                      "e8f2b31700"        # CALL FUN_00681e09
                      "8b4d0c"            # MOV ECX,[EBP+0xc]
                      "8b5510"            # MOV EDX,[EBP+0x10]
                      "89480c"            # MOV [EAX+0xc],ECX
                      "895010"            # MOV [EAX+0x10],EDX
                      "898848010000"      # MOV [EAX+0x148],ECX
                      "89904c010000"      # MOV [EAX+0x14c],EDX
                      "b801000000"        # MOV EAX,0x1
                      "5d"                # POP EBP
                      "c20c00")           # RET 0xc
assert len(STOCK) == 0x506A38 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 16                  # the return word plus three words
ESP_AFTER_RET = ENTRY_ESP + 4 + 0xC       # RET 0xc pops the return and three
ARG_RECORD = 4                            # ENTRY_ESP + 0x4
ARG_LOW = 8                               # ENTRY_ESP + 0x8
ARG_HIGH = 0xC                            # ENTRY_ESP + 0xC
EXIT_WORD = 0x18                          # ENTRY_ESP - 0x8, the PUSH -0x1
EXIT_RET = 0x14                           # ENTRY_ESP - 0xc, the exit CALL's word
TEXT_WORD = 0x10                          # ENTRY_ESP - 0x10, the file name
REPORT_RET = 0xC                          # ENTRY_ESP - 0x14, the diagnostic's word
SAVED_EBP = 0x1C                          # ENTRY_ESP - 0x4
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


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
            "ebp": 0x7FFE0000 + low, "edx": 0x99990000 + low,
            "ecx": 0x0C0C0000 + low}


def text_of(mutation):
    return OTHER_TEXT if mutation == "text_is_not_empty" else TEXT


def fixed_cases():
    """Five shapes: two tags of 9 and three that run the error path."""
    return [(9, 0x11, 0x22, 96),
            (9, 0, 0xFFFFFFFF, 97),
            (8, 0x33, 0x44, 98),
            (0, 1, 2, 99),
            (10, 0x7FFFFFFF, 0x80000000, 100)]


def random_case(rng):
    """The tag, the pair and the seed."""
    return (rng.choice((9, 9, 9, rng.randrange(0, 20))),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(24))


def seed_record(case):
    """The record as the rig leaves it: the pattern and the tag, no pair."""
    (tag, low, high, seed) = case
    image = bytearray(pattern(RECORD_SIZE, seed))
    image[TAG_OFFSET:TAG_OFFSET + 4] = dword(tag)
    return bytes(image)


def record_of(case, mutation):
    """The record buffer with the pair written where the body writes it."""
    (tag, low, high, seed) = case
    image = bytearray(pattern(RECORD_SIZE, seed))
    image[TAG_OFFSET:TAG_OFFSET + 4] = dword(tag)
    if tag == TYPE:
        second_low, second_high = SECOND_LOW, SECOND_HIGH
        if mutation == "second_pair_swapped":
            second_low, second_high = SECOND_HIGH, SECOND_LOW
        if mutation == "first_pair_swapped":
            low, high = high, low
        if mutation != "low_store_missing":
            image[LOW_OFFSET:LOW_OFFSET + 4] = dword(low)
        if mutation != "high_store_missing":
            image[HIGH_OFFSET:HIGH_OFFSET + 4] = dword(high)
        if mutation != "second_low_store_missing":
            image[second_low:second_low + 4] = dword(low)
        if mutation != "second_high_store_missing":
            image[second_high:second_high + 4] = dword(high)
        if mutation == "low_offset_is_not_c":
            image[0x120:0x124] = dword(low)
        if mutation == "second_offset_is_not_148":
            image[0x140:0x144] = dword(low)
    return bytes(image)


def model(case, mutation=None):
    """What the entry should leave: the calls, the record, the registers, `ESP`
    and the two stack windows."""
    (tag, low, high, seed) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    if mutation == "type_check_is_not_nine":
        runs = tag != 8
    elif mutation == "type_check_missing":
        runs = True
    else:
        runs = tag == TYPE

    calls = []
    below = bytearray(pattern(STACK_WINDOW, seed))
    if runs:
        registers["eax"] = 1 if mutation != "eax_is_not_one" else 0
        registers["ecx"] = 0 if mutation == "ecx_is_not_the_low" else low
        registers["edx"] = 0 if mutation == "edx_is_not_the_high" else high
        if mutation != "saved_ebp_missing":
            below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
        if mutation == "ret_is_not_4":
            esp = ENTRY_ESP + 8
        else:
            esp = ESP_AFTER_RET
        ended = "return"
    else:
        registers["eax"] = 0            # the diagnostic answers 0, then the exit
        registers["ebp"] = ENTRY_ESP - 4   # MOV EBP,ESP and the path has no POP
        if mutation != "address_call_missing":
            calls.append(("address", (SITE,)))
        if mutation != "report_call_missing":
            line = LINE + 1 if mutation == "line_is_plus_one" else LINE
            if mutation == "line_is_not_0x7b":
                line = 0x7C
            calls.append(("report", (text_of(mutation), SITE, line)))
        if mutation != "exit_call_missing":
            word = 0 if mutation == "exit_word_is_not_minus_one" else MASK
            calls.append(("exit", (word,)))
        if mutation != "exit_word_missing":
            below[EXIT_WORD:EXIT_WORD + 4] = dword(
                0 if mutation == "exit_word_is_not_minus_one" else MASK)
        if mutation != "exit_return_missing":
            below[EXIT_RET:EXIT_RET + 4] = dword(EXIT_RETURN)
        if mutation != "text_word_missing":
            below[TEXT_WORD:TEXT_WORD + 4] = dword(text_of(mutation))
        if mutation != "report_return_missing":
            below[REPORT_RET:REPORT_RET + 4] = dword(REPORT_RETURN)
        if mutation != "saved_ebp_missing":
            below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
        esp = ENTRY_ESP - 0xC
        ended = "exit"

    for name in ("ebx", "esi", "edi", "ebp"):
        if mutation == f"{name}_clobbered":
            registers[name] = 0

    record = record_of(case, mutation)
    if mutation == "record_written":
        record = b"\x00" * 4 + record[4:]
    return {"calls": tuple(calls), "ended": ended, "record": record,
            "registers": registers, "esp": esp, "below": bytes(below),
            "above": above_of(case, mutation), "guard": guard_of(case, mutation)}


def above_of(case, mutation):
    """The 0x20 bytes at the entry ESP: the return word and the three words."""
    (tag, low, high, seed) = case
    above = bytearray(pattern(STACK_WINDOW, seed))
    if mutation == "return_word_written":
        above[0:4] = dword(0)
    else:
        above[0:4] = dword(emu.RET_MAGIC)
    above[ARG_RECORD:ARG_RECORD + 4] = dword(RECORD)
    above[ARG_LOW:ARG_LOW + 4] = dword(low)
    above[ARG_HIGH:ARG_HIGH + 4] = dword(high)
    if mutation == "above_word_written":
        above[16:20] = dword(0)
    return bytes(above)


def guard_of(case, mutation):
    """The guard buffer, which the entry must leave alone."""
    guard = pattern(GUARD_SIZE, case[3])
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]
    return bytes(guard)


MUTATIONS = ("type_check_is_not_nine", "type_check_missing", "address_call_missing",
             "report_call_missing", "exit_call_missing", "line_is_not_0x7b",
             "line_is_plus_one", "text_is_not_empty", "exit_word_is_not_minus_one",
             "low_store_missing", "high_store_missing", "second_low_store_missing",
             "second_high_store_missing", "first_pair_swapped",
             "second_pair_swapped", "low_offset_is_not_c",
             "second_offset_is_not_148", "eax_is_not_one", "ecx_is_not_the_low",
             "edx_is_not_the_high", "ebx_clobbered", "esi_clobbered",
             "edi_clobbered", "ebp_clobbered", "saved_ebp_missing",
             "exit_return_missing", "report_return_missing", "text_word_missing",
             "exit_word_missing", "ret_is_not_4", "above_word_written",
             "return_word_written", "record_written", "guard_written")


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
    """One emulator running the entry with the three error-path callees hooked
    and the record and the guard the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.exit_esp = 0
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)

    def on_address(self, current):
        """FUN_00408090: four bytes that hand back the address their CALL left."""
        site = current.r32(current.mu.reg_read(UC_X86_REG_ESP))
        self.calls.append(("address", (site,)))
        return site

    def on_report(self, current):
        """FUN_00408a60: the file name, the call site and the line, and 0."""
        self.calls.append(("report", tuple(current.arg(index)
                                           for index in range(3))))
        return 0

    def on_exit(self, current):
        """FUN_00681e09: the fatal exit, which the real code does not pass."""
        self.exit_esp = current.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("exit", (current.arg(0),)))
        raise Fatal(current.arg(0))

    def run(self, case):
        """(the tag, the pair's low dword, its high dword, the seed)."""
        machine = self.machine
        mu = machine.mu
        (tag, low, high, seed) = case
        incoming = incoming_of(seed)
        self.calls = []
        self.exit_esp = 0
        mu.mem_write(RECORD, seed_record(case))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        ended = "return"
        try:
            machine.call(FUNC, RECORD, low, high, limit=CALL_LIMIT,
                         ecx=incoming["ecx"], edx=incoming["edx"],
                         regs=dict((name, incoming[name])
                                   for name in ENTRY_REGISTERS))
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "record": bytes(mu.mem_read(RECORD, RECORD_SIZE)),
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": (self.exit_esp if ended == "exit" else
                        mu.reg_read(UC_X86_REG_ESP)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE))}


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
                return (f"case {number} FUN_{FUNC:08x} tag={case[0]} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if got["ended"] != "exit" and eip != emu.RET_MAGIC:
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
    fixed = len(fixed_cases())
    print(f"ok: {max(options.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)")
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