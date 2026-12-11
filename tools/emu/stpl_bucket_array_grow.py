# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x60fad0 stpl bucket array grow of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_bucket_array_grow.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060fad0

`FUN_0060fad0` (70 bytes, 0x60fad0..0x60fb15) is a fastcall on a bucket array in
`ECX` with two stack words, a delta and a flag. It adds the delta to the count at
`+4`, and when the sum passes the capacity at `+0` it hands a size to the resize:
with a nonzero flag it rounds the sum up to a multiple of a step first, with a
zero flag it passes the sum as it stands.

    0060fad0  PUSH EBP
    0060fad1  MOV EBP,ESP
    0060fad3  PUSH ESI
    0060fad4  MOV ESI,dword ptr [EBP + 0x8]  ; the delta
    0060fad7  PUSH EDI
    0060fad8  MOV EDI,ECX                    ; the array
    0060fada  ADD ESI,dword ptr [EDI + 0x4]  ; the count
    0060fadd  CMP ESI,dword ptr [EDI]        ; the capacity
    0060fadf  JBE 0x0060fb10                 ; it still fits
    0060fae1  CMP dword ptr [EBP + 0xc],0x0  ; the flag
    0060fae5  JZ 0x0060fb08
    0060fae7  MOV ECX,dword ptr [EDI + 0xc]  ; the step
    0060faea  TEST ECX,ECX
    0060faec  JNZ 0x0060faf8
    0060faee  PUSH ESI
    0060faef  MOV ECX,EDI
    0060faf1  CALL 0x0060e300                ; the grow step helper, one word
    0060faf6  MOV ECX,EAX
    0060faf8  XOR EDX,EDX
    0060fafa  MOV EAX,ESI
    0060fafc  DIV ECX
    0060fafe  TEST EDX,EDX
    0060fb00  JZ 0x0060fb08
    0060fb02  SUB ECX,EDX
    0060fb04  ADD ECX,ESI
    0060fb06  MOV ESI,ECX                    ; step - remainder + delta+count
    0060fb08  PUSH ESI
    0060fb09  MOV ECX,EDI
    0060fb0b  CALL 0x0060f720                ; stpl_bucket_array_resize, one word
    0060fb10  POP EDI
    0060fb11  POP ESI
    0060fb12  POP EBP
    0060fb13  RET 0x8

`JBE` compares unsigned, so a sum equal to the capacity is skipped. The step at
`+0xc` is used as it stands when it is nonzero; a zero step asks
`FUN_0060e300` (`stpl_grow_step_2`, docs/research/re/chat-ignorelist.md) for one
and uses the answer instead, which is why a zero step still divides. The
remainder is then subtracted from the step and added back, so the size handed to
`FUN_0060f720` (`stpl_bucket_array_resize`) is the sum rounded up. An exact
multiple is left alone. The flag only chooses whether the rounding runs.

`XrefsTo 0x60fad0` on 2026-12-10 lists no reference. The observables are the two
calls with their words, the array, the seven registers, `ESP`, the 0x20 bytes
below and at the entry `ESP` and a guard buffer. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught.
Checks game.exe only.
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

FUNC = 0x60FAD0
NAME = "stpl_bucket_array_grow"
GROW_STEP = 0x60E300                         # the grow step helper, one word
RESIZE = 0x60F720                            # stpl_bucket_array_resize, one word
GROW_STEP_RETURN = 0x20000000                # what the helper stub answers
RESIZE_RETURN = 0x55550000                   # what the resize stub answers
GROW_RET_WORD = 0x60FAF6                     # the address the helper CALL left
RESIZE_RET_WORD = 0x60FB10                   # the address the resize CALL left
ARRAY = emu.HEAP + 0x100000                  # the array ECX holds
ARRAY_SIZE = 0x20
GUARD = emu.HEAP + 0x40000                   # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"              # PUSH EBP
                      "8bec"            # MOV EBP,ESP
                      "56"              # PUSH ESI
                      "8b7508"          # MOV ESI,[EBP+0x8]
                      "57"              # PUSH EDI
                      "8bf9"            # MOV EDI,ECX
                      "037704"          # ADD ESI,[EDI+0x4]
                      "3b37"            # CMP ESI,[EDI]
                      "762f"            # JBE 0x60fb10
                      "837d0c00"        # CMP dword ptr [EBP+0xc],0x0
                      "7421"            # JZ 0x60fb08
                      "8b4f0c"          # MOV ECX,[EDI+0xc]
                      "85c9"            # TEST ECX,ECX
                      "750a"            # JNZ 0x60faf8
                      "56"              # PUSH ESI
                      "8bcf"            # MOV ECX,EDI
                      "e80ae8ffff"      # CALL FUN_0060e300
                      "8bc8"            # MOV ECX,EAX
                      "33d2"            # XOR EDX,EDX
                      "8bc6"            # MOV EAX,ESI
                      "f7f1"            # DIV ECX
                      "85d2"            # TEST EDX,EDX
                      "7406"            # JZ 0x60fb08
                      "2bca"            # SUB ECX,EDX
                      "03ce"            # ADD ECX,ESI
                      "8bf1"            # MOV ESI,ECX
                      "56"              # PUSH ESI
                      "8bcf"            # MOV ECX,EDI
                      "e810fcffff"      # CALL FUN_0060f720
                      "5f"              # POP EDI
                      "5e"              # POP ESI
                      "5d"              # POP EBP
                      "c20800")         # RET 0x8
assert len(STOCK) == 0x60FB16 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12                 # the return word plus two stack words
ESP_AFTER_RET = ENTRY_ESP + 4 + 8        # RET 0x8 pops the return and both words
ARG_DELTA = 4                            # ENTRY_ESP + 0x4, the first word
ARG_FLAG = 8                             # ENTRY_ESP + 0x8, the second word
RET_WORD = 0xC                           # ENTRY_ESP - 0x14, the last CALL return
PUSHED_ESI = 0x10                        # ENTRY_ESP - 0x10, the pushed size
SAVED_EDI = 0x14                         # ENTRY_ESP - 0xc
SAVED_ESI = 0x18                         # ENTRY_ESP - 0x8
SAVED_EBP = 0x1C                         # ENTRY_ESP - 0x4
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees beyond ECX and EDX."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low, "edx": 0x99990000 + low}


def fixed_cases():
    """Seven shapes: the skip, a sum at the capacity, a plain resize, a
    rounding, a zero step, an exact multiple and a step above the sum."""
    return [(0x10, 0, 0x400, 0x10, 0x20, 81),
            (0x10, 0, 0x20, 0x10, 0x20, 87),
            (0x400, 0, 0x100, 0x10, 0x20, 82),
            (0x400, 1, 0x100, 0x10, 0x30, 83),
            (0x400, 1, 0x100, 0x10, 0, 84),
            (0x3F0, 1, 0x100, 0x10, 0x100, 85),
            (0x20, 1, 0x10, 0x10, 0x2000, 86)]


def random_case(rng):
    """The delta, the flag, the capacity, the count, the step and the seed."""
    return (rng.randrange(1, 0x800), rng.getrandbits(1),
            rng.choice((0x0, 0x40, 0x100, 0x800)), rng.randrange(0, 0x400),
            rng.choice((0, 0x10, 0x30, 0x100, 0x2000)), rng.getrandbits(24))


def array_of(case):
    """The array buffer: the capacity at +0, the count at +4, the step at +0xc
    and the pattern elsewhere."""
    (delta, flag, capacity, count, step, seed) = case
    image = bytearray(pattern(ARRAY_SIZE, seed))
    image[0:4] = dword(capacity)
    image[4:8] = dword(count)
    image[0xC:0x10] = dword(step)
    return bytes(image)


def trace_of(case, mutation):
    """The calls, the size handed to the resize and the two registers the body
    leaves. `None` means the register keeps the value it came in with."""
    (delta, flag, capacity, count, step, seed) = case
    target = (count & MASK) if mutation == "target_uses_count_only" \
        else (delta + count) & MASK
    compared = (count & MASK) if mutation == "skip_compare_uses_count" else target
    if mutation == "skip_is_never_taken":
        skip = False
    elif mutation == "skip_is_always_taken":
        skip = True
    elif mutation == "skip_compare_is_strict":
        skip = compared < (capacity & MASK)
    else:
        skip = compared <= (capacity & MASK)
    if skip:
        return (), target, None, None

    calls = []
    round_it = (not flag) if mutation == "flag_check_inverted" else bool(flag)
    size = target
    remainder = None
    if round_it:
        divisor = step & MASK
        if divisor == 0 or mutation == "grow_step_called_when_step_is_set":
            argument = (count & MASK) \
                if mutation == "grow_step_argument_is_the_count" else target
            calls.append(("grow_step", (ARRAY, argument)))
            divisor = GROW_STEP_RETURN
        if mutation != "rounding_skipped":
            quotient, remainder = divmod(target, divisor)
            gate = quotient if mutation == "quotient_gates_the_rounding" else remainder
            if gate:
                if mutation == "remainder_is_added":
                    size = (remainder + target) & MASK
                else:
                    size = (divisor - remainder + target) & MASK
    if mutation == "resize_word_is_the_target":
        size = target
    if mutation == "resize_call_missing":
        return tuple(calls), size, None, remainder
    target_register = 0 if mutation == "resize_object_is_not_the_header" else ARRAY
    calls = tuple(calls) + (("resize", (target_register, size)),)
    return tuple(calls), size, RESIZE_RETURN, remainder


def model(case, mutation=None):
    """What the entry should leave: the calls, the array, the registers, `ESP`
    and the two stack windows."""
    (delta, flag, capacity, count, step, seed) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    calls, size, eax, edx = trace_of(case, mutation)
    registers["ecx"] = 0 if mutation == "ecx_is_not_the_object" else ARRAY
    registers["eax"] = incoming["eax"] if eax is None else eax
    registers["edx"] = incoming["edx"] if edx is None else edx
    if mutation == "eax_clobbered":
        registers["eax"] = 0
    if mutation == "edx_is_cleared":
        registers["edx"] = 0
    if mutation == "ecx_is_not_the_object":
        registers["ecx"] = ARRAY + 0x1000
    for name in ("ebx", "esi", "edi", "ebp"):
        if mutation == f"{name}_clobbered":
            registers[name] = 0

    below = bytearray(pattern(STACK_WINDOW, seed))
    if calls:
        below[PUSHED_ESI:PUSHED_ESI + 4] = dword(size)
        # the helper's return word is overwritten by the resize's, so the last
        # call in the list is the one that shows
        last = GROW_RET_WORD if calls[-1][0] == "grow_step" else RESIZE_RET_WORD
        if mutation != "resize_return_word_missing":
            below[RET_WORD:RET_WORD + 4] = dword(last)
    if mutation == "pushed_word_missing" and calls:
        below[PUSHED_ESI:PUSHED_ESI + 4] = dword(0)
    below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
    below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])

    array = array_of(case)
    if mutation == "array_written":
        array = b"\x00" * 4 + array[4:]
    if mutation == "ret_is_not_8":
        esp = ENTRY_ESP + 4
    else:
        esp = ESP_AFTER_RET
    return {"calls": calls, "array": array, "registers": registers, "esp": esp,
            "below": bytes(below), "above": above_of(case, mutation),
            "guard": guard_of(case, mutation)}


def above_of(case, mutation):
    """The 0x20 bytes at the entry ESP: the return word and the two words."""
    (delta, flag, capacity, count, step, seed) = case
    above = bytearray(pattern(STACK_WINDOW, seed))
    if mutation == "return_word_written":
        above[0:4] = dword(0)
    else:
        above[0:4] = dword(emu.RET_MAGIC)
    above[ARG_DELTA:ARG_DELTA + 4] = dword(delta)
    above[ARG_FLAG:ARG_FLAG + 4] = dword(flag)
    if mutation == "above_word_written":
        above[12:16] = dword(0)
    return bytes(above)


def guard_of(case, mutation):
    """The guard buffer, which the entry must leave alone."""
    guard = pattern(GUARD_SIZE, case[5])
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]
    return bytes(guard)


MUTATIONS = ("skip_is_never_taken", "skip_is_always_taken",
             "skip_compare_is_strict", "skip_compare_uses_count",
             "target_uses_count_only",
             "flag_check_inverted", "grow_step_argument_is_the_count",
             "grow_step_called_when_step_is_set", "rounding_skipped",
             "remainder_is_added", "quotient_gates_the_rounding",
             "resize_word_is_the_target", "resize_call_missing",
             "resize_object_is_not_the_header", "eax_clobbered",
             "ecx_is_not_the_object", "edx_is_cleared", "ebx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebp_clobbered",
             "saved_ebp_missing", "resize_return_word_missing",
             "pushed_word_missing", "ret_is_not_8", "above_word_written",
             "return_word_written", "array_written", "guard_written")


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
    """One emulator running the entry with the helper and the resize hooked and
    the array and the guard the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        machine.hook(GROW_STEP, self.on_grow_step, 1)
        machine.hook(RESIZE, self.on_resize, 1)

    def on_grow_step(self, current):
        """The helper is a fastcall on ECX with one word."""
        self.calls.append(("grow_step",
                           (current.mu.reg_read(UC_X86_REG_ECX), current.arg(0))))
        return GROW_STEP_RETURN

    def on_resize(self, current):
        """The resize is a fastcall on ECX with one word."""
        self.calls.append(("resize",
                           (current.mu.reg_read(UC_X86_REG_ECX), current.arg(0))))
        return RESIZE_RETURN

    def run(self, case):
        """(the delta, the flag, the capacity, the count, the step, the seed)."""
        machine = self.machine
        mu = machine.mu
        (delta, flag, capacity, count, step, seed) = case
        incoming = incoming_of(seed)
        self.calls = []
        mu.mem_write(ARRAY, array_of(case))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, delta, flag, limit=CALL_LIMIT, ecx=ARRAY,
                     edx=incoming["edx"],
                     regs=dict((name, incoming[name]) for name in ENTRY_REGISTERS))
        return {"calls": tuple(self.calls),
                "array": bytes(mu.mem_read(ARRAY, ARRAY_SIZE)),
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW, STACK_WINDOW)),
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
                return (f"case {number} FUN_{FUNC:08x} delta=0x{case[0]:x} "
                        f"flag={case[1]} step=0x{case[4]:x} "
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