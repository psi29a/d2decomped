# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x4fd110 kind 2 control's clamped +0x40 store of game.exe 1.14d,
against a model transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python image_set_40_clamped.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004fd110

`FUN_004fd110` (83 bytes, 0x4fd110..0x4fd162) takes a control and a value as
two stack words and answers 1. The control's first dword is a kind tag;
anything but 2 runs the internal error path at line `0x8b`.

    004fd110  PUSH EBP
    004fd111  MOV EBP,ESP
    004fd113  PUSH ESI
    004fd114  MOV ESI,dword ptr [EBP + 0x8]  ; the control
    004fd117  CMP dword ptr [ESI],0x2        ; the kind tag
    004fd11a  JZ 0x004fd13b
    004fd11c  PUSH 0x8b                      ; the line
    004fd121  CALL 0x00408090                ; the call site
    004fd126  PUSH EAX
    004fd127  PUSH 0x6cc837                  ; the empty file name
    004fd12c  CALL 0x00408a60                ; the diagnostic
    004fd131  ADD ESP,0xc
    004fd134  PUSH -0x1
    004fd136  CALL 0x00681e09                ; exit(-1)
    004fd13b  MOV EAX,dword ptr [ESI + 0x4]  ; the control's frame source
    004fd13e  PUSH EAX
    004fd13f  CALL 0x006019f0                ; its frame count
    004fd144  LEA ECX,[EAX + -0x1]           ; one below the count
    004fd147  MOV EAX,dword ptr [EBP + 0xc]  ; the value
    004fd14a  CMP EAX,ECX
    004fd14c  JLE 0x004fd150                 ; the value wins when it is lower
    004fd14e  MOV EAX,ECX
    004fd150  TEST EAX,EAX
    004fd152  JGE 0x004fd156
    004fd154  XOR EAX,EAX                    ; and 0 is the floor
    004fd156  MOV dword ptr [ESI + 0x40],EAX
    004fd159  MOV EAX,0x1
    004fd15e  POP ESI
    004fd15f  POP EBP
    004fd160  RET 0x8

`FUN_006019f0` is the frame count `image_frame_count` (names.tsv, `+4`) and
`chat_cels_set` both read; src-frontier.md documents it. `XrefsTo 0x4fd110` on
2026-12-10 lists the two calls at `0x42f960` in `FUN_0042f890` and `0x42f9e1`
in `FUN_0042f990`.

Every case runs game.exe's own code with the four callees hooked; no callee is
simulated. The frame count hook answers the value the case carries, so the
model has to turn it into the clamp and the stored dword. The observables are
the ordered calls with their words, the control block and a guard buffer, the
seven registers, `ESP`, the 0x20 bytes below the entry `ESP` and the 0x20 bytes
at it. `--mutation-check` plants one defect at a time in the model and requires
each of them to be caught. Checks game.exe only.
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

FUNC = 0x4FD110
NAME = "image_set_40_clamped"
KIND = 2                                  # the tag the control must carry
LINE = 0x8B                               # the line the error path pushes
ADDRESS_CALL = 0x408090                   # FUN_00408090, hands back its call site
REPORT = 0x408A60                         # FUN_00408a60, the diagnostic
TEXT = 0x6CC837                           # DAT_006cc837, the empty file name
OTHER_TEXT = emu.HEAP + 0x80000           # a stand-in the model can claim instead
FATAL_EXIT = 0x681E09                     # FUN_00681e09, exit(-1)
FRAME_GET = 0x6019F0                      # the frame count of a frame source
SITE = 0x4FD126                           # the address FUN_00408090 hands back
REPORT_RETURN = 0x4FD131                  # the address the diagnostic CALL left
EXIT_RETURN = 0x4FD13B                    # the address the exit CALL left
FRAME_RETURN = 0x4FD144                   # the address the frame CALL left
CONTROL = emu.HEAP + 0x100000             # the control the first word names
CONTROL_SIZE = 0x60
GUARD = emu.HEAP + 0x40000                # a buffer the entry must not touch
GUARD_SIZE = 0x20
KIND_OFFSET = 0x0                         # the kind tag
FRAME_WORD_OFFSET = 0x4                   # the control's frame source
CLAMP_OFFSET = 0x40                       # where the clamped value lands
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"            # PUSH EBP, MOV EBP,ESP
                      "56"                # PUSH ESI
                      "8b7508"            # MOV ESI,[EBP+0x8]
                      "833e02"            # CMP dword ptr [ESI],0x2
                      "741f"              # JZ 0x4fd13b
                      "688b000000"        # PUSH 0x8b
                      "e86aaff0ff"        # CALL FUN_00408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e82fb9f0ff"        # CALL FUN_00408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -0x1
                      "e8ce4c1800"        # CALL FUN_00681e09
                      "8b4604"            # MOV EAX,[ESI+0x4]
                      "50"                # PUSH EAX
                      "e8ac481000"        # CALL FUN_006019f0
                      "8d48ff"            # LEA ECX,[EAX-0x1]
                      "8b450c"            # MOV EAX,[EBP+0xc]
                      "3bc1"              # CMP EAX,ECX
                      "7e02"              # JLE 0x4fd150
                      "8bc1"              # MOV EAX,ECX
                      "85c0"              # TEST EAX,EAX
                      "7d02"              # JGE 0x4fd156
                      "33c0"              # XOR EAX,EAX
                      "894640"            # MOV [ESI+0x40],EAX
                      "b801000000"        # MOV EAX,0x1
                      "5e"                # POP ESI
                      "5d"                # POP EBP
                      "c20800")           # RET 0x8
assert len(STOCK) == 0x4FD163 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12                  # the return word plus two words
ENTRY_EBP = ENTRY_ESP - 4                 # PUSH EBP; MOV EBP,ESP
ESP_AFTER_RET = ENTRY_ESP + 4 + 8         # RET 0x8 pops the return and two
ARG_CONTROL = 4                           # ENTRY_ESP + 0x4
ARG_VALUE = 8                             # ENTRY_ESP + 0x8
EXIT_WORD = 0x14                          # ENTRY_ESP - 0xc, the PUSH -0x1
EXIT_RET = 0x10                           # ENTRY_ESP - 0x10, the exit CALL's word
TEXT_WORD = 0x0C                          # ENTRY_ESP - 0x14, the file name
REPORT_RET = 0x08                         # ENTRY_ESP - 0x18, the diagnostic's word
FRAME_WORD = 0x14                         # ENTRY_ESP - 0xc, the PUSH EAX
FRAME_RET = 0x10                          # ENTRY_ESP - 0x10, the frame CALL's word
SAVED_ESI = 0x18                          # ENTRY_ESP - 0x8, in window
SAVED_EBP = 0x1C                          # ENTRY_ESP - 0x4, in window
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def signed(value):
    """The signed reading of a dword, which the two branches compare with."""
    return value - 0x100000000 if value >= 0x80000000 else value


def incoming_of(case):
    """The registers the entry sees: the control and the value are stack
    words, so ECX and EDX stay whatever the caller left."""
    (_, _, _, _, seed) = case
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x0C0C0000 + low, "edx": 0x99990000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x2A2A0000 + low}


def text_of(mutation):
    return OTHER_TEXT if mutation == "text_is_not_empty" else TEXT


def runs_of(case, mutation):
    """Whether the kind check lets the body run."""
    tag = case[0]
    if mutation == "kind_check_is_not_two":
        return tag != KIND + 1
    if mutation == "kind_check_is_reversed":
        return tag != KIND
    if mutation == "kind_check_missing":
        return True
    return tag == KIND


def control_of(case, mutation):
    """The control block with the clamped value written where the body writes
    it."""
    (tag, frame_word, _, _, seed) = case
    image = bytearray(pattern(CONTROL_SIZE, seed))
    image[KIND_OFFSET:KIND_OFFSET + 4] = dword(tag)
    image[FRAME_WORD_OFFSET:FRAME_WORD_OFFSET + 4] = dword(frame_word)
    if runs_of(case, mutation):
        at = CLAMP_OFFSET - 4 if mutation == "clamp_offset_is_not_40" \
            else CLAMP_OFFSET
        if mutation != "clamp_store_missing":
            image[at:at + 4] = dword(clamp_of(case, mutation))
    if mutation == "control_written":
        image = b"\x00" * 4 + image[4:]
    return bytes(image)


def clamp_of(case, mutation):
    """The value the entry stores: the stack value, lowered to the frame count
    minus one and then raised to 0."""
    (_, _, want, answer, _) = case
    limit = answer & MASK if mutation == "clamp_limit_is_the_answer" \
        else (answer - 1) & MASK
    if mutation == "clamp_want_wins":
        value = want
    elif mutation == "clamp_limit_wins":
        value = limit
    elif mutation == "clamp_is_unsigned":
        value = limit if want > limit else want
    else:
        value = limit if signed(want) > signed(limit) else want
    if signed(value) < 0 and mutation != "clamp_lower_missing":
        value = 0
    return value & MASK


def input_control_of(case):
    """The control as the case arms it: for a body run +0x40 is seeded with a word
    guaranteed to differ from the expected store, so a missing store shows."""
    image = bytearray(control_of(case, None))
    if runs_of(case, None):
        image[CLAMP_OFFSET:CLAMP_OFFSET + 4] = dword((clamp_of(case, None) ^ MASK) & MASK)
    return bytes(image)


def below_of(case, mutation):
    """The 0x20 bytes below the entry ESP: the saved registers and, once the
    body runs, the words the frame call and the error path leave."""
    (_, frame_word, _, answer, seed) = case
    below = bytearray(pattern(STACK_WINDOW, seed))
    incoming = incoming_of(case)
    if mutation != "esi_saved_missing":
        below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if runs_of(case, mutation):
        if mutation != "frame_call_word_missing":
            below[FRAME_RET:FRAME_RET + 4] = dword(FRAME_RETURN)
        if mutation != "frame_word_missing":
            word = 0 if mutation == "frame_word_is_zero" else frame_word
            below[FRAME_WORD:FRAME_WORD + 4] = dword(word)
    else:
        if mutation != "report_return_missing":
            below[REPORT_RET:REPORT_RET + 4] = dword(REPORT_RETURN)
        if mutation != "text_word_missing":
            below[TEXT_WORD:TEXT_WORD + 4] = dword(text_of(mutation))
        if mutation != "exit_return_missing":
            below[EXIT_RET:EXIT_RET + 4] = dword(EXIT_RETURN)
        word = 0 if mutation == "exit_word_is_not_minus_one" else MASK
        if mutation != "exit_word_missing":
            below[EXIT_WORD:EXIT_WORD + 4] = dword(word)
    return bytes(below)


def above_of(case, mutation):
    """The 0x20 bytes at the entry ESP: the return word and the two words."""
    (_, _, want, _, seed) = case
    above = bytearray(pattern(STACK_WINDOW, seed))
    if mutation == "return_word_written":
        above[0:4] = dword(0)
    else:
        above[0:4] = dword(emu.RET_MAGIC)
    above[ARG_CONTROL:ARG_CONTROL + 4] = dword(CONTROL)
    above[ARG_VALUE:ARG_VALUE + 4] = dword(want)
    if mutation == "above_word_written":
        above[16:20] = dword(0)
    return bytes(above)


def guard_of(case, mutation):
    """The guard buffer, which the entry must leave alone."""
    guard = pattern(GUARD_SIZE, case[4])
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]
    return bytes(guard)


def model(case, mutation=None):
    """What the entry should leave: the calls, the control, the registers,
    `ESP` and the two stack windows."""
    (_, _, want, answer, _) = case
    incoming = incoming_of(case)
    registers = dict(incoming)
    runs = runs_of(case, mutation)
    calls = []
    if runs:
        frame_word = 0 if mutation == "frame_word_is_zero" else case[1]
        if mutation != "frame_call_missing":
            calls.append(("frame", (frame_word,)))
        registers["eax"] = 1 if mutation != "eax_is_zero" else 0
        if mutation == "ecx_is_not_answer_minus_one":
            registers["ecx"] = answer & MASK
        else:
            registers["ecx"] = (answer - 1) & MASK
        if mutation == "esp_is_not_after_ret":
            esp = ENTRY_ESP + 4
        else:
            esp = ESP_AFTER_RET
        ended = "return"
    else:
        registers["eax"] = 0            # the diagnostic answers 0, then the exit
        registers["esi"] = CONTROL      # MOV ESI,[EBP+0x8] ran before the check
        registers["ebp"] = ENTRY_EBP    # MOV EBP,ESP and the path has no POP
        if mutation != "address_call_missing":
            calls.append(("address", (SITE,)))
        if mutation != "report_call_missing":
            line = LINE + 1 if mutation == "line_is_plus_one" else LINE
            if mutation == "line_is_not_0x8b":
                line = 0x8C
            calls.append(("report", (text_of(mutation), SITE, line)))
        if mutation != "exit_call_missing":
            word = 0 if mutation == "exit_word_is_not_minus_one" else MASK
            calls.append(("exit", (word,)))
        esp = ENTRY_ESP - 0x10
        ended = "exit"

    for name in ("ebx", "esi", "edi", "ebp"):
        if mutation == f"{name}_clobbered":
            registers[name] = 0

    return {"calls": tuple(calls), "ended": ended,
            "control": control_of(case, mutation), "registers": registers,
            "esp": esp, "below": below_of(case, mutation),
            "above": above_of(case, mutation), "guard": guard_of(case, mutation)}


def fixed_cases():
    """Eight shapes: the clamp inside, above and below its two ends, and three
    tags that run the error path."""
    return [(2, 0x11, 5, 10, 1),
            (2, 0x22, 50, 10, 2),
            (2, 0x33, 0xFFFFFFFF, 10, 3),
            (2, 0x44, 5, 0, 4),
            (2, 0x55, 5, 1, 5),
            (2, 0x66, 0x7FFFFFFF, 0x80000000, 8),
            (1, 0x11, 5, 10, 6),
            (3, 0, 0, 0, 7)]


def random_case(rng):
    """The tag, the frame source, the value, the frame count and the seed."""
    return (rng.choice((KIND, KIND, KIND, rng.randrange(0, 8))),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(24))


MUTATIONS = ("kind_check_is_not_two", "kind_check_is_reversed",
             "kind_check_missing", "frame_word_is_zero", "frame_call_missing", "clamp_want_wins",
             "clamp_limit_wins", "clamp_limit_is_the_answer",
             "clamp_is_unsigned", "clamp_lower_missing",
             "clamp_offset_is_not_40", "clamp_store_missing", "eax_is_zero",
             "ecx_is_not_answer_minus_one", "address_call_missing",
             "report_call_missing", "exit_call_missing", "line_is_not_0x8b",
             "line_is_plus_one", "text_is_not_empty",
             "exit_word_is_not_minus_one", "exit_word_missing",
             "exit_return_missing", "report_return_missing", "text_word_missing",
             "frame_word_missing", "frame_call_word_missing",
             "esi_saved_missing", "saved_ebp_missing", "ebx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebp_clobbered",
             "esp_is_not_after_ret", "above_word_written", "return_word_written",
             "control_written", "guard_written")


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
    """One emulator running the entry with the four callees hooked and the
    control and the guard the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.exit_esp = 0
        self.answer = 0
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)
        machine.hook(FRAME_GET, self.on_frame, 1)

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

    def on_frame(self, current):
        """FUN_006019f0: one stack word, the frame source, and the count."""
        self.calls.append(("frame", (current.arg(0),)))
        return self.answer

    def run(self, case):
        """(the tag, the frame source, the value, the frame count, the seed)."""
        global case_answer
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        self.calls = []
        self.exit_esp = 0
        self.answer = case[3]
        mu.mem_write(CONTROL, input_control_of(case))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, case[4]))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, case[4]))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, case[4]))
        ended = "return"
        try:
            machine.call(FUNC, CONTROL, case[2], limit=CALL_LIMIT,
                         regs=dict((name, incoming[name])
                                   for name in ENTRY_REGISTERS))
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "control": bytes(mu.mem_read(CONTROL, CONTROL_SIZE)),
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": (self.exit_esp if ended == "exit" else
                        mu.reg_read(UC_X86_REG_ESP)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE))}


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
                return (f"case {number} FUN_{FUNC:08x} tag={case[0]} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if got["ended"] != "exit" and eip != emu.RET_MAGIC:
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