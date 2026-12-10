# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x5fe010 LRU usage getter of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python lru_usage_get.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005fe010

`FUN_005fe010` (79 bytes, 0x5fe010..0x5fe05e) is a cdecl on four stack words,
four output pointers, cleaned here by `ret 0x10`. It copies three words out of
the process-wide LRU cache at `0x88cae0` and answers a fourth through the last
pointer: how much of the cache's byte limit the cache has used, in hundredths.

    005fe010  PUSH EBP
    005fe011  MOV EBP,ESP
    005fe013  MOV EAX,dword ptr [EBP + 0x8]   ; the first output pointer
    005fe016  MOV ECX,dword ptr [0x0088cb18]
    005fe01c  MOV EDX,dword ptr [EBP + 0x10]  ; the third output pointer
    005fe01f  MOV dword ptr [EAX],ECX         ; *a1 = [0x88cb18]
    005fe021  MOV EAX,dword ptr [0x0088cb10]
    005fe026  MOV ECX,dword ptr [EBP + 0xc]   ; the second output pointer
    005fe029  MOV dword ptr [EDX],EAX         ; *a3 = [0x88cb10]
    005fe02b  MOV EDX,dword ptr [0x0088cb0c]
    005fe031  MOV dword ptr [ECX],EDX         ; *a2 = [0x88cb0c]
    005fe033  MOV ECX,dword ptr [0x0088cae4]  ; the byte limit
    005fe039  TEST ECX,ECX
    005fe03b  JZ 0x005fe052
    005fe03d  MOV EAX,dword ptr [0x0088cae8]  ; the bytes used
    005fe042  IMUL EAX,EAX,0x64               ; *100, wrapped at 32 bits
    005fe045  XOR EDX,EDX
    005fe047  DIV ECX                         ; unsigned, EAX the quotient
    005fe049  MOV ECX,dword ptr [EBP + 0x14]  ; the fourth output pointer
    005fe04c  MOV dword ptr [ECX],EAX
    005fe04e  POP EBP
    005fe04f  RET 0x10

    005fe052  MOV EDX,dword ptr [EBP + 0x14]
    005fe055  MOV dword ptr [EDX],0xffffffff  ; *a4 = -1
    005fe05b  POP EBP
    005fe05c  RET 0x10

The cache layout comes from the LRU rows of frontier-ring.md: `lru_init`
(`FUN_00609020`) keeps the byte limit at `+4` and the bytes used at `+8`, so
`[0x88cae4]` is the limit and `[0x88cae8]` the used bytes, and the fourth word
is `used * 100 / limit`. A limit of 0 answers -1 instead of dividing. The
product wraps at 32 bits because `IMUL` keeps the low half, and the divide is
unsigned, so the dividend `used * 100` is what the wrapper left. `DAT_0088cb18`
is the stack count `lru_cache_start` (`FUN_005fe120`) leaves at 2 and
`FUN_005fe060` (`clear_88cb0c`) clears together with `0x88cb0c`; the getter
reads them and writes nothing into the cache. `XrefsTo 0x5fe010` on
2026-12-10 lists `FUN_00477760` at `0x477779`. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught. Checks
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

FUNC = 0x5FE010
NAME = "lru_usage_get"
CACHE = 0x88CAE0                           # the process-wide LRU cache
G_LIMIT = 0x04                             # the byte limit inside the cache
G_USED = 0x08                              # the bytes used inside the cache
G_0C = 0x2C                                # DAT_0088cb0c, cleared by clear_88cb0c
G_10 = 0x30                                # DAT_0088cb10, cleared by clear_88cb0c
G_18 = 0x38                                # DAT_0088cb18, the stack count
WINDOW_SIZE = 0x40                         # 0x88cae0..0x88cb1f
SCALE = 100                                # IMUL EAX,EAX,0x64
OUTS = emu.HEAP + 0x500000                 # the four output buffers
OUT_SIZE = 0x40
OUT_COUNT = 4
GUARD = emu.HEAP + 0x40000                 # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"             # PUSH EBP, MOV EBP,ESP
                      "8b4508"             # MOV EAX,[EBP+0x8]
                      "8b0d18cb8800"       # MOV ECX,[0x88cb18]
                      "8b5510"             # MOV EDX,[EBP+0x10]
                      "8908"               # MOV [EAX],ECX
                      "a110cb8800"         # MOV EAX,[0x88cb10]
                      "8b4d0c"             # MOV ECX,[EBP+0xc]
                      "8902"               # MOV [EDX],EAX
                      "8b150ccb8800"       # MOV EDX,[0x88cb0c]
                      "8911"               # MOV [ECX],EDX
                      "8b0de4ca8800"       # MOV ECX,[0x88cae4]
                      "85c9"               # TEST ECX,ECX
                      "7415"               # JZ 0x5fe052
                      "a1e8ca8800"         # MOV EAX,[0x88cae8]
                      "6bc064"             # IMUL EAX,EAX,0x64
                      "33d2"               # XOR EDX,EDX
                      "f7f1"               # DIV ECX
                      "8b4d14"             # MOV ECX,[EBP+0x14]
                      "8901"               # MOV [ECX],EAX
                      "5d"                 # POP EBP
                      "c21000"             # RET 0x10
                      "8b5514"             # MOV EDX,[EBP+0x14]
                      "c702ffffffff"       # MOV dword ptr [EDX],-1
                      "5d"                 # POP EBP
                      "c21000")            # RET 0x10
assert len(STOCK) == 0x5FE05F - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
SIGN = 0x80000000
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 20                   # the return word plus four words
ESP_AFTER_RET = ENTRY_ESP + 4 + 16         # RET 0x10 pops the return and the words
ARG_FIRST = 4                              # ENTRY_ESP + 0x4, the first output
ARG_SECOND = 8
ARG_THIRD = 0xc
ARG_FOURTH = 0x10
SAVED_EBP = 0x1C                           # ENTRY_ESP - 0x4
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def s32(value):
    value &= MASK
    return value - (1 << 32) if value >= SIGN else value


def signed_quotient(value, divisor):
    """The truncating signed divide the entry does not do."""
    value, divisor = s32(value), s32(divisor)
    quotient = abs(value) // abs(divisor)
    return -quotient if (value < 0) != (divisor < 0) else quotient


def incoming_of(seed):
    """The seven registers the entry sees."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x0C0C0000 + low, "edx": 0x99990000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def out_at(case, index):
    """The buffer the entry writes through its (index + 1)-th argument."""
    (used, limit, word_0c, word_10, word_18, slots, seed) = case
    return OUTS + slots[index] * OUT_SIZE


def limit_is_zero(case, mutation):
    """The entry branches on the limit word alone."""
    (used, limit, word_0c, word_10, word_18, slots, seed) = case
    if mutation == "negative_limit_is_treated_as_zero":
        return s32(limit) <= 0
    return limit == 0


def product_of(case, mutation):
    """The 32-bit dividend: `IMUL EAX,EAX,0x64` keeps the low half."""
    (used, limit, word_0c, word_10, word_18, slots, seed) = case
    if mutation == "used_is_not_scaled":
        return used & MASK
    if mutation == "scale_is_ten":
        return (used * 10) & MASK
    if mutation == "product_is_not_wrapped":
        return used * SCALE
    return (used * SCALE) & MASK


def divisor_of(case, mutation):
    """The unsigned divisor `DIV ECX` runs on."""
    (used, limit, word_0c, word_10, word_18, slots, seed) = case
    divisor = (used if mutation == "divisor_is_the_used" else limit) & MASK
    return divisor if divisor else limit & MASK


def quotient_of(case, mutation):
    """(the quotient, the remainder) the divide leaves in `EAX` and `EDX`."""
    product = product_of(case, mutation)
    divisor = divisor_of(case, mutation)
    if mutation == "quotient_is_signed":
        return signed_quotient(product, divisor) & MASK, product % divisor
    remainder = product % divisor
    quotient = remainder if mutation == "quotient_is_the_remainder" \
        else product // divisor
    return quotient & MASK, remainder & MASK


def percent_of(case, mutation):
    """The word the entry leaves in the fourth buffer."""
    (used, limit, word_0c, word_10, word_18, slots, seed) = case
    if limit_is_zero(case, mutation):
        if mutation == "zero_limit_returns_zero":
            return 0
        if mutation == "zero_limit_writes_the_used":
            return used
        return MASK
    return quotient_of(case, mutation)[0]


def writes_of(case, mutation):
    """(buffer, word) in the order the entry performs the four stores."""
    (used, limit, word_0c, word_10, word_18, slots, seed) = case
    first, second, third = word_18, word_0c, word_10
    if mutation == "first_takes_word_10":
        first = word_10
    elif mutation == "first_takes_word_0c":
        first = word_0c
    elif mutation == "second_takes_word_18":
        second = word_18
    elif mutation == "third_takes_word_18":
        third = word_18
    if mutation == "second_and_third_are_swapped":
        second, third = third, second
    writes = [(slots[0], first), (slots[2], third), (slots[1], second),
              (slots[3], percent_of(case, mutation))]
    if mutation == "stores_are_reordered":
        writes[0], writes[1] = writes[1], writes[0]
    for index, name in ((0, "word_18_is_not_written"), (1, "word_0c_is_not_written"),
                        (2, "word_10_is_not_written"), (3, "percent_is_not_written")):
        if mutation == name:
            writes[index] = (writes[index][0], None)
    return writes


def model(case, mutation=None):
    """What the entry should leave: the seven registers, `ESP`, the output
    buffers, the cache window, the guard and the two stack windows."""
    (used, limit, word_0c, word_10, word_18, slots, seed) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    fourth = out_at(case, 3)
    if limit_is_zero(case, mutation):
        eax, ecx, edx = word_10, limit & MASK, fourth
    else:
        eax, edx = quotient_of(case, mutation)
        ecx = fourth
        if mutation == "remainder_is_dropped":
            edx = 0
        if mutation == "edx_keeps_the_incoming":
            edx = incoming["edx"]
    registers.update({"eax": eax & MASK, "ecx": ecx & MASK, "edx": edx & MASK})
    for name in REGISTERS:
        if mutation == f"{name}_clobbered":
            registers[name] = 0
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    above = bytearray(pattern(STACK_WINDOW, seed))
    if mutation == "return_word_written":
        above[0:4] = dword(0)
    else:
        above[0:4] = dword(emu.RET_MAGIC)
    for index, offset in enumerate((ARG_FIRST, ARG_SECOND, ARG_THIRD, ARG_FOURTH)):
        above[offset:offset + 4] = dword(out_at(case, index))
    if mutation == "argument_word_written":
        above[0x14:0x18] = dword(0)
    outs = bytearray(b"".join(pattern(OUT_SIZE, seed + slot)
                             for slot in range(OUT_COUNT)))
    for slot, word in writes_of(case, mutation):
        if word is not None:
            outs[slot * OUT_SIZE:slot * OUT_SIZE + 4] = dword(word)
    window = bytearray(pattern(WINDOW_SIZE, seed))
    for offset, word in ((G_LIMIT, limit), (G_USED, used), (G_0C, word_0c),
                         (G_10, word_10), (G_18, word_18)):
        window[offset:offset + 4] = dword(word)
    if mutation == "limit_word_written":
        window[G_LIMIT:G_LIMIT + 4] = dword(0)
    guard = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]
    esp = ENTRY_ESP + 4 if mutation == "ret_is_not_16" else ESP_AFTER_RET
    return {"registers": registers, "esp": esp, "outs": bytes(outs),
            "window": bytes(window), "guard": bytes(guard),
            "below": bytes(below), "above": bytes(above)}


MUTATIONS = ("zero_limit_returns_zero", "zero_limit_writes_the_used",
             "negative_limit_is_treated_as_zero", "used_is_not_scaled",
             "scale_is_ten", "product_is_not_wrapped", "divisor_is_the_used",
             "quotient_is_signed", "quotient_is_the_remainder",
             "remainder_is_dropped", "edx_keeps_the_incoming",
             "first_takes_word_10", "first_takes_word_0c", "second_takes_word_18",
             "third_takes_word_18", "second_and_third_are_swapped",
             "stores_are_reordered", "word_18_is_not_written",
             "word_0c_is_not_written", "word_10_is_not_written",
             "percent_is_not_written", "eax_clobbered", "ebx_clobbered",
             "ecx_clobbered", "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_clobbered", "saved_ebp_missing", "ret_is_not_16",
             "argument_word_written", "return_word_written",
             "limit_word_written", "guard_written")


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
    """One emulator running the entry with the cache window, the four output
    buffers and the guard the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")

    def run(self, case):
        """(the used bytes, the byte limit, the three cache words, which buffer
        slot each argument takes, the seed)."""
        machine = self.machine
        mu = machine.mu
        (used, limit, word_0c, word_10, word_18, slots, seed) = case
        incoming = incoming_of(seed)
        mu.mem_write(CACHE, pattern(WINDOW_SIZE, seed))
        for offset, word in ((G_LIMIT, limit), (G_USED, used), (G_0C, word_0c),
                             (G_10, word_10), (G_18, word_18)):
            machine.w32(CACHE + offset, word)
        for slot in range(OUT_COUNT):
            mu.mem_write(OUTS + slot * OUT_SIZE, pattern(OUT_SIZE, seed + slot))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, out_at(case, 0), out_at(case, 1), out_at(case, 2),
                     out_at(case, 3), limit=CALL_LIMIT, ecx=incoming["ecx"],
                     edx=incoming["edx"],
                     regs=dict((name, incoming[name])
                               for name in ENTRY_REGISTERS))
        return {"registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "outs": bytes(mu.mem_read(OUTS, OUT_SIZE * OUT_COUNT)),
                "window": bytes(mu.mem_read(CACHE, WINDOW_SIZE)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}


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
                return (f"case {number} FUN_{FUNC:08x} used={case[0]} "
                        f"limit={case[1]} slots={case[5]} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Five shapes: a zero limit, a limit of 1000, two arguments on one buffer,
    a used word whose product wraps and a limit with its sign bit set."""
    return [(0, 0, 0x11111111, 0x22222222, 0x33333333, (0, 1, 2, 3), 7),
            (12345, 1000, 0x0A0B0C0D, 0x1E1F2021, 2, (3, 2, 1, 0), 11),
            (1000, 1000, 0x40, 0x50, 0x60, (1, 1, 2, 2), 13),
            (MASK, 0x10000, 0x77, 0x88, 0x99, (2, 0, 3, 1), 17),
            (7, 0x80000000, 0x0F0F0F0F, 0xF0F0F0F0, 0x12345678, (0, 3, 0, 3), 19)]


def random_case(rng):
    """The two words of the ratio, the three cache words, the buffer slots and
    the seed."""
    used = rng.getrandbits(32)
    limit = rng.choice((0, 1, 2, 3, 8, 100, 1000, 0x10000, 0x7FFFFFFF, SIGN,
                        rng.getrandbits(32)))
    return (used, limit, rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), tuple(rng.randrange(OUT_COUNT) for _ in range(4)),
            rng.getrandbits(24))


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
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()