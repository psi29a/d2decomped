# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x507d70 kind-10 setter of game.exe 1.14d, against a model transcribed
from its disassembly.

Run: cd tools/emu && .venv/bin/python type_10_float_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00507d70

`FUN_00507d70` (54 bytes, 0x507d70..0x507da5) takes two stack words and cleans
both with `RET 0x8`. The first is the control, the second a float. It compares
the control's first dword with 0xa, the kind char-create-table.md lists for
`FUN_00507e50`, and a control of that kind takes the `JZ` straight to the
`FLD`/`FSTP` pair: the float is copied into `[control + 0x40]` and `EAX` is set
to 1. Any other kind runs the internal-error path runtime-support.md describes
for `FUN_00408090`: the line constant `0x3a` is pushed to `FUN_00408090`, whose
four bytes hand back the address of the instruction after that call, and the
three words left on the stack then go to the diagnostic `FUN_00408a60` as
`(&DAT_006cc837, <that address>, 0x3a)`; `ADD ESP,0xc` drops the line word the
first call left plus those two, and `FUN_00681e09(-1)` is the fatal exit, which
the decompiler marks as not returning.

    00507d70  PUSH EBP
    00507d71  MOV EBP,ESP
    00507d73  MOV EAX,dword ptr [EBP + 0x8]   ; the control
    00507d76  CMP dword ptr [EAX],0xa         ; the kind
    00507d79  JZ 0x00507d97                   ; kind 0xa skips the path
    00507d7b  PUSH 0x3a
    00507d7d  CALL 0x00408090                 ; the line, unread; EAX = the call site
    00507d82  PUSH EAX
    00507d83  PUSH 0x6cc837                   ; DAT_006cc837
    00507d88  CALL 0x00408a60                 ; the diagnostic, three words
    00507d8d  ADD ESP,0xc
    00507d90  PUSH -0x1
    00507d92  CALL 0x00681e09                 ; exit(-1)
    00507d97  FLD float ptr [EBP + 0xc]       ; the second stack word
    00507d9a  FSTP float ptr [EAX + 0x40]
    00507d9d  MOV EAX,0x1
    00507da2  POP EBP
    00507da3  RET 0x8

The three callees are hooked, so what this claims is the kind test, the order of
the calls, the words each of them is handed, the stack cleanup between them, the
float that lands at `+0x40` and the frame the entry leaves. `XrefsTo 0x507d70`
on 2026-12-10 lists no reference, call or data. The control block carries a
pattern with a sentinel at `+0x40`, so a store that does not land shows; the
fixed cases walk six kinds and five floats, the random cases draw a kind and a
float at random. The floats are the finite ones with an exponent that is neither
zero nor all ones, which the x87 pair copies bit for bit. `--mutation-check`
plants one defect at a time in the model and requires each of them to be caught.
Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x507D70
NAME = "type_10_float_set"
KIND = 0xA                                  # the kind the control's first dword must hold
LINE = 0x3A                                 # the line constant the path pushes
ADDRESS_CALL = 0x408090                     # FUN_00408090, four bytes, hands back its call site
REPORT = 0x408A60                          # FUN_00408a60, the diagnostic
TEXT = 0x6CC837                            # DAT_006cc837
FATAL_EXIT = 0x681E09                      # FUN_00681e09, exit(-1)
SITE = 0x507D82                            # the address FUN_00408090 hands back
REPORT_RETURN = 0x507D8D                   # the address the report call pushes
EXIT_RETURN = 0x507D97                     # the address the exit call pushes
FIELD = 0x40                               # where the float lands
OBJECT = emu.HEAP + 0x20000                # the control the first stack word names
OBJECT_WINDOW = 0x60
SENTINEL = 0x5A5A0000                      # what +0x40 holds before the entry runs
FLOAT_ONE = 0x3F800000
FLOAT_ZERO = 0x00000000
FLOAT_HALF = 0x3F000000
FLOAT_NEG = 0xBF000000
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"            # PUSH EBP, MOV EBP,ESP
                      "8b4508"            # MOV EAX,[EBP+0x8]
                      "83380a"            # CMP dword ptr [EAX],0xa
                      "741c"              # JZ 0x507d97
                      "6a3a"              # PUSH 0x3a
                      "e80e03f0ff"        # CALL FUN_00408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e8d30cf0ff"        # CALL FUN_00408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -1
                      "e872a01700"        # CALL FUN_00681e09
                      "d9450c"            # FLD float ptr [EBP+0xc]
                      "d95840"            # FSTP float ptr [EAX+0x40]
                      "b801000000"        # MOV EAX,0x1
                      "5d"                # POP EBP
                      "c20800")           # RET 0x8
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12                   # the return word and the two stack words
ESP_AFTER_RET = ENTRY_ESP + 12             # RET 0x8 pops the return word and both words
SAVED_EBP = 28                             # the PUSH EBP word inside the below window
REPORT_RETURN_INDEX = 12                   # the report call's return, at ENTRY_ESP - 0x14
TEXT_INDEX = 16                            # the second report word, at ENTRY_ESP - 0x10
EXIT_RETURN_INDEX = 20                     # the exit call's return, at ENTRY_ESP - 0xc
EXIT_CODE_INDEX = 24                       # the PUSH -1 word, at ENTRY_ESP - 0x8
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
BLOCKS = ("object", "below", "above")


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees; the two stack words carry the arguments."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def random_float(rng):
    """A float with an exponent that is neither zero nor all ones."""
    bits = rng.getrandbits(32)
    while not 0 < (bits >> 23) & 0xFF < 0xFF:
        bits = rng.getrandbits(32)
    return bits


def fixed_cases():
    """Six kinds and five floats: the kind twice more, then 9, 0xb, 0 and a word
    whose low byte is 0xa while the dword is not."""
    kinds = (KIND, KIND, 0x9, 0xB, 0x0, 0xA0A)
    floats = (FLOAT_ONE, FLOAT_ZERO, FLOAT_HALF, FLOAT_ONE, FLOAT_NEG, FLOAT_ONE)
    return [(kinds[number], floats[number], number + 1) for number in range(len(kinds))]


def random_case(rng):
    """A kind, a float and a seed; three cases in four carry the kind 0xa."""
    kind = rng.choice((KIND, KIND, KIND, rng.getrandbits(32)))
    return (kind, random_float(rng), rng.getrandbits(24))


def takes_path(kind, mutation):
    """Whether the entry takes the internal-error path for this kind."""
    if mutation == "type_check_is_nine":
        return kind != 9
    if mutation == "type_check_is_eleven":
        return kind != 0xB
    if mutation == "type_test_is_byte":
        return kind & 0xFF != KIND
    if mutation == "type_word_ignored":
        return False
    if mutation == "branch_inverted":
        return kind == KIND
    return kind != KIND


def path_calls(mutation):
    """The calls of the internal-error path in order, with the words handed."""
    line = LINE
    if mutation == "line_is_0x39":
        line = LINE - 1
    elif mutation == "line_is_0x3b":
        line = LINE + 1
    site = 0 if mutation == "report_site_is_zero" else SITE
    text = 0 if mutation == "report_text_is_zero" else TEXT
    reported = ((site, text, line) if mutation == "report_args_swapped"
                else (text, site, line))
    if mutation == "report_line_is_zero":
        reported = reported[:2] + (0,)
    calls = [] if mutation == "address_call_skipped" else [("address", (line,))]
    calls.append(("report", reported))
    if mutation != "exit_call_skipped":
        calls.append(("exit", (0 if mutation == "exit_code_is_zero" else MASK,)))
    return tuple(calls)


def initial_of(kind, seed):
    """The 0x60 bytes the control comes in with: the kind word, the pattern and
    the sentinel at +0x40, and nothing the entry is supposed to write."""
    block = bytearray(pattern(OBJECT_WINDOW, seed))
    block[0:4] = dword(kind)
    block[FIELD:FIELD + 4] = dword(SENTINEL)
    return bytes(block)


def control_of(kind, bits, seed, mutation=None):
    """The 0x60 bytes the control comes with, and the +0x40 the entry should leave."""
    block = bytearray(pattern(OBJECT_WINDOW, seed))
    block[0:4] = dword(kind)
    block[FIELD:FIELD + 4] = dword(SENTINEL)
    if takes_path(kind, mutation):
        return bytes(block)
    at = FIELD
    if mutation == "float_offset_is_0x3c":
        at = FIELD - 4
    elif mutation == "float_offset_is_0x44":
        at = FIELD + 4
    stored = bits
    if mutation == "float_is_zero":
        stored = 0
    elif mutation == "float_from_type_word":
        stored = kind
    if mutation != "float_not_written":
        block[at:at + 4] = dword(stored)
    if mutation == "object_first_word_clobbered":
        block[0:4] = dword(0)
    return bytes(block)


def model(case, mutation=None):
    """What the entry should leave: the calls, how it ended, the ESP, the seven
    registers and the three readback blocks."""
    (kind, bits, seed) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    above = (dword(emu.RET_MAGIC) + dword(OBJECT) + dword(bits)
             + pattern(STACK_WINDOW, seed)[12:])
    if mutation == "above_written":
        above = dword(0) + above[4:]
    if takes_path(kind, mutation):
        calls = path_calls(mutation)
        registers["eax"] = 0                          # the diagnostic hook answers 0
        registers["ebp"] = ENTRY_ESP - 4
        if mutation == "exit_call_skipped":
            return result((), "return", ESP_AFTER_RET, registers, below,
                          control_of(kind, bits, seed, mutation), above)
        below[REPORT_RETURN_INDEX:REPORT_RETURN_INDEX + 16] = (
            dword(REPORT_RETURN) + dword(TEXT) + dword(EXIT_RETURN) + dword(MASK))
        if mutation == "report_return_missing":
            below[REPORT_RETURN_INDEX:REPORT_RETURN_INDEX + 4] = pattern(
                STACK_WINDOW, seed)[REPORT_RETURN_INDEX:REPORT_RETURN_INDEX + 4]
        if mutation == "exit_return_missing":
            below[EXIT_RETURN_INDEX:EXIT_RETURN_INDEX + 4] = pattern(
                STACK_WINDOW, seed)[EXIT_RETURN_INDEX:EXIT_RETURN_INDEX + 4]
        if mutation == "exit_word_missing":
            below[EXIT_CODE_INDEX:EXIT_CODE_INDEX + 4] = pattern(
                STACK_WINDOW, seed)[EXIT_CODE_INDEX:EXIT_CODE_INDEX + 4]
        esp = ENTRY_ESP - 12
        if mutation == "add_esp_off_by_four":
            esp -= 4
        elif mutation == "add_esp_off_by_eight":
            esp -= 8
        return result(calls, "exit", esp, registers, below,
                      control_of(kind, bits, seed, mutation), above)
    esp = ESP_AFTER_RET
    if mutation == "ret_cleans_four":
        esp = ENTRY_ESP + 8
    elif mutation == "ret_cleans_twelve":
        esp = ENTRY_ESP + 16
    registers["eax"] = 1
    if mutation == "eax_is_zero":
        registers["eax"] = 0
    elif mutation == "eax_not_set":
        registers["eax"] = OBJECT
    if mutation == "ebp_not_restored":
        registers["ebp"] = ENTRY_ESP - 4
    for name in ("ebx", "ecx", "edx", "esi", "edi"):
        if mutation == name + "_clobbered":
            registers[name] = 0
    if mutation == "below_written":
        below[0:4] = dword(0)
    elif mutation == "ebp_not_saved":
        below[SAVED_EBP:SAVED_EBP + 4] = pattern(STACK_WINDOW, seed)[SAVED_EBP:
                                                                     SAVED_EBP + 4]
    return result((), "return", esp, registers, below,
                  control_of(kind, bits, seed, mutation), above)


def result(calls, ended, esp, registers, below, control, above):
    """The observable bundle one case has to produce."""
    bundle = {"calls": calls, "ended": ended, "esp": esp, "object": control,
              "below": bytes(below), "above": bytes(above)}
    bundle.update(registers)
    return bundle


MUTATIONS = ("type_check_is_nine", "type_check_is_eleven", "type_test_is_byte",
             "branch_inverted", "type_word_ignored", "line_is_0x39",
             "line_is_0x3b", "address_call_skipped", "report_text_is_zero",
             "report_site_is_zero", "report_args_swapped", "report_line_is_zero",
             "exit_code_is_zero", "exit_call_skipped", "add_esp_off_by_four",
             "add_esp_off_by_eight", "report_return_missing",
             "exit_return_missing", "exit_word_missing", "float_offset_is_0x3c",
             "float_offset_is_0x44", "float_not_written", "float_is_zero",
             "float_from_type_word", "object_first_word_clobbered",
             "eax_is_zero", "eax_not_set", "ret_cleans_four", "ret_cleans_twelve",
             "ebp_not_restored", "ebp_not_saved", "below_written", "above_written",
             "ebx_clobbered", "edi_clobbered")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in BLOCKS:
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the three callees hooked; each case refills the frame."""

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
        self.calls.append(("address", (current.arg(0),)))
        return current.r32(current.mu.reg_read(UC_X86_REG_ESP))

    def on_report(self, current):
        """FUN_00408a60: the diagnostic, three words, and it answers 0."""
        self.calls.append(("report", tuple(current.arg(index)
                                           for index in (0, 1, 2))))
        return 0

    def on_exit(self, current):
        """FUN_00681e09: the fatal exit, which the real code does not pass."""
        self.exit_esp = current.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("exit", (current.arg(0),)))
        raise Fatal(current.arg(0))

    def run(self, case):
        """(the kind, the float, the seed): run the entry and read back."""
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case[2])
        self.calls = []
        self.exit_esp = 0
        mu.mem_write(OBJECT, initial_of(case[0], case[2]))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, case[2]))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, case[2]))
        ended = "return"
        try:
            machine.call(FUNC, OBJECT, case[1], limit=CALL_LIMIT,
                         regs=dict((name, incoming[name]) for name in REGISTERS))
        except Fatal:
            ended = "exit"
        bundle = {"calls": tuple(self.calls), "ended": ended,
                  "esp": (self.exit_esp if ended == "exit" else
                          mu.reg_read(UC_X86_REG_ESP)),
                  "object": bytes(mu.mem_read(OBJECT, OBJECT_WINDOW)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                             STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        bundle.update(dict(
            (name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
            for name in REGISTERS))
        return bundle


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
        for key in ("calls", "ended", "esp") + BLOCKS + REGISTERS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[2]:08x} "
                        f"kind=0x{case[0]:08x} float=0x{case[1]:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["ended"] == "return":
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
    exe = options.exe or Path(os.environ.get("D2_GAME_EXE", ""))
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
            if not message:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {message}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()