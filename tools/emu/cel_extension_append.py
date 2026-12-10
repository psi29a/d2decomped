# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x5fe210 cel extension append of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python cel_extension_append.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005fe210

`FUN_005fe210` (98 bytes, 0x5fe210..0x5fe271) is cdecl with four stack words --
a buffer, a flag, a format word and an argument word -- and it leaves on
`RET 0x10`.

    005fe210  PUSH EBP
    005fe211  MOV EBP,ESP
    005fe213  MOV EAX,dword ptr [EBP + 0x14]
    005fe216  MOV ECX,dword ptr [EBP + 0x10]
    005fe219  PUSH ESI
    005fe21a  PUSH EDI
    005fe21b  MOV EDI,dword ptr [EBP + 0x8]
    005fe21e  PUSH EAX
    005fe21f  PUSH ECX
    005fe220  PUSH EDI
    005fe221  CALL 0x00682da1
    005fe226  ADD ESP,0xc
    005fe229  CMP dword ptr [EBP + 0xc],0x0
    005fe22d  JZ 0x005fe23d
    005fe22f  CMP dword ptr [0x00741efc],0x0
    005fe236  MOV EAX,[0x00741f00]
    005fe23b  JNZ 0x005fe242
    005fe23d  MOV EAX,[0x00741f04]
    005fe242  MOV EDX,EAX
    005fe244  MOV CL,byte ptr [EAX]
    005fe246  ADD EAX,0x1
    005fe249  TEST CL,CL
    005fe24b  JNZ 0x005fe244
    005fe24d  SUB EAX,EDX
    005fe24f  ADD EDI,-0x1
    005fe252  MOV CL,byte ptr [EDI + 0x1]
    005fe255  ADD EDI,0x1
    005fe258  TEST CL,CL
    005fe25a  JNZ 0x005fe252
    005fe25c  MOV ECX,EAX
    005fe25e  SHR ECX,0x2
    005fe261  MOV ESI,EDX
    005fe265  MOV ECX,EAX
    005fe267  AND ECX,0x3
    005fe26c  POP EDI
    005fe26d  POP ESI
    005fe26e  POP EBP
    005fe26f  RET 0x10

The first three words go to `FUN_00682da1`, the detail formatter
`tools/emu/error_detail_report.py` on 2026-12-10 reads as taking a buffer and
two words cdecl, and `ADD ESP,0xc` cleans them here. Then `CMP dword ptr
[EBP+0xc],0x0` picks the string to append: with the flag set and
`DAT_00741efc` set the pointer at `DAT_00741f00` is used, otherwise the one at
`DAT_00741f04`. The stock image holds 1 at `DAT_00741efc`, `0x6e3598` at
`DAT_00741f00` and `0x6e3590` at `DAT_00741f04`, and those two addresses hold
`".dcc"` and `".dc6"` -- the pair [mpq-archives.md](mpq-archives.md) lines 66
to 68 names for `FUN_005fe1f0`. Both scans are the MSVC idiom that starts one
byte before the string: the source scan counts up to and including its
terminator, and the buffer scan leaves `EDI` on the buffer's own terminator.
The copy is `MOVSD.REP` over `length >> 2` dwords and `MOVSB.REP` over
`length & 3` bytes, so it moves the terminator with the text and `EAX` keeps
that length on the way out. `XrefsTo 0x5fe210` on 2026-12-10 lists no
reference, call or data.

The formatter's return word sits at `ENTRY_ESP - 0x1c` and its three words at
`ENTRY_ESP - 0x18`..`ENTRY_ESP - 0x10`, so that is the deepest word the entry
writes and `ADD ESP,0xc` drops them again. The observables are the formatter call with
its three words, the seven registers, `ESP`, the 0x18 bytes at and the 0x20
bytes below the entry `ESP`, the buffer, a guard buffer and the three globals.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught. Checks game.exe only.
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

FUNC = 0x5FE210
NAME = "cel_extension_append"
FORMAT = 0x682DA1                            # the detail formatter, cdecl
FORMAT_RETURN = 0x5FE226                     # the word after the formatter CALL
MASK = 0xFFFFFFFF
CALL_LIMIT = 4000

BUFFER = emu.HEAP + 0x50000                  # the buffer the entry appends to
GUARD = emu.HEAP + 0x60000                   # a buffer the entry must not touch
TEXT_ONE = emu.HEAP + 0x70000                # the string DAT_00741f00 names
TEXT_TWO = emu.HEAP + 0x71000                # the string DAT_00741f04 names
BLOCK = 0x40                                 # one buffer in the runs
BUFFER_SIZE = 0x80                           # the room the append needs

GLOBAL_FLAG = 0x741EFC                       # DAT_00741efc
GLOBAL_ONE = 0x741F00                        # DAT_00741f00
GLOBAL_TWO = 0x741F04                        # DAT_00741f04

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4 * (1 + 4)            # the return word and four words
STACK_WINDOW = 0x18                          # the entry words and a little past
BELOW_BASE = ENTRY_ESP - 0x3C                # under the deepest word of the call
BELOW_SIZE = 0x20
ESP_AFTER_RET = ENTRY_ESP + 4 + 4 * 4

REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

STOCK = bytes.fromhex("55"                                    # PUSH EBP
                      "8bec"                                  # MOV EBP,ESP
                      "8b4514"                                # MOV EAX,[EBP+0x14]
                      "8b4d10"                                # MOV ECX,[EBP+0x10]
                      "56"                                    # PUSH ESI
                      "57"                                    # PUSH EDI
                      "8b7d08"                                # MOV EDI,[EBP+0x8]
                      "50"                                    # PUSH EAX
                      "51"                                    # PUSH ECX
                      "57"                                    # PUSH EDI
                      "e87b4b0800"                            # CALL 0x682da1
                      "83c40c"                                # ADD ESP,0xc
                      "837d0c00"                              # CMP [EBP+0xc],0x0
                      "740e"                                  # JZ 0x5fe23d
                      "833dfc1e740000"                        # CMP [0x741efc],0x0
                      "a1001f7400"                            # MOV EAX,[0x741f00]
                      "7505"                                  # JNZ 0x5fe242
                      "a1041f7400"                            # MOV EAX,[0x741f04]
                      "8bd0"                                  # MOV EDX,EAX
                      "8a08"                                  # MOV CL,[EAX]
                      "83c001"                                # ADD EAX,0x1
                      "84c9"                                  # TEST CL,CL
                      "75f7"                                  # JNZ 0x5fe244
                      "2bc2"                                  # SUB EAX,EDX
                      "83c7ff"                                # ADD EDI,-0x1
                      "8a4f01"                                # MOV CL,[EDI+0x1]
                      "83c701"                                # ADD EDI,0x1
                      "84c9"                                  # TEST CL,CL
                      "75f6"                                  # JNZ 0x5fe252
                      "8bc8"                                  # MOV ECX,EAX
                      "c1e902"                                # SHR ECX,0x2
                      "8bf2f3a5"                              # MOV ESI,EDX
                      "8bc8"                                  # MOV ECX,EAX
                      "83e103f3a4"                            # AND ECX,0x3
                      "5f"                                    # POP EDI
                      "5e"                                    # POP ESI
                      "5d"                                    # POP EBP
                      "c21000")                                # RET 0x10
assert len(STOCK) == 0x5FE272 - FUNC, f"STOCK is {len(STOCK)} bytes"

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def pattern(size, seed):
    """A buffer with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def incoming_of(case):
    """The registers the entry sees; the four arguments are stack words."""
    seed = case[0]
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def chosen_of(case):
    """Which of the two globals the flag and DAT_00741efc pick."""
    return bool(case[1] and case[4])


def chosen_text(case, mutation):
    """The string the entry appends, under a mutation."""
    use = chosen_of(case)
    if mutation == "source_strings_swapped":
        use = not use
    if mutation == "flag_not_read":
        use = False
    if mutation == "global_flag_not_read":
        use = bool(case[1])
    return case[6] if use else case[7]


def count_of(text, mutation):
    """How many bytes the copy moves, under a mutation."""
    length = len(text) + 1
    if mutation == "terminator_not_copied":
        length = len(text)
    if mutation == "count_excludes_dwords":
        length -= length & 3
    if mutation == "count_excludes_tail":
        length -= length & ~3
    return length


def nul_index(buffer, mutation):
    """The index of the buffer's terminator, under a mutation."""
    at = buffer.index(0)
    if mutation == "destination_scan_starts_at_the_buffer":
        at += 1
    return at


def fixed_cases():
    """Handful of appends: the flag off, the flag on under both global values,
    an empty formatted text, a terminator-only string and two copy lengths."""
    return [
        (0x11, 0, 0x006E3600, 0x006E3610, 1, b"ab", b".dcc", b".dc6"),
        (0x22, 1, 0x006E3600, 0x006E3610, 1, b"cel\\", b".dcc", b".dc6"),
        (0x33, 1, 0x006E3600, 0x006E3610, 0, b"cel\\", b".dcc", b".dc6"),
        (0x44, 0, 0x006E3600, 0x006E3610, 0, b"", b".dccx", b".dc6y"),
        (0x55, 1, 0x006E3600, 0x006E3610, 1, b"unit\\levels", b"", b".dc6"),
        (0x66, 1, 0x006E3600, 0x006E3610, 1, b"abcde", b".dcc",
         b"0123456789"),
    ]


def random_case(rng):
    """A random flag, global, strings and formatted text."""
    seed = rng.randrange(1, 1 << 24)
    flag = rng.randrange(2)
    flag_global = rng.randrange(2)
    one = bytes(rng.randrange(0x20, 0x7F)
                for _ in range(rng.randrange(0, 9)))
    two = bytes(rng.randrange(0x20, 0x7F)
                for _ in range(rng.randrange(0, 9)))
    text = bytes(rng.randrange(0x20, 0x7F)
                 for _ in range(rng.randrange(0, 12)))
    return (seed, flag, rng.randrange(1 << 20), rng.randrange(1 << 20),
            flag_global, text, one, two)


MUTATIONS = (
    "flag_not_read",
    "global_flag_not_read",
    "source_strings_swapped",
    "terminator_not_copied",
    "count_excludes_dwords",
    "count_excludes_tail",
    "destination_scan_starts_at_the_buffer",
    "formatter_words_are_swapped",
    "return_word_is_zero",
    "return_word_is_the_buffer_length",
)


def model(case, mutation=None):
    """What the append leaves: the formatter call, the registers, ESP, the stack
    window, the buffer, the guard and the three globals."""
    (seed, flag, format_word, arg_word, flag_global, text, one, two) = case
    incoming = incoming_of(case)
    use = chosen_of(case)
    append = chosen_text(case, mutation)
    count = count_of(append, mutation)
    buffer = bytearray(pattern(BUFFER_SIZE, seed))
    buffer[0:len(text)] = text
    buffer[len(text)] = 0
    at = nul_index(buffer, mutation)
    buffer[at:at + count] = (append + b"\0")[:count]
    length = len(append) + 1
    answer = length
    if mutation == "return_word_is_zero":
        answer = 0
    if mutation == "return_word_is_the_buffer_length":
        answer = len(text) + 1
    calls = ((BUFFER, format_word, arg_word),)
    if mutation == "formatter_words_are_swapped":
        calls = ((BUFFER, arg_word, format_word),)
    registers = {"eax": answer & MASK, "ebx": incoming["ebx"],
                 "ecx": 0, "edx": TEXT_ONE if use else TEXT_TWO,
                 "esi": incoming["esi"], "edi": incoming["edi"],
                 "ebp": incoming["ebp"]}
    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = dword(emu.RET_MAGIC)
    above[4:8] = dword(BUFFER)
    above[8:12] = dword(flag)
    above[12:16] = dword(format_word)
    above[16:20] = dword(arg_word)
    return {"calls": calls,
            "registers": registers,
            "esp": ESP_AFTER_RET,
            "above": bytes(above),
            "below": pattern(BELOW_SIZE, seed),
            "buffer": bytes(buffer),
            "guard": pattern(BLOCK, seed),
            "globals": dword(flag_global) + dword(TEXT_ONE) + dword(TEXT_TWO)}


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
    """One emulator with the formatter replaced."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.text = b""
        machine.hook(FORMAT, self.on_format, 0)

    def on_format(self, current):
        """The formatter stand-in: the three words, then the text this case
        names written into the buffer with its terminator."""
        self.calls.append(tuple(current.arg(index) for index in range(3)))
        target = current.arg(0)
        current.mu.mem_write(target, self.text + b"\0")
        return len(self.text)

    def run(self, case):
        """(the seed, the flag, the format word, the argument word, the global
        flag, the formatted text, the two strings)."""
        machine = self.machine
        mu = machine.mu
        (seed, _flag, _format, _arg, _global, text, one, two) = case
        mu.mem_write(BUFFER, pattern(BUFFER_SIZE, seed))
        mu.mem_write(GUARD, pattern(BLOCK, seed))
        mu.mem_write(TEXT_ONE, one + b"\0" + pattern(BLOCK - len(one) - 1, seed))
        mu.mem_write(TEXT_TWO, two + b"\0" + pattern(BLOCK - len(two) - 1, seed))
        mu.mem_write(GLOBAL_FLAG, dword(case[4]))
        mu.mem_write(GLOBAL_ONE, dword(TEXT_ONE))
        mu.mem_write(GLOBAL_TWO, dword(TEXT_TWO))
        mu.mem_write(BELOW_BASE, pattern(BELOW_SIZE, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        self.calls = []
        self.text = text
        machine.call(FUNC, BUFFER, case[1], case[2], case[3],
                     limit=CALL_LIMIT, regs=incoming_of(case))
        return {"calls": tuple(self.calls),
                "registers": dict(
                    (name, mu.reg_read(getattr(unicorn_const,
                                               "UC_X86_REG_" + name.upper())))
                    for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "below": bytes(mu.mem_read(BELOW_BASE, BELOW_SIZE)),
                "buffer": bytes(mu.mem_read(BUFFER, BUFFER_SIZE)),
                "guard": bytes(mu.mem_read(GUARD, BLOCK)),
                "globals": bytes(mu.mem_read(GLOBAL_FLAG, 12))}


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
                        f"flag={case[1]} global=0x{case[4]:x} "
                        f"string={'one' if chosen_of(case) else 'two'} "
                        f"{key}: {describe(key, got[key], want[key])}")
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