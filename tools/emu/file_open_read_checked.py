# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x517015 open-and-read check of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python file_open_read_checked.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00517015

`FUN_00517015` (100 bytes, 0x517015..0x517078) is a fastcall on the game object
in `ECX` with two stack words -- an `x`-style word at `[EBP+0x8]` and a size at
`[EBP+0xc]` -- and it leaves on `RET 0x8`.

    00517015  PUSH EBP
    00517016  MOV EBP,ESP
    00517018  PUSH ECX
    00517019  PUSH ESI
    0051701a  PUSH 0x0
    0051701c  LEA EAX,[EBP + -0x8 + 0x4]
    0051701f  PUSH EAX
    00517020  MOV ESI,ECX
    00517022  CALL 0x00516e46
    00517027  MOV EDX,dword ptr [EBP + -0x4]
    0051702a  PUSH 0x0
    0051702c  MOV ECX,ESI
    0051702e  CALL 0x00516eab
    00517033  CMP dword ptr [EBP + 0xc],EAX
    00517036  JNC 0x00517057
    00517038  PUSH 0xa5
    0051703d  CALL 0x00408090
    00517042  PUSH EAX
    00517043  PUSH 0x6cc837
    00517048  CALL 0x00408a60
    0051704d  ADD ESP,0xc
    00517050  PUSH -0x1
    00517052  CALL 0x00681e09
    00517057  PUSH dword ptr [EBP + 0xc]
    0051705a  MOV EDX,dword ptr [EBP + -0x4]
    0051705d  PUSH dword ptr [EBP + 0x8]
    00517060  MOV ECX,ESI
    00517062  CALL 0x00516f85
    00517067  MOV EDX,dword ptr [EBP + -0x4]
    0051706a  MOV ECX,ESI
    0051706c  CALL 0x00516e84
    00517071  MOV EAX,dword ptr [EBP + 0xc]
    00517074  POP ESI
    00517075  LEAVE
    00517076  RET 0x8

The `PUSH ECX` at 0x517018 is both a save and the space for the local: the
`LEA EAX,[EBP-0x4]` at 0x51701c takes that slot's address and the open writes
the handle there, which `MOV EDX,[EBP-0x4]` then reads back twice. The four
callees clean their own words, which the tails confirm: `FUN_00516e46` (the
open, `docs/research/re/datatbls.md:242`) ends `RET 0x8` over the pointer and
the mode, `FUN_00516eab` (`file_open_error_name`) ends `RET 0x4` over its one
word, `d2d_file_read_error_name` at `FUN_00516f85` ends `RET 0x8` over the two
words, and `FUN_00516e84` (the close) tail-jumps to `FUN_004068f0` with no word
of its own. `FUN_00408090` is `MOV EAX,[ESP]; RET`, so it answers the line word
and leaves it; `FUN_00408a60` is the diagnostic that ends in `JMP FUN_0040f960`
(`log_shutdown`); `FUN_00681e09` is the fatal exit. The `ADD ESP,0xc` at
0x51704d drops the three words those two leave.

The branch is `CMP dword ptr [EBP+0xc],EAX` / `JNC`: with the size word at or
above the answer of `FUN_00516eab` the run goes on to the read and the close and
returns the size word in `EAX`, and below it the run takes the diagnostic and
exits with -1. So the deepest word the entry writes is the `FUN_00408a60` return
address at `EBP-0x18` on the error path and `EBP-0x14` on the other.

The observables are the calls in order with their words, the seven registers,
`ESP`, `EIP` (which is `emu.RET_MAGIC` on the read path and 0x517057 where the
exit stops the run), the 0x20 bytes of frame at `EBP-0x20`, the words at the
entry `ESP` and a 0x20-byte band under the frame. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught. Checks
game.exe only.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

import unicorn.x86_const as unicorn_const
from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x517015
NAME = "file_open_read_checked"
OPEN_AT = 0x516E46                              # the open, ret 0x8 over two words
ERROR_NAME = 0x516EAB                           # file_open_error_name, ret 0x4
READ_AT = 0x516F85                              # file_read_error_name, ret 0x8
CLOSE_AT = 0x516E84                             # the close, no word of its own
LINE_AT = 0x408090                              # MOV EAX,[ESP]; RET
REPORT_AT = 0x408A60                            # the diagnostic, ends in a jmp
EXIT_AT = 0x681E09                              # the fatal exit
LOG_OBJECT = 0x6CC837                           # DAT_006cc837, the log word
LINE = 0xA5                                     # the line word the entry pushes
EXIT_CODE = 0xFFFFFFFF
STOPPED_EIP = 0x517057                          # where the run ends on the error path
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4 * (1 + 2)               # the return word and two words
FRAME_EBP = ENTRY_ESP - 4                       # PUSH EBP
FRAME_AT = FRAME_EBP - 0x20
FRAME_SIZE = 0x20
BELOW_BASE = FRAME_EBP - 0x40                   # under the FUN_00408a60 return word
BELOW_SIZE = 0x20
STACK_WINDOW = 0x10
ESP_AFTER_RET = ENTRY_ESP + 4 + 4 * 2
LOCAL_AT = FRAME_EBP - 4                        # the PUSH ECX slot the open writes

REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

STOCK = bytes.fromhex("55"                                    # PUSH EBP
                      "8bec"                                  # MOV EBP,ESP
                      "51"                                    # PUSH ECX
                      "56"                                    # PUSH ESI
                      "6a00"                                  # PUSH 0x0
                      "8d45fc"                                # LEA EAX,[EBP+-0x4]
                      "50"                                    # PUSH EAX
                      "8bf1"                                  # MOV ESI,ECX
                      "e81ffeffff"                            # CALL 0x516e46
                      "8b55fc"                                # MOV EDX,[EBP+-0x4]
                      "6a00"                                  # PUSH 0x0
                      "8bce"                                  # MOV ECX,ESI
                      "e878feffff"                            # CALL 0x516eab
                      "39450c"                                # CMP [EBP+0xc],EAX
                      "731f"                                  # JNC 0x517057
                      "68a5000000"                            # PUSH 0xa5
                      "e84e10efff"                            # CALL 0x408090
                      "50"                                    # PUSH EAX
                      "6837c86c00"                            # PUSH 0x6cc837
                      "e8131aefff"                            # CALL 0x408a60
                      "83c40c"                                # ADD ESP,0xc
                      "6aff"                                  # PUSH -0x1
                      "e8b2ad1600"                            # CALL 0x681e09
                      "ff750c"                                # PUSH [EBP+0xc]
                      "8b55fc"                                # MOV EDX,[EBP+-0x4]
                      "ff7508"                                # PUSH [EBP+0x8]
                      "8bce"                                  # MOV ECX,ESI
                      "e81effffff"                            # CALL 0x516f85
                      "8b55fc"                                # MOV EDX,[EBP+-0x4]
                      "8bce"                                  # MOV ECX,ESI
                      "e813feffff"                            # CALL 0x516e84
                      "8b450c"                                # MOV EAX,[EBP+0xc]
                      "5e"                                    # POP ESI
                      "c9"                                    # LEAVE
                      "c20800")                                # RET 0x8
assert len(STOCK) == 0x517079 - FUNC, f"STOCK is {len(STOCK)} bytes"

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def pattern(size, seed):
    """A buffer with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def incoming_of(case):
    """The registers the entry sees; ECX carries the object."""
    low = case[0] & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": case[3], "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def takes_error_path(case, mutation):
    """The CMP [EBP+0xc],EAX / JNC arm the case walks."""
    (_seed, _word, size, _object, _handle, answer, _line) = case
    below = size < answer
    if mutation == "branch_test_inverted":
        below = not below
    if mutation == "branch_compares_the_first_word":
        below = _word < answer
    return below


def read_words(case, mutation):
    """The two words the read call takes, under a mutation."""
    (_seed, word, size, _object, _handle, _answer, _line) = case
    pair = (word, size)
    if mutation == "read_words_are_swapped":
        pair = (size, word)
    return pair


def open_words(case, mutation):
    """The two words the open call takes, under a mutation."""
    pair = (LOCAL_AT, 0)
    if mutation == "open_words_are_swapped":
        pair = (0, LOCAL_AT)
    if mutation == "open_mode_is_one":
        pair = (LOCAL_AT, 1)
    return pair


def report_words(case, mutation):
    """The words the diagnostic call takes, under a mutation."""
    pair = (LOG_OBJECT, case[6])
    if mutation == "report_words_are_swapped":
        pair = (case[6], LOG_OBJECT)
    if mutation == "report_line_is_one_short":
        pair = (LOG_OBJECT, case[6] - 1)
    return pair


def fixed_cases():
    """(seed, first word, size word, object, the handle the open writes, the
    answer of FUN_00516eab, the line string): the size equal to and one below
    and one above the answer, a zero handle, a zero size and a large pair."""
    return [
        (0x11, 0x00000100, 0x00000040, 0x20000000, 0x0000012C, 0x00000040,
         0x006E3600),
        (0x22, 0x00000100, 0x0000003F, 0x20000000, 0x0000012C, 0x00000040,
         0x006E3600),
        (0x33, 0x00000100, 0x00000041, 0x20000000, 0x00000000, 0x00000040,
         0x006E3600),
        (0x44, 0x00000000, 0x00000000, 0x20000000, 0x00000000, 0x00000000,
         0x006E3600),
        (0x55, 0x7FFFFFFF, 0xFFFFFFFF, 0x20000000, 0x0000012C, 0xFFFFFFFF,
         0x006E3600),
        (0x66, 0x00000001, 0x00000002, 0x20000000, 0x00000001, 0x00000001,
         0x006E3600),
    ]


def random_case(rng):
    """A random pair of words, object, handle, answer and line string."""
    seed = rng.randrange(1, 1 << 24)
    return (seed, rng.randrange(1 << 32), rng.randrange(1 << 32),
            emu.HEAP + rng.randrange(0x1000) * 0x10, rng.randrange(1 << 32),
            rng.randrange(1 << 32), 0x006E3600 + rng.randrange(0x100))


MUTATIONS = (
    "open_not_called",
    "open_words_are_swapped",
    "open_mode_is_one",
    "error_name_not_called",
    "error_name_argument_is_one",
    "branch_test_inverted",
    "branch_compares_the_first_word",
    "report_line_is_one_short",
    "report_words_are_swapped",
    "exit_code_is_zero",
    "read_not_called",
    "read_words_are_swapped",
    "close_not_called",
    "local_not_read_back",
    "return_word_is_the_first_word",
    "frame_leaves_the_stack_short",
)


def model(case, mutation=None):
    """What the entry leaves: the calls, the registers, ESP, EIP, the frame, the
    entry words and the band under the frame."""
    (seed, word, size, object_at, handle, answer, line) = case
    incoming = incoming_of(case)
    error_path = takes_error_path(case, mutation)
    calls = []
    if mutation != "open_not_called":
        calls.append(("open", open_words(case, mutation)))
    written = handle
    if mutation == "local_not_read_back":
        written = 0
    if mutation != "error_name_not_called":
        argument = 1 if mutation == "error_name_argument_is_one" else 0
        calls.append(("error_name", (argument,)))
    if error_path:
        calls.append(("line", (LINE,)))
        calls.append(("report", report_words(case, mutation)))
        code = 0 if mutation == "exit_code_is_zero" else EXIT_CODE
        calls.append(("exit", (code,)))
    else:
        if mutation != "read_not_called":
            calls.append(("read", read_words(case, mutation)))
        if mutation != "close_not_called":
            calls.append(("close", ()))

    frame = bytearray(pattern(FRAME_SIZE, seed))

    def put(offset, value):
        frame[offset - (FRAME_EBP - 0x20):offset - (FRAME_EBP - 0x20) + 4] = \
            dword(value)

    put(FRAME_EBP - 4, written)                  # PUSH ECX, then the open's handle
    put(FRAME_EBP - 8, incoming["esi"])          # PUSH ESI
    put(FRAME_EBP - 0xC, 0)                      # PUSH 0x0
    put(FRAME_EBP - 0x10, FRAME_EBP - 4)         # PUSH EAX (the local's address)
    put(FRAME_EBP - 0x14, 0x517027)              # the open's return word
    put(FRAME_EBP - 0x10, 0x517033)              # FUN_00516eab's return word
    if error_path:
        put(FRAME_EBP - 0x18, 0x51704D)          # FUN_00408a60's return word
        put(FRAME_EBP - 0x14, LOG_OBJECT)
        put(FRAME_EBP - 0x10, STOPPED_EIP)       # FUN_00681e09's return word
        put(FRAME_EBP - 0xC, EXIT_CODE)
        esi = object_at                # MOV ESI,ECX and no POP ESI on this arm
        ebp = FRAME_EBP                # LEAVE never runs, so EBP is the frame
        esp = FRAME_EBP - 0xC
        eip = STOPPED_EIP
        eax = 0                        # FUN_00408a60 and FUN_00681e09 answer 0
    else:
        put(FRAME_EBP - 0xC, size)               # PUSH [EBP+0xc]
        put(FRAME_EBP - 0x10, word)              # PUSH [EBP+0x8]
        put(FRAME_EBP - 0x14, 0x517067)          # the read's return word
        put(FRAME_EBP - 0xC, 0x517071)           # the close's return word
        esi = incoming["esi"]          # POP ESI restores it on this arm
        ebp = incoming["ebp"]          # LEAVE pops the saved frame back
        esp = ESP_AFTER_RET
        eip = emu.RET_MAGIC
        eax = word if mutation == "return_word_is_the_first_word" else size
    if mutation == "frame_leaves_the_stack_short":
        esp -= 4

    registers = {"eax": eax & MASK, "ebx": incoming["ebx"],
                 "ecx": object_at, "edx": written,
                 "esi": esi, "edi": incoming["edi"],
                 "ebp": ebp}
    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = dword(emu.RET_MAGIC)
    above[4:8] = dword(word)
    above[8:12] = dword(size)
    return {"calls": tuple(calls), "registers": registers, "esp": esp,
            "eip": eip, "frame": bytes(frame), "above": bytes(above),
            "below": pattern(BELOW_SIZE, seed)}


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if isinstance(got, tuple) and isinstance(want, tuple):
        return f"got={got!r} want={want!r}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    for index in range(min(len(got), len(want))):
        if got[index] != want[index]:
            return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                    f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
    return f"length got={len(got)} want={len(want)}"


class Rig:
    """One emulator with the four file callees and the three error callees
    hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.handle = 0
        self.answer = 0
        self.line = 0
        machine.hook(OPEN_AT, self.on_open, 2)
        machine.hook(ERROR_NAME, self.on_error_name, 1)
        machine.hook(READ_AT, self.on_read, 2)
        machine.hook(CLOSE_AT, self.on_close, 0)
        machine.hook(LINE_AT, self.on_line, 0)
        machine.hook(REPORT_AT, self.on_report, 0)
        machine.hook(EXIT_AT, self.on_exit, 0)

    def on_open(self, current):
        """FUN_00516e46: the slot, the mode, and the handle this case carries."""
        self.calls.append(("open", tuple(current.arg(index) for index in range(2))))
        current.mu.mem_write(current.arg(0), dword(self.handle))
        return 1

    def on_error_name(self, current):
        """FUN_00516eab: its one word, and the answer that drives the branch."""
        self.calls.append(("error_name", (current.arg(0),)))
        return self.answer

    def on_read(self, current):
        """FUN_00516f85: the two words, with EDX the handle."""
        self.calls.append(("read", tuple(current.arg(index) for index in range(2))))
        return 1

    def on_close(self, current):
        """FUN_00516e84: no word, EDX the handle."""
        self.calls.append(("close", ()))
        return 1

    def on_line(self, current):
        """FUN_00408090: the line word it answers back."""
        self.calls.append(("line", (current.arg(0),)))
        return self.line

    def on_report(self, current):
        """FUN_00408a60: the string and the log word."""
        self.calls.append(("report", tuple(current.arg(index) for index in range(2))))
        return 0

    def on_exit(self, current):
        """FUN_00681e09: the code, and the run stops here."""
        self.calls.append(("exit", (current.arg(0),)))
        current.mu.emu_stop()
        return 0

    def run(self, case):
        """(the seed, the first word, the size word, the object, the handle,
        the answer, the line string)."""
        machine = self.machine
        mu = machine.mu
        (seed, _word, _size, _object, handle, answer, line) = case
        self.calls = []
        self.handle = handle
        self.answer = answer
        self.line = line
        mu.mem_write(FRAME_AT, pattern(FRAME_SIZE, seed))
        mu.mem_write(BELOW_BASE, pattern(BELOW_SIZE, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, case[1], case[2], limit=CALL_LIMIT,
                     regs=incoming_of(case))
        return {"calls": tuple(self.calls),
                "registers": dict(
                    (name, mu.reg_read(getattr(unicorn_const,
                                               "UC_X86_REG_" + name.upper())))
                    for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "eip": mu.reg_read(UC_X86_REG_EIP),
                "frame": bytes(mu.mem_read(FRAME_AT, FRAME_SIZE)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "below": bytes(mu.mem_read(BELOW_BASE, BELOW_SIZE))}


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:08x} "
                        f"word=0x{case[1]:08x} size=0x{case[2]:08x} "
                        f"answer=0x{case[5]:08x} "
                        f"{'error' if takes_error_path(case, mutation) else 'read'} "
                        f"{key}: {describe(key, got[key], want[key])}")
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
