# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x4fd070 kind-2 pair store of game.exe 1.14d, against a model transcribed
from its disassembly.

Run: cd tools/emu && .venv/bin/python image_set_4_and_48.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004fd070

`FUN_004fd070` (60 bytes, 0x4fd070..0x4fd0ab) takes three stack words and leaves
with `RET 0xc`: the control in the first, and the two values in the second and
third. Its first word is the control kind, and the neighbour `FUN_004fd0b0`,
`image_set_frame`, is the same shape for the same kind — names.tsv lists it as
"Kind 2: +0xc, +0x10 = the two values; 1" — so a kind of `2` is the image kind.
A control whose first word is not `2` raises the internal error: `FUN_00408090`,
the four byte `MOV EAX,[ESP]; RET` that hands back its caller's return address,
is called with `0x5f`, an argument its body does not read; the address it
returns, `0x4fd082`, is then passed with `&DAT_006cc837` and `0x5f` to
`FUN_00408a60`, and `FUN_00681e09` ends the run with `-1`
(runtime-support.md "The internal-error path").

    004fd070  PUSH EBP
    004fd071  MOV EBP,ESP
    004fd073  MOV EAX,[EBP + 0x8]         ; the control
    004fd076  CMP dword ptr [EAX],0x2     ; the kind
    004fd079  JZ 0x004fd097
    004fd07b  PUSH 0x5f                   ; the line, for the reader of the asm
    004fd07d  CALL 0x00408090             ; the caller's return address
    004fd082  PUSH EAX
    004fd083  PUSH 0x6cc837               ; &DAT_006cc837
    004fd088  CALL 0x00408a60             ; the internal-error report
    004fd08d  ADD ESP,0xc
    004fd090  PUSH -0x1
    004fd092  CALL 0x00681e09             ; the fatal exit
    004fd097  MOV ECX,[EBP + 0xc]         ; the second argument
    004fd09a  MOV EDX,[EBP + 0x10]        ; the third argument
    004fd09d  MOV [EAX + 0x4],ECX
    004fd0a0  MOV [EAX + 0x48],EDX
    004fd0a3  MOV EAX,0x1
    004fd0a8  POP EBP
    004fd0a9  RET 0xc

`XrefsTo 0x4fd070` on 2026-12-10 lists no reference, call or data. The three
callees are hooked, so the fatal cases claim the order of those calls and the
word the exit takes; a run that ends there has no return value and the frame and
the registers are not claimed for it. A run that returns claims the seven
registers, `ESP`, the 0x20 bytes below and at the entry `ESP`, the control block
and a heap buffer the entry must not touch. The control starts as a pattern with
only its kind written, so a store that does not happen shows. The fixed cases
walk a kind of 2, a kind of 1, a kind of 0, the two values at their ends, a
second control and the two values agreeing; the random cases draw a kind and two
values at random. `--mutation-check` plants
one defect at a time in the model and requires each of them to be caught. Checks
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
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x4FD070
NAME = "image_set_4_and_48"
CALLER_ADDRESS = 0x408090                 # MOV EAX,[ESP]; RET, runtime-support.md
DIAGNOSTIC = 0x408A60                     # the internal-error report
FATAL_EXIT = 0x681E09                     # the fatal exit
LINE = 0x5F                               # the constant the site pushes
RETURN_WORD = 0x004FD082                  # the address FUN_00408090 hands back
FILE_WORD = 0x006CC837                    # &DAT_006cc837
EXIT_WORD = 0xFFFFFFFF                    # the -1 the exit takes
KIND = 0x00000002                         # the image kind
FIELD_ONE = 0x04                          # the second argument's home
FIELD_TWO = 0x48                          # the third argument's home
RESULT = 0x00000001                       # the answer a storing run gives
CONTROL = emu.HEAP + 0x50000              # the control the first word names
CONTROL_TWO = emu.HEAP + 0x60000          # the decoy the fixed cases use
GUARD = emu.HEAP + 0x70000                # a buffer the entry must not touch
CONTROL_SIZE = 0x60
GUARD_SIZE = 0x40
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"            # PUSH EBP, MOV EBP,ESP
                      "8b4508"            # MOV EAX,[EBP+0x8]
                      "833802"            # CMP dword ptr [EAX],0x2
                      "741c"              # JZ 0x4fd097
                      "6a5f"              # PUSH 0x5f
                      "e80eb0f0ff"        # CALL FUN_00408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e8d3b9f0ff"        # CALL FUN_00408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -0x1
                      "e8724d1800"        # CALL FUN_00681e09
                      "8b4d0c"            # MOV ECX,[EBP+0xc]
                      "8b5510"            # MOV EDX,[EBP+0x10]
                      "894804"            # MOV [EAX+0x4],ECX
                      "895048"            # MOV [EAX+0x48],EDX
                      "b801000000"        # MOV EAX,0x1
                      "5d"                # POP EBP
                      "c20c00")           # RET 0xc
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 16                  # the return word and three arguments
ESP_AFTER_RET = ENTRY_ESP + 16            # RET 0xc pops all four
SAVED_EBP = 28                            # the PUSH EBP word, at ENTRY_ESP - 0x4
FIRST_INDEX = 4                           # the control, above the return word
SECOND_INDEX = 8                          # the second value
THIRD_INDEX = 12                          # the third value
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Fatal(Exception):
    """FUN_00681e09 was reached: the run ends and returns nothing."""


def pattern(size, seed):
    """A control with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees; nothing here carries an argument."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def control_of(kind, seed):
    """A 0x60 byte control: the kind at +0, and the two fields left as the
    pattern has them, so a store that does not happen shows."""
    block = bytearray(pattern(CONTROL_SIZE, seed))
    struct.pack_into("<I", block, 0, kind)
    return bytes(block)


def fixed_cases():
    """Six shapes: the image kind, a kind of 1, a kind of 0, the two fields at
    their ends, a second control and the two values agreeing."""
    return [(CONTROL, KIND, 0x11111111, 0x22222222, 1),
            (CONTROL, 0x00000001, 0, 0, 2), (CONTROL, 0x00000000, 0, 0, 3),
            (CONTROL, KIND, 0x00000000, MASK, 4),
            (CONTROL_TWO, KIND, 0x33333333, 0x44444444, 5),
            (CONTROL, KIND, 0x00000001, 0x00000002, 6)]


def random_case(rng):
    """A control (often the real one), a kind (often the image kind) and two
    values."""
    control = CONTROL if rng.randrange(6) else CONTROL_TWO
    kind = rng.choice((KIND, KIND, rng.getrandbits(32)))
    one = rng.choice((0, 1, MASK, rng.getrandbits(32)))
    two = rng.choice((0, 2, MASK, rng.getrandbits(32)))
    return (control, kind, one, two, rng.getrandbits(24))


def fatal_calls(mutation):
    """The three calls the internal-error path makes, as the model claims."""
    calls = []
    if mutation != "caller_address_not_called":
        calls.append(("caller_address", (LINE - 1 if mutation ==
                                         "caller_address_arg_is_not_line" else LINE,)))
    if mutation != "diagnostic_not_called":
        answer = (0 if mutation == "caller_address_answer_is_zero" else RETURN_WORD)
        calls.append(("diagnostic", (
            0 if mutation == "diagnostic_file_is_wrong" else FILE_WORD,
            RETURN_WORD - 5 if mutation == "diagnostic_address_is_not_return" else answer,
            LINE + 1 if mutation == "diagnostic_line_is_not_0x5f" else LINE)))
    if mutation != "fatal_exit_not_called":
        calls.append(("fatal_exit", (0 if mutation == "fatal_exit_word_is_zero"
                                     else EXIT_WORD,)))
    return tuple(calls)


def fatal_word(mutation):
    """The word FUN_00681e09 takes, or None when the model drops the call."""
    if mutation == "fatal_exit_not_called":
        return None
    return 0 if mutation == "fatal_exit_word_is_zero" else EXIT_WORD


def stored_block(control, kind, one, two, seed, mutation):
    """The control after the run: the kind test, then the two stores."""
    block = bytearray(control_of(kind, seed))
    at = 0
    if mutation == "kind_read_is_plus_4":
        at = FIELD_ONE
    elif mutation == "kind_read_is_minus_4":
        at = CONTROL_SIZE - 4
    seen = struct.unpack_from("<I", block, at)[0]
    fatal = seen != KIND
    if mutation == "kind_test_inverted" and not fatal:
        fatal = True
    if fatal:
        return None
    if mutation == "field_one_not_written":
        pass
    elif mutation == "field_one_is_plus_4":
        struct.pack_into("<I", block, FIELD_ONE + 4, one)
    elif mutation == "field_one_takes_the_third":
        struct.pack_into("<I", block, FIELD_ONE, two)
    else:
        struct.pack_into("<I", block, FIELD_ONE, one)
    if mutation == "field_two_not_written":
        pass
    elif mutation == "field_two_is_minus_4":
        struct.pack_into("<I", block, FIELD_TWO - 4, two)
    elif mutation == "field_two_takes_the_first":
        struct.pack_into("<I", block, FIELD_TWO, one)
    else:
        struct.pack_into("<I", block, FIELD_TWO, two)
    return bytes(block)


def model(case, mutation=None):
    """What the entry should leave: the calls, the fatal word, the registers,
    ESP, the two stack windows, the control and the guard."""
    (control, kind, one, two, seed) = case
    incoming = incoming_of(seed)
    guard = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]
    block = stored_block(control, kind, one, two, seed, mutation)
    if block is None:
        return {"calls": fatal_calls(mutation), "fatal": fatal_word(mutation),
                "guard": guard}
    registers = dict(incoming)
    registers["eax"] = RESULT
    registers["ecx"] = one
    registers["edx"] = two
    if mutation == "result_is_zero":
        registers["eax"] = 0
    elif mutation == "result_is_the_third":
        registers["eax"] = two
    for name in ("ebx", "ecx", "edx", "esi", "edi"):
        if mutation == name + "_clobbered":
            registers[name] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = ENTRY_ESP - 4

    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if mutation == "below_written":
        below[0:4] = dword(0)
    above = bytearray(dword(emu.RET_MAGIC) + pattern(STACK_WINDOW, seed)[4:])
    above[FIRST_INDEX:FIRST_INDEX + 4] = dword(control)
    above[SECOND_INDEX:SECOND_INDEX + 4] = dword(one)
    above[THIRD_INDEX:THIRD_INDEX + 4] = dword(two)
    if mutation == "second_word_dropped":
        above[SECOND_INDEX:SECOND_INDEX + 4] = dword(0)
    elif mutation == "third_word_dropped":
        above[THIRD_INDEX:THIRD_INDEX + 4] = dword(0)
    if mutation == "above_written":
        above[0:4] = dword(0)
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP
    bundle = {"calls": (), "fatal": None, "guard": guard, "esp": esp,
              "below": bytes(below), "above": bytes(above),
              "control": block, "registers": registers}
    return bundle


MUTATIONS = ("caller_address_not_called", "caller_address_arg_is_not_line",
             "caller_address_answer_is_zero", "diagnostic_not_called",
             "diagnostic_file_is_wrong", "diagnostic_address_is_not_return",
             "diagnostic_line_is_not_0x5f", "fatal_exit_not_called",
             "fatal_exit_word_is_zero", "kind_test_inverted",
             "kind_read_is_plus_4", "kind_read_is_minus_4",
             "field_one_not_written", "field_one_is_plus_4",
             "field_one_takes_the_third", "field_two_not_written",
             "field_two_is_minus_4", "field_two_takes_the_first",
             "second_word_dropped", "third_word_dropped", "result_is_zero",
             "result_is_the_third", "ebx_clobbered", "ecx_clobbered",
             "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_not_restored", "saved_ebp_missing", "esp_off_by_four",
             "below_written", "above_written", "guard_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if key == "calls":
        return f"got={got!r} want={want!r}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    for index in range(min(len(got), len(want))):
        if got[index] != want[index]:
            return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                    f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
    return f"length got={len(got)} want={len(want)}"


class Rig:
    """One emulator with the internal-error trio hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        machine.hook(CALLER_ADDRESS, self.on_caller_address, 0)
        machine.hook(DIAGNOSTIC, self.on_diagnostic, 0)
        machine.hook(FATAL_EXIT, self.on_fatal_exit, 0)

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
        """(the control, its kind, the two values, the seed): run and read."""
        machine = self.machine
        mu = machine.mu
        (control, kind, one, two, seed) = case
        self.calls = []
        block = control_of(kind, seed)
        mu.mem_write(CONTROL, block)
        mu.mem_write(CONTROL_TWO, block)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        registers = dict(incoming_of(seed))
        fatal = None
        try:
            machine.call(FUNC, control, one, two, limit=CALL_LIMIT,
                         regs=registers)
        except Fatal as error:
            fatal = error.args[0]
        bundle = {"calls": tuple(self.calls), "fatal": fatal,
                  "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE))}
        if fatal is None:
            bundle["esp"] = mu.reg_read(UC_X86_REG_ESP)
            bundle["below"] = bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                                STACK_WINDOW))
            bundle["above"] = bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))
            bundle["control"] = bytes(mu.mem_read(control, CONTROL_SIZE))
            bundle["registers"] = dict(
                (name, mu.reg_read(getattr(x86_const,
                                           "UC_X86_REG_" + name.upper())))
                for name in REGISTERS)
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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[4]:08x} "
                        f"control=0x{case[0]:08x} kind=0x{case[1]:08x} "
                        f"one=0x{case[2]:08x} two=0x{case[3]:08x} "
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