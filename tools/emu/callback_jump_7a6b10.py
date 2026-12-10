# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x469230 callback jump of game.exe 1.14d, against a model transcribed
from its disassembly.

Run: cd tools/emu && .venv/bin/python callback_jump_7a6b10.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00469230

`FUN_00469230` (58 bytes, 0x469230..0x469269) takes no argument and has no frame:
it loads the callback at `DAT_007a6b10`, and a null one leaves through the plain
`RET` at its last byte with `EAX` still 0. A callback that is not null is handed
to `IsBadCodePtr`, the import the pointer at `0x6cc34c` holds and whose stub the
import table of this exe names; the call pushes the callback and the stub pops it,
so the stack is clean again by the `TEST`. A callback the import calls bad raises
the internal error — `FUN_00408090`, the four byte `MOV EAX,[ESP]; RET` that hands
back its caller's return address, is called with `0x339`, an argument its body
does not read, the address it returns goes with `&DAT_006cc837` and `0x339` to
`FUN_00408a60`, and `FUN_00681e09` ends the run with `-1` (runtime-support.md "The
internal-error path"). A callback the import calls good is tail-jumped to with
`JMP dword ptr [0x7a6b10]`, so the run ends inside the callback and the callback's
`EAX` is the answer. gated_record_setup.py:14 lists the two callers, `FUN_0044c4a0`
and its twin `FUN_0044c470`, which push no argument.

    00469230  MOV EAX,[0x007a6b10]       ; a1 10 6b 7a 00   the callback
    00469235  TEST EAX,EAX               ; 85 c0
    00469237  JZ 0x00469269              ; 74 30            null: return
    00469239  PUSH EAX                   ; 50               the import's argument
    0046923a  CALL dword ptr [0x006cc34c] ; ff 15           IsBadCodePtr
    00469240  TEST EAX,EAX               ; 85 c0
    00469242  JZ 0x00469263              ; 74 1f            good: jump
    00469244  PUSH 0x339                 ; 68 39 03 00 00   the line
    00469249  CALL 0x00408090            ; e8 42 ee f9 ff
    0046924e  PUSH EAX                   ; 50
    0046924f  PUSH 0x6cc837              ; 68 37 c8 6c 00   &DAT_006cc837
    00469254  CALL 0x00408a60            ; e8 07 f8 f9 ff
    00469259  ADD ESP,0xc                ; 83 c4 0c
    0046925c  PUSH -0x1                  ; 6a ff
    0046925e  CALL 0x00681e09            ; e8 a6 8b 21 00   the fatal exit
    00469263  JMP dword ptr [0x007a6b10] ; ff 25 10 6b 7a 00
    00469269  RET                        ; c3

`XrefsTo 0x469230` on 2026-12-10 lists one call site, `FUN_0044c4a0` at 0x44c4ac.
The import and the callback are both hooked, so what this claims is the order of
the two events, the words each takes, the seven registers, `ESP`, the 0x20 bytes
below and at the entry `ESP` and a heap buffer the entry must not touch. A run
that ends in the fatal exit returns nothing and the frame and the registers are
not claimed for it. The fixed cases walk the null callback, a good callback and a
bad one; the random cases draw the three at random. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught. Checks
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

FUNC = 0x469230
NAME = "callback_jump_7a6b10"
CALLBACK_POINTER = 0x7A6B10               # DAT_007a6b10, the callback word
TWIN_POINTER = 0x7A740C                   # the other twin's callback word
BAD_CODE_POINTER = 0x6CC34C               # the import the table names IsBadCodePtr
CALLER_ADDRESS = 0x408090                 # MOV EAX,[ESP]; RET, runtime-support.md
DIAGNOSTIC = 0x408A60                     # the internal-error report
FATAL_EXIT = 0x681E09                     # the fatal exit
LINE = 0x339                              # the constant the site pushes
OTHER_LINE = 0x345                        # the twin's line
RETURN_WORD = 0x0046924E                  # the address FUN_00408090 hands back
BAD_CODE_RETURN = 0x00469240              # the word the IsBadCodePtr call pushes
FILE_WORD = 0x006CC837                    # &DAT_006cc837
EXIT_WORD = 0xFFFFFFFF                    # the -1 the exit takes
GUARD = emu.HEAP + 0x70000                # a buffer the entry must not touch
CALLBACK_SLOT = emu.STUB + 0xF000         # the stub address the callback word holds
GUARD_SIZE = 0x40
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("a1106b7a00"        # MOV EAX,[0x7a6b10]
                      "85c0"              # TEST EAX,EAX
                      "7430"              # JZ 0x469269
                      "50"                # PUSH EAX
                      "ff154cc36c00"      # CALL dword ptr [0x6cc34c]
                      "85c0"              # TEST EAX,EAX
                      "741f"              # JZ 0x469263
                      "6839030000"        # PUSH 0x339
                      "e842eef9ff"        # CALL FUN_00408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e807f8f9ff"        # CALL FUN_00408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -0x1
                      "e8a68b2100"        # CALL FUN_00681e09
                      "ff25106b7a00"      # JMP dword ptr [0x7a6b10]
                      "c3")               # RET
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                   # the return word alone
ESP_AFTER_RET = ENTRY_ESP + 4             # a bare RET pops it
BAD_CODE_INDEX = 24                       # the import's return, ENTRY_ESP - 0x8
PUSHED_INDEX = 28                         # the pushed callback, ENTRY_ESP - 0x4
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Fatal(Exception):
    """FUN_00681e09 was reached: the run ends and returns nothing."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees; the entry reads no register but loads EAX."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """Three shapes plus three random-looking ones: a null callback, a good
    callback, a bad one, and a good callback whose answer is not zero."""
    return [(True, 0, 0, 1), (False, 0, 0, 2), (False, 1, 0, 3),
            (False, 0, 0x1234, 4), (False, 0, MASK, 5), (False, 2, 0, 6)]


def random_case(rng):
    """A null callback or a real one, the import's answer and the callback's."""
    null = rng.randrange(3) == 0
    bad = rng.choice((0, 0, 1, 2, rng.getrandbits(32)))
    answer = rng.choice((0, 0, 1, MASK, rng.getrandbits(32)))
    return (null, bad, answer, rng.getrandbits(24))


def fatal_calls(line, mutation):
    """The three calls the internal-error path makes, as the model claims."""
    calls = []
    if mutation != "caller_address_not_called":
        if mutation == "caller_address_arg_is_not_line":
            line = line - 1
        calls.append(("caller_address", (line,)))
    if mutation != "diagnostic_not_called":
        answer = 0 if mutation == "caller_address_answer_is_zero" else RETURN_WORD
        calls.append(("diagnostic", (
            0 if mutation == "diagnostic_file_is_wrong" else FILE_WORD,
            RETURN_WORD - 5 if mutation == "diagnostic_address_is_not_return" else answer,
            OTHER_LINE if mutation == "diagnostic_line_is_not_0x339" else line)))
    if mutation != "fatal_exit_not_called":
        calls.append(("fatal_exit", (0 if mutation == "fatal_exit_word_is_zero"
                                     else EXIT_WORD,)))
    return tuple(calls)


def fatal_word(mutation):
    """The word FUN_00681e09 takes, or None when the model drops the call."""
    if mutation == "fatal_exit_not_called":
        return None
    return 0 if mutation == "fatal_exit_word_is_zero" else EXIT_WORD


def route(null, bad, mutation):
    """Which of the three routes the entry takes, as the model claims."""
    if mutation == "callback_test_inverted":
        return "null" if null else "bad"
    if mutation == "is_bad_code_test_inverted":
        return "jump" if bad else "bad"
    if mutation == "tail_jump_not_taken":
        return "return"
    if null:
        return "null"
    return "bad" if bad else "jump"


def model(case, mutation=None):
    """What the entry should leave: the two events, the fatal word, the
    registers, ESP and the two stack windows."""
    (null, bad, answer, seed) = case
    if mutation == "callback_pointer_is_the_twin":
        null = True
    incoming = incoming_of(seed)
    guard = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]
    taken = route(null, bad, mutation)
    if taken == "bad":
        line = OTHER_LINE if mutation == "fatal_line_is_the_twin" else LINE
        events = [] if mutation == "is_bad_code_not_called" else [
            ("is_bad_code", (CALLBACK_SLOT,))]
        return {"calls": tuple(events + list(fatal_calls(line, mutation))),
                "fatal": fatal_word(mutation), "guard": guard}
    registers = dict(incoming)
    calls = []
    below = bytearray(pattern(STACK_WINDOW, seed))
    pushed = 0 if mutation == "is_bad_code_arg_is_not_callback" else CALLBACK_SLOT
    if taken == "jump":
        if mutation != "is_bad_code_not_called":
            calls.append(("is_bad_code", (pushed,)))
            if mutation != "is_bad_code_return_missing":
                below[BAD_CODE_INDEX:BAD_CODE_INDEX + 4] = dword(BAD_CODE_RETURN)
            if mutation != "pushed_word_missing":
                below[PUSHED_INDEX:PUSHED_INDEX + 4] = dword(pushed)
        if mutation != "tail_jump_not_taken":
            calls.append(("callback", ()))
        if mutation == "tail_jump_answer_ignored":
            registers["eax"] = 0
        elif mutation == "eax_is_bad_code_answer":
            registers["eax"] = bad
        else:
            registers["eax"] = answer
    elif taken == "null" and mutation == "null_callback_jumps":
        calls.append(("callback", ()))
        registers["eax"] = answer
    elif taken == "null" and mutation == "null_callback_returns_one":
        registers["eax"] = 1
    else:
        registers["eax"] = 0
    for name in ("ebx", "ecx", "edx", "esi", "edi"):
        if mutation == name + "_clobbered":
            registers[name] = 0
    if mutation == "below_written":
        below[0:4] = dword(0)
    above = bytearray(dword(emu.RET_MAGIC) + pattern(STACK_WINDOW, seed)[4:])
    if mutation == "above_written":
        above[0:4] = dword(0)
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP
    bundle = {"calls": tuple(calls), "fatal": None, "guard": guard, "esp": esp,
              "below": bytes(below), "above": bytes(above)}
    bundle.update(registers)
    return bundle


MUTATIONS = ("caller_address_not_called", "caller_address_arg_is_not_line",
             "caller_address_answer_is_zero", "diagnostic_not_called",
             "diagnostic_file_is_wrong", "diagnostic_address_is_not_return",
             "diagnostic_line_is_not_0x339", "fatal_exit_not_called",
             "fatal_exit_word_is_zero", "fatal_line_is_the_twin",
             "callback_test_inverted", "is_bad_code_not_called",
             "is_bad_code_arg_is_not_callback", "is_bad_code_test_inverted",
             "tail_jump_not_taken", "tail_jump_answer_ignored",
             "eax_is_bad_code_answer", "null_callback_jumps",
             "null_callback_returns_one", "callback_pointer_is_the_twin",
             "is_bad_code_return_missing", "pushed_word_missing",
             "ebx_clobbered", "ecx_clobbered", "edx_clobbered", "esi_clobbered",
             "edi_clobbered", "esp_off_by_four", "below_written",
             "above_written", "guard_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "guard"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the import, the callback and the exit trio hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.bad = 0
        self.answer = 0
        if CALLBACK_SLOT in machine.slots:
            raise SystemExit("the callback stub address is taken by an import")
        machine.slots[CALLBACK_SLOT] = ("callback", self.on_callback)
        stub = machine.r32(BAD_CODE_POINTER)
        entry = machine.slots[stub]
        machine.slots[stub] = (entry[0], self.on_bad_code)
        machine.hook(CALLER_ADDRESS, self.on_caller_address, 0)
        machine.hook(DIAGNOSTIC, self.on_diagnostic, 0)
        machine.hook(FATAL_EXIT, self.on_fatal_exit, 0)

    def on_bad_code(self, current):
        """IsBadCodePtr: the callback word, then the answer; it pops the word."""
        self.calls.append(("is_bad_code", (current.arg(0),)))
        return self.bad, 1

    def on_callback(self, current):
        """The tail-jumped callback: reached with the entry's return word."""
        self.calls.append(("callback", ()))
        return self.answer, 0

    def on_caller_address(self, current):
        """FUN_00408090: the line constant, then the caller's return address."""
        self.calls.append(("caller_address", (current.arg(0),)))
        return RETURN_WORD

    def on_diagnostic(self, current):
        """FUN_00408a60: the file word, the address and the line."""
        self.calls.append(("diagnostic", tuple(current.arg(index)
                                               for index in range(3))))
        return 0

    def on_fatal_exit(self, current):
        """FUN_00681e09: the word it takes, then the run ends here."""
        word = current.arg(0)
        self.calls.append(("fatal_exit", (word,)))
        raise Fatal(word)

    def run(self, case):
        """(null callback, the import's answer, the callback's answer, seed)."""
        machine = self.machine
        mu = machine.mu
        (null, bad, answer, seed) = case
        self.calls = []
        self.bad = bad
        self.answer = answer
        machine.w32(CALLBACK_POINTER, 0 if null else CALLBACK_SLOT)
        machine.w32(TWIN_POINTER, 0)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        fatal = None
        try:
            machine.call(FUNC, limit=CALL_LIMIT, regs=incoming_of(seed))
        except Fatal as error:
            fatal = error.args[0]
        bundle = {"calls": tuple(self.calls), "fatal": fatal,
                  "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE))}
        if fatal is None:
            bundle["esp"] = mu.reg_read(UC_X86_REG_ESP)
            bundle["below"] = bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                                STACK_WINDOW))
            bundle["above"] = bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))
            bundle.update(dict(
                (name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                for name in REGISTERS))
        return bundle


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[3]:08x} "
                        f"null={int(case[0])} bad=0x{case[1]:08x} "
                        f"answer=0x{case[2]:08x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if want["fatal"] is None:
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