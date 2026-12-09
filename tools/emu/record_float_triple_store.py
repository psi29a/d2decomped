# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x61c360 float triple store of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python record_float_triple_store.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0061c360

`FUN_0061c360` (48 bytes, 0x61c360..0x61c38d) takes five words on the stack: a
record pointer, then four output pointers. It moves the record into `ECX`, calls
`FUN_0061aa60` with it, then copies three floats out of that answer with the x87
and stores a zero dword in the last slot. `FUN_0061aa60` tests `ECX`, runs an
assert path on null and otherwise answers `[ECX+4]` on a bare `RET`, so it takes
no stack word; the oracle hooks it, so what this claims is the word the entry
hands over, which float lands in which slot, the zero store and the frame it
leaves.

    0061c363  MOV ECX,dword ptr [EBP + 0x8]    ; the record becomes ECX
    0061c366  CALL 0x0061aa60
    0061c36b  FLD float ptr [EAX + 0x1c]
    0061c36e  MOV ECX,dword ptr [EBP + 0xc]    ; the first output pointer
    0061c371  MOV EDX,dword ptr [EBP + 0x10]   ; the second
    0061c374  FSTP float ptr [ECX]
    0061c376  FLD float ptr [EAX + 0x20]
    0061c379  MOV ECX,dword ptr [EBP + 0x18]   ; the fourth
    0061c37c  FSTP float ptr [EDX]
    0061c37e  FLD float ptr [EAX + 0x24]
    0061c381  MOV EAX,dword ptr [EBP + 0x14]   ; the third
    0061c384  FSTP float ptr [EAX]
    0061c386  MOV dword ptr [ECX],0x0
    0061c38c  POP EBP
    0061c38d  RET 0x14

`XrefsTo 0x61c360` on 2026-12-09 lists no reference at all. The fixed cases walk
six shapes; the random cases draw the record, the three floats (finite float32
values, which the x87 copies back unchanged) and the four output pointers at
random. `--mutation-check` plants one defect at a time in the model and requires
each of them to be caught. Checks game.exe only.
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

FUNC = 0x61C360
NAME = "record_float_triple_store"
CALLEE = 0x61AA60                          # answers [ECX+4] on a bare RET
CALL_RET = FUNC + 0x0B                     # 0x61c36b, the word the CALL leaves
BLOCK = 0x40                               # the block the answer points into
ANSWER_OFF = 8                             # where inside it the answer sits
FLOAT_OFFS = (0x1C, 0x20, 0x24)            # the three floats read of the answer
ARGC = 5                                   # record + four output pointers
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = bytes.fromhex("558bec"             # PUSH EBP, MOV EBP,ESP
                      "8b4d08"             # MOV ECX,[EBP+0x8]
                      "e8f5e6ffff")        # CALL FUN_0061aa60
TAIL_AT = FUNC + 0x26
TAIL = bytes.fromhex("c70100000000"       # MOV dword ptr [ECX],0x0
                     "5dc21400")           # POP EBP, RET 0x14
MASK = 0xFFFFFFFF
BELOW = 0x10                               # the frame the entry builds
ABOVE = 0x20                               # the return word and the five arguments
SLOT = 8                                   # one output slot: four written, four kept
CALL_LIMIT = 1_000_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)       # the return word and five stack arguments
ESP_AFTER_RET = ENTRY_ESP + 4 * (1 + ARGC)  # the RET 0x14 pops all six words
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def finite_bits(rng=None, bits=None):
    """A float32 bit pattern that is finite; the x87 stores it back unchanged."""
    if bits is None:
        bits = rng.getrandbits(32)
        if (bits >> 23) & 0xFF in (0x00, 0xFF):
            bits &= ~(0xFF << 23)
            bits |= 0x40 << 23
    return bits & MASK


def incoming_of(seed):
    """The registers the entry sees."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "ecx": 0x20000000 + seed, "edx": 0x30000000 + seed,
            "esi": 0x40000000 + seed, "edi": 0x10000000 + seed,
            "ebp": 0x7FFE0000 + seed}


def fixed_cases():
    """Six shapes: 1.0/-2.5/pi, a zero float, the largest finite float and three
    ordinary ones."""
    rows = ((0x11223344, (0x3F800000, 0xC0200000, 0x40490FDB)),
            (0x55667788, (0x00000000, 0x00000000, 0x00000000)),
            (0x80000000, (0x7F7FFFFF, 0xFF7FFFFF, 0x00800000)),
            (MASK, (0x3F000000, 0xC1200000, 0x42C80000)),
            (0x7FFFFFFF, (0x00000001, 0x7F7FFFFE, 0xC0A00000)),
            (0x0F0F0F0F, (0x4B700000, 0xCB700000, 0x3E4CCCCD)))
    return [(record, incoming_of(seed), floats, seed)
            for seed, (record, floats) in enumerate(rows, start=1)]


def random_case(rng):
    """A random record, three finite floats and a random seed."""
    seed = rng.getrandbits(8)
    record = rng.getrandbits(32)
    floats = tuple(finite_bits(rng) for _ in range(3))
    return (record, incoming_of(seed), floats, seed)


def resolve(rig, raw):
    """Attach the four output slots the entry will be handed."""
    (record, incoming, floats, seed) = raw
    return (record, dict(incoming), floats, seed, tuple(rig.slots))


class Rig:
    """One emulator with the callee hooked; each case re-rolls the answer block,
    the four output slots and the sentinels around the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(STOCK_AT, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not start with the {len(STOCK)} bytes the oracle rebuilds")
        if bytes(machine.read(TAIL_AT, len(TAIL))) != TAIL:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the bytes the oracle rebuilds")
        self.seen = []
        machine.hook(CALLEE, self.on_callee, 0)
        self.block = machine.alloc(BLOCK)
        self.slots = [machine.alloc(SLOT) for _ in range(4)]

    def on_callee(self, machine):
        """Record the word the entry moved into ECX."""
        self.seen.append(("call", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.answer

    def run(self, case):
        """Fill the answer block and the output slots, call the entry and read
        back what it did."""
        (record, incoming, floats, seed, slots) = case
        machine = self.machine
        mu = machine.mu
        self.seen, self.answer = [], self.block + ANSWER_OFF
        block = bytearray(pattern(BLOCK, seed))
        for index, offset in enumerate(FLOAT_OFFS):
            struct.pack_into("<I", block, ANSWER_OFF + offset, floats[index])
        mu.mem_write(self.block, bytes(block))
        for slot in self.slots:
            mu.mem_write(slot, pattern(SLOT, seed))
        mu.mem_write(ENTRY_ESP - BELOW, pattern(BELOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(ABOVE, (seed + 1) & 0x7F))
        machine.call(FUNC, record, self.slots[0], self.slots[1], self.slots[2],
                     self.slots[3], ecx=incoming["ecx"], edx=incoming["edx"],
                     regs={"eax": incoming["eax"], "ebx": incoming["ebx"],
                           "esi": incoming["esi"], "edi": incoming["edi"],
                           "ebp": incoming["ebp"]}, limit=CALL_LIMIT)
        result = {"calls": tuple(self.seen),
                  "below": bytes(mu.mem_read(ENTRY_ESP - BELOW, BELOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, ABOVE)),
                  "block": bytes(mu.mem_read(self.block, BLOCK)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        for index, slot in enumerate(self.slots):
            result[f"out{index + 1}"] = bytes(mu.mem_read(slot, SLOT))
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def slot_image(value, seed):
    """One output slot as it should look afterwards: the written word then the
    pattern the case put in the kept half."""
    return dword(value) + pattern(SLOT, seed)[4:]


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case inputs only:
    the word it hands over, which float lands in which slot, the zero store and
    the frame."""
    (record, incoming, floats, seed, slots) = case
    block = bytearray(pattern(BLOCK, seed))
    for index, offset in enumerate(FLOAT_OFFS):
        struct.pack_into("<I", block, ANSWER_OFF + offset, floats[index])

    def read_at(offset):
        return struct.unpack_from("<I", block, ANSWER_OFF + offset)[0]

    lands = [floats[0], floats[1], floats[2]]
    if mutation == "first_is_second":
        lands[0] = floats[1]
    elif mutation == "first_is_third":
        lands[0] = floats[2]
    elif mutation == "second_is_third":
        lands[1] = floats[2]
    elif mutation == "third_is_first":
        lands[2] = floats[0]
    elif mutation == "first_from_plus_18":
        lands[0] = read_at(0x18)
    elif mutation == "second_from_plus_24":
        lands[1] = read_at(0x24)
    elif mutation == "third_from_plus_2c":
        lands[2] = read_at(0x2C)

    zero = 0
    if mutation == "zero_word_missing":
        zero = None
    elif mutation == "zero_word_is_one":
        zero = 1
    elif mutation == "zero_word_is_esi":
        zero = incoming["esi"]

    calls = [] if mutation == "call_not_made" else [("call", 0 if mutation == "record_is_zero" else record)]

    below = bytearray(pattern(BELOW, seed))
    below[0x0C:0x10] = dword(incoming["ebp"])            # the PUSH EBP
    below[0x08:0x0C] = dword(FUNC + 0x0F if mutation == "return_word_wrong" else CALL_RET)
    if mutation == "below_caller_written":
        below[0x00:0x04] = dword(MASK)

    above = bytearray(pattern(ABOVE, (seed + 1) & 0x7F))
    above[0x00:0x04] = dword(emu.RET_MAGIC)              # the return word the CALL left
    for index, value in enumerate((record,) + slots):    # the five stack arguments
        above[0x04 + 4 * index:0x08 + 4 * index] = dword(value)
    if mutation == "above_caller_written":
        above[0x18:0x1C] = dword(0)

    kept = dict(incoming)
    # At the return EAX holds the third output pointer, ECX the fourth and EDX
    # the second.
    kept["eax"] = 0 if mutation == "eax_is_zero" else slots[2]
    kept["ecx"] = record if mutation == "ecx_is_the_record" else (0 if mutation == "record_is_zero" else slots[3])
    kept["edx"] = slots[1]
    if mutation == "edx_is_the_fourth":
        kept["edx"] = slots[3]
    for name in ("ebx", "esi", "edi"):
        if mutation == name + "_is_zero":
            kept[name] = 0
    if mutation == "ebp_not_restored":
        kept["ebp"] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    whole = {"calls": tuple(calls), "below": bytes(below), "above": bytes(above),
             "block": bytes(block), "esp": esp}
    for index in range(3):
        whole[f"out{index + 1}"] = slot_image(lands[index], seed)
    whole["out4"] = pattern(SLOT, seed) if zero is None else slot_image(zero, seed)
    whole.update(kept)
    return whole


OBSERVABLES = ("calls", "below", "above", "block", "out1", "out2", "out3", "out4",
               "esp", "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("call_not_made", "record_is_zero", "ecx_is_the_record", "eax_is_zero",
             "first_is_second", "first_is_third", "second_is_third", "third_is_first",
             "first_from_plus_18", "second_from_plus_24", "third_from_plus_2c",
             "zero_word_missing", "zero_word_is_one", "zero_word_is_esi",
             "return_word_wrong", "ebx_is_zero", "edx_is_the_fourth", "esi_is_zero",
             "edi_is_zero", "ebp_not_restored", "esp_off_by_four", "esp_off_by_eight",
             "below_caller_written", "above_caller_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "block", "out1", "out2", "out3", "out4"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "calls":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"{key}[{index}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[3]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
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
