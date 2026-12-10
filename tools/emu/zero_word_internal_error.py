# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x600ee0 zero-word guard of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python zero_word_internal_error.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00600ee0

`FUN_00600ee0` (44 bytes, 0x600ee0..0x600fac) takes two stack words and cleans
both with `ret 8`. It tests the first one, and when that word is 0 it runs the
internal-error path runtime-support.md describes for `FUN_00408090`: the line
constant `0x29c` is pushed to `FUN_00408090`, whose four bytes hand back the
address of the instruction after that call, and the three words left on the
stack then go to the diagnostic `FUN_00408a60` as `(&DAT_006cc837, <that
address>, 0x29c)`; `ADD ESP,0xc` drops the line word the first call left plus
those two, and `FUN_00681e09(-1)` is the fatal exit, which the decompiler marks
as not returning. A word that is not 0 takes the `JNZ` to `POP EBP` / `RET 0x8`
with no call at all.

    00600ee3  CMP dword ptr [EBP + 0x8],0x0    ; the first stack word
    00600ee7  JNZ 0x00600f08                   ; a word that is not 0 skips the path
    00600ee9  PUSH 0x29c
    00600eee  CALL 0x00408090                  ; the line, unread; EAX = the call site
    00600ef3  PUSH EAX
    00600ef4  PUSH 0x6cc837                    ; DAT_006cc837
    00600ef9  CALL 0x00408a60                  ; the diagnostic, three words
    00600efe  ADD ESP,0xc
    00600f01  PUSH -0x1
    00600f03  CALL 0x00681e09                  ; exit(-1)
    00600f08  POP EBP
    00600f09  RET 0x8

The three callees are hooked, so what this claims is the test, the order of the
calls, the words each of them is handed, the stack cleanup between them and the
frame the entry leaves. `XrefsTo 0x600ee0` on 2026-12-10 lists no reference at
all, call or data. The fixed cases walk six shapes, among them a zero word, a
word whose bit 0 is clear and a second word that reads nonzero while the first
reads zero; the random cases draw two words at random. `--mutation-check` plants
one defect at a time in the model and requires each of them to be caught. Checks
game.exe only.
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

FUNC = 0x600EE0
NAME = "zero_word_internal_error"
LINE = 0x29C                              # the line constant the path pushes
ADDRESS_CALL = 0x408090                   # FUN_00408090, four bytes, hands back its call site
REPORT = 0x408A60                         # FUN_00408a60, the diagnostic
TEXT = 0x6CC837                           # DAT_006cc837
FATAL_EXIT = 0x681E09                     # FUN_00681e09, exit(-1)
REPORT_RETURN = 0x600EFE                  # the address the report call pushes
EXIT_RETURN = 0x600F08                    # the address the exit call pushes
SITE = 0x600EF3                           # the address FUN_00408090 hands back
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"            # PUSH EBP, MOV EBP,ESP
                      "837d0800"          # CMP dword ptr [EBP+8],0
                      "751f"              # JNZ 0x600f08
                      "689c020000"        # PUSH 0x29c
                      "e89d71e0ff"        # CALL FUN_00408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e8627be0ff"        # CALL FUN_00408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -1
                      "e8010f0800"        # CALL FUN_00681e09
                      "5dc20800")         # POP EBP, RET 0x8
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12                  # the return word and the two stack words
ESP_AFTER_RET = ENTRY_ESP + 12            # RET 0x8 pops the return word and both words
SAVED_EBP = 28                            # the PUSH EBP word inside the below window
FIRST_WORD = 12                           # the report call's return address, +0xc below
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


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


def fixed_cases():
    """Six shapes: a word that is not 0, a zero word, both words zero, a word
    whose bit 0 is clear and a second word that reads nonzero on its own."""
    first = (1, 0, 0, 2, 0x100, 1)
    second = (0x1111, 0x2222, 0, 0, 0, 0x9999)
    return [(first[number], second[number], number + 1)
            for number in range(len(first))]


def random_case(rng):
    """Two words at random; a quarter of the cases test a zero first word."""
    first = 0 if rng.randrange(4) == 0 else rng.getrandbits(32)
    second = rng.getrandbits(32)
    return (first, second, rng.getrandbits(24))


def takes_path(word, other, mutation):
    """Whether the entry takes the internal-error path for this pair of words."""
    tested = other if mutation == "test_word_1" else word
    if mutation == "test_bit_0":
        tested = word & 1
    return tested != 0 if mutation == "branch_inverted" else tested == 0


def path_calls(case, mutation):
    """The calls of the internal-error path in order, with the words handed."""
    line = LINE
    if mutation == "line_is_0x29b":
        line = LINE - 1
    elif mutation == "line_is_0x29d":
        line = LINE + 1
    site = 0 if mutation == "report_address_is_zero" else SITE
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


def model(case, mutation=None):
    """What the entry should leave: the calls, how it ended, the ESP, the seven
    registers and the two stack windows."""
    (word, other, seed) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    above = (dword(emu.RET_MAGIC) + dword(word) + dword(other)
             + pattern(STACK_WINDOW, seed)[12:])
    if mutation == "above_written":
        above = dword(0) + above[4:]
    if takes_path(word, other, mutation):
        calls = path_calls(case, mutation)
        registers["eax"] = 0                         # the diagnostic hook answers 0
        registers["ebp"] = ENTRY_ESP - 4
        if mutation == "exit_call_skipped":
            return result((), "return", ENTRY_ESP + 12, registers, below, above)
        below[FIRST_WORD:FIRST_WORD + 16] = (dword(REPORT_RETURN) + dword(TEXT)
                                             + dword(EXIT_RETURN)
                                             + dword(MASK))
        esp = ENTRY_ESP - 12
        if mutation == "add_esp_off_by_four":
            esp -= 4
        elif mutation == "add_esp_off_by_eight":
            esp -= 8
        return result(calls, "exit", esp, registers, below, above)
    esp = ENTRY_ESP + 12
    if mutation == "ret_cleans_four":
        esp = ENTRY_ESP + 8
    elif mutation == "ret_cleans_twelve":
        esp = ENTRY_ESP + 16
    if mutation == "ebp_not_restored":
        registers["ebp"] = ENTRY_ESP - 4
    for name in ("eax", "ebx", "ecx", "edx", "esi", "edi"):
        if mutation == name + "_clobbered":
            registers[name] = 0
    if mutation == "below_written":
        below[0:4] = dword(0)
    elif mutation == "ebp_not_saved":
        below[SAVED_EBP:SAVED_EBP + 4] = pattern(STACK_WINDOW, seed)[SAVED_EBP:
                                                                     SAVED_EBP + 4]
    return result((), "return", esp, registers, below, above)


def result(calls, ended, esp, registers, below, above):
    """The observable bundle one case has to produce."""
    bundle = {"calls": calls, "ended": ended, "esp": esp,
              "below": bytes(below), "above": bytes(above)}
    bundle.update(registers)
    return bundle


MUTATIONS = ("test_word_1", "test_bit_0", "branch_inverted", "line_is_0x29b",
             "line_is_0x29d", "address_call_skipped", "report_text_is_zero",
             "report_address_is_zero", "report_args_swapped",
             "report_line_is_zero", "exit_code_is_zero", "exit_call_skipped",
             "add_esp_off_by_four", "add_esp_off_by_eight", "ret_cleans_four",
             "ret_cleans_twelve", "ebp_not_restored", "ebp_not_saved",
             "eax_clobbered", "ebx_clobbered", "ecx_clobbered",
             "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "below_written", "above_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above"):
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
        """(the two words, the seed): run the entry and read back what it left."""
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case[2])
        self.calls = []
        self.exit_esp = 0
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, case[2]))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, case[2]))
        ended = "return"
        try:
            machine.call(FUNC, case[0], case[1], limit=CALL_LIMIT,
                         regs=dict((name, incoming[name]) for name in REGISTERS))
        except Fatal:
            ended = "exit"
        result_bundle = {"calls": tuple(self.calls), "ended": ended,
                         "esp": (self.exit_esp if ended == "exit" else
                                 mu.reg_read(UC_X86_REG_ESP)),
                         "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                                    STACK_WINDOW)),
                         "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        result_bundle.update(dict(
            (name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
            for name in REGISTERS))
        return result_bundle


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
        for key in ("calls", "ended", "esp", "below", "above") + REGISTERS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[2]:08x} "
                        f"word=0x{case[0]:08x} {key}: "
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