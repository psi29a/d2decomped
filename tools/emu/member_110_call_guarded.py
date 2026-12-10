# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x6bc860 guarded call of game.exe 1.14d, against a model transcribed
from its disassembly.

Run: cd tools/emu && .venv/bin/python member_110_call_guarded.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006bc860

`FUN_006bc860` (49 bytes, 0x6bc860..0x6bc890) takes three stack words and
returns with `RET 0xc`. It reads the first into `EAX` and gives up with -1 when
that word is null, when `[EAX+0x110]` is null, or when the dword at that field
is 0; the give-up path is `OR EAX,0xffffffff` at `0x6bc88a`, which lands on
-1 from either a null word or a null field because a non-null word ORed with
`0xffffffff` is -1 too. On the way through it takes the word at `[EBP+0x10]`
with `MOVZX` (so the high half of that word is dropped), the second stack word
into `EDX`, pushes the zero-extended word and calls `FUN_006bc030`, which takes
the field in `ECX`, `EDX` and the one word, and ends on `RET 0x4` (its
epilogue at `0x6bc07e` pops `ESI`, `EBX`, `EBP` and cleans the word).

    006bc860  PUSH EBP
    006bc861  MOV EBP,ESP
    006bc863  MOV EAX,dword ptr [EBP + 0x8]   ; the object
    006bc866  TEST EAX,EAX
    006bc868  JZ 0x006bc88a
    006bc86a  MOV ECX,dword ptr [EAX + 0x110]
    006bc870  TEST ECX,ECX
    006bc872  JZ 0x006bc88a
    006bc874  CMP dword ptr [ECX],0x0
    006bc877  JZ 0x006bc88a
    006bc879  MOVZX EAX,word ptr [EBP + 0x10] ; the third word, low half only
    006bc87d  MOV EDX,dword ptr [EBP + 0xc]   ; the second word
    006bc880  PUSH EAX
    006bc881  CALL 0x006bc030
    006bc886  POP EBP
    006bc887  RET 0xc
    006bc88a  OR EAX,0xffffffff               ; -1
    006bc88d  POP EBP
    006bc88e  RET 0xc

`FUN_006bc030` is hooked, so what this claims is which of the three tests stop
the call, the three things the call is handed, the -1 the give-up path returns
and the `ECX` each path leaves, the registers, the ESP and the two stack
windows. `XrefsTo 0x6bc860` on 2026-12-10 lists the one call at `0x6bc9d8`,
inside `FUN_006bc8a0`. The fixed cases walk the three give-up shapes and two
ways through, one of them with garbage in the high half of the third word; the
random cases draw an object, a field, a gate, the two words and a seed at
random. `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught. Checks game.exe only.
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

FUNC = 0x6BC860
NAME = "member_110_call_guarded"
FIELD_OFFSET = 0x110                        # the field the object carries
GUARD = 0x6BC030                            # takes the field, EDX and one word
GUARD_ANSWER = 0x0000CAFE                   # what the hooked guard returns
CALL_RETURN = 0x006BC886                    # the word the CALL to the guard leaves
OBJECT = emu.HEAP + 0x20000                 # the object the first word may name
OBJECT_WINDOW = 0x140
FIELD = emu.HEAP + 0x40000                  # what the field may point at
FIELD_WINDOW = 0x40
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"             # PUSH EBP, MOV EBP,ESP
                      "8b4508"             # MOV EAX,[EBP+0x8]
                      "85c0"               # TEST EAX,EAX
                      "7420"               # JZ 0x6bc88a
                      "8b8810010000"       # MOV ECX,[EAX+0x110]
                      "85c9"               # TEST ECX,ECX
                      "7416"               # JZ 0x6bc88a
                      "833900"             # CMP dword ptr [ECX],0
                      "7411"               # JZ 0x6bc88a
                      "0fb74510"           # MOVZX EAX,word ptr [EBP+0x10]
                      "8b550c"             # MOV EDX,[EBP+0xc]
                      "50"                 # PUSH EAX
                      "e8aaf7ffff"         # CALL FUN_006BC030
                      "5d"                 # POP EBP
                      "c20c00"             # RET 0xc
                      "83c8ff"             # OR EAX,0xffffffff
                      "5d"                 # POP EBP
                      "c20c00")            # RET 0xc
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 16                    # the return word and the three stack words
ESP_AFTER_RET = ENTRY_ESP + 0x10            # the return word, then RET 0xc
EBP_OF = ENTRY_ESP - 4                     # after PUSH EBP
SAVED_EBP = 28                             # the PUSH EBP word, at ENTRY_ESP - 4
PUSHED_INDEX = 24                          # the pushed word, at ENTRY_ESP - 8
RETURN_INDEX = 20                          # the CALL return, at ENTRY_ESP - 0xc
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Fatal(Exception):
    """Raised when the entry does not reach its return."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees: one value each, the arguments on the stack."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """Eight shapes: the null object, the null field, a zero gate, three ways
    through (one with garbage in the high half of the third word) and the two
    shapes that isolate the first two tests."""
    return [
        (0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 1),
        (OBJECT, 0x00000000, 0x00000000, 0x00000011, 0x00000022, 2),
        (OBJECT, FIELD, 0x00000000, 0x00000033, 0x00000044, 3),
        (OBJECT, FIELD, 0x00000001, 0x00000055, 0x00000066, 4),
        (OBJECT, FIELD, 0x00001234, 0x00000077, 0x12345678, 5),
        (OBJECT, 0x00000000, 0x00000001, 0x00000099, 0x000000AA, 6),
        (0x00000000, FIELD, 0x00000001, 0x000000BB, 0x000000CC, 7),
        (OBJECT, FIELD, 0xFFFFFFFF, 0x00000000, 0x0000FFFF, 8),
    ]


def random_case(rng):
    """An object, a field, a gate, the two words and a seed."""
    object_arg = OBJECT if rng.getrandbits(1) else 0
    field = FIELD if rng.getrandbits(1) else 0
    gate = rng.choice((0, 1, rng.getrandbits(32)))
    return (object_arg, field, gate, rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(24))


def object_of(field, seed):
    """The 0x140 bytes the object comes with: a pattern, then the field."""
    block = bytearray(pattern(OBJECT_WINDOW, seed))
    block[FIELD_OFFSET:FIELD_OFFSET + 4] = dword(field)
    return bytes(block)


def model(case, mutation=None):
    """What the entry should leave: the call it makes or skips, the seven
    registers, the ESP and the two stack windows."""
    (object_arg, field, gate, second, third, seed) = case
    incoming = incoming_of(seed)
    stop_object = object_arg == 0
    stop_field = field == 0
    stop_gate = gate == 0
    if mutation == "null_object_test_missing":
        stop_object = False
    elif mutation == "field_test_missing":
        stop_field = False
    elif mutation == "gate_test_missing":
        stop_gate = False
    elif mutation == "gate_test_inverted":
        stop_gate = not stop_gate
    stopped = stop_object or stop_field or stop_gate
    if mutation == "answer_is_zero":
        answer = 0
    else:
        answer = 0xFFFFFFFF
    if stopped:
        calls = []
        registers = dict(incoming)
        registers["eax"] = answer
        if mutation == "eax_not_cleared":
            registers["eax"] = incoming["eax"]
        if stop_object:
            registers["ecx"] = incoming["ecx"]
        else:
            registers["ecx"] = field
        if mutation == "ecx_kept_on_field_path":
            registers["ecx"] = incoming["ecx"]
        pushed = None
        returned = None
    else:
        calls = [("guarded", (field if mutation != "guarded_ecx_is_object" else object_arg,
                              second if mutation != "guarded_edx_is_zero" else 0,
                              (third & 0xFFFF) if mutation != "guarded_word_is_full"
                              else third))]
        if mutation == "guarded_word_is_byte":
            calls = [("guarded", (field, second, third & 0xFF))]
        if mutation == "guarded_not_called":
            calls = []
        registers = dict(incoming)
        registers["eax"] = GUARD_ANSWER
        registers["ecx"] = field
        registers["edx"] = second
        pushed = third & 0xFFFF
        returned = CALL_RETURN
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "edx_clobbered":
        registers["edx"] = 0
    if mutation == "esi_clobbered":
        registers["esi"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = EBP_OF
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if pushed is not None:
        below[PUSHED_INDEX:PUSHED_INDEX + 4] = dword(pushed)
    if returned is not None:
        below[RETURN_INDEX:RETURN_INDEX + 4] = dword(returned)
    if mutation == "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = pattern(STACK_WINDOW, seed)[SAVED_EBP:
                                                                     SAVED_EBP + 4]
    if mutation == "pushed_word_missing":
        below[PUSHED_INDEX:PUSHED_INDEX + 4] = pattern(STACK_WINDOW, seed)[PUSHED_INDEX:
                                                                          PUSHED_INDEX + 4]
    if mutation == "call_return_missing":
        below[RETURN_INDEX:RETURN_INDEX + 4] = pattern(STACK_WINDOW, seed)[RETURN_INDEX:
                                                                          RETURN_INDEX + 4]
    if mutation == "below_written":
        below[0:4] = dword(0)
    above = (dword(emu.RET_MAGIC) + dword(object_arg) + dword(second) + dword(third)
             + pattern(STACK_WINDOW, seed)[16:])
    if mutation == "above_written":
        above = dword(0) + above[4:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ESP_AFTER_RET - 4
    elif mutation == "esp_off_by_eight":
        esp = ESP_AFTER_RET - 8
    bundle = {"calls": tuple(calls), "esp": esp, "below": bytes(below),
              "above": bytes(above)}
    bundle.update(registers)
    return bundle


MUTATIONS = ("null_object_test_missing", "field_test_missing",
             "gate_test_missing", "gate_test_inverted", "answer_is_zero",
             "eax_not_cleared",
             "ecx_kept_on_field_path", "guarded_not_called",
             "guarded_ecx_is_object", "guarded_edx_is_zero",
             "guarded_word_is_full", "guarded_word_is_byte", "ebx_clobbered",
             "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_not_restored", "saved_ebp_missing", "pushed_word_missing",
             "call_return_missing", "below_written", "above_written",
             "esp_off_by_four", "esp_off_by_eight")


def hexcalls(calls):
    """The call log with its words in hex, so a failure line stays readable."""
    return "(" + ", ".join(f"('{name}', ({', '.join(f'0x{v:08x}' for v in words)}))"
                           for name, words in calls) + ")"


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "calls":
        return f"got={hexcalls(got)} want={hexcalls(want)}"
    if key in ("below", "above"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the guard hooked; each case refills the blocks."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        machine.hook(GUARD, self.on_guard, 1)

    def on_guard(self, current):
        """FUN_006BC030: the field in ECX, EDX and the one stack word."""
        self.calls.append(("guarded", (current.mu.reg_read(UC_X86_REG_ECX),
                                       current.mu.reg_read(UC_X86_REG_EDX),
                                       current.arg(0))))
        return GUARD_ANSWER

    def run(self, case):
        """(object, field, gate, second, third, seed): run the entry."""
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case[5])
        self.calls = []
        if case[0]:
            mu.mem_write(OBJECT, object_of(case[1], case[5]))
        if case[1]:
            block = bytearray(pattern(FIELD_WINDOW, case[5]))
            block[0:4] = dword(case[2])
            mu.mem_write(FIELD, bytes(block))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, case[5]))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, case[5]))
        machine.call(FUNC, case[0], case[3], case[4], limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"calls": tuple(self.calls),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                             STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                                                      "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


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
        for key in ("calls", "esp", "below", "above") + REGISTERS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[5]:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{got['eip']:08x}")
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