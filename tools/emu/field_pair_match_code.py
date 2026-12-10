# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00681510 of game.exe 1.14d, which answers 2 when either of two dwords of
an object equals one of its two stack arguments and 3 when neither does, against
a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python field_pair_match_code.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00681510

`FUN_00681510` is 33 bytes. `DumpBytes 0x681510 0x681540 16` on 2026-12-10:

    00681510: 55 8b ec 8b 48 0c 3b 4d 08 74 0d 8b 50 10 3b 55 0c b8 03 00 00 00
    00681526: 75 05 b8 02 00 00 00 5d c2 08 00 cc cc cc cc

    00681510  PUSH EBP
    00681511  MOV EBP,ESP
    00681513  MOV ECX,dword ptr [EAX + 0xc]
    00681516  CMP ECX,dword ptr [EBP + 0x8]
    00681519  JZ 0x00681528
    0068151b  MOV EDX,dword ptr [EAX + 0x10]
    0068151e  CMP EDX,dword ptr [EBP + 0xc]
    00681521  MOV EAX,0x3
    00681526  JNZ 0x0068152d
    00681528  MOV EAX,0x2
    0068152d  POP EBP
    0068152e  RET 0x8

So `EAX` is an object pointer and the two stack words are compared with its
`+0xc` and its `+0x10`. A match on either one answers 2, no match answers 3.
The second comparison is skipped once the first matches. `ECX` and `EDX` are not
put back: `ECX` always ends up holding `[EAX+0xc]`, and `EDX` holds `[EAX+0x10]`
only on the path that reaches it. `XrefsTo 0x681510` on 2026-12-10 lists no
reference, call or data, so nothing here says what the two fields hold.

There is no callee and no import, so the oracle runs the original code.

Observables: the answer, the registers at the return, the 0x20 bytes of the
object and the stack windows under and above the entry `ESP`.
`--mutation-check` plants one defect at a time in the model: the fields and the
test (`first_field_offset`, `second_field_offset`, `arg_offsets_swapped`,
`match_is_and`, `first_test_ignored`, `second_test_ignored`), the answer
(`answer_is_three_when_first`, `answer_is_two_when_neither`, `eax_is_zero`),
registers it would clobber (`ebp_not_restored`, `ecx_clobbered`,
`edx_clobbered`, `esi_clobbered`, `edi_clobbered`, `ebx_clobbered`), memory it
would write (`object_written`, `saved_ebp_missing`, `below_written`,
`above_written`) and an `ESP` off by four or by eight.

`d2d` has no counterpart of this comparison (not compared).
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
FUNC = 0x00681510
NAME = "field_pair_match_code"
FIRST = 0x0C                                 # the field compared with the first word
SECOND = 0x10                                # the field compared with the second
MATCH = 0x2
NO_MATCH = 0x3
OBJECT = emu.HEAP + 0xB000                   # the object EAX points at
STOCK = ((FUNC, "558bec8b480c3b4d08740d8b50103b550cb803000000"
                 "7505b8020000005dc20800", "body"),
         (FUNC + 33, "cc" * 15, "padding"))
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
OBJECT_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12                     # two stack words on entry
ESP_AFTER_RET = ENTRY_ESP + 12               # RET 0x8
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed, arg1, arg2):
    """The registers and the stack words the thunk is entered with; EAX is the
    object and the rest one distinct value each so a dropped one shows."""
    low = seed & 0xFFFF
    return {"eax": OBJECT, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low,
            "arg1": arg1, "arg2": arg2}


def object_of(seed, field_first, field_second):
    """The 0x20 bytes of the object as they go in, the two fields from the case
    so a match and a miss are both reachable."""
    block = bytearray(pattern(OBJECT_WINDOW, seed))
    block[FIRST:FIRST + 4] = dword(field_first)
    block[SECOND:SECOND + 4] = dword(field_second)
    return bytes(block)


def fields_of(seed, field_first, field_second, mutation):
    """The two dwords the model compares, at the offsets it reads."""
    block = object_of(seed, field_first, field_second)
    at_first = FIRST - 4 if mutation == "first_field_offset" else FIRST
    at_second = SECOND + 4 if mutation == "second_field_offset" else SECOND
    left = int.from_bytes(block[at_first:at_first + 4], "little")
    right = int.from_bytes(block[at_second:at_second + 4], "little")
    if mutation == "arg_offsets_swapped":
        left, right = right, left
    return left, right


def answer_of(seed, field_first, field_second, arg1, arg2, mutation):
    """The answer: 2 when either field matches its word, 3 when neither does."""
    (left, right) = fields_of(seed, field_first, field_second, mutation)
    words = (arg2, arg1) if mutation == "arg_offsets_swapped" else (arg1, arg2)
    hit_first = left == words[0]
    hit_second = right == words[1]
    if mutation == "first_test_ignored":
        hit_first = False
    if mutation == "second_test_ignored":
        hit_second = False
    if mutation == "match_is_and":
        either = hit_first and hit_second
    else:
        either = hit_first or hit_second
    if mutation == "answer_is_three_when_first" and hit_first:
        return NO_MATCH
    if mutation == "answer_is_two_when_neither" and not (hit_first or hit_second):
        return MATCH
    return MATCH if either else NO_MATCH


def fixed_cases():
    """(seed, field1, field2, arg1, arg2): five entry states, one matching the
    first field, one the second, one both and one neither."""
    return ((0, 0x11, 0x22, 0x11, 0x99), (1, 0x11, 0x22, 0x88, 0x22),
            (2, 0x11, 0x22, 0x88, 0x99), (3, 0x11, 0x22, 0x11, 0x22),
            (4, 0x00, 0x00, 0x00, 0x00))


def random_case(rng):
    """A seed and four words of its own."""
    return (rng.getrandbits(24), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32))


def model(case, mutation):
    """What the thunk should do, from the disassembly and the case inputs only:
    compare the two fields with the two words and answer 2 or 3."""
    (seed, field_first, field_second, arg1, arg2) = case
    incoming = incoming_of(seed, arg1, arg2)
    registers = {name: incoming[name] for name in REGISTERS}
    (left, right) = fields_of(seed, field_first, field_second, mutation)
    registers["eax"] = answer_of(seed, field_first, field_second, arg1, arg2, mutation)
    if mutation == "eax_is_zero":
        registers["eax"] = 0
    registers["ecx"] = left
    words = (arg2, arg1) if mutation == "arg_offsets_swapped" else (arg1, arg2)
    if mutation == "first_test_ignored":
        words = (0x7FFFFFF0, words[1])
    reached_second = left != words[0]
    registers["edx"] = right if reached_second else incoming["edx"]
    for name, mutation_name in (("ebp", "ebp_not_restored"), ("ecx", "ecx_clobbered"),
                                ("edx", "edx_clobbered"), ("esi", "esi_clobbered"),
                                ("edi", "edi_clobbered"), ("ebx", "ebx_clobbered")):
        if mutation == mutation_name:
            registers[name] = 0
    object_memory = pattern(OBJECT_WINDOW, seed) if mutation == "object_written" \
        else object_of(seed, field_first, field_second)
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[28:32] = dword(incoming["ebp"])
    if mutation == "saved_ebp_missing":
        below = bytearray(pattern(STACK_WINDOW, seed))
    below = bytes(below)
    above = (dword(emu.RET_MAGIC) + dword(arg1) + dword(arg2)
             + pattern(STACK_WINDOW, seed)[12:])
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP + 8
    if mutation == "esp_off_by_eight":
        esp = ENTRY_ESP + 4
    return {"answer": registers["eax"], "esp": esp, "object": object_memory,
            "below": below, "above": above, **registers}


OBSERVABLES = ("answer", "esp", "object", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("first_field_offset", "second_field_offset", "arg_offsets_swapped",
             "match_is_and", "first_test_ignored", "second_test_ignored",
             "answer_is_three_when_first", "answer_is_two_when_neither",
             "eax_is_zero", "ebp_not_restored", "ecx_clobbered", "edx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebx_clobbered", "object_written",
             "saved_ebp_missing", "below_written", "above_written",
             "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "object"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case refills the windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")

    def run(self, case):
        """(seed, arg1, arg2): run the thunk and read back what it left."""
        (seed, field_first, field_second, arg1, arg2) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed, arg1, arg2)
        mu.mem_write(OBJECT, object_of(seed, field_first, field_second))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, arg1, arg2, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"answer": mu.reg_read(UC_X86_REG_EAX),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "object": bytes(mu.mem_read(OBJECT, OBJECT_WINDOW)),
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
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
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