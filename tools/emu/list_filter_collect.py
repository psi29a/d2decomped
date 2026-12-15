# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0065a790 of game.exe 1.14d, the list walk that collects the entries
a filter accepts, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python list_filter_collect.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0065a790

`FUN_0065a790` is 110 bytes. `Disasm 0x65a790 0x65a800` on 2026-12-11:

    0065a790  PUSH EBP
    0065a791  MOV EBP,ESP
    0065a793  MOV ECX,[EBP+0x10]
    0065a796  MOV EAX,[EBP+0x8]
    0065a799  PUSH ESI
    0065a79a  MOV ESI,[EAX+0x74]
    0065a79d  PUSH EDI
    0065a79e  PUSH ECX
    0065a79f  XOR EDI,EDI
    0065a7a1  CALL [0x006cc34c]
    0065a7a7  TEST EAX,EAX
    0065a7a9  JZ 0x0065a7c7
    0065a7ab  PUSH 0x72
    0065a7ad  CALL 0x00408090
    0065a7b2  PUSH EAX
    0065a7b3  PUSH 0x6cc837
    0065a7b8  CALL 0x00408a60
    0065a7bd  ADD ESP,0xc
    0065a7c0  PUSH -0x1
    0065a7c2  CALL 0x00681e09
    0065a7c7  TEST ESI,ESI
    0065a7c9  JZ 0x0065a7f2
    0065a7cb  PUSH EBX
    0065a7cc  MOV EBX,[EBP+0xc]
    0065a7d0  MOV EDX,[EBP+0x14]
    0065a7d3  MOV ECX,ESI
    0065a7d5  CALL [EBP+0x10]
    0065a7d8  TEST EAX,EAX
    0065a7da  JZ 0x0065a7e7
    0065a7dc  MOV [EBX+EDI*4],ESI
    0065a7df  ADD EDI,1
    0065a7e2  CMP EDI,0xf
    0065a7e5  JGE 0x0065a7fa
    0065a7e7  MOV ESI,[ESI+0xe8]
    0065a7ed  TEST ESI,ESI
    0065a7ef  JNZ 0x0065a7d0
    0065a7f1  POP EBX
    0065a7f2  MOV EAX,EDI
    0065a7f4  POP EDI
    0065a7f5  POP ESI
    0065a7f6  POP EBP
    0065a7f7  RET 0x10
    0065a7fa  PUSH 0x78
    0065a7fc  JMP 0x0065a7ad

`RET 0x10` pops the four stack arguments: (container, out, filter, arg). `ESI` takes the list head
at `container + 0x74`. `IsBadCodePtr` (`[0x6cc34c]`, the import the table
names) checks the filter first, before the head is even looked at: a bad
filter raises the internal error on line 0x72 (the caller-address hook
`FUN_00408090`, the diagnostic `FUN_00408a60` with the word `0x6cc837` and
the call site `0x65a7b2`, then `FUN_00681e09(-1)`), the same trio
`bnet_word_882000_take.py` traces. An empty head answers 0 without the walk.
Otherwise the walk calls `filter(entry, arg)` (`ECX` the entry, `EDX` the
argument) for every entry and stores each accepted one (a non-zero answer)
in `out`, advancing through `next` at `entry + 0xe8`. The count in `EDI`
compared against 15 signed: the fifteenth accepted entry is stored and then
the internal error is raised on line 0x78 (the same trio, the `PUSH 0x78`
and `JMP` stub at `0x65a7fa`), so a successful run returns at most 14. The
answer is the count in `EAX`; `EBX`, `ESI`, `EDI` and `EBP` come back as
they came in, `ECX` the last entry visited and `EDX` the argument on the
walk, the filter itself and the incoming `EDX` on the empty path.

`XrefsTo 0x65a790` on 2026-12-11 lists nothing: no call and no data
reference. The address sits between `FUN_0065a590` (units_room_near) and
`FUN_0065a900` (unit_find_list_grow, UnitFinds.cpp), the grow side of the
same find-list machinery.

The oracle takes the `IsBadCodePtr` slot over, registers a stub as the
filter and hooks the assert trio. The observables of a case: the ordered
calls, the seven registers, the ESP, the answer, the 0x40 bytes of the
output array, the 0x20 bytes below and above the entry ESP, a 0x20-byte
guard and how the run ended (either error arm ends on the exit hook, with
the ESP at the exit CALL, one word lower on the overflow arm).
`--mutation-check` plants one defect at a time in the model and requires
each of them to be caught. Checks game.exe only.

No d2d counterpart (not compared): the function has no xref and the module
is not attributed.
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
FUNC = 0x0065A790
NAME = "list_filter_collect"
STOCK = (
            "558bec8b4d108b4508568b7074575133"
            "ffff154cc36c0085c0741c6a72e8ded8"
            "daff506837c86c00e8a3e2daff83c40c"
            "6affe84276020085f67427538b5d0c90"
            "8b55148bceff551085c0740b8934bb83"
            "c70183ff0f7d138bb6e800000085f675"
            "df5b8bc75f5e5dc210006a78ebafcccc")
BAD_CODE_IMPORT = 0x6CC34C               # the IsBadCodePtr slot
PRED = emu.STUB + 0x8000                 # the stub registered as the filter
ASSERT_CALLER = 0x408090                 # the caller-address hook of the error arm
DIAGNOSTIC = 0x408A60                    # the diagnostic of the error arm
EXIT = 0x681E09                          # exit(-1) of the error arm
LINE_BAD = 0x72                          # the internal error line of a bad filter
LINE_FULL = 0x78                         # the internal error line of the full list
WORD = 0x6CC837                          # the diagnostic's word
CALLER_RETURN = 0x65A7B2                 # what the caller hook answers, and the
                                        # address the caller CALL left
DIAG_RETURN = 0x65A7BD                   # the address the diagnostic CALL left
EXIT_RETURN = 0x65A7C7                   # the address the exit CALL left
PRED_RETURN = 0x65A7D8                   # the address the filter CALL left
BAD_RETURN = 0x65A7A7                    # the address the IsBadCodePtr CALL left
HEAD_OFFSET = 0x74                       # the list head in the container
NEXT_OFFSET = 0xE8                       # the next entry in an entry
LIMIT = 15                               # the accepted count that is fatal
CONTAINER_SIZE = 0x80
ENTRY_SIZE = 0x100
MAX_ENTRIES = 20
ARRAY_SIZE = 0x40
CONTAINER = emu.HEAP                     # the alloc order below fixes the three
ARRAY = CONTAINER + CONTAINER_SIZE       # addresses the model also uses
ENTRIES = ARRAY + ARRAY_SIZE
WINDOW = 0x20
GUARD_SIZE = 0x20
GUARD = emu.HEAP + 0x40000               # a buffer the entry must not touch
MASK = 0xFFFFFFFF
CALL_LIMIT = 2000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 20                 # the return address plus four stack words
ESP_AFTER_RET = ENTRY_ESP + 0x14         # RET 0x10 pops the return and the words
ARG_SIZE = 0x14                          # the four stack words above the entry ESP
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}
ENTRY_REGISTERS = ("ebx", "esi", "edi", "ebp")   # what regs supplies


class Fatal(Exception):
    """The exit(-1) an error arm ends on."""


MUTATIONS = ("badcode_call_missing", "badcode_arg_is_zero", "badcode_never",
             "badcode_always", "predicate_first_skipped", "predicate_edx_is_zero",
             "predicate_ecx_is_container", "walk_stops_at_first_miss",
             "walk_is_single_entry", "head_is_null", "empty_list_walks",
             "match_never", "match_always", "match_test_inverted",
             "count_starts_at_one", "answer_is_list_length", "answer_is_zero",
             "limit_is_fourteen", "limit_is_sixteen", "store_index_is_plus_one",
             "first_store_is_dropped", "overflow_stores_nothing",
             "error_line_is_wrong", "error_word_is_wrong", "error_site_is_wrong",
             "caller_call_missing", "diagnostic_args_swapped",
             "exit_value_is_zero", "error_esp_is_wrong", "esi_is_not_restored",
             "edi_is_not_restored", "ebx_is_not_restored", "ebp_is_zero",
             "ecx_is_cleared", "edx_is_zero_on_empty", "esp_is_the_entry",
             "esp_is_entry_plus_four", "below_written", "above_written",
             "guard_written", "array_fully_rewritten")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees beyond the stack words the rig supplies."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def entry_addrs(count):
    """The addresses the rig gives the entries, in list order."""
    return tuple(ENTRIES + ENTRY_SIZE * i for i in range(count))


def fixed_cases():
    """(seed, match values per entry, bad filter, argument): an empty list,
    a walk with no accept, a walk with accepts, exactly fourteen accepts,
    the fifteenth accept, fifteen accepts among sixteen entries, two bad
    filters, a single accept and an accept at the end of the list."""
    return ((3, (), False, 0x5150),
            (5, (0, 0, 0), False, 0x2A),
            (7, (0, 3, 0, 0, 9), False, 0x77),
            (11, (1,) * 14, False, 0x1234),
            (13, (2,) * 15, False, 0x99),
            (17, (1,) * 15 + (0,), False, 0x42),
            (19, (), True, 0x8),
            (23, (1, 2), True, 0x6),
            (29, (5,), False, 0x0),
            (31, (0, 0, 0, 4), False, 0xBEEF))


def random_case(rng):
    """A seed, up to eighteen entries with mixed match values and, one case
    in eight, a bad filter."""
    values = tuple((0 if rng.randrange(2) else rng.getrandbits(8) | 1)
                   for _ in range(rng.randrange(19)))
    return (rng.getrandbits(16), values, rng.randrange(8) == 0, rng.getrandbits(32))


def above_bytes(seed, arg4, mutation):
    """The entry ESP and above: the return magic, the four stack words and
    the pattern past them."""
    data = (dword(emu.RET_MAGIC) + dword(CONTAINER) + dword(ARRAY) + dword(PRED)
            + dword(arg4) + pattern(WINDOW - ARG_SIZE, seed))
    if mutation == "above_written":
        data = dword(0) + data[4:]
    return data


def below_bytes(seed, words, mutation):
    """The 0x20 bytes below the entry ESP: the pattern with the named words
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


def array_bytes(seed, stored, mutation):
    """The output array: the pattern with each (index, entry) store set."""
    if mutation == "array_fully_rewritten":
        return pattern(ARRAY_SIZE, seed)
    buf = bytearray(pattern(ARRAY_SIZE, seed))
    for index, addr in stored:
        buf[index * 4:index * 4 + 4] = dword(addr)
    return bytes(buf)


def registers_of(incoming, mutation, **overrides):
    """The incoming registers with the branch's values, then any planted
    defect on top."""
    registers = dict(incoming)
    registers.update(overrides)
    if mutation == "esi_is_not_restored":
        registers["esi"] = 0
    if mutation == "edi_is_not_restored":
        registers["edi"] = 0
    if mutation == "ebx_is_not_restored":
        registers["ebx"] = 0
    if mutation == "ebp_is_zero":
        registers["ebp"] = 0
    return registers


def esp_of(mutation):
    if mutation == "esp_is_the_entry":
        return ENTRY_ESP
    if mutation == "esp_is_entry_plus_four":
        return ENTRY_ESP + 4
    return ESP_AFTER_RET


def fatal_calls(line, mutation):
    """The assert trio the two error arms share."""
    calls = []
    if mutation == "caller_call_missing":
        pass
    else:
        calls.append(("caller", (line,)))
    word = 0x6CC836 if mutation == "error_word_is_wrong" else WORD
    site = DIAG_RETURN if mutation == "error_site_is_wrong" else CALLER_RETURN
    if mutation == "diagnostic_args_swapped":
        calls.append(("diagnostic", (site, word, line)))
    else:
        calls.append(("diagnostic", (word, site, line)))
    return calls


def bad_filter_model(case, mutation, calls):
    """What a bad filter leaves: the error arm on line 0x72, the walk never
    run, the exit one word below the entry ESP's pushes."""
    (seed, values, _, arg4) = case
    incoming = incoming_of(seed)
    addrs = entry_addrs(len(values))
    line = 0x71 if mutation == "error_line_is_wrong" else LINE_BAD
    calls = calls + fatal_calls(line, mutation)
    exit_value = 0 if mutation == "exit_value_is_zero" else 0xFFFFFFFF
    exit_esp = ENTRY_ESP - 16 if mutation == "error_esp_is_wrong" else ENTRY_ESP - 20
    return {"calls": tuple(calls),
            "registers": registers_of(incoming, mutation, eax=0, ecx=PRED,
                                      edx=incoming["edx"],
                                      esi=addrs[0] if addrs else 0, edi=0,
                                      ebp=ENTRY_ESP - 4),
            "esp": ENTRY_ESP - 20,
            "array": pattern(ARRAY_SIZE, seed),
            "below": below_bytes(seed, {-4: incoming["ebp"], -8: incoming["esi"],
                                        -12: incoming["edi"], -16: 0xFFFFFFFF,
                                        -20: EXIT_RETURN, -24: WORD,
                                        -28: DIAG_RETURN}, mutation),
            "above": above_bytes(seed, arg4, mutation),
            "guard": guard_bytes(seed, mutation),
            "ended": "exit", "exit_value": exit_value, "exit_esp": exit_esp}


def empty_model(case, mutation, calls):
    """What an empty head leaves: the IsBadCodePtr call, the answer 0 and
    the two stale stack words its CALL and argument left."""
    (seed, _, _, arg4) = case
    incoming = incoming_of(seed)
    edx = 0 if mutation == "edx_is_zero_on_empty" else incoming["edx"]
    return {"calls": tuple(calls),
            "registers": registers_of(incoming, mutation, eax=0, ecx=PRED,
                                      edx=edx, ebp=incoming["ebp"]),
            "esp": esp_of(mutation),
            "array": pattern(ARRAY_SIZE, seed),
            "below": below_bytes(seed, {-4: incoming["ebp"], -8: incoming["esi"],
                                        -12: incoming["edi"], -16: PRED,
                                        -20: BAD_RETURN}, mutation),
            "above": above_bytes(seed, arg4, mutation),
            "guard": guard_bytes(seed, mutation),
            "ended": "return", "exit_value": None, "exit_esp": None}


def walk_model(case, mutation, calls, addrs, values):
    """What a walk leaves: one filter call per entry visited, the accepted
    entries stored in order, the answer the count, and either the return or
    the error arm on line 0x78 when the fifteenth entry is accepted."""
    (seed, _, _, arg4) = case
    incoming = incoming_of(seed)
    if mutation == "predicate_first_skipped":
        addrs, values = addrs[1:], values[1:]
    elif mutation == "walk_is_single_entry":
        addrs, values = addrs[:1], values[:1]
    stored = []
    count = 0
    fatal_entry = None
    for addr, value in zip(addrs, values, strict=True):
        if mutation == "predicate_ecx_is_container":
            calls.append(("predicate", (CONTAINER, arg4)))
        elif mutation == "predicate_edx_is_zero":
            calls.append(("predicate", (addr, 0)))
        else:
            calls.append(("predicate", (addr, arg4)))
        match = value != 0
        if mutation == "match_never":
            match = False
        elif mutation == "match_always":
            match = True
        elif mutation == "match_test_inverted":
            match = value == 0
        if not match:
            if mutation == "walk_stops_at_first_miss":
                break
            continue
        index = count
        if mutation == "store_index_is_plus_one":
            index = count + 1
        if mutation == "first_store_is_dropped" and count == 0:
            index = None
        if index is not None:
            stored.append((index, addr))
        count += 1
        limit = LIMIT
        if mutation == "limit_is_sixteen":
            limit = 16
        elif mutation == "limit_is_fourteen":
            limit = 14
        if count >= limit:
            fatal_entry = addr
            break
    if fatal_entry is not None:
        line = 0x79 if mutation == "error_line_is_wrong" else LINE_FULL
        calls = calls + fatal_calls(line, mutation)
        exit_value = 0 if mutation == "exit_value_is_zero" else 0xFFFFFFFF
        exit_esp = ENTRY_ESP - 20 if mutation == "error_esp_is_wrong" else ENTRY_ESP - 24
        stored_out = [] if mutation == "overflow_stores_nothing" else stored
        return {"calls": tuple(calls),
                "registers": registers_of(incoming, mutation, eax=0,
                                          ecx=fatal_entry, edx=arg4,
                                          esi=fatal_entry, edi=count,
                                          ebp=ENTRY_ESP - 4, ebx=ARRAY),
                "esp": ENTRY_ESP - 24,
                "array": array_bytes(seed, stored_out, mutation),
                "below": below_bytes(seed, {-4: incoming["ebp"], -8: incoming["esi"],
                                            -12: incoming["edi"], -16: incoming["ebx"],
                                            -20: 0xFFFFFFFF, -24: EXIT_RETURN,
                                            -28: WORD, -32: DIAG_RETURN}, mutation),
                "above": above_bytes(seed, arg4, mutation),
                "guard": guard_bytes(seed, mutation),
                "ended": "exit", "exit_value": exit_value, "exit_esp": exit_esp}
    answer = count
    if mutation == "count_starts_at_one":
        answer = count + 1
    elif mutation == "answer_is_list_length":
        answer = len(values)
    elif mutation == "answer_is_zero":
        answer = 0
    ecx = addrs[-1] if addrs else PRED
    if mutation == "ecx_is_cleared":
        ecx = 0
    return {"calls": tuple(calls),
            "registers": registers_of(incoming, mutation, eax=answer, ecx=ecx,
                                      edx=arg4, ebp=incoming["ebp"]),
            "esp": esp_of(mutation),
            "array": array_bytes(seed, stored, mutation),
            "below": below_bytes(seed, {-4: incoming["ebp"], -8: incoming["esi"],
                                        -12: incoming["edi"], -16: incoming["ebx"],
                                        -20: PRED_RETURN}, mutation),
            "above": above_bytes(seed, arg4, mutation),
            "guard": guard_bytes(seed, mutation),
            "ended": "return", "exit_value": None, "exit_esp": None}


def model(case, mutation=None):
    """What the entry should leave, by which arm the case takes."""
    (_, values, bad, _) = case
    incoming_calls = []
    if mutation != "badcode_call_missing":
        incoming_calls.append(("badcode",
                               (0 if mutation == "badcode_arg_is_zero" else PRED,)))
    if (bad and mutation != "badcode_never") or mutation == "badcode_always":
        return bad_filter_model(case, mutation, incoming_calls)
    if not values:
        if mutation == "empty_list_walks":
            # the model claims the empty head still visits and accepts entry 0
            return walk_model(case, mutation, incoming_calls, (ENTRIES,), (1,))
        return empty_model(case, mutation, incoming_calls)
    if mutation == "head_is_null":
        return empty_model(case, mutation, incoming_calls)
    return walk_model(case, mutation, incoming_calls, entry_addrs(len(values)), values)


OBSERVABLES = ("calls", "registers", "esp", "array", "below", "above", "guard",
               "ended", "exit_value", "exit_esp")
BYTES = ("array", "below", "above", "guard")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in BYTES:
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
    """One emulator running the entry with the IsBadCodePtr slot taken over,
    a stub registered as the filter and the assert trio hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        want = bytes.fromhex(STOCK)
        if bytes(machine.read(FUNC, len(want))) != want:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} body "
                             f"bytes the oracle rebuilds")
        machine.slots[PRED] = ("filter", self.on_filter)
        machine.slots[machine.r32(BAD_CODE_IMPORT)] = ("IsBadCodePtr", self.on_badcode)
        machine.hook(ASSERT_CALLER, self.on_caller, 0)
        machine.hook(DIAGNOSTIC, self.on_diagnostic, 0)
        machine.hook(EXIT, self.on_exit, 0)

    def on_badcode(self, current):
        """IsBadCodePtr: the filter it is given, and the seeded verdict."""
        self.calls.append(("badcode", (current.arg(0),)))
        return (self.bad, 1)

    def on_filter(self, current):
        """The filter stub: the entry in ECX and the argument in EDX, and the
        seeded verdict for that entry."""
        ecx = current.mu.reg_read(UC_X86_REG_ECX)
        edx = current.mu.reg_read(UC_X86_REG_EDX)
        self.calls.append(("predicate", (ecx, edx)))
        return (self.matches.get(ecx, 0), 0)

    def on_caller(self, current):
        """The caller-address hook: the line word, answered with the call
        site."""
        self.calls.append(("caller", (current.arg(0),)))
        return CALLER_RETURN

    def on_diagnostic(self, current):
        """The diagnostic: the word, the call site and the line."""
        self.calls.append(("diagnostic", (current.arg(0), current.arg(1),
                                          current.arg(2))))
        return 0

    def on_exit(self, current):
        """exit(-1): the run ends here."""
        raise Fatal()

    def run(self, case):
        """(seed, match values per entry, bad filter, argument)."""
        (seed, values, bad, arg4) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.calls = []
        self.bad = 1 if bad else 0
        addrs = entry_addrs(len(values))
        self.matches = dict(zip(addrs, values, strict=True))
        mu.mem_write(CONTAINER, bytes(CONTAINER_SIZE))
        machine.w32(CONTAINER + HEAD_OFFSET, addrs[0] if addrs else 0)
        for number, addr in enumerate(addrs):
            mu.mem_write(addr, pattern(ENTRY_SIZE, seed + number))
            nxt = addrs[number + 1] if number + 1 < len(addrs) else 0
            machine.w32(addr + NEXT_OFFSET, nxt)
        mu.mem_write(ARRAY, pattern(ARRAY_SIZE, seed))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP + ARG_SIZE, pattern(WINDOW - ARG_SIZE, seed))
        try:
            machine.call(FUNC, CONTAINER, ARRAY, PRED, arg4,
                         edx=incoming["edx"],
                         regs=dict((name, incoming[name]) for name in ENTRY_REGISTERS))
            ended = "return"
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "exit_value": 0xFFFFFFFF if ended == "exit" else None,
                "exit_esp": mu.reg_read(UC_X86_REG_ESP) if ended == "exit" else None,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "array": bytes(mu.mem_read(ARRAY, ARRAY_SIZE)),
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
                        f"n={len(case[1])} bad={case[2]} {key}: {describe(key, got[key], want[key])}")
        if want["ended"] == "return" and got["eip"] != emu.RET_MAGIC:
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