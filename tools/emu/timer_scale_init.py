# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x411210 timer scale init of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python timer_scale_init.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00411210

`FUN_00411210` (99 bytes, 0x411210..0x411272) takes no stack word and leaves
on a bare `RET`.

    00411210  PUSH EBP
    00411211  MOV EBP,ESP
    00411213  SUB ESP,0x8
    00411216  PUSH ESI
    00411217  PUSH EDI
    00411218  LEA EAX,[EBP + -0x8]
    0041121b  PUSH EAX
    0041121c  CALL dword ptr [0x006cc254]
    00411222  MOV ESI,dword ptr [EBP + -0x4]
    00411225  MOV EDI,dword ptr [EBP + -0x8]
    00411228  PUSH 0x0
    0041122a  PUSH 0x3e8
    0041122f  PUSH ESI
    00411230  PUSH EDI
    00411231  CALL 0x00684240
    00411236  PUSH 0x0
    00411238  PUSH 0xf4240
    0041123d  PUSH ESI
    0041123e  PUSH EDI
    0041123f  MOV [0x0075e89c],EAX
    00411244  CALL 0x00684240
    00411249  PUSH 0x18000
    0041124e  PUSH 0x0
    00411250  PUSH 0x75e8a0
    00411255  MOV [0x0075e898],EAX
    0041125a  CALL 0x00681ef0
    0041125f  ADD ESP,0xc
    00411262  CALL dword ptr [0x006cc260]
    00411268  POP EDI
    00411269  MOV [0x007768a0],EAX
    0041126e  POP ESI
    0041126f  MOV ESP,EBP
    00411271  POP EBP
    00411272  RET

The body is a start-up scale-and-clear. `CALL dword ptr [0x6cc254]` is
`QueryPerformanceFrequency`, which the stub table names; it takes one pointer
and cleans that word itself (no `ADD ESP` follows the call), so the counter
frequency lands in the `SUB ESP,0x8` slot at `[EBP-0x8]` (low) and `[EBP-0x4]`
(high). `ESI` and `EDI` then hold those two halves and each is divided by a
fixed divisor through `FUN_00684240` (the CRT 64-bit divide, four words: the
dividend low and high, then the divisor low and high, `ret 0x10`) -- first by
`0x3e8` (1000), whose low answer goes to `DAT_0075e89c`, then by `0xf4240`
(1000000), whose low answer goes to `DAT_0075e898`. Note the order of the two
stores: the 1000-scale answer is the one at the higher address. `FUN_00681ef0`
is the CRT `memset`, called with the three words `0x75e8a0`, `0` and `0x18000`
and cleaned here by `ADD ESP,0xc`; that block ends exactly at `DAT_007768a0`
(`0x75e8a0 + 0x18000`). `CALL dword ptr [0x6cc260]` is `GetTickCount`, which
takes no word, and its answer is stored at `DAT_007768a0` after `POP EDI` --
so the tick the entry leaves is the one written after the block is cleared.
`XrefsTo 0x411210` on 2026-12-10 lists the one call at `0x408e4a`, inside
`FUN_00408ce0` (`error_system_init`).

The frame: `PUSH EBP` puts the saved frame at `ENTRY_ESP - 4`, `SUB ESP,0x8`
leaves the two frequency halves at `[EBP-0x8]`/`[EBP-0x4]`, and the two
register pushes reach `EBP - 0x10`. Each callee call pushes its return word
one word lower: the divide's four arguments put its return word at `EBP - 0x24`,
the deepest word the entry writes; `memset`, with three stack arguments, leaves
its return word at `EBP - 0x20`, and the `GetTickCount` call's return word is at
`EBP - 0x14`. The 0x20-byte stack window below the entry is placed under that as
an untouched guard: it ends at ENTRY_ESP - 0x2c, below the deepest word the entry
writes (ENTRY_ESP - 0x28).

The observables are the four calls with their words, the two scale globals,
the tick global, the whole 0x18000-byte block, a guard below the block (the
two scale globals and the word before them), a guard above it, the seven
registers, `ESP`, the words at the entry `ESP` and an untouched guard below
the deepest frame word. `--mutation-check`
plants one defect at a time in the model and requires each of them to be
caught. Checks game.exe only.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

import unicorn.x86_const as unicorn_const
from unicorn.x86_const import (UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

FUNC = 0x411210
NAME = "timer_scale_init"
QUERY_FREQUENCY = "QueryPerformanceFrequency"      # one pointer word, cleans it
GET_TICK = "GetTickCount"                          # no word
DIVIDE = 0x684240                                  # the CRT 64-bit divide, ret 0x10
MEMSET = 0x681EF0                                  # the CRT memset, the caller cleans
SCALE_ONE = 0x3E8                                  # the first divisor
SCALE_TWO = 0xF4240                                # the second divisor
MASK = 0xFFFFFFFF
CALL_LIMIT = 4000

GLOBAL_HZ = 0x75E898                               # DAT_0075e898, the 1000000 answer
GLOBAL_KHZ = 0x75E89C                              # DAT_0075e89c, the 1000 answer
BLOCK_AT = 0x75E8A0                                # DAT_0075e8a0
BLOCK_SIZE = 0x18000                               # the cleared block
GLOBAL_TICK = 0x7768A0                             # DAT_007768a0
GUARD_LOW_AT = 0x75E890                            # two words under the scale globals
GUARD_LOW_SIZE = 0x08
GUARD_HIGH_AT = GLOBAL_TICK + 4                    # four words over the tick global
GUARD_HIGH_SIZE = 0x10
SEEDED = 0x0C0DEBAD                                # what the three globals hold on entry

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                            # the return word alone
FRAME_EBP = ENTRY_ESP - 4                          # PUSH EBP
STACK_WINDOW = 0x10
BELOW_BASE = FRAME_EBP - 0x48                      # an untouched guard below the deepest frame word
BELOW_SIZE = 0x20
ESP_AFTER_RET = ENTRY_ESP + 4

FREQUENCY_LOCAL = FRAME_EBP - 8                    # LEA EAX,[EBP-0x8]

REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

STOCK = bytes.fromhex("55"                                    # PUSH EBP
                      "8bec"                                  # MOV EBP,ESP
                      "83ec08"                                # SUB ESP,0x8
                      "56"                                    # PUSH ESI
                      "57"                                    # PUSH EDI
                      "8d45f8"                                # LEA EAX,[EBP+-0x8]
                      "50"                                    # PUSH EAX
                      "ff1554c26c00"                          # CALL [0x6cc254]
                      "8b75fc"                                # MOV ESI,[EBP+-0x4]
                      "8b7df8"                                # MOV EDI,[EBP+-0x8]
                      "6a00"                                  # PUSH 0x0
                      "68e8030000"                            # PUSH 0x3e8
                      "56"                                    # PUSH ESI
                      "57"                                    # PUSH EDI
                      "e80a302700"                            # CALL 0x684240
                      "6a00"                                  # PUSH 0x0
                      "6840420f00"                            # PUSH 0xf4240
                      "56"                                    # PUSH ESI
                      "57"                                    # PUSH EDI
                      "a39ce87500"                            # MOV [0x75e89c],EAX
                      "e8f72f2700"                            # CALL 0x684240
                      "6800800100"                            # PUSH 0x18000
                      "6a00"                                  # PUSH 0x0
                      "68a0e87500"                            # PUSH 0x75e8a0
                      "a398e87500"                            # MOV [0x75e898],EAX
                      "e8910c2700"                            # CALL 0x681ef0
                      "83c40c"                                # ADD ESP,0xc
                      "ff1560c26c00"                          # CALL [0x6cc260]
                      "5f"                                    # POP EDI
                      "a3a0687700"                            # MOV [0x7768a0],EAX
                      "5e"                                    # POP ESI
                      "8be5"                                  # MOV ESP,EBP
                      "5d"                                    # POP EBP
                      "c3")                                    # RET
assert len(STOCK) == 0x411273 - FUNC, f"STOCK is {len(STOCK)} bytes"

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


BLOCK_CACHE = {}


def pattern(size, seed):
    """A buffer with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def block_pattern(seed):
    """The 0x18000-byte block as the oracle seeds it. Only seed & 0x7f changes
    pattern(), so the cache is keyed by those seven bits."""
    key = seed & 0x7F
    out = BLOCK_CACHE.get(key)
    if out is None:
        out = pattern(BLOCK_SIZE, key)
        BLOCK_CACHE[key] = out
    return out


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def incoming_of(case):
    """The registers the entry sees; it takes no stack word."""
    low = case[0] & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def frequency_of(case, mutation):
    """The counter frequency QueryPerformanceFrequency writes, under a mutation."""
    value = case[1] | (case[2] << 32)
    if mutation == "frequency_halves_are_swapped":
        value = case[2] | (case[1] << 32)
    return value & 0xFFFFFFFFFFFFFFFF


def scaled(frequency, divisor, mutation):
    """One of the two answers the entry stores, under a mutation."""
    if mutation == "divide_is_a_product":
        return (frequency * divisor) & MASK
    if divisor == 0:
        return 0
    return (frequency // divisor) & MASK


def memset_count(case, mutation):
    """How many bytes the entry clears, under a mutation."""
    count = BLOCK_SIZE
    if mutation == "memset_size_is_shorter":
        count = BLOCK_SIZE - 0x100
    if mutation == "memset_size_is_longer":
        count = BLOCK_SIZE + 0x100
    return count


def mem_value(mutation):
    """The byte the entry clears with."""
    return 0xFF if mutation == "memset_value_is_ff" else 0x0


def fixed_cases():
    """Handful of scales: the stock order of magnitude, a frequency below the
    1000000 divisor (so the second answer is 0), a frequency above 2^32 (so the
    divide's high answer is not 0), the smallest and a middle value."""
    return [
        (0x11, 0x00B71B00, 0x00, 0x0001869F),        # 12 MHz
        (0x22, 0x000F4240, 0x00, 0x00000001),        # exactly 1000000
        (0x33, 0x000003E8, 0x00, 0xFFFFFFF0),        # exactly 1000
        (0x44, 0x00000001, 0x00, 0x00000000),        # 1: both answers are 0
        (0x55, 0x00000000, 0x01, 0x12345678),        # 2^32: the high word only
        (0x66, 0x0098967F, 0x00, 0x7FFFFFFF),        # 9999999
    ]


def random_case(rng):
    """A random frequency (up to 2^34) and tick."""
    seed = rng.randrange(1, 1 << 24)
    return (seed, rng.randrange(1, 1 << 34) & MASK,
            rng.randrange(1, 1 << 34) >> 32, rng.randrange(1 << 32))


MUTATIONS = (
    "frequency_not_passed",
    "query_frequency_argument_is_the_next_word",
    "frequency_halves_are_swapped",
    "divide_words_are_swapped",
    "scale_divisors_are_swapped",
    "divide_is_a_product",
    "divide_takes_the_frequency_high_only",
    "scale_stores_are_swapped",
    "scale_store_is_missing",
    "memset_not_run",
    "memset_size_is_shorter",
    "memset_size_is_longer",
    "memset_value_is_ff",
    "memset_destination_is_one_word_high",
    "tick_not_stored",
    "tick_global_is_the_khz",
    "entry_leaves_no_return_word",
)


def model(case, mutation=None):
    """What the entry leaves: the four calls, the three globals, the block, the
    two guards, the registers, ESP and the two stack windows."""
    (seed, freq_low, freq_high, tick) = case
    incoming = incoming_of(case)
    frequency = frequency_of(case, mutation)
    dividend_low = frequency & MASK
    dividend_high = (frequency >> 32) & MASK

    calls = []
    argument = FREQUENCY_LOCAL
    if mutation == "query_frequency_argument_is_the_next_word":
        argument += 4
    if mutation != "frequency_not_passed":
        calls.append(("query_frequency", (argument,)))
    if mutation == "divide_words_are_swapped":
        dividend_low, dividend_high = dividend_high, dividend_low
    divisor_one, divisor_two = SCALE_ONE, SCALE_TWO
    if mutation == "scale_divisors_are_swapped":
        divisor_one, divisor_two = SCALE_TWO, SCALE_ONE
    calls += [("divide", (dividend_low, dividend_high, divisor_one, 0)),
              ("divide", (dividend_low, dividend_high, divisor_two, 0)),
              ("memset", (BLOCK_AT, mem_value(mutation),
                          memset_count(case, mutation))),
              ("tick", ())]

    khz = scaled(frequency, divisor_one, mutation)
    hz = scaled(frequency, divisor_two, mutation)
    if mutation == "scale_stores_are_swapped":
        khz, hz = hz, khz
    if mutation == "scale_store_is_missing":
        hz = 0
    if mutation == "divide_takes_the_frequency_high_only":
        khz = ((frequency >> 32) // divisor_one) & MASK if divisor_one else 0

    block = bytearray(block_pattern(seed))
    count = memset_count(case, mutation)
    value = mem_value(mutation)
    at = BLOCK_AT
    if mutation == "memset_destination_is_one_word_high":
        at += 4
    if mutation != "memset_not_run" and 0 < count:
        block[at - BLOCK_AT:at - BLOCK_AT + count] = bytes([value]) * count

    tick_global = dword(tick)
    if mutation == "tick_not_stored":
        tick_global = dword(SEEDED)
    if mutation == "tick_global_is_the_khz":
        tick_global = dword(khz)

    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = dword(emu.RET_MAGIC)
    answer = 0 if mutation == "entry_leaves_no_return_word" else tick
    registers = {"eax": answer & MASK, "ebx": incoming["ebx"],
                 "ecx": incoming["ecx"],
                 "edx": (((frequency >> 32) // divisor_two) & MASK
                         if divisor_two else 0),
                 "esi": incoming["esi"], "edi": incoming["edi"],
                 "ebp": incoming["ebp"]}
    return {"calls": tuple(calls),
            "registers": registers,
            "esp": ESP_AFTER_RET,
            "above": bytes(above),
            "below": pattern(BELOW_SIZE, seed),
            "globals": dword(hz) + dword(khz),
            "block": bytes(block),
            "tick": tick_global,
            "guard_low": pattern(GUARD_LOW_SIZE, seed),
            "guard_high": pattern(GUARD_HIGH_SIZE, seed)}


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
    """One emulator with the two imports, the divide and the memset hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.frequency = 0
        self.tick = 0
        machine.hook(DIVIDE, self.on_divide, 4)
        machine.hook(MEMSET, self.on_memset, 0)
        for name, handler in ((QUERY_FREQUENCY, self.on_query_frequency),
                              (GET_TICK, self.on_get_tick)):
            found = False
            for address, (slot, _) in list(machine.slots.items()):
                if slot == name:
                    machine.slots[address] = (slot, handler)
                    found = True
            if not found:
                raise SystemExit(f"game.exe names no import {name}")

    def on_query_frequency(self, current):
        """QueryPerformanceFrequency: the counter pair written through the word."""
        target = current.arg(0)
        self.calls.append(("query_frequency", (target,)))
        current.mu.mem_write(target, dword(self.frequency)
                             + dword(self.frequency >> 32))
        return (1, 1)

    def on_get_tick(self, current):
        """GetTickCount: no word, the case's tick."""
        self.calls.append(("tick", ()))
        return (self.tick, 0)

    def on_divide(self, current):
        """FUN_00684240: the dividend low and high, then the divisor low and
        high; the quotient's low half answers EAX and its high half EDX."""
        words = tuple(current.arg(index) for index in range(4))
        self.calls.append(("divide", words))
        dividend = words[0] | (words[1] << 32)
        divisor = words[2] | (words[3] << 32)
        if divisor == 0:
            raise SystemExit(f"FUN_{FUNC:08x} divided by 0 through FUN_{DIVIDE:08x}")
        quotient = dividend // divisor
        current.mu.reg_write(UC_X86_REG_EDX, (quotient >> 32) & MASK)
        return quotient & MASK

    def on_memset(self, current):
        """FUN_00681ef0: the destination, the byte and the count."""
        target = current.arg(0)
        value = current.arg(1) & 0xFF
        count = current.arg(2)
        self.calls.append(("memset", (target, current.arg(1), count)))
        current.mu.mem_write(target, bytes([value]) * count)
        return target

    def run(self, case):
        """(the seed, the frequency low, the frequency high, the tick)."""
        machine = self.machine
        mu = machine.mu
        (seed, freq_low, freq_high, tick) = case
        self.calls = []
        self.frequency = (freq_low | (freq_high << 32)) & 0xFFFFFFFFFFFFFFFF
        self.tick = tick
        mu.mem_write(GUARD_LOW_AT, pattern(GUARD_LOW_SIZE, seed))
        mu.mem_write(GUARD_HIGH_AT, pattern(GUARD_HIGH_SIZE, seed))
        mu.mem_write(BLOCK_AT, block_pattern(seed))
        mu.mem_write(GLOBAL_HZ, dword(SEEDED))
        mu.mem_write(GLOBAL_KHZ, dword(SEEDED + 1))
        mu.mem_write(GLOBAL_TICK, dword(SEEDED + 2))
        mu.mem_write(BELOW_BASE, pattern(BELOW_SIZE, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, limit=CALL_LIMIT, regs=incoming_of(case))
        return {"calls": tuple(self.calls),
                "registers": dict(
                    (name, mu.reg_read(getattr(unicorn_const,
                                               "UC_X86_REG_" + name.upper())))
                    for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "below": bytes(mu.mem_read(BELOW_BASE, BELOW_SIZE)),
                "globals": bytes(mu.mem_read(GLOBAL_HZ, 8)),
                "block": bytes(mu.mem_read(BLOCK_AT, BLOCK_SIZE)),
                "tick": bytes(mu.mem_read(GLOBAL_TICK, 4)),
                "guard_low": bytes(mu.mem_read(GUARD_LOW_AT, GUARD_LOW_SIZE)),
                "guard_high": bytes(mu.mem_read(GUARD_HIGH_AT, GUARD_HIGH_SIZE))}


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
                        f"freq=0x{case[1] | (case[2] << 32):x} "
                        f"tick=0x{case[3]:08x} "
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
            if not message:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {message}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()
