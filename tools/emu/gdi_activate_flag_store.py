# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x6c7d30 GDI activate flag store of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python gdi_activate_flag_store.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006c7d30

`FUN_006c7d30` (75 bytes, 0x6c7d30..0x6c7d7a) is cdecl on one stack word and
answers nothing. It stores that word in `DAT_007c9144` while holding the critical
section `DAT_007c9134`, and runs the internal error path when the section is
missing.

    006c7d30  PUSH EBP
    006c7d31  MOV EBP,ESP
    006c7d33  MOV EAX,[0x007c9134]         ; the GDI critical section
    006c7d38  TEST EAX,EAX
    006c7d3a  JNZ 0x006c7d5b
    006c7d3c  PUSH 0xf9                    ; the line
    006c7d41  CALL 0x00408090              ; the call site
    006c7d46  PUSH EAX
    006c7d47  PUSH 0x6cc837                ; the empty file name
    006c7d4c  CALL 0x00408a60              ; the diagnostic
    006c7d51  ADD ESP,0xc
    006c7d54  PUSH -0x1
    006c7d56  CALL 0x00681e09              ; the fatal exit
    006c7d5b  PUSH EAX
    006c7d5c  CALL dword ptr [0x006cc218]  ; EnterCriticalSection
    006c7d62  MOV ECX,dword ptr [0x007c9134]
    006c7d68  MOV EAX,dword ptr [EBP + 0x8]  ; the word
    006c7d6b  PUSH ECX
    006c7d6c  MOV [0x007c9144],EAX         ; the flag
    006c7d71  CALL dword ptr [0x006cc214]  ; LeaveCriticalSection
    006c7d77  POP EBP
    006c7d78  RET 0x4

The section is reloaded after the enter, so the word handed to
`LeaveCriticalSection` is the same pointer. `DAT_007c9144` is the flag
`FUN_006c7d80` (GDI slot `+0x18`, gdi-driver.md) refuses while it is set; this
function is the GDI entry of slot `+0x14`, the table word at `0x74c4bc` (read
with pefile on 2026-12-10), which video-drivers.md describes as activated /
deactivated. `XrefsTo 0x6c7d30` on 2026-12-10 lists the table word and no call
site. The observables are the two calls with their words, the two globals, the
seven registers, `ESP`, the 0x20 bytes below and at the entry `ESP` and a guard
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

FUNC = 0x6C7D30
NAME = "gdi_activate_flag_store"
SECTION_SLOT = 0x7C9134                   # DAT_007c9134, the GDI critical section
FLAG_SLOT = 0x7C9144                      # DAT_007c9144, the flag this stores
ENTER = 0x6CC218                          # EnterCriticalSection, one word
LEAVE = 0x6CC214                          # LeaveCriticalSection, one word
ENTER_RETURN = 0x44440000                 # what the enter stub answers
LEAVE_RETURN = 0x55550000                 # what the leave stub answers
ENTER_RET_WORD = 0x6C7D62                 # the address the enter CALL left
LEAVE_RET_WORD = 0x6C7D77                 # the address the leave CALL left
LINE = 0xF9                               # the line the error path pushes
ADDRESS_CALL = 0x408090                   # FUN_00408090, hands back its call site
REPORT = 0x408A60                         # FUN_00408a60, the diagnostic
TEXT = 0x6CC837                           # DAT_006cc837, the empty file name
OTHER_TEXT = emu.HEAP + 0x80000           # a stand-in the model can claim instead
FATAL_EXIT = 0x681E09                     # FUN_00681e09, exit(-1)
SITE = 0x6C7D46                           # the address FUN_00408090 hands back
REPORT_RETURN = 0x6C7D51                  # the address the diagnostic CALL left
EXIT_RETURN = 0x6C7D5B                    # the address the exit CALL left
SECTION = emu.HEAP + 0x100000             # the section the slot holds
SECTION_SIZE = 0x40
SEEDED_FLAG = 0x7E7E0000                  # what the flag slot holds before the store
GUARD = emu.HEAP + 0x40000                # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"            # PUSH EBP, MOV EBP,ESP
                      "a134917c00"        # MOV EAX,[0x7c9134]
                      "85c0"              # TEST EAX,EAX
                      "751f"              # JNZ 0x6c7d5b
                      "68f9000000"        # PUSH 0xf9
                      "e84a03d4ff"        # CALL FUN_00408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e80f0dd4ff"        # CALL FUN_00408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -0x1
                      "e8aea0fbff"        # CALL FUN_00681e09
                      "50"                # PUSH EAX
                      "ff1518c26c00"      # CALL dword ptr [0x6cc218]
                      "8b0d34917c00"      # MOV ECX,[0x7c9134]
                      "8b4508"            # MOV EAX,[EBP+0x8]
                      "51"                # PUSH ECX
                      "a344917c00"        # MOV [0x7c9144],EAX
                      "ff1514c26c00"      # CALL dword ptr [0x6cc214]
                      "5d"                # POP EBP
                      "c20400")           # RET 0x4
assert len(STOCK) == 0x6C7D7B - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                   # the return word plus one word
ESP_AFTER_RET = ENTRY_ESP + 4 + 4         # RET 0x4 pops the return and the word
ARG_FLAG = 4                              # ENTRY_ESP + 0x4, the stack word
PUSHED_WORD = 0x18                        # ENTRY_ESP - 0x8, the pushed section
RET_WORD = 0x14                           # ENTRY_ESP - 0xc, the last CALL return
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
    """Five shapes: a missing section, a missing one and three flags."""
    return [(True, 1, 101),
            (True, 0, 102),
            (False, 1, 103),
            (True, 0x7FFFFFFF, 104),
            (True, 0x80000000, 105)]


def random_case(rng):
    """The missing section, the flag and the seed."""
    return (rng.randrange(6) != 0, rng.getrandbits(32), rng.getrandbits(24))


def seeded_flag(seed):
    return (SEEDED_FLAG + (seed & 0xFFFF)) & MASK


def model(case, mutation=None):
    """What the entry should leave: the calls, the two globals, the registers,
    `ESP` and the two stack windows."""
    (has_section, flag, seed) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    if mutation == "null_section_runs_on":
        has_section = True
    runs = has_section

    calls = []
    below = bytearray(pattern(STACK_WINDOW, seed))
    if runs:
        section = SECTION
        if mutation == "enter_call_missing":
            pass
        else:
            first = 0 if mutation == "enter_argument_is_not_the_section" else section
            calls.append(("enter", (first,)))
        if mutation != "leave_call_missing":
            last = 0 if mutation == "leave_argument_is_not_the_section" else section
            calls.append(("leave", (last,)))
        if mutation == "enter_and_leave_swapped":
            calls = tuple(reversed(calls))
        registers["eax"] = (LEAVE_RETURN if mutation != "eax_is_not_the_leave_answer"
                            else incoming["eax"])
        registers["ecx"] = 0 if mutation == "ecx_is_not_the_section" else section
        if mutation != "saved_ebp_missing":
            below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
        if calls:
            if mutation != "pushed_word_missing":
                below[PUSHED_WORD:PUSHED_WORD + 4] = dword(SECTION)
            if mutation != "leave_return_missing":
                below[RET_WORD:RET_WORD + 4] = dword(LEAVE_RET_WORD)
        if mutation == "ret_is_not_8":
            esp = ENTRY_ESP + 12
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
            if mutation == "line_is_not_0xf9":
                line = 0xFA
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

    for name in ("ebx", "edx", "esi", "edi", "ebp"):
        if mutation == f"{name}_clobbered":
            registers[name] = 0

    if runs:
        if mutation == "flag_store_missing":
            stored = seeded_flag(seed)
        elif mutation == "flag_is_zero":
            stored = 0
        elif mutation == "flag_is_complemented":
            stored = (~flag) & MASK
        else:
            stored = flag
    else:
        stored = seeded_flag(seed)
    if mutation == "flag_slot_is_not_7c9144":
        stored = seeded_flag(seed)
    return {"calls": tuple(calls), "ended": ended, "stored": stored,
            "registers": registers, "esp": esp, "below": bytes(below),
            "above": above_of(case, mutation), "guard": guard_of(case, mutation)}


def above_of(case, mutation):
    """The 0x20 bytes at the entry ESP: the return word and the stack word."""
    (has_section, flag, seed) = case
    above = bytearray(pattern(STACK_WINDOW, seed))
    if mutation == "return_word_written":
        above[0:4] = dword(0)
    else:
        above[0:4] = dword(emu.RET_MAGIC)
    above[ARG_FLAG:ARG_FLAG + 4] = dword(flag)
    if mutation == "above_word_written":
        above[8:12] = dword(0)
    return bytes(above)


def guard_of(case, mutation):
    """The guard buffer, which the entry must leave alone."""
    guard = pattern(GUARD_SIZE, case[2])
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]
    return bytes(guard)


MUTATIONS = ("null_section_runs_on", "address_call_missing", "report_call_missing",
             "exit_call_missing", "line_is_not_0xf9", "line_is_plus_one",
             "text_is_not_empty", "exit_word_is_not_minus_one", "enter_call_missing",
             "leave_call_missing", "enter_argument_is_not_the_section",
             "leave_argument_is_not_the_section", "enter_and_leave_swapped",
             "flag_store_missing", "flag_slot_is_not_7c9144", "flag_is_complemented",
             "flag_is_zero", "eax_is_not_the_leave_answer", "ecx_is_not_the_section",
             "edx_clobbered", "ebx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_clobbered", "saved_ebp_missing", "pushed_word_missing",
             "leave_return_missing", "exit_return_missing", "report_return_missing",
             "text_word_missing", "exit_word_missing", "ret_is_not_8",
             "above_word_written", "return_word_written", "guard_written")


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
    """One emulator running the entry with the two section imports and the three
    error-path callees hooked and the globals the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.exit_esp = 0
        # both section calls are stdcall imports, so the slot handler answers
        machine.slots[machine.r32(ENTER)] = ("EnterCriticalSection", self.on_enter)
        machine.slots[machine.r32(LEAVE)] = ("LeaveCriticalSection", self.on_leave)
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)

    def on_enter(self, current):
        """EnterCriticalSection is stdcall on one word."""
        self.calls.append(("enter", (current.arg(0),)))
        return (ENTER_RETURN, 1)

    def on_leave(self, current):
        """LeaveCriticalSection is stdcall on one word."""
        self.calls.append(("leave", (current.arg(0),)))
        return (LEAVE_RETURN, 1)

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
        """(the missing section, the flag, the seed)."""
        machine = self.machine
        mu = machine.mu
        (has_section, flag, seed) = case
        incoming = incoming_of(seed)
        self.calls = []
        self.exit_esp = 0
        mu.mem_write(SECTION, pattern(SECTION_SIZE, seed))
        machine.w32(SECTION_SLOT, 0 if not has_section else SECTION)
        machine.w32(FLAG_SLOT, seeded_flag(seed))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        ended = "return"
        try:
            machine.call(FUNC, flag, limit=CALL_LIMIT, ecx=incoming["ecx"],
                         edx=incoming["edx"],
                         regs=dict((name, incoming[name])
                                   for name in ENTRY_REGISTERS))
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "stored": machine.r32(FLAG_SLOT),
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
                return (f"case {number} FUN_{FUNC:08x} section={case[0]} "
                        f"flag=0x{case[1]:x} {key}: {describe(key, got[key], want[key])}")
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