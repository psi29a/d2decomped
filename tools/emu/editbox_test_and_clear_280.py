# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x4fe350 editbox field clear of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python editbox_test_and_clear_280.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004fe350

`FUN_004fe350` (89 bytes, 0x4fe350..0x4fe3a9) takes one stack word, a pointer to
a cell holding a control. The cell reads 0, or the control's first word does not
read 1 (kind 1, the editbox), and the internal error path runs with the line
`0x739` or `0x73a`: `FUN_00408090` hands back `0x4fe366`, `FUN_00408a60` takes the
name at `0x6cc837` (the empty string), the site and the line, then
`FUN_00681e09(-1)`. Both lines reach the same three calls, the second by a `JMP`
back into the first. Otherwise the dword at `+0x280` is tested: set, it is
cleared and 1 comes back; clear, the answer is 0.

    004fe350  PUSH EBP
    004fe351  MOV EBP,ESP
    004fe353  MOV EAX,dword ptr [EBP + 0x8]
    004fe356  MOV EAX,dword ptr [EAX]        ; the control behind the word
    004fe358  TEST EAX,EAX
    004fe35a  JNZ 0x004fe37b
    004fe35c  PUSH 0x739
    004fe361  CALL 0x00408090                ; the call site, 0x4fe366
    004fe366  PUSH EAX
    004fe367  PUSH 0x6cc837
    004fe36c  CALL 0x00408a60                ; the diagnostic
    004fe371  ADD ESP,0xc
    004fe374  PUSH -0x1
    004fe376  CALL 0x00681e09                ; the fatal exit
    004fe37b  CMP dword ptr [EAX],0x1        ; kind 1
    004fe37e  JZ 0x004fe387
    004fe380  PUSH 0x73a
    004fe385  JMP 0x004fe361
    004fe387  CMP dword ptr [EAX + 0x280],0x0
    004fe38e  JZ 0x004fe3a3
    004fe390  MOV dword ptr [EAX + 0x280],0x0
    004fe39a  MOV EAX,0x1
    004fe39f  POP EBP
    004fe3a0  RET 0x4
    004fe3a3  XOR EAX,EAX
    004fe3a5  POP EBP
    004fe3a6  RET 0x4

The control's first word is its kind and kind 1 is the editbox
(src-frontier.md, d2win-messages.md); the fields `+0x278` and `+0x27c` next below
`+0x280` are the previous and the next enabled box. `XrefsTo 0x4fe350` on
2026-12-10 lists one data reference, from `FUN_005001d0` at `0x50028f`.
`DumpBytes 0x4fe350 0x4fe3a9 89` on 2026-12-10.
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

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FE350
NAME = "editbox_test_and_clear_280"
ADDRESS_CALL = 0x408090                     # FUN_00408090, hands back its call site
REPORT = 0x408A60                           # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                       # FUN_00681e09, exit(-1)
NAME_WORD = 0x6CC837                        # the name the diagnostic takes, the empty string
OTHER_NAME = 0x6CC830                       # a nearby string, for a wrong-reading claim
LINE_NULL = 0x739                           # the line the null cell pushes
LINE_KIND = 0x73A                           # the line the wrong kind pushes
SITE = 0x4FE366                             # the address FUN_00408090 hands back
REPORT_RETURN = 0x4FE371                    # the address the CALL at 0x4fe36c left
EXIT_RETURN = 0x4FE37B                      # the address the CALL at 0x4fe376 left
KIND_EXPECTED = 1                           # the first word a kind-1 control carries
KIND_FIELD = 0x0
FLAG_FIELD = 0x280                          # the dword the entry tests and clears
OBJECT = emu.HEAP + 0x100000                # the control the case builds
OBJECT_SIZE = 0x300                         # past +0x280
CELL = emu.HEAP + 0x200000                  # the pointer-to-pointer the case passes
GUARD = emu.HEAP + 0x40000                  # a region the entry must not touch
GUARD_SIZE = 0x20
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4 * (1 + 1)           # the return word and the one stack word
ESP_AFTER_RET = ENTRY_ESP + 4 * (1 + 1)
WIN_BASE = ENTRY_ESP - 0x14                 # the deepest slot the error path reaches
WIN_SIZE = 0x14                             # up to ENTRY_ESP - 0x4
REPORT_RET = 0x00                           # WIN_BASE, the CALL at 0x4fe36c's word
NAME_SLOT = 0x04                            # WIN_BASE + 0x4, the PUSH at 0x4fe367
EXIT_RET = 0x08                             # WIN_BASE + 0x8, the CALL at 0x4fe376's word
EXIT_WORD = 0x0C                            # WIN_BASE + 0xc, the PUSH -0x1
SAVED_EBP = 0x10                            # WIN_BASE + 0x10, [EBP]
ABOVE_SIZE = 8                              # the return word and the stack word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def pattern(size, seed):
    """A control with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees; the entry reads none of them but EBP."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def object_of(case, mutation=None, touched=True):
    """The control as the case seeds it, with `+0x280` cleared when the entry
    reaches the field. The error path leaves the control as it was."""
    tag, flag_value, _use_null, seed = case
    body = bytearray(pattern(OBJECT_SIZE, seed))
    body[KIND_FIELD:KIND_FIELD + 4] = dword(tag)
    body[FLAG_FIELD:FLAG_FIELD + 4] = dword(flag_value)
    if not touched:
        return bytes(body)
    clears = flag_value != 0
    if mutation == "flag_test_is_inverted":
        clears = flag_value == 0
    if clears and mutation != "flag_is_not_cleared":
        offset = 4 if mutation == "flag_offset_is_wrong" else 0
        value = 1 if mutation == "clear_is_not_zero" else 0
        body[FLAG_FIELD + offset:FLAG_FIELD + offset + 4] = dword(value)
    if mutation == "object_kind_is_rewritten":
        body[KIND_FIELD:KIND_FIELD + 4] = dword(0)
    return bytes(body)


def guard_of(case, mutation):
    return b"" if mutation == "guard_is_written" else pattern(GUARD_SIZE, case[3])


def above_of(case, mutation):
    """The words at the entry ESP: the return word and the stack word."""
    above = bytearray(pattern(ABOVE_SIZE, case[3]))
    above[0:4] = dword(0 if mutation == "return_word_written" else emu.RET_MAGIC)
    if mutation != "stack_words_are_cleared":
        above[4:8] = dword(CELL)
    return bytes(above)


def error_model(case, mutation):
    """What the internal error path leaves: the three calls, the registers it
    leaves behind and the words they pushed."""
    tag, flag_value, use_null, seed = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    registers["eax"] = 0            # the diagnostic answers 0 and nothing else sets it
    registers["ebp"] = ENTRY_ESP - 4   # MOV EBP,ESP, and the error path has no POP
    line = LINE_NULL if use_null else LINE_KIND
    if use_null and mutation == "null_line_is_plus_one":
        line += 1
    if (not use_null) and mutation == "kind_line_is_plus_one":
        line += 1
    site = SITE - 1 if (use_null and mutation == "null_site_is_different") else SITE
    name = OTHER_NAME if mutation == "report_name_is_not_the_word" else NAME_WORD
    calls = []
    if mutation != "address_call_missing":
        calls.append(("address", (site,)))
    if mutation != "report_call_missing":
        calls.append(("report", (name, site, line)))
    if mutation != "exit_call_missing":
        calls.append(("exit", (0 if mutation == "exit_word_is_zero" else MASK,)))
    win = bytearray(pattern(WIN_SIZE, seed))
    if mutation != "report_return_missing":
        win[REPORT_RET:REPORT_RET + 4] = dword(
            REPORT_RETURN - 1 if mutation == "report_return_address_is_wrong"
            else REPORT_RETURN)
    if mutation != "name_word_missing":
        win[NAME_SLOT:NAME_SLOT + 4] = dword(name)
    if mutation != "exit_return_missing":
        win[EXIT_RET:EXIT_RET + 4] = dword(
            EXIT_RETURN - 1 if mutation == "exit_return_address_is_wrong" else EXIT_RETURN)
    if mutation != "exit_word_missing":
        win[EXIT_WORD:EXIT_WORD + 4] = dword(
            0 if mutation == "exit_word_is_zero" else MASK)
    if mutation != "saved_ebp_missing":
        win[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    return {"calls": tuple(calls), "ended": "exit",
            "registers": registers,
            "esp": ENTRY_ESP if mutation == "exit_esp_is_the_entry" else ENTRY_ESP - 0xC,
            "win": bytes(win), "object": object_of(case, mutation, touched=False),
            "cell": dword(0 if use_null else OBJECT),
            "guard": guard_of(case, mutation), "above": above_of(case, mutation)}


def return_model(case, mutation=None):
    """What the entry returns when the control is a kind-1 editbox."""
    tag, flag_value, use_null, seed = case
    incoming = incoming_of(seed)
    clears = flag_value != 0
    if mutation == "flag_test_is_inverted":
        clears = flag_value == 0
    eax = 1 if clears else 0
    if mutation == "answer_is_not_one":
        eax = 0
    elif mutation == "answer_is_not_zero":
        eax = 1
    elif mutation == "answer_is_always_one":
        eax = 1
    elif mutation == "answer_is_always_zero":
        eax = 0
    registers = {"eax": eax, "ebx": incoming["ebx"], "ecx": incoming["ecx"],
                 "edx": incoming["edx"], "esi": incoming["esi"],
                 "edi": incoming["edi"], "ebp": incoming["ebp"]}
    if mutation == "ebx_is_cleared":
        registers["ebx"] = 0
    if mutation == "ecx_is_cleared":
        registers["ecx"] = 0
    if mutation == "edx_is_cleared":
        registers["edx"] = 0
    if mutation == "esi_is_cleared":
        registers["esi"] = 0
    if mutation == "edi_is_cleared":
        registers["edi"] = 0
    if mutation == "ebp_is_the_frame":
        registers["ebp"] = ENTRY_ESP - 4

    esp = ESP_AFTER_RET
    if mutation == "ret_pops_no_word":
        esp = ENTRY_ESP + 4
    if mutation == "ret_pops_two_words":
        esp = ENTRY_ESP + 12

    win = bytearray(pattern(WIN_SIZE, seed))
    if mutation != "saved_ebp_missing":
        win[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])

    return {"calls": (), "ended": "return", "registers": registers, "esp": esp,
            "win": bytes(win), "object": object_of(case, mutation),
            "cell": dword(0 if mutation == "cell_is_rewritten" else OBJECT),
            "guard": guard_of(case, mutation), "above": above_of(case, mutation)}


def model(case, mutation=None):
    """The null cell and the kind test each end in the internal error path; the
    readings a defect plants move a case between the two."""
    tag, _flag, use_null, _seed = case
    if use_null:
        if mutation == "null_check_is_inverted":
            return return_model(case, mutation)
        return error_model(case, mutation)
    if mutation == "null_check_is_dropped":
        return return_model(case, mutation)
    if mutation == "kind_check_is_inverted":
        return error_model(case, mutation)
    if mutation == "kind_test_missing":
        return return_model(case, mutation)
    kind_ok = tag == KIND_EXPECTED
    if mutation == "kind_test_is_not_one":
        kind_ok = tag == 0
    if mutation == "kind_offset_is_wrong":
        kind_ok = False            # the word at +4 is pattern, so the test never passes
    if not kind_ok:
        return error_model(case, mutation)
    return return_model(case, mutation)


MUTATIONS = ("null_check_is_inverted", "null_check_is_dropped",
             "kind_check_is_inverted", "kind_test_is_not_one",
             "kind_test_missing", "kind_offset_is_wrong", "null_line_is_plus_one",
             "kind_line_is_plus_one", "null_site_is_different",
             "address_call_missing", "report_call_missing", "exit_call_missing",
             "report_name_is_not_the_word", "exit_word_is_zero",
             "report_return_address_is_wrong", "exit_return_address_is_wrong",
             "report_return_missing", "name_word_missing", "exit_word_missing",
             "exit_esp_is_the_entry", "flag_is_not_cleared",
             "flag_offset_is_wrong", "clear_is_not_zero", "flag_test_is_inverted",
             "answer_is_not_one", "answer_is_not_zero", "answer_is_always_one",
             "answer_is_always_zero", "object_kind_is_rewritten",
             "cell_is_rewritten", "guard_is_written", "return_word_written",
             "stack_words_are_cleared", "ebx_is_cleared", "ecx_is_cleared",
             "edx_is_cleared", "esi_is_cleared", "edi_is_cleared",
             "ebp_is_the_frame", "ret_pops_no_word", "ret_pops_two_words")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}"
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


STOCK = bytes.fromhex("".join((
    "55",                                     # PUSH EBP
    "8bec",                                   # MOV EBP,ESP
    "8b4508",                                 # MOV EAX,dword ptr [EBP + 0x8]
    "8b00",                                   # MOV EAX,dword ptr [EAX]
    "85c0",                                   # TEST EAX,EAX
    "751f",                                   # JNZ 0x004fe37b
    "6839070000",                             # PUSH 0x739
    "e82a9df0ff",                             # CALL 0x00408090
    "50",                                     # PUSH EAX
    "6837c86c00",                             # PUSH 0x6cc837
    "e8efa6f0ff",                             # CALL 0x00408a60
    "83c40c",                                 # ADD ESP,0xc
    "6aff",                                   # PUSH -0x1
    "e88e3a1800",                             # CALL 0x00681e09
    "833801",                                 # CMP dword ptr [EAX],0x1
    "7407",                                   # JZ 0x004fe387
    "683a070000",                             # PUSH 0x73a
    "ebda",                                   # JMP 0x004fe361
    "83b88002000000",                         # CMP dword ptr [EAX + 0x280],0x0
    "7413",                                   # JZ 0x004fe3a3
    "c7808002000000000000",                   # MOV dword ptr [EAX + 0x280],0x0
    "b801000000",                             # MOV EAX,0x1
    "5d",                                     # POP EBP
    "c20400",                                 # RET 0x4
    "33c0",                                   # XOR EAX,EAX
    "5d",                                     # POP EBP
    "c20400",                                 # RET 0x4
)))
assert len(STOCK) == 0x4FE3A9 - FUNC, f"STOCK is {len(STOCK)} bytes"


class Rig:
    """One emulator running the entry with the three callees hooked and the
    control, the cell, the guard and the stack around the entry the case seeds."""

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
        """FUN_00408a60: the name, the call site and the line, and 0."""
        self.calls.append(("report", tuple(current.arg(index) for index in range(3))))
        return 0

    def on_exit(self, current):
        """FUN_00681e09: the fatal exit, which the real code does not pass."""
        self.exit_esp = current.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("exit", (current.arg(0),)))
        raise Fatal(current.arg(0))

    def run(self, case):
        """(the kind word, the field at +0x280, a null cell, the seed)."""
        tag, flag_value, use_null, seed = case
        machine = self.machine
        mu = machine.mu
        self.calls = []
        self.exit_esp = 0
        mu.mem_write(OBJECT, pattern(OBJECT_SIZE, seed))
        machine.w32(OBJECT + KIND_FIELD, tag)
        machine.w32(OBJECT + FLAG_FIELD, flag_value)
        mu.mem_write(CELL, dword(0 if use_null else OBJECT))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(WIN_BASE, pattern(WIN_SIZE, seed))
        mu.mem_write(ENTRY_ESP, pattern(ABOVE_SIZE, seed))
        ended = "return"
        try:
            machine.call(FUNC, CELL, limit=CALL_LIMIT,
                         regs=dict(incoming_of(seed)))
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": (self.exit_esp if ended == "exit"
                        else mu.reg_read(UC_X86_REG_ESP)),
                "win": bytes(mu.mem_read(WIN_BASE, WIN_SIZE)),
                "object": bytes(mu.mem_read(OBJECT, OBJECT_SIZE)),
                "cell": bytes(mu.mem_read(CELL, 4)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "above": bytes(mu.mem_read(ENTRY_ESP, ABOVE_SIZE))}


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
                return (f"case {number} FUN_{FUNC:08x} kind={case[0]} "
                        f"field=0x{case[1]:08x} null={case[2]} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if got["ended"] == "return" and eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Five shapes: a set field on a kind-1 control, a clear field, a null cell,
    a wrong kind, and a set field with a kind that reads 1 in the wrong place."""
    return [(1, 0x31, False, 3), (1, 0x00, False, 5), (1, 0x57, True, 7),
            (2, 0x80, False, 11), (0, 0x9C, False, 13)]


def random_case(rng):
    """The kind word, the field at +0x280, a null cell and the seed."""
    return (rng.choice((0, 1, 1, 2, 3, rng.getrandbits(32))),
            rng.choice((0, 0, 1, rng.getrandbits(32))),
            rng.choice((False, True)),
            rng.getrandbits(24))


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