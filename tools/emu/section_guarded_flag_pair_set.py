# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x6bc2c0 section guarded flag pair set of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python section_guarded_flag_pair_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006bc2c0

`FUN_006bc2c0` (70 bytes, 0x6bc2c0..0x6bc305) takes an object in `ESI` and no
stack word. Three guards run first, then the section at `+0xc` of the object's
`+0x110` field is entered, two flag dwords are set to 1 and the section is left.

    006bc2c0  TEST ESI,ESI
    006bc2c2  JZ 0x006bc305                 ; no object
    006bc2c4  MOV EAX,dword ptr [ESI + 0x110]
    006bc2ca  TEST EAX,EAX
    006bc2cc  JZ 0x006bc305                 ; no sub-object
    006bc2ce  CMP dword ptr [EAX + 0x24],0x0
    006bc2d2  JZ 0x006bc305                 ; the sub-object's guard dword
    006bc2d4  ADD EAX,0xc
    006bc2d7  PUSH EAX
    006bc2d8  MOV dword ptr [ESI + 0x124],0x1
    006bc2e2  CALL dword ptr [0x006cc218]   ; EnterCriticalSection
    006bc2e8  MOV EAX,dword ptr [ESI + 0x110]
    006bc2ee  MOV dword ptr [EAX + 0x2c],0x1
    006bc2f5  MOV ECX,dword ptr [ESI + 0x110]
    006bc2fb  ADD ECX,0xc
    006bc2fe  PUSH ECX
    006bc2ff  CALL dword ptr [0x006cc214]   ; LeaveCriticalSection
    006bc305  RET

The `+0x110` field is the pointer `FUN_006bc560` (`object_field_110_call_set`,
unnamed-frontier.md) stores; the dword at its `+0x24` is a readiness flag and the
one at `+0x2c` the flag this function raises. The two `PUSH`es feed the stdcall
imports, so each callee pops its own word. Only `FUN_006bc680`
(`guarded_flag_set`) and `FUN_006bc780` call it, the first at `0x6bc68b` and the
second at `0x6bc78b`, both after their own null test on the object.

`XrefsTo 0x6bc2c0` on 2026-12-10 lists those two calls. The observables are the
two calls with their words, the two buffers, the seven registers, `ESP`, the 0x20
bytes below and at the entry `ESP` and a guard buffer. `--mutation-check` plants
one defect at a time in the model and requires each of them to be caught.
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

FUNC = 0x6BC2C0
NAME = "section_guarded_flag_pair_set"
ENTER = 0x6CC218                            # EnterCriticalSection, one word
LEAVE = 0x6CC214                            # LeaveCriticalSection, one word
ENTER_RETURN = 0x44440000                   # what the enter stub answers
LEAVE_RETURN = 0x55550000                   # what the leave stub answers
ENTER_RET_WORD = 0x6BC2E8                   # the address the enter CALL left
LEAVE_RET_WORD = 0x6BC305                   # the address the leave CALL left
OBJECT = emu.HEAP + 0x100000                # the object ESI holds
OBJECT_SIZE = 0x130
FIELD = 0x110                               # the sub-object pointer
OBJECT_FLAG = 0x124                         # the flag this function raises
SUB = emu.HEAP + 0x300000                   # the sub-object the field holds
SUB_SIZE = 0x40
SECTION = 0xC                               # the critical section inside it
SUB_GUARD = 0x24                            # the dword the guards test
SUB_FLAG = 0x2C                             # the flag this function raises
GUARD = emu.HEAP + 0x40000                  # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("85f6"            # TEST ESI,ESI
                      "7441"            # JZ 0x6bc305
                      "8b8610010000"    # MOV EAX,[ESI+0x110]
                      "85c0"            # TEST EAX,EAX
                      "7437"            # JZ 0x6bc305
                      "83782400"        # CMP dword ptr [EAX+0x24],0x0
                      "7431"            # JZ 0x6bc305
                      "83c00c"          # ADD EAX,0xc
                      "50"              # PUSH EAX
                      "c7862401000001000000"  # MOV dword ptr [ESI+0x124],0x1
                      "ff1518c26c00"    # CALL dword ptr [0x6cc218]
                      "8b8610010000"    # MOV EAX,[ESI+0x110]
                      "c7402c01000000"  # MOV dword ptr [EAX+0x2c],0x1
                      "8b8e10010000"    # MOV ECX,[ESI+0x110]
                      "83c10c"          # ADD ECX,0xc
                      "51"              # PUSH ECX
                      "ff1514c26c00"    # CALL dword ptr [0x6cc214]
                      "c3")             # RET
assert len(STOCK) == 0x6BC306 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                   # the return word only
ESP_AFTER_RET = ENTRY_ESP + 4             # RET pops the return word
RET_WORD = 0x18                           # ENTRY_ESP - 0x8, the last CALL return
PUSHED_WORD = 0x1C                        # ENTRY_ESP - 0x4, the pushed section
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees beyond ESI and ECX."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low, "edx": 0x99990000 + low,
            "ecx": 0x0C0C0000 + low}


def fixed_cases():
    """Six shapes: a null object, a null field, a zero guard dword and three
    guard dwords that let the pair through, including 0x100 whose low byte is zero."""
    return [(True, False, 1, 91),
            (False, True, 1, 92),
            (False, False, 0, 93),
            (False, False, 1, 94),
            (False, False, 0x100, 96),
            (False, False, 0x7F, 95)]


def random_case(rng):
    """The null object, the null field, the guard dword and the seed."""
    return (rng.randrange(4) == 0, rng.randrange(4) == 0,
            0 if rng.randrange(4) == 0 else rng.getrandbits(8) | 1,
            rng.getrandbits(24))


def object_of(case):
    """The object buffer: the field at +0x110, the pattern elsewhere."""
    (object_null, sub_null, guard, seed) = case
    image = bytearray(pattern(OBJECT_SIZE, seed))
    image[FIELD:FIELD + 4] = dword(0 if sub_null else SUB)
    return bytes(image)


def sub_of(case):
    """The sub-object buffer: the guard dword at +0x24 and the flag at +0x2c."""
    (object_null, sub_null, guard, seed) = case
    image = bytearray(pattern(SUB_SIZE, seed))
    image[SUB_GUARD:SUB_GUARD + 4] = dword(guard)
    return bytes(image)


def model(case, mutation=None):
    """What the entry should leave: the two calls, the two buffers, the seven
    registers, `ESP` and the two stack windows."""
    (object_null, sub_null, guard, seed) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    if mutation == "null_sub_runs_on":
        sub_null = False
    if mutation == "guard_check_is_the_sub_flag":
        guard = 1 if not sub_null else 0
    if mutation == "guard_must_be_one":
        guard = 1 if guard == 1 else 0
    runs = not object_null and not sub_null and bool(guard)

    registers["esi"] = 0 if mutation == "esi_clobbered" else (0 if object_null else OBJECT)
    if object_null:
        registers["eax"] = incoming["eax"]
    elif sub_null:
        registers["eax"] = 0
    elif not guard:
        registers["eax"] = SUB
    else:
        registers["eax"] = LEAVE_RETURN if mutation != "eax_is_not_the_leave_answer" \
            else incoming["eax"]
    registers["ecx"] = (SUB + SECTION) if runs else incoming["ecx"]
    if mutation == "ecx_is_not_the_section":
        registers["ecx"] = SUB
    if mutation == "edx_clobbered":
        registers["edx"] = 0
    for name in ("ebx", "esi", "edi", "ebp"):
        if mutation == f"{name}_clobbered":
            registers[name] = 0

    calls = ()
    if runs:
        section = SUB if mutation == "enter_argument_is_the_sub" else SUB + SECTION
        first = () if mutation == "enter_call_missing" else (("enter", (section,)),)
        last = () if mutation == "leave_call_missing" else (("leave", (section,)),)
        calls = ()
        init_inner = int.from_bytes(pattern(SUB_SIZE, seed)[SUB_FLAG:SUB_FLAG + 4], "little")
        enter_rec = ("enter", (section,), 1, init_inner)
        leave_rec = ("leave", (section,), 1, 1)
        first = () if mutation == "enter_call_missing" else (enter_rec,)
        last = () if mutation == "leave_call_missing" else (leave_rec,)
        calls = first + last

    below = bytearray(pattern(STACK_WINDOW, seed))
    if runs:
        below[PUSHED_WORD:PUSHED_WORD + 4] = dword(SUB + SECTION)
        if mutation != "ret_word_missing":
            shown = ENTER_RET_WORD if mutation == "ret_word_is_the_enter_call" \
                else LEAVE_RET_WORD
            below[RET_WORD:RET_WORD + 4] = dword(shown)

    obj = bytearray(object_of(case))
    sub = bytearray(sub_of(case))
    if runs:
        obj[OBJECT_FLAG:OBJECT_FLAG + 4] = dword(0 if mutation == "object_flag_is_zero" else 1)
        sub[SUB_FLAG:SUB_FLAG + 4] = dword(0 if mutation == "sub_flag_is_zero" else 1)
    if mutation == "object_flag_offset_is_not_124":
        obj[OBJECT_FLAG:OBJECT_FLAG + 4] = pattern(4, seed)
        obj[0x120:0x124] = dword(1)
    if mutation == "sub_flag_offset_is_not_2c":
        sub[SUB_FLAG:SUB_FLAG + 4] = pattern(4, seed)
        sub[0x28:0x2C] = dword(1)
    obj = bytes(obj)
    sub = bytes(sub)
    if mutation == "object_written":
        obj = b"\x00" * 4 + obj[4:]
    if mutation == "sub_written":
        sub = b"\x00" * 4 + sub[4:]
    if mutation == "ret_is_not_4":
        esp = ENTRY_ESP + 8
    else:
        esp = ESP_AFTER_RET
    return {"calls": calls, "object": obj, "sub": sub, "registers": registers,
            "esp": esp, "below": bytes(below), "above": above_of(case, mutation),
            "guard": guard_of(case, mutation)}


def above_of(case, mutation):
    """The 0x20 bytes at the entry ESP: the return word and untouched pattern."""
    above = bytearray(pattern(STACK_WINDOW, case[3]))
    if mutation == "return_word_written":
        above[0:4] = dword(0)
    else:
        above[0:4] = dword(emu.RET_MAGIC)
    if mutation == "above_word_written":
        above[8:12] = dword(0)
    return bytes(above)


def guard_of(case, mutation):
    """The guard buffer, which the entry must leave alone."""
    guard = pattern(GUARD_SIZE, case[3])
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]
    return bytes(guard)


MUTATIONS = ("null_sub_runs_on", "guard_check_is_the_sub_flag", "guard_must_be_one",
             "enter_call_missing", "leave_call_missing",
             "enter_argument_is_the_sub", "object_flag_offset_is_not_124",
             "sub_flag_offset_is_not_2c", "object_flag_is_zero", "sub_flag_is_zero",
             "eax_is_not_the_leave_answer", "ecx_is_not_the_section",
             "edx_clobbered", "ebx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_clobbered", "ret_word_missing", "ret_word_is_the_enter_call",
             "ret_is_not_4",
             "above_word_written", "return_word_written", "object_written",
             "sub_written", "guard_written")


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
    """One emulator running the entry with the two section imports hooked and
    the object, the sub-object and the guard the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        # both are stdcall imports, so the slot handler answers and drops a word
        machine.slots[machine.r32(ENTER)] = ("EnterCriticalSection", self.on_enter)
        machine.slots[machine.r32(LEAVE)] = ("LeaveCriticalSection", self.on_leave)

    def on_enter(self, current):
        """EnterCriticalSection is stdcall on one word."""
        self.calls.append(("enter", (current.arg(0),),
                           current.r32(OBJECT + OBJECT_FLAG),
                           current.r32(SUB + SUB_FLAG)))
        return (ENTER_RETURN, 1)

    def on_leave(self, current):
        """LeaveCriticalSection is stdcall on one word."""
        self.calls.append(("leave", (current.arg(0),),
                           current.r32(OBJECT + OBJECT_FLAG),
                           current.r32(SUB + SUB_FLAG)))
        return (LEAVE_RETURN, 1)

    def run(self, case):
        """(the null object, the null field, the guard dword, the seed)."""
        machine = self.machine
        mu = machine.mu
        (object_null, sub_null, guard, seed) = case
        incoming = incoming_of(seed)
        self.calls = []
        mu.mem_write(OBJECT, object_of(case))
        mu.mem_write(SUB, sub_of(case))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, limit=CALL_LIMIT, ecx=incoming["ecx"],
                     edx=incoming["edx"],
                     regs=dict((name, incoming[name]) for name in ENTRY_REGISTERS)
                     | {"esi": 0 if object_null else OBJECT})
        return {"calls": tuple(self.calls),
                "object": bytes(mu.mem_read(OBJECT, OBJECT_SIZE)),
                "sub": bytes(mu.mem_read(SUB, SUB_SIZE)),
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
                return (f"case {number} FUN_{FUNC:08x} object_null={case[0]} "
                        f"sub_null={case[1]} guard=0x{case[2]:x} "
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
    main()