# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x6c81e0 GDI geometry get of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python gdi_geometry_get.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006c81e0

`FUN_006c81e0` (93 bytes, 0x6c81e0..0x6c823c) is fastcall on three destination
addresses with one stack word and ends on `RET 0x4`.

    006c81e0  PUSH EBP
    006c81e1  MOV EBP,ESP
    006c81e3  TEST ECX,ECX
    006c81e5  JNZ 0x006c8206
    006c81e7  PUSH 0x230
    006c81ec  CALL 0x00408090                ; the caller address
    006c81f1  PUSH EAX
    006c81f2  PUSH 0x6cc837
    006c81f7  CALL 0x00408a60                ; the diagnostic, three words
    006c81fc  ADD ESP,0xc
    006c81ff  PUSH -0x1
    006c8201  CALL 0x00681e09                ; exit(-1)
    006c8206  TEST EDX,EDX
    006c8208  JNZ 0x006c8211
    006c820a  PUSH 0x231
    006c820f  JMP 0x006c81ec
    006c8211  MOV EAX,dword ptr [EBP + 0x8]
    006c8214  TEST EAX,EAX
    006c8216  JNZ 0x006c821f
    006c8218  PUSH 0x232
    006c821d  JMP 0x006c81ec
    006c821f  PUSH ESI
    006c8220  MOV ESI,dword ptr [0x007c9154] ; the draw buffer
    006c8226  MOV dword ptr [ECX],ESI
    006c8228  MOV ECX,dword ptr [0x007c913c] ; its height
    006c822e  MOV dword ptr [EDX],ECX
    006c8230  MOV EDX,dword ptr [0x007c9138] ; its stride and width
    006c8236  MOV dword ptr [EAX],EDX
    006c8238  POP ESI
    006c8239  POP EBP
    006c823a  RET 0x4

The three words are the ones gdi-driver.md:154 and point-rect-draw.md:104 give
for the GDI draw buffer: `DAT_007c9154` the buffer, `DAT_007c913c` its height
and `DAT_007c9138` its stride and width. Each of the three destinations has its
own null guard, at line `0x230`, `0x231` and `0x232`; the second and third push
their line and `JMP` back to the caller-address call, so the call site the first
hook answers is `0x6c81f1` on every arm and the line is the only word that
moves. `ADD ESP,0xc` after the diagnostic takes the word, the call site and the
line, which is why the diagnostic hook reads three stack words. `XrefsTo
0x6c81e0` on 2026-12-10 lists no reference.

The emu stub writes `EAX` and leaves the other registers alone, so at the
return `EAX` keeps the third destination, `EDX` the width and `ECX` the height, `ESI` comes back
from its `POP` as it went in and `ESP` is the entry ESP + 8 over the `RET 0x4`.
The observables are the ordered calls, the seven registers, `ESP`, how the run
ended, the three destination dwords and the 0x18 bytes below the entry `ESP`.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x6C81E0
NAME = "gdi_geometry_get"
ASSERT_CALLER = 0x408090                    # the call site of the line word
DIAGNOSTIC = 0x408A60                       # three words, the caller cleans
EXIT = 0x681E09                             # exit(-1)
BUFFER_WORD = 0x7C9154                      # the draw buffer
HEIGHT_WORD = 0x7C913C                      # its height
WIDTH_WORD = 0x7C9138                       # its stride and width
WORD = 0x6CC837                             # the diagnostic's word
FIRST_LINE = 0x230                          # the ECX guard
SECOND_LINE = 0x231                         # the EDX guard
THIRD_LINE = 0x232                          # the stack word guard
CALL_SITE = 0x6C81F1                        # what the caller-address hook answers
DEST = (emu.HEAP + 0x10000, emu.HEAP + 0x10800, emu.HEAP + 0x11000)
STACK_WINDOW = 0x18
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                     # the return word and the one stack word
FRAME_EBP = ENTRY_ESP - 4                   # PUSH EBP; MOV EBP,ESP
ESP_AFTER_RET = ENTRY_ESP + 8               # the RET 0x4 over the return word
EXIT_ESP = ENTRY_ESP - 0xC                  # the exit CALL pushed its return word
BUFFER_INDEX = 0x00                         # ENTRY_ESP - 0x18, in the window
DIAG_RETURN_WORD = 0x04                     # ENTRY_ESP - 0x14, in the window
DIAG_WORD_SLOT = 0x08                       # ENTRY_ESP - 0x10, in the window
EXIT_WORD = 0x10                            # ENTRY_ESP - 0x8, the PUSH -0x1
EXIT_RETURN_WORD = 0x0C                     # ENTRY_ESP - 0xc, in the window
SAVED_ESI = 0x10                            # ENTRY_ESP - 0x8, in the window
SAVED_EBP = 0x14                            # ENTRY_ESP - 0x4, in the window
DIAG_RETURN = 0x6C81FC                      # the address the diagnostic CALL left
EXIT_RETURN = 0x6C8206                      # the address the exit CALL left
CALL_LIMIT = 40000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"              # PUSH EBP, MOV EBP,ESP
                      "85c9"                # TEST ECX,ECX
                      "751f"                # JNZ 0x6c8206
                      "6830020000"          # PUSH 0x230
                      "e89ffed3ff"          # CALL 0x408090
                      "50"                  # PUSH EAX
                      "6837c86c00"          # PUSH 0x6cc837
                      "e86408d4ff"          # CALL 0x408a60
                      "83c40c"              # ADD ESP,0xc
                      "6aff"                # PUSH -0x1
                      "e8039cfbff"          # CALL 0x681e09
                      "85d2"                # TEST EDX,EDX
                      "7507"                # JNZ 0x6c8211
                      "6831020000"          # PUSH 0x231
                      "ebdb"                # JMP 0x6c81ec
                      "8b4508"              # MOV EAX,[EBP+0x8]
                      "85c0"                # TEST EAX,EAX
                      "7507"                # JNZ 0x6c821f
                      "6832020000"          # PUSH 0x232
                      "ebcd"                # JMP 0x6c81ec
                      "56"                  # PUSH ESI
                      "8b3554917c00"        # MOV ESI,[0x7c9154]
                      "8931"                # MOV [ECX],ESI
                      "8b0d3c917c00"        # MOV ECX,[0x7c913c]
                      "890a"                # MOV [EDX],ECX
                      "8b1538917c00"        # MOV EDX,[0x7c9138]
                      "8910"                # MOV [EAX],EDX
                      "5e"                  # POP ESI
                      "5d"                  # POP EBP
                      "c20400")             # RET 0x4
assert len(STOCK) == 0x6C823D - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF


class Fatal(Exception):
    """The exit(-1) an absent destination ends on."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def geometry_of(case):
    """The three words the run reads out of .data, one per destination."""
    seed = case[0]
    return (0x3C000000 + (seed & 0xFFFFF),      # the buffer
            0x1E000000 + (seed & 0xFFF),        # the height
            0x2D000000 + (seed & 0xFFF))        # the stride and width


def incoming_of(case):
    """The registers the entry sees: the three destinations in ECX, EDX and the
    stack word."""
    seed = case[0]
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": DEST[0] if case[1] else 0, "edx": DEST[1] if case[2] else 0,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x2A2A0000 + low}


def stack_word_of(case):
    """The one stack argument: the third destination."""
    return DEST[2] if case[3] else 0


def answers_of(case):
    """What the caller-address hook and the diagnostic hand back."""
    (seed, _, _, _) = case
    return {"caller": CALL_SITE, "diagnostic": 0}


def route_of(case, mutation):
    """Which guard the run stops on, or `walk` when the three are present."""
    (_, first, second, third) = case
    if mutation == "first_guard_missing":
        return "walk" if not first else route_of(case, None)
    if mutation == "second_guard_missing":
        return "walk" if first and not second else route_of(case, None)
    if mutation == "third_guard_missing":
        return "walk" if first and second and not third else route_of(case, None)
    if not first:
        return FIRST_LINE
    if not second:
        return SECOND_LINE
    if not third:
        return THIRD_LINE
    return "walk"


def initial_geometry(case):
    """What the rig writes into the three .data words."""
    return geometry_of(case)


def below_of(case, mutation):
    """The 0x18 bytes below the entry ESP: the saved registers on the walk and
    the words each CALL left on the error arm."""
    (seed, _, _, _) = case
    incoming = incoming_of(case)
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "ebp_saved_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])   # PUSH EBP
    if route_of(case, mutation) != "walk":
        if mutation != "exit_word_missing":
            below[EXIT_WORD:EXIT_WORD + 4] = dword(0xFFFFFFFF)
        if mutation != "exit_return_missing":
            below[EXIT_RETURN_WORD:EXIT_RETURN_WORD + 4] = dword(EXIT_RETURN)
        if mutation != "diagnostic_word_missing":
            below[DIAG_WORD_SLOT:DIAG_WORD_SLOT + 4] = dword(WORD)
        if mutation != "diagnostic_return_missing":
            below[DIAG_RETURN_WORD:DIAG_RETURN_WORD + 4] = dword(DIAG_RETURN)
        return bytes(below)
    if mutation != "esi_saved_missing":
        below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    return bytes(below)


def dests_of(case, mutation):
    """The three dwords the destinations end up holding."""
    (_, _, _, _) = case
    buffer, height, width = geometry_of(case)
    if route_of(case, mutation) != "walk":
        return b"".join(pattern(4, case[0] + index) for index in range(3))
    if mutation == "dest_zero_takes_the_width":
        buffer = width
    if mutation == "dest_zero_takes_the_height":
        buffer = height
    if mutation == "dest_one_takes_the_width":
        height = width
    if mutation == "dest_one_takes_the_buffer":
        height = buffer
    if mutation == "dest_two_takes_the_height":
        width = height
    if mutation == "dest_two_takes_the_buffer":
        width = buffer
    return dword(buffer) + dword(height) + dword(width)


def model(case, mutation=None):
    """What the entry should leave."""
    (_, _, _, _) = case
    incoming = incoming_of(case)
    answers = answers_of(case)
    registers = dict(incoming)
    route = route_of(case, mutation)
    calls = []
    if route != "walk":
        if mutation != "caller_call_missing":
            calls.append(("caller", (route,)))
        site = CALL_SITE
        if mutation == "call_site_is_not_the_return_address":
            site = CALL_SITE + 1
        if mutation != "diagnostic_call_missing":
            words = (WORD, site, route)
            if mutation == "word_is_not_the_word":
                words = (WORD + 1, site, route)
            if mutation == "site_is_not_the_call_site":
                words = (WORD, site + 1, route)
            if mutation == "line_is_not_the_line":
                words = (WORD, site, route + 1)
            calls.append(("diagnostic", words))
        registers["eax"] = answers["diagnostic"]   # the diagnostic stub's answer
        registers["ebp"] = FRAME_EBP               # PUSH EBP; MOV EBP,ESP, no POP
        value = 0xFFFFFFFF
        if mutation == "exit_value_is_not_minus_one":
            value = 0
        esp = EXIT_ESP
        if mutation == "exit_esp_is_not_below_the_frame":
            esp = ENTRY_ESP - 0x8
        return {"calls": tuple(calls), "ended": "exit", "exit_value": value,
                "exit_esp": esp, "registers": registers, "esp": esp,
                "dests": dests_of(case, mutation),
                "below": below_of(case, mutation)}
    buffer, height, width = geometry_of(case)
    registers["eax"] = stack_word_of(case)     # MOV EAX,[EBP+0x8], the third destination
    registers["edx"] = width                   # MOV EDX,[0x7c9138]
    registers["ecx"] = height                  # MOV ECX,[0x7c913c]
    if mutation == "eax_is_not_the_third_destination":
        registers["eax"] = width
    if mutation == "edx_is_not_the_width":
        registers["edx"] = buffer
    if mutation == "ecx_is_not_the_height":
        registers["ecx"] = buffer
    if mutation == "esi_clobbered":
        registers["esi"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "ebp_clobbered":
        registers["ebp"] = 0
    esp = ENTRY_ESP + 8 if mutation != "esp_is_not_after_ret" else ENTRY_ESP
    return {"calls": tuple(calls), "ended": "return", "exit_value": None,
            "exit_esp": None, "registers": registers, "esp": esp,
            "dests": dests_of(case, mutation), "below": below_of(case, mutation)}


MUTATIONS = ("first_guard_missing", "second_guard_missing",
             "third_guard_missing", "caller_call_missing",
             "diagnostic_call_missing", "call_site_is_not_the_return_address",
             "word_is_not_the_word", "site_is_not_the_call_site",
             "line_is_not_the_line", "exit_value_is_not_minus_one",
             "exit_esp_is_not_below_the_frame", "dest_zero_takes_the_width",
             "dest_zero_takes_the_height", "dest_one_takes_the_width",
             "dest_one_takes_the_buffer", "dest_two_takes_the_height",
             "dest_two_takes_the_buffer", "eax_is_not_the_third_destination",
             "edx_is_not_the_width", "ecx_is_not_the_height",
             "esi_clobbered", "edi_clobbered", "ebx_clobbered",
             "ebp_clobbered", "esp_is_not_after_ret", "esi_saved_missing",
             "ebp_saved_missing", "exit_word_missing", "exit_return_missing",
             "diagnostic_word_missing", "diagnostic_return_missing")


def fixed_cases():
    """Four shapes: the three present, one absent destination at a time in each
    of the three guards, and an absent first destination."""
    return [(11, True, True, True),
            (12, False, True, True),
            (13, True, False, True),
            (14, True, True, False)]


def random_case(rng):
    """The seed and the three destination flags."""
    return (rng.getrandbits(24), rng.choice((True, True, False)),
            rng.choice((True, True, False)), rng.choice((True, True, False)))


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
    """One emulator with the error trio hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.answers = {}
        self.case = None
        machine.hook(ASSERT_CALLER, self.on_caller, 0)
        machine.hook(DIAGNOSTIC, self.on_diagnostic, 0)
        machine.hook(EXIT, self.on_exit, 0)

    def on_caller(self, current):
        """The caller-address hook: the line word, answered with the call
        site."""
        self.calls.append(("caller", (current.arg(0),)))
        return self.answers["caller"]

    def on_diagnostic(self, current):
        """The diagnostic: the word, the call site and the line."""
        self.calls.append(("diagnostic", (current.arg(0), current.arg(1),
                                          current.arg(2))))
        return self.answers["diagnostic"]

    def on_exit(self, current):
        """exit(-1): the run ends here."""
        raise Fatal()

    def run(self, case):
        """(the seed, the three destination flags)."""
        machine = self.machine
        mu = machine.mu
        self.calls = []
        self.answers = answers_of(case)
        self.case = case
        (buffer, height, width) = initial_geometry(case)
        mu.mem_write(BUFFER_WORD, dword(buffer))
        mu.mem_write(HEIGHT_WORD, dword(height))
        mu.mem_write(WIDTH_WORD, dword(width))
        for index, address in enumerate(DEST):
            mu.mem_write(address, pattern(4, case[0] + index))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, case[0]))
        incoming = incoming_of(case)
        try:
            machine.call(FUNC, stack_word_of(case), limit=CALL_LIMIT,
                         ecx=incoming["ecx"], edx=incoming["edx"],
                         regs=dict((name, incoming[name]) for name in REGISTERS))
            ended = "return"
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "exit_value": 0xFFFFFFFF if ended == "exit" else None,
                "exit_esp": mu.reg_read(UC_X86_REG_ESP) if ended == "exit" else None,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "dests": b"".join(bytes(mu.mem_read(address, 4))
                                  for address in DEST),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW))}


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
                return (f"case {number} FUN_{FUNC:08x} first=0x{case[1]:x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if want["ended"] == "return" and eip != emu.RET_MAGIC:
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
    raise SystemExit(main())