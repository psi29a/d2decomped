# SPDX-License-Identifier: GPL-3.0-or-later
"""The getter of the logon-reply word of game.exe 1.14d, against a model from
its disassembly.

Run: cd tools/emu && .venv/bin/python logon_reply_word_get.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051a550

`FUN_0051a550` (6 bytes, 0x51a550..0x51a555, no callees) loads the global
`0x8818bc` into `EAX` and returns:

    0051a550  MOV EAX,[0x008818bc]   ; 8b 0d bc 18 88 00
    0051a555  RET                    ; c3

`XrefsTo 0x51a550` on 2026-12-09 lists four calls, in `FUN_0051e0b0` (three, at
`0x51e120`, `0x51e13d` and `0x51e1dd`) and in `FUN_0051e340` (one, at
`0x51e34a`). `docs/design/battlenet.md` line 61 lists `FUN_0051e0b0` as the
sender of the 0x42 packet whose name is still unconfirmed, and lines 101 to 102
place `FUN_0051e340` in the hashed CD key block of the 0x51 AUTH_CHECK send.
Neither caller has a names.tsv row, so the rows here name the addresses only.
The word itself is written by `FUN_0051a540` (`src-logon-reply-words.md`) and
read in three senders; what it holds is not established from the image, so the
oracle claims the load and nothing about its meaning.

No callee runs and the function touches no stack beyond its own `RET`: the
observables of a case are the 32 bytes around `0x8818bc` (the word and its
neighbours, the second global `0x8818c0` among them), the 0x40 bytes below and
at the entry `ESP` (the return word and the caller's words, untouched), the
seven registers after the return and a heap buffer the function must not touch.
`EAX` is the answer; the other six registers keep what came in.

The fixed cases walk twelve values (0, 1, -1, the word edges, the float patterns
1.0 and 2.0 and mixed byte patterns), each pre-loaded into the global with its
own registers and seed; the random cases draw any dword. `--mutation-check`
plants one defect at a time in the model and requires each of them to be caught.
Checks game.exe only: d2d has no counterpart of this getter (not compared).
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

FUNC = 0x51A550
NAME = "logon_reply_word_get"
WORD = 0x8818BC                       # the global the load reads
OTHER = 0x8818C0                      # the neighbouring global, four bytes above
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("a1bc188800c3")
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
    """Twelve words from the boundary patterns, each with its own registers
    and seed."""
    cases = []
    for index, value in enumerate(VALUES):
        cases.append((value, incoming_of(index, value), index + 5))
    return cases


def random_case(rng):
    """A random word in the global and random registers."""
    value = rng.choice(VALUES) if rng.randrange(4) == 0 else rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    incoming["eax"] = (value ^ rng.getrandbits(32)) & MASK
    return (value, incoming, rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the word goes to EAX and the rest of the machine stands still."""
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


OBSERVABLES = ("span", "below", "above", "scratch", "esp") + REGISTERS

MUTATIONS = ("eax_zeroed", "eax_is_incoming", "eax_is_word_above",
             "eax_is_word_below", "eax_high_byte_missing", "eax_low_byte_missing",
             "eax_bytes_reversed", "span_written", "below_written",
             "above_caller_written", "heap_written", "ebx_not_kept",
             "ecx_not_kept", "edx_not_kept", "esi_not_kept", "edi_not_kept",
             "ebp_not_kept", "esp_off_by_four", "esp_off_by_eight")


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
    """One emulator; each case re-rolls the word, the registers and the
    sentinels around the global."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.scratch = machine.alloc(SCRATCH)

    def run(self, case):
        """(value, incoming, seed): put the word in the global, call the
        function, and return what it did and left behind."""
        (value, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        mu.mem_write(WORD - 16, pattern(SPAN, seed))
        mu.mem_write(WORD, dword(value))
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
