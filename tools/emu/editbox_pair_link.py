# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x4fddd0 edit box pair link of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python editbox_pair_link.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004fddd0

`FUN_004fddd0` (83 bytes, 0x4fddd0..0x4fde23) is a fastcall on two records, no
stack word and a bare `RET`. It checks that both records carry the control tag 1
and then points each one's previous-box slot at the other.

    004fddd0  TEST ECX,ECX
    004fddd2  JNZ 0x004fddf3
    004fddd4  PUSH 0x48a                       ; line 1162
    004fddd9  CALL 0x00408090                  ; hands back its call site
    004fddde  PUSH EAX
    004fdddf  PUSH 0x6cc837                    ; the empty file name
    004fdde4  CALL 0x00408a60                  ; the diagnostic
    004fdde9  ADD ESP,0xc
    004fddec  PUSH -0x1
    004fddee  CALL 0x00681e09                  ; the fatal exit
    004fddf3  CMP dword ptr [ECX],0x1
    004fddf6  JZ 0x004fddff
    004fddf8  PUSH 0x48c                       ; line 1164
    004fddfd  JMP 0x004fddd9
    004fddff  TEST EDX,EDX
    004fde01  JNZ 0x004fde0a
    004fde03  PUSH 0x48e                       ; line 1166
    004fde08  JMP 0x004fddd9
    004fde0a  CMP dword ptr [EDX],0x1
    004fde0d  JZ 0x004fde16
    004fde0f  PUSH 0x490                       ; line 1168
    004fde14  JMP 0x004fddd9
    004fde16  MOV dword ptr [ECX + 0x278],EDX
    004fde1c  MOV dword ptr [EDX + 0x27c],ECX
    004fde22  RET

The four `PUSH`es share the one `CALL 0x408090` at `0x4fddd9`, so the site the
diagnostic is handed is `0x4fddde` on each of the four lines and only the line
word differs. runtime-support.md "The internal-error path" describes the
sequence; the oracle hooks the three callees and the exit hook raises, since the
real code does not pass it. The tag 1 at `+0` is the control kind the
`editbox_*` rows of names.tsv carry, and d2win-messages.md reads `+0x27c` as the
next enabled box and `+0x278` as the previous one, so this pairs the box in `EDX`
as the previous of the box in `ECX`. `FUN_00436d50` at `0x436e6c` and `0x436e7d`
calls it twice with `ECX` and `EDX` swapped, which leaves the two boxes each
holding the other as both its next and its previous. `XrefsTo 0x4fddd0` on
2026-12-10 lists 22 call sites in `FUN_00436d50`, `FUN_00432100`,
`FUN_00435330`, `FUN_00445a80`, `FUN_00445ff0` and one address with no function.
`DumpBytes 0x4fddd0 0x4fde30 83` on 2026-12-10. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught. Checks
game.exe only.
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

FUNC = 0x4FDDD0
NAME = "editbox_pair_link"
ADDRESS_CALL = 0x408090                   # FUN_00408090, hands back its call site
REPORT = 0x408A60                         # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                     # FUN_00681e09, exit(-1)
FILE_NAME = 0x6CC837                      # DAT_006cc837, the empty file name
SITE = 0x4FDDDE                           # the address the CALL at 0x4fddd9 left
REPORT_RETURN = 0x4FDDE9                  # the address the report CALL left
EXIT_RETURN = 0x4FDDF3                    # the address the exit CALL left
LINES = (0x48A, 0x48C, 0x48E, 0x490)      # lines 1162, 1164, 1166, 1168
TAG = 1                                   # the control kind both records carry
PREVIOUS = 0x278                          # the previous box inside a record
NEXT = 0x27C                              # the next box inside a record
RECORD_SIZE = 0x284
RECORD_STRIDE = 0x300
FIRST = emu.HEAP + 0x100000
SECOND = FIRST + RECORD_STRIDE
GUARD = emu.HEAP + 0x40000                # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("85c9"              # TEST ECX,ECX
                      "751f"              # JNZ 0x4fddf3
                      "688a040000"        # PUSH 0x48a
                      "e8b2a2f0ff"        # CALL 0x408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e877acf0ff"        # CALL 0x408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -0x1
                      "e816401800"        # CALL 0x681e09
                      "833901"            # CMP dword ptr [ECX],0x1
                      "7407"              # JZ 0x4fddff
                      "688c040000"        # PUSH 0x48c
                      "ebda"              # JMP 0x4fddd9
                      "85d2"              # TEST EDX,EDX
                      "7507"              # JNZ 0x4fde0a
                      "688e040000"        # PUSH 0x48e
                      "ebcf"              # JMP 0x4fddd9
                      "833a01"            # CMP dword ptr [EDX],0x1
                      "7407"              # JZ 0x4fde16
                      "6890040000"        # PUSH 0x490
                      "ebc3"              # JMP 0x4fddd9
                      "899178020000"      # MOV dword ptr [ECX+0x278],EDX
                      "898a7c020000"      # MOV dword ptr [EDX+0x27c],ECX
                      "c3")               # RET
assert len(STOCK) == 0x4FDE23 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                   # the return word only
ESP_AFTER_RET = ENTRY_ESP + 4             # the bare RET pops the return word
EXIT_ESP = ENTRY_ESP - 8                  # four words pushed, the exit has not popped
REPORT_RET = 0x10                         # ENTRY_ESP - 0x10, the report CALL's word
TEXT_WORD = 0x14                          # ENTRY_ESP - 0xc, the file name
EXIT_RET = 0x18                           # ENTRY_ESP - 0x8, the exit CALL's word
EXIT_WORD = 0x1C                          # ENTRY_ESP - 0x4, the PUSH -0x1
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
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


def tag_ok(tag, mutation):
    """Whether the entry's `CMP dword ptr [record],0x1` lets a tag through."""
    if tag is None:
        return False
    if mutation == "tag_test_is_a_presence_test":
        return tag != 0
    return tag == TAG


def line_of(index, mutation):
    """The line word the entry pushes for the (index)-th failed test."""
    names = ("first_line_is_plus_one", "second_line_is_plus_one",
             "third_line_is_plus_one", "fourth_line_is_plus_one")
    return LINES[index] + 1 if mutation == names[index] else LINES[index]


def fault_of(case, mutation):
    """(the line, `ECX`, `EDX`) of the first test the entry fails, or None when
    both records pass."""
    (first, second, seed) = case
    edx_in = SECOND if second is not None else 0
    if first is None:
        ecx = FIRST if mutation == "null_answer_is_the_record" else 0
        return line_of(0, mutation), ecx, edx_in
    first_tag = tag_ok(first, mutation)
    second_tag = tag_ok(second, mutation)
    if mutation == "tag_tests_read_the_other_record":
        first_tag, second_tag = second_tag, first_tag
    if not first_tag and mutation != "first_tag_test_is_missing":
        return line_of(1, mutation), FIRST, edx_in
    if second is None:
        return line_of(2, mutation), FIRST, 0
    if not second_tag and mutation != "second_tag_test_is_missing":
        return line_of(3, mutation), FIRST, SECOND
    return None


def model(case, mutation=None):
    """What the entry should leave: the seven registers, `ESP`, the calls it
    makes, the two records, the guard and the two stack windows."""
    (first, second, seed) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    fault = fault_of(case, mutation)
    calls = []
    if fault is None:
        if mutation != "ecx_clobbered":
            registers["ecx"] = FIRST
        if mutation != "edx_clobbered":
            registers["edx"] = SECOND
    else:
        line, ecx, edx = fault
        registers["eax"] = 0            # the diagnostic answers 0, then the exit
        registers["ecx"] = ecx
        registers["edx"] = edx
        if mutation != "address_call_missing":
            calls.append(("address", (SITE + 1
                                      if mutation == "site_is_not_the_call_site"
                                      else SITE,)))
        if mutation != "report_call_missing":
            calls.append(("report", (0 if mutation == "text_word_is_not_the_file_name"
                                     else FILE_NAME, SITE, line)))
        if mutation != "exit_call_missing":
            calls.append(("exit", (0 if mutation == "exit_word_is_not_minus_one"
                                   else MASK,)))
    for name in REGISTERS:
        if mutation == f"{name}_clobbered":
            registers[name] = 0
    esp = EXIT_ESP if fault is not None else ESP_AFTER_RET
    if fault is None and mutation == "ret_is_not_bare":
        esp = ENTRY_ESP + 8
    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = (dword(0) if mutation == "return_word_written"
                  else dword(emu.RET_MAGIC))
    if mutation == "above_word_written":
        above[4:8] = dword(0)
    guard = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]
    return {"calls": tuple(calls), "registers": registers, "esp": esp,
            "first": record_of(case, 0, mutation),
            "second": record_of(case, 1, mutation), "guard": bytes(guard),
            "below": below_of(case, mutation), "above": bytes(above)}


def record_of(case, index, mutation=None):
    """One record as it stands after the run: the tag at `+0`, the two preset
    slots and, when both records pass, the neighbour the entry writes."""
    (first, second, seed) = case
    tag = first if index == 0 else second
    blob = bytearray(pattern(RECORD_SIZE, seed + index))
    if tag is not None:
        blob[0:4] = dword(tag)
    if fault_of(case, mutation) is None:
        swapped = mutation == "fields_are_swapped"
        if index == 0 and not swapped and mutation != "first_store_is_missing":
            offset = 0x274 if mutation == "prev_offset_is_wrong" else PREVIOUS
            blob[offset:offset + 4] = dword(
                FIRST if mutation == "first_takes_itself" else SECOND)
        if index == 1 and not swapped and mutation != "second_store_is_missing":
            offset = 0x280 if mutation == "next_offset_is_wrong" else NEXT
            blob[offset:offset + 4] = dword(
                SECOND if mutation == "second_takes_itself" else FIRST)
        if swapped:
            if index == 0:
                blob[NEXT:NEXT + 4] = dword(SECOND)
            else:
                blob[PREVIOUS:PREVIOUS + 4] = dword(FIRST)
    if mutation == "records_written":
        blob = bytearray(b"\x00" * 4) + blob[4:]
    return bytes(blob)


def below_of(case, mutation):
    """The 0x20 bytes below the entry ESP: on the error path the words the four
    calls leave, on the success path nothing at all."""
    (first, second, seed) = case
    below = bytearray(pattern(STACK_WINDOW, seed))
    fault = fault_of(case, mutation)
    if fault is not None:
        if mutation != "text_word_missing":
            below[TEXT_WORD:TEXT_WORD + 4] = dword(
                0 if mutation == "text_word_is_not_the_file_name" else FILE_NAME)
        if mutation != "report_return_missing":
            below[REPORT_RET:REPORT_RET + 4] = dword(REPORT_RETURN)
        if mutation != "exit_word_missing":
            below[EXIT_WORD:EXIT_WORD + 4] = dword(
                0 if mutation == "exit_word_is_not_minus_one" else MASK)
        if mutation != "exit_return_missing":
            below[EXIT_RET:EXIT_RET + 4] = dword(EXIT_RETURN)
    return bytes(below)


MUTATIONS = ("first_line_is_plus_one", "second_line_is_plus_one",
             "third_line_is_plus_one", "fourth_line_is_plus_one",
             "first_tag_test_is_missing", "second_tag_test_is_missing",
             "tag_test_is_a_presence_test", "tag_tests_read_the_other_record",
             "null_answer_is_the_record", "fields_are_swapped",
             "prev_offset_is_wrong", "next_offset_is_wrong",
             "first_store_is_missing", "second_store_is_missing",
             "first_takes_itself", "second_takes_itself", "eax_clobbered",
             "ebx_clobbered", "ecx_clobbered", "edx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebp_clobbered",
             "ret_is_not_bare", "above_word_written", "return_word_written",
             "records_written", "guard_written", "site_is_not_the_call_site",
             "address_call_missing", "report_call_missing",
             "exit_call_missing", "exit_word_is_not_minus_one",
             "text_word_is_not_the_file_name", "text_word_missing",
             "exit_word_missing", "report_return_missing",
             "exit_return_missing")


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
    """One emulator running the entry with the three error-path callees hooked
    and the two records and the guard the case seeds."""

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

    def run(self, case):
        """(the first tag or None, the second tag or None, the seed)."""
        machine = self.machine
        mu = machine.mu
        (first, second, seed) = case
        incoming = incoming_of(seed)
        self.calls = []
        self.exit_esp = 0
        mu.mem_write(FIRST, pattern(RECORD_SIZE, seed))
        mu.mem_write(SECOND, pattern(RECORD_SIZE, seed + 1))
        if first is not None:
            machine.w32(FIRST, first)
        if second is not None:
            machine.w32(SECOND, second)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        ended = "return"
        try:
            machine.call(FUNC, limit=CALL_LIMIT,
                         ecx=FIRST if first is not None else 0,
                         edx=SECOND if second is not None else 0,
                         regs=dict((name, incoming[name])
                                   for name in ENTRY_REGISTERS))
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": (self.exit_esp if ended == "exit" else
                        mu.reg_read(UC_X86_REG_ESP)),
                "first": bytes(mu.mem_read(FIRST, RECORD_SIZE)),
                "second": bytes(mu.mem_read(SECOND, RECORD_SIZE)),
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
                return (f"case {number} FUN_{FUNC:08x} first={case[0]} "
                        f"second={case[1]} {key}: {describe(key, got[key], want[key])}")
        if not want["calls"] and got["ended"] != "exit":
            eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
            if eip != emu.RET_MAGIC:
                return (f"case {number} FUN_{FUNC:08x} did not return: "
                        f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Five shapes: both tags 1, a null first, a null second, a first tag of 2
    and a second tag of 0."""
    return [(1, 1, 3), (None, 1, 5), (1, None, 7), (2, 1, 11), (1, 0, 13)]


def random_case(rng):
    """The two tags, each either None or a word, and the seed."""
    def pick():
        return rng.choice((None, 0, 1, 1, 1, 2, 3, MASK))
    return (pick(), pick(), rng.getrandbits(24))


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
    fixed = len(fixed_cases())
    print(f"ok: {max(options.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)")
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