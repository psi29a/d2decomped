# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00517804 of game.exe 1.14d, the D2Hell fault-message preparation
against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python fault_message_prepare.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00517804

`FUN_00517804` is 112 bytes. `Disasm 0x517804 0x517878` on 2026-12-11:

    00517804  PUSH EBP
    00517805  MOV EBP,ESP
    00517807  PUSH ECX
    00517808  CMP dword ptr [0x00881830],0x0
    0051780f  PUSH EBX
    00517810  PUSH ESI
    00517811  PUSH EDI
    00517812  MOV EBX,EDX
    00517814  MOV dword ptr [EBP - 0x4],ECX
    00517817  JZ 0x00517856
    00517819  MOV EDI,0x881818
    0051781e  PUSH EDI
    0051781f  CALL dword ptr [0x006cc218]
    00517825  MOV ESI,dword ptr [0x0072fa1c]
    0051782b  TEST ESI,ESI
    0051782d  JG 0x00517833
    0051782f  XOR ESI,ESI
    00517831  JMP 0x0051784b
    00517833  PUSH dword ptr [EBP + 0x8]
    00517836  PUSH EBX
    00517837  PUSH dword ptr [EBP - 0x4]
    0051783a  CALL dword ptr [ESI + 0x8]
    0051783d  TEST EAX,EAX
    0051783f  JNZ 0x0051786b
    00517841  MOV EAX,dword ptr [0x0072fa14]
    00517846  ADD EAX,ESI
    00517848  MOV ESI,dword ptr [EAX + 0x4]
    0051784b  TEST ESI,ESI
    0051784d  JG 0x00517833
    0051784f  PUSH EDI
    00517850  CALL dword ptr [0x006cc214]
    00517856  PUSH dword ptr [EBP + 0x8]
    00517859  PUSH 0x6debcc
    0051785e  PUSH EBX
    0051785f  CALL 0x004135d0
    00517864  POP EDI
    00517865  POP ESI
    00517866  POP EBX
    00517867  LEAVE
    00517868  RET 0x4
    0051786b  PUSH EDI
    0051786c  CALL dword ptr [0x006cc214]
    00517872  JMP 0x00517864

ECX, EDX and one stack word (the size), `RET 0x4`. When `DAT_00881830` is
zero the section is skipped whole and the run goes straight to the copy.
Otherwise under `EnterCriticalSection`/`LeaveCriticalSection` (`0x6cc218`,
`0x6cc214`, the section word `0x881818` both take) it walks the handler list
at `DAT_0072fa1c`: the callback sits at `entry + 8` and the next pointer at
`DAT_0072fa14 + entry + 4`, a bias the walk adds to every record, so with a
zero bias the next pointer is the record's `+4`. The head and each next are
tested signed: a zero or negative pointer ends the walk. The callback runs
cdecl with the three words (ECX, EDX, size) and pops them itself; a non-zero
answer leaves through the second `LeaveCriticalSection` (`0x6cc214` from
`0x51786b`, return word `0x517872`) and the answer becomes the return value,
the copy never running. With the walk done or the head empty, the section is
left the first way (return word `0x517856`) and
`FUN_004135d0(EDX, "D2Hell Fault.cpp error.", size)` (`0x6debcc`, the bounded
copy, `RET 0xc`) fills the buffer; the answer is then the copy stub's 0, or
on an exhausted walk the last bias-plus-record address the `ADD` built, or
the incoming `EAX` when the head ended the walk before any record. `ECX`
and `EDX` come back as they came in (the body only copies them); `EBX`,
`ESI`, `EDI` and `EBP` are restored.

`XrefsTo 0x517804` on 2026-12-11 lists three calls: `FUN_00517874`,
`FUN_005178e9` (cookie_wrapper_5173ef) and `FUN_0051793e`
(cookie_wrapper_51740b), the two cookie wrappers passing a `0x200`-byte
buffer and a `0x200` count (game-cookie-wrappers.md). `DAT_0072fa1c` is
written at `0x6cae6b` (no function) and `DAT_0072fa14` referenced by
`FUN_005177b2`; both start at 0.

The oracle takes the two critical-section slots over, registers a stub as
the handler callback and hooks `FUN_004135d0`. The observables of a case:
the ordered calls, the seven registers, the ESP, the 0x28 bytes below the
entry ESP, the 0x20 bytes above it, a 0x20-byte guard and the EIP. The
records live in a fixed heap region the oracle writes per case (callback at
`+8`, next at `+4` past the seeded bias). `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught.
Checks game.exe only.

No d2d counterpart (not compared): the fault reporter has no port here.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00517804
NAME = "fault_message_prepare"
STOCK = (
    "558bec51833d30188800005356578bda"
    "894dfc743dbf1818880057ff1518c26c"
    "008b351cfa720085f67f0433f6eb18ff"
    "750853ff75fcff560885c0752aa114fa"
    "720003c68b700485f67fe457ff1514c2"
    "6c00ff750868cceb6d0053e86cbdefff"
    "5f5e5bc9c2040057ff1514c26c00ebf0"
)
FLAG = 0x881830                          # the word that gates the section
SECTION = 0x881818                       # the critical section both calls take
ENTER_IMPORT = 0x6CC218                  # the EnterCriticalSection slot
LEAVE_IMPORT = 0x6CC214                  # the LeaveCriticalSection slot
LIST_HEAD = 0x72FA1C                     # the handler list head
TABLE_BIAS = 0x72FA14                    # the bias added to every record
FAULT_STRING = 0x6DEBCC                  # "D2Hell Fault.cpp error."
COPY = 0x4135D0                          # the bounded string copy, RET 0xc
CALLBACK_OFFSET = 0x8                    # the callback in a record
NEG_HEAD = 0x80000001                    # a head the signed test rejects
NEG_TAIL = 0xFFFFFFFE                    # a next the signed test rejects
HANDLER = emu.STUB + 0x8000              # the stub registered as the callback
ENTER_RETURN = 0x517825                  # the address the enter CALL left
HANDLER_RETURN = 0x51783D                # the address the callback CALL left
LEAVE_RETURN = 0x517856                  # the address the walk's leave CALL left
LEAVE_ACCEPT_RETURN = 0x517872           # the address the accept leave CALL left
COPY_RETURN = 0x517864                   # the address the copy CALL left
RECORD_SIZE = 0x20
RECORDS = emu.HEAP                       # the fixed region the rig writes
WINDOW = 0x28                            # below covers the deepest CALL word
GUARD_SIZE = 0x20
GUARD = emu.HEAP + 0x40000               # a buffer the entry must not touch
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                  # the return address plus one stack word
ESP_AFTER_RET = ENTRY_ESP + 8            # RET 0x4 pops the return and the word
ARG_SIZE = 8                             # the stack words above the entry ESP
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


MUTATIONS = ("flag_ignored", "enter_call_missing", "enter_argument_is_zero",
             "leave_call_missing", "leave_section_is_zero",
             "handler_call_missing", "handler_args_swapped",
             "handler_size_is_zero", "handler_first_skipped",
             "negative_head_walks", "negative_tail_walks",
             "handler_never_accepts", "handler_always_accepts",
             "answer_is_zero_on_accept", "answer_is_incoming_eax_on_accept",
             "answer_is_handler_plus_one", "answer_is_exhausted_incoming",
             "bias_walk_stops_early", "copy_call_missing", "copy_dst_is_ecx",
             "copy_src_is_zero", "copy_size_is_zero", "copy_after_accept",
             "saved_ecx_is_edx", "esi_not_restored", "edi_not_restored",
             "ebx_not_restored", "ebp_is_zero", "ecx_is_cleared",
             "edx_is_cleared", "esp_is_the_entry", "esp_is_entry_plus_four",
             "below_written", "above_written", "guard_written")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees beyond ECX, EDX and the stack word."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def record_addrs(count):
    """The addresses the rig gives the records, in list order."""
    return tuple(RECORDS + RECORD_SIZE * i for i in range(count))


def fixed_cases():
    """(seed, flag, bias, verdicts, head, tail, ECX, EDX, size): the flag
    off, an empty head, a negative head, one record not accepting and one
    accepting, two biases, a negative tail, five records, an accept at the
    second, a zero size and the flag off over a list."""
    return ((1, False, 0, (), None, 0, 0x11111111, 0x22222222, 0x200),
            (2, True, 0, (), None, 0, 0x11111111, 0x22222222, 0x200),
            (3, True, 0, (), "neg", 0, 0x11111111, 0x22222222, 0x100),
            (5, True, 0, (0,), None, 0, 0x33333333, 0x44444444, 0x200),
            (7, True, 0, (5,), None, 0, 0x33333333, 0x44444444, 0x200),
            (11, True, 0x10, (0, 0, 7), None, 0, 0x55555555, 0x66666666, 0x40),
            (13, True, 8, (3, 0), None, 0, 0x55555555, 0x66666666, 0x40),
            (17, True, 0, (0, 0, 0), None, NEG_TAIL, 0x77777777, 0x88888888, 0x200),
            (19, True, 0x10, (0,) * 5, None, 0, 0x77777777, 0x88888888, 0x200),
            (23, True, 0, (0, 9), None, 0, 0x99999999, 0xAAAAAAAA, 0x80),
            (29, True, 0, (0, 0), None, 0, 0x99999999, 0xAAAAAAAA, 0),
            (31, False, 0x10, (0, 2), None, 0, 0x11111111, 0x22222222, 0x200))


def random_case(rng):
    """A seed, the flag one case in four, a bias of 0, 8 or 0x10, up to six
    records with mixed verdicts and, one case in eight, a negative tail."""
    verdicts = tuple((0 if rng.randrange(2) else rng.getrandbits(8) | 1)
                     for _ in range(rng.randrange(7)))
    head = "neg" if (not verdicts and rng.randrange(16) == 0) else None
    tail = NEG_TAIL if rng.randrange(8) == 0 else 0
    return (rng.getrandbits(16), rng.randrange(4) == 0, rng.choice((0, 8, 0x10)),
            verdicts, head, tail, rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(16))


def above_bytes(seed, size, mutation):
    """The entry ESP and above: the return magic, the size word and the
    pattern past them."""
    data = dword(emu.RET_MAGIC) + dword(size) + pattern(WINDOW - ARG_SIZE, seed)
    if mutation == "above_written":
        data = dword(0) + data[4:]
    return data


def below_bytes(seed, words, mutation):
    """The 0x28 bytes below the entry ESP: the pattern with the named words
    (offsets from the entry ESP, negative) set."""
    buf = bytearray(pattern(WINDOW, seed))
    for offset, value in words.items():
        index = WINDOW + offset
        buf[index:index + 4] = dword(value)
    if mutation == "below_written":
        buf[0:4] = dword(0)
    return bytes(buf)


def guard_bytes(seed, mutation):
    data = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        data = bytes(GUARD_SIZE)
    return data


def saved_words(incoming, mutation, ecx, edx):
    """The five saved registers below the entry ESP, the ECX slot claimed to
    hold the EDX under the planted defect."""
    slot = edx if mutation == "saved_ecx_is_edx" else ecx
    return {-4: incoming["ebp"], -8: slot, -12: incoming["ebx"],
            -16: incoming["esi"], -20: incoming["edi"]}


def registers_of(incoming, mutation, answer, ecx, edx):
    """The incoming registers with the answer, the two register arguments
    the entry keeps, then any planted defect on top."""
    registers = dict(incoming)
    registers["eax"] = answer
    registers["ecx"] = ecx
    registers["edx"] = edx
    if mutation == "esi_not_restored":
        registers["esi"] = 0
    if mutation == "edi_not_restored":
        registers["edi"] = 0
    if mutation == "ebx_not_restored":
        registers["ebx"] = 0
    if mutation == "ebp_is_zero":
        registers["ebp"] = 0
    if mutation == "ecx_is_cleared":
        registers["ecx"] = 0
    if mutation == "edx_is_cleared":
        registers["edx"] = 0
    return registers


def esp_of(mutation):
    if mutation == "esp_is_the_entry":
        return ENTRY_ESP
    if mutation == "esp_is_entry_plus_four":
        return ENTRY_ESP + 4
    return ESP_AFTER_RET


def model(case, mutation=None):
    """What the entry should leave, by which arm the case takes."""
    (seed, enabled, bias, verdicts, head, tail, ecx, edx, size) = case
    incoming = incoming_of(seed)
    addrs = record_addrs(len(verdicts))
    calls = []
    flag_on = enabled or mutation == "flag_ignored"
    if not flag_on:
        if mutation != "copy_call_missing":
            calls.append(("copy", (0 if mutation == "copy_dst_is_ecx" else edx,
                                   0 if mutation == "copy_src_is_zero" else FAULT_STRING,
                                   0 if mutation == "copy_size_is_zero" else size)))
        return {"calls": tuple(calls),
                "registers": registers_of(incoming, mutation, incoming["eax"], ecx, edx),
                "esp": esp_of(mutation),
                "below": below_bytes(seed, {**saved_words(incoming, mutation, ecx, edx),
                                                -24: size, -28: FAULT_STRING,
                                                -32: edx, -36: COPY_RETURN}, mutation),
                "above": above_bytes(seed, size, mutation),
                "guard": guard_bytes(seed, mutation), "eip": emu.RET_MAGIC}
    if mutation != "enter_call_missing":
        calls.append(("enter", (0 if mutation == "enter_argument_is_zero"
                                else SECTION,)))
    head_addr = NEG_HEAD if head == "neg" else (addrs[0] if addrs else 0)
    records = list(addrs)
    start = 0
    if mutation == "bias_walk_stops_early" and bias and len(records) > 1:
        records, start = records[:1], 0
    elif mutation == "handler_first_skipped" and records and head_addr == records[0]:
        records, start = records[1:], 1
    accepted = None
    verdict = None
    for number, addr in enumerate(records):
        if mutation == "handler_call_missing":
            continue
        if mutation == "handler_args_swapped":
            calls.append(("handler", (edx, ecx, size)))
        elif mutation == "handler_size_is_zero":
            calls.append(("handler", (ecx, edx, 0)))
        else:
            calls.append(("handler", (ecx, edx, size)))
        value = verdicts[number + start]
        if mutation == "handler_never_accepts":
            value = 0
        elif mutation == "handler_always_accepts" and number == 0:
            value = 1
        if value != 0:
            accepted, verdict = addr, value
            break
    if mutation == "negative_head_walks" and head == "neg":
        calls.append(("handler", (ecx, edx, size)))
    if mutation == "negative_tail_walks" and tail == NEG_TAIL and accepted is None:
        calls.append(("handler", (ecx, edx, size)))
    if mutation != "leave_call_missing":
        calls.append(("leave", (0 if mutation == "leave_section_is_zero"
                                else SECTION,)))
    if accepted is not None:
        answer = verdict
        if mutation == "answer_is_zero_on_accept":
            answer = 0
        elif mutation == "answer_is_incoming_eax_on_accept":
            answer = incoming["eax"]
        elif mutation == "answer_is_handler_plus_one":
            answer = verdict + 1
        if mutation == "copy_after_accept":
            calls.append(("copy", (edx, FAULT_STRING, size)))
        words = {**saved_words(incoming, mutation, ecx, edx), -24: SECTION,
                     -28: LEAVE_ACCEPT_RETURN, -32: ecx, -36: HANDLER_RETURN}
        return {"calls": tuple(calls),
                "registers": registers_of(incoming, mutation, answer, ecx, edx),
                "esp": esp_of(mutation),
                "below": below_bytes(seed, words, mutation),
                "above": above_bytes(seed, size, mutation),
                "guard": guard_bytes(seed, mutation), "eip": emu.RET_MAGIC}
    if mutation != "copy_call_missing":
        calls.append(("copy", (0 if mutation == "copy_dst_is_ecx" else edx,
                               0 if mutation == "copy_src_is_zero" else FAULT_STRING,
                               0 if mutation == "copy_size_is_zero" else size)))
    if records and head_addr > 0 and accepted is None:
        answer = bias + records[-1]
        if mutation == "answer_is_exhausted_incoming":
            answer = incoming["eax"]
    else:
        answer = incoming["eax"]
    return {"calls": tuple(calls),
            "registers": registers_of(incoming, mutation, answer, ecx, edx),
            "esp": esp_of(mutation),
            "below": below_bytes(seed, {**saved_words(incoming, mutation, ecx, edx),
                                            -24: size, -28: FAULT_STRING,
                                            -32: edx, -36: COPY_RETURN}, mutation),
            "above": above_bytes(seed, size, mutation),
            "guard": guard_bytes(seed, mutation), "eip": emu.RET_MAGIC}


OBSERVABLES = ("calls", "registers", "esp", "below", "above", "guard", "eip")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "guard"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "registers":
        for name in REGISTERS:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator running the entry with the two critical-section slots
    taken over, a stub registered as the handler callback and the bounded
    copy hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        want = bytes.fromhex(STOCK)
        if bytes(machine.read(FUNC, len(want))) != want:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} body "
                             f"bytes the oracle rebuilds")
        machine.slots[machine.r32(ENTER_IMPORT)] = ("EnterCriticalSection",
                                                    self.on_enter)
        machine.slots[machine.r32(LEAVE_IMPORT)] = ("LeaveCriticalSection",
                                                    self.on_leave)
        machine.slots[HANDLER] = ("fault_handler", self.on_handler)
        machine.hook(COPY, self.on_copy, 3)

    def on_enter(self, current):
        """EnterCriticalSection: the section it is given. The game treats it
        as void, so the stub keeps EAX."""
        self.calls.append(("enter", (current.arg(0),)))
        return (current.mu.reg_read(UC_X86_REG_EAX), 1)

    def on_leave(self, current):
        """LeaveCriticalSection: the section it is given. Void, so the stub
        keeps EAX."""
        self.calls.append(("leave", (current.arg(0),)))
        return (current.mu.reg_read(UC_X86_REG_EAX), 1)

    def on_handler(self, current):
        """The handler stub: the three words it was given (the entry's own
        ECX, EDX and the size — the record pointer is never passed), and
        the seeded verdict for this call in list order."""
        self.calls.append(("handler", (current.arg(0), current.arg(1),
                                       current.arg(2))))
        value = self.verdicts[self.hcount] if self.hcount < len(self.verdicts) else 0
        self.hcount += 1
        return (value, 3)

    def on_copy(self, current):
        """The bounded copy: the destination, the string and the size. It
        keeps EAX so the entry's own EAX computation stays observable.
        (hook handlers return the bare EAX; the nstack lives in the hook.)"""
        self.calls.append(("copy", (current.arg(0), current.arg(1),
                                    current.arg(2))))
        return current.mu.reg_read(UC_X86_REG_EAX)

    def run(self, case):
        """(seed, flag, bias, verdicts, head, tail, ECX, EDX, size)."""
        (seed, enabled, bias, verdicts, head, tail, ecx, edx, size) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.calls = []
        self.hcount = 0
        addrs = record_addrs(len(verdicts))
        self.verdicts = list(verdicts)
        machine.w32(FLAG, 1 if enabled else 0)
        machine.w32(TABLE_BIAS, bias)
        if head == "neg":
            head_word = NEG_HEAD
        elif addrs:
            head_word = addrs[0]
        else:
            head_word = 0
        machine.w32(LIST_HEAD, head_word)
        for number, addr in enumerate(addrs):
            mu.mem_write(addr, pattern(RECORD_SIZE, seed + number))
            machine.w32(addr + CALLBACK_OFFSET, HANDLER)
            nxt = addrs[number + 1] if number + 1 < len(addrs) else tail
            machine.w32(addr + bias + 4, nxt)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP + ARG_SIZE, pattern(WINDOW - ARG_SIZE, seed))
        machine.call(FUNC, size, ecx=ecx, edx=edx,
                     regs=dict((name, incoming[name])
                               for name in ENTRY_REGISTERS))
        return {"calls": tuple(self.calls), "ended": "return",
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "eip": mu.reg_read(UC_X86_REG_EIP)}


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
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:02x} "
                        f"n={len(case[3])} {key}: {describe(key, got[key], want[key])}")
        if want["eip"] == emu.RET_MAGIC and got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{got['eip']:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(MUTATIONS)} mutations caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())