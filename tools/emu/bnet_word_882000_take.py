# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00520580 of game.exe 1.14d, the two Battle.net words a caller's record
takes and the first global it clears, against a model written from its
disassembly.

Run: cd tools/emu && .venv/bin/python bnet_word_882000_take.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00520580

`FUN_00520580` is 109 bytes. `Disasm 0x520580 0x5205ed` on 2026-12-10:

    00520580  PUSH ESI
    00520581  MOV ESI,ECX
    00520583  TEST ESI,ESI
    00520585  JNZ 0x005205a6
    00520587  PUSH 0xe2
    0052058c  CALL 0x00408090
    00520591  PUSH EAX
    00520592  PUSH 0x6cc837
    00520597  CALL 0x00408a60
    0052059c  ADD ESP,0xc
    0052059f  PUSH -0x1
    005205a1  CALL 0x00681e09
    005205a6  PUSH 0x882004
    005205ab  CALL dword ptr [0x006cc218]
    005205b1  MOV EAX,dword ptr [0x0088201c]
    005205b6  MOV dword ptr [ESI],EAX
    005205b8  MOV ECX,dword ptr [0x00882000]
    005205be  MOV dword ptr [ESI + 0x4],ECX
    005205c1  CMP dword ptr [0x0088201c],0x1b
    005205c8  JNZ 0x005205d1
    005205ca  MOV dword ptr [ESI + 0x4],0x881f80
    005205d1  PUSH 0x882004
    005205d6  MOV dword ptr [0x0088201c],0x0
    005205e0  CALL dword ptr [0x006cc214]
    005205e6  MOV EAX,0x1
    005205eb  POP ESI
    005205ec  RET

Fastcall, `ECX` an output record of two dwords. A null record takes the error
arm: the caller-address hook (`FUN_00408090`, answered with `0x520591`, the
address its CALL left), the diagnostic (`FUN_00408A60` with the word
`0x6CC837`, the call site and line `0xE2`) and `exit(-1)` (`FUN_00681E09`),
the same trio `byte_first_index_table.py` traces. Otherwise, under the
critical section at `0x882004` (`EnterCriticalSection` slot `0x6CC218`,
`LeaveCriticalSection` slot `0x6CC214`, both taking the section as their one
word) it stores `DAT_0088201c` in the first and `DAT_00882000` in the second,
replaces the second with the fixed address `0x881f80` when `DAT_0088201c` is
0x1b, then clears `DAT_0088201c` between the leave argument's PUSH and its
CALL, and answers 1. `DAT_00882000` stays.

The sibling `bnet_word_882000_get` (`FUN_005205f0`, tools/emu) is this
function without the null check and without the clear; `bnet_word_882000_set`
(`FUN_00520550`) writes `DAT_00882000` under the same section.
`XrefsTo 0x520580` on 2026-12-10 lists one data reference,
`0072fac8 -> 00520580 [DATA]`, a Battle.net handler table beside
`bnftp_get_patch` (`0x520020`) and `bnqueue_pop` (`0x5203b0`); no call.

The oracle takes the two import slots over, hooks the assert trio and seeds
both globals. The observables of a case: the seven registers, the ESP, the
answer, the 0x20 bytes of the output record, the 0x20 bytes under and above
the entry ESP, the two globals, a 0x20-byte guard and how the run ended (the
error arm ends on the exit hook, with the ESP at the exit CALL).
`--mutation-check` plants one defect at a time in the model and requires each
of them to be caught. Checks game.exe only.

`d2d` has no counterpart of this take (not compared): d2d has no Battle.net
client.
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
FUNC = 0x00520580
NAME = "bnet_word_882000_take"
STOCK = ("568bf185f6751f68e2000000e8ff7aeeff506837c86c00"
         "e8c484eeff83c40c6affe8631816006804208800ff1518c26c00"
         "a11c20880089068b0d00208800894e04833d1c2088001b7507"
         "c74604801f88006804208800c7051c20880000000000ff1514c26c00"
         "b8010000005ec3")
ENTER_IMPORT = 0x6CC218                 # the EnterCriticalSection slot
LEAVE_IMPORT = 0x6CC214                 # the LeaveCriticalSection slot
LOCK_WORD = 0x882004                    # the section both calls take
FIRST_GLOBAL = 0x88201C                 # the record's first word, then cleared
SECOND_GLOBAL = 0x882000                # the record's second word, kept
OVERRIDE = 0x00881F80                   # the fixed address the 0x1b case uses
FIRST_VALUE = 0x1B                      # the value that selects the override
ASSERT_CALLER = 0x408090                # the caller-address hook of the error arm
DIAGNOSTIC = 0x408A60                   # the diagnostic of the error arm
EXIT = 0x681E09                         # exit(-1) of the error arm
LINE = 0xE2                             # the internal error line
WORD = 0x6CC837                         # the diagnostic's word
CALLER_RETURN = 0x520591                # what the caller hook answers, and the
                                        # address the caller CALL left
DIAG_RETURN = 0x52059C                  # the address the diagnostic CALL left
EXIT_RETURN = 0x5205A6                  # the address the exit CALL left
LEAVE_RETURN = 0x5205E6                 # the address the leave CALL left
RECORD_SIZE = 0x20
WINDOW = 0x20
GUARD_SIZE = 0x20
GUARD = emu.HEAP + 0x40000              # a buffer the entry must not touch
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                 # no stack word: the bare RET pops it alone
ESP_AFTER_RET = ENTRY_ESP + 4
WIN_BASE = ENTRY_ESP - 12               # the main path's three window words
WIN_SIZE = 12
WIN_CALL_RETURN = 0x00                  # WIN_BASE + 0, the leave CALL's word
WIN_ARGUMENT = 0x04                     # WIN_BASE + 4, the leave PUSH
WIN_SAVED_ESI = 0x08                    # WIN_BASE + 8, the PUSH ESI
ERR_BASE = ENTRY_ESP - 20               # the error arm's five window words
ERR_SIZE = 20
ERR_DIAG_RETURN = 0x00                  # ERR_BASE + 0, the diagnostic CALL's word
ERR_WORD = 0x04                         # ERR_BASE + 4, PUSH 0x6cc837
ERR_EXIT_RETURN = 0x08                  # ERR_BASE + 8, the exit CALL's word
ERR_EXIT_WORD = 0x0C                    # ERR_BASE + 12, PUSH -0x1
ERR_SAVED_ESI = 0x10                    # ERR_BASE + 16, the PUSH ESI
ABOVE_SIZE = 4
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}
ENTRY_REGISTERS = ("ebx", "esi", "edi", "ebp")   # what regs supplies


class Fatal(Exception):
    """The exit(-1) the error arm ends on."""


MUTATIONS = ("first_is_zero", "second_is_zero", "second_is_the_first",
             "override_never", "override_always", "override_value_is_wrong",
             "clear_missing", "clear_writes_one", "clear_before_read",
             "record_window_rewritten", "enter_call_missing",
             "leave_call_missing", "enter_record_is_plus_four",
             "leave_record_is_zero", "argument_missing", "answer_is_zero",
             "answer_is_the_first_global", "esi_is_not_restored",
             "ecx_is_cleared", "edx_is_cleared", "ebp_is_the_frame",
             "call_return_missing", "esp_is_the_entry",
             "esp_is_above_the_return", "below_written", "above_written",
             "guard_written", "null_check_missing", "error_line_is_wrong",
             "error_word_is_wrong", "error_site_is_wrong",
             "exit_value_is_zero", "error_esi_not_zero",
             "error_first_global_cleared", "error_exit_esp_wrong")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees beyond ECX, which the rig supplies."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(seed, first global, second global, null record): the override value,
    a value beside it, a zero first, a zero second, a value above the
    override and two null records."""
    return ((3, 0x0000001B, 0x00882428, False), (5, 0x0000001A, 0x00882428, False),
            (7, 0x00000000, 0x00882428, False), (11, 0x0000001B, 0x00000000, False),
            (13, 0x0000001C, 0x7FFE0000, False), (17, 0x0000001B, 0x00882428, True),
            (19, 0x00000005, 0x99999999, True))


def random_case(rng):
    """A seed, the two globals and, one case in eight, a null record."""
    first = FIRST_VALUE if rng.randrange(4) else rng.getrandbits(32)
    return (rng.getrandbits(16), first, rng.getrandbits(32), rng.randrange(8) == 0)


def error_model(case, mutation):
    """What a null record leaves: the assert trio, the exit and the window
    its three CALLs and two PUSHes left."""
    (seed, first, second, _) = case
    incoming = incoming_of(seed)
    line = 0x5C if mutation == "error_line_is_wrong" else LINE
    word = 0x6CC836 if mutation == "error_word_is_wrong" else WORD
    site = DIAG_RETURN if mutation == "error_site_is_wrong" else CALLER_RETURN
    calls = (("caller", (line,)), ("diagnostic", (word, site, line)))
    registers = dict(incoming)
    registers["eax"] = 0                # the diagnostic stub's answer
    registers["ecx"] = 0                # the null record the entry was given
    registers["esi"] = incoming["esi"] if mutation == "error_esi_not_zero" else 0
    globals_seen = (first, second)
    if mutation == "error_first_global_cleared":
        globals_seen = (0, second)
    exit_esp = ENTRY_ESP - 8 if mutation == "error_exit_esp_wrong" else ENTRY_ESP - 12
    below = bytearray(pattern(WINDOW, seed))
    base = ERR_BASE - (ENTRY_ESP - WINDOW)
    below[base + ERR_DIAG_RETURN:base + ERR_DIAG_RETURN + 4] = dword(DIAG_RETURN)
    below[base + ERR_WORD:base + ERR_WORD + 4] = dword(WORD)
    below[base + ERR_EXIT_RETURN:base + ERR_EXIT_RETURN + 4] = dword(EXIT_RETURN)
    below[base + ERR_EXIT_WORD:base + ERR_EXIT_WORD + 4] = dword(0xFFFFFFFF)
    below[base + ERR_SAVED_ESI:base + ERR_SAVED_ESI + 4] = dword(incoming["esi"])
    return {"calls": calls, "registers": registers, "esp": ENTRY_ESP - 12,
            "record": pattern(RECORD_SIZE, seed), "globals": globals_seen,
            "below": bytes(below), "above": dword(emu.RET_MAGIC) +
                pattern(WINDOW, seed)[4:], "guard": pattern(GUARD_SIZE, seed),
            "ended": "exit", "exit_value":
                0 if mutation == "exit_value_is_zero" else 0xFFFFFFFF,
            "exit_esp": exit_esp}


def main_model(case, mutation):
    """What a record leaves: the two reads under the section, the clear and
    the answer 1."""
    (seed, first, second, _) = case
    incoming = incoming_of(seed)
    calls = (("enter", (LOCK_WORD,)), ("leave", (LOCK_WORD,)))
    if mutation == "enter_call_missing":
        calls = (("leave", (LOCK_WORD,)),)
    elif mutation == "leave_call_missing":
        calls = (("enter", (LOCK_WORD,)),)
    elif mutation == "enter_record_is_plus_four":
        calls = (("enter", (LOCK_WORD + 4,)), ("leave", (LOCK_WORD,)))
    elif mutation == "leave_record_is_zero":
        calls = (("enter", (LOCK_WORD,)), ("leave", (0,)))
    elif mutation == "argument_missing":
        calls = (("enter", ()), ("leave", ()))

    stored_first = 0 if mutation == "first_is_zero" else first
    stored_second = second
    if mutation == "second_is_zero":
        stored_second = 0
    elif mutation == "second_is_the_first":
        stored_second = first
    overrides = first == FIRST_VALUE
    if mutation == "override_never":
        overrides = False
    elif mutation == "override_always":
        overrides = True
    if overrides:
        stored_second = OVERRIDE
        if mutation == "override_value_is_wrong":
            stored_second = OVERRIDE + 4

    answer = 1
    if mutation == "answer_is_zero":
        answer = 0
    elif mutation == "answer_is_the_first_global":
        answer = first

    cleared = 0
    if mutation == "clear_missing":
        cleared = first
    elif mutation == "clear_writes_one":
        cleared = 1
    if mutation == "clear_before_read":
        stored_first = 0

    registers = dict(incoming)
    registers["eax"] = answer
    registers["ecx"] = second          # MOV ECX,[0x00882000] on the way out
    if mutation == "ecx_is_cleared":
        registers["ecx"] = 0
    elif mutation == "edx_is_cleared":
        registers["edx"] = 0
    elif mutation == "ebp_is_the_frame":
        registers["ebp"] = ENTRY_ESP - 4
    if mutation == "esi_is_not_restored":
        registers["esi"] = 0

    record = bytearray(pattern(RECORD_SIZE, seed))
    record[0:4] = dword(stored_first)
    record[4:8] = dword(stored_second)
    if mutation == "record_window_rewritten":
        record = bytearray(pattern(RECORD_SIZE, seed ^ 0x5A5A))

    window = bytearray(pattern(WIN_SIZE, seed))
    window[WIN_CALL_RETURN:WIN_CALL_RETURN + 4] = dword(LEAVE_RETURN)
    window[WIN_ARGUMENT:WIN_ARGUMENT + 4] = dword(LOCK_WORD)
    window[WIN_SAVED_ESI:WIN_SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation == "call_return_missing":
        window[WIN_CALL_RETURN:WIN_CALL_RETURN + 4] = pattern(4, seed)
    below = bytearray(pattern(WINDOW, seed))
    tail = WIN_BASE - (ENTRY_ESP - WINDOW)
    below[tail:tail + WIN_SIZE] = window
    if mutation == "below_written":
        below = bytearray(dword(0) + bytes(below)[4:])

    above = dword(emu.RET_MAGIC) + pattern(WINDOW, seed)[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    guard = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        guard = bytes(GUARD_SIZE)

    esp = ESP_AFTER_RET
    if mutation == "esp_is_the_entry":
        esp = ENTRY_ESP
    elif mutation == "esp_is_above_the_return":
        esp = ENTRY_ESP + 8
    return {"calls": calls, "registers": registers, "esp": esp,
            "record": bytes(record), "globals": (cleared, second),
            "below": bytes(below), "above": above, "guard": guard,
            "ended": "return", "exit_value": None, "exit_esp": None}


def model(case, mutation=None):
    """What the entry should leave, by which arm the case takes."""
    if case[3] and mutation != "null_check_missing":
        return error_model(case, mutation)
    if case[3]:
        # null_check_missing: the model skips the null check and claims the
        # main path for a record the entry never writes.
        want = main_model((case[0], case[1], case[2], False), mutation)
        want["record"] = pattern(RECORD_SIZE, case[0])
        return want
    return main_model(case, mutation)


OBSERVABLES = ("calls", "registers", "esp", "record", "globals", "below",
               "above", "guard", "ended", "exit_value", "exit_esp")
BYTES = ("record", "below", "above", "guard")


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
    """One emulator running the entry with the two import slots taken over,
    the assert trio hooked and both globals seeded."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        want = bytes.fromhex(STOCK)
        if bytes(machine.read(FUNC, len(want))) != want:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        stands = tuple(emu.STUB + 16 * (len(machine.slots) + i) for i in range(1, 5))
        machine.slots[stands[0]] = ("EnterCriticalSection", self.on_enter)
        machine.slots[stands[1]] = ("LeaveCriticalSection", self.on_leave)
        machine.w32(ENTER_IMPORT, stands[0])
        machine.w32(LEAVE_IMPORT, stands[1])
        machine.hook(ASSERT_CALLER, self.on_caller, 0)
        machine.hook(DIAGNOSTIC, self.on_diagnostic, 0)
        machine.hook(EXIT, self.on_exit, 0)
        self.record = machine.alloc(RECORD_SIZE)

    def on_enter(self, current):
        """EnterCriticalSection: the section it is given, and 0."""
        self.calls.append(("enter", (current.arg(0),)))
        return (0, 1)

    def on_leave(self, current):
        """LeaveCriticalSection: the section it is given, and nothing."""
        self.calls.append(("leave", (current.arg(0),)))
        return (0, 1)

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
        """(seed, first global, second global, null record)."""
        (seed, first, second, null) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.calls = []
        machine.w32(FIRST_GLOBAL, first)
        machine.w32(SECOND_GLOBAL, second)
        mu.mem_write(self.record, pattern(RECORD_SIZE, seed))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, dword(emu.RET_MAGIC) + pattern(WINDOW, seed)[4:])
        try:
            machine.call(FUNC, limit=CALL_LIMIT, ecx=0 if null else self.record,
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
                "record": bytes(mu.mem_read(self.record, RECORD_SIZE)),
                "globals": (machine.r32(FIRST_GLOBAL), machine.r32(SECOND_GLOBAL)),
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
                        f"null={case[3]} {key}: {describe(key, got[key], want[key])}")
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