# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x5262f0 word-key lookup of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python object_word_key_lookup.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005262f0

`FUN_005262f0` (47 bytes, 0x5262f0..0x52631f) takes the object in `ECX`, reads
no stack word and returns on a bare `RET`. It builds a security-cookie frame
(`PUSH EBP`, `MOV EBP,ESP`, `SUB ESP,0xc`, the cookie global `DAT_00749de0`
XOR `EBP` stored at `[EBP-0x4]`), pushes the object pointer, and writes the low
stack slot with the word at `[ECX]` (`MOV CX,[ECX]` / `MOV EAX,ESP` /
`MOV [EAX],CX`), so the high half of the slot keeps the object address it was
pushed with. `LEA EAX,[EBP-0xc]` hands the lookup `FUN_00526190` a pointer to
the local below the cookie, with the object still in `ECX`; that callee reads a
stack word with `MOVZX ESI,word ptr [EBP+0x8]` and keeps `EAX` in `EDI`. Then
`[EBP-0x4]` XOR `EBP` recovers that cookie global into `ECX` for
`FUN_00681a48` (`__security_check_cookie`, crt.md), and `MOV ESP,EBP` /
`POP EBP` / `RET` leave the frame. The cookie global reads 0xbb40e64e from the
image this oracle runs.

    005262f6  MOV EAX,[0x00749de0]        ; the cookie
    005262fb  XOR EAX,EBP
    005262fd  MOV dword ptr [EBP - 0x4],EAX
    00526300  PUSH ECX                    ; the object, its high half stays
    00526301  MOV CX,word ptr [ECX]       ; the word of the object
    00526304  MOV EAX,ESP
    00526306  MOV word ptr [EAX],CX       ; the low half of the pushed slot
    00526309  LEA EAX,[EBP - 0xc]         ; the local the lookup writes
    0052630c  CALL 0x00526190
    00526311  MOV ECX,dword ptr [EBP - 0x4]
    00526314  XOR ECX,EBP
    00526316  CALL 0x00681a48             ; __security_check_cookie
    0052631b  MOV ESP,EBP
    0052631d  POP EBP
    0052631e  RET

Both callees are hooked, so what this claims is the frame, the word the lookup
is handed and the high half it keeps, the pointer it is given, the cookie
value the check runs on (the global the slot was built from) and the two call
return words the frame keeps at 0x526311 and 0x52631b. The pushed slot itself
is only readable through that first call: the check's return word lands on it
once the lookup is gone.
`MOV ESP,EBP` resets the frame, so the cleanup the real lookup does is not
observable here and the hook pops one word anyway.
`XrefsTo 0x5262f0` on 2026-12-10 lists no reference, call or data. The
fixed cases walk four object words, among them 0 and 0xffff; the random cases
draw a word at random. `--mutation-check` plants one defect at a time in the
model and requires each of them to be caught. Checks game.exe only.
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

FUNC = 0x5262F0
NAME = "object_word_key_lookup"
COOKIE_SLOT = 0x749DE0                    # DAT_00749de0, the security cookie
LOOKUP = 0x526190                         # reads a stack word, keeps EAX in EDI
CHECK = 0x681A48                          # __security_check_cookie (crt.md)
LOOKUP_ANSWER = 0x0000CAFE                # what the hooked lookup returns
CHECK_ANSWER = 0x0000FACE                 # what the hooked check returns
OBJECT = emu.HEAP + 0x20000               # the object ECX names
OBJECT_WINDOW = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"            # PUSH EBP, MOV EBP,ESP
                      "83ec0c"            # SUB ESP,0xc
                      "a1e09d7400"        # MOV EAX,[0x749de0]
                      "33c5"              # XOR EAX,EBP
                      "8945fc"            # MOV [EBP-4],EAX
                      "51"                # PUSH ECX
                      "668b09"            # MOV CX,[ECX]
                      "8bc4"              # MOV EAX,ESP
                      "668908"            # MOV [EAX],CX
                      "8d45f4"            # LEA EAX,[EBP-0xc]
                      "e87ffeffff"        # CALL FUN_00526190
                      "8b4dfc"            # MOV ECX,[EBP-4]
                      "33cd"              # XOR ECX,EBP
                      "e82db71500"        # CALL FUN_00681a48
                      "8be5"              # MOV ESP,EBP
                      "5dc3")             # POP EBP, RET
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                   # no stack word on entry
ESP_AFTER_RET = ENTRY_ESP + 4             # the return word, then a bare RET
EBP_OF = ENTRY_ESP - 4                    # after PUSH EBP
SAVED_EBP = 28                            # the PUSH EBP word, at ENTRY_ESP - 4
COOKIE_INDEX = 24                         # [EBP-4], at ENTRY_ESP - 8
LOOKUP_RETURN_INDEX = 8                    # the lookup call return, ENTRY_ESP - 0x18
CHECK_RETURN_INDEX = 12                   # the check call return, ENTRY_ESP - 0x14
LOOKUP_RETURN = 0x00526311                # the word the CALL to the lookup leaves
CHECK_RETURN = 0x0052631B                 # the word the CALL to the check leaves
OUT_LOCAL = ENTRY_ESP - 0x10              # EBP-0xc, the pointer the lookup gets
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Fatal(Exception):
    """Raised when the entry does not reach its return."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def word(value):
    return struct.pack("<H", value & 0xFFFF)


def incoming_of(seed):
    """The registers the entry sees: the object in ECX, the rest one value each."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": OBJECT,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """Four object words: 0, 1, 0x8000 and 0xffff."""
    return [(value, number + 1) for number, value in enumerate((0, 1, 0x8000, 0xFFFF))]


def random_case(rng):
    """A word at random and a seed for the block pattern."""
    return (rng.getrandbits(16), rng.getrandbits(24))


def object_of(word_value, seed):
    """The 0x20 bytes the object comes with: a pattern, then the word read."""
    block = bytearray(pattern(OBJECT_WINDOW, seed))
    block[0:2] = word(word_value)
    return bytes(block)


def model(case, mutation=None, cookie=0):
    """What the entry should leave: the calls it makes, the seven registers, the
    ESP and the two stack windows."""
    (key, seed) = case
    incoming = incoming_of(seed)
    stored = cookie ^ EBP_OF
    if mutation == "slot_cookie_raw":
        stored = cookie
    if mutation == "check_gets_stored":
        check_value = stored
    else:
        check_value = cookie
    slot = (OBJECT & 0xFFFF0000) | key
    if mutation == "key_slot_full_word":
        slot = key
    elif mutation == "key_slot_is_object":
        slot = OBJECT
    calls = [("lookup", (slot, OUT_LOCAL if mutation != "out_local_is_8"
                         else EBP_OF - 8)),
             ("check", (check_value,))]
    if mutation == "check_not_called":
        calls = calls[:1]
    registers = dict(incoming)
    registers["eax"] = (LOOKUP_ANSWER if mutation == "check_not_called"
                        else CHECK_ANSWER)
    registers["ecx"] = cookie
    if mutation == "check_value_is_key":
        registers["ecx"] = key
    if mutation == "eax_clobbered":
        registers["eax"] = 0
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
    below[COOKIE_INDEX:COOKIE_INDEX + 4] = dword(stored)
    below[LOOKUP_RETURN_INDEX:LOOKUP_RETURN_INDEX + 4] = dword(LOOKUP_RETURN)
    below[CHECK_RETURN_INDEX:CHECK_RETURN_INDEX + 4] = dword(CHECK_RETURN)
    if mutation == "lookup_return_missing":
        below[LOOKUP_RETURN_INDEX:LOOKUP_RETURN_INDEX + 4] = pattern(
            STACK_WINDOW, seed)[LOOKUP_RETURN_INDEX:LOOKUP_RETURN_INDEX + 4]
    if mutation == "check_return_missing":
        below[CHECK_RETURN_INDEX:CHECK_RETURN_INDEX + 4] = pattern(
            STACK_WINDOW, seed)[CHECK_RETURN_INDEX:CHECK_RETURN_INDEX + 4]
    if mutation == "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = pattern(STACK_WINDOW, seed)[SAVED_EBP:
                                                                     SAVED_EBP + 4]
    if mutation == "below_written":
        below[0:4] = dword(0)
    above = dword(emu.RET_MAGIC) + pattern(STACK_WINDOW, seed)[4:]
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


MUTATIONS = ("key_slot_full_word", "key_slot_is_object", "out_local_is_8",
             "slot_cookie_raw", "check_gets_stored", "lookup_return_missing",
             "check_return_missing",
             "check_not_called", "check_value_is_key", "eax_clobbered",
             "ebx_clobbered", "edx_clobbered", "esi_clobbered",
             "edi_clobbered", "ebp_not_restored", "saved_ebp_missing",
             "below_written", "above_written", "esp_off_by_four",
             "esp_off_by_eight")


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
    """One emulator with both callees hooked; each case refills the object."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.cookie = machine.r32(COOKIE_SLOT)     # DAT_00749de0 as the image holds it
        self.calls = []
        machine.hook(LOOKUP, self.on_lookup, 1)
        machine.hook(CHECK, self.on_check, 0)

    def on_lookup(self, current):
        """FUN_00526190: the stack word and the out pointer EAX names."""
        self.calls.append(("lookup", (current.arg(0),
                                      current.mu.reg_read(UC_X86_REG_EAX))))
        return LOOKUP_ANSWER

    def on_check(self, current):
        """FUN_00681a48: the cookie value it runs on."""
        self.calls.append(("check", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return CHECK_ANSWER

    def run(self, case):
        """(the object word, the seed): run the entry and read back what it left."""
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case[1])
        self.calls = []
        mu.mem_write(OBJECT, object_of(case[0], case[1]))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, case[1]))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, case[1]))
        machine.call(FUNC, limit=CALL_LIMIT,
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
        want = model(case, mutation, rig.cookie)
        for key in ("calls", "esp", "below", "above") + REGISTERS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[1]:08x} {key}: "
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