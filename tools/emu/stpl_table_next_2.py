# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x60ec00 link word reader of game.exe 1.14d, against a model transcribed
from its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_table_next_2.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060ec00

`FUN_0060ec00` (56 bytes, 0x60ec00..0x60ec37) is fastcall: `ECX` is the list
header, one stack word is an offset and the callee cleans it with `RET 0x4`. It
has no callee. A non-zero offset reads the header's `+0x4` word, adds the offset
and reads the dword `+0x4` past that; a zero offset reads the header's `+0xc`
word. Either way the dword is then clamped: `XOR ECX,ECX` / `TEST EAX,EAX` /
`SETLE CL` / `SUB ECX,0x1` / `AND EAX,ECX` gives 0 when the dword is at most
zero signed and keeps it otherwise, and leaves `ECX` holding the mask (0 when
the word is at most zero, 0xffffffff above it) rather than the incoming header.

    0060ec00  PUSH EBP
    0060ec01  MOV EBP,ESP
    0060ec03  MOV EDX,dword ptr [EBP + 0x8]   ; the offset
    0060ec06  TEST EDX,EDX
    0060ec08  JZ 0x0060ec22                   ; a zero offset reads +0xc
    0060ec0a  MOV EAX,dword ptr [ECX + 0x4]   ; the header's link word
    0060ec0d  ADD EAX,EDX
    0060ec0f  MOV EAX,dword ptr [EAX + 0x4]
    0060ec12  XOR ECX,ECX
    0060ec14  TEST EAX,EAX
    0060ec16  SETLE CL
    0060ec19  SUB ECX,0x1
    0060ec1c  AND EAX,ECX
    0060ec1e  POP EBP
    0060ec1f  RET 0x4
    0060ec22  LEA EAX,[ECX + 0x8]
    0060ec25  MOV EAX,dword ptr [EAX + 0x4]   ; the header's +0xc word
    0060ec28  XOR ECX,ECX
    0060ec2a  TEST EAX,EAX
    0060ec2c  SETLE CL
    0060ec2f  SUB ECX,0x1
    0060ec32  AND EAX,ECX
    0060ec34  POP EBP
    0060ec35  RET 0x4

`DumpBytes 0x60eaa0 0x60eae0 32` on 2026-12-10 gives `FUN_0060eaa0`
(`stpl_table_next`, names.tsv) the same 56 body bytes, so the two are one
reader at two addresses.
`XrefsTo 0x60ec00` on 2026-12-10 lists no reference, call or data. The header
block and the window the offset reaches are filled with dwords that vary by
index and seed, so a read from a wrong address shows. The fixed cases walk a
zero offset three ways and four offsets, the random cases draw an offset, a
multiple of 4 in -0x40..0x40, and a seed. `--mutation-check` plants one defect at a time in the
model and requires each of them to be caught. Checks game.exe only.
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

FUNC = 0x60EC00
NAME = "stpl_table_next_2"
HEADER = emu.HEAP + 0x30000                # the list header ECX names
HEADER_WINDOW = 0x20
BASE_INDEX = 1                             # the header dword at +0x4, the link word
BASE = emu.HEAP + 0x31000                  # what that dword holds
NODE_AT = BASE - 0x40                      # the window the offset reaches into
WINDOW_WINDOW = 0x100
ZERO_INDEX = 40                            # a window dword that is 0, for the clamp
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"            # PUSH EBP, MOV EBP,ESP
                      "8b5508"            # MOV EDX,[EBP+0x8]
                      "85d2"              # TEST EDX,EDX
                      "7418"              # JZ 0x60ec22
                      "8b4104"            # MOV EAX,[ECX+0x4]
                      "03c2"              # ADD EAX,EDX
                      "8b4004"            # MOV EAX,[EAX+0x4]
                      "33c9"              # XOR ECX,ECX
                      "85c0"              # TEST EAX,EAX
                      "0f9ec1"            # SETLE CL
                      "83e901"            # SUB ECX,0x1
                      "23c1"              # AND EAX,ECX
                      "5d"                # POP EBP
                      "c20400"            # RET 0x4
                      "8d4108"            # LEA EAX,[ECX+0x8]
                      "8b4004"            # MOV EAX,[EAX+0x4]
                      "33c9"              # XOR ECX,ECX
                      "85c0"              # TEST EAX,EAX
                      "0f9ec1"            # SETLE CL
                      "83e901"            # SUB ECX,0x1
                      "23c1"              # AND EAX,ECX
                      "5d"                # POP EBP
                      "c20400")           # RET 0x4
MASK = 0xFFFFFFFF
SIGNED = 0x80000000
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                    # the return word and the one stack word
ESP_AFTER_RET = ENTRY_ESP + 8              # RET 0x4 pops the return word and the word
SAVED_EBP = 28                             # the PUSH EBP word inside the below window
NULL_INDEX = 3                             # the header dword at +0xc
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def word_at(index, seed):
    """A dword that varies with its index and the seed: negative when the index
    is a multiple of 3, zero at ZERO_INDEX, so the clamp sees both sides."""
    if index == ZERO_INDEX:
        return 0
    raw = (seed * 197 + index * 331) & 0xFFFF
    return raw | SIGNED if index % 3 == 0 else raw


def header_block(seed):
    """The 0x20 header bytes: +0x4 is the link word BASE, the rest vary."""
    values = [word_at(index, seed) for index in range(HEADER_WINDOW // 4)]
    values[BASE_INDEX] = BASE
    return b"".join(dword(value) for value in values)


def window_block(seed):
    """The 0x100 bytes an offset can reach."""
    return b"".join(dword(word_at(index, seed))
                    for index in range(WINDOW_WINDOW // 4))


def incoming_of(seed):
    """The registers the entry sees; ECX is the header."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """Seven shapes: a zero offset three times and four offsets, the last of
    them landing on the window dword that is 0."""
    return [(offset, seed) for seed, offset in
            enumerate((0, 0, 0, 8, -4, 0x20, 0x5C), start=1)]


def random_case(rng):
    """An offset, a multiple of 4 in -0x40..0x40 (a third of them zero), and a seed."""
    offset = 0 if rng.randrange(3) == 0 else 4 * rng.randint(-16, 16)
    return (offset, rng.getrandbits(24))


def read_of(offset, seed, mutation):
    """The dword the entry clamps: where it reads it from, and the address it
    reads, so a mutated address gives a different dword."""
    if mutation == "null_test_inverted":
        null_path = offset != 0
    else:
        null_path = offset == 0
    if null_path:
        index = NULL_INDEX
        if mutation == "null_path_offset_is_8":
            index = 2
        elif mutation == "null_path_offset_is_4":
            index = BASE_INDEX
        return HEADER + 4 * index, word_at(index, seed)
    at = BASE + offset + 4
    if mutation == "base_offset_is_zero":
        at = word_at(0, seed) + offset + 4
    elif mutation == "base_offset_is_8":
        at = word_at(2, seed) + offset + 4
    elif mutation == "target_offset_is_zero":
        at -= 4
    elif mutation == "target_offset_is_8":
        at += 4
    elif mutation == "word_not_added":
        at = BASE + 4
    return at, word_at((at - NODE_AT) // 4, seed)


def model(case, mutation=None):
    """What the entry should leave: the seven registers, the ESP, the header,
    the window and the two stack windows."""
    (offset, seed) = case
    incoming = incoming_of(seed)
    (_, value) = read_of(offset, seed, mutation)
    signed = value if value < SIGNED else value - 0x100000000
    keep = signed > 0
    if mutation == "clamp_is_lt_zero":
        keep = signed <= 0
    elif mutation == "clamp_is_ge_zero":
        keep = signed >= 0
    elif mutation == "clamp_is_unsigned":
        keep = value != 0
    elif mutation == "clamp_never":
        keep = False
    elif mutation == "clamp_always":
        keep = True
    registers = dict(incoming)
    registers["eax"] = value if keep else 0
    registers["ecx"] = MASK if keep else 0
    registers["edx"] = offset & MASK
    if mutation == "mask_is_one":
        registers["ecx"] = 1
    elif mutation == "ecx_not_zeroed":
        registers["ecx"] = incoming["ecx"]
    if mutation == "edx_kept":
        registers["edx"] = incoming["edx"]
    if mutation == "eax_kept":
        registers["eax"] = incoming["eax"]
    if mutation == "ebp_not_restored":
        registers["ebp"] = ENTRY_ESP - 4
    for name in ("ebx", "esi", "edi"):
        if mutation == name + "_clobbered":
            registers[name] = 0
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if mutation == "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = pattern(STACK_WINDOW, seed)[SAVED_EBP:
                                                                     SAVED_EBP + 4]
    if mutation == "below_written":
        below[0:4] = dword(0)
    above = (dword(emu.RET_MAGIC) + dword(offset & MASK)
             + pattern(STACK_WINDOW, seed)[8:])
    if mutation == "above_written":
        above = dword(0) + above[4:]
    header = header_block(seed)
    window = window_block(seed)
    if mutation == "header_written":
        header = header[0:4] + dword(0) + header[8:]
    if mutation == "window_written":
        window = window[0:4] + dword(0) + window[8:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP + 4
    elif mutation == "esp_off_by_eight":
        esp = ENTRY_ESP + 12
    bundle = {"esp": esp, "header": header, "window": window,
              "below": bytes(below), "above": above}
    bundle.update(registers)
    return bundle


MUTATIONS = ("null_test_inverted", "null_path_offset_is_8", "null_path_offset_is_4",
             "base_offset_is_zero", "base_offset_is_8", "target_offset_is_zero",
             "target_offset_is_8", "word_not_added", "clamp_is_lt_zero",
             "clamp_is_ge_zero", "clamp_is_unsigned", "clamp_never",
             "clamp_always", "mask_is_one", "ecx_not_zeroed", "edx_kept",
             "eax_kept", "ebp_not_restored", "ebx_clobbered", "esi_clobbered",
             "edi_clobbered", "esp_off_by_four", "esp_off_by_eight",
             "saved_ebp_missing", "below_written", "above_written",
             "header_written", "window_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("header", "window", "below", "above"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case refills the header, the window and the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")

    def run(self, case):
        """(the offset, the seed): run the entry and read back what it left."""
        machine = self.machine
        mu = machine.mu
        seed = case[1]
        incoming = incoming_of(seed)
        mu.mem_write(HEADER, header_block(seed))
        mu.mem_write(NODE_AT, window_block(seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        incoming["ecx"] = HEADER
        machine.call(FUNC, case[0], limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        bundle = {"esp": mu.reg_read(UC_X86_REG_ESP),
                  "header": bytes(mu.mem_read(HEADER, HEADER_WINDOW)),
                  "window": bytes(mu.mem_read(NODE_AT, WINDOW_WINDOW)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                             STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        bundle.update(dict(
            (name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
            for name in REGISTERS))
        return bundle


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
        for key in ("esp", "header", "window", "below", "above") + REGISTERS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[1]:08x} "
                        f"offset=0x{case[0] & MASK:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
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