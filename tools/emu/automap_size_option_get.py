# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0045a710 of game.exe 1.14d, the six-byte getter of DAT_007a5150, against a
model written from its disassembly.

Run: cd tools/emu && .venv/bin/python automap_size_option_get.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045a710

`FUN_0045a710` (`0x45a710..0x45a715`, 6 bytes, `DumpBytes 0x45a710 0x45a716 0x6`,
2026-12-08):

    0045a710  MOV EAX,dword ptr [0x007a5150]   ; a1 50 51 7a 00
    0045a715  RET                              ; c3

Two instructions and no callee: the dword at `DAT_007a5150` goes into `EAX` and
the plain `RET` pops the caller's return word, so the ESP the call leaves is the
entry ESP + 4. Nothing is written: no frame, no store, no argument. That dword is
the automap size option `automap_size_option` (`FUN_0045a720`,
ui-module-frontier.md) stores and `automap_fade_value_set` (`FUN_004576f0`) tests
against 1; `DAT_00711254` is the divisor `FUN_0045a720` writes next to it and is
planted here as a decoy the getter must leave alone. `EBX`, `ECX`, `EDX`, `ESI`,
`EDI` and `EBP` come back as they went in, and `EAX` comes back as that dword
whatever `EAX` held on entry.

XrefsTo (2026-12-08) lists one call site, `0x47d3de` in `FUN_0047d3b0`, which
keeps the answer at `[ECX+0x124]`.

Watched memory is a 0x40-byte region of the image around the global (`0x7a5130`,
the global at its `+0x20`, the dwords beside it on values of their own, so the
whole region is compared as bytes and a read or a write at another offset shows),
the decoy dword at `0x711254` on its own, the 0x40 bytes below the entry ESP, the
0x40 bytes at and above it (whose first dword is the return word `emu.call`
pushes), a heap buffer nothing may touch, the six registers kept, `EAX`, the ESP
after the `RET` and `EIP == emu.RET_MAGIC`. The fixed cases put the global on 0,
on 1, on 2, on both sign edges and on values whose two halves differ, each with
an incoming `EAX` that differs from it.

`--mutation-check` plants one defect at a time in the model: the answer
(`eax_is_zero`, `eax_is_incoming`, `eax_is_below`, `eax_is_above`,
`eax_is_low_word`, `eax_is_divisor`), the memory (`global_cleared`,
`global_takes_eax`, `below_written`, `above_written`, `return_word_missing`,
`heap_written`, `decoy_written`), the registers (`ebp_not_kept`, `esi_not_kept`,
`edi_not_kept`, `ebx_is_zero`, `ecx_is_zero`, `edx_is_zero`) and the ESP
(`esp_off_by_four`).

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x45A710
NAME = "automap_size_option_get"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("a150517a00c3")
GLOBAL = 0x7A5150                # the automap size option
WATCH_AT, WATCH = 0x7A5130, 0x40
GLOBAL_INDEX = (GLOBAL - WATCH_AT) // 4      # the dword of the global in that region
BELOW_INDEX = GLOBAL_INDEX - 1               # the dword under it, planted as a decoy
ABOVE_INDEX = GLOBAL_INDEX + 1               # the dword above it
DECOY = 0x711254                # the divisor automap_size_option writes; must stay put
DECOY_VALUE = 0x0A0F0F0F        # a value no fixed case puts in the global
WINDOW = 0x40                    # the watched stack region below, and at, the entry ESP
SCRATCH = 0x80
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4           # emu.call pushes RET_MAGIC, no argument
ESP_AFTER_RET = ENTRY_ESP + 4     # the plain RET over the return word
VALUES = (0, 1, 2, 0x80, 0x12345678, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def region_dword(index, seed):
    """The dword the case puts at index of the watched image region."""
    return (0x30000000 + index * 0x1111 + (seed & 0x7F)) & MASK


def region_image(seed, value, stored=None):
    """The 0x40 bytes around the global as the case sets them: one dword per slot,
    the global's slot on the value the model expects to still be there."""
    return b"".join(dword(region_dword(index, seed) if index != GLOBAL_INDEX
                          else (value if stored is None else stored))
                    for index in range(WATCH // 4))


class Rig:
    """One emulator; each case re-rolls the global, the incoming registers and the
    sentinels."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)

    def run(self, case):
        """(value, incoming, seed): set the state, call the function with no
        argument, and return what it did and left behind."""
        (value, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        machine.mu.mem_write(WATCH_AT, region_image(seed, value))
        machine.w32(DECOY, DECOY_VALUE)
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, seed & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, (seed + 1) & 0x7F))
        machine.mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 2) & 0x7F))
        machine.call(FUNC, regs=incoming, limit=CALL_LIMIT)
        return {
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "watch": bytes(machine.read(WATCH_AT, WATCH)),
            "decoy": machine.r32(DECOY),
            "below": bytes(machine.read(ENTRY_ESP - WINDOW, WINDOW)),
            "above": bytes(machine.read(ENTRY_ESP, WINDOW)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def incoming_of(value, index):
    """The registers the case hands the function: an EAX that differs from the
    global, and one distinct value per register."""
    return dict(eax=(value ^ 0x5A5A5A5A) & MASK, ebx=0x0C000000 + index,
                ecx=0x20000000 + index, edx=0x60000000 + index,
                esi=0x40000000 + index, edi=0x10000000 + index,
                ebp=0x7FFE0000 + index)


def fixed_cases():
    """(value, incoming, seed): the global on 0, on 1, on 2, on the sign edges and
    on values whose two halves differ, each with an incoming EAX that differs from
    it, so a stale EAX, a zero and a read at another offset all differ."""
    return [(value, incoming_of(value, index), index)
            for index, value in enumerate(VALUES)]


def random_case(rng):
    """A random global value, the small options 0..2 once out of five times and a
    sign edge now and then, with random incoming registers."""
    roll = rng.randrange(5)
    if roll == 0:
        value = rng.randrange(3)
    elif roll == 4:
        value = rng.choice(VALUES[5:])
    else:
        value = rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    if rng.randrange(4) == 0:
        incoming["eax"] = value
    return (value, incoming, rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only:
    the answer is the global dword the case put there, known before the call."""
    (value, incoming, seed) = case
    eax = value
    if mutation == "eax_is_zero":
        eax = 0
    elif mutation == "eax_is_incoming":
        eax = incoming["eax"]
    elif mutation == "eax_is_below":
        eax = region_dword(BELOW_INDEX, seed)
    elif mutation == "eax_is_above":
        eax = region_dword(ABOVE_INDEX, seed)
    elif mutation == "eax_is_low_word":
        eax = value & 0xFFFF
    elif mutation == "eax_is_divisor":
        eax = DECOY_VALUE
    stored = value
    if mutation == "global_cleared":
        stored = 0
    elif mutation == "global_takes_eax":
        stored = incoming["eax"]
    below = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    if mutation == "below_written":
        below[WINDOW - 4:WINDOW] = dword(value)
    above = bytearray(pattern(WINDOW, (seed + 2) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    if mutation == "return_word_missing":
        above[0:4] = pattern(WINDOW, (seed + 2) & 0x7F)[0:4]
    elif mutation == "above_written":
        above[4:8] = dword(value)
    scratch = pattern(SCRATCH, seed & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    decoy = DECOY_VALUE
    if mutation == "decoy_written":
        decoy = value
    kept = dict(ebx=incoming["ebx"], ecx=incoming["ecx"], edx=incoming["edx"],
                esi=incoming["esi"], edi=incoming["edi"], ebp=incoming["ebp"])
    if mutation == "ebp_not_kept":
        kept["ebp"] = 0
    elif mutation == "esi_not_kept":
        kept["esi"] = 0x7A061C
    elif mutation == "edi_not_kept":
        kept["edi"] = 0
    elif mutation == "ebx_is_zero":
        kept["ebx"] = 0
    elif mutation == "ecx_is_zero":
        kept["ecx"] = 0
    elif mutation == "edx_is_zero":
        kept["edx"] = 0
    return {
        "eax": eax,
        "ebx": kept["ebx"],
        "ecx": kept["ecx"],
        "edx": kept["edx"],
        "esi": kept["esi"],
        "edi": kept["edi"],
        "ebp": kept["ebp"],
        "watch": region_image(seed, value, stored=stored),
        "decoy": decoy,
        "below": bytes(below),
        "above": bytes(above),
        "scratch": scratch,
        "esp": ESP_AFTER_RET + 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "watch", "decoy",
               "below", "above", "scratch", "esp")

MUTATIONS = ("eax_is_zero", "eax_is_incoming", "eax_is_below", "eax_is_above",
             "eax_is_low_word", "eax_is_divisor", "global_cleared",
             "global_takes_eax", "below_written", "above_written",
             "return_word_missing", "heap_written", "decoy_written",
             "ebp_not_kept", "esi_not_kept", "edi_not_kept", "ebx_is_zero",
             "ecx_is_zero", "edx_is_zero", "esp_off_by_four")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("watch", "below", "above", "scratch"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe), mutation)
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
