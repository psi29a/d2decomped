# SPDX-License-Identifier: GPL-3.0-or-later
"""The news item pointer of game.exe 1.14d, against a model from its
disassembly.

Run: cd tools/emu && .venv/bin/python news_item_ptr.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051d2a0

`FUN_0051d2a0` (19 bytes, 0x51d2a0..0x51d2b2, no callees) is a thiscall with one
stack argument: it answers with the data pointer of the news array plus the
argument times the item size:

    0051d2a0  PUSH EBP
    0051d2a1  MOV EBP,ESP
    0051d2a3  MOV EAX,dword ptr [EBP + 0x8]   ; the argument
    0051d2a6  IMUL EAX,EAX,0x408              ; the item size
    0051d2ac  ADD EAX,dword ptr [ECX + 0x8]   ; the array's data pointer
    0051d2af  POP EBP
    0051d2b0  RET 0x4

The item size 0x408 and the data pointer at +8 of the array object are the pair
the rows of the array helpers already record: `news_array_resize` (0051d5d0)
moves items of 0x408 bytes, `news_array_clear` (0051d6a0) frees and zeroes +0,
+4 and +8, and `news_array_append` (0051d7a0) answers with the item count times
0x408 plus the data; `tools/emu/bnnews_array.py` covers that family. `XrefsTo 0x51d2a0` on
2026-12-09 lists no reference at all, code or data, so this block has no caller
in the image and the oracle claims the arithmetic only.

One stack argument means the entry `ESP` is `SP_INIT - 8`: the return word at
`[ESP]` and the argument at `[ESP + 4]`. The observables of a case are the
seven registers after the `RET 0x4` (the answer in `EAX`, `EBP` restored, the
others as they came in), the 32 bytes of the array object `ECX` points at, the
0x40 bytes below and at the entry `ESP`, a heap buffer that stays put and the
`ESP` the `RET 0x4` leaves.

The fixed cases walk twelve arguments (0, 1, the item size, a value that
overflows 32 bits once multiplied, the dword edges and mixed patterns) with
their own data word, registers and seed; the random cases draw any dword for the
argument and the data word. `--mutation-check` plants one defect at a time in
the model and requires each of them to be caught. Checks game.exe only: d2d has
no counterpart of this helper (not compared).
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

FUNC = 0x51D2A0
NAME = "news_item_ptr"
ITEM = 0x408                          # the item size the IMUL uses
DATA_FIELD = 0x8                      # the array field the ADD reads
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec8b450869c0080400000341085dc20400")
MASK = 0xFFFFFFFF
WINDOW = 0x40
OBJECT = 0x20                         # the bytes of the array object the case reads back
OBJECTS = 3
SCRATCH = 0x80
CALL_LIMIT = 100_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8               # the return word and the one stack argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ARGUMENTS = (0x00000000, 0x00000001, 0x00000408, 0x00400000, 0xFFFFFFFF,
             0x80000000, 0x7FFFFFFF, 0x01010101, 0x00110011, 0x55555555,
             0x00000002, 0x12345678)
DATA_WORDS = (0x10000000, 0x2A2A2A2A, 0xFFFFFFFF, 0x00000408, 0x0C0C0C0C,
              0x7FFFFFFF, 0x00400000, 0x33333333, 0x6B6B6B6B, 0x00000008,
              0x44444444, 0x12340000)


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(index, data):
    """Seven registers apart from the object in ECX."""
    return {"eax": (data ^ 0x5A5A5A5A ^ (index << 3)) & MASK,
            "ebx": 0x0C000000 + index, "ecx": 0,
            "edx": 0x60000000 + index, "esi": (data ^ 0x3C3C3C3C ^ index) & MASK,
            "edi": 0x10000000 + index, "ebp": 0x7FFE0000 + index}


def fixed_cases():
    """Twelve arguments against twelve data words, each with its own registers
    and seed."""
    cases = []
    for index, argument in enumerate(ARGUMENTS):
        data = DATA_WORDS[index]
        cases.append((argument, data, incoming_of(index, data), index + 5))
    return cases


def random_case(rng):
    """A random argument, data word and registers."""
    argument = rng.choice(ARGUMENTS) if rng.randrange(4) == 0 else rng.getrandbits(32)
    data = rng.choice(DATA_WORDS) if rng.randrange(4) == 0 else rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    incoming["ecx"] = 0
    return (argument, data, incoming, rng.getrandbits(8))


def resolve(rig, raw):
    """Point the case at one of the object buffers, in ECX."""
    (argument, data, incoming, seed) = raw
    return (argument, data, dict(incoming, ecx=rig.object_of(seed)), seed)


def answer_of(argument, data, mutation=None):
    """The EAX the function should leave."""
    answer = (argument * ITEM + data) & MASK
    if mutation == "answer_is_argument":
        answer = argument
    elif mutation == "answer_is_data":
        answer = data
    elif mutation == "item_size_is_0x400":
        answer = (argument * 0x400 + data) & MASK
    elif mutation == "item_size_is_0x410":
        answer = (argument * 0x410 + data) & MASK
    elif mutation == "item_size_is_one":
        answer = (argument + data) & MASK
    elif mutation == "multiplies_before_add":
        answer = (argument + data * ITEM) & MASK
    elif mutation == "answer_is_unsigned_low":
        answer = (argument * ITEM) & MASK
    elif mutation == "answer_is_word":
        answer &= 0xFFFF
    return answer


def model(case, mutation=None):
    (argument, data, incoming, seed) = case
    kept = dict(incoming)
    kept["eax"] = answer_of(argument, data, mutation)
    if mutation == "ebp_not_restored":
        kept["ebp"] = 0
    elif mutation == "ebx_clobbered":
        kept["ebx"] = 0
    elif mutation == "edx_clobbered":
        kept["edx"] = 0
    elif mutation == "esi_clobbered":
        kept["esi"] = 0
    elif mutation == "edi_clobbered":
        kept["edi"] = 0

    object_bytes = bytearray(pattern(OBJECT, seed))
    object_bytes[DATA_FIELD:DATA_FIELD + 4] = dword(data)
    clean = bytes(pattern(OBJECT, seed))
    if mutation == "object_data_missing":
        object_bytes[DATA_FIELD:DATA_FIELD + 4] = clean[DATA_FIELD:DATA_FIELD + 4]
    elif mutation == "object_data_zeroed":
        object_bytes[DATA_FIELD:DATA_FIELD + 4] = dword(0)
    elif mutation == "object_data_high_byte_missing":
        object_bytes[DATA_FIELD + 3] = clean[DATA_FIELD + 3]
    elif mutation == "object_count_field_written":
        object_bytes[4:8] = dword(argument)
    elif mutation == "object_capacity_field_written":
        object_bytes[0xC:0x10] = dword(argument)

    below = bytearray(pattern(WINDOW, seed))
    below[WINDOW - 4:WINDOW] = dword(incoming["ebp"])   # PUSH EBP lands here
    if mutation == "below_ebp_not_pushed":
        below[WINDOW - 4:WINDOW] = pattern(WINDOW, seed)[WINDOW - 4:WINDOW]
    elif mutation == "below_argument_written":
        below[WINDOW - 8:WINDOW - 4] = dword(argument)
    elif mutation == "below_written":
        below[0:4] = dword(argument)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    above[4:8] = dword(argument)       # the argument the caller pushed
    if mutation == "above_caller_written":
        above[8:12] = dword(argument)

    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]

    esp = ENTRY_ESP + 8                # the RET 0x4 pops the return word and the argument
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    result = {"object": bytes(object_bytes), "below": bytes(below),
              "above": bytes(above), "scratch": scratch, "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("object", "below", "above", "scratch", "esp") + REGISTERS

MUTATIONS = ("answer_is_argument", "answer_is_data", "item_size_is_0x400",
             "item_size_is_0x410", "item_size_is_one", "multiplies_before_add",
             "answer_is_unsigned_low", "answer_is_word",
             "ebp_not_restored", "ebx_clobbered", "edx_clobbered",
             "esi_clobbered", "edi_clobbered", "object_data_missing",
             "object_data_zeroed", "object_data_high_byte_missing",
             "object_count_field_written", "object_capacity_field_written",
             "below_ebp_not_pushed", "below_argument_written", "below_written",
             "above_caller_written",
             "heap_written", "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("object", "below", "above", "scratch"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case re-rolls the argument, the data word, the
    registers and the sentinels around the object."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.objects = [machine.alloc(OBJECT) for _ in range(OBJECTS)]
        self.scratch = machine.alloc(SCRATCH)

    def object_of(self, index):
        """The address of the object buffer a case points ECX at."""
        return self.objects[index % OBJECTS]

    def run(self, case):
        """(argument, data, incoming, seed): set the state, call the function
        with the object in ECX and the argument on the stack, and return what it
        did and left behind."""
        (argument, data, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        for index, address in enumerate(self.objects):
            mu.mem_write(address, pattern(OBJECT, (seed + 3 + index) & 0x7F))
        own = bytearray(pattern(OBJECT, seed))
        own[DATA_FIELD:DATA_FIELD + 4] = dword(data)
        mu.mem_write(self.object_of(seed), bytes(own))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.call(FUNC, argument, limit=CALL_LIMIT, regs=dict(incoming))
        result = {"object": bytes(mu.mem_read(self.object_of(seed), OBJECT)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "scratch": bytes(mu.mem_read(self.scratch, SCRATCH)),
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
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ENTRY_ESP + 8:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ENTRY_ESP + 8:08x}")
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


if __name__ == "__main__":
    main()
