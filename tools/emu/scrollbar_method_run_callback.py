# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x4fd970 kind-8 control method callback run of game.exe 1.14d, against a
model transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python scrollbar_method_run_callback.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004fd970

`FUN_004fd970` (84 bytes, 0x4fd970..0x4fd9c4) takes one stack argument, the
holder pointer, which the routine's `RET 4` pops. It reads a control through the word its argument points at, insists
the control's kind is 8, and then runs the control's callback when the argument's
second word is not 0x102 and its third word is 0x20. It answers 1 when it takes
that path and 0 when either of the two argument words sends it away.

    004fd970  PUSH EBP
    004fd971  MOV EBP,ESP
    004fd973  MOV ECX,dword ptr [EBP + 0x8]  ; the argument
    004fd976  MOV EAX,dword ptr [ECX]        ; the control
    004fd978  CMP dword ptr [EAX],0x8
    004fd97b  JZ 0x004fd99c
    004fd97d  PUSH 0x82                      ; line 130
    004fd982  CALL 0x00408090                ; hands back its call site
    004fd987  PUSH EAX
    004fd988  PUSH 0x6cc837                  ; the empty file name
    004fd98d  CALL 0x00408a60                ; the diagnostic
    004fd992  ADD ESP,0xc
    004fd995  PUSH -0x1
    004fd997  CALL 0x00681e09                ; the fatal exit
    004fd99c  CMP dword ptr [ECX + 0x4],0x102
    004fd9a3  JZ 0x004fd9be
    004fd9a5  CMP dword ptr [ECX + 0x8],0x20
    004fd9a9  JNZ 0x004fd9be
    004fd9ab  MOV EAX,dword ptr [EAX + 0x34] ; the callback
    004fd9ae  TEST EAX,EAX
    004fd9b0  JZ 0x004fd9b5
    004fd9b2  PUSH ECX                       ; the argument again
    004fd9b3  CALL EAX
    004fd9b5  MOV EAX,0x1
    004fd9ba  POP EBP
    004fd9bb  RET 0x4
    004fd9be  XOR EAX,EAX
    004fd9c0  POP EBP
    004fd9c1  RET 0x4

runtime-support.md "The internal-error path" describes the four-call sequence;
the oracle hooks the three callees and the exit hook raises, since the real code
does not pass it. The kind 8 at `+0` is the control kind, and `+0x34` the slot
the constructors of this family fill with the callback they were handed; the
sibling scrollbar methods `FUN_004fd830` and `FUN_004fd860` take the control
itself in ECX, so this method takes a holder whose first word points at it.
`XrefsTo 0x4fd970` on 2026-12-10 lists the one data reference at `0x4fda31` in
`FUN_004fd9d0`. `DumpBytes 0x4fd970 0x4fd9c4 84` on 2026-12-10.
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

FUNC = 0x4FD970
NAME = "scrollbar_method_run_callback"
ADDRESS_CALL = 0x408090                   # FUN_00408090, hands back its call site
REPORT = 0x408A60                         # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                     # FUN_00681e09, exit(-1)
FILE_NAME = 0x6CC837                      # DAT_006cc837, the empty file name
SITE = 0x4FD987                           # the address the CALL at 0x4fd982 left
REPORT_RETURN = 0x4FD992                  # the address the report CALL left
EXIT_RETURN = 0x4FD99C                    # the address the exit CALL left
CALLBACK_RETURN = 0x4FD9B5                # the address the CALL EAX at 0x4fd9b3 left
LINE = 0x82                               # line 130
KIND = 8                                  # the control kind the entry insists on
KIND_WORD = 0                             # the control's kind word
STATE_WORD = 4                            # the argument's second word
MODE_WORD = 8                             # the argument's third word
CALLBACK = 0x34                           # the callback slot inside a control
STATE_REFUSED = 0x102                     # the value that sends the entry away
MODE_RUN = 0x20                           # the value the entry asks for
SUCCESS = 1                               # what the entry answers on that path
REFUSAL = 0                               # what it answers when it turns away
CALLBACK_ANSWER = 0x13579BDF              # what the callback stand-in answers
CALLBACK_SLOT = emu.STUB + 16 * 2000      # a stub slot no import takes
HOLDER = emu.HEAP + 0x100000              # the word the argument points at
HOLDER_SIZE = 0x10                        # the three words the entry reads
CONTROL = emu.HEAP + 0x100400             # the control it points at
CONTROL_SIZE = 0x150                      # the size this family allocates
GUARD = emu.HEAP + 0x40000                # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                # PUSH EBP
                      "8bec"              # MOV EBP,ESP
                      "8b4d08"            # MOV ECX,[EBP+0x8]
                      "8b01"              # MOV EAX,[ECX]
                      "833808"            # CMP dword ptr [EAX],0x8
                      "741f"              # JZ 0x4fd99c
                      "6882000000"        # PUSH 0x82
                      "e809a7f0ff"        # CALL 0x408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e8ceb0f0ff"        # CALL 0x408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -0x1
                      "e86d441800"        # CALL 0x681e09
                      "81790402010000"    # CMP dword ptr [ECX+0x4],0x102
                      "7419"              # JZ 0x4fd9be
                      "83790820"          # CMP dword ptr [ECX+0x8],0x20
                      "7513"              # JNZ 0x4fd9be
                      "8b4034"            # MOV EAX,[EAX+0x34]
                      "85c0"              # TEST EAX,EAX
                      "7403"              # JZ 0x4fd9b5
                      "51"                # PUSH ECX
                      "ffd0"              # CALL EAX
                      "b801000000"        # MOV EAX,0x1
                      "5d"                # POP EBP
                      "c20400"            # RET 0x4
                      "33c0"              # XOR EAX,EAX
                      "5d"                # POP EBP
                      "c20400")           # RET 0x4
assert len(STOCK) == 0x4FD9C4 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                   # the return word and the one argument
ESP_AFTER_RET = ENTRY_ESP + 8             # the RET 0x4 pops both words
EXIT_ESP = ENTRY_ESP - 12                 # the frame plus four words, the exit has not popped
SAVED_EBP = 0x1C                          # ENTRY_ESP - 0x4, the PUSH EBP
CALLBACK_ARG = 0x18                       # ENTRY_ESP - 0x8, the PUSH ECX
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
    """Whether the word the argument points at carries the control kind 8."""
    kind, state, _mode, _has_callback, _seed = case
    tag = kind
    if mutation == "kind_test_is_a_presence_test":
        tag = 1 if kind else 0
    if mutation == "kind_test_reads_the_state_word":
        tag = state
    if mutation == "kind_compare_is_a_range_test":
        return tag >= KIND
    return tag == KIND


def arg_word(case, offset):
    """The argument's word at `offset`, which is where a mutation claims the
    entry looks."""
    if offset == MODE_WORD:
        return case[2]
    if offset == STATE_WORD:
        return case[1]
    return case[0]


def state_ok(case, mutation=None):
    """Whether the entry then looks at the argument's third word: the second
    word is not the refused value."""
    value = STATE_REFUSED
    offset = STATE_WORD
    if mutation == "state_refused_value_is_wrong":
        value = 0x103
    if mutation == "state_test_reads_the_mode_word":
        offset = MODE_WORD
    if mutation == "state_test_is_missing":
        return True
    word = arg_word(case, offset)
    if mutation == "state_test_is_reversed":
        return word == value
    return word != value


def mode_ok(case, mutation=None):
    """Whether the entry then calls the callback: the third word is the value
    it asks for."""
    value = MODE_RUN
    offset = MODE_WORD
    if mutation == "mode_value_is_wrong":
        value = 0x21
    if mutation == "mode_test_reads_the_state_word":
        offset = STATE_WORD
    if mutation == "mode_test_is_missing":
        return True
    word = arg_word(case, offset)
    if mutation == "mode_test_is_reversed":
        return word != value
    return word == value


def invoked(case, mutation=None):
    """Whether the entry then calls the callback: the slot it reads is filled."""
    if not (kind_ok(case, mutation) and state_ok(case, mutation)
            and mode_ok(case, mutation)):
        return False
    if mutation == "callback_null_test_is_missing":
        return True
    if mutation == "callback_offset_is_wrong":
        _kind, _state, _mode, _has, seed = case
        word = pattern(CONTROL_SIZE, seed)[0x30:0x34]
        return word != b"\x00" * 4
    if mutation == "callback_runs_twice":
        return case[3]
    return case[3]


def line_of(mutation):
    return LINE + 1 if mutation == "line_is_plus_one" else LINE


def model(case, mutation=None):
    """What the entry should leave: the seven registers, `ESP`, the calls it
    makes, the control, the argument, the guard and the two stack windows."""
    kind, state, mode, has_callback, seed = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    calls = []
    goes = invoked(case, mutation)
    if not kind_ok(case, mutation):
        registers["eax"] = 0              # the diagnostic answers 0, then the exit
        registers["ecx"] = HOLDER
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
        registers["ecx"] = HOLDER
        if not (state_ok(case, mutation) and mode_ok(case, mutation)):
            registers["eax"] = (SUCCESS if mutation == "refusal_answer_is_one"
                                else REFUSAL)
        elif goes:
            registers["eax"] = (0 if mutation == "success_answer_is_zero"
                                else SUCCESS)
            first = (CONTROL if mutation == "callback_arg_is_not_the_control"
                     else HOLDER)
            if mutation != "callback_arg_missing":
                calls.append(("callback", (first,)))
            if mutation == "callback_runs_twice":
                calls.append(("callback", (first,)))
        else:
            registers["eax"] = (state if mutation == "success_answer_is_state"
                                else SUCCESS)
        esp = ESP_AFTER_RET
        if mutation == "ret_does_not_pop_the_word":
            esp = ENTRY_ESP
    for name in REGISTERS:
        if mutation == f"{name}_clobbered":
            registers[name] = 0
    control = bytearray(pattern(CONTROL_SIZE, seed))
    control[KIND_WORD:KIND_WORD + 4] = dword(kind)
    control[CALLBACK:CALLBACK + 4] = dword(0 if not has_callback else CALLBACK_SLOT)
    if mutation == "control_written":
        control = bytearray(b"\x00" * 4) + control[4:]
    holder = bytearray(pattern(HOLDER_SIZE, seed))
    holder[0:4] = dword(CONTROL)
    holder[STATE_WORD:STATE_WORD + 4] = dword(state)
    holder[MODE_WORD:MODE_WORD + 4] = dword(mode)
    if mutation == "holder_state_written":
        holder[STATE_WORD:STATE_WORD + 4] = dword(0)
    if mutation == "holder_mode_written":
        holder[MODE_WORD:MODE_WORD + 4] = dword(0)
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if kind_ok(case, mutation):
        if goes:
            if mutation != "callback_arg_missing":
                below[CALLBACK_ARG:CALLBACK_ARG + 4] = dword(
                    0 if mutation == "callback_arg_is_not_the_control" else HOLDER)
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
            "control": bytes(control), "holder": bytes(holder),
            "guard": bytes(guard), "below": bytes(below),
            "above": bytes(above)}


MUTATIONS = ("kind_test_is_a_presence_test", "kind_test_reads_the_state_word",
             "kind_compare_is_a_range_test", "line_is_plus_one",
             "address_call_missing", "report_call_missing", "exit_call_missing",
             "site_is_not_the_call_site", "exit_word_is_not_minus_one",
             "text_word_is_not_the_file_name", "text_word_missing",
             "exit_word_missing", "report_return_missing",
             "exit_return_missing", "saved_ebp_missing", "state_test_is_missing",
             "state_test_is_reversed", "state_refused_value_is_wrong",
             "state_test_reads_the_mode_word", "mode_test_is_missing",
             "mode_test_is_reversed", "mode_value_is_wrong",
             "mode_test_reads_the_state_word", "callback_offset_is_wrong",
             "callback_null_test_is_missing", "callback_arg_is_not_the_control",
             "callback_arg_missing", "callback_runs_twice",
             "callback_call_site_is_wrong", "callback_call_site_missing",
             "success_answer_is_zero", "refusal_answer_is_one",
             "success_answer_is_state", "ret_does_not_pop_the_word",
             "eax_clobbered", "ebx_clobbered", "ecx_clobbered", "edx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebp_clobbered",
             "control_written", "holder_state_written", "holder_mode_written",
             "guard_written", "return_word_written", "argument_word_cleared")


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
    a callback stand-in registered, and the control, the argument and the guard
    the case seeds."""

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
        """(the kind, the second word, the third word, whether +0x34 is filled,
        the seed)."""
        machine = self.machine
        mu = machine.mu
        kind, state, mode, has_callback, seed = case
        incoming = incoming_of(seed)
        self.calls = []
        self.exit_esp = 0
        mu.mem_write(HOLDER, pattern(HOLDER_SIZE, seed))
        machine.w32(HOLDER, CONTROL)
        machine.w32(HOLDER + STATE_WORD, state)
        machine.w32(HOLDER + MODE_WORD, mode)
        mu.mem_write(CONTROL, pattern(CONTROL_SIZE, seed))
        machine.w32(CONTROL + KIND_WORD, kind)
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
                "holder": bytes(mu.mem_read(HOLDER, HOLDER_SIZE)),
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
                        f"state={case[1]:#x} mode={case[2]:#x} "
                        f"callback={case[3]} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["ended"] != "exit":
            eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
            if eip != emu.RET_MAGIC:
                return (f"case {number} FUN_{FUNC:08x} did not return: "
                        f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Six shapes: the kind 8 with both words and a callback, the kind 8 with
    an empty callback slot, the refused second word, a third word the entry does
    not ask for, a kind of 7 and a kind above 8 (so `tag >= 8` differs from
    `tag == 8`)."""
    return [(8, 0x100, 0x20, True, 3), (8, 0x100, 0x20, False, 5),
            (8, STATE_REFUSED, 0x20, True, 7), (8, 0x100, 0x21, True, 11),
            (7, 0x100, 0x20, True, 13), (9, 0x100, 0x20, True, 17)]


def random_case(rng):
    """A kind, the two argument words, whether +0x34 is filled, and the seed."""
    kind = rng.choice((8, 8, 8, 8, 0, 7, 9, MASK))
    state = rng.choice((0x102, 0x100, 0, 1, 0x20, 0x102, MASK))
    mode = rng.choice((0x20, 0x20, 0x20, 0x21, 0, 0x102, MASK))
    return (kind, state, mode, rng.choice((True, False)), rng.getrandbits(24))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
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