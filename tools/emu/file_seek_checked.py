# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00516f14 of game.exe 1.14d, the checked file seek against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python file_seek_checked.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00516f14

`FUN_00516f14` is 113 bytes. `Disasm 0x516f14 0x516f87` on 2026-12-11:

    00516f14  PUSH EBP
    00516f15  MOV EBP,ESP
    00516f17  SUB ESP,0x108
    00516f1d  MOV EAX,[0x00749de0]
    00516f22  XOR EAX,EBP
    00516f24  MOV dword ptr [EBP - 0x4],EAX
    00516f27  MOV EAX,dword ptr [EBP + 0xc]
    00516f2a  PUSH ESI
    00516f2b  MOV ESI,EDX
    00516f2d  TEST ESI,ESI
    00516f2f  JNZ 0x00516f4d
    00516f31  PUSH 0x70
    00516f33  CALL 0x00408090
    00516f38  PUSH EAX
    00516f39  PUSH 0x6cc837
    00516f3e  CALL 0x00408a60
    00516f43  ADD ESP,0xc
    00516f46  PUSH -0x1
    00516f48  CALL 0x00681e09
    00516f4d  PUSH dword ptr [EBP + 0x10]
    00516f50  MOV EDX,dword ptr [EBP + 0x8]
    00516f53  PUSH EAX
    00516f54  MOV ECX,ESI
    00516f56  CALL 0x00406940
    00516f5b  CMP EAX,-0x1
    00516f5e  JZ 0x00516f6f
    00516f60  MOV ECX,dword ptr [EBP - 0x4]
    00516f63  XOR ECX,EBP
    00516f65  POP ESI
    00516f66  CALL 0x00681a48
    00516f6b  LEAVE
    00516f6c  RET 0xc
    00516f6f  PUSH 0x104
    00516f74  LEA EAX,[EBP + 0xfffffef8]
    00516f7a  PUSH EAX
    00516f7b  PUSH ESI
    00516f7c  CALL 0x00416230
    00516f81  PUSH 0x79
    00516f83  JMP 0x00516f33

Reading: the storm file handle arrives in `EDX` and three stack words follow
(`RET 0xc`). The frame carries a stack-cookie word: `[0x749de0] ^ EBP` stored
at `[EBP-4]`, the buffer `[EBP-0x108]` of `0x104` bytes and the saved `ESI`
below it. A zero handle is fatal at once through the assert trio
(`FUN_00408090` answers the call site `0x516f38`, `FUN_00408a60` takes the
word `0x6cc837` and line `0x70`, `FUN_00681e09(-1)` ends the run). Otherwise
`FUN_00406940` (a forwarder to `SFileSetFilePointer`, storm-file.md) runs as
`(handle, w1, w2, w3)` with `ECX` the handle and `EDX` the first word; the
two stack words go with the call and the forwarder pops them (`RET 0x8`).
An answer of `-1` is fatal the second way: `SFileGetFileName`
(`FUN_00416230`, `RET 0xc`) fills the frame buffer with the file's name,
then the same trio runs with line `0x79` through the `JMP` at `0x516f83`.
Any other answer re-checks the cookie (`FUN_00681a48`,
`__security_check_cookie`, with the cookie word in `ECX`), restores `ESI`
and returns the answer — the seek stub's value survives the cookie check
when that stub keeps `EAX`. The only caller `FUN_005fdea0` passes
`ECX = 0`, a handle at `[ESI+0x54]`-adjacent state and `0, 0` words.

The oracle hooks the forwarder, the name getter, the cookie check and the
three triad functions; the exit hook raises so the run ends where the game
would. The observables of a case: the ordered calls (the exit hook records
its word before ending the run), how the run ended, the exit word and ESP,
the seven registers, the ESP, the 0x120 bytes below the entry ESP (the whole
frame and the triad's stale words), the 0x20 bytes above it and a guard.
`--mutation-check` plants one defect at a time in the model and requires
each of them to be caught. Checks game.exe only.

No d2d counterpart (not compared): the checked seek has no port here.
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
FUNC = 0x00516F14
NAME = "file_seek_checked"
STOCK = (
    "558bec81ec08010000a1e09d740033c5"
    "8945fc8b450c568bf285f6751c6a70e8"
    "5811efff506837c86c00e81d1befff83"
    "c40c6affe8bcae1600ff75108b550850"
    "8bcee8e5f9eeff83f8ff740f8b4dfc33"
    "cd5ee8ddaa1600c9c20c006804010000"
    "8d85f8feffff5056e8aff2efff6a79eb"
    "ae"
)

COOKIE_GLOBAL = 0x749DE0                  # the stack cookie the frame stores
SEEK = 0x406940                           # the SFileSetFilePointer forwarder
GETNAME = 0x416230                        # SFileGetFileName, RET 0xc
COOKIE_CHECK = 0x681A48                   # __security_check_cookie
ASSERT_CALLER = 0x408090                  # the trio's caller-address hook
DIAGNOSTIC = 0x408A60                     # the trio's diagnostic
EXIT = 0x681E09                           # the trio's exit(-1)
WORD = 0x6CC837                           # the diagnostic's word
CALLER_RETURN = 0x516F38                  # what the caller hook answers
DIAG_RETURN = 0x516F43                    # the address the diagnostic CALL left
EXIT_CALL_RETURN = 0x516F4D               # the address the exit CALL left
SEEK_CALL_RETURN = 0x516F5B               # the address the seek CALL left
COOKIE_CALL_RETURN = 0x516F6B             # the address the cookie CALL left
LINE_ZERO = 0x70                          # the zero-handle fatal line
LINE_SEEK = 0x79                          # the failed-seek fatal line
FRAME = 0x108                             # the frame the SUB carves
BUF_SIZE = 0x104                          # the name buffer's size
BUFFER_OFFSET = 0x10C                     # the buffer sits this far below the entry ESP
WINDOW = 0x120                            # below covers the frame and the stale words
GUARD_SIZE = 0x20
GUARD = emu.HEAP + 0x40000                # a buffer the entry must not touch
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 16                  # the return address plus three words
ESP_AFTER_RET = ENTRY_ESP + 16            # RET 0xc pops the return and three words
EXIT_ESP = ENTRY_ESP - 0x118              # where the exit hook fires
ARG_SIZE = 16                             # the return address plus the three words
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


class Fatal(Exception):
    """The exit(-1) a fatal arm ends on."""


MUTATIONS = ("handle_check_ignored", "zero_handle_line_is_wrong",
             "caller_call_missing", "caller_address_is_wrong",
             "diagnostic_word_is_wrong", "diagnostic_args_swapped",
             "diagnostic_call_missing", "exit_word_is_zero",
             "getname_call_missing", "getname_args_swapped",
             "getname_size_is_wrong", "getname_buffer_is_wrong",
             "seek_call_missing", "seek_args_swapped",
             "seek_minus_one_returns", "seek_line_is_wrong",
             "cookie_check_call_missing", "cookie_word_is_wrong",
             "eax_is_zero_on_return", "eax_is_handle_on_return",
             "seek_result_is_zero", "esi_not_restored", "ebx_not_restored",
             "edi_not_restored", "ebp_is_zero", "ecx_is_incoming_on_return",
             "esp_is_the_entry", "esp_is_entry_plus_four",
             "saved_esi_missing", "cookie_word_not_stored",
             "exit_site_is_wrong", "below_written", "above_written",
             "guard_written")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees beyond EDX and the stack words."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(seed, handle, w1, w2, w3, seek result, cookie): a zero handle, a
    plain seek, seeks with words and cookies, the two failed-seek arms,
    boundary results and the cookie check."""
    return ((1, 0, 0, 0, 0, 0, 0x11223344),
            (2, 0x12345678, 0, 0, 0, 0, 0x55667788),
            (3, 0x12345678, 0x100, 0x200, 0, 7, 0x99AABBCC),
            (4, 0x9ABCDEF0, 0x40, 0, 0, -1, 0x11223344),
            (5, 0x9ABCDEF0, 0x800, 0x900, 0xA00, -1, 0x55667788),
            (6, 0x2468ACE0, 1, 2, 3, 0xFFFFFFFE, 0x99AABBCC),
            (7, 0, 0xAAAA, 0xBBBB, 0xCCCC, 5, 0x11223344),
            (8, 0x13579BDF, 0x20, 0, 0, 1, 0xDDEEFF00),
            (9, 0x13579BDF, 0x30, 0, 0, -1, 0x0F0F0F0F),
            (10, 0x0FFF0000, 0, 0, 0, 0x80000000, 0x12121212),
            (11, 0, 1, 2, 3, -1, 0x34343434),
            (12, 0x77777777, 0xF0, 0xE0, 0xD0, -1, 0x56565656),
            (13, 0x2468ACE0, 0, 0, 0, 0xFFFFFFFF, 0x99AABBCC))


def random_case(rng):
    """A seed, a handle zero one case in eight, random words, a seek answer
    of -1 one case in four and a random cookie."""
    handle = 0 if rng.randrange(8) == 0 else rng.getrandbits(32) | 1
    result = -1 if rng.randrange(4) == 0 else rng.getrandbits(32)
    if result == -1 and rng.randrange(2):
        result = rng.getrandbits(32)
    return (rng.getrandbits(16), handle, rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32), result,
            rng.getrandbits(32))


def triad_calls(line, mutation):
    """The assert trio both fatal arms share."""
    calls = []
    wrong_line = (0x71 if line == LINE_ZERO else 0x78)
    if mutation == "zero_handle_line_is_wrong" and line == LINE_ZERO:
        line = wrong_line
    if mutation == "seek_line_is_wrong" and line == LINE_SEEK:
        line = wrong_line
    if mutation != "caller_call_missing":
        site = 0x516F39 if mutation == "caller_address_is_wrong" else CALLER_RETURN
        calls.append(("caller", (line,)))
    else:
        site = CALLER_RETURN
    if mutation != "diagnostic_call_missing":
        word = 0x6CC836 if mutation == "diagnostic_word_is_wrong" else WORD
        if mutation == "diagnostic_args_swapped":
            calls.append(("diagnostic", (site, word, line)))
        else:
            calls.append(("diagnostic", (word, site, line)))
    if mutation == "exit_word_is_zero":
        calls.append(("exit", (0,)))
    else:
        calls.append(("exit", (0xFFFFFFFF,)))
    return calls


def below_bytes(seed, words, mutation):
    """The 0x120 bytes below the entry ESP: the pattern with the named words
    (offsets from the entry ESP, negative) set."""
    buf = bytearray(pattern(WINDOW, seed))
    for offset, value in words.items():
        index = WINDOW + offset
        buf[index:index + 4] = dword(value)
    if mutation == "below_written":
        buf[0:4] = dword(0)
    return bytes(buf)


def above_bytes(seed, case, mutation):
    """The entry ESP and above: the return magic, the three words and the
    pattern past them."""
    (_, _, w1, w2, w3, _, _) = case
    data = (dword(emu.RET_MAGIC) + dword(w1) + dword(w2) + dword(w3)
            + pattern(WINDOW - ARG_SIZE, seed))
    if mutation == "above_written":
        data = dword(0) + data[4:]
    return data


def guard_bytes(seed, mutation):
    data = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        data = bytes(GUARD_SIZE)
    return data


def frame_words(incoming, case, cookie, mutation, seek_words=False):
    """The words the frame leaves below the entry ESP: the saved EBP, the
    cookie word, and either the triad's stale words or the seek's."""
    (seed, handle, w1, w2, w3, result, _) = case
    ebp = ENTRY_ESP - 4
    words = {-4: incoming["ebp"], -8: (cookie ^ ebp) & MASK}
    if mutation == "cookie_word_not_stored":
        del words[-8]
    if seek_words:
        words.update({-0x110: COOKIE_CALL_RETURN, -0x114: w3, -0x118: w2,
                      -0x11C: SEEK_CALL_RETURN})
    else:
        words.update({-0x110: incoming["esi"], -0x114: 0xFFFFFFFF,
                      -0x118: EXIT_CALL_RETURN, -0x11C: WORD,
                      -0x120: DIAG_RETURN})
        if mutation == "exit_site_is_wrong":
            words[-0x118] = 0x516F4E
    if mutation == "saved_esi_missing":
        words.pop(-0x110, None)
    return words


def registers_of(incoming, case, cookie, mutation, ended, result):
    """The registers the run ends with: the fatal arm's or the return's,
    with any planted defect on top."""
    (seed, handle, w1, w2, w3, _, _) = case
    registers = dict(incoming)
    if ended == "exit":
        registers["eax"] = 0
        registers["esi"] = handle
        registers["ebp"] = ENTRY_ESP - 4
        registers["edx"] = w1 if ((result & MASK) == MASK and handle != 0) else handle
        if (result & MASK) == MASK and handle != 0:
            registers["ecx"] = handle
    else:
        registers["eax"] = result
        registers["ecx"] = cookie
        registers["edx"] = w1
        if mutation == "eax_is_zero_on_return":
            registers["eax"] = 0
        elif mutation == "eax_is_handle_on_return":
            registers["eax"] = handle
        elif mutation == "seek_result_is_zero":
            registers["eax"] = 0
        if mutation == "esi_not_restored":
            registers["esi"] = 0
        if mutation == "ecx_is_incoming_on_return":
            registers["ecx"] = incoming["ecx"]
    if mutation == "ebx_not_restored":
        registers["ebx"] = 0
    if mutation == "edi_not_restored":
        registers["edi"] = 0
    if mutation == "ebp_is_zero":
        registers["ebp"] = 0
    return registers


def esp_of(mutation, ended):
    if ended == "exit":
        return EXIT_ESP
    if mutation == "esp_is_the_entry":
        return ENTRY_ESP
    if mutation == "esp_is_entry_plus_four":
        return ENTRY_ESP + 4
    return ESP_AFTER_RET


def seek_call(handle, w1, w2, w3, mutation):
    if mutation == "seek_args_swapped":
        return ("seek", (w1, handle, w2, w3))
    return ("seek", (handle, w1, w2, w3))


def getname_call(handle, mutation):
    buf = ENTRY_ESP - BUFFER_OFFSET
    if mutation == "getname_buffer_is_wrong":
        buf = ENTRY_ESP - 0x104
    size = 0x108 if mutation == "getname_size_is_wrong" else BUF_SIZE
    if mutation == "getname_args_swapped":
        return ("getname", (handle, size, buf))
    return ("getname", (handle, buf, size))


def model(case, mutation=None):
    """What the entry should leave, by which arm the case takes."""
    (seed, handle, w1, w2, w3, result, cookie) = case
    incoming = incoming_of(seed)
    calls = []
    failed_seek = (result & MASK) == MASK
    if handle == 0 and mutation != "handle_check_ignored":
        calls.extend(triad_calls(LINE_ZERO, mutation))
        return {"calls": tuple(calls), "ended": "exit", "exit_value": 0xFFFFFFFF,
                "exit_esp": EXIT_ESP,
                "registers": registers_of(incoming, case, cookie, mutation,
                                          "exit", result),
                "esp": esp_of(mutation, "exit"),
                "below": below_bytes(seed, frame_words(incoming, case, cookie,
                                                       mutation), mutation),
                "above": above_bytes(seed, case, mutation),
                "guard": guard_bytes(seed, mutation)}
    if mutation != "seek_call_missing":
        calls.append(seek_call(handle, w1, w2, w3, mutation))
    if failed_seek and not (mutation == "seek_minus_one_returns"):
        if mutation != "getname_call_missing":
            calls.append(getname_call(handle, mutation))
        calls.extend(triad_calls(LINE_SEEK, mutation))
        return {"calls": tuple(calls), "ended": "exit", "exit_value": 0xFFFFFFFF,
                "exit_esp": EXIT_ESP,
                "registers": registers_of(incoming, case, cookie, mutation,
                                          "exit", result),
                "esp": esp_of(mutation, "exit"),
                "below": below_bytes(seed, frame_words(incoming, case, cookie,
                                                       mutation), mutation),
                "above": above_bytes(seed, case, mutation),
                "guard": guard_bytes(seed, mutation)}
    if mutation != "cookie_check_call_missing":
        word = (cookie + 1) & MASK if mutation == "cookie_word_is_wrong" else cookie
        calls.append(("cookie", (word,)))
    return {"calls": tuple(calls), "ended": "return", "exit_value": None,
            "exit_esp": None,
            "registers": registers_of(incoming, case, cookie, mutation,
                                      "return", result),
            "esp": esp_of(mutation, "return"),
            "below": below_bytes(seed, frame_words(incoming, case, cookie,
                                                   mutation, seek_words=True),
                                 mutation),
            "above": above_bytes(seed, case, mutation),
            "guard": guard_bytes(seed, mutation)}


OBSERVABLES = ("calls", "ended", "exit_value", "exit_esp", "registers", "esp",
               "below", "above", "guard")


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
    """One emulator running the entry with the forwarder, the name getter,
    the cookie check and the assert trio hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        want = bytes.fromhex(STOCK)
        if bytes(machine.read(FUNC, len(want))) != want:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} body "
                             f"bytes the oracle rebuilds")
        machine.hook(SEEK, self.on_seek, 2)
        machine.hook(GETNAME, self.on_getname, 3)
        machine.hook(COOKIE_CHECK, self.on_cookie, 0)
        machine.hook(ASSERT_CALLER, self.on_caller, 0)
        machine.hook(DIAGNOSTIC, self.on_diagnostic, 0)
        machine.hook(EXIT, self.on_exit, 0)

    def on_seek(self, current):
        """The forwarder: the handle, the first word and the two stack
        words; the seeded answer."""
        self.calls.append(("seek", (current.mu.reg_read(UC_X86_REG_ECX),
                                    current.mu.reg_read(UC_X86_REG_EDX),
                                    current.arg(0), current.arg(1))))
        return self.result

    def on_getname(self, current):
        """SFileGetFileName: the handle, the buffer and the size."""
        self.calls.append(("getname", (current.arg(0), current.arg(1),
                                       current.arg(2))))
        return 1

    def on_cookie(self, current):
        """The cookie check: the word in ECX. It keeps EAX so the seek's
        answer stays observable."""
        self.calls.append(("cookie", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return current.mu.reg_read(UC_X86_REG_EAX)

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
        """exit(-1): the word, then the run ends here."""
        self.calls.append(("exit", (current.arg(0),)))
        raise Fatal()

    def run(self, case):
        """(seed, handle, w1, w2, w3, seek result, cookie)."""
        (seed, handle, w1, w2, w3, result, cookie) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.calls = []
        self.result = result
        machine.w32(COOKIE_GLOBAL, cookie)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP + ARG_SIZE, pattern(WINDOW - ARG_SIZE, seed))
        try:
            machine.call(FUNC, w1, w2, w3, ecx=incoming["ecx"], edx=handle,
                         regs=dict((name, incoming[name])
                                   for name in ENTRY_REGISTERS))
            ended = "return"
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "exit_value": 0xFFFFFFFF if ended == "exit" else None,
                "exit_esp": mu.reg_read(UC_X86_REG_ESP) if ended == "exit" else None,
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
                        f"handle=0x{case[1]:08x} result=0x{case[5] & MASK:08x} "
                        f"{key}: {describe(key, got[key], want[key])}")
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