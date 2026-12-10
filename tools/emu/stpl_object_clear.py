# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x610020 object clear of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_object_clear.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00610020

`FUN_00610020` (40 bytes, 0x610020..0x610048) takes an object pointer in `ECX`,
hands it to `FUN_0060eb70` with the stack word 1, zeroes the dwords at `+0x10`
and `+0x24`, runs `FUN_0060f610` on the sub-object at `+0x14` and zeroes the
three dwords that sub-object starts with. `FUN_0060f610` is
`stpl_bucket_array_free`, the free of a `TSExplicitList<StringEntry>`;
`FUN_0060eb70` runs further on and is not traced here. Both are hooked, so what
this claims is the clear: which helper each field goes to, the five dwords it
zeroes, the registers it keeps and the frame it leaves.

    00610022  PUSH 0x1                       ; the stack word FUN_0060eb70 cleans
    00610024  MOV ESI,ECX
    00610026  CALL 0x0060eb70
    0061002d  MOV dword ptr [ESI + 0x10],EDI ; EDI is 0 from the XOR
    00610030  MOV dword ptr [ESI + 0x24],EDI
    00610033  ADD ESI,0x14
    00610036  MOV ECX,ESI
    00610038  CALL 0x0060f610
    0061003d  MOV dword ptr [ESI],EDI
    00610042  MOV dword ptr [ESI + 0x8],EDI
    00610047  RET                            ; the two pushes are the frame

`XrefsTo 0x610020` on 2026-12-09 lists one data reference at `0x6e62c0` and no
call, so the callers reach it through a pointer. The fixed cases walk five object
shapes; the random cases draw a random object block and incoming registers.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x610020
NAME = "stpl_object_clear"
FIRST = 0x60EB70                           # a helper the object is handed with 1
SECOND = 0x60F610                          # stpl_bucket_array_free, the list at +0x14
FIRST_ANSWER = 0x5A5A5A5A                  # what the first hook answers
SECOND_ANSWER = 0xA5A5A5A5                 # what the second hook answers, and what EAX keeps
OBJECT = 0x28                              # the dwords the entry touches, up to +0x24
FIELD = 0x10
OTHER = 0x24
SUB = 0x14
SUB_WORDS = 3                              # the dwords the sub-object starts with
ARG = 1                                    # the stack word FUN_0060eb70 is given
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = bytes.fromhex("56576a01"          # PUSH ESI, PUSH EDI, PUSH 0x1
                      "8bf1"              # MOV ESI,ECX
                      "e845ebffff")       # CALL FUN_0060eb70
TAIL_AT = FUNC + 0x25
TAIL = bytes.fromhex("5f5ec3")            # POP EDI, POP ESI, RET
MASK = 0xFFFFFFFF
EDGE = 0x10                               # the bytes read on either side of the object
WINDOW = 0x18                             # the frame the entry builds
CALL_LIMIT = 1_000_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                    # the return word; the entry takes no stack argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees: the object in ECX."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "ecx": 0x20000000 + seed, "edx": 0x30000000 + seed,
            "esi": 0x40000000 + seed, "edi": 0x10000000 + seed,
            "ebp": 0x7FFE0000 + seed}


def fixed_cases():
    """Five shapes: the object the entry is given with the incoming registers of
    five seeds."""
    return [(0x1234 + number, incoming_of(number + 1), number + 1)
            for number in range(5)]


def random_case(rng):
    """A random incoming register set."""
    seed = rng.getrandbits(8)
    return (0, incoming_of(seed), seed)


def resolve(rig, raw):
    """Attach the object block the entry is given."""
    (_, incoming, seed) = raw
    registers = dict(incoming)
    registers["ecx"] = rig.object              # the object the entry clears
    return (rig.object, registers, seed)


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case inputs only:
    the helpers it calls, the dwords it zeroes, the registers and the frame."""
    (object, incoming, seed) = case
    sub = SUB
    if mutation == "sub_offset_is_0x10":
        sub = 0x10
    words = SUB_WORDS
    if mutation == "sub_words_are_two":
        words = 2
    elif mutation == "sub_words_are_four":
        words = 4
    calls = []
    if mutation != "first_call_not_made":
        calls.append(("first", object, 0 if mutation == "first_call_arg_is_0" else ARG))
    if mutation != "second_call_not_made":
        calls.append(("second", object + sub, None))

    after = bytearray(pattern(OBJECT + 2 * EDGE, seed)[EDGE:EDGE + OBJECT])
    if mutation != "field_not_zeroed":
        after[FIELD:FIELD + 4] = dword(0)
    if mutation != "other_not_zeroed":
        after[OTHER:OTHER + 4] = dword(0)
    for index in range(words):
        after[sub + index * 4:sub + index * 4 + 4] = dword(0)
    observed = bytearray(pattern(OBJECT + 2 * EDGE, seed))
    observed[EDGE:EDGE + OBJECT] = after
    if mutation == "object_written_past":
        observed[EDGE + OBJECT:EDGE + OBJECT + 4] = dword(MASK)   # the first guard dword past the object

    kept = dict(incoming)
    kept["eax"] = incoming["eax"] if mutation == "eax_kept" else SECOND_ANSWER
    kept["ecx"] = object if mutation == "ecx_is_the_object" else (object + sub) & MASK
    for name in ("ebx", "esi", "edi", "ebp"):
        if mutation == name + "_not_kept":
            kept[name] = 0

    below = bytearray(pattern(WINDOW, seed))
    below[0x14:0x18] = dword(incoming["esi"])        # the PUSH ESI
    below[0x10:0x14] = dword(incoming["edi"])        # the PUSH EDI
    below[0x0C:0x10] = dword(FUNC + 0x1D)            # the return word the second CALL left
    below[0x08:0x0C] = dword(FUNC + 0x0B)            # the return word the first CALL left
    if mutation == "below_caller_written":
        below[0x00:0x04] = dword(MASK)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)                # the return word the CALL left
    if mutation == "above_caller_written":
        above[8:12] = dword(0)

    esp = ENTRY_ESP + 4                              # the RET pops the return word
    if mutation == "esp_off_by_four":
        esp -= 4

    whole = {"object": bytes(observed), "below": bytes(below), "above": bytes(above),
             "calls": calls, "esp": esp}
    whole.update(kept)
    return whole


OBSERVABLES = ("object", "below", "above", "calls", "esp") + REGISTERS

MUTATIONS = ("first_call_not_made", "second_call_not_made", "first_call_arg_is_0",
             "sub_offset_is_0x10", "sub_words_are_two", "sub_words_are_four",
             "field_not_zeroed", "other_not_zeroed", "eax_kept",
             "ecx_is_the_object", "object_written_past", "below_caller_written",
             "above_caller_written", "ebx_not_kept", "esi_not_kept",
             "edi_not_kept", "ebp_not_kept", "esp_off_by_four")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("object", "below", "above"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the two helpers hooked; each case re-rolls the object
    block and the sentinels around the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(STOCK_AT, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not start with the {len(STOCK)} bytes the oracle rebuilds")
        if bytes(machine.read(TAIL_AT, len(TAIL))) != TAIL:
            raise SystemExit(f"FUN_{FUNC:08x} does not end with the bytes the oracle rebuilds")
        self.seen = []
        machine.hook(FIRST, self.first_call, 1)
        machine.hook(SECOND, self.second_call, 0)
        self.object = machine.alloc(OBJECT + 2 * EDGE) + EDGE

    def first_call(self, machine):
        """Take the object and the stack word the entry hands over."""
        ecx = machine.mu.reg_read(x86_const.UC_X86_REG_ECX)
        self.seen.append(("first", ecx, machine.arg(0)))
        return FIRST_ANSWER

    def second_call(self, machine):
        """Take the sub-object the entry hands over."""
        self.seen.append(("second", machine.mu.reg_read(x86_const.UC_X86_REG_ECX), None))
        return SECOND_ANSWER

    def run(self, case):
        """(object, ...): write the object, call the entry and read back what it
        did."""
        (object, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen = []
        block = object - EDGE
        mu.mem_write(block, pattern(OBJECT + 2 * EDGE, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        machine.call(FUNC, limit=CALL_LIMIT, regs=dict(incoming))
        result = {"object": bytes(mu.mem_read(object - EDGE, OBJECT + 2 * EDGE)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "calls": list(self.seen),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = [resolve(rig, raw) for raw in fixed_cases()]
    cases.extend(resolve(rig, random_case(rng))
                 for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[2]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ENTRY_ESP + 4:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ENTRY_ESP + 4:08x}")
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()