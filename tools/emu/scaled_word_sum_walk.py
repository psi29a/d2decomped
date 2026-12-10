# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x5225e0 scaled word sum walk of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python scaled_word_sum_walk.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005225e0

`FUN_005225e0` (98 bytes, 0x5225e0..0x522641) is fastcall with a count in
`ECX` and three stack words -- the array it reads, the array it writes and a
running word -- with `EDX` a scale, and it leaves on `RET 0xc`.

    005225e0  PUSH EBP
    005225e1  MOV EBP,ESP
    005225e3  PUSH ECX
    005225e4  PUSH EBX
    005225e5  MOV EBX,[EBP+0xc]          ; the array it writes
    005225e8  PUSH ESI
    005225e9  MOV ESI,ECX                ; the count
    005225eb  PUSH EDI
    005225ec  MOV EDI,[EBP+0x8]          ; the array it reads
    005225ef  LEA EAX,[ESI*4]
    005225f6  ADD EDI,EAX                ; read cursor past the top
    005225f8  ADD EBX,EAX                ; write cursor past the top
    005225fa  TEST ESI,ESI
    005225fc  MOV [EBP-0x4],EDX          ; the scale, spilled once
    005225ff  JBE 0x522636               ; a zero count leaves at once
    00522601  MOV EDX,[EBP-0x4]
    00522604  MOV ECX,[EDI-0x4]          ; the word below the read cursor
    00522607  XOR EAX,EAX
    00522609  PUSH EAX
    0052260a  PUSH EDX
    0052260b  SUB EDI,0x4
    0052260e  PUSH EAX
    0052260f  PUSH ECX
    00522610  SUB ESI,0x1
    00522613  CALL 0x684c60              ; the word times the scale, EDX:EAX
    00522618  XOR ECX,ECX
    0052261a  ADD EAX,[EBP+0x10]         ; plus the running word
    0052261d  ADC EDX,ECX                ; the high half plus the carry
    0052261f  SUB EBX,0x4
    00522622  TEST ESI,ESI
    00522624  MOV [EBX],EAX              ; the sum out at the write cursor
    00522626  MOV [EBP+0x10],EDX         ; the carry becomes the running word
    00522629  JA 0x522601
    0052262b  POP EDI
    0052262c  POP ESI
    0052262d  MOV EAX,EDX                ; the last carry is the answer
    0052262f  POP EBX
    00522630  MOV ESP,EBP
    00522632  POP EBP
    00522633  RET 0xc
    00522636  MOV EAX,[EBP+0x10]         ; a zero count answers its word
    00522639  POP EDI
    0052263a  POP ESI
    0052263b  POP EBX
    0052263c  MOV ESP,EBP
    0052263e  POP EBP
    0052263f  RET 0xc

Both cursors start past the top of their array and step by 4 before each read
or write, so round `n` of the walk takes the word at index `count - 1 - n` of
the array read and puts the sum at index `count - 1 - n` of the array written.
The scale is spilled into the saved-`ECX` slot at `[EBP-0x4]` and reloaded at
the top of every round, where the product call overwrites `EDX` with the high
half of its answer: the running word at `[EBP+0x10]` is added to the product's
low half, and the `ADC` adds the carry of that sum to the product's high half,
which becomes the running word of the round after. The product is
`FUN_00684c60`, which `tools/emu/timer_now.py` on 2026-12-10 reads as the CRT's
64-bit arithmetic helper taking four words and answering `EDX:EAX` through
`ret 0x10`; the walk hands it the word, a zero, the scale and a zero. The count
is unsigned here: `JBE` after `TEST ESI,ESI` leaves only on a zero count.

`XrefsTo 0x5225e0` on 2026-12-10 lists one call, `FUN_00522ae0` at `0x522b47`,
which enters with `ECX = 4`, both arrays on the same four-dword local at
`[EBP-0x48]` and `EDX = 5`, then hands that local to `FUN_00522980`
(`nibble_round_mix`) at `0x522b57`.

The four words of the product sit at `ESP - 0x10`..`ESP - 0x1c` with its return
address at `ESP - 0x20`, and the epilogue's `MOV ESP,EBP` drops the frame, so
the only words the entry cleans are its own return address and the three
arguments. The observables are the ordered product calls with their four words,
the seven registers, `ESP`, the 0x18 bytes at and the 0x20 bytes below the
entry `ESP`, both arrays and a guard buffer. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught. Checks
game.exe only.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

import unicorn.x86_const as unicorn_const
from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x5225E0
NAME = "scaled_word_sum_walk"
MULTIPLY = 0x684C60                         # the 64-bit arithmetic helper
COUNT_LIMIT = 8                             # the longest walk the cases run
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000

SOURCE = emu.HEAP + 0x50000                 # the array the fixed cases read
SOURCE_TWO = emu.HEAP + 0x51000             # the second array
DEST = emu.HEAP + 0x60000                   # the array the fixed cases write
DEST_TWO = emu.HEAP + 0x61000               # the second array
GUARD = emu.HEAP + 0x70000                  # a buffer the entry must not touch
BLOCK = 0x40                                # one array in the runs

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4 * (1 + 3)           # the return word and three words
STACK_WINDOW = 0x18                         # the entry words and a little past
BELOW_BASE = ENTRY_ESP - 0x48               # under the deepest word of a round
BELOW_SIZE = 0x20
ESP_AFTER_RET = ENTRY_ESP + 4 + 4 * 3

REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

STOCK = bytes.fromhex("55"                                    # PUSH EBP
                      "8bec"                                  # MOV EBP,ESP
                      "51"                                    # PUSH ECX
                      "53"                                    # PUSH EBX
                      "8b5d0c"                                # MOV EBX,[EBP+0xc]
                      "56"                                    # PUSH ESI
                      "8bf1"                                  # MOV ESI,ECX
                      "57"                                    # PUSH EDI
                      "8b7d08"                                # MOV EDI,[EBP+0x8]
                      "8d04b500000000"                        # LEA EAX,[ESI*4+0x0]
                      "03f8"                                  # ADD EDI,EAX
                      "03d8"                                  # ADD EBX,EAX
                      "85f6"                                  # TEST ESI,ESI
                      "8955fc"                                # MOV [EBP-0x4],EDX
                      "7635"                                  # JBE 0x522636
                      "8b55fc"                                # MOV EDX,[EBP-0x4]
                      "8b4ffc"                                # MOV ECX,[EDI-0x4]
                      "33c0"                                  # XOR EAX,EAX
                      "50"                                    # PUSH EAX
                      "52"                                    # PUSH EDX
                      "83ef04"                                # SUB EDI,0x4
                      "50"                                    # PUSH EAX
                      "51"                                    # PUSH ECX
                      "83ee01"                                # SUB ESI,0x1
                      "e848261600"                            # CALL 0x684c60
                      "33c9"                                  # XOR ECX,ECX
                      "034510"                                # ADD EAX,[EBP+0x10]
                      "13d1"                                  # ADC EDX,ECX
                      "83eb04"                                # SUB EBX,0x4
                      "85f6"                                  # TEST ESI,ESI
                      "8903"                                  # MOV [EBX],EAX
                      "895510"                                # MOV [EBP+0x10],EDX
                      "77d6"                                  # JA 0x522601
                      "5f"                                    # POP EDI
                      "5e"                                    # POP ESI
                      "8bc2"                                  # MOV EAX,EDX
                      "5b"                                    # POP EBX
                      "8be5"                                  # MOV ESP,EBP
                      "5d"                                    # POP EBP
                      "c20c00"                                # RET 0xc
                      "8b4510"                                # MOV EAX,[EBP+0x10]
                      "5f"                                    # POP EDI
                      "5e"                                    # POP ESI
                      "5b"                                    # POP EBX
                      "8be5"                                  # MOV ESP,EBP
                      "5d"                                    # POP EBP
                      "c20c00"                               )  # RET 0xc
assert len(STOCK) == 0x522642 - FUNC, f"STOCK is {len(STOCK)} bytes"

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def pattern(size, seed):
    """A buffer with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def words_of(words):
    """The dwords of a case as the bytes the entry reads them from."""
    return b"".join(dword(word) for word in words)


def incoming_of(case):
    """The registers the entry sees: ECX the count, EDX the scale."""
    seed = case[0]
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": case[1], "edx": case[4],
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def product_of(case, step, mutation):
    """The answer the helper gives on a round, under a mutation."""
    low, high = case[6][step]
    if mutation == "product_words_are_swapped":
        low, high = high, low
    if mutation == "product_is_dropped":
        low = high = 0
    return low, high


def word_at(words, index, mutation):
    """The dword the walk reads at an index of the array it reads."""
    if mutation == "word_read_one_below":
        index -= 1
    if mutation == "word_read_is_zero" or index < 0:
        return 0
    return words[index]


SOURCE_ZERO_WORDS = ()
SOURCE_ONE_WORD = (0x00000005,)
SOURCE_FOUR_WORDS = (0x00000001, 0x00000002, 0x00000003, 0x00000004)
SOURCE_EIGHT_WORDS = tuple(0x10 + 0x10 * step for step in range(COUNT_LIMIT))
SOURCE_THREE_WORDS = (0x000000f0, 0x0000000a, 0x00000001)
SOURCE_TWO_WORDS = (0x000000ff, 0x7FFFFFFF)


def fixed_cases():
    """Handful of walks: no word, one, the caller's four, the longest, a carry
    and a wrapping product."""
    return [
        (0x11, 0, SOURCE, DEST, 5, 0x2A, (), SOURCE_ZERO_WORDS),
        (0x22, 1, SOURCE, DEST, 5, 0x2A, ((0x00000019, 0x00000000),),
         SOURCE_ONE_WORD),
        (0x33, 4, SOURCE_TWO, DEST_TWO, 5, 0x00,
         ((0x0000000a, 0x00000000), (0x00000014, 0x00000000),
          (0x0000001e, 0x00000001), (0x00000028, 0x00000000)),
         SOURCE_FOUR_WORDS),
        (0x44, COUNT_LIMIT, SOURCE, DEST, 0x100, 0x01,
         tuple((0x1000 + 0x10 * step, 0x2000 + step)
               for step in range(COUNT_LIMIT)), SOURCE_EIGHT_WORDS),
        (0x55, 3, SOURCE_TWO, DEST, 7, 0x55,
         ((MASK - 0x10, 0x00000002), (0x00000001, 0x00000000),
          (MASK, 0x00000000)), SOURCE_THREE_WORDS),
        (0x66, 2, SOURCE, DEST_TWO, 1, 0xFFFFFFFF,
         ((0x00000000, 0x00000000), (MASK, MASK)), SOURCE_TWO_WORDS),
    ]


def random_case(rng):
    """A random count, arrays, scale, running word, products and words."""
    count = rng.randrange(0, COUNT_LIMIT + 1)
    seed = rng.randrange(1, 1 << 24)
    source_at = SOURCE if rng.randrange(2) else SOURCE_TWO
    dest_at = DEST if rng.randrange(2) else DEST_TWO
    scale = rng.choice((0, 1, 5, 7, 0x100, rng.randrange(1, 1 << 24)))
    running = rng.choice((0, 1, 0x2A, MASK, rng.randrange(1 << 32)))
    products = tuple((rng.randrange(1 << 32), rng.randrange(1 << 32))
                     for _ in range(count))
    words = tuple(rng.randrange(1 << 32) for _ in range(count))
    return (seed, count, source_at, dest_at, scale, running, products, words)


MUTATIONS = (
    "running_word_not_read",
    "carry_dropped",
    "dest_is_the_product",
    "write_cursor_walks_up",
    "read_cursor_walks_up",
    "zero_count_returns_zero",
    "answer_is_the_running_word",
    "answer_is_the_product",
    "carry_not_written_back",
    "product_words_are_swapped",
    "product_is_dropped",
    "word_read_one_below",
    "word_read_is_zero",
    "scale_is_the_running_word",
)


def model(case, mutation=None):
    """What the walk leaves: the product calls, the registers, ESP, the stack
    window around the entry ESP, both arrays and the guard."""
    (seed, count, source_at, dest_at, scale, running_seed, products,
     words) = case
    incoming = incoming_of(case)
    running = running_seed
    if mutation == "running_word_not_read":
        running = 0
    carry = scale
    calls = []
    dest = bytearray(pattern(BLOCK, seed))
    for step in range(count):
        read_index = count - 1 - step
        write_index = read_index
        if mutation == "read_cursor_walks_up":
            read_index = step
        if mutation == "write_cursor_walks_up":
            write_index = step
        word = word_at(words, read_index, mutation)
        low, high = product_of(case, step, mutation)
        scale_arg = scale
        if mutation == "scale_is_the_running_word":
            scale_arg = running
        calls.append((word, 0, scale_arg, 0))
        total = (low + running) & MASK
        carry = (high + (1 if low + running > MASK else 0)) & MASK
        if mutation == "carry_dropped":
            carry = high & MASK
        if mutation == "dest_is_the_product":
            total = low & MASK
        dest[write_index * 4:write_index * 4 + 4] = dword(total)
        running = carry
        if mutation == "carry_not_written_back":
            running = running_seed
    if count:
        answer = out_edx = slot = carry
    else:
        answer = slot = running_seed
        out_edx = scale
    if mutation == "zero_count_returns_zero" and not count:
        answer = 0
    if mutation == "answer_is_the_running_word":
        answer = running_seed
    if mutation == "answer_is_the_product":
        answer = products[-1][0] if products else 0
    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = dword(emu.RET_MAGIC)
    above[4:8] = dword(source_at)
    above[8:12] = dword(dest_at)
    above[12:16] = dword(slot)
    source = bytearray(words_of(words))
    source.extend(pattern(BLOCK, seed)[len(source):])
    registers = {"eax": answer & MASK, "ebx": incoming["ebx"], "ecx": 0,
                 "edx": out_edx & MASK, "esi": incoming["esi"],
                 "edi": incoming["edi"], "ebp": incoming["ebp"]}
    return {"calls": tuple(calls),
            "registers": registers,
            "esp": ESP_AFTER_RET,
            "above": bytes(above),
            "below": pattern(BELOW_SIZE, seed),
            "source": bytes(source),
            "dest": bytes(dest),
            "guard": pattern(BLOCK, seed)}


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if isinstance(got, tuple) and isinstance(want, tuple):
        return f"got={got!r} want={want!r}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    for index in range(min(len(got), len(want))):
        if got[index] != want[index]:
            return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                    f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
    return f"length got={len(got)} want={len(want)}"


class Rig:
    """One emulator with the arithmetic helper replaced."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.answers = ()
        machine.hook(MULTIPLY, self.on_multiply, 4)

    def on_multiply(self, current):
        """The product stand-in: the four words it is entered with, then the
        answer this case names for the round."""
        self.calls.append(tuple(current.arg(index) for index in range(4)))
        low, high = self.answers[len(self.calls) - 1]
        current.mu.reg_write(UC_X86_REG_EDX, high)
        return low

    def run(self, case):
        """(the seed, the count, the array read, the array written, the scale,
        the running word, the products, the words)."""
        machine = self.machine
        mu = machine.mu
        (seed, count, source_at, dest_at, _, running, _, words) = case
        for at in (SOURCE, SOURCE_TWO, DEST, DEST_TWO, GUARD):
            mu.mem_write(at, pattern(BLOCK, seed))
        mu.mem_write(source_at, words_of(words))
        mu.mem_write(BELOW_BASE, pattern(BELOW_SIZE, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        self.calls = []
        self.answers = case[6]
        machine.call(FUNC, source_at, dest_at, running, limit=CALL_LIMIT,
                     regs=incoming_of(case))
        return {"calls": tuple(self.calls),
                "registers": dict(
                    (name, mu.reg_read(getattr(unicorn_const,
                                               "UC_X86_REG_" + name.upper())))
                    for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "below": bytes(mu.mem_read(BELOW_BASE, BELOW_SIZE)),
                "source": bytes(mu.mem_read(source_at, BLOCK)),
                "dest": bytes(mu.mem_read(dest_at, BLOCK)),
                "guard": bytes(mu.mem_read(GUARD, BLOCK))}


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:08x} "
                        f"count={case[1]} read=0x{case[2]:08x} "
                        f"write=0x{case[3]:08x} scale=0x{case[4]:08x} "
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