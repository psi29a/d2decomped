# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006be350 of game.exe 1.14d, the checked forward to QSNTInit, against a
model written from its disassembly.

Run: cd tools/emu && .venv/bin/python qsnt_init_checked.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006be350

`FUN_006be350` is 54 bytes. `Disasm 0x6be350 0x6be386` on 2026-12-10:

    006be350  PUSH EBP
    006be351  MOV EBP,ESP
    006be353  MOV ECX,dword ptr [EBP + 0x8]
    006be356  CMP dword ptr [ECX],0x0
    006be359  JZ 0x006be367
    006be35b  MOV EDX,dword ptr [EBP + 0xc]
    006be35e  CALL 0x006c3120
    006be363  POP EBP
    006be364  RET 0x8
    006be367  PUSH 0x129
    006be36c  CALL 0x00408090
    006be371  PUSH EAX
    006be372  PUSH 0x6cc837
    006be377  CALL 0x00408a60
    006be37c  ADD ESP,0xc
    006be37f  PUSH -0x1
    006be381  CALL 0x00681e09

Two stack words: `ECX` takes the first and its first word must not be 0, and
`EDX` takes the second. Both go to `qsnt_init` (`FUN_006c3120`, qserver.md "The NT path": its assert
string names QSNTInit's three failure steps, backlog 0xfa) and the entry
answers whatever that answers. A first word of 0 raises the internal error
(line 0x129, `FUN_00408090` then `FUN_00408a60`) and `FUN_00681e09(-1)` ends
the run.

`XrefsTo 0x6be350` on 2026-12-10 lists no reference, and a scan of `.rdata`,
`.data` and `.rsrc` for the dword `0x006be350` finds none either, so the entry
is reached by no call site and no table in this build. `qserver.md` records
`FUN_006c3360` running `qsnt_init` itself.

The oracle hooks `qsnt_init` and the three error path calls, and gives the
entry a first argument whose first word the case seeds. The observables of a
case: the seven registers, the ESP, the call the hook recorded and the answer,
the 0x20 bytes under and above the entry ESP, the 0x20 bytes of the first
argument and a 0x20-byte guard. `--mutation-check` plants one defect at a time
in the model: an answer it would get wrong (`answer_is_zero`,
`answer_is_the_first_argument`, `answer_is_minus_one`), a forwarded argument it
would get wrong (`edx_is_the_first_argument`, `edx_is_zero`, `edx_is_plus_one`,
`ecx_is_zero`, `init_call_missing`), a first word of 0 it would forward from
(`guard_skipped`), error path details it would get wrong (`site_is_wrong`,
`report_line_is_plus_one`, `report_name_is_wrong`, `address_call_missing`,
`report_call_missing`, `exit_code_is_zero`, `exit_esp_is_wrong`) and writes or
registers it would claim (`below_written`, `above_written`, `guard_written`,
`argument_window_rewritten`, `ebp_lost`, `ebx_lost`, `esi_lost`, `edi_lost`,
`esp_is_the_entry`, `esp_is_above_the_words`).

`d2d` has no counterpart of this forward (not compared): d2d has no QServer.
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

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006BE350
NAME = "qsnt_init_checked"
STOCK = ("558bec8b4d08833900740c8b550ce8bd4d00005dc20800"
         "6829010000e81f9dd4ff506837c86c00e8e4a6d4ff"
         "83c40c6affe8833afcff")
QSNT_INIT = 0x006C3120                 # FUN_006c3120, fastcall ECX and EDX
ADDRESS_CALL = 0x408090                # FUN_00408090, hands back its call site
REPORT = 0x408A60                      # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                  # FUN_00681e09, exit(-1)
SITE = 0x6BE371                        # the address FUN_00408090 hands back
LINE = 0x129                           # the line the entry reports
REPORT_RETURN = 0x6BE37C               # the address the report CALL left
INIT_RETURN = 0x6BE363                 # the address the qsnt_init CALL left
EXIT_RETURN = 0x6BE386                 # the address the exit CALL left
NAME_WORD = 0x6CC837                   # the file name word the entry pushes
ARG_SIZE = 0x20
WINDOW = 0x20
GUARD_SIZE = 0x20
GUARD = emu.HEAP + 0x40000             # a buffer the entry must not touch
MASK = 0xFFFFFFFF
CALL_LIMIT = 2000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12               # the return word plus two stack words
ESP_AFTER_RET = ENTRY_ESP + 12         # RET 0x8 pops the return and the words
SAVED_EBP = 0x1C                       # ENTRY_ESP - 0x4, the PUSH EBP
INIT_CALL_RETURN = 0x18                # ENTRY_ESP - 0x8, the CALL's return word
EXIT_WORD = 0x18                       # ENTRY_ESP - 0x8, the PUSH -0x1
EXIT_CALL_RETURN = 0x14                # ENTRY_ESP - 0xc, the exit CALL's word
TEXT_WORD = 0x10                       # ENTRY_ESP - 0x10, the file name
REPORT_RET_WORD = 0x0C                 # ENTRY_ESP - 0x14, the report CALL's word
FIRST_WORD = ENTRY_ESP + 4             # the first stack word
SECOND_WORD = ENTRY_ESP + 8            # the second stack word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}
ENTRY_REGISTERS = ("ebx", "esi", "edi", "ebp")   # what regs supplies

MUTATIONS = ("answer_is_zero", "answer_is_the_first_argument", "answer_is_minus_one",
             "edx_is_the_first_argument", "edx_is_zero", "edx_is_plus_one",
             "ecx_is_zero", "init_call_missing", "guard_skipped", "site_is_wrong",
             "report_line_is_plus_one", "report_name_is_wrong",
             "address_call_missing", "report_call_missing", "exit_code_is_zero",
             "exit_esp_is_wrong", "below_written", "above_written", "guard_written",
             "argument_window_rewritten", "ebp_lost", "ebx_lost", "esi_lost",
             "edi_lost", "esp_is_the_entry", "esp_is_above_the_words")


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees beyond ECX and EDX, which it loads itself."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(seed, first word, second word): a word set, a high word, a second word
    of 0 and a first word of 0."""
    return ((3, 0x00000001, 0x0000BB7B), (5, 0x7FFE0000, 0x00000000),
            (7, 0x12345678, 0xDEADBEEF), (11, 0x00000000, 0x0000BB7B),
            (13, 0x00000400, 0x00005304))


def random_case(rng):
    """A seed, the first argument's first word and a second word."""
    return (rng.getrandbits(16), rng.getrandbits(32), rng.getrandbits(32))


def model(case, mutation, rig):
    """What the entry should do, from the disassembly and the case inputs only."""
    (seed, head, second) = case
    first = rig.argument
    incoming = incoming_of(seed)
    forwarded = bool(head) or mutation == "guard_skipped"
    calls = ()
    exit_esp = 0
    answer = 0
    if forwarded:
        calls = (("init", (first, second)),)
        answer = rig.answer
        if mutation == "answer_is_zero":
            answer = 0
        elif mutation == "answer_is_the_first_argument":
            answer = first
        elif mutation == "answer_is_minus_one":
            answer = MASK
    else:
        calls = (("address", (SITE,)), ("report", (NAME_WORD, SITE, LINE)),
                 ("exit", (MASK,)))
        exit_esp = ENTRY_ESP - 0xC
        if mutation == "site_is_wrong":
            calls = (("address", (SITE + 1,)), ("report", (NAME_WORD, SITE + 1, LINE)),
                     ("exit", (MASK,)))
        elif mutation == "report_line_is_plus_one":
            calls = (("address", (SITE,)), ("report", (NAME_WORD, SITE, LINE + 1)),
                     ("exit", (MASK,)))
        elif mutation == "report_name_is_wrong":
            calls = (("address", (SITE,)), ("report", (NAME_WORD + 4, SITE, LINE)),
                     ("exit", (MASK,)))
        elif mutation == "address_call_missing":
            calls = (("report", (NAME_WORD, SITE, LINE)), ("exit", (MASK,)))
        elif mutation == "report_call_missing":
            calls = (("address", (SITE,)), ("exit", (MASK,)))
        elif mutation == "exit_code_is_zero":
            calls = (("address", (SITE,)), ("report", (NAME_WORD, SITE, LINE)),
                     ("exit", (0,)))

    registers = dict(incoming)
    registers["eax"] = answer
    registers["ecx"] = first           # the MOV ECX,[EBP+0x8] before the compare
    if forwarded:
        registers["edx"] = second      # the MOV EDX,[EBP+0xc] before the CALL
        if mutation == "edx_is_the_first_argument":
            registers["edx"] = first
        elif mutation == "edx_is_zero":
            registers["edx"] = 0
        elif mutation == "edx_is_plus_one":
            registers["edx"] = second + 1
        elif mutation == "ecx_is_zero":
            registers["ecx"] = 0
    if mutation == "ebp_lost":
        registers["ebp"] = 0
    elif mutation == "ebx_lost":
        registers["ebx"] = 0
    elif mutation == "esi_lost":
        registers["esi"] = 0
    elif mutation == "edi_lost":
        registers["edi"] = 0
    if not forwarded:
        registers["ebp"] = ENTRY_ESP - 4   # the frame, which no POP EBP restores

    argument = bytearray(pattern(ARG_SIZE, seed))
    argument[0:4] = dword(head)
    if mutation == "argument_window_rewritten":
        argument = bytearray(pattern(ARG_SIZE, seed ^ 0x5A5A))

    below = bytearray(pattern(WINDOW, seed))
    below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if forwarded:
        below[INIT_CALL_RETURN:INIT_CALL_RETURN + 4] = dword(INIT_RETURN)
        if mutation == "init_call_missing":
            below[INIT_CALL_RETURN:INIT_CALL_RETURN + 4] = pattern(4, seed)
    else:
        below[EXIT_WORD:EXIT_WORD + 4] = dword(MASK)
        below[EXIT_CALL_RETURN:EXIT_CALL_RETURN + 4] = dword(EXIT_RETURN)
        below[TEXT_WORD:TEXT_WORD + 4] = dword(NAME_WORD)
        below[REPORT_RET_WORD:REPORT_RET_WORD + 4] = dword(REPORT_RETURN)
    if mutation == "below_written":
        below = bytearray(dword(0) + bytes(below)[4:])

    above = (dword(emu.RET_MAGIC) + dword(first) + dword(second)
             + pattern(WINDOW, seed)[12:])
    if mutation == "above_written":
        above = dword(0) + above[4:]
    guard = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        guard = bytes(GUARD_SIZE)

    if forwarded:
        esp = ESP_AFTER_RET
        if mutation == "esp_is_the_entry":
            esp = ENTRY_ESP
        elif mutation == "esp_is_above_the_words":
            esp = ENTRY_ESP + 4
    else:
        esp = exit_esp
        if mutation == "exit_esp_is_wrong":
            esp = ENTRY_ESP - 4
    return {"ends": "return" if forwarded else "exit", "calls": calls,
            "exit_esp": exit_esp, "registers": registers, "esp": esp,
            "argument": bytes(argument), "below": bytes(below), "above": above,
            "guard": guard}


OBSERVABLES = ("ends", "calls", "exit_esp", "registers", "esp", "argument",
               "below", "above", "guard")
BYTES = ("argument", "below", "above", "guard")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in BYTES:
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator running the entry with qsnt_init and the three error path
    calls hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        want = bytes.fromhex(STOCK)
        if bytes(machine.read(FUNC, len(want))) != want:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.exit_esp = 0
        self.answer = 0
        machine.hook(QSNT_INIT, self.on_init, 0)
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)
        self.argument = machine.alloc(ARG_SIZE)

    def on_init(self, current):
        """FUN_006c3120: the two words ECX and EDX, and a value of its own."""
        mu = current.mu
        self.calls.append(("init", (mu.reg_read(UC_X86_REG_ECX),
                                    mu.reg_read(UC_X86_REG_EDX))))
        return self.answer

    def on_address(self, current):
        """FUN_00408090: four bytes that hand back the address their CALL left."""
        site = current.r32(current.mu.reg_read(UC_X86_REG_ESP))
        self.calls.append(("address", (site,)))
        return site

    def on_report(self, current):
        """FUN_00408a60: the file name, the call site and the line, and 0."""
        self.calls.append(("report", tuple(current.arg(index) for index in range(3))))
        return 0

    def on_exit(self, current):
        """FUN_00681e09: the fatal exit, which the real code does not pass."""
        self.exit_esp = current.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("exit", (current.arg(0),)))
        raise Fatal(current.arg(0))

    def run(self, case):
        """(seed, first word, second word)."""
        (seed, head, second) = case
        first = self.argument
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.calls = []
        self.exit_esp = 0
        self.answer = 0x2F000000 + (seed & 0xFFFF)
        mu.mem_write(first, pattern(ARG_SIZE, seed))
        machine.w32(first, head)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, dword(emu.RET_MAGIC) + dword(first) + dword(second)
                     + pattern(WINDOW, seed)[12:])
        ends = "return"
        try:
            machine.call(FUNC, first, second, limit=CALL_LIMIT,
                         edx=incoming["edx"],
                         regs=dict((name, incoming[name]) for name in ENTRY_REGISTERS))
        except Fatal:
            ends = "exit"
        return {"ends": ends, "calls": tuple(self.calls),
                "exit_esp": self.exit_esp,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": (self.exit_esp if ends == "exit"
                        else mu.reg_read(UC_X86_REG_ESP)),
                "argument": bytes(mu.mem_read(first, ARG_SIZE)),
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
        want = model(case, mutation, rig)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:02x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["ends"] == "return" and got["eip"] != emu.RET_MAGIC:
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
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())