# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x639d60 runes row address of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python runes_row_address.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00639d60

`FUN_00639d60` (65 bytes, 0x639d60..0x639da0) takes one stack word and leaves
with `RET 0x4`. The word is a row number: a number above zero and below the
runes count at `[0x96ca98]` answers the runes rows at `[0x96ca9c]` plus that
number times 0x120, and any other number runs the internal error path and the
fatal exit.

    00639d60  PUSH EBP
    00639d61  MOV EBP,ESP
    00639d63  MOV EAX,dword ptr [EBP + 0x8]    ; the stack word: the row number
    00639d66  TEST EAX,EAX
    00639d68  JLE 0x00639d82                   ; 0 or less: the error path
    00639d6a  CMP EAX,dword ptr [0x0096ca98]   ; the runes count
    00639d70  JGE 0x00639d82                   ; at or past it: the error path
    00639d72  LEA EAX,[EAX + EAX*0x8]          ; the number * 9
    00639d75  SHL EAX,0x5                      ; * 32, so the number * 0x120
    00639d78  ADD EAX,dword ptr [0x0096ca9c]   ; + the runes rows
    00639d7e  POP EBP
    00639d7f  RET 0x4
    00639d82  PUSH 0x972                       ; the line
    00639d87  CALL 0x00408090                  ; the call site
    00639d8c  PUSH EAX
    00639d8d  PUSH 0x6cc837                    ; the empty file name
    00639d92  CALL 0x00408a60                  ; the diagnostic
    00639d97  ADD ESP,0xc
    00639d9a  PUSH -0x1
    00639d9c  CALL 0x00681e09                  ; the fatal exit

`XrefsTo 0x639d60` on 2026-12-10 lists no reference, call or data. The two globals are the ones `FUN_00639c90` frees and
`FUN_00639cb0` hands out (names.tsv), and `FUN_00639cc0` writes 0x120 byte rows
through them (datatbls.md). The observables are the three calls of the error
path, whether the run returned or exited, the seven registers, `ESP`, the 0x20
bytes below and at the entry `ESP` and the two globals. `--mutation-check`
plants one defect at a time in the model and requires each of them to be
caught. Checks game.exe only.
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

FUNC = 0x639D60
NAME = "runes_row_address"
ROW_BYTES = 0x120                             # the row size FUN_00639cc0 writes
COUNT_AT = 0x96CA98                           # the runes count
ROWS_AT = 0x96CA9C                            # the runes rows
ADDRESS_CALL = 0x408090                       # FUN_00408090, four bytes
REPORT = 0x408A60                             # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                         # FUN_00681e09, exit(-1)
LINE = 0x972                                  # the line the error path pushes
SITE = 0x639D8C                               # the address FUN_00408090 hands back
REPORT_FILE = 0x6CC837                        # the empty file name
REPORT_RETURN = 0x639D97                      # the address the diagnostic returns to
EXIT_RETURN = 0x639DA1                        # the address the fatal exit returns to
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                # PUSH EBP
                      "8bec"              # MOV EBP,ESP
                      "8b4508"            # MOV EAX,[EBP+0x8]
                      "85c0"              # TEST EAX,EAX
                      "7e18"              # JLE 0x639d82
                      "3b0598ca9600"      # CMP EAX,[0x96ca98]
                      "7d10"              # JGE 0x639d82
                      "8d04c0"            # LEA EAX,[EAX+EAX*0x8]
                      "c1e005"            # SHL EAX,0x5
                      "03059cca9600"      # ADD EAX,[0x96ca9c]
                      "5d"                # POP EBP
                      "c20400"            # RET 0x4
                      "6872090000"        # PUSH 0x972
                      "e804e3dcff"        # CALL FUN_00408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e8c9ecdcff"        # CALL FUN_00408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -0x1
                      "e868800400")       # CALL FUN_00681e09
assert len(STOCK) == 0x639DA1 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                    # the return word plus one stack word
ESP_AFTER_RET = ENTRY_ESP + 8              # RET 0x4 pops the return and the word
EXIT_ESP = ENTRY_ESP - 12                  # ESP inside the FUN_00681e09 hook
SAVED_EBP = 28                             # ENTRY_ESP - 0x4
LINE_WORD = 24                             # ENTRY_ESP - 0x8
SITE_WORD = 20                             # ENTRY_ESP - 0xc
FILE_WORD = 16                             # ENTRY_ESP - 0x10
REPORT_WORD = 12                           # ENTRY_ESP - 0x14
STACK_WORD = 4                             # ENTRY_ESP + 0x4
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def signed(value):
    """The signed reading of a 32 bit word, which the two tests use."""
    return value - 0x100000000 if value & 0x80000000 else value


def incoming_of(seed):
    """The registers the entry sees."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def rows_base_of(seed):
    """A runes rows value that is not a pattern byte run."""
    return emu.HEAP + 0x10000 + (seed & 0xFFF) * ROW_BYTES


def fixed_cases():
    """Nine shapes: the first and a middle row, the number zero, a negative
    number, the count itself, past the count, an empty table, a number whose
    product wraps 32 bits and a count whose signed reading is negative."""
    base = rows_base_of(7)
    return [(1, 4, base, 11),
            (3, 4, base, 12),
            (0, 4, base, 13),
            (-1 & MASK, 4, base, 14),
            (4, 4, base, 15),
            (5, 4, base, 16),
            (1, 0, base, 17),
            (0x01000000, 0x02000000, base, 18),
            (1, 0x80000000, base, 19)]


def random_case(rng):
    """A row number, a count and a rows base; a third of the numbers sit on the
    two bounds or past them so the error path runs often."""
    count = rng.choice((0, 1, 2, 4, 0x10, rng.getrandbits(16)))
    number = rng.choice((0, 1, count - 1, count, count + 1, -1 & MASK,
                         rng.getrandbits(31)))
    return (number & MASK, count & MASK, rows_base_of(rng.getrandbits(12)),
            rng.getrandbits(24))


def model(case, mutation=None):
    """What the entry should leave: the calls, how it ended, the registers, ESP,
    the two stack windows and the two globals."""
    (number, count, rows, seed) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)

    if mutation == "error_path_returns_a_row":
        bad = False
    else:
        low_bad = (signed(number) < 0 if mutation == "zero_test_is_lt"
                   else signed(number) <= 0)
        if mutation == "bounds_are_unsigned":
            high_bad = number >= count
        elif mutation == "bound_test_is_gt":
            high_bad = number > count
        elif mutation == "bound_is_the_rows":
            high_bad = signed(number) >= signed(rows)
        else:
            high_bad = signed(number) >= signed(count)
        bad = low_bad or high_bad

    if bad:
        line = LINE + 1 if mutation == "line_is_wrong" else LINE
        file_word = (REPORT_FILE + 4 if mutation == "report_file_is_wrong"
                     else REPORT_FILE)
        site = SITE + 4 if mutation == "site_is_wrong" else SITE
        calls = (("address", (LINE,)),
                 ("report", (file_word, site, line)),
                 ("exit", (0xFFFFFFFE if mutation == "exit_code_is_wrong"
                           else 0xFFFFFFFF,)))
        below = bytearray(pattern(STACK_WINDOW, seed))
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
        below[LINE_WORD:LINE_WORD + 4] = dword(0xFFFFFFFF)
        below[SITE_WORD:SITE_WORD + 4] = dword(EXIT_RETURN)
        below[FILE_WORD:FILE_WORD + 4] = dword(file_word)
        below[REPORT_WORD:REPORT_WORD + 4] = dword(REPORT_RETURN)
        if mutation == "below_written":
            below[0:4] = dword(0)
        registers["eax"] = 0x1234 if mutation == "eax_clobbered" else 0
        registers["ebp"] = ENTRY_ESP - 4
        registers["ebx"] = 0 if mutation == "ebx_clobbered" else incoming["ebx"]
        registers["ecx"] = 0 if mutation == "ecx_clobbered" else incoming["ecx"]
        registers["edx"] = 0 if mutation == "edx_clobbered" else incoming["edx"]
        registers["esi"] = 0 if mutation == "esi_clobbered" else incoming["esi"]
        registers["edi"] = 0 if mutation == "edi_clobbered" else incoming["edi"]
        above = bytearray(pattern(STACK_WINDOW, seed))
        above[0:4] = dword(emu.RET_MAGIC)
        above[STACK_WORD:STACK_WORD + 4] = dword(number)
        if mutation == "above_written":
            above[0:4] = dword(0)
        return {"calls": calls, "ended": "exit", "esp": EXIT_ESP,
                "registers": dict((n, registers[n]) for n in REGISTERS),
                "below": bytes(below), "above": bytes(above),
                "count": count, "rows": rows}

    if mutation == "scale_is_nine":
        product = (number * 9) & MASK
    elif mutation == "scale_is_thirty_two":
        product = (number * 32) & MASK
    elif mutation == "scale_is_one_row_short":
        product = ((number - 1) * ROW_BYTES) & MASK
    elif mutation == "scale_is_one_row_long":
        product = ((number + 1) * ROW_BYTES) & MASK
    elif mutation == "shift_is_four":
        product = ((number * 9) * 16) & MASK
    else:
        product = (number * ROW_BYTES) & MASK
    if mutation == "rows_base_missing":
        registers["eax"] = product
    elif mutation == "rows_base_is_the_count":
        registers["eax"] = (product + count) & MASK
    elif mutation == "base_is_the_count":
        registers["eax"] = (product + count) & MASK
    else:
        registers["eax"] = (product + rows) & MASK
    if mutation == "eax_clobbered":
        registers["eax"] = 0

    registers["ebp"] = (ENTRY_ESP - 4 if mutation == "ebp_not_restored"
                        else incoming["ebp"])
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if mutation == "below_written":
        below[0:4] = dword(0)

    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = dword(emu.RET_MAGIC)
    above[STACK_WORD:STACK_WORD + 4] = dword(number)
    if mutation == "above_written":
        above[0:4] = dword(0)

    if mutation == "ret_is_not_four":
        esp = ENTRY_ESP + 4
    elif mutation == "esp_off_by_four":
        esp = ESP_AFTER_RET + 4
    else:
        esp = ESP_AFTER_RET
    return {"calls": (), "ended": "return", "esp": esp,
            "registers": dict((n, registers[n]) for n in REGISTERS),
            "below": bytes(below), "above": bytes(above),
            "count": (0 if mutation == "count_written" else count),
            "rows": (0x12345678 if mutation == "rows_written" else rows)}


MUTATIONS = ("zero_test_is_lt", "bound_test_is_gt", "bounds_are_unsigned",
             "bound_is_the_rows", "error_path_returns_a_row", "line_is_wrong",
             "report_file_is_wrong", "site_is_wrong", "exit_code_is_wrong",
             "scale_is_nine", "scale_is_thirty_two", "scale_is_one_row_short",
             "scale_is_one_row_long", "rows_base_missing",
             "rows_base_is_the_count", "shift_is_four", "eax_clobbered",
             "ebx_clobbered", "ecx_clobbered", "edx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebp_not_restored",
             "saved_ebp_missing", "ret_is_not_four", "esp_off_by_four",
             "below_written", "above_written", "count_written",
             "rows_written")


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
    """One emulator running the entry on the two globals and a stack the case
    seeds."""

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
        """(the row number, the count, the rows base, the seed)."""
        machine = self.machine
        mu = machine.mu
        (number, count, rows, seed) = case
        incoming = incoming_of(seed)
        self.calls = []
        self.exit_esp = 0
        mu.mem_write(COUNT_AT, dword(count))
        mu.mem_write(ROWS_AT, dword(rows))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        ended = "return"
        try:
            machine.call(FUNC, number, limit=CALL_LIMIT,
                         regs=dict((name, incoming[name]) for name in REGISTERS))
        except Fatal:
            ended = "exit"
        found = {"calls": tuple(self.calls), "ended": ended,
                 "esp": (self.exit_esp if ended == "exit" else
                         mu.reg_read(UC_X86_REG_ESP)),
                 "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                            STACK_WINDOW)),
                 "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        found["registers"] = dict(
            (name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
            for name in REGISTERS)
        found["count"] = struct.unpack("<I", bytes(mu.mem_read(COUNT_AT, 4)))[0]
        found["rows"] = struct.unpack("<I", bytes(mu.mem_read(ROWS_AT, 4)))[0]
        return found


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
                return (f"case {number} FUN_{FUNC:08x} number=0x{case[0]:08x} "
                        f"count=0x{case[1]:08x} rows=0x{case[2]:08x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if want["ended"] == "return":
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