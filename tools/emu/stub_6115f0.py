# SPDX-License-Identifier: GPL-3.0-or-later
"""The one-byte 0x6115f0 stub of game.exe 1.14d, against a model transcribed from
its disassembly.

Run: cd tools/emu && .venv/bin/python stub_6115f0.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006115f0

`FUN_006115f0` is one byte, `0x6115f0: c3`, a bare `RET` and nothing else. It
takes no stack word, cleans none, writes no memory and leaves the seven registers
as it found them, so `EAX` comes back with the value the caller had.

`XrefsTo 0x6115f0` on 2026-12-09 lists one call, the `CALL 0x006115f0` at
`0x44b403` inside `FUN_0044b400`, which then calls `FUN_0052bda0` and stores
`ESI` at `0x7a0318`; that caller is not traced here.

The oracle watches the seven registers, the 0x20 bytes under the entry `ESP`, the
0x20 bytes at and above it and the `ESP` the `RET` leaves. The fixed cases walk
five register sets; the random cases draw them at random. `--mutation-check`
plants one defect at a time in the model and requires each of them to be caught.
Checks game.exe only.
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

FUNC = 0x6115F0
NAME = "stub_6115f0"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = bytes.fromhex("c3")                # RET, and nothing else
MASK = 0xFFFFFFFF
WINDOW = 0x20                              # the stack watched on both sides
CALL_LIMIT = 1_000_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                    # the return word; the stub takes no stack argument
ESP_AFTER_RET = ENTRY_ESP + 4              # the bare RET pops the return word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the stub sees."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "ecx": 0x20000000 + seed, "edx": 0x30000000 + seed,
            "esi": 0x40000000 + seed, "edi": 0x10000000 + seed,
            "ebp": 0x7FFE0000 + seed}


def fixed_cases():
    """Five register sets, one with EBP and EAX on the edges."""
    return [(incoming_of(number + 1), number + 1) for number in range(5)]


def random_case(rng):
    """A random register set."""
    seed = rng.getrandbits(8)
    registers = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    return (registers, seed)


def model(case, mutation=None):
    """What the stub should do, from the disassembly and the case inputs only:
    nothing at all, and the registers back as they went in."""
    (incoming, seed) = case
    kept = dict(incoming)
    for name in REGISTERS:
        if mutation == name + "_zeroed":
            kept[name] = 0

    below = bytearray(pattern(WINDOW, seed))
    if mutation == "below_written":
        below[WINDOW - 4:WINDOW] = dword(MASK)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0x00:0x04] = dword(emu.RET_MAGIC)              # the return word the CALL left
    if mutation == "above_written":
        above[0x04:0x08] = dword(0)

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    whole = {"below": bytes(below), "above": bytes(above), "esp": esp}
    whole.update(kept)
    return whole


OBSERVABLES = ("below", "above", "esp") + REGISTERS

MUTATIONS = tuple(name + "_zeroed" for name in REGISTERS) + (
    "esp_off_by_four", "esp_off_by_eight", "below_written", "above_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case re-rolls the sentinels around the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(STOCK_AT, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} byte the oracle rebuilds")

    def run(self, case):
        """(registers, ...): call the stub and read back what it did."""
        (incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        machine.call(FUNC, regs=dict(incoming), limit=CALL_LIMIT)
        result = {"below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[1]:02x} {key}: "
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