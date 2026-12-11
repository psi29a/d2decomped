# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x506b10 type-9 control callback run of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python control_type9_run_callback.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00506b10

`FUN_00506b10` (83 bytes, 0x506b10..0x506b63) takes one stack argument and
removes it with `RET 4`. It reads a control through the word its argument points
at, insists the control's kind is 9, and then runs the control's callback when
the control's flag word carries two bits and the callback slot is filled.

    00506b10  PUSH EBP
    00506b11  MOV EBP,ESP
    00506b13  MOV EDX,dword ptr [EBP + 0x8]    ; the argument
    00506b16  MOV EAX,dword ptr [EDX]          ; the control
    00506b18  CMP dword ptr [EAX],0x9
    00506b1b  JZ 0x00506b3c
    00506b1d  PUSH 0xc0                        ; line 192
    00506b22  CALL 0x00408090                  ; hands back its call site
    00506b27  PUSH EAX
    00506b28  PUSH 0x6cc837                    ; the empty file name
    00506b2d  CALL 0x00408a60                  ; the diagnostic
    00506b32  ADD ESP,0xc
    00506b35  PUSH -0x1
    00506b37  CALL 0x00681e09                  ; the fatal exit
    00506b3c  MOV ECX,dword ptr [EAX + 0x8]    ; the flag word
    00506b3f  TEST dword ptr [0x006ce270],ECX
    00506b45  JZ 0x00506b5d
    00506b47  TEST dword ptr [0x006ce268],ECX
    00506b4d  JZ 0x00506b5d
    00506b4f  MOV EAX,dword ptr [EAX + 0x34]   ; the callback
    00506b52  TEST EAX,EAX
    00506b54  JZ 0x00506b5d
    00506b56  PUSH EDX                         ; the argument again
    00506b57  CALL EAX
    00506b59  POP EBP
    00506b5a  RET 0x4
    00506b5d  XOR EAX,EAX
    00506b5f  POP EBP
    00506b60  RET 0x4

runtime-support.md "The internal-error path" describes the four-call sequence;
the oracle hooks the three callees and the exit hook raises, since the real code
does not pass it. The kind 9 at `+0` is the control kind the constructor
`FUN_00506b70` writes, and that constructor also installs `0x506b10` itself at
`+0x24` (0x506be5) and the callback it was handed at `+0x34` (0x506bd0). The two
words at `0x6ce268` and `0x6ce270` are the first entries of the `1 << i` table
the bit helpers index, so the two `TEST`s ask for bits 0 and 2 of the flag word.
`XrefsTo 0x506b10` on 2026-12-10 lists the one data reference at `0x506be5` in
that constructor. `DumpBytes 0x506b10 0x506b70 83` on 2026-12-10.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught. Checks game.exe only.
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

FUNC = 0x506B10
NAME = "control_type9_run_callback"
ADDRESS_CALL = 0x408090                   # FUN_00408090, hands back its call site
REPORT = 0x408A60                         # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                     # FUN_00681e09, exit(-1)
FILE_NAME = 0x6CC837                      # DAT_006cc837, the empty file name
SITE = 0x506B27                           # the address the CALL at 0x506b22 left
REPORT_RETURN = 0x506B32                  # the address the report CALL left
EXIT_RETURN = 0x506B3C                    # the address the exit CALL left
CALLBACK_RETURN = 0x506B59                # the address the CALL EAX at 0x506b57 left
LINE = 0xC0                               # line 192
KIND = 9                                  # the control kind the entry insists on
FLAGS = 0x8                               # the flag word inside a control
CALLBACK = 0x34                           # the callback slot inside a control
BIT_LOW = 0x6CE268                        # DAT_006ce268, the 1 << i table
BIT_HIGH = 0x6CE270                       # DAT_006ce270, the same table three on
LOW_MASK = 1                              # bit 0
HIGH_MASK = 4                             # bit 2
CALLBACK_ANSWER = 0x13579BDF              # what the callback stand-in answers
CALLBACK_SLOT = emu.STUB + 16 * 2000      # a stub slot no import takes
HOLDER = emu.HEAP + 0x100000              # the word the argument points at
CONTROL = emu.HEAP + 0x100400             # the control it points at
CONTROL_SIZE = 0x150                      # the size the constructor allocates
GUARD = emu.HEAP + 0x40000                # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                # PUSH EBP
                      "8bec"              # MOV EBP,ESP
                      "8b5508"            # MOV EDX,[EBP+0x8]
                      "8b02"              # MOV EAX,[EDX]
                      "833809"            # CMP dword ptr [EAX],0x9
                      "741f"              # JZ 0x506b3c
                      "68c0000000"        # PUSH 0xc0
                      "e86915f0ff"        # CALL 0x408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e82e1ff0ff"        # CALL 0x408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -0x1
                      "e8cdb21700"        # CALL 0x681e09
                      "8b4808"            # MOV ECX,[EAX+0x8]
                      "850d70e26c00"      # TEST dword ptr [0x6ce270],ECX
                      "7416"              # JZ 0x506b5d
                      "850d68e26c00"      # TEST dword ptr [0x6ce268],ECX
                      "740e"              # JZ 0x506b5d
                      "8b4034"            # MOV EAX,[EAX+0x34]
                      "85c0"              # TEST EAX,EAX
                      "7407"              # JZ 0x506b5d
                      "52"                # PUSH EDX
                      "ffd0"              # CALL EAX
                      "5d"                # POP EBP
                      "c20400"            # RET 0x4
                      "33c0"              # XOR EAX,EAX
                      "5d"                # POP EBP
                      "c20400")           # RET 0x4
assert len(STOCK) == 0x506B63 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                   # the return word and the one argument
ESP_AFTER_RET = ENTRY_ESP + 8             # the RET 0x4 pops both words
EXIT_ESP = ENTRY_ESP - 12                 # the frame plus four words, the exit has not popped
SAVED_EBP = 0x1C                          # ENTRY_ESP - 0x4, the PUSH EBP
CALLBACK_ARG = 0x18                       # ENTRY_ESP - 0x8, the PUSH EDX
CALLBACK_RET = 0x14                       # ENTRY_ESP - 0xc, the CALL EAX's word
REPORT_RET = 0x0C                         # ENTRY_ESP - 0x14, the report CALL's word
TEXT_WORD = 0x10                          # ENTRY_ESP - 0x10, the file name
EXIT_RET = 0x14                           # ENTRY_ESP - 0xc, the exit CALL's word
EXIT_WORD = 0x18                          # ENTRY_ESP - 0x8, the PUSH -0x1
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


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


def kind_ok(case, mutation=None):
    """Whether the word the argument points at carries the control kind 9."""
    kind, flags, _has_callback, _seed = case
    tag = kind
    if mutation == "kind_test_is_a_presence_test":
        tag = 1 if kind else 0
    if mutation == "kind_test_reads_the_flag_word":
        tag = flags
    return tag == KIND


def flags_ok(case, mutation=None):
    """Whether the control's flag word carries the two bits the entry asks for."""
    _kind, flags, _has_callback, _seed = case
    first_mask, second_mask = LOW_MASK, HIGH_MASK
    if mutation == "flag_masks_are_the_wrong_pair":
        first_mask, second_mask = 2, 8
    first = bool(flags & first_mask)
    second = bool(flags & second_mask)
    if mutation == "first_flag_test_is_missing":
        first = True
    if mutation == "second_flag_test_is_missing":
        second = True
    return first and second


def invoked(case, mutation=None):
    """Whether the entry then calls the callback: the slot it reads is filled."""
    if not (kind_ok(case, mutation) and flags_ok(case, mutation)):
        return False
    if mutation == "callback_null_test_is_missing":
        return True
    if mutation == "callback_offset_is_wrong":
        _kind, _flags, _has, seed = case
        word = pattern(CONTROL_SIZE, seed)[0x30:0x34]
        return struct.unpack("<I", word)[0] != 0
    return case[2]


def line_of(mutation):
    return LINE + 1 if mutation == "line_is_plus_one" else LINE


def model(case, mutation=None):
    """What the entry should leave: the seven registers, `ESP`, the calls it
    makes, the control, the guard and the two stack windows."""
    kind, flags, has_callback, seed = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    calls = []
    goes = invoked(case, mutation)
    if not kind_ok(case, mutation):
        registers["eax"] = 0              # the diagnostic answers 0, then the exit
        registers["edx"] = HOLDER
        registers["ebp"] = ENTRY_ESP - 4   # MOV EBP,ESP and the path has no POP
        if mutation != "address_call_missing":
            calls.append(("address", (SITE + 1
                                      if mutation == "site_is_not_the_call_site"
                                      else SITE,)))
        if mutation != "report_call_missing":
            calls.append(("report", (0 if mutation == "text_word_is_not_the_file_name"
                                     else FILE_NAME, SITE, line_of(mutation))))
        if mutation != "exit_call_missing":
            calls.append(("exit", (0 if mutation == "exit_word_is_not_minus_one"
                                   else MASK,)))
        esp = EXIT_ESP
    else:
        registers["ecx"] = flags
        registers["edx"] = HOLDER
        if goes:
            registers["eax"] = (0 if mutation == "callback_answer_is_zero"
                                else CALLBACK_ANSWER)
            calls.append(("callback", (0 if mutation == "callback_arg_is_not_the_record"
                                       else HOLDER,)))
        else:
            registers["eax"] = 0
        esp = ESP_AFTER_RET
        if mutation == "ret_does_not_pop_the_word":
            esp = ENTRY_ESP
    for name in REGISTERS:
        if mutation == f"{name}_clobbered":
            registers[name] = 0
    control = bytearray(pattern(CONTROL_SIZE, seed))
    control[0:4] = dword(kind)
    control[FLAGS:FLAGS + 4] = dword(flags)
    control[CALLBACK:CALLBACK + 4] = dword(0 if not has_callback else CALLBACK_SLOT)
    if mutation == "control_written":
        control = bytearray(b"\x00" * 4) + control[4:]
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if kind_ok(case, mutation):
        if goes:
            if mutation != "callback_arg_missing":
                below[CALLBACK_ARG:CALLBACK_ARG + 4] = dword(
                    0 if mutation == "callback_arg_is_not_the_record" else HOLDER)
            if mutation != "callback_call_site_missing":
                below[CALLBACK_RET:CALLBACK_RET + 4] = dword(
                    EXIT_RETURN if mutation == "callback_call_site_is_wrong"
                    else CALLBACK_RETURN)
    else:
        if mutation != "exit_word_missing":
            below[EXIT_WORD:EXIT_WORD + 4] = dword(
                0 if mutation == "exit_word_is_not_minus_one" else MASK)
        if mutation != "exit_return_missing":
            below[EXIT_RET:EXIT_RET + 4] = dword(EXIT_RETURN)
        if mutation != "text_word_missing":
            below[TEXT_WORD:TEXT_WORD + 4] = dword(
                0 if mutation == "text_word_is_not_the_file_name" else FILE_NAME)
        if mutation != "report_return_missing":
            below[REPORT_RET:REPORT_RET + 4] = dword(REPORT_RETURN)
    guard = bytearray(pattern(GUARD_SIZE, seed))
    if mutation == "guard_written":
        guard = bytearray(b"\x00" * 4) + guard[4:]
    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = (dword(0) if mutation == "return_word_written"
                  else dword(emu.RET_MAGIC))
    above[4:8] = dword(0 if mutation == "argument_word_cleared" else HOLDER)
    return {"calls": tuple(calls), "registers": registers, "esp": esp,
            "control": bytes(control), "holder": dword(CONTROL),
            "guard": bytes(guard), "below": bytes(below), "above": bytes(above)}


MUTATIONS = ("kind_test_is_a_presence_test", "kind_test_reads_the_flag_word",
             "line_is_plus_one", "address_call_missing", "report_call_missing",
             "exit_call_missing", "site_is_not_the_call_site",
             "exit_word_is_not_minus_one", "text_word_is_not_the_file_name",
             "text_word_missing", "exit_word_missing", "report_return_missing",
             "exit_return_missing", "saved_ebp_missing",
             "first_flag_test_is_missing", "second_flag_test_is_missing",
             "flag_masks_are_the_wrong_pair", "callback_offset_is_wrong",
             "callback_null_test_is_missing", "callback_arg_is_not_the_record",
             "callback_arg_missing", "callback_answer_is_zero",
             "callback_call_site_is_wrong", "callback_call_site_missing",
             "ret_does_not_pop_the_word", "eax_clobbered", "ebx_clobbered",
             "ecx_clobbered", "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_clobbered", "control_written", "guard_written",
             "return_word_written", "argument_word_cleared")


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
    """One emulator running the entry with the three error-path callees hooked,
    a callback stand-in registered, and the control and the guard the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        if machine.r32(BIT_LOW) != LOW_MASK or machine.r32(BIT_HIGH) != HIGH_MASK:
            raise SystemExit(f"the bit table moved: [0x{BIT_LOW:x}]="
                             f"{machine.r32(BIT_LOW):#x} [0x{BIT_HIGH:x}]="
                             f"{machine.r32(BIT_HIGH):#x}")
        self.calls = []
        self.exit_esp = 0
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)
        if CALLBACK_SLOT in machine.slots:
            raise SystemExit(f"the stub slot 0x{CALLBACK_SLOT:x} is taken")
        machine.slots[CALLBACK_SLOT] = ("callback", self.on_callback)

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

    def on_callback(self, current):
        """The stand-in at +0x34: it takes the argument and answers a word."""
        self.calls.append(("callback", (current.arg(0),)))
        return (CALLBACK_ANSWER, 1)

    def run(self, case):
        """(the kind, the flag word, whether +0x34 is filled, the seed)."""
        machine = self.machine
        mu = machine.mu
        kind, flags, has_callback, seed = case
        incoming = incoming_of(seed)
        self.calls = []
        self.exit_esp = 0
        mu.mem_write(HOLDER, dword(CONTROL))
        mu.mem_write(CONTROL, pattern(CONTROL_SIZE, seed))
        machine.w32(CONTROL, kind)
        machine.w32(CONTROL + FLAGS, flags)
        machine.w32(CONTROL + CALLBACK, CALLBACK_SLOT if has_callback else 0)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        ended = "return"
        try:
            machine.call(FUNC, HOLDER, limit=CALL_LIMIT,
                         ecx=incoming["ecx"], edx=incoming["edx"],
                         regs=dict((name, incoming[name])
                                   for name in ENTRY_REGISTERS))
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": (self.exit_esp if ended == "exit" else
                        mu.reg_read(UC_X86_REG_ESP)),
                "control": bytes(mu.mem_read(CONTROL, CONTROL_SIZE)),
                "holder": bytes(mu.mem_read(HOLDER, 4)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}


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
                        f"flags={case[1]:#x} callback={case[2]} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["ended"] != "exit":
            eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
            if eip != emu.RET_MAGIC:
                return (f"case {number} FUN_{FUNC:08x} did not return: "
                        f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Six shapes: the kind 9 with both bits and a callback, the kind 9 with
    neither bit, the kind 9 with bit 0 only, the kind 9 with bit 2 only, an
    empty callback slot, and a kind of 8."""
    return [(9, 5, True, 3), (9, 0, True, 5), (9, 1, True, 7), (9, 4, True, 17),
            (9, 5, False, 11), (8, 5, True, 13)]


def random_case(rng):
    """A kind, a flag word, whether +0x34 is filled, and the seed."""
    kind = rng.choice((9, 9, 9, 9, 0, 1, 8, 10, MASK))
    flags = rng.choice((0, 1, 4, 5, 2, 8, 3, 0xF, MASK))
    return (kind, flags, rng.choice((True, False)), rng.getrandbits(24))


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