# SPDX-License-Identifier: GPL-3.0-or-later
"""The store of the bnet dword at 0x881c04 of game.exe 1.14d, against a model from
its disassembly.

Run: cd tools/emu && .venv/bin/python bnet_dword_store.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051ca80

`FUN_0051ca80` (7 bytes, 0x51ca80..0x51ca86, no callees) stores `ECX` into the
global `0x881c04` and returns:

    0051ca80  MOV dword ptr [0x00881c04],ECX
    0051ca86  RET

`XrefsTo 0x881c04` on 2026-12-09 lists one other write, in `FUN_0051d1c0` at
`0x51d23f` (`MOV dword ptr [0x881c04],0x0` just before it calls
`[0x6cc250]`), and one read, the accessor block at `0x51ca70` (`MOV EAX,[0x881c04]`
then `RET`, 16 bytes above this function, inside the range game-functions.tsv
gives `FUN_0051ca30`). The single caller of this function is the six
instruction block at `0x521ab0` (`MOV ECX,0x1`, the call at `0x521ab5`,
`MOV EAX,0x1`, `RET`), which is reached from the data word at `0x730114` and
has no names.tsv row. What the dword holds is not established from the image, so
the oracle claims the store only.

The buffer at `0x881bf0`, 0x14 bytes below the stored dword, is the argument the
neighbouring functions of the same block push (`FUN_0051c9b0`, `FUN_0051c9e0`,
`FUN_0051ca30`, `FUN_0051ca90`, `FUN_0051c470`, `FUN_0051c5c0`, `FUN_0051c7e0`
and `FUN_0051d1c0`), passed with two zero words to the import at `[0x6cc3a0]`;
no names.tsv row describes either address, and this oracle makes no claim about
what the block is.

No callee runs and the function touches no stack beyond its own `RET`: the
observables of a case are the 32 bytes around `0x881c04` (the dword and its
neighbours), the 0x40 bytes below and at the entry `ESP` (the return word and
the caller's words, untouched), the seven registers after the return and a heap
buffer the function must not touch.

The fixed cases walk twelve values (0, 1, -1, the word edges, the float patterns
1.0 and 2.0 and mixed byte patterns) with their own registers and seeds; the
random cases draw any dword. `--mutation-check` plants one defect at a time in
the model and requires each of them to be caught. Checks game.exe only: d2d has
no counterpart of this store (not compared).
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

FUNC = 0x51CA80
NAME = "bnet_dword_store"
WORD = 0x881C04                       # the global the store writes
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("890d041c8800c3")
MASK = 0xFFFFFFFF
WINDOW = 0x40
SPAN = 32                             # the bytes around WORD the case reads back
SCRATCH = 0x80
CALL_LIMIT = 100_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4               # the return word only: the function takes no argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
VALUES = (0x00000000, 0x00000001, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF,
          0x00800000, 0x3F800000, 0x40000000, 0xDEADBEEF, 0x12345678,
          0x55555555, 0x00000999)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(index, value):
    """Seven registers apart from the value the function stores."""
    return {"eax": (value ^ 0x5A5A5A5A ^ (index << 3)) & MASK,
            "ebx": 0x0C000000 + index, "ecx": value,
            "edx": 0x60000000 + index, "esi": (value ^ 0x3C3C3C3C ^ index) & MASK,
            "edi": 0x10000000 + index, "ebp": 0x7FFE0000 + index}


def fixed_cases():
    """Twelve values from the boundary patterns, each with its own registers
    and seed."""
    cases = []
    for index, value in enumerate(VALUES):
        cases.append((value, incoming_of(index, value), index + 5))
    return cases


def random_case(rng):
    """A random value and registers."""
    value = rng.choice(VALUES) if rng.randrange(4) == 0 else rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    incoming["ecx"] = value
    return (value, incoming, rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the store is the whole of it."""
    (value, incoming, seed) = case
    span = bytearray(pattern(SPAN, seed))
    span[16:20] = dword(value)        # the word at WORD, SPAN starts 16 bytes below
    clean = pattern(SPAN, seed)
    if mutation == "word_not_stored":
        span[16:20] = clean[16:20]
    elif mutation == "word_is_zero":
        span[16:20] = dword(0)
    elif mutation == "word_high_byte_missing":
        span[19] = clean[19]
    elif mutation == "word_is_other_global":
        span[16:20] = clean[16:20]
        span[20:24] = dword(value)
    elif mutation == "word_before_written":
        span[12:16] = dword(value)
    elif mutation == "word_after_written":
        span[24:28] = dword(value)

    kept = dict(incoming)
    if mutation == "ecx_clobbered":
        kept["ecx"] = 0
    elif mutation == "eax_not_kept":
        kept["eax"] = 0
    elif mutation == "ebx_not_kept":
        kept["ebx"] = 0
    elif mutation == "edx_not_kept":
        kept["edx"] = 0
    elif mutation == "esi_not_kept":
        kept["esi"] = 0
    elif mutation == "edi_not_kept":
        kept["edi"] = 0
    elif mutation == "ebp_not_kept":
        kept["ebp"] = 0

    below = bytearray(pattern(WINDOW, seed))
    if mutation == "below_written":
        below[WINDOW - 4:WINDOW] = dword(value)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    if mutation == "above_caller_written":
        above[4:8] = dword(value)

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


OBSERVABLES = ("span", "below", "above", "scratch", "esp") + REGISTERS

MUTATIONS = ("word_not_stored", "word_is_zero", "word_high_byte_missing",
             "word_is_other_global", "word_before_written", "word_after_written",
             "ecx_clobbered", "eax_not_kept", "ebx_not_kept", "edx_not_kept",
             "esi_not_kept", "edi_not_kept", "ebp_not_kept", "below_written",
             "above_caller_written", "heap_written", "esp_off_by_four",
             "esp_off_by_eight")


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


class Rig:
    """One emulator; each case re-rolls the value, the registers and the
    sentinels around the global."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.scratch = machine.alloc(SCRATCH)

    def run(self, case):
        """(value, incoming, seed): set the state, call the function with the
        value in ECX, and return what it did and left behind."""
        (value, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        mu.mem_write(WORD - 16, pattern(SPAN, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.call(FUNC, limit=CALL_LIMIT, regs=dict(incoming))
        result = {"span": bytes(mu.mem_read(WORD - 16, SPAN)),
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
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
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
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()