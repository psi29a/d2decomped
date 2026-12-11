# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared rig for the six-byte global getters: `MOV EAX,[word]` then `RET`.

Each oracle names its function, its global and the stock bytes; this module
runs game.exe's own code against a model, checks the answer, the seven
registers, the 32 bytes around the global, the 0x40 bytes below the entry ESP,
the 0x40 above it (the return word and the caller's) and a heap buffer nothing
may touch, and plants one defect at a time for `--mutation-check`.
"""
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK = 0xFFFFFFFF
WINDOW = 0x40
SPAN = 32
SCRATCH = 0x80
CALL_LIMIT = 100_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
VALUES = (0x00000000, 0x00000001, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF,
          0x00800000, 0x3F800000, 0x40000000, 0xDEADBEEF, 0x12345678,
          0x55555555, 0x00000999)
MUTATIONS = ("eax_zeroed", "eax_is_incoming", "eax_is_word_above",
             "eax_is_word_below", "eax_high_byte_missing", "eax_low_byte_missing",
             "eax_bytes_reversed", "span_written", "below_written",
             "above_caller_written", "heap_written", "ebx_not_kept",
             "ecx_not_kept", "edx_not_kept", "esi_not_kept", "edi_not_kept",
             "ebp_not_kept", "esp_off_by_four", "esp_off_by_eight")
OBSERVABLES = ("span", "below", "above", "scratch", "esp") + REGISTERS


def pattern(size, seed):
    """A block with no zero byte in it, so a returned 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(index, value):
    """Seven registers, with EAX held apart from the word the global carries."""
    return {"eax": (value ^ 0x5A5A5A5A ^ (index << 3)) & MASK,
            "ebx": 0x0C000000 + index, "ecx": 0x20000000 + index,
            "edx": 0x60000000 + index, "esi": (value ^ 0x3C3C3C3C ^ index) & MASK,
            "edi": 0x10000000 + index, "ebp": 0x7FFE0000 + index}


def fixed_cases():
    """Twelve boundary words, each with its own registers and seed."""
    return [(value, incoming_of(index, value), index + 5)
            for index, value in enumerate(VALUES)]


def random_case(rng):
    """A random word in the global and random registers."""
    value = rng.choice(VALUES) if rng.randrange(4) == 0 else rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    incoming["eax"] = (value ^ rng.getrandbits(32)) & MASK
    return (value, incoming, rng.getrandbits(8))


def model(word, case, mutation=None):
    """What the getter should do: the word goes to EAX, the machine stands still."""
    (value, incoming, seed) = case
    span = bytearray(pattern(SPAN, seed))
    span[16:20] = dword(value)        # the word at WORD, SPAN starts 16 bytes below
    kept = dict(incoming)
    kept["eax"] = value               # the load replaces EAX
    if mutation == "eax_zeroed":
        kept["eax"] = 0
    elif mutation == "eax_is_incoming":
        kept["eax"] = incoming["eax"]
    elif mutation == "eax_is_word_above":
        kept["eax"] = struct.unpack("<I", span[20:24])[0]
    elif mutation == "eax_is_word_below":
        kept["eax"] = struct.unpack("<I", span[12:16])[0]
    elif mutation == "eax_high_byte_missing":
        kept["eax"] &= 0x00FFFFFF
    elif mutation == "eax_low_byte_missing":
        kept["eax"] = (value >> 8) & MASK
    elif mutation == "eax_bytes_reversed":
        kept["eax"] = struct.unpack("<I", dword(value)[::-1])[0]
    if mutation == "span_written":
        span[16:20] = dword(0)
    for name in ("ebx", "ecx", "edx", "esi", "edi", "ebp"):
        if mutation == name + "_not_kept":
            kept[name] = 0
    below = bytearray(pattern(WINDOW, seed))
    if mutation == "below_written":
        below[WINDOW - 4:WINDOW] = dword(value)
    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    if mutation == "above_caller_written":
        above[4:8] = dword(0)
    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    esp = ENTRY_ESP + 4               # the RET pops the return word
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8
    result = {"span": bytes(span), "below": bytes(below), "above": bytes(above),
              "scratch": scratch, "esp": esp}
    result.update(kept)
    return result


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("span", "below", "above", "scratch"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Getter:
    """One emulator; each case re-rolls the word, the registers and the sentinels."""

    def __init__(self, exe, func, stock, word):
        self.func = func
        self.word = word
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(func, len(stock))) != stock:
            raise SystemExit(f"FUN_{func:08x} is not the {len(stock)} bytes the oracle rebuilds")
        self.scratch = machine.alloc(SCRATCH)

    def run(self, case):
        """(value, incoming, seed): put the word in the global, call, read back."""
        (value, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        word = self.word
        mu.mem_write(word - 16, pattern(SPAN, seed))
        mu.mem_write(word, dword(value))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.call(self.func, limit=CALL_LIMIT, regs=dict(incoming))
        result = {"span": bytes(mu.mem_read(word - 16, SPAN)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "scratch": bytes(mu.mem_read(self.scratch, SCRATCH)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def check(getter, seed, count, mutation=None):
    """Run the fixed cases then random ones; return the first difference, if any."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = getter.run(case)
        want = model(getter.word, case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{getter.func:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{getter.func:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ENTRY_ESP + 4:
            return (f"case {number} FUN_{getter.func:08x} left esp={got['esp']:08x} "
                    f"want={ENTRY_ESP + 4:08x}")
    return None


def main(func, name, word, stock):
    """The command line every getter oracle shares."""
    import argparse
    parser = argparse.ArgumentParser(description=f"oracle for FUN_{func:08x} {name}")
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
    getter = Getter(str(exe), func, stock, word)
    fixed = len(fixed_cases())
    difference = check(getter, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{func:08x} {name} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(getter, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{func:08x}.{mutation}: {caught[:140]}")
